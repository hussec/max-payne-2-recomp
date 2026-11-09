/* USER32 and GDI32 for the native host (E5/E6): the calls MFC42's start-up makes before any window exists, ported from
 * emu/mpemu.py (the desktop as SCREEN, fixed handles, message and clipboard-format atoms, LoadStringA from the RT_STRING
 * table, the fixed answers of mpemu's _simple tables, wsprintfA, CreateDIBSection; the keyboard queries are hle_dinput.c's). The window manager (emu/winsys.py)
 * is host/hle_winsys.c. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "host.h"

#define U "USER32.DLL"
#define G "GDI32.DLL"
#define H(name) static uint32_t name(CPU *c, const uint32_t *a)
#define UNUSED (void)c, (void)a

static const uint32_t SCREEN[2] = {HOST_SCREEN_W, HOST_SCREEN_H};

static inline uint16_t r16(uint32_t p) { uint16_t v; memcpy(&v, gptr(p), 2); return v; }
static inline void w32(uint32_t p, uint32_t v) { memcpy(gptr(p), &v, 4); }
static inline void w16(uint32_t p, uint16_t v) { memcpy(gptr(p), &v, 2); }
static inline void wzero(uint32_t p, uint32_t n) { memset(gptr(p), 0, n); }

H(Return0) { UNUSED; return 0; }
H(Return1) { UNUSED; return 1; }
H(GetDC) { UNUSED; return 0x2000; }
H(GetSysColor) { UNUSED; return 0x00C0C0C0; }
H(GetSysColorBrush) { UNUSED; return 0x2200; }
H(LoadCursorA) { UNUSED; return 0x3001; }
H(LoadIconA) { UNUSED; return 0x3002; }
H(LoadAcceleratorsA) { UNUSED; return 0x3003; }

H(GetSystemMetrics)
{
    UNUSED;
    switch (a[0]) {
    case 0: return SCREEN[0];
    case 1: return SCREEN[1];
    case 4: return 19;
    case 5: case 6: return 1;
    case 7: case 8: return 3;
    case 15: return 20;
    }
    return 0;
}

H(GetDeviceCaps)
{
    UNUSED;
    switch (a[1]) {
    case 8: return SCREEN[0];
    case 10: return SCREEN[1];
    case 12: return 32;
    case 14: return 1;
    case 88: case 90: return 96;
    }
    return 0;
}

H(CharNextA) { UNUSED; return a[0] + (gptr(a[0])[0] != 0); }

/* RegisterWindowMessageA and RegisterClipboardFormatA share one table (the Python _msg_atoms dict): name ->
 * 0xC100 + order of first registration; clipboard formats are kept as "clip:" + name. */
static char *g_msg_atoms[1024];
static uint32_t g_nmsg_atoms;

static uint32_t msg_atom(const char *prefix, uint32_t name)
{
    char s[4200];
    size_t k = (size_t)snprintf(s, sizeof s, "%s", prefix);
    host_cstr(name, s + k, sizeof s - k);
    for (uint32_t i = 0; i < g_nmsg_atoms; i++)
        if (strcmp(g_msg_atoms[i], s) == 0)
            return 0xC100 + i;
    if (g_nmsg_atoms == 1024)
        host_fatal("too many window-message atoms");
    g_msg_atoms[g_nmsg_atoms] = strdup(s);
    return 0xC100 + g_nmsg_atoms++;
}

H(RegisterWindowMessageA) { UNUSED; return msg_atom("", a[0]); }
H(RegisterClipboardFormatA) { UNUSED; return msg_atom("clip:", a[0]); }

H(MessageBoxA)
{
    UNUSED;
    char cap[4100], text[4100];
    host_cstr(a[2], cap, sizeof cap);
    host_cstr(a[1], text, sizeof text);
    printf("[MessageBox] %s: %s\n", cap, text);
    return 1;
}

