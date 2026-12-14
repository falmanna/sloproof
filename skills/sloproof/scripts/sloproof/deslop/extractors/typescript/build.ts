import path from "node:path";
import ts from "typescript";
import { type Item, type ItemId, type Model, type NodeId, PACKAGE, type Wrapper } from "./model.ts";
import { lineOf, linesOf, type Project, sourcePath } from "./program.ts";

type FunctionLike =
	ts.FunctionDeclaration | ts.MethodDeclaration | ts.AccessorDeclaration | ts.ArrowFunction | ts.FunctionExpression;

/**
 * Reads the model from the program. A reference is an identifier in code that names an item,
 * outside import and export declarations; in a .vue file an import counts as a use too, since the
 * template that uses it is not read.
 */
export function buildModel(project: Project): Model {
	const model: Model = {
		nodes: [{ display: project.src, kind: "package" }],
		files: [],
		items: [],
		references: [],
		wrappers: new Map(),
	};
	const { checker } = project;
	const modules = new Map<string, NodeId>();
	const folders = new Map<string, NodeId>([[project.src, PACKAGE]]);
	const folder = (dir: string): NodeId => {
		const known = folders.get(dir);
		if (known !== undefined) return known;
		const parent = folder(path.posix.dirname(dir));
		model.nodes.push({ display: dir, kind: "module", parent });
		folders.set(dir, model.nodes.length - 1);
		return model.nodes.length - 1;
	};
	for (const sf of project.files) {
		const file = path.relative(project.root, sourcePath(sf.fileName)).split(path.sep).join("/");
		const dir = path.posix.dirname(file);
		let module = folder(dir);
		if (!/^index\.([cm]?[jt]sx?|vue)$/.test(path.posix.basename(file))) {
			model.nodes.push({ display: file, kind: "module", parent: module });
			module = model.nodes.length - 1;
		}
		modules.set(sf.fileName, module);
		model.files.push({ path: file, module, lines: linesOf(sf.fileName) });
	}

	const itemOf = new Map<ts.Node, ItemId>();
	const bodies = new Map<ItemId, FunctionLike>();
	const constructors = new Map<ItemId, ItemId>();
	const components = new Map<string, ItemId>();
	const add = (node: ts.Node, item: Item, body?: FunctionLike): ItemId => {
		const sf = node.getSourceFile();
		item.file = path.relative(project.root, sourcePath(sf.fileName)).split(path.sep).join("/");
		item.line = ts.isSourceFile(node) ? 1 : lineOf(project, node);
		model.items.push(item);
		const id = model.items.length - 1;
		itemOf.set(node, id);
		if (body) bodies.set(id, body);
		return id;
	};
	for (const sf of project.files) {
		const owner = modules.get(sf.fileName) ?? PACKAGE;
		if (project.scripts.has(sf.fileName)) {
			const name = path.basename(sourcePath(sf.fileName), ".vue");
			const component = add(sf, { name, owner, kind: "type", takesSelf: false });
			components.set(sf.fileName, component);
			for (const statement of sf.statements) declare(statement, owner, { item: component, name });
		} else {
			for (const statement of sf.statements) declare(statement, owner);
		}
	}

	/** An overload's signature: the function is its implementation, which holds the body. */
	function overload(node: ts.FunctionDeclaration | ts.MethodDeclaration): boolean {
		const declarations = (node.name && checker.getSymbolAtLocation(node.name)?.declarations) || [];
		return !node.body && declarations.some((d) => (ts.isFunctionDeclaration(d) || ts.isMethodDeclaration(d)) && !!d.body);
	}

	/** The items `statement` defines, as top-level items or as members of a component. */
	function declare(statement: ts.Statement, owner: NodeId, component?: { item: ItemId; name: string }): void {
		const member = (node: ts.Node, name: string, body?: FunctionLike): void => {
			if (!component) {
				add(node, { name, owner, kind: body ? "function" : "constant", takesSelf: false }, body);
				return;
			}
			const kind = body ? "function" : "field";
			add(node, { name: `${component.name}.${name}`, owner, kind, parent: component.item, takesSelf: !!body }, body);
		};
		if (ts.isFunctionDeclaration(statement) && statement.name) {
			if (overload(statement)) return;
			member(statement, statement.name.text, statement);
		} else if (ts.isVariableStatement(statement)) {
			for (const variable of statement.declarationList.declarations) {
				if (ts.isIdentifier(variable.name)) {
					member(variable, variable.name.text, callable(variable.initializer));
				} else {
					for (const element of bindings(variable.name)) member(element, element.name.getText());
				}
			}
		} else if (ts.isExportAssignment(statement)) {
			member(statement, "default");
		} else if (ts.isClassDeclaration(statement) && statement.name) {
			declareClass(statement, statement.name.text, owner);
		} else if ((ts.isInterfaceDeclaration(statement) || ts.isTypeAliasDeclaration(statement)) && !component) {
			const type = add(statement, { name: statement.name.text, owner, kind: "type", takesSelf: false });
			if (ts.isInterfaceDeclaration(statement)) {
				for (const m of statement.members) {
					if (!m.name) continue;
					const kind = ts.isMethodSignature(m) ? "function" : "field";
					add(m, { name: `${statement.name.text}.${m.name.getText()}`, owner, kind, parent: type, takesSelf: false });
				}
			}
		} else if (ts.isEnumDeclaration(statement)) {
			const type = add(statement, { name: statement.name.text, owner, kind: "type", takesSelf: false });
			for (const m of statement.members) {
				add(m, {
					name: `${statement.name.text}.${m.name.getText()}`,
					owner,
					kind: "variant",
					parent: type,
					takesSelf: false,
				});
			}
		}
	}

	function declareClass(node: ts.ClassDeclaration, name: string, owner: NodeId): void {
		const type = add(node, { name, owner, kind: "type", takesSelf: false });
		const member = (
			m: ts.Node,
			memberName: string,
			kind: Item["kind"],
			takesSelf: boolean,
			body?: FunctionLike,
		): ItemId => add(m, { name: `${name}.${memberName}`, owner, kind, parent: type, takesSelf }, body);
		for (const m of node.members) {
			const own = !(ts.canHaveModifiers(m) && ts.getModifiers(m)?.some((x) => x.kind === ts.SyntaxKind.StaticKeyword));
			if (ts.isPropertyDeclaration(m)) {
				const body = callable(m.initializer);
				member(m, m.name.getText(), body ? "function" : own ? "field" : "constant", own && !!body, body);
			} else if (ts.isMethodDeclaration(m) || ts.isGetAccessor(m) || ts.isSetAccessor(m)) {
				if (ts.isMethodDeclaration(m) && overload(m)) continue;
				member(m, m.name.getText(), "function", own, m.body ? m : undefined);
			} else if (ts.isConstructorDeclaration(m)) {
				constructors.set(type, member(m, "constructor", "function", false));
				for (const p of m.parameters) {
					if (ts.isParameterPropertyDeclaration(p, m)) member(p, p.name.getText(), "field", false);
				}
			}
		}
	}

	// A default import of a .vue file names its component, which has no declaration of its own.
	const vueDefaults = new Map<ts.Symbol, ItemId>();
	for (const sf of project.files) {
		for (const statement of sf.statements) {
			if (!ts.isImportDeclaration(statement) || !statement.importClause?.name) continue;
			const target = checker.getSymbolAtLocation(statement.moduleSpecifier)?.valueDeclaration;
			const component = target && ts.isSourceFile(target) ? components.get(target.fileName) : undefined;
			const local = checker.getSymbolAtLocation(statement.importClause.name);
			if (component !== undefined && local) vueDefaults.set(local, component);
		}
	}

	const itemAt = (identifier: ts.Node): ItemId | undefined => {
		const parent = identifier.parent;
		let symbol =
			ts.isShorthandPropertyAssignment(parent) && parent.name === identifier
				? checker.getShorthandAssignmentValueSymbol(parent)
				: checker.getSymbolAtLocation(identifier);
		if (!symbol) return undefined;
		const component = vueDefaults.get(symbol);
		if (component !== undefined) return component;
		if (symbol.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
		for (const declaration of symbol.declarations ?? []) {
			const item = itemOf.get(declaration);
			if (item !== undefined) return item;
		}
		return undefined;
	};

	const holderOf = (node: ts.Node): ItemId | undefined => {
		for (let at = node.parent; at; at = at.parent) {
			const item = itemOf.get(at);
			if (item !== undefined) return item;
		}
		return undefined;
	};

	for (const sf of project.files) {
		const from = modules.get(sf.fileName) ?? PACKAGE;
		const vue = project.scripts.has(sf.fileName);
		const file = path.relative(project.root, sourcePath(sf.fileName)).split(path.sep).join("/");
		const refer = (node: ts.Node, item: ItemId, copies: boolean): void => {
			model.references.push({ file, line: lineOf(project, node), from, holder: holderOf(node), item, copies });
		};
		const visit = (node: ts.Node): void => {
			if (!vue && (ts.isImportDeclaration(node) || ts.isExportDeclaration(node))) return;
			if (ts.isIdentifier(node) || ts.isPrivateIdentifier(node)) {
				const item = declaresItem(node) ? undefined : itemAt(node);
				if (item !== undefined) refer(node, item, onlyReads(node));
			} else if (ts.isNewExpression(node)) {
				const type = itemAt(node.expression);
				const constructor = type === undefined ? undefined : constructors.get(type);
				if (constructor !== undefined) refer(node, constructor, false);
			}
			ts.forEachChild(node, visit);
		};
		visit(sf);
	}

	function declaresItem(identifier: ts.Node): boolean {
		const parent = identifier.parent;
		return "name" in parent && parent.name === identifier && itemOf.has(parent);
	}

	/** Whether the code at `identifier` only reads the value it names. */
	function onlyReads(identifier: ts.Node): boolean {
		const parent = identifier.parent;
		if (ts.isBindingElement(parent) || ts.isShorthandPropertyAssignment(parent))
			return plain(checker.getTypeAtLocation(identifier));
		let result: ts.Node = ts.isPropertyAccessExpression(parent) && parent.name === identifier ? parent : identifier;
		if (ts.isCallExpression(result.parent) && result.parent.expression === result) result = result.parent;
		const outer = unwrapped(result);
		if (written(outer)) return false;
		return plain(checker.getTypeAtLocation(result)) || tested(outer);
	}

	for (const [item, body] of bodies) {
		const wrapper = forwarder(body);
		if (wrapper && !reaches(model.wrappers, wrapper.target, item)) model.wrappers.set(item, wrapper);
	}
	for (const [item, body] of bodies) {
		if (model.wrappers.has(item)) continue;
		const wrapper = accessor(item, body);
		if (wrapper) model.wrappers.set(item, wrapper);
	}

	/** A body that only calls one function of the workspace, each argument one of its parameters or `this`, in any order, as in deslop-please. */
	function forwarder(fn: FunctionLike): Extract<Wrapper, { kind: "forwarder" }> | undefined {
		const call = onlyExpression(fn);
		if (!call || !ts.isCallExpression(call)) return undefined;
		const own = fn.parameters.filter((p) => ts.isIdentifier(p.name)).map((p) => checker.getSymbolAtLocation(p.name));
		const passes = (argument: ts.Expression): boolean => {
			const value = ts.isSpreadElement(argument) ? argument.expression : argument;
			if (value.kind === ts.SyntaxKind.ThisKeyword) return true;
			const symbol = ts.isIdentifier(value) ? checker.getSymbolAtLocation(value) : undefined;
			return !!symbol && own.includes(symbol);
		};
		if (!call.arguments.every(passes)) return undefined;
		const callee = call.expression;
		const target = itemAt(ts.isPropertyAccessExpression(callee) ? callee.name : callee);
		if (target === undefined || model.items[target]?.kind !== "function") return undefined;
		if (!ts.isPropertyAccessExpression(callee)) return { kind: "forwarder", target, fields: [] };
		const fields: ItemId[] = [];
		let receiver: ts.Expression = callee.expression;
		while (ts.isPropertyAccessExpression(receiver)) {
			const field = itemAt(receiver.name);
			if (field === undefined || model.items[field]?.kind !== "field") return undefined;
			fields.unshift(field);
			receiver = receiver.expression;
		}
		const fromThis = receiver.kind === ts.SyntaxKind.ThisKeyword;
		const fromParameter = ts.isIdentifier(receiver) && own.includes(checker.getSymbolAtLocation(receiver));
		if (!fromThis && !(fromParameter && fields.length === 0)) return undefined;
		return { kind: "forwarder", target, fields };
	}

	/** A method that only hands out one field of `this`, or only overwrites one with its parameter. */
	function accessor(item: ItemId, fn: FunctionLike): Wrapper | undefined {
		const owner = model.items[item]?.parent;
		if (owner === undefined || !model.items[item]?.takesSelf || !fn.body || !ts.isBlock(fn.body)) return undefined;
		const [only, ...rest] = fn.body.statements;
		if (!only || rest.length) return undefined;
		const ownField = (e: ts.Expression | undefined): ItemId | undefined => {
			if (!e || !ts.isPropertyAccessExpression(e) || e.expression.kind !== ts.SyntaxKind.ThisKeyword) return undefined;
			const field = itemAt(e.name);
			return field !== undefined && model.items[field]?.kind === "field" && model.items[field]?.parent === owner
				? field
				: undefined;
		};
		if (ts.isReturnStatement(only) && fn.parameters.length === 0) {
			const field = ownField(only.expression);
			if (field === undefined || !only.expression) return undefined;
			return plain(checker.getTypeAtLocation(only.expression))
				? { kind: "accessor", lent: [], copied: [field] }
				: { kind: "accessor", lent: [field], copied: [] };
		}
		const [parameter] = fn.parameters;
		if (ts.isExpressionStatement(only) && fn.parameters.length === 1 && parameter) {
			const e = only.expression;
			if (!ts.isBinaryExpression(e) || e.operatorToken.kind !== ts.SyntaxKind.EqualsToken) return undefined;
			const field = ownField(e.left);
			const fromParameter =
				ts.isIdentifier(e.right) &&
				checker.getSymbolAtLocation(e.right) === checker.getSymbolAtLocation(parameter.name);
			return field !== undefined && fromParameter ? { kind: "accessor", lent: [field], copied: [] } : undefined;
		}
		return undefined;
	}

	return model;
}

function callable(initializer: ts.Expression | undefined): FunctionLike | undefined {
	return initializer && (ts.isArrowFunction(initializer) || ts.isFunctionExpression(initializer))
		? initializer
		: undefined;
}

function bindings(pattern: ts.BindingPattern): ts.BindingElement[] {
	return pattern.elements.flatMap((element) => {
		if (ts.isOmittedExpression(element)) return [];
		return ts.isIdentifier(element.name) ? [element] : bindings(element.name);
	});
}

/** The one expression a function's body evaluates, through `return`, `await` and parentheses. */
function onlyExpression(fn: FunctionLike): ts.Expression | undefined {
	let expression: ts.Expression | undefined;
	if (fn.body && ts.isBlock(fn.body)) {
		const [only, ...rest] = fn.body.statements;
		if (!only || rest.length) return undefined;
		expression = ts.isReturnStatement(only)
			? only.expression
			: ts.isExpressionStatement(only)
				? only.expression
				: undefined;
	} else if (fn.body) {
		expression = fn.body;
	}
	while (expression && (ts.isAwaitExpression(expression) || ts.isParenthesizedExpression(expression)))
		expression = expression.expression;
	return expression;
}

/** Whether following forwarders from `start` reaches `item`, which would make a loop. */
function reaches(wrappers: Map<ItemId, Wrapper>, start: ItemId, item: ItemId): boolean {
	for (let at: ItemId | undefined = start, steps = 0; at !== undefined && steps <= wrappers.size; steps++) {
		if (at === item) return true;
		const next = wrappers.get(at);
		at = next?.kind === "forwarder" ? next.target : undefined;
	}
	return false;
}

function unwrapped(node: ts.Node): ts.Node {
	let at = node;
	while (ts.isParenthesizedExpression(at.parent) || ts.isNonNullExpression(at.parent) || ts.isAsExpression(at.parent))
		at = at.parent;
	return at;
}

function written(node: ts.Node): boolean {
	const parent = node.parent;
	if (ts.isBinaryExpression(parent)) {
		const kind = parent.operatorToken.kind;
		return parent.left === node && kind >= ts.SyntaxKind.FirstAssignment && kind <= ts.SyntaxKind.LastAssignment;
	}
	if (ts.isPrefixUnaryExpression(parent) || ts.isPostfixUnaryExpression(parent)) {
		return parent.operator === ts.SyntaxKind.PlusPlusToken || parent.operator === ts.SyntaxKind.MinusMinusToken;
	}
	return ts.isDeleteExpression(parent);
}

/** A reference only tested, never reached into: compared, negated, or a condition. */
function tested(node: ts.Node): boolean {
	const parent = node.parent;
	if (ts.isBinaryExpression(parent)) {
		const kind = parent.operatorToken.kind;
		return (
			(kind >= ts.SyntaxKind.LessThanToken && kind <= ts.SyntaxKind.ExclamationEqualsEqualsToken) ||
			kind === ts.SyntaxKind.InstanceOfKeyword
		);
	}
	if (ts.isPrefixUnaryExpression(parent)) return parent.operator === ts.SyntaxKind.ExclamationToken;
	if (ts.isTypeOfExpression(parent)) return true;
	if (ts.isIfStatement(parent) || ts.isWhileStatement(parent)) return parent.expression === node;
	return ts.isConditionalExpression(parent) && parent.condition === node;
}

function plain(type: ts.Type): boolean {
	const primitive =
		ts.TypeFlags.StringLike |
		ts.TypeFlags.NumberLike |
		ts.TypeFlags.BooleanLike |
		ts.TypeFlags.BigIntLike |
		ts.TypeFlags.EnumLike |
		ts.TypeFlags.ESSymbolLike |
		ts.TypeFlags.Null |
		ts.TypeFlags.Undefined |
		ts.TypeFlags.Void;
	return (type.isUnion() ? type.types : [type]).every((t) => (t.flags & primitive) !== 0);
}
