/// Describes a Dart or Flutter app for the deslop rules: writes the model (see the Python
/// `deslop/model.py`) as JSON, from the Dart analyzer's resolved code.
///
/// usage: dart extract.dart <app dir> <source root> <output.json>
library;

import 'dart:convert';
import 'dart:io';

import 'package:analyzer/dart/analysis/analysis_context_collection.dart';
import 'package:analyzer/dart/analysis/results.dart';
import 'package:analyzer/dart/ast/ast.dart';
import 'package:analyzer/dart/ast/token.dart';
import 'package:analyzer/dart/ast/visitor.dart';
import 'package:analyzer/dart/element/element.dart';
import 'package:analyzer/dart/element/type.dart';
import 'package:path/path.dart' as p;

/// Generated files: neither checked nor counted.
final _generated = RegExp(r'\.(g|freezed|gr|config|mocks|gen)\.dart$');

Future<void> main(List<String> args) async {
  if (args.length != 3) {
    stderr.writeln('usage: extract.dart <app dir> <source root> <output.json>');
    exit(2);
  }
  final root = p.normalize(p.absolute(args[0]));
  final source = args[1];
  final collection = AnalysisContextCollection(includedPaths: [p.join(root, source)]);
  final units = <ResolvedUnitResult>[];
  for (final context in collection.contexts) {
    final files = context.contextRoot.analyzedFiles().where((f) => f.endsWith('.dart') && !_generated.hasMatch(f)).toList()..sort();
    for (final file in files) {
      final result = await context.currentSession.getResolvedUnit(file);
      if (result is ResolvedUnitResult) units.add(result);
    }
  }
  final model = Model(root, source)..read(units);
  File(args[2]).writeAsStringSync(jsonEncode(model.toJson()));
}

class Model {
  Model(this.root, this.source);

  final String root;
  final String source;
  final nodes = <Map<String, Object?>>[];
  final folders = <String, int>{};
  final files = <Map<String, Object?>>[];
  final items = <Map<String, Object?>>[];
  final itemOf = <Element, int>{};
  final references = <Map<String, Object?>>[];
  final wrappers = <int, Map<String, Object?>>{};

  Map<String, Object?> toJson() => {
    'nodes': nodes,
    'files': files,
    'items': items,
    'references': references,
    'wrappers': wrappers.values.toList(),
  };

  String relative(String path) => p.posix.joinAll(p.split(p.relative(path, from: root)));

  int folder(String dir) {
    final known = folders[dir];
    if (known != null) return known;
    final parent = folder(p.posix.dirname(dir));
    nodes.add({'display': dir, 'kind': 'module', 'parent': parent});
    return folders[dir] = nodes.length - 1;
  }

  void read(List<ResolvedUnitResult> units) {
    nodes.add({'display': source, 'kind': 'package'});
    folders[source] = 0;
    final modules = <ResolvedUnitResult, int>{};
    for (final unit in units) {
      final file = relative(unit.path);
      nodes.add({'display': file, 'kind': 'module', 'parent': folder(p.posix.dirname(file))});
      modules[unit] = nodes.length - 1;
      files.add({'path': file, 'module': nodes.length - 1, 'lines': unit.lineInfo.lineCount - (unit.content.endsWith('\n') ? 1 : 0)});
    }
    for (final unit in units) {
      declare(unit, modules[unit]!);
    }
    for (final unit in units) {
      unit.unit.accept(_Uses(this, unit, modules[unit]!));
    }
    final bodies = <int, FunctionBody>{};
    final parameters = <int, List<Element?>>{};
    for (final unit in units) {
      for (final node in _declarations(unit.unit)) {
        final item = itemOf[_element(node)];
        final body = node is MethodDeclaration ? node.body : node is FunctionDeclaration ? node.functionExpression.body : null;
        final params = node is MethodDeclaration ? node.parameters : node is FunctionDeclaration ? node.functionExpression.parameters : null;
        if (item == null || body == null) continue;
        bodies[item] = body;
        parameters[item] = [for (final param in params?.parameters ?? <FormalParameter>[]) param.declaredFragment?.element];
      }
    }
    for (final entry in bodies.entries) {
      final wrapper = forwarder(entry.key, entry.value, parameters[entry.key]!);
      if (wrapper != null && !reaches(wrapper['target'] as int, entry.key)) wrappers[entry.key] = wrapper;
    }
    for (final entry in bodies.entries) {
      if (wrappers.containsKey(entry.key)) continue;
      final wrapper = accessor(entry.key, entry.value, parameters[entry.key]!);
      if (wrapper != null) wrappers[entry.key] = wrapper;
    }
  }