/* Python's str.encode("cp1252", "replace") of one character */
static uint8_t cp1252(uint32_t u)
{
    static const uint16_t HIGH[32] = {
        0x20AC, 0, 0x201A, 0x0192, 0x201E, 0x2026, 0x2020, 0x2021, 0x02C6, 0x2030, 0x0160, 0x2039, 0x0152, 0, 0x017D, 0,
        0, 0x2018, 0x2019, 0x201C, 0x201D, 0x2022, 0x2013, 0x2014, 0x02DC, 0x2122, 0x0161, 0x203A, 0x0153, 0, 0x017E,
        0x0178};
    if (u < 0x80 || (u >= 0xA0 && u < 0x100))
        return (uint8_t)u;
    for (int i = 0; i < 32; i++)
        if (HIGH[i] && HIGH[i] == u)
            return (uint8_t)(0x80 + i);
    return '?';
}

/* String uid of the module's RT_STRING table (blocks of 16: block uid / 16 + 1, each string a length-prefixed UTF-16
 * run), in the ANSI code page, cut to size - 1 bytes. Returns the length; 0 when there is none. */
H(LoadStringA)
{
    UNUSED;
    uint32_t h = host_find_resource(a[0], (a[1] >> 4) + 1, 6);
    if (!h || a[3] == 0)
        return 0;
    Module *m;
    uint32_t rva, size;
    host_resource(h, 1, &m, &rva, &size);
    uint32_t p = m->base + rva;
    for (uint32_t i = 0; i < (a[1] & 15); i++)
        p += 2 + 2 * (uint32_t)r16(p);
    uint32_t ln = r16(p), k = 0;
    uint8_t *out = gptr(a[2]);
    for (uint32_t i = 0; i < ln && k < a[3] - 1; i++) {
        uint32_t u = r16(p + 2 + 2 * i);
        if (u >= 0xD800 && u < 0xDC00 && i + 1 < ln) {
            uint32_t lo = r16(p + 4 + 2 * i);
            if (lo >= 0xDC00 && lo < 0xE000) {
                u = 0x10000 + ((u - 0xD800) << 10) + (lo - 0xDC00);
                i++;
            }
        }
        out[k++] = cp1252(u);
    }
    out[k] = 0;
    return k;
}

H(Return2100) { UNUSED; return 0x2100; }
H(Return2101) { UNUSED; return 0x2101; }
H(Return2102) { UNUSED; return 0x2102; }
H(Return2103) { UNUSED; return 0x2103; }
H(GetDesktopWindow) { UNUSED; return 0x1001; }
H(GetLastActivePopup) { UNUSED; return 0x1000; }

/* the varargs follow (buf, fmt) on the stack; flags and widths are skipped, as the Python handler does */
H(wsprintfA)
{
    char f[4100], out[8192];
    host_cstr(a[1], f, sizeof f);
    uint32_t sp = c->r[ESP] + 12, i = 0;
    size_t k = 0, n = strlen(f);
    for (size_t j = 0; j < n && k < sizeof out - 64;) {
        if (f[j] != '%') {
            out[k++] = f[j++];
            continue;
        }
        j++;
        while (j < n && strchr("-+ #0123456789.l", f[j]))
            j++;
        char t = j < n ? f[j] : 0;
        j++;
        uint32_t v;
        memcpy(&v, gptr(sp + 4 * i), 4);
        i++;
        if (t == 's') {
            char s[4100];
            host_cstr(v, s, sizeof s);
            k += (size_t)snprintf(out + k, sizeof out - k, "%s", s);
        } else if (t == 'd' || t == 'i')
            k += (size_t)snprintf(out + k, sizeof out - k, "%d", (int32_t)v);
        else if (t == 'u')
            k += (size_t)snprintf(out + k, sizeof out - k, "%u", v);
        else if (t == 'x')
            k += (size_t)snprintf(out + k, sizeof out - k, "%x", v);
        else if (t == 'X')
            k += (size_t)snprintf(out + k, sizeof out - k, "%X", v);
        else if (t == 'c')
            out[k++] = (char)(v & 0xFF);
        else if (t == '%') {
            out[k++] = '%';
            i--;
        }
        if (k > sizeof out - 1)
            k = sizeof out - 1;
    }
    memcpy(gptr(a[0]), out, k);
    gptr(a[0])[k] = 0;
    return (uint32_t)k;
}

