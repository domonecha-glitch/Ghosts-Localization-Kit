# Ghosts Localization Kit — Full Edition v1.3.1

Windows x64 localization editor and patch builder for Call of Duty: Ghosts (IW6). Maintained by ATB (3TB).

## Start here

1. Obtain the Windows release archive and open GLK.exe. Use a separate copy of your legally owned game as the patch target.
2. Select **New Project** or **From Arabic**, then choose your local game, optional Arabic reference, target language, and IW6-compatible ZoneTool. An optional GrayWolf CSV export provides the original text reference.
3. Extract text, edit or import the UTF-8 CSV, and validate control tokens. Use **Font Manager → prepare** with a legally usable TTF to replace existing glyphs in a supported game atlas. Check **Atlas preview** before building.
4. Build a patch. GLK verifies changed fastfiles and re-extracts edited text and font data. Use the installer’s **Verify** mode first. Use **Apply** to keep a backup and **Restore** to revert.

The [English and Arabic guide](Documentation/Guide.html) covers the editor, font plans, subtitle timings, and patch creation.

## What is new in v1.3

- **Tools** finds local ZoneTool and GrayWolf installations and links to their upstream releases. If an executable is stored elsewhere, use Settings to browse to it. GLK does not download or install tools silently.
- **Mode CSV** exports Campaign, Multiplayer, Extinction and Shared templates from the user's own extracted installation, plus a combined CSV and extraction log. GrayWolf source CSVs can supply the original text.
- The included Arabic glossary offers short reference terms without a translated game. Import your authorized larger Arabic reference locally when available.
- **Font Manager → slots** adds missing BMP glyphs to unused BC3 atlas space and updates the IW6 normalFont count and glyph array. Use the same target atlas when previewing and building.
- The separate [multiplayer launcher source snapshot](Launcher%20MP%20Source/GLK-NOTICE.md) records the available GPL source and compatibility changes.

See [v1.3 test results](Documentation/v1.3-Test-Report.md) for tested scope and remaining runtime gaps.

## Previous runtime evidence

An isolated IW6 single-player installation displayed both GLK test strings in the main menu. With the same strings and only the atlas restored, their glyphs reverted to the base style. See the [runtime report](Documentation/Runtime-Test.md) and [compatibility notes](Documentation/Compatibility.md).

## Build GLK on Windows

Install Python 3.12, then run:

    py -3.12 -m pip install -r "Source/requirements.txt"
    powershell -File "Source/Build.ps1"

The build writes GLK.exe in the repository root. The optional launcher source snapshot is maintained independently and is not used to build GLK.exe.

## License and credits

GLK is [MIT licensed](LICENSE). The separate [IW6 launcher source snapshot](Launcher%20Source/GLK-NOTICE.md) retains its upstream GPL license and notices. See [third-party credits](Licenses/Third-party.txt) for AlterWare, X Labs, ZoneTool, x64-zt, GrayWolf, NodNuat Translator and packaged dependencies.

This source tree and release archive contain no game fastfiles, game executables, game atlases, test patch or font file. Build patches using your own files and only distribute content you have permission to share. Call of Duty and Ghosts are marks of their respective owners. This is an independent project.

## v1.3.1 packaging update

Extract the entire archive, then open GLK.exe. `ThirdParty/python-bidi` is a required, separate LGPL component; see its NOTICE.md and the accompanying license texts. Do not move the executable alone. To rebuild, use Python 3.12 in a fresh virtual environment, install Source/requirements.txt and run Source/Build.ps1. No localization features have changed. The optional launcher directories are source snapshots only, not a verified source-to-binary build. Steam remains outside this release's tested scope. See the original compatibility and test reports for runtime limitations.
