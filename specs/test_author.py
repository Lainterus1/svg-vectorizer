"""Public CLI checks for original editable artwork."""
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import sysconfig
import tempfile
import unittest
import xml.etree.ElementTree as ET

from PIL import Image
from scripts.vectorize import node_tools

CLI = Path(sysconfig.get_path("scripts")) / ("svg-author.exe" if os.name == "nt" else "svg-author")


class Authoring(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.svg = self.dir / "art.svg"

    def cli(self, *args, data=None, ok=True):
        run = subprocess.run([CLI, *map(str, args)], input=data, capture_output=True, text=True, cwd=self.dir)
        self.assertEqual(run.returncode == 0, ok, run.stderr)
        return run

    def create(self, fragment, *options, ok=True):
        return self.cli("create", "-", "--size", "80", "40", "-o", self.svg, *options, data=fragment, ok=ok)

    def test_geometry(self):
        self.create('<g transform="translate(10 0)"><g id="pair" transform="scale(-1 1)">'
                    '<circle cx="-30" cy="10" r="2"/></g></g>',
                    "--repeat", "pair", "2", "--turn", "90", "--pivot", "20", "10")
        root = ET.parse(self.svg)
        ids = [el.get("id") for el in root.iter() if el.get("id")]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("pair-copy-1", ids)
        image = node_tools({"svg": self.svg.read_text(), "preview": True})
        with Image.open(io.BytesIO(base64.b64decode(image["png"]))) as png:
            self.assertEqual([png.getpixel(pt)[3] for pt in [(40, 10), (30, 20), (30, 10)]], [255, 255, 0])
        previous = self.svg.read_bytes()
        self.create('<path d="M 2"/>', ok=False)
        self.assertEqual(self.svg.read_bytes(), previous)

    def test_preview(self):
        self.create('<rect x="20" y="10" width="20" height="10" fill="#127aec"/>')
        png = self.dir / "preview.png"
        self.cli("preview", self.svg, "--size", "40x20", "-o", png)
        with Image.open(png) as im:
            self.assertEqual(im.size, (40,20))
            self.assertEqual(im.getpixel((11,6)), (18,122,236,255))
            self.assertEqual(im.getpixel((2,2))[3], 0)
        self.cli("preview", self.svg, "--size", "80x40", "--region", "10", "5", "40", "20",
                 "--background", "white", "-o", png)
        with Image.open(png) as im:
            self.assertEqual(im.getpixel((21,11)), (18,122,236,255))
            self.assertEqual(im.getpixel((0,0)), (255,255,255,255))
        self.cli("preview", self.svg, "--sheet", "--size", "20x10", "-o", png)
        with Image.open(png) as im:
            self.assertEqual(im.height, 110)
        before = png.read_bytes()
        self.cli("preview", self.svg, "--region", "0","0","-1","1", "-o", png, ok=False)
        self.assertEqual(before, png.read_bytes())

    def test_local_batch_edit(self):
        self.create('<defs><linearGradient id="ink"><stop stop-color="blue"/></linearGradient></defs>'
                    '<g transform="scale(2)"><circle id="disc" cx="10" cy="8" r="3" fill="url(#ink)"/></g>'
                    '<rect id="fixed" x="60" width="10" height="10" fill="red"/>')
        source = self.svg.read_bytes()
        self.assertEqual(json.loads(self.cli("ids", self.svg).stdout)["disc"], "circle")
        changes = [{"id": "disc", "move": [4,0]}, {"id":"disc", "set":{"fill":"green"}}]
        result = json.loads(self.cli("edit", self.svg, "-", data=json.dumps(changes)).stdout)
        self.assertEqual(result["changed"], ["disc"])
        folder = Path(result["review"])
        for filename, x in [("before.png",20), ("after.png",28)]:
            with Image.open(folder / filename) as im:
                self.assertEqual(im.getpixel((x,16))[3], 255)
                self.assertEqual(im.getpixel((65,4)), (255,0,0,255))
        with Image.open(folder / "difference.png") as im:
            self.assertEqual(im.getbbox(), (14,10,34,22))
        for key in ("ink", "fixed"):
            self.assertEqual(ET.tostring(ET.fromstring(source).find(f".//*[@id='{key}']")),
                             ET.tostring(ET.parse(self.svg).find(f".//*[@id='{key}']")))
        before = self.svg.read_bytes()
        self.cli("edit", self.svg, "-", data=json.dumps(changes + [{"id":"absent","move":[1,1]}]), ok=False)
        self.assertEqual(self.svg.read_bytes(), before)
        self.assertEqual(len(list(self.dir.glob("art-review-*"))), 1)
        self.cli("edit", self.svg, "-", data='[{"id":"disc","move":[0,1]}]')

    def test_ambiguous_edit_preserves_existing_files(self):
        self.svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="40">'
                            '<circle id="same" r="2"/><rect id="same" width="2" height="2"/></svg>')
        previous = self.svg.read_bytes()
        dest = self.dir / "approved.svg"
        dest.write_text("previous version")
        result = self.cli("edit", self.svg, "-", "-o", dest, data='[{"id":"same","move":[1,0]}]', ok=False)
        self.assertIn("duplicate ID", result.stderr)
        self.assertEqual(dest.read_text(), "previous version")
        self.assertEqual(self.svg.read_bytes(), previous)

    def test_static_css_preview(self):
        self.svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="30" height="10">'
                            '<style>g {color:#00ff00} .pin {fill:currentColor} '
                            '.pin:nth-child(2) {fill:#00f !important}</style><g>'
                            '<circle class="pin" cx="5" cy="5" r="4"/>'
                            '<circle class="pin" style="fill:red" cx="15" cy="5" r="4"/></g></svg>')
        original = self.svg.read_bytes()
        output = self.dir / "test.png"
        self.cli("preview", self.svg, "-o", output)
        self.assertEqual(self.svg.read_bytes(), original)
        with Image.open(output) as image:
            self.assertEqual(image.getpixel((5,5)), (0,255,0,255))
            self.assertEqual(image.getpixel((15,5)), (0,0,255,255))
