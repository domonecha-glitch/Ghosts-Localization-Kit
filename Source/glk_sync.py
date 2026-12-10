"""Inventory and update existing IW6 text overrides without changing loader scripts."""
import re

HEX = re.compile(rb"(?m)^([0-9a-fA-F]+)\t([0-9a-fA-F]*)(?=\r?$)")
LUA_LEX = re.compile(
    rb"--\[(?P<comment_eq>=*)\[.*?\](?P=comment_eq)\]"
    rb"|--[^\n]*"
    rb"|\[(?P<string_eq>=*)\[.*?\](?P=string_eq)\]"
    rb"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'"""
    rb"|[A-Za-z_][A-Za-z_0-9]*|[^\s]",
    re.S,
)
ESCAPE = re.compile(rb"\\(\d{1,3}|\r\n|.)", re.S)
ESCAPES = {b"a": b"\a", b"b": b"\b", b"f": b"\f", b"n": b"\n", b"r": b"\r",
           b"t": b"\t", b"v": b"\v", b"\r\n": b"\n"}


def decode_lua(raw):
    return ESCAPE.sub(lambda m: bytes([int(m[1])]) if m[1].isdigit()
                      else ESCAPES.get(m[1], m[1]), raw[1:-1])


def registrations(raw):
    tokens = [m for m in LUA_LEX.finditer(raw) if not m[0].startswith(b"--")]
    for i, m in enumerate(tokens):
        if m[0].lower() != b"addlocalizedstring" or i+5 >= len(tokens):
            continue
        opening, key, comma, value, closing = tokens[i+1:i+6]
        if opening[0] != b"(":
            continue
        if comma[0] != b"," or key[0][:1] not in (b"'", b'"'):
            yield None, None
        elif closing[0] != b")" or value[0][:1] not in (b"'", b'"'):
            yield decode_lua(key[0]), None
        else:
            yield decode_lua(key[0]), value


def apply_spans(raw, spans):
    for start, end, value in sorted(spans, reverse=True):
        raw = raw[:start] + value + raw[end:]
    return raw


def synchronize(game, translations, verify_tokens):
    """Each existing registration for a target key receives the same rendered value."""
    changes, notes = [], []
    targets = {k.encode(): v for k, v in translations.items()}
    if not targets:
        return changes, notes
    for mode in ("sp", "mp"):
        file = game / "ghosts_arabic" / f"{mode}.txt"
        if not file.is_file():
            continue
        raw = file.read_bytes()
        spans = []
        for match in HEX.finditer(raw):
            key = bytes.fromhex(match[1].decode())
            if key not in targets:
                continue
            old = bytes.fromhex(match[2].decode())
            new = targets[key]
            verify_tokens(key, old, new, file)
            if new != old:
                spans.append((match.start(2), match.end(2), new.hex().encode()))
                notes.append((key.decode(), file.relative_to(game).as_posix(), "HEX", "updated"))
        if spans:
            changes.append((file, raw, apply_spans(raw, spans)))
    dynamic = 0
    for folder in ("iw6/ui_scripts", "data/ui_scripts"):
        for file in sorted((game / folder).rglob("*.lua")):
            if not file.resolve().is_relative_to(game.resolve()):
                raise ValueError(f"Lua path escapes game: {file}")
            raw = file.read_bytes()
            spans = []
            for key, match in registrations(raw):
                if key is None:
                    dynamic += 1
                if key not in targets:
                    continue
                if match is None:
                    raise ValueError(f"Dynamic Lua value for {key.decode()} in {file}")
                old = decode_lua(match[0])
                new = targets[key]
                verify_tokens(key, old, new, file)
                if new != old:
                    quote = match[0][:1]
                    encoded = b"".join(b"\\%03d" % b for b in new)
                    spans.append((match.start(), match.end(), quote + encoded + quote))
                    notes.append((key.decode(), file.relative_to(game).as_posix(), "Lua", "updated"))
            if spans:
                changes.append((file, raw, apply_spans(raw, spans)))
    if dynamic:
        notes.append(("*", "", "Lua", f"{dynamic} computed registrations could not be attributed to a key"))
    return changes, notes


def seed_from_arabic(rows):
    """Use Arabic as reference while keeping target translations blank."""
    for row in rows:
        if not row["arabic_reference"] and re.search(r"[\u0600-\u06ff\ufb50-\ufefc]", row["original"]):
            row["arabic_reference"] = row["original"]
    return rows

