/**
 * The plain model the graph is built from: the hierarchy of modules, the files, the items they
 * define and what each is written for, every reference from code to an item, and the functions
 * that only wrap others.
 *
 * The source root (`src/`) is the package. Each directory is a module, and so is each file in it, as the directory's
 * child; a directory's `index.ts` or `index.vue` is the directory's own file.
 */

export type NodeId = number;
export type ItemId = number;

export interface TreeNode {
	/** `src/ai/core` for a directory, `src/ai/core/evidence.ts` for a file. */
	display: string;
	kind: "package" | "module";
	parent?: NodeId;
}

export interface SourceFile {
	/** Relative to the extension's directory: `src/ai/core/evidence.ts`. */
	path: string;
	module: NodeId;
	lines: number;
}

/**
 * A type (class, interface, type alias, enum, or a .vue component), a function, a field, an enum
 * member, or a constant. A class's or component's members are written for it: their `parent`.
 */
export interface Item {
	/** `EvidenceRegistry`, `EvidenceRegistry.add`, `createGuardAgent`. */
	name: string;
	/** The module it is written in. */
	owner: NodeId;
	kind: "type" | "function" | "field" | "variant" | "constant";
	parent?: ItemId;
	/** A method that works on its type's state through `this`. */
	takesSelf: boolean;
	/** Where it is defined. */
	file?: string;
	line?: number;
}

export interface Reference {
	file: string;
	line: number;
	/** The module it is written in. */
	from: NodeId;
	/** The innermost item whose definition holds it; none in a module's top-level code. */
	holder?: ItemId;
	item: ItemId;
	/**
	 * For a field: the code only reads its value. It reads a primitive, or tests a reference
	 * without reaching into it; it neither writes the field nor reaches into it. For a call of an
	 * accessor: the code reads so what it lends.
	 */
	copies: boolean;
}

/** A function that adds nothing of its own. */
export type Wrapper =
	/** Calls `target` and nothing else, passing its parameters on; `fields` of `this` it calls on. */
	| { kind: "forwarder"; target: ItemId; fields: ItemId[] }
	/**
	 * Hands out or overwrites fields of `this`, computing nothing: `lent` are those it hands out by
	 * reference or overwrites, `copied` those whose values it only hands out.
	 */
	| { kind: "accessor"; lent: ItemId[]; copied: ItemId[] };

export interface Model {
	nodes: TreeNode[];
	files: SourceFile[];
	items: Item[];
	references: Reference[];
	wrappers: Map<ItemId, Wrapper>;
}

export const PACKAGE: NodeId = 0;
