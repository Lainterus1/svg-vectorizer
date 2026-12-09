"""Keep links in the behavior catalogue paired with runnable CLI examples."""
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def examples(suite):
    for case in suite:
        if isinstance(case, unittest.TestSuite):
            yield from examples(case)
        else:
            module, _, method = case.id().rsplit(".", 2)
            yield module.rsplit(".", 1)[-1], method


class CatalogueTests(unittest.TestCase):
    def test_catalogue_matches_discovered_cli_examples(self):
        suite = unittest.TestLoader().discover(str(ROOT / "specs"))
        catalogue = (ROOT / "docs/behavior.md").read_text(encoding="utf-8")
        links = re.findall(r"\[(test_\w+)\]\(\.\./specs/(test_\w+)\.py\)", catalogue)
        self.assertCountEqual(examples(suite), [(module, method) for method, module in links])
