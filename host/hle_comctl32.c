/* COMCTL32 for the native host.  MFC loads it at start-up for InitCommonControls and the
 * mouse-leave tracking; the host has no real common controls, but the success returns are
 * enough for the shell's dialog/window setup. */
#include <string.h>

#include "host.h"

#define C "COMCTL32.DLL"
#define H(name) static uint32_t name(CPU *c, const uint32_t *a)
#define UNUSED (void)c, (void)a

H(InitCommonControlsEx) { UNUSED; return 1; }
H(InitCommonControls) { UNUSED; return 0; }
H(TrackMouseEvent) { UNUSED; return 1; }
H(ImageList_Create) { UNUSED; return 0; }
H(ImageList_Destroy) { UNUSED; return 1; }
H(ImageList_Add) { UNUSED; return 0; }
H(ImageList_GetImageCount) { UNUSED; return 0; }
H(ImageList_SetBkColor) { UNUSED; return 0; }
H(ImageList_Draw) { UNUSED; return 0; }
H(ImageList_ReplaceIcon) { UNUSED; return 0; }

HleDef hle_comctl32[] = {
    {C, "InitCommonControlsEx", 1, STDCALL, InitCommonControlsEx},
    {C, "InitCommonControls", 0, STDCALL, InitCommonControls},
    {C, "_TrackMouseEvent", 1, STDCALL, TrackMouseEvent},
    {C, "ImageList_Create", 5, STDCALL, ImageList_Create},
    {C, "ImageList_Destroy", 1, STDCALL, ImageList_Destroy},
    {C, "ImageList_Add", 3, STDCALL, ImageList_Add},
    {C, "ImageList_GetImageCount", 1, STDCALL, ImageList_GetImageCount},
    {C, "ImageList_SetBkColor", 2, STDCALL, ImageList_SetBkColor},
    {C, "ImageList_Draw", 6, STDCALL, ImageList_Draw},
    {C, "ImageList_ReplaceIcon", 3, STDCALL, ImageList_ReplaceIcon},
    {NULL, NULL, 0, 0, NULL},
};
