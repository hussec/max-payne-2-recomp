# Max Payne 2 recompilation — handoff

This file is the compacted state of the work. A fresh session should be able to continue from
here without the prior conversation.

## Objective

Native Apple Silicon macOS port of *Max Payne 2: The Fall of Max Payne* (Remedy, 2003) by **static
recompilation** of the original 32-bit x86 Windows binaries to arm64 C. Not Wine, not an emulator
in the shipped process. The user has the supported Steam/GOG 1.01 install at:

```
/Users/rushilv/Downloads/Max Payne 2 The Fall of Max Payne
```

(`MP2_GAME_DIR` points there for local runs. Never commit game files or generated C.)

The work follows the Max Payne 1 pipeline in `~/projects/max-payne-recomp`; the game-agnostic
lifter/runtime/host was vendored into `lift/` and `host/` under MIT (see `NOTICE.md`).

## What is done and verified

- **27-image module map** in `mp2recomp/modules.py`, non-overlapping guest bases, load order,
  hash gate (`mp2recomp check`, `tools/game-hashes.txt`). `doctor` says all 27 modules match and
  the base map has no overlaps.
- **Census** (`mp2recomp census`, committed as `docs/census.md`): 18,105 exports, 7,284 imports,
  RTTI classes, opcode sweep. **No SSE/MMX/3DNow!** in any game module; x87 only.
- **Lifter** (`lift/x86c.py`, `lift/functions.py`, `lift/build.py`, `lift/runtime/`): MP2 bases,
  `int3`/`ud2` → `lift_breakpoint`, `fdecstp`/`fincstp` supported, CRT gap scan. `rlmfc.dll`
  lifts 1,370/1,400 real functions (one drop: data decoded as code). The one-exe-drop list is in
  the build logs; three unresolved jump tables remain.
- **Startup library** `build-lift/libstartup.dylib`: runtime + core + exe, **33,100 entries**,
  22 MB, builds in ~10 minutes. (Generated, ignored by git.)
- **Loader** `host/mp2host.c`: maps, relocates and links all **27 images**, binds 7,284 imports
  (905 HLE stubs). `--dump-images` output is byte-identical to the PE files outside relocation/IAT
  dwords; `tests/test_loader.py` verifies every image, section, first relocation and IAT slot.
- **HLE** ported from MP1, plus MP2 additions: full base set for system DLLs, USER32 rect/menu/DC,
  GDI text/font, `VirtualQuery`, `GetSystemInfo`, profile/INI strings, wide paths, critical-section
  spin calls, and the MSVC 7.1 FLS fallback. 403/905 stubs have handlers; the rest are listed in
  `docs/hle-coverage.md`.
- **Exceptions:** `tools/continuations.py` scans MP2's FuncInfo/scope tables; 22 continuations are
  in `lift/aux_continuations.txt` (core + exe). `--dead-frames` is opt-in. See
  `docs/exceptions.md`.
- **The game runs:** the startup dialog is gone, the engine creates the D3D8 device, loads JPEG
  and DXT textures, plays the Bink intro movie, draws, and runs the frame function `0x4028a0`
  in a loop; `--frames 3` exits cleanly through `ExitInstance` with no fault.  See
  `docs/bring-up.md`.
- **Tests:** 18/18 pass with `MP2_GAME_DIR` set:
  `python -m unittest discover -s tests -v`.
- **Packaging** scripts exist (`make-app.sh`, `tools/package_app.sh`, `play.sh`), but the full
  plugin/driver lift is not done, so there is no playable `.app` yet.

## Current frontier

The full 27-module library is **67,244 entries / 49 MB** (51,779,768 bytes).  `mp2host` loads every module, runs
every DllMain, calls the exe entry `0x4d34f0`, and the game:

1. creates the D3D8 device and enumerates formats,
2. loads textures (DDS/DXT and JPEG through `G_Image::loadJPG`, whose libjpeg error handler uses
   `_setjmp3` — served natively, see below),
3. plays the Bink intro movie (frames decoded by MMX colour converters, uploaded into 640x480 and
   256x128 DXT1 textures, DirectSound buffer playing, 736 `Present`s in the first frame),
4. enters the frame function `0x4028a0` and runs it: `--frames 3` ends with `WM_QUIT`,
   `ExitInstance` and exit code 0 (`HLE calls: 259,083,345 direct`).

### What got us here (2026-11-10)

- **The startup dialog** was a wrong registry key: `HKCU\Software\Remedy Entertainment\Max Payne 2`
  (with spaces), not `MaxPayne2`.  `0x40aad0` (saved Video Settings complete) then passes and
  `InitInstance` goes straight from `0x401490` to `0x403d90`.
- **`0x437f0000`** (the float 255.0f called as code) was `IDirect3DSurface8::GetDevice` being a
  no-op: the driver kept the surface pointer where it expected the device, and its next call read
  slot 28 of an 11-slot vtable.  `GetDevice` writes the device now; `CopyRects`/`UpdateTexture`
  are implemented (same-format rect copies, block formats included); the HLE's objects live in
  their own arena (`host_obj_alloc`) instead of the guest heap.
- **`msvcr71!floor`** (and `log`, `log10`, `exp`, `pow`, `atan`) are SSE2; `lift/ops_sse.py` now
  covers the packed-double and packed-integer-on-xmm set the CRT uses.
