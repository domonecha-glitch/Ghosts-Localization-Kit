"""Build local per-mode translation workbooks and discover extraction tools."""
import csv
import os
from pathlib import Path
import shutil

MODES=("Campaign","Multiplayer","Extinction","Shared")
UPSTREAM={
    "ZoneTool":"https://github.com/Joelrau/x64-zt",
    "GrayWolf":"https://github.com/Kenshin9977/GrayWolf/releases",
}


def local_tools(game):
    local=Path(os.environ.get("LOCALAPPDATA",Path.home()/"AppData/Local"))
    # The normal Windows path can differ from LOCALAPPDATA inside a sandbox.
    roots=(local,Path.home()/"AppData/Local")
    zt=shutil.which("zonetool") or shutil.which("x64-zt")
    if not zt:
        zt=next((str(p) for p in (game/"zonetool.exe",game/"x64-zt.exe") if p.is_file()),"")
    gray=shutil.which("GrayWolf") or next((str(p) for root in roots for p in
        (root/"Programs/GrayWolf/GrayWolf.exe",) if p.is_file()),"")
    originals=next((str(p) for root in roots for p in
        (root/"Programs/GrayWolf/exported_files/ghosts/localize",) if any(p.glob("*.csv"))),"")
    return {"zonetool":zt, "graywolf":gray, "originals":originals}


def glossary(path):
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8-sig",newline="") as f:
        return {row["English"].strip().casefold():row["Arabic"] for row in csv.DictReader(f)}


def fill_public_reference(rows, terms):
    for row in rows:
        english=(row.get("source_text") or row["original"]).strip().casefold()
        if not row["arabic_reference"] and english in terms:
            row["arabic_reference"]=terms[english]
    return rows


def mode_templates(output, rows, errors=()):
    from glk_core import save_rows, atomic
    output.mkdir(exist_ok=False,parents=True)
    for mode in MODES:
        save_rows(output/(mode+".csv"),[r for r in rows if r["mode"]==mode])
    save_rows(output/"All.csv",rows)
    atomic(output/"Extraction.txt",("\n".join(errors) or "No extraction errors reported.").encode())

