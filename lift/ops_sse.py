"""Minimal SSE/SSE2 support for the MSVC 7.1 CRT.

The Max Payne 2 game modules are x87-only, but a handful of `msvcr71` start-up/exception
helpers use XMM registers (`movapd`, `unpcklpd`, `stmxcsr`).  The CPU struct has no XMM state
(the game never needs it), so the registers live in `lift_xmm`, a process-global 16 x 128-bit
array in the runtime.  The host is single-threaded at this stage, which is enough for the CRT.

Handlers cover the forms actually found in `msvcr71`; anything else is rejected and drops the
function, as before.  The 128-bit values are two little-endian 64-bit halves.
"""
import re

from capstone.x86 import X86_OP_MEM, X86_OP_REG

from x86c import Reject, _MD, ea, handler

_XMM = re.compile(r"xmm(\d+)$")


def _xmm(op):
    if op.type != X86_OP_REG:
        return None
    m = _XMM.match(_MD.reg_name(op.reg))
    return int(m.group(1)) if m else None


def _check(op, what):
    if _xmm(op) is None and op.type != X86_OP_MEM:
        raise Reject("%s: expected xmm or m128" % what)
    return op


def _src(op, out):
    """C statements loading op into a pair of uint64_t locals (x0, x1)."""
    r = _xmm(op)
    if r is not None:
        out.append("uint64_t x0 = lift_xmm[%d][0], x1 = lift_xmm[%d][1];" % (r, r))
    else:
        a = ea(op)
        out.append("uint64_t x0 = rd64(c, %s), x1 = rd64(c, %s + 8);" % (a, a))


def _dst(op, x0="x0", x1="x1"):
    r = _xmm(op)
    if r is not None:
        return ["lift_xmm[%d][0] = %s; lift_xmm[%d][1] = %s;" % (r, x0, r, x1)]
    a = ea(op)
    return ["wr64(c, %s, %s); wr64(c, %s + 8, %s);" % (a, x0, a, x1)]


@handler("movapd", "movaps", "movdqa", "movdqu", "movups", "movupd")
def h_mov128(ctx, ins):
    if len(ins.operands) != 2:
        raise Reject("mov128: need two operands")
    dst, src = ins.operands
    _check(dst, "mov128 dst")
    _check(src, "mov128 src")
    if _xmm(dst) is None and _xmm(src) is None:
        raise Reject("mov128: both operands in memory")
    out = ["{"]
    _src(src, out)
    out += _dst(dst)
    out.append("}")
    return out


@handler("movsd")
def h_movsd(ctx, ins):
    if len(ins.operands) != 2:
        raise Reject("movsd: need two operands")
    dst, src = ins.operands
    _check(dst, "movsd dst")
    _check(src, "movsd src")
    dr, sr = _xmm(dst), _xmm(src)
    if dr is not None and sr is not None:
        return ["lift_xmm[%d][0] = lift_xmm[%d][0];" % (dr, sr)]   # high half unchanged
    if dr is not None:
        return ["lift_xmm[%d][0] = rd64(c, %s);" % (dr, ea(src))]
    if sr is not None:
        return ["wr64(c, %s, lift_xmm[%d][0]);" % (ea(dst), sr)]
    raise Reject("movsd: both operands in memory")


@handler("movss")
def h_movss(ctx, ins):
    if len(ins.operands) != 2:
        raise Reject("movss: need two operands")
    dst, src = ins.operands
    _check(dst, "movss dst")
    _check(src, "movss src")
    dr, sr = _xmm(dst), _xmm(src)
    if dr is not None and sr is not None:
        return ["lift_xmm[%d][0] = (lift_xmm[%d][0] & 0xffffffff00000000ull) | "
                "(lift_xmm[%d][0] & 0xffffffffull);" % (dr, dr, sr)]
    if dr is not None:
        return ["lift_xmm[%d][0] = (lift_xmm[%d][0] & 0xffffffff00000000ull) | "
                "(uint64_t)rd32(c, %s);" % (dr, dr, ea(src))]
    if sr is not None:
        return ["wr32(c, %s, (uint32_t)lift_xmm[%d][0]);" % (ea(dst), sr)]
    raise Reject("movss: both operands in memory")


@handler("unpcklpd")
def h_unpcklpd(ctx, ins):
    dst, src = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is None or sr is None:
        raise Reject("unpcklpd: register forms only")
    return ["{ uint64_t d0 = lift_xmm[%d][0], s0 = lift_xmm[%d][0]; "
            "lift_xmm[%d][0] = d0; lift_xmm[%d][1] = s0; }" % (dr, sr, dr, dr)]


@handler("unpckhpd")
def h_unpckhpd(ctx, ins):
    dst, src = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is None or sr is None:
        raise Reject("unpckhpd: register forms only")
    return ["{ uint64_t d1 = lift_xmm[%d][1], s1 = lift_xmm[%d][1]; "
            "lift_xmm[%d][0] = d1; lift_xmm[%d][1] = s1; }" % (dr, sr, dr, dr)]


@handler("unpcklps")
def h_unpcklps(ctx, ins):
    dst, src = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is None or sr is None:
        raise Reject("unpcklps: register forms only")
    return ["{ uint64_t d = lift_xmm[%d][0], s = lift_xmm[%d][0]; "
            "lift_xmm[%d][0] = (d & 0xffffffffull) | ((s & 0xffffffffull) << 32); "
            "lift_xmm[%d][1] = (d >> 32) | ((s >> 32) << 32); }" % (dr, sr, dr, dr)]


@handler("unpckhps")
def h_unpckhps(ctx, ins):
    dst, src = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is None or sr is None:
        raise Reject("unpckhps: register forms only")
    return ["{ uint64_t d0 = lift_xmm[%d][0], d1 = lift_xmm[%d][1], s0 = lift_xmm[%d][0], "
            "s1 = lift_xmm[%d][1]; lift_xmm[%d][0] = (d0 >> 32) | (s0 & 0xffffffff00000000ull); "
            "lift_xmm[%d][1] = (d1 >> 32) | (s1 & 0xffffffff00000000ull); }" % (dr, dr, sr, sr, dr, dr)]


@handler("xorps", "xorpd", "pxor")
def h_xor128(ctx, ins):
    dst, src = ins.operands
    _check(dst, "xor128 dst")
    _check(src, "xor128 src")
    if _xmm(dst) is None:
        raise Reject("xor128: memory destination")
    # XOR of a register with itself is the common zeroing idiom; otherwise it is not modelled.
    if _xmm(src) != _xmm(dst):
        raise Reject("xor128: only the zeroing form (dst == src) is modelled")
    return ["lift_xmm[%d][0] = 0; lift_xmm[%d][1] = 0;" % (_xmm(dst), _xmm(dst))]


@handler("stmxcsr")
def h_stmxcsr(ctx, ins):
    op = ins.operands[0]
    if op.type != X86_OP_MEM:
        raise Reject("stmxcsr: memory operand required")
    return ["wr32(c, %s, 0x1f80u);" % ea(op)]


@handler("ldmxcsr")
def h_ldmxcsr(ctx, ins):
    op = ins.operands[0]
    if op.type != X86_OP_MEM:
        raise Reject("ldmxcsr: memory operand required")
    return ["(void)rd32(c, %s);" % ea(op)]
