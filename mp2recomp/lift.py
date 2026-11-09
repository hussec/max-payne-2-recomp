"""Lift Max Payne 2: inventory the chosen modules, translate them, compile one dylib."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from . import hooks
from .check import check_game
from .inventory import run_inventory
from .modules import ROOT, Module

BUILD_PY = ROOT / "lift" / "build.py"
AUX_FILE = ROOT / "lift" / "aux_continuations.txt"


def default_lib() -> Path:
    return ROOT / "build-lift" / "liblifted_game.dylib"


def hexlist(values) -> str:
    return ",".join("0x%x" % v for v in values)


def build(game: str | Path | None, modules: list[Module], *, lib: Path | None = None,
          out: Path | None = None, jobs: str | None = None, entries: str = "real",
          clean: bool = False, dead_frames: bool = False, entry_hook: bool = True,
          keep_emulated: str | None = None, address_sanitizer: bool = False) -> Path:
    check = check_game(game)
    if not check.ok:
        raise SystemExit(check.report())

    inv_dir = ROOT / "lift-out" / "game-inv"
    inventories = run_inventory(game, modules, inv_dir)

    specs: list[str] = []
    for m in modules:
        inv = inventories.get(m.rel)
        if inv is None:
            continue
        specs += ["--module", "%s:%s" % (check.paths[m.rel], inv)]
    if not specs:
        raise SystemExit("no module to lift")

    lib = (lib or default_lib()).resolve()
    out = (out or (ROOT / "lift-out" / "game")).resolve()
    lib.parent.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    if clean:
        shutil.rmtree(out, ignore_errors=True)
        shutil.rmtree(Path(str(lib).rsplit(".", 1)[0] + ".obj"), ignore_errors=True)

    cmd = [sys.executable, str(BUILD_PY), *specs, "--entries", entries, "--out", str(out),
           "--lib", str(lib)]
    if dead_frames:
        cmd.append("--dead-frames")
    if AUX_FILE.exists():
        cmd += ["--aux-entries-file", str(AUX_FILE)]
    if entry_hook:
        cmd += ["--entry-hook", hexlist(hooks.ENTRY_HOOKS)]
    if keep_emulated:
        cmd += ["--keep-emulated", keep_emulated]
    if jobs:
        # build.py compiles with as many workers as the CPU count; keep the flag for future use.
        pass
    print("+ " + " ".join(cmd[:6]) + " ...", flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)
    return lib
