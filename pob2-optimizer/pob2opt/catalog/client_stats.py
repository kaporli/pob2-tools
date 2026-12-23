"""Stat templates from client data only (#246, #261): the Stats table and the game's stat description files.

Evidence per stat id: its `Stats` row (Semantic, IsLocal, ...) and the English text of its description
(Data/StatDescriptions/*.csd, parsed by `stat_text`). The text says what the stat does ("{0}% increased [Attack]
Damage with Bows"); `stat_text.phrase` gives verb, subject and tails, and the vocabulary in
`fixtures/stat_lexicon.json` (the engine's own nouns) maps the subject to row names, damage types and tags. A tail is a hit
tag, a skill keyword, a weapon class or a condition; a condition becomes a `requires` entry holding the game's words.
A subject the vocabulary does not know still gives a template with an open name (`text:<subject>`): no consumer
exists for it, so its rows are unapplied. FLAG stats give boolean rows named by the vocabulary or by the stat id.
Names, kinds and flags use the engine's row vocabulary (catalog.passives).
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from ..chayula.client import read_files, read_tables
from . import stat_text
from .passives import _DAMAGE, _OTHER, DEFENCE_NAMES, WEAPON_FLAGS

__all__ = ["SEMANTICS", "capture", "derive", "lexicon", "load", "project", "rows"]

# Enum StatSemantics as the table stores it: 4 is FLAG (7576 stats, "cannot_*", "immune_*"), 7 PERMYRIAD (212 of 217
# ids say permyriad), 2, 5 and 6 are limits and caps ("max_endurance_charges", "maximum_fire_damage_resistance_%").
SEMANTICS = {1: "PERCENT", 2: "LIMIT_VALUE", 3: "VALUE", 4: "FLAG", 5: "LIMIT_PERCENT", 6: "LIMIT_PERMYRIAD",
             7: "PERMYRIAD"}
# The aura and variant files word the same stat for other contexts ("Nearby Allies deal ..."): not read here.
FILES = ("stat_descriptions", "passive_skill_stat_descriptions", "advanced_mod_stat_descriptions")
LEXICON_PATH = Path(__file__).with_name("fixtures") / "stat_lexicon.json"
# Lexicon version 2 (round 3, opt-in): version 1 plus the vocabulary in this file. Version 1 is the pinned default.
LEXICON_R3_PATH = Path(__file__).with_name("fixtures") / "stat_lexicon_r3.json"
# Lexicon version 3 (support catalog): version 1 plus the support wording in this file. Read by the support catalog only.
LEXICON_SUPPORT_PATH = Path(__file__).with_name("fixtures") / "stat_lexicon_support.json"
LEXICON_DEFENCE_PATH = Path(__file__).with_name("fixtures") / "stat_lexicon_defence.json"
# The description files of gems. They word a support stat for its supported skills; the files PR 1 read word the same stat for
# items and nodes, so the support catalog reads these first and the other files only where they have no text.
SUPPORT_FILES = {"gem_stat_descriptions": "Data/StatDescriptions/gem_stat_descriptions.csd",
                 "meta_gem_stat_descriptions": "Data/StatDescriptions/meta_gem_stat_descriptions.csd"}
SUPPORT_SCHEMA = "catalog.support_text/1"

NO_TEXT = "no description text"
NOT_STAT = "stat not in the Stats table"
LOCAL = "item-local stat"
MULTI = "description covers several stats"
SHAPE = "text is not a sentence shape the grammar reads"
SEVERAL = "several different descriptions"
HANDLER = "unknown value handler"
SIGNS = "variants differ in wording"
AMBIGUOUS = "sign of the positive variant is ambiguous"
SCALES = "variants differ in scale"
# Variant modes that are not what an item or node shows (`table_only` wordings are for tables).
NON_DISPLAY = frozenset({"table_only"})
NO_NEGATE = "negative variant has no negate handler"
# Row names the engine reads (hit model and defences) plus flags with a consumer: other names are unapplied.
CONSUMED = frozenset(_DAMAGE) | _OTHER | DEFENCE_NAMES

_LEXICONS = {}


def lexicon(version=1):
    """The vocabulary file as {"subjects": {phrase: [(name, tags)]}, ...} with the damage phrases generated.

    version 2 adds the entries of stat_lexicon_r3.json: subject phrases and `stat_rows` (a stat id whose client text is the one
    recorded gets the listed rows). version 4 is version 2 plus the `stat_rows` of stat_lexicon_defence.json (defence stats, #316). version 3 adds the entries of stat_lexicon_support.json (subjects, scopes, tails and
    `stat_rows`) for the support catalog. Every other result of derive() is the version 1 result."""
    if version not in (1, 2, 3, 4):
        raise ValueError(f"unknown lexicon version {version!r}")
    if version not in _LEXICONS:
        raw = json.loads(LEXICON_PATH.read_text(encoding="utf-8"))
        if version == 2:
            extra = json.loads(LEXICON_R3_PATH.read_text(encoding="utf-8"))
            raw = {**raw, "subjects": {**raw["subjects"], **extra["subjects"]}, "stat_rows": extra["stat_rows"]}
        if version == 4:
            extra = json.loads(LEXICON_R3_PATH.read_text(encoding="utf-8"))
            defence = json.loads(LEXICON_DEFENCE_PATH.read_text(encoding="utf-8"))
            raw = {**raw, "subjects": {**raw["subjects"], **extra["subjects"]}, "stat_rows": {**extra["stat_rows"], **defence["stat_rows"]}}
        if version == 3:
            extra = json.loads(LEXICON_SUPPORT_PATH.read_text(encoding="utf-8"))
            raw = {**raw, "subjects": {**raw["subjects"], **extra["subjects"]}, "scopes": {**raw["scopes"], **extra["scopes"]},
                   "tails": {**raw["tails"], **extra["tails"]}, "stat_rows": extra["stat_rows"]}
        subjects = {k: [(n, tuple(t)) for n, t in v] for k, v in raw["subjects"].items()}
        dmg = raw["damage"]
        for q, tags in dmg["qualifiers"].items():
            for t, label in dmg["types"].items():
                words = " ".join(w for w in (q, t, "damage") if w)
                subjects[words] = [(f"{label}Damage", tuple(tags))]
                if t in dmg["global_prefix_types"] and not q:
                    subjects["global " + words] = subjects[words]
        for q in ("attack", "spell", "melee", "projectile"):
            for t, label in dmg["types"].items():
                if t:
                    subjects[f"{t} {q} damage"] = [(f"{label}Damage", tuple(dmg["qualifiers"][q]))]
        kinds = {kind: {k: [(n, tuple(t)) for n, t in v] for k, v in table.items()}
                 for kind, table in raw.get("kinds", {}).items()}
        _LEXICONS[version] = {**raw, "subjects": subjects, "by_length": sorted(subjects, key=len, reverse=True),
                              "kinds": kinds, "kind_length": {k: sorted(v, key=len, reverse=True) for k, v in kinds.items()}}
    return _LEXICONS[version]


def project(raw):
    """{"stats": {id: row}, "text": {id: entry}} from a `read_tables(stats=True)` result."""
    stats = {r["Id"]: r for r in raw["tables"]["Stats"]}
    text = {}
    for name in FILES:  # the first file that describes a stat wins
        for stat, entry in stat_text.parse_csd(raw["descriptions"][name]).items():
            stat_text._add(text, stat, entry)
    return {"stats": stats, "text": text}


def _ids(tables, refs):
    stats = tables["Stats"]
    return {stats[r]["Id"] for r in refs if isinstance(r, int) and 0 <= r < len(stats)}


def capture(install, tools):
    build, versions, digest, raw = read_tables(install, tools, stats=True)
    t = raw["tables"]
    keep = ("Id", "IsLocal", "IsWeaponLocal", "Semantic", "IsVirtual", "Category", "IsScalable", "ContextFlags",
            "DotFlag")
    item = set()
    for mod in t["Mods"]:
        if mod["Domain"] == 1:  # gear.ITEM_DOMAIN
            item |= _ids(t, [mod[f"Stat{k}"] for k in range(1, 9)])
    sets = {}
    for effect in t["GrantedEffects"]:
        if effect["IsSupport"]:
            for ref in [effect["StatSet"]] + list(effect["AdditionalStatSets"] or ()):
                sets[ref] = True
    support = set()
    for ref in sets:
        if isinstance(ref, int) and ref < len(t["GrantedEffectStatSets"]):
            row = t["GrantedEffectStatSets"][ref]
            support |= _ids(t, list(row["ConstantStats"] or ()) + list(row["ImplicitStats"] or ()))
    for row in t["GrantedEffectStatSetsPerLevel"]:
        if row["StatSet"] in sets:
            support |= _ids(t, list(row["AdditionalStats"] or ()) + list(row["FloatStats"] or ()))
    return {"schema": "catalog.client_stats/1", "steam_build": build, "schema_sha256": digest,
            "stats": [{k: r[k] for k in keep} for r in t["Stats"]],
            "context_flags": [r["Id"] for r in t["VirtualStatContextFlags"]],
            "categories": t["PassiveSkillStatCategories"],
            "item_stats": sorted(item), "support_stats": sorted(support),
            "descriptions": raw["descriptions"]}


def load(snapshot):
    """project() of a captured snapshot."""
    if not isinstance(snapshot, dict) or snapshot.get("schema") != "catalog.client_stats/1":
        raise ValueError("invalid client stats snapshot")
    return project({"tables": {"Stats": snapshot["stats"]}, "descriptions": snapshot["descriptions"]})


def english(text):
    """The default (English) text of a description file: every `lang "..."` block is dropped (as `--stats` does)."""
    skip, out = False, []
    for line in re.split(r"\r*\n", text.lstrip(chr(0xFEFF))):
        if line.startswith("\t" + "lang "):
            skip = True
        elif not line.startswith("\t"):
            skip = False
        if not skip:
            out.append(line)
    return "\n".join(out)


def capture_support(install, tools):
    """The gem description files {"schema", "steam_build", "files": {path: sha256}, "descriptions": {name: English text}}."""
    build, _, digest, raw = read_files(install, tools, tuple(SUPPORT_FILES.values()))
    for path in SUPPORT_FILES.values():
        if raw["contents"].get(path) is None:
            raise ValueError(f"{path} not found in the client")
    return {"schema": SUPPORT_SCHEMA, "steam_build": build, "schema_sha256": digest,
            "files": {p: raw["files"][p] for p in SUPPORT_FILES.values()},
            "descriptions": {n: english(raw["contents"][p]) for n, p in SUPPORT_FILES.items()}}


def load_support(snapshot, support):
    """`load(snapshot)` with the gem description files first: {"stats", "text"} where a stat's text is the gem file's wording,
    else the meta gem file's, else the one of `load`. The result is for the support catalog; the other readers keep `load`."""
    if not isinstance(support, dict) or support.get("schema") != SUPPORT_SCHEMA:
        raise ValueError("invalid support text snapshot")
    if support["steam_build"] != snapshot["steam_build"]:
        raise ValueError("support text and client stats are from different builds")
    data = load(snapshot)
    text = {}
    for name in SUPPORT_FILES:
        for stat, entry in stat_text.parse_csd(support["descriptions"][name]).items():
            if entry is not None and stat not in text:
                text[stat] = entry
    for stat, entry in data["text"].items():
        if stat not in text:
            text[stat] = entry
    return {"stats": data["stats"], "text": text}


