"""Static read-only inspection in root viewBox coordinates."""
from collections import Counter
import json
import math
import re

import cssselect2
import pathops
from picosvg import svg_pathops, svg_types
from picosvg.geometric_types import Rect
from picosvg.svg_transform import Affine2D
from tinycss2.color4 import parse_color

from .author import NS, check_transform, parse
from .inspect_style import DEFAULTS, GEOMETRY, computed, stylesheet

SHAPES = {
    "rect": (svg_types.SVGRect, "x y width height rx ry"),
    "circle": (svg_types.SVGCircle, "cx cy r"), "ellipse": (svg_types.SVGEllipse, "cx cy rx ry"),
    "line": (svg_types.SVGLine, "x1 y1 x2 y2"), "path": (svg_types.SVGPath, "d"),
    "polyline": (svg_types.SVGPolyline, "points"), "polygon": (svg_types.SVGPolygon, "points"),
}
DEFINITIONS = set("defs symbol clipPath mask linearGradient radialGradient pattern marker filter".split())
NONPAINTING = DEFINITIONS | set("stop style title desc metadata".split())
CONTAINERS = {"svg", "g", "a"}
URL = re.compile(r"""url\(\s*['"]?([^)'"]+?)['"]?\s*\)""", re.I)


def number(value):
    result = float(value.removesuffix("px"))
    if not math.isfinite(result):
        raise ValueError(f"Unsupported length {value}")
    return result


def opacity(value):
    return max(0, min(1, number(value.rstrip("%")) / (100 if value.endswith("%") else 1)))


def union_boxes(boxes):
    boxes = [b for b in boxes if b is not None]
    if boxes:
        return [min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes)]


def paints(style, kind):
    value = style[kind]
    if value.lower() == "currentcolor":
        value = style["color"]
    if value.lower() == "none" or opacity(style[kind + "-opacity"]) == 0:
        return False
    # Paint servers are candidates throughout the shape. Their local alpha
    # requires rendering the gradient/pattern at the query point.
    color = parse_color(value)
    return color is None or getattr(color, "alpha", 1) != 0


def document_matrix(tag, attrs, style, parent_matrix, nested):
    if parent_matrix is None:
        return None
    local = style["transform"]
    if style["transform-origin"] not in {"0 0", "0px 0px"}:
        raise ValueError("CSS transform origin not modelled")
    if local != "none":
        check_transform(local)
        parent_matrix = parent_matrix @ Affine2D.fromstring(local)
    if nested and tag == "svg":
        x, y = (number(attrs.get(key, "0")) for key in ("x", "y"))
        if "viewBox" not in attrs:
            return parent_matrix.translate(x, y)
        if "width" not in attrs or "height" not in attrs:
            raise ValueError("Nested viewport requires resolved width and height")
        box = [number(v) for v in re.split(r"[\s,]+", attrs["viewBox"].strip())]
        if len(box) != 4 or min(box[2:]) <= 0:
            raise ValueError("Invalid nested viewBox")
        viewport = Rect(x, y, number(attrs["width"]), number(attrs["height"]))
        return parent_matrix @ Affine2D.rect_to_rect(Rect(*box), viewport, attrs.get("preserveAspectRatio", "xMidYMid meet"))
    return parent_matrix


def shape_from_attrs(tag, attrs):
    cls, fields = SHAPES[tag]
    values = {}
    for name in fields.split():
        if name in attrs:
            values[name] = attrs[name] if name in {"d", "points"} else number(attrs[name])
    return cls(**values)


def measure(tag, attrs, style, matrix, visible, point):
    shape = shape_from_attrs(tag, attrs)
    contour = svg_pathops.skia_path(shape.as_cmd_seq(), style["fill-rule"])
    geometry = contour.transform(*matrix)
    if not len(geometry):
        return None, None, False
    outlines = []
    if visible:
        if paints(style, "fill"):
            outlines.append(pathops.simplify(geometry))
        if paints(style, "stroke") and number(style["stroke-width"]) > 0:
            shape.stroke_width = number(style["stroke-width"])
            shape.stroke_linecap = style["stroke-linecap"]
            shape.stroke_linejoin = style["stroke-linejoin"]
            shape.stroke_miterlimit = number(style["stroke-miterlimit"])
            shape.stroke_dasharray = style["stroke-dasharray"]
            shape.stroke_dashoffset = number(style["stroke-dashoffset"])
            stroke = svg_pathops.skia_path(shape.stroke_commands(0.01), "nonzero")
            outlines.append(stroke.transform(*matrix))
    painted = union_boxes(p.bounds for p in outlines if len(p))
    hit = point is not None and any(p.contains(tuple(point)) for p in outlines)
    return list(geometry.bounds), painted, hit


def inspect_document(raw, select=None, point=None):
    return inspect_tree(parse(raw), select, point, external_css="<?xml-stylesheet" in raw)


