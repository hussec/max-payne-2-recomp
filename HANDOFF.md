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
- **Engine reached:** the startup dialog is gone (see below); the run now creates the D3D8
  device, plays the Bink intro movie (MMX colour converters lifted, binkw32's internal `memcpy`
  bound to the native helper) and enters the driver's texture/surface set-up.
- **Tests:** 18/18 pass with `MP2_GAME_DIR` set:
  `python -m unittest discover -s tests -v`.
- **Packaging** scripts exist (`make-app.sh`, `tools/package_app.sh`, `play.sh`), but the full
  plugin/driver lift is not done, so there is no playable `.app` yet.

## Current frontier

The full 27-module library is **67,206 entries / 49 MB**.  `mp2host` loads every module, runs
every DllMain, calls the real exe entry `0x4d34f0`, lets MFC create its window, loads
`e2driver/e2_d3d8_driver_mfc.dll`, creates the D3D8 device, plays the **Bink intro movie**
(frames decoded and copied into a 640x480 texture, DirectSound buffer playing) and then enters
the driver's texture/surface set-up (`0x114232a0`).

**The startup dialog is solved.**  It was not an HLE problem: the exe's `-nodialog` clears the
"dialog enabled" byte `0x53e8ab` (default 1 in `.data`), and `CMaxPayneApp` then asks `0x40aad0`
whether the saved Video Settings exist.  The key is
`HKCU\Software\Remedy Entertainment\Max Payne 2` (**with spaces**); the host had seeded
`...\MaxPayne2`, so the check failed and the dialog was built through
`CreateDialogIndirectParamA`.  With `APP_KEY` fixed the run goes straight from the driver step
`0x401490` to the engine step `0x403d90`.

### The current failure

```
mp2host: fatal: guest code at 0x437f0000 is not lifted (reached from lifted code; [esp] 0x204d2ec0)
```

`0x437f0000` is the float `255.0f` used as a code pointer: a structure the driver reads is not
what it expects.  The last D3D8 calls are `IDirect3DTexture8::GetSurfaceLevel`,
`IDirect3DSurface8::GetDesc`, `GetDevice`; the guest stack carries
`e2_d3d8_driver_mfc.dll+0x2254b` (after `0x229394`, the texture upload).

Next steps, in order:

1. Check the `D3DSURFACE_DESC` the driver reads after `GetDesc` (`host/hle_d3d8.c`): the fields
   are documented now (Type is `D3DRTYPE_SURFACE` = 1) and were checked; look instead at what
   the driver does with the level pointer `GetSurfaceLevel` returns.
2. Lift the two driver functions still dropped nearby: `0x1142f553` (`psraw`, `packuswb` — two
   more MMX ops) and `0x1142f6a1` (`jmp eax`, an indirect dispatcher that needs `find_switch`
   help or an explicit target list).
3. The driver's 3DNow!-heavy routines (software vertex processing) still drop on memory-operand
   forms (`pfmul mm, [mem]`, `pfacc`, `pfrcp`, `pfrcpit1/2`, `pfrsqrt`, `pfrsqit1`) and a few
   unresolved jump tables; extend `lift/ops_sse.py`'s `pf*` handlers to memory operands and add
   the missing ops when a run reaches them.
4. Then `0x4028a0` (the frame function) and one captured frame with `--frames 1`.

### A general limitation to fix

`NORETURN_TARGETS` lists 26 driver throw helpers by hand.  A second pass in the inventory (a
function with no reachable `ret` that calls a known-noreturn target is itself noreturn) would
remove the list and catch the wrappers in other modules.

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
MAXPAYNE2_DATA=/tmp/mp2-data ./build/mp2host "$MP2_GAME_DIR" \
    --lib build-lift/libstartup.dylib --no-plugins --frames 1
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

`315fb8e` binkw32 memcpy binding, `7c214df` noreturn helpers, `86b1d4f` MMX lanes,
`99aa4f1` the Max Payne 2 settings key, `c02c351` coverage refresh, `20dcd7e` startup-dialog
milestone, and older: `3b1bbf3` CRT frontier docs, `fed669f` CRT HLE fixes, `2e7d673` plan status, `fffcedf`
verification, `94434f4` CRT gap scan/x87, `c02f4ec` `--no-plugins`, `d0d7899` architecture,
`f0f31e1` HLE coverage, `6f69d02` continuations, `66255ed` runtime inventory speedup,
`3a0b2c0` tests/packaging, `bb69b5f` host port, `70c38f2` lifter/CLI, `6b70bdf` plan/layout.
