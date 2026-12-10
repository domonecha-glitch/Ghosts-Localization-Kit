# python-bidi 0.6.12 — GNU LGPL v3 or later

GLK uses the LGPL-licensed pure-Python bidirectional algorithm by Yaacov Zamir and Meir Kriheli. The original upstream source distribution is included in this directory. Its verified upstream SHA-256 is bef41af9bfd16fc6cfc31d8b72a87023b52b5ebd468d9ff2f331a6843b2dad82.

Upstream: https://pypi.org/project/python-bidi/0.6.12/ and https://github.com/MeirKriheli/python-bidi

The distributed `bidi/algorithm.py` and `bidi/mirror.py` are unmodified. `bidi/__init__.py` is modified only to import the Python implementation rather than the optional Rust wrapper (GLK distribution change, December 2026). The native Rust extension is not bundled. The modified Python package is distributed under LGPL v3 or later. Copies of GPL v3, LGPL v3 and upstream credits are in `Licenses/python-bidi/` at the release root.

Users may modify or replace the separate `bidi` directory with an interface-compatible version of the library and run GLK.exe again. The library is deliberately not embedded in GLK.exe. Keep the folder structure; do not move GLK.exe alone. The full GLK application source and build instructions are also supplied, and the MIT terms of GLK do not restrict reverse engineering for debugging library modifications. No launcher or game binary is included.