H(CreateDIBSection)
{
    UNUSED;
    int32_t w, h;
    uint16_t bpp;
    memcpy(&w, gptr(a[1] + 4), 4);
    memcpy(&h, gptr(a[1] + 8), 4);
    memcpy(&bpp, gptr(a[1] + 14), 2);
    uint32_t px = bpp / 8 ? bpp / 8u : 1u;
    uint32_t mem = host_alloc((uint32_t)abs(w) * (uint32_t)abs(h) * px + 64);
    if (a[3])
        memcpy(gptr(a[3]), &mem, 4);
    return host_new_handle(HK_DIB, NULL);
}

H(GetDIBits) { UNUSED; return a[3]; }


/* ---- Max Payne 2 / MFC 7.1 additions: geometry, menus, painting */
static int rect_get(uint32_t p, int32_t *r) { memcpy(r, gptr(p), 16); return 1; }
static void rect_put(uint32_t p, const int32_t *r) { memcpy(gptr(p), r, 16); }

H(CopyRect) { UNUSED; int32_t r[4]; rect_get(a[1], r); rect_put(a[0], r); return 1; }
H(SetRect) { UNUSED; int32_t r[4] = {(int32_t)a[1], (int32_t)a[2], (int32_t)a[3], (int32_t)a[4]}; rect_put(a[0], r); return 1; }
H(SetRectEmpty) { UNUSED; int32_t z[4] = {0, 0, 0, 0}; rect_put(a[0], z); return 1; }
H(IsRectEmpty) { UNUSED; int32_t r[4]; rect_get(a[0], r); return r[0] >= r[2] || r[1] >= r[3]; }
H(EqualRect) { UNUSED; int32_t x[4], y[4]; rect_get(a[0], x); rect_get(a[1], y); return !memcmp(x, y, 16); }
H(PtInRect)
{
    UNUSED;
    int32_t r[4];
    rect_get(a[0], r);
    int32_t x = (int32_t)a[1], y = (int32_t)a[2];
    return x >= r[0] && x < r[2] && y >= r[1] && y < r[3];
}
H(IntersectRect)
{
    UNUSED;
    int32_t x[4], y[4], r[4];
    rect_get(a[1], x); rect_get(a[2], y);
    r[0] = x[0] > y[0] ? x[0] : y[0];
    r[1] = x[1] > y[1] ? x[1] : y[1];
    r[2] = x[2] < y[2] ? x[2] : y[2];
    r[3] = x[3] < y[3] ? x[3] : y[3];
    rect_put(a[0], r);
    return r[0] < r[2] && r[1] < r[3];
}
H(UnionRect)
{
    UNUSED;
    int32_t x[4], y[4], r[4];
    rect_get(a[1], x); rect_get(a[2], y);
    r[0] = x[0] < y[0] ? x[0] : y[0];
    r[1] = x[1] < y[1] ? x[1] : y[1];
    r[2] = x[2] > y[2] ? x[2] : y[2];
    r[3] = x[3] > y[3] ? x[3] : y[3];
    rect_put(a[0], r);
    return 1;
}
H(OffsetRect) { UNUSED; int32_t r[4]; rect_get(a[0], r); r[0] += (int32_t)a[1]; r[1] += (int32_t)a[2]; r[2] += (int32_t)a[1]; r[3] += (int32_t)a[2]; rect_put(a[0], r); return 1; }
H(InflateRect) { UNUSED; int32_t r[4]; rect_get(a[0], r); r[0] -= (int32_t)a[1]; r[1] -= (int32_t)a[2]; r[2] += (int32_t)a[1]; r[3] += (int32_t)a[2]; rect_put(a[0], r); return 1; }

