#!/usr/bin/env python3
"""Differential tests for the MMX/SSE/SSE2/3DNow! handlers (lift/ops_sse.py, lift/runtime/simd.h).

Each case is one instruction form (a few are short sequences) and six input states.  The translator lifts the
case's bytes to C, the C runs on the inputs, and the result is compared with what the instruction does:

  - MMX, SSE and SSE2: the results a real x86 CPU gave, recorded in tests/golden/simd.json;
  - 3DNow!: no current CPU has it, so the reference is MODEL below, written from AMD's definitions (with the
    exact-reciprocal convention simd.h documents), and recorded in the same file.

The golden file holds each case's machine code and, per input, only the state the instruction changed, so the
test needs neither an assembler nor an x86 host: it runs wherever the lifted C compiles (arm64 macOS included).
On an x86-64 host the test also re-runs the instructions natively and checks the file is what the CPU says.

    python3 tests/simd_harness.py --regen      # x86-64 Linux/macOS with clang: rebuild tests/golden/simd.json
    python3 tests/simd_harness.py --list       # the cases

State of a run (struct State in the generated C): mm0-7, xmm0-7, eax/ecx/edx/ebx, the arithmetic flags and 64
bytes of memory at [esi].  Cases use esi only as that pointer.
"""
import argparse
import json
import math
import os
import platform
import random
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LIFT = os.path.join(ROOT, "lift")
if LIFT not in sys.path:
    sys.path.insert(0, LIFT)

GOLDEN = os.path.join(HERE, "golden", "simd.json")
N_VEC = 6
STATE = struct.Struct("<8Q16Q4II12x64s")           # 288 bytes; mem is 16-byte aligned (offset 224)
FLAG_MASK = 0x8D5                                   # CF PF AF ZF SF OF
CODE_BASE = 0x00401000
CODE_STRIDE = 0x40
GPR = ("eax", "ecx", "edx", "ebx")
CLANG = shutil.which("clang")


# ---------------------------------------------------------------- the cases

