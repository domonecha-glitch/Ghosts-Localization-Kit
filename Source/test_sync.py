"""New synchronization and project seeding regression, on an isolated copy."""
import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import zipfile
from glk_core import build, extract, install, load_ff, records, seed_from_arabic, TOKEN
from glk_sync import decode_lua, registrations


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--game", type=Path, required=True)
    p.add_argument("--tool", type=Path, required=True)
    a = p.parse_args()
    with TemporaryDirectory(prefix="glk-sync-") as folder:
        work = Path(folder)
        g = work / "game"
        root = g / "zone"
        (root / "english").mkdir(parents=True)
        name = "eng_patch_code_post_gfx.ff"
        for r in (Path("zone") / name, Path("zone/english") / name):
            shutil.copy2(a.game / r, g / r)
        rows, errors = extract(g)
        assert not errors
        sources = {}
        for row in rows:
            if not TOKEN.search(row["original"]) and row["original"] and not row["key"].startswith("PRESENCE_"):
                sources.setdefault(row["key"], []).append(row)
        key, pair = next((k,v) for k,v in sources.items() if len(v)==2 and all(
            any("\u0600" <= c <= "\u06ff" or "\ufb50" <= c <= "\ufefc" for c in r["original"]) for r in v))
        seed_from_arabic(pair)
        assert all(r["arabic_reference"] == r["original"] and not r["translation"] for r in pair)
        keyhex = key.encode().hex().encode()
        for name in ("sp", "mp"):
            d = g/"ghosts_arabic"/(name+".txt")
            d.parent.mkdir(exist_ok=True)
            d.write_bytes(keyhex+b"\t6f6c64\r\n")
        lua = g/"iw6/ui_scripts/test/__init__.lua"
        lua.parent.mkdir(parents=True)
        literal = f"game:addlocalizedstring('{key}', 'old')".encode()
        comment = b"-- "+literal
        lua.write_bytes(comment+b"\r\n"+literal+b"\r\n"+literal)
        original_lua = lua.read_bytes()
        pair[0]["translation"]="GLK synchronized"
        patch=work/"new.glkpatch"
        # Supply only one FF row to prove the other copy is discovered automatically.
        count=build(g,a.tool,pair[:1],patch,sync=True)
        assert count==5
        with zipfile.ZipFile(patch) as z:
            assert z.testzip() is None
        assert install(g,patch,work/"backup","apply")==5
        for row in pair:
            values=dict(records(load_ff(g/row["file"])[3]))
            assert values[key]=="GLK synchronized"
        for f in (g/"ghosts_arabic").glob("*.txt"):
            assert f.read_bytes()==keyhex+b"\t"+b"GLK synchronized".hex().encode()+b"\r\n"
        assert lua.read_bytes().startswith(comment+b"\r\n")
        assert [decode_lua(v[0]) for k,v in registrations(lua.read_bytes()) if k==key.encode()]==[b"GLK synchronized"]*2
        assert install(g,patch,work/"backup","restore")==5 and lua.read_bytes()==original_lua
        pair[1]["translation"]="GLK conflicting"
        try:
            build(g,a.tool,pair,work/"bad.glkpatch",sync=True)
        except ValueError as e:
            assert "Conflicting translations" in str(e)
        else:
            raise AssertionError("Conflicting translations accepted")
        lua.write_bytes(f"game:addlocalizedstring('{key}', lookup())".encode())
        try:
            build(g,a.tool,pair[:1],work/"dynamic.glkpatch",sync=True)
        except ValueError as e:
            assert "Dynamic Lua value" in str(e)
        else:
            raise AssertionError("Dynamic Lua value overwritten")
    print("PASS: Arabic reference seed, 2 real FF copies, 2 HEX dictionaries, 2 Lua registrations, comments preserved, restore, conflict and dynamic Lua rejection")


if __name__=="__main__":
    main()

