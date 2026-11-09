# Hand-written replacements for lifted functions

`lift/build.py` picks up every `.c` here whose functions are all present in the lift set and
links it in place of the generated C (the generated C is still compiled as
`lifted_<va>` for the fallback). This is where a hot or awkward function can be replaced by a
readable, faster implementation without touching the translator.

Max Payne 2 hot spots will be added here after profiling, as Max Payne 1 did for its vertex
transform path. Nothing game-derived is committed: these are original C functions written for
interoperability, checked against the recompiled originals.
