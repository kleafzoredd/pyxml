"""
pyxml.node — Core DOM node types.
"""

from __future__ import annotations
from enum import IntEnum
from typing import Iterator, Optional


class NodeType(IntEnum):
    ELEMENT = 1
    ATTRIBUTE = 2
    TEXT = 3
    CDATA_SECTION = 4
    COMMENT = 8
    DOCUMENT = 9
    DOCUMENT_TYPE = 10
    PROCESSING_INSTRUCTION = 7


class Node:
    """Base class for all DOM nodes."""

    node_type: NodeType

    def __init__(self) -> None:
        self.parent: Optional[Node] = None
        self._children: list[Node] = []

    # ------------------------------------------------------------------ tree

    @property
    def children(self) -> list[Node]:
        return list(self._children)

    def append_child(self, node: Node) -> Node:
        node.parent = self
        self._children.append(node)
        return node

    def remove_child(self, node: Node) -> Node:
        self._children.remove(node)
        node.parent = None
        return node

    def insert_before(self, new_node: Node, ref_node: Node) -> Node:
        idx = self._children.index(ref_node)
        self._children.insert(idx, new_node)
        new_node.parent = self
        return new_node

    @property
    def first_child(self) -> Optional[Node]:
        return self._children[0] if self._children else None

    @property
    def last_child(self) -> Optional[Node]:
        return self._children[-1] if self._children else None

    @property
    def next_sibling(self) -> Optional[Node]:
        if self.parent is None:
            return None
        siblings = self.parent._children
        idx = siblings.index(self)
        return siblings[idx + 1] if idx + 1 < len(siblings) else None

    @property
    def prev_sibling(self) -> Optional[Node]:
        if self.parent is None:
            return None
        siblings = self.parent._children
        idx = siblings.index(self)
        return siblings[idx - 1] if idx > 0 else None

    # ----------------------------------------------------------------- iter

    def iter(self) -> Iterator[Node]:
        """Depth-first iteration over this node and all descendants."""
        yield self
        for child in self._children:
            yield from child.iter()

    def iter_elements(self) -> Iterator[Element]:
        for node in self.iter():
            if isinstance(node, Element):
                yield node

    # ----------------------------------------------------------------- misc

    def clone(self, deep: bool = True) -> Node:
        raise NotImplementedError

    @property
    def text_content(self) -> str:
        parts: list[str] = []
        for node in self.iter():
            if isinstance(node, (Text, CDataSection)):
                parts.append(node.data)
        return "".join(parts)


# ---------------------------------------------------------------------------


class Document(Node):
    node_type = NodeType.DOCUMENT

    def __init__(self) -> None:
        super().__init__()
        self.doctype: Optional[DocumentType] = None
        self.encoding: str = "utf-8"
        self.version: str = "1.0"
        self.standalone: Optional[bool] = None

    @property
    def root(self) -> Optional[Element]:
        for child in self._children:
            if isinstance(child, Element):
                return child
        return None

    def create_element(self, tag: str, ns: Optional[str] = None) -> Element:
        el = Element(tag, ns=ns)
        return el

    def create_text(self, data: str) -> Text:
        return Text(data)

    def create_comment(self, data: str) -> Comment:
        return Comment(data)

    def create_cdata(self, data: str) -> CDataSection:
        return CDataSection(data)

    def create_pi(self, target: str, data: str = "") -> ProcessingInstruction:
        return ProcessingInstruction(target, data)

    def clone(self, deep: bool = True) -> Document:
        doc = Document()
        doc.encoding = self.encoding
        doc.version = self.version
        doc.standalone = self.standalone
        if deep:
            for child in self._children:
                doc.append_child(child.clone(deep=True))
        return doc

    def __repr__(self) -> str:
        root = self.root
        return f"<Document root={root.tag!r}>" if root else "<Document (empty)>"


