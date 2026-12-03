"""The C++ exception tables (MSVC FuncInfo) as the inventory, tools/continuations.py and the lift read them.

The image is compiled here from a few functions with try/catch and destructors (tests/pe_build.py): the
same table layout and funclet conventions as the game's MSVC 7.1 code, without the game.
"""
import json
import os
import pathlib
import struct
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "lift"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import pe_build

try:
    import build
    import continuations
    import entries
    import functions
    import x86c
except ImportError:                      # pragma: no cover  (no capstone/pefile)
    functions = None

SOURCE = r"""
extern "C" __declspec(dllimport) int __cdecl printf(const char *, ...);
struct Guard { int id; Guard(int i) : id(i) {} ~Guard() { printf("~%d", id); } };
__declspec(noinline) void fail(int code) { throw code; }
__declspec(noinline) int risky(int x) {
    Guard g(x);
    if (x > 3) fail(x);
    return printf("ok") + x;
}
__declspec(noinline) int guarded(int x) {
    int r = 0;
    try {
        r = risky(x);
    } catch (int e) {
        r = printf("int %d", e);
    } catch (...) {
        printf("other");
        throw;
    }
    return r + 1;
}
__declspec(noinline) int nested(int x) {
    Guard g(7);
    try {
        try { return guarded(x); } catch (long) { return -2; }
    } catch (...) {
        return -1;
    }
}
extern "C" int __stdcall entry(void *a, int b, void *c) { return nested(b); }
"""


def load_functions(inv):
    with open(inv) as fh:
        return {int(f["entry"], 16): f for f in json.load(fh)["functions"]}


def tables(img):
    """An independent reading of the image's FuncInfo records: (catch handlers, unwind actions), found by
    searching every section for the magic number."""
    catches, unwinds = set(), set()
    for sec in img.pe.sections:
        lo = img.base + sec.VirtualAddress
        data = img.read(lo, sec.Misc_VirtualSize) or b""
        for off in range(0, len(data) - 20, 4):
            magic, states, p_unwind, tries, p_try = struct.unpack_from("<IIIII", data, off)
            if magic not in functions.EH_MAGICS:
                continue
            for s in range(states):
                action = struct.unpack("<I", img.read(p_unwind + 8 * s + 4, 4))[0]
                if action:
                    unwinds.add(action)
            for t in range(tries):
                n, p_h = struct.unpack("<II", img.read(p_try + 20 * t + 12, 8))
                for h in range(n):
                    catches.add(struct.unpack("<I", img.read(p_h + 16 * h + 12, 4))[0])
    return catches, unwinds


