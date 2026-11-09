import json
import tempfile
import unittest
from pathlib import Path

from mp2recomp.check import check_game
from mp2recomp.inventory import inventory_one
from mp2recomp.modules import MODULES


class InventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.check = check_game()
        except FileNotFoundError:
            raise unittest.SkipTest("no game folder")
        if not cls.check.ok:
            raise unittest.SkipTest(cls.check.report())

    def test_rlmfc_inventory(self):
        m = next(x for x in MODULES if x.rel == "rlmfc.dll")
        with tempfile.TemporaryDirectory() as d:
            inv = inventory_one(m, self.check.paths[m.rel], Path(d))
            data = json.loads(inv.read_text())
        self.assertGreater(len(data["functions"]), 1300)
        self.assertEqual(data.get("module"), "rlmfc.dll")
        # Every function must have at least one block (the lifter needs an instruction stream).
        for f in data["functions"][:50]:
            self.assertTrue(f["blocks"], f["entry"])

    def test_long_cpp_names_are_intact(self):
        """X_GameObjectsMFC has a >512-byte C++ export/import name; the inventory must keep it whole."""
        m = next(x for x in MODULES if x.rel == "X_GameObjectsMFC.dll")
        with tempfile.TemporaryDirectory() as d:
            inv = inventory_one(m, self.check.paths[m.rel], Path(d))
            data = json.loads(inv.read_text())
        names = []
        for f in data["functions"]:
            names += f.get("names", [])
        self.assertTrue(any("?construct@X_Character@@" in n for n in names))
        self.assertGreaterEqual(max((len(n) for n in names), default=0), 512)


if __name__ == "__main__":
    unittest.main()
