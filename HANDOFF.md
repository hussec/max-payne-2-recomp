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
  in `lift/aux_continuations.txt` (core + exe). `--dead-frames` is opt-in and regenerates the list
  for the modules it lifts; `mp2recomp continuations` writes it for all 27. See
  `docs/exceptions.md`.
- **SIMD:** `lift/ops_sse.py` + `lift/runtime/simd.h` cover MMX, SSE, SSE2 and all of 3DNow!
  (814 forms), each checked against results recorded from a real x86 CPU.
- **The game runs:** the startup dialog is gone, the engine creates the D3D8 device, loads JPEG
  and DXT textures, plays the Bink intro movie, draws, and runs the frame function `0x4028a0`
  in a loop; `--frames 3` exits cleanly through `ExitInstance` with no fault.  See
  `docs/bring-up.md`.
- **Tests:** 33 tests, `python -m unittest discover -s tests -v`. 26 need no game files (they
  ran on Linux x86-64 on 2026-12-03); the 7 that need `MP2_GAME_DIR` and the host were last
  run on the Mac before that session's changes and must be run again there.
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

### 2026-12-03: lifter work done without the game (not yet run on the Mac)

That session had no game files and no macOS host, so nothing below has been through a real lift
or a run. **Re-lift everything first** (`mp2recomp lift --group all --clean`; it rewrites the
inventories), then compare the drop counts in `lift-out/game/lifted.json` with the previous
build and run `--frames 3` again.

- **MMX/SSE/SSE2/3DNow! rewritten** (`lift/ops_sse.py`, `lift/runtime/simd.h`). The old handlers
  rejected 301 of the 814 forms now tested, 8 produced C that did not compile and 87 were
  accepted but wrong (`addss` and friends converted the source bits as an integer, packed float
  operations overwrote lane 0, `packuswb` saturated the wrong way, `shufpd` used 32-bit lanes,
  `movss`/`movsd` loads kept the upper lanes, `cvtsd2si` truncated). All 3DNow! forms are in,
  memory operands included. If the intro or the textures looked right before, they came through
  the forms that were already correct; anything that looked subtly wrong may be fixed.
- **No-return functions are inferred** (`functions.infer_noreturn`): the inventory marks them
  `"noreturn"`, walks stop at calls to them, and `build.py` feeds them to the translator. The 26
  hand-listed driver helpers stay as seeds. Expect fewer driver drops from "jump table decoded
  as code", and possibly different function counts in every module.
- **Exception funclets are seeded from the FuncInfo tables** and continuations that are also
  inventory entries get the right dead-frame bound (`docs/exceptions.md`).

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

1. **Re-lift and re-run** with the 2026-12-03 changes (above), and check that a captured frame
   still replays as it did after `fde117c` (DXT levels expanded to BGRA in the capture):
   `--capture DIR --capture-frames 0,1,2`, then `mpreplay frame_002.mpd3 out.png` rendered the
   main menu (12 draws, 2560x1600).
2. **The driver's software T&L.**  Its 107 dropped functions were 3DNow! memory-operand forms
   and jump tables behind no-return calls; both causes are addressed, so read the driver's
   `dropped` list in `lifted.json` again.  What remains should be genuinely unresolved jump
   tables.  The host's `cpuid` reports MMX/SSE/SSE2 and no 3DNow!, so the driver should pick
   its SSE vertex path.  Needed to draw a level, not the intro.
3. **C++ exceptions**: build with `mp2recomp lift --group all --dead-frames` and run to the
   first `throw` (the first `R_File` error throws).  The runtime half is `lift/runtime/seh.c`;
   the host binds it when msvcr71's frame handlers are lifted.  If a catch lands on an address
   that is not in the table, `mp2recomp continuations` shows which funclet returned no
   continuation.
4. Then the plan's later milestones: a level on screen through the Metal renderer, input and
   audio beyond the intro, the `.app` (`make-app.sh` is not wired to the full lift).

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
.venv/bin/python -m mp2recomp lift --group all --clean            # the full 27-module library
.venv/bin/python -m mp2recomp lift --group all --dead-frames      # with native throw/catch
.venv/bin/python -m mp2recomp continuations                       # the continuation list alone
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

2026-12-03: `23185b8` SIMD rewrite + CPU-checked tests, `7539e08` no-return inference,
`a62616a` exception funclets/continuations; before that `fde117c` DXT levels in the capture.

SSE2 + frame loop: `host` D3D8 `GetDevice`/`CopyRects`, the SSE2 CRT math, native
`setjmp`/`longjmp`; older: `03501de` psraw/packuswb, `315fb8e` binkw32 memcpy binding,
`7c214df` noreturn helpers, `86b1d4f` MMX lanes,
`99aa4f1` the Max Payne 2 settings key, `c02c351` coverage refresh, `20dcd7e` startup-dialog
milestone, and older: `3b1bbf3` CRT frontier docs, `fed669f` CRT HLE fixes, `2e7d673` plan status, `fffcedf`
verification, `94434f4` CRT gap scan/x87, `c02f4ec` `--no-plugins`, `d0d7899` architecture,
`f0f31e1` HLE coverage, `6f69d02` continuations, `66255ed` runtime inventory speedup,
`3a0b2c0` tests/packaging, `bb69b5f` host port, `70c38f2` lifter/CLI, `6b70bdf` plan/layout.
