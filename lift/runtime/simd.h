/* MMX, SSE, SSE2 and 3DNow! for lifted code (lift/ops_sse.py emits calls to these).
 *
 * State: the eight MMX registers are CPU.mm (cpu.h); the XMM registers are lift_xmm[r][0..1], two little-endian
 * 64-bit halves (runtime.c).  Every helper works on values: a 64-bit half (an MMX register, or one half of an XMM
 * register) is a uint64_t, a whole XMM register a V128.  Most packed instructions treat the two halves of an XMM
 * register alike, so one m_* helper serves the MMX form and, applied to each half, the XMM form; ops_sse.py knows
 * which instructions cross the halves (packs, unpacks, shuffles, byte shifts, conversions).
 *
 * Floating point: lanes are host floats and doubles, so + - * / and sqrt are IEEE-exact.  What is not modelled:
 *   - NaN payloads and the sign of a generated NaN are the host's (x86 makes a negative quiet NaN, arm64 a positive
 *     one), as for the x87 model;
 *   - rcpps/rsqrtps/pfrcp/pfrsqrt are the exact 1/x and 1/sqrt(x), not the hardware's 12- or 14-bit tables;
 *   - MXCSR's exception flags, and its DAZ/FZ bits.  Its rounding control is honoured by the float -> integer
 *     conversions (simd_rc); the arithmetic rounds as the host does.
 * min and max are the x86 definitions (the second operand when either is a NaN or both are zero), which is what
 * the C conditional below does.  tests/test_lift_simd.py compares every instruction with a real x86 CPU's results. */
#ifndef LIFT_SIMD_H
#define LIFT_SIMD_H

#include <math.h>
#include <stdint.h>
#include <string.h>

#include "cpu.h"

extern uint64_t lift_xmm[16][2];       /* runtime.c */
extern uint32_t lift_mxcsr;            /* runtime.c: stmxcsr/ldmxcsr; 0x1f80 at start */

typedef struct { uint64_t q[2]; } V128;

typedef union {
    uint64_t u;
    uint8_t b[8];
    int8_t sb[8];
    uint16_t w[4];
    int16_t sw[4];
    uint32_t d[2];
    int32_t sd[2];
    float f[2];
    double df;
} SimdQ;

static inline V128 simd_xmm(unsigned r) { V128 v; v.q[0] = lift_xmm[r][0]; v.q[1] = lift_xmm[r][1]; return v; }
static inline void simd_set_xmm(unsigned r, V128 v) { lift_xmm[r][0] = v.q[0]; lift_xmm[r][1] = v.q[1]; }
static inline V128 simd_rd128(CPU *c, uint32_t a) { V128 v; v.q[0] = rd64(c, a); v.q[1] = rd64(c, a + 8); return v; }
static inline void simd_wr128(CPU *c, uint32_t a, V128 v) { wr64(c, a, v.q[0]); wr64(c, a + 8, v.q[1]); }
static inline V128 simd_v(uint64_t lo, uint64_t hi) { V128 v; v.q[0] = lo; v.q[1] = hi; return v; }

static inline float simd_f32(uint32_t u) { float f; memcpy(&f, &u, 4); return f; }
static inline uint32_t simd_u32(float f) { uint32_t u; memcpy(&u, &f, 4); return u; }
static inline double simd_f64(uint64_t u) { double d; memcpy(&d, &u, 8); return d; }
static inline uint64_t simd_u64(double d) { uint64_t u; memcpy(&u, &d, 8); return u; }

/* ---------------------------------------------------------------- packed integers, one 64-bit half */

#define SIMD_LANES(name, n, field, expr) \
    static inline uint64_t name(uint64_t x, uint64_t y) \
    { SimdQ a, b, r; a.u = x; b.u = y; for (int i = 0; i < (n); i++) r.field[i] = (expr); return r.u; }

static inline int32_t simd_sat(int32_t v, int32_t lo, int32_t hi) { return v < lo ? lo : v > hi ? hi : v; }

SIMD_LANES(m_paddb, 8, b, (uint8_t)(a.b[i] + b.b[i]))
SIMD_LANES(m_paddw, 4, w, (uint16_t)(a.w[i] + b.w[i]))
SIMD_LANES(m_paddd, 2, d, a.d[i] + b.d[i])
SIMD_LANES(m_psubb, 8, b, (uint8_t)(a.b[i] - b.b[i]))
SIMD_LANES(m_psubw, 4, w, (uint16_t)(a.w[i] - b.w[i]))
SIMD_LANES(m_psubd, 2, d, a.d[i] - b.d[i])
static inline uint64_t m_paddq(uint64_t x, uint64_t y) { return x + y; }
static inline uint64_t m_psubq(uint64_t x, uint64_t y) { return x - y; }

