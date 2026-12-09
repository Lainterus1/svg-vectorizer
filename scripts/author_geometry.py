"""Lay out SVG geometry in document coordinates and export filled path operations."""
from functools import reduce
from pathlib import Path
import json
import math
import re
import xml.etree.ElementTree as ET

import pathops
from picosvg import svg_pathops
from picosvg.svg_transform import Affine2D
from picosvg.svg_types import SVGPath

from .author import NAME, NS, atomic_write, parse, publication_lock, serialize, validate
from .inspect_svg import SHAPES, inspect_tree, shape_from_attrs

BOUNDING_SHAPES = set(SHAPES) | {"use"}
OPS = {"union": pathops.PathOp.UNION, "subtract": pathops.PathOp.DIFFERENCE,
       "intersect": pathops.PathOp.INTERSECTION}


def closed_outline(el, objects):
    paths = []
    for child in el.iter():
        if child.tag is ET.Comment:
            continue
        row = objects[child]
        if row["in_definition"] or row["tag"] in {"g", "title", "desc"}:
            continue
        if row["tag"] not in SHAPES or row["matrix"] is None:
            raise ValueError(f"Cannot resolve operand at {row['path']}")
        shape = shape_from_attrs(row["tag"], child.attrib)
        path = svg_pathops.skia_path(shape.as_cmd_seq(), row["style"]["fill-rule"])
        for contour in path.contours:
            if list(contour.verbs)[-1] != pathops.PathVerb.CLOSE:
                raise ValueError(f"Open contour at {row['path']}; boolean operands must be closed")
        paths.append(pathops.simplify(path.transform(*row["matrix"])))
    return reduce(lambda a, b: pathops.op(a, b, pathops.PathOp.UNION), paths, pathops.Path())


def boolean(root, targets, objects, args):
    if not re.fullmatch(NAME, args.result_id):
        raise ValueError("Invalid result ID")
    if args.append and any(el.get("id") == args.result_id for el in objects):
        raise ValueError(f"Result ID already exists: {args.result_id}")
    paths = (closed_outline(el, objects) for el in targets)
    result = reduce(lambda a, b: pathops.op(a, b, OPS[args.operation]), paths)
    if args.append:
        # The contours are already in document coordinates. Express them in the
        # root's local space before adding a new child to a transformed root.
        result = result.transform(*inverse(objects[root]["matrix"]))
        output = root
    else:
        viewport = {k: v for k, v in root.attrib.items() if k in {"width", "height", "viewBox", "preserveAspectRatio"}}
        output = ET.Element(NS + "svg", viewport)
    if len(result):
        path = SVGPath.from_commands(svg_pathops.svg_commands(result))
        ET.SubElement(output, NS + "path", {"id": args.result_id, "d": path.d, "fill": "black",
                                            "fill-rule": "nonzero", "stroke": "none"})
    else:
        ET.SubElement(output, NS + "g", {"id": args.result_id})
    return output, {"id": args.result_id, "contours": len(result), "empty": not len(result)}


def inverse(matrix):
    if matrix is None or Affine2D(*matrix).is_degenerate():
        raise ValueError("Cannot map a movement through a singular parent transform")
    return Affine2D(*matrix).inverse()


