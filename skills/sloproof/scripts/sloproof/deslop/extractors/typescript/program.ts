import fs from "node:fs";
import path from "node:path";
import ts from "typescript";
import { parse as parseSfc } from "@vue/compiler-sfc";

/** A .vue file's script blocks as one TypeScript text, and where each block starts in the file. */
interface Script {
	text: string;
	/** For each block: the text's 0-based line it starts on, and the file's. */
	blocks: { at: number; line: number }[];
}

export interface Project {
	/** The app's directory: paths are relative to it. */
	root: string;
	/** The source root inside it, the package: `src`. */
	src: string;
	checker: ts.TypeChecker;
	/** The source files under `src/`, a .vue file by its script, declaration files left out. */
	files: ts.SourceFile[];
	scripts: Map<string, Script>;
}

/** The TypeScript program over `source` (`src`), by `tsconfig`, with each .vue file's script as a file of its own. */
export function loadProject(root: string, source: string, tsconfig: string): Project {
	// TypeScript names files with forward slashes on every platform; so does everything here.
	const src = slash(path.join(root, source));
	const config = ts.getParsedCommandLineOfConfigFile(
		path.join(root, tsconfig),
		{},
		{ ...ts.sys, onUnRecoverableConfigFileDiagnostic: () => {} },
	);
	if (!config) throw new Error(`${root}/${tsconfig}: cannot be read`);
	const scripts = new Map<string, Script>();
	for (const file of walk(src).filter((f) => f.endsWith(".vue"))) {
		scripts.set(`${file}.ts`, vueScript(file));
	}
	// Only names written in src/ are resolved; leaving out other packages' types keeps a run quick.
	const options = { ...config.options, noResolve: true, types: [] };
	const host = ts.createCompilerHost(options);
	const getSourceFile = host.getSourceFile.bind(host);
	host.fileExists = (f) => scripts.has(f) || ts.sys.fileExists(f);
	host.readFile = (f) => scripts.get(f)?.text ?? ts.sys.readFile(f);
	host.getSourceFile = (f, language) => {
		const script = scripts.get(f);
		return script ? ts.createSourceFile(f, script.text, language, true, ts.ScriptKind.TS) : getSourceFile(f, language);
	};
	host.resolveModuleNameLiterals = (literals, containingFile, redirected, options) =>
		literals.map(({ text }) => {
			if (text.startsWith(".") && text.endsWith(".vue")) {
				const resolvedFileName = slash(`${path.resolve(path.dirname(sourcePath(containingFile)), text)}.ts`);
				return { resolvedModule: { resolvedFileName, extension: ts.Extension.Ts, isExternalLibraryImport: false } };
			}
			return ts.resolveModuleName(text, containingFile, options, host, undefined, redirected);
		});
	const program = ts.createProgram({
		rootNames: [...config.fileNames, ...walk(src).filter((f) => /\.[cm]?[jt]sx?$/.test(f)), ...scripts.keys()],
		options,
		host,
	});
	const files = program
		.getSourceFiles()
		.filter((sf) => !sf.isDeclarationFile && sourcePath(sf.fileName).startsWith(`${src}/`) && !test(sf.fileName))
		.sort((a, b) => a.fileName.localeCompare(b.fileName));
	return { root, src: source, checker: program.getTypeChecker(), files, scripts };
}

/** The file a program's file stands for: a .vue file for its script. */
export function sourcePath(fileName: string): string {
	return fileName.endsWith(".vue.ts") ? fileName.slice(0, -".ts".length) : fileName;
}

/** The 1-based line `node` starts on in the file a reader opens. */
export function lineOf(project: Project, node: ts.Node): number {
	const sf = node.getSourceFile();
	const { line } = sf.getLineAndCharacterOfPosition(node.getStart(sf));
	const script = project.scripts.get(sf.fileName);
	if (!script) return line + 1;
	const block = script.blocks.findLast((b) => b.at <= line) ?? script.blocks[0];
	return block ? line - block.at + block.line + 1 : line + 1;
}

/** Every line of the file a reader opens, blank and comment lines too. */
export function linesOf(fileName: string): number {
	const text = fs.readFileSync(sourcePath(fileName), "utf8");
	return text.split("\n").length - (text.endsWith("\n") ? 1 : 0);
}

/** A test, which every stack's extractor leaves out: under a `test`, `tests` or `__tests__` directory, or `*.test.*` or `*.spec.*`. */
function test(file: string): boolean {
	return /\/(?:tests?|__tests__)\//.test(file) || /\.(?:test|spec)\.[^/]+$/.test(file);
}

function slash(file: string): string {
	return file.replaceAll("\\", "/");
}

function walk(dir: string): string[] {
	return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
		if (entry.name === "node_modules" || entry.name.startsWith(".")) return [];
		const full = `${dir}/${entry.name}`;
		return entry.isDirectory() ? walk(full) : [full];
	});
}

function vueScript(file: string): Script {
	const { descriptor } = parseSfc(fs.readFileSync(file, "utf8"), { filename: file });
	let text = "";
	const blocks: Script["blocks"] = [];
	for (const block of [descriptor.script, descriptor.scriptSetup]) {
		if (!block) continue;
		blocks.push({ at: text.split("\n").length - 1, line: block.loc.start.line - 1 });
		text += `${block.content}\n`;
	}
	return { text, blocks };
}