SIMD_LANES(m_paddsb, 8, sb, (int8_t)simd_sat(a.sb[i] + b.sb[i], -128, 127))
SIMD_LANES(m_paddsw, 4, sw, (int16_t)simd_sat(a.sw[i] + b.sw[i], -32768, 32767))
SIMD_LANES(m_psubsb, 8, sb, (int8_t)simd_sat(a.sb[i] - b.sb[i], -128, 127))
SIMD_LANES(m_psubsw, 4, sw, (int16_t)simd_sat(a.sw[i] - b.sw[i], -32768, 32767))
SIMD_LANES(m_paddusb, 8, b, (uint8_t)simd_sat(a.b[i] + b.b[i], 0, 255))
SIMD_LANES(m_paddusw, 4, w, (uint16_t)simd_sat(a.w[i] + b.w[i], 0, 65535))
SIMD_LANES(m_psubusb, 8, b, (uint8_t)simd_sat(a.b[i] - b.b[i], 0, 255))
SIMD_LANES(m_psubusw, 4, w, (uint16_t)simd_sat(a.w[i] - b.w[i], 0, 65535))

SIMD_LANES(m_pmullw, 4, w, (uint16_t)((int32_t)a.sw[i] * b.sw[i]))
SIMD_LANES(m_pmulhw, 4, w, (uint16_t)((uint32_t)((int32_t)a.sw[i] * b.sw[i]) >> 16))
SIMD_LANES(m_pmulhuw, 4, w, (uint16_t)(((uint32_t)a.w[i] * b.w[i]) >> 16))
SIMD_LANES(m_pmulhrw, 4, w, (uint16_t)((uint32_t)((int32_t)a.sw[i] * b.sw[i] + 0x8000) >> 16))      /* 3DNow! */
SIMD_LANES(m_pmaddwd, 2, d, (uint32_t)((int32_t)a.sw[2 * i] * b.sw[2 * i]) +
                            (uint32_t)((int32_t)a.sw[2 * i + 1] * b.sw[2 * i + 1]))
static inline uint64_t m_pmuludq(uint64_t x, uint64_t y) { return (uint64_t)(uint32_t)x * (uint32_t)y; }

static inline uint64_t m_pand(uint64_t x, uint64_t y) { return x & y; }
static inline uint64_t m_pandn(uint64_t x, uint64_t y) { return ~x & y; }
static inline uint64_t m_por(uint64_t x, uint64_t y) { return x | y; }
static inline uint64_t m_pxor(uint64_t x, uint64_t y) { return x ^ y; }

SIMD_LANES(m_pcmpeqb, 8, b, a.b[i] == b.b[i] ? 0xffu : 0)
SIMD_LANES(m_pcmpeqw, 4, w, a.w[i] == b.w[i] ? 0xffffu : 0)
SIMD_LANES(m_pcmpeqd, 2, d, a.d[i] == b.d[i] ? 0xffffffffu : 0)
SIMD_LANES(m_pcmpgtb, 8, b, a.sb[i] > b.sb[i] ? 0xffu : 0)
SIMD_LANES(m_pcmpgtw, 4, w, a.sw[i] > b.sw[i] ? 0xffffu : 0)
SIMD_LANES(m_pcmpgtd, 2, d, a.sd[i] > b.sd[i] ? 0xffffffffu : 0)

SIMD_LANES(m_pavgb, 8, b, (uint8_t)((a.b[i] + b.b[i] + 1) >> 1))        /* also 3DNow!'s pavgusb */
SIMD_LANES(m_pavgw, 4, w, (uint16_t)((a.w[i] + b.w[i] + 1) >> 1))
SIMD_LANES(m_pminub, 8, b, a.b[i] < b.b[i] ? a.b[i] : b.b[i])
SIMD_LANES(m_pmaxub, 8, b, a.b[i] > b.b[i] ? a.b[i] : b.b[i])
SIMD_LANES(m_pminsw, 4, sw, a.sw[i] < b.sw[i] ? a.sw[i] : b.sw[i])
SIMD_LANES(m_pmaxsw, 4, sw, a.sw[i] > b.sw[i] ? a.sw[i] : b.sw[i])

