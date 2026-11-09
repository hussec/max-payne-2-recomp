"""Load addresses of the Max Payne 2 modules and the base-relocation rule.

The single source of truth is :mod:`mp2recomp.modules`; this shim keeps the lifter usable as
standalone scripts (`python3 lift/functions.py ...`) without duplicating the base map.

All game DLLs prefer ``0x10000000``, so ``target_base`` returns the MP2 assignment rather than
the PE's preferred base.  The exe stays at ``0x400000``.
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from mp2recomp.modules import MODULE_BASES as _MP2_BASES  # noqa: E402

#: file name (lower case) -> load base used by both the lifter and the host.
MODULE_BASES = dict(_MP2_BASES)

IMAGE_REL_BASED_HIGHLOW = 3


def target_base(path, preferred, base=None):
    """The base to map the PE at: `base` if given, else the MP2 load base for its file name."""
    if base is not None:
        return base
    return MODULE_BASES.get(os.path.basename(path).lower(), preferred)


def highlow_fixups(pe, delta):
    """[(rva, value)] for every IMAGE_REL_BASED_HIGHLOW site: the dword currently at rva (as
    stored in the file for the preferred base) plus delta, mod 2**32. Apply with the image's
    own bytes; `pe` itself is not modified."""
    out = []
    for blk in getattr(pe, "DIRECTORY_ENTRY_BASERELOC", []):
        for ent in blk.entries:
            if ent.type == IMAGE_REL_BASED_HIGHLOW:
                old = pe.get_dword_at_rva(ent.rva)
                assert old is not None, "relocation site outside the file image: 0x%x" % ent.rva
                out.append((ent.rva, (old + delta) & 0xFFFFFFFF))
    return out
