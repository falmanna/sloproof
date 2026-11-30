/**
 * Describes a TypeScript or Vue app for the deslop rules: writes the model (see the Python
 * `deslop/model.py`) as JSON.
 *
 * usage: extract.ts <app dir> <source root> <tsconfig> <output.json>
 */

import fs from "node:fs";
import { buildModel } from "./build.ts";
import { loadProject } from "./program.ts";

const [root, source, tsconfig, output] = process.argv.slice(2);
if (!root || !source || !tsconfig || !output) {
	process.stderr.write("usage: extract.ts <app dir> <source root> <tsconfig> <output.json>\n");
	process.exit(2);
}
const model = buildModel(loadProject(root, source, tsconfig));
const { wrappers, ...rest } = model;
fs.writeFileSync(output, JSON.stringify({ ...rest, wrappers: [...wrappers].map(([item, w]) => ({ item, ...w })) }));
