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

The CRT's `_initterm` loop (`msvcr71+0x1da3`) walks a table at `msvcr71` RVA `0x4b01c`
(`.data`). The entry it reads is `0x7c34b01c` (`msvcr71` RVA `0xb01c`), which is a **real
function** in `.text` (`xor eax, eax; ...`) that the linear walk of `f_7c34af54` swallowed.
The table is filled at run time, so the static address-taken/relocation scan never sees the
pointer. Adding `0x7c34b01c` to `--aux-entries-file` is the fix: it is code, so `build.py` lifts
it as a separate entry and `lift_call_ret` finds it in the table.

## 2026-11-09 — full lift and the real exe entry

The 27-module lift is **67,033 entries / 49 MB** (`build-lift/liblifted_game.dylib`).  With it,
`mp2host` runs every DllMain (`x_shareddb`, `x_helpers`, `x_message`, `x_level`,
`x_levelruntime`, `x_physicalsimulation`, `x_audio`, `x_modes`, `x_basicmodes`, `x_input`,
`x_gameobjects`, `kf2`, `psyslib`, `t_graph`, `sysinfo`, … all return 1) and calls the exe entry
point `0x4d34f0`.

MFC creates its window (`RegisterClassA`, `CreateWindowExA`, `SendMessageA(WM_SETICON)`), then
start-up reaches `rlmfc.dll+0x17700` — the one rlmfc function that had been dropped for a
`loope`.  LOOP/LOOPE/LOOPNE are now lifted; the next full build removes that drop.

The full library also carries the SSE/3DNow additions (`movd`, `movlps/hps`, packed/scalar
float ops, `shufps`, `punpck*`, `pfmul/pfadd/pswapd`) needed by the D3D8 driver and Bink.
Incremental full rebuilds are now cheap: `build_game.py` only deletes the object dir with
`--clean`.

Next after the rebuild: run without `--no-plugins`, and follow the first missing import or
dropped-function address.  The D3D8 driver is the next major subsystem.

## 2026-11-10 — past the startup dialog: the engine and the Bink intro

The run had been stopping at the MFC startup dialog because `CreateDialogIndirectParamA` was
the NULL stub.  The dialog was a symptom, not the cause: `-nodialog` clears the "dialog enabled"
byte (`0x53e8ab`, default 1 in `.data`), and `CMaxPayneApp` then asks `0x40aad0` whether the
saved Video Settings are complete before skipping the dialog.  `0x40aad0` reads
`HKCU\Software\Remedy Entertainment\Max Payne 2\Video Settings` — **with spaces** — while the
host seeded `...\MaxPayne2`.  The registry store showed the game itself creating
`max payne 2\video settings` next to the empty seeded key, which settled it.

With `APP_KEY` corrected, `0x40aad0` finds `Driver`, `Display Width/Height`,
`Display Bits Per Pixel`, `CPU Driver` and `HW Acceleration Level`, and `InitInstance` goes
straight from the driver step (`0x401490`) to the engine step (`0x403d90`) without any dialog.
From there the run:

1. creates the D3D8 device and enumerates formats,
2. opens the intro movie with Bink (two worker threads it never gets, since the host is
   single-threaded: `CreateThread` logs them and returns a handle),
3. decodes frames and copies them into a 640x480 texture (`LockRect`/`UnlockRect`),
4. starts the DirectSound buffer for the movie audio,
5. enters the driver's texture/surface set-up (`0x114232a0`) — which was dropped for a
   throwing static initialiser followed by a jump table (see `NORETURN_TARGETS`),
6. then calls `0x437f0000` (the float 255.0f) as code.

Two translator additions were needed before this: the MMX integer lanes binkw32's colour
converters use (`movd`, `paddw/paddsw/psubusw`, `pmullw/pmulhw`, `por/pxor`, the shifts,
`punpck*`), and binding binkw32's internal `memcpy` (`RVA 0x65b0`, reached through a runtime
function table) to the native helper — `lift_crt_bind` now keeps one site per (address, base)
pair, so msvcr71's import and binkw32's copy both use `crt_memcpy`.

### The current frontier: `0x437f0000`

A call to `0x437f0000` is a call through a float, so a structure the driver reads is not what it
expects.  The last D3D8 calls are `IDirect3DTexture8::GetSurfaceLevel`,
`IDirect3DSurface8::GetDesc` and `GetDevice`, and the guest stack has
`e2_d3d8_driver_mfc.dll+0x2254b` (right after `0x229394`, the texture upload) on it.  The next
step is to trace what the driver does with the level pointer `GetSurfaceLevel` returns (the
`D3DSURFACE_DESC` fields were checked: Type = 1 is `D3DRTYPE_SURFACE`, Size = pitch*height), and
to look at the two driver functions still dropped in that area (`0x1142f553`, which needs `psraw`/`packuswb`, and
`0x1142f6a1`, a `jmp eax` dispatcher).
