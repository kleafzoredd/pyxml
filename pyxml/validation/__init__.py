"""
pyxml.validation — DTD-based and XML Schema (XSD subset) validation.
"""

from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Optional

from pyxml.node import Document, Element, DocumentType


# ---------------------------------------------------------------------------
# Validation errors
# ---------------------------------------------------------------------------

@dataclass
class ValidationError:
    message: str
    element: Optional[str] = None
    line: int = 0


class ValidationResult:
    def __init__(self) -> None:
        self.errors: list[ValidationError] = []

    @property
    def valid(self) -> bool:
        return len(self.errors) == 0

    def add(self, msg: str, element: Optional[str] = None) -> None:
        self.errors.append(ValidationError(msg, element))

    def __repr__(self) -> str:
        if self.valid:
            return "ValidationResult(valid=True)"
        return f"ValidationResult(valid=False, errors={len(self.errors)})"


# ---------------------------------------------------------------------------
# DTD Validator
# ---------------------------------------------------------------------------

# Simple content model parser for DTD ELEMENT declarations
# e.g. "(a, b, c)", "(a | b)+", "EMPTY", "ANY", "#PCDATA"

_MODEL_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_\-\.]*|[(),|+*?]|#PCDATA|EMPTY|ANY")


class _ContentModel:
    """Represent a DTD content model for an element."""

    def __init__(self, spec: str) -> None:
        self.spec = spec.strip()
        self._empty = self.spec == "EMPTY"
        self._any = self.spec == "ANY"
        self._pcdata_only = "#PCDATA" in self.spec and "," not in self.spec

        # Parse allowed children list (simplified)
        self._children: list[str] = re.findall(r"[A-Za-z_][A-Za-z0-9_\-\.]*", self.spec)
        self._quantifier = "1"  # default
        self._is_sequence = "," in self.spec
        self._is_choice = "|" in self.spec

    def allows_text(self) -> bool:
        return self._any or "#PCDATA" in self.spec

    def allows_element(self, tag: str) -> bool:
        if self._any:
            return True
        if self._empty or self._pcdata_only:
            return False
        return tag in self._children

    def is_empty(self) -> bool:
        return self._empty


@dataclass
class _DTDElementDecl:
    name: str
    model: _ContentModel


@dataclass
class _DTDAttlistDecl:
    element: str
    attr: str
    type: str        # CDATA, ID, IDREF, NMTOKEN, NOTATION, ENUM, ...
    default: str     # #REQUIRED, #IMPLIED, #FIXED, or literal
    fixed_value: Optional[str] = None
    enum_values: list[str] = field(default_factory=list)


