"""Skills granted by nodes, items and gems: who grants what, the player level each gem level needs, base values per level (#313).

What the client holds, and where:
* a passive node grants a gem: `PassiveSkills.GrantedSkill` (a `SkillGems` row);
* an item modifier grants a gem: `ModGrantedSkills` and `CharacterSkillDisplayMods`; a base item: `ItemInherentSkills`;
* a gem lists its effects: `GemEffects.GrantedEffect` and `AdditionalGrantedEffects` (a Herald carries its explosion skill
  there). Supports are gem effects too, and none of them lists a granted skill: no support grants a skill;
* the player level each gem level needs: `ItemExperiencePerLevel` for the gem's `ItemExperienceType`;
* base values per level: `GrantedEffectStatSetsPerLevel` (float stats with `BaseResolvedValues`, additional stats, base
  multiplier, base critical chance) and the constants of `GrantedEffectStatSets`.
* level stats of the build: every stat id that reads as a level modifier (`LEVEL_STAT`) is classified from the client
  (`classify_level_stats`): per-gem stats from `SkillGems.GlobalSkillLevelStat`, the others from their English text and the skill
  types it names, supports from `AllowedActiveSkillTypes` and `ExcludedActiveSkillTypes`. What cannot be classified is listed, never dropped.
About the level of a skill an item grants (#339): `ModGrantedSkills` has no level column. A granting stat whose text is "Grants Level
{0} <skill> Skill" (73 mods) or whose id has `level_x` (6 mods in ModGrantedSkills, all value 1) holds the level in its modifier value
(`Mods.Stat<k>Value`, a [level, level] range). The 73 text mods are not in ModGrantedSkills, so no gem link exists for them in the
tables; the other mods of ModGrantedSkills state no level (e.g. `unique_blink_sand`). The snapshot keeps the level as
`level` of the mod grant (None when no stat of the mod reads so). `combat.granted.resolve` uses it; `source_level` stays as an
override (the item line `ItemDisplayGrantedSkill` shows an instance level). No client text says the player
level limits a granted skill's level (`SkillLevelFromGrantedSkill`: "can only be upgraded by getting a new weapon"); that clamp is
optional (`item_gate`) and is confirmed by the test oracle only (docs/specs/granted-skill-level.md). See docs/specs/granted-skill-level.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.granted_skills/3"
PINNED_HASH = "66878be35cd8509660df0cc5a47d90587dc823a277faba855ef556c3a8c650b3"  # Steam build 27615557
CSD = "Data/StatDescriptions/stat_descriptions.csd"
# Stat ids that look like level modifiers: "<...>gem_level_+" and "<...>skill_level_+". Each is classified from the client (see
# `classify_level_stats`); none is dropped.
LEVEL_STAT = re.compile(r"(gem|skill)_level_\+")
# Client strings kept as evidence for how a granted skill's level is held and shown.
WORDING_IDS = ("ItemDisplayGrantedSkill", "ItemDisplayGrantedSkillNoScaling", "SkillLevelFromGrantedSkill",
               "ItemDisplaySkillGemLevelWillCopyGemLevelFromParent", "ItemDisplaySkillGemLevelIsCopyingGemLevelFromParent")
ATTRIBUTES = ("Strength", "Dexterity", "Intelligence")
TABLES = (
    ("Stats", ("Id",)),
    ("ActiveSkillType", ("Id",)), ("ActiveSkills", ("Id", "DisplayedName", "ActiveSkillTypes")),
    ("GrantedEffects", ("Id", "IsSupport", "ActiveSkill", "StatSet", "AdditionalStatSets", "AllowedActiveSkillTypes",
                        "ExcludedActiveSkillTypes")),
    ("GrantedEffectsPerLevel", ("GrantedEffect", "Level")),
    ("GrantedEffectStatSets", ("ConstantStats", "ConstantStatsValues")),
    ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "SpellCritChance", "AttackCritChance", "FloatStats",
                                       "BaseResolvedValues", "AdditionalStats", "AdditionalStatsValues", "BaseMultiplier")),
    ("GemEffects", ("Id", "GrantedEffect", "AdditionalGrantedEffects", "SupportText")),
    ("SkillGems", ("BaseItemType", "GemEffects", "ItemExperienceType", "Tier", "GlobalSkillLevelStat",
                   "StrengthRequirementPercent", "DexterityRequirementPercent", "IntelligenceRequirementPercent")),
    ("ItemExperiencePerLevel", ("ItemExperienceType", "ItemCurrentLevel", "Level")),
    ("PassiveSkills", ("Id", "PassiveSkillGraphId", "GrantedSkill")),
    ("Mods", ("Id", "Stat1", "Stat2", "Stat3", "Stat4", "Stat5", "Stat6", "Stat7", "Stat8", "Stat1Value", "Stat2Value", "Stat3Value",
              "Stat4Value", "Stat5Value", "Stat6Value", "Stat7Value", "Stat8Value")),
    ("BaseItemTypes", ("Id",)),
    ("ModGrantedSkills", ("Mod", "Skill")), ("CharacterSkillDisplayMods", ("Mod", "SkillGem")),
    ("ItemInherentSkills", ("BaseItemType", "SkillsGranted")),
    ("ClientStrings", ("Id", "Text")),
)


def _int(v, what, lo=0, hi=None):
    if type(v) is not int or v < lo or (hi is not None and v >= hi):
        raise ValueError(f"{what}: invalid value {v!r}")
    return v


def _rows(tables, name):
    if not isinstance(tables, dict) or not isinstance(tables.get(name), list):
        raise ValueError(f"tables: missing {name}")
    return tables[name]


def requirements(rows):
    """{experience type: {gem level: player level}}. A requirement never falls as the level rises (a running maximum), and the
    last one holds for the levels after the table ends (see `required`)."""
    by = {}
    for i, r in enumerate(rows):
        t = _int(r["ItemExperienceType"], f"ItemExperiencePerLevel[{i}].ItemExperienceType")
        by.setdefault(t, {})[_int(r["ItemCurrentLevel"], f"ItemExperiencePerLevel[{i}].ItemCurrentLevel", 1)] = _int(
            r["Level"], f"ItemExperiencePerLevel[{i}].Level")
    out = {}
    for t, levels in by.items():
        floor, row = 0, {}
        for level in sorted(levels):
            floor = max(floor, levels[level])
            row[str(level)] = floor
        out[str(t)] = row
    return out


def required(snapshot, effect_id, level):
    """Player level a gem level of an effect needs: the table row of its experience type, the last row's value beyond the table.
    None when the effect has no experience type (no gem row)."""
    entry = snapshot["effects"][effect_id]
    if entry["exp_type"] is None:
        return None
    row = snapshot["requirements"][str(entry["exp_type"])]
    return row.get(str(level), row[max(row, key=int)] if row else None)


def natural_max(snapshot, effect_id):
    """Highest gem level the gem reaches by levelling: the rows of its experience type. Refused for an effect with no gem row."""
    entry = snapshot["effects"][effect_id]
    if entry["exp_type"] is None:
        raise ValueError(f"{effect_id}: no experience type (not a gem effect)")
    return max(int(k) for k in snapshot["requirements"][str(entry["exp_type"])])


def _stat_set_levels(tables, ids):
    sets = _rows(tables, "GrantedEffectStatSets")
    out = {}
    for i, r in enumerate(_rows(tables, "GrantedEffectStatSetsPerLevel")):
        w = f"GrantedEffectStatSetsPerLevel[{i}]"
        key = _int(r["StatSet"], w + ".StatSet", 0, len(sets)), _int(r["GemLevel"], w + ".GemLevel", 1)
        if key in out:
            raise ValueError(f"{w}: duplicate stat level {key}")
        refs, vals = r["FloatStats"], r["BaseResolvedValues"]
        if len(refs) != len(vals):
            raise ValueError(f"{w}: FloatStats/BaseResolvedValues unpaired")
        add, addv = r["AdditionalStats"], r["AdditionalStatsValues"]
        if len(add) != len(addv):
            raise ValueError(f"{w}: AdditionalStats/AdditionalStatsValues unpaired")
        out[key] = {"float": {ids[_int(s, w, 0, len(ids))]: _int(v, w, -2**31) for s, v in zip(refs, vals)},
                    "additional": {ids[_int(s, w, 0, len(ids))]: _int(v, w, -2**31) for s, v in zip(add, addv)},
                    "base_multiplier": _int(r["BaseMultiplier"], w + ".BaseMultiplier", -10**9),
                    "spell_crit": _int(r["SpellCritChance"], w + ".SpellCritChance", -10**9),
                    "attack_crit": _int(r["AttackCritChance"], w + ".AttackCritChance", -10**9)}
    return out


def wording(csd_text, stat):
    """First English line of the stat's description (the stat may be any of the stats of a description), "" when it has none."""
    text = csd_text.replace("\r", "")
    m = re.search(r"^\t\d+ (?:[^\n]* )?" + re.escape(stat) + r"(?: [^\n]*)?$", text, re.M)
    if not m:
        return ""
    found = re.search(r'\n\t\t[^\n"]*"([^"]*)"', text[m.end():m.end() + 600])
    return found.group(1) if found else ""