class Element(Node):
    node_type = NodeType.ELEMENT

    def __init__(self, tag: str, ns: Optional[str] = None) -> None:
        super().__init__()
        self.tag = tag
        self.ns = ns  # namespace URI
        self.attrs: dict[str, str] = {}
        self.ns_map: dict[str, str] = {}  # prefix -> URI

    # ---------------------------------------------------------- attributes

    def get(self, attr: str, default: Optional[str] = None) -> Optional[str]:
        return self.attrs.get(attr, default)

    def set(self, attr: str, value: str) -> None:
        self.attrs[attr] = value

    def has(self, attr: str) -> bool:
        return attr in self.attrs

    def remove_attr(self, attr: str) -> None:
        self.attrs.pop(attr, None)

    # --------------------------------------------------------- convenience

    @property
    def text(self) -> str:
        """Direct text content (first Text child only)."""
        for child in self._children:
            if isinstance(child, Text):
                return child.data
        return ""

    @text.setter
    def text(self, value: str) -> None:
        # Remove existing text children, add new one
        self._children = [c for c in self._children if not isinstance(c, Text)]
        if value:
            t = Text(value)
            t.parent = self
            self._children.insert(0, t)

    def find(self, tag: str) -> Optional[Element]:
        """Find first child element with given tag."""
        for child in self._children:
            if isinstance(child, Element) and child.tag == tag:
                return child
        return None

    def find_all(self, tag: str) -> list[Element]:
        """Find all child elements with given tag."""
        return [c for c in self._children if isinstance(c, Element) and c.tag == tag]

    def find_recursive(self, tag: str) -> Optional[Element]:
        for el in self.iter_elements():
            if el.tag == tag and el is not self:
                return el
        return None

    def find_all_recursive(self, tag: str) -> list[Element]:
        return [el for el in self.iter_elements() if el.tag == tag and el is not self]

    def clone(self, deep: bool = True) -> Element:
        el = Element(self.tag, ns=self.ns)
        el.attrs = dict(self.attrs)
        el.ns_map = dict(self.ns_map)
        if deep:
            for child in self._children:
                el.append_child(child.clone(deep=True))
        return el

    def __repr__(self) -> str:
        attrs = " ".join(f'{k}="{v}"' for k, v in self.attrs.items())
        return f"<Element <{self.tag}{' ' + attrs if attrs else ''}>>"


class Text(Node):
    node_type = NodeType.TEXT

    def __init__(self, data: str) -> None:
        super().__init__()
        self.data = data

    def clone(self, deep: bool = True) -> Text:
        return Text(self.data)

    def __repr__(self) -> str:
        preview = self.data[:30].replace("\n", "\\n")
        return f"<Text {preview!r}>"


class CDataSection(Node):
    node_type = NodeType.CDATA_SECTION

    def __init__(self, data: str) -> None:
        super().__init__()
        self.data = data

    def clone(self, deep: bool = True) -> CDataSection:
        return CDataSection(self.data)

    def __repr__(self) -> str:
        return f"<CData {self.data[:30]!r}>"


class Comment(Node):
    node_type = NodeType.COMMENT

    def __init__(self, data: str) -> None:
        super().__init__()
        self.data = data

    def clone(self, deep: bool = True) -> Comment:
        return Comment(self.data)

    def __repr__(self) -> str:
        return f"<Comment {self.data[:30]!r}>"


class ProcessingInstruction(Node):
    node_type = NodeType.PROCESSING_INSTRUCTION

    def __init__(self, target: str, data: str = "") -> None:
        super().__init__()
        self.target = target
        self.data = data

    def clone(self, deep: bool = True) -> ProcessingInstruction:
        return ProcessingInstruction(self.target, self.data)

    def __repr__(self) -> str:
        return f"<PI {self.target!r} {self.data!r}>"


class DocumentType(Node):
    node_type = NodeType.DOCUMENT_TYPE

    def __init__(self, name: str, public_id: str = "", system_id: str = "") -> None:
        super().__init__()
        self.name = name
        self.public_id = public_id
        self.system_id = system_id
        self.entities: dict[str, str] = {}

    def clone(self, deep: bool = True) -> DocumentType:
        dt = DocumentType(self.name, self.public_id, self.system_id)
        dt.entities = dict(self.entities)
        return dt

    def __repr__(self) -> str:
        return f"<DocumentType {self.name!r}>"


# ---------------------------------------------------------------------------
# Monkey-patch Element with convenience methods added after xpath/css imports
# to avoid circular imports.  Called once from pyxml/__init__.py.
# ---------------------------------------------------------------------------

