"""Deployed skills from the client (#333): totems, ballistae and traps.

Two readers over the client tables.

* `capture` / `build`: the deployer skills (an active skill with the `SummonsTotem` or `ThrowsTrap` type), the effects their gem
  registers beside them (`GemEffects.AdditionalGrantedEffects`: the skill the totem or the trap uses), each deployer's cast time,
  per-level cooldown, stored uses and attack time, its constant and per-level stats, the `GameConstants` trap rows, the monster
  variety of each totem with its life percent, the totem level of each gem level with the ally life of that level, and the
  deployable supports with their stats and type expressions (client order). Nothing is typed in: a value that is not in these tables is a declared scenario input
  (`combat.deployables`).
* `captures`: the engine input snapshots of the /2 family (the effect a gem registers beside its own is a skill of its own, #313)
  with what a deployed child needs: no cost, and its deployer's weapon. The default snapshots and their pinned digests are not
  touched; these are opt-in snapshots with their own digests.

Mines: the client has no player mine skill. The search that shows it is recorded in the snapshot (`mines`). See
docs/specs/deployables.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.deployables/3"  # /3: the weapon restriction of the supports, the gems the client marks unused
TOTEM, TRAP, BALLISTA = "SummonsTotem", "ThrowsTrap", "TotemsAreBallistae"
BALLISTA_FLAG = "base_skill_summons_ballista_totems"
DEPLOYER_TYPES = (TOTEM, TRAP)
# The GameConstants rows of the trap rules: arming time and expiry (ms), the base number of traps and the detection radius.
GAME = ("TrapBaseArmingTimeMs", "TrapBaseExpirationDurationMs", "TrapBaseLimit", "TrapBaseDetectionRadius")
STAT_WORDS = re.compile(r"totem|trap|ballista|hazard|(^|_)mines?(_|$)", re.I)
# Supports of the limit and of the skill effect duration: they change a deployer too.
LIMIT_WORDS = re.compile(r"^base_limit_\+$|^skill_has_double_limit$|^support_(reduced|more)_duration_skill_effect_duration_")
TABLES = (
    ("Stats", ("Id",)),
    ("GrantedEffects", ("Id", "IsSupport", "StatSet", "ActiveSkill", "CastTime", "AllowedActiveSkillTypes", "AddedActiveSkillTypes",
                        "ExcludedActiveSkillTypes", "CannotBeSupported", "SupportWeaponRestrictions")),
    ("WieldableClasses", ("ItemClass",)),
    ("ItemClasses", ("Id",)),
    ("SkillGems", ("BaseItemType", "GemEffects")),
    ("BaseItemTypes", ("Name",)),
    ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats", "ConstantStatsValues")),
    ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "AdditionalStats", "AdditionalStatsValues", "FloatStats",
                                       "FloatStatsValues")),
    ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "Cooldown", "StoredUses", "AttackTime")),
    ("ActiveSkillType", ("Id",)),
    ("ActiveSkills", ("Id", "ActiveSkillTypes", "SkillTotemId", "SkillMine", "WeaponRequirements")),
    ("SkillGemInfo", ("Id",)),
    ("GemEffects", ("Id", "GrantedEffect", "AdditionalGrantedEffects")),
    ("GameConstants", ("Id", "Value", "Divisor")),
    ("SkillTotemVariations", ("SkillTotemsKey", "TotemSkinId", "MonsterVarietiesKey")),
    ("MonsterVarieties", ("Id", "MonsterType", "LifeMultiplier")),
    ("MonsterTypes", ("Id", "EnergyShieldFromLife")),
    ("MinionGemLevelScaling", ("GemLevel", "MinionLevel")),
    ("DefaultMonsterStats", ("DisplayLevel", "AllyLife")),
)


def _stat_map(stats, ids, values):
    out = {}
    for s, v in zip(ids, values):
        if not 0 <= s < len(stats):
            raise ValueError("stat reference out of range")
        out[stats[s]] = v
    return out


UNUSED = "[DNT-UNUSED]"  # the client's own mark in the name of a gem no player can have


MINE_STAT = re.compile(r"(^|_)mines?(_|$)")


def find_mines(tables, stats, kinds, effects, actives, per_set):
    """What the client holds about mines, from every table that can name one.

    * `ActiveSkills.SkillMine` is a row reference; every row but the mine rows holds the same untyped default, which is the most
      common value, not a typed one. The rows with another value are the mine skills.
    * For each: the `GrantedEffects` rows that use it and whether a gem (`GemEffects`, primary or additional effect) registers one,
      so "a player can place it" is a read of the tables.
    * `SkillGemInfo` ids and effect ids that name a mine.
    * `mine_like`: skills whose stat sets carry a mine-limit stat (the Explosive Spear's remote spear mines), with the numbers.
    """
    counts = {}
    for a in actives:
        counts[a["SkillMine"]] = counts.get(a["SkillMine"], 0) + 1
    default = max(counts, key=lambda k: (counts[k], str(k))) if counts else None
    registered = set()
    for g in tables["GemEffects"]:
        if isinstance(g["GrantedEffect"], int):
            registered.add(g["GrantedEffect"])
        registered.update(g["AdditionalGrantedEffects"] or [])
    by_active = {}
    for i, e in enumerate(effects):
        if isinstance(e["ActiveSkill"], int):
            by_active.setdefault(e["ActiveSkill"], []).append(i)
    rows = []
    for i, a in enumerate(actives):
        if a["SkillMine"] == default:
            continue
        rows.append({"active_skill": a["Id"], "skill_mine": a["SkillMine"],
                     "effects": sorted(effects[e]["Id"] for e in by_active.get(i, [])),
                     "registered_by_a_gem": sorted(effects[e]["Id"] for e in by_active.get(i, []) if e in registered)})
    like = []
    for i, e in enumerate(effects):
        found = {}
        cs = tables["GrantedEffectStatSets"][e["StatSet"]]
        names = _stat_map(stats, cs["ConstantStats"], cs["ConstantStatsValues"])
        first = per_set.get(e["StatSet"], {}).get(1)
        if first is not None:
            names.update(_stat_map(stats, first["AdditionalStats"], first["AdditionalStatsValues"]))
        for k, v in names.items():
            if MINE_STAT.search(k) and "allowed" in k:
                found[k] = v
        if found and e["Id"].endswith("Player") and i in registered:
            like.append({"effect": e["Id"], "limit": found,
                         "detonation_time_ms": names.get("base_skill_detonation_time")})
    return {"default_skill_mine": default, "mine_rows": rows,
            "skill_gem_info_ids": sorted(r["Id"] for r in tables.get("SkillGemInfo", []) if re.search("mine", r["Id"], re.I)),
            "effect_ids": sorted(e["Id"] for e in effects if re.search("mine", e["Id"], re.I) and e["Id"].endswith("Player")),
            "skill_types": sorted(k for k in kinds if re.search("mine", k, re.I)),
            "stat_ids_with_mine": sum(1 for s in stats if MINE_STAT.search(s)),
            "constants": [r["Id"] for r in tables["GameConstants"] if re.search("mine", r["Id"], re.I)],
            "mine_like": like,
            "player_mine_skills": sorted(e for r in rows for e in r["registered_by_a_gem"])}


def totem_varieties(tables):
    """{SkillTotemId: {"variety", "life_pct"}}: the monster a totem is, without a skin (`TotemSkinId` 0). A variety whose type turns life
    into Energy Shield is refused: no totem of the client does."""
    out = {}
    for r in tables["SkillTotemVariations"]:
        if r["TotemSkinId"] != 0 or r["MonsterVarietiesKey"] is None:
            continue
        v = tables["MonsterVarieties"][r["MonsterVarietiesKey"]]
        if tables["MonsterTypes"][v["MonsterType"]]["EnergyShieldFromLife"]:
            raise ValueError(f"{v['Id']}: a totem with Energy Shield from life is not modeled")
        out[r["SkillTotemsKey"]] = {"variety": v["Id"], "life_pct": v["LifeMultiplier"]}
    return out


def build(tables):
    """The snapshot body from the raw tables of `TABLES`."""
    stats = [r["Id"] for r in tables["Stats"]]
    kinds = [r["Id"] for r in tables["ActiveSkillType"]]
    effects, actives, sets = tables["GrantedEffects"], tables["ActiveSkills"], tables["GrantedEffectStatSets"]
    per_set, per_effect = {}, {}
    for r in tables["GrantedEffectStatSetsPerLevel"]:
        per_set.setdefault(r["StatSet"], {})[r["GemLevel"]] = r
    for r in tables["GrantedEffectsPerLevel"]:
        per_effect.setdefault(r["GrantedEffect"], {})[r["Level"]] = r

    def types_of(e):
        ref = e["ActiveSkill"]
        if type(ref) is not int or not 0 <= ref < len(actives):
            return frozenset()
        return frozenset(kinds[t] for t in actives[ref]["ActiveSkillTypes"])

    def body(row):
        e = effects[row]
        s = sets[e["StatSet"]]
        levels = {}
        for lv, r in sorted(per_set.get(e["StatSet"], {}).items()):
            own = _stat_map(stats, r["AdditionalStats"], r["AdditionalStatsValues"])
            own.update(_stat_map(stats, r["FloatStats"], r["FloatStatsValues"]))
            pl = per_effect.get(row, {}).get(lv, {})
            levels[str(lv)] = {"stats": own, "cooldown_ms": pl.get("Cooldown", 0), "stored_uses": pl.get("StoredUses", 0),
                               "attack_time_ms": pl.get("AttackTime", 0)}
        return {"effect": e["Id"], "cast_time_ms": e["CastTime"], "types": sorted(types_of(e)),
                "implicit": sorted(stats[i] for i in s["ImplicitStats"]),
                "constants": _stat_map(stats, s["ConstantStats"], s["ConstantStatsValues"]), "levels": levels}

    varieties = totem_varieties(tables)
    unused = {g for r in tables["SkillGems"] for g in r["GemEffects"] or ()
              if type(r["BaseItemType"]) is int and (tables["BaseItemTypes"][r["BaseItemType"]]["Name"] or "").startswith(UNUSED)}
    deployers, children_seen = {}, {}
    for gi, g in enumerate(tables["GemEffects"]):
        row = g["GrantedEffect"]
        if type(row) is not int or not 0 <= row < len(effects) or effects[row]["IsSupport"]:
            continue
        types = types_of(effects[row])
        if not types & set(DEPLOYER_TYPES):
            continue
        d = body(row)
        d["gem"], d["unused"] = g["Id"], gi in unused
        d["kind"] = kind_of(types, ())
        if d["kind"] != "trap":
            d["totem"] = varieties.get(actives[effects[row]["ActiveSkill"]]["SkillTotemId"])
        d["children"] = []
        for c in g["AdditionalGrantedEffects"]:
            if effects[c]["IsSupport"]:
                d["children"].append({"effect": effects[c]["Id"], "support": True, **{"constants": body(c)["constants"],
                                      "implicit": body(c)["implicit"]}})
            else:
                d["children"].append({"support": False, **body(c)})
                children_seen[effects[c]["Id"]] = effects[row]["Id"]
        deployers[effects[row]["Id"]] = d

    supports = {}
    for i, e in enumerate(effects):
        if not e["IsSupport"]:
            continue
        b = body(i)
        names = set(b["constants"]) | {k for lv in b["levels"].values() for k in lv["stats"]}
        if (not any(STAT_WORDS.search(n) for n in names) and not STAT_WORDS.search(e["Id"])
                and not any(LIMIT_WORDS.search(n) for n in (*names, *b["implicit"]))):
            continue
        b.update(allowed=[kinds[t] for t in e["AllowedActiveSkillTypes"]],
                 excluded=[kinds[t] for t in e["ExcludedActiveSkillTypes"]],
                 added=sorted(kinds[t] for t in e["AddedActiveSkillTypes"]),
                 weapons=[tables["ItemClasses"][tables["WieldableClasses"][w]["ItemClass"]]["Id"] for w in e["SupportWeaponRestrictions"]])
        supports[e["Id"]] = b

    rows = {r["Id"]: r for r in tables["GameConstants"]}
    absent = [g for g in GAME if g not in rows]
    if absent:
        raise ValueError(f"GameConstants rows not in the client: {absent}")
    game = {g: rows[g]["Value"] / rows[g]["Divisor"] for g in GAME}
    mines = find_mines(tables, stats, kinds, effects, actives, per_set)
    return {"schema": SCHEMA, "deployers": deployers, "supports": supports, "game": game, "mines": mines,
            "totem_level": {str(r["GemLevel"]): r["MinionLevel"] for r in tables["MinionGemLevelScaling"]},
            "ally_life": {str(int(r["DisplayLevel"])): r["AllyLife"] for r in tables["DefaultMonsterStats"]},
            "child_of": children_seen}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (), TABLES)
    return {**build(raw["tables"]), "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                                                "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("deployers"), dict)):
        raise ValueError("invalid or stale deployables snapshot")
    return snapshot


# ---------------------------------------------------------------------------------------------------------------------
# Engine inputs with the deployed children
# ---------------------------------------------------------------------------------------------------------------------


NO_HIT = "display_statset_no_hit_damage"  # the client shows no hit damage for the skill: Poison Trap's gas poisons without a hit


def scored_child(deployer):
    """The effect id of the child the deployables model scores: the first one that is a skill with a direct hit, or None. A first hit
    skill whose stat set deals no hit damage (`NO_HIT`) gives None."""
    first = next((c for c in deployer["children"] if not c["support"] and "Hit" in c["types"]), None)
    return None if first is None or NO_HIT in first["implicit"] else first["effect"]


def kind_of(types, stats):
    """"trap", "ballista" or "totem" from a deployer's client types and its own stat ids; a totem its stats call a ballista is one."""
    return "trap" if TRAP in types else "ballista" if BALLISTA in types or BALLISTA_FLAG in stats else "totem"


def children_of(snapshot):
    """{child effect id: deployer effect id} for the children that are skills (not supports)."""
    return {c["effect"]: d for d, v in snapshot["deployers"].items() for c in v["children"] if not c["support"]}


def captures(install, tools, supports="v3"):
    """The engine input snapshots of the /2 family (`gem_links2`: the additional effect of a gem is a skill of its own, #313) made
    ready for deployed children, and the deployables snapshot ("deployables"):

    * a child has no cost components in the client; the engine reads that as unresolved. The client writes a free skill as a Mana
      component of amount 0 (Firebolt is one), so the child's empty list is written the same way (the timing snapshot's cost
      digest follows);
    * an Attack child names no weapon: it uses its deployer's, so the deployer's requirement row is copied to the child's.
    """
    from . import action_profiles, skill_conversions, skill_costs, skill_timing, typed_v3

    snap = capture(install, tools)
    kids = children_of(snap)
    costs = skill_costs.capture2(install, tools)
    free = [{"type_row": 0, "type_id": "Mana", "amount": 0, "divisor": 1}]
    for row in costs["levels"]:
        if row["effect_id"] in kids and not row["components"]:
            row["components"] = list(free)
    costs["levels_sha256"] = content_hash(costs["levels"])
    timing = skill_timing.capture2(install, tools)
    timing["cost_snapshot_sha256"] = content_hash(costs)
    damage = typed_v3.capture(install, tools, supports, links2=True)
    by_id = {r["effect_id"]: r for r in damage["requirements"]}
    for child, deployer in kids.items():
        row, parent = by_id.get(child), by_id.get(deployer)
        if row is not None and parent is not None and row["requirement_id"] is None:
            row.update(requirement_row=parent["requirement_row"], requirement_id=parent["requirement_id"],
                       allowed=[dict(a) for a in parent["allowed"]])
    return {"cost": costs, "timing": timing, "profile": action_profiles.capture2(install, tools), "damage": damage,
            "conversions": skill_conversions.capture(install, tools, links2=True), "deployables": snap}
