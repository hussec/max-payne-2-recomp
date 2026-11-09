# Max Payne 2 module map

Supported install: the 2003 retail build with the official 1.01 patch, as sold by Steam/GOG
(see `tools/game-hashes.txt`). The exe is `1,486,848` bytes, image base `0x400000`, entry
`0x4d34f0`. Every game DLL ships with a preferred base of `0x10000000`, so the loader has to
relocate them to distinct addresses; the table below is the assignment used by both the
lifter (`lift/modbases.py`) and the host (`host/mp2host.c`).

## Images

| Module | Group | Base | Size | Exports | Imports | Role |
|---|---|---:|---:|---:|---:|---|
| `msvcr71.dll` | runtime | `0x7c340000` | 0x56000 | 837 | 154 | MSVC 7.1 C runtime |
| `msvcp71.dll` | runtime | `0x7c3a0000` | 0x7b000 | 2,903 | 109 | MSVC 7.1 C++ standard library |
| `mfc71.dll` | runtime | `0x5f400000` | 0x103000 | 6,443 | 560 | MFC 7.1 |
| `oleacc.dll` | runtime | `0x7acc0000` | 0x2b000 | 16 | 132 | accessibility (optional) |
| `rlmfc.dll` | core | `0x10000000` | 0x61000 | 503 | 136 | files, memory, math, timers, `.ras` reader |
| `grphmfc.dll` | core | `0x10400000` | 0x1e000 | 116 | 75 | image formats |
| `e2mfc.dll` | core | `0x10800000` | 0x6a000 | 1,264 | 112 | engine objects, camera, `P_Driver` |
| `sndmfc.dll` | core | `0x11000000` | 0x1a000 | 220 | 137 | DirectSound mixer/listener, EAX |
| `eax.dll` | core | `0x18e00000` | 0x21000 | 7 | 67 | EAX environmental audio |
| `binkw32.dll` | video | `0x19000000` | 0x72000 | 85 | 116 | Bink video/audio decoder |
| `e2_d3d8_driver_mfc.dll` | video | `0x11400000` | 0x83000 | 278 | 414 | Direct3D 8 renderer |
| `X_SharedDBMFC.dll` | plugins | `0x12000000` | 0x6e000 | 946 | 111 | shared game database |
| `X_HelpersMFC.dll` | plugins | `0x12800000` | 0xd000 | 93 | 149 | helpers, progress bar |
| `X_MessageMFC.dll` | plugins | `0x12a00000` | 0x21000 | 240 | 86 | message system |
| `X_LevelMFC.dll` | plugins | `0x12e00000` | 0x1f000 | 310 | 161 | level format |
| `X_LevelRuntimeMFC.dll` | plugins | `0x13200000` | 0x1d000 | 255 | 175 | runtime level |
| `X_PhysicalSimulationMFC.dll` | plugins | `0x13600000` | 0xd4000 | 604 | 160 | physics, ragdolls, Winsock |
| `X_AudioMFC.dll` | plugins | `0x14400000` | 0x37000 | 303 | 295 | game audio |
| `X_ModesMFC.dll` | plugins | `0x14a00000` | 0x32000 | 538 | 179 | game modes |
| `X_BasicModesMFC.dll` | plugins | `0x15000000` | 0x50000 | 94 | 278 | menus, HUD, console |
| `X_Inputmfc.dll` | plugins | `0x15800000` | 0x14000 | 167 | 73 | input mapping, DirectInput |
| `X_GameObjectsMFC.dll` | plugins | `0x15c00000` | 0x1d6000 | 1,154 | 1,230 | characters, weapons, objects |
| `KF2MFC.dll` | support | `0x18000000` | 0x5b000 | 585 | 221 | keyframe animation |
| `PSysLibMFC.dll` | support | `0x18800000` | 0x1a000 | 51 | 168 | particle system |
| `T_GraphMFC.dll` | support | `0x18a00000` | 0x9000 | 24 | 54 | triangle/graph helpers |
| `SysInfo.dll` | support | `0x18c00000` | 0xe000 | 69 | 76 | system information |
| `maxpayne2.exe` | exe | `0x00400000` | 0x16e000 | 0 | 1,856 | MFC 7.1 application shell |

Sizes are `SizeOfImage` rounded to pages. Import/export counts are from `mp2recomp census`
(see `docs/census.md`).

## Load order

`mp2host` loads in this order, then resolves every IAT in a second pass:

