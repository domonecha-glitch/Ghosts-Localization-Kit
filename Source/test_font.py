"""Test the newly added atlas build and one new-language project in a temporary game folder."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import zipfile

from glk_core import build, extract, install, load_ff, records, save_rows, read_rows, wrapped
from glk_font import assets, prepare, preview
from glk_sync import seed_from_arabic


def main():
    parser=argparse.ArgumentParser()
    for n in ("game","tool","font","report"):
        parser.add_argument("--"+n,type=Path,required=True)
    a=parser.parse_args()
    with TemporaryDirectory(prefix="glk-font-") as tmp:
        root=Path(tmp)
        game=root/"Game"
        atlas="zone/english/eng_code_post_gfx.ff"
        dialogue="zone/english/eng_patch_prologue.ff"
        for rel in (atlas,dialogue):
            target=game/rel
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(a.game/rel,target)
        spec,raster=prepare(game,a.tool,atlas,a.font,"ABC")
        image,w,h,fonts=assets(a.tool,game/atlas)
        assert image[131:]!=raster
        arabic="تجربة نص عربي في سطرين للمعاينة"
        png,rendered,missing=preview(image[:131]+raster,w,h,fonts["normalFont.json"],arabic,205,True)
        assert rendered != arabic and "\n" in rendered and not missing,missing
        assert len(png.getcolors(10000))>2
        sample,english,miss=preview(image[:131]+raster,w,h,fonts["normalFont.json"],"ABC",200,False)
        assert english=="ABC" and not miss and len(sample.getcolors(10000))>2
        plan=root/"local.glkfont"
        with zipfile.ZipFile(plan,"w") as z:
            z.writestr("font.json",json.dumps(spec))
            z.writestr("atlas.bc3",raster)
        rows,errors=extract(game)
        assert not errors
        row=next(r for r in seed_from_arabic(rows) if r["file"]==dialogue and r["key"].startswith(("SUBTITLE_","YOUNGBLOOD_")) and
                 r["arabic_reference"] and not r["translation"] and not __import__("re").search(r"\^[12]|\[\{|&&",r["original"]))
        # Small English target project targeting an existing plain or default-color subtitle record.
        target="ABC language sample"
        if "^7" in row["original"]:
            target="^7"*row["original"].count("^7")+target
        row["translation"]=target
        path=root/"Sample.glk.json"
        path.write_text(json.dumps({"game":str(game),"language":"en","rtl":False,"seeded":True,"font_plans":[str(plan)]}))
        cfg=json.loads(path.read_text())
        save_rows(root/"Sample.glk.csv",[row])
        selected=read_rows(root/"Sample.glk.csv")
        delta=root/"sample.glkpatch"
        assert build(game,a.tool,selected,delta,rtl=cfg["rtl"],font_plans=cfg["font_plans"])==2
        assert install(game,delta,root/"Restore","apply")==2
        assert dict(records(load_ff(game/dialogue)[3]))[row["key"]]==target
        installed,*_,new_metrics=assets(a.tool,game/atlas)
        assert installed[131:]==raster and new_metrics==fonts
        assert install(game,delta,root/"Restore","restore")==2
        assert (game/atlas).read_bytes()==(a.game/atlas).read_bytes()
    a.report.write_text("PASS: TTF import into existing BC3 atlas slots, VerifyZone and exact font/metric re-extraction, Arabic atlas preview with RTL shaping and wrapping, LTR preview, a new en project with Arabic reference, one translated sample, isolated patch install and restoration.\nUnverified: presentation during gameplay; new glyph-slot allocation; MP atlas writing.\n",encoding="utf-8")
    print(a.report)


if __name__=="__main__":
    main()

