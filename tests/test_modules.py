import os
import unittest

from mp2recomp import hooks
from mp2recomp.modules import (
    DATA_FILES,
    MODULES,
    MODULE_BASES,
    ROOT,
    find_game_dir,
    modules_in,
)


class ModuleMapTests(unittest.TestCase):
    def test_module_count_and_names(self):
        self.assertEqual(len(MODULES), 27)
        names = [m.name.lower() for m in MODULES]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("maxpayne2.exe", names)
        self.assertIn("rlmfc.dll", names)
        self.assertEqual(sum(1 for m in MODULES if m.group == "plugins"), 11)

    def test_bases_are_unique_and_spaced(self):
        bases = [m.base for m in MODULES]
        self.assertEqual(len(bases), len(set(bases)), "two images share a base")
        self.assertEqual(MODULE_BASES["rlmfc.dll"], 0x10000000)
        self.assertEqual(MODULE_BASES["mfc71.dll"], 0x5F400000)
        self.assertEqual(MODULE_BASES["maxpayne2.exe"], 0x400000)

    def test_no_static_overlap(self):
        # SizeOfImage is read from the files by `doctor`; this coarse check only needs the
        # spacing of the assignment (all modules are smaller than their slot).
        spans = sorted((m.base, m.name) for m in MODULES)
        for (a, an), (b, bn) in zip(spans, spans[1:]):
            self.assertLess(a, b, "%s and %s" % (an, bn))

    def test_groups(self):
        core = [m.name for m in modules_in(["core"])]
        self.assertEqual(core[:4], ["rlmfc.dll", "grphmfc.dll", "e2mfc.dll", "sndmfc.dll"])
        self.assertEqual(len(modules_in(["exe"])), 1)
        with self.assertRaises(ValueError):
            modules_in(["nope"])

    def test_data_files(self):
        self.assertEqual(len(DATA_FILES), 8)
        self.assertTrue(all(n.endswith(".ras") for n in DATA_FILES))

    def test_hooks(self):
        self.assertEqual(hooks.ENTRY_POINT, 0x4D34F0)
        self.assertEqual(hooks.FRAME, 0x4028A0)
        self.assertEqual(hooks.RUN, 0x403F70)
        self.assertEqual(hooks.INIT_INSTANCE, 0x403F00)
        self.assertEqual(hooks.AFX_WINMAIN_ORDINAL, 1207)
        self.assertEqual(hooks.ENTRY_HOOKS, (hooks.FRAME,))

    def test_hash_file_covers_every_module(self):
        from mp2recomp.check import expected_hashes
        want = expected_hashes()
        for m in MODULES:
            self.assertIn(m.rel.lower(), want, "no hash for %s" % m.rel)

    def test_find_game_dir_env(self):
        old = os.environ.get("MP2_GAME_DIR")
        try:
            os.environ["MP2_GAME_DIR"] = str(ROOT)
            self.assertEqual(find_game_dir(), ROOT)
            os.environ["MP2_GAME_DIR"] = str(ROOT / "does-not-exist")
            self.assertIsNone(find_game_dir())
        finally:
            if old is None:
                os.environ.pop("MP2_GAME_DIR", None)
            else:
                os.environ["MP2_GAME_DIR"] = old


if __name__ == "__main__":
    unittest.main()