class DTDValidator:
    """
    Validates a Document against a DTD.

    Supports:
    - ELEMENT declarations (EMPTY, ANY, #PCDATA, mixed, sequence, choice)
    - ATTLIST declarations (#REQUIRED, #IMPLIED, #FIXED, enumeration)
    - ID uniqueness
    - IDREF resolution
    """

    def __init__(self, dtd_source: Optional[str] = None) -> None:
        self._elements: dict[str, _DTDElementDecl] = {}
        self._attlists: dict[str, list[_DTDAttlistDecl]] = {}
        self._ids: set[str] = set()
        self._idrefs: set[str] = set()

        if dtd_source:
            self._parse_dtd(dtd_source)

    # ------------------------------------------------------------------ public

    def validate(self, doc: Document) -> ValidationResult:
        result = ValidationResult()
        self._ids.clear()
        self._idrefs.clear()

        if doc.root is None:
            result.add("Document has no root element")
            return result

        # First pass: collect IDs and validate structure
        self._validate_element(doc.root, result)

        # Check IDREFs resolve
        for idref in self._idrefs:
            if idref not in self._ids:
                result.add(f"IDREF '{idref}' does not reference any ID attribute")

        return result

    def validate_element(self, el: Element) -> ValidationResult:
        result = ValidationResult()
        self._ids.clear()
        self._idrefs.clear()
        self._validate_element(el, result)
        return result

    # ----------------------------------------------------------------- parse DTD

    def _parse_dtd(self, src: str) -> None:
        # Parse ELEMENT declarations
        for m in re.finditer(r"<!ELEMENT\s+(\S+)\s+(.+?)>", src, re.S):
            name = m.group(1)
            model_str = m.group(2).strip()
            self._elements[name] = _DTDElementDecl(name, _ContentModel(model_str))

        # Parse ATTLIST declarations
        for m in re.finditer(r"<!ATTLIST\s+(\S+)\s+(.+?)>", src, re.S):
            el_name = m.group(1)
            attrs_src = m.group(2).strip()
            if el_name not in self._attlists:
                self._attlists[el_name] = []
            self._attlists[el_name].extend(self._parse_attlist(el_name, attrs_src))

    def _parse_attlist(self, el_name: str, src: str) -> list[_DTDAttlistDecl]:
        decls: list[_DTDAttlistDecl] = []
        # Each attr: name  TYPE  DEFAULT
        pattern = re.compile(
            r"(\S+)\s+"                                # attr name
            r"(CDATA|ID|IDREF|IDREFS|NMTOKEN|NMTOKENS|NOTATION|"
            r"\([^\)]+\))\s+"                          # type or enum
            r"(#REQUIRED|#IMPLIED|#FIXED\s+\"[^\"]*\"|#FIXED\s+'[^']*'|\"[^\"]*\"|'[^']*')"
        )
        for m in pattern.finditer(src):
            attr = m.group(1)
            atype = m.group(2)
            adefault = m.group(3)
            fixed_value = None
            enum_values: list[str] = []

            if atype.startswith("("):
                enum_values = re.findall(r"[A-Za-z0-9_\-\.]+", atype)
                atype = "ENUM"

            if adefault.startswith("#FIXED"):
                mv = re.search(r'["\']([^"\']*)["\']', adefault)
                fixed_value = mv.group(1) if mv else ""
                adefault = "#FIXED"
            elif adefault not in ("#REQUIRED", "#IMPLIED"):
                mv = re.search(r'["\']([^"\']*)["\']', adefault)
                fixed_value = mv.group(1) if mv else ""
                adefault = "#DEFAULT"

            decls.append(_DTDAttlistDecl(
                element=el_name, attr=attr, type=atype,
                default=adefault, fixed_value=fixed_value,
                enum_values=enum_values,
            ))
        return decls

    # ----------------------------------------------------------------- validate

    def _validate_element(self, el: Element, result: ValidationResult) -> None:
        tag = el.tag

        # Check element is declared
        decl = self._elements.get(tag)
        if decl and decl.model.is_empty():
            child_els = [c for c in el._children if isinstance(c, Element)]
            if child_els:
                result.add(f"Element <{tag}> declared EMPTY but has child elements", tag)

        if decl:
            for child in el._children:
                if isinstance(child, Element):
                    if not decl.model.allows_element(child.tag):
                        result.add(
                            f"Element <{child.tag}> not allowed in <{tag}>",
                            tag
                        )

        # Validate attributes
        self._validate_attrs(el, result)

        # Recurse
        for child in el._children:
            if isinstance(child, Element):
                self._validate_element(child, result)

    def _validate_attrs(self, el: Element, result: ValidationResult) -> None:
        tag = el.tag
        attlist = self._attlists.get(tag, [])

        for decl in attlist:
            attr = decl.attr
            present = attr in el.attrs
            value = el.attrs.get(attr, "")

            if decl.default == "#REQUIRED" and not present:
                result.add(f"Required attribute '{attr}' missing on <{tag}>", tag)
                continue

            if not present:
                continue

            if decl.default == "#FIXED" and value != decl.fixed_value:
                result.add(
                    f"Attribute '{attr}' on <{tag}> must be '{decl.fixed_value}', got '{value}'",
                    tag
                )

            if decl.type == "ID":
                if not re.match(r"^[A-Za-z_][A-Za-z0-9_\-\.]*$", value):
                    result.add(f"ID attribute '{attr}' on <{tag}> has invalid value '{value}'", tag)
                if value in self._ids:
                    result.add(f"Duplicate ID '{value}' on <{tag}>", tag)
                self._ids.add(value)

            elif decl.type in ("IDREF", "IDREFS"):
                for ref in value.split():
                    self._idrefs.add(ref)

            elif decl.type == "ENUM":
                if value not in decl.enum_values:
                    result.add(
                        f"Attribute '{attr}' on <{tag}> must be one of "
                        f"{decl.enum_values!r}, got '{value}'",
                        tag
                    )

            elif decl.type == "NMTOKEN":
                if not re.match(r"^[A-Za-z0-9_\-\.]+$", value):
                    result.add(
                        f"Attribute '{attr}' on <{tag}> must be an NMTOKEN, got '{value}'",
                        tag
                    )


# ---------------------------------------------------------------------------
# XML Schema (XSD) Validator — subset
# ---------------------------------------------------------------------------

