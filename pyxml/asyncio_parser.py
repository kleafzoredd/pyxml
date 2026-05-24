"""
pyxml.asyncio_parser — Async wrappers for XML/HTML parsing and file I/O.

Usage::

    import asyncio
    import pyxml

    async def main():
        doc = await pyxml.parse_xml_async('<root/>')
        doc2 = await pyxml.parse_xml_file_async('data.xml')
        doc3 = await pyxml.parse_html_async(html_string)

        # Async iteration over SAX events
        async for event, data in pyxml.sax_events_async(xml_string):
            print(event, data)

    asyncio.run(main())
"""

from __future__ import annotations
import asyncio
from typing import AsyncIterator, Tuple, Any

from pyxml.node import Document


async def parse_xml_async(source: str | bytes) -> Document:
    """Parse XML in a thread pool (non-blocking for large inputs)."""
    loop = asyncio.get_event_loop()
    from pyxml.parsers.xml_parser import XMLParser
    return await loop.run_in_executor(None, XMLParser().parse, source)


async def parse_html_async(source: str | bytes) -> Document:
    """Parse HTML in a thread pool."""
    loop = asyncio.get_event_loop()
    from pyxml.parsers.html_parser import HTMLParser
    return await loop.run_in_executor(None, HTMLParser().parse, source)


async def parse_xml_file_async(path: str) -> Document:
    """Read and parse an XML file asynchronously."""
    try:
        import aiofiles  # type: ignore
        async with aiofiles.open(path, "rb") as f:
            data = await f.read()
        return await parse_xml_async(data)
    except ImportError:
        # Fallback: thread pool
        loop = asyncio.get_event_loop()
        from pyxml.parsers.xml_parser import XMLParser
        return await loop.run_in_executor(None, XMLParser().parse_file, path)


async def parse_html_file_async(path: str) -> Document:
    """Read and parse an HTML file asynchronously."""
    try:
        import aiofiles  # type: ignore
        async with aiofiles.open(path, "rb") as f:
            data = await f.read()
        return await parse_html_async(data)
    except ImportError:
        loop = asyncio.get_event_loop()
        from pyxml.parsers.html_parser import HTMLParser
        return await loop.run_in_executor(None, HTMLParser().parse_file, path)


# ---------------------------------------------------------------------------
# Async SAX event stream
# ---------------------------------------------------------------------------

SAXEvent = Tuple[str, Any]
# event kinds: "start", "end", "text", "comment", "cdata", "pi", "doctype"


async def sax_events_async(source: str | bytes,
                           chunk_yield: int = 100) -> AsyncIterator[SAXEvent]:
    """
    Async generator that yields SAX events from an XML source.

    Events are (kind, data) tuples:
        ("start",   (tag, attrs, ns_map))
        ("end",     tag)
        ("text",    text)
        ("comment", text)
        ("cdata",   text)
        ("pi",      (target, data))
        ("doctype", (name, public_id, system_id))

    Usage::

        async for event, data in sax_events_async(xml_source):
            if event == "start":
                tag, attrs, ns_map = data
                print("open", tag)
    """
    queue: asyncio.Queue[SAXEvent | None] = asyncio.Queue(maxsize=500)
    loop = asyncio.get_event_loop()

    from pyxml.sax import ContentHandler, SAXParser

    class _AsyncHandler(ContentHandler):
        def __init__(self, q, lp):
            self._q = q
            self._loop = lp
            self._count = 0

        def _put(self, ev):
            self._loop.call_soon_threadsafe(self._q.put_nowait, ev)
            self._count += 1

        def start_element(self, tag, attrs, ns_map):
            self._put(("start", (tag, attrs, ns_map)))

        def end_element(self, tag):
            self._put(("end", tag))

        def characters(self, data):
            self._put(("text", data))

        def comment(self, data):
            self._put(("comment", data))

        def cdata(self, data):
            self._put(("cdata", data))

        def processing_instruction(self, target, data):
            self._put(("pi", (target, data)))

        def doctype(self, name, pub, sys):
            self._put(("doctype", (name, pub, sys)))

        def end_document(self):
            self._loop.call_soon_threadsafe(self._q.put_nowait, None)

    handler = _AsyncHandler(queue, loop)

    def _run():
        SAXParser().parse(source, handler)

    loop.run_in_executor(None, _run)

    while True:
        event = await queue.get()
        if event is None:
            break
        yield event
        await asyncio.sleep(0)  # yield control periodically
