"""
pyxml.convert — Conversion utilities.

    xml ↔ dict/JSON
    xml ↔ Python dataclasses  (via @xml_element decorator)

XML → dict
----------
    d = to_dict(doc.root)
    # {'tag': 'root', 'attrs': {...}, 'text': '...', 'children': [...]}

dict → XML
----------
    el = from_dict({'tag': 'root', 'attrs': {'id': '1'}, 'children': [
        {'tag': 'name', 'text': 'Alice'}
    ]})

XML → JSON
----------
    json_str = to_json(doc.root, indent=2)

JSON → XML
----------
    doc = from_json(json_str)

Dataclass mapping
-----------------
    @xml_element("person")
    @dataclass
    class Person:
        id:   str = xml_attr()
        name: str = xml_child()
        age:  int = xml_child(default=0)

    p = Person.from_xml(element)
    el = p.to_xml()
"""

from __future__ import annotations
import json
from dataclasses import fields as dc_fields, field as dc_field
from typing import Any, Optional, Type, TypeVar, get_type_hints
from pyxml.node import (
    Document, Element, Text, Comment, CDataSection,
    ProcessingInstruction, Node,
)


# ---------------------------------------------------------------------------
# XML → dict / JSON
# ---------------------------------------------------------------------------

def to_dict(node: Node, *, include_comments: bool = False,
            text_key: str = "#text",
            attrs_key: str = "@attrs",
            children_key: str = "children") -> dict:
    """
    Convert an Element (or Document root) to a nested dict.

    Structure::

        {
            "tag": "person",
            "@attrs": {"id": "1"},
            "#text": "Alice",         # only if element has direct text
            "children": [...]         # list of child dicts
        }
    """
    if isinstance(node, Document):
        return to_dict(node.root, include_comments=include_comments,
                       text_key=text_key, attrs_key=attrs_key,
                       children_key=children_key)

    if not isinstance(node, Element):
        raise TypeError(f"Expected Element, got {type(node).__name__}")

    result: dict[str, Any] = {"tag": node.tag}
    if node.attrs:
        result[attrs_key] = dict(node.attrs)

    # Collect direct text
    direct_text = "".join(
        c.data for c in node._children if isinstance(c, Text)
    ).strip()
    if direct_text:
        result[text_key] = direct_text

    children = []
    for child in node._children:
        if isinstance(child, Element):
            children.append(
                to_dict(child, include_comments=include_comments,
                        text_key=text_key, attrs_key=attrs_key,
                        children_key=children_key)
            )
        elif include_comments and isinstance(child, Comment):
            children.append({"#comment": child.data})
        elif isinstance(child, CDataSection):
            children.append({"#cdata": child.data})

    if children:
        result[children_key] = children

    return result


def to_json(node: Node, *, indent: Optional[int] = None,
            include_comments: bool = False) -> str:
    """Convert an Element/Document to a JSON string."""
    return json.dumps(
        to_dict(node, include_comments=include_comments),
        ensure_ascii=False, indent=indent
    )


# ---------------------------------------------------------------------------
# dict / JSON → XML
# ---------------------------------------------------------------------------

def from_dict(d: dict, *,
              text_key: str = "#text",
              attrs_key: str = "@attrs",
              children_key: str = "children") -> Element:
    """
    Build an Element from a nested dict.

    Accepts either the verbose format produced by ``to_dict`` or the
    shorthand::

        {'tag': 'item', 'id': '1', 'text': 'hello'}
        # @attrs and children keys are optional
    """
    tag = d.get("tag")
    if not tag:
        raise ValueError("Dict must have a 'tag' key")

    el = Element(tag)

    # Attributes — either under @attrs or flat keys
    attrs = d.get(attrs_key, {})
    for k, v in attrs.items():
        el.set(k, str(v))

    # Flat attr shorthand: any key that isn't reserved
    reserved = {text_key, attrs_key, children_key, "tag"}
    for k, v in d.items():
        if k not in reserved and isinstance(v, (str, int, float, bool)):
            el.set(k, str(v))

    # Text
    text = d.get(text_key) or d.get("text")
    if text:
        el.text = str(text)

    # Children
    for child in d.get(children_key, []):
        if isinstance(child, dict):
            if "#comment" in child:
                from pyxml.node import Comment
                el.append_child(Comment(child["#comment"]))
            elif "#cdata" in child:
                el.append_child(CDataSection(child["#cdata"]))
            elif "tag" in child:
                el.append_child(from_dict(child, text_key=text_key,
                                          attrs_key=attrs_key,
                                          children_key=children_key))

    return el


def from_json(source: str, **kwargs) -> Element:
    """Parse a JSON string and build an Element tree."""
    return from_dict(json.loads(source), **kwargs)


# ---------------------------------------------------------------------------
# Dataclass XML mapping
# ---------------------------------------------------------------------------

