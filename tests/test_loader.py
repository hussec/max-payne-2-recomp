"""Compare the host's mapped images with the PE files.

The host is the only component that maps, relocates and links the 27 images.  A byte-level
comparison catches the class of bug that cost the first bring-up run: a module mapped at the
wrong base, a truncated section copy, or a relocation applied twice.
"""
import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

import pefile

from mp2recomp.check import check_game
from mp2recomp.modules import MODULES, MODULE_BASES, ROOT

HOST = ROOT / "build" / "mp2host"
LIB = Path(os.environ.get("MP2_TEST_LIB", str(ROOT / "build-lift" / "libstartup.dylib")))


def _fixups(pe):
    out = {}
    for blk in getattr(pe, "DIRECTORY_ENTRY_BASERELOC", []):
        for e in blk.entries:
            if e.type == 3:
                out[e.rva] = e
    return out


def _iat_rvas(pe):
    out = set()
    for ent in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
        for imp in ent.imports:
            out.add(imp.address - pe.OPTIONAL_HEADER.ImageBase)
    for ent in getattr(pe, "DIRECTORY_ENTRY_DELAY_IMPORT", []):
        for imp in ent.imports:
            out.add(imp.address - pe.OPTIONAL_HEADER.ImageBase)
    return out


@unittest.skipUnless(HOST.is_file(), "build/mp2host is missing (make -C host)")
@unittest.skipUnless(LIB.is_file(), "build-lift/libstartup.dylib is missing (lift)")
class LoaderImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.check = check_game()
        except FileNotFoundError:
            raise unittest.SkipTest("no game folder")
        if not cls.check.ok:
            raise unittest.SkipTest(cls.check.report())
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / "images"
        cls.out.mkdir()
        env = dict(os.environ, MAXPAYNE2_DATA=str(Path(cls.tmp.name) / "data"))
        r = subprocess.run([str(HOST), str(cls.check.folder), "--lib", str(LIB),
                            "--load-all", "--dump-images", str(cls.out)],
                           capture_output=True, text=True, env=env, timeout=300, check=False)
        if r.returncode:
            raise AssertionError("mp2host --dump-images failed (%d):\n%s\n%s" % (
                r.returncode, r.stdout[-3000:], r.stderr[-3000:]))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_module_has_an_image(self):
        for m in MODULES:
            p = self.out / (m.name.lower() + ".bin")
            self.assertTrue(p.is_file(), "missing %s" % p)

    def test_size_base_and_header(self):
        for m in MODULES:
            path = self.out / (m.name.lower() + ".bin")
            pe = pefile.PE(str(self.check.paths[m.rel]))
            img = path.read_bytes()
            want = (pe.OPTIONAL_HEADER.SizeOfImage + 0xFFF) & ~0xFFF
            self.assertEqual(len(img), want, "%s: rounded SizeOfImage" % m.rel)
            data = Path(self.check.paths[m.rel]).read_bytes()
            self.assertEqual(img[:0x200], data[:0x200], "%s: PE headers" % m.rel)

    def test_sections_have_the_file_bytes(self):
        for m in MODULES:
            pe = pefile.PE(str(self.check.paths[m.rel]))
            img = (self.out / (m.name.lower() + ".bin")).read_bytes()
            data = Path(self.check.paths[m.rel]).read_bytes()
            fix = _fixups(pe)
            iat = _iat_rvas(pe)
            for s in pe.sections:
                raw = min(s.SizeOfRawData, s.Misc_VirtualSize)
                if not raw:
                    continue
                off = s.PointerToRawData
                got = bytearray(img[s.VirtualAddress:s.VirtualAddress + raw])
                want = bytearray(data[off:off + raw])
                # The loader legitimately rewrites relocation sites and the IAT.  Zero those
                # dwords in both buffers, then compare the rest in one go.
                for rva in list(fix) + list(iat):
                    i = rva - s.VirtualAddress
                    if 0 <= i <= raw - 4:
                        got[i:i + 4] = b"\0\0\0\0"
                        want[i:i + 4] = b"\0\0\0\0"
                if got != want:
                    for i in range(0, raw, 4):
                        if got[i:i + 4] != want[i:i + 4]:
                            self.fail("%s: section %s differs at RVA 0x%x" % (
                                m.rel, s.Name.rstrip(b"\0").decode("latin1"),
                                s.VirtualAddress + i))

    def test_first_relocation_is_applied(self):
        checked = 0
        for m in MODULES:
            pe = pefile.PE(str(self.check.paths[m.rel]))
            delta = MODULE_BASES[m.name.lower()] - pe.OPTIONAL_HEADER.ImageBase
            fix = _fixups(pe)
            if not delta or not fix:
                continue
            rva = min(fix)
            data = Path(self.check.paths[m.rel]).read_bytes()
            old = pe.get_dword_at_rva(rva)
            want = (old + delta) & 0xFFFFFFFF
            img = (self.out / (m.name.lower() + ".bin")).read_bytes()
            got = struct.unpack_from("<I", img, rva)[0]
            self.assertEqual(got, want, "%s: relocation at 0x%x" % (m.rel, rva))
            checked += 1
        self.assertGreater(checked, 20)

    def test_every_iat_slot_is_bound(self):
        for m in MODULES:
            pe = pefile.PE(str(self.check.paths[m.rel]))
            img = (self.out / (m.name.lower() + ".bin")).read_bytes()
            base = pe.OPTIONAL_HEADER.ImageBase
            for ent in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
                for imp in ent.imports:
                    va = struct.unpack_from("<I", img, imp.address - base)[0]
                    self.assertNotEqual(va, 0, "%s: unbound %s!%s" % (
                        m.rel, ent.dll.decode("latin1"), imp.name or imp.ordinal))


if __name__ == "__main__":
    unittest.main()
