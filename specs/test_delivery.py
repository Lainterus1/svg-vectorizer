"""Public CLI checks for local SVG references and visually checked delivery."""
import json
import os
from pathlib import Path
import subprocess
import sysconfig
import tempfile
import unittest
from xml.etree import ElementTree as ET

from PIL import Image, ImageChops

CLI = Path(sysconfig.get_path("scripts")) / ("svg-author.exe" if os.name == "nt" else "svg-author")


class DeliveryCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "drawing.svg"
        self.out = self.source.with_name("web.svg")

    def scene(self, contents, attrs='width="80" height="40" viewBox="0 0 80 40"'):
        self.source.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" {attrs}>{contents}</svg>')
        return self.source.read_bytes()

    def cli(self, command, *options, ok=True):
        result = subprocess.run([CLI, command, self.source, *options], capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def test_references_and_paths(self):
        self.scene('<defs><clipPath id="a"/><linearGradient id="b"/></defs>'
                   '<rect id="a" fill="url(#gone)" clip-path="url(#b)" aria-labelledby="missing"/>'
                   '<path d="M3"/><g id="loop"><use href="#loop"/></g>')
        report = json.loads(self.cli("validate", ok=False).stdout)
        errors = {(d["code"], d["path"]) for d in report["diagnostics"]}
        self.assertIn(("duplicate-id", "/svg[1]/rect[1]"), errors)
        self.assertIn(("wrong-target", "/svg[1]/rect[1]"), errors)
        missing = [d["message"] for d in report["diagnostics"]
                   if d["code"] == "missing-reference" and d["path"] == "/svg[1]/rect[1]"]
        self.assertCountEqual(missing, ["fill refers to missing #gone", "aria-labelledby refers to missing #missing"])
        self.assertIn(("reference-cycle", "/svg[1]/g[1]"), errors)
        self.assertIn(("invalid-element", "/svg[1]/path[1]"), errors)
        self.out.write_bytes(b"prior")
        self.cli("export", "-o", self.out, ok=False)
        self.assertEqual(self.out.read_bytes(), b"prior")

    def test_export_keeps_source_and_accessible_name(self):
        original = self.scene('<title id="title">Harbor</title><metadata>' + 'draft ' * 100 + '</metadata>'
                              '<defs><linearGradient id="sea"><stop stop-color="blue"/></linearGradient></defs>'
                              '<style>.water {fill:url("#sea")}</style>'
                              '<rect class="water" x="-3" width="65" height="30"/>',
                              'viewBox="0 0 80 40" role="img" aria-labelledby="title"')
        report = json.loads(self.cli("validate").stdout)
        self.assertTrue(report["valid"])
        self.assertEqual([(d["code"], d["severity"]) for d in report["diagnostics"]],
                         [("possible-clipping", "warning")])
        result = json.loads(self.cli("export", "--size", "32x16", "--size", "120x80", "-o", self.out).stdout)
        self.assertLess(result["output_bytes"], len(original))
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual([(d["width"], d["height"]) for d in result["comparisons"]], [(80,40), (32,16), (120,80)])
        self.assertTrue(all(d["max_difference"] <= 2 for d in result["comparisons"]))
        root = ET.parse(self.out).getroot()
        self.assertEqual(root.find(f"{{*}}title[@id='{root.get('aria-labelledby')}']").text, "Harbor")
        self.assertIsNone(root.find("{*}metadata"))
        original_png = self.source.with_suffix(".png")
        web_png = self.out.with_suffix(".png")
        self.cli("preview", "--size", "120x80", "-o", original_png)
        subprocess.run([CLI, "preview", self.out, "--size", "120x80", "-o", web_png], check=True)
        with Image.open(original_png) as a, Image.open(web_png) as b:
            self.assertEqual(a.size, (120, 80))
            self.assertEqual(ImageChops.difference(a, b).getextrema(), ((0, 0),) * 4)
        self.cli("export", "-o", self.source, ok=False)
        self.assertEqual(self.source.read_bytes(), original)

    def test_visual_change_prevents_publication(self):
        original = self.scene('<path transform="scale(1000000)" d="M.000001 .000001H.000009V.000009H.000001Z"/>')
        self.out.write_bytes(b"approved output")
        error = self.cli("export", "-o", self.out, ok=False)
        self.assertIn("changed pixels", error.stderr)
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual(self.out.read_bytes(), b"approved output")

    def test_invalid_document_and_external_reference(self):
        for xml in ('<svg', '<html/>', '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 -5 3"/>'):
            self.source.write_text(xml)
            self.assertFalse(json.loads(self.cli("validate", ok=False).stdout)["valid"])
        self.scene('<use href="other.svg#shape"/>')
        self.assertFalse(json.loads(self.cli("validate", ok=False).stdout)["valid"])
