"""The inventory's no-return inference (lift/functions.py infer_noreturn) on synthetic code.

A function none of whose paths reaches a return is recorded as "noreturn"; walks (the inventory's and
the translator's) then stop at a call to it instead of decoding the bytes behind the call, which are
often a jump table.  Needs capstone, not the game.
"""
import json
import os
import struct
import sys
import tempfile
import unittest

import pe_build

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lift"))

try:
    import functions
    import build
    import x86c
except ImportError:                      # pragma: no cover  (no capstone/pefile)
    functions = None

CODE, DATA, IAT = 0x00401000, 0x00402000, 0x00403000
THROW, EXIT, PRINTF, EH3 = IAT, IAT + 4, IAT + 8, IAT + 12


class Asm:
    """A few x86-32 encodings with labels: enough for call graphs."""

    def __init__(self, base):
        self.base, self.buf, self.labels, self.fix = base, bytearray(), {}, []

    def here(self):
        return self.base + len(self.buf)

    def label(self, name):
        self.labels[name] = self.here()
        return self

    def raw(self, hexstr):
        self.buf += bytes.fromhex(hexstr)
        return self

    def _rel32(self, opcode, target):
        self.buf += opcode
        self.fix.append((len(self.buf), target, True))
        self.buf += b"\0\0\0\0"
        return self

    def call(self, target):
        return self._rel32(b"\xe8", target)

    def jmp(self, target):
        return self._rel32(b"\xe9", target)

    def jz(self, target):
        return self._rel32(b"\x0f\x84", target)

    def ja(self, target):
        return self._rel32(b"\x0f\x87", target)

    def push(self, target):                       # push imm32 (a label's address, or a number)
        self.buf += b"\x68"
        self.fix.append((len(self.buf), target, False))
        self.buf += b"\0\0\0\0"
        return self

    def dd(self, target):
        self.fix.append((len(self.buf), target, False))
        self.buf += b"\0\0\0\0"
        return self

    def jmp_mem(self, slot):                      # jmp dword ptr [slot]: an import thunk
        self.buf += b"\xff\x25" + struct.pack("<I", slot)
        return self

    def ret(self):
        return self.raw("c3")

    def int3(self):
        return self.raw("cc")

    def align(self):
        while len(self.buf) % 16:
            self.buf += b"\xcc"
        return self

    def bytes(self):
        out = bytearray(self.buf)
        for off, target, rel in self.fix:
            va = self.labels[target] if isinstance(target, str) else target
            struct.pack_into("<I", out, off, (va - (self.base + off + 4)) & 0xFFFFFFFF if rel else va)
        return bytes(out)


class FakeImage:
    """What functions.analyze and x86c.lift_function read of an image."""

    def __init__(self, code, data=b""):
        self.code, self.data = code + b"\xcc" * 32, data
        self.iat = {THROW: "MSVCR71.dll!_CxxThrowException", EXIT: "MSVCR71.dll!exit",
                    PRINTF: "MSVCR71.dll!printf", EH3: "MSVCR71.dll!_except_handler3"}
        self.thunks, self.delay_stubs = {}, {}
        self.noreturn = set()
        self.base = CODE

    def _span(self, va):
        if CODE <= va < CODE + len(self.code):
            return self.code, va - CODE
        if DATA <= va < DATA + len(self.data):
            return self.data, va - DATA
        return None, 0

    def read(self, va, n):
        buf, off = self._span(va)
        return buf[off:off + n] if buf is not None else None

    def is_code(self, va):
        return CODE <= va < CODE + len(self.code)


class XImage(FakeImage):
    """The same bytes with x86c.PEImage's read (ValueError outside the image)."""

    def read(self, va, n):
        b = FakeImage.read(self, va, n)
        if b is None:
            raise ValueError("unmapped %08x" % va)
        return b