def _cases():
    """[(asm, pattern, compare)]: asm is Intel syntax, ';' between the instructions of a sequence.  pattern picks
    the inputs (gen_state).  compare: "exact"; "nan32"/"nan64": a NaN lane matches any NaN (their payloads and
    signs are the host's); "tol32": single lanes within 2^-11 (the reciprocal approximations)."""
    out = []

    def add(asm, pattern="int", compare="exact"):
        out.append((asm, pattern, compare))

    def both(m, pattern="int", compare="exact", same=False):
        """A packed instruction on MMX and XMM registers, register and memory sources."""
        add("%s mm0, mm1" % m, pattern, compare)
        # the MMX low unpacks read 32 bits of memory
        add("%s mm2, %s ptr [esi]" % (m, "dword" if m.startswith("punpckl") else "qword"), pattern, compare)
        add("%s xmm0, xmm1" % m, pattern, compare)
        add("%s xmm2, xmmword ptr [esi+16]" % m, pattern, compare)
        if same:
            add("%s mm3, mm3" % m, pattern, compare)
            add("%s xmm3, xmm3" % m, pattern, compare)

    def xmm(m, pattern, compare="exact", mem="xmmword"):
        add("%s xmm0, xmm1" % m, pattern, compare)
        add("%s xmm2, %s ptr [esi+16]" % (m, mem), pattern, compare)

    for m in ("paddb", "paddw", "paddd", "paddq", "psubb", "psubw", "psubd", "psubq", "paddsb", "paddsw", "psubsb",
              "psubsw", "paddusb", "paddusw", "psubusb", "psubusw", "pmullw", "pmulhw", "pmulhuw", "pmaddwd",
              "pmuludq", "pavgb", "pavgw", "psadbw", "pminub", "pmaxub", "pminsw", "pmaxsw"):
        both(m)
    for m in ("pand", "pandn", "por", "pxor", "pcmpeqb", "pcmpeqw", "pcmpeqd", "pcmpgtb", "pcmpgtw", "pcmpgtd"):
        both(m, same=True)

    for m, bits in (("psllw", 16), ("pslld", 32), ("psllq", 64), ("psrlw", 16), ("psrld", 32), ("psrlq", 64),
                    ("psraw", 16), ("psrad", 32)):
        for n in (0, 1, bits // 2 + 3, bits - 1, bits, 200):
            add("%s mm0, %d" % (m, n))
            add("%s xmm0, %d" % (m, n))
        both(m, "shift%d" % bits)
    for m in ("pslldq", "psrldq"):
        for n in (0, 1, 5, 8, 15, 16, 31):
            add("%s xmm0, %d" % (m, n))

    for m in ("packsswb", "packuswb", "packssdw", "punpcklbw", "punpcklwd", "punpckldq", "punpckhbw", "punpckhwd",
              "punpckhdq"):
        both(m, same=True)
    for m in ("punpcklqdq", "punpckhqdq", "unpcklps", "unpckhps", "unpcklpd", "unpckhpd"):
        xmm(m, "int")
        add("%s xmm3, xmm3" % m)

    for n in (0x00, 0x1B, 0xE4, 0x93, 0x4E):
        add("pshufw mm0, mm1, %d" % n)
        add("pshufw mm2, qword ptr [esi], %d" % n)
        for m in ("pshufd", "pshuflw", "pshufhw", "shufps"):
            add("%s xmm0, xmm1, %d" % (m, n))
            add("%s xmm2, xmmword ptr [esi+16], %d" % (m, n))
        add("shufps xmm3, xmm3, %d" % n)
    for n in range(4):
        add("shufpd xmm0, xmm1, %d" % n)
        add("shufpd xmm2, xmmword ptr [esi+16], %d" % n)
        add("pextrw eax, mm1, %d" % n)
        add("pinsrw mm0, ecx, %d" % n)
        add("pinsrw mm2, word ptr [esi+6], %d" % n)
    for n in range(8):
        add("pextrw edx, xmm1, %d" % n)
        add("pinsrw xmm0, ecx, %d" % n)
        add("pinsrw xmm2, word ptr [esi+6], %d" % n)
    add("pmovmskb eax, mm1")
    add("pmovmskb ecx, xmm1")
    add("movmskps eax, xmm1", "f32x")
    add("movmskpd edx, xmm1", "f64x")

    # moves
    for m in ("movaps", "movups", "movapd", "movupd", "movdqa", "movdqu"):
        add("%s xmm0, xmm1" % m)
        add("%s xmm2, xmmword ptr [esi+16]" % m)
        add("%s xmmword ptr [esi+32], xmm1" % m)
    for m in ("movntps", "movntpd", "movntdq"):
        add("%s xmmword ptr [esi+32], xmm1" % m)
    add("movntq qword ptr [esi+8], mm1")
    add("movnti dword ptr [esi+8], ecx")
    add("movss xmm0, xmm1")
    add("movss xmm2, dword ptr [esi+4]")
    add("movss dword ptr [esi+4], xmm1")
    add("movsd xmm0, xmm1")
    add("movsd xmm2, qword ptr [esi+8]")
    add("movsd qword ptr [esi+8], xmm1")
    for m in ("movlps", "movlpd", "movhps", "movhpd"):
        add("%s xmm0, qword ptr [esi+8]" % m)
        add("%s qword ptr [esi+8], xmm1" % m)
    add("movhlps xmm0, xmm1")
    add("movlhps xmm0, xmm1")
    add("movd mm0, ecx")
    add("movd mm2, dword ptr [esi+4]")
    add("movd eax, mm1")
    add("movd dword ptr [esi+4], mm1")
    add("movd xmm0, ecx")
    add("movd xmm2, dword ptr [esi+4]")
    add("movd eax, xmm1")
    add("movd dword ptr [esi+4], xmm1")
    add("movq mm0, mm1")
    add("movq mm2, qword ptr [esi+8]")
    add("movq qword ptr [esi+8], mm1")
    add("movq xmm0, xmm1")
    add("movq xmm2, qword ptr [esi+8]")
    add("movq qword ptr [esi+8], xmm1")
    add("movdq2q mm0, xmm1")
    add("movq2dq xmm0, mm1")

    # floats
    for op in ("add", "sub", "mul", "div", "min", "max", "sqrt"):
        xmm(op + "ps", "f32", "nan32")
        xmm(op + "pd", "f64", "nan64")
        xmm(op + "ss", "f32", "nan32", "dword")
        xmm(op + "sd", "f64", "nan64", "qword")
    add("addps xmm3, xmm3", "f32", "nan32")
    add("mulss xmm3, xmm3", "f32", "nan32")
    add("subpd xmm3, xmm3", "f64", "nan64")
    xmm("rcpps", "f32n", "tol32")
    xmm("rcpss", "f32n", "tol32", "dword")
    xmm("rsqrtps", "f32p", "tol32")
    xmm("rsqrtss", "f32p", "tol32", "dword")
    for m in ("andps", "andnps", "orps", "xorps", "andpd", "andnpd", "orpd", "xorpd"):
        xmm(m, "int")
        add("%s xmm3, xmm3" % m)
    for p in ("eq", "lt", "le", "unord", "neq", "nlt", "nle", "ord"):
        xmm("cmp%sps" % p, "f32x")
        xmm("cmp%spd" % p, "f64x")
        xmm("cmp%sss" % p, "f32x", mem="dword")
        xmm("cmp%ssd" % p, "f64x", mem="qword")
    for m in ("comiss", "ucomiss"):
        xmm(m, "f32x", mem="dword")
    for m in ("comisd", "ucomisd"):
        xmm(m, "f64x", mem="qword")

    # conversions
    add("cvtsi2ss xmm0, ecx")
    add("cvtsi2ss xmm2, dword ptr [esi+4]")
    add("cvtsi2sd xmm0, ecx")
    add("cvtsi2sd xmm2, dword ptr [esi+4]")
    for m in ("cvtss2si", "cvttss2si"):
        add("%s eax, xmm1" % m, "cvt32")
        add("%s edx, dword ptr [esi+4]" % m, "cvt32")
    for m in ("cvtsd2si", "cvttsd2si"):
        add("%s eax, xmm1" % m, "cvt64")
        add("%s edx, qword ptr [esi+8]" % m, "cvt64")
    xmm("cvtss2sd", "f32", "nan64", "dword")
    xmm("cvtsd2ss", "f64", "nan32", "qword")
    xmm("cvtdq2ps", "int")
    xmm("cvtps2dq", "cvt32")
    xmm("cvttps2dq", "cvt32")
    xmm("cvtdq2pd", "int", mem="qword")
    xmm("cvtps2pd", "f32", "nan64", "qword")
    xmm("cvtpd2dq", "cvt64")
    xmm("cvttpd2dq", "cvt64")
    xmm("cvtpd2ps", "f64", "nan32")
    add("cvtpi2ps xmm0, mm1")
    add("cvtpi2ps xmm2, qword ptr [esi+8]")
    add("cvtpi2pd xmm0, mm1")
    add("cvtpi2pd xmm2, qword ptr [esi+8]")
    for m in ("cvtps2pi", "cvttps2pi"):
        add("%s mm0, xmm1" % m, "cvt32")
        add("%s mm2, qword ptr [esi+8]" % m, "cvt32")
    for m in ("cvtpd2pi", "cvttpd2pi"):
        add("%s mm0, xmm1" % m, "cvt64")
        add("%s mm2, xmmword ptr [esi+16]" % m, "cvt64")

    # state and hints
    # stmxcsr comes first: the CPU's sticky exception flags (which the conversions set) are not modelled
    add("ldmxcsr dword ptr [esi]; stmxcsr dword ptr [esi+8]; cvtss2si eax, xmm1; cvtps2dq xmm2, xmm3; "
        "cvtsd2si edx, xmm4", "mxcsr")
    add("stmxcsr dword ptr [esi+8]")
    add("emms")
    for m in ("prefetchnta", "prefetcht0", "prefetcht1", "prefetcht2"):
        add("%s byte ptr [esi]" % m)
    for m in ("sfence", "lfence", "mfence", "pause"):
        add(m)

    # 3DNow! (the reference is MODEL)
    for m in ("pfadd", "pfsub", "pfsubr", "pfmul", "pfacc", "pfnacc", "pfpnacc"):
        add("%s mm0, mm1" % m, "f32", "nan32")
        add("%s mm2, qword ptr [esi]" % m, "f32", "nan32")
    add("pfmul mm3, mm3", "f32", "nan32")
    for m in ("pfmin", "pfmax", "pfcmpeq", "pfcmpge", "pfcmpgt"):
        add("%s mm0, mm1" % m, "f32x")
        add("%s mm2, qword ptr [esi]" % m, "f32x")
    for m in ("pfrcp", "pfrcpit1", "pfrsqit1", "pfrcpit2"):
        add("%s mm0, mm1" % m, "f32n")
        add("%s mm2, qword ptr [esi]" % m, "f32n")
    add("pfrsqrt mm0, mm1", "f32n")
    add("pfrsqrt mm2, qword ptr [esi]", "f32n")
    for m in ("pf2id", "pf2iw"):
        add("%s mm0, mm1" % m, "cvt32")
        add("%s mm2, qword ptr [esi]" % m, "cvt32")
    for m in ("pi2fd", "pi2fw", "pswapd", "pavgusb", "pmulhrw"):
        add("%s mm0, mm1" % m)
        add("%s mm2, qword ptr [esi]" % m)
    add("femms")
    add("prefetch byte ptr [esi]")
    add("prefetchw byte ptr [esi]")
    return out


CASES = _cases()


# ---------------------------------------------------------------- input states

_EDGE8 = (0, 1, 0x7F, 0x80, 0xFF, 0x81, 0x7E)
_EDGE16 = (0, 1, 0x7FFF, 0x8000, 0xFFFF, 0x00FF, 0x0080, 0x007F, 0xFF00, 0x8001, 0x0100)
_EDGE32 = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0xFFFF, 0x8000, 0x10000, 0x80000001)
_NAN32 = (0x7FC00000, 0xFFC00001, 0x7F800001, 0xFFA00000)
_NAN64 = (0x7FF8000000000000, 0xFFF8000000000001, 0x7FF0000000000001, 0xFFF4000000000000)
_CVT = (0.5, -0.5, 1.5, -1.5, 2.5, -2.5, 3.5, 0.25, -0.75, 0.49999997, 1e9, -1e9, 2147483648.0, -2147483648.0,
        2147483520.0, -2147483904.0, 4e9, -4e9, 1e20, -1e20, math.inf, -math.inf, 0.0, -0.0, 123456.7, -7.9,
        8388607.5, 32767.0, 32768.0, -32768.0, -32769.0, 65535.9)
