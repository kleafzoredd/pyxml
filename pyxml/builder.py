"""
pyxml.builder — Fluent XML/HTML tree builder.

Usage::

    from pyxml.builder import E, Doc

    # Quick element construction
    el = E.person(id="1", _text="Alice")
    # → <person id="1">Alice</person>

    # Nested
    doc = Doc("root")[
        E.users[
            E.user(id="1")["Alice"],
            E.user(id="2")["Bob"],
        ],
        E.config[
            E.debug["false"],
        ],
    ]

    # Context-manager style
    with Doc("html") as doc:
        with doc.node("head"):
            doc.tag("title", _text="My page")
        with doc.node("body"):
            doc.tag("h1", _class="title", _text="Hello")
            doc.tag("p", _text="World")

    xml = doc.to_xml(indent="  ")
"""

from __future__ import annotations
from typing import Optional, Union
from pyxml.node import Document, Element, Text, Comment, ProcessingInstruction


# ---------------------------------------------------------------------------
# ElementBuilder  — wraps an Element, provides [] and () chaining
# ---------------------------------------------------------------------------

class ElementBuilder:
    """
    Wraps an Element and provides a fluent API.

        E.div(id="x", _class="box")["Hello", E.span["world"]]

    Attribute names starting with ``_`` have the underscore stripped
    (allows using Python reserved words like ``_class``, ``_for``).
    The special kwarg ``_text`` sets the element's text content directly.
    """

    def __init__(self, el: Element) -> None:
        self._el = el

    # ---------------------------------------------------------------- attrs

    def __call__(self, **kwargs) -> "ElementBuilder":
        """Set attributes. ``_name`` → ``name`` (strips leading underscore)."""
        for k, v in kwargs.items():
            attr = k.lstrip("_")
            if attr == "text":
                self._el.text = str(v)
            else:
                self._el.set(attr, str(v))
        return self

    # ---------------------------------------------------------------- children

    def __getitem__(self, items) -> "ElementBuilder":
        """
        Append children.  Items can be:
        - str / int / float  → Text node
        - ElementBuilder     → unwrapped Element
        - Element            → appended directly
        - list / tuple       → iterated
        """
        if not isinstance(items, (list, tuple)):
            items = (items,)
        for item in items:
            self._append(item)
        return self

    def _append(self, item) -> None:
        if isinstance(item, ElementBuilder):
            self._el.append_child(item._el)
        elif isinstance(item, Element):
            self._el.append_child(item)
        elif isinstance(item, str):
            self._el.append_child(Text(item))
        elif isinstance(item, (int, float)):
            self._el.append_child(Text(str(item)))
        elif isinstance(item, (list, tuple)):
            for sub in item:
                self._append(sub)

    # ---------------------------------------------------------------- helpers

    def comment(self, text: str) -> "ElementBuilder":
        self._el.append_child(Comment(text))
        return self

    def pi(self, target: str, data: str = "") -> "ElementBuilder":
        self._el.append_child(ProcessingInstruction(target, data))
        return self

    # ---------------------------------------------------------------- build

    @property
    def element(self) -> Element:
        return self._el

    def to_xml(self, indent: Optional[str] = None,
               xml_declaration: bool = False) -> str:
        from pyxml.serializers import XMLSerializer
        return XMLSerializer(indent=indent,
                             xml_declaration=xml_declaration).serialize(self._el)

    def to_html(self, indent: Optional[str] = None) -> str:
        from pyxml.serializers import HTMLSerializer
        return HTMLSerializer(indent=indent).serialize(self._el)

    def __repr__(self) -> str:
        return repr(self._el)


# ---------------------------------------------------------------------------
# E — magic factory that creates ElementBuilders by attribute access
# ---------------------------------------------------------------------------

