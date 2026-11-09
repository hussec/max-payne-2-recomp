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

The startup run:

```bash
MAXPAYNE2_DATA=/tmp/mp2-data ./build/mp2host "$MP2_GAME_DIR" \
    --lib build-lift/libstartup.dylib --no-plugins --frames 1
```

reaches MSVC 7.1 CRT start-up (locale/encoding code, `GetSystemTimeAsFileTime`), then dies with
`guest code at ... is not lifted`. The reported address is unreliable: `host_fatal` formats two
`host_module_at()` calls that return the same static buffer, so both `%s` show the *return
address*. Earlier instrumented runs showed the failing **target is 0**, with return address in
`msvcr71` around `0x7c3421a2` / `0x7c34b01c`.

What is known:

- `f_7c341da3` is the `_initterm` loop: `mov ecx,[esi]; test ecx; je; call ecx; add esi,4; cmp`.
- The call is an **indirect call to a function pointer read from an initializer table**.
- The pointer is 0, i.e. the table entry is not initialized (or was overwritten).
- `msvcr71` sections: `.text` 0x1000..0x39ba8, `.rdata` 0x3a000..0x4a040 (raw to 0x4b000),
  `.data` 0x4b000..0x51820. `0x4b01c` is `.data`, file value `0x7c341161` (a code pointer).
- The earlier `GetModuleHandleA("kernel32.dll")` bug was fixed by returning a fake HLE module
  base and declining `Fls*` from `GetProcAddress`, so the CRT uses its TLS fallback.
  `InitializeCriticalSectionAndSpinCount` was then missing and is now handled.

The next move is **accurate diagnostics**, not guessing:

1. Fix `host_fatal` to copy `host_module_at()` into local buffers (so addr and return address are
   distinct), and add an env-gated `[cg] target/ret` line in `host_call_guest`.
2. Re-run. Identify the real target (likely 0) and the caller.
3. If the target is 0, find the table entry that is zero: the CRT initializer table is walked by
   `f_7c341da3`; inspect `esi` at the call (add a host breakpoint/hook or instrument the generated
   C) and compare the table bytes with the PE file. It may be a table that the loader did not
   relocate, or an initializer that depends on a missing HLE call.
4. Use the MP1 emulator (`~/projects/max-payne-recomp/emu/`, its `.venv-build` has Unicorn) as the
   oracle only if needed: boot `msvcr71` at `0x7c340000`, run its entry with MP1's HLE, and log the
   `_initterm` callbacks. MP1's MSVCRT does not use FLS, so expect MP2-specific behavior.
5. Once the CRT reaches the exe entry, the next failures will be missing `X_*` imports. Build the
   full set:
   ```bash
   .venv/bin/python -m mp2recomp lift --group all --lib build-lift/liblifted_game.dylib
   ```
   Then run without `--no-plugins`. `docs/hle-coverage.md` is the work queue.
6. D3D8 driver / Bink / launcher remain after that (see `PLAN.md` M3–M5).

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
