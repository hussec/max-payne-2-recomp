"""Function inventory: one JSON per PE module (the lifter's input)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from .check import check_game
from .modules import Module, ROOT

FUNCTIONS_PY = ROOT / "lift" / "functions.py"


def inventory_one(module: Module, path: Path, out_dir: Path, no_gap: bool = False) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(module.name).stem.lower()
    out = out_dir / (stem + "_functions.json")
    cmd = [sys.executable, str(FUNCTIONS_PY), str(path), "-o", str(out)]
    if no_gap:
        cmd.append("--no-gap")
    print("+ " + " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)
    return out


def run_inventory(game: str | Path | None, modules: list[Module],
                  out_dir: Path | None = None) -> dict[str, Path]:
    check = check_game(game)
    if not check.ok:
        raise SystemExit(check.report())
    out_dir = out_dir or (ROOT / "lift-out" / "game-inv")
    done: dict[str, Path] = {}
    for m in modules:
        path = check.paths.get(m.rel)
        if path is None:
            print("skip %s (not present)" % m.rel)
            continue
        # MFC71 has 6,443 exports and is almost entirely reachable from them; its unreferenced-
        # code scan takes tens of minutes.  msvcr71/msvcp71 are small enough to scan fully and
        # their CRT start-up reaches internal helpers that the export seeds do not.
        done[m.rel] = inventory_one(m, path, out_dir, no_gap=(m.name.lower() == "mfc71.dll"))
    return done
