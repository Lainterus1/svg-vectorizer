"""Construct and revise editable SVG artwork in the plugin's local environment."""
import argparse
from contextlib import contextmanager
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import xml.etree.ElementTree as ET

from . import author_preview as images
from .vectorize import MAX_PIXELS, SVG, VectorizeError, node_tools, validate_path

NS = "{" + SVG + "}"
TAGS = {NS + tag for tag in (
    "svg g defs title desc path rect circle ellipse line polygon polyline linearGradient radialGradient stop clipPath mask"
).split()}
ATTRS = set("""id viewBox preserveAspectRatio width height x y x1 y1 x2 y2 cx cy r rx ry fx fy
    points d fill stroke color stroke-width stroke-linecap stroke-linejoin stroke-dasharray
    stroke-dashoffset stroke-miterlimit fill-rule clip-rule opacity fill-opacity stroke-opacity
    transform gradientUnits gradientTransform spreadMethod offset stop-color stop-opacity
    clip-path clipPathUnits mask maskUnits maskContentUnits""".split())
NAME = r"[A-Za-z_][\w.:-]*"
NUMBER = r"[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?"
DIMENSIONS = set("width height x y x1 y1 x2 y2 cx cy r rx ry fx fy stroke-width".split())


def numbers(raw):
    parts = re.split(r"[\s,]+", raw.strip())
    if not all(re.fullmatch(NUMBER, part) and math.isfinite(float(part)) for part in parts):
        raise ValueError(f"Expected finite SVG coordinates: {raw}")
    return [float(part) for part in parts]


def canvas(root):
    raw = [root.get(key, "") for key in ("width", "height")]
    try:
        size = tuple(int(x) for x in raw)
    except ValueError:
        raise ValueError("Canvas width and height must be integer pixels") from None
    if min(size) < 1 or math.prod(size) > MAX_PIXELS:
        raise ValueError("Canvas must fit within the 16-megapixel rendering budget")
    return size


def parse(raw):
    if re.search(r"<!DOCTYPE|<!ENTITY", raw, re.I):
        raise ValueError("Unsupported XML declaration")
    return ET.fromstring(raw, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))


XLINK = "{http://www.w3.org/1999/xlink}href"
EDITOR_ATTRS = {"{http://www.inkscape.org/namespaces/inkscape}" + key for key in ("label", "groupmode")}
LAYER_ATTRS = {"display", "visibility", "mask-type", "href", XLINK} | EDITOR_ATTRS


def validate_element(el, allowed_attrs, *, layers=False):
    refs = set()
    if el.tag not in TAGS and not (layers and el.tag == NS + "use"):
        raise ValueError(f"Unsupported SVG element: {el.tag}")
    for key, value in el.attrib.items():
        if layers and key == "style":
            from .inspect_style import declarations
            warnings = []
            props = declarations(value, warnings)
            accepted = {"display": {"none", "inline"}, "mask-type": {"alpha", "luminance"}}
            if not warnings and props and all(v in accepted.get(k, ()) for k, v, _ in props):
                continue
        if key not in allowed_attrs:
            raise ValueError(f"Unsupported SVG attribute: {key}")
        if key in {"fill-rule", "clip-rule"} and value not in {"nonzero", "evenodd", "inherit"}:
            raise ValueError(f"Invalid {key}: {value}")
        if key == "mask-type" and value not in {"alpha", "luminance"}:
            raise ValueError(f"Invalid mask-type: {value}")
        if key in {"href", XLINK}:
            if not re.fullmatch(rf"#({NAME})", value):
                raise ValueError("Expected a local SVG fragment reference")
            refs.add(value[1:])
        if "url(" in value.lower():
            match = re.fullmatch(rf"url\(#({NAME})\)", value)
            if not match:
                raise ValueError("Only local paint, clip and mask references are supported")
            refs.add(match[1])
        if key in DIMENSIONS:
            magnitude = numbers(value.removesuffix("%"))
            nonnegative = key in {"width", "height", "r", "rx", "ry", "stroke-width"}
            if len(magnitude) != 1 or (nonnegative and magnitude[0] < 0):
                raise ValueError(f"Invalid {key}: {value}")
        if key == "viewBox":
            box = numbers(value)
            if len(box) != 4 or min(box[2:]) <= 0:
                raise ValueError("Invalid viewBox")
        if key == "points":
            coords = numbers(value)
            if len(coords) % 2:
                raise ValueError("Expected x,y pairs")
        if key in {"transform", "gradientTransform"}:
            check_transform(value)
    if el.tag == NS + "path":
        validate_path(el.get("d", ""))
    return refs


