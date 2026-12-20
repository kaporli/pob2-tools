"""Buffs and persistent effects granted by skills, read from the client (#320).

A buff skill is a granted effect whose active skill has one of the client skill types Buff, Aura, Herald, Banner or AppliesCurse
(`GrantedEffects`, `ActiveSkills`, `ActiveSkillType`). The snapshot keeps, per skill, its types, its stat sets with every level's
stats (`GrantedEffectStatSets`, `GrantedEffectStatSetsPerLevel`) and the buff definitions whose `Name` is the skill's name
(`BuffDefinitions`). It keeps the supports the client lets socket into such a skill (the support's allowed and excluded skill types
against the skill's types, or a stat that sets the size of a buff), the English text of every stat involved (the skill's own
description file, `gem_stat_descriptions.csd`, `meta_gem_stat_descriptions.csd`, `skill_stat_descriptions.csd`) and the keyword text
of the Flames of Chayula, Curse and Withered (`KeywordPopups`), from which the stacking buff of Into the Breach, the colours of the
Flames, the curse limit and the curse effect lost to rarity are parsed (the Flames percent is checked against the skill's own constant).

`combat.buffs` turns this into hit rows. Nothing here is typed in except the phrases of `fixtures/stat_lexicon_buff.json`.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..chayula.client import read_files
from ..domain.identity import content_hash
from . import client_stats, stat_text
from .hit_supports import _matches

SCHEMA = "catalog.skill_buffs/1"
LEXICON_PATH = Path(__file__).with_name("fixtures") / "stat_lexicon_buff.json"
SKILL_TYPES = ("Buff", "Aura", "Herald", "Banner", "AppliesCurse")
TABLES = (("Stats", ("Id", "IsLocal", "IsWeaponLocal", "Semantic")),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets", "ActiveSkill", "AllowedActiveSkillTypes",
                              "ExcludedActiveSkillTypes")),
          ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats", "ConstantStatsValues")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "AdditionalStats", "AdditionalStatsValues", "FloatStats",
                                              "FloatStatsValues")),
          ("ActiveSkills", ("Id", "DisplayedName", "ActiveSkillTypes", "StatDescription")),
          ("ActiveSkillType", ("Id",)),
          ("BuffDefinitions", ("Id", "Name", "Stats", "IsSkillBuff", "BuffLimit")),
          ("KeywordPopups", ("Id", "Term", "Definition")))
POPUPS = ("FlamesOfChayula", "PurpleFlamesOfChayula", "Curse", "Withered")
GENERIC = ("Data/StatDescriptions/skill_stat_descriptions.csd",)
FLAMES_STAT = "breach_flame_chaos_addition_%"
RARITIES = ("Magic", "Rare", "Unique")

_lexicon = None


def lexicon():
    global _lexicon
    if _lexicon is None:
        _lexicon = json.loads(LEXICON_PATH.read_text(encoding="utf-8"))
    return _lexicon


def _name(refs, names):
    return [names[r] for r in refs or () if isinstance(r, int) and 0 <= r < len(names)]


def flames(popups, constants):
    """{"per_flame": percent, "maximum": stacks, "duration_s": seconds, "stat": ...} from the Flames of Chayula keyword text.

    The Purple Flames popup states the per-flame percent and the stack limit; the Flames popup states the seconds a stack lasts. The
    percent must equal the skill's own constant `breach_flame_chaos_addition_%`."""
    purple = stat_text.clean(popups["PurpleFlamesOfChayula"]).replace("\r", " ")
    m = re.search(r"granting (\d+)% of damage as extra Chaos damage.*?[Ss]tacks up to (\d+) times", purple, re.S)
    if not m:
        raise ValueError("the Purple Flames popup is not the recorded wording")
    per, top = int(m[1]), int(m[2])
    if constants.get(FLAMES_STAT) != per:
        raise ValueError(f"{FLAMES_STAT} is {constants.get(FLAMES_STAT)}, the popup says {per}")
    seconds = re.search(r"for (\d+) seconds", stat_text.clean(popups["FlamesOfChayula"]).replace("\r", " "))
    if not seconds:
        raise ValueError("the Flames of Chayula popup states no duration")
    return {"per_flame": per, "maximum": top, "duration_s": int(seconds[1]), "stat": FLAMES_STAT}