1. runtime: `msvcr71`, `msvcp71`, `mfc71`, `oleacc`
2. core: `rlmfc`, `grphmfc`, `e2mfc`, `sndmfc`, `eax`
3. video: `binkw32` (up front because the driver imports it)
4. plugins: `X_SharedDB`, `X_Helpers`, `X_Message`, `X_Level`, `X_LevelRuntime`,
   `X_PhysicalSimulation`, `X_Audio`, `X_Modes`, `X_BasicModes`, `X_Input`, `X_GameObjects`
5. support: `KF2`, `PSysLib`, `T_Graph`, `SysInfo`
6. the exe

`e2driver/e2_d3d8_driver_mfc.dll` is **not** in the initial load set: the engine enumerates
`e2driver\` and `LoadLibraryA`s the selected driver on demand, exactly as on Windows. The host
therefore maps it when the game asks for it, and the library must contain its entry point for
that load to run.

## Important addresses

Recovered from the PE entry point, MSVC RTTI and the two MFC vtables:

| Symbol | Address | Evidence |
|---|---:|---|
| entry point | `0x4d34f0` | `AddressOfEntryPoint` `0xd34f0` |
| `WinMain` | `0x4d39d8` | `jmp dword ptr [0x4e43bc]`, the IAT slot for `MFC71.DLL!#1207` |
| `AfxWinMain` | MFC71 #1207 | import ordinal |
| `CMaxPayneApp` vtable | `0x4e61a4` | RTTI `.?AVCMaxPayneApp@@`, 48 slots |
| `CMaxPayneApp::InitInstance` | `0x403f00` | vtable slot 22 (MFC `CWinApp` layout) |
| `CMaxPayneApp::Run` | `0x403f70` | vtable slot 23; calls `0x4028a0` in a loop |
| frame function | `0x4028a0` | the only call in `Run`'s loop; samples `R_Timer` and pumps messages |
| `CMaxPayneGameWindow` vtable | `0x4e6bac` | RTTI, 79 slots |
| startup step | `0x403c80` → `0x403650` | first call in `InitInstance` |
| driver step | `0x401490` → `0x401400` | second call in `InitInstance` |
| startup-dialog gate | `0x401400` | `-nodialog` clears `0x53e8ab`; `0x40aad0` says the saved Video Settings are complete |
| engine step | `0x403d90` → `0x402ee0` | third call in `InitInstance` |

`lift/build_game.py` passes `--entry-hook 0x4028a0`, so the lifted frame function calls the
host once per frame. The host uses that to start the window/renderer, end the previous frame,
apply scripted input, capture frames and, at the end, post `WM_QUIT`; the game then runs its
own `ExitInstance` and `ExitProcess`.

## Application identity

Strings in the exe give the settings location and title:

- registry: `HKCU\Software\Remedy Entertainment\Max Payne 2` (the subkey has spaces: the exe
  builds it from `HKCU\Software` + `Remedy Entertainment` + `Max Payne 2`, and the host's
  `registry.json` shows the game creating `...\max payne 2\video settings`; the unspaced
  `MaxPayne2` key is *not* read by the game)
- video settings: `...\Max Payne 2\Video Settings` (`Driver`, `Display Width`,
  `Display Height`, `Display Bits Per Pixel`, `CPU Driver`, `HW Acceleration Level`)
- title: `Max Payne 2`
- save-game extension: `.mp2s`
- guest current directory: `C:\MaxPayne2`

## Video and audio

- The exe probes for `D3D9.DLL` / `Direct3DCreate9` (the "requires DirectX 9" messages), but
  the shipped renderer is `e2_d3d8_driver_mfc.dll`, which loads `d3d8.dll` and calls
  `Direct3DCreate8`. The host HLE provides the D3D8 device; the D3D9 probe can be a
  placeholder module.
- Movies are Bink (`.bik`) through `binkw32.dll`, not DirectShow/MPEG. The preferred plan is
  to lift `binkw32` and let it decode into guest memory; FFmpeg is the fallback.
- `sndmfc` imports `DSOUND.dll` and `EAX.DLL`. `eax.dll` is optional: a host stub that reports
  "no EAX" lets the mixer fall back.

## The `.ras` archives

`rlmfc` scans `*.RAS` in the guest current directory and registers their directory tables.
The host's file layer maps `C:\MaxPayne2` to the real game folder (reads) and to
`~/Library/Application Support/Max Payne 2 Recomp/game` (writes), so the archives are read
through the lifted `R_File` code without parsing the format in the host.