def _slug(words):
    return re.sub(r"[^a-z0-9]+", "_", words.lower()).strip("_")


def _template(name, kind, tags=(), keywords=(), weapons=(), open_=False):
    return {"name": name, "kind": kind, "tags": sorted(tags), "keywords": sorted(keywords),
            "weapons": sorted(weapons), "open": open_}


def _subject(rest, lex, kind=None):
    """(rows [(name, tags)] or None, open subject words, tail text): the vocabulary phrase the text starts with
    (it must be followed by nothing or by a tail marker), else the words up to the first condition. `kind` picks the
    vocabulary of a sentence shape (`kinds` in the lexicon file); INC, MORE and BASE read `subjects`."""
    low = rest.lower()
    markers = lex["condition_markers"]
    table, order = (lex["kinds"].get(kind, {}), lex["kind_length"].get(kind, ())) if kind else (
        lex["subjects"], lex["by_length"])
    for phrase in order:
        if low == phrase or low.startswith(phrase + " "):
            tail = rest[len(phrase):].strip()
            if not tail or re.match(r"(?:" + "|".join(markers) + r") ", tail, re.I):
                return table[phrase], phrase, tail
    m = re.search(r"\b(while|if|when|per|against|during|after|for each) ", rest, re.I)
    return None, (rest[:m.start()] if m else rest).strip(), rest[m.start():] if m else ""