def validate(root, *, extra_attrs=(), layers=False):
    if root.tag != NS + "svg":
        raise ValueError("Expected an SVG document")
    canvas(root)
    ids, refs = {}, set()
    allowed_attrs = ATTRS.union(extra_attrs)
    if layers:
        allowed_attrs.update(LAYER_ATTRS)
    for el in root.iter():
        if el.tag is ET.Comment:
            continue
        refs.update(validate_element(el, allowed_attrs, layers=layers))
        key = el.get("id")
        if key is not None:
            if not re.fullmatch(NAME, key) or key in ids:
                raise ValueError(f"Invalid or duplicate ID: {key}")
            ids[key] = el
    if refs - ids.keys():
        raise ValueError(f"Missing SVG reference: {sorted(refs - ids.keys())}")
    return ids


def check_transform(value):
    counts = {"matrix": (6,), "translate": (1, 2), "rotate": (1, 3), "scale": (1, 2),
              "skewX": (1,), "skewY": (1,)}
    remaining = value.strip()
    while remaining:
        match = re.match(r"([A-Za-z]+)\(([^()]*)\)", remaining)
        if not match or len(numbers(match[2])) not in counts.get(match[1], ()):
            raise ValueError(f"Invalid transform: {value}")
        remaining = remaining[match.end():].lstrip(" ,\t\r\n")


def serialize(root):
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(data)
        if path.is_file():
            temp.chmod(stat.S_IMODE(path.stat().st_mode) & 0o777)
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def add_ids(root):
    used = set(validate(root))
    for i, el in enumerate(root.iter(), 1):
        if el is root or el.get("id") or el.tag in {ET.Comment, NS + "title", NS + "desc"}:
            continue
        name = f"{el.tag[len(NS):]}-{i}"
        while name in used:
            name += "_"
        el.set("id", name)
        used.add(name)


def repeat(root, target, count, step, turn, pivot):
    ids = validate(root)
    if target not in ids or ids[target] is root or not 1 <= count <= 1000:
        raise ValueError("Repeat needs an existing child ID and a count between 1 and 1000")
    source = ids[target]
    parent = next(el for el in root.iter() if source in list(el))
    index = list(parent).index(source)
    dx, dy = step
    for i in range(1, count):
        copy = deepcopy(source)
        mapping = {el.get("id"): f"{el.get('id')}-copy-{i}" for el in copy.iter() if el.get("id")}
        for el in copy.iter():
            if el.get("id"):
                el.set("id", mapping[el.get("id")])
            for key, val in el.attrib.items():
                if val.startswith("url(#") and val[5:-1] in mapping:
                    el.set(key, f"url(#{mapping[val[5:-1]]})")
        tx = f"translate({i * dx} {i * dy}) rotate({i * turn} {pivot[0]} {pivot[1]})"
        copy.set("transform", (tx + " " + copy.get("transform", "")).strip())
        parent.insert(index + i, copy)


