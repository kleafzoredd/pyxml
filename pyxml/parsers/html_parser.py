"""
pyxml.parsers.html_parser — Lenient HTML5-style parser.
Handles: tag soup, optional closing tags, void elements, character refs,
         <script>/<style> raw text, boolean attributes, doctype.
"""

from __future__ import annotations
import re
from typing import Optional

from pyxml.node import (
    Document, Element, Text, Comment,
    ProcessingInstruction, DocumentType,
)

# ---------------------------------------------------------------------------
# HTML-specific data
# ---------------------------------------------------------------------------

VOID_ELEMENTS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})

RAW_TEXT_ELEMENTS = frozenset({"script", "style"})

# Elements that auto-close when certain tags are opened
_AUTO_CLOSE: dict[str, frozenset[str]] = {
    "li":   frozenset({"li"}),
    "dt":   frozenset({"dt", "dd"}),
    "dd":   frozenset({"dt", "dd"}),
    "p":    frozenset({"p", "div", "h1", "h2", "h3", "h4", "h5", "h6",
                       "ul", "ol", "table", "form", "blockquote", "pre",
                       "hr", "address", "article", "aside", "details",
                       "fieldset", "figure", "footer", "header", "main",
                       "nav", "section", "summary"}),
    "tr":   frozenset({"tr", "th", "td"}),
    "th":   frozenset({"th", "td", "tr"}),
    "td":   frozenset({"th", "td", "tr"}),
    "colgroup": frozenset({"colgroup"}),
    "caption":  frozenset({"caption", "colgroup", "tbody", "tfoot", "thead", "tr"}),
    "thead":    frozenset({"tbody", "tfoot"}),
    "tbody":    frozenset({"tbody", "tfoot"}),
    "tfoot":    frozenset({"tbody"}),
    "option":   frozenset({"option", "optgroup"}),
    "optgroup": frozenset({"optgroup"}),
    "rp":       frozenset({"rp", "rt"}),
    "rt":       frozenset({"rp", "rt"}),
}

_PREDEFINED = {"amp": "&", "lt": "<", "gt": ">", "apos": "'", "quot": '"',
               "nbsp": "\u00A0", "copy": "©", "reg": "®", "trade": "™",
               "mdash": "—", "ndash": "–", "hellip": "…", "laquo": "«",
               "raquo": "»", "ldquo": "\u201C", "rdquo": "\u201D",
               "lsquo": "\u2018", "rsquo": "\u2019"}


class HTMLParseError(Exception):
    pass


