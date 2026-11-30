<?php

declare(strict_types=1);

namespace Sloproof\Deslop;

use PhpParser\Node;
use PhpParser\Node\Expr;
use PhpParser\Node\Name;
use PhpParser\Node\Stmt;
use PHPStan\Analyser\Scope;
use PHPStan\Collectors\Collector;
use PHPStan\Node\CollectedDataNode;
use PHPStan\Rules\Rule;
use PHPStan\Type\Type;
use PHPStan\Type\TypeCombinator;

/**
 * Eloquent relations declared on the side without the foreign key: the inverse of a `belongsTo`
 * the related model holds. Naming the related class there is no use; calling the relation is.
 */
const INVERSE_RELATIONS = ['hasmany', 'hasone', 'hasmanythrough', 'hasonethrough', 'morphmany', 'morphone'];

/** Where a node is, as a key two collectors agree on: its file and its span in it. */
function at(Scope $scope, Node $node): string
{
    $start = $node->getStartFilePos();
    $end = $node->getEndFilePos();
    if ($start < 0) {
        $start = $node->getStartTokenPos();
        $end = $node->getEndTokenPos();
    }
    return $scope->getFile() . ':' . $start . ':' . $end . ':' . $node->getType();
}

/** A value read is no leak: a scalar, null, or an enum case. */
function plain(Type $type): bool
{
    $type = TypeCombinator::removeNull($type);
    return $type->isNull()->yes() || $type->isScalar()->yes() || $type->isEnum()->yes()
        || $type->isBoolean()->yes() || $type instanceof \PHPStan\Type\NeverType;
}

/** The class whose code the scope is in: the trait for a trait's code. */
function classOf(Scope $scope): ?string
{
    $trait = $scope->getTraitReflection();
    if ($trait !== null) {
        return $trait->getName();
    }
    return $scope->isInClass() ? $scope->getClassReflection()->getName() : null;
}

/** The item whose definition holds code in `scope`: its method or function, else its class. */
function holderOf(Scope $scope): ?string
{
    $class = classOf($scope);
    $function = $scope->getFunction();
    if ($function !== null) {
        return $class === null ? 'F:' . $function->getName() : 'M:' . $class . '::' . $function->getName();
    }
    return $class === null ? null : 'T:' . $class;
}

/**
 * What each file defines: types with their members, free functions; the traits each class uses,
 * and the shape of each method that may only wrap another.
 *
 * @implements Collector<Node, array<string, mixed>>
 */
final class DeclarationCollector implements Collector
{
    public function getNodeType(): string
    {
        return Node::class;
    }

    public function processNode(Node $node, Scope $scope)
    {
        if ($node instanceof Stmt\ClassLike && $node->namespacedName !== null) {
            return $this->classLike($node, $scope);
        }
        if ($node instanceof Stmt\Function_ && $node->namespacedName !== null) {
            $name = $node->namespacedName->toString();
            return [
                'items' => [[
                    'key' => 'F:' . $name, 'name' => $node->name->toString(), 'kind' => 'function',
                    'line' => $node->getStartLine(), 'takesSelf' => false,
                ]],
                'wrappers' => [$this->shape($node, 'F:' . $name, $scope, false)],
                'uses' => [], 'signature' => $this->signature($node, 'F:' . $name, $scope),
            ];
        }
        return null;
    }

