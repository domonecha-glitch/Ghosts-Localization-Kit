GLK v1.0 — Source assembly. Reusing verified IW6 FF repack and ZoneTool verification, plus SHA-256 and bsdiff4 workflow.
Implemented the editor, project/CSV workflow, RTL preview, font metric selection, bilingual navigation, and hash-gated FF delta backend. Integration tests use temporary copies.
- Completed: project editor, search/mode filters, UTF-8 CSV, local Arabic HEX reference, per-line Arabic shaping and RTL preview, ZoneTool font metrics and cinematic cue extraction.
- Tested: 9454 entries including 258 timed rows. Five real-zone samples passed VerifyZone, extract-back, bsdiff application and SHA-256 restore. Bad base SHA-256 rejected. Frozen Tk executable started and switched to Arabic.
- Existing fixes travel with the user's base. No game assets, launcher, existing installer or externally licensed tool binaries are bundled.
- Remaining: font atlas creation/embedding, Lua/HEX override synchronization, non-Arabic RTL and Steam/game runtime compatibility. Signed/streamed FF builds are refused. Exact runtime width and all DLC coverage are not certified.
- Rebuild: Source/Build.ps1. Re-run backend integration: Source/test_workflow.py --game <path> --zonetool <path> --report <path>.
v1.1 in progress: existing FF, HEX and literal Lua registrations will converge on a single translated value. New target-language projects can be seeded from the Arabic installation.

## v1.1 — synchronization
- From Arabic creates an independent language project with Arabic reference values and an empty target column.
- A single edit propagates to every discovered matching inline FF record, existing SP/MP HEX entries and existing literal Lua registrations. No new registrations are inserted.
- Verified loader precedence in the local Ghosts SP source: literal Lua overrides are consulted before the engine fallback. Matching known copies makes precedence immaterial for these values. HEX runtime precedence was not observed.
- Isolated regression passed: one edit, two actual FF files, two HEX files, two Lua registrations, Lua comments preserved, full restoration. Conflicting edits and computed Lua values on a known key were rejected.
- Known limits: unknown computed Lua keys, indirect registrations, other loaders and non-inline FF storage are not automatically rewritten.
Font update in progress: reused the shipped BC3 atlas and the existing glyph coordinates, preserving the base font metrics and non-font assets.

## v1.2 — custom fonts and atlas preview
- Imports locally supplied TTF/OTF into existing IW6 BC3 glyph slots while preserving dimensions and game metrics. Font plans can be attached or removed before building.
- Patch build checks ZoneTool parsing and exact re-extraction of the patched atlas and original font metrics. Preview uses the actual atlas, direction, colors and configurable width.
- New-functions test: Arabic-reference English project with one sample line and custom font, applied and restored on a disposable campaign fixture. The MP atlas build and re-extraction also passed. Arabic RTL and English LTR raster previews passed.
- Gameplay rendering was not tested. New glyph-slot allocation is unsupported; OTF import and other atlas encodings were not tested.
v1.2 release acceptance: isolated campaign main menu rendered the GLK text and custom glyph raster. Restoring only the test atlas changed the glyph shape without changing the text. Prepared a GitHub source tree with English README, usage guide, license notices and GPL launcher source snapshot.
v1.3 in progress: local full template extraction, public glossary, tool setup assistant, and font glyph insertion.

## v1.3
Per-mode template workflow, public glossary, tool detection and new normalFont glyph slots implemented and tested. The local extraction produced 40,031 rows. Included the final multiplayer launcher's traced source snapshot and existing source-level compatibility fixes.
Runtime: Ghost Stories cinematic marker verified. Prison Break and Point of Contact opened in the isolated copy, with no new dialogue marker confirmed. Restored both test patches and verified original hashes.

## v1.3.1 packaging
Separate LGPL library and source distribution; no localization feature changes. See Documentation/v1.3.1-Packaging.md for build verification results.
