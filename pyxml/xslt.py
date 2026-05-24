"""
pyxml.xslt — XSLT 1.0 subset transformer.

Supported:
    xsl:stylesheet, xsl:transform
    xsl:template (match=, name=, priority=)
    xsl:apply-templates (select=, mode=)
    xsl:call-template (name=)
    xsl:with-param, xsl:param
    xsl:value-of (select=, disable-output-escaping=)
    xsl:copy-of (select=)
    xsl:copy
    xsl:element (name=, namespace=)
    xsl:attribute (name=)
    xsl:text
    xsl:comment
    xsl:processing-instruction
    xsl:if (test=)
    xsl:choose / xsl:when / xsl:otherwise
    xsl:for-each (select=)
    xsl:sort (select=, order=, data-type=)
    xsl:variable (name=, select=)
    xsl:output (method=, indent=, encoding=, omit-xml-declaration=)
    xsl:strip-space, xsl:preserve-space
    Literal result elements

Usage::

    import pyxml
    from pyxml.xslt import XSLTTransformer

    xsl = pyxml.parse_xml(open('style.xsl').read())
    transformer = XSLTTransformer(xsl)

    doc = pyxml.parse_xml(open('data.xml').read())
    result = transformer.transform(doc)
    print(pyxml.to_xml(result, indent='  '))
"""

from __future__ import annotations
import re
from typing import Optional, Any
from pyxml.node import (
    Document, Element, Text, Comment,
    ProcessingInstruction, CDataSection, Node,
)
from pyxml.xpath import xpath as _xpath, XPathEvaluator, _to_string, _to_bool, _to_number


XSL_NS = "http://www.w3.org/1999/XSL/Transform"
_XSL_TAGS = {
    "stylesheet", "transform", "template", "apply-templates",
    "call-template", "with-param", "param", "value-of", "copy-of", "copy",
    "element", "attribute", "text", "comment", "processing-instruction",
    "if", "choose", "when", "otherwise", "for-each", "sort",
    "variable", "output", "strip-space", "preserve-space",
    "number", "message", "fallback", "apply-imports",
}


def _xsl(tag: str) -> bool:
    """True if element tag is an XSL instruction."""
    return tag in _XSL_TAGS or tag.startswith("xsl:")


def _local(tag: str) -> str:
    return tag.split(":")[-1] if ":" in tag else tag


# ---------------------------------------------------------------------------
# Template
# ---------------------------------------------------------------------------

class _Template:
    def __init__(self, el: Element, priority: float) -> None:
        self.el = el
        self.match: Optional[str] = el.attrs.get("match")
        self.name: Optional[str] = el.attrs.get("name")
        self.mode: Optional[str] = el.attrs.get("mode")
        self.priority = priority
        # Params declared inside template
        self.params: dict[str, Optional[str]] = {}
        for child in el._children:
            if isinstance(child, Element) and _local(child.tag) == "param":
                pname = child.attrs.get("name", "")
                psel = child.attrs.get("select")
                self.params[pname] = psel


# ---------------------------------------------------------------------------
# Transformer
# ---------------------------------------------------------------------------

