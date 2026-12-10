"""GLK project and IW6 FF localization backend."""
import csv
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
import subprocess
import tempfile
import zipfile
import zlib
from collections import Counter, defaultdict

import arabic_reshaper
# GLK 1.3.1: LGPL component remains separate, readable and replaceable.
import sys
_glk_root = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
_bidi_root = _glk_root / "ThirdParty" / "python-bidi"
if not (_bidi_root / "bidi" / "algorithm.py").is_file():
    raise ImportError("Extract the complete GLK release, including ThirdParty/python-bidi.")
sys.path.insert(0, str(_bidi_root))
from bidi.algorithm import get_display
import bsdiff4
from glk_sync import seed_from_arabic, synchronize

TAG = bytes.fromhex("ffffffffff fdfdfd") * 2
ENTRY = re.compile(re.escape(TAG) + rb"([^\0\xff]*)\0([A-Z][A-Za-z0-9_.-]{1,255})\0")
TOKEN = re.compile(r"\[\{[^}\r\n]+\}\]|&&\d+|\^\d|%(?:\d+\$)?[-+#0-9.*hlLzjt]*[diuoxXfFeEgGaAcCsSpn%]|[\x01-\x08\x0b\x0c\x0e-\x1f]")
FIELDS = ["mode", "file", "kind", "key", "source_text", "original", "arabic_reference", "translation", "format"]
PROTECTED = re.compile(r"^(PRESENCE_|FAKE_INTRO)", re.I)
RESHAPER = arabic_reshaper.ArabicReshaper(configuration={"ARABIC_LIGATURE_ALLAH": False})


def sha(data):
    return hashlib.sha256(data).hexdigest()


def under(root, relative):
    rel = PurePosixPath(relative)
    if str(rel) != relative or not rel.parts or rel.is_absolute() or ".." in rel.parts or "\\" in relative or ":" in relative:
        raise ValueError(f"Unsafe relative path: {relative}")
    target = root.joinpath(*rel.parts)
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Path escapes root: {relative}")
    return target


def ff_path(root, rel):
    if not re.fullmatch(r"zone/(?:[a-zA-Z0-9_-]+/)?[a-zA-Z0-9_-]+\.ff", rel):
        raise ValueError(f"Unsupported FF path: {rel}")
    return under(root, rel)


def load_ff(path):
    # IW6 stream reader from the verified Campaign Auditor and FF repair workflow.
    with path.open("rb") as f:
        header = f.read(28)
        if header[:8] not in (b"IWffu100", b"IWff0100"):
            raise ValueError("Unknown IW6 container")
        count = struct.unpack_from("<I", header, 24)[0]
        table = f.read(count * 24)
        sizes = f.read(16)
        signed = header.startswith(b"IWff0100")
        if signed:
            if f.read(8) != b"IWffs100":
                raise ValueError("Invalid signature header")
            f.seek(16376, 1)
        codec = zlib.decompressobj()
        payload = bytearray()
        while not codec.eof:
            chunk = f.read(2097152)
            if not chunk:
                raise ValueError("Truncated IW6 stream")
            payload.extend(codec.decompress(chunk))
            if signed and not codec.eof:
                f.seek(8192, 1)
    return header, table, sizes, bytes(payload)


def records(body):
    for match in ENTRY.finditer(body):
        yield match[2].decode("ascii"), match[1].decode("utf-8", "strict")


def write_ff(path, header, table, sizes, before, after):
    if header[:8] != b"IWffu100" or table:
        raise ValueError("Build requires an unsigned IW6 FF without an external stream table")
    payload = bytearray(after)
    struct.pack_into("<Q", payload, 0, len(payload) - 72)
    original_block = struct.unpack_from("<Q", before, 40)[0]
    struct.pack_into("<Q", payload, 40, original_block + max(0, len(after) - len(before)) + 64)
    packed = zlib.compress(payload, 6)
    old, total = struct.unpack("<QQ", sizes)
    length = 44 + len(packed)
    path.write_bytes(header + struct.pack("<QQ", length, length + total - old) + packed)


