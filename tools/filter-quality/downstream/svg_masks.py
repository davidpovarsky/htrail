"""Qualify static opaque-white vector masks for CairoSVG's alpha renderer.

CairoSVG applies masks as alpha, while ordinary SVG masks use luminance.
These modes are equivalent for opaque white paint over transparency only.
Reject the remainder rather than silently reinterpret colors or CSS.
All accepted masks require rasterized presentation of the inspected pixels.
"""
from __future__ import annotations

import math
import re

_ID = re.compile(r"[A-Za-z_][A-Za-z0-9_.:-]*\Z")
_REF = re.compile(r"url\(\s*#([A-Za-z_][A-Za-z0-9_.:-]*)\s*\)\Z")
_NUMBER = re.compile(r"[+\-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+\-]?\d+)?\Z")
_WHITE = {"white", "#fff", "#ffffff", "rgb(255,255,255)"}
_PRIMITIVES = {"path", "rect", "circle", "ellipse", "polygon"}
_GEOMETRY = {
    "path": {"d"},
    "rect": {"x", "y", "width", "height", "rx", "ry"},
    "circle": {"cx", "cy", "r"},
    "ellipse": {"cx", "cy", "rx", "ry"},
    "polygon": {"points"},
}
_COMMON = {"fill", "stroke", "opacity", "fill-opacity", "fill-rule", "transform"}
_MASK_ATTRS = {
    "id", "x", "y", "width", "height", "maskUnits", "maskContentUnits",
    "mask-type", "style",
}


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _number(value, *, positive=False):
    if not isinstance(value, str) or not _NUMBER.fullmatch(value.strip()):
        raise ValueError("unsupported-mask-dimension")
    number = float(value)
    if not math.isfinite(number) or abs(number) > 16384 or (positive and number <= 0):
        raise ValueError("mask-dimension-limit")
    return number


def _opaque(value):
    return _number(value) == 1.0


def validate_white_vector_masks(root):
    """Return whether the tree uses a qualified mask, after normal SVG bounds.

    No input mutation, fetch, rendering, model call or content-specific exception
    occurs here. Resource, tree, path and process limits remain in svg_worker.
    """
    nodes = list(root.iter())
    masks = [node for node in nodes if _local(node.tag) == "mask"]
    references = [node.get("mask") for node in nodes if "mask" in node.attrib]
    if not masks and not references:
        return False
    if not masks or len(masks) > 16:
        raise ValueError("mask-count-limit")
    # A global selector can change a nominally white fill or inherited stroke.
    if any(_local(node.tag) == "style" for node in nodes):
        raise ValueError("mask-stylesheet-unsupported")

    by_id = {}
    for node in nodes:
        identifier = node.get("id")
        if identifier is not None:
            if identifier in by_id:
                raise ValueError("mask-duplicate-id")
            by_id[identifier] = node
    parents = {child: node for node in nodes for child in node}
    mask_ids = set()
    for mask in masks:
        if mask.tag not in {"mask", "{http://www.w3.org/2000/svg}mask"}:
            raise ValueError("unsupported-mask-namespace")
        identifier = mask.get("id")
        if not identifier or not _ID.fullmatch(identifier):
            raise ValueError("invalid-mask-id")
        mask_ids.add(identifier)
        if set(mask.attrib) - _MASK_ATTRS:
            raise ValueError("unsupported-mask-attribute")
        if mask.get("maskUnits") != "userSpaceOnUse":
            raise ValueError("unsupported-mask-units")
        if mask.get("maskContentUnits", "userSpaceOnUse") != "userSpaceOnUse":
            raise ValueError("unsupported-mask-content-units")
        for name in ("x", "y"):
            _number(mask.get(name, "0"))
        for name in ("width", "height"):
            _number(mask.get(name), positive=True)
        if mask.get("mask-type", "luminance").strip() not in {"luminance", "alpha"}:
            raise ValueError("unsupported-mask-type")
        style = mask.get("style", "").strip()
        if style and not re.fullmatch(r"mask-type\s*:\s*(?:luminance|alpha)\s*;?", style):
            raise ValueError("unsupported-mask-style")

        # Every painted primitive overrides inherited fill with opaque white.
        # Inherited strokes, CSS, opacity and presentation hooks are forbidden.
        ancestor = parents.get(mask)
        while ancestor is not None:
            if ancestor.get("class") or ancestor.get("style"):
                raise ValueError("mask-inherited-style")
            if ancestor.get("stroke", "none").strip().lower() != "none":
                raise ValueError("mask-inherited-stroke")
            for name in ("opacity", "fill-opacity"):
                if not _opaque(ancestor.get(name, "1")):
                    raise ValueError("mask-inherited-opacity")
            ancestor = parents.get(ancestor)
        if not len(mask):
            raise ValueError("empty-mask")
        for child in mask:
            tag = _local(child.tag)
            if child.tag not in {tag, "{http://www.w3.org/2000/svg}" + tag}:
                raise ValueError("unsupported-mask-child-namespace")
            if tag not in _PRIMITIVES or len(child):
                raise ValueError("unsupported-mask-child")
            if set(child.attrib) - (_GEOMETRY[tag] | _COMMON):
                raise ValueError("unsupported-mask-paint-attribute")
            fill = re.sub(r"\s+", "", child.get("fill", "").lower())
            if fill not in _WHITE:
                raise ValueError("mask-paint-not-white")
            if child.get("stroke", "none").strip().lower() != "none":
                raise ValueError("mask-stroke-unsupported")
            for name in ("opacity", "fill-opacity"):
                if not _opaque(child.get(name, "1")):
                    raise ValueError("mask-opacity-unsupported")
            if child.get("fill-rule", "nonzero") not in {"nonzero", "evenodd"}:
                raise ValueError("unsupported-mask-fill-rule")

    for value in references:
        if value.strip() == "none":
            continue
        match = _REF.fullmatch(value.strip())
        if not match or match.group(1) not in mask_ids:
            raise ValueError("unsupported-mask-reference")
    return True
