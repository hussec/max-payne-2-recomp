# Bring-up log

## 2026-11-09 — the loader maps the whole game

The MAX PAYNE 2 host (`host/mp2host.c`, adapted from the Max Payne 1 `mphost`) now performs the
same boot sequence as the reference loader, with the MP2 module set:

```bash
MAXPAYNE2_DATA=/tmp/mp2data ./build/mp2host "$MP2_GAME_DIR" \
    --lib build-lift/liblifted_game.dylib --dump-images /tmp/mp2-images
```

Result with a placeholder library (only `rlmfc.dll` lifted; `--dump-images` stops before the
entry-point check, so the rest of the library is not needed):

```
imports bound to stubs: 905 (297 with a host handler, 12 served by the runtime, 596 missing)
loaded: msvcr71.dll@0x7c340000 msvcp71.dll@0x7c3a0000 mfc71.dll@0x5f400000
        oleacc.dll@0x7acc0000 rlmfc.dll@0x10000000 grphmfc.dll@0x10400000
        e2mfc.dll@0x10800000 sndmfc.dll@0x11000000 eax.dll@0x18e00000
        binkw32.dll@0x19000000 x_shareddbmfc.dll@0x12000000 ...
        maxpayne2.exe@0x400000
images written to /tmp/mp2-images
```

All 27 images are mapped, relocated and IAT-linked; the image dump is the input to
`tests/test_loader.py`, which compares it against `pefile`'s view of the files. The 905 stub
imports are the HLE work queue; `docs/hle-coverage.md` breaks them down and separates the
MFC-only providers (OLE, ODBC, WinINet, COMCTL32, …) that the game itself never imports.

### Two MP2-specific bugs found on the way

1. **Case-insensitive module names.** `load_module` matched the base map with `strcmp`, but
   `m->name` is lower-cased. Every `X_*`, `KF2`, `PSys`, `T_Graph` and `SysInfo` image silently
   fell back to its preferred base `0x10000000` and overwrote `rlmfc`. Fixed with
   `strcasecmp`; `doctor` now also checks the whole base map for overlaps.
2. **C++ names longer than 512 bytes.** `X_GameObjectsMFC.dll` exports (and the exe imports)
   a mangled `X_Character::construct` name of several hundred bytes. The loader's label buffer
   was 512 bytes, so the import was looked up under a truncated name and became a stub. The
   buffer is now 2,048 bytes; zero peer exports are missed.

### What still blocks the exe entry point

`mp2host` refuses to call the exe entry unless every loaded module's entry point is in the
library. The next step is a full lift:

```bash
.venv/bin/python -m mp2recomp lift --group all -j 8
```

The first run should be done without `--dead-frames` to get past the compiler, then with the
continuation list (`lift/aux_continuations.txt`) for C++ exceptions. The drop list from the
full lift is the lifter work queue; the import report is the HLE work queue.
