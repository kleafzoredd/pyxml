"""
pyxml.parsers.xml_parser — Hand-written recursive-descent XML parser.
Handles: XML declaration, namespaces, CDATA, comments, PIs, DTD stub,
         character references, predefined & custom entities.
"""

from __future__ import annotations
import re
from typing import Optional

from pyxml.node import (
    Document, Element, Text, CDataSection, Comment,
    ProcessingInstruction, DocumentType,
)


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class XMLParseError(Exception):
    def __init__(self, msg: str, line: int = 0, col: int = 0) -> None:
        super().__init__(f"[line {line}, col {col}] {msg}")
        self.line = line
        self.col = col


# ---------------------------------------------------------------------------
# Tokeniser / cursor helper
# ---------------------------------------------------------------------------

_PREDEFINED = {"amp": "&", "lt": "<", "gt": ">", "apos": "'", "quot": '"'}

_NAME_START = re.compile(r"[A-Za-z_\u00C0-\u00D6\u00D8-\u00F6"
                         r"\u00F8-\u02FF\u0370-\u037D\u037F-\u1FFF"
                         r"\u200C-\u200D\u2070-\u218F\u2C00-\u2FEF"
                         r"\u3001-\uD7FF\uF900-\uFDCF\uFDF0-\uFFFD:]")
_NAME_CHAR  = re.compile(r"[A-Za-z0-9._\-\u00B7\u0300-\u036F"
                         r"\u0203F-\u2040\u00C0-\u00D6\u00D8-\u00F6"
                         r"\u00F8-\u02FF\u0370-\u037D\u037F-\u1FFF"
                         r"\u200C-\u200D\u2070-\u218F\u2C00-\u2FEF"
                         r"\u3001-\uD7FF\uF900-\uFDCF\uFDF0-\uFFFD:]*")


class _Cursor:
    __slots__ = ("src", "pos", "line", "col")

    def __init__(self, src: str) -> None:
        self.src = src
        self.pos = 0
        self.line = 1
        self.col = 1

    def peek(self, n: int = 1) -> str:
        return self.src[self.pos: self.pos + n]

    def consume(self, n: int = 1) -> str:
        chunk = self.src[self.pos: self.pos + n]
        for ch in chunk:
            if ch == "\n":
                self.line += 1
                self.col = 1
            else:
                self.col += 1
        self.pos += n
        return chunk

    def starts_with(self, s: str) -> bool:
        return self.src.startswith(s, self.pos)

    def skip_ws(self) -> None:
        while self.pos < len(self.src) and self.src[self.pos] in " \t\r\n":
            self.consume()

    def expect(self, s: str) -> None:
        if not self.starts_with(s):
            got = self.src[self.pos: self.pos + len(s)]
            raise XMLParseError(
                f"Expected {s!r}, got {got!r}", self.line, self.col
            )
        self.consume(len(s))

    def eof(self) -> bool:
        return self.pos >= len(self.src)

    def error(self, msg: str) -> XMLParseError:
        return XMLParseError(msg, self.line, self.col)


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

