"""
pyxml.serializers — Serialize a Document/Element tree back to a string.
"""

from __future__ import annotations
from io import StringIO
from typing import Optional

from pyxml.node import (
    Node, Document, Element, Text, CDataSection, Comment,
    ProcessingInstruction, DocumentType, NodeType,
)

# Characters that must be escaped in XML text/attribute values
_XML_ESCAPE_TEXT = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;"})
_XML_ESCAPE_ATTR_DQ = str.maketrans({"&": "&amp;", "<": "&lt;", '"': "&quot;"})
_XML_ESCAPE_ATTR_SQ = str.maketrans({"&": "&amp;", "<": "&lt;", "'": "&apos;"})

# HTML void elements
_HTML_VOID = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})

# HTML raw-text elements (content must not be escaped)
_HTML_RAW = frozenset({"script", "style"})

# HTML boolean attributes
_HTML_BOOL_ATTRS = frozenset({
    "allowfullscreen", "async", "autofocus", "autoplay", "checked",
    "controls", "default", "defer", "disabled", "formnovalidate",
    "hidden", "ismap", "loop", "multiple", "muted", "nomodule",
    "novalidate", "open", "readonly", "required", "reversed",
    "selected", "typemustmatch",
})


class XMLSerializer:
    """
    Serialise a Document or any Node subtree to an XML string.

    Options
    -------
    indent : str | None
        Indentation string per level (e.g. "  " or "\\t").
        None → compact output (no added whitespace).
    xml_declaration : bool
        Emit ``<?xml version="1.0" encoding="…"?>`` header.
    encoding : str
        Encoding declared in the XML declaration (default "utf-8").
    short_empty_elements : bool
        Use ``<tag/>`` for elements with no children (default True).
    """

    def __init__(
        self,
        indent: Optional[str] = None,
        xml_declaration: bool = True,
        encoding: str = "utf-8",
        short_empty_elements: bool = True,
    ) -> None:
        self.indent = indent
        self.xml_declaration = xml_declaration
        self.encoding = encoding
        self.short_empty_elements = short_empty_elements

    def serialize(self, node: Node) -> str:
        buf = StringIO()
        if isinstance(node, Document):
            self._write_document(node, buf)
        else:
            self._write_node(node, buf, level=0)
        return buf.getvalue()

    def serialize_to_bytes(self, node: Node) -> bytes:
        return self.serialize(node).encode(self.encoding)

    # ------------------------------------------------------------------

    def _write_document(self, doc: Document, buf: StringIO) -> None:
        if self.xml_declaration:
            standalone = ""
            if doc.standalone is not None:
                standalone = ' standalone="{}"'.format("yes" if doc.standalone else "no")
            buf.write(f'<?xml version="{doc.version}" encoding="{doc.encoding}"{standalone}?>\n')
        for child in doc._children:
            self._write_node(child, buf, level=0)

    def _write_node(self, node: Node, buf: StringIO, level: int) -> None:
        nl = self.indent is not None
        pad = (self.indent * level) if self.indent else ""

        if isinstance(node, DocumentType):
            self._write_doctype(node, buf, pad, nl)
        elif isinstance(node, ProcessingInstruction):
            buf.write(f"{pad}<?{node.target}")
            if node.data:
                buf.write(f" {node.data}")
            buf.write("?>" + ("\n" if nl else ""))
        elif isinstance(node, Comment):
            buf.write(f"{pad}<!--{node.data}-->" + ("\n" if nl else ""))
        elif isinstance(node, CDataSection):
            buf.write(f"{pad}<![CDATA[{node.data}]]>" + ("\n" if nl else ""))
        elif isinstance(node, Text):
            text = node.data.translate(_XML_ESCAPE_TEXT)
            if self.indent:
                text = text.strip()
                if text:
                    buf.write(f"{pad}{text}")
            else:
                buf.write(text)
        elif isinstance(node, Element):
            self._write_element(node, buf, level)

    def _write_element(self, el: Element, buf: StringIO, level: int) -> None:
        nl = self.indent is not None
        pad = (self.indent * level) if self.indent else ""

        # Namespace declarations + attributes
        attr_str = self._build_attrs(el)

        has_children = bool(el._children)
        if not has_children and self.short_empty_elements:
            buf.write(f"{pad}<{el.tag}{attr_str}/>" + ("\n" if nl else ""))
            return

        buf.write(f"{pad}<{el.tag}{attr_str}>")

        # Children
        only_text = (
            len(el._children) == 1 and isinstance(el._children[0], Text)
        )
        if only_text and not nl:
            text = el._children[0].data.translate(_XML_ESCAPE_TEXT)
            buf.write(text)
        elif only_text and nl:
            text = el._children[0].data.strip().translate(_XML_ESCAPE_TEXT)
            buf.write(text)
        else:
            if nl:
                buf.write("\n")
            for child in el._children:
                self._write_node(child, buf, level + 1)
            if nl:
                buf.write(pad)

        buf.write(f"</{el.tag}>" + ("\n" if nl else ""))

    def _build_attrs(self, el: Element) -> str:
        parts: list[str] = []
        # Namespace declarations first
        for prefix, uri in el.ns_map.items():
            if prefix:
                parts.append(f' xmlns:{prefix}="{uri}"')
            else:
                parts.append(f' xmlns="{uri}"')
        for k, v in el.attrs.items():
            escaped = v.translate(_XML_ESCAPE_ATTR_DQ)
            parts.append(f' {k}="{escaped}"')
        return "".join(parts)

    def _write_doctype(self, dt: DocumentType, buf: StringIO, pad: str, nl: bool) -> None:
        buf.write(f"{pad}<!DOCTYPE {dt.name}")
        if dt.public_id:
            buf.write(f' PUBLIC "{dt.public_id}" "{dt.system_id}"')
        elif dt.system_id:
            buf.write(f' SYSTEM "{dt.system_id}"')
        if dt.entities:
            buf.write(" [\n")
            for name, val in dt.entities.items():
                buf.write(f'  <!ENTITY {name} "{val}">\n')
            buf.write("]")
        buf.write(">" + ("\n" if nl else ""))


