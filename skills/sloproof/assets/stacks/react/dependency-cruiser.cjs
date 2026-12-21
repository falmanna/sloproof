// The dependency rules of the React, Vue, Next.js and Node stacks. sloproof passes the app's
// `[react]`, `[vue]`, `[nextjs]` or `[node]` section of `.sloproof/config.toml` in SLOPROOF_APP
// and the stack in SLOPROOF_STACK, so an app tunes the layout without copying this file:
//
//   [react]
//   src = "src"
//   features = "src/features"                  # one directory per feature
//   shared = ["src/components", "src/lib"]     # code no feature owns
//   not-orphans = ["/views/"]                  # modules nothing imports by design, added to the stack's
//   feature-entries = ["index.ts"]             # a feature's public files others may import
//   composition-roots = ["src/lib/db.ts"]      # shared files that may import features' entries
//   layers = [["src/routes"], ["src/services"], ["src/db"]]   # top to bottom; each imports only those below
//   [react.feature-imports]
//   setup = ["users", "teams"]                 # features one feature may import
//   [react.seams]
//   bullmq = ["src/lib/queue/"]                # a package imported only where it is wrapped
//
// Feature directories may sit at mixed depths: with
// `features = ["src/modules/management/*", "src/modules/*"]` the first pattern a path matches
// names its feature. feature-imports keys are paths below a pattern's fixed part
// (`setup`, `management/companies`). A `*` in a layer's directory stands for one directory
// name too (`src/features/*/api`).
const fs = require("node:fs");

const escape = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const app = JSON.parse(process.env.SLOPROOF_APP || "{}");
const stack = process.env.SLOPROOF_STACK || "react";
const vue = stack === "vue";
const next = stack === "nextjs";
// sloproof fills in `src`, `features` (as patterns) and `shared` with the stack's defaults, the
// same ones `sp changed --parts` reads.
const src = app.src;
const patterns = app.features;
const shared = app.shared;
const skipDirs = app["skip-dirs"] || [];
const exceptions = app["feature-imports"] || {};
const entries = app["feature-entries"] || (next ? ["index.ts", "index.tsx", "server/index.ts", "shared.ts"] : []);
const roots = app["composition-roots"] || [];
const seams = app.seams || {};
const layers = app.layers || [];
// The source root as a path prefix: an app without a src/ folder keeps its code at the top.
const inSrc = src === "." ? "" : `${escape(src)}/`;
// The app's own build output and caches. Packages keep their code in folders of the same names
// (`node_modules/x/dist/`, a workspace's `../packages/x/dist/`), so a path through node_modules
// or outside the app is never skipped. dependency-cruiser refuses a nested `*`, hence the
// flat alternatives.
const ownSkipDirs =
  `^(?!\\.\\./|node_modules/|.*/node_modules/)(?:|.*/)(?:${skipDirs.map(escape).join("|")})/`;
// The config files at the top of an app with `src = "."`: the tools they configure import them.
const configFiles = "^[^/]+\\.config\\.[cm]?[jt]s$";
const notOrphans = [
  ...(app["not-orphans"] || []),
  ...({
    vue: ["/pages/", "/layouts/"],
    nextjs: [`^${inSrc}app/`, `^${inSrc}(middleware|proxy|instrumentation)\\.[jt]s$`],
  }[stack] || []),
];

// A path with `*` standing for one directory name, as a regular expression.
const glob = (path) => path.split("*").map(escape).join("[^/]+");
const base = (pattern) => pattern.slice(0, pattern.indexOf("/*"));
const bases = `(?:${patterns.map((p) => escape(base(p))).join("|")})`;
const featureRoot = `^${bases}/`;
const feature = `^(${patterns.map(glob).join("|")})/`;

const sharedPaths = shared.map((dir) => `^${escape(dir)}/`);
const anyFeature = `(?:${patterns.map(glob).join("|")})`;
const entryPaths = entries.length ? [`^${anyFeature}/(?:${entries.map(escape).join("|")})$`] : [];
const rootPaths = roots.map((file) => `^${escape(file)}$`);

