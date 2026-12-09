"""Validate a self-contained static SVG and publish a visually checked web copy."""
from collections import Counter, defaultdict
from copy import deepcopy
import json
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import tinycss2

from .author import (ATTRS, LAYER_ATTRS, NAME, NS, XLINK, atomic_write, numbers, parse,
                     publication_lock, validate_element)
from .author_preview import size
from .inspect_style import inline_for_preview
from .inspect_svg import SHAPES, URL, inspect_tree
from .vectorize import MAX_PIXELS, VectorizeError, node_tools

ARIA_REFS = {"aria-labelledby", "aria-describedby"}
PAINT = {"linearGradient", "radialGradient"}
TARGETS = {"clip-path": {"clipPath"}, "mask": {"mask"}, "fill": PAINT, "stroke": PAINT}
ALLOWED = ATTRS | LAYER_ATTRS | ARIA_REFS | {"role", "aria-label", "aria-hidden", "color-interpolation"}


def viewport(root):
    box = numbers(root.attrib["viewBox"]) if "viewBox" in root.attrib else None
    if box is not None and (len(box) != 4 or min(box[2:]) <= 0):
        raise ValueError("Expected four viewBox coordinates with positive width and height")
    native = []
    for i, key in enumerate(("width", "height")):
        raw = root.get(key)
        if raw is None or raw == "100%":
            if box is None:
                raise ValueError(f"Missing an intrinsic {key} or viewBox")
            value = box[i + 2]
        else:
            value, = numbers(raw.removesuffix("px"))
        if value <= 0:
            raise ValueError(f"Invalid canvas {key}: {value}")
        native.append(math.ceil(value))
    if math.prod(native) > MAX_PIXELS:
        raise ValueError("Canvas exceeds the rendering budget")
    return native, box or [0, 0, *native]


def objects(el, path):
    yield path, el
    if el.tag == NS + "metadata":
        return
    counts = Counter()
    for child in el:
        if child.tag is ET.Comment:
            continue
        name = child.tag.removeprefix(NS)
        counts[name] += 1
        yield from objects(child, f"{path}/{name}[{counts[name]}]")


