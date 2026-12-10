Ghosts Localization Kit — Full Edition v1.0
Developer: ATB (3TB) · Discord: maybeatb · TikTok: @xh4_h

Launch GLK.exe on Windows x64. Open Documentation/Guide.html.
Source: MIT. Third-party licenses are in Licenses.
The kit contains source, code dependencies and an invented CSV example. The Arabic reference is imported locally from your existing translated installation. Game assets, launchers, the previous installer, and external extraction tools are user-supplied.
v1.1: From Arabic seeds a target-language project. Sync updates existing FF, HEX and literal Lua records in one patch.
v1.2: Import a custom font into existing IW6 atlas slots and preview rendered text before building.

## v1.3.1 packaging update

Extract the entire archive, then open GLK.exe. `ThirdParty/python-bidi` is a required, separate LGPL component; see its NOTICE.md and the accompanying license texts. Do not move the executable alone. To rebuild, use Python 3.12 in a fresh virtual environment, install Source/requirements.txt and run Source/Build.ps1. No localization features have changed. The optional launcher directories are source snapshots only, not a verified source-to-binary build. Steam remains outside this release's tested scope. See the original compatibility and test reports for runtime limitations.
