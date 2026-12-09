"""Check the files Codex uses to identify the plugin and discover its skill."""

import json
from pathlib import Path
import unittest


class PluginLayoutTests(unittest.TestCase):
    def test_manifest_exposes_vectorize_skill(self):
        root = Path(__file__).resolve().parents[1]
        manifest = json.loads((root / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "svg-vectorizer")
        skills = root / manifest["skills"]
        self.assertEqual(skills.resolve(), root / "skills")
        for name in ("vectorize", "svg-create"):
            self.assertTrue((skills / name / "SKILL.md").is_file(), f"Missing {name} skill")