def program():
    """A small module.  Returns (code, data, labels)."""
    a = Asm(CODE)
    a.label("throw_thunk").jmp_mem(THROW).align()
    a.label("printf_thunk").jmp_mem(PRINTF).align()
    a.label("eh3_thunk").jmp_mem(EH3).align()
    # leaf: builds an exception and throws it
    a.label("leaf").raw("6a00").raw("6a00").call("throw_thunk").int3().align()
    # wrapper: only calls leaf
    a.label("wrapper").raw("55").call("leaf").int3().align()
    # tail: ends in a tail jump to wrapper
    a.label("tail").raw("33c0").jmp("wrapper").align()
    # exits: calls exit through the IAT slot
    a.label("exits").raw("6a01").raw("ff15" + struct.pack("<I", EXIT).hex()).int3().align()
    # maybe: one path throws, the other returns
    a.label("maybe").raw("85c0").jz("maybe_ret").call("leaf").label("maybe_ret").ret().align()
    # returns: calls a returning import
    a.label("returns").call("printf_thunk").ret().align()
    # tail_ret: a tail jump to a returning function
    a.label("tail_ret").jmp("returns").align()
    # sw: a switch whose default case calls wrapper; its jump table follows that call directly
    a.label("sw").raw("83f801").ja("sw_default")                  # cmp eax, 1; ja default
    a.raw("ff2485").dd("sw_table")                                # jmp [eax*4 + table]
    a.label("sw_case0").raw("33c0").ret()
    a.label("sw_case1").raw("b001").ret()
    a.label("sw_default").call("wrapper")
    a.label("sw_table").dd("sw_case0").dd("sw_case1").align()
    # caller: calls wrapper; the bytes behind the call are not code (they decode to `ret` and more)
    a.label("caller").raw("50").call("wrapper")
    a.label("caller_data").raw("c3c3c3c3").align()
    # catcher: a try block around a call to leaf; its FuncInfo has one try block
    a.label("catcher").raw("6aff").push("catch_stub").raw("64a100000000").raw("50")
    a.raw("64892500000000").call("leaf").int3().align()
    a.label("catch_stub").raw("b8").dd(DATA).jmp("throw_thunk").align()
    # cleaner: an unwind-only frame (no try block) around a call to leaf
    a.label("cleaner").raw("6aff").push("clean_stub").raw("64a100000000").raw("50")
    a.raw("64892500000000").call("leaf").int3().align()
    a.label("clean_stub").raw("b8").dd(DATA + 0x20).jmp("throw_thunk").align()
    # seh_prolog: installs the caller's __try frame (MSVC's __SEH_prolog): push handler; ...; ret
    a.label("seh_prolog").push("eh3_thunk").raw("64a100000000").raw("50").raw("64892500000000").ret().align()
    # excepter: `__try { leaf(); } __except (...) {}` through that helper: the __except block resumes it
    a.label("excepter").raw("6a08").push(DATA + 0x40).call("seh_prolog").call("leaf").int3().align()
    # trap: only a breakpoint (no call that does not return): not classified
    a.label("trap").int3().align()
    data = struct.pack("<IIII", 0x19930520, 2, 0, 1).ljust(0x20, b"\0") + \
        struct.pack("<IIII", 0x19930520, 1, 0, 0).ljust(0x20, b"\0")
    return a.bytes(), data, a.labels


NAMES = ("leaf", "wrapper", "tail", "exits", "maybe", "returns", "tail_ret", "sw", "caller", "catcher",
         "cleaner", "seh_prolog", "excepter", "trap")


@unittest.skipUnless(functions, "needs capstone and pefile")
class NoreturnTests(unittest.TestCase):
    def setUp(self):
        self.code, self.data, self.L = program()
        self.img = FakeImage(self.code, self.data)
        self.img.thunks = {self.L["throw_thunk"]: self.img.iat[THROW],
                           self.L["printf_thunk"]: self.img.iat[PRINTF],
                           self.L["eh3_thunk"]: self.img.iat[EH3]}
        self.known = {self.L[n] for n in NAMES}

    def _recs(self, infer=True):
        cache = {}
        fn = functions.fixed_point_noreturn if infer else functions.fixed_point
        return fn(self.img, self.known, cache)

    def test_inference(self):
        self._recs()
        got = {n for n in NAMES if self.L[n] in self.img.noreturn}
        self.assertEqual(got, {"leaf", "wrapper", "tail", "exits", "caller", "cleaner"})

    def test_a_function_with_a_catch_is_not_noreturn(self):
        """catcher's only path throws, but its catch block resumes it: it can return."""
        recs = self._recs()
        self.assertNotIn(self.L["catcher"], self.img.noreturn)
        self.assertTrue(functions._may_catch(self.img, recs[self.L["catcher"]]))
        self.assertFalse(functions._may_catch(self.img, recs[self.L["cleaner"]]))

    def test_a_frame_from_a_prologue_helper_counts(self):
        """excepter shows no exception frame of its own: __SEH_prolog-style code installs it."""
        recs = self._recs()
        excepter = recs[self.L["excepter"]]
        self.assertFalse(excepter["has_seh"])
        self.assertFalse(functions._may_catch(self.img, excepter))
        self.assertTrue(functions._may_catch(self.img, excepter, recs))
        self.assertNotIn(self.L["excepter"], self.img.noreturn)

    def test_walks_stop_at_a_noreturn_call(self):
        """Without the inference the walk runs into the bytes behind the call; with it, it stops there."""
        before = self._recs(infer=False)
        caller, data = self.L["caller"], self.L["caller_data"]
        self.assertTrue(any(b["start"] <= data < b["end"] for b in before[caller]["blocks"]))
        self.assertIn("ret", before[caller]["mnemonics"])
        after = self._recs()
        self.assertEqual(max(b["end"] for b in after[caller]["blocks"]), data)
        self.assertNotIn("ret", after[caller]["mnemonics"])

    def test_switch_table_after_a_noreturn_call_is_not_code(self):
        recs = self._recs()
        sw = recs[self.L["sw"]]
        self.assertEqual(len(sw["jump_tables"]), 1)
        self.assertEqual(sw["jump_tables"][0]["targets"], [self.L["sw_case0"], self.L["sw_case1"]])
        self.assertEqual(max(b["end"] for b in sw["blocks"]), self.L["sw_table"])
        self.assertNotIn(self.L["sw"], self.img.noreturn)          # its cases return

    def test_inventory_json_feeds_the_translator(self):
        """build.noreturn_entries reads the inventory's marks; the translator then ends the block at the call."""
        recs = self._recs()
        self.assertIn(self.L["throw_thunk"], self.img.noreturn)       # the import thunk itself never returns
        funcs = [{"entry": "0x%x" % e, **({"noreturn": True} if e in self.img.noreturn else {})} for e in recs]
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump({"functions": funcs}, fh)
        self.addCleanup(os.unlink, fh.name)
        marked = build.noreturn_entries(fh.name)
        self.assertEqual(marked, self.img.noreturn)

        ximg = XImage(self.code, self.data)
        caller = self.L["caller"]
        known = frozenset(self.known)
        plain = x86c.lift_function(ximg, caller, known)
        self.assertIn("%08x: ret" % self.L["caller_data"], plain.c)     # the data, decoded as code
        saved = set(x86c.NORETURN_TARGETS)
        self.addCleanup(lambda: (x86c.NORETURN_TARGETS.clear(), x86c.NORETURN_TARGETS.update(saved)))
        x86c.NORETURN_TARGETS.update(marked)
        lifted = x86c.lift_function(ximg, caller, known)
        self.assertTrue(lifted.ok)
        self.assertNotIn("%08x:" % self.L["caller_data"], lifted.c)
        self.assertIn("f_%08x(c);" % self.L["wrapper"], lifted.c)