GRANT_LEVEL = re.compile(r'^\t\d+ ([^\n]+)\n\t\d+\n\t\t[^\n"]*"Grants Level \{0\} (.+?) Skill"', re.M)


def grant_level_stats(csd_text):
    """{stat id: skill name as displayed} of the stats whose English text is "Grants Level {0} <skill> Skill"."""
    out = {}
    for m in GRANT_LEVEL.finditer(csd_text.replace(chr(13), "")):
        for sid in m.group(1).split():
            out.setdefault(sid, m.group(2))
    return out


def _norm(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


_BODY = re.compile(r"\{0:\+d\} to Level of all (.+?)(?: Skills| Skill Gems| Gems)")
_REQUIRES = re.compile(r"Skills with an? \[(\w+)\] requirement")


def parse_level_text(text, type_ids):
    """(entry, reason): entry {"types": [...], "requires": None | attribute} of a "to Level of all ... Skills" text, or None and why
    it cannot be read. Each keyword (a bracketed word `[Fire|Fire]` or a plain word) must be an ActiveSkillType id; the skill needs
    all of them. "Skills with a [Strength] requirement" reads the gem's attribute requirement. No keyword: every skill."""
    if text == "{0:+d} to Level of all Skills":
        return {"types": [], "requires": None}, ""
    m = _REQUIRES.search(text)
    if m and text.startswith("{0:+d} to Level of all "):
        if m[1] in ATTRIBUTES:
            return {"types": [], "requires": m[1]}, ""
        return None, f"requirement {m[1]!r} is not an attribute"
    m = _BODY.fullmatch(text)
    if not m:
        return None, "text is not 'to Level of all <keywords> Skills'" if text else "no English text"
    types = []
    for bracket, plain in re.findall(r"\[([^\]|]+)(?:\|[^\]]*)?\]|(\S+)", m[1]):
        word = bracket or plain
        if word not in type_ids:
            return None, f"keyword {word!r} is no skill type"
        types.append(word)
    return {"types": sorted(set(types)), "requires": None}, ""


def classify_level_stats(stat_ids, csd_text, type_ids, per_gem):
    """Every level-modifier stat id (`LEVEL_STAT`) in one class, from the client:
    * "socketed": `local_*`, a modifier of the gems socketed in the item. A granted skill has no socket in that item: listed, not applied;
    * "support": `supported_*`, the level a support gives the skill it supports (eligibility is the support's own type lists);
    * "conditional": a support level stat that depends on the other supports (`_if_`): refused when met;
    * "per_gem": a stat named by `SkillGems.GlobalSkillLevelStat`: applies to the effects of those gems (`per_gem`: {stat: [effect ids]});
    * "global": the English text names the skill types ("to Level of all [Fire] [Spell] Skills") or an attribute requirement;
    * "unclassified": anything else, with the reason. A build carrying one is refused."""
    out = {"socketed": {}, "support": {}, "conditional": {}, "per_gem": {}, "global": {}, "unclassified": {}}
    types = set(type_ids)
    for s in sorted(stat_ids):
        if not LEVEL_STAT.search(s):
            continue
        text = wording(csd_text, s)
        if s.startswith("local_"):
            out["socketed"][s] = text
        elif s.startswith("supported_"):
            out["conditional" if "_if_" in s else "support"][s] = text
        elif s in per_gem:
            out["per_gem"][s] = {"wording": text, "effects": sorted(per_gem[s])}
        else:
            entry, why = parse_level_text(text, types)
            if entry is None:
                out["unclassified"][s] = {"wording": text, "reason": why}
            else:
                out["global"][s] = {"wording": text, **entry}
    return out


def _link_by_name(effects, active, skill_gems, gems):
    """{normalised skill name: SkillGems row} for names that give exactly one granted effect and exactly one gem. A name matches an
    effect by its ActiveSkills.DisplayedName, or by its GrantedEffects.Id equal to the name or the name plus "Player" (case and
    separators ignored). More than one effect or gem for a name: no link."""
    names = {}
    for row, e in enumerate(effects):
        if e["IsSupport"]:
            continue
        keys = {_norm(e["Id"]), _norm(e["Id"]).removesuffix("player")}
        if e["ActiveSkill"] is not None and 0 <= e["ActiveSkill"] < len(active) and active[e["ActiveSkill"]].get("DisplayedName"):
            keys.add(_norm(active[e["ActiveSkill"]]["DisplayedName"]))
        for k in keys:
            names.setdefault(k, set()).add(row)
    gem_of = {}
    for gi, g in enumerate(skill_gems):
        for ref in g["GemEffects"]:
            gem_of.setdefault(gems[ref]["GrantedEffect"], set()).add(gi)
    out = {}
    for k, rows in names.items():
        found = {gi for r in rows for gi in gem_of.get(r, ())}
        if len(rows) == 1 and len(found) == 1:
            out[k] = next(iter(found))
    return out


def build(tables, csd_text):
    """The snapshot body from the client tables and the English stat descriptions (pure; `capture` reads them). Only effects some
    node, item, base item or gem grants appear, plus the supports (for their level stats and type lists)."""
    ids = [r["Id"] for r in _rows(tables, "Stats")]
    effects = _rows(tables, "GrantedEffects")
    gems, skill_gems = _rows(tables, "GemEffects"), _rows(tables, "SkillGems")
    type_ids = [r["Id"] for r in _rows(tables, "ActiveSkillType")]
    active = _rows(tables, "ActiveSkills")
    sets = _rows(tables, "GrantedEffectStatSets")
    stat_levels = _stat_set_levels(tables, ids)
    played = {}
    for i, r in enumerate(_rows(tables, "GrantedEffectsPerLevel")):
        e = _int(r["GrantedEffect"], f"GrantedEffectsPerLevel[{i}].GrantedEffect", 0, len(effects))
        played.setdefault(e, set()).add(_int(r["Level"], f"GrantedEffectsPerLevel[{i}].Level", 1))

    def gem_effects(gem_row, w):
        """(primary effect row, additional effect rows, gem effect row) of every GemEffects entry of a SkillGems row."""
        out = []
        for ref in skill_gems[_int(gem_row, w, 0, len(skill_gems))]["GemEffects"]:
            g = gems[_int(ref, w, 0, len(gems))]
            out.append((_int(g["GrantedEffect"], w, 0, len(effects)),
                        [_int(a, w, 0, len(effects)) for a in g["AdditionalGrantedEffects"]], ref))
        return out

    exp_type, requires, per_gem, support_text = {}, {}, {}, {}
    for gem_row, sg in enumerate(skill_gems):
        w = f"SkillGems[{gem_row}]"
        attrs = sorted(a for a, k in zip(ATTRIBUTES, ("StrengthRequirementPercent", "DexterityRequirementPercent",
                                                      "IntelligenceRequirementPercent")) if _int(sg[k], f"{w}.{k}", 0) > 0)
        stat = sg["GlobalSkillLevelStat"]
        for primary, more, ref in gem_effects(gem_row, w):
            for e in [primary] + more:
                exp_type.setdefault(e, sg["ItemExperienceType"])
                requires.setdefault(e, attrs)
                if stat is not None:
                    per_gem.setdefault(ids[_int(stat, w, 0, len(ids))], set()).add(effects[e]["Id"])
            if effects[primary]["IsSupport"] and gems[ref]["SupportText"]:
                support_text[primary] = gems[ref]["SupportText"]
    grants = []

    def grant(kind, source, gem_row, w, **extra):
        if gem_row is None:
            return
        tier = skill_gems[_int(gem_row, w, 0, len(skill_gems))]["Tier"]
        listed = []
        for primary, more, _ in gem_effects(gem_row, w):
            for role, e in [("primary", primary)] + [("additional", a) for a in more]:
                listed.append({"effect_id": effects[e]["Id"], "role": role})
        grants.append({"kind": kind, "source": source, "tier": tier, "effects": listed, **extra})

    for i, r in enumerate(_rows(tables, "PassiveSkills")):
        if r["GrantedSkill"] is not None:
            grant("node", f"node/{_int(r['PassiveSkillGraphId'], f'PassiveSkills[{i}]')}", r["GrantedSkill"],
                  f"PassiveSkills[{i}].GrantedSkill", passive_id=r["Id"])
    mods = _rows(tables, "Mods")
    level_texts = grant_level_stats(csd_text)

    def mod_stats(row, w):
        """(mod id, stat ids, stated level or None). A stat whose English text is "Grants Level {0} <skill> Skill", or whose id says
        `level_x` (the six `local_display_triggers_level_x_*` stats of mods in ModGrantedSkills, value 1), carries the level as its
        modifier value."""
        m = mods[_int(row, w, 0, len(mods))]
        stats, levels = [], set()
        for k in range(1, 9):
            if m[f"Stat{k}"] is None:
                continue
            sid = ids[m[f"Stat{k}"]]
            stats.append(sid)
            if "_level_x_" in sid or sid in level_texts:
                v = m.get(f"Stat{k}Value")
                if (not isinstance(v, list) or len(v) != 2 or v[0] != v[1] or type(v[0]) is not int or v[0] < 1):
                    raise ValueError(f"{w}: the level of {sid} is not one positive value: {v!r}")
                levels.add(v[0])
        if len(levels) > 1:
            raise ValueError(f"{w}: several levels {sorted(levels)}")
        return m["Id"], stats, (levels.pop() if levels else None)

    for i, r in enumerate(_rows(tables, "ModGrantedSkills")):
        mod, stats, level = mod_stats(r["Mod"], f"ModGrantedSkills[{i}].Mod")
        grant("mod", f"mod/{mod}", r["Skill"], f"ModGrantedSkills[{i}].Skill", mod_stats=stats, level=level)
    for i, r in enumerate(_rows(tables, "CharacterSkillDisplayMods")):
        mod, stats, level = mod_stats(r["Mod"], f"CharacterSkillDisplayMods[{i}].Mod")
        grant("display_mod", f"mod/{mod}", r["SkillGem"], f"CharacterSkillDisplayMods[{i}].SkillGem", mod_stats=stats, level=level)
    linked = {g["source"] for g in grants if g["kind"] in ("mod", "display_mod")}
    link_by_name = _link_by_name(effects, active, skill_gems, gems)
    for i, m in enumerate(mods):
        if f"mod/{m['Id']}" in linked:
            continue
        try:
            _, stats, level = mod_stats(i, f"Mods[{i}]")
        except ValueError:  # several levels or a level that is not one value: left unlinked
            continue
        names = {level_texts[x] for x in stats if x in level_texts}
        if level is not None and len(names) == 1:
            gem = link_by_name.get(_norm(next(iter(names))))
            if gem is not None:
                grant("mod", f"mod/{m['Id']}", gem, f"Mods[{i}].link", mod_stats=stats, level=level, link="name")
    bases = _rows(tables, "BaseItemTypes")
    for i, r in enumerate(_rows(tables, "ItemInherentSkills")):
        base = bases[_int(r["BaseItemType"], f"ItemInherentSkills[{i}].BaseItemType", 0, len(bases))]["Id"]
        for gem in r["SkillsGranted"]:
            grant("base", f"base/{base}", gem, f"ItemInherentSkills[{i}].SkillsGranted")

    by_effect = {e["Id"]: row for row, e in enumerate(effects)}
    wanted = {by_effect[x["effect_id"]] for g in grants for x in g["effects"]}
    wanted |= {e for e in exp_type if effects[e]["IsSupport"]}
    level_stats = classify_level_stats(ids, csd_text, type_ids, per_gem)
    support_stats = {*level_stats["support"], *level_stats["conditional"]}

    def names(row, key, w):
        return [type_ids[_int(t, w + "." + key, 0, len(type_ids))] for t in effects[row][key]]

    out = {}
    for row in sorted(wanted):
        e = effects[row]
        refs = [e["StatSet"]] + list(e["AdditionalStatSets"] or ())
        if any(type(s) is not int or not 0 <= s < len(sets) for s in refs):
            raise ValueError(f"GrantedEffects[{row}]: stat set out of range")
        types = []
        if e["ActiveSkill"] is not None and not e["IsSupport"]:
            a = active[_int(e["ActiveSkill"], f"GrantedEffects[{row}].ActiveSkill", 0, len(active))]
            types = sorted(type_ids[_int(t, "ActiveSkills.ActiveSkillTypes", 0, len(type_ids))]
                           for t in a["ActiveSkillTypes"])
        levels = sorted(played.get(row, ()))
        parts = []
        for ref in refs:
            const = {ids[_int(s, "ConstantStats", 0, len(ids))]: v for s, v in zip(sets[ref]["ConstantStats"],
                                                                                sets[ref]["ConstantStatsValues"])}
            by_level = {str(lv): stat_levels[ref, lv] for lv in levels if (ref, lv) in stat_levels}
            parts.append({"set_row": ref, "constants": const, "levels": by_level})
        extra = {}
        if e["IsSupport"]:
            parts = [{**p, "levels": {k: {"additional": {s: v for s, v in lv["additional"].items() if s in support_stats}}
                                      for k, lv in p["levels"].items()},
                      "constants": {s: v for s, v in p["constants"].items() if s in support_stats}} for p in parts[:1]]
            extra = {"allowed": names(row, "AllowedActiveSkillTypes", f"GrantedEffects[{row}]"),
                     "excluded": names(row, "ExcludedActiveSkillTypes", f"GrantedEffects[{row}]")}
            if row in support_text and (parts[0]["constants"] or any(v["additional"] for v in parts[0]["levels"].values())):
                extra["support_text"] = support_text[row]
        out[e["Id"]] = {"exp_type": exp_type.get(row), "support": bool(e["IsSupport"]), "types": types,
                        "requires": requires.get(row, []), "levels": levels, "parts": parts, **extra}
    strings = {r["Id"]: r["Text"] for r in _rows(tables, "ClientStrings") if r["Id"] in WORDING_IDS}
    if len(strings) != len(WORDING_IDS):
        raise ValueError("client strings missing: " + ", ".join(sorted(set(WORDING_IDS) - set(strings))))
    return {"schema": SCHEMA, "requirements": requirements(_rows(tables, "ItemExperiencePerLevel")),
            "level_stats": level_stats, "client_strings": strings, "grants": grants, "effects": out}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (CSD,), TABLES)
    if raw["contents"].get(CSD) is None:
        raise ValueError(f"{CSD} not found in the client")
    return {**build(raw["tables"], raw["contents"][CSD]),
            "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest=None):
    """Validate a snapshot against `digest` (default the pinned hash)."""
    digest = PINNED_HASH if digest is None else digest
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("effects"), dict)):
        raise ValueError("invalid or stale granted skills snapshot")
    return snapshot


