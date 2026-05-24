"""
pyxml — Pure-Python XML/HTML processing library.

Parsing::

    doc = pyxml.parse_xml('<root><item id="1">Hello</item></root>')
    doc = pyxml.parse_html('<html><body><p>Hi</p></body></html>')
    doc = await pyxml.parse_xml_async(source)   # async

XPath::

    items = pyxml.xpath('//item[@id]', doc)
    items = doc.root.xpath('//item')            # shorthand on Element

CSS selectors::

    links = pyxml.css('a[href]', doc)
    hero  = pyxml.css_one('#hero h1.title', doc)
    links = doc.css('a[href]')                  # shorthand on Element/Document

Fluent builder::

    from pyxml.builder import E, Doc
    doc = Doc("root")[E.item(id="1")["Hello"]]

JSON/dict conversion::

    d   = pyxml.to_dict(doc.root)
    el  = pyxml.from_dict({'tag': 'root', 'children': [...]})
    js  = pyxml.to_json(doc.root, indent=2)

SAX streaming::

    from pyxml.sax import SAXParser, ContentHandler
    SAXParser().parse(source, MyHandler())

Validation::

    result = pyxml.validate_dtd(doc, dtd_source='...')
    result = pyxml.validate_xsd(doc, xsd_source='...')

Serialize::

    xml  = pyxml.to_xml(doc, indent="  ")
    html = pyxml.to_html(doc)
"""

from pyxml.node import (
    Node, Document, Element, Text, CDataSection,
    Comment, ProcessingInstruction, DocumentType, NodeType,
    _enhance_element, _enhance_document,
)

# Install convenience methods on Element / Document
_enhance_element()
_enhance_document()

from pyxml.parsers.xml_parser import XMLParser, XMLParseError
from pyxml.parsers.html_parser import HTMLParser, HTMLParseError
from pyxml.xpath import (
    xpath as _xpath_eval, XPathEvaluator, XPathError,
    clear_xpath_cache,
)
from pyxml.serializers import XMLSerializer, HTMLSerializer
from pyxml.validation import DTDValidator, XSDValidator, ValidationResult
from pyxml.css import css_select, css_select_one, css_matches
from pyxml.builder import E, Doc, ElementBuilder
from pyxml.convert import (
    to_dict, from_dict, to_json, from_json,
    xml_element, xml_attr, xml_child, xml_text,
)
from pyxml.sax import SAXParser, ContentHandler, TreeBuilder
from pyxml.errors import (
    PyXMLError, ParseDiagnostic, ParseResult, Severity,
)
from pyxml.asyncio_parser import (
    parse_xml_async, parse_html_async,
    parse_xml_file_async, parse_html_file_async,
    sax_events_async,
)

__version__ = "2.0.0"

__all__ = [
    # Node types
    "Node", "Document", "Element", "Text", "CDataSection",
    "Comment", "ProcessingInstruction", "DocumentType", "NodeType",
    # Parse (sync)
    "parse_xml", "parse_xml_file",
    "parse_html", "parse_html_file",
    # Parse (async)
    "parse_xml_async", "parse_html_async",
    "parse_xml_file_async", "parse_html_file_async",
    "sax_events_async",
    # XPath
    "xpath", "XPathEvaluator", "XPathError", "clear_xpath_cache",
    # CSS
    "css", "css_one", "css_matches",
    # Serialize
    "to_xml", "to_html",
    # Validate
    "validate_dtd", "validate_xsd", "ValidationResult",
    # Convert
    "to_dict", "from_dict", "to_json", "from_json",
    "xml_element", "xml_attr", "xml_child", "xml_text",
    # Builder
    "E", "Doc", "ElementBuilder",
    # SAX
    "SAXParser", "ContentHandler", "TreeBuilder",
    # Errors
    "XMLParseError", "HTMLParseError", "XPathError",
    "PyXMLError", "ParseDiagnostic", "ParseResult", "Severity",
    # Parsers / serializers (advanced)
    "XMLParser", "HTMLParser", "XMLSerializer", "HTMLSerializer",
    "DTDValidator", "XSDValidator",
]


# ---------------------------------------------------------------------------
# Parse
# ---------------------------------------------------------------------------

def parse_xml(source: str | bytes, *, source_name: str = "<string>") -> Document:
    """Parse an XML string or bytes and return a Document."""
    parser = XMLParser()
    parser._source_name = source_name
    return parser.parse(source)


def parse_xml_file(path) -> Document:
    """Parse an XML file by path (str or pathlib.Path)."""
    import pathlib
    return XMLParser().parse_file(str(path) if isinstance(path, pathlib.Path) else path)


def parse_html(source: str | bytes) -> Document:
    """Parse an HTML string or bytes and return a Document."""
    return HTMLParser().parse(source)


def parse_html_file(path) -> Document:
    """Parse an HTML file by path (str or pathlib.Path)."""
    import pathlib
    return HTMLParser().parse_file(str(path) if isinstance(path, pathlib.Path) else path)


# ---------------------------------------------------------------------------
# XPath
# ---------------------------------------------------------------------------

def xpath(expr: str, context: Node):
    """
    Evaluate an XPath 1.0 expression.
    Results are cached by expression string for performance.
    """
    return _xpath_eval(expr, context)


# ---------------------------------------------------------------------------
# CSS
# ---------------------------------------------------------------------------

def css(selector: str, context: Node) -> list[Element]:
    """Return all elements matching a CSS selector."""
    return css_select(selector, context)


def css_one(selector: str, context: Node) -> Element | None:
    """Return the first CSS-matching element, or None."""
    return css_select_one(selector, context)


# ---------------------------------------------------------------------------
# Serialize
# ---------------------------------------------------------------------------

def to_xml(
    node: Node,
    *,
    indent: str | None = None,
    xml_declaration: bool = True,
    encoding: str = "utf-8",
) -> str:
    """Serialise to XML string."""
    return XMLSerializer(
        indent=indent,
        xml_declaration=xml_declaration,
        encoding=encoding,
    ).serialize(node)


def to_html(node: Node, *, indent: str | None = None) -> str:
    """Serialise to HTML string."""
    return HTMLSerializer(indent=indent).serialize(node)


# ---------------------------------------------------------------------------
# Validate
# ---------------------------------------------------------------------------

def validate_dtd(
    doc: Document,
    *,
    dtd_source: str | None = None,
    use_internal: bool = True,
) -> ValidationResult:
    """Validate document against a DTD."""
    src = dtd_source or ""
    if not src and use_internal and doc.doctype and doc.doctype.entities:
        lines = ["<!DOCTYPE fake ["]
        for name, val in doc.doctype.entities.items():
            lines.append(f'  <!ENTITY {name} "{val}">')
        lines.append("]>")
        src = "\n".join(lines)
    return DTDValidator(src or None).validate(doc)


def validate_xsd(doc: Document, *, xsd_source: str) -> ValidationResult:
    """Validate document against an XSD schema."""
    return XSDValidator(xsd_source).validate(doc)