def curse_rarity(popups):
    """{rarity: percent less curse effect} from the Curse keyword text."""
    text = stat_text.clean(popups["Curse"]).replace("\r", " ")
    out = {r: int(m[1]) for r in RARITIES if (m := re.search(rf"(\d+)% less Curse effect on {r} monsters", text))}
    if set(out) != set(RARITIES):
        raise ValueError("the Curse popup is not the recorded wording")
    return out


def curse_limit(popups):
    """How many curses a target can have by default, from the Curse keyword text ("a target can have one Curse on them at a time")."""
    text = stat_text.clean(popups["Curse"]).replace("\r", " ")
    m = re.search(r"can have (\w+) Curse", text)
    n = lexicon()["numbers"].get(m[1].lower()) if m else None
    if n is None:
        raise ValueError("the Curse popup states no curse limit in the recorded wording")
    return n


def colours(popups):
    """The colours of the Flames of Chayula the keyword text names (Red, Blue, Purple): the text gives no split between them."""
    text = stat_text.clean(popups["FlamesOfChayula"]).replace("\r", " ")
    out = [c for c in lexicon()["flames"]["only"] if re.search(rf"\b{c} Flames of Chayula", text)]
    if len(out) != 3:
        raise ValueError("the Flames of Chayula popup is not the recorded wording")
    return out


