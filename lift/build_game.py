#!/usr/bin/env python3
"""Build the lifted Max Payne 2 library from a game folder.

Usage: build_game.py [--game DIR] [--groups core,plugins,...] [--lib PATH] [--check]
                     [--clean] [--no-dead-frames] [--keep-emulated-file PATH]

This is the script behind ``mp2recomp lift`` and ``make-app.sh``.  It inventories each module
with ``lift/functions.py``, then runs ``lift/build.py`` once for the whole set, so the result is
one dylib and one dispatch table.  The inventory and the C are generated under ``lift-out/``
and are never committed.
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from mp2recomp import hooks  # noqa: E402
from mp2recomp.check import check_game  # noqa: E402
from mp2recomp.modules import ALL_GROUPS, modules_in  # noqa: E402


def run(cmd):
    print("+ " + " ".join(str(c) for c in cmd[:5]) + (" ..." if len(cmd) > 5 else ""), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, cwd=ROOT)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--game", default=os.environ.get("MP2_GAME_DIR"))
    ap.add_argument("--groups", default="all", help="comma-separated groups, or all")
    ap.add_argument("--module", action="append", default=[], help="limit the build to these names")
    ap.add_argument("--lib", default=str(ROOT / "build-lift" / "liblifted_game.dylib"))
    ap.add_argument("--out", default=str(ROOT / "lift-out" / "game"))
    ap.add_argument("--check", action="store_true", help="only validate the game folder")
    ap.add_argument("--clean", action="store_true", help="delete the generated C and objects afterwards")
    ap.add_argument("--skip-inventory", action="store_true", help="reuse lift-out/game-inv (all modules already inventoried)")
    ap.add_argument("--dead-frames", action="store_true", help="lift non-local transfers; needs the aux list")
    ap.add_argument("--no-dead-frames", action="store_true", help="(default)")
    ap.add_argument("--keep-emulated-file", default=None)
    a = ap.parse_args(argv)

    try:
        check = check_game(a.game)
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 3
    if not check.ok:
        print(check.report(), file=sys.stderr)
        return 3
    print(check.report())
    if a.check:
        return 0

    groups = [g.strip() for g in a.groups.split(",") if g.strip()]
    mods = modules_in(groups)
    if a.module:
        want = {m.lower() for m in a.module}
        mods = [m for m in mods if m.name.lower() in want or m.rel.lower() in want]
    if not mods:
        print("no modules selected", file=sys.stderr)
        return 2
    print("modules: " + ", ".join(m.rel for m in mods))

    inv_dir = ROOT / "lift-out" / "game-inv"
    out_dir = Path(a.out).resolve()
    lib = Path(a.lib).resolve()
    inv_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    lib.parent.mkdir(parents=True, exist_ok=True)
    if a.clean:
        shutil.rmtree(out_dir, ignore_errors=True)
        shutil.rmtree(Path(str(lib).rsplit(".", 1)[0] + ".obj"), ignore_errors=True)

    t0 = time.time()
    specs = []
    for i, m in enumerate(mods, 1):
        p = check.paths.get(m.rel)
        if p is None:
            print("skip %s (missing)" % m.rel, file=sys.stderr)
            continue
        stem = Path(m.name).stem.lower()
        inv = inv_dir / (stem + "_functions.json")
        if not a.skip_inventory:
            print("[%d/%d] inventory of %s" % (i, len(mods), m.rel), flush=True)
            cmd = [sys.executable, HERE / "functions.py", p, "-o", inv]
            if m.name.lower() == "mfc71.dll":
                cmd.append("--no-gap")   # MFC71 has 6k exports; a full gap scan is very slow
            run(cmd)
        if not inv.exists():
            print("missing inventory %s (run without --skip-inventory)" % inv, file=sys.stderr)
            return 2
        specs += ["--module", "%s:%s" % (p, inv)]
    if not specs:
        print("nothing to lift", file=sys.stderr)
        return 2

    cmd = [sys.executable, HERE / "build.py", *specs, "--entries", "real",
           "--out", out_dir, "--lib", lib]
    if a.dead_frames and not a.no_dead_frames:
        cmd.append("--dead-frames")
    aux = HERE / "aux_continuations.txt"
    if aux.exists():
        cmd += ["--aux-entries-file", aux]
    cmd += ["--entry-hook", ",".join("0x%x" % v for v in hooks.ENTRY_HOOKS)]
    if a.keep_emulated_file:
        cmd += ["--keep-emulated-file", a.keep_emulated_file]
    run(cmd)
    if a.clean:
        shutil.rmtree(out_dir, ignore_errors=True)
    print("built %s in %.0f min" % (lib, (time.time() - t0) / 60))
    return 0


if __name__ == "__main__":
    sys.exit(main())