def _tails(tail, lex):
    """(tags, keywords, weapons, requires) from tail clauses such as "with Bows while on Low Life"."""
    tags, keywords, weapons, needs = [], [], [], []
    _, pieces = stat_text.split_tails(tail, lex["condition_markers"])
    for marker, words in pieces:
        key = f"{marker} {words}".lower()
        if key in lex["tails"]:
            tags += lex["tails"][key].get("tags", [])
            keywords += lex["tails"][key].get("keywords", [])
        elif marker == "with" and words.lower() in lex["weapons"]:
            weapons += lex["weapons"][words.lower()]
        else:
            needs.append(f"{marker} {words}")
    return tags, keywords, weapons, _join_fragments(needs)


# The tail splitter cuts at every marker, so one condition can arrive as two or three pieces ("against Enemies that are" + "on Full Life").
# A piece that cannot stand alone (a stem below, or one ending in a comma) takes the piece after it; a counted piece takes a following
# item slot or target ("per 8 Armour" + "on Equipped Helmet").
_STEM = re.compile(r"^(?:against enemies(?: that are)?|while (?:not|an enemy)|if you've (?:hit an enemy|blocked a hit)|"
                   r"per critical hit you've dealt|for enemies(?: ignited by you permanently)?|for each type of elemental ailment|"
                   r"per equipped item)$", re.I)
