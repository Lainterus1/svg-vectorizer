"""User-visible behavior of the installed vectorize command."""

import base64
import io
import os
from pathlib import Path
import subprocess
import sysconfig
import tempfile
import unittest
import xml.etree.ElementTree as ET

from PIL import Image, ImageChops
from scripts.vectorize import node_tools


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
CLI = Path(sysconfig.get_path("scripts")) / ("vectorize.exe" if os.name == "nt" else "vectorize")
SVG = "{http://www.w3.org/2000/svg}"


class VectorizeCLI(unittest.TestCase):
    def test_svg_01_transparent_logo(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "brand mark.svg"
            result = subprocess.run(
                [CLI, EXAMPLES / "smoke-input.png", "-o", output, "--preset", "logo"],
                cwd=directory, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            svg = output.read_text(encoding="utf-8")

        root = ET.fromstring(svg)
        self.assertIsNotNone(root.find(f".//{SVG}path"), "Expected vector paths")
        self.assertIsNone(root.find(f".//{SVG}image"), "Unexpected embedded raster")
        preview = node_tools({"svg": svg, "optimize": False, "preview": True})
        with Image.open(io.BytesIO(base64.b64decode(preview["png"]))) as rendered:
            self.assertEqual(rendered.size, (192, 128))
            alpha = rendered.convert("RGBA").getchannel("A")
            self.assertEqual(alpha.getpixel((0, 0)), 0, "Background must be transparent")
            self.assertEqual(alpha.getpixel((64, 64)), 0, "Logo hole must be transparent")
            self.assertEqual(alpha.getpixel((32, 64)), 255, "Logo body must be opaque")
            self.assertAlmostEqual(alpha.getpixel((145, 64)), 128, delta=2, msg="Marker must retain half opacity")

    def test_svg_02_rejected_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "approved artwork.svg"
            original = (EXAMPLES / "smoke-output.svg").read_bytes()
            output.write_bytes(original)
            damaged = Path(directory) / "new artwork.png"
            damaged.write_bytes(b"damaged PNG")

            result = subprocess.run(
                [CLI, damaged, "-o", output], cwd=directory, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("Не удалось прочитать изображение", result.stderr)
            self.assertEqual(output.read_bytes(), original, "Approved artwork changed after a failed conversion")

    def convert_image(self, image, *options):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.png"
            output = Path(directory) / "result.svg"
            image.save(source)
            result = subprocess.run([CLI, source, "-o", output, *options], cwd=directory,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            return output.read_text(encoding="utf-8")

    def render(self, svg):
        preview = node_tools({"svg": svg, "optimize": False, "preview": True})
        with Image.open(io.BytesIO(base64.b64decode(preview["png"]))) as image:
            return image.convert("RGBA")

    def test_svg_03_gradual_opacity(self):
        image = Image.new("RGBA", (256, 64), (31, 140, 233, 255))
        image.putalpha(Image.frombytes("L", image.size, bytes(range(256)) * 64))
        for options in [(), ("--no-optimize",)]:
            with self.subTest(options=options):
                rendered = self.render(self.convert_image(image, "--preset", "icon", *options))
                errors = [abs(rendered.getpixel((x, 32))[3] - x) for x in range(256)]
                self.assertLessEqual(max(errors), 2, "Opacity ramp flattened during conversion")

    def test_svg_04_dark_logo_keeps_its_two_tones(self):
        logo = Image.new("RGB", (64, 64), (46, 46, 46))
        logo.paste((70, 70, 70), (32, 0, 64, 64))
        expected_colors = [(46, 46, 46), (70, 70, 70)]
        for options, expected in [((), expected_colors), (("--preset", "line-art"), [(0, 0, 0), (255, 255, 255)])]:
            with self.subTest(options=options):
                result = self.render(self.convert_image(logo, *options)).convert("RGB")
                self.assertEqual([result.getpixel((x, 32)) for x in (16, 48)], expected)

    def test_svg_05_logo_filter_respects_image_size(self):
        red, blue = (240, 0, 0), (0, 60, 190)
        small = Image.new("RGB", (8, 8), red)
        small.paste(blue, (4, 0, 8, 8))
        large = Image.new("RGB", (128, 128), red)
        large.paste(blue, (62, 62, 65, 65))
        for options in [(), ("--filter-speckle", "0")]:
            with self.subTest(options=options):
                icon = self.render(self.convert_image(small, "--preset", "logo", *options)).convert("RGB")
                self.assertEqual([icon.getpixel((x, 4)) for x in (2, 6)], [red, blue])
                logo = self.render(self.convert_image(large, "--preset", "logo", *options)).convert("RGB")
                self.assertEqual(logo.getpixel((63, 63)), blue if options else logo.getpixel((12, 12)))

    def test_svg_06_inline_icons_keep_their_own_holes(self):
        icons = []
        for left in (40, 180):
            image = Image.new("RGBA", (256, 64), (31, 140, 233, 255))
            image.paste((0, 0, 0, 0), (left, 8, left + 26, 56))
            svg = self.convert_image(image, "--preset", "icon")
            self.assertEqual(svg, self.convert_image(image, "--preset", "icon"))
            icons.append(svg)
        for first, second in [icons, icons[::-1]]:
            combined = self.render(f'<svg xmlns="http://www.w3.org/2000/svg" width="512" height="64">'
                                   f'{first}<g transform="translate(256 0)">{second}</g></svg>')
            for offset, icon in [(0, first), (256, second)]:
                standalone = self.render(icon)
                region = combined.crop((offset, 0, offset + 256, 64))
                self.assertEqual(ImageChops.difference(region, standalone).getextrema(), ((0, 0),) * 4)

    @unittest.skipUnless(os.name == "posix", "POSIX permission bits")
    def test_svg_07_replacement_keeps_read_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "drawing.svg"
            args = [CLI, EXAMPLES / "smoke-input.png", "-o", target, "--preset", "logo"]
            subprocess.run(args, check=True, capture_output=True)
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            for mode in (0o644, 0o600):
                with self.subTest(mode=mode):
                    target.chmod(mode)
                    subprocess.run(args, check=True, capture_output=True)
                    self.assertEqual(target.stat().st_mode & 0o777, mode)
                    previous = target.read_bytes()
                    failed = subprocess.run([CLI, Path(directory) / "missing.png", "-o", target], capture_output=True)
                    self.assertEqual(failed.returncode, 1)
                    self.assertEqual(target.read_bytes(), previous)
                    self.assertEqual(target.stat().st_mode & 0o777, mode)
