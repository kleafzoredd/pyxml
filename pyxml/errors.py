"""
pyxml.errors — Unified error and diagnostic types.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class Severity(Enum):
    ERROR   = "error"
    WARNING = "warning"
    INFO    = "info"


@dataclass
class ParseDiagnostic:
    severity: Severity
    message: str
    line: int = 0
    col: int = 0
    source: Optional[str] = None   # filename / "<string>"

    def __str__(self) -> str:
        loc = f"{self.source or '<string>'}:{self.line}:{self.col}" if self.line else (self.source or "<string>")
        return f"[{self.severity.value.upper()}] {loc}: {self.message}"


class PyXMLError(Exception):
    """Base for all pyxml exceptions."""
    def __init__(self, message: str, line: int = 0, col: int = 0,
                 source: Optional[str] = None) -> None:
        super().__init__(message)
        self.line    = line
        self.col     = col
        self.source  = source
        self.message = message

    def __str__(self) -> str:
        loc = ""
        if self.source:
            loc += self.source
        if self.line:
            loc += f":{self.line}:{self.col}"
        return f"{loc}: {self.message}" if loc else self.message


class XMLParseError(PyXMLError):
    """Raised on fatal XML parse error."""


class HTMLParseError(PyXMLError):
    """Raised on fatal HTML parse error (rare; parser is lenient)."""


class XPathError(PyXMLError):
    """Raised on XPath compile or evaluation error."""


class ValidationError(PyXMLError):
    """Raised when schema validation fails fatally."""


class SerializationError(PyXMLError):
    """Raised on serialization problems."""


@dataclass
class ParseResult:
    """
    Container returned by lenient parsers that accumulate warnings.
    """
    document: object                           # pyxml.Document
    diagnostics: list[ParseDiagnostic] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(d.severity == Severity.ERROR for d in self.diagnostics)

    @property
    def errors(self) -> list[ParseDiagnostic]:
        return [d for d in self.diagnostics if d.severity == Severity.ERROR]

    @property
    def warnings(self) -> list[ParseDiagnostic]:
        return [d for d in self.diagnostics if d.severity == Severity.WARNING]

    def __repr__(self) -> str:
        return (f"ParseResult(ok={self.ok}, "
                f"errors={len(self.errors)}, warnings={len(self.warnings)})")