class HTMLSerializer:
    """
    Serialise a Document or Element tree to an HTML string.

    Differs from XMLSerializer:
    - No XML declaration
    - Void elements get no closing tag
    - Boolean attributes emitted without value
    - Raw text elements (script/style) not escaped
    - Always emits ``<!DOCTYPE html>`` if doc.doctype is set
    """

    def __init__(self, indent: Optional[str] = None) -> None:
        self.indent = indent

    def serialize(self, node: Node) -> str:
        buf = StringIO()
        if isinstance(node, Document):
            self._write_document(node, buf)
        else:
            self._write_node(node, buf, 0)
        return buf.getvalue()

    def _write_document(self, doc: Document, buf: StringIO) -> None:
        if doc.doctype:
            buf.write(f"<!DOCTYPE {doc.doctype.name}>\n")
        for child in doc._children:
            if isinstance(child, DocumentType):
                continue
            self._write_node(child, buf, 0)

    def _write_node(self, node: Node, buf: StringIO, level: int) -> None:
        nl = self.indent is not None
        pad = (self.indent * level) if self.indent else ""

        if isinstance(node, Comment):
            buf.write(f"{pad}<!--{node.data}-->" + ("\n" if nl else ""))
        elif isinstance(node, ProcessingInstruction):
            buf.write(f"{pad}<?{node.target} {node.data}?>" + ("\n" if nl else ""))
        elif isinstance(node, Text):
            text = node.data
            if self.indent:
                text = text.strip()
            if text:
                buf.write(f"{pad}{text.translate(_XML_ESCAPE_TEXT)}")
        elif isinstance(node, Element):
            self._write_element(node, buf, level)

    def _write_element(self, el: Element, buf: StringIO, level: int) -> None:
        nl = self.indent is not None
        pad = (self.indent * level) if self.indent else ""
        tag = el.tag.lower()

        attr_str = self._build_attrs(el)
        buf.write(f"{pad}<{tag}{attr_str}>")

        if tag in _HTML_VOID:
            if nl:
                buf.write("\n")
            return

        if tag in _HTML_RAW:
            raw = "".join(
                c.data for c in el._children
                if isinstance(c, Text)
            )
            buf.write(raw)
            buf.write(f"</{tag}>" + ("\n" if nl else ""))
            return

        only_text = (
            len(el._children) == 1 and isinstance(el._children[0], Text)
        )
        if only_text:
            text = el._children[0].data
            if nl:
                text = text.strip()
            buf.write(text.translate(_XML_ESCAPE_TEXT))
        else:
            if nl and el._children:
                buf.write("\n")
            for child in el._children:
                self._write_node(child, buf, level + 1)
            if nl and el._children:
                buf.write(pad)

        buf.write(f"</{tag}>" + ("\n" if nl else ""))

    def _build_attrs(self, el: Element) -> str:
        parts: list[str] = []
        for k, v in el.attrs.items():
            k_lower = k.lower()
            if k_lower in _HTML_BOOL_ATTRS and (v == k_lower or v == ""):
                parts.append(f" {k}")
            else:
                escaped = v.translate(_XML_ESCAPE_ATTR_DQ)
                parts.append(f' {k}="{escaped}"')
        return "".join(parts)
