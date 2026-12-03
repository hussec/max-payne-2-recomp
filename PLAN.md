# Max Payne 2 → macOS arm64 recompilation: project plan

## 1. Problem statement

Port **Max Payne 2: The Fall of Max Payne** (Remedy, 2003) to native Apple Silicon macOS by
**statically recompiling** its 32-bit x86 Windows binaries to arm64 C. This is not Wine, not a
translation layer at run time, and not an emulator: the game's `.exe`, its engine DLLs, its
`X_*` plugin DLLs and the shipped MSVC 7.1 runtime are translated once, ahead of time, and
compiled with clang.

The project follows the proven pipeline of
[Max Payne Recomp](https://github.com/aldotoa/max-payne-recomp) (MP1), but Max Payne 2 is a
different and larger target:

| | Max Payne 1 | Max Payne 2 |
|---|---|---|
| Compiler | MSVC 6.0 | MSVC 7.1 (VS 2003) |
| Runtime | `MSVCRT`, `MSVCP60`, `MSVCIRT`, `MFC42` | `MSVCR71`, `MSVCP71`, `MFC71` |
| Game modules | exe + 4 DLLs + driver | exe + 12 engine/plugin DLLs + 5 helper DLLs + driver |
| Plugin system | none | 11 `X_*MFC.dll` modules loaded by the exe |
| Video | MPEG-1 through DirectShow | Bink (`.bik`) through `binkw32.dll` |
| Audio | DirectSound | DirectSound + EAX |
| Code size | ~66 k lifted functions | ~60–70 k lifted functions (estimated) |
| Startup | MFC42 `AfxWinMain` | MFC71 `AfxWinMain` (ordinal #1207) |
| All DLL preferred base | `0x10000000` (relocated 1 MB apart) | `0x10000000` (must be relocated far apart) |

The hard constraints are the same as MP1's:

- The user supplies their own legitimately obtained copy. The repository contains **tooling
  only**: no game files, no original binaries, no generated C.
- The exact binaries matter. The lift is tied to their bytes, so `check` verifies SHA-256 for
  every module before a build.
- The target is arm64 macOS 13+, Metal for rendering, SDL3 for window/input/audio.

## 1a. Status of this implementation

- **Module map, hashes, check, census:** done. `mp2recomp check` verifies all 27 images;
  `docs/census.md` is generated from the supported 1.01 install.
- **Lifter:** the Max Payne 1 x86→C engine is vendored and adapted (MP2 bases, int3/ud2,
  fdecstp/fincstp). `rlmfc.dll`: 1,370/1,400 real functions lifted; the one drop is data
  decoded as code.
- **Loader:** `host/mp2host` maps, relocates and links all 27 images at their assigned bases.
  7,284 imports resolve; 905 become HLE stubs. `tests/test_loader.py` byte-compares every
  mapped image, every relocation and every IAT slot against the PE files.
- **HLE:** the Max Payne 1 host layer is ported; 403 of the 905 stubs have handlers, 12 are
  served by the runtime, the rest are listed in `docs/hle-coverage.md`.
- **Startup lift:** runtime + core + exe builds a 33,098-entry arm64 library in ~10 minutes.
  The first run reached `msvcr71`'s CRT start-up and found one missed internal helper; that is
  fixed by the CRT gap scan. The next run is the exe entry point with `--no-plugins`.
- **Since then** (details in `HANDOFF.md` and `docs/bring-up.md`): the full 27-module lift
  builds, the startup dialog is bypassed, the Bink intro plays and the frame loop runs; the
  lifter covers MMX/SSE/SSE2/3DNow! (tested against a real x86 CPU) and the inventory infers
  no-return functions and seeds exception funclets.
- **Not yet done:** drawing a level (the driver's software vertex path now lifts but has not
  been run), the first `--dead-frames` exception run, input/audio beyond the intro, packaging.

## 2. What the Max Payne 2 binaries look like

Measured from the supported Steam/GOG 1.01 install (see `tools/game-hashes.txt`):

| Module | Role | Exports | Notes |
|---|---|---|---|
| `maxpayne2.exe` (1.42 MB, base `0x400000`) | MFC71 app shell, game glue | 0 | entry `0x4d34f0`, `WinMain` `0x4d39d8` → MFC71 `AfxWinMain` #1207 |
| `rlmfc.dll` (220 KB) | Remedy core: files, memory, math, timer, script | 503 | `.ras` archive reader lives here |
| `grphmfc.dll` (120 KB) | Images (JPG/PCX/DDS/SCX) | 116 | |
| `e2mfc.dll` (412 KB) | Engine: objects, camera, materials, `P_Driver` | 1,264 | renderer seam is `DRV_*` |
| `sndmfc.dll` (104 KB) | DirectSound mixer/listener | 220 | `S_Listener`, EAX |
| `e2driver/e2_d3d8_driver_mfc.dll` (484 KB) | Direct3D 8 driver | 278 | imports `binkw32` |
| `e2driver/binkw32.dll` (367 KB) | Bink video decoder | 85 | video + audio codec |
| `KF2MFC.dll` (360 KB) | Keyframe animation system | 585 | |
| `PSysLibMFC.dll` (104 KB) | Particle system library | 51 | |
| `T_GraphMFC.dll` (36 KB) | Triangle/graph helpers | 24 | |
| `SysInfo.dll` (48 KB) | System information | 69 | |
| `eax.dll` (132 KB) | EAX environmental audio | 7 | optional; can be HLE'd |
| `X_SharedDBMFC.dll` (424 KB) | Shared game database | 946 | |
| `X_HelpersMFC.dll` (52 KB) | Helpers, progress bar | 93 | |
| `X_MessageMFC.dll` (132 KB) | Message system | 240 | |
| `X_LevelMFC.dll` (124 KB) | Level format | 310 | |
| `X_LevelRuntimeMFC.dll` (116 KB) | Runtime level | 255 | |
| `X_PhysicalSimulationMFC.dll` (840 KB) | Physics, ragdolls | 604 | uses Winsock |
| `X_AudioMFC.dll` (216 KB) | Game audio | 303 | |
| `X_ModesMFC.dll` (200 KB) | Game modes | 538 | |
| `X_BasicModesMFC.dll` (308 KB) | Menu/HUD/etc. modes | 94 | |
| `X_Inputmfc.dll` (76 KB) | Input mapping | 167 | DirectInput |
| `X_GameObjectsMFC.dll` (1.82 MB) | Game objects, characters, weapons | 1,154 | largest module |
| `mfc71.dll` (1.01 MB) | MFC 7.1 | 6,443 | lifted like MP1's MFC42 |
| `msvcr71.dll` (340 KB) | C runtime | 837 | |
| `msvcp71.dll` (488 KB) | C++ standard library | 2,903 | |
| `oleacc.dll` (172 KB) | accessibility | 16 | optional |

Data: `MP2_Data.ras`, `MP2_Init.ras`, `MP2_Levels_{A,B,C}.ras`, `MP2_English.ras`,
`MP2_Music.ras`, `MP2_Sounds.ras`, plus `movies/{startup,previously,credits}.bik`.

Key code addresses recovered from RTTI/vtables and disassembly:

| Symbol | VA | Evidence |
|---|---|---|
| entry point | `0x4d34f0` | PE `AddressOfEntryPoint` `0xd34f0` + base |
| `WinMain` | `0x4d39d8` | `jmp [MFC71!#1207]` (`AfxWinMain`) |
| `CMaxPayneApp` vtable | `0x4e61a4` | RTTI `. ?AVCMaxPayneApp@@` |
| `CMaxPayneApp::InitInstance` | `0x403f00` | vtable slot 22 (MFC `CWinApp` layout) |
| `CMaxPayneApp::Run` | `0x403f70` | vtable slot 23; `while (frame())` |
| frame function | `0x4028a0` | the only call in `Run`'s loop |
| `CMaxPayneGameWindow` vtable | `0x4e6bac` | RTTI |
| `AfxWinMain` | `MFC71.DLL` ordinal #1207 | IAT slot `0x4e43bc` |
| startup settings dialog | `0x403c80` → `0x403650` | called first by `InitInstance` |
| engine/driver setup | `0x401490` → `0x401400` | called second by `InitInstance` |
| engine main setup | `0x403d90` → `0x402ee0` | called third by `InitInstance` |
| sound listener setup | `sndmfc!S_Listener::setUpdateMechanism` | `0x403f00+0x5` |

The frame function (`0x4028a0`) samples `R_Timer`, draws through `P_Driver`, pumps the
message queue, and calls `R_Profile`. It is the right place for the host's per-frame entry
hook, exactly as `0x40c020` was in MP1.

`InitInstance` calls three sub-steps in order: the startup dialog/command-line step
(`0x403c80`), the renderer/driver step (`0x401490`), and the engine setup step (`0x403d90`).
The first one is where MP2's native launcher must eventually bypass the settings dialog the
way MP1's `-nodialog` + seeded registry did; that is a bring-up task, not a lifter task.

## 3. Architecture

```
┌──────────────────────── macOS arm64 process ────────────────────────┐
│  lifted game code (C → clang → arm64 dylib)                         │
│    maxpayne2.exe, rlmfc, grphmfc, e2mfc, sndmfc, KF2, PSys,        │
│    T_Graph, SysInfo, eax, X_* (11), e2_d3d8_driver, binkw32,       │
│    mfc71, msvcr71, msvcp71                                         │
│          │ guest ABI: 32-bit address space, x87, MSVC SEH           │
│  ┌───────┴──────────────── host runtime ────────────────────────┐  │
│  │ loader: 4 GB reservation, PE mapping/relocation, IAT linking │  │
│  │ HLE: kernel32/user32/gdi32/advapi32/shell32/winmm/ole32      │  │
│  │      D3D8 → Metal, DirectSound → SDL3, DirectInput → SDL3     │  │
│  │      Bink → FFmpeg/AVFoundation, registry, files, threads    │  │
│  └──────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘
```

Guest memory: a single 4 GB `mmap`. Guest address `A` is `mem + A`, so absolute pointers,
vtables and relocations in the original images stay valid. Each DLL is mapped at a chosen
base (all of them prefer `0x10000000`, so the loader relocates them apart):

| Group | Bases |
|---|---|
| core | `rlmfc 0x10000000`, `grphmfc 0x10400000`, `e2mfc 0x10800000`, `sndmfc 0x11000000` |
| driver/video | `e2_d3d8 0x11400000`, `binkw32 0x19000000` |
| plugins | `X_SharedDB 0x12000000` … `X_GameObjects 0x15c00000` |
| extra | `KF2 0x18000000`, `PSys 0x18800000`, `T_Graph 0x18a00000`, `SysInfo 0x18c00000`, `eax 0x18e00000` |
| runtime | `msvcr71 0x7c340000`, `msvcp71 0x7c3a0000`, `oleacc 0x7acc0000`, `mfc71 0x5f400000` |
| exe | `maxpayne2.exe 0x400000` |

Heap `0x20000000`–`0x40000000`, stack below `0x00300000`, TEB/PEB near `0x7ffde000`,
HLE stubs at `0x7f000000`.

## 4. Recompilation pipeline

1. **Check** (`mp2recomp check`): verify every module's SHA-256 and the `.ras` data files.
2. **Census** (`mp2recomp census`): imports, exports, sections, RTTI, opcode classes. This
   drives HLE coverage and the renderer's D3D8 subset.
3. **Inventory** (`mp2recomp inventory`): `lift/functions.py` seeds function entries from
   exports, the PE entry point, RTTI vtable slots and direct calls, then recursively
   disassembles with capstone. Output: one JSON per module.
4. **Lift** (`mp2recomp lift`): `lift/build.py` translates every real function to C, writes
   `f_<va>.c`, one dispatch table, and compiles with clang into `build-lift/liblifted_game.dylib`.
   Functions that use an unsupported instruction are dropped (they stay in the emulator during
   bring-up; the end state has none in the play path).
5. **Host**: loads the dylib, maps the PE images, links imports across modules, and serves
   everything that is not a lifted function through HLE.
6. **Package** (`make-app.sh`): copies the game into `dist/Max Payne 2.app`, embeds the dylib
   and host, writes the icon and `Info.plist`.

The lifter is game-agnostic. Max Payne 2 needs only a configuration layer:

- `mp2recomp/modules.py` — module list, bases, groups, data files, hashes.
- `mp2recomp/hooks.py` — MP2-specific VAs (frame function, `InitInstance`, `Run`).
- `lift/build_game.py` — lift order, entry hooks and build flags.

## 5. Milestones

**M0. Repository and analysis (this commit series).** Tooling layout, module map, hashes,
census, architecture docs, and a first lift of the core.

**M1. Lifter compatibility.** Inventory every MP2 module; lift `rlmfc`, `grphmfc`, `e2mfc`,
`sndmfc`, the exe and the runtime DLLs; record drops and add missing instruction support.
The MP2-specific risks are MSVC 7.1 idioms (SEH funclets, `int 3` padding, `xlatb`) rather
than new instruction sets: the opcode survey found **no SSE, MMX or 3DNow!** in the game
modules, only x87.

**M2. Loader and HLE bring-up.** Map all 27 modules at the bases above, resolve imports,
run every DllMain, and reach the exe entry point. Fill the import census gaps; port the MP1
host's HLE files and add `shlwapi`, `ole32/oleaut32` and `wsock32` stubs.

**M3. Renderer.** Instrument the D3D8 driver (the `DRV_*` seam and `IDirect3DDevice8` calls),
then reuse the MP1 Metal renderer with an MP2 capability profile. MP2's driver is newer than
MP1's; expect more render states and possibly shaders. The capture format (`*.mpd3`) and the
`mpreplay` tool are reused.

**M4. Audio, video, input.** DirectSound → SDL3 mixer (reuse), DirectInput → SDL3 (reuse),
Bink → FFmpeg or AVFoundation (new; MP1 used DirectShow/MPEG). EAX can start as a no-op.

**M5. Startup.** Bypass MP2's settings dialog with a native launcher: seed the registry
(`HKCU\Software\Remedy Entertainment\Max Payne 2`) and pass the equivalent of `-nodialog`;
then run the real `InitInstance`/`Run`/frame path. The frame hook is `0x4028a0`.

**M6. Playable.** Full chapter with saves, sound, music, movies, widescreen/Hor+ and 60 fps.

## 6. Verification

- **Module hashes** before every build; fail loudly on a different patch.
- **Inventory tests**: every module parses, entry counts are stable, no unknown sections.
- **Lift tests**: the engine's unit tests (x86c, ops, build) run on synthetic functions plus
  the real MP2 `rlmfc.dll` as a corpus.
- **Loader test**: `mp2host --dump-images` maps every module and compares section bytes,
  relocation fixups and IAT bindings against `pefile`.
- **Differential tests**: during bring-up, the same function under the MP1-derived emulator
  oracle and under the lift (the engine supports this).
- **Reference frames**: screenshots at fixed save points, compared with tolerance.

## 7. Risks

| # | Risk | Mitigation |
|---|---|---|
| R1 | MP2's MFC71 + MSVC71 runtime is much larger than MP1's MFC42/MSVCRT | Lift it, as MP1 did; its imports are the same Win32 surface. Keep a `--keep-emulated` list while bringing up. |
| R2 | 27 modules at colliding preferred bases | Explicit base map; relocation applied by the loader and by the lifter; assert no overlap at start-up. |
| R3 | Plugin load order and cross-plugin imports | Load in dependency order; resolve all IATs after every module is mapped (two-phase link). |
| R4 | Bink video is proprietary | Lift `binkw32.dll` and let it decode into guest memory (it only needs user32/gdi32/kernel32/winmm), or HLE it with FFmpeg. Start with the lift. |
| R5 | EAX audio | Optional; HLE `eax.dll`'s single interface to "unsupported" and let `sndmfc` fall back. |
| R6 | MP2 startup dialog / registry format | Reverse the three `InitInstance` sub-steps; seed the registry; use a native launcher. |
| R7 | Physics uses Winsock | `X_PhysicalSimulationMFC.dll` imports 14 wsock32 functions; HLE them as "no network" or lift the DLL. |
| R8 | MSVC 7.1 SEH | Reuse MP1's `seh.c` and dead-frame continuations; MP2's exe has 2,534 SEH functions, so this is on the critical path. |
| R9 | Generated code is derivative | Never commit generated C or game files; `.gitignore` enforces it. |

## 8. Immediate implementation order

1. Land the module map, hashes and census.
2. Lift `rlmfc.dll` end to end and run the engine's tests against it.
3. Lift the core five and the exe, then reach the exe entry point under the host.
4. Add the `X_*` modules in dependency order.
5. Instrument D3D8 and hook up the Metal renderer.
6. Add Bink, then the launcher, then packaging.
