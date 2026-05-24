"""
pyxml test suite.
Run with:  python -m pytest tests/ -v
       or: python tests/test_all.py
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pyxml
from pyxml.node import Element, Text, Comment, CDataSection, ProcessingInstruction


# ===========================================================================
# Helpers
# ===========================================================================

def run_tests():
    passed = failed = 0
    failures = []

    def ok(name, cond, detail=""):
        nonlocal passed, failed
        if cond:
            passed += 1
            print(f"  ✓  {name}")
        else:
            failed += 1
            msg = f"  ✗  {name}" + (f"  →  {detail}" if detail else "")
            print(msg)
            failures.append(name)

    # -----------------------------------------------------------------------
    print("\n── XML Parser ─────────────────────────────────────────────────")

    doc = pyxml.parse_xml('<root attr="val">text</root>')
    ok("root element", doc.root.tag == "root")
    ok("attribute", doc.root.get("attr") == "val")
    ok("text content", doc.root.text == "text")

    doc = pyxml.parse_xml(
        '<?xml version="1.0" encoding="utf-8"?>'
        '<a><b x="1"/><b x="2"/><c>hello</c></a>'
    )
    ok("xml declaration version", doc.version == "1.0")
    ok("find first child", doc.root.find("b") is not None)
    ok("find all children", len(doc.root.find_all("b")) == 2)
    ok("attribute on child", doc.root.find("b").get("x") == "1")

    doc = pyxml.parse_xml('<!-- comment --><r/>')
    ok("comment before root", any(isinstance(c, Comment) for c in doc._children))

    doc = pyxml.parse_xml('<r><![CDATA[<not xml>]]></r>')
    ok("cdata section", any(isinstance(c, CDataSection) for c in doc.root._children))

    doc = pyxml.parse_xml("<r>&amp;&lt;&gt;</r>")
    ok("predefined entities", doc.root.text_content == "&<>")

    doc = pyxml.parse_xml("<!DOCTYPE r [<!ENTITY foo 'bar'>]><r>&foo;</r>")
    ok("custom entity", doc.root.text_content == "bar")

    doc = pyxml.parse_xml('<r><?pi data?></r>')
    ok("processing instruction", any(isinstance(c, ProcessingInstruction) for c in doc.root._children))

    doc = pyxml.parse_xml('<r ns:x="1" xmlns:ns="http://example.com"/>')
    ok("namespace declaration", "http://example.com" in doc.root.ns_map.values())

    # char references
    doc = pyxml.parse_xml("<r>&#65;&#x42;</r>")
    ok("character references", doc.root.text_content == "AB")

    # self-closing
    doc = pyxml.parse_xml("<r><empty/></r>")
    ok("self-closing element", doc.root.find("empty") is not None)

    # nested
    doc = pyxml.parse_xml("<a><b><c>deep</c></b></a>")
    ok("deep nesting", doc.root.find_recursive("c").text == "deep")

    # -----------------------------------------------------------------------
    print("\n── HTML Parser ────────────────────────────────────────────────")

    doc = pyxml.parse_html("<!DOCTYPE html><html><head><title>T</title></head><body><p>Hi</p></body></html>")
    ok("doctype", doc.doctype is not None)
    html = doc.root
    ok("html root", html is not None and html.tag == "html")
    ok("find head", html.find("head") is not None)
    ok("find title", html.find("head").find("title").text == "T")
    ok("find body p", html.find("body").find("p").text == "Hi")

    doc = pyxml.parse_html("<ul><li>a<li>b<li>c</ul>")
    lis = doc.root.find_all_recursive("li") if doc.root else []
    ok("auto-close li", len(lis) == 3, f"got {len(lis)}")

    doc = pyxml.parse_html("<p>one<p>two")
    ps = [n for n in doc._children if isinstance(n, Element) and n.tag == "p"]
    ok("auto-close p", len(ps) == 2, f"got {len(ps)}")

    doc = pyxml.parse_html("<br><img src='x.png'><input type='text'>")
    ok("void elements", len(doc._children) == 3)

    doc = pyxml.parse_html("<div><!-- comment --><span>text</span></div>")
    div = doc.root
    ok("html comment", any(isinstance(c, Comment) for c in div._children))

    doc = pyxml.parse_html("<p>&amp;&nbsp;&#65;</p>")
    ok("html entities", "\u00A0" in doc.root.text_content)

    doc = pyxml.parse_html('<input disabled checked type="checkbox">')
    el = doc.root
    ok("boolean attr", "disabled" in el.attrs)

    doc = pyxml.parse_html("<script>var x = 1 < 2;</script>")
    ok("script raw text", "<" in doc.root.text_content)

    # -----------------------------------------------------------------------
    print("\n── XPath ──────────────────────────────────────────────────────")

    doc = pyxml.parse_xml("<a><b id='1'/><b id='2'/><c><b id='3'/></c></a>")

    res = pyxml.xpath("/a/b", doc)
    ok("absolute path /a/b", len(res) == 2, f"got {len(res)}")

    res = pyxml.xpath("//b", doc)
    ok("descendant //b", len(res) == 3, f"got {len(res)}")

    res = pyxml.xpath("//b[@id='2']", doc)
    ok("predicate [@id='2']", len(res) == 1 and res[0].get("id") == "2")

    res = pyxml.xpath("//b[1]", doc)
    ok("positional predicate [1]", len(res) >= 1)

    res = pyxml.xpath("//b[@id]", doc)
    ok("attribute existence predicate", len(res) == 3)

    res = pyxml.xpath("count(//b)", doc)
    ok("count() function", res == 3.0, f"got {res}")

    doc2 = pyxml.parse_xml("<r><a>hello world</a></r>")
    res = pyxml.xpath("//a[contains(text(), 'hello')]", doc2)
    ok("contains() function", len(res) == 1)

    res = pyxml.xpath("//a[starts-with(text(), 'hello')]", doc2)
    ok("starts-with() function", len(res) == 1)

    res = pyxml.xpath("string(//a)", doc2)
    ok("string() function", res == "hello world")

    res = pyxml.xpath("string-length(//a/text())", doc2)
    ok("string-length() on text node", res == 11.0)

    doc3 = pyxml.parse_xml("<r><a>1</a><b>2</b><a>3</a></r>")
    res = pyxml.xpath("//a | //b", doc3)
    ok("union |", len(res) == 3, f"got {len(res)}")

    doc4 = pyxml.parse_xml("<r><x><y id='deep'/></x></r>")
    res = pyxml.xpath("//y/@id", doc4)
    ok("attribute axis @id", len(res) == 1)

    res = pyxml.xpath("//x/y/..", doc4)
    ok("parent axis ..", res[0].tag == "x" if res else False)

    # -----------------------------------------------------------------------
    print("\n── Serializer ─────────────────────────────────────────────────")

    doc = pyxml.parse_xml('<r a="1"><child>text &amp; more</child></r>')
    xml = pyxml.to_xml(doc, xml_declaration=False)
    ok("round-trip element", "<child>" in xml)
    ok("entity escaping", "&amp;" in xml)

    xml = pyxml.to_xml(doc, indent="  ", xml_declaration=False)
    ok("indented output", "\n" in xml)

    doc2 = pyxml.parse_html("<!DOCTYPE html><html><body><br><p>hi</p></body></html>")
    html = pyxml.to_html(doc2)
    ok("html void element no close", "<br>" in html and "</br>" not in html)
    ok("html doctype", "<!DOCTYPE html>" in html)

    # Clone
    doc = pyxml.parse_xml('<r><child val="x">t</child></r>')
    clone = doc.root.clone(deep=True)
    clone.find("child").set("val", "y")
    ok("deep clone independence", doc.root.find("child").get("val") == "x")

    # -----------------------------------------------------------------------
    print("\n── DTD Validation ─────────────────────────────────────────────")

    dtd = """
    <!ELEMENT root (item+)>
    <!ELEMENT item (#PCDATA)>
    <!ATTLIST item id ID #REQUIRED>
    """
    xml_ok = '<root><item id="a">x</item><item id="b">y</item></root>'
    xml_bad = '<root><other/></root>'

    doc_ok = pyxml.parse_xml(xml_ok)
    res = pyxml.validate_dtd(doc_ok, dtd_source=dtd)
    ok("DTD valid doc", res.valid, [e.message for e in res.errors])

    doc_bad = pyxml.parse_xml(xml_bad)
    res = pyxml.validate_dtd(doc_bad, dtd_source=dtd)
    ok("DTD invalid doc detected", not res.valid)

    # Duplicate ID
    xml_dup = '<root><item id="a">x</item><item id="a">y</item></root>'
    doc_dup = pyxml.parse_xml(xml_dup)
    res = pyxml.validate_dtd(doc_dup, dtd_source=dtd)
    ok("DTD duplicate ID detected", not res.valid)

    # EMPTY element
    dtd2 = "<!ELEMENT r EMPTY>"
    doc_empty = pyxml.parse_xml("<r/>")
    res = pyxml.validate_dtd(doc_empty, dtd_source=dtd2)
    ok("DTD EMPTY element valid", res.valid)

    doc_non_empty = pyxml.parse_xml("<r><child/></r>")
    res = pyxml.validate_dtd(doc_non_empty, dtd_source=dtd2)
    ok("DTD EMPTY element invalid when has children", not res.valid)

    # -----------------------------------------------------------------------
    print("\n── XSD Validation ─────────────────────────────────────────────")

    xsd = """<?xml version="1.0"?>
    <xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
      <xs:element name="person">
        <xs:complexType>
          <xs:sequence>
            <xs:element name="name" type="xs:string" minOccurs="1" maxOccurs="1"/>
            <xs:element name="age"  type="xs:integer" minOccurs="0" maxOccurs="1"/>
          </xs:sequence>
          <xs:attribute name="id" type="xs:integer" use="required"/>
        </xs:complexType>
      </xs:element>
    </xs:schema>"""

    doc_xsd_ok = pyxml.parse_xml('<person id="1"><name>Alice</name><age>30</age></person>')
    res = pyxml.validate_xsd(doc_xsd_ok, xsd_source=xsd)
    ok("XSD valid doc", res.valid, [e.message for e in res.errors])

    doc_xsd_bad = pyxml.parse_xml('<person><name>Bob</name></person>')
    res = pyxml.validate_xsd(doc_xsd_bad, xsd_source=xsd)
    ok("XSD missing required attr detected", not res.valid)

    doc_xsd_type = pyxml.parse_xml('<person id="x"><name>C</name></person>')
    res = pyxml.validate_xsd(doc_xsd_type, xsd_source=xsd)
    ok("XSD wrong attribute type detected", not res.valid)

    # -----------------------------------------------------------------------
    print(f"\n{'='*55}")
    total = passed + failed
    print(f"Results: {passed}/{total} passed", "✓" if failed == 0 else f"  ({failed} failed)")
    if failures:
        print("Failed:", ", ".join(failures))
    return failed == 0


if __name__ == "__main__":
    ok = run_tests()
    sys.exit(0 if ok else 1)
