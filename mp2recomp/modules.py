"""The Max Payne 2 module map.

All game DLLs ship with a preferred image base of ``0x10000000``.  The loader relocates each
one to the base below; the lifter must use the same addresses, because relocated absolute
pointers, vtables and the dispatch table are baked into the generated C.

The order of ``MODULES`` is the load order used by ``host/mp2host`` (runtime first, then the
engine, the plugins, the support DLLs, the video driver and the exe last).  DllMain runs in
this order, exactly as the Windows loader would run it once dependency loading has completed.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: The guest's current directory and the host-side game folder.
GAME_DIR_ENV = "MP2_GAME_DIR"
GAME_DIR_NAMES = ("Max Payne 2", "Max Payne 2 The Fall of Max Payne", "game")


@dataclass(frozen=True)
class Module:
    """One PE image the port loads."""

    rel: str                 # path inside the game folder, forward slashes
    base: int                # load address in the 32-bit guest
    group: str               # runtime | core | plugins | support | video | exe
    optional: bool = False   # a missing file is not fatal
    lift: bool = True        # part of the default lift set
    note: str = ""

    @property
    def name(self) -> str:
        return self.rel.rsplit("/", 1)[-1]


# Load order: runtime -> core engine -> plugins -> support -> video -> exe.
MODULES: tuple[Module, ...] = (
    # --- MSVC 7.1 runtime (shipped with the game; lifted like MP1's MSVC 6 runtime) ---
    Module("msvcr71.dll", 0x7C340000, "runtime", note="C runtime (preferred base)"),
    Module("msvcp71.dll", 0x7C3A0000, "runtime", note="C++ standard library (preferred base)"),
    Module("mfc71.dll", 0x5F400000, "runtime", note="MFC 7.1; relocated off its 0x7c140000 base"),
    Module("oleacc.dll", 0x7ACC0000, "runtime", optional=True, note="accessibility (optional)"),

    # --- Remedy core ---
    Module("rlmfc.dll", 0x10000000, "core", note="files, memory, math, timers, .ras archives"),
    Module("grphmfc.dll", 0x10400000, "core", note="image formats"),
    Module("e2mfc.dll", 0x10800000, "core", note="engine objects, camera, P_Driver"),
    Module("sndmfc.dll", 0x11000000, "core", note="DirectSound mixer and listener"),
    Module("eax.dll", 0x18E00000, "core", optional=True, note="EAX environmental audio"),

    # --- video ---
    Module("e2driver/binkw32.dll", 0x19000000, "video", note="Bink decoder"),
    Module("e2driver/e2_d3d8_driver_mfc.dll", 0x11400000, "video", note="Direct3D 8 driver"),

    # --- game plugins, in dependency order ---
    Module("X_SharedDBMFC.dll", 0x12000000, "plugins", note="shared game database"),
    Module("X_HelpersMFC.dll", 0x12800000, "plugins", note="helpers, progress bar"),
    Module("X_MessageMFC.dll", 0x12A00000, "plugins", note="message system"),
    Module("X_LevelMFC.dll", 0x12E00000, "plugins", note="level format"),
    Module("X_LevelRuntimeMFC.dll", 0x13200000, "plugins", note="runtime level"),
    Module("X_PhysicalSimulationMFC.dll", 0x13600000, "plugins", note="physics, ragdolls"),
    Module("X_AudioMFC.dll", 0x14400000, "plugins", note="game audio"),
    Module("X_ModesMFC.dll", 0x14A00000, "plugins", note="game modes"),
    Module("X_BasicModesMFC.dll", 0x15000000, "plugins", note="menus, HUD, console"),
    Module("X_Inputmfc.dll", 0x15800000, "plugins", note="input mapping"),
    Module("X_GameObjectsMFC.dll", 0x15C00000, "plugins", note="characters, weapons, objects"),

    # --- support ---
    Module("KF2MFC.dll", 0x18000000, "support", note="keyframe animation"),
    Module("PSysLibMFC.dll", 0x18800000, "support", note="particle system"),
    Module("T_GraphMFC.dll", 0x18A00000, "support", note="triangle/graph helpers"),
    Module("SysInfo.dll", 0x18C00000, "support", note="system information"),

    # --- the application ---
    Module("maxpayne2.exe", 0x400000, "exe", note="MFC71 app shell"),
)

#: Path -> base, for the lifter's modbases.py and for the host.
MODULE_BASES: dict[str, int] = {m.name.lower(): m.base for m in MODULES}

#: Modules that are always required, even if marked optional above.
REQUIRED_ALWAYS = {"maxpayne2.exe", "rlmfc.dll", "grphmfc.dll", "e2mfc.dll", "sndmfc.dll"}

#: The `.ras` archives the engine expects next to the exe.
DATA_FILES: tuple[str, ...] = (
    "MP2_Data.ras",
    "MP2_Init.ras",
    "MP2_Levels_A.ras",
    "MP2_Levels_B.ras",
    "MP2_Levels_C.ras",
    "MP2_English.ras",
    "MP2_Music.ras",
    "MP2_Sounds.ras",
)

#: Movies, decoded by Bink.  Optional: the game runs without them (the intro can be skipped).
MOVIE_FILES: tuple[str, ...] = (
    "movies/startup.bik",
    "movies/previously.bik",
    "movies/credits.bik",
)

GROUPS = ("runtime", "core", "plugins", "support", "video", "exe")

#: The group order used by `lift --group all`.
ALL_GROUPS = ("runtime", "core", "video", "plugins", "support", "exe")

#: Sizes are not trusted from the PE headers alone; the host checks for overlap at run time.
#: These are the 32-bit guest heap and the address-space reservation.
GUEST_HEAP_BASE = 0x20000000
GUEST_HEAP_SIZE = 0x20000000


def modules_in(groups: tuple[str, ...] | list[str] | None = None) -> list[Module]:
    """The modules in load order, optionally only those of `groups`."""
    if not groups or "all" in groups:
        return list(MODULES)
    wanted = set(groups)
    unknown = wanted - set(GROUPS)
    if unknown:
        raise ValueError("unknown group(s): %s" % ", ".join(sorted(unknown)))
    return [m for m in MODULES if m.group in wanted]


def lift_modules(groups: tuple[str, ...] | list[str] | None = None) -> list[Module]:
    """Like modules_in, but only modules the default lift set includes."""
    return [m for m in modules_in(groups) if m.lift]


def find_game_dir(explicit: str | os.PathLike[str] | None = None) -> Path | None:
    """Resolve the game folder: the argument, MP2_GAME_DIR, or a folder in the checkout."""
    if explicit:
        p = Path(explicit).expanduser()
        return p if p.is_dir() else None
    env = os.environ.get(GAME_DIR_ENV)
    if env:
        p = Path(env).expanduser()
        if p.is_dir():
            return p
    for name in GAME_DIR_NAMES:
        p = ROOT / name
        if p.is_dir():
            return p
    return None


def find_ci(folder: Path, rel: str) -> Path | None:
    """`rel` inside `folder`, matching every path part case-insensitively."""
    cur = folder
    for part in rel.replace("\\", "/").split("/"):
        if not part:
            continue
        try:
            names = os.listdir(cur)
        except OSError:
            return None
        hit = next((n for n in names if n.lower() == part.lower()), None)
        if hit is None:
            return None
        cur = cur / hit
    return cur


def module_paths(game: Path) -> dict[str, Path]:
    """Every module that exists in `game`, keyed by its canonical `rel`."""
    out = {}
    for m in MODULES:
        p = find_ci(game, m.rel)
        if p is not None and p.is_file():
            out[m.rel] = p
    return out


def data_paths(game: Path) -> dict[str, Path]:
    out = {}
    for rel in DATA_FILES + MOVIE_FILES:
        p = find_ci(game, rel)
        if p is not None and p.is_file():
            out[rel] = p
    return out
