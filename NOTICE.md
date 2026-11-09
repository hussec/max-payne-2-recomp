# Notice

This project reuses the recompilation engine of **Max Payne Recomp** by aldotoa
(https://github.com/aldotoa/max-payne-recomp), which is MIT licensed.

The following parts are derived from it and retain its copyright:

- `lift/` — the x86-32 to C translator (`x86c.py`, `ops_*.py`, `functions.py`,
  `entries.py`, `build.py`, `modbases.py`, `runtime/`)
- `host/` — the loader and the Win32/D3D8/DSound/DInput HLE layer
- `render/`, `audio/` — the Metal renderer and the SDL3 mixer
- `tools/` — analysis helpers

Max Payne 2, Max Payne, their code and their content are the property of
Remedy Entertainment and Rockstar Games. This project is not affiliated with
or endorsed by them. It distributes no game data, no original binaries and no
code generated from them; every user lifts their own copy locally.

Original engine copyright (c) 2026 aldotoa, MIT License. See `LICENSE`.