def create(args):
    width, height = args.size
    if args.output.suffix.lower() != ".svg":
        raise ValueError("Drawing needs an .svg destination")
    if args.fragment != "-" and Path(args.fragment).resolve() == args.output.resolve():
        raise ValueError("Keep the input fragment and output document in separate files")
    raw = sys.stdin.read() if args.fragment == "-" else Path(args.fragment).read_text(encoding="utf-8")
    root = parse(f'<svg xmlns="{SVG}" width="{width}" height="{height}" viewBox="0 0 {width} {height}">{raw}</svg>')
    add_ids(root)
    if args.repeat:
        target, count = args.repeat
        repeat(root, target, int(count), args.step, args.turn, args.pivot)
    validate(root)
    data = serialize(root)
    node_tools({"svg": data.decode(), "optimize": False})
    atomic_write(args.output, data)


def read_svg(path):
    root = parse(path.read_text(encoding="utf-8"))
    validate(root)
    return root


def preview(args):
    if args.output.suffix.lower() != ".png" or args.output.resolve() == args.source.resolve():
        raise ValueError("Preview needs a separate .png destination")
    from .inspect_style import inline_for_preview
    from .author_delivery import check_document, viewport
    raw = args.source.read_text(encoding="utf-8-sig")
    root = parse(raw)
    report = check_document(raw, root)
    if not report["valid"]:
        raise ValueError("; ".join(f"{d['path']} {d['message']}" for d in report["diagnostics"]
                                   if d["severity"] == "error"))
    inline_for_preview(root)
    if "viewBox" not in root.attrib:
        root.set("viewBox", " ".join(map(str, viewport(root)[1])))
    sizes = [images.size(raw) for raw in args.sizes or []]
    image = images.preview_image(root, tuple(report["native_size"]), sizes, args.background or ["transparent"],
                                 args.region, args.sheet)
    atomic_write(args.output, images.png_bytes(image))


def inspect_file(args):
    from .inspect_svg import run
    run(args)


def list_ids(args):
    root = read_svg(args.source)
    print(json.dumps({el.get("id"): el.tag[len(NS):] for el in root.iter() if el.get("id")}))


def apply_edits(root, changes):
    ids = validate(root)
    if not isinstance(changes, list) or not changes:
        raise ValueError("Expected a nonempty JSON array of changes")
    changed = []
    for change in changes:
        if not isinstance(change, dict) or set(change) - {"id", "set", "move"}:
            raise ValueError("Each change accepts id, set and move")
        target = change.get("id")
        if not isinstance(target, str) or target not in ids:
            raise ValueError(f"Unknown object ID: {target}")
        element = ids[target]
        values = change.get("set", {})
        if not isinstance(values, dict) or not (values or "move" in change):
            raise ValueError("Provide SVG attributes in set or a move vector")
        for key, value in values.items():
            if key not in ATTRS or key == "id" or (element is root and key in {"width", "height", "viewBox"}):
                raise ValueError(f"Unsupported edit attribute: {key}")
            if value is None:
                element.attrib.pop(key, None)
            elif type(value) in (float, int, str):
                element.set(key, str(value))
            else:
                raise ValueError(f"Invalid value for {key}")
        if "move" in change:
            move = change["move"]
            if (not isinstance(move, list) or len(move) != 2 or
                    not all(type(n) in (int, float) and math.isfinite(n) for n in move)):
                raise ValueError("move must be [dx, dy] in parent coordinates")
            element.set("transform", f"translate({move[0]} {move[1]}) {element.get('transform', '')}".strip())
        if target not in changed:
            changed.append(target)
    validate(root)
    return changed