class XSLTTransformer:
    """
    XSLT 1.0 subset transformer.

    Parameters
    ----------
    stylesheet : Document | Element
        Parsed XSLT stylesheet document.
    """

    def __init__(self, stylesheet: Document | Element) -> None:
        if isinstance(stylesheet, Document):
            root = stylesheet.root
        else:
            root = stylesheet
        if root is None:
            raise ValueError("Empty stylesheet")
        self._stylesheet_root = root
        self._templates: list[_Template] = []
        self._named_templates: dict[str, _Template] = {}
        self._variables: dict[str, Any] = {}
        self._output_opts: dict[str, str] = {
            "method": "xml",
            "indent": "no",
            "encoding": "utf-8",
            "omit-xml-declaration": "no",
        }
        self._strip_spaces: set[str] = set()
        self._preserve_spaces: set[str] = set()
        self._parse_stylesheet(root)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def transform(self, source: Document | Element,
                  params: Optional[dict[str, Any]] = None) -> Document:
        """
        Transform ``source`` and return a new Document.

        Parameters
        ----------
        source : Document | Element
            The XML document or element to transform.
        params : dict, optional
            Top-level stylesheet parameters.
        """
        if isinstance(source, Document):
            context = source
        else:
            doc = Document()
            doc.append_child(source)
            context = doc

        result_doc = Document()
        result_doc.encoding = self._output_opts.get("encoding", "utf-8")

        global_vars = dict(self._variables)
        if params:
            global_vars.update(params)

        # Try matching the Document node itself first (for match="/" templates)
        self._apply_templates([context], result_doc, global_vars, mode=None)

        return result_doc

    def transform_to_string(self, source: Document | Element,
                            params: Optional[dict[str, Any]] = None) -> str:
        """Transform and serialize to string."""
        import pyxml
        doc = self.transform(source, params)
        method = self._output_opts.get("method", "xml")
        indent = self._output_opts.get("indent", "no") == "yes"
        omit_decl = self._output_opts.get("omit-xml-declaration", "no") == "yes"
        ind = "  " if indent else None
        if method == "html":
            return pyxml.to_html(doc, indent=ind)
        return pyxml.to_xml(doc, indent=ind, xml_declaration=not omit_decl)

    # ------------------------------------------------------------------
    # Stylesheet parsing
    # ------------------------------------------------------------------

    def _parse_stylesheet(self, root: Element) -> None:
        for child in root._children:
            if not isinstance(child, Element):
                continue
            local = _local(child.tag)
            if local == "template":
                prio_str = child.attrs.get("priority")
                prio = float(prio_str) if prio_str else self._default_priority(child)
                tmpl = _Template(child, prio)
                self._templates.append(tmpl)
                if tmpl.name:
                    self._named_templates[tmpl.name] = tmpl
            elif local == "variable":
                name = child.attrs.get("name", "")
                sel = child.attrs.get("select")
                self._variables[name] = sel  # lazy; resolved at transform time
            elif local == "output":
                self._output_opts.update({
                    k: v for k, v in child.attrs.items()
                    if k in self._output_opts or k.startswith("omit")
                })
            elif local == "strip-space":
                for el_name in child.attrs.get("elements", "").split():
                    self._strip_spaces.add(el_name)
            elif local == "preserve-space":
                for el_name in child.attrs.get("elements", "").split():
                    self._preserve_spaces.add(el_name)

        # Sort templates: higher priority first, document order as tie-break
        self._templates.sort(key=lambda t: -t.priority)

    @staticmethod
    def _default_priority(el: Element) -> float:
        match = el.attrs.get("match", "")
        if not match:
            return -0.5
        # Simple heuristic based on selector complexity
        if match in ("*", "node()", "text()", "comment()",
                     "processing-instruction()"):
            return -0.5
        if re.match(r"^[A-Za-z_][A-Za-z0-9_\-\.]*$", match):
            return 0.0
        if "@" in match or "[" in match:
            return 0.5
        return 0.5

    # ------------------------------------------------------------------
    # Core evaluation
    # ------------------------------------------------------------------

    def _apply_templates(self, nodes: list[Node], result: Node,
                          variables: dict, mode: Optional[str]) -> None:
        for node in nodes:
            tmpl = self._find_template(node, mode)
            if tmpl:
                self._apply_template(tmpl, node, result, variables)
            else:
                self._built_in_template(node, result, variables, mode)

    def _find_template(self, node: Node, mode: Optional[str]) -> Optional[_Template]:
        for tmpl in self._templates:
            if tmpl.mode != mode:
                continue
            if tmpl.match and self._matches_pattern(tmpl.match, node):
                return tmpl
        return None

    def _matches_pattern(self, pattern: str, node: Node) -> bool:
        """Test whether node matches an XSLT match pattern."""
        # Patterns can be union: "a | b"
        for part in pattern.split("|"):
            part = part.strip()
            if self._matches_single_pattern(part, node):
                return True
        return False

    def _matches_single_pattern(self, pattern: str, node) -> bool:
        from pyxml.xpath import _AttrProxy
        if pattern == "@*":
            return isinstance(node, _AttrProxy)
        if pattern == "*":
            return isinstance(node, Element)
        if pattern == "node()":
            return not isinstance(node, _AttrProxy)
        if pattern == "text()":
            return isinstance(node, Text)
        if pattern == "comment()":
            return isinstance(node, Comment)
        if pattern == "processing-instruction()":
            return isinstance(node, ProcessingInstruction)
        if pattern == "/":
            from pyxml.node import Document
            return isinstance(node, Document)
        if pattern.startswith("/"):
            return False  # complex absolute pattern; simplified
        if isinstance(node, Element):
            # Simple tag match with optional predicate
            m = re.match(r"^([A-Za-z_\*][A-Za-z0-9_\-\.\*]*)(\[.+\])?$", pattern)
            if m:
                tag_pat, pred = m.group(1), m.group(2)
                if tag_pat != "*" and node.tag != tag_pat:
                    return False
                if pred:
                    try:
                        ev = XPathEvaluator(node)
                        res = ev.evaluate(f"self::*{pred}", node)
                        return bool(res)
                    except Exception:
                        return False
                return True
            # path pattern like "a/b"
            if "/" in pattern:
                parts = [p.strip() for p in pattern.split("/")]
                return self._match_path_pattern(parts, node)
        return False

    def _match_path_pattern(self, parts: list[str], node: Node) -> bool:
        if not parts:
            return True
        last = parts[-1]
        if last != "*" and isinstance(node, Element) and node.tag != last:
            return False
        if len(parts) == 1:
            return True
        if node.parent and isinstance(node.parent, Element):
            return self._match_path_pattern(parts[:-1], node.parent)
        return False

    def _built_in_template(self, node: Node, result: Node,
                            variables: dict, mode: Optional[str]) -> None:
        if isinstance(node, (Document, Element)):
            children = node._children if isinstance(node, Document) else node._children
            self._apply_templates(children, result, variables, mode)
        elif isinstance(node, Text):
            result.append_child(Text(node.data))

    def _apply_template(self, tmpl: _Template, context: Node,
                         result: Node, parent_vars: dict) -> None:
        variables = dict(parent_vars)
        # Resolve template params with defaults
        for pname, psel in tmpl.params.items():
            if pname not in variables:
                if psel:
                    variables[pname] = self._eval_xpath(psel, context, variables)
                else:
                    variables[pname] = None
        self._process_children(tmpl.el, context, result, variables)

    def _process_children(self, template_el: Element, context: Node,
                           result: Node, variables: dict) -> None:
        for child in template_el._children:
            if isinstance(child, Text):
                data = child.data
                if data.strip() or not self._strip_spaces:
                    result.append_child(Text(data))
            elif isinstance(child, Element):
                self._process_instruction(child, context, result, variables)

    def _process_instruction(self, instr: Element, context: Node,
                              result: Node, variables: dict) -> None:
        local = _local(instr.tag)

        if local == "value-of":
            sel = instr.attrs.get("select", ".")
            val = self._eval_xpath(sel, context, variables)
            text = _to_string(val)
            if instr.attrs.get("disable-output-escaping") == "yes":
                result.append_child(Text(text))
            else:
                result.append_child(Text(text))

        elif local == "copy-of":
            from pyxml.xpath import _AttrProxy
            sel = instr.attrs.get("select", ".")
            val = self._eval_xpath(sel, context, variables)
            if isinstance(val, list):
                for node in val:
                    if isinstance(node, _AttrProxy):
                        if isinstance(result, Element):
                            result.set(node.name, node.value)
                    elif hasattr(node, 'clone'):
                        result.append_child(node.clone(deep=True))
            else:
                result.append_child(Text(_to_string(val)))

        elif local == "copy":
            from pyxml.xpath import _AttrProxy
            from pyxml.node import Document as _Doc
            if isinstance(context, _AttrProxy):
                if isinstance(result, Element):
                    result.set(context.name, context.value)
            elif isinstance(context, _Doc):
                # Copy document = just process children into result
                self._process_children(instr, context, result, variables)
            elif isinstance(context, Element):
                new_el = Element(context.tag, ns=context.ns)
                new_el.attrs = dict(context.attrs)
                result.append_child(new_el)
                self._process_children(instr, context, new_el, variables)
            elif isinstance(context, Text):
                result.append_child(Text(context.data))
            elif hasattr(context, 'clone'):
                result.append_child(context.clone(deep=False))

        elif local == "apply-templates":
            sel = instr.attrs.get("select")
            mode = instr.attrs.get("mode")
            nodes = self._eval_xpath(sel, context, variables) if sel else (
                [n for n in context._children] if hasattr(context, "_children") else []
            )
            if not isinstance(nodes, list):
                nodes = [context]
            # Handle xsl:sort
            sort_instrs = [c for c in instr._children
                           if isinstance(c, Element) and _local(c.tag) == "sort"]
            if sort_instrs:
                nodes = self._sort_nodes(nodes, sort_instrs, context, variables)
            # Collect with-param
            with_params: dict[str, Any] = {}
            for c in instr._children:
                if isinstance(c, Element) and _local(c.tag) == "with-param":
                    pname = c.attrs.get("name", "")
                    psel = c.attrs.get("select")
                    with_params[pname] = (
                        self._eval_xpath(psel, context, variables)
                        if psel else None
                    )
            merged = {**variables, **with_params}
            self._apply_templates(nodes, result, merged, mode)

        elif local == "call-template":
            name = instr.attrs.get("name", "")
            tmpl = self._named_templates.get(name)
            if not tmpl:
                return
            with_params: dict[str, Any] = {}
            for c in instr._children:
                if isinstance(c, Element) and _local(c.tag) == "with-param":
                    pname = c.attrs.get("name", "")
                    psel = c.attrs.get("select")
                    with_params[pname] = (
                        self._eval_xpath(psel, context, variables)
                        if psel else None
                    )
            merged = {**variables, **with_params}
            self._apply_template(tmpl, context, result, merged)

        elif local == "element":
            name = self._avt(instr.attrs.get("name", "elem"), context, variables)
            new_el = Element(name)
            result.append_child(new_el)
            self._process_children(instr, context, new_el, variables)

        elif local == "attribute":
            name = self._avt(instr.attrs.get("name", "attr"), context, variables)
            # collect text value from children
            parts: list[str] = []
            for c in instr._children:
                if isinstance(c, Text):
                    parts.append(c.data)
                elif isinstance(c, Element) and _local(c.tag) == "value-of":
                    sel = c.attrs.get("select", ".")
                    parts.append(_to_string(self._eval_xpath(sel, context, variables)))
            val = "".join(parts)
            if isinstance(result, Element):
                result.set(name, val)

        elif local == "text":
            for c in instr._children:
                if isinstance(c, Text):
                    result.append_child(Text(c.data))

        elif local == "comment":
            parts: list[str] = []
            for c in instr._children:
                if isinstance(c, Text):
                    parts.append(c.data)
            result.append_child(Comment("".join(parts)))

        elif local == "processing-instruction":
            target = instr.attrs.get("name", "pi")
            parts: list[str] = []
            for c in instr._children:
                if isinstance(c, Text):
                    parts.append(c.data)
            result.append_child(ProcessingInstruction(target, "".join(parts)))

        elif local == "if":
            test = instr.attrs.get("test", "false()")
            if _to_bool(self._eval_xpath(test, context, variables)):
                self._process_children(instr, context, result, variables)

        elif local == "choose":
            for c in instr._children:
                if not isinstance(c, Element):
                    continue
                clocal = _local(c.tag)
                if clocal == "when":
                    test = c.attrs.get("test", "false()")
                    if _to_bool(self._eval_xpath(test, context, variables)):
                        self._process_children(c, context, result, variables)
                        break
                elif clocal == "otherwise":
                    self._process_children(c, context, result, variables)
                    break

        elif local == "for-each":
            sel = instr.attrs.get("select", ".")
            nodes = self._eval_xpath(sel, context, variables)
            if not isinstance(nodes, list):
                nodes = [nodes] if nodes else []
            sort_instrs = [c for c in instr._children
                           if isinstance(c, Element) and _local(c.tag) == "sort"]
            if sort_instrs:
                nodes = self._sort_nodes(nodes, sort_instrs, context, variables)
            for node in nodes:
                self._process_children(instr, node, result, variables)

        elif local == "variable":
            name = instr.attrs.get("name", "")
            sel = instr.attrs.get("select")
            if sel:
                variables[name] = self._eval_xpath(sel, context, variables)
            else:
                # Content of variable
                frag_doc = Document()
                self._process_children(instr, context, frag_doc, variables)
                variables[name] = frag_doc._children

        elif local in ("param", "sort", "with-param", "output",
                       "strip-space", "preserve-space"):
            pass  # handled elsewhere

        elif local == "number":
            sel = instr.attrs.get("value", "position()")
            val = self._eval_xpath(sel, context, variables)
            result.append_child(Text(_to_string(float(_to_number(val))).rstrip("0").rstrip(".")))

        elif local == "message":
            pass  # silent in this implementation

        else:
            # Literal result element
            new_el = Element(instr.tag, ns=instr.ns)
            # Copy non-xsl attributes, processing AVTs
            for attr_name, attr_val in instr.attrs.items():
                new_el.set(attr_name, self._avt(attr_val, context, variables))
            result.append_child(new_el)
            self._process_children(instr, context, new_el, variables)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _eval_xpath(self, expr: str, context: Node, variables: dict) -> Any:
        """Evaluate XPath expression with variable bindings."""
        try:
            ev = XPathEvaluator(context)
            # Inject variables as $ references (simplified: pre-substitute)
            resolved = self._substitute_vars(expr, variables)
            return ev.evaluate(resolved, context)
        except Exception:
            return []

    def _substitute_vars(self, expr: str, variables: dict) -> str:
        """Replace $varname references with their string values."""
        def replace(m):
            name = m.group(1)
            val = variables.get(name, "")
            if isinstance(val, list):
                # Stringify first node if available
                s = _to_string(val) if val else ""
                return f'"{s}"'
            return f'"{_to_string(val)}"'
        return re.sub(r"\$([A-Za-z_][A-Za-z0-9_\-\.]*)", replace, expr)

    def _avt(self, template: str, context: Node, variables: dict) -> str:
        """Process an Attribute Value Template: {xpath-expr} → value."""
        def replace(m):
            expr = m.group(1)
            val = self._eval_xpath(expr, context, variables)
            return _to_string(val)
        return re.sub(r"\{([^}]+)\}", replace, template)

    def _sort_nodes(self, nodes: list[Node], sort_instrs: list[Element],
                    context: Node, variables: dict) -> list[Node]:
        """Sort a node list according to xsl:sort instructions."""
        # Process in reverse order (innermost sort first)
        for sort_el in reversed(sort_instrs):
            sel   = sort_el.attrs.get("select", ".")
            order = sort_el.attrs.get("order", "ascending")
            dtype = sort_el.attrs.get("data-type", "text")
            reverse = (order == "descending")

            def key_fn(node, sel=sel, dtype=dtype):
                val = _to_string(self._eval_xpath(sel, node, variables))
                if dtype == "number":
                    try:
                        return float(val)
                    except ValueError:
                        return 0.0
                return val.lower()

            nodes = sorted(nodes, key=key_fn, reverse=reverse)
        return nodes
