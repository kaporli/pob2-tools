"""Energy trigger skills (meta gems) read from the client (#329).

Per granted effect that carries an energy or trigger stat, or that is a spell a meta gem can hold: its constant, implicit and
per-level stats from the energy family (`STATS`), its base cast time, its types and its cooldown by level. The hidden support a
meta gem applies to its socketed skills comes from `GemEffects.AdditionalGrantedEffects`. Also kept: the client text of the stats
that gain energy (`event_text`, with the unit divisor its format string states), the definitions of Monster Power, Energy, Trigger
and Meta (`KeywordPopups`), the monster power of each rarity parsed from that text, and the monster Ailment Threshold by level
(`DefaultMonsterStats`). Nothing here is a game value written by hand. See docs/specs/trigger-skills.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.trigger_skills/1"
CSD = "Data/StatDescriptions/skill_stat_descriptions.csd"
STAT_PATTERN = re.compile(
    r"^(generic_ongoing_trigger|triggered_by_generic_ongoing_trigger|trigger_meta_gem_damage|energy_generated_\+%|"
    r"skill_maximum_energy|active_skill_energy_generated|trigger_skills_refund|energy_generation|base_skill_cannot_generate_energy|"
    r"skill_cannot_generate_energy|ignore_energy_gain|virtual_energy|virtual_generic_ongoing|display_generic_ongoing|"
    r"cast_[a-z_]+_gain_X_(centi)?energy|[a-z_]+_invocation_gain_|skill_invocation_energy|ranged_attack_on_[a-z]+_gain_X_|"
    r"arcane_archery_gain_X_|cast_on_[a-z_]+_gain_)")
INCREASED = "damage_+%"  # the hidden support's increased damage of triggered skills, by the meta gem level
TYPE_MARKERS = ("Meta", "Spell", "Attack", "Channel", "Invocation", "Triggered", "InbuiltTrigger", "TriggersOtherSkill")
KEYWORDS = ("Power", "Energy", "Trigger", "Meta", "Invocation", "AilmentThreshold")
TABLES = (("Stats", ("Id",)),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet", "ActiveSkill", "CastTime")),
          ("GrantedEffectStatSets", ("ImplicitStats", "ConstantStats", "ConstantStatsValues")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "AdditionalStats", "AdditionalStatsValues")),
          ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "Cooldown", "StoredUses")),
          ("ActiveSkillType", ("Id",)), ("ActiveSkills", ("Id", "ActiveSkillTypes")),
          ("GemEffects", ("Id", "GrantedEffect", "AdditionalGrantedEffects")),
          ("DefaultMonsterStats", ("DisplayLevel", "AilmentThreshold")),
          ("KeywordPopups", ("Id", "Term", "Definition")))
_RARITY = re.compile(r"^\s*(Normal|Magic|Rare):\s*(\d+)\s*$", re.M)
_UNIQUE = re.compile(r"Unique monsters always have (\d+) Power")
_AVERAGE = re.compile(r"An average monster has a Power of (\d+)")


def monster_power(definition):
    """{"Normal": n, "Magic": n, "Rare": n, "Unique": n, "average": n} from the client text of Monster Power."""
    text = definition.replace("\r", "")
    out = {k: int(v) for k, v in _RARITY.findall(text)}
    unique, average = _UNIQUE.search(text), _AVERAGE.search(text)
    if set(out) != {"Normal", "Magic", "Rare"} or not unique or not average:
        raise ValueError("Monster Power text does not state the rarity multipliers")
    return {**out, "Unique": int(unique[1]), "average": int(average[1])}


def event_text(csd_text, stat):
    """(player text line, unit divisor) of a stat in the stat description file: the first English line that is not the table
    line. The divisor is 100 when the format string divides by one hundred, else 1."""
    text = csd_text.replace("\r", "")
    m = re.search(r"^description\n\t\d+ (?:[^\n]* )?" + re.escape(stat) + r"(?: [^\n]*)?\n", text, re.M)
    if not m:
        return None
    block = re.split(r"\n\tlang ", text[m.end():].split("\ndescription", 1)[0])[0]
    lines = [ln.strip() for ln in block.splitlines() if ln.strip().startswith("#") and "table_only" not in ln]
    if not lines:
        return None
    line = lines[0]
    quoted = re.search(r'"(.*)"', line)
    return (quoted[1] if quoted else line), (100 if "divide_by_one_hundred" in line else 1)


def project(tables, csd_text):
    """The `effects` map and the related tables of a read."""
    names = [r["Id"] for r in tables["Stats"]]
    kinds = [r["Id"] for r in tables["ActiveSkillType"]]
    skills, sets, per_level = tables["ActiveSkills"], tables["GrantedEffectStatSets"], tables["GrantedEffectStatSetsPerLevel"]
    effects = tables["GrantedEffects"]
    wanted = {i for i, n in enumerate(names) if STAT_PATTERN.match(n)}
    levels = {}
    for row in per_level:
        picked = [(names[s], v) for s, v in zip(row["AdditionalStats"], row["AdditionalStatsValues"]) if s in wanted]
        for stat, value in picked:
            levels.setdefault(row["StatSet"], {}).setdefault(stat, {})[str(row["GemLevel"])] = value
    cooldowns = {}
    for row in tables["GrantedEffectsPerLevel"]:
        if row["Cooldown"] or row["StoredUses"]:
            cooldowns.setdefault(row["GrantedEffect"], {})[str(row["Level"])] = [row["Cooldown"], row["StoredUses"]]
    gems = {g for gem in tables["GemEffects"] for g in [gem["GrantedEffect"], *gem["AdditionalGrantedEffects"]] if type(g) is int}
    damage = {}  # per-level `damage_+%` of every stat set: kept only for the hidden supports of meta gems
    for row in per_level:
        for s, v in zip(row["AdditionalStats"], row["AdditionalStatsValues"]):
            if names[s] == INCREASED:
                damage.setdefault(row["StatSet"], {})[str(row["GemLevel"])] = v
    out, seen = {}, set()
    for index, effect in enumerate(effects):
        eid = effect["Id"]
        if eid in seen:
            raise ValueError(f"duplicate GrantedEffects Id {eid}")
        seen.add(eid)
        types = set()
        ref = effect["ActiveSkill"]
        if not effect["IsSupport"] and type(ref) is int and 0 <= ref < len(skills):
            types = {kinds[r] for r in skills[ref]["ActiveSkillTypes"]}
        row = sets[effect["StatSet"]] if 0 <= effect["StatSet"] < len(sets) else None
        const = {} if row is None else {names[s]: v for s, v in zip(row["ConstantStats"], row["ConstantStatsValues"]) if s in wanted}
        implicit = [] if row is None else [names[s] for s in row["ImplicitStats"] if s in wanted]
        lv = levels.get(effect["StatSet"], {})
        energy = bool(const or implicit or lv)
        spell = "Spell" in types and index in gems  # a spell a player can socket: a gem effect, not a monster skill
        if not (energy or spell):
            continue
        entry = {"support": bool(effect["IsSupport"]), "cast_ms": effect["CastTime"],
                 "types": sorted(types & set(TYPE_MARKERS)), "constants": const, "implicit": implicit, "levels": lv}
        if index in cooldowns:
            entry["cooldown"] = cooldowns[index]
        out[eid] = entry
    ids = [e["Id"] for e in effects]
    hidden = {}
    for gem in tables["GemEffects"]:
        main, extra = gem["GrantedEffect"], gem["AdditionalGrantedEffects"]
        if type(main) is int and 0 <= main < len(ids) and ids[main] in out and extra:
            hidden[ids[main]] = [ids[e] for e in extra if 0 <= e < len(ids)]
    sets_of = {e["Id"]: e["StatSet"] for e in effects}
    for eid, extra in hidden.items():
        out[eid]["hidden_supports"] = extra
        for h in extra:
            if h in out and sets_of[h] in damage:
                out[h]["levels"] = {**out[h]["levels"], INCREASED: damage[sets_of[h]]}
    texts = {}
    for stat in sorted({s for e in out.values() for s in e["constants"]} | {s for e in out.values() for s in e["levels"]}):
        got = event_text(csd_text, stat)
        if got:
            texts[stat] = {"text": got[0], "divisor": got[1]}
    return dict(sorted(out.items())), texts


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (CSD,), TABLES)
    csd = raw["contents"].get(CSD)
    if csd is None:
        raise ValueError(f"{CSD} not found in the client")
    tables = raw["tables"]
    stats = tables["DefaultMonsterStats"]
    if [int(r["DisplayLevel"]) for r in stats] != list(range(1, len(stats) + 1)):
        raise ValueError("DefaultMonsterStats: levels are not 1..n")
    keywords = {r["Id"]: {"term": r["Term"], "text": r["Definition"].replace("\r", "")}
                for r in tables["KeywordPopups"] if r["Id"] in KEYWORDS}
    if set(keywords) != set(KEYWORDS):
        raise ValueError("a keyword popup is missing: " + ", ".join(sorted(set(KEYWORDS) - set(keywords))))
    effects, texts = project(tables, csd)
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            "monster_power": monster_power(keywords["Power"]["text"]),
            "keywords": keywords,
            "ailment_threshold": [int(r["AilmentThreshold"]) for r in stats],
            "stat_text": texts,
            "effects": effects}


def load(snapshot, digest):
    """Validate a snapshot against `digest`."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("effects"), dict) or not isinstance(snapshot.get("monster_power"), dict)):
        raise ValueError("invalid or stale trigger skills snapshot")
    return snapshot


def capture_pinned(install, tools, digest):
    snapshot = capture(install, tools)
    if content_hash(snapshot) != digest:
        raise SystemExit("stale trigger skills snapshot: " + content_hash(snapshot))
    return snapshot, digest


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    print(snap["sources"]["steam_build"], len(snap["effects"]), content_hash(snap))


if __name__ == "__main__":
    main()
