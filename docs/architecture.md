# How the Max Payne 2 recompilation works

This is the technical companion to `PLAN.md`: what each stage does, what it assumes, and where
to change it.

## 1. The contract: one 32-bit address space

The game is 32-bit x86. Every pointer, vtable slot and relocation in the images is a 32-bit
guest address. The port keeps that contract literally:

```
host process
  g_cpu.mem = mmap(4 GB)          // one reservation, guest address A == mem + A
  guest A  ->  mem + A            // absolute pointers stay valid
```

The guest layout is the Max Payne 1 host's, with MP2 module bases:

| Region | Address |
|---|---|
| stack | `0x00100000`–`0x00300000` |
| TEB / PEB / GDT | `0x7ffde000`, `0x7ffdf000`, `0x7ffdc000` |
| HLE stubs | `0x7f000000` + 16 × index |
| guest heap | `0x20000000`–`0x40000000` |
| exe | `0x00400000` |
| core DLLs | `0x10000000` … |
| plugins | `0x12000000` … |
| runtime | `0x5f400000`, `0x7c340000`, `0x7c3a0000` |

All MP2 DLLs prefer `0x10000000`. The loader relocates each image to its assigned base by
applying `IMAGE_REL_BASED_HIGHLOW` fixups (the same map is baked into the lifted C, because
`functions.py` and `x86c.py` read the image at that base).

## 2. Inventory (`lift/functions.py`)

For each module:

1. Map the PE at its MP2 base, applying relocations.
2. Seed function entries from:
   - exports (about 18 k across the set);
   - RTTI vtables (MSVC complete-object locators → vtable slots); the exe alone has 5,537
     slots and 1,098 type descriptors;
   - the PE entry point;
   - direct call and tail-call targets (fixed point);
   - address-taken code pointers (from relocation sites, or a data scan when the image has no
     relocations);
   - a gap scan for code no analysed block reaches (padding/`ret` boundaries), with a strict
     16-byte alignment rule for no-relocation images.
3. Recursively disassemble each function with capstone, record blocks, calls, imports, jump
   tables, SEH presence and oddities.
4. Write `lift-out/game-inv/<stem>_functions.json`.

The runtime DLLs use `--no-gap`: MFC71 has 6,443 exports and is almost entirely reachable from
them, so the unreferenced-code scan only costs time there.

## 3. Translate (`lift/x86c.py`)

One C function per x86 function, `f_<va>(CPU *c)`. The design rules:

- guest memory is `c->mem + va`; `rdN`/`wrN` are the only accessors;
- registers and flags live in `CPU` (`lift/runtime/cpu.h`); flags are eager (`flags.h`);
- x87 is modelled as doubles with the guest control word (53-bit precision, round-to-nearest by
  default), plus the helpers for `fsin`, `fcos`, `fpatan`, `fyl2x`, `fprem`, `frndint`, `fscale`;
  a basic block keeps ST in C locals and writes back at calls/branches;
- control flow: jumps inside a function become `goto`; calls to known entries become direct
  calls; a call to an import goes through `lift_call_ret`/`lift_jump`, which resolve the IAT at
  call time (an import may be a lifted function of another module, or an HLE stub);
- a call to code that is not lifted goes to `c->call_guest` (the host's HLE dispatcher in the
  final port; a fatal stop in the native host if it is neither a stub nor lifted);
- MSVC SEH: `fs:[0]` records are built by the lifted CRT; `RaiseException`/`RtlUnwind` are in
  `runtime/seh.c`. C++ catches/longjmp use `DEAD_FRAMES` + aux entries (see
  `docs/exceptions.md`);
- `int3`/`ud2` lift to `lift_breakpoint` (MSVC pads after no-return calls with `0xCC`; dropping
  the function would lose real exception paths).

The translator reports unsupported instructions. `lift/build.py` removes a function that cannot
be translated, re-lifts the rest, and repeats until the set is stable, so no lifted caller calls
a missing function directly (the address stays in the table as a gap; the runtime can still
reach it through `call_guest` during bring-up).