static inline uint64_t m_psadbw(uint64_t x, uint64_t y)
{
    SimdQ a, b;
    uint32_t s = 0;
    a.u = x; b.u = y;
    for (int i = 0; i < 8; i++)
        s += a.b[i] > b.b[i] ? (uint32_t)(a.b[i] - b.b[i]) : (uint32_t)(b.b[i] - a.b[i]);
    return s;
}

/* Shifts: the count is the whole 64-bit operand (an immediate, or the low quadword of the count register or
 * memory operand), and a count past the lane width gives zero, or the sign for an arithmetic shift. */
#define SIMD_SHIFT(name, n, field, bits, expr, over) \
    static inline uint64_t name(uint64_t x, uint64_t cnt) \
    { SimdQ a, r; a.u = x; for (int i = 0; i < (n); i++) r.field[i] = cnt >= (bits) ? (over) : (expr); return r.u; }

SIMD_SHIFT(m_psllw, 4, w, 16, (uint16_t)(a.w[i] << cnt), 0)
SIMD_SHIFT(m_pslld, 2, d, 32, a.d[i] << cnt, 0)
SIMD_SHIFT(m_psrlw, 4, w, 16, (uint16_t)(a.w[i] >> cnt), 0)
SIMD_SHIFT(m_psrld, 2, d, 32, a.d[i] >> cnt, 0)
SIMD_SHIFT(m_psraw, 4, sw, 16, (int16_t)(a.sw[i] >> cnt), (int16_t)(a.sw[i] < 0 ? -1 : 0))
SIMD_SHIFT(m_psrad, 2, sd, 32, a.sd[i] >> cnt, a.sd[i] < 0 ? -1 : 0)
static inline uint64_t m_psllq(uint64_t x, uint64_t cnt) { return cnt >= 64 ? 0 : x << cnt; }
static inline uint64_t m_psrlq(uint64_t x, uint64_t cnt) { return cnt >= 64 ? 0 : x >> cnt; }

/* pslldq/psrldq: the 128-bit register shifted by whole bytes */
static inline V128 x_pslldq(V128 v, unsigned n)
{
    uint8_t s[16], r[16] = {0};
    memcpy(s, v.q, 16);
    for (unsigned i = n; i < 16; i++)
        r[i] = s[i - n];
    memcpy(v.q, r, 16);
    return v;
}

static inline V128 x_psrldq(V128 v, unsigned n)
{
    uint8_t s[16], r[16] = {0};
    memcpy(s, v.q, 16);
    for (unsigned i = n; i < 16; i++)
        r[i - n] = s[i];
    memcpy(v.q, r, 16);
    return v;
}

/* Packs: x's lanes saturated into the low half of the result, y's into the high half.  The MMX form is
 * pack(dst, src); the XMM form is (pack(dst.lo, dst.hi), pack(src.lo, src.hi)). */
static inline uint64_t m_packsswb(uint64_t x, uint64_t y)
{
    SimdQ a, b, r;
    a.u = x; b.u = y;
    for (int i = 0; i < 4; i++) {
        r.sb[i] = (int8_t)simd_sat(a.sw[i], -128, 127);
        r.sb[i + 4] = (int8_t)simd_sat(b.sw[i], -128, 127);
    }
    return r.u;
}

static inline uint64_t m_packuswb(uint64_t x, uint64_t y)
{
    SimdQ a, b, r;
    a.u = x; b.u = y;
    for (int i = 0; i < 4; i++) {
        r.b[i] = (uint8_t)simd_sat(a.sw[i], 0, 255);
        r.b[i + 4] = (uint8_t)simd_sat(b.sw[i], 0, 255);
    }
    return r.u;
}

static inline uint64_t m_packssdw(uint64_t x, uint64_t y)
{
    SimdQ a, b, r;
    a.u = x; b.u = y;
    for (int i = 0; i < 2; i++) {
        r.sw[i] = (int16_t)simd_sat(a.sd[i], -32768, 32767);
        r.sw[i + 2] = (int16_t)simd_sat(b.sd[i], -32768, 32767);
    }
    return r.u;
}

/* Unpacks: the low (l) or high (h) lanes of x and y interleaved, x's first.  The MMX form is unpck(dst, src); the
 * XMM low form is (unpckl(dst.lo, src.lo), unpckh(dst.lo, src.lo)), the high form the same on the high halves. */