PE_SOURCE = r"""
__declspec(dllimport) void __stdcall _CxxThrowException(void *, void *);
__declspec(dllimport) int __cdecl printf(const char *, ...);
__declspec(noinline) void fail(int code) { int v = code; _CxxThrowException(&v, 0); __builtin_unreachable(); }
__declspec(noinline) void fail2(int code) { fail(code + 1); __builtin_unreachable(); }
__declspec(noinline) int pick(int x) {
    switch (x) {
    case 0: return printf("a");
    case 1: return printf("bb") + 3;
    case 2: return printf("ccc") * 5;
    case 3: return printf("dddd") - 7;
    case 4: return printf("eeeee") ^ 9;
    default: fail2(x);
    }
    __builtin_unreachable();
}
int __stdcall entry(void *a, int b, void *c) { return pick(b) + printf("x"); }
"""
@unittest.skipUnless(functions and pe_build.available(), "needs capstone, pefile, " + ", ".join(pe_build.TOOLS))
class PeInventoryTests(unittest.TestCase):
    """The whole inventory on a real (tiny) PE: a throw helper, a wrapper of it, and a switch whose default
    case calls the wrapper.  Nothing follows those calls but padding and the next function."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.dll = pe_build.build(cls.tmp.name, "t.dll", PE_SOURCE)

    def _inventory(self, noreturn):
        img, exports, funcs, slots, entry = functions.inventory(self.dll, 0x10000000, noreturn=noreturn)
        return entry, {f["entry"]: f for f in funcs}

    def test_inventory_marks_and_stops(self):
        entry, funcs = self._inventory(True)
        self.assertEqual(len(funcs), 4)                               # fail, fail2, pick, entry
        fail, fail2, pick, top = sorted(funcs)
        self.assertEqual(top, entry)
        self.assertEqual([e for e in funcs if funcs[e].get("noreturn")], [fail, fail2])
        self.assertEqual(len(funcs[pick]["jump_tables"]), 1)
        self.assertLess(max(b["end"] for b in funcs[pick]["blocks"]), top)
        for e in (fail, fail2):
            self.assertEqual(len(funcs[e]["blocks"]), 1)
            self.assertNotIn("ret", funcs[e]["mnemonics"])

    def test_without_it_the_walk_runs_on(self):
        """--no-noreturn: fail2's walk runs through the padding behind its call into pick."""
        entry, funcs = self._inventory(False)
        self.assertFalse(any(f.get("noreturn") for f in funcs.values()))
        fail2 = sorted(funcs)[1]
        self.assertGreater(max(b["end"] for b in funcs[fail2]["blocks"]), sorted(funcs)[2])


if __name__ == "__main__":
    unittest.main()