- **`_setjmp3`/`longjmp`** are native helpers (`lift/runtime/crt.c`): a lifted `longjmp` cannot
  unwind the host stack, so the host's `setjmp`/`longjmp` do it, keyed by the guest buffer.
  `build.py` lifts the setjmp users by default now (`--keep-setjmp` for the old behaviour).

### Next steps, in order

1. **The capture/render path and DXT.**  `--capture DIR --capture-frames 0,1,2` writes MPD3
   files, but `mpreplay` stops with `TEXTURE level overruns`: a texture record carries
   `(w, h, pitch, size)` per level with `size = pitch * height`, which is four times too big for
   a block-compressed level (its `pitch` counts 4x4 blocks).  Either expand DXT levels to BGRA
   when the record is written (`host/hle_d3d8.c`, `hle_fast.c`) or teach `render/mprender.m`'s
   `to_bgra`/`mpreplay` the DXT formats.
2. **The driver's software T&L** still drops on 3DNow! memory operands (`pfmul mm, [mem]`,
   `pfacc`, `pfrcp`, `pfrcpit1/2`, `pfrsqrt`, `pfrsqit1`) and a few unresolved jump tables
   (107 dropped functions).  Needed to draw a level, not the intro.
3. **C++ exceptions**: `RaiseException` stops the host; the `throw`/`catch` path needs the
   `--dead-frames` build with the aux continuations (`docs/exceptions.md`), which setjmp no
   longer blocks.
4. **A general limitation to fix**: `NORETURN_TARGETS` (26 driver throw helpers) is a hand-written
   list; a second pass in the inventory (a function with no reachable `ret` that calls a known
   noreturn target is itself noreturn) would remove it and catch wrappers in other modules.

## Important addresses

| Symbol | VA |
|---|---:|
| PE entry point | `0x4d34f0` |
| `WinMain` | `0x4d39d8` |
| MFC71 `AfxWinMain` ordinal | `#1207` |
| `CMaxPayneApp::InitInstance` | `0x403f00` |
| `CMaxPayneApp::Run` | `0x403f70` |
| frame function (entry hook) | `0x4028a0` |
| `CMaxPayneGameWindow` vtable | `0x4e6bac` |
| registry key | `HKCU\Software\Remedy Entertainment\Max Payne 2` (spaces!) |
| `DRV_convertToDDS` | `0x114223b0`; its upload helper `0x11429394` |
| `G_Image::loadJPG` | `0x10406a60` (uses `_setjmp3`) |
| startup dialog gate | `0x401400`; `0x40aad0` = saved settings complete |
| `-nodialog` byte | `0x53e8ab` (1 = dialog enabled, default) |
| guest cwd | `C:\MaxPayne2` |

## Commands

```bash
cd /Users/rushilv/projects/max-payne-2-recomp
export MP2_GAME_DIR="/Users/rushilv/Downloads/Max Payne 2 The Fall of Max Payne"
.venv/bin/python -m mp2recomp doctor
.venv/bin/python -m mp2recomp check
.venv/bin/python -m mp2recomp census
.venv/bin/python -m mp2recomp lift --group runtime --group core --group exe
make -C host
MAXPAYNE2_DATA=/tmp/mp2data ./build/mp2host "$MP2_GAME_DIR" \
    --lib build-lift/liblifted_game.dylib --frames 3
.venv/bin/python -m unittest discover -s tests -v
```

`--load-all` includes the on-demand D3D8 driver for `--dump-images`; `--import-report FILE`
writes the stub/handler list; `MP2HOST_VERBOSE=1` logs load/stub progress.

## Environment notes

- Python 3.9.6 in `.venv`; capstone 5.0.7, pefile 2024.8.26. No Unicorn in this venv.
- Apple clang 21, macOS 27.2 arm64, SDL3 installed under `/opt/homebrew`.
- A working Max Payne 1 `.app` exists at `~/Games/Max Payne.app`; it is the packaged MP1 build and
  is not an MP2 oracle. No Windows or CrossOver is available.
- Generated dirs `build/`, `build-lift/`, `lift-out/`, `census/` are gitignored. Do not commit
  game files, generated C or the dylibs.

## Recent commits

SSE2 + frame loop: `host` D3D8 `GetDevice`/`CopyRects`, the SSE2 CRT math, native
`setjmp`/`longjmp`; older: `03501de` psraw/packuswb, `315fb8e` binkw32 memcpy binding,
`7c214df` noreturn helpers, `86b1d4f` MMX lanes,
`99aa4f1` the Max Payne 2 settings key, `c02c351` coverage refresh, `20dcd7e` startup-dialog
milestone, and older: `3b1bbf3` CRT frontier docs, `fed669f` CRT HLE fixes, `2e7d673` plan status, `fffcedf`
verification, `94434f4` CRT gap scan/x87, `c02f4ec` `--no-plugins`, `d0d7899` architecture,
`f0f31e1` HLE coverage, `6f69d02` continuations, `66255ed` runtime inventory speedup,
`3a0b2c0` tests/packaging, `bb69b5f` host port, `70c38f2` lifter/CLI, `6b70bdf` plan/layout.