class _ElementFactory:
    """
    ``E.tag(attr=val)[children]`` — creates an ElementBuilder.

    Usage::

        E.div(id="main")[
            E.h1["Title"],
            E.p["Body text"],
        ]
    """

    def __getattr__(self, tag: str) -> ElementBuilder:
        return ElementBuilder(Element(tag))

    def __call__(self, tag: str, **kwargs) -> ElementBuilder:
        b = ElementBuilder(Element(tag))
        if kwargs:
            b(**kwargs)
        return b


E = _ElementFactory()


# ---------------------------------------------------------------------------
# Doc — builds a full Document with context-manager support
# ---------------------------------------------------------------------------

class Doc:
    """
    Fluent Document builder.

    Two modes:

    1. Bracket notation::

        doc = Doc("root")[
            E.child["text"],
        ]

    2. Context-manager notation::

        with Doc("html") as b:
            with b.node("body"):
                b.tag("p", _text="Hello")
        doc = b.document
    """

    def __init__(self, root_tag: str, version: str = "1.0",
                 encoding: str = "utf-8",
                 standalone: Optional[bool] = None) -> None:
        self.document = Document()
        self.document.version = version
        self.document.encoding = encoding
        self.document.standalone = standalone
        self._root_el = Element(root_tag)
        self.document.append_child(self._root_el)
        self._stack: list[Element] = [self._root_el]

    # ---------------------------------------------------------------- []

    def __getitem__(self, items) -> "Doc":
        """Append children to root (or current context element)."""
        if not isinstance(items, (list, tuple)):
            items = (items,)
        parent = self._stack[-1]
        for item in items:
            _append_to(parent, item)
        return self

    # ---------------------------------------------------------------- context manager

    def __enter__(self) -> "Doc":
        return self

    def __exit__(self, *_) -> None:
        pass

    def node(self, tag: str, **attrs) -> "_NodeContext":
        """Open a child element as a context manager."""
        el = Element(tag)
        for k, v in attrs.items():
            el.set(k.lstrip("_"), str(v))
        self._stack[-1].append_child(el)
        self._stack.append(el)
        return _NodeContext(self, el)

    def tag(self, tag: str, **kwargs) -> "Doc":
        """Add a leaf element to current context."""
        el = Element(tag)
        for k, v in kwargs.items():
            attr = k.lstrip("_")
            if attr == "text":
                el.text = str(v)
            else:
                el.set(attr, str(v))
        self._stack[-1].append_child(el)
        return self

    def text(self, data: str) -> "Doc":
        """Add a text node to current context."""
        self._stack[-1].append_child(Text(data))
        return self

    def comment(self, data: str) -> "Doc":
        self._stack[-1].append_child(Comment(data))
        return self

    def _pop(self) -> None:
        if len(self._stack) > 1:
            self._stack.pop()

    # ---------------------------------------------------------------- output

    def to_xml(self, indent: Optional[str] = None,
               xml_declaration: bool = True) -> str:
        from pyxml.serializers import XMLSerializer
        return XMLSerializer(indent=indent,
                             xml_declaration=xml_declaration).serialize(self.document)

    def to_html(self, indent: Optional[str] = None) -> str:
        from pyxml.serializers import HTMLSerializer
        return HTMLSerializer(indent=indent).serialize(self.document)

    def __repr__(self) -> str:
        return f"Doc(root={self._root_el.tag!r})"


class _NodeContext:
    def __init__(self, doc: Doc, el: Element) -> None:
        self._doc = doc
        self._el  = el

    def __enter__(self) -> "Doc":
        return self._doc

    def __exit__(self, *_) -> None:
        self._doc._pop()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _append_to(parent: Element, item) -> None:
    if isinstance(item, ElementBuilder):
        parent.append_child(item._el)
    elif isinstance(item, Element):
        parent.append_child(item)
    elif isinstance(item, str):
        parent.append_child(Text(item))
    elif isinstance(item, (int, float)):
        parent.append_child(Text(str(item)))
    elif isinstance(item, (list, tuple)):
        for sub in item:
            _append_to(parent, sub)