def edit(args):
    original = args.source.read_bytes()
    root = parse(original.decode("utf-8"))
    validate(root)
    dims = canvas(root)
    before = images.render(root, dims)
    raw = sys.stdin.read() if args.changes == "-" else Path(args.changes).read_text(encoding="utf-8")
    changed = apply_edits(root, json.loads(raw))
    after = images.render(root, dims)
    data = serialize(root)
    output = args.output or args.source
    if output.suffix.lower() != ".svg":
        raise ValueError("Edited document needs an .svg destination")
    output.parent.mkdir(parents=True, exist_ok=True)
    # Keep each review beside the new drawing; repeated edits retain separate reviews.
    with tempfile.TemporaryDirectory(dir=output.parent) as work:
        stage = Path(work) / "review"
        stage.mkdir()
        before.save(stage / "before.png")
        after.save(stage / "after.png")
        delta = images.difference(before, after)
        delta.save(stage / "difference.png")
        # Serialize publication by local editors. Detect a concurrent in-place
        # change made while the renders were being prepared.
        with publication_lock(output.parent):
            if args.source.read_bytes() != original:
                raise ValueError("The source changed during editing; retry with the current drawing")
            report = Path(tempfile.mkdtemp(dir=output.parent, prefix=output.stem + "-review-"))
            try:
                for image in stage.iterdir():
                    image.rename(report / image.name)
                atomic_write(output, data)
            except BaseException:
                shutil.rmtree(report)
                raise
    print(json.dumps({"changed": changed, "svg": str(output.resolve()), "review": str(report.resolve()),
                      "changed_pixels_box": delta.getbbox()}))


@contextmanager
def publication_lock(directory):
    if os.name != "posix":
        yield
        return
    import fcntl
    fd = os.open(directory, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="svg-author", description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    p = subs.add_parser("create", help="Build editable SVG from SVG child elements")
    p.add_argument("fragment", help="UTF-8 SVG child elements, or - for stdin")
    p.add_argument("--size", required=True, type=int, nargs=2, metavar=("WIDTH", "HEIGHT"))
    p.add_argument("-o", "--output", required=True, type=Path)
    p.add_argument("--repeat", nargs=2, metavar=("ID", "COUNT"), help="Include COUNT copies total")
    p.add_argument("--step", nargs=2, type=float, default=(0, 0), metavar=("DX", "DY"), help="Parent-space step per copy")
    p.add_argument("--turn", type=float, default=0, help="Degrees per copy")
    p.add_argument("--pivot", nargs=2, type=float, default=(0, 0), metavar=("X", "Y"), help="Rotation center in parent units")
    p.set_defaults(run=create)
    p = subs.add_parser("preview", help="Render a saved SVG to PNG")
    p.add_argument("source", type=Path)
    p.add_argument("-o", "--output", type=Path, required=True)
    p.add_argument("--size", dest="sizes", action="append", metavar="WIDTHxHEIGHT", help="Target viewport in pixels")
    p.add_argument("--background", action="append", help="CSS color or transparent")
    p.add_argument("--region", nargs=4, type=float, metavar=("X", "Y", "WIDTH", "HEIGHT"), help="Crop in document units")
    p.add_argument("--sheet", action="store_true", help="Label each size/background and include native dimensions")
    p.set_defaults(run=preview)
    p = subs.add_parser("ids", help="List selectable object IDs and element types")
    p.add_argument("source", type=Path)
    p.set_defaults(run=list_ids)
    p = subs.add_parser("edit", help="Apply a JSON edit batch by ID and render before/after/difference")
    p.add_argument("source", type=Path)
    p.add_argument("changes", help='JSON array of {id, set: {attribute: value}, move: [dx,dy]}, or - for stdin')
    p.add_argument("-o", "--output", type=Path, help="Destination SVG (default: replace source atomically)")
    p.set_defaults(run=edit)
    p = subs.add_parser("inspect", help="Inspect an existing SVG without modifying it")
    p.add_argument("source", type=Path)
    p.add_argument("--select", metavar="PATH_OR_#ID", help="Select one object by structural path or #id")
    p.add_argument("--at", nargs=2, type=float, metavar=("X", "Y"), help="Report paint contours at a document point, front first")
    p.set_defaults(run=inspect_file)
    from . import author_delivery, author_geometry
    author_delivery.register(subs)
    author_geometry.register(subs)
    args = parser.parse_args(argv)
    try:
        args.run(args)
    except (OSError, OverflowError, ValueError, ET.ParseError, VectorizeError) as error:
        parser.exit(1, f"svg-author: {error}\n")