def check_document(raw, root=None):
    issues = []

    def issue(code, path, message, severity="error"):
        issues.append(dict(code=code, path=path, message=message, severity=severity))

    native = None
    try:
        if root is None:
            root = parse(raw)
        if root.tag != NS + "svg":
            raise ValueError("Expected an SVG root")
        native, box = viewport(root)
        if re.search(r"<\?xml-stylesheet\b", raw, re.I):
            raise ValueError("External stylesheets are outside the static export subset")
    except (ValueError, ET.ParseError) as exc:
        issue("document", "/", str(exc))
        return dict(valid=False, native_size=native, diagnostics=issues)

    # Keep source paths even after flattening styles in the analysis copy.
    rows = list(objects(deepcopy(root), "/svg[1]"))
    paths = {el: path for path, el in rows}
    ids, refs = {}, []
    edges = defaultdict(list)
    for path, el in rows:
        key = el.get("id")
        if key is not None:
            if not re.fullmatch(NAME, key):
                issue("invalid-id", path, f"Invalid ID {key!r}")
            elif key in ids:
                issue("duplicate-id", path, f"Duplicate #{key}, first at {paths[ids[key]]}")
            else:
                ids[key] = el
        for attr in ARIA_REFS:
            refs.extend((el, attr, key) for key in el.get(attr, "").split())
        if el.tag == NS + "style":
            css = tinycss2.parse_stylesheet(el.text or "", skip_comments=True, skip_whitespace=True)
            rules = " ".join(tinycss2.serialize(rule.content) for rule in css if rule.type == "qualified-rule")
            for ref in URL.findall(rules):
                if ref.startswith("#"):
                    refs.append((el, "stylesheet", ref[1:]))
                else:
                    issue("external-reference", path, f"External stylesheet resource {ref!r}")
        edges[el].extend(child for child in el if child in paths)

    analysis = rows[0][1]
    try:
        inline_for_preview(analysis)
    except ValueError as exc:
        issue("unsupported-css", "/svg[1]", str(exc))
    for path, el in rows:
        if el.tag in {NS + "style", NS + "metadata"}:
            continue
        for attr, value in list(el.attrib.items()):
            if attr in {"href", XLINK} and value.startswith("#"):
                refs.append((el, attr, value[1:]))
            for ref in URL.findall(value):
                if ref.startswith("#"):
                    refs.append((el, attr, ref[1:]))
            # Use the common SVG attribute validator on canonical local URLs and pixel lengths.
            match = URL.fullmatch(value)
            if match:
                el.set(attr, f"url({match[1]})")
            if attr in {"width", "height"}:
                el.set(attr, value.removesuffix("px"))
        try:
            validate_element(el, ALLOWED, layers=True)
        except (ValueError, VectorizeError) as exc:
            issue("invalid-element", path, str(exc))

    for el, attr, key in refs:
        target = ids.get(key)
        if target is None:
            issue("missing-reference", paths[el], f"{attr} refers to missing #{key}")
            continue
        allowed_targets = TARGETS.get(attr)
        if attr in {"href", XLINK}:
            allowed_targets = (set(SHAPES) | {"svg", "g", "use"}) if el.tag == NS + "use" else PAINT
        if allowed_targets is not None and target.tag.removeprefix(NS) not in allowed_targets:
            issue("wrong-target", paths[el], f"{attr} cannot reference {paths[target]} (#{key})")
        if attr not in ARIA_REFS and attr != "stylesheet":
            edges[el].append(target)

    active, done = set(), set()

    def visit(el):
        if el in active:
            issue("reference-cycle", paths[el], "Cyclic rendering reference")
        elif el not in done:
            active.add(el)
            for target in edges[el]:
                visit(target)
            active.remove(el)
            done.add(el)

    visit(analysis)
    if not issues:
        x, y, width, height = box
        for row in inspect_tree(root)["objects"]:
            if row["in_definition"] or not row["displayed"]:
                continue
            if row["tag"] == "use" or any(w.startswith("Bounds unavailable:") for w in row["warnings"]):
                issue("unmeasured-bounds", row["path"], "Inspect this object's viewport coverage visually", "warning")
            bounds = row["paint_bounds"]
            if row["tag"] in SHAPES and bounds and (
                bounds[0] < x or bounds[1] < y or bounds[2] > x + width or bounds[3] > y + height
            ):
                issue("possible-clipping", row["path"], f"Paint bounds {bounds} cross the viewBox", "warning")
    return dict(valid=all(d["severity"] != "error" for d in issues), native_size=native, diagnostics=issues)


def run(args):
    original = args.source.read_bytes()
    raw = original.decode("utf-8-sig")
    report = check_document(raw)
    if not report["valid"] or args.command == "validate":
        print(json.dumps(report, ensure_ascii=False))
        if not report["valid"]:
            raise ValueError("Document validation failed (see diagnostics)")
        return
    output = args.output
    if output.suffix.lower() != ".svg" or output.resolve() == args.source.resolve() or (
        output.exists() and args.source.samefile(output)
    ):
        raise ValueError("Export needs a separate .svg destination")
    sizes = list(dict.fromkeys([tuple(report["native_size"]), *(size(v) for v in args.sizes)]))
    candidate = node_tools({"action": "author-export", "optimize": True, "svg": raw, "sizes": sizes})
    data = candidate["svg"].encode("utf-8")
    result = check_document(candidate["svg"])
    if not result["valid"]:
        print(json.dumps(result, ensure_ascii=False))
        raise ValueError("Optimized SVG did not pass validation")
    output.parent.mkdir(parents=True, exist_ok=True)
    with publication_lock(output.parent):
        if args.source.read_bytes() != original:
            raise ValueError("Source changed during export")
        atomic_write(output, data)
    print(json.dumps({**report, "output": str(output.resolve()), "source_bytes": len(original),
                      "output_bytes": len(data), "comparisons": candidate["comparisons"]}, ensure_ascii=False))


def register(subs):
    for name, help_text in (("validate", "Check a static SVG and report errors and possible clipping"),
                            ("export", "Write an optimized web SVG after checking its rendered appearance")):
        p = subs.add_parser(name, help=help_text)
        p.add_argument("source", type=Path)
        if name == "export":
            p.add_argument("-o", "--output", type=Path, required=True)
            p.add_argument("--size", dest="sizes", action="append", default=[], metavar="WIDTHxHEIGHT",
                           help="Additional delivery viewport in pixels (repeatable)")
        p.set_defaults(run=run)
