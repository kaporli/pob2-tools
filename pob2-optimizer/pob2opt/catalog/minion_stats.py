"""Minion data from the client: ally life and damage per level, gem level to minion level, minion varieties, the parent to minion
stat map, minion limits and the minion skills' own stat sets.

Read as the client stores them (pinned schema). Tables: DefaultMonsterStats (`AllyLife` and `MinionDamage`, the player minion
columns; monsters use `MonsterLife` and `Damage`, see `catalog.monster_stats`), MinionGemLevelScaling, PlayerMinionIntrinsicStats,
MinionStats, MinionType, the player summoned rows of MonsterVarieties and their MonsterTypes and MonsterResistances rows, the granted
effects those varieties use, and every skill with a minion type (the stat sets of its levels, its spirit reservation per level).

Client naming: in `MinionStats` the column named `MinionStat` holds the stat a parent has ("minion_maximum_life_+%") and the column
named `PlayerStat` holds the stat the minion gets ("maximum_life_+%"). The snapshot calls them `parent` and `minion`. A row with
minion types applies only to a minion of one of them. See docs/specs/minions.md.

The variety a skill summons is read from the skill's art row (`linked_varieties`): `SkillArtVariations` lists the monster art of the
skill's minions, and `MonsterVarietiesArtVariations` lists the variety of each. A skill without such a row needs a declared variety.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from ..chayula.client import read_files
from ..domain.identity import content_hash
from . import monster_base

SCHEMA = "catalog.minion_stats/3"
ELEMENTS = ("Fire", "Cold", "Lightning", "Chaos")
TIERS = 5
# Varieties kept: the rows the client marks as player summoned by their id, and those a skill's art row names.
VARIETY_MARK = "PlayerSummoned"
PLACEHOLDER = "[DNT]"  # start of the displayed name of a skill the client marks as unfinished; its art row is not trusted
# Minion types named like a `Characters` column: the variety depends on the class, the art row holds only one of them.
CLASS_TYPES = frozenset({"Mirage", "CloneImmobile", "ReplicateClone", "LightningClone", "Clone", "MirageWarrior", "DoubleTwo", "DarkExile",
                         "DeadRinger", "Reflection"})
# ActiveSkillType ids of a skill that has minions (the coverage map's delivery family of minions and companions).
MINION_TYPES = frozenset({"Minion", "CreatesMinion", "CommandsMinions", "CreatesUndeadMinion", "CreatesSkeletonMinion",
                          "CreatesShades", "Companion", "MinionsCanExplode", "AffectedByMinionDuration"})
ART_TABLES = (("SkillArtVariations", ("Id", "ActiveSkill", "MonsterVarieties")),
              ("MonsterVarietiesArtVariations", ("Id", "MonsterVarietiesKeys")))
TABLES = (
    ("Stats", ("Id",)),
    ("GameConstants", ("Id", "Value", "Divisor")),
    ("DefaultMonsterStats", ("DisplayLevel", "AllyLife", "MinionDamage", "Armour", "Evasion", "Accuracy")),
    ("DisplayMinionMonsterType", ("Id", "MonsterVarietiesKey")),
    ("MinionGemLevelScaling", ("GemLevel", "MinionLevel")),
    ("PlayerMinionIntrinsicStats", ("Stat", "Value")),
    ("MinionStats", ("MinionStat", "PlayerStat", "MinionType", "CompanionStat")),
    ("MinionType", ("Id", "LimitStat", "ActiveCountStat")),
    ("MonsterVarieties", ("Id", "MonsterType", "GrantedEffects", "DamageMultiplier", "LifeMultiplier", "AttackSpeed", "Name", "Mods",
                          "Mods2", "Special_Mods", "Part1_Mods", "Part2_Mods", "Endgame_Mods", "AttackCrit")),
    ("Mods", ("Id",) + tuple(f"Stat{n}" for n in range(1, 7)) + tuple(f"Stat{n}Value" for n in range(1, 7))),
    ("MonsterTypes", ("Id", "IsSummoned", "Armour", "Evasion", "EnergyShieldFromLife", "DamageSpread", "MonsterResistances",
                      "BaseDamageIgnoresAttackSpeed")),
    ("MonsterResistances", ("Id",) + tuple(f"{e}{i}" for e in ELEMENTS for i in range(1, TIERS + 1))),
    ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets", "ActiveSkill", "MinionType")),
    ("ActiveSkills", ("Id", "ActiveSkillTypes", "DisplayedName")),
    ("ActiveSkillType", ("Id",)),
    *ART_TABLES,
    ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats", "ConstantStatsValues", "BaseEffectiveness")),
    ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "FloatStats", "FloatStatsValues", "AdditionalStats",
                                       "AdditionalStatsValues", "BaseMultiplier")),
    ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "Reservation", "ActorLevel")),
)


def _one(v):
    return v[0] if isinstance(v, list) and len(v) == 1 else v


def linked_varieties(t):
    """{GrantedEffects row: MonsterVarieties row} of the minion skills whose art row names the variety they summon.

    `SkillArtVariations` holds the active skills of a row and the art rows of their minions: one art row for all of them, or one per skill in
    the same order. The art row is the base one of its id (the first), and its first variety is the minion without a cosmetic."""
    types, kinds = [r["Id"] for r in t["MinionType"]], [r["Id"] for r in t["ActiveSkillType"]]
    first = {}
    for i, r in enumerate(t["MonsterVarietiesArtVariations"]):
        first.setdefault(r["Id"], i)
    by_active = {}
    for r in t["SkillArtVariations"]:
        art, skills = r["MonsterVarieties"] or [], r["ActiveSkill"] or []
        if not art:
            continue
        if len(art) not in (1, len(skills)):
            raise ValueError(f"SkillArtVariations {r['Id']}: {len(art)} minion art rows for {len(skills)} skills")
        for k, skill in enumerate(skills):
            row = art[0] if len(art) == 1 else art[k]
            art_row = t["MonsterVarietiesArtVariations"][row]
            if first[art_row["Id"]] != row:
                raise ValueError(f"SkillArtVariations {r['Id']}: not the base art row of {art_row['Id']}")
            found = art_row["MonsterVarietiesKeys"][0]
            if by_active.setdefault(skill, found) != found:
                raise ValueError(f"{t['ActiveSkills'][skill]['Id']}: two art rows name different varieties")
    out = {}
    for k, g in enumerate(t["GrantedEffects"]):
        a = g["ActiveSkill"]
        if g["IsSupport"] or a not in by_active or (g["MinionType"] is not None and types[g["MinionType"]] in CLASS_TYPES):
            continue
        active = t["ActiveSkills"][a]
        if (active["DisplayedName"] or "").startswith(PLACEHOLDER) or not {kinds[x] for x in active["ActiveSkillTypes"]} & MINION_TYPES:
            continue
        out[k] = by_active[a]
    return out


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    t = raw["tables"]
    stats = [r["Id"] for r in t["Stats"]]
    sname = lambda i: None if i is None else stats[i]  # noqa: E731
    types = [r["Id"] for r in t["MinionType"]]
    skill_types = [r["Id"] for r in t["ActiveSkillType"]]
    monster_stats = t["DefaultMonsterStats"]
    levels = [[int(r["DisplayLevel"]), r["AllyLife"], r["MinionDamage"], r["Armour"], r["Evasion"], r["Accuracy"]]
              for r in monster_stats]
    if [r[0] for r in levels] != list(range(1, len(levels) + 1)):
        raise ValueError("DefaultMonsterStats: levels are not 1..n")
    gem_levels = [[r["GemLevel"], r["MinionLevel"]] for r in t["MinionGemLevelScaling"]]
    intrinsic = {stats[r["Stat"]]: r["Value"] for r in t["PlayerMinionIntrinsicStats"]}
    stat_map = [[stats[r["MinionStat"]], [stats[i] for i in r["PlayerStat"]], [types[i] for i in r["MinionType"]],
                 bool(r["CompanionStat"])] for r in t["MinionStats"]]
    display = [[r["Id"], t["MonsterVarieties"][r["MonsterVarietiesKey"]]["Id"]] for r in t["DisplayMinionMonsterType"]]
    minion_types = [[r["Id"], sname(r["LimitStat"]), sname(r["ActiveCountStat"])] for r in t["MinionType"]]

    # varieties (player summoned or named by a skill's art row), their types, resistance rows and granted effects
    effects = t["GrantedEffects"]
    linked = linked_varieties(t)
    chosen = [(i, r) for i, r in enumerate(t["MonsterVarieties"]) if VARIETY_MARK in r["Id"] or i in set(linked.values())]
    type_rows = sorted({r["MonsterType"] for _, r in chosen})
    res_rows = sorted({x for ti in type_rows for x in t["MonsterTypes"][ti]["MonsterResistances"]})
    effect_rows = sorted({x for _, r in chosen for x in r["GrantedEffects"]})
    attack_effects = {}
    per_stat_set = {}
    for r in t["GrantedEffectStatSetsPerLevel"]:
        per_stat_set.setdefault(r["StatSet"], {})[r["GemLevel"]] = r
    for e in effect_rows:
        g = effects[e]
        active = t["ActiveSkills"][g["ActiveSkill"]] if g["ActiveSkill"] is not None else None
        kinds = sorted(skill_types[x] for x in active["ActiveSkillTypes"]) if active else []
        s = t["GrantedEffectStatSets"][g["StatSet"]]
        first = per_stat_set.get(g["StatSet"], {})
        level1 = first[min(first)] if first else None
        attack_effects[e] = {"id": g["Id"], "types": kinds, "base_effectiveness": s["BaseEffectiveness"],
                             "implicit": [stats[i] for i in s["ImplicitStats"]],
                             "constants": {stats[i]: v for i, v in zip(s["ConstantStats"], s["ConstantStatsValues"])},
                             "base_multiplier": level1["BaseMultiplier"] if level1 else None,
                             "level_stats": sorted(stats[i] for i in (level1["FloatStats"] + level1["AdditionalStats"])) if level1 else []}
    def mod_stats(row):
        m = t["Mods"][row]
        return {stats[m[f"Stat{n}"]]: m[f"Stat{n}Value"] for n in range(1, 7) if m[f"Stat{n}"] is not None}

    varieties = []
    for i, r in chosen:
        varieties.append({"id": r["Id"], "name": r["Name"], "type": r["MonsterType"], "life_multiplier": r["LifeMultiplier"],
                          "damage_multiplier": r["DamageMultiplier"], "attack_speed": r["AttackSpeed"],
                          "effects": [attack_effects[e]["id"] for e in r["GrantedEffects"]],
                          "attack_crit": r["AttackCrit"],
                          "mods": [{"id": t["Mods"][x]["Id"], "stats": mod_stats(x)}
                                   for x in r["Mods"] + r["Mods2"] + r["Special_Mods"] + r["Part1_Mods"] + r["Part2_Mods"] + r["Endgame_Mods"]]})
    mtypes = [{"row": ti, "id": t["MonsterTypes"][ti]["Id"], "armour": t["MonsterTypes"][ti]["Armour"],
               "evasion": t["MonsterTypes"][ti]["Evasion"], "es_from_life": t["MonsterTypes"][ti]["EnergyShieldFromLife"],
               "damage_spread": t["MonsterTypes"][ti]["DamageSpread"],
               "ignores_attack_speed": bool(t["MonsterTypes"][ti]["BaseDamageIgnoresAttackSpeed"]),
               "summoned": bool(t["MonsterTypes"][ti]["IsSummoned"]), "resistances": list(t["MonsterTypes"][ti]["MonsterResistances"])}
              for ti in type_rows]
    resistances = [{"row": x, "id": t["MonsterResistances"][x]["Id"],
                    **{e.lower(): [_one(t["MonsterResistances"][x][f"{e}{i}"]) for i in range(1, TIERS + 1)] for e in ELEMENTS}}
                   for x in res_rows]
    effect_out = [dict(v, row=k) for k, v in sorted(attack_effects.items())]

    # skills with minions: stat sets and spirit reservation per gem level
    reservation = {}
    for r in t["GrantedEffectsPerLevel"]:
        reservation.setdefault(r["GrantedEffect"], {})[r["Level"]] = r["Reservation"]
    skills = []
    for k, g in enumerate(effects):
        if g["IsSupport"] or g["ActiveSkill"] is None:
            continue
        kinds = {skill_types[x] for x in t["ActiveSkills"][g["ActiveSkill"]]["ActiveSkillTypes"]}
        if not kinds & MINION_TYPES:
            continue
        sets = [g["StatSet"]] + list(g["AdditionalStatSets"] or [])
        constants, implicit, level_stats = {}, set(), {}
        for ref in sets:
            s = t["GrantedEffectStatSets"][ref]
            constants.update({stats[i]: v for i, v in zip(s["ConstantStats"], s["ConstantStatsValues"])})
            implicit |= {stats[i] for i in s["ImplicitStats"]}
            for lvl, r in per_stat_set.get(ref, {}).items():
                values = {stats[i]: v for i, v in zip(r["FloatStats"], r["FloatStatsValues"])}
                values.update({stats[i]: v for i, v in zip(r["AdditionalStats"], r["AdditionalStatsValues"])})
                if values:
                    level_stats.setdefault(str(lvl), {}).update(values)
        res = reservation.get(k, {})
        skills.append({"id": g["Id"], "types": sorted(kinds), "minion_type": None if g["MinionType"] is None else types[g["MinionType"]],
                       "constants": constants, "implicit": sorted(implicit), "level_stats": level_stats,
                       "reservation": [res.get(n, 0) for n in range(1, max(res, default=0) + 1)],
                       "variety": t["MonsterVarieties"][linked[k]]["Id"] if k in linked else None})
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest, "files": raw["files"],
                        "bundles": raw["bundles"]},
            "level_columns": ["level", "ally_life", "minion_damage", "armour", "evasion", "accuracy"], "levels": levels,
            "gem_levels": gem_levels, "display_types": display, "intrinsic": intrinsic, "stat_map": stat_map, "minion_types": minion_types,
            "monster_base": monster_base.capture(t["GameConstants"]), "varieties": varieties, "monster_types": mtypes, "resistances": resistances, "effects": effect_out, "skills": skills}


@dataclass(frozen=True)
class Level:
    level: int
    ally_life: int
    minion_damage: Fraction  # the client's f32 damage, kept to four places
    armour: int
    evasion: int
    accuracy: int


@dataclass(frozen=True)
class Variety:
    id: str
    name: str
    life_multiplier: int  # percent of the level row's ally life
    damage_multiplier: int  # percent of the level row's minion damage
    attack_speed: int  # milliseconds per attack
    effects: tuple
    armour: int  # MonsterTypes.Armour: ratio added on top of the level's armour (`monster_base`)
    evasion: int  # the same for evasion
    es_from_life: int  # percent of the life that is Energy Shield instead
    damage_spread: int  # percent: a hit ranges from (100 - spread)% to (100 + spread)% of the base damage
    ignores_attack_speed: bool
    resistances: tuple  # ((element, (five tier values)), ...)
    attack_crit: Fraction  # MonsterVarieties.AttackCrit: the base critical chance of its attacks, as a fraction (0.05 is 5%)
    mods: tuple  # ((stat, value), ...) of the variety's own monster mods (Mods, Mods2, Special, Part1, Part2, Endgame); a range is kept as stated


@dataclass(frozen=True)
class Effect:
    id: str
    types: tuple
    base_effectiveness: int
    implicit: tuple
    constants: tuple
    base_multiplier: int | None
    level_stats: tuple

    @property
    def basic_attack(self):
        """An attack with no stat of its own at its level and a zero set multiplier: the minion's weapon hit at its full damage."""
        return "Attack" in self.types and "Spell" not in self.types and not self.level_stats and self.base_multiplier == 0


