"""Read-only inspection through the installed authoring CLI."""
import json
import os
from pathlib import Path
import subprocess
import sysconfig
import tempfile
import unittest

CLI = Path(sysconfig.get_path("scripts")) / ("svg-author.exe" if os.name == "nt" else "svg-author")
SCENE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 50">
<style>.accent {stroke:#249;stroke-width:2}</style>
<defs><linearGradient id="wash"><stop stop-color="red"/></linearGradient></defs>
<g transform="translate(10 5)" fill="url(#wash)" class="accent">
  <g transform="scale(2 3)"><circle cx="8" cy="5" r="3"/></g>
</g>
<rect id="tile" x="24" y="18" width="8" height="6" fill="white"/>
</svg>"""


class InspectCLI(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "drawing.svg"
        self.source.write_text(SCENE)

    def inspect(self, *args, success=True):
        original = self.source.read_bytes()
        run = subprocess.run([CLI, "inspect", self.source, *args], capture_output=True, text=True)
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual(run.returncode == 0, success, run.stderr)
        return json.loads(run.stdout) if success else run.stderr

    def test_stack_and_selection(self):
        report = self.inspect("--at", "26", "20")
        top, below = report["hits"]
        self.assertEqual(top["id"], "tile")
        self.assertEqual(below["tag"], "circle")
        detail, = self.inspect("--select", below["path"])["objects"]
        self.assertEqual(detail["matrix"], [2,0,0,3,10,5])
        self.assertEqual(detail["geometry_bounds"], [20,11,32,29])
        for actual, expected in zip(detail["paint_bounds"], [18,8,34,32]):
            self.assertAlmostEqual(actual, expected, places=3)
        self.assertEqual(detail["style"]["stroke"], "#249")
        self.assertEqual(detail["references"], ["#wash"])
        self.assertEqual(detail["parent"], below["path"].rsplit("/", 1)[0])
        self.assertLess(detail["paint_order"], top["paint_order"])
        selected, = self.inspect("--select", "#tile")["objects"]
        self.assertEqual(selected["path"], top["path"])
        self.assertNotIn("tile", [o["id"] for o in self.inspect("--at","19","20")["hits"]])
        self.assertEqual(self.inspect("--at","18","8")["hits"], [])  # outside the curved stroke
        self.assertIn("match", self.inspect("--select", "#missing", success=False))

    def test_read_unsupported_and_hidden_objects(self):
        self.source.write_text(SCENE.replace('</svg>', '<g opacity="0"><circle cx="26" cy="20" r="4"/></g>'
            '<use href="#missing"/><text x="20" y="30">Hi</text></svg>'))
        report = self.inspect("--at", "26", "20")
        self.assertEqual(len(report["hits"]), 2)
        hidden = [r for r in report["objects"] if r["tag"]=="circle"][-1]
        self.assertIsNone(hidden["paint_bounds"])
        self.assertIsNotNone(hidden["geometry_bounds"])
        self.assertTrue(any("missing" in w for w in report["warnings"]))
        self.assertIn("/svg[1]/text[1]", report["unmeasured"])
        text_node, = self.inspect("--select", "/svg[1]/text[1]")["objects"]
        self.assertTrue(text_node["warnings"])
        self.assertIsNone(text_node["geometry_bounds"])

    def test_css_and_nested_viewport(self):
        self.source.write_text("""<svg xmlns="http://www.w3.org/2000/svg" viewBox="-10 -10 80 80">
          <style>.outer {fill:green !important} .skip {stroke: #fff0}</style>
          <svg x="4" y="6" width="40" height="20" viewBox="0 0 10 10">
            <g fill="red" class="outer" style="fill:blue"><path id="p" d="M1 1H4V4H1Z"/></g>
            <path class="skip" fill="none" d="M0 0L6 6" stroke-width="4"/>
          </svg></svg>""")
        r, = self.inspect("--select", "#p")["objects"]
        self.assertEqual(r["geometry_bounds"], [16,8,22,14])
        self.assertEqual(r["style"]["fill"], "green")
        self.assertEqual([r["id"] for r in self.inspect("--at","18","10")["hits"]], ["p"])