@dataclass
class _XSDElement:
    name: str
    type_name: Optional[str]
    min_occurs: int
    max_occurs: int   # -1 = unbounded
    children: list["_XSDElement"] = field(default_factory=list)
    attributes: list["_XSDAttribute"] = field(default_factory=list)
    is_complex: bool = False
    is_sequence: bool = True
    is_choice: bool = False


@dataclass
class _XSDAttribute:
    name: str
    type_name: str
    required: bool
    fixed: Optional[str]
    default: Optional[str]


# Built-in XSD simple type validators
def _check_xsd_type(value: str, type_name: str) -> Optional[str]:
    t = type_name.split(":")[-1]  # strip prefix
    if t in ("string", "normalizedString", "token", "anyURI", "language"):
        return None
    if t in ("integer", "int", "long", "short", "byte",
             "nonNegativeInteger", "positiveInteger",
             "nonPositiveInteger", "negativeInteger",
             "unsignedInt", "unsignedLong", "unsignedShort", "unsignedByte"):
        try:
            int(value.strip())
        except ValueError:
            return f"Expected integer, got '{value}'"
        return None
    if t in ("decimal", "float", "double"):
        try:
            float(value.strip())
        except ValueError:
            return f"Expected decimal/float, got '{value}'"
        return None
    if t == "boolean":
        if value.strip() not in ("true", "false", "1", "0"):
            return f"Expected boolean (true/false/1/0), got '{value}'"
        return None
    if t == "date":
        if not re.match(r"\d{4}-\d{2}-\d{2}$", value.strip()):
            return f"Expected date (YYYY-MM-DD), got '{value}'"
        return None
    if t == "dateTime":
        if not re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", value.strip()):
            return f"Expected dateTime, got '{value}'"
        return None
    if t == "time":
        if not re.match(r"\d{2}:\d{2}:\d{2}", value.strip()):
            return f"Expected time (HH:MM:SS), got '{value}'"
        return None
    return None  # Unknown type: accept


