"""
pyxml.css — CSS selector engine for pyxml Document/Element trees.

Supported selectors
-------------------
    tag                 element by tag name
    *                   any element
    #id                 [id="..."]
    .class              [class~="..."]
    [attr]              attribute exists
    [attr=val]          attribute equals
    [attr~=val]         attribute word-list contains val
    [attr|=val]         attribute equals val or starts with val-
    [attr^=val]         attribute starts with val
    [attr$=val]         attribute ends with val
    [attr*=val]         attribute contains val
    A B                 descendant
    A > B               direct child
    A + B               adjacent sibling
    A ~ B               general sibling
    A, B                union (multiple selectors)
    :first-child        first child element
    :last-child         last child element
    :nth-child(n)       nth child (1-based)
    :nth-child(odd/even)
    :nth-child(an+b)
    :first-of-type
    :last-of-type
    :nth-of-type(...)
    :only-child
    :only-of-type
    :empty              element with no child elements or text
    :not(selector)      negation
    :root               root element of document
    :has(selector)      element that contains matching descendant

Usage::

    from pyxml.css import css_select, css_select_one

    doc = pyxml.parse_html(html_source)
    links = css_select('a[href]', doc)
    hero  = css_select_one('#hero h1.title', doc)
    rows  = css_select('table > tbody > tr:nth-child(odd)', doc)
"""

from __future__ import annotations
import re
from typing import Optional
from pyxml.node import Node, Element, Document


# ---------------------------------------------------------------------------
# Tokeniser
# ---------------------------------------------------------------------------

_TOK_RE = re.compile(
    r"\s*(?:"
    r"(,)"                                          # 1 comma
    r"|(\s+(?=[^\s,+~>]))"                          # 2 descendant (whitespace)
    r"|([>+~])"                                     # 3 combinator
    r"|(#[A-Za-z_][A-Za-z0-9_\-]*)"                # 4 id
    r"|(\.[A-Za-z_][A-Za-z0-9_\-]*)"               # 5 class
    r"|(::[A-Za-z_][A-Za-z0-9_\-]*)"               # 6 pseudo-element (ignored)
    r"|(:not\([^)]+\))"                             # 7 :not(...)
    r"|(:has\([^)]+\))"                             # 8 :has(...)
    r"|(:nth-(?:child|of-type|last-child|last-of-type)\([^)]+\))"  # 9 nth
    r"|(:(?:first|last)-(?:child|of-type))"         # 10 positional pseudo
    r"|(:(?:only-child|only-of-type|empty|root))"   # 11 simple pseudo
    r"|(\[[^\]]+\])"                                # 12 attribute selector
    r"|([A-Za-z_][A-Za-z0-9_\-]*|\*)"              # 13 tag / *
    r")\s*"
)