const crossFeature = [
  {
    name: "no-cross-feature",
    comment: "A feature uses another feature only through shared code; move what both need there.",
    severity: "error",
    from: {
      path: feature,
      pathNot: Object.keys(exceptions).map((f) => `${featureRoot}${escape(f)}/`),
    },
    to: { path: featureRoot, pathNot: ["^$1/", ...sharedPaths, ...entryPaths] },
  },
  ...Object.entries(exceptions).map(([name, allowed]) => ({
    name: "no-cross-feature",
    severity: "error",
    from: { path: `${featureRoot}${escape(name)}/` },
    to: {
      path: featureRoot,
      pathNot: [
        `${featureRoot}(${[name, ...allowed].map(escape).join("|")})/`,
        ...sharedPaths,
        ...entryPaths,
      ],
    },
  })),
];

const seamRules = Object.entries(seams).map(([pkg, homes]) => ({
  name: "seam",
  comment: `${pkg} is used only through its wrapper in ${homes.join(", ")}.`,
  severity: "error",
  from: { pathNot: homes.map((home) => escape(home)) },
  to: { path: `(^|/)node_modules/${escape(pkg)}/` },
}));

// A layer imports only the layers below it: each layer's rule forbids every layer above.
const levels = layers.map((level) => level.map((dir) => `^${glob(dir.replace(/\/+$/, ""))}/`));
const layerRules = levels.slice(1).map((paths, i) => ({
  name: "layer-direction",
  comment: "A layer imports only the layers below it; move what both need down.",
  severity: "error",
  from: { path: paths },
  to: { path: levels.slice(0, i + 1).flat() },
}));

// Next.js: client code (a feature outside server/ and worker/, the shared kernel) never imports
// a feature's server code, which is what the `server-only` boundary exists to keep out of the
// browser bundle.
const serverFences = next
  ? [
      {
        name: "client-not-to-server",
        comment: "Client code reaches server code through an API route, a server action or a procedure.",
        severity: "error",
        from: {
          path: `^(?:${anyFeature}/(?!server/|worker/)|${inSrc}(?:components|hooks|store)/)`,
        },
        to: { path: `^${anyFeature}/(?:server|worker)/` },
      },
    ]
  : [];

const tsConfig = [app.tsconfig].find((f) => f && fs.existsSync(f));

module.exports = {
  forbidden: [
    ...crossFeature,
    ...seamRules,
    ...layerRules,
    ...serverFences,
    ...(sharedPaths.length
      ? [
          {
            name: "shared-not-to-features",
            comment: "Shared code sits below the features; it never imports one.",
            severity: "error",
            from: { path: sharedPaths, pathNot: rootPaths },
            to: { path: featureRoot },
          },
        ]
      : []),
    {
      name: "no-orphans",
      comment: "Nothing imports this module: delete it or use it.",
      severity: "error",
      from: {
        orphan: true,
        pathNot: [
          "\\.d\\.ts$", "\\.gen\\.ts$", "(^|/)main\\.[jt]sx?$", "\\.(test|spec|stories)\\.[jt]sx?$",
          "(^|/)setupTests\\.[jt]s$", "(^|/)App\\.vue$", configFiles,
          ...notOrphans,
        ],
      },
      to: {},
    },
    {
      name: "not-to-unresolvable",
      comment: "This import resolves to nothing.",
      severity: "error",
      from: {},
      to: { couldNotResolve: true },
    },
    {
      name: "not-to-dev-dependency",
      comment: "Shipped code imports a devDependency: move it to dependencies.",
      severity: "error",
      from: { path: `^${inSrc}`, pathNot: ["\\.(test|spec|stories)\\.[jt]sx?$", "\\.d\\.ts$", configFiles] },
      to: {
        dependencyTypes: ["npm-dev"],
        dependencyTypesNot: ["type-only", "triple-slash-type-reference"],
      },
    },
  ],
  options: {
    includeOnly: [`^${inSrc}`, "^node_modules/"],
    doNotFollow: { path: "node_modules" },
    exclude: skipDirs.length ? { path: ownSkipDirs } : undefined,
    tsPreCompilationDeps: true,
    tsConfig: tsConfig ? { fileName: tsConfig } : undefined,
    enhancedResolveOptions: {
      extensions: [".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".json"],
      exportsFields: ["exports"],
      conditionNames: ["import", "require", "node", "default", "types"],
      mainFields: ["module", "main", "types", "typings"],
    },
    skipAnalysisNotInRules: true,
  },
};
