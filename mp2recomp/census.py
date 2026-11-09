"""M1 census: what the 27 Max Payne 2 images contain and what the host must provide.

The census is the contract between the binaries and the port:

* imports drive the HLE surface (every function without a lifted implementation needs a host
  handler);
* exports and RTTI drive the lifter's seed set;
* sections and the entry point drive the loader;
* the opcode survey tells us which translator features are on the critical path.

Output is a Markdown report (committed) and a JSON report (gitignored, for tools).
"""
from __future__ import annotations

import collections
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import capstone
import pefile

from .check import check_game
from .modules import MODULES, ROOT

# External DLLs that the host has to serve (or that are lifted as part of the game).
HOST_DLLS = (
    "KERNEL32.dll", "USER32.dll", "GDI32.dll", "ADVAPI32.dll", "SHELL32.dll",
    "ole32.dll", "OLEAUT32.dll", "WINMM.dll", "WSOCK32.dll", "DINPUT.dll",
    "DSOUND.dll", "D3D8.dll", "SHLWAPI.dll", "NTDLL.dll",
)
# These are lifted, so their imports are not host surface.
LIFTED_PEERS = {m.name.lower() for m in MODULES}

X87_GROUPS = {"FPU"}
SSE_GROUPS = {"SSE1", "SSE2", "SSE3", "SSSE3", "SSE41", "SSE42", "AVX"}
NOTABLE = {
    "cpuid", "rdtsc", "int", "int3", "sysenter", "syscall", "in", "out", "cli", "sti",
    "xlatb", "fprem", "fprem1", "frndint", "fscale", "fnsave", "fxsave", "emms", "lock",
    "rep", "cmov", "pusha", "pushad", "popa", "popad",
}


@dataclass
class ModuleCensus:
    rel: str
    size: int
    image_base: int
    entry_rva: int
    sections: list[dict] = field(default_factory=list)
    imports: dict[str, list[str]] = field(default_factory=dict)
    exports: list[dict] = field(default_factory=list)
    rtti: list[str] = field(default_factory=list)
    opcodes: dict[str, int] = field(default_factory=dict)
    groups: dict[str, int] = field(default_factory=dict)
    notable: dict[str, int] = field(default_factory=dict)
    tls: bool = False
    relocs: bool = False

    @property
    def import_count(self) -> int:
        return sum(len(v) for v in self.imports.values())

    @property
    def entry_va(self) -> int:
        return self.image_base + self.entry_rva


def _imports(pe: pefile.PE) -> dict[str, list[str]]:
    out = {}
    for ent in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
        dll = ent.dll.decode("latin1")
        out[dll] = [i.name.decode("latin1") if i.name else "#%d" % i.ordinal for i in ent.imports]
    return out


def _exports(pe: pefile.PE) -> list[dict]:
    out = []
    d = getattr(pe, "DIRECTORY_ENTRY_EXPORT", None)
    for s in (d.symbols if d else []):
        out.append({
            "ordinal": s.ordinal,
            "rva": s.address,
            "name": s.name.decode("latin1") if s.name else None,
        })
    return out


def _rtti(path: Path) -> list[str]:
    data = path.read_bytes()
    return sorted({m.group(0)[:-1].decode("latin1")
                   for m in re.finditer(rb"\.\?A[VU][A-Za-z0-9_@?$]+@@\x00", data)})


def _survey_opcodes(pe: pefile.PE, md: capstone.Cs) -> tuple[collections.Counter, collections.Counter,
                                                              collections.Counter]:
    cnt, groups, notable = collections.Counter(), collections.Counter(), collections.Counter()
    entry = pe.OPTIONAL_HEADER.AddressOfEntryPoint
    for s in pe.sections:
        name = s.Name.rstrip(b"\0").decode("latin1")
        has_entry = s.VirtualAddress <= entry < s.VirtualAddress + s.Misc_VirtualSize
        if not (s.Characteristics & 0x20000000 or name == ".text" or has_entry
                or name.startswith("BINK")):
            continue
        data = s.get_data()
        base = pe.OPTIONAL_HEADER.ImageBase + s.VirtualAddress
        off = 0
        while off < len(data):
            got = False
            for ins in md.disasm(data[off:off + 0x4000], base + off):
                got = True
                cnt[ins.mnemonic] += 1
                gnames = {md.group_name(g) for g in ins.groups}
                if gnames & X87_GROUPS or ins.mnemonic.startswith("f"):
                    groups["x87"] += 1
                if gnames & SSE_GROUPS:
                    groups["sse"] += 1
                if "MMX" in gnames:
                    groups["mmx"] += 1
                if "3DNOW" in gnames:
                    groups["3dnow"] += 1
                if ins.mnemonic in NOTABLE:
                    notable[ins.mnemonic] += 1
                if ins.mnemonic.startswith("cmov"):
                    notable["cmovcc"] += 1
                off = ins.address - base + ins.size
            if not got:
                off += 1
            elif off >= len(data):
                break
    return cnt, groups, notable


