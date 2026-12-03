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

### `0x437f0000`: `GetDevice` was a no-op

The call through the float `255.0f` was a stale pointer, not a bad structure.  The driver's
texture upload (`DRV_convertToDDS` -> `0x11429394`) asks a surface for its device and then calls
`CopyRects` on it:

```
mov eax, [surface]          ; its vtable
mov edx, [eax + 0x20]       ; GetDesc
...
call [eax + 0xc]            ; GetDevice(this, &device)
...
call [ecx + 0x70]           ; CopyRects(this = *&device, ...)
```

`IDirect3DSurface8::GetDevice` was served by the generic "every method, D3D_OK" fallback, so the
local kept the *surface* pointer; the next virtual call then read slot 28 of an 11-slot vtable —
past its end, into the `255.0f` constant that follows it in the heap.  `GetDevice` now writes the
device (`hle_d3d8.c`), `CopyRects` and `UpdateTexture` are implemented (a rect copy between two
surfaces of one format, block formats included), and the objects the HLE creates live in their own
arena outside the guest heap (`host_obj_alloc`).

Two more D3D8 additions came out of the same run: `DebugSetMute` was already cdecl, and the driver
resolves `ValidateVertexShader`/`ValidatePixelShader` through `GetProcAddress` and declares them
with the shader pointer as the only argument, so both are cdecl stubs that accept the shader.

## 2026-11-10 — the game runs its frame loop

With the D3D8 fixes in place the run went further and then stopped on `msvcr71.dll+0x539f` —
`floor`, reached from the driver's coordinate math.  msvcr71's `floor`/`ceil`/`trunc` are SSE2
(`psrlq`/`psllq`/`psubd` on xmm registers, `cmpltpd`/`cmpnlepd`, `addsd`/`subsd`, `movq`,
`ucomisd`), and the lifter had only the MMX/SSE instructions binkw32 needed.  `lift/ops_sse.py`
now covers the SSE2 set the CRT uses — packed-double arithmetic, packed integer lanes on xmm,
the scalar-double compares, `cvtsi2sd`/`cvtdq2pd`/`cvtsd2si`/`cvtsd2ss`/`cvtss2sd`, `pshufd`,
`pcmpeq*`/`pcmpgt*`, `pmovmskb`, `pinsrw`, `pmin*`/`pmax*`, `pextrw`, `xorpd`/`xorps` — and
`ops_string` hands the `movsd`/`cmpsd` mnemonics back to it when they are the SSE forms (capstone
spells the string and the SSE instruction the same way).  That lifted `floor`, `log`, `log10`,
`exp`, `pow` and `atan`; msvcr71 went from 1,709 to 1,726 lifted functions.

The next stop was `grphmfc.dll+0x6a60`, `G_Image::loadJPG`, which is excluded from lifting because
it calls `_setjmp3` (libjpeg's error handler).  A lifted `longjmp` cannot work: it sets the guest
`ESP` and jumps into the middle of a function whose C frame — and every frame between — is still
on the host stack.  `x86c.DEAD_FRAMES` solves that by making every frame return early, but it is a
whole-build mode; instead the runtime now serves `_setjmp3`, `_setjmp` and `longjmp` natively
(`crt.c`): `setjmp` records the host `jmp_buf` keyed by the guest buffer together with the guest
registers the real one restores, and `longjmp` restores them and lets the host's `longjmp` unwind
the C frames, which resumes the lifted caller right after the `call`.  The setjmp users therefore
lift by default (`build.py --keep-setjmp` restores the old behaviour); that is the 16 functions
that were "kept emulated" (2 in grphmfc, 8 in the driver, 6 in `X_PhysicalSimulationMFC`).

The run then reached the frame function:

```
running 3 frames of the main loop
frame 2 is the last: WM_QUIT posted
process exit code 0: no fault
HLE calls: 259,083,345 direct ...
```

The intro movie plays (736 `Present`s in the first frame), JPEG and DXT textures load, the game
draws with `DrawPrimitiveUP`/`DrawIndexedPrimitiveUP` and exits through `ExitInstance`.  A capture
of a frame is written (`--capture DIR --capture-frames 0,1,2`), but `mpreplay` rejects it:
`TEXTURE level overruns`, because the capture writes a texture level as
`(width, height, pitch, size)` with `size = pitch * height` for ordinary surfaces, while a
block-compressed level's `pitch * height` is four times its size.  The renderer needs DXT (or the
capture needs to expand it to BGRA) before a frame can be shown.