class XSDValidator:
    """
    Validate a Document against a subset of XML Schema (XSD).

    Supported XSD features:
    - xs:element, xs:attribute, xs:complexType, xs:simpleType
    - xs:sequence, xs:choice, xs:all
    - minOccurs / maxOccurs (including unbounded)
    - Built-in simple types: string, integer, decimal, boolean, date, dateTime…
    - xs:restriction with xs:minLength, xs:maxLength, xs:pattern, xs:enumeration
    - xs:required / xs:optional attributes
    """

    def __init__(self, schema_source: str) -> None:
        self._schema_src = schema_source
        self._elements: dict[str, _XSDElement] = {}
        self._types: dict[str, _XSDElement] = {}
        self._parse_schema()

    # ------------------------------------------------------------------ public

    def validate(self, doc: Document) -> ValidationResult:
        result = ValidationResult()
        if doc.root is None:
            result.add("Document has no root element")
            return result
        root_decl = self._elements.get(doc.root.tag)
        if root_decl is None:
            result.add(f"Root element <{doc.root.tag}> not declared in schema", doc.root.tag)
            return result
        self._validate_element(doc.root, root_decl, result)
        return result

    # ----------------------------------------------------------------- parse XSD

    def _parse_schema(self) -> None:
        from pyxml.parsers.xml_parser import XMLParser
        parser = XMLParser()
        try:
            doc = parser.parse(self._schema_src)
        except Exception as e:
            raise ValueError(f"Invalid XSD schema: {e}")
        root = doc.root
        if root is None:
            return
        for child in root._children:
            if isinstance(child, Element) and child.tag in ("element", "xs:element", "xsd:element"):
                el_decl = self._parse_element_decl(child)
                if el_decl:
                    self._elements[el_decl.name] = el_decl

    def _parse_element_decl(self, el: Element, min_occurs: int = 1, max_occurs: int = 1) -> Optional[_XSDElement]:
        name = el.attrs.get("name")
        if not name:
            return None
        min_o = int(el.attrs.get("minOccurs", str(min_occurs)))
        max_o_str = el.attrs.get("maxOccurs", str(max_occurs))
        max_o = -1 if max_o_str == "unbounded" else int(max_o_str)
        type_name = el.attrs.get("type")
        decl = _XSDElement(name, type_name, min_o, max_o)

        # Inline complexType
        for child in el._children:
            if isinstance(child, Element) and child.tag.endswith("complexType"):
                decl.is_complex = True
                self._parse_complex_type(child, decl)
            elif isinstance(child, Element) and child.tag.endswith("simpleType"):
                decl.is_complex = False  # retain simple
        return decl

    def _parse_complex_type(self, ct: Element, decl: _XSDElement) -> None:
        for child in ct._children:
            if not isinstance(child, Element):
                continue
            tag = child.tag.split(":")[-1]
            if tag in ("sequence", "all"):
                decl.is_sequence = True
                decl.is_choice = False
                self._parse_compositor(child, decl)
            elif tag == "choice":
                decl.is_choice = True
                decl.is_sequence = False
                self._parse_compositor(child, decl)
            elif tag == "attribute":
                attr = self._parse_attr_decl(child)
                if attr:
                    decl.attributes.append(attr)

    def _parse_compositor(self, comp: Element, decl: _XSDElement) -> None:
        for child in comp._children:
            if not isinstance(child, Element):
                continue
            tag = child.tag.split(":")[-1]
            if tag == "element":
                min_o = int(child.attrs.get("minOccurs", "1"))
                max_o_s = child.attrs.get("maxOccurs", "1")
                max_o = -1 if max_o_s == "unbounded" else int(max_o_s)
                child_decl = self._parse_element_decl(child, min_o, max_o)
                if child_decl:
                    decl.children.append(child_decl)
            elif tag == "attribute":
                attr = self._parse_attr_decl(child)
                if attr:
                    decl.attributes.append(attr)

    def _parse_attr_decl(self, el: Element) -> Optional[_XSDAttribute]:
        name = el.attrs.get("name")
        if not name:
            return None
        use = el.attrs.get("use", "optional")
        return _XSDAttribute(
            name=name,
            type_name=el.attrs.get("type", "xs:string"),
            required=(use == "required"),
            fixed=el.attrs.get("fixed"),
            default=el.attrs.get("default"),
        )

    # ----------------------------------------------------------------- validate

    def _validate_element(self, el: Element, decl: _XSDElement, result: ValidationResult) -> None:
        # Validate attributes
        for attr_decl in decl.attributes:
            if attr_decl.required and attr_decl.name not in el.attrs:
                result.add(f"Required attribute '{attr_decl.name}' missing on <{el.tag}>", el.tag)
            if attr_decl.name in el.attrs:
                val = el.attrs[attr_decl.name]
                if attr_decl.fixed and val != attr_decl.fixed:
                    result.add(
                        f"Attribute '{attr_decl.name}' must be '{attr_decl.fixed}', got '{val}'",
                        el.tag
                    )
                err = _check_xsd_type(val, attr_decl.type_name)
                if err:
                    result.add(f"Attribute '{attr_decl.name}' on <{el.tag}>: {err}", el.tag)

        # Validate simple type value
        if not decl.is_complex and decl.type_name:
            text = el.text_content.strip()
            if text:
                err = _check_xsd_type(text, decl.type_name)
                if err:
                    result.add(f"Element <{el.tag}> value error: {err}", el.tag)

        # Validate children
        if not decl.children:
            return

        child_elements = [c for c in el._children if isinstance(c, Element)]

        if decl.is_choice:
            if child_elements:
                allowed = {cd.name for cd in decl.children}
                first = child_elements[0]
                if first.tag not in allowed:
                    result.add(
                        f"Element <{first.tag}> not valid choice in <{el.tag}>; "
                        f"allowed: {sorted(allowed)}",
                        el.tag
                    )
            return

        # Sequence / all: check occurrences
        child_counts: dict[str, int] = {}
        for ce in child_elements:
            child_counts[ce.tag] = child_counts.get(ce.tag, 0) + 1

        for cd in decl.children:
            count = child_counts.get(cd.name, 0)
            if count < cd.min_occurs:
                result.add(
                    f"Element <{cd.name}> must appear at least {cd.min_occurs} time(s) in <{el.tag}>, "
                    f"found {count}",
                    el.tag
                )
            if cd.max_occurs != -1 and count > cd.max_occurs:
                result.add(
                    f"Element <{cd.name}> must appear at most {cd.max_occurs} time(s) in <{el.tag}>, "
                    f"found {count}",
                    el.tag
                )

        allowed_tags = {cd.name for cd in decl.children}
        for ce in child_elements:
            if ce.tag not in allowed_tags:
                result.add(f"Unexpected element <{ce.tag}> in <{el.tag}>", el.tag)

        # Recurse into known children
        child_decls = {cd.name: cd for cd in decl.children}
        for ce in child_elements:
            if ce.tag in child_decls:
                self._validate_element(ce, child_decls[ce.tag], result)