    /** @return array<string, mixed> */
    private function classLike(Stmt\ClassLike $node, Scope $scope): array
    {
        $class = $node->namespacedName->toString();
        $short = $node->name->toString();
        $type = 'T:' . $class;
        $interface = $node instanceof Stmt\Interface_;
        $items = [['key' => $type, 'name' => $short, 'kind' => 'type', 'line' => $node->getStartLine(), 'takesSelf' => false]];
        $member = static function (string $key, string $name, string $kind, int $line, bool $self) use (&$items, $type, $short): void {
            $items[] = ['key' => $key, 'name' => $short . '.' . $name, 'kind' => $kind, 'parent' => $type, 'line' => $line, 'takesSelf' => $self];
        };
        $wrappers = [];
        $signature = [];
        $traits = [];
        foreach ($node->stmts as $stmt) {
            if ($stmt instanceof Stmt\ClassMethod) {
                $name = $stmt->name->toString();
                $key = 'M:' . $class . '::' . $name;
                $own = !$stmt->isStatic() && !$interface && $name !== '__construct';
                $member($key, $name, 'function', $stmt->getStartLine(), $own);
                if ($stmt->stmts !== null) {
                    $wrappers[] = $this->shape($stmt, $key, $scope, $own);
                }
                foreach ($stmt->params as $param) {
                    if ($param->flags !== 0 && $name === '__construct' && $param->var instanceof Expr\Variable && is_string($param->var->name)) {
                        $member('P:' . $class . '::' . $param->var->name, $param->var->name, 'field', $param->getStartLine(), false);
                    }
                }
                $signature = array_merge($signature, $this->signature($stmt, $key, $scope));
            } elseif ($stmt instanceof Stmt\Property) {
                foreach ($stmt->props as $prop) {
                    $name = $prop->name->toString();
                    $member('P:' . $class . '::' . $name, $name, $stmt->isStatic() ? 'constant' : 'field', $prop->getStartLine(), false);
                }
                if ($stmt->type !== null) {
                    $signature = array_merge($signature, $this->names($stmt->type, $type, $scope, $stmt->getStartLine()));
                }
            } elseif ($stmt instanceof Stmt\ClassConst) {
                foreach ($stmt->consts as $const) {
                    $member('K:' . $class . '::' . $const->name->toString(), $const->name->toString(), 'constant', $const->getStartLine(), false);
                }
            } elseif ($stmt instanceof Stmt\EnumCase) {
                $member('E:' . $class . '::' . $stmt->name->toString(), $stmt->name->toString(), 'variant', $stmt->getStartLine(), false);
            } elseif ($stmt instanceof Stmt\TraitUse) {
                foreach ($stmt->traits as $trait) {
                    $traits[] = $scope->resolveName($trait);
                    $signature[] = ['target' => 'T:' . $scope->resolveName($trait), 'line' => $trait->getStartLine(), 'holder' => $type];
                }
            }
        }
        $parents = [];
        if ($node instanceof Stmt\Class_) {
            $parents = array_merge($node->extends === null ? [] : [$node->extends], $node->implements);
        } elseif ($node instanceof Stmt\Interface_) {
            $parents = $node->extends;
        } elseif ($node instanceof Stmt\Enum_) {
            $parents = $node->implements;
        }
        foreach ($parents as $parent) {
            $signature[] = ['target' => 'T:' . $scope->resolveName($parent), 'line' => $parent->getStartLine(), 'holder' => $type];
        }
        return ['items' => $items, 'wrappers' => $wrappers, 'traits' => [$class => $traits], 'signature' => $signature];
    }

    /** @return list<array<string, mixed>> the class names a function's parameter and return types name */
    private function signature(Stmt\ClassMethod|Stmt\Function_ $fn, string $holder, Scope $scope): array
    {
        $found = [];
        foreach ($fn->params as $param) {
            if ($param->type !== null) {
                $found = array_merge($found, $this->names($param->type, $holder, $scope, $param->getStartLine()));
            }
        }
        if ($fn->returnType !== null) {
            $found = array_merge($found, $this->names($fn->returnType, $holder, $scope, $fn->returnType->getStartLine()));
        }
        return $found;
    }

    /** @return list<array<string, mixed>> */
    private function names(Node $type, string $holder, Scope $scope, int $line): array
    {
        if ($type instanceof Name) {
            $name = $scope->resolveName($type);
            return in_array(strtolower($name), ['self', 'static', 'parent'], true) ? [] : [['target' => 'T:' . $name, 'line' => $line, 'holder' => $holder]];
        }
        $found = [];
        foreach (['type', 'types'] as $part) {
            $inner = $type->{$part} ?? null;
            foreach (is_array($inner) ? $inner : ($inner === null ? [] : [$inner]) as $child) {
                if ($child instanceof Node) {
                    $found = array_merge($found, $this->names($child, $holder, $scope, $line));
                }
            }
        }
        return $found;
    }

