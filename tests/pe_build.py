"""Small 32-bit PE images for the tests, compiled here: no game files.

Needs clang (with the i686 Windows target), lld-link and llvm-dlltool.  The images import from a
made-up MSVCR71.dll; nothing runs them, the tools only read them.
"""
import os
import shutil
import subprocess
import unittest

TOOLS = ("clang", "lld-link", "llvm-dlltool")
IMPORTS = ("_CxxThrowException@8", "__CxxFrameHandler3", "printf")
# `type_info`'s vtable, which the catch type descriptors point at (data, so not from the import library)
TYPE_INFO = '.section .rdata,"dr"\n.globl "??_7type_info@@6B@"\n"??_7type_info@@6B@":\n.long 0\n'


def available():
    return all(shutil.which(t) for t in TOOLS)


def _run(cmd, cwd):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise unittest.SkipTest("cannot build the test PE (%s): %s" % (cmd[0], (r.stderr or r.stdout)[-300:]))


def build(directory, name, source, base=0x10000000, cxx=False, fixed=False):
    """Compile source (C, or C++ with exceptions) and link <directory>/<name>: a DLL, or with fixed an exe
    without base relocations.  The entry point is `entry` (stdcall, three arguments).  Returns the path."""
    src = os.path.join(directory, name + (".cpp" if cxx else ".c"))
    with open(src, "w") as fh:
        fh.write(source)
    with open(os.path.join(directory, "msvcr.def"), "w") as fh:
        fh.write("LIBRARY MSVCR71.dll\nEXPORTS\n" + "".join(i + "\n" for i in IMPORTS))
    with open(os.path.join(directory, "ti.s"), "w") as fh:
        fh.write(TYPE_INFO)
    target = "--target=i686-pc-windows-msvc"
    _run(["llvm-dlltool", "-m", "i386", "-d", "msvcr.def", "-l", "msvcr.lib", "-k"], directory)
    _run(["clang", target, "-c", "ti.s", "-o", "ti.obj"], directory)
    flags = ["-x", "c++", "-fexceptions", "-fcxx-exceptions", "-fno-rtti"] if cxx else []
    _run(["clang", target, "-O1", *flags, "-c", src, "-o", name + ".obj"], directory)
    kind = ["/fixed", "/subsystem:console"] if fixed else ["/dll"]
    _run(["lld-link", "/nologo", "/safeseh:no", "/entry:entry@12", "/nodefaultlib", "/base:0x%x" % base,
          "/out:" + name, *kind, name + ".obj", "ti.obj", "msvcr.lib"], directory)
    return os.path.join(directory, name)
