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

## 2026-11-09 — the exe entry reaches the MSVC 7.1 CRT

The startup library (runtime + core + exe) is 33,100 entries / 22 MB and builds in about ten
minutes. Running it with the plugins stubbed:

```bash
MAXPAYNE2_DATA=/tmp/mp2-data ./build/mp2host "$MP2_GAME_DIR" \
    --lib build-lift/libstartup.dylib --no-plugins --frames 1
```

The first attempt stopped at `msvcr71.dll+0x21a2`: an internal CRT start-up helper that only the
gap scan finds. `--no-gap` is now limited to `mfc71.dll`; the CRT DLLs are scanned fully (3 s).

The next attempts exposed two HLE gaps that are specific to MP2's newer CRT:

1. **`GetModuleHandleA("kernel32.dll")` must not return NULL.** MSVC 7.1 checks for the Vista
   FLS API with `GetModuleHandleA`/`GetProcAddress`. Returning NULL made the CRT take a path
   that calls an uninitialised function pointer (the `call_guest(0)` above). The host now
   returns a fake HLE module base for system DLLs, and `GetProcAddress("Fls*")` deliberately
   returns NULL so the CRT uses its TLS fallback (as on XP).
2. **`InitializeCriticalSectionAndSpinCount`** is imported by `msvcr71` and was missing; it now
   succeeds (the runtime's critical-section fast path is a no-op in this single-threaded host).

With those, the entry point runs the CRT's locale/encoding setup
(`MultiByteToWideChar`, `GetStringTypeW`, `LCMapStringW`, `GetSystemTimeAsFileTime`) and stops at
`msvcr71.dll+0x4b01c`, a pointer into `.data` reached from the CRT's initializer table. That is
the current frontier. It is the point where the emulator oracle is needed: compare the table and
the `_initterm` callback sequence against the reference run, then either fix the loader's table
relocation or the HLE that feeds it.

### The 0x4b01c frontier, precisely

The CRT's `_initterm` loop (`msvcr71+0x1da3`) loads a function pointer from its initializer table
and calls it. The pointer is `0x7c34b01c` (`msvcr71` RVA `0x4b01c`), which the inventory does not
have as a function entry. It is not a gap-scan find and not marked address-taken: the linear walk
of the surrounding function (`f_7c34af54`) swallowed the bytes, and the table entry is in the
module's `.rdata`/`.data` tail rather than in a section the inventory treats as code. Adding it to
`--aux-entries-file` does not help because `build.py` refuses aux entries outside `image.is_code`.

The next step is an inventory rule (or a `--extra-entries` list that bypasses `is_code`) for
initializer-table targets, validated against the MP1 emulator oracle. That is a lifter-level fix,
not a host one.
