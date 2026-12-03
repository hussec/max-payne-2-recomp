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

22 continuations were written to `lift/aux_continuations.txt` (core + exe only; that table
predates the changes below and should be regenerated).

### What changed on 2026-12-03

- **Funclets are inventory entries now.** 19 exe catch funclets were missing: the exe has no
  relocations, so nothing marks the handler slots of its try maps as pointers. The inventory
  (`functions.eh_funclets`) reads the `FuncInfo` of every frame-handler stub and seeds the catch
  handlers and unwind actions itself; they are marked `"eh_funclet"` and count as real entries
  even where the gap scan found them first.
- **One command, every module.** `mp2recomp continuations` writes the list for all 27 modules
  (the runtime DLLs included: `mfc71` has its own `FuncInfo` records), and
  `mp2recomp lift --dead-frames` regenerates it for exactly the modules of that lift
  (`lift-out/aux_continuations.txt`), so the list cannot go stale.
- **Continuations that are also entries.** In a module with relocations the catch funclet's
  `mov eax, offset continuation` makes the continuation an address-taken inventory entry, so it
  was lifted as an ordinary function whose dead-frame bound is its entry `ESP`. A continuation
  runs in its owner's frame, whose `ESP` rises past that point before the function ends (the
  epilogue pops saved registers and may still call the stack-cookie check). `build.lift_set`
  now gives such entries the continuation's bound, the owner's entry `ESP` (`EBP + 4`).
- **Functions that never return** are inferred (`functions.infer_noreturn`) rather than listed
  by hand. A function with a `try` block is never inferred, because its catch can resume it.

`tests/test_eh.py` checks these on a C++ image compiled in the test (try/catch, a rethrow,
destructors; once as a DLL with relocations and once as an exe without), against an
independent reading of its tables. The same test shows the scan's catch pattern is sound for
the standard funclet shape: every catch that does not rethrow yields one continuation, and the
rethrowing `catch (...)` yields none.

Still open: **most game catch funclets return no continuation.** The MP1 tool reported the
same for MP1's exe (622 of 657 rethrow), and MFC-style code does rethrow from most handlers, so
this is probably normal; `mp2recomp continuations` prints the count per module, and the first
exception that fails under `--dead-frames` will name the funclet if a shape is missed.

## Order of work

1. Finish the startup lift **without** `--dead-frames`; reach the exe entry point and see which
   exception actually throws first.
2. Refine `tools/continuations.py` against that throw (or against the MP1 emulator oracle) and
   regenerate the aux list for all modules.
3. Build with `mp2recomp lift --group all --dead-frames` (it runs the scan and passes the list);
   the C++ throw and catch path then runs natively, as MP1's H59/H63 did. Steps 1 and 2 are
   done as far as they can be without a throw to look at; this build is the next thing to run.