@dataclass(frozen=True)
class Skill:
    id: str
    types: tuple
    minion_type: str | None
    constants: tuple  # ((stat, value), ...)
    implicit: tuple
    level_stats: tuple  # ((gem level, ((stat, value), ...)), ...)
    reservation: tuple  # spirit reserved at gem level 1, 2, ...
    variety: str | None = None  # the variety the skill's art row names


@dataclass(frozen=True)
class Data:
    levels: dict
    gem_levels: dict
    intrinsic: dict
    stat_map: tuple  # ((parent stat, (minion stats), (minion types), companion), ...)
    minion_types: dict  # id -> (limit stat, active count stat)
    display_types: dict  # display_minion_monster_type value -> variety id (the client table holds one row)
    varieties: dict
    effects: dict
    skills: dict
    base: monster_base.Rules

    def variety(self, id):
        v = self.varieties.get(id)
        if v is None:
            raise ValueError(f"unknown player summoned variety {id!r}")
        return v

    def variety_of(self, skill_id):
        """The variety id the client names for a skill: by `display_minion_monster_type` and DisplayMinionMonsterType (one row), else by the
        skill's art row. None when neither names one (any monster, or a class dependent minion): the variety is declared."""
        s = self.skill(skill_id)
        return self.display_types.get(dict(s.constants).get("display_minion_monster_type")) or s.variety

    def skill(self, id):
        s = self.skills.get(id)
        if s is None:
            raise ValueError(f"unknown minion skill {id!r}")
        return s


