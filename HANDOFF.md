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
- **Tests:** 18/18 pass with `MP2_GAME_DIR` set:
  `python -m unittest discover -s tests -v`.
- **Packaging** scripts exist (`make-app.sh`, `tools/package_app.sh`, `play.sh`), but the full
  plugin/driver lift is not done, so there is no playable `.app` yet.

## Current frontier

The full 27-module library is **67,152 entries / 49 MB**.  `mp2host` loads every module,
runs every DllMain successfully, calls the real exe entry `0x4d34f0`, lets MFC create its
window, loads `e2driver/e2_d3d8_driver_mfc.dll`, and runs the D3D8 capability sweep
(`CheckDeviceFormat`, EnumAdapterModes, …).  It then reaches the **MP2 startup dialog** and
exits cleanly with code 0 instead of starting a level:

```
[dialog] template=0056cc98   (Sans Serif dialog, CDialog::DoModal path)
process exit code 0: no fault
```

`CreateDialogIndirectParamA` is still a stub returning NULL, so `InitInstance` takes an error
path.  `-nodialog` is parsed (`0x4042c0`: `-nodialog` clears the flag at `0x53e8ab`) and the
registry is seeded under `HKCU\Software\Remedy Entertainment\MaxPayne2\Video Settings`, but
the game still constructs a dialog (the flag's polarity/usage is not yet confirmed).

Two experiments were tried and reverted:

- native override of `f_00403650` (the whole `InitInstance` step 1): skipping it leaves app
  state uninitialised and later calls a null function pointer;
- returning a fake HWND from `CreateDialogIndirectParamA`: MFC still treats the modal as
  failed.

Next steps, in order:

1. Determine whether the dialog is the **startup settings** dialog or an **error** dialog.
   Instrument `CreateDialogIndirectParamA` with a host backtrace and read the app flags at
   `0x556850`/`0x53e8ab`; or break on the MFC dialog proc `0x5f418f20`.
2. If it is the settings dialog, either implement the dialog template/controls in
   `hle_winsys` (MFC `CDialog` needs a real HWND and modal loop), or bypass step 1 natively
   while reproducing only its essential work (command-line parse, driver enumeration and
   selection, saved resolution).
3. Then `0x401490` (driver setup) and `0x403d90` (engine setup) run; expect the next missing
   HLE import or a dropped driver function (SSE/3DNow support is in `lift/ops_sse.py`).
4. When the frame function `0x4028a0` is entered, the host's entry hook starts the frame loop
   and one frame can be captured with `--frames 1`/`--capture`.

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
| registry key | `HKCU\Software\Remedy Entertainment\MaxPayne2` |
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

`3b1bbf3` CRT frontier docs, `fed669f` CRT HLE fixes, `2e7d673` plan status, `fffcedf`
verification, `94434f4` CRT gap scan/x87, `c02f4ec` `--no-plugins`, `d0d7899` architecture,
`f0f31e1` HLE coverage, `6f69d02` continuations, `66255ed` runtime inventory speedup,
`3a0b2c0` tests/packaging, `bb69b5f` host port, `70c38f2` lifter/CLI, `6b70bdf` plan/layout.