#define SIMD_UNPCK(name, n, field, first) \
    static inline uint64_t name(uint64_t x, uint64_t y) \
    { SimdQ a, b, r; a.u = x; b.u = y; \
      for (int i = 0; i < (n); i++) { r.field[2 * i] = a.field[(first) + i]; r.field[2 * i + 1] = b.field[(first) + i]; } \
      return r.u; }

SIMD_UNPCK(m_punpcklbw, 4, b, 0)
SIMD_UNPCK(m_punpckhbw, 4, b, 4)
SIMD_UNPCK(m_punpcklwd, 2, w, 0)
SIMD_UNPCK(m_punpckhwd, 2, w, 2)
SIMD_UNPCK(m_punpckldq, 1, d, 0)
SIMD_UNPCK(m_punpckhdq, 1, d, 1)

/* pshufw (and pshuflw/pshufhw on one half): word i of the result is word (imm >> 2i) & 3 of the source */
static inline uint64_t m_pshufw(uint64_t x, unsigned imm)
{
    SimdQ a, r;
    a.u = x;
    for (int i = 0; i < 4; i++)
        r.w[i] = a.w[(imm >> (2 * i)) & 3];
    return r.u;
}

static inline V128 x_pshufd(V128 v, unsigned imm)
{
    uint32_t s[4], r[4];
    memcpy(s, v.q, 16);
    for (int i = 0; i < 4; i++)
        r[i] = s[(imm >> (2 * i)) & 3];
    memcpy(v.q, r, 16);
    return v;
}

/* shufps: the low two lanes come from dst, the high two from src */
static inline V128 x_shufps(V128 d, V128 s, unsigned imm)
{
    uint32_t a[4], b[4], r[4];
    V128 v;
    memcpy(a, d.q, 16);
    memcpy(b, s.q, 16);
    r[0] = a[imm & 3];
    r[1] = a[(imm >> 2) & 3];
    r[2] = b[(imm >> 4) & 3];
    r[3] = b[(imm >> 6) & 3];
    memcpy(v.q, r, 16);
    return v;
}

static inline uint32_t m_movmskb(uint64_t x)
{
    uint32_t m = 0;
    for (int i = 0; i < 8; i++)
        m |= (uint32_t)((x >> (8 * i + 7)) & 1) << i;
    return m;
}

static inline uint32_t m_movmskps(uint64_t x) { return (uint32_t)((x >> 31) & 1) | (uint32_t)((x >> 62) & 2); }

static inline uint64_t m_pinsrw(uint64_t x, unsigned lane, uint32_t v)
{
    unsigned sh = 16 * (lane & 3);
    return (x & ~(0xffffull << sh)) | ((uint64_t)(v & 0xffffu) << sh);
}

/* ---------------------------------------------------------------- packed and scalar floats */

#define SIMD_PS(name, expr) \
    static inline uint64_t name(uint64_t x, uint64_t y) \
    { SimdQ a, b, r; a.u = x; b.u = y; for (int i = 0; i < 2; i++) { float p = a.f[i], q = b.f[i]; r.f[i] = (expr); } \
      return r.u; }
#define SIMD_PD(name, expr) \
    static inline uint64_t name(uint64_t x, uint64_t y) \
    { double p = simd_f64(x), q = simd_f64(y); return simd_u64(expr); }
/* a scalar single: lane 0 of the low half is the operation, the rest is x's */
#define SIMD_SS(name, expr) \
    static inline uint64_t name(uint64_t x, uint64_t y) \
    { SimdQ a, b; a.u = x; b.u = y; { float p = a.f[0], q = b.f[0]; a.f[0] = (expr); } return a.u; }

#define SIMD_FLOAT_OPS(X) \
    X(add, p + q) X(sub, p - q) X(mul, p * q) X(div, p / q) \
    X(min, p < q ? p : q) X(max, p > q ? p : q)

#define SIMD_DEF_PS(op, expr) SIMD_PS(m_##op##ps, expr) SIMD_SS(m_##op##ss, expr) SIMD_PD(q_##op, expr)
SIMD_FLOAT_OPS(SIMD_DEF_PS)