_ON = re.compile(r"^(?:on (?:equipped|them|enemy|you)\b|with an? [^,]*(?:modifier|recently)$|for \d+ seconds|for each (?:second|elemental)|per second)", re.I)


def _join_fragments(needs):
    out = []
    for piece in needs:
        last = out[-1] if out else ""
        if out and (_STEM.match(last) or last.endswith(",") or (_ON.match(piece) and re.match(r"^(?:per|for each|for) ", last, re.I))):
            out[-1] = last + " " + piece
        else:
            out.append(piece)
    return out


def _join_scope(scope, tails):
    """The scope piece ("for Enemies", "for When you Shapeshift to Human form,") and the tail pieces: a scope that cannot stand alone (a stem
    of `_STEM`, or one ending in a comma) takes the first tail piece; the tail pieces are already joined among themselves."""
    if scope and tails and (_STEM.match(scope[-1]) or scope[-1].endswith(",")):
        return scope[:-1] + [scope[-1] + " " + tails[0]] + list(tails[1:])
    return list(scope) + list(tails)


def _result(templates=None, requires=(), reason="", scale="", signed=False, sign=1, per_value=None):
    out = {"templates": templates, "requires": tuple(requires), "reason": reason, "scale": scale, "signed": signed, "sign": sign}
    if per_value is not None:
        out["per_value"] = per_value
    return out


