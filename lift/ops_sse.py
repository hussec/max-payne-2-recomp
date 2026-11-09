"""Minimal SSE/SSE2 support for the MSVC 7.1 CRT.

The Max Payne 2 game modules are x87-only, but a handful of `msvcr71` start-up/exception
helpers use XMM registers (`movapd`, `unpcklpd`, `stmxcsr`).  The CPU struct has no XMM state
(the game never needs it), so the registers live in `lift_xmm`, a process-global 16 x 128-bit
array in the runtime.  The host is single-threaded at this stage, which is enough for the CRT.

Handlers cover the forms actually found in `msvcr71`; anything else is rejected and drops the
function, as before.  The 128-bit values are two little-endian 64-bit halves.
"""
import re

from capstone.x86 import X86_OP_IMM, X86_OP_MEM, X86_OP_REG

from x86c import Reject, _MD, ea, get, handler, put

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


# ---------------------------------------------------------------- integer/float lanes

def _xmm_or_mem(op, out, name="v"):
    r = _xmm(op)
    if r is not None:
        out.append("uint64_t %s0 = lift_xmm[%d][0], %s1 = lift_xmm[%d][1];" % (name, r, name, r))
    else:
        a = ea(op)
        out.append("uint64_t %s0 = rd64(c, %s), %s1 = rd64(c, %s + 8);" % (name, a, name, a))
    return name


def _store128(dst, x0, x1):
    return _dst(dst, x0, x1)


@handler("movd")
def h_movd(ctx, ins):
    dst, src = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is not None and sr is None:
        if src.type == X86_OP_MEM:
            return ["lift_xmm[%d][0] = rd32(c, %s); lift_xmm[%d][1] = 0;" % (dr, ea(src), dr)]
        return ["lift_xmm[%d][0] = %s; lift_xmm[%d][1] = 0;" % (dr, get(src, 4), dr)]
    if dr is None and sr is not None:
        if dst.type == X86_OP_MEM:
            return ["wr32(c, %s, (uint32_t)lift_xmm[%d][0]);" % (ea(dst), sr)]
        return [put(dst, 4, "(uint32_t)lift_xmm[%d][0]" % sr)]
    raise Reject("movd: need one xmm and one r/m32")


@handler("movq_sse")
def h_movq64(ctx, ins):   # not a real mnemonic: ops_misc owns the MMX movq
    dst, src = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is not None and sr is None:
        if src.type == X86_OP_MEM:
            return ["lift_xmm[%d][0] = rd64(c, %s); lift_xmm[%d][1] = 0;" % (dr, ea(src), dr)]
        return ["lift_xmm[%d][0] = %s; lift_xmm[%d][1] = 0;" % (dr, get(src, 8), dr)]
    if dr is None and sr is not None:
        if dst.type == X86_OP_MEM:
            return ["wr64(c, %s, lift_xmm[%d][0]);" % (ea(dst), sr)]
        return [put(dst, 8, "lift_xmm[%d][0]" % sr)]
    raise Reject("movq: need one xmm and one r/m64")


@handler("movlps", "movlpd")
def h_movlps(ctx, ins):
    dst, src = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is not None:
        if src.type != X86_OP_MEM:
            raise Reject("movlps: memory source required")
        return ["lift_xmm[%d][0] = rd64(c, %s);" % (dr, ea(src))]
    if sr is not None:
        if dst.type != X86_OP_MEM:
            raise Reject("movlps: memory destination required")
        return ["wr64(c, %s, lift_xmm[%d][0]);" % (ea(dst), sr)]
    raise Reject("movlps: one xmm operand required")


@handler("movhps", "movhpd")
def h_movhps(ctx, ins):
    dst, src = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is not None:
        if src.type != X86_OP_MEM:
            raise Reject("movhps: memory source required")
        return ["lift_xmm[%d][1] = rd64(c, %s);" % (dr, ea(src))]
    if sr is not None:
        if dst.type != X86_OP_MEM:
            raise Reject("movhps: memory destination required")
        return ["wr64(c, %s, lift_xmm[%d][1]);" % (ea(dst), sr)]
    raise Reject("movhps: one xmm operand required")


@handler("movhlps")
def h_movhlps(ctx, ins):
    dst, src = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is None or sr is None:
        raise Reject("movhlps: xmm registers only")
    return ["lift_xmm[%d][0] = lift_xmm[%d][1];" % (dr, sr)]


@handler("movlhps")
def h_movlhps(ctx, ins):
    dst, src = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is None or sr is None:
        raise Reject("movlhps: xmm registers only")
    return ["lift_xmm[%d][1] = lift_xmm[%d][0];" % (dr, sr)]


def _lane_op(ctx, ins, op, count, width, ctype):
    """Emit dst[i] = dst[i] <op> src[i] for `count` lanes of `width` bytes."""
    dst, src = ins.operands
    if _xmm(dst) is None:
        raise Reject("%s: memory destination" % op)
    dr = _xmm(dst)
    if src.type == X86_OP_MEM:
        s = ea(src)
        src_read = "rd%d(c, %s + %d)" % (width * 8, s, 0)
    else:
        sr = _xmm(src)
        src_read = None
    out = ["{"]
    if src_read is not None:
        out.append("uint64_t s0 = rd64(c, %s), s1 = rd64(c, %s + 8);" % (ea(src), ea(src)))
        s0, s1 = "s0", "s1"
    else:
        s0, s1 = "lift_xmm[%d][0]" % sr, "lift_xmm[%d][1]" % sr
    out.append("uint64_t d0 = lift_xmm[%d][0], d1 = lift_xmm[%d][1];" % (dr, dr))
    # two 64-bit halves, each `8 // width` lanes
    per = 8 // width
    ts = {1: "uint8_t", 2: "uint16_t", 4: "float" if ctype == "float" else "uint32_t",
          8: "double"}[width]
    sym = {"add": "+", "sub": "-", "mul": "*", "div": "/"}.get(op)
    for half, (d, s) in enumerate((("d0", s0), ("d1", s1))):
        for i in range(per):
            if sym:
                expr = "x.v[%d] %s y.v[%d]" % (i, sym, i)
            elif op == "min":
                expr = "x.v[%d] < y.v[%d] ? x.v[%d] : y.v[%d]" % (i, i, i, i)
            elif op == "max":
                expr = "x.v[%d] > y.v[%d] ? x.v[%d] : y.v[%d]" % (i, i, i, i)
            else:
                raise Reject("lane op %s" % op)
            out.append("{ union { uint64_t u; %s v[%d]; } x, y; x.u = %s; y.u = %s; "
                       "x.v[%d] = %s; lift_xmm[%d][%d] = x.u; }" %
                       (ts, per, d, s, i, expr, dr, half))
    out.append("}")
    return out