def build(t, texts, popups):
    """The snapshot body from decoded tables `t`, {description file: {stat id: parsed entry}} and {popup id: definition}."""
    lex = lexicon()
    stats = [r["Id"] for r in t["Stats"]]
    types = [r["Id"] for r in t["ActiveSkillType"]]
    sets, by_set = t["GrantedEffectStatSets"], {}
    for r in t["GrantedEffectStatSetsPerLevel"]:
        by_set.setdefault(r["StatSet"], {})[r["GemLevel"]] = r

    def stat_set(ref):
        row = sets[ref]
        const = {stats[s]: v for s, v in zip(row["ConstantStats"], row["ConstantStatsValues"])}
        levels = {}
        for lv, p in sorted(by_set.get(ref, {}).items()):
            got = {stats[s]: v for s, v in zip(p["AdditionalStats"], p["AdditionalStatsValues"])}
            got.update({stats[s]: v for s, v in zip(p["FloatStats"], p["FloatStatsValues"])})
            levels[str(lv)] = got
        return {"set": ref, "id": row["Id"], "implicit": _name(row["ImplicitStats"], stats), "constants": const, "levels": levels}

    def sets_of(effect):
        return [stat_set(r) for r in [effect["StatSet"]] + list(effect["AdditionalStatSets"] or ())
                if isinstance(r, int) and 0 <= r < len(sets)]

    names = {}
    skills = {}
    for effect in t["GrantedEffects"]:
        ref = effect["ActiveSkill"]
        if effect["IsSupport"] or type(ref) is not int or not 0 <= ref < len(t["ActiveSkills"]):
            continue
        active = t["ActiveSkills"][ref]
        kinds = _name(active["ActiveSkillTypes"], types)
        if not set(kinds) & set(SKILL_TYPES):
            continue
        name = active["DisplayedName"] or effect["Id"]
        defs = [{"id": b["Id"], "stats": _name(b["Stats"], stats), "skill_buff": bool(b["IsSkillBuff"]), "limit": b["BuffLimit"]}
                for b in t["BuffDefinitions"] if b["Name"] and b["Name"].casefold() == name.casefold()]
        skills[effect["Id"]] = {"name": name, "types": kinds, "sets": sets_of(effect), "buffs": defs, "csd": active["StatDescription"]}
        names[effect["Id"]] = kinds
    supports = {}
    kinds_all = set(SKILL_TYPES)
    for effect in t["GrantedEffects"]:
        if not effect["IsSupport"]:
            continue
        allowed, excluded = _name(effect["AllowedActiveSkillTypes"], types), _name(effect["ExcludedActiveSkillTypes"], types)
        body = sets_of(effect)
        has = {s for st in body for s in list(st["constants"]) + [k for lv in st["levels"].values() for k in lv]}
        named = bool(allowed) and bool(set(allowed) & (kinds_all | {"Persistent", "GeneratesRemnants"}))
        if not (named or has & set(lex["parameters"])):
            continue
        if not any(_matches(allowed, excluded, set(k), effect["Id"]) for k in names.values()):
            continue
        supports[effect["Id"]] = {"allowed": allowed, "excluded": excluded, "sets": body}
    def stats_of(body):
        return {s for st in body for s in list(st["constants"]) + [k for lv in st["levels"].values() for k in lv] + st["implicit"]}

    mine = {}
    for sk in skills.values():
        mine.setdefault(sk["csd"], set()).update(stats_of(sk["sets"]))
    used_sk = set().union(*mine.values()) if mine else set()
    used_sp = set().union(*(stats_of(sp["sets"]) for sp in supports.values())) if supports else set()
    used = used_sk | used_sp | {s for sk in skills.values() for b in sk["buffs"] for s in b["stats"]}
    meta = {stats[i]: {k: r[k] for k in ("IsLocal", "IsWeaponLocal", "Semantic")} for i, r in enumerate(t["Stats"]) if r["Id"] in used}
    text = {}
    for path, entries in texts.items():
        want = mine.get(path, used)
        text[path] = {s: entries[s] for s in sorted(want) if entries.get(s)}
    skill0 = skills.get("IntoTheBreachPlayer")
    constants = skill0["sets"][0]["constants"] if skill0 else {}
    lex_stats = set(stats)
    fl = lex["flames"]
    named = [fl["spawn_rate"], fl["doubled"], *fl["only"].values(), *fl["additional"], *fl["duplicate"], *lex["curse"]["additional"],
             *lex["curse"]["ignore"], lex["curse"]["level_cap"]]
    gone = [x for x in named if x not in lex_stats]
    if gone:
        raise ValueError(f"stats missing from the client: {gone}")
    found = flames(popups, constants) if skill0 else None
    if found:
        found["colours"] = colours(popups)
    return {"schema": SCHEMA, "skills": skills, "supports": supports, "stats": meta, "text": text,
            "popups": {k: popups[k] for k in POPUPS},
            "flames": found, "curse_rarity": curse_rarity(popups), "curse_limit": curse_limit(popups),
            "lexicon_sha256": content_hash(lexicon())}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (), TABLES)
    t = raw["tables"]
    types = [r["Id"] for r in t["ActiveSkillType"]]
    own = set()
    for effect in t["GrantedEffects"]:
        ref = effect["ActiveSkill"]
        if not effect["IsSupport"] and type(ref) is int and 0 <= ref < len(t["ActiveSkills"]):
            row = t["ActiveSkills"][ref]
            if set(_name(row["ActiveSkillTypes"], types)) & set(SKILL_TYPES) and row["StatDescription"]:
                own.add(row["StatDescription"])
    paths = sorted(own) + sorted(client_stats.SUPPORT_FILES.values()) + list(GENERIC)
    build_id, versions, digest, raw2 = read_files(install, tools, paths, ())
    popups = {r["Id"]: r["Definition"] for r in t["KeywordPopups"] if r["Id"] in POPUPS}
    texts = {}
    for path in paths:
        content = raw2["contents"].get(path)
        if content is None:
            raise ValueError(f"{path} not found in the client")
        texts[path] = {s: e for s, e in stat_text.parse_csd(client_stats.english(content)).items() if e is not None}
    body = build(t, texts, popups)
    body["sources"] = {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                       "files": {**raw["files"], **raw2["files"]}, "bundles": {**raw["bundles"], **raw2["bundles"]}}
    return body


def load(snapshot, digest):
    """The snapshot itself; a changed or hand-edited one is refused."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("skills"), dict) or not isinstance(snapshot.get("supports"), dict)
            or snapshot.get("lexicon_sha256") != content_hash(lexicon())):
        raise ValueError("invalid or stale skill buffs snapshot")
    return snapshot