def grants_of(snapshot, source):
    """Grant entries of a source: "node/<graph id>", "mod/<mod id>" or "base/<base item id>"."""
    return [g for g in snapshot["grants"] if g["source"] == source]


def base_values(snapshot, effect_id, level, part=1):
    """Base values of one gem level of one stat set: constants, float stats (resolved), additional stats, base multiplier (basis
    points above 10000 is the client's own unit; the value is as stored) and base critical chances. Refused: an unknown effect,
    a level it lacks, a part it lacks."""
    entry = snapshot["effects"].get(effect_id)
    if entry is None:
        raise ValueError(f"unknown granted effect {effect_id!r}")
    if level not in entry["levels"]:
        raise ValueError(f"{effect_id}: no gem level {level}")
    if type(part) is not int or not 1 <= part <= len(entry["parts"]):
        raise ValueError(f"{effect_id}: no part {part}")
    p = entry["parts"][part - 1]
    row = p["levels"].get(str(level))
    if row is None:
        raise ValueError(f"{effect_id}: part {part} has no stat row at level {level}")
    return {"constants": dict(p["constants"]), **{k: (dict(v) if isinstance(v, dict) else v) for k, v in row.items()}}


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        import json
        args.out.write_text(json.dumps(snap), encoding="utf-8")
    print(snap["sources"]["steam_build"], len(snap["grants"]), "grants", len(snap["effects"]), "effects", content_hash(snap))


if __name__ == "__main__":
    main()
