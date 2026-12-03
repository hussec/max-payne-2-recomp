"""The MMX/SSE/SSE2/3DNow! handlers against recorded x86 results (see tests/simd_harness.py).

Needs clang and capstone, not the game: the cases are synthetic code.
"""
import shutil
import tempfile
import unittest

try:
    import capstone  # noqa: F401
except ImportError:                      # pragma: no cover
    capstone = None

import simd_harness as H


@unittest.skipUnless(capstone and shutil.which("clang"), "needs capstone and clang")
class SimdLiftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.golden = H.load_golden()
        cls.cases = cls.golden["cases"]
        cls.codes = [bytes.fromhex(c["code"]) for c in cls.cases]
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)

    def _check(self, exe, jobs):
        got = H.run(exe, [(i, before) for i, before, _, _ in jobs])
        failed = []
        for (i, before, want, case), after in zip(jobs, got):
            bad = H.mismatches(want, after, case["compare"])
            if bad:
                failed.append("%s [%s]: %s" % (case["asm"], case["code"], "; ".join(bad)))
        return failed

    def test_golden_covers_the_case_list(self):
        """The golden file is the harness's case list (a new case needs --regen on an x86-64 host)."""
        self.assertEqual([(c["asm"], c["pattern"], c["compare"]) for c in self.cases], H.CASES)
        for c in self.cases:
            self.assertEqual(len(c["out"]), H.N_VEC, c["asm"])
            self.assertEqual(c["oracle"], "model" if H.is_model(c["asm"]) else "cpu", c["asm"])

    def test_every_case_lifts(self):
        """No case is rejected: every listed form has a handler."""
        results = H.lift_cases(self.codes)
        bad = ["%s: %s" % (c["asm"], r.unsupported[0][1]) for c, r in zip(self.cases, results) if not r.ok]
        self.assertEqual(bad, [])

    def test_lifted_code_matches_the_cpu(self):
        exe = H.build_lifted(self.codes, self.tmp.name)
        failed = self._check(exe, H.golden_jobs(self.golden))
        self.assertEqual(failed, [], "%d of the lifted results differ:\n%s" % (len(failed), "\n".join(failed[:40])))

    def test_model_matches_its_golden(self):
        """The 3DNow! reference still produces what the file records."""
        for i, before, want, case in H.golden_jobs(self.golden):
            if case["oracle"] == "model":
                self.assertEqual(H.mismatches(want, H.model_run(case["asm"], before), "exact"), [], case["asm"])

    @unittest.skipUnless(H.can_run_native(), "needs an x86-64 host")
    def test_golden_is_what_this_cpu_does(self):
        """On x86-64 the recorded results are re-checked against the host CPU itself."""
        cpu = [i for i, c in enumerate(self.cases) if c["oracle"] == "cpu"]
        index = {i: n for n, i in enumerate(cpu)}
        exe = H.build_native([self.codes[i] for i in cpu], self.tmp.name)
        jobs = [(index[i], before, want, case) for i, before, want, case in H.golden_jobs(self.golden)
                if i in index]
        failed = self._check(exe, jobs)
        self.assertEqual(failed, [], "\n".join(failed[:40]))


if __name__ == "__main__":
    unittest.main()
