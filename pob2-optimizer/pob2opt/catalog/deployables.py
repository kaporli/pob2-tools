"""Deployed skills from the client (#333): totems, ballistae and traps.

Two readers over the client tables.

* `capture` / `build`: the deployer skills (an active skill with the `SummonsTotem` or `ThrowsTrap` type), the effects their gem
  registers beside them (`GemEffects.AdditionalGrantedEffects`: the skill the totem or the trap uses), each deployer's cast time,
  per-level cooldown, stored uses and attack time, its constant and per-level stats, the `GameConstants` trap rows, and the
  deployable supports with their stats. Nothing is typed in: a value that is not in these tables is a declared scenario input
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

SCHEMA = "catalog.deployables/1"
TOTEM, TRAP, BALLISTA = "SummonsTotem", "ThrowsTrap", "TotemsAreBallistae"
DEPLOYER_TYPES = (TOTEM, TRAP)
# The GameConstants rows of the trap rules: arming time and expiry (ms), the base number of traps and the detection radius.
GAME = ("TrapBaseArmingTimeMs", "TrapBaseExpirationDurationMs", "TrapBaseLimit", "TrapBaseDetectionRadius")
STAT_WORDS = re.compile(r"totem|trap|ballista|hazard|(^|_)mines?(_|$)", re.I)
TABLES = (
    ("Stats", ("Id",)),
    ("GrantedEffects", ("Id", "IsSupport", "StatSet", "ActiveSkill", "CastTime", "AllowedActiveSkillTypes", "AddedActiveSkillTypes",
                        "ExcludedActiveSkillTypes", "CannotBeSupported")),
    ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats", "ConstantStatsValues")),
    ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "AdditionalStats", "AdditionalStatsValues", "FloatStats",
                                       "FloatStatsValues")),
    ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "Cooldown", "StoredUses", "AttackTime")),
    ("ActiveSkillType", ("Id",)),
    ("ActiveSkills", ("Id", "ActiveSkillTypes", "SkillTotemId", "SkillMine", "WeaponRequirements")),
    ("GemEffects", ("Id", "GrantedEffect", "AdditionalGrantedEffects")),
    ("GameConstants", ("Id", "Value", "Divisor")),
)


def _stat_map(stats, ids, values):
    out = {}
    for s, v in zip(ids, values):
        if not 0 <= s < len(stats):
            raise ValueError("stat reference out of range")
        out[stats[s]] = v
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

    deployers, children_seen = {}, {}
    for g in tables["GemEffects"]:
        row = g["GrantedEffect"]
        if type(row) is not int or not 0 <= row < len(effects) or effects[row]["IsSupport"]:
            continue
        types = types_of(effects[row])
        if not types & set(DEPLOYER_TYPES):
            continue
        d = body(row)
        d["gem"] = g["Id"]
        d["kind"] = "trap" if TRAP in types else ("ballista" if BALLISTA in types else "totem")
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
        if not any(STAT_WORDS.search(n) for n in names) and not STAT_WORDS.search(e["Id"]):
            continue
        b.update(allowed=sorted(kinds[t] for t in e["AllowedActiveSkillTypes"]),
                 excluded=sorted(kinds[t] for t in e["ExcludedActiveSkillTypes"]),
                 added=sorted(kinds[t] for t in e["AddedActiveSkillTypes"]))
        supports[e["Id"]] = b

    rows = {r["Id"]: r for r in tables["GameConstants"]}
    absent = [g for g in GAME if g not in rows]
    if absent:
        raise ValueError(f"GameConstants rows not in the client: {absent}")
    game = {g: rows[g]["Value"] / rows[g]["Divisor"] for g in GAME}
    # Mines: the search the snapshot records for "no player mine skill".
    mine_stats = sorted(s for s in stats if re.search(r"(^|_)mines?(_|$)", s))
    mine_types = sorted(k for k in kinds if re.search(r"mine", k, re.I))
    mine_effects = sorted(e["Id"] for e in effects if re.search(r"mine", e["Id"], re.I) and e["Id"].endswith("Player"))
    mines = {"player_effect_ids": mine_effects, "skill_types": mine_types, "stat_ids": len(mine_stats),
             "active_skill_rows_with_a_mine_entry": sum(1 for a in actives if a["SkillMine"] not in (None, 8)),
             "constants": [k for k in rows if re.search(r"mine", k, re.I)]}
    return {"schema": SCHEMA, "deployers": deployers, "supports": supports, "game": game, "mines": mines,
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