def layout(targets, objects, by_path, args):
    axis = 0 if args.axis == "x" else 1
    intervals = []
    for el in targets:
        row = objects[el]
        box = row["geometry_bounds"]
        if box is None or any(objects[c]["geometry_bounds"] is None and objects[c]["tag"] in BOUNDING_SHAPES
                              for c in el.iter() if c in objects and not objects[c]["in_definition"]):
            raise ValueError(f"Cannot measure {row['path']}")
        intervals.append((el, box[axis], box[axis + 2]))
    if args.command == "align":
        def anchor(lo, hi):
            return {"start": lo, "center": (lo + hi) / 2, "end": hi}[args.anchor]
        to = args.to if args.to is not None else anchor(*intervals[0][1:])
        if not math.isfinite(to):
            raise ValueError("Alignment coordinate must be finite")
        moves = [(el, to - anchor(lo, hi)) for el, lo, hi in intervals]
    else:
        # Spatial order, with the first and last objects fixed.
        center = args.by == "centers"
        intervals.sort(key=lambda t: (t[1] + t[2]) / 2 if center else t[1])
        first, last = intervals[0], intervals[-1]
        n = len(intervals) - 1
        if center:
            start = (first[1] + first[2]) / 2
            stride = ((last[1] + last[2]) / 2 - start) / n
            moves = [(el, start + i * stride - (lo + hi) / 2)
                     for i, (el, lo, hi) in enumerate(intervals[1:-1], 1)]
        else:
            gap = (last[2] - first[1] - sum(hi - lo for _, lo, hi in intervals)) / n
            pos = first[2] + gap
            moves = []
            for el, lo, hi in intervals[1:-1]:
                moves.append((el, pos - lo))
                pos += hi - lo + gap
    moved = []
    for el, distance in moves:
        if distance == 0:
            continue
        parent = by_path[objects[el]["parent"]]
        delta = (distance, 0) if axis == 0 else (0, distance)
        x, y = inverse(parent["matrix"]).map_vector(delta)
        el.set("transform", f"translate({x} {y}) {el.get('transform','')}".strip())
        moved.append(el.get("id"))
    return {"moved": moved}


def run(args):
    original = args.source.read_bytes()
    root = parse(original.decode("utf-8-sig"))
    ids = validate(root, layers=True)
    report = inspect_tree(root)
    objects = dict(zip((el for el in root.iter() if el.tag is not ET.Comment), report["objects"], strict=True))
    by_path = {row["path"]: row for row in objects.values()}
    minimum = 3 if args.command == "distribute" else 2
    if args.command == "align" and args.to is not None:
        minimum = 1
    if len(set(args.ids)) != len(args.ids) or len(args.ids) < minimum:
        raise ValueError(f"Select at least {minimum} distinct object IDs")
    if any(key not in ids for key in args.ids):
        raise ValueError("Unknown object ID in selection")
    targets = [ids[key] for key in args.ids]
    for el in targets:
        row = objects[el]
        if (row["tag"] not in SHAPES and row["tag"] != "g") or row["in_definition"]:
            raise ValueError("Select drawn shapes or groups")
        if any(c in targets and c is not el for c in el.iter()):
            raise ValueError("Selection includes an ancestor and its descendant")
    output = args.output or args.source
    if output.suffix.lower() != ".svg":
        raise ValueError("Output must be an SVG file")
    try:
        if args.command == "boolean":
            if output.resolve() == args.source.resolve():
                raise ValueError("Use a separate output SVG to retain editable operands")
            root, details = boolean(root, targets, objects, args)
        else:
            details = layout(targets, objects, by_path, args)
    except pathops.PathOpsError as error:
        raise ValueError(f"Contour operation failed: {error}") from error
    validate(root, layers=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    with publication_lock(output.parent):
        if args.source.read_bytes() != original:
            raise ValueError("Source changed during geometry processing")
        atomic_write(output, serialize(root))
    print(json.dumps({"svg": str(output.resolve()), **details}))


def register(subs):
    for cmd, help_text in [("align", "Align geometry in document coordinates"),
                           ("distribute", "Equalize gaps or center spacing between objects"),
                           ("boolean", "Combine closed filled contours in a separate SVG")]:
        p = subs.add_parser(cmd, help=help_text)
        if cmd == "boolean":
            p.add_argument("operation", choices=OPS)
            p.add_argument("--result-id", default="result")
            p.add_argument("--append", action="store_true", help="Add the result to a copy of the editable scene")
        else:
            p.add_argument("--axis", required=True, choices=["x", "y"])
            if cmd == "align":
                p.add_argument("--anchor", choices=["start", "center", "end"], default="center")
                p.add_argument("--to", type=float, help="Coordinate (default: first object's anchor)")
            else:
                p.add_argument("--by", choices=["gaps", "centers"], default="gaps")
        p.add_argument("source", type=Path)
        p.add_argument("ids", nargs="+", metavar="ID", help="Editable object IDs; subtraction starts with the first")
        p.add_argument("-o", "--output", type=Path, required=cmd == "boolean",
                       help="Destination SVG (layout defaults to in-place)")
        p.set_defaults(run=run)
