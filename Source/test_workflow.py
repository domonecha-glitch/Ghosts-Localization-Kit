"""Offline end-to-end tests on temporary copies of selected IW6 zones."""
import argparse
import json
from pathlib import Path
import re
import shutil
import tempfile
from glk_core import *


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--game",type=Path,required=True)
    p.add_argument("--zonetool",type=Path,required=True)
    p.add_argument("--report",type=Path,required=True)
    a=p.parse_args()
    selected=["eng_patch_prologue","eng_patch_code_post_gfx_mp","eng_patch_mp_alien_beacon","eng_patch_mp_ca_behemoth","eng_patch_common"]
    result=[]
    with tempfile.TemporaryDirectory(prefix="glk-e2e-") as t:
        root=Path(t)
        game=root/"game"
        (game/"zone/english").mkdir(parents=True)
        for stem in selected:
            rel="zone/english/"+stem+".ff"
            shutil.copy2(a.game/rel,game/rel)
        base={p:sha(p.read_bytes()) for p in (game/"zone").rglob("*.ff")}
        rows,errors=extract(game,a.zonetool,a.game)
        assert not errors,errors
        result.append(f"Extracted {len(rows)} entries including {sum(r['kind']=='subtitle' for r in rows)} timed rows")
        assert any(r["arabic_reference"] for r in rows)
        for stem in selected:
            if stem=="eng_patch_common":
                suitable=[r for r in rows if Path(r["file"]).stem==stem and r["kind"]=="subtitle" and r["original"] and load_ff(game/r["file"])[3].count(b"\0"+r["original"].encode()+b"\0")==1]
            else:
                suitable=[r for r in rows if Path(r["file"]).stem==stem and r["kind"]=="localize" and r["original"] and not PROTECTED.search(r["key"]) and not TOKEN.findall(r["original"])]
            if not suitable:
                result.append(f"No editable sample: {stem}");continue
            row=suitable[0];row["translation"]=row["original"]+" GLK";row["format"]="stored"
            result.append(f"Selected {row['mode']} / {stem} / {row['kind']}")
        csv_path=root/"translation.csv"
        save_rows(csv_path,rows)
        imported=read_rows(csv_path)
        assert rows==imported
        import_csv(rows,csv_path)
        assert not any(x[0]=="error" for x in validate(rows))
        assert "&&1" in wrapped("جرب &&1 الآن",True)
        assert wrapped("long line for GLK",False,8).count("\n")>=1
        assert wrapped("^2هيش: ^7جرّب",True).endswith("^7")
        result.append("CSV round trip, Arabic shaping, speaker color and wrap checks passed")
        font=a.game/"zone/english/eng_code_post_gfx.ff"
        metrics=dump(a.zonetool,font,"font","fonts/normalFont")
        assert len(json.loads(metrics["normalFont.json"])["glyphs"])>100
        result.append("Font metric extraction passed")
        patch=root/"fixture.glkpatch"
        try:
            count=build(game,a.zonetool,rows,patch)
        except ValueError as e:
            if not any(r["kind"]=="subtitle" and r["translation"] for r in rows):
                raise
            result.append(f"Timed subtitle edit rejected: {e}")
            for r in rows:
                if r["kind"]=="subtitle":r["translation"]=""
            count=build(game,a.zonetool,rows,patch)
        assert count>=3
        backup=root/"backup"
        assert install(game,patch,backup)==count
        assert install(game,patch,backup,"apply")==count
        assert any(sha(p.read_bytes())!=h for p,h in base.items())
        assert install(game,patch,backup,"restore")==count
        assert all(sha(p.read_bytes())==h for p,h in base.items())
        changed=next(p for p in base if p.stem=="eng_patch_prologue")
        changed.write_bytes(changed.read_bytes()+b"test")
        try:
            install(game,patch,root/"other")
        except ValueError as e:
            assert "SHA-256 mismatch" in str(e)
        else:
            raise AssertionError("Mismatched hash accepted")
        result.extend([f"{count} FF passed VerifyZone and extract-back",
                       "Bsdiff patch verify, apply, restore, and rejection of unknown SHA-256 passed"])
    a.report.write_text("\n".join(result)+"\n",encoding="utf8")
    print("\n".join(result))


if __name__=="__main__":
    main()

