"""Resolve SVG presentation attributes, static author CSS and inline declarations."""
import cssselect2
import tinycss2

INHERITED = {
    "color": "black", "fill": "black", "stroke": "none", "fill-rule": "nonzero",
    "fill-opacity": "1", "stroke-opacity": "1", "stroke-width": "1", "stroke-linecap": "butt",
    "stroke-linejoin": "miter", "stroke-miterlimit": "4", "stroke-dasharray": "none",
    "stroke-dashoffset": "0", "visibility": "visible",
    "marker-start": "none", "marker-mid": "none", "marker-end": "none",
}
DEFAULTS = {**INHERITED, "display": "inline", "opacity": "1", "transform": "none",
            "clip-path": "none", "mask": "none", "filter": "none", "vector-effect": "none",
            "transform-origin": "0 0", "mix-blend-mode": "normal", "mask-type": "luminance", "stop-color": "black", "stop-opacity": "1"}
GEOMETRY = set("x y width height cx cy r rx ry x1 y1 x2 y2 d".split())


def declarations(source, warnings):
    result = []
    for decl in tinycss2.parse_declaration_list(source, skip_whitespace=True, skip_comments=True):
        if decl.type != "declaration":
            warnings.append("Unprocessed CSS declaration")
            continue
        name = decl.lower_name
        if name in DEFAULTS or name in GEOMETRY:
            result.append((name, tinycss2.serialize(decl.value).strip(), decl.important))
        elif not name.startswith("--"):
            warnings.append(f"Unmodelled CSS property: {name}")
    return result


def stylesheet(root, warnings):
    matcher = cssselect2.Matcher()
    for el in root.iter("{http://www.w3.org/2000/svg}style"):
        if el.get("media", "all") != "all":
            warnings.append("Conditional stylesheet omitted")
            continue
        for rule in tinycss2.parse_stylesheet(el.text or "", skip_whitespace=True, skip_comments=True):
            if rule.type != "qualified-rule":
                warnings.append("Conditional, external or malformed CSS rule omitted")
                continue
            source = tinycss2.serialize(rule.prelude).strip()
            try:
                selectors = cssselect2.compile_selector_list(rule.prelude)
            except cssselect2.SelectorError:
                warnings.append(f"Unsupported CSS selector: {source}")
                continue
            values = declarations(rule.content, warnings)
            for selector in selectors:
                if selector.pseudo_element or selector.never_matches:
                    warnings.append(f"Inactive CSS selector: {source}")
                else:
                    matcher.add_selector(selector, (source, values))
    return matcher


def computed(wrapper, parent, matcher, warnings):
    # Matcher yields ascending specificity and source order. Apply !important last.
    attrs = wrapper.etree_element.attrib
    cascade = [(key, val, False, "attribute") for key, val in attrs.items() if key in DEFAULTS]
    for _, _, _, (selector, values) in matcher.match(wrapper):
        cascade.extend((*value, selector) for value in values)
    if "style" in attrs:
        cascade.extend((*value, "inline style") for value in declarations(attrs["style"], warnings))
    style = {key: parent.get(key, default) if key in INHERITED else default for key, default in DEFAULTS.items()}
    origins = {}
    for key, value, _, origin in sorted(cascade, key=lambda item: item[2]):
        if value == "inherit" or (value == "unset" and key in INHERITED):
            value = parent.get(key, DEFAULTS.get(key, "initial"))
        elif value in {"initial", "unset"}:
            value = DEFAULTS.get(key, "initial")
        style[key] = value
        origins[key] = origin
    return style, origins


def inline_for_preview(root):
    """Resolve static author CSS on the original tree before stripping selectors."""
    warnings = []
    matcher = stylesheet(root, warnings)
    states = {}
    edits = []
    for wrapper in cssselect2.ElementWrapper.from_xml_root(root).iter_subtree():
        el = wrapper.etree_element
        style, sources = computed(wrapper, states.get(wrapper.parent, {}), matcher, warnings)
        states[wrapper] = style
        edits.append((el, {key: style[key] for key in sources}))
    if warnings:
        raise ValueError("Unsupported preview CSS: " + "; ".join(dict.fromkeys(warnings)))
    for el, attrs in edits:
        for key, value in attrs.items():
            if "var(" in value:
                raise ValueError("Unresolved CSS variable in preview: " + value)
            el.set(key, value)
        el.attrib.pop("style", None)
        el.attrib.pop("class", None)
        for child in list(el):
            if child.tag == "{http://www.w3.org/2000/svg}style":
                el.remove(child)
