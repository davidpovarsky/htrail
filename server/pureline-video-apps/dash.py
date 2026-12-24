"""Which header file belongs to which segment, from a DASH manifest."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from urllib.parse import urljoin

FIELD = re.compile(r"\$(RepresentationID|Number|Time|Bandwidth|SubNumber)?(?:%0?\d*[dxXo])?\$")


def fill(template, values):
    return FIELD.sub(lambda m: values.get(m[1], m[0]) if m[1] else "$", template)


def pattern(address):
    """A segment address with number or time left open, as an expression for whole addresses."""
    out, at = "", 0
    for m in FIELD.finditer(address):
        out += re.escape(address[at:m.start()]) + r"\w+"
        at = m.end()
    return re.compile(out + re.escape(address[at:]))


def headers(address, data):
    """[(expression for segment addresses, header address)]"""
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        return []
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return []
    out = []

    def walk(node, base, start, media, listed, values):
        name = node.tag.rsplit("}", 1)[-1]
        if name == "Representation":
            values = {"RepresentationID": node.get("id", ""), "Bandwidth": node.get("bandwidth", "")}
        children = {}
        for child in node:
            children.setdefault(child.tag.rsplit("}", 1)[-1], []).append(child)
        if "BaseURL" in children:
            base = urljoin(base, (children["BaseURL"][0].text or "").strip())
        for part in children.get("SegmentTemplate", []):
            start, media = part.get("initialization", start), part.get("media", media)
        for part in children.get("SegmentList", []):
            for inner in part:
                kind = inner.tag.rsplit("}", 1)[-1]
                if kind == "Initialization":
                    start = inner.get("sourceURL", start)
                elif kind == "SegmentURL" and inner.get("media"):
                    listed = [*listed, inner.get("media")]
        if name == "Representation" and start:
            header = urljoin(base, fill(start, values))
            for one in ([media] if media else []) + listed:
                out.append((pattern(urljoin(base, fill(one, values))), header))
            return
        for kind in ("Period", "AdaptationSet", "Representation"):
            for child in children.get(kind, []):
                walk(child, base, start, media, listed, values)
    walk(root, address, None, None, [], {})
    return out[:2000]
