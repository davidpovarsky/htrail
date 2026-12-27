#!/usr/bin/env python3
"""Bounded static SVG renderer: no network or arbitrary file resources, no dynamic SVG."""
from __future__ import annotations

import base64
import io
import math
import re
import resource
import socket
import sys
from pathlib import Path

MAX_INPUT = 1048576
MAX_PIXELS = 1048576
MAX_SIDE = 1024
BLEND_MODES = frozenset(
    "normal multiply screen overlay darken lighten color-dodge color-burn hard-light soft-light "
    "difference exclusion hue saturation color luminosity".split()
)

# Safe external-subset-free W3C SVG 1.0/1.1 DOCTYPE header only (no '[' internal subset).
_SAFE_DOCTYPE_RE = re.compile(
    rb"<!DOCTYPE\s+svg\s+(?:PUBLIC|SYSTEM)\s+[^>\[\]]*>",
    re.IGNORECASE,
)
_CSS_VAR_RE = re.compile(r"var\(\s*--[A-Za-z0-9_-]+\s*(?:,\s*([^()]+?))?\s*\)")


def deny_network(*args, **kwargs):
    raise ValueError("network-denied")


def _resolve_css_vars(css_text: str) -> str:
    """Resolve passive CSS custom-property references to their fallback (or #000)."""
    prev = None
    cur = css_text
    for _ in range(4):
        if cur == prev or "var(" not in cur:
            break
        prev = cur
        cur = _CSS_VAR_RE.sub(lambda m: (m.group(1).strip() if m.group(1) else "#000000"), cur)
    return cur