    /**
     * A function that adds nothing of its own: one call, passing on each of its parameters
     * (a forwarder), or one hand-out or overwrite of a field of `$this` (an accessor). The use
     * collector resolves the nodes named here.
     *
     * @return array<string, mixed>|null
     */
    private function shape(Stmt\ClassMethod|Stmt\Function_ $fn, string $key, Scope $scope, bool $own): ?array
    {
        $stmts = $fn->stmts ?? [];
        if (count($stmts) !== 1) {
            return null;
        }
        $only = $stmts[0];
        $expr = $only instanceof Stmt\Return_ || $only instanceof Stmt\Expression ? $only->expr : null;
        if ($expr === null) {
            return null;
        }
        $params = [];
        foreach ($fn->params as $param) {
            if (!$param->var instanceof Expr\Variable || !is_string($param->var->name) || $param->variadic) {
                return null;
            }
            $params[] = $param->var->name;
        }
        $call = $expr instanceof Expr\MethodCall || $expr instanceof Expr\NullsafeMethodCall || $expr instanceof Expr\StaticCall || $expr instanceof Expr\FuncCall;
        if ($call && !$expr->isFirstClassCallable()) {
            $passed = [];
            foreach ($expr->getArgs() as $arg) {
                if (!$arg->value instanceof Expr\Variable || $arg->unpack || $arg->name !== null) {
                    return null;
                }
                $passed[] = $arg->value->name;
            }
            if ($passed !== $params) {
                return null;
            }
            $fields = [];
            if ($expr instanceof Expr\MethodCall || $expr instanceof Expr\NullsafeMethodCall) {
                $receiver = $expr->var;
                while ($receiver instanceof Expr\PropertyFetch) {
                    array_unshift($fields, at($scope, $receiver));
                    $receiver = $receiver->var;
                }
                $fromThis = $receiver instanceof Expr\Variable && $receiver->name === 'this';
                $fromParameter = $receiver instanceof Expr\Variable && in_array($receiver->name, $params, true);
                if (!$fromThis && !($fromParameter && $fields === [])) {
                    return null;
                }
            }
            return ['item' => $key, 'kind' => 'forwarder', 'call' => at($scope, $expr), 'fields' => $fields];
        }
        if (!$own) {
            return null;
        }
        if ($only instanceof Stmt\Return_ && $params === [] && self::ownFetch($expr)) {
            return ['item' => $key, 'kind' => 'getter', 'fetch' => at($scope, $expr)];
        }
        if ($only instanceof Stmt\Expression && count($params) === 1 && $expr instanceof Expr\Assign
            && self::ownFetch($expr->var) && $expr->expr instanceof Expr\Variable && $expr->expr->name === $params[0]) {
            return ['item' => $key, 'kind' => 'setter', 'fetch' => at($scope, $expr->var)];
        }
        return null;
    }

    private static function ownFetch(Node $node): bool
    {
        return $node instanceof Expr\PropertyFetch && $node->var instanceof Expr\Variable && $node->var->name === 'this';
    }
}

/**
 * Every place code names an item, as PHPStan with Larastan resolves it, and which places are
 * written or only tested.
 *
 * @implements Collector<Node, array<string, mixed>>
 */
final class UseCollector implements Collector
{
    public function getNodeType(): string
    {
        return Node::class;
    }

