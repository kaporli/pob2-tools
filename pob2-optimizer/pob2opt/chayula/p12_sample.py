import re

GEM_ID = "Metadata/Items/Gems/SkillGemFlickerStrike"
_STR = r'"((?:[^"\\]|\\.)*)"'


def _block(lines, anchor, what):
    """Return (start, end) 0-based line indexes of the one brace block opened by anchor."""
    starts = [i for i, ln in enumerate(lines) if re.match(anchor, ln)]
    if len(starts) != 1:
        raise ValueError(f"{what}: expected exactly one anchored entry, found {len(starts)}")
    depth, seen, instr, esc = 0, False, False, False
    for i in range(starts[0], len(lines)):
        j, ln = 0, lines[i]
        while j < len(ln):
            c = ln[j]
            if instr:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    instr = False
            elif c == '"':
                instr = True
            elif ln.startswith("--", j):
                break
            elif c == "{":
                depth += 1
                seen = True
            elif c == "}":
                depth -= 1
            j += 1
        instr = False
        if seen and depth == 0:
            return starts[0], i
        if depth < 0:
            break
    raise ValueError(f"{what}: unterminated or malformed block")


def _field(lines, start, end, name, what):
    hits = []
    for i in range(start + 1, end + 1):
        m = re.match(rf"^\s*{name}\s*=\s*{_STR}\s*,?\s*(--.*)?$", lines[i])
        if m:
            hits.append((i + 1, m.group(1)))
    if len(hits) != 1:
        raise ValueError(f"{what}: field {name} found {len(hits)} times")
    return hits[0]


def _lines(text, what):
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{what}: empty or non-string input")
    return text.splitlines()


def compare_samples(links, strength, gems_lua: str, mod_lua: str) -> dict:
    if not isinstance(links, list) or not isinstance(strength, list):
        raise ValueError("links and strength must be lists")
    if any(not isinstance(x, dict) for x in links + strength):
        raise ValueError("links and strength must contain dict rows")
    mine = [x for x in links if x.get("gem_id") == GEM_ID]
    if len(mine) != 1:
        raise ValueError(f"expected one link for {GEM_ID}, found {len(mine)}")
    link = mine[0]
    for k in ("variant_id", "effect_id"):
        if not isinstance(link.get(k), str) or not link[k]:
            raise ValueError(f"link.{k} malformed")
    if not isinstance(link.get("support"), bool):
        raise ValueError("link.support malformed")
    if len(strength) != 1:
        raise ValueError(f"expected one Strength1 row, found {len(strength)}")
    row = strength[0]
    if row.get("slot") != 1 or not isinstance(row.get("stat_id"), str):
        raise ValueError("Strength1 row must have slot 1 and a stat_id")
    lo, hi = row.get("lo"), row.get("hi")
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (lo, hi)):
        raise ValueError("Strength1 row lo/hi malformed")

    gl = _lines(gems_lua, "gems_lua")
    s, e = _block(gl, rf'^\s*\["{re.escape(GEM_ID)}"\]\s*=\s*\{{\s*(--.*)?$', "gem")
    got = {n: _field(gl, s, e, n, "gem") for n in ("gameId", "variantId", "grantedEffectId")}
    gem = {
        "line": s + 1, "end_line": e + 1,
        "lines": {n: v[0] for n, v in got.items()},
        "values": {n: v[1] for n, v in got.items()},
        "matches": {
            "gameId": got["gameId"][1] == link["gem_id"],
            "variantId": got["variantId"][1] == link["variant_id"],
            "grantedEffectId": got["grantedEffectId"][1] == link["effect_id"],
            "active_attack": link["support"] is False and
                              _field(gl, s, e, "gemType", "gem")[1] == "Attack",
        },
    }

    ml = _lines(mod_lua, "mod_lua")
    s, e = _block(ml, r'^\s*\["Strength1"\]\s*=\s*\{', "mod")
    text = "\n".join(ml[s:e + 1])
    body = text[text.index("{") + 1:]
    shown = None
    for m in re.finditer(_STR, body):
        before = body[:m.start()].rstrip()
        if before.endswith("="):
            continue
        if "{" in before or "}" in before:
            raise ValueError("mod: display string not at top level")
        shown = m.group(1)
        break
    if shown is None:
        raise ValueError("mod: no display string")
    rng = re.fullmatch(r"\+?\((\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)\) to Strength", shown)
    if not rng:
        raise ValueError(f"mod: malformed display string {shown!r}")
    dlo, dhi = float(rng.group(1)), float(rng.group(2))
    mod = {
        "line": s + 1, "end_line": e + 1, "display": shown,
        "display_range": (dlo, dhi),
        "matches": {
            "stat_is_additional_strength": row["stat_id"] == "additional_strength",
            "slot1": row["slot"] == 1,
            "lo": dlo == lo,
            "hi": dhi == hi,
        },
    }
    return {"gem": gem, "mod": mod}