def _enhance_element() -> None:
    """Add xpath(), css(), __iter__, __getitem__, __eq__ to Element."""

    def __iter__(self):
        """Iterate over direct child Elements."""
        return (c for c in self._children if isinstance(c, Element))

    def __bool__(self):
        """Elements are always truthy (even if empty)."""
        return True

    def __len__(self):
        """Number of direct child Elements."""
        return sum(1 for c in self._children if isinstance(c, Element))

    def __contains__(self, tag: str):
        return self.find(tag) is not None

    def __getitem__(self, key):
        """
        el['attr']          → attribute value (str or None)
        el[0], el[-1]       → nth child Element
        el['tag']           → first child with that tag (if not an attr)
        """
        if isinstance(key, int):
            kids = [c for c in self._children if isinstance(c, Element)]
            return kids[key]
        # Try attribute first, then child tag
        if key in self.attrs:
            return self.attrs[key]
        child = self.find(key)
        if child is not None:
            return child
        raise KeyError(key)

    def __setitem__(self, key: str, value: str) -> None:
        """el['attr'] = 'value'"""
        self.set(key, value)

    def __delitem__(self, key: str) -> None:
        self.remove_attr(key)

    def __eq__(self, other) -> bool:
        """Deep structural equality (ignores parent pointers)."""
        if not isinstance(other, Element):
            return NotImplemented
        if self.tag != other.tag or self.attrs != other.attrs:
            return False
        self_kids = [c for c in self._children if not isinstance(c, type(None))]
        other_kids = [c for c in other._children if not isinstance(c, type(None))]
        if len(self_kids) != len(other_kids):
            return False
        for a, b in zip(self_kids, other_kids):
            if type(a) != type(b):
                return False
            if isinstance(a, Element) and a != b:
                return False
            if hasattr(a, "data") and a.data != b.data:
                return False
        return True

    def xpath(self, expr: str):
        """Evaluate an XPath expression with this element as context."""
        from pyxml.xpath import xpath as _x
        return _x(expr, self)

    def css(self, selector: str):
        """Select descendants using a CSS selector string."""
        from pyxml.css import css_select
        return css_select(selector, self)

    def css_one(self, selector: str):
        """Return first CSS-matching descendant or None."""
        from pyxml.css import css_select_one
        return css_select_one(selector, self)

    def to_dict(self, **kwargs):
        """Convert to a nested dict."""
        from pyxml.convert import to_dict
        return to_dict(self, **kwargs)

    def to_json(self, **kwargs) -> str:
        """Convert to a JSON string."""
        from pyxml.convert import to_json
        return to_json(self, **kwargs)

    def find_ns(self, tag: str, ns: str) -> object:
        """Find first child element matching tag in namespace URI."""
        for child in self._children:
            if isinstance(child, Element) and child.tag == tag and child.ns == ns:
                return child
        return None

    def find_all_ns(self, tag: str, ns: str) -> list:
        """Find all child elements matching tag in namespace URI."""
        return [c for c in self._children
                if isinstance(c, Element) and c.tag == tag and c.ns == ns]

    def find_clark(self, clark: str) -> object:
        """Find using Clark notation {ns}tag. E.g. find_clark('{http://...}item')."""
        if clark.startswith('{'):
            end = clark.index('}')
            ns = clark[1:end]
            tag = clark[end+1:]
            return self.find_ns(tag, ns)
        return self.find(clark)

    def find_all_clark(self, clark: str) -> list:
        """Find all using Clark notation {ns}tag."""
        if clark.startswith('{'):
            end = clark.index('}')
            ns = clark[1:end]
            tag = clark[end+1:]
            return self.find_all_ns(tag, ns)
        return self.find_all(clark)

    for name, fn in [
        ("__bool__", __bool__),
        ("__iter__", __iter__),
        ("__len__", __len__),
        ("__contains__", __contains__),
        ("__getitem__", __getitem__),
        ("__setitem__", __setitem__),
        ("__delitem__", __delitem__),
        ("__eq__", __eq__),
        ("xpath", xpath),
        ("css", css),
        ("css_one", css_one),
        ("to_dict", to_dict),
        ("to_json", to_json),
        ("find_ns", find_ns),
        ("find_all_ns", find_all_ns),
        ("find_clark", find_clark),
        ("find_all_clark", find_all_clark),
    ]:
        setattr(Element, name, fn)


# Also enhance Document
def _enhance_document() -> None:
    def xpath(self, expr: str):
        from pyxml.xpath import xpath as _x
        return _x(expr, self)

    def css(self, selector: str):
        from pyxml.css import css_select
        return css_select(selector, self)

    def css_one(self, selector: str):
        from pyxml.css import css_select_one
        return css_select_one(selector, self)

    for name, fn in [("xpath", xpath), ("css", css), ("css_one", css_one)]:
        setattr(Document, name, fn)
