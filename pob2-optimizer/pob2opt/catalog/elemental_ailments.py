"""Elemental ailment rules read from the client: shock, chill, freeze, electrocute (#344).

What the client holds, and where:
* GameConstants: `ShockChanceMultiplier` 25 (1 percent per 4 percent of the Ailment Threshold), `BaseShockMagnitude` 20,
  `ChillEffectMultiplier` 100, `ChillMaxEffect` 50, durations (`BaseShockDuration` 8, `BaseChillDuration` 8, `FreezeDuration` 4,
  `ElectrocuteDuration` 5000 milliseconds; the player values for the first three), `FreezeDamageScale` 2.1,
  `ElectrocuteDamageScale` 1.7, `DrenchedShockChanceMultiplier` 50, `DrenchedFreezeBuildupMultiplier` 25,
  `ElectrifiedImpaleAOEMoreElectrocutionBuildup` 800, `FreezeModifierDuration` 14 s and `ElectrocuteModifierDuration` 15 s
  (read, their use is not stated), `AilmentChanceExponent` 1;
* KeywordPopups: Shock, Chill, Freeze, Electrocute, Frozen, Drenched, PrimedFreeze, PrimedElectrocution, AilmentThreshold,
  AilmentApplication, ElectrifiedImpale. Their numbers are parsed and must equal the constants (a mismatch refuses the snapshot);
* BuffDefinitions: the rows `shocked`, `chilled`, `frozen`, `additional_shock`, `additional_chill`, `electrocuted_enemy_damage_taken`
  (granted stats and merge mode as numbers);
* DefaultMonsterStats: `AilmentThreshold` (divides shock chance and chill) and `PoiseThreshold` (divides the freeze and electrocute
  buildup) per monster level;
* the stat ids this model reads. Each must exist in the Stats table; the English text of `stat_descriptions.csd` is kept.
What the client does not hold in a readable form: a reader of the constants in the game executable outside the loader (searched),
the freeze and electrocute buildup decay, the effect of a second Shock or Chill, a maximum shock magnitude. See
docs/specs/elemental-ailments.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from .charge_sources import wording

SCHEMA = "catalog.elemental_ailments/1"
CSD = "Data/StatDescriptions/stat_descriptions.csd"
CONSTANTS = ("ShockChanceMultiplier", "MiscAilmentChanceMultiplier", "AilmentChanceExponent", "BaseShockMagnitude",
             "ChillEffectMultiplier", "ChillMaxEffect", "DrenchedShockChanceMultiplier", "DrenchedFreezeBuildupMultiplier",
             "BaseChillDuration", "BaseChillDurationPlayer", "BaseShockDuration", "BaseShockDurationPlayer", "FreezeDuration",
             "FreezeDurationPlayer", "FreezeDamageScale", "FreezeDamageScalePlayer", "FreezeThresholdModifier",
             "FreezeModifierDuration", "ElectrocuteDuration", "ElectrocuteDurationPlayer", "ElectrocuteDamageScale",
             "ElectrocuteThresholdModifier", "ElectrocuteModifierDuration", "ElectrifiedImpaleAOEMoreElectrocutionBuildup")
POPUPS = ("Shock", "Chill", "Freeze", "Electrocute", "Frozen", "Drenched", "PrimedFreeze", "PrimedElectrocution",
          "AilmentThreshold", "AilmentApplication", "ElectrifiedImpale", "Debuff", "Slow", "Consume", "Jolt")
BUFFS = ("shocked", "chilled", "frozen", "additional_shock", "additional_chill", "electrocuted_enemy_damage_taken")
TABLES = (("GameConstants", ("Id", "Value", "Divisor")),
          ("KeywordPopups", ("Id", "Term", "Definition")),
          ("BuffDefinitions", ("Id", "Description", "MergeMode", "BuffLimit", "Stats", "Stats2", "ConditionStats")),
          ("DefaultMonsterStats", ("DisplayLevel", "AilmentThreshold", "PoiseThreshold")),
          ("Stats", ("Id",)))

# Engine vocabulary: what each client stat id means to the model. Roles:
#   chance_base (flat shock chance added before the increases), chance_inc (increased chance to inflict ailments; by the client's
#   Ailment Application popup it also raises freeze and electrocute buildup), always (the ailment always applies),
#   effect_inc (increased magnitude of the named ailments), min_effect (a floor on the magnitude), duration_inc,
#   buildup_inc (increased buildup), buildup_more (more buildup, a final multiplier), can (a damage type that contributes),
#   enable (electrocute buildup is allowed from the damage), taken (increased damage taken by electrocuted enemies),
#   cond_buildup (increased freeze buildup while the target is chilled).
_E = ("shock", "chill")
VOCAB = {
    "base_chance_to_shock_%": ("chance_base", "shock"),
    "shock_chance_+%": ("chance_inc", ("shock",)),
    "ailment_chance_+%": ("chance_inc", ("shock", "freeze", "electrocute")),
    "elemental_ailment_chance_+%": ("chance_inc", ("shock", "freeze", "electrocute")),
    "always_shock": ("always", "shock"),
    "shock_effect_+%": ("effect_inc", ("shock",)),
    "lightning_ailment_effect_+%": ("effect_inc", ("shock",)),
    "chill_effect_+%": ("effect_inc", ("chill",)),
    "cold_ailment_effect_+%": ("effect_inc", ("chill",)),
    "non_damaging_ailment_effect_+%": ("effect_inc", _E),
    "elemental_ailment_magnitude_+%": ("effect_inc", _E),
    "shock_minimum_damage_taken_increase_%": ("min_effect", "shock"),
    "chill_minimum_slow_%": ("min_effect", "chill"),
    "shock_duration_+%": ("duration_inc", ("shock",)),
    "chill_duration_+%": ("duration_inc", ("chill",)),
    "freeze_duration_+%": ("duration_inc", ("freeze",)),
    "electrocute_duration_+%": ("duration_inc", ("electrocute",)),
    "chill_and_freeze_duration_+%": ("duration_inc", ("chill", "freeze")),
    "ignite_shock_chill_duration_+%": ("duration_inc", ("shock", "chill")),
    "hit_damage_freeze_multiplier_+%": ("buildup_inc", ("freeze",)),
    "hit_damage_electrocute_multiplier_+%": ("buildup_inc", ("electrocute",)),
    "combined_hit_damage_freeze_multiplier_+%_final": ("buildup_more", ("freeze",)),
    "freeze_buildup_+%_if_chilled": ("cond_buildup", ("freeze",)),
    "all_damage_can_electrocute": ("enable", "all"),
    "base_lightning_damage_can_electrocute": ("enable", "lightning"),
    "electrocuted_enemy_damage_taken_+%": ("taken", "electrocute"),
    "all_damage_can_shock": ("can", ("shock", "all")),
    "fire_damage_can_shock": ("can", ("shock", "fire")),
    "cold_damage_can_shock": ("can", ("shock", "cold")),
    "physical_damage_can_shock": ("can", ("shock", "physical")),
    "chaos_damage_can_shock": ("can", ("shock", "chaos")),
    "elemental_damage_can_shock": ("can", ("shock", "elemental")),
    "all_damage_can_chill": ("can", ("chill", "all")),
    "physical_damage_can_chill": ("can", ("chill", "physical")),
    "fire_damage_can_chill": ("can", ("chill", "fire")),
    "lightning_damage_can_chill": ("can", ("chill", "lightning")),
    "chaos_damage_can_chill": ("can", ("chill", "chaos")),
    "all_damage_can_freeze": ("can", ("freeze", "all")),
    "physical_damage_can_freeze": ("can", ("freeze", "physical")),
    "fire_damage_can_freeze": ("can", ("freeze", "fire")),
    "lightning_damage_can_freeze": ("can", ("freeze", "lightning")),
    "chaos_damage_can_freeze": ("can", ("freeze", "chaos")),
    "elemental_damage_can_freeze": ("can", ("freeze", "elemental")),
}
# Stats the client names whose value or rule it does not state in a readable form. Read, reported as not modelled with the reason.
UNMODELLED = {
    "can_apply_additional_shock": "a second Shock: the client names the buff `additional_shock`, its value is in no readable table",
    "can_apply_additional_chill": "a second Chill: the buff `additional_chill` has its own slow stat, its value is in no readable table",
    "shock_maximum_magnitude_+": "no base maximum of Shock magnitude is stated by the client",
}
STATS = tuple(sorted(set(VOCAB) | set(UNMODELLED)))


def _nums(pattern, text, what, count=1):
    m = re.search(pattern, text, re.S)
    if not m:
        raise ValueError(f"popup text lacks {what}")
    return tuple(int(g) for g in m.groups()) if count > 1 else int(m.group(1))


def rules_from_text(popups):
    """The numbers the popups state."""
    sh, ch, fr, el = popups["Shock"], popups["Chill"], popups["Freeze"], popups["Electrocute"]
    out = {
        "shock_percent": _nums(r"take (\d+)% increased damage", sh, "shock magnitude"),
        "shock_percent_per_hit_share": _nums(r"1% chance to Shock for every (\d+)% of the target's", sh, "shock chance share"),
        "shock_duration_player": _nums(r"lasts (\d+) seconds on players", sh, "shock duration"),
        "shock_duration_other": _nums(r"or (\d+) seconds on non-players", sh, "shock duration"),
        "chill_duration_player": _nums(r"lasts (\d+) seconds on players", ch, "chill duration"),
        "chill_duration_other": _nums(r"or (\d+) seconds on non-players", ch, "chill duration"),
        "chill_minimum_percent": _nums(r"minimum of (\d+)%", ch, "chill minimum"),
        "chill_maximum_percent": _nums(r"default maximum of (\d+)%", ch, "chill maximum"),
        "freeze_duration_other": _nums(r"lasts (\d+) seconds on non-players", fr, "freeze duration"),
        "freeze_duration_player": _nums(r"and (\d+) seconds on players", fr, "freeze duration"),
        "freeze_extra_consumes_rare": _nums(r"(\d+) additional time from \[Rarity\|Rare\]", fr, "freeze consumes"),
        "freeze_extra_consumes_unique": _nums(r"(\d+) additional times from \[Rarity\|Unique\]", fr, "freeze consumes"),
        "electrocute_duration": _nums(r"lasts (\d+) seconds by default", el, "electrocute duration"),
        "electrocute_extra_consumes_rare": _nums(r"(\d+) additional time from \[Rarity\|Rare\]", el, "electrocute consumes"),
        "electrocute_extra_consumes_unique": _nums(r"(\d+) additional times from \[Rarity\|Unique\]", el, "electrocute consumes"),
        "drenched_shock_more_percent": _nums(r"have (\d+)% more chance to", popups["Drenched"], "drenched shock"),
        "drenched_freeze_more_percent": _nums(r"and (\d+)% more \[Freeze\] buildup", popups["Drenched"], "drenched freeze"),
        "electrified_explosion_percent": _nums(r"equal to (\d+)% of the stored damage", popups["ElectrifiedImpale"],
                                               "explosion share"),
    }
    sl = popups["Slow"]
    out.update({
        "slow_less_magic_percent": _nums(r"(\d+)% less Slow effect on Magic", sl, "slow magic"),
        "slow_less_rare_percent": _nums(r"(\d+)% less Slow effect on Rare", sl, "slow rare"),
        "slow_less_unique_percent": _nums(r"(\d+)% less Slow effect on Unique", sl, "slow unique"),
        "slow_less_per_extra_player_percent": _nums(r"have (\d+)% less effect on all monsters for each player", sl, "slow players"),
        "slow_floor_percent_of_base_speed": _nums(r"below (\d+)% of their base speed", sl, "slow floor"),
        "consume_immunity_s": _nums(r"immune to that \[Debuff\] for (\d+) second", popups["Consume"], "consume immunity"),
        "jolt_lightning_taken_percent": _nums(r"by the target by (\d+)%", popups["Jolt"], "jolt"),
    })
    prime = {}
    for key in ("PrimedFreeze", "PrimedElectrocution"):
        prime[key] = _nums(r"at least (\d+)% .*? Primed at (\d+)% buildup, Rare at (\d+)%, and Unique at (\d+)%", popups[key],
                           key, 4)
    out["primed_percent"] = {k: list(v) for k, v in prime.items()}
    if not ("Unless otherwise stated" in popups["Debuff"] and "strongest effect applies" in popups["Debuff"]):
        raise ValueError("the Debuff popup no longer states the strongest-only default")
    return out


def build(constants, popups, buffs, thresholds, poise, stat_ids, csd_text, merge_modes=None):
    """The snapshot body (pure; `capture` reads the tables). constants: {id: (value, divisor)}."""
    known = set(stat_ids)
    missing = [s for s in STATS if s not in known]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    for name in CONSTANTS:
        if name not in constants:
            raise ValueError(f"GameConstants lacks {name}")
    r = rules_from_text(popups)
    c = {k: (constants[k][0] // constants[k][1] if constants[k][0] % constants[k][1] == 0 else constants[k][0] / constants[k][1])
         for k in constants}
    # ElectrocuteDuration is stored in milliseconds with divisor 1 (FreezeDuration is 4000 with divisor 1000).
    if c["ElectrocuteDuration"] % 1000:
        raise ValueError("ElectrocuteDuration is not whole seconds in milliseconds")
    checks = (("shock_percent", c["BaseShockMagnitude"]), ("shock_duration_player", c["BaseShockDurationPlayer"]),
              ("shock_duration_other", c["BaseShockDuration"]), ("chill_duration_player", c["BaseChillDurationPlayer"]),
              ("chill_duration_other", c["BaseChillDuration"]), ("chill_maximum_percent", c["ChillMaxEffect"]),
              ("freeze_duration_other", c["FreezeDuration"]), ("freeze_duration_player", c["FreezeDurationPlayer"]),
              ("electrocute_duration", c["ElectrocuteDuration"] // 1000),
              ("drenched_shock_more_percent", c["DrenchedShockChanceMultiplier"]),
              ("drenched_freeze_more_percent", c["DrenchedFreezeBuildupMultiplier"]))
    for key, value in checks:
        if r[key] != value:
            raise ValueError(f"{key} in the popup differs from the constant")
    if r["shock_percent_per_hit_share"] * c["ShockChanceMultiplier"] != 100:
        raise ValueError("the shock chance share differs from ShockChanceMultiplier")
    if r["chill_minimum_percent"] > r["chill_maximum_percent"]:
        raise ValueError("chill minimum above maximum")
    if not (len(thresholds) == len(poise) and len(thresholds)):
        raise ValueError("monster threshold tables differ in length")
    return {"schema": SCHEMA, "constants": {k: c[k] for k in sorted(c)}, "rules": r,
            "popups": {k: popups[k] for k in sorted(popups)}, "buffs": buffs,
            "ailment_threshold": thresholds, "poise_threshold": poise,
            "stats": {s: {"wording": wording(csd_text, s)} for s in STATS},
            "merge_modes": merge_modes or {}}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (CSD,), TABLES)
    if raw["contents"].get(CSD) is None:
        raise ValueError(f"{CSD} not found in the client")
    t = raw["tables"]
    constants = {x["Id"]: (x["Value"], x["Divisor"]) for x in t["GameConstants"] if x["Id"] in CONSTANTS}
    popups = {x["Id"]: x["Definition"] for x in t["KeywordPopups"] if x["Id"] in POPUPS}
    for name in POPUPS:
        if name not in popups:
            raise ValueError(f"KeywordPopups lacks {name}")
    ids = [x["Id"] for x in t["Stats"]]
    buffs = {}
    for x in t["BuffDefinitions"]:
        if x["Id"] in BUFFS:
            buffs[x["Id"]] = {"merge_mode": x["MergeMode"], "buff_limit": x["BuffLimit"], "description": x["Description"],
                              "stats": [ids[i] for i in x["Stats"]], "count_stats": [ids[i] for i in x["Stats2"]],
                              "condition_stats": [ids[i] for i in x["ConditionStats"]]}
    if sorted(buffs) != sorted(BUFFS):
        raise ValueError("BuffDefinitions lacks one of " + ", ".join(BUFFS))
    levels = [(int(x["DisplayLevel"]), x["AilmentThreshold"], x["PoiseThreshold"]) for x in t["DefaultMonsterStats"]]
    if [lv for lv, _, _ in levels] != list(range(1, len(levels) + 1)):
        raise ValueError("DefaultMonsterStats: levels are not 1..n")
    body = build(constants, popups, buffs, [a for _, a, _ in levels], [p for _, _, p in levels], ids, raw["contents"][CSD])
    return {**body, "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                                "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("rules"), dict)):
        raise ValueError("invalid or stale elemental ailments snapshot")
    return snapshot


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
        args.out.write_text(json.dumps(snap, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(snap["sources"]["steam_build"], len(snap["stats"]), content_hash(snap))


if __name__ == "__main__":
    main()
