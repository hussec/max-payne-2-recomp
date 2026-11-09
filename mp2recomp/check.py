"""Game-folder validation for Max Payne 2.

`check_game` is the single gate before inventory/lift/package.  It answers three questions:

* is every required module present (case-insensitively, as on Windows)?
* is every module byte-for-byte the version the generated C is tied to?
* are the `.ras` archives there?

A missing optional module (``oleacc``, ``eax``) is a warning; missing movies are a warning as
well.  A wrong hash is always an error: a repackaged or patched executable changes the code
the lifter produces, and the dispatcher table would no longer match.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from .modules import (
    DATA_FILES,
    MOVIE_FILES,
    MODULES,
    REQUIRED_ALWAYS,
    ROOT,
    find_ci,
    find_game_dir,
)

HASHES_FILE = ROOT / "tools" / "game-hashes.txt"


@dataclass
class GameCheck:
    folder: Path
    paths: dict[str, Path] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    hashes: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.problems

    def report(self) -> str:
        lines = ["Game folder: %s" % self.folder]
        if self.problems:
            lines.append("")
            lines.append("Problems:")
            lines += ["  - %s" % p for p in self.problems]
        if self.warnings:
            lines.append("")
            lines.append("Warnings:")
            lines += ["  - %s" % w for w in self.warnings]
        if self.ok:
            lines.append("All %d required modules match the supported version." % len(
                [m for m in MODULES if not m.optional or m.name in REQUIRED_ALWAYS]))
        return "\n".join(lines)


def expected_hashes(path: Path = HASHES_FILE) -> dict[str, set[str]]:
    """{lower-case relative path: {sha256, ...}} from tools/game-hashes.txt."""
    out: dict[str, set[str]] = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            digest, rel = line.split(None, 1)
            out.setdefault(rel.strip().replace("\\", "/").lower(), set()).add(digest.lower())
    return out


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_game(game: str | Path | None = None, *, movies: bool = False) -> GameCheck:
    """Validate a game folder.  Raises FileNotFoundError when no folder can be found."""
    folder = find_game_dir(game)
    if folder is None:
        raise FileNotFoundError(
            "no Max Payne 2 folder: pass --game DIR or set MP2_GAME_DIR (the folder with maxpayne2.exe)"
        )
    want = expected_hashes()
    result = GameCheck(folder=folder)

    for m in MODULES:
        path = find_ci(folder, m.rel)
        if path is None or not path.is_file():
            if m.optional and m.name not in REQUIRED_ALWAYS:
                result.warnings.append("optional module missing: %s" % m.rel)
            else:
                result.problems.append("missing %s" % m.rel)
            continue
        digest = sha256(path)
        result.hashes[m.rel] = digest
        allowed = want.get(m.rel.lower(), set())
        if not allowed:
            result.warnings.append("no recorded hash for %s (not checked)" % m.rel)
        elif digest not in allowed:
            result.problems.append(
                "%s is a different version than the one this project supports "
                "(sha256 %s)" % (m.rel, digest)
            )
        result.paths[m.rel] = path

    for rel in DATA_FILES:
        if find_ci(folder, rel) is None:
            result.problems.append("missing data file %s" % rel)
    for rel in MOVIE_FILES:
        if find_ci(folder, rel) is None:
            result.warnings.append("movie missing: %s (the intro can be skipped)" % rel)

    return result