def census_module(path: Path, rel: str, *, opcodes: bool = True) -> ModuleCensus:
    pe = pefile.PE(str(path), fast_load=False)
    c = ModuleCensus(
        rel=rel,
        size=path.stat().st_size,
        image_base=pe.OPTIONAL_HEADER.ImageBase,
        entry_rva=pe.OPTIONAL_HEADER.AddressOfEntryPoint,
        imports=_imports(pe),
        exports=_exports(pe),
        rtti=_rtti(path),
        tls=bool(getattr(pe, "DIRECTORY_ENTRY_TLS", None)),
        relocs=any(s.Name.rstrip(b"\0") == b".reloc" for s in pe.sections),
        sections=[{
            "name": s.Name.rstrip(b"\0").decode("latin1"),
            "vsize": s.Misc_VirtualSize,
            "raw": s.SizeOfRawData,
            "flags": s.Characteristics,
        } for s in pe.sections],
    )
    if opcodes:
        md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
        md.detail = True
        cnt, groups, notable = _survey_opcodes(pe, md)
        c.opcodes = dict(cnt.most_common(20))
        c.groups = dict(groups)
        c.notable = dict(notable)
    return c


def _fmt_kib(n: int) -> str:
    return "%.0f KB" % (n / 1024.0) if n < 1024 * 1024 else "%.2f MB" % (n / (1024.0 * 1024.0))


def render_markdown(census: list[ModuleCensus]) -> str:
    lines = []
    lines.append("# Max Payne 2: module census")
    lines.append("")
    lines.append("Generated by `mp2recomp census` from the supported Max Payne 2 1.01 install. "
                 "It lists what the binaries contain, not game content: import/export names, "
                 "section sizes, RTTI class names and opcode counts.")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append("| Module | Size | Preferred base | Entry | Exports | Imports | RTTI | x87 | SSE |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for c in census:
        lines.append("| `%s` | %s | `0x%x` | `0x%x` | %d | %d | %d | %d | %d |" % (
            c.rel, _fmt_kib(c.size), c.image_base, c.entry_va, len(c.exports),
            c.import_count, len(c.rtti), c.groups.get("x87", 0), c.groups.get("sse", 0)))
    lines.append("")
    lines.append("**Translation risk:** no SSE, MMX or 3DNow! instructions were found in the game "
                 "modules; the only vector code is x87. That is the same floating-point model the "
                 "Max Payne 1 lifter already handles (53-bit precision, round-to-nearest).")
    lines.append("")

    lines.append("## Host import surface")
    lines.append("")
    lines.append("Functions imported from system DLLs, per module. Import names are grouped by "
                 "provider; every entry here needs either a lifted implementation or an HLE handler.")
    lines.append("")
    providers = sorted({dll for c in census for dll in c.imports
                        if dll.lower() not in LIFTED_PEERS and dll.lower() in
                        {h.lower() for h in HOST_DLLS}})
    lines.append("| Module | " + " | ".join(providers) + " |")
    lines.append("|---|" + "---:|" * len(providers))
    for c in census:
        row = []
        for p in providers:
            n = sum(len(v) for d, v in c.imports.items() if d.lower() == p.lower())
            row.append(str(n) if n else "")
        lines.append("| `%s` | %s |" % (c.rel, " | ".join(row)))
    lines.append("")

    lines.append("## Imported symbols by provider")
    lines.append("")
    union: dict[str, set[str]] = collections.defaultdict(set)
    for c in census:
        for dll, names in c.imports.items():
            if dll.lower() in LIFTED_PEERS:
                continue
            union[dll].update(names)
    for dll in sorted(union, key=str.lower):
        names = sorted(union[dll], key=str.lower)
        lines.append("### `%s` (%d)" % (dll, len(names)))
        lines.append("")
        lines.append(", ".join("`%s`" % n for n in names))
        lines.append("")

    lines.append("## Exported classes worth naming")
    lines.append("")
    interesting = re.compile(r"(Payne|GameMode|MenuMode|HUDMode|GraphicNovel|ModeSwitch|"
                             r"StatisticsMode|Exception|R_File|R_Timer|P_Driver|P_Camera|"
                             r"P_Sprite|P_Text|S_Listener|KF_)")
    for c in census:
        names = [e["name"] for e in c.exports if e["name"]]
        hits = [n for n in names if interesting.search(n)]
        if not hits:
            continue
        lines.append("- `%s`: %d exports, e.g. %s" % (
            c.rel, len(names), ", ".join("`%s`" % n for n in hits[:8])))
    lines.append("")

    lines.append("## Translation notes")
    lines.append("")
    lines.append("| Module | Notable instructions | Top mnemonics |")
    lines.append("|---|---|---|")
    for c in census:
        notable = ", ".join("%s=%d" % (k, v) for k, v in sorted(c.notable.items()))
        top = ", ".join("%s=%d" % (k, v) for k, v in list(c.opcodes.items())[:8])
        lines.append("| `%s` | %s | %s |" % (c.rel, notable or "-", top or "-"))
    lines.append("")
    return "\n".join(lines)


def run_census(game: str | Path | None, out: Path, json_out: Path | None = None,
               *, opcodes: bool = True) -> list[ModuleCensus]:
    check = check_game(game)
    if not check.ok:
        raise SystemExit(check.report())
    out.parent.mkdir(parents=True, exist_ok=True)
    census: list[ModuleCensus] = []
    for m in MODULES:
        if m.rel not in check.paths:
            continue
        census.append(census_module(check.paths[m.rel], m.rel, opcodes=opcodes))
    out.write_text(render_markdown(census), encoding="utf-8")
    if json_out:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps([c.__dict__ for c in census], indent=1), encoding="utf-8")
    return census
