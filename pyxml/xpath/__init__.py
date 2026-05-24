"""
pyxml.xpath — XPath 1.0 evaluator (subset + common XPath 2.0 functions).

Supported axes:
    child, descendant, descendant-or-self, parent, self,
    ancestor, ancestor-or-self, following-sibling, preceding-sibling,
    attribute

Supported node tests:
    name, *, text(), comment(), node(), processing-instruction()

Supported predicates:
    [n], [@attr], [@attr='val'], [tag], [last()], [position()]
    [contains(x,y)], [starts-with(x,y)], [not(...)], [and/or]

Abbreviated syntax:
    /  //  .  ..  @attr  [n]

Functions:
    count(), string(), number(), concat(), contains(), starts-with(),
    normalize-space(), translate(), substring(), string-length(),
    last(), position(), not(), true(), false(), name(), local-name()
"""

from __future__ import annotations
import re
from typing import Union
from pyxml.node import (
    Node, Element, Text, Comment, Document,
    ProcessingInstruction,
)



_AXIS_NAMES = frozenset({
    'child', 'descendant', 'descendant-or-self', 'parent', 'self',
    'ancestor', 'ancestor-or-self', 'following-sibling', 'preceding-sibling',
    'attribute', 'following', 'preceding', 'namespace',
})

XPathResult = Union[list[Node], str, float, bool]


class XPathError(Exception):
    pass


# ---------------------------------------------------------------------------
# Tokeniser
# ---------------------------------------------------------------------------

_TOK = re.compile(
    r"\s*(?:"
    r"(::|//|/|\.\.|\.|@|\[|\]|\(|\)|,|\|)"  # punctuation (::: axis sep)
    r"|([0-9]+(?:\.[0-9]*)?)"              # number
    r'|("(?:[^"]*)")'                      # double-quoted string
    r"|('(?:[^']*)')"                      # single-quoted string
    r"|([A-Za-z_][A-Za-z0-9_\-\.]*(?::[A-Za-z_][A-Za-z0-9_\-\.]*)?)"  # name
    r"|(!=|<=|>=|[=<>])"                  # operators
    r"|([\+\-\*])"                        # arith
    r")\s*"
)