def main():
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CPU, (3, 4))
    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".vendor-svg"))
    from defusedxml import ElementTree
    from PIL import Image, ImageChops
    import tinycss2
    from cairosvg.surface import PNGSurface

    socket.socket = deny_network
    data = sys.stdin.buffer.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        raise ValueError("svg-input-limit")
    if b"<?xml-stylesheet" in data.lower():
        raise ValueError("external-stylesheet")

    cleaned_data = _SAFE_DOCTYPE_RE.sub(b"", data, count=1)
    root = ElementTree.fromstring(
        cleaned_data, forbid_dtd=True, forbid_entities=True, forbid_external=True
    )
    local = lambda name: name.rsplit("}", 1)[-1]
    svg_ns = "http://www.w3.org/2000/svg"
    if root.tag not in {"svg", "{" + svg_ns + "}svg"}:
        raise ValueError("not-svg")

    metadata_ns = {
        "http://creativecommons.org/ns#",
        "http://web.resource.org/cc/",
        "http://purl.org/dc/elements/1.1/",
        "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
        "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd",
        "http://www.inkscape.org/namespaces/inkscape",
        "http://www.w3.org/XML/1998/namespace",
        "http://www.w3.org/1999/xlink",
        "http://ns.adobe.com/AdobeIllustrator/10.0/",
        "http://ns.adobe.com/Graphs/1.0/",
        "http://ns.adobe.com/Extensibility/1.0/",
        "http://ns.adobe.com/SaveForWeb/1.0/",
        "http://ns.adobe.com/Flows/1.0/",
        "http://ns.adobe.com/AdobeSVGViewerExtensions/3.0/",
        "http://ns.adobe.com/Variables/1.0/",
        "http://ns.adobe.com/ImageReplacement/1.0/",
        "http://ns.adobe.com/GenericCustomNamespace/1.0/",
        "http://ns.adobe.com/XPath/1.0/",
        "http://www.bohemiancoding.com/sketch/ns",
        "http://www.figma.com/figma/ns",
    }
    supported_tags = set(
        "svg g defs title desc metadata path rect circle ellipse line polyline polygon "
        "text tspan textPath linearGradient radialGradient stop clipPath use symbol image style "
        "mask pattern filter feGaussianBlur feOffset feBlend feColorMatrix feComponentTransfer "
        "feFuncR feFuncG feFuncB feFuncA feComposite feFlood feMerge feMergeNode feMorphology "
        "feDropShadow".split()
    )
    props = set(
        "fill fill-opacity fill-rule stroke stroke-width stroke-linecap stroke-linejoin "
        "stroke-miterlimit stroke-dasharray stroke-dashoffset stroke-opacity opacity color "
        "display visibility font-family font-size font-style font-weight font-variant "
        "text-anchor letter-spacing word-spacing text-decoration dominant-baseline "
        "alignment-baseline clip-path clip-rule stop-color stop-opacity shape-rendering "
        "text-rendering image-rendering enable-background overflow vector-effect paint-order "
        "mask filter flood-color flood-opacity color-interpolation color-interpolation-filters "
        "lighting-color".split()
    )
    attrs = (
        set(
            "id class style width height x y x1 x2 y1 y2 cx cy r rx ry d points transform "
            "viewBox preserveAspectRatio href version gradientUnits gradientTransform "
            "spreadMethod offset fx fy fr clipPathUnits dx dy rotate textLength lengthAdjust "
            "space lang baseProfile pathLength role focusable tabindex xml:space xml:lang "
            "maskUnits maskContentUnits filterUnits primitiveUnits patternUnits "
            "patternContentUnits patternTransform in in2 result stdDeviation values mode "
            "operator k1 k2 k3 k4 slope intercept amplitude exponent tableValues type".split()
        )
        | props
    )
    type_allowed_tags = {
        "style",
        "feColorMatrix",
        "feFuncR",
        "feFuncG",
        "feFuncB",
        "feFuncA",
    }
    inline = {}
    normalized_compositing = False
    blocked = {
        "script",
        "foreignObject",
        "iframe",
        "object",
        "embed",
        "audio",
        "video",
        "animate",
        "animateMotion",
        "animateTransform",
        "set",
        "discard",
        "switch",
        "feImage",
    }

    def check_tokens(tokens):
        for t in tokens:
            if t.type == "error":
                raise ValueError("invalid-css")
            if t.type == "url":
                if not re.fullmatch(r"#[A-Za-z0-9_][A-Za-z0-9_.:-]*", t.value):
                    raise ValueError("external-css-resource")
            if t.type == "function":
                if t.lower_name == "url":
                    value = tinycss2.serialize(t.arguments).strip().strip("'\"")
                    if not re.fullmatch(r"#[A-Za-z0-9_][A-Za-z0-9_.:-]*", value):
                        raise ValueError("external-css-resource")
                elif t.lower_name not in {
                    "rgb",
                    "rgba",
                    "hsl",
                    "hsla",
                    "matrix",
                    "translate",
                    "scale",
                    "rotate",
                    "skewx",
                    "skewy",
                    "new",
                }:
                    raise ValueError("unsupported-css-function")
                check_tokens(t.arguments)
            if hasattr(t, "content") and t.content is not None:
                check_tokens(t.content)

    def declarations(values, outer=None):
        """`outer` is the outermost tag when these are its own style; its size and place are harmless."""
        nonlocal normalized_compositing
        resolved = _resolve_css_vars(values)
        for d in tinycss2.parse_declaration_list(resolved, skip_comments=True, skip_whitespace=True):
            if d.type != "declaration":
                raise ValueError("unsupported-css")
            if d.lower_name in {"isolation", "mix-blend-mode"}:
                # Our renderer ignores blending, so such a file is never passed on: the viewer gets
                # the drawn picture that was judged. That makes every standard mode safe.
                allowed = {"auto", "isolate"} if d.lower_name == "isolation" else BLEND_MODES
                if tinycss2.serialize(d.value).strip().lower() not in allowed:
                    raise ValueError("unsupported-compositing-mode")
                normalized_compositing = True
            elif outer is not None and d.lower_name in {"position", "width", "height"}:
                # The usual way to keep an icon collection out of sight. A real size replaces the
                # attribute, as in a browser, so the drawing that is judged has the same edges.
                size = tinycss2.serialize(d.value).strip().lower()
                if d.lower_name != "position" and size != "auto" and not re.fullmatch(r"0(px)?|[0-9.]+%", size):
                    outer.set(d.lower_name, size)
            elif d.lower_name == "mask-type":
                # Our renderer masks by opacity only, which never hides more than either type does.
                if tinycss2.serialize(d.value).strip().lower() not in {"alpha", "luminance"}:
                    raise ValueError("unsupported-css-property")
            elif d.lower_name == "background" and tinycss2.serialize(d.value).strip().lower() == "none":
                pass
            elif d.lower_name not in props:
                raise ValueError("unsupported-css-property")
            check_tokens(d.value)

    has_use = False
    symbols = []
    metadata_children_to_prune = []
    stack = [(root, None, 0)]
    nodes = uses = path_chars = 0
    while stack:
        node, parent, depth = stack.pop()
        nodes += 1
        if nodes > 4096 or depth > 64:
            raise ValueError("svg-tree-limit")
        tag = local(node.tag)
        namespace = node.tag[1:].split("}", 1)[0] if node.tag.startswith("{") else svg_ns
        if tag in blocked:
            raise ValueError("dynamic-or-unsupported-svg")
        if namespace in metadata_ns and namespace != svg_ns:
            if parent is not None:
                metadata_children_to_prune.append((parent, node))
            continue
        if namespace != svg_ns or tag not in supported_tags:
            raise ValueError("unsupported-svg-tag")
        if tag == "metadata":
            if parent is not None:
                metadata_children_to_prune.append((parent, node))
            continue
        if tag == "image" and parent is not None and not any(local(k) in {"href", "src"} for k in node.attrib):
            # Shows nothing in a browser, but our renderer would fail on the whole file.
            metadata_children_to_prune.append((parent, node))
            continue
        if tag == "use":
            has_use = True
            uses += 1
            if uses > 256:
                raise ValueError("svg-use-limit")
        elif tag == "symbol":
            symbols.append(node)
        if tag == "style":
            resolved_sheet = _resolve_css_vars(node.text or "")
            node.text = resolved_sheet
            for rule in tinycss2.parse_stylesheet(resolved_sheet, skip_comments=True, skip_whitespace=True):
                if rule.type != "qualified-rule":
                    raise ValueError("css-at-rule-denied")
                if ":" in tinycss2.serialize(rule.prelude):
                    raise ValueError("dynamic-css-selector")
                check_tokens(rule.prelude)
                declarations(tinycss2.serialize(rule.content))
        for raw, value in list(node.attrib.items()):
            attr = local(raw)
            lower = attr.lower()
            if lower.startswith("on") or lower in {
                "base",
                "systemlanguage",
                "requiredfeatures",
                "requiredextensions",
            }:
                raise ValueError("dynamic-svg-attribute")
            attr_namespace = raw[1:].split("}", 1)[0] if raw.startswith("{") else ""
            if attr_namespace in metadata_ns and attr not in {"href", "space", "lang"}:
                continue
            if lower.startswith(("data-", "aria-")):
                if "url(" in value.lower() or "<" in value:
                    raise ValueError("unsupported-svg-attribute")
                continue
            if namespace == svg_ns and attr not in attrs:
                raise ValueError("unsupported-svg-attribute")
            if attr == "type":
                if tag not in type_allowed_tags:
                    raise ValueError("unsupported-svg-attribute")
                if tag == "style" and value.strip().lower() not in {"", "text/css"}:
                    raise ValueError("unsupported-style-type")
            if attr == "d":
                path_chars += len(value)
                if len(value) > 100000 or path_chars > 400000:
                    raise ValueError("svg-path-limit")
            if attr == "style":
                resolved_style = _resolve_css_vars(value)
                node.attrib[raw] = resolved_style
                declarations(resolved_style, root if node is root else None)
                if node is root:
                    # Already handled above. Left in place, `width:0` makes our renderer draw nothing.
                    node.attrib[raw] = ";".join(
                        d.serialize() for d in tinycss2.parse_declaration_list(
                            resolved_style, skip_comments=True, skip_whitespace=True)
                        if d.lower_name not in {"position", "width", "height"})
            elif attr == "enable-background":
                if "url(" in value.lower():
                    raise ValueError("external-css-resource")
            else:
                resolved_val = _resolve_css_vars(value) if "var(" in value else value
                if resolved_val != value:
                    node.attrib[raw] = resolved_val
                check_tokens(tinycss2.parse_component_value_list(resolved_val))
            if lower in {"href", "src"}:
                if value.startswith("#"):
                    continue
                if tag != "image":
                    raise ValueError("external-resource-denied")
                match = re.fullmatch(r"data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=\s]+)", value)
                if not match:
                    raise ValueError("external-or-unsupported-image")
                blob = base64.b64decode(re.sub(r"\s", "", match.group(2)), validate=True)
                if len(blob) > 768 * 1024:
                    raise ValueError("embedded-image-byte-limit")
                with Image.open(io.BytesIO(blob)) as im:
                    if im.format not in {"PNG", "JPEG", "WEBP"} or im.width * im.height > 4194304 or max(im.size) > 4096:
                        raise ValueError("embedded-image-pixel-limit")
                    if getattr(im, "n_frames", 1) != 1:
                        raise ValueError("embedded-animation-denied")
                    im.verify()
                inline[value] = blob
        stack.extend((child, node, depth + 1) for child in node)

    for parent, child in metadata_children_to_prune:
        try:
            parent.remove(child)
        except ValueError:
            pass

    # A collection of <symbol> icons draws nothing by itself, while a page shows any of them with
    # <use href="icons.svg#id">. Lay them out side by side, so each one is really judged. They are
    # often inside <defs>, which is never drawn, so they must also move out of there.
    collection = bool(symbols) and not has_use
    if collection:
        if normalized_compositing:
            raise ValueError("unsupported-compositing-mode")
        if inline and any(local(node.tag) in {"mask", "filter"} for node in root.iter()):
            # The grid cannot replace the file, and the file could show what the grid does not.
            raise ValueError("unsupported-embedded-image")
        parents = {child: node for node in root.iter() for child in node}
        name = lambda tag: f"{{{svg_ns}}}{tag}" if root.tag.startswith("{") else tag
        rest = root.makeelement(name("svg"), {k: v for k, v in root.attrib.items() if k in {"viewBox", "width", "height"}})
        for child in list(root):
            if local(child.tag) not in {"defs", "style", "symbol"}:
                root.remove(child)
                rest.append(child)
        cells = [rest] if len(rest) else []
        for sym in symbols:
            up = parents.get(sym)
            while up is not None and local(up.tag) != "symbol":
                up = parents.get(up)
            if up is None:
                cells.append(sym)
        columns = math.ceil(math.sqrt(len(cells)))
        side = min(256, MAX_SIDE // columns)
        if side < 32:
            raise ValueError("svg-symbol-limit")
        for index, cell in enumerate(cells):
            if cell is not rest:
                (rest if cell in list(rest) else parents[cell]).remove(cell)
                if not cell.get("viewBox") and cell.get("width") and cell.get("height"):
                    cell.set("viewBox", f"0 0 {cell.get('width')} {cell.get('height')}")
            cell.tag = name("svg")
            cell.set("x", str(index % columns * side))
            cell.set("y", str(index // columns * side))
            cell.set("width", str(side))
            cell.set("height", str(side))
            root.append(cell)
        root.attrib.pop("viewBox", None)
        root.set("width", str(columns * side))
        root.set("height", str(math.ceil(len(cells) / columns) * side))

    def dimension(value, fallback):
        if value is None or "%" in value:
            return fallback
        match = re.fullmatch(
            r"\s*([+\-]?(?:\d*\.)?\d+(?:[eE][+\-]?\d+)?)\s*(px|pt|pc|mm|cm|in|em|ex|rem)?\s*",
            value,
        )
        if not match:
            raise ValueError("unsupported-svg-dimension")
        unit_scale = {
            "px": 1,
            "pt": 96 / 72,
            "pc": 16,
            "mm": 96 / 25.4,
            "cm": 96 / 2.54,
            "in": 96,
            "em": 16,
            "rem": 16,
            "ex": 8,
            None: 1,
        }[match.group(2)]
        number = float(match.group(1)) * unit_scale
        if not math.isfinite(number) or number <= 0 or number > 16384:
            raise ValueError("svg-dimension-limit")
        return number

    viewbox = root.get("viewBox")
    fallback = (300, 150)
    if viewbox:
        values = [float(v) for v in re.split(r"[\s,]+", viewbox.strip()) if v]
        if len(values) != 4 or any(not math.isfinite(v) or abs(v) > 32768 for v in values) or min(values[2:]) <= 0:
            raise ValueError("svg-viewbox-limit")
        fallback = values[2:]
    width = dimension(root.get("width"), fallback[0])
    height = dimension(root.get("height"), fallback[1])
    scale = min(1, MAX_SIDE / max(width, height), math.sqrt(MAX_PIXELS / (width * height)))
    w, h = max(1, round(width * scale)), max(1, round(height * scale))

    import xml.etree.ElementTree as StdET

    serialized_svg = StdET.tostring(root, encoding="utf-8")

    def fetch_inline_only(url, resource_type):
        if url in inline:
            return inline[url]
        raise ValueError("resource-fetch-denied")

    def draw(background):
        return PNGSurface.convert(
            bytestring=serialized_svg,
            unsafe=False,
            url_fetcher=fetch_inline_only,
            output_width=w,
            output_height=h,
            parent_width=width,
            parent_height=height,
            background_color=background,
        )

    png = draw("#ffffff")
    with Image.open(io.BytesIO(draw(None))) as im:
        *_, alpha = im.convert("RGBA").split()
        light = im.convert("RGBA").convert("L").point(lambda v: 255 * (v > 225))
    # White parts, made for a dark page, vanish on white: neither the model nor the viewer would
    # see them. This grey shows both light and dark parts.
    drawn = alpha.point(lambda v: 255 * (v > 127))
    drawn_count = drawn.histogram()[255]
    if drawn_count and drawn_count < w * h and (
            ImageChops.darker(light, drawn).histogram()[255] > 0.02 * drawn_count):
        png = draw("#505050")
    if len(png) > 4194304:
        raise ValueError("raster-byte-limit")
    with Image.open(io.BytesIO(png)) as im:
        if im.width * im.height > MAX_PIXELS:
            raise ValueError("raster-pixel-limit")
        im.verify()
    # A browser may drop a cover (black mask, filter) that our renderer draws, and so show a photo that
    # was never judged. A file holding a photo is therefore never passed on, only the drawing of it.
    if normalized_compositing or inline and not collection:
        sys.stderr.write("PURELINE_RASTERIZED_ALLOW\n")
    sys.stdout.buffer.write(png)


if __name__ == "__main__":
    try:
        main()
    except BaseException as error:
        # Never emit URLs, SVG text, resource paths, or document contents.
        sys.stderr.write(type(error).__name__ + "\n")
        raise SystemExit(2)