def _tokenize(sel: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    pos = 0
    kinds = [
        "comma", "desc", "comb", "id", "cls", "pseudo-elem",
        "not", "has", "nth", "pos-pseudo", "simple-pseudo", "attr", "tag",
    ]
    while pos < len(sel):
        m = _TOK_RE.match(sel, pos)
        if not m:
            pos += 1
            continue
        if m.start() == m.end():
            pos += 1
            continue
        pos = m.end()
        for i, val in enumerate(m.groups()):
            if val is not None:
                kind = kinds[i]
                if kind == "desc" and not val.strip():
                    tokens.append(("desc", " "))
                elif kind != "pseudo-elem":
                    tokens.append((kind, val.strip()))
                break
    return tokens


# ---------------------------------------------------------------------------
# Simple selector (no combinators)
# ---------------------------------------------------------------------------

class _SimpleSelector:
    __slots__ = ("tag", "id", "classes", "attrs", "pseudos")

    def __init__(self) -> None:
        self.tag: Optional[str] = None      # None = any
        self.id: Optional[str] = None
        self.classes: list[str] = []
        self.attrs: list[tuple[str, str, str]] = []   # (attr, op, val)
        self.pseudos: list[tuple[str, str]] = []      # (name, arg)

    def matches(self, el: Element, root: Node) -> bool:
        if not isinstance(el, Element):
            return False
        if self.tag and self.tag != "*" and el.tag.lower() != self.tag.lower():
            return False
        if self.id is not None and el.attrs.get("id") != self.id:
            return False
        for cls in self.classes:
            if cls not in (el.attrs.get("class", "") or "").split():
                return False
        for attr, op, val in self.attrs:
            av = el.attrs.get(attr)
            if av is None:
                return False
            if op == "=" and av != val:
                return False
            if op == "~=" and val not in av.split():
                return False
            if op == "|=" and av != val and not av.startswith(val + "-"):
                return False
            if op == "^=" and not av.startswith(val):
                return False
            if op == "$=" and not av.endswith(val):
                return False
            if op == "*=" and val not in av:
                return False
        for name, arg in self.pseudos:
            if not self._check_pseudo(name, arg, el, root):
                return False
        return True

    def _check_pseudo(self, name: str, arg: str, el: Element, root: Node) -> bool:
        siblings = [c for c in (el.parent._children if el.parent else []) if isinstance(c, Element)]
        same_type = [s for s in siblings if s.tag == el.tag]

        if name == "first-child":
            return siblings and siblings[0] is el
        if name == "last-child":
            return siblings and siblings[-1] is el
        if name == "only-child":
            return len(siblings) == 1
        if name == "first-of-type":
            return same_type and same_type[0] is el
        if name == "last-of-type":
            return same_type and same_type[-1] is el
        if name == "only-of-type":
            return len(same_type) == 1
        if name == "empty":
            return not any(isinstance(c, Element) for c in el._children) and not el.text.strip()
        if name == "root":
            return el.parent is None or isinstance(el.parent, Document)
        if name in ("nth-child", "nth-last-child"):
            lst = siblings if "last" not in name else list(reversed(siblings))
            idx = lst.index(el) + 1 if el in lst else 0
            return _nth_match(arg, idx)
        if name in ("nth-of-type", "nth-last-of-type"):
            lst = same_type if "last" not in name else list(reversed(same_type))
            idx = lst.index(el) + 1 if el in lst else 0
            return _nth_match(arg, idx)
        if name == "not":
            parts = parse_selector_group(arg)
            return not _matches_any(el, parts, root)
        if name == "has":
            parts = parse_selector_group(arg)
            return bool(_select_all(el, parts))
        return False


def _nth_match(arg: str, idx: int) -> bool:
    arg = arg.strip()
    if arg == "odd":
        return idx % 2 == 1
    if arg == "even":
        return idx % 2 == 0
    try:
        return int(arg) == idx
    except ValueError:
        pass
    m = re.match(r"(-?\d*)n\s*([+-]\s*\d+)?", arg)
    if not m:
        return False
    a_s = m.group(1)
    b_s = (m.group(2) or "0").replace(" ", "")
    a = int(a_s) if a_s not in ("", "-", "+") else (-1 if a_s == "-" else 1)
    b = int(b_s)
    if a == 0:
        return idx == b
    n = (idx - b) / a
    return n >= 0 and n == int(n)


# ---------------------------------------------------------------------------
# Compound + complex selector parsing
# ---------------------------------------------------------------------------

def _parse_simple(tokens: list, pos: int) -> tuple[_SimpleSelector, int]:
    s = _SimpleSelector()
    while pos < len(tokens):
        kind, val = tokens[pos]
        if kind == "tag":
            s.tag = val if val != "*" else None
        elif kind == "id":
            s.id = val[1:]
        elif kind == "cls":
            s.classes.append(val[1:])
        elif kind == "attr":
            inner = val[1:-1]
            m = re.match(r"([A-Za-z0-9_\-]+)\s*([~|^$*]?=)\s*[\"']?([^\"'\]]*)[\"']?", inner)
            if m:
                s.attrs.append((m.group(1), m.group(2), m.group(3)))
            else:
                s.attrs.append((inner.strip(), "exists", ""))
        elif kind == "pos-pseudo":
            name = val[1:]
            s.pseudos.append((name, ""))
        elif kind == "simple-pseudo":
            s.pseudos.append((val[1:], ""))
        elif kind in ("nth",):
            m = re.match(r":([a-z\-]+)\((.+)\)", val)
            if m:
                s.pseudos.append((m.group(1), m.group(2)))
        elif kind == "not":
            m = re.match(r":not\((.+)\)", val)
            if m:
                s.pseudos.append(("not", m.group(1)))
        elif kind == "has":
            m = re.match(r":has\((.+)\)", val)
            if m:
                s.pseudos.append(("has", m.group(1)))
        else:
            break
        pos += 1
    return s, pos


# A "complex" selector is a sequence of simples joined by combinators
Combinator = str   # " ", ">", "+", "~"
ComplexSelector = list[tuple[Combinator, _SimpleSelector]]
SelectorGroup = list[ComplexSelector]


def parse_selector_group(sel: str) -> SelectorGroup:
    tokens = _tokenize(sel)
    groups: SelectorGroup = []
    current: ComplexSelector = []
    combinator: Combinator = " "   # default descendant
    pos = 0

    while pos < len(tokens):
        kind, val = tokens[pos]
        if kind == "comma":
            if current:
                groups.append(current)
            current = []
            combinator = " "
            pos += 1
        elif kind == "comb":
            combinator = val
            pos += 1
        elif kind == "desc":
            combinator = " "
            pos += 1
        else:
            simple, pos = _parse_simple(tokens, pos)
            current.append((combinator, simple))
            combinator = " "

    if current:
        groups.append(current)
    return groups


# ---------------------------------------------------------------------------
# Matching engine
# ---------------------------------------------------------------------------

def _matches_complex(el: Element, sel: ComplexSelector, root: Node) -> bool:
    """Check whether el matches a complex selector (right to left)."""
    if not sel:
        return False
    comb, simple = sel[-1]
    if not simple.matches(el, root):
        return False
    if len(sel) == 1:
        return True

    rest = sel[:-1]
    if comb == " ":   # descendant
        node = el.parent
        while node:
            if isinstance(node, Element) and _matches_complex(node, rest, root):
                return True
            node = node.parent
        return False
    elif comb == ">":  # child
        if el.parent and isinstance(el.parent, Element):
            return _matches_complex(el.parent, rest, root)
        return False
    elif comb == "+":  # adjacent sibling
        sib = el.prev_sibling
        while sib and not isinstance(sib, Element):
            sib = sib.prev_sibling
        if sib and isinstance(sib, Element):
            return _matches_complex(sib, rest, root)
        return False
    elif comb == "~":  # general sibling
        if el.parent:
            for sib in el.parent._children:
                if sib is el:
                    break
                if isinstance(sib, Element) and _matches_complex(sib, rest, root):
                    return True
        return False
    return False


def _matches_any(el: Element, groups: SelectorGroup, root: Node) -> bool:
    return any(_matches_complex(el, sel, root) for sel in groups)


def _select_all(context: Node, groups: SelectorGroup) -> list[Element]:
    root = context
    while root.parent:
        root = root.parent
    results: list[Element] = []
    seen: set[int] = set()
    for el in context.iter_elements():
        if el is context:
            continue
        if _matches_any(el, groups, root):
            if id(el) not in seen:
                seen.add(id(el))
                results.append(el)
    return results


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def css_select(selector: str, context: Node) -> list[Element]:
    """
    Return all elements matching ``selector`` within ``context``.

    Parameters
    ----------
    selector : str
        CSS selector string (comma-separated groups supported).
    context : Node
        Document or Element to search within.

    Returns
    -------
    list[Element]
        Elements in document order.
    """
    groups = parse_selector_group(selector)
    return _select_all(context, groups)


def css_select_one(selector: str, context: Node) -> Optional[Element]:
    """Return the first matching element, or None."""
    results = css_select(selector, context)
    return results[0] if results else None


def css_matches(selector: str, el: Element) -> bool:
    """Return True if ``el`` matches ``selector``."""
    root = el
    while root.parent:
        root = root.parent
    groups = parse_selector_group(selector)
    return _matches_any(el, groups, root)
