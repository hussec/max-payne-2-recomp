/* OLE32/OLEAUT32 for the native host.  Max Payne 2's MFC shell initializes COM and calls
 * CoCreateInstance; the DirectSound classes go through the DSOUND layer, anything else is
 * reported as not registered (the game uses Bink, not DirectShow, for its movies). */
#include <string.h>

#include "host.h"

#define O "OLE32.DLL"
#define A "OLEAUT32.DLL"
#define H(name) static uint32_t name(CPU *c, const uint32_t *a)
#define UNUSED (void)c, (void)a

H(CoInitialize) { UNUSED; return 0; }                 /* S_OK */
H(CoInitializeEx) { UNUSED; return 0; }
H(OleInitialize) { UNUSED; return 0; }
H(CoUninitialize) { UNUSED; return 0; }
H(OleUninitialize) { UNUSED; return 0; }

H(CoCreateInstance)
{
    UNUSED;
    int64_t r = host_dsound_com((const uint8_t *)gptr(a[0]), a[1], a[4]);
    if (r >= 0)
        return (uint32_t)r;
    return 0x80040154u;                              /* REGDB_E_CLASSNOTREG */
}

H(CoTaskMemAlloc) { UNUSED; return host_alloc(a[0]); }
H(CoTaskMemFree) { UNUSED; host_free(a[0]); return 0; }

H(VariantInit)
{
    UNUSED;
    memset(gptr(a[0]), 0, 16);
    return 0;
}

H(VariantClear)
{
    UNUSED;
    /* VT_BSTR (8) and VT_DISPATCH (9) own a pointer at +8; free it through the HLE heap. */
    uint16_t vt;
    memcpy(&vt, gptr(a[0]), 2);
    if (vt == 8 || vt == 9) {
        uint32_t p;
        memcpy(&p, gptr(a[0] + 8), 4);
        if (p)
            host_free(p);
    }
    memset(gptr(a[0]), 0, 16);
    return 0;
}

HleDef hle_ole32[] = {
    {O, "CoInitialize", 1, STDCALL, CoInitialize},
    {O, "CoInitializeEx", 2, STDCALL, CoInitializeEx},
    {O, "OleInitialize", 1, STDCALL, OleInitialize},
    {O, "CoUninitialize", 0, STDCALL, CoUninitialize},
    {O, "OleUninitialize", 0, STDCALL, OleUninitialize},
    {O, "CoCreateInstance", 5, STDCALL, CoCreateInstance},
    {O, "CoTaskMemAlloc", 1, STDCALL, CoTaskMemAlloc},
    {O, "CoTaskMemFree", 1, STDCALL, CoTaskMemFree},
    {A, "VariantInit", 1, STDCALL, VariantInit},
    {A, "VariantClear", 1, STDCALL, VariantClear},
    {NULL, NULL, 0, 0, NULL},
};
