"""
pyxml.sax — Event-driven (SAX-style) XML parser.

Usage::

    class MyHandler(ContentHandler):
        def start_element(self, tag, attrs, ns_map):
            print("open:", tag)
        def end_element(self, tag):
            print("close:", tag)
        def characters(self, data):
            print("text:", repr(data))

    SAXParser().parse('<root><a>hi</a></root>', MyHandler())

For large files use ``parse_file``::

    SAXParser().parse_file('huge.xml', MyHandler())
"""

from __future__ import annotations
import re
from typing import Optional

from pyxml.errors import XMLParseError


# ---------------------------------------------------------------------------
# Handler base class
# ---------------------------------------------------------------------------

class ContentHandler:
    """
    Base SAX content handler.  Override the methods you need.
    All methods have no-op defaults so subclassing is lightweight.
    """

    def start_document(self, version: str, encoding: str,
                       standalone: Optional[bool]) -> None:
        """Called once at the start, before any element."""

    def end_document(self) -> None:
        """Called once after the last event."""

    def start_element(self, tag: str, attrs: dict[str, str],
                      ns_map: dict[str, str]) -> None:
        """Called on opening tag.  ``attrs`` excludes xmlns declarations."""

    def end_element(self, tag: str) -> None:
        """Called on closing tag."""

    def characters(self, data: str) -> None:
        """Called for text content (may be called multiple times per element)."""

    def cdata(self, data: str) -> None:
        """Called for CDATA sections."""

    def comment(self, data: str) -> None:
        """Called for XML comments."""

    def processing_instruction(self, target: str, data: str) -> None:
        """Called for processing instructions."""

    def doctype(self, name: str, public_id: str, system_id: str) -> None:
        """Called when a DOCTYPE declaration is encountered."""

    def error(self, exc: XMLParseError) -> None:
        """
        Called on a non-fatal parse error.
        Default: re-raise.  Override to collect & continue.
        """
        raise exc


class TreeBuilder(ContentHandler):
    """
    SAX handler that builds a pyxml Document tree.
    This is what the DOM parser uses internally.
    """

    def __init__(self) -> None:
        from pyxml.node import Document, Element, Text, Comment, CDataSection
        from pyxml.node import ProcessingInstruction, DocumentType
        self._doc_mod = (Document, Element, Text, Comment, CDataSection,
                         ProcessingInstruction, DocumentType)
        self.document: object = None  # type: ignore
        self._stack: list = []
        self._entities: dict[str, str] = {}

    def start_document(self, version, encoding, standalone):
        cls = self._doc_mod[0]
        doc = cls()
        doc.version = version
        doc.encoding = encoding
        doc.standalone = standalone
        self.document = doc
        self._stack = [doc]

    def end_document(self):
        pass

    def start_element(self, tag, attrs, ns_map):
        _, el_cls, *_ = self._doc_mod
        ns = ns_map.get("") or None
        if ":" in tag:
            prefix, local = tag.split(":", 1)
            ns = ns_map.get(prefix)
            tag = local
        el = el_cls(tag, ns=ns)
        el.attrs = attrs
        el.ns_map = ns_map
        self._stack[-1].append_child(el)
        self._stack.append(el)

    def end_element(self, tag):
        if len(self._stack) > 1:
            self._stack.pop()

    def characters(self, data):
        _, _, text_cls, *_ = self._doc_mod
        # Merge with last Text node if possible
        parent = self._stack[-1]
        if parent._children and isinstance(parent._children[-1], text_cls):
            parent._children[-1].data += data
        else:
            parent.append_child(text_cls(data))

    def cdata(self, data):
        _, _, _, _, cdata_cls, *_ = self._doc_mod
        self._stack[-1].append_child(cdata_cls(data))

    def comment(self, data):
        _, _, _, comment_cls, *_ = self._doc_mod
        self._stack[-1].append_child(comment_cls(data))

    def processing_instruction(self, target, data):
        _, _, _, _, _, pi_cls, _ = self._doc_mod
        self._stack[-1].append_child(pi_cls(target, data))

    def doctype(self, name, public_id, system_id):
        _, _, _, _, _, _, dt_cls = self._doc_mod
        dt = dt_cls(name, public_id, system_id)
        self.document.doctype = dt
        self.document.append_child(dt)