  int add(Element element, String name, int owner, String kind, String file, int line, {int? parent, bool takesSelf = false}) {
    items.add({'name': name, 'owner': owner, 'kind': kind, 'parent': parent, 'takesSelf': takesSelf, 'file': file, 'line': line});
    return itemOf[element.baseElement] = items.length - 1;
  }

  /// The items a file defines: types with their members, free functions and variables.
  void declare(ResolvedUnitResult unit, int owner) {
    final library = unit.unit.declaredFragment;
    if (library == null) return;
    final file = relative(unit.path);
    int line(Fragment fragment) => unit.lineInfo.getLocation(fragment.nameOffset ?? fragment.offset).lineNumber;
    final types = <InstanceFragment>[...library.classes, ...library.mixins, ...library.enums, ...library.extensions, ...library.extensionTypes];
    for (final type in types) {
      final name = type.name ?? 'extension';
      final id = add(type.element, name, owner, 'type', file, line(type));
      void member(Fragment fragment, String kind, bool self) {
        add(fragment.element, '$name.${fragment.name ?? 'new'}', owner, kind, file, line(fragment), parent: id, takesSelf: self);
      }
      for (final field in type.fields) {
        final element = field.element;
        if (element.isOriginGetterSetter || element.isOriginEnumValues) continue;
        member(field, element.isEnumConstant ? 'variant' : element.isStatic ? 'constant' : 'field', false);
      }
      for (final accessor in [...type.getters, ...type.setters]) {
        if (!accessor.element.isOriginDeclaration) continue;
        if (accessor is SetterFragment && type.getters.any((g) => g.name == accessor.name && g.element.isOriginDeclaration)) continue;
        member(accessor, 'function', !accessor.element.isStatic);
      }
      for (final method in type.methods) {
        member(method, 'function', !method.element.isStatic);
      }
      if (type is InterfaceFragment) {
        for (final constructor in type.constructors) {
          if (constructor.element.isOriginDeclaration) member(constructor, 'function', false);
        }
      }
    }
    for (final alias in library.typeAliases) {
      add(alias.element, alias.name ?? 'typedef', owner, 'type', file, line(alias));
    }
    for (final function in library.functions) {
      add(function.element, function.name ?? 'function', owner, 'function', file, line(function));
    }
    for (final variable in library.topLevelVariables) {
      if (!variable.element.isOriginGetterSetter) add(variable.element, variable.name ?? 'variable', owner, 'constant', file, line(variable));
    }
    for (final accessor in [...library.getters, ...library.setters]) {
      if (accessor.element.isOriginDeclaration) add(accessor.element, accessor.name ?? 'accessor', owner, 'function', file, line(accessor));
    }
  }

  /// The item an element names: a field for its implicit getter or setter.
  int? item(Element? element) {
    if (element == null) return null;
    var base = element.baseElement;
    if (base is PropertyAccessorElement && base.isOriginVariable) base = base.variable.baseElement;
    return itemOf[base];
  }

  /// A body that only calls one function of the app, passing on each of its parameters.
  Map<String, Object?>? forwarder(int item, FunctionBody body, List<Element?> parameters) {
    final call = _onlyExpression(body);
    if (call is! MethodInvocation || parameters.any((e) => e == null)) return null;
    final passed = <Element?>[];
    for (final argument in call.argumentList.arguments) {
      final Object value = argument is NamedArgument ? argument.argumentExpression : argument;
      if (value is! SimpleIdentifier) return null;
      passed.add(value.element?.baseElement);
    }
    if (passed.length != parameters.length || passed.toSet().length != passed.length) return null;
    if (!passed.every((e) => parameters.any((own) => own?.baseElement == e))) return null;
    final target = this.item(call.methodName.element);
    if (target == null || items[target]['kind'] != 'function') return null;
    final fields = <int>[];
    var receiver = call.target;
    if (receiver == null) return {'item': item, 'kind': 'forwarder', 'target': target, 'fields': fields};
    while (true) {
      if (receiver is PropertyAccess) {
        final field = this.item(receiver.propertyName.element);
        if (field == null || items[field]['kind'] != 'field') return null;
        fields.insert(0, field);
        receiver = receiver.target;
      } else if (receiver is PrefixedIdentifier) {
        final field = this.item(receiver.identifier.element);
        if (field == null || items[field]['kind'] != 'field') return null;
        fields.insert(0, field);
        receiver = receiver.prefix;
      } else if (receiver is ThisExpression) {
        return {'item': item, 'kind': 'forwarder', 'target': target, 'fields': fields};
      } else if (receiver is SimpleIdentifier) {
        final field = this.item(receiver.element);
        if (field != null && items[field]['kind'] == 'field') {
          fields.insert(0, field);
          return {'item': item, 'kind': 'forwarder', 'target': target, 'fields': fields};
        }
        final named = receiver.element?.baseElement;
        final own = parameters.any((e) => e?.baseElement == named);
        return own && fields.isEmpty ? {'item': item, 'kind': 'forwarder', 'target': target, 'fields': fields} : null;
      } else {
        return null;
      }
    }
  }