@handler("addps", "subps", "mulps", "divps", "minps", "maxps")
def h_ps(ctx, ins):
    return _lane_op(ctx, ins, ins.mnemonic[:-2], 4, 4, "float")


@handler("addpd", "subpd", "mulpd", "divpd", "minpd", "maxpd")
def h_pd(ctx, ins):
    return _lane_op(ctx, ins, ins.mnemonic[:-2], 2, 8, "double")


@handler("addss", "subss", "mulss", "divss", "minss", "maxss")
def h_ss(ctx, ins):
    dst, src = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is None:
        raise Reject("ss: xmm destination required")
    if sr is not None:
        sx = "(float)lift_xmm[%d][0]" % sr
    elif src.type == X86_OP_MEM:
        sx = "(float)rd32(c, %s)" % ea(src)
    else:
        raise Reject("ss: bad source")
    op = ins.mnemonic[:-2]
    sym = {"add": "+", "sub": "-", "mul": "*", "div": "/"}.get(op)
    if sym:
        expr = "x.f[0] %s y.f[0]" % sym
    elif op == "min":
        expr = "x.f[0] < y.f[0] ? x.f[0] : y.f[0]"
    elif op == "max":
        expr = "x.f[0] > y.f[0] ? x.f[0] : y.f[0]"
    else:
        raise Reject("scalar op %s" % op)
    return ["{ union { uint64_t u; float f[2]; } x, y; x.u = lift_xmm[%d][0]; y.f[0] = %s; "
            "x.f[0] = %s; lift_xmm[%d][0] = x.u; }" % (dr, sx, expr, dr)]


_BITOP = {"andps": "&", "andpd": "&", "orps": "|", "orpd": "|", "xorps": "^", "xorpd": "^",
          "andnps": "& ~", "andnpd": "& ~"}


@handler("andps", "andpd", "orps", "orpd", "andnps", "andnpd", "xorps", "xorpd")
def h_bit128(ctx, ins):
    dst, src = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is None:
        raise Reject("bitwise128: xmm destination required")
    if sr is None:
        if src.type != X86_OP_MEM:
            raise Reject("bitwise128: bad source")
        b = ea(src)
        return ["lift_xmm[%d][0] = lift_xmm[%d][0] %s rd64(c, %s); "
                "lift_xmm[%d][1] = lift_xmm[%d][1] %s rd64(c, %s + 8);" %
                (dr, dr, _BITOP[ins.mnemonic], b, dr, dr, _BITOP[ins.mnemonic], b)]
    return ["lift_xmm[%d][0] = lift_xmm[%d][0] %s lift_xmm[%d][0]; "
            "lift_xmm[%d][1] = lift_xmm[%d][1] %s lift_xmm[%d][1];" %
            (dr, dr, _BITOP[ins.mnemonic], sr, dr, dr, _BITOP[ins.mnemonic], sr)]


@handler("shufps", "shufpd")
def h_shuf(ctx, ins):
    dst, src, imm = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is None or sr is None:
        raise Reject("shuf: xmm registers only")
    if imm.type != X86_OP_IMM:
        raise Reject("shuf: immediate required")
    n = imm.imm & 0xff
    if ins.mnemonic == "shufps":
        lanes = [n & 3, (n >> 2) & 3, ((n >> 4) & 3) + 4, ((n >> 6) & 3) + 4]
        return ["{ uint32_t a[4], b[4], r[4]; memcpy(a, &lift_xmm[%d][0], 16); "
                "memcpy(b, &lift_xmm[%d][0], 16); "
                "r[0] = a[%d]; r[1] = a[%d]; r[2] = b[%d]; r[3] = b[%d]; "
                "memcpy(&lift_xmm[%d][0], r, 16); }" %
                (dr, sr, lanes[0], lanes[1], lanes[2] - 4, lanes[3] - 4, dr)]
    return ["{ uint32_t a[4], b[4], r[4]; memcpy(a, &lift_xmm[%d][0], 16); "
            "memcpy(b, &lift_xmm[%d][0], 16); "
            "r[0] = a[%d]; r[1] = a[%d]; r[2] = b[%d]; r[3] = b[%d]; "
            "memcpy(&lift_xmm[%d][0], r, 16); }" %
            (dr, sr, n & 1, n & 1, ((n >> 1) & 1), ((n >> 1) & 1), dr)]