    public function processNode(Node $node, Scope $scope)
    {
        $data = [];
        $refer = function (array $targets, Expr|Name|null $at = null, ?Type $type = null) use ($node, $scope, &$data): void {
            $data['uses'][] = [
                'at' => at($scope, $at ?? $node), 'targets' => $targets, 'line' => $node->getStartLine(),
                'holder' => holderOf($scope), 'plain' => $type !== null && plain($type),
            ];
        };
        if ($node instanceof Expr\PropertyFetch || $node instanceof Expr\NullsafePropertyFetch) {
            if ($node->name instanceof Node\Identifier) {
                $refer($this->members('P', $scope->getType($node->var), $node->name->toString(), $scope), null, $scope->getType($node));
            }
        } elseif ($node instanceof Expr\StaticPropertyFetch) {
            if ($node->class instanceof Name && $node->name instanceof Node\VarLikeIdentifier) {
                $class = $scope->resolveName($node->class);
                $refer(['T:' . $class, 'P:' . $class . '::' . $node->name->toString()], null, $scope->getType($node));
            }
        } elseif ($node instanceof Expr\MethodCall || $node instanceof Expr\NullsafeMethodCall) {
            if ($node->name instanceof Node\Identifier) {
                $refer($this->members('M', $scope->getType($node->var), $node->name->toString(), $scope), null, $scope->getType($node));
            }
        } elseif ($node instanceof Expr\StaticCall) {
            if ($node->class instanceof Name && $node->name instanceof Node\Identifier) {
                $class = $scope->resolveName($node->class);
                $targets = $this->members('M', new \PHPStan\Type\ObjectType($class), $node->name->toString(), $scope);
                if (!in_array(strtolower($node->class->toString()), ['self', 'static', 'parent'], true)) {
                    $targets[] = 'T:' . $class;
                }
                $refer($targets, null, $scope->getType($node));
            }
        } elseif ($node instanceof Expr\New_) {
            if ($node->class instanceof Name) {
                $class = $scope->resolveName($node->class);
                $refer(['T:' . $class, 'M:' . $class . '::__construct']);
            }
        } elseif ($node instanceof Expr\ClassConstFetch) {
            if ($node->class instanceof Name && $node->name instanceof Node\Identifier) {
                $class = $scope->resolveName($node->class);
                $name = $node->name->toString();
                $targets = $name === 'class' ? [] : ['E:' . $class . '::' . $name, 'K:' . $class . '::' . $name];
                if (!in_array(strtolower($node->class->toString()), ['self', 'static', 'parent'], true)) {
                    $targets[] = 'T:' . $class;
                }
                $refer($targets);
            }
        } elseif ($node instanceof Expr\Instanceof_) {
            if ($node->class instanceof Name) {
                $refer(['T:' . $scope->resolveName($node->class)], $node->class);
            }
            $data['tested'][] = at($scope, $node->expr);
        } elseif ($node instanceof Stmt\Catch_) {
            foreach ($node->types as $type) {
                $refer(['T:' . $scope->resolveName($type)], $type);
            }
        } elseif ($node instanceof Expr\FuncCall) {
            if ($node->name instanceof Name) {
                $refer(['F:' . $scope->resolveName($node->name), 'F:' . $node->name->toString()]);
            }
        }

        if (($node instanceof Expr\MethodCall || $node instanceof Expr\StaticCall) && $node->name instanceof Node\Identifier
            && in_array(strtolower($node->name->toString()), INVERSE_RELATIONS, true) && !$node->isFirstClassCallable()) {
            $first = $node->getArgs()[0] ?? null;
            if ($first !== null && $first->value instanceof Expr\ClassConstFetch) {
                $data['inverse'][] = at($scope, $first->value);
            }
        }

        $written = [];
        $tested = [];
        if ($node instanceof Expr\Assign || $node instanceof Expr\AssignRef || $node instanceof Expr\AssignOp) {
            $written[] = $node->var;
        } elseif ($node instanceof Expr\PreInc || $node instanceof Expr\PreDec || $node instanceof Expr\PostInc || $node instanceof Expr\PostDec) {
            $written[] = $node->var;
        } elseif ($node instanceof Stmt\Unset_) {
            $written = $node->vars;
        } elseif ($node instanceof Expr\BinaryOp\Equal || $node instanceof Expr\BinaryOp\NotEqual
            || $node instanceof Expr\BinaryOp\Identical || $node instanceof Expr\BinaryOp\NotIdentical
            || $node instanceof Expr\BinaryOp\Smaller || $node instanceof Expr\BinaryOp\SmallerOrEqual
            || $node instanceof Expr\BinaryOp\Greater || $node instanceof Expr\BinaryOp\GreaterOrEqual) {
            $tested = [$node->left, $node->right];
        } elseif ($node instanceof Expr\BooleanNot || $node instanceof Expr\Empty_) {
            $tested[] = $node->expr;
        } elseif ($node instanceof Expr\Isset_) {
            $tested = $node->vars;
        } elseif ($node instanceof Stmt\If_ || $node instanceof Stmt\ElseIf_ || $node instanceof Stmt\While_ || $node instanceof Stmt\Do_) {
            $tested[] = $node->cond;
        } elseif ($node instanceof Expr\Ternary) {
            $tested[] = $node->cond;
        }
        foreach ($written as $expr) {
            $data['written'][] = at($scope, $expr);
        }
        foreach ($tested as $expr) {
            $data['tested'][] = at($scope, $expr);
        }
        return $data === [] ? null : $data;
    }

    /** @return list<string> `P:Class::name` for each class that declares the member, by its declaring class */
    private function members(string $kind, Type $on, string $name, Scope $scope): array
    {
        $targets = [];
        foreach ($on->getObjectClassReflections() as $class) {
            $declaring = null;
            if ($kind === 'M' && $class->hasMethod($name)) {
                $declaring = $class->getMethod($name, $scope)->getDeclaringClass()->getName();
            } elseif ($kind === 'P' && $class->hasProperty($name)) {
                $declaring = $class->getProperty($name, $scope)->getDeclaringClass()->getName();
            }
            if ($declaring !== null) {
                $targets[] = $kind . ':' . $declaring . '::' . $name;
            }
        }
        return array_values(array_unique($targets));
    }
}