def _tokenize(expr: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(expr):
        m = _TOK.match(expr, pos)
        if not m:
            raise XPathError(f"Unexpected character at pos {pos}: {expr[pos]!r}")
        pos = m.end()
        for i, val in enumerate(m.groups(), 1):
            if val is not None:
                kind = ["punct", "num", "str", "str", "name", "op", "arith"][i - 1]
                # Strip quotes from strings
                if kind == "str":
                    val = val[1:-1]
                tokens.append((kind, val))
                break
    return tokens


# ---------------------------------------------------------------------------
# AST nodes
# ---------------------------------------------------------------------------

class _Step:
    def __init__(self, axis: str, test, predicates: list) -> None:
        self.axis = axis
        self.test = test          # string | ('*') | ('text','comment','node','pi')
        self.predicates = predicates


class _Path:
    def __init__(self, steps: list[_Step], absolute: bool, descendants_root: bool = False) -> None:
        self.steps = steps
        self.absolute = absolute
        self.descendants_root = descendants_root


class _BinOp:
    def __init__(self, op: str, left, right) -> None:
        self.op = op
        self.left = left
        self.right = right


class _UnaryOp:
    def __init__(self, op: str, operand) -> None:
        self.op = op
        self.operand = operand


class _FuncCall:
    def __init__(self, name: str, args: list) -> None:
        self.name = name
        self.args = args


class _Literal:
    def __init__(self, value) -> None:
        self.value = value


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

class _Parser:
    def __init__(self, tokens: list[tuple[str, str]]) -> None:
        self._tokens = tokens
        self._pos = 0

    def peek(self) -> tuple[str, str] | None:
        if self._pos < len(self._tokens):
            return self._tokens[self._pos]
        return None

    def consume(self) -> tuple[str, str]:
        t = self._tokens[self._pos]
        self._pos += 1
        return t

    def expect(self, kind: str, val: str | None = None) -> tuple[str, str]:
        t = self.consume()
        if t[0] != kind or (val is not None and t[1] != val):
            raise XPathError(f"Expected ({kind},{val}), got {t}")
        return t

    def parse_expr(self):
        return self._parse_or()

    def _parse_or(self):
        left = self._parse_and()
        while self.peek() and self.peek()[1] == "or":
            self.consume()
            right = self._parse_and()
            left = _BinOp("or", left, right)
        return left

    def _parse_and(self):
        left = self._parse_equality()
        while self.peek() and self.peek()[1] == "and":
            self.consume()
            right = self._parse_equality()
            left = _BinOp("and", left, right)
        return left

    def _parse_equality(self):
        left = self._parse_relational()
        while self.peek() and self.peek()[0] == "op" and self.peek()[1] in ("=", "!="):
            op = self.consume()[1]
            right = self._parse_relational()
            left = _BinOp(op, left, right)
        return left

    def _parse_relational(self):
        left = self._parse_additive()
        while self.peek() and self.peek()[0] == "op" and self.peek()[1] in ("<", ">", "<=", ">="):
            op = self.consume()[1]
            right = self._parse_additive()
            left = _BinOp(op, left, right)
        return left

    def _parse_additive(self):
        left = self._parse_multiplicative()
        while self.peek() and self.peek()[0] == "arith" and self.peek()[1] in ("+", "-"):
            op = self.consume()[1]
            right = self._parse_multiplicative()
            left = _BinOp(op, left, right)
        return left

    def _parse_multiplicative(self):
        left = self._parse_unary()
        while self.peek() and (
            (self.peek()[0] == "arith" and self.peek()[1] == "*") or
            (self.peek()[0] == "name" and self.peek()[1] in ("div", "mod"))
        ):
            op = self.consume()[1]
            right = self._parse_unary()
            left = _BinOp(op, left, right)
        return left

    def _parse_unary(self):
        if self.peek() and self.peek()[0] == "arith" and self.peek()[1] == "-":
            self.consume()
            return _UnaryOp("-", self._parse_unary())
        return self._parse_union()

    def _parse_union(self):
        left = self._parse_path()
        while self.peek() and self.peek()[0] == "punct" and self.peek()[1] == "|":
            self.consume()
            right = self._parse_path()
            left = _BinOp("|", left, right)
        return left

    def _parse_path(self):
        # Absolute path
        if self.peek() and self.peek()[0] == "punct" and self.peek()[1] in ("/", "//"):
            sep = self.consume()[1]
            if sep == "//":
                step = _Step("descendant-or-self", "node()", [])
                rest = self._parse_relative_path()
                return _Path([step] + rest, absolute=True, descendants_root=True)
            steps = self._parse_relative_path()
            return _Path(steps, absolute=True)
        # Check if it looks like a path (starts with name/./../@/*)
        p = self.peek()
        if p:
            is_path_start = (
                (p[0] == "punct" and p[1] in (".", "..", "@")) or
                (p[0] == "arith" and p[1] == "*")
            )
            # name is path start only if NOT followed by "("
            if p[0] == "name":
                nxt = self._tokens[self._pos + 1] if self._pos + 1 < len(self._tokens) else None
                if nxt != ("punct", "("):
                    is_path_start = True
            if is_path_start:
                steps = self._parse_relative_path()
                if steps:
                    return _Path(steps, absolute=False)
        return self._parse_primary()

    def _parse_relative_path(self) -> list[_Step]:
        steps: list[_Step] = []
        step = self._parse_step()
        if step:
            steps.append(step)
        while self.peek() and self.peek()[0] == "punct" and self.peek()[1] in ("/", "//"):
            sep = self.consume()[1]
            if sep == "//":
                steps.append(_Step("descendant-or-self", "node()", []))
            step = self._parse_step()
            if step:
                steps.append(step)
        return steps

    def _parse_step(self) -> _Step | None:
        p = self.peek()
        if p is None:
            return None

        # ..
        if p[0] == "punct" and p[1] == "..":
            self.consume()
            return _Step("parent", "node()", [])

        # .
        if p[0] == "punct" and p[1] == ".":
            self.consume()
            return _Step("self", "node()", [])

        # @attr
        if p[0] == "punct" and p[1] == "@":
            self.consume()
            test = self._parse_node_test()
            preds = self._parse_predicates()
            return _Step("attribute", test, preds)

        # axis::test or name (default child axis)
        if p[0] == "name":
            name = p[1]
            # Check for axis:: syntax (two consecutive name:name tokens separated by op ":" twice)
            # Tokeniser gives us: ("name","child") ("op",":") ... but :: may come as two ops
            # More robustly: look for name followed by two ":" ops
            pos_save = self._pos
            self.consume()  # consume name
            # Detect :: — now tokenised as a single (punct, '::'') token
            is_axis = False
            axis_name = name
            if self.peek() == ("punct", "::"):
                if axis_name in _AXIS_NAMES:
                    self.consume()  # ::
                    is_axis = True
            if is_axis:
                test = self._parse_node_test()
                preds = self._parse_predicates()
                return _Step(axis_name, test, preds)
            # Not axis:: — treat as node test
            if self.peek() and self.peek() == ("punct", "("):
                # function call in path context e.g. text(), comment()
                self.consume()  # (
                self.expect("punct", ")")
                preds = self._parse_predicates()
                return _Step("child", name + "()", preds)
            preds = self._parse_predicates()
            return _Step("child", name, preds)

        # *
        if p[0] == "arith" and p[1] == "*":
            self.consume()
            preds = self._parse_predicates()
            return _Step("child", "*", preds)

        return None

    def _parse_node_test(self) -> str:
        p = self.peek()
        if p and p[0] == "arith" and p[1] == "*":
            self.consume()
            return "*"
        if p and p[0] == "name":
            name = self.consume()[1]
            if self.peek() and self.peek() == ("punct", "("):
                self.consume()
                self.expect("punct", ")")
                return name + "()"
            return name
        raise XPathError(f"Expected node test, got {p}")

    def _parse_predicates(self) -> list:
        preds = []
        while self.peek() and self.peek() == ("punct", "["):
            self.consume()
            expr = self.parse_expr()
            self.expect("punct", "]")
            preds.append(expr)
        return preds

    def _parse_primary(self):
        p = self.peek()
        if p is None:
            raise XPathError("Unexpected end of expression")
        if p[0] == "num":
            self.consume()
            return _Literal(float(p[1]))
        if p[0] == "str":
            self.consume()
            return _Literal(p[1])
        if p[0] == "punct" and p[1] == "(":
            self.consume()
            expr = self.parse_expr()
            self.expect("punct", ")")
            return expr
        if p[0] == "name":
            name = self.consume()[1]
            if self.peek() and self.peek() == ("punct", "("):
                self.consume()
                args = []
                while self.peek() and self.peek() != ("punct", ")"):
                    args.append(self.parse_expr())
                    if self.peek() and self.peek() == ("punct", ","):
                        self.consume()
                self.expect("punct", ")")
                return _FuncCall(name, args)
            return _Literal(name)  # bare name in predicate treated as child test
        raise XPathError(f"Unexpected token: {p}")


# ---------------------------------------------------------------------------
# Evaluator
# ---------------------------------------------------------------------------

def _string_value(node: Node) -> str:
    if isinstance(node, Element):
        return node.text_content
    if isinstance(node, (Text,)):
        return node.data
    if isinstance(node, Comment):
        return node.data
    if isinstance(node, ProcessingInstruction):
        return node.data
    if isinstance(node, Document):
        return node.text_content
    # _AttrProxy and other objects with .value or .data
    if hasattr(node, 'value'):
        return node.value
    if hasattr(node, 'data'):
        return node.data
    return ""


def _to_string(val) -> str:
    if isinstance(val, list):
        return _string_value(val[0]) if val else ""
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, float):
        if val == int(val):
            return str(int(val))
        return str(val)
    return str(val)