@handler("punpcklbw", "punpckldq", "punpckhdq")
def h_punpck(ctx, ins):
    dst, src = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is None or sr is None:
        raise Reject("punpck: xmm registers only")
    if ins.mnemonic == "punpcklbw":
        return ["{ uint8_t a[16], b[16], r[16]; memcpy(a, &lift_xmm[%d][0], 16); "
                "memcpy(b, &lift_xmm[%d][0], 16); "
                "for (int i = 0; i < 8; i++) { r[2*i] = a[i]; r[2*i+1] = b[i]; } "
                "memcpy(&lift_xmm[%d][0], r, 16); }" % (dr, sr, dr)]
    off = 0 if ins.mnemonic == "punpckldq" else 8
    return ["{ uint32_t a[4], b[4], r[4]; memcpy(a, &lift_xmm[%d][0], 16); "
            "memcpy(b, &lift_xmm[%d][0], 16); r[0] = a[%d]; r[1] = b[%d]; "
            "r[2] = a[%d]; r[3] = b[%d]; memcpy(&lift_xmm[%d][0], r, 16); }" %
            (dr, sr, off // 4, off // 4, off // 4 + 1, off // 4 + 1, dr)]


@handler("pand", "por", "pandn")
def h_pand(ctx, ins):
    dst, src = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is None or sr is None:
        raise Reject("pand/por: xmm registers only")
    op = {"pand": "&", "por": "|", "pandn": "& ~"}[ins.mnemonic]
    return ["lift_xmm[%d][0] = lift_xmm[%d][0] %s lift_xmm[%d][0]; "
            "lift_xmm[%d][1] = lift_xmm[%d][1] %s lift_xmm[%d][1];" %
            (dr, dr, op, sr, dr, dr, op, sr)]


@handler("pmullw")
def h_pmullw(ctx, ins):
    dst, src = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is None or sr is None:
        raise Reject("pmullw: xmm registers only")
    return ["{ uint16_t a[8], b[8]; memcpy(a, &lift_xmm[%d][0], 16); "
            "memcpy(b, &lift_xmm[%d][0], 16); for (int i = 0; i < 8; i++) a[i] = (uint16_t)(a[i] * b[i]); "
            "memcpy(&lift_xmm[%d][0], a, 16); }" % (dr, sr, dr)]


# ---------------------------------------------------------------- 3DNow! (MMX registers)

def _mm(op):
    if op.type != X86_OP_REG:
        return None
    m = re.match(r"mm(\d+)$", _MD.reg_name(op.reg))
    return int(m.group(1)) if m else None


@handler("femms")
def h_femms(ctx, ins):
    return ["c->tag = 0xffu;"]


@handler("pfmul", "pfadd", "pfsub")
def h_pf(ctx, ins):
    dst, src = ins.operands
    dm, sm = _mm(dst), _mm(src)
    if dm is None or sm is None:
        raise Reject("pf*: mm registers only")
    op = {"pfmul": "*", "pfadd": "+", "pfsub": "-"}[ins.mnemonic]
    return ["{ union { uint64_t u; float f[2]; } a, b; a.u = c->mm[%d]; b.u = c->mm[%d]; "
            "a.f[0] = a.f[0] %s b.f[0]; a.f[1] = a.f[1] %s b.f[1]; c->mm[%d] = a.u; "
            "c->mmx_dirty |= 0x%xu; }" % (dm, sm, op, op, dm, 1 << dm)]


@handler("pswapd")
def h_pswapd(ctx, ins):
    dst, src = ins.operands
    dm, sm = _mm(dst), _mm(src)
    if dm is None or sm is None:
        raise Reject("pswapd: mm registers only")
    return ["{ uint32_t x[2]; memcpy(x, &c->mm[%d], 8); uint32_t t = x[0]; x[0] = x[1]; x[1] = t; "
            "memcpy(&c->mm[%d], x, 8); c->mmx_dirty |= 0x%xu; }" % (sm, dm, 1 << dm)]


@handler("rcpps", "rsqrtps")
def h_rcp(ctx, ins):
    dst, src = ins.operands
    dr = _xmm(dst)
    if dr is None:
        raise Reject("%s: xmm destination required" % ins.mnemonic)
    if _xmm(src) is not None:
        s0, s1 = "lift_xmm[%d][0]" % _xmm(src), "lift_xmm[%d][1]" % _xmm(src)
    elif src.type == X86_OP_MEM:
        a = ea(src)
        s0, s1 = "rd64(c, %s)" % a, "rd64(c, %s + 8)" % a
    else:
        raise Reject("%s: bad source" % ins.mnemonic)
    op = "1.0f / x" if ins.mnemonic == "rcpps" else "1.0f / sqrtf(x)"
    return ["{ float f[4]; for (int i = 0; i < 4; i++) { union { uint64_t u; float v[2]; } a, b; "
            "a.u = %s; b.u = %s; float x = i < 2 ? a.v[i] : b.v[i & 1]; f[i] = %s; } "
            "memcpy(&lift_xmm[%d][0], f, 16); }" % (s0, s1, op, dr)]


# ---------------------------------------------------------------- MMX integer lanes (binkw32)

# binkw32's colour converters are MMX code: movd/movq, paddw/paddsw/psubusw, pmullw/pmulhw,
# por/pxor, the shifts and punpck*.  CPU.mm (cpu.h) holds the eight 64-bit registers; every MMX
# instruction leaves TOP = 0 with all x87 tags valid, as the hardware does, so the helpers below end
# with MMX_TOUCH.  A handler is looked up by mnemonic, so the MMX forms are dispatched inside the
# handlers that already own the mnemonic (movd, pxor, por, punpck*, pmullw).
_MM = re.compile(r"mm(\d+)$")

MMX_TOUCH = "c->top = 0; c->tag = 0;"

_MM_UNION = "union { uint64_t u; uint8_t b[8]; uint16_t w[4]; uint32_t d[2]; } a, b;"


def _mm(op):
    if op.type != X86_OP_REG:
        return None
    m = _MM.match(_MD.reg_name(op.reg))
    return int(m.group(1)) if m else None


def _mm_dst(op, what):
    d = _mm(op)
    if d is None:
        raise Reject("%s: MMX destination required" % what)
    return d


def _mm_src(op, out, name="s"):
    """Declare `uint64_t <name>` = the mm register or m64 operand."""
    r = _mm(op)
    if r is not None:
        out.append("uint64_t %s = c->mm[%d];" % (name, r))
    elif op.type == X86_OP_MEM:
        out.append("uint64_t %s = rd64(c, %s);" % (name, ea(op)))
    else:
        raise Reject("MMX source must be an mm register or m64")


def _mm_begin(ins, what):
    """A block of statements with a = dst (the result), b = src, both as the MMX union."""
    if len(ins.operands) != 2:
        raise Reject("%s: two operands" % what)
    d = _mm_dst(ins.operands[0], what)
    out = ["{"]
    _mm_src(ins.operands[1], out)
    out.append(_MM_UNION)
    out.append("a.u = c->mm[%d]; b.u = s;" % d)
    return d, out


def _mm_end(d, out, body):
    out += body
    out.append("c->mm[%d] = a.u;" % d)
    out.append(MMX_TOUCH)
    out.append("}")
    return out


def _mm16(ins, what, body):
    d, out = _mm_begin(ins, what)
    return _mm_end(d, out, ["for (int i = 0; i < 4; i++) {" + body + "}"])


@handler("paddw")
def h_mmx_paddw(ctx, ins):
    return _mm16(ins, "paddw", "a.w[i] = (uint16_t)(a.w[i] + b.w[i]);")


@handler("paddsw")
def h_mmx_paddsw(ctx, ins):
    return _mm16(ins, "paddsw",
                 "int32_t t = (int32_t)(int16_t)a.w[i] + (int32_t)(int16_t)b.w[i]; "
                 "a.w[i] = (uint16_t)(t > 32767 ? 32767 : t < -32768 ? -32768 : t);")


@handler("psubusw")
def h_mmx_psubusw(ctx, ins):
    return _mm16(ins, "psubusw", "a.w[i] = a.w[i] > b.w[i] ? (uint16_t)(a.w[i] - b.w[i]) : 0;")


@handler("pmullw")
def h_mmx_pmullw(ctx, ins):
    if _mm(ins.operands[0]) is None:
        return h_pmullw(ctx, ins)
    return _mm16(ins, "pmullw", "a.w[i] = (uint16_t)((uint32_t)a.w[i] * b.w[i]);")


@handler("pmulhw")
def h_mmx_pmulhw(ctx, ins):
    return _mm16(ins, "pmulhw",
                 "a.w[i] = (uint16_t)(((int32_t)(int16_t)a.w[i] * (int32_t)(int16_t)b.w[i]) >> 16);")


def _mm_bits(ins, what, body):
    d, out = _mm_begin(ins, what)
    return _mm_end(d, out, [body])


@handler("pxor")
def h_mmx_pxor(ctx, ins):
    if _mm(ins.operands[0]) is None:
        return h_xor128(ctx, ins)
    return _mm_bits(ins, "pxor", "a.u = a.u ^ b.u;")


@handler("por")
def h_mmx_por(ctx, ins):
    if _mm(ins.operands[0]) is None:
        return h_pand(ctx, ins)
    return _mm_bits(ins, "por", "a.u = a.u | b.u;")


@handler("pand")
def h_mmx_pand(ctx, ins):
    if _mm(ins.operands[0]) is None:
        return h_pand(ctx, ins)
    return _mm_bits(ins, "pand", "a.u = a.u & b.u;")


@handler("pandn")
def h_mmx_pandn(ctx, ins):
    if _mm(ins.operands[0]) is None:
        return h_pand(ctx, ins)
    return _mm_bits(ins, "pandn", "a.u = ~a.u & b.u;")


def _mm_shift(ins, what, width, op, signed=False):
    if _xmm(ins.operands[0]) is not None:            # the SSE2 form (msvcr71's floor family)
        return _xmm_shift(ins, width, op, signed)
    d = _mm_dst(ins.operands[0], what)
    out = ["{"]
    if ins.operands[1].type == X86_OP_IMM:
        out.append("unsigned n = %uu;" % (ins.operands[1].imm & 0xffff))
    else:
        _mm_src(ins.operands[1], out, "c0")
        out.append("unsigned n = (unsigned)(c0 & 0xffffu);")
    out.append("union { uint64_t u; uint16_t w[4]; uint32_t d[2]; } a;")
    out.append("a.u = c->mm[%d];" % d)
    if width == 16 and signed:
        out.append("for (int i = 0; i < 4; i++) a.w[i] = n >= 16 ? ((int16_t)a.w[i] < 0 ? 0xffffu : 0) : "
                   "(uint16_t)((int16_t)a.w[i] >> n);")
    elif width == 16:
        out.append("for (int i = 0; i < 4; i++) a.w[i] = n >= 16 ? 0 : (uint16_t)(a.w[i] %s n);" % op)
    elif width == 32:
        out.append("for (int i = 0; i < 2; i++) a.d[i] = n >= 32 ? 0 : a.d[i] %s n;" % op)
    else:
        out.append("a.u = n >= 64 ? 0 : a.u %s n;" % op)
    out.append("c->mm[%d] = a.u;" % d)
    out.append(MMX_TOUCH)
    out.append("}")
    return out


@handler("psllw")
def h_mmx_psllw(ctx, ins):
    return _mm_shift(ins, "psllw", 16, "<<")


@handler("pslld")
def h_mmx_pslld(ctx, ins):
    return _mm_shift(ins, "pslld", 32, "<<")


@handler("psllq")
def h_mmx_psllq(ctx, ins):
    return _mm_shift(ins, "psllq", 64, "<<")


@handler("psrlw")
def h_mmx_psrlw(ctx, ins):
    return _mm_shift(ins, "psrlw", 16, ">>")


@handler("psraw")
def h_mmx_psraw(ctx, ins):
    return _mm_shift(ins, "psraw", 16, ">>", signed=True)


@handler("packuswb")
def h_mmx_packuswb(ctx, ins):
    """Pack a's four words then b's four, saturated to unsigned bytes."""
    d, out = _mm_begin(ins, "packuswb")
    body = []
    for i in range(4):
        body.append("a.b[%d] = (uint8_t)(a.w[%d] > 255 ? 255 : a.w[%d] < 0 ? 0 : a.w[%d]);" % (i, i, i, i))
        body.append("a.b[%d] = (uint8_t)(b.w[%d] > 255 ? 255 : b.w[%d] < 0 ? 0 : b.w[%d]);" % (i + 4, i, i, i))
    return _mm_end(d, out, body)


@handler("psrld")
def h_mmx_psrld(ctx, ins):
    return _mm_shift(ins, "psrld", 32, ">>")


@handler("psrlq")
def h_mmx_psrlq(ctx, ins):
    return _mm_shift(ins, "psrlq", 64, ">>")


@handler("punpcklbw", "punpcklwd", "punpckldq", "punpckhbw", "punpckhwd", "punpckhdq")
def h_mmx_punpck(ctx, ins):
    if _mm(ins.operands[0]) is None:
        return h_punpck(ctx, ins)
    d, out = _mm_begin(ins, "punpck")
    m = ins.mnemonic
    field, per = {"bw": ("b", 4), "wd": ("w", 2), "dq": ("d", 1)}[m[-2:]]
    high = per if m[6] == "h" else 0
    out.append("union { uint64_t u; uint8_t b[8]; uint16_t w[4]; uint32_t d[2]; } r;")
    for i in range(per):                     # r = a[high..high+per), b[0..per) interleaved
        out.append("r.%s[%d] = a.%s[%d];" % (field, 2 * i, field, high + i))
        out.append("r.%s[%d] = b.%s[%d];" % (field, 2 * i + 1, field, i))
    out.append("a.u = r.u;")
    return _mm_end(d, out, [])


@handler("movd")
def h_mmx_movd(ctx, ins):
    if len(ins.operands) != 2:
        raise Reject("movd: two operands")
    dst, src = ins.operands
    d, s = _mm(dst), _mm(src)
    if d is not None and s is None:
        v = "rd32(c, %s)" % ea(src) if src.type == X86_OP_MEM else get(src, 4)
        return ["c->mm[%d] = (uint64_t)(%s);" % (d, v), MMX_TOUCH]
    if d is None and s is not None:
        if dst.type == X86_OP_MEM:
            return ["wr32(c, %s, (uint32_t)c->mm[%d]);" % (ea(dst), s), MMX_TOUCH]
        return [put(dst, 4, "(uint32_t)c->mm[%d]" % s), MMX_TOUCH]
    if d is None and s is None:
        return h_movd(ctx, ins)          # the xmm form (ops_sse's original handler)
    raise Reject("movd: mm and mm in one instruction")


# ---------------------------------------------------------------- SSE2: doubles and 64-bit integer lanes (msvcr71)

# msvcr71's floor/ceil/trunc/nearbyint are SSE2: they split the double's bits with psrlq/psllq/psubd on
# xmm registers, compare with cmpltpd/cmpnlepd/ucomisd, and adjust with addsd/subsd.  The game modules
# never use these; the driver's coordinate math calls floor through msvcr71's import, so the CRT has to
# lift.  Lanes are (uint64_t) halves of lift_xmm, as everywhere else in this file.

@handler("movq")
def h_sse_movq(ctx, ins):
    """movq xmm, m64/xmm (F3 0F 7E: low half, high half cleared) and movq m64/xmm, xmm (66 0F D6: low
    half stored).  The MMX forms stay ops_misc's (mm64 load/store and mm/mm)."""
    if len(ins.operands) != 2:
        raise Reject("movq: two operands")
    dst, src = ins.operands
    dr, sr = _xmm(dst), _xmm(src)
    if dr is None and sr is None:
        from ops_misc import h_movq as mm_movq
        return mm_movq(ctx, ins)                       # both MMX (or mm/m64): the original handler
    if dr is not None:
        v = "lift_xmm[%d][0]" % sr if sr is not None else "rd64(c, %s)" % ea(src)
        return ["lift_xmm[%d][0] = %s; lift_xmm[%d][1] = 0;" % (dr, v, dr)]
    if dst.type != X86_OP_MEM:
        raise Reject("movq: destination must be xmm or m64")
    return ["wr64(c, %s, lift_xmm[%d][0]);" % (ea(dst), sr)]


def _shift_count(ins, out):
    """`unsigned n` for a packed shift: the immediate, or the low 64 bits of the xmm/m64 source."""
    src = ins.operands[1]
    if src.type == X86_OP_IMM:
        out.append("unsigned n = %uu;" % (src.imm & 0xffff))
        return
    r = _xmm(src)
    v = "lift_xmm[%d][0]" % r if r is not None else "rd64(c, %s)" % ea(src)
    out.append("unsigned n = (unsigned)(%s & 0xffu);" % v)


def _xmm_shift(ins, width, op, signed=False):
    """psll/psrl/psra on an xmm destination: two 64-bit halves, width 64, 32 or 16."""
    dr = _xmm(ins.operands[0])
    out = ["{"]
    _shift_count(ins, out)
    out.append("uint64_t d0 = lift_xmm[%d][0], d1 = lift_xmm[%d][1];" % (dr, dr))
    if width == 64:
        out.append("d0 = n >= 64 ? 0 : d0 %s n; d1 = n >= 64 ? 0 : d1 %s n;" % (op, op))
    else:
        per = width // 8
        ts = {2: "uint16_t", 4: "uint32_t"}[per]
        out.append("union { uint64_t u; %s v[%d]; } a, b;" % (ts, 8 // per))
        out.append("a.u = d0; b.u = d1;")
        if width == 16 and signed:
            out.append("for (int i = 0; i < 4; i++) { a.v[i] = (uint16_t)(n >= 16 ? ((int16_t)a.v[i] < 0 ? -1 : 0) : "
                       "((int16_t)a.v[i] >> n)); b.v[i] = (uint16_t)(n >= 16 ? ((int16_t)b.v[i] < 0 ? -1 : 0) : "
                       "((int16_t)b.v[i] >> n)); }")
        elif width == 16:
            out.append("for (int i = 0; i < 4; i++) { a.v[i] = n >= 16 ? 0 : (uint16_t)(a.v[i] %s n); "
                       "b.v[i] = n >= 16 ? 0 : (uint16_t)(b.v[i] %s n); }" % (op, op))
        else:
            out.append("for (int i = 0; i < 2; i++) { a.v[i] = n >= 32 ? 0 : a.v[i] %s n; "
                       "b.v[i] = n >= 32 ? 0 : b.v[i] %s n; }" % (op, op))
        out.append("d0 = a.u; d1 = b.u;")
    out.append("lift_xmm[%d][0] = d0; lift_xmm[%d][1] = d1;" % (dr, dr))
    out.append("}")
    return out


def _packed_int(ins, what, body):
    """A packed 32-bit lane operation on xmm or MMX (dst = dst <body> src, lanes d[0..3])."""
    if _xmm(ins.operands[0]) is None:
        d = _mm_dst(ins.operands[0], what)
        out = ["{"]
        _mm_src(ins.operands[1], out)
        out += ["union { uint64_t u; uint32_t d[2]; } a, b;", "a.u = c->mm[%d]; b.u = s;" % d,
                "for (int i = 0; i < 2; i++) { " + body + " }", "c->mm[%d] = a.u;" % d, MMX_TOUCH, "}"]
        return out
    dr = _xmm(ins.operands[0])
    out = ["{", "uint64_t d0 = lift_xmm[%d][0], d1 = lift_xmm[%d][1];" % (dr, dr),
           "union { uint64_t u; uint32_t d[2]; } a, b;"]
    sr = _xmm(ins.operands[1])
    if sr is not None:
        out += ["uint64_t s0 = lift_xmm[%d][0], s1 = lift_xmm[%d][1];" % (sr, sr)]
    elif ins.operands[1].type == X86_OP_MEM:
        a = ea(ins.operands[1])
        out += ["uint64_t s0 = rd64(c, %s), s1 = rd64(c, %s + 8);" % (a, a)]
    else:
        raise Reject("%s: bad source" % what)
    out += ["a.u = d0; b.u = s0;", "for (int i = 0; i < 2; i++) { " + body + " }", "d0 = a.u;",
            "a.u = d1; b.u = s1;", "for (int i = 0; i < 2; i++) { " + body + " }", "d1 = a.u;",
            "lift_xmm[%d][0] = d0; lift_xmm[%d][1] = d1;" % (dr, dr), "}"]
    return out


@handler("paddd")
def h_paddd(ctx, ins):
    return _packed_int(ins, "paddd", "a.d[i] = (uint32_t)(a.d[i] + b.d[i]);")


@handler("psubd")
def h_psubd(ctx, ins):
    return _packed_int(ins, "psubd", "a.d[i] = (uint32_t)(a.d[i] - b.d[i]);")


# ---- scalar doubles (msvcr71's floor family) and the ordered compares

def _xdst_or_mem_src(ins, what, load):
    """Common header for the scalar-double and compare handlers: d = (uint64_t) destination's low half,
    s0/s1 = the source's two halves (an xmm's, or m128's)."""
    dr = _xmm(ins.operands[0])
    if dr is None:
        raise Reject("%s: xmm destination required" % what)
    out = ["{", "uint64_t d = lift_xmm[%d][0];" % dr]
    sr = _xmm(ins.operands[1])
    if sr is not None:
        out.append("uint64_t s0 = lift_xmm[%d][0], s1 = lift_xmm[%d][1];" % (sr, sr))
    elif ins.operands[1].type == X86_OP_MEM:
        a = ea(ins.operands[1])
        out.append("uint64_t s0 = rd64(c, %s), s1 = rd64(c, %s + 8);" % (a, a))
    else:
        raise Reject("%s: bad source" % what)
    out.append(load)
    return dr, out


@handler("addsd", "subsd", "mulsd", "divsd", "minsd", "maxsd")
def h_sd(ctx, ins):
    """Scalar double: the low lane is the operation, the high lane is dst's, unchanged."""
    op = ins.mnemonic[:3]
    expr = {"add": "x.d + y.d", "sub": "x.d - y.d", "mul": "x.d * y.d", "div": "x.d / y.d",
            "min": "x.d < y.d ? x.d : y.d", "max": "x.d > y.d ? x.d : y.d"}[op]
    dr, out = _xdst_or_mem_src(ins, ins.mnemonic,
                               "{ union { uint64_t u; double d; } x, y; x.u = d; y.u = s0; "
                               "x.d = " + expr + "; d = x.u; }")
    out += ["lift_xmm[%d][0] = d;" % dr, "}"]
    return out


_CMP_PRED = {"eq": "x == y", "lt": "x < y", "le": "x <= y", "unord": "x != x || y != y",
             "neq": "!(x == y)", "nlt": "!(x < y)", "nle": "!(x <= y)", "ord": "x == x && y == y"}


def _cmp_pd(ins, pred):
    dr = _xmm(ins.operands[0])
    if dr is None:
        raise Reject("%s: xmm destination required" % ins.mnemonic)
    sr = _xmm(ins.operands[1])
    out = ["{"]
    if sr is not None:
        out.append("uint64_t s0 = lift_xmm[%d][0], s1 = lift_xmm[%d][1];" % (sr, sr))
    elif ins.operands[1].type == X86_OP_MEM:
        a = ea(ins.operands[1])
        out.append("uint64_t s0 = rd64(c, %s), s1 = rd64(c, %s + 8);" % (a, a))
    else:
        raise Reject("%s: bad source" % ins.mnemonic)
    out.append("uint64_t d0 = lift_xmm[%d][0], d1 = lift_xmm[%d][1], r0 = 0, r1 = 0;" % (dr, dr))
    out.append("union { uint64_t u; double d; } a, b;")
    for i, (dh, sh) in enumerate(((0, 0), (1, 1))):
        out.append("a.u = lift_xmm[%d][%d]; b.u = s%d;" % (dr, dh, sh))
        out.append("{ double x = a.d, y = b.d; r%d = (%s) ? 0xffffffffffffffffull : 0; }" % (i, pred))
    out.append("lift_xmm[%d][0] = r0; lift_xmm[%d][1] = r1;" % (dr, dr))
    out.append("}")
    return out


@handler("cmpeqpd", "cmpltpd", "cmplepd", "cmpunordpd", "cmpneqpd", "cmpnltpd", "cmpnlepd", "cmpordpd")
def h_cmp_pd(ctx, ins):
    return _cmp_pd(ins, _CMP_PRED[ins.mnemonic[3:-2]])


@handler("ucomisd", "comisd")
def h_ucomisd(ctx, ins):
    """Compare the low doubles: ZF/PF/CF as the architecture defines (unordered: all three set),
    OF/SF/AF cleared.  The signalling comisd raises on a NaN; the handler treats it as ucomisd."""
    dr, out = _xdst_or_mem_src(
        ins, ins.mnemonic,
        "{ union { uint64_t u; double d; } x, y; x.u = d; y.u = s0; "
        "c->of = 0; c->sf = 0; c->af = 0; "
        "c->pf = (x.d != x.d) || (y.d != y.d); c->cf = c->pf || x.d < y.d; c->zf = c->pf || x.d == y.d; }")
    return out + ["}"]


@handler("ucomiss", "comiss")
def h_ucomiss(ctx, ins):
    dr, out = _xdst_or_mem_src(
        ins, ins.mnemonic,
        "{ union { uint64_t u; float f[2]; } x, y; x.u = d; y.u = s0; "
        "c->of = 0; c->sf = 0; c->af = 0; "
        "c->pf = (x.f[0] != x.f[0]) || (y.f[0] != y.f[0]); c->cf = c->pf || x.f[0] < y.f[0]; "
        "c->zf = c->pf || x.f[0] == y.f[0]; }")
    return out + ["}"]


@handler("pextrw")
def h_pextrw(ctx, ins):
    """pextrw r32, xmm, imm8: the selected 16-bit lane, zero-extended."""
    dst, src, imm = ins.operands
    sr = _xmm(src)
    if sr is None or imm.type != X86_OP_IMM:
        raise Reject("pextrw: xmm source and an immediate lane")
    i = imm.imm & 7
    half, lane = i // 4, i % 4
    return ["{ uint64_t h = lift_xmm[%d][%d]; %s }" % (sr, half, put(dst, 4, "(uint32_t)((h >> %d) & 0xffffu)" % (16 * lane)))]


# ---- the rest of the scalar-double set msvcr71's atan/exp/log/pow use

@handler("cvtsi2sd", "cvtsi2ss")
def h_cvtsi2s(ctx, ins):
    """cvtsi2sd/ss xmm, r/m32: the integer converted into the low lane; the high lane is unchanged."""
    dr = _xmm(ins.operands[0])
    if dr is None:
        raise Reject("%s: xmm destination required" % ins.mnemonic)
    src = ins.operands[1]
    if src.type == X86_OP_MEM:
        sv = "rd32(c, %s)" % ea(src)
    else:
        sv = get(src, 4)
    if ins.mnemonic == "cvtsi2sd":
        return ["{ union { uint64_t u; double d; } cvt; cvt.d = (double)(int32_t)(%s); "
                "lift_xmm[%d][0] = cvt.u; }" % (sv, dr)]
    return ["{ union { uint64_t u; float f[2]; } cvt; cvt.u = lift_xmm[%d][0]; "
            "cvt.f[0] = (float)(int32_t)(%s); lift_xmm[%d][0] = cvt.u; }" % (dr, sv, dr)]


@handler("cmpeqsd", "cmpltsd", "cmplesd", "cmpunordsd", "cmpneqsd", "cmpnltsd", "cmpnlesd", "cmpordsd")
def h_cmp_sd(ctx, ins):
    """Scalar double compare: the low lane is an all-ones/all-zeros mask, the high lane is dst's."""
    return _cmp_sd(ins)


@handler("cmpeqss", "cmpltss", "cmpless", "cmpunordss", "cmpneqss", "cmpnltss", "cmpnless", "cmpordss")
def h_cmp_ss(ctx, ins):
    """Scalar float compare (cmpeqss...), same shape as the double one."""
    op = _CMP_PRED[ins.mnemonic[3:-2]]
    dr = _xmm(ins.operands[0])
    if dr is None:
        raise Reject("%s: xmm destination required" % ins.mnemonic)
    src = ins.operands[1]
    if _xmm(src) is not None:
        sv = "lift_xmm[%d][0]" % _xmm(src)
    elif src.type == X86_OP_MEM:
        sv = "rd32(c, %s)" % ea(src)
    else:
        raise Reject("%s: bad source" % ins.mnemonic)
    return ["{ union { uint32_t u; float f; } x, y; x.u = (uint32_t)lift_xmm[%d][0]; y.u = (uint32_t)(%s); "
            "float a = x.f, b = y.f; "
            "lift_xmm[%d][0] = (lift_xmm[%d][0] & 0xffffffff00000000ull) | "
            "((%s) ? 0xffffffffull : 0ull); }" % (dr, sv, dr, dr, op.replace("x", "a").replace("y", "b"))]


def _cmp_sd(ins):
    dr = _xmm(ins.operands[0])
    if dr is None:
        raise Reject("%s: xmm destination required" % ins.mnemonic)
    src = ins.operands[1]
    if _xmm(src) is not None:
        sv = "lift_xmm[%d][0]" % _xmm(src)
    elif src.type == X86_OP_MEM:
        sv = "rd64(c, %s)" % ea(src)
    else:
        raise Reject("%s: bad source" % ins.mnemonic)
    op = _CMP_PRED[ins.mnemonic[3:-2]]
    return ["{ union { uint64_t u; double d; } x, y; x.u = lift_xmm[%d][0]; y.u = %s; "
            "double a = x.d, b = y.d; "
            "lift_xmm[%d][0] = (%s) ? 0xffffffffffffffffull : 0ull; }" %
            (dr, sv, dr, op.replace("x", "a").replace("y", "b"))]


@handler("paddq", "psubq")
def h_paddq(ctx, ins):
    """64-bit lane add/sub on xmm or MMX."""
    op = "+" if ins.mnemonic == "paddq" else "-"
    if _xmm(ins.operands[0]) is None:
        d, out = _mm_begin(ins, ins.mnemonic)
        return _mm_end(d, out, ["a.u = a.u %s b.u;" % op])
    dr = _xmm(ins.operands[0])
    sr = _xmm(ins.operands[1])
    if sr is not None:
        s0, s1 = "lift_xmm[%d][0]" % sr, "lift_xmm[%d][1]" % sr
    elif ins.operands[1].type == X86_OP_MEM:
        a = ea(ins.operands[1])
        s0, s1 = "rd64(c, %s)" % a, "rd64(c, %s + 8)" % a
    else:
        raise Reject("%s: bad source" % ins.mnemonic)
    return ["lift_xmm[%d][0] = lift_xmm[%d][0] %s %s; lift_xmm[%d][1] = lift_xmm[%d][1] %s %s;" %
            (dr, dr, op, s0, dr, dr, op, s1)]


@handler("pshufd")
def h_pshufd(ctx, ins):
    """pshufd xmm, xmm/m128, imm8: the four dwords permuted."""
    dst, src, imm = ins.operands
    dr = _xmm(dst)
    if dr is None or imm.type != X86_OP_IMM:
        raise Reject("pshufd: xmm destination and an immediate")
    n = imm.imm & 0xff
    lanes = [(n >> (2 * i)) & 3 for i in range(4)]
    sr = _xmm(src)
    out = ["{"]
    if sr is not None:
        out.append("uint64_t s0 = lift_xmm[%d][0], s1 = lift_xmm[%d][1];" % (sr, sr))
    elif src.type == X86_OP_MEM:
        a = ea(src)
        out.append("uint64_t s0 = rd64(c, %s), s1 = rd64(c, %s + 8);" % (a, a))
    else:
        raise Reject("pshufd: bad source")
    out.append("union { uint64_t u; uint32_t d[4]; } q, r; uint32_t v[4];")
    out.append("q.u = s0; v[0] = q.d[0]; v[1] = q.d[1]; q.u = s1; v[2] = q.d[0]; v[3] = q.d[1];")
    out.append("r.d[0] = v[%d]; r.d[1] = v[%d]; r.d[2] = v[%d]; r.d[3] = v[%d];" % tuple(lanes))
    out.append("lift_xmm[%d][0] = r.d[0] | ((uint64_t)r.d[1] << 32);" % dr)
    out.append("lift_xmm[%d][1] = r.d[2] | ((uint64_t)r.d[3] << 32);" % dr)
    out.append("}")
    return out


def _pcmp(ins, what, lane, op, cast=None):
    """pcmpeq/pcmpgt on packed lanes (xmm, or MMX when the destination is mm).  cast is the signed type
    name for a pcmpgt (the unions hold unsigned members)."""
    lane_bytes = {"b": 1, "w": 2, "d": 4}[lane]

    def cmp(src):
        if cast:
            return "(%s)a.%s[i] %s (%s)%s.%s[i]" % (cast, lane, op, cast, src, lane)
        return "a.%s[i] %s %s.%s[i]" % (lane, op, src, lane)

    if _xmm(ins.operands[0]) is None:
        d, out = _mm_begin(ins, what)
        body = "a.%s[i] = (%s) ? -1 : 0;" % (lane, cmp("b"))
        out.append("for (int i = 0; i < %d; i++) { %s }" % (8 // lane_bytes, body))
        return _mm_end(d, out, [])
    dr = _xmm(ins.operands[0])
    sr = _xmm(ins.operands[1])
    out = ["{"]
    if sr is not None:
        out.append("uint64_t s0 = lift_xmm[%d][0], s1 = lift_xmm[%d][1];" % (sr, sr))
    elif ins.operands[1].type == X86_OP_MEM:
        a = ea(ins.operands[1])
        out.append("uint64_t s0 = rd64(c, %s), s1 = rd64(c, %s + 8);" % (a, a))
    else:
        raise Reject("%s: bad source" % what)
    ts = {"b": "uint8_t", "w": "uint16_t", "d": "uint32_t"}[lane]
    per = 8 // lane_bytes
    out.append("union { uint64_t u; %s v[%d]; } a, b;" % (ts, per))
    for half in (0, 1):
        out.append("a.u = lift_xmm[%d][%d]; b.u = s%d;" % (dr, half, half))
        e = lambda src: ("(%s)a.v[i] %s (%s)%s.v[i]" % (cast, op, cast, src)) if cast else \
            ("a.v[i] %s %s.v[i]" % (op, src))
        out.append("for (int i = 0; i < %d; i++) a.v[i] = (%s) ? -1 : 0;" % (per, e("b")))
        out.append("lift_xmm[%d][%d] = a.u;" % (dr, half))
    out.append("}")
    return out


@handler("pcmpeqb", "pcmpeqw", "pcmpeqd")
def h_pcmpeq(ctx, ins):
    return _pcmp(ins, ins.mnemonic, ins.mnemonic[-1], "==")


@handler("pcmpgtb", "pcmpgtw", "pcmpgtd")
def h_pcmpgt(ctx, ins):
    lane = ins.mnemonic[-1]
    return _pcmp(ins, ins.mnemonic, lane, ">", {"b": "int8_t", "w": "int16_t", "d": "int32_t"}[lane])


@handler("pmovmskb")
def h_pmovmskb(ctx, ins):
    """pmovmskb r32, xmm: the 16 bytes' sign bits packed into the register."""
    dst, src = ins.operands
    sr = _xmm(src)
    if sr is None:
        raise Reject("pmovmskb: xmm source required")
    return ["{ uint64_t h0 = lift_xmm[%d][0], h1 = lift_xmm[%d][1]; uint32_t m = 0; "
            "for (int i = 0; i < 8; i++) { if (h0 & (0x80ull << (8 * i))) m |= 1u << i; "
            "if (h1 & (0x80ull << (8 * i))) m |= 1u << (i + 8); } "
            "%s }" % (sr, sr, put(dst, 4, "(uint32_t)m"))]


@handler("pinsrw")
def h_pinsrw(ctx, ins):
    """pinsrw xmm/mm, r32/m16, imm8: the selected 16-bit lane replaced."""
    dst, src, imm = ins.operands
    dm, dr = _mm(dst), _xmm(dst)
    if imm.type != X86_OP_IMM:
        raise Reject("pinsrw: immediate lane required")
    v = "rd16(c, %s)" % ea(src) if src.type == X86_OP_MEM else "(%s & 0xffffu)" % get(src, 4)
    if dm is not None:
        i = imm.imm & 3
        return ["{ union { uint64_t u; uint16_t w[4]; } a; a.u = c->mm[%d]; a.w[%d] = (uint16_t)(%s); "
                "c->mm[%d] = a.u; %s }" % (dm, i, v, dm, MMX_TOUCH)]
    if dr is None:
        raise Reject("pinsrw: xmm or mm destination required")
    i = imm.imm & 7
    half, lane = i // 4, i % 4
    return ["{ union { uint64_t u; uint16_t w[4]; } a; a.u = lift_xmm[%d][%d]; a.w[%d] = (uint16_t)(%s); "
            "lift_xmm[%d][%d] = a.u; }" % (dr, half, lane, v, dr, half)]


@handler("cvtdq2pd")
def h_cvtdq2pd(ctx, ins):
    """cvtdq2pd xmm, xmm/m64: the two low dwords converted to doubles (the result's high lane is the
    conversion of the source's second dword)."""
    dr = _xmm(ins.operands[0])
    if dr is None:
        raise Reject("cvtdq2pd: xmm destination required")
    src = ins.operands[1]
    if _xmm(src) is not None:
        sv = "lift_xmm[%d][0]" % _xmm(src)
    elif src.type == X86_OP_MEM:
        sv = "rd64(c, %s)" % ea(src)
    else:
        raise Reject("cvtdq2pd: bad source")
    return ["{ union { uint64_t u; int32_t i[2]; } q; union { uint64_t u; double d; } r; "
            "q.u = %s; r.d = (double)q.i[0]; lift_xmm[%d][0] = r.u; "
            "r.d = (double)q.i[1]; lift_xmm[%d][1] = r.u; }" % (sv, dr, dr)]


@handler("cvtsd2si", "cvttsd2si", "cvtsd2ss", "cvtss2sd")
def h_cvt_from_sd(ctx, ins):
    """The scalar conversions pow and friends use.  cvtsd2si rounds with RC = nearest (the MXCSR the
    runtime reports); the values it sees are integral, where that is the same as the truncation of
    cvttsd2si."""
    m = ins.mnemonic
    dst, src = ins.operands
    if _xmm(src) is not None:
        sv = "lift_xmm[%d][0]" % _xmm(src)
    elif src.type == X86_OP_MEM:
        sv = "rd%d(c, %s)" % (64 if m in ("cvtsd2si", "cvttsd2si", "cvtsd2ss") else 32, ea(src))
    else:
        raise Reject("%s: bad source" % m)
    dr = _xmm(dst)
    if m in ("cvtsd2si", "cvttsd2si"):
        if dr is not None:
            raise Reject("%s: an integer destination" % m)
        return ["{ union { uint64_t u; double d; } q; q.u = %s; %s }" %
                (sv, put(dst, 4, "(uint32_t)(int32_t)q.d"))]
    if dr is None:
        raise Reject("%s: xmm destination required" % m)
    if m == "cvtsd2ss":
        return ["{ union { uint64_t u; double d; } q; union { uint64_t u; float f[2]; } r; "
                "q.u = %s; r.u = lift_xmm[%d][0]; r.f[0] = (float)q.d; lift_xmm[%d][0] = r.u; }" % (sv, dr, dr)]
    return ["{ union { uint64_t u; float f[2]; } q; union { uint64_t u; double d; } r; "
            "q.u = %s; r.d = (double)q.f[0]; lift_xmm[%d][0] = r.u; }" % (sv, dr)]


@handler("pmaxsw", "pminsw", "pmaxub", "pminub")
def h_pminmax(ctx, ins):
    """Packed signed-word / unsigned-byte min and max, xmm or MMX."""
    m = ins.mnemonic
    lane = "w" if m.endswith("sw") else "b"
    signed = m.endswith("sw")
    lane_bytes = 2 if lane == "w" else 1
    cmp_op = (">" if "max" in m else "<")
    ts = {("w", True): "int16_t", ("w", False): "uint16_t", ("b", False): "uint8_t"}[lane, signed]
    ts = "int16_t" if signed else ("uint16_t" if lane == "w" else "uint8_t")

    def expr(a, b):
        return "a.v[i] %s b.v[i] ? a.v[i] : b.v[i]" % cmp_op if cmp_op == ">" else \
               "a.v[i] %s b.v[i] ? a.v[i] : b.v[i]" % cmp_op

    if _xmm(ins.operands[0]) is None:
        d, out = _mm_begin(ins, m)
        out.append("union { uint64_t u; %s v[%d]; } r;" % (ts, 8 // lane_bytes))
        out.append("for (int i = 0; i < %d; i++) r.v[i] = %s;" % (8 // lane_bytes, expr("a", "b")))
        out.append("a.u = r.u;")
        return _mm_end(d, out, [])
    dr = _xmm(ins.operands[0])
    sr = _xmm(ins.operands[1])
    out = ["{"]
    if sr is not None:
        out.append("uint64_t s0 = lift_xmm[%d][0], s1 = lift_xmm[%d][1];" % (sr, sr))
    elif ins.operands[1].type == X86_OP_MEM:
        a = ea(ins.operands[1])
        out.append("uint64_t s0 = rd64(c, %s), s1 = rd64(c, %s + 8);" % (a, a))
    else:
        raise Reject("%s: bad source" % m)
    per = 8 // lane_bytes
    out.append("union { uint64_t u; %s v[%d]; } a, b, r;" % (ts, per))
    for half in (0, 1):
        out.append("a.u = lift_xmm[%d][%d]; b.u = s%d;" % (dr, half, half))
        out.append("for (int i = 0; i < %d; i++) r.v[i] = %s;" % (per, expr("a", "b")))
        out.append("lift_xmm[%d][%d] = r.u;" % (dr, half))
    out.append("}")
    return out