/* unary: the result depends on the source only (q); the packed form replaces every lane, the scalar one lane 0 */
SIMD_PS(m_sqrtps, sqrtf(q))
SIMD_SS(m_sqrtss, sqrtf(q))
SIMD_PD(q_sqrt, sqrt(q))
SIMD_PS(m_rcpps, 1.0f / q)
SIMD_SS(m_rcpss, 1.0f / q)
SIMD_PS(m_rsqrtps, 1.0f / sqrtf(q))
SIMD_SS(m_rsqrtss, 1.0f / sqrtf(q))

/* Compares: an all-ones or all-zeros mask per lane.  The predicates are cmpps's immediate, 0..7. */
static inline int simd_cmp(double p, double q, unsigned pred)
{
    switch (pred & 7) {
    case 0: return p == q;
    case 1: return p < q;
    case 2: return p <= q;
    case 3: return p != p || q != q;
    case 4: return !(p == q);
    case 5: return !(p < q);
    case 6: return !(p <= q);
    default: return p == p && q == q;
    }
}

static inline uint64_t m_cmpps(uint64_t x, uint64_t y, unsigned pred)
{
    SimdQ a, b, r;
    a.u = x; b.u = y;
    for (int i = 0; i < 2; i++)
        r.d[i] = simd_cmp(a.f[i], b.f[i], pred) ? 0xffffffffu : 0;
    return r.u;
}

static inline uint64_t m_cmpss(uint64_t x, uint64_t y, unsigned pred)
{
    SimdQ a, b;
    a.u = x; b.u = y;
    a.d[0] = simd_cmp(a.f[0], b.f[0], pred) ? 0xffffffffu : 0;
    return a.u;
}

static inline uint64_t q_cmp(uint64_t x, uint64_t y, unsigned pred)
{
    return simd_cmp(simd_f64(x), simd_f64(y), pred) ? 0xffffffffffffffffull : 0;
}

/* comiss/ucomiss/comisd/ucomisd: ZF, PF and CF as the architecture defines (unordered: all three), the rest 0 */
static inline void simd_comi(CPU *c, double p, double q)
{
    int un = p != p || q != q;
    c->of = 0; c->sf = 0; c->af = 0;
    c->pf = (uint8_t)un;
    c->cf = (uint8_t)(un || p < q);
    c->zf = (uint8_t)(un || p == q);
}

/* ---------------------------------------------------------------- conversions */

/* MXCSR rounding control: 0 nearest (ties to even), 1 down, 2 up, 3 toward zero.  Written out so the result does
 * not depend on the host's rounding mode, which the runtime sets to the guest's x87 one. */
static inline double simd_round(double v, unsigned rc)
{
    double f;
    switch (rc & 3) {
    case 1: return floor(v);
    case 2: return ceil(v);
    case 3: return trunc(v);
    default:
        f = floor(v);
        if (v - f > 0.5 || (v - f == 0.5 && fmod(f, 2.0) != 0.0))
            f += 1.0;
        return f;
    }
}

static inline unsigned simd_rc(void) { return (lift_mxcsr >> 13) & 3; }

/* A float or double to int32 with rounding rc; out of range or a NaN gives the "integer indefinite" 0x80000000. */
static inline uint32_t simd_toi(double v, unsigned rc)
{
    double r;
    if (v != v)
        return 0x80000000u;
    r = simd_round(v, rc);
    if (r < -2147483648.0 || r > 2147483647.0)
        return 0x80000000u;
    return (uint32_t)(int32_t)r;
}

static inline uint64_t m_cvtdq2ps(uint64_t x)
{
    SimdQ a, r;
    a.u = x;
    r.f[0] = (float)a.sd[0];
    r.f[1] = (float)a.sd[1];
    return r.u;
}

static inline uint64_t m_cvtps2dq(uint64_t x, unsigned rc)
{
    SimdQ a, r;
    a.u = x;
    r.d[0] = simd_toi(a.f[0], rc);
    r.d[1] = simd_toi(a.f[1], rc);
    return r.u;
}

/* two doubles to the two int32 of one half */
static inline uint64_t m_cvtpd2dq(V128 v, unsigned rc)
{
    SimdQ r;
    r.d[0] = simd_toi(simd_f64(v.q[0]), rc);
    r.d[1] = simd_toi(simd_f64(v.q[1]), rc);
    return r.u;
}

/* the two int32 (or floats) of one half to two doubles */
static inline V128 x_cvtdq2pd(uint64_t x)
{
    SimdQ a;
    a.u = x;
    return simd_v(simd_u64((double)a.sd[0]), simd_u64((double)a.sd[1]));
}