_CVT64 = _CVT + (2147483647.4, 2147483647.5, 2147483646.5, -2147483648.5, -2147483648.4, -2147483649.0, 1e300, 0.1)


def _f32(v):
    return struct.unpack("<I", struct.pack("<f", v))[0]


def _f64(v):
    return struct.unpack("<Q", struct.pack("<d", v))[0]


def _nice(rng, positive=False):
    v = rng.uniform(1.0, 2.0) * 2.0 ** rng.randint(-12, 12)
    return v if positive or rng.random() < 0.5 else -v


def _lane(rng, pattern, k):
    """(lane bytes, value) for one lane of a register or of memory."""
    if pattern.startswith("f32") or pattern == "cvt32":
        if pattern == "cvt32":
            if rng.random() < 0.15:
                return 4, rng.choice(_NAN32)
            return 4, _f32(rng.choice(_CVT) if rng.random() < 0.7 else _nice(rng) * 100.0)
        if pattern == "f32p":
            return 4, _f32(_nice(rng, positive=True))
        if pattern == "f32n":
            return 4, _f32(_nice(rng))
        if k == 3:
            return 4, _f32(rng.choice((0.0, -0.0, 1.0, -1.0, 0.5, 2.0, 3.0, 1e-3, _nice(rng))))
        if k == 4:
            return 4, _f32(rng.choice((math.inf, -math.inf, 3.4028234e38, 1e-45, 1e30, -1e-30, _nice(rng),
                                       _nice(rng))))
        if k == 5 and rng.random() < 0.3:
            return 4, rng.choice(_NAN32)
        return 4, _f32(_nice(rng))
    if pattern.startswith("f64") or pattern == "cvt64":
        if pattern == "cvt64":
            if rng.random() < 0.15:
                return 8, rng.choice(_NAN64)
            return 8, _f64(rng.choice(_CVT64) if rng.random() < 0.7 else _nice(rng) * 100.0)
        if k == 3:
            return 8, _f64(rng.choice((0.0, -0.0, 1.0, -1.0, 0.5, 2.0, 3.0, 1e-3, _nice(rng))))
        if k == 4:
            return 8, _f64(rng.choice((math.inf, -math.inf, 1.7976931348623157e308, 5e-324, 1e300, -1e-300,
                                       _nice(rng), _nice(rng))))
        if k == 5 and rng.random() < 0.3:
            return 8, rng.choice(_NAN64)
        return 8, _f64(_nice(rng))
    if k == 2:
        return 2, rng.choice(_EDGE16)
    if k == 3:
        return 1, rng.choice(_EDGE8)
    if k == 4:
        return 4, rng.choice(_EDGE32)
    return 8, rng.getrandbits(64)