def _to_number(val) -> float:
    if isinstance(val, float):
        return val
    if isinstance(val, bool):
        return 1.0 if val else 0.0
    if isinstance(val, list):
        return _to_number(_to_string(val))
    try:
        return float(str(val).strip())
    except ValueError:
        return float("nan")


def _to_bool(val) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, float):
        return val != 0 and not (val != val)
    if isinstance(val, str):
        return len(val) > 0
    if isinstance(val, list):
        return len(val) > 0
    return bool(val)



# ---------------------------------------------------------------------------
# Compiled expression cache
# ---------------------------------------------------------------------------
import functools

_XPATH_CACHE: dict[str, object] = {}
_CACHE_MAX = 512

def _compile(expr: str):
    if expr in _XPATH_CACHE:
        return _XPATH_CACHE[expr]
    tokens = _tokenize(expr)
    parser = _Parser(tokens)
    ast = parser.parse_expr()
    if len(_XPATH_CACHE) >= _CACHE_MAX:
        # evict oldest entry
        _XPATH_CACHE.pop(next(iter(_XPATH_CACHE)))
    _XPATH_CACHE[expr] = ast
    return ast


def clear_xpath_cache() -> None:
    """Clear the compiled XPath expression cache."""
    _XPATH_CACHE.clear()