_LITERAL = re.compile(r"^\+?(\d+)%? ")


def _per_value(text, needs):
    """The fixed amount of a stat whose value is the divisor of its condition ("+1 to Maximum Energy Shield per {0} Maximum Life":
    the row adds 1 per that many Life), else None. The amount is the number the text states; the stat value goes into the condition."""
    if not any("{0" in n for n in needs):
        return None
    m = _LITERAL.match(stat_text.clean(text))
    return int(m.group(1)) if m else None


def derive(stat, row, entry, lex=None):
    """What the client says one stat is: {"templates", "requires", "reason", "scale", "signed"}.

    templates is a list of {name, kind, tags, keywords, weapons, open} or None with the refusal `reason`. `requires`
    holds the game's own condition words. `scale` is the handlers' display factor as a fraction ("1/60", "" when none):
    the stat value stays in the stat's own unit. `signed` says the game words negative values with an opposite verb.
    kind is INC, MORE, BASE, EXTRA (gain as extra), CHANCE, RECOVER, PERCENT or FLAG. lex: a lexicon() result (default version 1)."""
    lex = lex or lexicon()
    if row is None:
        return _result(reason=NOT_STAT)
    if row["IsLocal"] or row["IsWeaponLocal"]:
        return _result(reason=LOCAL)
    fixed = _stat_rows(stat, entry, lex) if entry else None
    if fixed is not None:
        return fixed
    if SEMANTICS.get(row["Semantic"]) == "FLAG":
        name = lex["flags"].get(stat)
        needs = []
        shown = [v for v in entry["variants"] if not NON_DISPLAY & set(v["modes"])] if entry else []
        if shown:
            _, pieces = stat_text.split_tails(stat_text.clean(shown[0]["text"]), lex["condition_markers"])
            needs = [f"{m} {w}" for m, w in pieces]
        return _result([_template(name or stat, "FLAG", open_=name is None)], needs)
    if not entry:
        return _result(reason=NO_TEXT)
    if entry.get("alt"):
        return _result(reason=SEVERAL)
    if len(entry["stats"]) > 1:
        return _several(stat, entry, lex) or _result(reason=MULTI)
    return _single(stat, entry, lex)


def _stat_rows(stat, entry, lex):
    """Lexicon version 2: the rows listed for a stat id, when the stat's client text is the recorded one, else None."""
    given = lex.get("stat_rows", {}).get(stat)
    shown = [v for v in entry["variants"] if not NON_DISPLAY & set(v["modes"])]
    if given is None:
        return None
    texts = [stat_text.clean(v["text"]) for v in shown]
    if "sha256" in given:  # of the shown texts joined by newlines: the client text itself stays out of the repository
        if hashlib.sha256("\n".join(texts).encode("utf-8")).hexdigest() != given["sha256"]:
            return None
    elif texts != given.get("texts", [given.get("text")]):
        return None
    # `factor`: the number the text states for a stat whose value is 1 ("+5 to any Attribute"); it multiplies the row value.
    return _result([_template(name, kind, tags) for name, kind, tags in given["rows"]], given.get("requires", ()),
                   sign=given.get("factor", 1), signed=given.get("signed", False))