_MARKER_ATTR  = "__xml_attr__"
_MARKER_CHILD = "__xml_child__"
_MARKER_TEXT  = "__xml_text__"

T = TypeVar("T")


def xml_attr(name: Optional[str] = None, default: Any = None,
             required: bool = False):
    """Mark a dataclass field as an XML attribute."""
    metadata = {"__pyxml_kind__": "attr", "xml_name": name,
                "default": default, "required": required}
    return dc_field(default=default, metadata=metadata)


def xml_child(name: Optional[str] = None, default: Any = None,
              many: bool = False, type: Optional[type] = None):
    """Mark a dataclass field as an XML child element."""
    metadata = {"__pyxml_kind__": "child", "xml_name": name,
                "default": default, "many": many, "child_type": type}
    if many:
        return dc_field(default_factory=list, metadata=metadata)
    return dc_field(default=default, metadata=metadata)


def xml_text(default: str = ""):
    """Mark a dataclass field as the element's text content."""
    metadata = {"__pyxml_kind__": "text", "default": default}
    return dc_field(default=default, metadata=metadata)


def xml_element(tag: Optional[str] = None):
    """
    Class decorator that adds ``from_xml`` and ``to_xml`` to a dataclass.

    Usage::

        @xml_element("person")
        @dataclass
        class Person:
            id:   str = xml_attr()
            name: str = xml_child()
            age:  int = xml_child(default=0)

        p = Person.from_xml(element)
        el = p.to_xml()
    """
    def decorator(cls):
        _tag = tag or cls.__name__.lower()
        cls.__xml_tag__ = _tag

        @classmethod
        def from_xml(klass, el: Element):
            if el.tag != klass.__xml_tag__:
                raise ValueError(
                    f"Expected <{klass.__xml_tag__}>, got <{el.tag}>")
            kwargs: dict[str, Any] = {}
            hints = get_type_hints(klass)
            for f in dc_fields(klass):
                kind = f.metadata.get("__pyxml_kind__")
                if kind is None:
                    continue
                xml_name = f.metadata.get("xml_name") or f.name
                ftype = hints.get(f.name, str)

                if kind == "attr":
                    val = el.attrs.get(xml_name, f.metadata.get("default"))
                    kwargs[f.name] = _coerce(val, ftype)
                elif kind == "text":
                    kwargs[f.name] = _coerce(el.text_content.strip(), ftype)
                elif kind == "child":
                    many = f.metadata.get("many", False)
                    child_type = f.metadata.get("child_type")
                    if many:
                        children = el.find_all(xml_name)
                        if child_type and hasattr(child_type, "from_xml"):
                            kwargs[f.name] = [child_type.from_xml(c) for c in children]
                        else:
                            kwargs[f.name] = [c.text_content.strip() for c in children]
                    else:
                        child_el = el.find(xml_name)
                        if child_el is None:
                            kwargs[f.name] = f.metadata.get("default")
                        elif child_type and hasattr(child_type, "from_xml"):
                            kwargs[f.name] = child_type.from_xml(child_el)
                        else:
                            val = child_el.text_content.strip()
                            kwargs[f.name] = _coerce(val, ftype)
            return klass(**kwargs)

        def to_xml(self) -> Element:
            el = Element(self.__class__.__xml_tag__)
            hints = get_type_hints(self.__class__)
            for f in dc_fields(self.__class__):
                kind = f.metadata.get("__pyxml_kind__")
                if kind is None:
                    continue
                xml_name = f.metadata.get("xml_name") or f.name
                val = getattr(self, f.name)
                if kind == "attr":
                    if val is not None:
                        el.set(xml_name, str(val))
                elif kind == "text":
                    el.text = str(val) if val is not None else ""
                elif kind == "child":
                    many = f.metadata.get("many", False)
                    if many:
                        for item in (val or []):
                            if hasattr(item, "to_xml"):
                                el.append_child(item.to_xml())
                            else:
                                child_el = Element(xml_name)
                                child_el.text = str(item)
                                el.append_child(child_el)
                    else:
                        if val is not None:
                            if hasattr(val, "to_xml"):
                                el.append_child(val.to_xml())
                            else:
                                child_el = Element(xml_name)
                                child_el.text = str(val)
                                el.append_child(child_el)
            return el

        cls.from_xml = from_xml
        cls.to_xml = to_xml
        return cls

    return decorator


def _coerce(val: Any, ftype: type) -> Any:
    if val is None:
        return None
    origin = getattr(ftype, "__origin__", None)
    if origin is not None:
        return val  # Generic types: leave as-is
    try:
        if ftype is bool:
            return str(val).lower() in ("true", "1", "yes")
        if ftype in (int, float, str):
            return ftype(val)
    except (ValueError, TypeError):
        pass
    return val