def _int(v, what):
    if type(v) is not int or v < 0:
        raise ValueError(f"minion stats: invalid {what}")
    return v


def load(snapshot, digest):
    """Data of a snapshot whose hash is `digest`."""
    if not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest:
        raise ValueError("invalid or stale minion stats snapshot")
    levels = {}
    for row in snapshot["levels"]:
        n, life, dmg, arm, eva, acc = row
        if isinstance(dmg, bool) or not isinstance(dmg, (int, float)) or dmg <= 0:
            raise ValueError("minion stats: invalid damage")
        _int(n, "level"), _int(life, "life"), _int(arm, "armour"), _int(eva, "evasion"), _int(acc, "accuracy")
        if n in levels:
            raise ValueError("minion stats: duplicate level")
        levels[n] = Level(n, life, Fraction(str(round(dmg, 4))), arm, eva, acc)
    if sorted(levels) != list(range(1, len(levels) + 1)):
        raise ValueError("minion stats: levels are not 1..n")
    gem = {_int(g, "gem level"): _int(m, "minion level") for g, m in snapshot["gem_levels"]}
    if any(m not in levels for m in gem.values()) or sorted(gem) != list(range(1, len(gem) + 1)):
        raise ValueError("minion stats: invalid gem level scaling")
    mtypes = {r["row"]: r for r in snapshot["monster_types"]}
    resist = {r["row"]: r for r in snapshot["resistances"]}
    varieties = {}
    for r in snapshot["varieties"]:
        t = mtypes[r["type"]]
        res = {e: 0 for e in (x.lower() for x in ELEMENTS)}
        rows = []
        for e in res:
            sums = [0] * TIERS
            for x in t["resistances"]:
                values = resist[x][e]
                if len(values) != TIERS:
                    raise ValueError("minion stats: invalid resistance row")
                sums = [a + (b if type(b) is int else b[0]) for a, b in zip(sums, values)]
            rows.append((e, tuple(sums)))
        for key in ("life_multiplier", "damage_multiplier", "attack_speed"):
            _int(r[key], key)
        varieties[r["id"]] = Variety(r["id"], r["name"], r["life_multiplier"], r["damage_multiplier"], r["attack_speed"],
                                     tuple(r["effects"]), _int(t["armour"], "armour"), _int(t["evasion"], "evasion"),
                                     _int(t["es_from_life"], "es"), _int(t["damage_spread"], "spread"),
                                     bool(t["ignores_attack_speed"]), tuple(rows),
                                     Fraction(str(round(r["attack_crit"], 6))),
                                     tuple(sorted((k, tuple(x) if isinstance(x, list) else x) for m in r["mods"] for k, x in m["stats"].items())))
    effects = {e["id"]: Effect(e["id"], tuple(e["types"]), e["base_effectiveness"], tuple(e["implicit"]),
                               tuple(sorted(e["constants"].items())), e["base_multiplier"], tuple(e["level_stats"]))
               for e in snapshot["effects"]}
    skills = {s["id"]: Skill(s["id"], tuple(s["types"]), s["minion_type"], tuple(sorted(s["constants"].items())),
                             tuple(s["implicit"]),
                             tuple((int(k), tuple(sorted(v.items()))) for k, v in sorted(s["level_stats"].items(), key=lambda kv: int(kv[0]))),
                             tuple(s["reservation"]), s["variety"]) for s in snapshot["skills"]}
    if any(s.variety is not None and s.variety not in varieties for s in skills.values()):
        raise ValueError("minion stats: a skill names a variety the snapshot lacks")
    return Data(levels, gem, dict(snapshot["intrinsic"]),
                tuple((p, tuple(m), tuple(ty), bool(c)) for p, m, ty, c in snapshot["stat_map"]),
                {i: (a, b) for i, a, b in snapshot["minion_types"]}, {i: v for i, v in snapshot["display_types"]}, varieties, effects, skills,
                monster_base.load(snapshot["monster_base"]))


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snapshot, separators=(",", ":"), sort_keys=True), encoding="utf-8", newline="\n")
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