def _single(stat, entry, lex):
    """derive() for a stat with a description of its own."""
    shown = [v for v in entry["variants"] if not NON_DISPLAY & set(v["modes"])]
    pos = next((v for v in shown if stat_text.admits(v["conds"][0], 1)), None)
    neg = next((v for v in shown if stat_text.admits(v["conds"][0], -1)), None)
    if pos is None:
        return _result(reason=SHAPE)
    factor, psign, unknown = stat_text.scale(pos["handlers"])
    if unknown:
        return _result(reason=f"{HANDLER} ({' '.join(unknown)})")
    markers = lex["condition_markers"]
    parsed = stat_text.phrase(pos["text"], markers)
    if parsed is None or parsed["kind"] is None:
        return _result(reason=SHAPE)
    scale = "" if factor == 1 else f"{factor.numerator}/{factor.denominator}"
    # The positive variant's own wording: "reduced" or "less" on a positive value makes the row negative; a negate
    # handler on a positive variant, or on a wording that is already negative, cannot be read.
    wording = {"increased": 1, "more": 1, "reduced": -1, "less": -1, "faster": 1, "slower": -1}.get(parsed["verb"], 1)
    if psign == -1:
        return _result(reason=AMBIGUOUS)
    signed = False
    if neg is not None and neg is not pos:
        other = stat_text.phrase(neg["text"], markers)
        opposite = {"increased": "reduced", "more": "less", "reduced": "increased", "less": "more", "faster": "slower",
                    "slower": "faster"}
        nfactor, nsign, nunknown = stat_text.scale(neg["handlers"])
        if (other is None or nunknown or other["rest"] != parsed["rest"] or other["scope"] != parsed["scope"]
                or opposite.get(parsed["verb"]) != other["verb"]):
            return _result(reason=SIGNS)
        if nsign != -1:
            return _result(reason=NO_NEGATE)
        if nfactor != factor:
            return _result(reason=SCALES)
        signed = True
    kind, scope = parsed["kind"], parsed["scope"]
    tags, keywords, weapons, needs, prefix = [], [], [], [], ""
    if scope:
        s = lex["scopes"].get(scope.lower())
        if s is None:
            needs.append(f"for {scope}")
        else:
            tags += s.get("tags", [])
            keywords += s.get("keywords", [])
            prefix = s.get("prefix", "")
    if kind == "EXTRA":
        types = lex["damage"]["types"]
        src, dst = parsed["src"].lower(), parsed["dst"].lower()
        named = src in types and bool(dst) and dst in types
        name = (f"{types[src]}DamageGainAs{types[dst]}" if named else
                f"{parsed['src'].title().replace(' ', '')}DamageGainAs{parsed['dst'].title().replace(' ', '')}")
        return _result([_template(name, "EXTRA", tags, keywords, open_=not named)], needs, scale=scale, signed=signed,
                       sign=wording)
    plain = kind in ("INC", "MORE", "BASE")
    key = f"{parsed['verb']} {parsed['rest']}" if kind == "RECOVER" else parsed["rest"]
    rows_, subject, tail = _subject(key, lex, None if plain else kind)
    if prefix:  # "Charms applied to you have ... Effect": the scope names the subject
        scoped = lex["scoped"].get(subject.lower()) if plain else None
        if scoped:
            rows_ = [(prefix + scoped, ())]
        else:
            needs.append(f"for {scope}")
    t2, k2, w2, n2 = _tails(tail, lex)
    tags, keywords, weapons, needs = tags + t2, keywords + k2, w2, _join_scope(needs, n2)
    per = _per_value(pos["text"], needs)
    if rows_ is None:
        if not plain:
            subject = _subject(parsed["rest"], {**lex, "by_length": [], "kind_length": {}}, None)[1]
        name = f"text:{_slug(subject)}" if plain else f"text:{kind.lower()}:{_slug(subject)}"
        return _result([_template(name, kind, tags, keywords, weapons, open_=True)], needs, scale=scale, signed=signed,
                       sign=wording, per_value=per)
    return _result([_template(n, kind, set(t) | set(tags), keywords, weapons) for n, t in rows_], needs, scale=scale,
                   signed=signed, sign=wording, per_value=per)