H(GetMenuItemCount) { UNUSED; return 0; }
H(GetMenuItemID) { UNUSED; return 0; }
H(GetSubMenu) { UNUSED; return 0; }
H(GetMenu) { UNUSED; return 0; }
H(GetSystemMenu) { UNUSED; return 0; }
H(GetTopWindow) { UNUSED; return 0; }
H(GetDlgItem) { UNUSED; return 0; }
H(GetWindowThreadProcessId) { UNUSED; if (a[1]) w32(a[1], 0x100); return 0x104; }
H(MapVirtualKeyA) { UNUSED; return 0; }
H(GetDialogBaseUnits) { UNUSED; return 0x00100008; }
H(GetWindowDC) { UNUSED; return 0x2000; }
H(GetDCEx) { UNUSED; return 0x2000; }
H(BeginPaint) { UNUSED; wzero(a[1], 64); w32(a[1], 0x2000); return 0x2000; }
H(EndPaint) { UNUSED; return 1; }
H(ShowCursor) { UNUSED; return 0; }
H(ClipCursor) { UNUSED; return 1; }
H(MessageBeep) { UNUSED; return 1; }
H(SetCursorPos) { UNUSED; return 1; }
H(WindowFromPoint) { UNUSED; return 0; }
H(GetClassInfoExA) { UNUSED; return 0; }
H(GetWindowPlacement) { UNUSED; wzero(a[1], 44); return 0; }
H(SetWindowPlacement) { UNUSED; return 0; }
H(GetScrollInfo) { UNUSED; return 0; }
H(SetScrollInfo) { UNUSED; return 0; }
H(ShowScrollBar) { UNUSED; return 1; }


/* ---- GDI text and font calls MFC 7.1 uses while laying out controls */
H(CreateFontA) { UNUSED; return 0x2104; }
H(GetTextExtentPoint32A)
{
    UNUSED;
    char s[1024];
    size_t n = host_cstr(a[1], s, sizeof s);
    w32(a[2] + 0, (uint32_t)(n * 8));
    w32(a[2] + 4, 16);
    return 1;
}
H(GetTextMetricsA)
{
    UNUSED;
    wzero(a[1], 60);
    w32(a[1] + 0, 16);                /* tmHeight */
    w32(a[1] + 4, 12);                /* tmAscent */
    w32(a[1] + 8, 4);                 /* tmDescent */
    w32(a[1] + 12, 2);                /* tmInternalLeading */
    w32(a[1] + 16, 0);                /* tmExternalLeading */
    w32(a[1] + 20, 8);                /* tmAveCharWidth */
    w32(a[1] + 24, 8);                /* tmMaxCharWidth */
    w32(a[1] + 28, 400);              /* tmWeight */
    w16(a[1] + 48, 32);               /* tmFirstChar */
    w16(a[1] + 50, 255);              /* tmLastChar */
    w16(a[1] + 52, 63);               /* tmDefaultChar */
    w16(a[1] + 54, 32);               /* tmBreakChar */
    w16(a[1] + 58, 96);               /* tmDigitizedAspectX */
    w16(a[1] + 60, 96);               /* tmDigitizedAspectY */
    return 1;
}
H(TextOutA) { UNUSED; return 1; }
H(ExtTextOutA) { UNUSED; return 1; }
H(DrawTextExA) { UNUSED; return 0; }
H(GetTextFaceA)
{
    UNUSED;
    const char *s = "Arial";
    size_t n = strlen(s);
    if (a[2] == 0)
        return (uint32_t)n;
    if (n > a[2] - 1)
        n = a[2] - 1;
    memcpy(gptr(a[1]), s, n);
    gptr(a[1])[n] = 0;
    return (uint32_t)n;
}
H(GetCharWidthA) { UNUSED; if (a[3]) wzero(a[3], 4u * (a[2] - a[1] + 1)); return 1; }
H(SetTextAlign) { UNUSED; return 0; }
H(GetTextAlign) { UNUSED; return 0; }
H(GetBkMode) { UNUSED; return 1; }
H(GetBkColor) { UNUSED; return 0x00FFFFFF; }
H(GetTextColor) { UNUSED; return 0; }
H(SetROP2) { UNUSED; return 13; }
H(GetROP2) { UNUSED; return 13; }
H(SetPolyFillMode) { UNUSED; return 1; }
H(GetPolyFillMode) { UNUSED; return 1; }
H(SetStretchBltMode) { UNUSED; return 3; }
H(GetStretchBltMode) { UNUSED; return 3; }
H(SaveDC) { UNUSED; return 1; }
H(RestoreDC) { UNUSED; return 1; }
H(RectVisible) { UNUSED; return 1; }
H(PtVisible) { UNUSED; return 1; }
H(GetClipBox) { UNUSED; int32_t r[4] = {0, 0, (int32_t)SCREEN[0], (int32_t)SCREEN[1]}; rect_put(a[1], r); return 1; }
H(GetDCOrgEx) { UNUSED; w32(a[0], 0); w32(a[0] + 4, 0); return 1; }
H(CreateSolidBrush) { UNUSED; return 0x2105; }
H(CreatePen) { UNUSED; return 0x2106; }
H(CreateRectRgn) { UNUSED; return 0x2107; }
H(CreateRectRgnIndirect) { UNUSED; return 0x2107; }
H(DeleteMetaFile) { UNUSED; return 1; }
H(PlayMetaFile) { UNUSED; return 1; }
H(EnumMetaFile) { UNUSED; return 1; }
H(SetPixel) { UNUSED; return 0; }
H(GetPixel) { UNUSED; return 0; }
H(LineTo) { UNUSED; return 1; }
H(MoveToEx) { UNUSED; if (a[2]) { w32(a[2], 0); w32(a[2] + 4, 0); } return 1; }
H(Rectangle) { UNUSED; return 1; }
H(Ellipse) { UNUSED; return 1; }
H(PatBlt) { UNUSED; return 1; }
H(StretchDIBits) { UNUSED; return 1; }
H(StretchBlt) { UNUSED; return 1; }
H(SetBrushOrgEx) { UNUSED; if (a[3]) { w32(a[3], 0); w32(a[3] + 4, 0); } return 1; }


