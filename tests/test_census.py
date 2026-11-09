import unittest
from pathlib import Path

from mp2recomp.census import census_module
from mp2recomp.check import check_game


class CensusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.check = check_game()
        except FileNotFoundError:
            raise unittest.SkipTest("no game folder")
        if not cls.check.ok:
            raise unittest.SkipTest(cls.check.report())

    def test_rlmfc_shape(self):
        c = census_module(self.check.paths["rlmfc.dll"], "rlmfc.dll", opcodes=False)
        self.assertEqual(c.image_base, 0x10000000)
        self.assertEqual(c.entry_va, 0x1001BA90)
        self.assertEqual(len(c.exports), 503)
        self.assertEqual(c.import_count, 136)
        self.assertIn("KERNEL32.dll", c.imports)
        self.assertIn("WINMM.dll", c.imports)
        self.assertTrue(c.relocs)

    def test_exe_shape(self):
        c = census_module(self.check.paths["maxpayne2.exe"], "maxpayne2.exe", opcodes=False)
        self.assertEqual(c.image_base, 0x400000)
        self.assertEqual(c.entry_va, 0x4D34F0)
        self.assertEqual(len(c.exports), 0)
        self.assertEqual(c.import_count, 1856)
        self.assertFalse(c.relocs)
        self.assertTrue(any("CMaxPayneApp" in n for n in c.rtti))

    def test_all_modules_parse(self):
        from mp2recomp.modules import MODULES
        for m in MODULES:
            if m.rel not in self.check.paths:
                continue
            c = census_module(self.check.paths[m.rel], m.rel, opcodes=False)
            self.assertGreater(c.size, 0, m.rel)
            self.assertGreater(c.import_count, 0, m.rel)


if __name__ == "__main__":
    unittest.main()
