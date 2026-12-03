"""`python -m mp2recomp`: check, census, inventory, lift, continuations, doctor."""
from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__, hooks
from .check import check_game
from .census import run_census
from .inventory import run_inventory
from .lift import AUX_FILE, build, continuations, default_lib
from .modules import ALL_GROUPS, GROUPS, MODULES, ROOT, find_game_dir, modules_in


def _add_game(p: argparse.ArgumentParser) -> None:
    p.add_argument("--game", default=None,
                   help="Max Payne 2 folder (default: $MP2_GAME_DIR, else a folder in the checkout)")


def _resolve_group(args) -> list:
    groups = args.group or ["core"]
    return modules_in(groups)


def cmd_check(args) -> int:
    try:
        r = check_game(args.game)
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 3
    print(r.report())
    return 0 if r.ok else 3


def cmd_census(args) -> int:
    out = Path(args.out)
    json_out = Path(args.json) if args.json else None
    try:
        census = run_census(args.game, out, json_out, opcodes=not args.no_opcodes)
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 3
    total = sum(len(c.exports) for c in census)
    print("wrote %s (%d modules, %d exports, %d imports)" % (
        out, len(census), total, sum(c.import_count for c in census)))
    return 0


def cmd_inventory(args) -> int:
    try:
        done = run_inventory(args.game, _resolve_group(args))
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 3
    print("inventoried %d modules into lift-out/game-inv" % len(done))
    return 0


def cmd_lift(args) -> int:
    mods = modules_in(args.group or ["core"])
    if args.module:
        wanted = {m.lower() for m in args.module}
        mods = [m for m in MODULES if m.name.lower() in wanted or m.rel.lower() in wanted]
        missing = wanted - {m.name.lower() for m in mods} - {m.rel.lower() for m in mods}
        if missing:
            print("unknown module(s): %s" % ", ".join(sorted(missing)), file=sys.stderr)
            return 2
    if not mods:
        print("no module to lift", file=sys.stderr)
        return 2
    print("lifting: %s" % ", ".join(m.rel for m in mods))
    try:
        lib = build(args.game, mods, lib=Path(args.lib) if args.lib else default_lib(),
                    out=Path(args.out) if args.out else None, entries=args.entries,
                    clean=args.clean, dead_frames=args.dead_frames and not args.no_dead_frames,
                    entry_hook=not args.no_entry_hook, keep_emulated=args.keep_emulated)
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 3
    print("built %s" % lib)
    return 0


def cmd_continuations(args) -> int:
    try:
        out = continuations(args.game, modules_in(args.group or ["all"]),
                            out=Path(args.out) if args.out else None, refresh=args.refresh)
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 3
    print("wrote %s" % out)
    return 0


def cmd_list(args) -> int:
    for m in MODULES:
        print("%-42s base=0x%08x group=%-8s %s" % (m.rel, m.base, m.group, m.note))
    return 0


def _run(cmd: list[str]) -> tuple[int, str]:
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def cmd_doctor(args) -> int:
    print("Max Payne 2 Recomp %s" % __version__)
    print("python      %s (%s)" % (sys.version.split()[0], sys.executable))
    problems = 0

    def need(ok: bool, label: str, detail: str = "") -> None:
        nonlocal problems
        print("%-11s %s %s" % ("ok" if ok else "MISSING", label, detail))
        if not ok:
            problems += 1

    try:
        import capstone
        import pefile
        need(True, "capstone", capstone.__version__)
        need(True, "pefile", pefile.__version__)
    except Exception as e:  # pragma: no cover - environment dependent
        need(False, "python deps", str(e))

    clang = shutil.which("clang")
    need(bool(clang), "clang", clang or "")
    if clang:
        rc, out = _run([clang, "--version"])
        print("            %s" % out.splitlines()[0])
    xc = subprocess.run(["xcode-select", "-p"], capture_output=True, text=True)
    need(xc.returncode == 0, "xcode", xc.stdout.strip() or xc.stderr.strip())
    need(platform.machine() == "arm64", "architecture", platform.machine())

    try:
        game = find_game_dir(args.game)
        need(game is not None, "game folder", str(game or "not found"))
        if game is not None:
            r = check_game(game)
            need(r.ok, "game files", "%d modules verified" % len(r.hashes) if r.ok else
                 "; ".join(r.problems[:4]))
            for w in r.warnings[:6]:
                print("            warning: %s" % w)
    except Exception as e:  # pragma: no cover
        need(False, "game files", str(e))

    # Base map sanity: no two images may claim overlapping guest memory.
    try:
        import pefile
        check = check_game(args.game)
        spans = []
        for m in MODULES:
            p = check.paths.get(m.rel)
            if p is None:
                continue
            pe = pefile.PE(str(p), fast_load=True)
            spans.append((m.base, m.base + pe.OPTIONAL_HEADER.SizeOfImage, m.rel))
        spans.sort()
        bad = [(a[2], b[2]) for a, b in zip(spans, spans[1:]) if a[1] > b[0]]
        need(not bad, "base map", "no overlaps" if not bad else "overlap: %s" % bad)
    except Exception as e:  # pragma: no cover
        print("            base map check skipped: %s" % e)

    print()
    print("ready" if problems == 0 else "%d problem(s)" % problems)
    return 0 if problems == 0 else 1


def make_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="mp2recomp", description="Max Payne 2 -> macOS arm64 recompilation")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("check", help="verify the game folder and module hashes")
    _add_game(p)
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("census", help="write the module/import/export/opcode report")
    _add_game(p)
    p.add_argument("--out", default=str(ROOT / "docs" / "census.md"))
    p.add_argument("--json", default=None, help="also write machine-readable output (gitignored)")
    p.add_argument("--no-opcodes", action="store_true", help="skip the opcode sweep (faster)")
    p.set_defaults(func=cmd_census)

    p = sub.add_parser("inventory", help="write one function inventory per module")
    _add_game(p)
    p.add_argument("--group", action="append", choices=list(GROUPS) + ["all"], default=None)
    p.set_defaults(func=cmd_inventory)

    p = sub.add_parser("lift", help="inventory, translate and compile the chosen modules")
    _add_game(p)
    p.add_argument("--group", action="append", choices=list(GROUPS) + ["all"], default=None)
    p.add_argument("--module", action="append", default=None, help="a module name (repeatable)")
    p.add_argument("--lib", default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--entries", default="real")
    p.add_argument("--clean", action="store_true")
    p.add_argument("--dead-frames", action="store_true",
                   help="lift non-local transfers (C++ exceptions, __except): scans the lifted modules for "
                        "continuation entries first (lift-out/aux_continuations.txt)")
    p.add_argument("--no-dead-frames", action="store_true", help="(default) disable non-local transfers")
    p.add_argument("--no-entry-hook", action="store_true", help="do not hook the frame function")
    p.add_argument("--keep-emulated", default=None, help="comma-separated hex VAs")
    p.set_defaults(func=cmd_lift)

    p = sub.add_parser("continuations",
                       help="scan the modules' exception tables and write the continuation entries")
    _add_game(p)
    p.add_argument("--group", action="append", choices=list(GROUPS) + ["all"], default=None,
                   help="default: all")
    p.add_argument("--out", default=None, help="default: %s" % AUX_FILE.relative_to(ROOT))
    p.add_argument("--refresh", action="store_true", help="write the inventories again first")
    p.set_defaults(func=cmd_continuations)

    p = sub.add_parser("doctor", help="check the toolchain and the game files")
    _add_game(p)
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("list", help="print the module map")
    p.set_defaults(func=cmd_list)
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = make_parser()
    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