/* ---- dialog and menu calls MFC's start-up may reach */
/* The test build reaches MFC's CDialog::DoModal only when the Video Settings are incomplete: with
 * complete saved settings and -nodialog the exe skips the startup dialog (0x401400).  A real modal
 * dialog needs a window manager and a message pump, so the HLE declines; MP2_DIALOG_TRACE=1 prints
 * where the request came from, which is what the bring-up needs. */
H(CreateDialogIndirectParamA)
{
    if (getenv("MP2_DIALOG_TRACE")) {
        fprintf(stderr, "[dlg] tmpl=%08x parent=%08x proc=%08x param=%08x\n", a[1], a[2], a[3], a[4]);
        for (int i = 0; i < 96; i++) {
            uint32_t v;
            memcpy(&v, gptr(c->r[ESP] + 4 * (uint32_t)i), 4);
            const char *at = host_module_at(v);
            if (strchr(at, '+') && v >= 0x400000)
                fprintf(stderr, "  [%02x] %08x %s\n", 4 * i, v, at);
        }
    }
    UNUSED;
    return 0;
}
H(EndDialog) { UNUSED; return 1; }
H(SendDlgItemMessageA) { UNUSED; return 0; }
H(GetDlgItemTextA) { UNUSED; if (a[2]) gptr(a[1])[0] = 0; return 0; }
H(SetDlgItemTextA) { UNUSED; return 1; }
H(CheckDlgButton) { UNUSED; return 1; }
H(IsDlgButtonChecked) { UNUSED; return 0; }
H(GetDlgItemInt) { UNUSED; if (a[3]) w32(a[3], 0); return 0; }
H(SetDlgItemInt) { UNUSED; return 1; }
H(MapDialogRect) { UNUSED; w32(a[1], a[1]); return 1; }
H(CreatePopupMenu) { UNUSED; return 0x3004; }
H(CreateMenu) { UNUSED; return 0x3004; }
H(AppendMenuA) { UNUSED; return 1; }
H(InsertMenuA) { UNUSED; return 1; }
H(InsertMenuItemA) { UNUSED; return 1; }
H(SetMenu) { UNUSED; return 1; }
H(DestroyMenu) { UNUSED; return 1; }
H(EnableMenuItem) { UNUSED; return 0; }
H(CheckMenuItem) { UNUSED; return 0; }
H(GetMenuState) { UNUSED; return 0xFFFFFFFF; }
H(GetMenuStringA) { UNUSED; return 0; }
H(GetMenuItemInfoA) { UNUSED; return 0; }
H(TrackPopupMenu) { UNUSED; return 0; }
H(TrackPopupMenuEx) { UNUSED; return 0; }
H(DrawMenuBar) { UNUSED; return 1; }
H(SetWindowRgn) { UNUSED; return 1; }
H(ValidateRect) { UNUSED; return 1; }
H(InvalidateRgn) { UNUSED; return 1; }
H(GetUpdateRgn) { UNUSED; return 0; }
H(BeginDeferWindowPos) { UNUSED; return 0; }
H(EndDeferWindowPos) { UNUSED; return 1; }
H(DeferWindowPos) { UNUSED; return 0; }

