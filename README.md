# Max Payne 2 Recomp

A native **Apple Silicon macOS** port of *Max Payne 2: The Fall of Max Payne* (Remedy, 2003),
made by **statically recompiling** the original 32-bit x86 Windows game to arm64. It is not
Wine and it is not an emulator: every game module — the exe, the engine DLLs, the eleven
`X_*` plugin DLLs, the Direct3D 8 driver, Bink and the MSVC 7.1 runtime — is translated to C
and compiled with clang, then linked into one native library. A small native host stands in
for Windows.

This repository is a work in progress. It contains the recompilation pipeline, the module
map, the loader/HLE skeleton and the analysis for Max Payne 2. It does **not** contain game
files or generated C.

> **You need your own copy of the game.** The tools run locally on your files. Nothing is
> uploaded and no game data is distributed here.

## Status

| Stage | State |
|---|---|
| Module map, hashes, game-folder check | done |
| Census of all 27 modules (imports/exports/RTTI/opcodes) | done |
| x86-32 → C lifter on MP2 binaries | `rlmfc.dll`: 1,370/1,400 real functions lifted after adding `int3`/`ud2` support; the remaining one is data decoded as code |
| MMX / SSE / SSE2 / 3DNow! (driver, Bink, CRT math) | **done**: 814 instruction forms, each checked against results recorded from a real x86 CPU (`tests/test_lift_simd.py`) |
| Loader (map/relocate/link all 27 images) | **done**: all images map at their assigned bases, 7,284 imports resolve, 904 become HLE stubs; `tests/test_loader.py` compares the mapped images with the PE files |
| Full module lift (exe + engine + plugins + runtime) | **built**: 67,033 entries / 49 MB; all 27 DllMains run and the exe entry point executes |
| Win32 / D3D8 / DirectSound / DirectInput HLE | ported and extended for MSVC 7.1 (SHLWAPI, locale, native mem*, dialog/menu); `docs/hle-coverage.md` is the current queue |
| Metal renderer, SDL3 audio/input | reused from the Max Payne 1 project; D3D8 capture path unchanged |
| Bink movies | the intro plays through the lifted `binkw32` (video into D3D8 textures, audio into DirectSound) |
| Startup dialog | bypassed: the host seeds the saved video settings the game checks for |
| First frames | the game runs its frame loop and exits cleanly (`--frames 3`); a captured frame replays as the main menu. Drawing a level is the current frontier |
| C++ exceptions (`throw`/`catch`) | runtime dispatcher, continuation scan and `lift --dead-frames` are in place; not yet run end to end (see [exceptions](docs/exceptions.md)) |
| Launcher / `.app` packaging | scripts exist (`make-app.sh`, `tools/package_app.sh`, `play.sh`); not yet proven end to end on the full lift |

## Quick start

```bash
git clone <this repo>
cd max-payne-2-recomp
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Point at your installed game (the folder with maxpayne2.exe).
export MP2_GAME_DIR="/path/to/Max Payne 2 The Fall of Max Payne"

# 1. Check the files against the supported version.
.venv/bin/python -m mp2recomp check

# 2. See what the binaries need.
.venv/bin/python -m mp2recomp census --out docs/census.md

# 3. Build the function inventories.
.venv/bin/python -m mp2recomp inventory --group core

# 4. Lift and compile one module (fast), or the core set.
.venv/bin/python -m mp2recomp lift --group core --module rlmfc.dll
.venv/bin/python -m mp2recomp lift --group core -j 8

# 5. Build the native host (it can map the images without the whole lift).
make -C host
MAXPAYNE2_DATA=/tmp/mp2-data ./build/mp2host "$MP2_GAME_DIR" \
    --lib build-lift/liblifted_game.dylib --dump-images /tmp/mp2-images
```

`make-app.sh` runs these steps and assembles `dist/Max Payne 2.app`; treat it as untested until the game is playable.

The tests that need no game files run anywhere with clang and capstone, including Linux:

```bash
.venv/bin/python -m unittest discover -s tests
```

## Repository layout

| Path | What it is |
|---|---|
| `mp2recomp/` | The MP2 configuration and command-line pipeline (`check`, `census`, `inventory`, `lift`, `continuations`, `doctor`). |
| `lift/` | The x86-32 → C translator (`x86c.py`), function inventory, build driver and guest runtime. |
| `host/` | `mp2host`: the native loader and the Win32/D3D8/DirectSound/DirectInput HLE layer. |
| `render/`, `audio/` | Metal renderer for the D3D8 command stream, SDL3 mixer. |
| `tools/` | Analysis, packaging and regression helpers. |
| `docs/` | [Census](docs/census.md), [module map](docs/modules.md), [architecture](docs/architecture.md), [HLE coverage](docs/hle-coverage.md), [exceptions](docs/exceptions.md), [verification](docs/verification.md), [bring-up log](docs/bring-up.md). |
| `tests/` | Pipeline, hash-check and lifter tests; the lifter tests use synthetic code and small images compiled on the spot, not the game. |

## The module map

All game DLLs prefer image base `0x10000000`, so the loader relocates them to distinct bases
(see `mp2recomp/modules.py`). The exe stays at `0x400000`, the MSVC runtime at its shipped
base, and `mfc71.dll` at `0x5f400000`. The full table, import counts and roles are in
[`docs/modules.md`](docs/modules.md).

Important addresses recovered from the MP2 binary (RTTI, vtables and disassembly):

- entry point `0x4d34f0`, `WinMain` `0x4d39d8` → MFC71 `AfxWinMain` ordinal #1207
- `CMaxPayneApp::InitInstance` `0x403f00`, `Run` `0x403f70`
- frame function `0x4028a0` (the host's entry hook)

## How it works

1. `check` verifies the exact module bytes.
2. `census` records every import the host has to serve and every export/class the lifter can
   seed from.
3. `inventory` recursively disassembles each module into function records.
4. `lift` translates each function to C and compiles the set into
   `build-lift/liblifted_game.dylib`.
5. `mp2host` reserves the guest's 4 GB address space, maps and relocates each PE at its
   assigned base, resolves imports across the loaded modules (everything else becomes an HLE
   stub), runs the DLL entry points and the exe entry point.

## Legal

The tooling is MIT licensed. *Max Payne 2* and its content are the property of their owners
(Remedy Entertainment / Rockstar Games). This project is not affiliated with or endorsed by
them. No game data, original binaries or generated translation output is distributed here.
The engine is derived from the MIT-licensed Max Payne Recomp project; see `NOTICE.md`.