@unittest.skipUnless(functions and pe_build.available(), "needs capstone, pefile, " + ", ".join(pe_build.TOOLS))
class ExceptionTableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        d = cls.tmp.name
        cls.images = {}
        for name, base, fixed in (("eh.dll", 0x10000000, False), ("eh.exe", 0x400000, True)):
            path = pe_build.build(d, name, SOURCE, base=base, cxx=True, fixed=fixed)
            img, exports, funcs, slots, entry = functions.inventory(path, base)
            catches, unwinds = tables(img)
            inv = os.path.join(d, name + ".json")
            with open(inv, "w") as fh:
                json.dump(functions.build_output(img, exports, funcs, slots, entry), fh)
            cls.images[name] = (path, inv, img, catches, unwinds)

    def test_the_image_has_what_the_test_is_about(self):
        for name, (path, inv, img, catches, unwinds) in self.images.items():
            self.assertEqual(len(catches), 4, name)           # int, (...) with a rethrow, long, (...)
            self.assertGreaterEqual(len(unwinds), 2, name)    # the two Guard destructors

    def test_funclets_are_inventory_entries(self):
        """Every catch handler and unwind action is an entry, flagged, and one the lift takes."""
        for name, (path, inv, img, catches, unwinds) in self.images.items():
            funcs = load_functions(inv)
            flagged = {va for va, f in funcs.items() if f.get("eh_funclet")}
            self.assertEqual(flagged, catches | unwinds, name)
            self.assertLessEqual(flagged, entries.function_entries(inv, patchable=False), name)

    def test_funclets_come_from_the_tables_alone(self):
        """eh_funclets needs only the frame-handler stubs: it finds every funclet from the records of the
        functions that call or name nothing else (no address-taken or gap-scan seeds)."""
        path, inv, img, catches, unwinds = self.images["eh.exe"]
        entry = img.base + img.pe.OPTIONAL_HEADER.AddressOfEntryPoint
        recs = functions.fixed_point(img, {entry})
        stubs = {v for r in recs.values() for v in r["_imms"]}
        recs = functions.fixed_point(img, {entry} | stubs)
        self.assertFalse((catches | unwinds) & set(recs))
        self.assertEqual(functions.eh_funclets(img, recs), catches | unwinds)

    def test_a_function_with_a_try_block_is_not_noreturn(self):
        """A catch(...) that rethrows never returns; the functions with the try blocks do."""
        for name, (path, inv, img, catches, unwinds) in self.images.items():
            funcs = load_functions(inv)
            noreturn = {va for va, f in funcs.items() if f.get("noreturn")}
            entry = img.base + img.pe.OPTIONAL_HEADER.AddressOfEntryPoint
            self.assertEqual(len(noreturn & catches), 1, name)
            self.assertFalse(noreturn & unwinds, name)
            self.assertNotIn(entry, noreturn, name)
            trying = [va for va, f in funcs.items() if f["has_seh"] and va not in catches]
            self.assertGreaterEqual(len(trying), 3, name)                 # risky, guarded, nested
            self.assertFalse(noreturn & set(trying), name)

    def test_continuation_scan(self):
        """tools/continuations.py: the FuncInfo records, the funclets, and one continuation for each catch
        that does not rethrow (the address its funclet returns in eax)."""
        for name, (path, inv, img, catches, unwinds) in self.images.items():
            _, res, funclets, missing, n_info, n_scope = continuations.scan(path, inv)
            self.assertEqual(n_info, 3, name)                             # risky, guarded, nested
            self.assertEqual(funclets["catch"], catches, name)
            self.assertEqual(funclets["unwind_action"], unwinds, name)
            self.assertEqual({k: v for k, v in missing.items() if v}, {}, name)
            self.assertEqual(len(funclets["no_return"]), 1, name)         # the rethrow
            self.assertEqual(len(res["catch"]), 3, name)
            for va in res["catch"]:
                self.assertTrue(img.is_code(va), name)
                self.assertNotIn(va, catches | unwinds, name)

    def test_pipeline_writes_the_continuation_list(self):
        """mp2recomp.lift.write_continuations (what `lift --dead-frames` and `continuations` run): one list
        for all the modules given."""
        from mp2recomp.lift import write_continuations
        want = set()
        pairs = []
        for name, (path, inv, img, catches, unwinds) in self.images.items():
            want |= continuations.scan(path, inv)[1]["catch"]
            pairs.append((path, inv))
        out = write_continuations(pairs, pathlib.Path(self.tmp.name) / "sub" / "aux.txt")
        with open(out) as fh:
            self.assertEqual(entries.parse_va_text(fh.read()), want)
        self.assertEqual(len(want), 6)

    def test_continuations_get_the_owner_frame_bound(self):
        """With dead frames a continuation runs in its owner's frame, so its frame bound is the owner's
        entry ESP (EBP + 4), also when the inventory already lists it as an entry."""
        path, inv, img, catches, unwinds = self.images["eh.dll"]
        _, res, _, _, _, _ = continuations.scan(path, inv)
        aux = res["catch"]
        todo = entries.function_entries(inv, patchable=False)
        self.assertTrue(aux & todo)                          # relocations mark them: ordinary entries too
        image = x86c.PEImage(path)
        saved = x86c.DEAD_FRAMES
        self.addCleanup(setattr, x86c, "DEAD_FRAMES", saved)
        x86c.DEAD_FRAMES = True
        todo, _ = build.split_thunks(image, sorted(todo))
        kept, dropped = build.lift_set(image, todo, aux)
        self.assertEqual(dropped, {})
        bound = "if (c->r[EBP] + 4u > xesp0) xesp0 = c->r[EBP] + 4u;"
        with_calls = [va for va in aux if "frame discarded" in kept[va].c]
        self.assertTrue(with_calls)
        for va in with_calls:
            self.assertIn(bound, kept[va].c)
        for va in set(kept) - aux:
            head = kept[va].c.split("{", 1)[1].split("/*", 1)[0]
            self.assertNotIn(bound, head)


if __name__ == "__main__":
    unittest.main()
