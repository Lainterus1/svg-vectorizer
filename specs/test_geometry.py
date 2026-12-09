import json
import os
from pathlib import Path
import subprocess
import sysconfig
import tempfile
import unittest
import xml.etree.ElementTree as ET

from PIL import Image

CLI = Path(sysconfig.get_path("scripts")) / ("svg-author.exe" if os.name == "nt" else "svg-author")


class GeometryCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "drawing.svg"
        self.out = self.source.with_name("derived.svg")

    def scene(self, contents, attrs=""):
        self.source.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="80" '
                               f'viewBox="0 0 100 80" {attrs}>{contents}</svg>')

    def cli(self, *args, ok=True):
        run = subprocess.run([CLI, *map(str, args)], text=True, capture_output=True)
        self.assertEqual(run.returncode == 0, ok, run.stderr)
        return run.stdout if ok else run.stderr

    def bounds(self):
        rows = json.loads(self.cli("inspect", self.source))["objects"]
        return {r["id"]: r["geometry_bounds"] for r in rows}

    def test_layout_across_parents(self):
        self.scene('<rect id="a" x="5" y="5" width="10" height="10"/>'
                   '<g transform="translate(42 12) rotate(90) scale(2 1)">'
                   '<rect id="b" width="10" height="20"/></g>'
                   '<rect id="c" x="75" y="35" width="15" height="15"/>')
        self.cli("align", self.source, "a", "b", "c", "--axis", "y", "--anchor", "end")
        b = self.bounds()
        for key in ("a", "b", "c"):
            self.assertAlmostEqual(b[key][3], 15)
        self.cli("distribute", self.source, "c", "a", "b", "--axis", "x")
        b = self.bounds()
        self.assertAlmostEqual(b["a"][0], 5)
        self.assertAlmostEqual(b["c"][2], 90)
        self.assertAlmostEqual(b["b"][0] - b["a"][2], b["c"][0] - b["b"][2])
        self.cli("distribute", self.source, "a", "b", "c", "--axis", "x", "--by", "centers")
        b = self.bounds()
        centers = [(b[k][0] + b[k][2])/2 for k in "abc"]
        self.assertAlmostEqual(2 * centers[1], centers[0] + centers[2])

    def test_boolean_render_and_original(self):
        self.scene('<rect id="base" x="2" y="2" width="60" height="40"/>'
                   '<g id="tool" transform="translate(38 0) scale(-1 1)">'
                   '<circle id="eye" cx="12" cy="16" r="7"/><rect x="10" y="16" width="4" height="12"/></g>'
                   '<rect id="away" x="75" width="10" height="10"/>', 'transform="translate(3 2)"')
        original = self.source.read_bytes()
        for op, probes in [("subtract", [255,0,0]), ("union", [255,255,255]), ("intersect", [0,255,255])]:
            stats = json.loads(self.cli("boolean", op, self.source, "base", "tool", "-o", self.out))
            self.assertFalse(stats["empty"])
            self.assertEqual(len(list(ET.parse(self.out).getroot())), 1)
            png = self.out.with_suffix(".png")
            self.cli("preview", self.out, "-o", png)
            with Image.open(png) as im:
                self.assertEqual([im.getpixel(pt)[3] for pt in ((9,12),(29,18),(29,27))], probes)
        stats = json.loads(self.cli("boolean","intersect",self.source,"base","away","-o",self.out))
        self.assertTrue(stats["empty"])
        self.cli("preview",self.out,"-o",png)
        with Image.open(png) as im:
            self.assertIsNone(im.getbbox())
        self.cli("boolean", "subtract", self.source, "base", "tool", "--append", "--result-id", "cut", "-o", self.out)
        result, = json.loads(self.cli("inspect", self.out, "--select","#cut"))["objects"]
        self.assertEqual(result["geometry_bounds"], [5,4,65,44])
        self.assertIn("eye", json.loads(self.cli("ids", self.out)))
        self.assertEqual(self.source.read_bytes(), original)

    def test_rejects_open_contours_and_overlapping_selections(self):
        self.scene('<g id="g"><rect id="r" width="20" height="20"/></g><path id="p" d="M0 0L10 5L5 12"/>')
        self.out.write_text("approved")
        original = self.source.read_bytes()
        self.assertIn("Open contour", self.cli("boolean", "union", self.source, "g", "p", "-o", self.out, ok=False))
        self.cli("align", self.source, "g", "r", "--axis", "y", ok=False)
        self.cli("boolean", "union", self.source, "r", "p", "-o", self.source, ok=False)
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual(self.out.read_text(), "approved")

    def test_reflected_compound_input_keeps_its_hole(self):
        self.scene('<g transform="translate(60 0) scale(-1 1)" fill-rule="evenodd">'
                   '<path id="frame" d="M5 5h40v35h-40z M15 15h15v10h-15z"/></g>'
                   '<rect id="tab" x="55" y="15" width="10" height="10"/>')
        self.cli("boolean", "union", self.source, "frame", "tab", "-o", self.out)
        png = self.out.with_suffix(".png")
        self.cli("preview", self.out, "-o", png)
        with Image.open(png) as im:
            self.assertEqual([im.getpixel(pt)[3] for pt in [(20,20),(38,20),(60,20)]], [255,0,255])

    def test_masked_editor_layers_are_preserved_and_usable_as_operands(self):
        for mask_type in ("alpha", "luminance"):
            self.scene(f'<defs><mask id="holes" mask-type="{mask_type}"><use href="#slot"/></mask></defs>'
                       '<rect id="plate" width="60" height="40" mask="url(#holes)"/>'
                       '<g xmlns:i="http://www.inkscape.org/namespaces/inkscape" i:label="Slots" style="display:none">'
                       '<circle id="slot" cx="20" cy="20" r="5"/></g>')
            original = self.source.read_bytes()
            result = json.loads(self.cli("boolean", "subtract", self.source, "plate", "slot", "-o", self.out))
            self.assertEqual(result["contours"], 2)
            self.assertEqual(self.source.read_bytes(), original)
            self.cli("align", self.source, "slot", "--axis", "x", "--to", "25", "-o", self.out)
            self.assertEqual(ET.parse(self.out).find(".//{*}mask").get("mask-type"), mask_type)
        self.scene('<mask mask-type="red"/><rect id="a"/><circle id="b"/>')
        self.assertIn("Invalid mask-type", self.cli("boolean", "subtract", self.source, "a", "b", "-o", self.out, ok=False))