def inspect_tree(root, select=None, point=None, external_css=False):
    if root.tag != NS + "svg":
        raise ValueError("Expected an SVG root")
    if point and not all(map(math.isfinite, point)):
        raise ValueError("Point coordinates must be finite")
    warnings = []
    if external_css:
        warnings.append("External CSS omitted")
    matcher = stylesheet(root, warnings)
    ids = Counter(el.get("id") for el in root.iter() if el.get("id"))
    warnings.extend(f"Duplicate ID: #{key}" for key, count in ids.items() if count > 1)
    rows, hits = [], []

    def visit(wrapper, path, parent, matrix, displayed, alpha, definition, effects):
        el = wrapper.etree_element
        tag = el.tag.removeprefix(NS)
        notes = []
        style, origins = computed(wrapper, parent["style"] if parent else {}, matcher, notes)
        references = set(URL.findall(" ".join([*el.attrib.values(), *style.values()])))
        href = el.get("href") or el.get("{http://www.w3.org/1999/xlink}href")
        if href:
            references.add(href)
        for ref in references:
            if ref.startswith("#") and ref[1:] not in ids:
                warnings.append(f"{path}: missing local reference {ref}")
            elif not ref.startswith("#"):
                notes.append(f"External resource not loaded: {ref}")
        try:
            geometry_attrs = {**el.attrib, **{k: style[k] for k in GEOMETRY if k in style}}
            matrix = document_matrix(tag, geometry_attrs, style, matrix, parent is not None)
        except (ValueError, ArithmeticError) as error:
            notes.append(str(error))
            matrix = None
        definition = definition or tag in NONPAINTING
        displayed = displayed and style["display"] != "none"
        try:
            alpha *= opacity(style["opacity"])
        except ValueError:
            notes.append("Unresolved opacity")
        effects = list(effects)
        for key in ("clip-path","mask","filter","vector-effect","marker-start","marker-mid","marker-end","mix-blend-mode"):
            if style[key] != DEFAULTS[key] and key not in effects:
                effects.append(key)
        if tag == "svg" and parent:
            effects.append("viewport clipping")
        if effects:
            notes.append("Unmodelled paint effects: " + ", ".join(effects))
        if any("var(" in value for value in style.values()):
            notes.append("CSS variable values unresolved")
        if any(URL.search(style[k]) for k in ("fill", "stroke")):
            notes.append("Paint-server coverage may vary inside the contour")
        geometry = painted = order = None
        hit = False
        if tag in SHAPES:
            order = len(rows) if not definition and displayed else None
            if matrix is not None:
                try:
                    visible = order is not None and alpha > 0 and style["visibility"] == "visible"
                    geometry, painted, hit = measure(tag, geometry_attrs, style, matrix, visible, point)
                except (ValueError, ArithmeticError, IndexError, AssertionError, pathops.PathOpsError) as error:
                    notes.append(f"Bounds unavailable: {error}")
        elif tag not in CONTAINERS | NONPAINTING:
            notes.append(f"Bounds and point coverage unavailable for {tag}")
        row = dict(path=path, parent=parent["path"] if parent else None, tag=tag, id=el.get("id"),
                   paint_order=order, transform=style["transform"], matrix=list(matrix) if matrix else None,
                   style=style, declared_by=origins, displayed=displayed, in_definition=definition, cumulative_opacity=alpha,
                   references=sorted(references), geometry_bounds=geometry, paint_bounds=painted, warnings=notes)
        rows.append(row)
        if hit:
            hits.append(row)
        children = []
        counts = Counter()
        for child in wrapper.iter_children():
            name = child.etree_element.tag.removeprefix(NS)
            counts[name] += 1
            children.append(visit(child, f"{path}/{name}[{counts[name]}]", row, matrix, displayed, alpha, definition, effects))
        if tag in CONTAINERS:
            if any(c["warnings"] and c["tag"] not in NONPAINTING for c in children):
                notes.append("Group bounds aggregate the modelled child contours; see child warnings")
            for key in ("geometry_bounds", "paint_bounds"):
                row[key] = union_boxes(c[key] for c in children if c["tag"] not in NONPAINTING)
        return row

    visit(cssselect2.ElementWrapper.from_xml_root(root), "/svg[1]", None, Affine2D.identity(), True, 1, False, [])
    result = {"coordinate_space": "root SVG user units; bounds [xmin, ymin, xmax, ymax] before compositing",
              "viewBox": root.get("viewBox"), "warnings": list(dict.fromkeys(warnings))}
    if point is not None:
        result["unmeasured"] = [r["path"] for r in rows if r["warnings"] and r["geometry_bounds"] is None]
        result["hits"] = [{key: row[key] for key in ("path", "id", "tag", "paint_order", "warnings")} for row in reversed(hits)]
    if select:
        rows = [row for row in rows if (row["id"] == select[1:] if select.startswith("#") else row["path"] == select)]
        if len(rows) != 1:
            raise ValueError(f"Expected one match for {select!r}, found {len(rows)}")
    elif point is not None:
        def nearby(row):
            for key in ("geometry_bounds", "paint_bounds"):
                b = row[key]
                if b and b[0] <= point[0] <= b[2] and b[1] <= point[1] <= b[3]:
                    return True
            return False
        rows = [row for row in rows if nearby(row)]
    result["objects"] = rows
    return result


def run(args):
    raw = args.source.read_text(encoding="utf-8-sig")
    print(json.dumps(inspect_document(raw, args.select, args.at), ensure_ascii=False, allow_nan=False))
