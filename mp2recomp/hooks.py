"""Max Payne 2-specific code addresses used by the lifter and the host.

Every address below was recovered from the supported executable: the PE entry point, the MFC
vtables located through MSVC RTTI, and the callees of `CMaxPayneApp::Run`/`InitInstance`
(see `docs/modules.md` for the evidence).

The lifter's `--entry-hook` makes a lifted function call a host callback at entry.  The host
uses the frame function to drive one iteration of its loop, exactly as the Max Payne 1 host
used `0x40c020`.  `--exit-hook` and `--insn-hook` are kept for the widescreen work later.
"""
from __future__ import annotations

ENTRY_POINT = 0x4D34F0          # PE AddressOfEntryPoint 0xd34f0 + image base 0x400000
WINMAIN = 0x4D39D8              # jmp [MFC71!#1207] == AfxWinMain
AFX_WINMAIN_ORDINAL = 1207      # MFC71.DLL export ordinal

APP_VTABLE = 0x4E61A4           # .?AVCMaxPayneApp@@
INIT_INSTANCE = 0x403F00        # CMaxPayneApp vtable slot 22
RUN = 0x403F70                  # CMaxPayneApp vtable slot 23: while (frame()) {}
FRAME = 0x4028A0                # the only call in Run's loop
GAME_WINDOW_VTABLE = 0x4E6BAC   # .?AVCMaxPayneGameWindow@@

# InitInstance's three sub-steps, in order.
STARTUP_DIALOG = 0x403C80
DRIVER_SETUP = 0x401490
ENGINE_SETUP = 0x403D90

# Called by the host once per main-loop frame (lift/build.py --entry-hook).
ENTRY_HOOKS = (FRAME,)