static inline V128 x_cvtps2pd(uint64_t x)
{
    SimdQ a;
    a.u = x;
    return simd_v(simd_u64((double)a.f[0]), simd_u64((double)a.f[1]));
}

static inline uint64_t m_cvtpd2ps(V128 v)
{
    SimdQ r;
    r.f[0] = (float)simd_f64(v.q[0]);
    r.f[1] = (float)simd_f64(v.q[1]);
    return r.u;
}

static inline uint64_t m_setf0(uint64_t x, float v) { SimdQ a; a.u = x; a.f[0] = v; return a.u; }

/* ---------------------------------------------------------------- 3DNow! (two floats in an MMX register) */

SIMD_PS(m_pfsubr, q - p)
/* pfcmpge/gt: dst >= src is src <= dst, the SSE predicates with the operands swapped (false on a NaN) */
static inline uint64_t m_pfcmpeq(uint64_t x, uint64_t y) { return m_cmpps(x, y, 0); }
static inline uint64_t m_pfcmpge(uint64_t x, uint64_t y) { return m_cmpps(y, x, 2); }
static inline uint64_t m_pfcmpgt(uint64_t x, uint64_t y) { return m_cmpps(y, x, 1); }

static inline uint64_t m_pfacc(uint64_t x, uint64_t y)
{
    SimdQ a, b, r;
    a.u = x; b.u = y;
    r.f[0] = a.f[0] + a.f[1];
    r.f[1] = b.f[0] + b.f[1];
    return r.u;
}

static inline uint64_t m_pfnacc(uint64_t x, uint64_t y)
{
    SimdQ a, b, r;
    a.u = x; b.u = y;
    r.f[0] = a.f[0] - a.f[1];
    r.f[1] = b.f[0] - b.f[1];
    return r.u;
}

static inline uint64_t m_pfpnacc(uint64_t x, uint64_t y)
{
    SimdQ a, b, r;
    a.u = x; b.u = y;
    r.f[0] = a.f[0] - a.f[1];
    r.f[1] = b.f[0] + b.f[1];
    return r.u;
}

/* pfrcp and pfrsqrt are scalar: the low float's result goes to both lanes.  pfrsqrt takes the root of the
 * magnitude and keeps the sign.  The results are exact, so the refinement steps (pfrcpit1, pfrsqit1, pfrcpit2)
 * have nothing to add and are the plain move of their source, which the usual sequences end on: the first
 * approximation (see ops_sse.py). */
static inline uint64_t m_pfrcp(uint64_t y)
{
    SimdQ b, r;
    b.u = y;
    r.f[0] = r.f[1] = 1.0f / b.f[0];
    return r.u;
}

static inline uint64_t m_pfrsqrt(uint64_t y)
{
    SimdQ b, r;
    b.u = y;
    r.f[0] = 1.0f / sqrtf(fabsf(b.f[0]));
    r.d[0] |= b.d[0] & 0x80000000u;
    r.d[1] = r.d[0];
    return r.u;
}

/* pf2id truncates and saturates (unlike the SSE conversions' 0x80000000); pf2iw saturates to 16 bits */
static inline int32_t simd_pf2i(float v, int32_t lo, int32_t hi)
{
    if (v != v)
        return 0;
    if (v <= (float)lo)
        return lo;
    if (v >= (float)hi)
        return hi;
    return (int32_t)v;
}

static inline uint64_t m_pf2id(uint64_t y)
{
    SimdQ b, r;
    b.u = y;
    r.sd[0] = simd_pf2i(b.f[0], INT32_MIN, INT32_MAX);
    r.sd[1] = simd_pf2i(b.f[1], INT32_MIN, INT32_MAX);
    return r.u;
}

static inline uint64_t m_pf2iw(uint64_t y)
{
    SimdQ b, r;
    b.u = y;
    r.sd[0] = simd_pf2i(b.f[0], -32768, 32767);
    r.sd[1] = simd_pf2i(b.f[1], -32768, 32767);
    return r.u;
}

static inline uint64_t m_pi2fw(uint64_t y)
{
    SimdQ b, r;
    b.u = y;
    r.f[0] = (float)b.sw[0];
    r.f[1] = (float)b.sw[2];
    return r.u;
}

static inline uint64_t m_pswapd(uint64_t y) { return (y >> 32) | (y << 32); }

#endif