### The current frontier: the renderer and the driver's software vertex path

1. **DXT textures in the capture/render path.**  The D3D8 capture record assumes uncompressed
   levels; `render/mprender.m` already refuses formats it cannot convert.  Either expand
   block-compressed levels to BGRA when the record is written, or teach `to_bgra`/`mpreplay` the
   DXT formats.
2. **The driver's 3DNow! vertex routines** still drop on memory-operand forms (`pfmul mm, [mem]`,
   `pfacc`, `pfrcp`, `pfrcpit1/2`, `pfrsqrt`, `pfrsqit1`) plus a few unresolved jump tables; they
   are the software T&L path, needed once the game draws a level rather than the intro.
3. **C++ exceptions.**  `RaiseException` still stops the host; the `throw`/`catch` path needs the
   `--dead-frames` build (`docs/exceptions.md`) now that setjmp no longer blocks the aux scan.

## 2026-12-03 — the lifter, checked without the game

This session ran on a Linux x86-64 machine with no game files and no macOS host, so it took the
items of the frontier that can be proven on synthetic code.  None of it has been through a lift
of the real modules yet; the next run on the Mac starts with a full re-lift.

### SIMD against a real CPU

Being on x86-64 turned out to be useful: the 32-bit encodings of MMX, SSE and SSE2 mean the same
in 64-bit mode, so the machine's own CPU is the reference.  `tests/simd_harness.py` assembles 814
instruction forms (every mnemonic the handlers accept, register and memory operands, mm and xmm),
runs each natively on six random states and records the state after it in
`tests/golden/simd.json`; the test lifts the same bytes, compiles the C and compares.  3DNow!
has no hardware any more, so those forms are checked against a Python model of AMD's definitions
(`pfrcp`/`pfrsqrt` exact, the Newton-Raphson steps `pfrcpit1`/`pfrsqit1`/`pfrcpit2` as moves,
which is what an exact first step leaves for them to do).

The first run of that test against the existing handlers: 301 forms rejected, 8 that did not
compile, 87 accepted and wrong.  The wrong ones were the kind that does not crash — `addss`
converting the source's bit pattern as an integer, packed float operations writing lane 0 only,
`packuswb` saturating as unsigned input, `shufpd` shuffling 32-bit lanes, `movss`/`movsd` loads
keeping the destination's upper lanes, `cvtsd2si` truncating instead of rounding.  The handlers
were rewritten as tables over value helpers in `lift/runtime/simd.h`, and all 814 forms now match.
Rounding follows the guest's MXCSR (`ldmxcsr`/`stmxcsr` are modelled), not the host's mode.

The dead-flag pass also had a hole: the SSE2 spellings `movsd`/`cmpsd` share their mnemonics with
the string instructions, so the pass took `movsd xmm, xmm` for a string move.  `x86c.flag_effect`
now treats the register forms as flag-neutral.

### Functions that never return

`NORETURN_TARGETS` was 26 driver addresses found by hand.  The inventory now derives the set: a
function none of whose paths reaches a return, and whose paths end in calls that do not return
(or in tail jumps to such functions), is marked `"noreturn"`; the pass repeats until nothing new
turns up, re-walking the callers so they stop at those calls, and `build.py` hands the marks to
the translator.  It refuses anything it cannot prove — an unresolved indirect jump, an
undecodable byte, or a function with a `try` block or an `__except`, since a catch can resume a
function that has no reachable `ret`.  `functions.py --no-noreturn` gives the old walk.

On a compiled test image (a throw helper, a wrapper, a switch whose default case calls the
wrapper) the old walk ran from the wrapper through the padding into the next two functions and
reported 364 bytes of code for 174; with the inference the four functions come out separately.

### Exception tables

See `docs/exceptions.md`: catch and unwind funclets are seeded from the `FuncInfo` records,
continuations that the inventory also lists get the owner's frame bound, and
`mp2recomp lift --dead-frames` builds its own continuation list.

### What to look at on the next run

1. `lifted.json` for `e2_d3d8_driver_mfc`: the 107 drops should fall to the functions with
   genuinely unresolved jump tables.
2. The per-module `functions that never return` and `C++ EH funclets` counts the inventory
   prints, and whether any module's lifted count went *down* (a wrongly inferred no-return
   function would cut its callers short; `--no-noreturn` on that module is the A/B switch).
3. The intro and the first frames, which exercise Bink's MMX converters and the CRT's SSE2 math
   through the rewritten handlers.