class HTMLParser:
    """
    Lenient HTML parser that produces a pyxml Document.

    Usage::

        parser = HTMLParser()
        doc = parser.parse('<html><body><p>Hello</p></body></html>')
    """

    def __init__(self) -> None:
        self._entities: dict[str, str] = dict(_PREDEFINED)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def parse(self, source: str | bytes) -> Document:
        if isinstance(source, bytes):
            source = self._detect_and_decode(source)
        self._src = source
        self._pos = 0
        self._doc = Document()
        self._stack: list[Element] = []
        self._parse()
        return self._doc

    def parse_file(self, path: str) -> Document:
        with open(path, "rb") as f:
            return self.parse(f.read())

    # ------------------------------------------------------------------
    # Internal: high-level
    # ------------------------------------------------------------------

    def _parse(self) -> None:
        self._skip_ws()

        # Handle doctype
        if self._starts("<!DOCTYPE") or self._starts("<!doctype"):
            self._parse_doctype()

        # Root: build document tree
        while not self._eof():
            self._parse_node()

    def _parse_node(self) -> None:
        if self._starts("<!--"):
            node = self._parse_comment()
            self._attach(node)
        elif self._starts("<?"):
            node = self._parse_pi()
            self._attach(node)
        elif self._starts("</"):
            self._parse_end_tag()
        elif self._starts("<"):
            self._parse_start_tag()
        else:
            self._parse_text()

    def _parse_doctype(self) -> None:
        end = self._src.find(">", self._pos)
        chunk = self._src[self._pos: end + 1] if end != -1 else self._src[self._pos:]
        m = re.match(r"<!DOCTYPE\s+(\w+)", chunk, re.I)
        name = m.group(1) if m else "html"
        dt = DocumentType(name)
        self._doc.doctype = dt
        self._doc.append_child(dt)
        self._pos = end + 1 if end != -1 else len(self._src)

    def _parse_comment(self) -> Comment:
        self._consume(4)  # <!--
        data = self._read_until("-->")
        if self._starts("-->"):
            self._consume(3)
        return Comment(data)

    def _parse_pi(self) -> ProcessingInstruction:
        self._consume(2)  # <?
        target = self._read_name() or "?"
        self._skip_ws()
        data = self._read_until("?>")
        if self._starts("?>"):
            self._consume(2)
        return ProcessingInstruction(target, data.strip())

    def _parse_start_tag(self) -> None:
        self._consume(1)  # <
        tag = self._read_name().lower()
        if not tag:
            self._attach(Text("<"))
            return

        # Auto-close logic
        self._auto_close_if_needed(tag)

        attrs: dict[str, str] = {}
        while not self._eof():
            self._skip_ws()
            if self._starts("/>") or self._starts(">"):
                break
            aname = self._read_attr_name()
            if not aname:
                self._consume(1)  # skip garbage
                continue
            self._skip_ws()
            if self._starts("="):
                self._consume(1)
                self._skip_ws()
                aval = self._read_attr_value()
            else:
                aval = aname  # boolean attribute
            attrs[aname.lower()] = aval

        self_closing = self._starts("/>")
        if self._starts("/>"):
            self._consume(2)
        elif self._starts(">"):
            self._consume(1)

        el = Element(tag)
        el.attrs = attrs

        self._attach(el)

        if tag in VOID_ELEMENTS or self_closing:
            return  # don't push to stack

        if tag in RAW_TEXT_ELEMENTS:
            close = f"</{tag}"
            idx = self._src.lower().find(close, self._pos)
            if idx == -1:
                raw = self._src[self._pos:]
                self._pos = len(self._src)
            else:
                raw = self._src[self._pos: idx]
                self._pos = idx
            if raw:
                el.append_child(Text(raw))
            # parse the close tag
            if not self._eof():
                self._parse_end_tag()
            return

        self._stack.append(el)

    def _parse_end_tag(self) -> None:
        self._consume(2)  # </
        tag = self._read_name().lower()
        # skip to >
        while not self._eof() and not self._starts(">"):
            self._consume(1)
        if self._starts(">"):
            self._consume(1)

        # Pop stack until we find matching open tag
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i].tag == tag:
                self._stack = self._stack[:i]
                return
        # Ignore unmatched close tags (lenient)

    def _parse_text(self) -> None:
        parts: list[str] = []
        while not self._eof() and not self._starts("<"):
            if self._starts("&"):
                parts.append(self._resolve_ref())
            else:
                parts.append(self._consume(1))
        data = "".join(parts)
        if data:
            self._attach(Text(data))

    # ------------------------------------------------------------------
    # Stack helpers
    # ------------------------------------------------------------------

    def _attach(self, node) -> None:
        if self._stack:
            self._stack[-1].append_child(node)
        else:
            self._doc.append_child(node)

    def _auto_close_if_needed(self, new_tag: str) -> None:
        if not self._stack:
            return
        top_tag = self._stack[-1].tag
        if top_tag in _AUTO_CLOSE and new_tag in _AUTO_CLOSE[top_tag]:
            self._stack.pop()

    # ------------------------------------------------------------------
    # Low-level helpers
    # ------------------------------------------------------------------

    def _eof(self) -> bool:
        return self._pos >= len(self._src)

    def _starts(self, s: str) -> bool:
        return self._src.startswith(s, self._pos)

    def _consume(self, n: int = 1) -> str:
        chunk = self._src[self._pos: self._pos + n]
        self._pos += n
        return chunk

    def _skip_ws(self) -> None:
        while self._pos < len(self._src) and self._src[self._pos] in " \t\r\n":
            self._pos += 1

    def _read_until(self, stop: str) -> str:
        idx = self._src.find(stop, self._pos)
        if idx == -1:
            chunk = self._src[self._pos:]
            self._pos = len(self._src)
        else:
            chunk = self._src[self._pos: idx]
            self._pos = idx
        return chunk

    def _read_name(self) -> str:
        m = re.match(r"[A-Za-z_][A-Za-z0-9_:\-\.]*", self._src[self._pos:])
        if not m:
            return ""
        name = m.group(0)
        self._pos += len(name)
        return name

    def _read_attr_name(self) -> str:
        m = re.match(r"[^\s=>/\"'<]+", self._src[self._pos:])
        if not m:
            return ""
        name = m.group(0)
        self._pos += len(name)
        return name

    def _read_attr_value(self) -> str:
        if self._eof():
            return ""
        q = self._src[self._pos]
        if q in ('"', "'"):
            self._pos += 1
            parts: list[str] = []
            while not self._eof() and self._src[self._pos] != q:
                if self._starts("&"):
                    parts.append(self._resolve_ref())
                else:
                    parts.append(self._consume(1))
            if not self._eof():
                self._pos += 1  # closing quote
            return "".join(parts)
        else:
            m = re.match(r"[^\s>]+", self._src[self._pos:])
            if not m:
                return ""
            val = m.group(0)
            self._pos += len(val)
            return val

    def _resolve_ref(self) -> str:
        self._consume(1)  # &
        if self._starts("#"):
            self._consume(1)
            if self._starts("x") or self._starts("X"):
                self._consume(1)
                m = re.match(r"[0-9a-fA-F]+", self._src[self._pos:])
                if m:
                    val = chr(int(m.group(0), 16))
                    self._pos += len(m.group(0))
                    if self._starts(";"):
                        self._consume(1)
                    return val
            else:
                m = re.match(r"\d+", self._src[self._pos:])
                if m:
                    val = chr(int(m.group(0)))
                    self._pos += len(m.group(0))
                    if self._starts(";"):
                        self._consume(1)
                    return val
            return "&"
        else:
            m = re.match(r"[A-Za-z][A-Za-z0-9]*", self._src[self._pos:])
            if m:
                name = m.group(0)
                self._pos += len(name)
                if self._starts(";"):
                    self._consume(1)
                return self._entities.get(name, f"&{name};")
            return "&"

    @staticmethod
    def _detect_and_decode(data: bytes) -> str:
        snippet = data[:200]
        m = re.search(rb'charset=["\']?([A-Za-z0-9\-]+)', snippet, re.I)
        enc = m.group(1).decode("ascii") if m else "utf-8"
        return data.decode(enc, errors="replace")
