// The complexity check's own ESLint config: only the size rules, with the limits the check passes
// in SLOPROOF_COMPLEXITY. It is copied beside the pinned parsers before each run.
import typescript from "@typescript-eslint/parser";
import vue from "vue-eslint-parser";

const limits = JSON.parse(process.env.SLOPROOF_COMPLEXITY);
const rules = {
  complexity: ["error", limits["max-complexity"]],
  "max-params": ["error", limits["max-params"]],
  "max-statements": ["error", limits["max-statements"]],
};
const jsx = { ecmaFeatures: { jsx: true } };

export default [
  {
    files: ["**/*.{ts,tsx,mts,cts}"],
    languageOptions: { parser: typescript, parserOptions: jsx },
    rules,
  },
  { files: ["**/*.{js,jsx,mjs,cjs}"], languageOptions: { parserOptions: jsx }, rules },
  {
    files: ["**/*.vue"],
    languageOptions: { parser: vue, parserOptions: { parser: typescript, ...jsx } },
    rules,
  },
];