## 4. Build (`lift/build.py`)

- Writes `lift-out/.../<module>/f_<va>.c` and one `table.c` with `{va, f_va, fpu_flag}`.
- Adds `lift/runtime/*.c` (CPU, flags, x87, heap, SEH, CRT helpers, fast HLE).
- Compiles with clang (`-O2 -std=gnu11 -fPIC`) in parallel and links one
  `-dynamiclib` with a response file (the argument list is too large otherwise).
- `lift/native/*.c` can replace selected generated functions (compiled as `lifted_<va>`, the
  native definition wins). Useful for hot paths after profiling.

The output is `build-lift/liblifted_game.dylib` plus `lift-out/lifted.json` (the exact set,
drops and reasons). The table is the only contract with the host.

## 5. Host (`host/mp2host.c`)

Boot, in order:

1. `dlopen` the lifted library, bind `lift_table`, `lift_host_init`, the heap/SEH/HLE fast
   entry points.
2. Reserve 4 GB, map stack/TEB/PEB/stubs/heap; set `fs_base = TEB`; set the FPU control word.
3. Load the 27 images in `GAME_DLLS` order (case-insensitive base lookup), copy headers and
   sections, apply base relocations, parse exports.
4. Resolve every import of every module in a second pass: a loaded module's export by name or
   ordinal; otherwise an HLE stub (16 bytes, `hlt`); the stub index encodes the provider/name.
5. Bind the runtime's fast paths (TLS, last error, critical sections, heap, D3D8/DInput/DSound
   state) and the SEH entry points if `msvcr71` is lifted.
6. Run every DLL's `DllMain`, then the exe entry point `0x4d34f0`.
7. The lifted frame function `0x4028a0` calls `lift_entry_hook`; the host starts the window,
   ends the previous frame, applies `--input`, captures, and posts `WM_QUIT` when done. The
   game then runs `ExitInstance` and `ExitProcess`.

`host_hle` dispatches a stub call to the matching `HleDef` table entry (KERNEL32, files,
USER32/GDI32, window manager, ADVAPI32 registry, D3D8, DirectSound, DirectInput, DirectShow
stub). A missing handler stops with `unimplemented import DLL!Name` and the last API calls.

The file layer maps the guest current directory `C:\MaxPayne2` to the real game folder for
reads and to `~/Library/Application Support/Max Payne 2 Recomp/game` for writes, which also
makes the `.ras` archive scan work.

## 6. Graphics and sound

The MP2 engine's renderer seam is `P_Driver::DRV_*`; the shipped driver is
`e2_d3d8_driver_mfc.dll` on top of `d3d8.dll` (the exe only probes `d3d9.dll` for its
"DirectX 9 required" check). The host's `hle_d3d8.c` implements the D3D8 device in front of
Metal:

- fixed-function pipeline state, textures, vertex/index buffers, draw calls and `Present` are
  recorded as `MPD3` records (`TEXTURE`, `RENDERSTATE`, `TSS`, `SETTEXTURE`, `VIEWPORT`,
  `CLEAR`, `DRAW`, `PRESENT`, `TRANSFORM`);
- `render/mprender.m` consumes the same records in a Metal window;
- `mpreplay` replays a capture without the game.

Audio is DirectSound → SDL3 (`hle_dsound.c` + `audio/mpaudio.c`), input is DirectInput → SDL3
(`hle_dinput.c` + `live.c`).

## 7. Adding or changing a module

1. Add it to `mp2recomp/modules.py` with a free base (checked by `doctor`), group and note.
2. Mirror the base in `host/mp2host.c` (`MODULE_BASES`) and the load order (`GAME_DLLS`).
3. Run `mp2recomp inventory` and check the inventory summary; add switch hints or instruction
   handlers only for real rejections.
4. `mp2recomp lift` and `host --load-all --dump-images` + `tests/test_loader.py`.
5. `host --import-report` and fold the new missing symbols into `docs/hle-coverage.md`.

Nothing generated is committed: `lift-out/`, `build-lift/`, `build/`, `census/` are ignored.