/**
 * Writes the model: modules from the files under the source root, items in file order, each use
 * resolved to the items the app defines (through the traits a class uses), and the wrappers.
 *
 * @implements Rule<CollectedDataNode>
 */
final class ModelWriter implements Rule
{
    public function getNodeType(): string
    {
        return CollectedDataNode::class;
    }

    public function processNode(Node $node, Scope $scope): array
    {
        $output = getenv('SLOPROOF_DESLOP_OUTPUT');
        // PHPStan names files with the platform's separator; the model uses forward slashes.
        $root = rtrim(str_replace('\\', '/', (string) getenv('SLOPROOF_DESLOP_APP')), '/') . '/';
        $source = trim((string) getenv('SLOPROOF_DESLOP_SRC'), '/');
        if ($output === false || $output === '' || $node->isOnlyFilesAnalysis()) {
            return [];
        }
        $relative = static function (string $file) use ($root): string {
            $file = str_replace('\\', '/', $file);
            return str_starts_with($file, $root) ? substr($file, strlen($root)) : $file;
        };
        $declared = $node->get(DeclarationCollector::class);
        $used = $node->get(UseCollector::class);

        $files = array_values(array_filter(array_map($relative, array_keys($declared + $used)), static fn ($f) => str_starts_with($f, $source . '/')));
        sort($files);
        $nodes = [['display' => $source, 'kind' => 'package']];
        $folders = [$source => 0];
        $folder = static function (string $dir) use (&$folder, &$nodes, &$folders): int {
            if (isset($folders[$dir])) {
                return $folders[$dir];
            }
            $parent = $folder(dirname($dir));
            $nodes[] = ['display' => $dir, 'kind' => 'module', 'parent' => $parent];
            return $folders[$dir] = count($nodes) - 1;
        };
        $moduleOf = [];
        $fileRows = [];
        foreach ($files as $file) {
            $nodes[] = ['display' => $file, 'kind' => 'module', 'parent' => $folder(dirname($file))];
            $moduleOf[$file] = count($nodes) - 1;
            $text = (string) file_get_contents($root . $file);
            $fileRows[] = ['path' => $file, 'module' => $moduleOf[$file], 'lines' => substr_count($text, "\n") + (str_ends_with($text, "\n") || $text === '' ? 0 : 1)];
        }

        $items = [];
        $ids = [];
        $traits = [];
        $shapes = [];
        $signatures = [];
        foreach ($declared as $file => $rows) {
            $path = $relative($file);
            if (!isset($moduleOf[$path])) {
                continue;
            }
            foreach ($rows as $row) {
                foreach ($row['items'] as $item) {
                    if (isset($ids[$item['key']])) {
                        continue;
                    }
                    $ids[$item['key']] = true;
                    $items[] = $item + ['file' => $path, 'owner' => $moduleOf[$path]];
                }
                $traits += $row['traits'] ?? [];
                foreach ($row['wrappers'] as $shape) {
                    if ($shape !== null) {
                        $shapes[] = $shape;
                    }
                }
                foreach ($row['signature'] as $use) {
                    $signatures[] = $use + ['file' => $path];
                }
            }
        }
        usort($items, static fn ($a, $b) => [$a['file'], $a['line']] <=> [$b['file'], $b['line']]);
        $ids = [];
        foreach ($items as $index => $item) {
            $ids[$item['key']] = $index;
        }
        $resolve = static function (string $key) use (&$resolve, $ids, $traits): ?int {
            if (isset($ids[$key])) {
                return $ids[$key];
            }
            if (preg_match('/^([MP]):(.+)::(.+)$/', $key, $m) !== 1) {
                return null;
            }
            foreach ($traits[$m[2]] ?? [] as $trait) {
                $found = $resolve($m[1] . ':' . $trait . '::' . $m[3]);
                if ($found !== null) {
                    return $found;
                }
            }
            return null;
        };

        $written = [];
        $tested = [];
        $inverse = [];
        foreach ($used as $rows) {
            foreach ($rows as $row) {
                foreach ($row['inverse'] ?? [] as $at) {
                    $inverse[$at] = true;
                }
                foreach ($row['written'] ?? [] as $at) {
                    $written[$at] = true;
                }
                foreach ($row['tested'] ?? [] as $at) {
                    $tested[$at] = true;
                }
            }
        }
        $references = [];
        $seen = [];
        $byAt = [];
        foreach ($used as $file => $rows) {
            $path = $relative($file);
            if (!isset($moduleOf[$path])) {
                continue;
            }
            foreach ($rows as $row) {
                foreach ($row['uses'] ?? [] as $use) {
                    if (isset($inverse[$use['at']])) {
                        continue;
                    }
                    foreach ($use['targets'] as $target) {
                        $item = $resolve($target);
                        $once = $use['at'] . '>' . $target;
                        if ($item === null || isset($seen[$once])) {
                            continue;
                        }
                        $seen[$once] = true;
                        $holder = $use['holder'] === null ? null : $resolve($use['holder']);
                        $copies = !isset($written[$use['at']]) && ($use['plain'] || isset($tested[$use['at']]));
                        $references[] = ['file' => $path, 'line' => $use['line'], 'from' => $moduleOf[$path], 'holder' => $holder, 'item' => $item, 'copies' => $copies];
                        $byAt[$use['at']][] = [$item, $use['plain']];
                    }
                }
            }
        }
        foreach ($signatures as $use) {
            $item = $resolve($use['target']);
            if ($item !== null) {
                $references[] = ['file' => $use['file'], 'line' => $use['line'], 'from' => $moduleOf[$use['file']], 'holder' => $resolve($use['holder']), 'item' => $item, 'copies' => false];
            }
        }

        $wrappers = [];
        foreach ($shapes as $shape) {
            $item = $ids[$shape['item']] ?? null;
            if ($item === null) {
                continue;
            }
            $field = static function (string $at) use ($byAt, $items): ?array {
                foreach ($byAt[$at] ?? [] as [$id, $plain]) {
                    if ($items[$id]['kind'] === 'field') {
                        return [$id, $plain];
                    }
                }
                return null;
            };
            if ($shape['kind'] === 'forwarder') {
                $target = null;
                foreach ($byAt[$shape['call']] ?? [] as [$id]) {
                    if ($items[$id]['kind'] === 'function') {
                        $target = $id;
                    }
                }
                $fields = [];
                foreach ($shape['fields'] as $at) {
                    $found = $field($at);
                    if ($found === null) {
                        continue 2;
                    }
                    $fields[] = $found[0];
                }
                if ($target !== null && !self::reaches($wrappers, $target, $item)) {
                    $wrappers[$item] = ['item' => $item, 'kind' => 'forwarder', 'target' => $target, 'fields' => $fields];
                }
            }
        }
        foreach ($shapes as $shape) {
            $item = $ids[$shape['item']] ?? null;
            if ($item === null || isset($wrappers[$item]) || $shape['kind'] === 'forwarder') {
                continue;
            }
            $found = null;
            foreach ($byAt[$shape['fetch']] ?? [] as [$id, $plain]) {
                if ($items[$id]['kind'] === 'field' && ($items[$id]['parent'] ?? null) === ($items[$item]['parent'] ?? '')) {
                    $found = [$id, $plain];
                }
            }
            if ($found === null) {
                continue;
            }
            $copied = $shape['kind'] === 'getter' && $found[1];
            $wrappers[$item] = ['item' => $item, 'kind' => 'accessor', 'lent' => $copied ? [] : [$found[0]], 'copied' => $copied ? [$found[0]] : []];
        }

        foreach ($items as &$item) {
            $item['parent'] = isset($item['parent']) ? ($ids[$item['parent']] ?? null) : null;
            unset($item['key']);
        }
        unset($item);
        file_put_contents($output, json_encode([
            'nodes' => $nodes, 'files' => $fileRows, 'items' => $items,
            'references' => $references, 'wrappers' => array_values($wrappers),
        ], JSON_UNESCAPED_SLASHES | JSON_THROW_ON_ERROR));
        return [];
    }

    /** @param array<int, array<string, mixed>> $wrappers */
    private static function reaches(array $wrappers, int $start, int $item): bool
    {
        for ($at = $start, $steps = 0; $at !== null && $steps <= count($wrappers); $steps++) {
            if ($at === $item) {
                return true;
            }
            $next = $wrappers[$at] ?? null;
            $at = $next !== null && $next['kind'] === 'forwarder' ? $next['target'] : null;
        }
        return false;
    }
}