def _blob(rng, pattern, k, size):
    out = bytearray()
    while len(out) < size:
        n, v = _lane(rng, pattern, k)
        out += v.to_bytes(n, "little")
    return bytes(out[:size])


def _alike(rng, a, b, lane):
    """b with most of its lanes replaced by a's, so compares see equal lanes."""
    out = bytearray(b)
    for i in range(0, len(a), lane):
        if rng.random() < 0.6:
            out[i:i + lane] = a[i:i + lane]
    return bytes(out)


def gen_state(asm, pattern, k):
    """Input k (0..N_VEC-1) of a case: a dict with mm (8 ints), xmm (8 16-byte values), gpr (4 ints), flags, mem."""
    rng = random.Random("%s|%d" % (asm, k))
    mm = [_blob(rng, pattern, k, 8) for _ in range(8)]
    xmm = [_blob(rng, pattern, k, 16) for _ in range(8)]
    mem = bytearray(_blob(rng, pattern, k, 64))
    gpr = [rng.choice(_EDGE32) if k == 2 else rng.getrandbits(32) for _ in range(4)]
    flags = rng.getrandbits(12) & FLAG_MASK
    lane = 8 if pattern.startswith("f64") else 4 if pattern.startswith("f32") else 2
    if k in (3, 5) or pattern.endswith("x"):
        # the operand pairs the cases use: (mm0, mm1), (mm2, [esi]), (xmm0, xmm1), (xmm2, [esi+16]) and the
        # scalar memory operands at [esi+4] and [esi+8]
        mm[1] = _alike(rng, mm[0], mm[1], lane)
        xmm[1] = _alike(rng, xmm[0], xmm[1], lane)
        mem[0:8] = _alike(rng, mm[2], bytes(mem[0:8]), lane)
        mem[16:32] = _alike(rng, xmm[2], bytes(mem[16:32]), lane)
        if rng.random() < 0.5:
            mem[4:8] = xmm[2][0:4]
            mem[8:16] = xmm[2][0:8]
    if pattern.startswith("shift"):
        bits = int(pattern[5:])
        cnt = (0, 1, bits // 2 + 1, bits - 1, bits, (1 << 40) + 3)[k].to_bytes(8, "little")
        mm[1] = cnt
        xmm[1] = cnt + xmm[1][8:]
        mem[0:8] = cnt
        mem[16:24] = cnt
    if pattern == "mxcsr":
        mem[0:4] = (0x1F80 | ((k & 3) << 13)).to_bytes(4, "little")
        fill = random.Random("mxcsr-values|%d" % k)
        xmm[1] = _blob(fill, "cvt32", k, 16)
        xmm[3] = b"".join(_f32(v).to_bytes(4, "little") for v in (0.5, 1.5, -2.5, 7.3))
        xmm[4] = _f64((2.5, -0.5, 1e6 + 0.5, -3.7, 0.5, 1.5)[k]).to_bytes(8, "little") + xmm[4][8:]
    return {"mm": [int.from_bytes(v, "little") for v in mm], "xmm": xmm, "gpr": gpr, "flags": flags,
            "mem": bytes(mem)}


def pack_state(s):
    x = []
    for v in s["xmm"]:
        x += [int.from_bytes(v[:8], "little"), int.from_bytes(v[8:], "little")]
    return STATE.pack(*s["mm"], *x, *s["gpr"], s["flags"], s["mem"])


def unpack_state(b):
    f = STATE.unpack(b)
    xmm = [f[8 + 2 * i].to_bytes(8, "little") + f[9 + 2 * i].to_bytes(8, "little") for i in range(8)]
    return {"mm": list(f[0:8]), "xmm": xmm, "gpr": list(f[24:28]), "flags": f[28] & FLAG_MASK, "mem": f[29]}


def delta(before, after):
    """The fields of `after` that differ from `before`, as the golden file stores them."""
    d = {}
    for i in range(8):
        if after["mm"][i] != before["mm"][i]:
            d["mm%d" % i] = "%016x" % after["mm"][i]
        if after["xmm"][i] != before["xmm"][i]:
            d["xmm%d" % i] = after["xmm"][i].hex()
    for i, name in enumerate(GPR):
        if after["gpr"][i] != before["gpr"][i]:
            d[name] = "%08x" % after["gpr"][i]
    if after["flags"] != before["flags"]:
        d["flags"] = "%03x" % after["flags"]
    if after["mem"] != before["mem"]:
        d["mem"] = after["mem"].hex()
    return d


def apply_delta(before, d):
    s = {"mm": list(before["mm"]), "xmm": list(before["xmm"]), "gpr": list(before["gpr"]),
         "flags": before["flags"], "mem": before["mem"]}
    for key, v in d.items():
        if key.startswith("xmm"):
            s["xmm"][int(key[3:])] = bytes.fromhex(v)
        elif key.startswith("mm"):
            s["mm"][int(key[2:])] = int(v, 16)
        elif key in GPR:
            s["gpr"][GPR.index(key)] = int(v, 16)
        elif key == "flags":
            s["flags"] = int(v, 16)
        elif key == "mem":
            s["mem"] = bytes.fromhex(v)
        else:
            raise ValueError("golden field %r" % key)
    return s


# ---------------------------------------------------------------- comparison

def _lane_ok(a, b, compare):
    if a == b:
        return True
    if compare == "exact":
        return False
    fmt = "<f" if len(a) == 4 else "<d"
    x, y = struct.unpack(fmt, a)[0], struct.unpack(fmt, b)[0]
    if compare.startswith("nan"):
        return x != x and y != y
    if x != x or y != y or math.isinf(x) or math.isinf(y):
        return False
    return abs(x - y) <= abs(y) * 2.0 ** -11


def _bytes_ok(a, b, compare):
    if a == b:
        return True
    if compare == "exact":
        return False
    n = 8 if compare.endswith("64") else 4
    return all(_lane_ok(a[i:i + n], b[i:i + n], compare) for i in range(0, len(a), n))


def mismatches(want, got, compare):
    """Field names where `got` is not `want` under the case's compare mode."""
    bad = []
    for i in range(8):
        if not _bytes_ok(got["mm"][i].to_bytes(8, "little"), want["mm"][i].to_bytes(8, "little"), compare):
            bad.append("mm%d: %016x, expected %016x" % (i, got["mm"][i], want["mm"][i]))
        if not _bytes_ok(got["xmm"][i], want["xmm"][i], compare):
            bad.append("xmm%d: %s, expected %s" % (i, got["xmm"][i].hex(), want["xmm"][i].hex()))
    for i, name in enumerate(GPR):
        if got["gpr"][i] != want["gpr"][i]:
            bad.append("%s: %08x, expected %08x" % (name, got["gpr"][i], want["gpr"][i]))
    if got["flags"] != want["flags"]:
        bad.append("flags: %03x, expected %03x" % (got["flags"], want["flags"]))
    if not _bytes_ok(got["mem"], want["mem"], compare):
        bad.append("mem: %s, expected %s" % (got["mem"].hex(), want["mem"].hex()))
    return bad


# ---------------------------------------------------------------- the 3DNow! reference

def _r32(v):
    """A Python float rounded to single precision (one rounding: 53 bits is enough for + - * / sqrt of singles)."""
    try:
        return struct.unpack("<f", struct.pack("<f", v))[0]
    except OverflowError:
        return math.copysign(math.inf, v)


def _fl(u):
    return [struct.unpack("<f", (u >> s & 0xFFFFFFFF).to_bytes(4, "little"))[0] for s in (0, 32)]


def _fu(f0, f1):
    return _f32(f0) | (_f32(f1) << 32)


def _du(d0, d1):
    return (d0 & 0xFFFFFFFF) | ((d1 & 0xFFFFFFFF) << 32)


def _div(a, b):
    if b != b or a != a:
        return math.nan
    if b == 0:
        return math.nan if a == 0 else math.copysign(math.inf, a) * math.copysign(1.0, b)
    return a / b


def _trunc_sat(v, lo, hi):
    if v != v:
        return 0
    if v <= lo:
        return lo
    if v >= hi:
        return hi
    return int(v)


def _s16(u, i):
    v = u >> (16 * i) & 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def _s32(u, i):
    v = u >> (32 * i) & 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def _m_lanes(fn):
    return lambda a, b: _fu(*[_r32(fn(x, y)) for x, y in zip(_fl(a), _fl(b))])


def _m_mask(fn):
    return lambda a, b: _du(*[0xFFFFFFFF if fn(x, y) else 0 for x, y in zip(_fl(a), _fl(b))])


def _m_rsqrt(a, b):
    x = _fl(b)[0]
    # two single-precision steps, as simd.h (and QEMU) compute it: the root rounded, then the reciprocal
    r = _f32(_r32(_div(1.0, _r32(math.sqrt(abs(x)))))) if x == x else 0x7FC00000
    r = (r & 0x7FFFFFFF) | (_f32(x) & 0x80000000)
    return _du(r, r)


def _m_bytes(fn):
    return lambda a, b: sum(fn(a >> 8 * i & 0xFF, b >> 8 * i & 0xFF) << 8 * i for i in range(8))


# mnemonic -> f(dst, src) -> dst, on the 64-bit register values
MODEL = {
    "pfadd": _m_lanes(lambda x, y: x + y),
    "pfsub": _m_lanes(lambda x, y: x - y),
    "pfsubr": _m_lanes(lambda x, y: y - x),
    "pfmul": _m_lanes(lambda x, y: x * y),
    "pfmin": lambda a, b: _du(*[(a if x < y else b) >> s & 0xFFFFFFFF
                                for x, y, s in zip(_fl(a), _fl(b), (0, 32))]),
    "pfmax": lambda a, b: _du(*[(a if x > y else b) >> s & 0xFFFFFFFF
                                for x, y, s in zip(_fl(a), _fl(b), (0, 32))]),
    "pfcmpeq": _m_mask(lambda x, y: x == y),
    "pfcmpge": _m_mask(lambda x, y: x >= y),
    "pfcmpgt": _m_mask(lambda x, y: x > y),
    "pfacc": lambda a, b: _fu(_r32(sum(_fl(a))), _r32(sum(_fl(b)))),
    "pfnacc": lambda a, b: _fu(_r32(_fl(a)[0] - _fl(a)[1]), _r32(_fl(b)[0] - _fl(b)[1])),
    "pfpnacc": lambda a, b: _fu(_r32(_fl(a)[0] - _fl(a)[1]), _r32(sum(_fl(b)))),
    "pfrcp": lambda a, b: _fu(*[_r32(_div(1.0, _fl(b)[0]))] * 2),
    "pfrsqrt": _m_rsqrt,
    "pfrcpit1": lambda a, b: b,
    "pfrsqit1": lambda a, b: b,
    "pfrcpit2": lambda a, b: b,
    "pf2id": lambda a, b: _du(*[_trunc_sat(x, -2 ** 31, 2 ** 31 - 1) for x in _fl(b)]),
    "pf2iw": lambda a, b: _du(*[_trunc_sat(x, -32768, 32767) for x in _fl(b)]),
    "pi2fd": lambda a, b: _fu(_r32(float(_s32(b, 0))), _r32(float(_s32(b, 1)))),
    "pi2fw": lambda a, b: _fu(float(_s16(b, 0)), float(_s16(b, 2))),
    "pswapd": lambda a, b: (b >> 32) | (b << 32 & 0xFFFFFFFF00000000),
    "pavgusb": _m_bytes(lambda x, y: (x + y + 1) >> 1),
    "pmulhrw": lambda a, b: sum((((_s16(a, i) * _s16(b, i) + 0x8000) >> 16) & 0xFFFF) << 16 * i
                                for i in range(4)),
    "femms": None, "prefetch": None, "prefetchw": None,
}


def is_model(asm):
    return asm.split()[0] in MODEL


def model_run(asm, state):
    """The state after a 3DNow! case (one instruction: `op mmD, mmS` or `op mmD, qword ptr [esi]`)."""
    m, _, rest = asm.partition(" ")
    fn = MODEL[m]
    out = {"mm": list(state["mm"]), "xmm": list(state["xmm"]), "gpr": list(state["gpr"]),
           "flags": state["flags"], "mem": state["mem"]}
    if fn is None:
        return out
    dst, src = [x.strip() for x in rest.split(",")]
    d = int(dst[2:])
    s = state["mm"][int(src[2:])] if src.startswith("mm") else int.from_bytes(state["mem"][0:8], "little")
    out["mm"][d] = fn(state["mm"][d], s)
    return out


# ---------------------------------------------------------------- building and running

class RawImage:
    """The cases' code as the translator's image: case i at CODE_BASE + i * CODE_STRIDE, followed by `ret`."""

    def __init__(self, codes):
        self.base = CODE_BASE
        self.iat, self.delay_stubs = {}, {}
        buf = bytearray(b"\xcc" * (CODE_STRIDE * len(codes)))
        for i, code in enumerate(codes):
            if len(code) + 1 > CODE_STRIDE:
                raise ValueError("case %d: %d bytes of code" % (i, len(code)))
            buf[i * CODE_STRIDE:i * CODE_STRIDE + len(code) + 1] = code + b"\xc3"
        self.buf = bytes(buf)

    def read(self, va, n):
        off = va - self.base
        if not 0 <= off < len(self.buf):
            raise ValueError("unmapped %08x" % va)
        return self.buf[off:off + n]

    def is_code(self, va):
        return self.base <= va < self.base + len(self.buf)


_DRIVER = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

typedef struct {
    uint64_t mm[8];
    uint64_t xmm[8][2];
    uint32_t gpr[4];
    uint32_t flags, pad[3];
    uint8_t mem[64];
} State;

void run_case(unsigned i, State *s);
extern const unsigned ncases;

int main(void)
{
    static State s __attribute__((aligned(16)));
    uint32_t idx;
    while (fread(&idx, 4, 1, stdin) == 1 && fread(&s, sizeof s, 1, stdin) == 1) {
        if (idx >= ncases) { fprintf(stderr, "case %u out of range\n", idx); return 2; }
        run_case(idx, &s);
        fwrite(&s, sizeof s, 1, stdout);
    }
    return 0;
}
"""

_LIFTED = r"""
#include "lift.h"
#include <stdio.h>
#include <stdlib.h>

typedef struct {
    uint64_t mm[8];
    uint64_t xmm[8][2];
    uint32_t gpr[4];
    uint32_t flags, pad[3];
    uint8_t mem[64];
} State;

uint64_t lift_xmm[16][2];
uint32_t lift_mxcsr;
uint32_t lift_eflags_sys;

void lift_unsupported(CPU *c, uint32_t va, const char *what)
{
    fprintf(stderr, "unsupported at %08x: %s\n", va, what);
    exit(3);
}
void lift_div_fault(CPU *c, uint32_t va) { exit(4); }
void lift_breakpoint(CPU *c, uint32_t va) { exit(4); }
void lift_call_ret(CPU *c, uint32_t t, uint32_t r) { exit(4); }
void lift_call(CPU *c, uint32_t t) { exit(4); }
void lift_jump(CPU *c, uint32_t t) { exit(4); }

#define GUEST_MEM 0x4000u
#define GUEST_SP 0x8000u

extern void (*const case_fn[])(CPU *);

void run_case(unsigned i, State *s)
{
    static uint8_t *mem;
    CPU c;
    if (!mem)
        mem = calloc(1, 0x10000);
    memset(&c, 0, sizeof c);
    c.mem = mem;
    c.cw = 0x27f;
    c.tag = 0xff;
    c.r[EAX] = s->gpr[0]; c.r[ECX] = s->gpr[1]; c.r[EDX] = s->gpr[2]; c.r[EBX] = s->gpr[3];
    c.r[ESI] = GUEST_MEM;
    c.r[ESP] = GUEST_SP;
    c.cf = s->flags & 1; c.pf = (s->flags >> 2) & 1; c.af = (s->flags >> 4) & 1;
    c.zf = (s->flags >> 6) & 1; c.sf = (s->flags >> 7) & 1; c.of = (s->flags >> 11) & 1;
    memcpy(c.mm, s->mm, sizeof c.mm);
    memcpy(lift_xmm, s->xmm, sizeof s->xmm);
    memcpy(mem + GUEST_MEM, s->mem, 64);
    lift_mxcsr = 0x1f80;
    case_fn[i](&c);
    if (c.r[ESP] != GUEST_SP + 4 || c.r[ESI] != GUEST_MEM) {
        fprintf(stderr, "case %u: esp or esi changed\n", i);
        exit(5);
    }
    s->gpr[0] = c.r[EAX]; s->gpr[1] = c.r[ECX]; s->gpr[2] = c.r[EDX]; s->gpr[3] = c.r[EBX];
    s->flags = (uint32_t)(c.cf | (c.pf << 2) | (c.af << 4) | (c.zf << 6) | (c.sf << 7) | (c.of << 11));
    memcpy(s->mm, c.mm, sizeof c.mm);
    memcpy(s->xmm, lift_xmm, sizeof s->xmm);
    memcpy(s->mem, mem + GUEST_MEM, 64);
}
"""

_NATIVE_HEAD = r"""
    .text
    .macro LOAD
    pushq %rbx
    movq %rdi, %r8
    movq 0(%r8), %mm0
    movq 8(%r8), %mm1
    movq 16(%r8), %mm2
    movq 24(%r8), %mm3
    movq 32(%r8), %mm4
    movq 40(%r8), %mm5
    movq 48(%r8), %mm6
    movq 56(%r8), %mm7
    movdqu 64(%r8), %xmm0
    movdqu 80(%r8), %xmm1
    movdqu 96(%r8), %xmm2
    movdqu 112(%r8), %xmm3
    movdqu 128(%r8), %xmm4
    movdqu 144(%r8), %xmm5
    movdqu 160(%r8), %xmm6
    movdqu 176(%r8), %xmm7
    leaq 224(%r8), %rsi
    movl 192(%r8), %eax
    movl 196(%r8), %ecx
    movl 200(%r8), %edx
    movl 204(%r8), %ebx
    movl 208(%r8), %r9d
    orl $0x202, %r9d
    pushq %r9
    popfq
    .endm
    .macro SAVE
    pushfq
    popq %r9
    movl %r9d, 208(%r8)
    movl %eax, 192(%r8)
    movl %ecx, 196(%r8)
    movl %edx, 200(%r8)
    movl %ebx, 204(%r8)
    movq %mm0, 0(%r8)
    movq %mm1, 8(%r8)
    movq %mm2, 16(%r8)
    movq %mm3, 24(%r8)
    movq %mm4, 32(%r8)
    movq %mm5, 40(%r8)
    movq %mm6, 48(%r8)
    movq %mm7, 56(%r8)
    movdqu %xmm0, 64(%r8)
    movdqu %xmm1, 80(%r8)
    movdqu %xmm2, 96(%r8)
    movdqu %xmm3, 112(%r8)
    movdqu %xmm4, 128(%r8)
    movdqu %xmm5, 144(%r8)
    movdqu %xmm6, 160(%r8)
    movdqu %xmm7, 176(%r8)
    emms
    ldmxcsr mxcsr_default(%rip)
    popq %rbx
    ret
    .endm
"""

CFLAGS = ["-O2", "-std=gnu11", "-Wall", "-Wno-unused-label", "-Wno-unused-variable", "-Wno-unused-function",
          "-Wno-unused-parameter", "-I", os.path.join(LIFT, "runtime")]


def _run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, **kw)
    if r.returncode:
        raise RuntimeError("%s failed (%d):\n%s" % (" ".join(cmd[:3]), r.returncode,
                                                    r.stderr.decode(errors="replace")[-4000:]))
    return r.stdout


def assemble(asms, tmp):
    """Machine code of each case (32-bit), with clang's assembler."""
    lines = [".intel_syntax noprefix", ".text"]
    for i, asm in enumerate(asms):
        lines.append("c%d:" % i)
        lines += ["    " + part.strip() for part in asm.split(";")]
    lines.append("c%d:" % len(asms))
    lines.append(".data")
    lines += [".long c%d - c%d" % (i + 1, i) for i in range(len(asms))]
    src, obj = os.path.join(tmp, "cases.s"), os.path.join(tmp, "cases.o")
    with open(src, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    _run([CLANG, "-m32", "-c", src, "-o", obj])
    objcopy = shutil.which("llvm-objcopy") or shutil.which("objcopy")
    text, data = os.path.join(tmp, "text.bin"), os.path.join(tmp, "data.bin")
    _run([objcopy, "-O", "binary", "-j", ".text", obj, text])
    _run([objcopy, "-O", "binary", "-j", ".data", obj, data])
    code, sizes = open(text, "rb").read(), open(data, "rb").read()
    out, off = [], 0
    for i in range(len(asms)):
        n = struct.unpack_from("<I", sizes, 4 * i)[0]
        out.append(code[off:off + n])
        off += n
    return out


def lift_cases(codes):
    """The C of every case, lifted as one set, and the lift results."""
    import x86c
    image = RawImage(codes)
    entries = [CODE_BASE + i * CODE_STRIDE for i in range(len(codes))]
    known = frozenset(entries)
    return [x86c.lift_function(image, va, known) for va in entries]


def build_lifted(codes, tmp):
    """Compile the lifted cases with the test's small runtime; returns the executable."""
    results = lift_cases(codes)
    bad = [(i, r.unsupported) for i, r in enumerate(results) if not r.ok]
    if bad:
        raise RuntimeError("not lifted: %s" % "; ".join("case %d: %s" % (i, u[0][1]) for i, u in bad[:20]))
    src = os.path.join(tmp, "lifted.c")
    with open(src, "w") as fh:
        fh.write(_LIFTED)
        for r in results:
            fh.write(r.c.replace('#include "lift.h"', ""))
        fh.write("void (*const case_fn[])(CPU *) = {\n")
        fh.write("".join("    %s,\n" % r.name for r in results))
        fh.write("};\nconst unsigned ncases = %du;\n" % len(results))
    drv = os.path.join(tmp, "driver.c")
    with open(drv, "w") as fh:
        fh.write(_DRIVER)
    exe = os.path.join(tmp, "lifted")
    _run([CLANG, *CFLAGS, src, drv, "-o", exe, "-lm"])
    return exe


def can_run_native():
    return platform.machine().lower() in ("x86_64", "amd64") and CLANG is not None


def build_native(codes, tmp):
    """The cases as native x86-64 code: the 32-bit encodings used here mean the same in 64-bit mode ([esi] is
    [rsi], which points at the state's memory block)."""
    lines = [_NATIVE_HEAD]
    for i, code in enumerate(codes):
        lines.append("nat_%d:" % i)
        lines.append("    LOAD")
        lines.append("    .byte " + ", ".join("0x%02x" % b for b in code))
        lines.append("    SAVE")
    lines.append("    .data")
    lines.append("mxcsr_default: .long 0x1f80")
    lines.append("    .globl nat_table")
    lines.append("nat_table:")
    lines += ["    .quad nat_%d" % i for i in range(len(codes))]
    lines.append('    .section .note.GNU-stack,"",@progbits' if sys.platform.startswith("linux") else "")
    src = os.path.join(tmp, "native.s")
    with open(src, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    glue = os.path.join(tmp, "native_glue.c")
    with open(glue, "w") as fh:
        fh.write("typedef struct State State;\nextern void (*nat_table[])(State *);\n"
                 "const unsigned ncases = %du;\n"
                 "void run_case(unsigned i, State *s) { nat_table[i](s); }\n" % len(codes))
    drv = os.path.join(tmp, "driver.c")
    with open(drv, "w") as fh:
        fh.write(_DRIVER)
    exe = os.path.join(tmp, "native")
    _run([CLANG, "-O1", src, glue, drv, "-o", exe])
    return exe


def run(exe, jobs):
    """jobs: [(case index, state)] -> the states after."""
    data = b"".join(struct.pack("<I", i) + pack_state(s) for i, s in jobs)
    out = _run([exe], input=data)
    if len(out) != STATE.size * len(jobs):
        raise RuntimeError("%s: %d bytes for %d jobs" % (exe, len(out), len(jobs)))
    return [unpack_state(out[i * STATE.size:(i + 1) * STATE.size]) for i in range(len(jobs))]


def all_jobs(cases):
    """Every (case index, input) pair, in order."""
    return [(i, gen_state(asm, pattern, k)) for i, (asm, pattern, _) in enumerate(cases) for k in range(N_VEC)]


def load_golden():
    with open(GOLDEN) as fh:
        return json.load(fh)


def golden_jobs(golden):
    """[(case index, input state, expected state, case)] from the golden file."""
    out = []
    for i, case in enumerate(golden["cases"]):
        for k, d in enumerate(case["out"]):
            before = gen_state(case["asm"], case["pattern"], k)
            out.append((i, before, apply_delta(before, d), case))
    return out


def regen():
    """Rebuild the golden file: assemble, run natively (the model for 3DNow!), record the changes."""
    if not can_run_native():
        raise SystemExit("--regen needs an x86-64 host with clang")
    with tempfile.TemporaryDirectory() as tmp:
        asms = [c[0] for c in CASES]
        codes = assemble(asms, tmp)
        cpu = [i for i, c in enumerate(CASES) if not is_model(c[0])]
        exe = build_native([codes[i] for i in cpu], tmp)
        jobs = [(n, gen_state(CASES[i][0], CASES[i][1], k)) for n, i in enumerate(cpu) for k in range(N_VEC)]
        after = iter(run(exe, jobs))
        cases = []
        for i, (asm, pattern, compare) in enumerate(CASES):
            outs = []
            for k in range(N_VEC):
                before = gen_state(asm, pattern, k)
                got = model_run(asm, before) if is_model(asm) else next(after)
                outs.append(delta(before, got))
            cases.append({"asm": asm, "code": codes[i].hex(), "pattern": pattern, "compare": compare,
                          "oracle": "model" if is_model(asm) else "cpu", "out": outs})
    os.makedirs(os.path.dirname(GOLDEN), exist_ok=True)
    with open(GOLDEN, "w") as fh:
        fh.write('{"note": "Generated by tests/simd_harness.py --regen. cpu: recorded from a real x86 CPU; '
                 'model: the 3DNow! reference in the harness. out: per input, the state the code changed.",\n')
        fh.write(' "cases": [\n')
        fh.write(",\n".join("  " + json.dumps(c, separators=(",", ":")) for c in cases))
        fh.write("\n ]}\n")
    print("wrote %s: %d cases, %d inputs each" % (os.path.relpath(GOLDEN, ROOT), len(cases), N_VEC))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--regen", action="store_true", help="rebuild tests/golden/simd.json (x86-64 host)")
    ap.add_argument("--list", action="store_true", help="print the cases")
    a = ap.parse_args(argv)
    if a.list:
        for asm, pattern, compare in CASES:
            print("%-52s %-8s %s" % (asm, pattern, compare))
        return 0
    if a.regen:
        regen()
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