class XMLParser:
    """
    Parse an XML string into a pyxml Document tree.

    Usage::

        parser = XMLParser()
        doc = parser.parse('<root attr="1"><child>text</child></root>')
    """

    def __init__(self) -> None:
        self._entities: dict[str, str] = dict(_PREDEFINED)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def parse(self, source: str) -> Document:
        if isinstance(source, bytes):
            source = self._decode(source)
        self._cur = _Cursor(source)
        doc = Document()
        self._parse_document(doc)
        return doc

    def parse_file(self, path: str) -> Document:
        with open(path, "rb") as f:
            data = f.read()
        return self.parse(data)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    @staticmethod
    def _decode(data: bytes) -> str:
        # Try to detect encoding from XML declaration
        snippet = data[:80].decode("ascii", errors="ignore")
        m = re.search(r'encoding=["\']([^"\']+)["\']', snippet)
        enc = m.group(1) if m else "utf-8"
        return data.decode(enc)

    def _parse_document(self, doc: Document) -> None:
        cur = self._cur
        cur.skip_ws()

        # XML declaration
        if cur.starts_with("<?xml"):
            self._parse_xml_declaration(doc)
            cur.skip_ws()

        # Misc before root (comments, PIs, DOCTYPE)
        while not cur.eof():
            cur.skip_ws()
            if cur.eof():
                break
            if cur.starts_with("<!--"):
                doc.append_child(self._parse_comment())
            elif cur.starts_with("<?"):
                doc.append_child(self._parse_pi())
            elif cur.starts_with("<!DOCTYPE"):
                dt = self._parse_doctype()
                doc.doctype = dt
                doc.append_child(dt)
            elif cur.starts_with("<") and not cur.starts_with("</"):
                root = self._parse_element()
                doc.append_child(root)
                break
            else:
                raise cur.error(f"Unexpected character {cur.peek()!r}")

        # Misc after root
        while not cur.eof():
            cur.skip_ws()
            if cur.eof():
                break
            if cur.starts_with("<!--"):
                doc.append_child(self._parse_comment())
            elif cur.starts_with("<?"):
                doc.append_child(self._parse_pi())
            else:
                break  # tolerate trailing whitespace

    def _parse_xml_declaration(self, doc: Document) -> None:
        cur = self._cur
        cur.expect("<?xml")
        content = self._read_until("?>")
        cur.expect("?>")
        m = re.search(r'version=["\']([^"\']+)["\']', content)
        if m:
            doc.version = m.group(1)
        m = re.search(r'encoding=["\']([^"\']+)["\']', content)
        if m:
            doc.encoding = m.group(1)
        m = re.search(r'standalone=["\']([^"\']+)["\']', content)
        if m:
            doc.standalone = m.group(1).lower() == "yes"

    def _parse_doctype(self) -> DocumentType:
        cur = self._cur
        cur.expect("<!DOCTYPE")
        cur.skip_ws()
        name = self._read_name()
        cur.skip_ws()
        public_id = ""
        system_id = ""

        if cur.starts_with("PUBLIC"):
            cur.consume(6)
            cur.skip_ws()
            public_id = self._read_quoted()
            cur.skip_ws()
            system_id = self._read_quoted()
        elif cur.starts_with("SYSTEM"):
            cur.consume(6)
            cur.skip_ws()
            system_id = self._read_quoted()

        cur.skip_ws()
        dt = DocumentType(name, public_id, system_id)

        if cur.starts_with("["):
            cur.consume()  # [
            self._parse_internal_subset(dt)
            cur.skip_ws()

        cur.expect(">")
        return dt

    def _parse_internal_subset(self, dt: DocumentType) -> None:
        cur = self._cur
        while not cur.eof() and not cur.starts_with("]"):
            cur.skip_ws()
            if cur.starts_with("<!ENTITY"):
                self._parse_entity_decl(dt)
            elif cur.starts_with("<!"):
                # Skip other declarations
                self._read_until(">")
                cur.expect(">")
            elif cur.starts_with("%"):
                self._read_until(";")
                cur.expect(";")
            else:
                break
        if cur.starts_with("]"):
            cur.consume()

    def _parse_entity_decl(self, dt: DocumentType) -> None:
        cur = self._cur
        cur.expect("<!ENTITY")
        cur.skip_ws()
        if cur.peek() == "%":
            # Parameter entity – skip
            self._read_until(">")
            cur.expect(">")
            return
        name = self._read_name()
        cur.skip_ws()
        value = self._read_quoted()
        cur.skip_ws()
        cur.expect(">")
        self._entities[name] = value
        dt.entities[name] = value

    def _parse_element(self, inherited_ns: Optional[dict] = None) -> Element:
        cur = self._cur
        cur.expect("<")
        tag = self._read_name()
        ns_decls: dict[str, str] = {}
        attrs: dict[str, str] = {}

        while True:
            cur.skip_ws()
            if cur.starts_with("/>") or cur.starts_with(">"):
                break
            attr_name = self._read_name()
            cur.skip_ws()
            cur.expect("=")
            cur.skip_ws()
            attr_val = self._read_quoted(resolve_entities=True)
            if attr_name == "xmlns":
                ns_decls[""] = attr_val
            elif attr_name.startswith("xmlns:"):
                prefix = attr_name[6:]
                ns_decls[prefix] = attr_val
            else:
                attrs[attr_name] = attr_val

        # Merged namespace map: inherited + local declarations
        merged_ns: dict[str, str] = {}
        if inherited_ns:
            merged_ns.update(inherited_ns)
        merged_ns.update(ns_decls)

        # Resolve namespace for element
        ns: Optional[str] = None
        local_tag = tag
        if ":" in tag:
            prefix, local_tag = tag.split(":", 1)
            ns = merged_ns.get(prefix)
        else:
            ns = merged_ns.get("") or None

        el = Element(local_tag if ns else tag, ns=ns)
        el.ns_map = merged_ns
        el.attrs = attrs

        if cur.starts_with("/>"):
            cur.consume(2)
            return el

        cur.expect(">")
        self._parse_content(el, tag, merged_ns)
        return el

    def _parse_content(self, parent: Element, open_tag: str, inherited_ns: Optional[dict] = None) -> None:
        cur = self._cur
        text_buf: list[str] = []

        def flush_text() -> None:
            if text_buf:
                data = "".join(text_buf)
                if data:
                    parent.append_child(Text(data))
                text_buf.clear()

        while not cur.eof():
            if cur.starts_with("</"):
                flush_text()
                cur.expect("</")
                close_tag = self._read_name()
                cur.skip_ws()
                cur.expect(">")
                # Strip prefix from close tag for comparison
                ct = close_tag.split(":")[-1] if ":" in close_tag else close_tag
                ot = open_tag.split(":")[-1] if ":" in open_tag else open_tag
                if ct != ot and close_tag != open_tag:
                    raise cur.error(
                        f"Mismatched tags: opened <{open_tag}>, closed </{close_tag}>"
                    )
                return
            elif cur.starts_with("<!--"):
                flush_text()
                parent.append_child(self._parse_comment())
            elif cur.starts_with("<![CDATA["):
                flush_text()
                parent.append_child(self._parse_cdata())
            elif cur.starts_with("<?"):
                flush_text()
                parent.append_child(self._parse_pi())
            elif cur.starts_with("<"):
                flush_text()
                parent.append_child(self._parse_element(inherited_ns))
            elif cur.starts_with("&"):
                text_buf.append(self._resolve_reference())
            else:
                text_buf.append(cur.consume())

        raise cur.error(f"Unclosed element <{open_tag}>")

    def _parse_comment(self) -> Comment:
        cur = self._cur
        cur.expect("<!--")
        data = self._read_until("-->")
        cur.expect("-->")
        return Comment(data)

    def _parse_cdata(self) -> CDataSection:
        cur = self._cur
        cur.expect("<![CDATA[")
        data = self._read_until("]]>")
        cur.expect("]]>")
        return CDataSection(data)

    def _parse_pi(self) -> ProcessingInstruction:
        cur = self._cur
        cur.expect("<?")
        target = self._read_name()
        cur.skip_ws()
        data = self._read_until("?>")
        cur.expect("?>")
        return ProcessingInstruction(target, data.strip())

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _read_name(self) -> str:
        cur = self._cur
        if cur.eof() or not _NAME_START.match(cur.peek()):
            raise cur.error(f"Expected XML name, got {cur.peek()!r}")
        m = _NAME_CHAR.match(cur.src, cur.pos)
        # include the first char
        end = m.end() if m else cur.pos
        name = cur.src[cur.pos: end + 1]
        # Re-read properly: first char already validated, rest via regex
        first = cur.consume()
        rest_m = _NAME_CHAR.match(cur.src, cur.pos)
        rest = ""
        if rest_m:
            rest = cur.src[cur.pos: rest_m.end()]
            cur.consume(len(rest))
        return first + rest

    def _read_quoted(self, resolve_entities: bool = False) -> str:
        cur = self._cur
        if cur.peek() not in ('"', "'"):
            raise cur.error(f"Expected quote, got {cur.peek()!r}")
        q = cur.consume()
        parts: list[str] = []
        while not cur.eof() and cur.peek() != q:
            if resolve_entities and cur.starts_with("&"):
                parts.append(self._resolve_reference())
            else:
                parts.append(cur.consume())
        cur.expect(q)
        return "".join(parts)

    def _read_until(self, stop: str) -> str:
        cur = self._cur
        parts: list[str] = []
        while not cur.eof() and not cur.starts_with(stop):
            parts.append(cur.consume())
        return "".join(parts)

    def _resolve_reference(self) -> str:
        cur = self._cur
        cur.expect("&")
        if cur.starts_with("#"):
            cur.consume()
            if cur.starts_with("x") or cur.starts_with("X"):
                cur.consume()
                digits = self._read_until(";")
                cur.expect(";")
                return chr(int(digits, 16))
            else:
                digits = self._read_until(";")
                cur.expect(";")
                return chr(int(digits))
        else:
            name = self._read_until(";")
            cur.expect(";")
            if name in self._entities:
                return self._entities[name]
            raise cur.error(f"Undefined entity &{name};")