def zt(tool, work, *args):
    result = subprocess.run([str(tool), "-game", "iw6", "-path", str(work), "-no_cache", *args],
                            cwd=work, capture_output=True, timeout=180,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    output = (result.stdout + result.stderr).decode("utf-8", "replace")
    if result.returncode or re.search(r"fatal exception|(?im:^error:)", output, re.I):
        raise ValueError(output[-1200:].strip() or "ZoneTool failed")
    return output


def dump(tool, ff, kind, name):
    with tempfile.TemporaryDirectory(prefix="glk-") as folder:
        work = Path(folder)
        (work / "zone").mkdir()
        shutil.copy2(ff, work / "zone" / ff.name)
        zt(tool, work, "dumpasset", kind, name, ff.stem)
        return {p.name: p.read_bytes() for p in (work / "dump/assets").rglob("*") if p.is_file()}


def mode(rel, key=""):
    stem = Path(rel).stem.lower()
    if "alien" in stem or key.startswith("ALIEN"):
        return "Extinction"
    if re.search(r"(^|_)mp(_|$)", stem) or key.startswith("MPUI_"):
        return "Multiplayer"
    if any(x in stem for x in ("common", "ui", "code_")):
        return "Shared"
    return "Campaign"


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not set(FIELDS).issubset(reader.fieldnames or ()):
            raise ValueError("Use the GLK CSV template columns")
        return [{k: r.get(k) or "" for k in FIELDS} for r in reader]


def save_rows(path, rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    atomic(path, stream.getvalue().encode("utf-8-sig"))


def identity(row):
    return row["file"], row["kind"], row["key"]


def import_csv(current, path):
    incoming = read_rows(path)
    ids = [identity(r) for r in incoming]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate CSV identities")
    by_id = {identity(r): r for r in current}
    unknown = set(ids) - by_id.keys()
    if unknown:
        raise ValueError(f"Unknown CSV entries: {len(unknown)}")
    for row in incoming:
        key = identity(row)
        if row["original"] != by_id[key]["original"]:
            raise ValueError(f"Source text changed: {key}")
    for row in incoming:
        old = by_id[identity(row)]
        old["translation"], old["format"] = row["translation"], row["format"]


def extract(game, tool=None, arabic=None, originals=None, progress=lambda _: None):
    refs = {}
    if arabic:
        for m in ("sp", "mp"):
            path = arabic / "ghosts_arabic" / f"{m}.txt"
            if path.exists():
                refs[m] = dict((bytes.fromhex(k).decode(), bytes.fromhex(v).decode()) for k, v in
                               (line.split("\t") for line in path.read_text(encoding="utf-8-sig").splitlines() if line))
    rows, errors = [], []
    for ff in sorted((game / "zone").rglob("*.ff")):
        if not ff.stem.startswith("eng_"):
            continue
        rel = ff.relative_to(game).as_posix()
        progress(rel)
        try:
            body = load_ff(ff)[3]
            vals = dict(records(body))
            if tool:
                try:
                    vals.update({k: v.decode("utf-8-sig").rstrip("\0") for k, v in dump(tool, ff, "localize", "*").items()})
                except ValueError as e:
                    if "is not in zone" not in str(e):
                        errors.append(f"{rel} [ZoneTool] {e}")
            raw = {}
            if originals and (originals / f"{ff.stem}.csv").is_file():
                with (originals / f"{ff.stem}.csv").open(encoding="utf-8-sig", newline="") as stream:
                    raw = {r["key"]: r["text"] for r in csv.DictReader(stream)}
            for k, v in vals.items():
                m = mode(rel, k)
                ref = refs.get("mp" if m in ("Multiplayer", "Extinction") else "sp", {})
                rows.append(dict(zip(FIELDS, (m, rel, "localize", k, raw.get(k, v), v, ref.get(k, ""), "", "logical"))))
                # Keep the exact base value for SHA checks. GrayWolf text is a separate local reference.
                if raw.get(k) and not rows[-1]["arabic_reference"] and arabic == game and raw[k] != v:
                    rows[-1]["arabic_reference"] = v
            if tool and b"video/subtitles.csv\0" in body:
                sub = dump(tool, ff, "stringtable", "video/subtitles.csv")
                source = sub.get("subtitles.csv", b"").decode("utf-8-sig")
                for clip, start, end, value in csv.reader(io.StringIO(source)):
                    key = json.dumps([clip, start, end], ensure_ascii=False)
                    rows.append(dict(zip(FIELDS, (mode(rel), rel, "subtitle", key, value, value, "", "", "logical"))))
        except (ValueError, OSError, subprocess.SubprocessError) as e:
            errors.append(f"{rel}: {e}")
    return rows, errors


def visual_line(text, rtl):
    if not rtl or not re.search(r"[\u0600-\u06ff]", text):
        return text
    held = []
    def placeholder(match):
        held.append(match[0])
        return chr(0xE000 + len(held) - 1)
    cues = re.match(r"^(\^[12])([^:\r\n]+):\s*(\^7)\s*(.*)$", text)
    if cues:
        color, name, reset, body = cues.groups()
        return reset + visual_line(body, rtl) + " " + color + visual_line(name + ":", rtl) + reset
    value = TOKEN.sub(placeholder, text)
    value = get_display(RESHAPER.reshape(value), base_dir="R")
    return "".join(held[ord(c)-0xE000] if 0 <= ord(c)-0xE000 < len(held) else c for c in value)


def wrapped(text, rtl, width=0, metrics=None):
    def length(line):
        clean = TOKEN.sub("", line)
        return sum(metrics.get(ord(c), 10) for c in clean) if metrics else len(clean)
    result = []
    for raw in text.split("\n"):
        if not width or TOKEN.search(raw) or length(visual_line(raw, rtl)) <= width:
            result.append(visual_line(raw, rtl))
            continue
        current = ""
        for word in raw.split():
            candidate = (current + " " + word).strip()
            if current and length(visual_line(candidate, rtl)) > width:
                result.append(visual_line(current, rtl))
                current = word
            else:
                current = candidate
        result.append(visual_line(current, rtl))
    return "\n".join(result)


def validate(rows, rtl=False, metrics=None, width=0):
    counts = Counter(identity(r) for r in rows)
    issues = []
    for r in rows:
        key, t, old = identity(r), r["translation"], r["original"]
        if counts[key] > 1:
            issues.append(("error", key, "Duplicate identity"))
        if not t.strip():
            issues.append(("missing", key, "Translation empty"))
            continue
        if r["format"] not in ("logical", "stored"):
            issues.append(("error", key, "Unknown translation format"))
        if r["format"] == "logical" and re.search(r"[\ufb50-\ufefc]", t):
            issues.append(("error", key, "Already shaped Arabic. Select stored format."))
        rendered = wrapped(t, rtl, width, metrics) if r["format"] == "logical" else t
        expected, actual = Counter(TOKEN.findall(old)), Counter(TOKEN.findall(rendered))
        # Speaker display may require a leading default color; preserve all functional tokens.
        if actual != expected and actual != expected + Counter({"^7": 1}):
            issues.append(("error", key, "Color or control token mismatch"))
        if "\x00" in t or "\ufffd" in t:
            issues.append(("error", key, "Invalid text character"))
        if PROTECTED.search(r["key"]):
            issues.append(("error", key, "Protected runtime template"))
        if metrics:
            clean = TOKEN.sub("", rendered)
            missing = {f"U+{ord(c):04X}" for c in clean if ord(c) >= 32 and ord(c) not in metrics}
            if missing:
                issues.append(("warning", key, "Font coverage: " + ", ".join(sorted(missing))))
            if width and any(sum(metrics.get(ord(c), 10) for c in l) > width for l in clean.splitlines()):
                issues.append(("warning", key, "Exceeds configured width"))
    return issues


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".glk-")
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def verify_override_tokens(key, old, new, path):
    if Counter(TOKEN.findall(old.decode())) != Counter(TOKEN.findall(new.decode())):
        raise ValueError(f"Format tokens differ for {key.decode()} in {path}")


def prepare_sync(game, rows, rtl, width, metrics):
    """Resolve edits by key, then propagate the rendered value to each extracted FF variant."""
    values = {}
    for row in rows:
        if row["kind"] != "localize" or not row["translation"].strip():
            continue
        key = row["key"]
        value = wrapped(row["translation"], rtl, width, metrics) if row["format"] == "logical" else row["translation"]
        if key in values and value != values[key]:
            raise ValueError(f"Conflicting translations for {key}")
        values[key] = value
    overlays, notes = synchronize(game, {k:v.encode() for k,v in values.items()}, verify_override_tokens)
    # Refresh inline coverage from the actual base, including alternate copies omitted from the CSV.
    known = {identity(row) for row in rows}
    discovered = []
    for ff in sorted((game / "zone").rglob("eng_*.ff")):
        rel = ff.relative_to(game).as_posix()
        ff_path(game, rel)
        for key, original in records(load_ff(ff)[3]):
            code = (rel, "localize", key)
            if key in values and code not in known:
                discovered.append(dict(zip(FIELDS, (mode(rel, key), rel, "localize", key,
                                                    original, original, "", "", "stored"))))
                known.add(code)
    updated = []
    for row in [*rows, *discovered]:
        key = row["key"]
        if row["kind"] != "localize" or key not in values:
            updated.append(row)
            continue
        value = values[key]
        verify_override_tokens(key.encode(), row["original"].encode(), value.encode(), row["file"])
        updated.append(row | {"translation": value if value != row["original"] else "", "format": "stored"})
    return updated, overlays, notes


def build(game, tool, rows, out, rtl=False, width=0, metrics=None, sync=False, font_plans=()):
    overlays, notes = [], []
    if sync:
        if any(i[0] == "error" for i in validate(rows, rtl, metrics, width)):
            raise ValueError("Fix validation errors before building")
        rows, overlays, notes = prepare_sync(game, rows, rtl, width, metrics)
    groups = defaultdict(list)
    if any(i[0] == "error" for i in validate(rows, rtl, metrics, width)):
        raise ValueError("Fix validation errors before building")
    for r in rows:
        if r["translation"].strip():
            groups[r["file"]].append(r)
    font_by_file = {}
    for plan in font_plans:
        with zipfile.ZipFile(plan) as archive:
            spec = json.loads(archive.read("font.json"))
            data = archive.read("atlas.bc3")
        from glk_font import FONT_ZONE
        rel = spec["file"]
        if not FONT_ZONE.fullmatch(rel) or rel in font_by_file or sha(data)!=spec["new_sha256"]:
            raise ValueError("Invalid or duplicate font plan")
        font_by_file[rel] = spec, data
        groups.setdefault(rel, [])
    if not groups and not overlays:
        raise ValueError("No translations to build")
    if out.exists() or out.resolve().is_relative_to(game.resolve()):
        raise ValueError("Choose a new patch file outside the game")
    manifest = []
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as package:
        for rel, group in groups.items():
            ff = ff_path(game, rel)
            base = ff.read_bytes()
            h, table, sizes, body = load_ff(ff)
            changes = []
            expected = {}
            for row in group:
                key = row["key"]
                old = row["original"].encode()
                new = (wrapped(row["translation"], rtl, width, metrics) if row["format"] == "logical" else row["translation"]).encode()
                if row["kind"] == "localize":
                    marker = TAG + old + b"\0" + key.encode() + b"\0"
                    replacement = TAG + new + b"\0" + key.encode() + b"\0"
                elif row["kind"] == "subtitle":
                    marker, replacement = b"\0" + old + b"\0", b"\0" + new + b"\0"
                else:
                    raise ValueError(f"Unknown asset kind: {row['kind']}")
                if body.count(marker) != 1:
                    raise ValueError(f"Ambiguous, stale or non-inline asset: {key} / {rel}")
                expected[row["kind"], key] = new.decode()
                changes.append((body.index(marker), marker, replacement))
            last = len(body)
            changed = body
            for at, marker, replacement in sorted(changes, reverse=True):
                if at + len(marker) > last:
                    raise ValueError("Overlapping FF edits")
                changed = changed[:at] + replacement + changed[at + len(marker):]
                last = at
            with tempfile.TemporaryDirectory(prefix="glk-build-") as folder:
                work = Path(folder)
                target = work / "zone" / ff.name
                target.parent.mkdir()
                if rel in font_by_file:
                    from glk_font import assets, replace_atlas, insert_font_records
                    spec, raster = font_by_file[rel]
                    atlas, _, _, font_metrics = assets(tool, ff)
                    if sha(atlas[131:])!=spec["atlas_sha256"]:
                        raise ValueError(f"Font atlas base changed: {rel}")
                    changed = replace_atlas(changed, atlas[131:], raster)
                    changed, font_metrics = insert_font_records(changed, font_metrics, spec)
                write_ff(target, h, table, sizes, body, changed)
                zt(tool, work, "verifyzone", ff.stem)
                for kind in {k[0] for k in expected}:
                    if kind == "localize":
                        values = {k: v.decode("utf-8-sig").rstrip("\0") for k,v in dump(tool, target, "localize", "*").items()}
                    else:
                        def cues(archive):
                            return {(a,b,c):v for a,b,c,v in csv.reader(io.StringIO(archive["subtitles.csv"].decode("utf-8-sig")))}
                        before = cues(dump(tool, ff, "stringtable", "video/subtitles.csv"))
                        values = cues(dump(tool, target, "stringtable", "video/subtitles.csv"))
                        wanted = {tuple(json.loads(key)):v for (t,key),v in expected.items() if t == kind}
                        if values != before | wanted:
                            raise ValueError(f"Subtitle timing or neighboring cues changed: {rel}")
                        values = {json.dumps(k, ensure_ascii=False): v for k,v in values.items()}
                    for (t,key),v in expected.items():
                        if t == kind and values.get(key) != v:
                            raise ValueError(f"Extract-back failed: {key} / {rel}")
                if rel in font_by_file:
                    actual, _, _, actual_metrics = assets(tool,target)
                    if actual[131:]!=raster or actual_metrics!=font_metrics:
                        raise ValueError(f"Font extract-back failed: {rel}")
                final = target.read_bytes()
            delta = bsdiff4.diff(base, final)
            member = f"deltas/{len(manifest)}.bsdiff"
            package.writestr(member, delta)
            manifest.append({"file": rel, "original": sha(base), "patched": sha(final), "delta": member})
        for file, base, final in overlays:
            rel = file.relative_to(game).as_posix()
            patch_path(game, rel, 2)
            member = f"deltas/{len(manifest)}.bsdiff"
            package.writestr(member, bsdiff4.diff(base, final))
            manifest.append({"file": rel, "original": sha(base), "patched": sha(final), "delta": member})
        package.writestr("manifest.json", json.dumps({"version": 2 if sync else 1, "files": manifest,
                                                     "synchronization": notes}, indent=2, ensure_ascii=False))
    atomic(out, buffer.getvalue())
    return len(manifest)


def patch_path(root, relative, version):
    if version == 2 and re.fullmatch(
        r"ghosts_arabic/(sp|mp)\.txt|(?:iw6|data)/ui_scripts/(?:[a-zA-Z0-9_.-]+/)*[a-zA-Z0-9_.-]+\.lua",
        relative,
    ):
        return under(root, relative)
    return ff_path(root, relative)


def install(game, patch, backup, action="verify"):
    if action not in ("verify", "apply", "restore"):
        raise ValueError("Invalid action")
    if backup.resolve().is_relative_to(game.resolve()):
        raise ValueError("Select a backup directory outside the game")
    if action == "apply" and backup.exists():
        raise ValueError("Choose a new backup directory")
    jobs = []
    with zipfile.ZipFile(patch) as package:
        manifest = json.loads(package.read("manifest.json"))
        if manifest["version"] not in (1, 2) or not manifest["files"]:
            raise ValueError("Invalid patch manifest")
        seen = set()
        for item in manifest["files"]:
            rel = item["file"]
            if rel.lower() in seen:
                raise ValueError(f"Repeated path: {rel}")
            seen.add(rel.lower())
            path = patch_path(game, rel, manifest["version"])
            cur = path.read_bytes()
            base_hash, final_hash = item["original"], item["patched"]
            expected = final_hash if action == "restore" else base_hash
            if sha(cur) != expected:
                raise ValueError(f"SHA-256 mismatch: {rel}")
            saved = under(backup, rel)
            after = saved.read_bytes() if action == "restore" else bsdiff4.patch(cur, package.read(item["delta"]))
            if sha(after) != (base_hash if action == "restore" else final_hash):
                raise ValueError(f"Invalid result hash: {rel}")
            jobs.append((path, saved, cur, after))
    if action == "verify":
        return len(jobs)
    if action == "apply":
        backup.mkdir(parents=True, exist_ok=False)
        for _, saved, cur, _ in jobs:
            atomic(saved, cur)
            if sha(saved.read_bytes()) != sha(cur):
                raise ValueError(f"Backup verification failed: {saved}")
    done = []
    try:
        for path, _, cur, after in jobs:
            if sha(path.read_bytes()) != sha(cur):
                raise ValueError(f"File changed after preflight: {path}")
            atomic(path, after)
            done.append((path, cur))
            if sha(path.read_bytes()) != sha(after):
                raise ValueError(f"Write verification failed: {path}")
    except BaseException:
        for path, cur in reversed(done):
            atomic(path, cur)
        raise
    return len(jobs)

