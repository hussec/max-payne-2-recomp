#!/usr/bin/env python3
"""Turn `mp2host --import-report` into a Markdown HLE-coverage report.

Usage: tools/import_report.py REPORT.txt docs/hle-coverage.md
The report lines are "DLL!Name handled|missing".  This is the tooling-side view of what the
host must implement; `missing` is not automatically a failure (many MFC71 delay imports are
never called by the game), but every entry on a startup or gameplay path must move to
`handled`.
"""
import collections
import sys
from pathlib import Path

# MFC features the game does not use; they can stay stubs, but are listed separately.
LOW_PRIORITY = {
    "ODBC32.DLL", "WININET.DLL", "OLEDLG.DLL", "COMCTL32.DLL", "COMDLG32.DLL",
    "WINSPOOL.DRV", "URLMON.DLL", "WS2_32.DLL", "WSOCK32.DLL", "OLE32.DLL",
    "OLEAUT32.DLL",
}
# Served by the runtime (heap.c, seh.c, hle_fast.c), not by an HleDef, so the host's table lookup
# reports them as missing; they are not.
RUNTIME_PROVIDED = {
    "KERNEL32.DLL!RaiseException", "KERNEL32.DLL!RtlUnwind",
    "KERNEL32.DLL!TlsGetValue", "KERNEL32.DLL!TlsSetValue",
    "KERNEL32.DLL!GetLastError", "KERNEL32.DLL!SetLastError",
    "KERNEL32.DLL!InitializeCriticalSection", "KERNEL32.DLL!EnterCriticalSection",
    "KERNEL32.DLL!LeaveCriticalSection", "KERNEL32.DLL!DeleteCriticalSection",
    "KERNEL32.DLL!HeapAlloc", "KERNEL32.DLL!HeapFree",
}


def main():
    report, out = sys.argv[1], sys.argv[2]
    rows = []
    for line in Path(report).read_text().splitlines():
        if not line.strip():
            continue
        key, status = line.rsplit(None, 1)
        rows.append((key, status))
    by_dll = collections.defaultdict(lambda: {"handled": 0, "runtime": 0, "missing": 0})
    missing = collections.defaultdict(list)
    for key, status in rows:
        dll = key.split("!", 1)[0]
        if key in RUNTIME_PROVIDED:
            status = "runtime"
        by_dll[dll][status] += 1
        if status == "missing":
            missing[dll].append(key.split("!", 1)[1])

    lines = ["# Max Payne 2: HLE coverage", "",
             "Generated from `mp2host --import-report` after mapping all 27 modules. The host",
             "resolves every import; a symbol without a lifted implementation becomes a stub.",
             "`handled` means a C handler exists (or the runtime serves it in `heap.c`/`seh.c`/",
             "`hle_fast.c`); `missing` means the process stops with the import's name if it is",
             "called. Many MFC71 delay imports are features the game never uses.", "",
             "## Summary", "",
             "| Provider | Handled | Runtime | Missing |", "|---|---:|---:|---:|"]
    total = collections.Counter()
    for dll in sorted(by_dll, key=str.lower):
        d = by_dll[dll]
        total.update(d)
        lines.append("| `%s` | %d | %d | %d |" % (dll, d["handled"], d["runtime"], d["missing"]))
    lines.append("| **total** | **%d** | **%d** | **%d** |" % (total["handled"], total["runtime"], total["missing"]))
    lines.append("")

    lines += ["## Startup-critical gaps", "",
              "Missing symbols outside the MFC-only providers, sorted by provider. These are the",
              "ones to implement first; the list is the work queue for the next bring-up run.", ""]
    for dll in sorted(missing, key=str.lower):
        if dll in LOW_PRIORITY:
            continue
        names = sorted(set(missing[dll]), key=str.lower)
        lines.append("### `%s` (%d)" % (dll, len(names)))
        lines.append("")
        lines.append(", ".join("`%s`" % n for n in names))
        lines.append("")

    lines += ["## MFC-only providers (low priority)", "",
              "These bring in OLE, ODBC, WinINet, COMCTL32, common dialogs and WinSock from MFC71.",
              "The game's own code does not import them; they are reachable only from MFC paths",
              "the port does not use. They stay as stubs until a call proves otherwise.", ""]
    for dll in sorted(missing, key=str.lower):
        if dll not in LOW_PRIORITY:
            continue
        names = sorted(set(missing[dll]), key=str.lower)
        lines.append("- `%s`: %d (%s)" % (dll, len(names), ", ".join(names[:12]) +
                                          (", …" if len(names) > 12 else "")))
    lines.append("")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text("\n".join(lines) + "\n")
    print("wrote %s (%d imports, %d handled, %d runtime, %d missing)" % (
        out, len(rows), total["handled"], total["runtime"], total["missing"]))


if __name__ == "__main__":
    main()