def _several(stat, entry, lex):
    """derive() for a stat whose description covers more than one stat: an added damage range ("Adds {0} to {1} Fire
    Damage": the first stat is the minimum, the second the maximum) or a value with its cap ("..., up to a maximum
    of {1}%"). None for any other shape."""
    stats = entry["stats"]
    if len(stats) != 2 or stat not in stats:
        return None
    index = stats.index(stat)
    shown = [v for v in entry["variants"] if not NON_DISPLAY & set(v["modes"])]
    capped = [(stat_text.uncap(v["text"]), v) for v in shown]
    if shown and all(cut for (_, cut), _ in capped):
        # The value stat reads as the sentence without the cap; the cap stat is that row's limit.
        plain = {"stats": [stats[0]], "variants": [{**v, "text": text, "conds": v["conds"][:1]} for (text, _), v in capped]}
        r = _single(stats[0], plain, lex)
        if not r["templates"] or index == 0:
            return r
        return {**r, "templates": [{**t, "name": t["name"] + "Cap", "kind": "CAP"} for t in r["templates"]]}
    if len(shown) != 1:
        return None
    p = stat_text.pair(shown[0]["text"])
    types = lex["damage"]["types"]
    if p is None or not p["dtype"].lower() in types or not p["dtype"]:
        return None
    _, _, unknown = stat_text.scale(shown[0]["handlers"])
    if unknown:
        return _result(reason=f"{HANDLER} ({' '.join(unknown)})")
    tags, keywords, needs = [], [], []
    if p["qual"]:
        tags += lex["damage"]["qualifiers"][p["qual"].lower()]
    if p["scope"]:
        s = lex["scopes"].get(p["scope"].lower())
        if s is None or s.get("prefix"):
            needs.append(f"for {p['scope']}")
        else:
            tags += s.get("tags", [])
            keywords += s.get("keywords", [])
    rest = p["rest"].strip()
    low = rest.lower()
    for target in sorted(lex["pair_targets"], key=len, reverse=True):
        if low == "to " + target or low.startswith("to " + target + " "):
            tags += lex["pair_targets"][target].get("tags", [])
            rest = rest[len("to " + target):].strip()
            break
    subject, _ = stat_text.split_tails(rest, lex["condition_markers"])
    if subject:
        needs.append(subject)
    t2, k2, w2, n2 = _tails(rest[len(subject):].strip(), lex)
    name = ("Thorns" if p["thorns"] else "") + types[p["dtype"].lower()] + ("Min" if index == 0 else "Max")
    return _result([_template(name, "BASE", set(tags) | set(t2), set(keywords) | set(k2), w2)], _join_scope(needs, n2))


def rows(stat, value, source, result):
    """Rows (the passives row shape plus `requires`, `scale`, and `unapplied` when no consumer reads the name) of one
    stat line from derive()'s result."""
    out = []
    requires, amount = result["requires"], value
    if result.get("per_value") is not None:  # the stat value is the divisor of the condition: the row adds the stated amount per that many
        requires = tuple(re.sub(r"\{0[^}]*\}", str(value), w) for w in requires)
        amount = result["per_value"]
    for t in result["templates"]:
        row = {"source": source, "stat": stat, "name": t["name"], "kind": t["kind"], "value": value,
               "damage_types": _DAMAGE.get(t["name"]), "tags_required": tuple(t["tags"]),
               "keywords_required": tuple(t["keywords"]), "requires": requires}
        row["value"] = amount * result["sign"]
        if result["scale"]:
            row["scale"] = result["scale"]
        if t["weapons"]:
            assert set(t["weapons"]) <= set(WEAPON_FLAGS)
            row["weapon_class"] = tuple(t["weapons"])
        consumed = t["name"] in CONSUMED or t["name"] in lexicon()["consumers"]
        if t["open"] or not consumed or t["kind"] not in ("INC", "MORE", "BASE", "FLAG"):
            row["unapplied"] = "open subject" if t["open"] else f"no consumer for {t['name']}"
        out.append(row)
    return out



if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="write the snapshot here")
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snapshot), encoding="utf-8")
    print(snapshot["steam_build"], len(snapshot["stats"]), "stats")