  /// A method that only hands out one field of `this`, or only overwrites one with its parameter.
  Map<String, Object?>? accessor(int id, FunctionBody body, List<Element?> parameters) {
    final owner = items[id]['parent'];
    if (owner == null || items[id]['takesSelf'] != true) return null;
    int? ownField(Expression? expression) {
      final name = expression is PropertyAccess && expression.target is ThisExpression
          ? expression.propertyName
          : expression is SimpleIdentifier ? expression : null;
      final field = name == null ? null : this.item(name.element);
      return field != null && items[field]['kind'] == 'field' && items[field]['parent'] == owner ? field : null;
    }
    final only = _onlyStatement(body);
    if (only is ReturnStatement || (only is Expression && body is ExpressionFunctionBody && parameters.isEmpty)) {
      final expression = only is ReturnStatement ? only.expression : only as Expression;
      final field = ownField(expression);
      if (field == null || parameters.isNotEmpty) return null;
      return _plain(expression!.staticType)
          ? {'item': id, 'kind': 'accessor', 'lent': <int>[], 'copied': [field]}
          : {'item': id, 'kind': 'accessor', 'lent': [field], 'copied': <int>[]};
    }
    final expression = only is ExpressionStatement ? only.expression : only;
    if (expression is AssignmentExpression && parameters.length == 1 && expression.operator.type == TokenType.EQ) {
      final field = item(expression.writeElement);
      final right = expression.rightHandSide;
      final fromParameter = right is SimpleIdentifier && right.element?.baseElement == parameters[0]?.baseElement;
      if (field != null && items[field]['kind'] == 'field' && items[field]['parent'] == owner && fromParameter) {
        return {'item': id, 'kind': 'accessor', 'lent': [field], 'copied': <int>[]};
      }
    }
    return null;
  }

  bool reaches(int start, int item) {
    int? at = start;
    for (var steps = 0; at != null && steps <= wrappers.length; steps++) {
      if (at == item) return true;
      final next = wrappers[at];
      at = next != null && next['kind'] == 'forwarder' ? next['target'] as int : null;
    }
    return false;
  }
}

/// Every place code names an item: an identifier, a type, a constructor.
class _Uses extends RecursiveAstVisitor<void> {
  _Uses(this.model, this.unit, this.from) : file = model.relative(unit.path);

  final Model model;
  final ResolvedUnitResult unit;
  final int from;
  final String file;

  void refer(AstNode node, int? item, bool copies) {
    if (item == null) return;
    model.references.add({
      'file': file,
      'line': unit.lineInfo.getLocation(node.offset).lineNumber,
      'from': from,
      'holder': _holder(node),
      'item': item,
      'copies': copies,
    });
  }

  int? _holder(AstNode node) {
    for (AstNode? at = node.parent; at != null; at = at.parent) {
      final item = model.itemOf[_element(at)?.baseElement];
      if (item != null) return item;
    }
    return null;
  }

  @override
  void visitImportDirective(ImportDirective node) {}

  @override
  void visitExportDirective(ExportDirective node) {}

  @override
  void visitPartDirective(PartDirective node) {}

  @override
  void visitPartOfDirective(PartOfDirective node) {}

  @override
  void visitLibraryDirective(LibraryDirective node) {}

  @override
  void visitSimpleIdentifier(SimpleIdentifier node) {
    if (!node.inDeclarationContext()) refer(node, model.item(node.element), _onlyReads(node));
    super.visitSimpleIdentifier(node);
  }

  @override
  void visitAssignmentExpression(AssignmentExpression node) {
    final left = node.leftHandSide;
    final name = left is PropertyAccess ? left.propertyName : left is PrefixedIdentifier ? left.identifier : left;
    if (name is SimpleIdentifier && name.element == null) refer(name, model.item(node.writeElement), false);
    super.visitAssignmentExpression(node);
  }

  @override
  void visitNamedType(NamedType node) {
    refer(node, model.item(node.element), false);
    super.visitNamedType(node);
  }

