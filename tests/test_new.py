"""
Tests for all new features added in v2.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import asyncio
import pyxml
from pyxml.builder import E, Doc
from pyxml.convert import xml_element, xml_attr, xml_child, xml_text
from pyxml.sax import SAXParser, ContentHandler
from dataclasses import dataclass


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
            print(f"  ✗  {name}" + (f"  →  {detail}" if detail else ""))
            failures.append(name)

    # -------------------------------------------------------------------
    print("\n── Element API enhancements ───────────────────────────────────")

    doc = pyxml.parse_xml('<r><a id="1">x</a><b/><a id="2">y</a></r>')
    root = doc.root

    ok("__iter__", list(root)[0].tag == "a")
    ok("__len__", len(root) == 3)
    ok("__contains__", "a" in root)
    ok("__getitem__ attr", root.find("a")["id"] == "1")
    ok("__getitem__ int", root[0].tag == "a")
    ok("__getitem__ tag", root["b"].tag == "b")
    root.find("a")["id"] = "99"
    ok("__setitem__", root.find("a")["id"] == "99")

    doc2 = pyxml.parse_xml('<a x="1"><c>hi</c></a>')
    doc3 = pyxml.parse_xml('<a x="1"><c>hi</c></a>')
    ok("__eq__ equal", doc2.root == doc3.root)
    doc3.root["x"] = "2"
    ok("__eq__ not equal", doc2.root != doc3.root)

    # xpath shorthand
    res = root.xpath('//a')
    ok("element.xpath()", len(res) >= 1)

    # -------------------------------------------------------------------
    print("\n── CSS Selectors ──────────────────────────────────────────────")

    html = pyxml.parse_html("""
    <!DOCTYPE html><html><body>
      <div id="main" class="container">
        <p class="intro active">Hello</p>
        <ul>
          <li class="item">one</li>
          <li class="item active">two</li>
          <li>three</li>
        </ul>
        <a href="https://example.com">link</a>
        <input type="text" disabled>
      </div>
    </body></html>
    """)

    ok("tag selector", len(pyxml.css("p", html)) >= 1)
    ok("id selector", len(pyxml.css("#main", html)) == 1)
    ok("class selector", len(pyxml.css(".item", html)) == 2)
    ok("multi class", len(pyxml.css(".item.active", html)) == 1)
    ok("attr exists", len(pyxml.css("[href]", html)) == 1)
    ok("attr equals", len(pyxml.css('[type="text"]', html)) == 1)
    ok("attr starts-with", len(pyxml.css('[href^="https"]', html)) == 1)
    ok("descendant", len(pyxml.css("div p", html)) >= 1)
    ok("child", len(pyxml.css("ul > li", html)) == 3)
    ok("css_one", pyxml.css_one("#main", html) is not None)
    ok("css_one None", pyxml.css_one("#nope", html) is None)
    ok(":first-child", len(pyxml.css("li:first-child", html)) == 1)
    ok(":last-child", len(pyxml.css("li:last-child", html)) == 1)
    ok(":nth-child(2)", len(pyxml.css("li:nth-child(2)", html)) == 1)
    ok(":nth-child(odd)", len(pyxml.css("li:nth-child(odd)", html)) == 2)
    ok(":not(.active)", len(pyxml.css("li:not(.active)", html)) >= 1)
    ok("doc.css()", len(html.css("li")) == 3)
    ok("element.css()", len(html.root.css(".item")) == 2)
    ok("css_matches", pyxml.css_matches(".active", pyxml.css_one(".active", html)))

    # -------------------------------------------------------------------
    print("\n── Fluent Builder ─────────────────────────────────────────────")

    el = E.person(id="1", _text="Alice")
    ok("E factory tag", el.element.tag == "person")
    ok("E factory attr", el.element.get("id") == "1")
    ok("E factory text", el.element.text == "Alice")

    tree = E.catalog[
        E.book(id="b1")[
            E.title["Python"],
            E.price["42"],
        ],
        E.book(id="b2")[
            E.title["Java"],
            E.price["35"],
        ],
    ]
    ok("E nested children", len(tree.element.find_all("book")) == 2)
    ok("E deep child", tree.element.find("book").find("title").text == "Python")
    xml_str = tree.to_xml()
    ok("E to_xml", "<catalog>" in xml_str)

    doc_b = Doc("root")[
        E.item(id="1")["first"],
        E.item(id="2")["second"],
    ]
    ok("Doc bracket", len(doc_b.document.root.find_all("item")) == 2)
    ok("Doc to_xml", "<?xml" in doc_b.to_xml())

    with Doc("html") as d:
        with d.node("body"):
            d.tag("h1", _text="Title")
            d.tag("p", _text="Body")
    ok("Doc context manager", d.document.root.find_recursive("h1") is not None)
    ok("Doc context manager p", d.document.root.find_recursive("p").text == "Body")

    # -------------------------------------------------------------------
    print("\n── JSON / Dict Conversion ─────────────────────────────────────")

    doc = pyxml.parse_xml('<catalog><book id="1"><title>Python</title></book></catalog>')

    d = pyxml.to_dict(doc.root)
    ok("to_dict tag", d["tag"] == "catalog")
    ok("to_dict children", len(d["children"]) == 1)
    ok("to_dict nested attrs", d["children"][0]["@attrs"]["id"] == "1")

    json_str = pyxml.to_json(doc.root, indent=2)
    ok("to_json string", '"catalog"' in json_str)

    el = pyxml.from_dict({"tag": "person", "@attrs": {"id": "5"},
                          "children": [{"tag": "name", "#text": "Alice"}]})
    ok("from_dict tag", el.tag == "person")
    ok("from_dict attr", el.get("id") == "5")
    ok("from_dict child", el.find("name").text == "Alice")

    el2 = pyxml.from_json('{"tag": "x", "children": [{"tag": "y", "#text": "z"}]}')
    ok("from_json", el2.find("y").text == "z")

    ok("element.to_dict()", doc.root.to_dict()["tag"] == "catalog")
    ok("element.to_json()", '"catalog"' in doc.root.to_json())

    # -------------------------------------------------------------------
    print("\n── Dataclass Mapping ──────────────────────────────────────────")

    @xml_element("book")
    @dataclass
    class Book:
        id:     str = xml_attr()
        title:  str = xml_child(default="")
        price:  float = xml_child(default=0.0)
        tags:   list = xml_child(name="tag", many=True)

    xml_src = '<book id="b1"><title>Python</title><price>42.0</price><tag>programming</tag><tag>beginner</tag></book>'
    book_el = pyxml.parse_xml(xml_src).root
    book = Book.from_xml(book_el)
    ok("dataclass from_xml attr", book.id == "b1")
    ok("dataclass from_xml child", book.title == "Python")
    ok("dataclass from_xml many", len(book.tags) == 2)
    ok("dataclass from_xml type coerce", book.price == 42.0)

    back = book.to_xml()
    ok("dataclass to_xml tag", back.tag == "book")
    ok("dataclass to_xml attr", back.get("id") == "b1")
    ok("dataclass to_xml child", back.find("title").text == "Python")
    ok("dataclass to_xml many", len(back.find_all("tag")) == 2)

    # -------------------------------------------------------------------
    print("\n── SAX Parser ─────────────────────────────────────────────────")

    events = []

    class Collector(ContentHandler):
        def start_element(self, tag, attrs, ns_map):
            events.append(("start", tag, dict(attrs)))
        def end_element(self, tag):
            events.append(("end", tag))
        def characters(self, data):
            if data.strip():
                events.append(("text", data.strip()))
        def comment(self, data):
            events.append(("comment", data.strip()))

    xml_sax = '<r id="1"><!-- note --><a>hello</a><b x="2"/></r>'
    SAXParser().parse(xml_sax, Collector())

    starts = [e for e in events if e[0] == "start"]
    ends   = [e for e in events if e[0] == "end"]
    texts  = [e for e in events if e[0] == "text"]
    comms  = [e for e in events if e[0] == "comment"]

    ok("SAX start events", len(starts) == 3)
    ok("SAX end events", len(ends) == 3)
    ok("SAX text events", texts[0][1] == "hello")
    ok("SAX comment events", len(comms) == 1)
    ok("SAX attributes", starts[0][2].get("id") == "1")

    # SAX large file (memory efficient)
    big_xml = "<items>" + "".join(f"<item id='{i}'>val{i}</item>" for i in range(1000)) + "</items>"
    count = [0]
    class Counter(ContentHandler):
        def start_element(self, tag, attrs, ns_map):
            if tag == "item": count[0] += 1
    SAXParser().parse(big_xml, Counter())
    ok("SAX 1000 items", count[0] == 1000)

    # -------------------------------------------------------------------
    print("\n── XPath: axis::nodetest + cache ──────────────────────────────")

    doc = pyxml.parse_xml("<a><b><c/></b><b><d/></b></a>")

    # Cache test
    pyxml.clear_xpath_cache()
    r1 = pyxml.xpath("//b", doc)
    r2 = pyxml.xpath("//b", doc)
    ok("XPath cache same result", len(r1) == len(r2))

    # following-sibling axis
    b1 = doc.root.find("b")
    res = b1.xpath("following-sibling::b")
    ok("following-sibling::b", len(res) == 1)

    # ancestor axis (clear cache to avoid stale compiled expressions)
    pyxml.clear_xpath_cache()
    c = doc.root.find_recursive("c")
    anc = c.xpath("ancestor::b")
    ok("ancestor::b", len(anc) == 1)

    # self axis
    res = b1.xpath("self::b")
    ok("self::b", len(res) == 1)

    # -------------------------------------------------------------------
    print("\n── Async Parsing ──────────────────────────────────────────────")

    async def test_async():
        doc = await pyxml.parse_xml_async('<root><child>hi</child></root>')
        return doc.root.find("child").text

    result = asyncio.run(test_async())
    ok("parse_xml_async", result == "hi")

    async def test_html_async():
        doc = await pyxml.parse_html_async('<html><body><p>hello</p></body></html>')
        matches = doc.css("p")
        return matches[0].text_content if matches else None

    result2 = asyncio.run(test_html_async())
    ok("parse_html_async", result2 == "hello")

    async def test_sax_async():
        tags = []
        async for event, data in pyxml.sax_events_async("<r><a/><b/></r>"):
            if event == "start":
                tags.append(data[0])
        return tags

    tags = asyncio.run(test_sax_async())
    ok("sax_events_async", "a" in tags and "b" in tags)

    # -------------------------------------------------------------------
    print(f"\n{'='*55}")
    total = passed + failed
    print(f"Results: {passed}/{total} passed", "✓" if failed == 0 else f"  ({failed} failed)")
    if failures:
        print("Failed:", ", ".join(failures))
    return failed == 0


if __name__ == "__main__":
    ok = run_tests()
    sys.exit(0 if ok else 1)