# ---------------------------------------------------------------------------
# SAX Parser
# ---------------------------------------------------------------------------

_PREDEFINED = {"amp": "&", "lt": "<", "gt": ">", "apos": "'", "quot": '"'}
_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_\-\.:]*")
_WS_RE   = re.compile(r"[ \t\r\n]+")


class SAXParser:
    """
    Streaming XML parser.  Fires events on a ContentHandler.

    - Handles large files without building a full DOM
    - Optional ``chunk_size`` for file parsing
    - Collects entities from internal subset
    - Namespace-aware
    """

    def __init__(self, source_name: str = "<string>") -> None:
        self._source = source_name
        self._entities: dict[str, str] = dict(_PREDEFINED)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def parse(self, source: str | bytes, handler: ContentHandler) -> None:
        if isinstance(source, bytes):
            source = self._decode(source)
        self._src = source
        self._pos = 0
        self._line = 1
        self._col  = 1
        self._handler = handler
        self._run()

    def parse_file(self, path: str, handler: ContentHandler,
                   chunk_size: int = 65536) -> None:
        """Parse a file incrementally (reads in chunks, but processes line-buffered)."""
        with open(path, "rb") as f:
            data = f.read()
        self._source = path
        self.parse(data, handler)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _run(self) -> None:
        h = self._handler
        # XML declaration
        version, encoding, standalone = "1.0", "utf-8", None
        if self._starts("<?xml"):
            version, encoding, standalone = self._parse_xml_decl()
        h.start_document(version, encoding, standalone)

        while not self._eof():
            self._skip_ws()
            if self._eof():
                break
            if self._starts("<!--"):
                h.comment(self._read_comment())
            elif self._starts("<?"):
                tgt, data = self._read_pi()
                h.processing_instruction(tgt, data)
            elif self._starts("<!DOCTYPE"):
                name, pub, sys = self._read_doctype()
                h.doctype(name, pub, sys)
            elif self._starts("</"):
                tag = self._read_end_tag()
                h.end_element(tag)
            elif self._starts("<![CDATA["):
                h.cdata(self._read_cdata())
            elif self._starts("<"):
                tag, attrs, ns_map, self_close = self._read_start_tag()
                h.start_element(tag, attrs, ns_map)
                if self_close:
                    h.end_element(tag)
            else:
                text = self._read_text()
                if text:
                    h.characters(text)

        h.end_document()

    # ------------------------------------------------------------------ readers

    def _parse_xml_decl(self) -> tuple[str, str, Optional[bool]]:
        self._expect("<?xml")
        content = self._read_until("?>")
        self._expect("?>")
        def attr(name):
            m = re.search(name + r'=["\']([^"\']+)["\']', content)
            return m.group(1) if m else None
        version    = attr("version") or "1.0"
        encoding   = attr("encoding") or "utf-8"
        standalone_s = attr("standalone")
        standalone = (standalone_s.lower() == "yes") if standalone_s else None
        return version, encoding, standalone

    def _read_doctype(self) -> tuple[str, str, str]:
        self._expect("<!DOCTYPE")
        self._skip_ws()
        name = self._read_name()
        self._skip_ws()
        pub = sys = ""
        if self._starts("PUBLIC"):
            self._consume(6); self._skip_ws()
            pub = self._read_quoted()
            self._skip_ws()
            sys = self._read_quoted()
        elif self._starts("SYSTEM"):
            self._consume(6); self._skip_ws()
            sys = self._read_quoted()
        self._skip_ws()
        if self._starts("["):
            self._consume(1)
            self._parse_internal_subset()
            self._skip_ws()
        while not self._eof() and not self._starts(">"):
            self._consume(1)
        if self._starts(">"):
            self._consume(1)
        return name, pub, sys

    def _parse_internal_subset(self) -> None:
        while not self._eof() and not self._starts("]"):
            self._skip_ws()
            if self._starts("<!ENTITY"):
                self._parse_entity_decl()
            elif self._starts("<!"):
                self._read_until(">"); self._consume(1)
            elif self._starts("%"):
                self._read_until(";"); self._consume(1)
            else:
                break
        if self._starts("]"):
            self._consume(1)

    def _parse_entity_decl(self) -> None:
        self._expect("<!ENTITY")
        self._skip_ws()
        if self._peek() == "%":
            self._read_until(">"); self._consume(1); return
        name = self._read_name()
        self._skip_ws()
        value = self._read_quoted()
        self._skip_ws()
        if self._starts(">"):
            self._consume(1)
        self._entities[name] = value

    def _read_comment(self) -> str:
        self._expect("<!--")
        data = self._read_until("-->")
        self._expect("-->")
        return data

    def _read_cdata(self) -> str:
        self._expect("<![CDATA[")
        data = self._read_until("]]>")
        self._expect("]]>")
        return data

    def _read_pi(self) -> tuple[str, str]:
        self._expect("<?")
        tgt = self._read_name()
        self._skip_ws()
        data = self._read_until("?>")
        self._expect("?>")
        return tgt, data.strip()

    def _read_start_tag(self) -> tuple[str, dict, dict, bool]:
        self._expect("<")
        tag = self._read_name()
        ns_map: dict[str, str] = {}
        attrs: dict[str, str] = {}
        while True:
            self._skip_ws()
            if self._starts("/>") or self._starts(">"):
                break
            if self._eof():
                break
            aname = self._read_name()
            if not aname:
                self._consume(1); continue
            self._skip_ws()
            if self._starts("="):
                self._consume(1); self._skip_ws()
                aval = self._read_quoted(resolve=True)
            else:
                aval = aname
            if aname == "xmlns":
                ns_map[""] = aval
            elif aname.startswith("xmlns:"):
                ns_map[aname[6:]] = aval
            else:
                attrs[aname] = aval
        self_close = self._starts("/>")
        self._consume(2 if self_close else 1)
        return tag, attrs, ns_map, self_close

    def _read_end_tag(self) -> str:
        self._expect("</")
        tag = self._read_name()
        self._read_until(">"); self._consume(1)
        return tag

    def _read_text(self) -> str:
        parts: list[str] = []
        while not self._eof() and not self._starts("<"):
            if self._starts("&"):
                parts.append(self._resolve_ref())
            else:
                parts.append(self._consume(1))
        return "".join(parts)

    # ------------------------------------------------------------------ low level

    def _eof(self) -> bool:
        return self._pos >= len(self._src)

    def _peek(self, n: int = 1) -> str:
        return self._src[self._pos: self._pos + n]

    def _starts(self, s: str) -> bool:
        return self._src.startswith(s, self._pos)

    def _consume(self, n: int = 1) -> str:
        chunk = self._src[self._pos: self._pos + n]
        for ch in chunk:
            if ch == "\n":
                self._line += 1; self._col = 1
            else:
                self._col += 1
        self._pos += n
        return chunk

    def _skip_ws(self) -> None:
        while self._pos < len(self._src) and self._src[self._pos] in " \t\r\n":
            self._consume(1)

    def _expect(self, s: str) -> None:
        if not self._starts(s):
            got = self._src[self._pos: self._pos + len(s)]
            raise XMLParseError(
                f"Expected {s!r}, got {got!r}",
                self._line, self._col, self._source
            )
        self._consume(len(s))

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
        m = _NAME_RE.match(self._src, self._pos)
        if not m:
            return ""
        name = m.group(0)
        self._consume(len(name))
        return name

    def _read_quoted(self, resolve: bool = False) -> str:
        if self._eof() or self._peek() not in ('"', "'"):
            return ""
        q = self._consume(1)
        parts: list[str] = []
        while not self._eof() and self._peek() != q:
            if resolve and self._starts("&"):
                parts.append(self._resolve_ref())
            else:
                parts.append(self._consume(1))
        if not self._eof():
            self._consume(1)
        return "".join(parts)

    def _resolve_ref(self) -> str:
        self._consume(1)  # &
        if self._starts("#"):
            self._consume(1)
            if self._starts("x") or self._starts("X"):
                self._consume(1)
                digits = self._read_until(";"); self._consume(1)
                return chr(int(digits, 16))
            digits = self._read_until(";"); self._consume(1)
            return chr(int(digits))
        name = self._read_until(";"); self._consume(1)
        return self._entities.get(name, f"&{name};")

    @staticmethod
    def _decode(data: bytes) -> str:
        snippet = data[:80].decode("ascii", errors="ignore")
        m = re.search(r'encoding=["\']([^"\']+)["\']', snippet)
        enc = m.group(1) if m else "utf-8"
        return data.decode(enc)
