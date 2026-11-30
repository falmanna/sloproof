/// Measures every function, method, constructor and closure of a Dart app the way ESLint's
/// `complexity`, `max-params` and `max-statements` measure JavaScript, so the `complexity`
/// check holds every stack to the same limits: one plus each branch, the positional parameters
/// (named ones read at the call like an options object, which counts once), and the
/// statements, each function apart from the closures inside it. `??` is not a branch here: in
/// Dart it supplies a default (`name ?? this.name` in every `copyWith`), not a path to follow. It reads syntax only, so it
/// needs no `flutter pub get`.
///
/// usage: dart complexity.dart <app dir> <source dir>...   (JSON on stdout)
library;

import 'dart:convert';
import 'dart:io';

import 'package:analyzer/dart/analysis/features.dart';
import 'package:analyzer/dart/analysis/utilities.dart';
import 'package:analyzer/dart/ast/ast.dart';
import 'package:analyzer/dart/ast/token.dart';
import 'package:analyzer/dart/ast/visitor.dart';
import 'package:analyzer/source/line_info.dart';
import 'package:path/path.dart' as p;

/// Generated files: not measured.
final _generated = RegExp(r'\.(g|freezed|gr|config|mocks|gen)\.dart$');

void main(List<String> args) {
  if (args.length < 2) {
    stderr.writeln('usage: complexity.dart <app dir> <source dir>...');
    exit(2);
  }
  final root = p.normalize(p.absolute(args[0]));
  final functions = <Map<String, Object?>>[];
  for (final source in args.skip(1)) {
    final dir = Directory(p.join(root, source));
    if (!dir.existsSync()) continue;
    final files = dir
        .listSync(recursive: true)
        .whereType<File>()
        .map((f) => f.path)
        .where((f) => f.endsWith('.dart') && !_generated.hasMatch(f))
        .toList()
      ..sort();
    for (final file in files) {
      final parsed = parseFile(
        path: file,
        featureSet: FeatureSet.latestLanguageVersion(),
        throwIfDiagnostics: false,
      );
      final relative = p.posix.joinAll(p.split(p.relative(file, from: root)));
      parsed.unit.accept(_Functions(relative, parsed.lineInfo, functions));
    }
  }
  stdout.write(jsonEncode(functions));
}

/// Finds each function and measures it.
class _Functions extends RecursiveAstVisitor<void> {
  _Functions(this.file, this.lines, this.out);

  final String file;
  final LineInfo lines;
  final List<Map<String, Object?>> out;

  void _measure(String name, AstNode at, FormalParameterList? parameters, FunctionBody body) {
    final measure = _Measure();
    body.accept(measure);
    out.add({
      'file': file,
      'line': lines.getLocation(at.offset).lineNumber,
      'name': name,
      'complexity': measure.complexity,
      'params': parameters?.parameters.where((x) => x.isPositional).length ?? 0,
      'statements': measure.statements,
    });
  }

  @override
  void visitFunctionDeclaration(FunctionDeclaration node) {
    final function = node.functionExpression;
    _measure(node.name.lexeme, node, function.parameters, function.body);
    function.body.accept(this);
  }

  @override
  void visitMethodDeclaration(MethodDeclaration node) {
    _measure(node.name.lexeme, node, node.parameters, node.body);
    super.visitMethodDeclaration(node);
  }

  @override
  void visitConstructorDeclaration(ConstructorDeclaration node) {
    final name = node.name?.lexeme;
    _measure(name == null ? 'constructor' : 'constructor $name', node, node.parameters, node.body);
    super.visitConstructorDeclaration(node);
  }

  @override
  void visitFunctionExpression(FunctionExpression node) {
    _measure('closure', node, node.parameters, node.body);
    super.visitFunctionExpression(node);
  }
}

/// Counts one function's branches and statements, leaving out the closures inside it.
class _Measure extends GeneralizingAstVisitor<void> {
  var complexity = 1;
  var statements = 0;

  @override
  void visitFunctionExpression(FunctionExpression node) {}

  @override
  void visitStatement(Statement node) {
    if (node is! Block) statements++;
    super.visitStatement(node);
  }

  @override
  void visitIfStatement(IfStatement node) {
    complexity++;
    super.visitIfStatement(node);
  }

  @override
  void visitIfElement(IfElement node) {
    complexity++;
    super.visitIfElement(node);
  }

  @override
  void visitForStatement(ForStatement node) {
    complexity++;
    super.visitForStatement(node);
  }

  @override
  void visitForElement(ForElement node) {
    complexity++;
    super.visitForElement(node);
  }

  @override
  void visitWhileStatement(WhileStatement node) {
    complexity++;
    super.visitWhileStatement(node);
  }

  @override
  void visitDoStatement(DoStatement node) {
    complexity++;
    super.visitDoStatement(node);
  }

  @override
  void visitSwitchCase(SwitchCase node) {
    complexity++;
    super.visitSwitchCase(node);
  }

  @override
  void visitSwitchPatternCase(SwitchPatternCase node) {
    complexity++;
    super.visitSwitchPatternCase(node);
  }

  @override
  void visitSwitchExpressionCase(SwitchExpressionCase node) {
    complexity++;
    super.visitSwitchExpressionCase(node);
  }

  @override
  void visitCatchClause(CatchClause node) {
    complexity++;
    super.visitCatchClause(node);
  }

  @override
  void visitConditionalExpression(ConditionalExpression node) {
    complexity++;
    super.visitConditionalExpression(node);
  }

  @override
  void visitBinaryExpression(BinaryExpression node) {
    final operator = node.operator.type;
    if (operator == TokenType.AMPERSAND_AMPERSAND || operator == TokenType.BAR_BAR) complexity++;
    super.visitBinaryExpression(node);
  }
}
