"""
Tests for advanced features: XSLT, XPath 2.0, namespaces, pathlib, CSS advanced.
"""
import sys, os, pathlib, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pyxml
from pyxml.xslt import XSLTTransformer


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
    print("\n── XSLT Transformer ───────────────────────────────────────────")

    # 1. Identity transform
    xsl_identity = pyxml.parse_xml("""<?xml version="1.0"?>
    <xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
      <xsl:template match="@*|node()">
        <xsl:copy>
          <xsl:apply-templates select="@*|node()"/>
        </xsl:copy>
      </xsl:template>
    </xsl:stylesheet>""")

    src = pyxml.parse_xml('<root><a id="1">hello</a><b>world</b></root>')
    t = XSLTTransformer(xsl_identity)
    result = t.transform(src)
    ok("XSLT identity root", result.root is not None)
    ok("XSLT identity child", result.root.find("a") is not None)
    ok("XSLT identity text", result.root.find("a").text_content.strip() == "hello")

    # 2. value-of
    xsl_val = pyxml.parse_xml("""<?xml version="1.0"?>
    <xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
      <xsl:template match="/">
        <result>
          <xsl:value-of select="//title"/>
        </result>
      </xsl:template>
    </xsl:stylesheet>""")

    src2 = pyxml.parse_xml('<doc><title>Python</title></doc>')
    result2 = XSLTTransformer(xsl_val).transform(src2)
    ok("XSLT value-of", "Python" in result2.root.text_content)

    # 3. for-each + sort
    xsl_foreach = pyxml.parse_xml("""<?xml version="1.0"?>
    <xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
      <xsl:template match="/">
        <items>
          <xsl:for-each select="//item">
            <xsl:sort select="@price" data-type="number" order="ascending"/>
            <item><xsl:value-of select="@name"/></item>
          </xsl:for-each>
        </items>
      </xsl:template>
    </xsl:stylesheet>""")

    src3 = pyxml.parse_xml("""<catalog>
        <item name="C" price="30"/>
        <item name="A" price="10"/>
        <item name="B" price="20"/>
    </catalog>""")
    result3 = XSLTTransformer(xsl_foreach).transform(src3)
    items = result3.root.find_all("item") if result3.root else []
    ok("XSLT for-each count", len(items) == 3, f"got {len(items)}")
    ok("XSLT for-each sort", items[0].text_content == "A" if items else False,
       items[0].text_content if items else "empty")

    # 4. xsl:if + xsl:choose
    xsl_if = pyxml.parse_xml("""<?xml version="1.0"?>
    <xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
      <xsl:template match="/">
        <out>
          <xsl:for-each select="//item">
            <xsl:if test="@active='true'">
              <active><xsl:value-of select="@name"/></active>
            </xsl:if>
          </xsl:for-each>
          <xsl:choose>
            <xsl:when test="count(//item) > 2">
              <count>many</count>
            </xsl:when>
            <xsl:otherwise>
              <count>few</count>
            </xsl:otherwise>
          </xsl:choose>
        </out>
      </xsl:template>
    </xsl:stylesheet>""")

    src4 = pyxml.parse_xml("""<root>
        <item name="x" active="true"/>
        <item name="y" active="false"/>
        <item name="z" active="true"/>
    </root>""")
    result4 = XSLTTransformer(xsl_if).transform(src4)
    active = result4.root.find_all("active") if result4.root else []
    ok("XSLT xsl:if", len(active) == 2, f"got {len(active)}")
    count_el = result4.root.find("count") if result4.root else None
    ok("XSLT xsl:choose", count_el and count_el.text_content == "many",
       count_el.text_content if count_el else "None")

    # 5. Named template + call-template
    xsl_named = pyxml.parse_xml("""<?xml version="1.0"?>
    <xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
      <xsl:template name="greet">
        <xsl:param name="name"/>
        <greeting>Hello, <xsl:value-of select="$name"/>!</greeting>
      </xsl:template>
      <xsl:template match="/">
        <xsl:call-template name="greet">
          <xsl:with-param name="name" select="//person/@name"/>
        </xsl:call-template>
      </xsl:template>
    </xsl:stylesheet>""")

    src5 = pyxml.parse_xml('<data><person name="Alice"/></data>')
    result5 = XSLTTransformer(xsl_named).transform(src5)
    greeting = result5.root
    ok("XSLT call-template", greeting is not None and "Alice" in greeting.text_content,
       greeting.text_content if greeting else "None")

    # 6. xsl:variable + AVT
    xsl_var = pyxml.parse_xml("""<?xml version="1.0"?>
    <xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
      <xsl:template match="/">
        <xsl:variable name="total" select="count(//book)"/>
        <summary count="{$total}">
          <xsl:value-of select="$total"/> books
        </summary>
      </xsl:template>
    </xsl:stylesheet>""")

    src6 = pyxml.parse_xml('<lib><book/><book/><book/></lib>')
    result6 = XSLTTransformer(xsl_var).transform(src6)
    summary = result6.root
    ok("XSLT variable", summary is not None and "3" in summary.text_content,
       summary.text_content if summary else "None")
    ok("XSLT AVT attr", summary and summary.get("count") == "3")

    # 7. transform_to_string
    xsl_out = pyxml.parse_xml("""<?xml version="1.0"?>
    <xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
      <xsl:output method="xml" omit-xml-declaration="yes"/>
      <xsl:template match="/"><r/></xsl:template>
    </xsl:stylesheet>""")
    s = XSLTTransformer(xsl_out).transform_to_string(pyxml.parse_xml('<x/>'))
    ok("XSLT transform_to_string", "<r" in s)
    ok("XSLT omit-xml-declaration", "<?xml" not in s)

    # -------------------------------------------------------------------
    print("\n── XPath 2.0 Functions ────────────────────────────────────────")

    doc = pyxml.parse_xml('<r><a>Hello World</a><b>42</b><c>foo bar</c></r>')
    pyxml.clear_xpath_cache()

    res = pyxml.xpath('upper-case(//a)', doc)
    ok("upper-case()", res == "HELLO WORLD", repr(res))

    res = pyxml.xpath('lower-case(//a)', doc)
    ok("lower-case()", res == "hello world", repr(res))

    res = pyxml.xpath('matches(//a, "hello", "i")', doc)
    ok("matches() case-insensitive", res is True, repr(res))

    res = pyxml.xpath('replace(//a, "World", "Python")', doc)
    ok("replace()", res == "Hello Python", repr(res))

    res = pyxml.xpath('ends-with(//a, "World")', doc)
    ok("ends-with()", res is True)

    res = pyxml.xpath('substring-before(//a, " ")', doc)
    ok("substring-before()", res == "Hello")

    res = pyxml.xpath('substring-after(//a, " ")', doc)
    ok("substring-after()", res == "World")

    doc2 = pyxml.parse_xml('<r><n>3</n><n>1</n><n>4</n><n>1</n><n>5</n></r>')
    pyxml.clear_xpath_cache()

    res = pyxml.xpath('max(//n)', doc2)
    ok("max()", float(res) == 5.0, repr(res))

    res = pyxml.xpath('min(//n)', doc2)
    ok("min()", float(res) == 1.0, repr(res))

    res = pyxml.xpath('abs(-7)', doc2)
    ok("abs()", res == 7.0)

    res = pyxml.xpath('empty(//missing)', doc2)
    ok("empty()", res is True)

    res = pyxml.xpath('exists(//n)', doc2)
    ok("exists()", res is True)

    res = pyxml.xpath('reverse(//n)', doc2)
    ok("reverse()", len(res) == 5 and res[0].text == "5")

    # -------------------------------------------------------------------
    print("\n── Namespace-Aware API ────────────────────────────────────────")

    ns_xml = pyxml.parse_xml("""<?xml version="1.0"?>
    <root xmlns:dc="http://purl.org/dc/elements/1.1/"
          xmlns:atom="http://www.w3.org/2005/Atom">
      <dc:title>My Feed</dc:title>
      <atom:entry>
        <dc:title>Item 1</dc:title>
      </atom:entry>
    </root>""")

    DC = "http://purl.org/dc/elements/1.1/"
    ATOM = "http://www.w3.org/2005/Atom"

    title = ns_xml.root.find_ns("title", DC)
    ok("find_ns()", title is not None and title.text == "My Feed",
       title.text if title else None)

    clark = ns_xml.root.find_clark(f"{{{DC}}}title")
    ok("find_clark()", clark is not None)

    entry = ns_xml.root.find_ns("entry", ATOM)
    ok("find_ns() nested", entry is not None)

    all_dc = ns_xml.root.find_all_ns("title", DC)
    ok("find_all_ns()", len(all_dc) == 1)

    all_dc_clark = ns_xml.root.find_all_clark(f"{{{DC}}}title")
    ok("find_all_clark()", len(all_dc_clark) == 1)

    # -------------------------------------------------------------------
    print("\n── pathlib.Path Support ───────────────────────────────────────")

    with tempfile.TemporaryDirectory() as tmp:
        xml_path = pathlib.Path(tmp) / "test.xml"
        html_path = pathlib.Path(tmp) / "test.html"
        xml_path.write_text('<root><item>hello</item></root>', encoding='utf-8')
        html_path.write_text('<html><body><p>world</p></body></html>', encoding='utf-8')

        doc_xml = pyxml.parse_xml_file(xml_path)
        ok("parse_xml_file(Path)", doc_xml.root.find("item").text == "hello")

        doc_html = pyxml.parse_html_file(html_path)
        ok("parse_html_file(Path)", doc_html.root is not None)

    # -------------------------------------------------------------------
    print("\n── CSS Advanced Selectors ─────────────────────────────────────")

    html = pyxml.parse_html("""<!DOCTYPE html><html><body>
    <div class="box">
      <p id="first">One</p>
      <p>Two</p>
      <p class="last">Three</p>
    </div>
    <section>
      <ul>
        <li>a</li><li>b</li><li>c</li><li>d</li><li>e</li>
      </ul>
    </section>
    </body></html>""")

    ok("CSS :nth-child(even)", len(pyxml.css("li:nth-child(even)", html)) == 2)
    ok("CSS :nth-child(2n+1)", len(pyxml.css("li:nth-child(2n+1)", html)) == 3)
    ok("CSS :only-child", len(pyxml.css("ul:only-child", html)) >= 1)
    ok("CSS sibling ~",  len(pyxml.css("p ~ p", html)) >= 1)
    ok("CSS adjacent +", len(pyxml.css("p + p", html)) >= 1)
    ok("CSS attr $=",    len(pyxml.css('[class$="st"]', html)) >= 1)
    ok("CSS attr *=",    len(pyxml.css('[class*="ox"]', html)) >= 1)
    ok("CSS comma",      len(pyxml.css("p, li", html)) >= 4)
    ok("CSS :not id",    len(pyxml.css("p:not(#first)", html)) >= 1)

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