class XPathEvaluator:
    def __init__(self, context_node: Node) -> None:
        self._root = self._get_root(context_node)

    @staticmethod
    def _get_root(node: Node) -> Node:
        while node.parent is not None:
            node = node.parent
        return node

    def evaluate(self, expr: str, context: Node | None = None) -> XPathResult:
        ast = _compile(expr)
        ctx = self._root if context is None else context
        return self._eval(ast, ctx, [ctx], 1)

    def _eval(self, ast, ctx: Node, ctx_nodes: list[Node], pos: int):
        if isinstance(ast, _Literal):
            return ast.value
        if isinstance(ast, _Path):
            return self._eval_path(ast, ctx, ctx_nodes, pos)
        if isinstance(ast, _BinOp):
            return self._eval_binop(ast, ctx, ctx_nodes, pos)
        if isinstance(ast, _UnaryOp):
            val = _to_number(self._eval(ast.operand, ctx, ctx_nodes, pos))
            return -val
        if isinstance(ast, _FuncCall):
            return self._eval_func(ast, ctx, ctx_nodes, pos)
        raise XPathError(f"Unknown AST node: {type(ast)}")

    def _eval_path(self, path: _Path, ctx: Node, ctx_nodes: list[Node], pos: int) -> list[Node]:
        if path.absolute:
            start_nodes = [self._root]
        else:
            start_nodes = [ctx]

        current = start_nodes
        for step in path.steps:
            next_nodes: list[Node] = []
            seen: set[int] = set()
            for node in current:
                for candidate in self._axis(step.axis, node):
                    if self._test(step.test, candidate):
                        if id(candidate) not in seen:
                            seen.add(id(candidate))
                            next_nodes.append(candidate)
            # Apply predicates
            for pred in step.predicates:
                filtered: list[Node] = []
                for i, node in enumerate(next_nodes, 1):
                    val = self._eval(pred, node, next_nodes, i)
                    if isinstance(val, float):
                        if val == i:
                            filtered.append(node)
                    elif _to_bool(val):
                        filtered.append(node)
                next_nodes = filtered
            current = next_nodes

        return current

    def _axis(self, axis: str, node: Node):
        if axis == "child":
            yield from node._children
        elif axis == "descendant":
            for child in node._children:
                yield from child.iter()
        elif axis == "descendant-or-self":
            yield from node.iter()
        elif axis == "self":
            yield node
        elif axis == "parent":
            if node.parent:
                yield node.parent
        elif axis == "ancestor":
            n = node.parent
            while n:
                yield n
                n = n.parent
        elif axis == "ancestor-or-self":
            yield node
            n = node.parent
            while n:
                yield n
                n = n.parent
        elif axis == "following-sibling":
            if node.parent:
                siblings = node.parent._children
                idx = siblings.index(node)
                yield from siblings[idx + 1:]
        elif axis == "preceding-sibling":
            if node.parent:
                siblings = node.parent._children
                idx = siblings.index(node)
                yield from siblings[:idx]
        elif axis == "attribute":
            if isinstance(node, Element):
                for k, v in node.attrs.items():
                    # Yield a synthetic attribute proxy
                    yield _AttrProxy(k, v, node)

    @staticmethod
    def _test_static(test: str, node) -> bool:
        return XPathEvaluator._test(test, node)

    @staticmethod
    def _test(test: str, node) -> bool:
        if test == "node()":
            return True
        if test == "text()":
            return isinstance(node, Text)
        if test == "comment()":
            return isinstance(node, Comment)
        if test == "processing-instruction()":
            return isinstance(node, ProcessingInstruction)
        if test == "*":
            return isinstance(node, (Element, _AttrProxy))
        # element name or attribute name
        if isinstance(node, _AttrProxy):
            return node.name == test
        if isinstance(node, Element):
            return node.tag == test
        return False

    def _eval_binop(self, op: _BinOp, ctx, ctx_nodes, pos):
        if op.op == "or":
            return _to_bool(self._eval(op.left, ctx, ctx_nodes, pos)) or \
                   _to_bool(self._eval(op.right, ctx, ctx_nodes, pos))
        if op.op == "and":
            return _to_bool(self._eval(op.left, ctx, ctx_nodes, pos)) and \
                   _to_bool(self._eval(op.right, ctx, ctx_nodes, pos))
        if op.op == "|":
            l = self._eval(op.left, ctx, ctx_nodes, pos)
            r = self._eval(op.right, ctx, ctx_nodes, pos)
            seen: set[int] = set()
            result = []
            for n in (l if isinstance(l, list) else []) + (r if isinstance(r, list) else []):
                if id(n) not in seen:
                    seen.add(id(n))
                    result.append(n)
            return result

        left = self._eval(op.left, ctx, ctx_nodes, pos)
        right = self._eval(op.right, ctx, ctx_nodes, pos)

        # Comparison
        if op.op == "=":
            return _to_string(left) == _to_string(right)
        if op.op == "!=":
            return _to_string(left) != _to_string(right)
        if op.op == "<":
            return _to_number(left) < _to_number(right)
        if op.op == ">":
            return _to_number(left) > _to_number(right)
        if op.op == "<=":
            return _to_number(left) <= _to_number(right)
        if op.op == ">=":
            return _to_number(left) >= _to_number(right)
        # Arithmetic
        if op.op == "+":
            return _to_number(left) + _to_number(right)
        if op.op == "-":
            return _to_number(left) - _to_number(right)
        if op.op == "*":
            return _to_number(left) * _to_number(right)
        if op.op in ("div", "/"):
            r = _to_number(right)
            return float("nan") if r == 0 else _to_number(left) / r
        if op.op == "mod":
            return _to_number(left) % _to_number(right)
        raise XPathError(f"Unknown operator {op.op!r}")

    def _eval_func(self, func: _FuncCall, ctx: Node, ctx_nodes: list[Node], pos: int):
        name = func.name
        args = [self._eval(a, ctx, ctx_nodes, pos) for a in func.args]

        if name == "count":
            return float(len(args[0])) if args and isinstance(args[0], list) else 0.0
        if name == "string":
            return _to_string(args[0]) if args else _to_string(ctx)
        if name == "number":
            return _to_number(args[0]) if args else _to_number(ctx)
        if name == "boolean":
            return _to_bool(args[0]) if args else False
        if name == "not":
            return not _to_bool(args[0]) if args else True
        if name == "true":
            return True
        if name == "false":
            return False
        if name == "last":
            return float(len(ctx_nodes))
        if name == "position":
            return float(pos)
        if name == "name":
            n = args[0][0] if args and isinstance(args[0], list) and args[0] else ctx
            if isinstance(n, Element):
                return n.tag
            if isinstance(n, _AttrProxy):
                return n.name
            return ""
        if name == "local-name":
            n = args[0][0] if args and isinstance(args[0], list) and args[0] else ctx
            tag = n.tag if isinstance(n, Element) else (n.name if isinstance(n, _AttrProxy) else "")
            return tag.split(":")[-1] if ":" in tag else tag
        if name == "concat":
            return "".join(_to_string(a) for a in args)
        if name == "contains":
            s, sub = (_to_string(args[0]) if args else ""), (_to_string(args[1]) if len(args) > 1 else "")
            return sub in s
        if name == "starts-with":
            s, prefix = (_to_string(args[0]) if args else ""), (_to_string(args[1]) if len(args) > 1 else "")
            return s.startswith(prefix)
        if name == "normalize-space":
            s = _to_string(args[0]) if args else _to_string(ctx)
            return " ".join(s.split())
        if name == "string-length":
            return float(len(_to_string(args[0]) if args else _to_string(ctx)))
        if name == "substring":
            s = _to_string(args[0]) if args else ""
            start = int(_to_number(args[1])) - 1 if len(args) > 1 else 0
            if len(args) > 2:
                length = int(_to_number(args[2]))
                return s[max(start, 0): start + length]
            return s[max(start, 0):]
        if name == "translate":
            s = _to_string(args[0]) if args else ""
            frm = _to_string(args[1]) if len(args) > 1 else ""
            to = _to_string(args[2]) if len(args) > 2 else ""
            table = str.maketrans(frm, to.ljust(len(frm), "")[:len(frm)])
            return s.translate(table)
        if name == "sum":
            nodes = args[0] if args and isinstance(args[0], list) else []
            return sum(_to_number(_string_value(n)) for n in nodes)
        if name == "floor":
            import math
            return float(math.floor(_to_number(args[0]))) if args else 0.0
        if name == "ceiling":
            import math
            return float(math.ceil(_to_number(args[0]))) if args else 0.0
        if name == "round":
            return float(round(_to_number(args[0]))) if args else 0.0
        # Node-type functions used as paths — return matching children of ctx
        if name in ("text", "comment", "node", "processing-instruction"):
            test = name + "()"
            return [c for c in ctx._children if XPathEvaluator._test_static(test, c)]

        # ── XPath 2.0 / EXSLT additions ──────────────────────────────
        if name in ("upper-case", "lower-case"):
            s = _to_string(args[0]) if args else ""
            return s.upper() if name == "upper-case" else s.lower()
        if name == "matches":
            s = _to_string(args[0]) if args else ""
            pat = _to_string(args[1]) if len(args) > 1 else ""
            flags_s = _to_string(args[2]) if len(args) > 2 else ""
            rflags = 0
            if "i" in flags_s: rflags |= re.IGNORECASE
            if "s" in flags_s: rflags |= re.DOTALL
            if "m" in flags_s: rflags |= re.MULTILINE
            try:
                return bool(re.search(pat, s, rflags))
            except re.error:
                return False
        if name == "replace":
            s = _to_string(args[0]) if args else ""
            pat = _to_string(args[1]) if len(args) > 1 else ""
            rep = _to_string(args[2]) if len(args) > 2 else ""
            try:
                return re.sub(pat, rep, s)
            except re.error:
                return s
        if name == "ends-with":
            s = _to_string(args[0]) if args else ""
            suffix = _to_string(args[1]) if len(args) > 1 else ""
            return s.endswith(suffix)
        if name == "substring-before":
            s = _to_string(args[0]) if args else ""
            sep = _to_string(args[1]) if len(args) > 1 else ""
            idx = s.find(sep)
            return s[:idx] if idx != -1 else ""
        if name == "substring-after":
            s = _to_string(args[0]) if args else ""
            sep = _to_string(args[1]) if len(args) > 1 else ""
            idx = s.find(sep)
            return s[idx + len(sep):] if idx != -1 else ""
        if name == "empty":
            val = args[0] if args else []
            return not _to_bool(val)
        if name == "exists":
            val = args[0] if args else []
            return _to_bool(val)
        if name == "reverse":
            lst = args[0] if args and isinstance(args[0], list) else []
            return list(reversed(lst))
        if name == "min":
            lst = args[0] if args and isinstance(args[0], list) else []
            nums = [_to_number(_string_value(n) if isinstance(n, Node) or hasattr(n, 'data') else _to_string(n)) for n in lst]
            return min(nums) if nums else float("nan")
        if name == "max":
            lst = args[0] if args and isinstance(args[0], list) else []
            nums = [_to_number(_string_value(n) if isinstance(n, Node) or hasattr(n, 'data') else _to_string(n)) for n in lst]
            return max(nums) if nums else float("nan")
        if name == "abs":
            return abs(_to_number(args[0])) if args else 0.0
        if name == "distinct-values":
            lst = args[0] if args and isinstance(args[0], list) else []
            seen: set[str] = set()
            result: list = []
            for n in lst:
                v = _to_string(n)
                if v not in seen:
                    seen.add(v)
                    result.append(n)
            return result

        raise XPathError(f"Unknown XPath function: {name}()")


class _AttrProxy:
    """Lightweight proxy to represent an attribute as a node for XPath."""
    node_type = 2  # ATTRIBUTE

    def __init__(self, name: str, value: str, owner: Element) -> None:
        self.name = name
        self.value = value
        self.parent = owner
        self._children: list = []
        self.data = value  # for _string_value

    def iter(self):
        yield self


# ---------------------------------------------------------------------------
# Convenience function
# ---------------------------------------------------------------------------

def xpath(expr: str, context: Node) -> XPathResult:
    """
    Evaluate an XPath expression against a node.

    Returns a list of nodes, a string, a float, or a bool.
    """
    ev = XPathEvaluator(context)
    return ev.evaluate(expr, context)
