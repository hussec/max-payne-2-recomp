/* SHLWAPI path helpers for the native host.  MFC 7.1's start-up uses these on module and
 * settings paths; they are pure string operations, so the host implements them directly. */
#include <stdio.h>
#include <string.h>

#include "host.h"

#define S "SHLWAPI.DLL"
#define H(name) static uint32_t name(CPU *c, const uint32_t *a)
#define UNUSED (void)c, (void)a

static inline void w32(uint32_t p, uint32_t v) { memcpy(gptr(p), &v, 4); }

static uint32_t str_end(uint32_t p)
{
    uint32_t n = 0;
    while (n < 0x100000 && gptr(p)[n])
        n++;
    return p + n;
}

/* The last path separator at or after `start`, or NULL. */
static char *last_sep(char *s)
{
    char *last = NULL;
    for (char *p = s; *p; p++)
        if (*p == '\\' || *p == '/')
            last = p;
    return last;
}

H(PathFindExtensionA)
{
    UNUSED;
    char *s = (char *)gptr(a[0]);
    char *dot = NULL, *sep = last_sep(s);
    for (char *p = s; *p; p++)
        if (*p == '.')
            dot = p;
    if (dot && (!sep || dot > sep))
        return (uint32_t)(uintptr_t)dot;
    return str_end(a[0]);
}

H(PathFindFileNameA)
{
    UNUSED;
    char *s = (char *)gptr(a[0]);
    char *sep = last_sep(s);
    return (uint32_t)(uintptr_t)(sep ? sep + 1 : s);
}

H(PathRemoveExtensionA)
{
    UNUSED;
    char *s = (char *)gptr(a[0]);
    char *dot = (char *)(uintptr_t)PathFindExtensionA(c, a);
    if (dot && *dot == '.')
        *dot = 0;
    return 0;
}

H(PathIsUNCA) { UNUSED; return 0; }

H(PathStripToRootA)
{
    UNUSED;
    char *s = (char *)gptr(a[0]);
    if (((s[0] >= 'A' && s[0] <= 'Z') || (s[0] >= 'a' && s[0] <= 'z')) && s[1] == ':') {
        s[2] = '\\';
        s[3] = 0;
        return 1;
    }
    if (s[0] == '\\' && s[1] == '\\') {
        char *p = s + 2;
        int part = 0;
        while (*p && part < 2) {
            if (*p == '\\')
                part++;
            p++;
        }
        *p = 0;
        return 1;
    }
    s[0] = 0;
    return 0;
}

H(UrlUnescapeA)
{
    UNUSED;
    uint32_t src = a[0], dst = a[1], cap = a[2];
    uint32_t n = 0;
    while (gptr(src)[n] && n + 1 < cap) {
        gptr(dst)[n] = gptr(src)[n];
        n++;
    }
    if (cap)
        gptr(dst)[n] = 0;
    if (a[3])
        w32(a[3], n);
    return 0;                                  /* S_OK */
}

HleDef hle_shlwapi[] = {
    {S, "PathFindExtensionA", 1, STDCALL, PathFindExtensionA},
    {S, "PathFindFileNameA", 1, STDCALL, PathFindFileNameA},
    {S, "PathRemoveExtensionA", 1, STDCALL, PathRemoveExtensionA},
    {S, "PathIsUNCA", 1, STDCALL, PathIsUNCA},
    {S, "PathStripToRootA", 1, STDCALL, PathStripToRootA},
    {S, "UrlUnescapeA", 4, STDCALL, UrlUnescapeA},
    {NULL, NULL, 0, 0, NULL},
};