const HleDef hle_user32[] = {
    {U, "GetSystemMetrics", 1, STDCALL, GetSystemMetrics},
    {U, "GetDC", 1, STDCALL, GetDC},
    {U, "ReleaseDC", 2, STDCALL, Return1},
    {U, "GetSysColor", 1, STDCALL, GetSysColor},
    {U, "GetSysColorBrush", 1, STDCALL, GetSysColorBrush},
    {U, "LoadCursorA", 2, STDCALL, LoadCursorA},
    {U, "LoadIconA", 2, STDCALL, LoadIconA},
    {U, "LoadAcceleratorsA", 2, STDCALL, LoadAcceleratorsA},
    {U, "GetCursorPos", 1, STDCALL, Return0},
    {U, "RegisterWindowMessageA", 1, STDCALL, RegisterWindowMessageA},
    {U, "RegisterClipboardFormatA", 1, STDCALL, RegisterClipboardFormatA},
    {U, "CharNextA", 1, STDCALL, CharNextA},
    {U, "MessageBoxA", 4, STDCALL, MessageBoxA},
    {U, "LoadStringA", 4, STDCALL, LoadStringA},
    {U, "SystemParametersInfoA", 4, STDCALL, Return1},
    {G, "GetDeviceCaps", 2, STDCALL, GetDeviceCaps},
    {U, "FindWindowA", 2, STDCALL, Return0},
    {U, "GetDesktopWindow", 0, STDCALL, GetDesktopWindow},
    {U, "GetLastActivePopup", 1, STDCALL, GetLastActivePopup},
    {U, "IsIconic", 1, STDCALL, Return0},
    {U, "RedrawWindow", 4, STDCALL, Return1},
    {U, "SetCursor", 1, STDCALL, Return0},
    {U, "TranslateAcceleratorA", 3, STDCALL, Return0},
    {U, "FillRect", 3, STDCALL, Return1},
    {U, "DrawTextA", 5, STDCALL, Return0},
    {U, "DrawTextW", 5, STDCALL, Return0},
    {U, "wsprintfA", 2, CDECL, wsprintfA},
    {G, "CreateCompatibleDC", 1, STDCALL, Return2100},
    {G, "CreateCompatibleBitmap", 3, STDCALL, Return2101},
    {G, "DeleteDC", 1, STDCALL, Return1},
    {G, "DeleteObject", 1, STDCALL, Return1},
    {G, "SelectObject", 2, STDCALL, Return2102},
    {G, "SetBkColor", 2, STDCALL, Return0},
    {G, "SetBkMode", 2, STDCALL, Return1},
    {G, "SetTextColor", 2, STDCALL, Return0},
    {G, "SetMapMode", 2, STDCALL, Return1},
    {G, "GetMapMode", 1, STDCALL, Return1},
    {G, "BitBlt", 9, STDCALL, Return1},
    {G, "CreateFontIndirectA", 1, STDCALL, Return2103},
    {G, "GetObjectA", 3, STDCALL, Return0},
    {G, "CreateDIBSection", 6, STDCALL, CreateDIBSection},
    {G, "GetDIBits", 7, STDCALL, GetDIBits},
    {U, "CopyRect", 2, STDCALL, CopyRect},
    {U, "SetRect", 5, STDCALL, SetRect},
    {U, "SetRectEmpty", 1, STDCALL, SetRectEmpty},
    {U, "IsRectEmpty", 1, STDCALL, IsRectEmpty},
    {U, "EqualRect", 2, STDCALL, EqualRect},
    {U, "PtInRect", 3, STDCALL, PtInRect},
    {U, "IntersectRect", 3, STDCALL, IntersectRect},
    {U, "UnionRect", 3, STDCALL, UnionRect},
    {U, "OffsetRect", 3, STDCALL, OffsetRect},
    {U, "InflateRect", 3, STDCALL, InflateRect},
    {U, "GetMenuItemCount", 1, STDCALL, GetMenuItemCount},
    {U, "GetMenuItemID", 2, STDCALL, GetMenuItemID},
    {U, "GetSubMenu", 2, STDCALL, GetSubMenu},
    {U, "GetMenu", 1, STDCALL, GetMenu},
    {U, "GetSystemMenu", 2, STDCALL, GetSystemMenu},
    {U, "GetTopWindow", 1, STDCALL, GetTopWindow},
    {U, "GetDlgItem", 2, STDCALL, GetDlgItem},
    {U, "GetWindowThreadProcessId", 2, STDCALL, GetWindowThreadProcessId},
    {U, "MapVirtualKeyA", 2, STDCALL, MapVirtualKeyA},
    {U, "GetDialogBaseUnits", 0, STDCALL, GetDialogBaseUnits},
    {U, "GetWindowDC", 1, STDCALL, GetWindowDC},
    {U, "GetDCEx", 3, STDCALL, GetDCEx},
    {U, "BeginPaint", 2, STDCALL, BeginPaint},
    {U, "EndPaint", 2, STDCALL, EndPaint},
    {U, "ShowCursor", 1, STDCALL, ShowCursor},
    {U, "ClipCursor", 1, STDCALL, ClipCursor},
    {U, "MessageBeep", 1, STDCALL, MessageBeep},
    {U, "SetCursorPos", 2, STDCALL, SetCursorPos},
    {U, "WindowFromPoint", 2, STDCALL, WindowFromPoint},
    {U, "GetClassInfoExA", 3, STDCALL, GetClassInfoExA},
    {U, "GetWindowPlacement", 2, STDCALL, GetWindowPlacement},
    {U, "SetWindowPlacement", 2, STDCALL, SetWindowPlacement},
    {U, "GetScrollInfo", 3, STDCALL, GetScrollInfo},
    {U, "SetScrollInfo", 4, STDCALL, SetScrollInfo},
    {U, "ShowScrollBar", 3, STDCALL, ShowScrollBar},
    {G, "CreateFontA", 14, STDCALL, CreateFontA},
    {G, "GetTextExtentPoint32A", 4, STDCALL, GetTextExtentPoint32A},
    {G, "GetTextMetricsA", 2, STDCALL, GetTextMetricsA},
    {G, "TextOutA", 5, STDCALL, TextOutA},
    {G, "ExtTextOutA", 8, STDCALL, ExtTextOutA},
    {G, "DrawTextExA", 6, STDCALL, DrawTextExA},
    {G, "GetTextFaceA", 3, STDCALL, GetTextFaceA},
    {G, "GetCharWidthA", 4, STDCALL, GetCharWidthA},
    {G, "SetTextAlign", 2, STDCALL, SetTextAlign},
    {G, "GetTextAlign", 1, STDCALL, GetTextAlign},
    {G, "GetBkMode", 1, STDCALL, GetBkMode},
    {G, "GetBkColor", 1, STDCALL, GetBkColor},
    {G, "GetTextColor", 1, STDCALL, GetTextColor},
    {G, "SetROP2", 2, STDCALL, SetROP2},
    {G, "GetROP2", 1, STDCALL, GetROP2},
    {G, "SetPolyFillMode", 2, STDCALL, SetPolyFillMode},
    {G, "GetPolyFillMode", 1, STDCALL, GetPolyFillMode},
    {G, "SetStretchBltMode", 2, STDCALL, SetStretchBltMode},
    {G, "GetStretchBltMode", 1, STDCALL, GetStretchBltMode},
    {G, "SaveDC", 1, STDCALL, SaveDC},
    {G, "RestoreDC", 2, STDCALL, RestoreDC},
    {G, "RectVisible", 2, STDCALL, RectVisible},
    {G, "PtVisible", 3, STDCALL, PtVisible},
    {G, "GetClipBox", 2, STDCALL, GetClipBox},
    {G, "GetDCOrgEx", 2, STDCALL, GetDCOrgEx},
    {G, "CreateSolidBrush", 1, STDCALL, CreateSolidBrush},
    {G, "CreatePen", 3, STDCALL, CreatePen},
    {G, "CreateRectRgn", 4, STDCALL, CreateRectRgn},
    {G, "CreateRectRgnIndirect", 1, STDCALL, CreateRectRgnIndirect},
    {G, "DeleteMetaFile", 1, STDCALL, DeleteMetaFile},
    {G, "PlayMetaFile", 2, STDCALL, PlayMetaFile},
    {G, "EnumMetaFile", 3, STDCALL, EnumMetaFile},
    {G, "SetPixel", 4, STDCALL, SetPixel},
    {G, "GetPixel", 3, STDCALL, GetPixel},
    {G, "LineTo", 3, STDCALL, LineTo},
    {G, "MoveToEx", 4, STDCALL, MoveToEx},
    {G, "Rectangle", 5, STDCALL, Rectangle},
    {G, "Ellipse", 5, STDCALL, Ellipse},
    {G, "PatBlt", 6, STDCALL, PatBlt},
    {G, "StretchDIBits", 14, STDCALL, StretchDIBits},
    {G, "StretchBlt", 11, STDCALL, StretchBlt},
    {G, "SetBrushOrgEx", 4, STDCALL, SetBrushOrgEx},
    {U, "CreateDialogIndirectParamA", 5, STDCALL, CreateDialogIndirectParamA},
    {U, "EndDialog", 2, STDCALL, EndDialog},
    {U, "SendDlgItemMessageA", 5, STDCALL, SendDlgItemMessageA},
    {U, "GetDlgItemTextA", 3, STDCALL, GetDlgItemTextA},
    {U, "SetDlgItemTextA", 3, STDCALL, SetDlgItemTextA},
    {U, "CheckDlgButton", 3, STDCALL, CheckDlgButton},
    {U, "IsDlgButtonChecked", 2, STDCALL, IsDlgButtonChecked},
    {U, "GetDlgItemInt", 4, STDCALL, GetDlgItemInt},
    {U, "SetDlgItemInt", 4, STDCALL, SetDlgItemInt},
    {U, "MapDialogRect", 2, STDCALL, MapDialogRect},
    {U, "CreatePopupMenu", 0, STDCALL, CreatePopupMenu},
    {U, "CreateMenu", 0, STDCALL, CreateMenu},
    {U, "AppendMenuA", 4, STDCALL, AppendMenuA},
    {U, "InsertMenuA", 5, STDCALL, InsertMenuA},
    {U, "InsertMenuItemA", 4, STDCALL, InsertMenuItemA},
    {U, "SetMenu", 2, STDCALL, SetMenu},
    {U, "DestroyMenu", 1, STDCALL, DestroyMenu},
    {U, "EnableMenuItem", 3, STDCALL, EnableMenuItem},
    {U, "CheckMenuItem", 3, STDCALL, CheckMenuItem},
    {U, "GetMenuState", 3, STDCALL, GetMenuState},
    {U, "GetMenuStringA", 5, STDCALL, GetMenuStringA},
    {U, "GetMenuItemInfoA", 4, STDCALL, GetMenuItemInfoA},
    {U, "TrackPopupMenu", 7, STDCALL, TrackPopupMenu},
    {U, "TrackPopupMenuEx", 6, STDCALL, TrackPopupMenuEx},
    {U, "DrawMenuBar", 1, STDCALL, DrawMenuBar},
    {U, "SetWindowRgn", 3, STDCALL, SetWindowRgn},
    {U, "ValidateRect", 2, STDCALL, ValidateRect},
    {U, "InvalidateRgn", 3, STDCALL, InvalidateRgn},
    {U, "GetUpdateRgn", 3, STDCALL, GetUpdateRgn},
    {U, "BeginDeferWindowPos", 1, STDCALL, BeginDeferWindowPos},
    {U, "EndDeferWindowPos", 1, STDCALL, EndDeferWindowPos},
    {U, "DeferWindowPos", 7, STDCALL, DeferWindowPos},
    {NULL, NULL, 0, 0, NULL},
};
