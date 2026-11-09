# Exceptions and non-local transfers

Max Payne 2 is MSVC 7.1, so its C++ exceptions go through `__CxxFrameHandler` and its
`__except`/`__finally` through `_except_handler3`; both live in the lifted `msvcr71.dll`. The
exe alone has **2,534 functions with SEH** and 1,438 `FuncInfo` records; the engine adds
hundreds more. This is on the critical path: the first `R_File`/`R_MemoryFile` error throws.

## Why a normal lifted call is not enough

Lifted code runs on the host stack. A `throw`, `longjmp` or `__except` sets `ESP`/`EBP` and
jumps into the *middle* of a function whose frame is further up the host stack. A plain C call
would leave the C frames between the transfer and the target on the stack. The Max Payne 1
engine solved this with `x86c.DEAD_FRAMES`:

- every address a transfer can land on becomes an **aux entry** (lifted, in the dispatch table,
  never a direct call/jump target);
- a lifted function records its entry `ESP` and returns immediately from a call if the guest
  `ESP` is above that bound (the guest discarded its frame);
- the transfer is a `lift_jump`, so the host frames unwind themselves as the guest returns;
- `build.py --dead-frames --aux-entries-file lift/aux_continuations.txt` turns it on.

## MP2 continuation scan

`tools/continuations.py` is the MP1 static scanner, adapted to the MP2 module map. It finds:

- `_setjmp`/`_setjmp3` return points (a `longjmp` resumes there);
- each `mov eax, FuncInfo; jmp __CxxFrameHandler` stub, its try map and catch funclets, and
  the continuation each catch funclet returns in `eax`;
- `_except_handler3` scope tables (the `__except` body is jumped to);
- the instruction after each `RtlUnwind` call (its `TargetIp`).

Current run (core + exe):

| Module | FuncInfo | setjmp | catch | except | unwind | catch funclets |
|---|---:|---:|---:|---:|---:|---:|
| `rlmfc.dll` | 175 | 0 | 6 | 0 | 0 | 66 |
| `grphmfc.dll` | 46 | 1 | 0 | 0 | 0 | 11 |
| `e2mfc.dll` | 247 | 0 | 3 | 0 | 0 | 101 |
| `sndmfc.dll` | 60 | 0 | 1 | 0 | 0 | 19 |
| `maxpayne2.exe` | 1,438 | 0 | 11 | 0 | 0 | 304 |

22 continuations were written to `lift/aux_continuations.txt`. Two things are open:

1. **Most catch funclets return no continuation.** MSVC 7.1 emits `throw;` rethrows and helper
   shapes that the MP1 pattern (`mov eax, imm; ... ret`) does not always match. The MP1 tool
   reported the same for MP1's exe (622 of 657 rethrow), so this may be normal; it needs a
   differential check against the emulator before the full `--dead-frames` lift.
2. **19 exe catch funclets are not inventory entries.** They must be added as aux entries (or
   the inventory must seed them) before `--dead-frames`, otherwise a catch transfer lands on
   code that is not in the dispatch table.

The scan needs the runtime DLLs too: `mfc71` has its own `FuncInfo` records (MFC's message
maps throw in places). Run:

```bash
MP2_GAME_DIR="/path/to/Max Payne 2" .venv/bin/python tools/continuations.py \
    --aux lift/aux_continuations.txt \
    rlmfc.dll:lift-out/game-inv/rlmfc_functions.json \
    ... every module ...
```

## Order of work

1. Finish the startup lift **without** `--dead-frames`; reach the exe entry point and see which
   exception actually throws first.
2. Refine `tools/continuations.py` against that throw (or against the MP1 emulator oracle) and
   regenerate the aux list for all modules.
3. Build with `--dead-frames --aux-entries-file lift/aux_continuations.txt`; the C++ throw and
   catch path then runs natively, as MP1's H59/H63 did.
