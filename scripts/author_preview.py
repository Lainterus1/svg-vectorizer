"""Render SVG viewports and compose native-scale PNG previews."""
import base64
from copy import copy
import io
import math
import xml.etree.ElementTree as ET

from PIL import Image, ImageChops, ImageColor, ImageDraw

from .vectorize import MAX_PIXELS, node_tools


def size(raw):
    try:
        width, height = (int(n) for n in raw.lower().split("x"))
    except ValueError:
        raise ValueError(f"Expected pixel dimensions WIDTHxHEIGHT: {raw}") from None
    if min(width, height) < 1 or width * height > MAX_PIXELS:
        raise ValueError("Preview dimensions exceed the rendering budget")
    return width, height


def render(root, dims, region=None):
    viewport = copy(root)
    viewport.set("width", str(dims[0]))
    viewport.set("height", str(dims[1]))
    if region is not None:
        if not all(map(math.isfinite, region)) or min(region[2:]) <= 0:
            raise ValueError("Region needs finite x y and positive width height in SVG units")
        viewport.set("viewBox", " ".join(map(str, region)))
    elif "viewBox" not in viewport.attrib:
        viewport.set("viewBox", f"0 0 {root.get('width')} {root.get('height')}")
    result = node_tools({"svg": ET.tostring(viewport, encoding="unicode"), "preview": True})
    image = Image.open(io.BytesIO(base64.b64decode(result["png"]))).convert("RGBA")
    if image.size != dims:
        raise ValueError("Rendered size differs from requested viewport")
    return image


def png_bytes(image):
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def preview_image(root, native, sizes, backgrounds, region, sheet):
    frames = list(dict.fromkeys(sizes or [native]))
    if sheet and native not in frames:
        frames.insert(0, native)
    if not sheet and (len(frames) > 1 or len(backgrounds) > 1):
        raise ValueError("Use --sheet for multiple sizes or backgrounds")
    colors = [None if bg == "transparent" else ImageColor.getcolor(bg, "RGBA") for bg in backgrounds]
    if sheet:
        width = max(w for w, _ in frames) + 16
        width = max(width, max(len(bg) for bg in backgrounds) * 8 + 130)
        height = sum(h + 30 for _, h in frames) * len(colors)
        if width * height > MAX_PIXELS:
            raise ValueError("Contact sheet exceeds the rendering budget")
        result = Image.new("RGBA", (width, height), "#cccccc")
        draw = ImageDraw.Draw(result)
    y = 0
    for dims in frames:
        art = render(root, dims, region)
        for label, color in zip(backgrounds, colors):
            frame = art
            if color is not None:
                frame = Image.alpha_composite(Image.new("RGBA", dims, color), art)
            if not sheet:
                return frame
            draw.text((8, y + 2), f"{dims[0]} x {dims[1]} px | {label}", fill="black")
            result.paste(frame, (8, y + 20))
            y += dims[1] + 30
    return result


def difference(before, after):
    """Maximum absolute RGBA channel change, including alpha-only edits."""
    bands = ImageChops.difference(before, after).split()
    return ImageChops.lighter(ImageChops.lighter(bands[0], bands[1]), ImageChops.lighter(bands[2], bands[3]))
