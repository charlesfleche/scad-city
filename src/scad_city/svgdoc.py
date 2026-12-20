"""Read/write the scene SVG: the human-editable source of truth.

Units are meters, x = east, SVG y = -north. One Inkscape layer per scene layer, plus a
`cull` layer. Shapes carry `city:asset`, `city:id` and `city:p-<param>` attributes.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from .assets.base import Shape
from .util import short_hash

NS_CITY = "https://github.com/charlesfleche/scad-city/ns/1"
NS_INK = "http://www.inkscape.org/namespaces/inkscape"
NS_SVG = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS_SVG)
ET.register_namespace("city", NS_CITY)
ET.register_namespace("inkscape", NS_INK)

CULL_LAYER = "cull"
CULL_STYLE = "fill:#ff0000;fill-opacity:0.06;stroke:#ff0000;stroke-width:2;stroke-dasharray:8,4"


def _c(name):
    return f"{{{NS_CITY}}}{name}"


def _ink(name):
    return f"{{{NS_INK}}}{name}"


@dataclass
class SceneSvg:
    origin_lat: float
    origin_lon: float
    seed: int
    area: str
    shapes: list[Shape] = field(default_factory=list)
    cull: list[list[tuple[float, float]]] = field(default_factory=list)  # exterior rings, local m
    cull_elements: list[ET.Element] = field(default_factory=list)  # raw, to preserve on regen
    layer_order: list[str] = field(default_factory=list)


def _fmt(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def _path_d(shape: Shape) -> str:
    parts = []
    for ring in shape.rings:
        pts = " L ".join(f"{_fmt(x)},{_fmt(-y)}" for x, y in ring)
        parts.append(f"M {pts}" + (" Z" if shape.kind == "polygon" else ""))
    return " ".join(parts)


def shape_element(shape: Shape, style: str, radius: float = 2.0) -> ET.Element:
    if shape.kind == "point":
        x, y = shape.rings[0][0]
        el = ET.Element(f"{{{NS_SVG}}}circle", cx=_fmt(x), cy=_fmt(-y), r=_fmt(radius))
    else:
        el = ET.Element(f"{{{NS_SVG}}}path", d=_path_d(shape))
        if shape.kind == "polygon":
            el.set("fill-rule", "evenodd")
    el.set("id", re.sub(r"[^\w.-]", "-", f"{shape.asset}-{shape.id}"))
    el.set("style", style)
    el.set(_c("asset"), shape.asset)
    el.set(_c("id"), shape.id)
    for k, v in sorted(shape.params.items()):
        el.set(_c(f"p-{k}"), _fmt(v) if isinstance(v, float) else str(v))
    return el


def write_svg(path, doc: SceneSvg, bounds, layers: list[tuple[str, list[tuple[Shape, str, float]]]]):
    """layers = [(layer name, [(shape, css style, point radius)])]. `bounds` = (x0,y0,x1,y1) local m."""
    x0, y0, x1, y1 = bounds
    w, h = x1 - x0, y1 - y0
    root = ET.Element(f"{{{NS_SVG}}}svg", width=_fmt(w), height=_fmt(h),
                      viewBox=f"{_fmt(x0)} {_fmt(-y1)} {_fmt(w)} {_fmt(h)}")
    root.set(_c("origin-lat"), repr(doc.origin_lat))
    root.set(_c("origin-lon"), repr(doc.origin_lon))
    root.set(_c("seed"), str(doc.seed))
    root.set(_c("area"), doc.area)
    root.set(_c("units"), "meters; x=east, y=-north")

    def layer_group(name):
        g = ET.SubElement(root, f"{{{NS_SVG}}}g", id=f"layer-{name}")
        g.set(_ink("groupmode"), "layer")
        g.set(_ink("label"), name)
        return g

    for name, items in layers:
        g = layer_group(name)
        for shape, style, radius in items:
            g.append(shape_element(shape, style, radius))
    cull = layer_group(CULL_LAYER)
    for el in doc.cull_elements:
        cull.append(el)
    ET.indent(root, space=" ")
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def cull_element(ring, ident="cull-1") -> ET.Element:
    """A closed path for a cull polygon (ring in local meters)."""
    s = Shape("polygon", [list(ring)], {}, ident, "cull")
    el = ET.Element(f"{{{NS_SVG}}}path", d=_path_d(s), id=ident, style=CULL_STYLE)
    return el


# ---- reading ---------------------------------------------------------------------------

_TOKEN = re.compile(r"[MmLlHhVvZzCcSsQqTtAa]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def parse_path(d: str) -> list[tuple[list[tuple[float, float]], bool]]:
    """Parse an SVG path (M L H V Z, absolute or relative) into [(points, closed)] in SVG coords."""
    toks = _TOKEN.findall(d)
    subs, cur, closed = [], [], False
    i, cmd, x, y, sx, sy = 0, None, 0.0, 0.0, 0.0, 0.0

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    while i < len(toks):
        if re.match(r"[A-Za-z]", toks[i]):
            cmd = toks[i]
            i += 1
            if cmd in "Zz":
                if cur:
                    subs.append((cur, True))
                cur, x, y = [], sx, sy
                continue
        elif cmd is None:
            raise ValueError("bad path")
        if cmd in "Mm":
            if cur:
                subs.append((cur, False))
            nx, ny = num(), num()
            x, y = (x + nx, y + ny) if cmd == "m" else (nx, ny)
            sx, sy = x, y
            cur = [(x, y)]
            cmd = "l" if cmd == "m" else "L"
        elif cmd in "Ll":
            nx, ny = num(), num()
            x, y = (x + nx, y + ny) if cmd == "l" else (nx, ny)
            cur = cur or [(sx, sy)]
            cur.append((x, y))
        elif cmd in "Hh":
            v = num()
            x = x + v if cmd == "h" else v
            cur = cur or [(sx, sy)]
            cur.append((x, y))
        elif cmd in "Vv":
            v = num()
            y = y + v if cmd == "v" else v
            cur = cur or [(sx, sy)]
            cur.append((x, y))
        else:
            raise ValueError(f"unsupported path command {cmd!r} (use straight segments only)")
    if cur:
        subs.append((cur, False))
    return subs


def _element_rings(el: ET.Element):
    """(kind, rings in local meters) for a path/rect/circle/polygon element, or None."""
    tag = el.tag.split("}")[-1]
    flip = lambda pts: [(x, -y) for x, y in pts]
    if tag == "circle":
        return "point", [[(float(el.get("cx")), -float(el.get("cy")))]]
    if tag == "rect":
        x, y, w, h = (float(el.get(k, 0)) for k in ("x", "y", "width", "height"))
        return "polygon", [flip([(x, y), (x + w, y), (x + w, y + h), (x, y + h)])]
    if tag in ("polygon", "polyline"):
        nums = [float(v) for v in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", el.get("points", ""))]
        pts = flip(list(zip(nums[0::2], nums[1::2])))
        return ("polygon" if tag == "polygon" else "polyline"), [pts]
    if tag == "path":
        subs = parse_path(el.get("d", ""))
        if not subs:
            return None
        closed = subs[0][1]
        rings = [flip(p[:-1] if len(p) > 3 and p[0] == p[-1] else p) for p, _ in subs]
        return ("polygon" if closed else "polyline"), rings
    return None


def read_svg(path) -> SceneSvg:
    root = ET.parse(path).getroot()
    doc = SceneSvg(
        origin_lat=float(root.get(_c("origin-lat"))), origin_lon=float(root.get(_c("origin-lon"))),
        seed=int(root.get(_c("seed"), 0)), area=root.get(_c("area"), "area"))
    for g in root.iter(f"{{{NS_SVG}}}g"):
        label = g.get(_ink("label"), "")
        if g.get(_ink("groupmode")) != "layer":
            continue
        doc.layer_order.append(label)
        if label == CULL_LAYER:
            for el in list(g):
                got = _element_rings(el)
                if got and got[0] == "polygon":
                    doc.cull.append(got[1][0])
                    doc.cull_elements.append(el)
            continue
        for el in g.iter():
            asset = el.get(_c("asset"))
            if not asset:
                continue
            got = _element_rings(el)
            if not got:
                continue
            kind, rings = got
            params = {k[len(NS_CITY) + 4:]: v for k, v in el.attrib.items()
                      if k.startswith(f"{{{NS_CITY}}}p-")}
            ident = el.get(_c("id")) or "hand/" + short_hash(repr(rings))
            doc.shapes.append(Shape(kind, rings, params, ident, asset))
    return doc