  @override
  void visitConstructorName(ConstructorName node) {
    refer(node, model.item(node.element), false);
    super.visitConstructorName(node);
  }

  @override
  void visitSuperConstructorInvocation(SuperConstructorInvocation node) {
    refer(node, model.item(node.element), false);
    super.visitSuperConstructorInvocation(node);
  }

  /// Whether the code at `identifier` only reads the value it names: a primitive, or a
  /// reference only tested.
  bool _onlyReads(SimpleIdentifier identifier) {
    AstNode result = identifier;
    final parent = identifier.parent;
    if ((parent is PrefixedIdentifier && parent.identifier == identifier) ||
        (parent is PropertyAccess && parent.propertyName == identifier) ||
        (parent is MethodInvocation && parent.methodName == identifier)) {
      result = parent!;
    }
    while (result.parent is ParenthesizedExpression || (result.parent is PostfixExpression && (result.parent as PostfixExpression).operator.type == TokenType.BANG)) {
      result = result.parent!;
    }
    if (_written(result)) return false;
    return (result is Expression && _plain(result.staticType)) || _tested(result);
  }

  bool _written(AstNode node) {
    final parent = node.parent;
    if (parent is AssignmentExpression) return parent.leftHandSide == node;
    if (parent is PrefixExpression) return parent.operator.type == TokenType.PLUS_PLUS || parent.operator.type == TokenType.MINUS_MINUS;
    if (parent is PostfixExpression) return parent.operator.type == TokenType.PLUS_PLUS || parent.operator.type == TokenType.MINUS_MINUS;
    return false;
  }

  bool _tested(AstNode node) {
    final parent = node.parent;
    if (parent is BinaryExpression) {
      const comparisons = {TokenType.EQ_EQ, TokenType.BANG_EQ, TokenType.LT, TokenType.GT, TokenType.LT_EQ, TokenType.GT_EQ};
      return comparisons.contains(parent.operator.type);
    }
    if (parent is IsExpression) return parent.expression == node;
    if (parent is PrefixExpression) return parent.operator.type == TokenType.BANG;
    if (parent is IfStatement) return parent.expression == node;
    if (parent is WhileStatement) return parent.condition == node;
    if (parent is DoStatement) return parent.condition == node;
    return parent is ConditionalExpression && parent.condition == node;
  }
}

Element? _element(AstNode node) => node is Declaration ? node.declaredFragment?.element : null;

Iterable<AstNode> _declarations(CompilationUnit unit) sync* {
  final found = <AstNode>[];
  unit.accept(_Collect(found));
  yield* found;
}

class _Collect extends RecursiveAstVisitor<void> {
  _Collect(this.found);
  final List<AstNode> found;

  @override
  void visitMethodDeclaration(MethodDeclaration node) {
    found.add(node);
    super.visitMethodDeclaration(node);
  }

  @override
  void visitFunctionDeclaration(FunctionDeclaration node) {
    found.add(node);
    super.visitFunctionDeclaration(node);
  }
}

/// The one expression a function's body evaluates, through `return`, `await` and parentheses.
Expression? _onlyExpression(FunctionBody body) {
  final only = _onlyStatement(body);
  var expression = only is ReturnStatement ? only.expression : only is ExpressionStatement ? only.expression : only is Expression ? only : null;
  while (expression is AwaitExpression || expression is ParenthesizedExpression) {
    expression = expression is AwaitExpression ? expression.expression : (expression as ParenthesizedExpression).expression;
  }
  return expression;
}

AstNode? _onlyStatement(FunctionBody body) {
  if (body is ExpressionFunctionBody) return body.expression;
  if (body is BlockFunctionBody && body.block.statements.length == 1) return body.block.statements.single;
  return null;
}

/// A value read is no leak: a number, string, boolean, enum value, null, or an `@immutable`
/// value (a `Color`, a `TextStyle`), which no reader can change.
bool _plain(DartType? type) {
  if (type == null || type is DynamicType || type is InvalidType) return false;
  if (type is VoidType || type is NeverType || type.isDartCoreNull) return true;
  if (type.isDartCoreInt || type.isDartCoreDouble || type.isDartCoreNum || type.isDartCoreString || type.isDartCoreBool) return true;
  if (type is! InterfaceType) return false;
  final element = type.element;
  if (element is EnumElement || const {'Duration', 'DateTime', 'BigInt', 'Uri'}.contains(element.name) && element.library.isDartCore) return true;
  for (InterfaceElement? at = element; at != null; at = at.supertype?.element) {
    if (at.metadata.hasImmutable) return true;
  }
  return false;
}
