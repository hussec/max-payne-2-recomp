# Verification

Every command below is run from the checkout with `MP2_GAME_DIR` pointing at the supported
install. Generated files stay under `lift-out/`, `build-lift/` and `build/` (gitignored).

## 1. Game folder and hashes

```bash
.venv/bin/python -m mp2recomp check
```

Expected: all 27 modules verified. A different patch, a repack or a modified exe fails with the
file name and SHA-256.

## 2. Module census

```bash
.venv/bin/python -m mp2recomp census
```

27 modules, 18,105 exports, 7,284 imports; no SSE/MMX/3DNow! in any game module. Writes
`docs/census.md`. The opcode sweep is the evidence for the x87-only translation model.

## 3. Inventory and lift

```bash
.venv/bin/python -m mp2recomp lift --module rlmfc.dll --lib /tmp/rlmfc.dylib
```

Expected: 1,406 inventory functions, 1,400 real entries, 1,370 lifted, 1 dropped
(`0x10017700`, data decoded as code), table 1,370. The output is arm64 C compiled by clang.

The startup set (runtime + core + exe):

```bash
.venv/bin/python -m mp2recomp lift --group runtime --group core --group exe \
    --lib build-lift/libstartup.dylib
```

Expected: about 33,000 table entries. The exact drops are in the build log; the notable ones
are three exe unresolved jump tables and the `eax.dll` jump-table dispatchers (EAX is optional).

## 4. Loader images

```bash
make -C host
MAXPAYNE2_DATA=/tmp/mp2-data ./build/mp2host "$MP2_GAME_DIR" \
    --lib build-lift/libstartup.dylib --load-all --dump-images /tmp/mp2-images
.venv/bin/python -m unittest tests.test_loader -v
```

Expected: 27 images (`--load-all` includes the on-demand D3D8 driver). The test compares:

- rounded `SizeOfImage` and the PE headers;
- every section's bytes, excluding only the relocation and IAT dwords the loader must write;
- the first relocation fixup of every relocated module;
- every IAT slot is non-zero (bound to an export or a stub).

This is the regression that found the case-insensitive base bug and the >512-byte C++ name.

## 5. Import coverage

```bash
MAXPAYNE2_DATA=/tmp/mp2-data ./build/mp2host "$MP2_GAME_DIR" \
    --lib build-lift/libstartup.dylib --load-all --import-report /tmp/imports.txt
.venv/bin/python tools/import_report.py /tmp/imports.txt docs/hle-coverage.md
```

Expected at this stage: 905 stub imports, ~403 with a host handler, 12 served by the runtime,
~490 missing (mostly MFC71's unused OLE/ODBC/WinINet/COMCTL32 providers, WinSock and Bink).

## 6. Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

The no-game tests run everywhere, Linux included; they need capstone and clang, and two of them
`lld-link` and `llvm-dlltool` as well (they skip without them):

| Test | What it checks | Needs |
|---|---|---|
| `test_modules` | the module map and the command line | nothing |
| `test_lift_simd` | every MMX/SSE/SSE2/3DNow! form the lifter accepts (814) gives the result an x86 CPU gives | clang |
| `test_noreturn` | the inventory's no-return inference and the walks that stop at such calls | capstone; `lld-link` for the PE part |
| `test_eh` | exception funclets, the continuation scan and the dead-frame bound, on a C++ image compiled in the test | clang, `lld-link`, `llvm-dlltool` |

`test_census`, `test_inventory` and `test_loader` skip when the game or the host is absent.

## 7. The SIMD reference results

`tests/golden/simd.json` holds, for each instruction form, six random machine states and the state
after the instruction.  For MMX/SSE/SSE2 the "after" was produced by running the same bytes on an
x86-64 CPU (the 32-bit encodings mean the same there); for 3DNow!, which no current CPU has, by a
Python model of AMD's definitions (`tests/simd_harness.py`).  The test lifts each form, compiles
the C and compares, so it runs on arm64 too.  On an x86-64 host it also re-runs the instructions
natively and checks the file itself.

```bash
python3 tests/simd_harness.py --list          # the forms
python3 tests/simd_harness.py --regen         # x86-64 only: record the results again after adding a form
```

Comparison is exact except where the CPU itself is not: NaN payloads of scalar and packed float
operations are compared as "is a NaN", and `rcpps`/`rsqrtps` (an 11-bit approximation on real
hardware) within 2^-11.
