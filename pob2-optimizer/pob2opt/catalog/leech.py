"""Leech, recovery on hit and on kill, and regeneration read from the client (#354).

What the client holds, and where:
* KeywordPopups `LifeLeech`, `ManaLeech`, `EnergyShieldLeech`, `Leech`: leech recovers a percentage of the damage a Hit dealt over
  one second, a hit above 40,000 total damage counts as 40,000 with the type ratios kept, monsters have a Leech Resistance that
  grows with level, only one instance of a resource's leech recovers at a time, and that leech is removed when the pool is full.
  The numbers are parsed from the text and must equal GameConstants `EffectiveMaxDamageForLeech`;
* KeywordPopups `ESRecharge`, `FasterESRechargeStart`, `ESRechargeRate`, `Recoup`;
* GameConstants `EffectiveMaxDamageForLeech`, `BaseShieldRegenCooldownTimeMs`, the Life leech of a vampiric strike; Character.ot
  `character_inherent_mana_regeneration_rate_per_minute_%` and `energy_shield_recharge_rate_per_minute_%` (percent of the maximum per
  minute). The ESRecharge popup ("12.5% per second after a base delay of 4 seconds") must equal them;
* DefaultMonsterStats `LeechResistance` and `RareUniqueLeechResistance` per monster level (permyriad);
* the stat ids the model reads (each must exist in the Stats table; the English text of `stat_descriptions.csd` is kept).
What the client does not hold in a readable form: a maximum leech rate (no constant, no stat; searched in the data dump and the
executable), the rule for a second hit while an instance runs, how the monster Leech Resistance is applied to the amount. `LeechResistance` and
`RareUniqueLeechResistance` are equal at every level; which monsters use which column is unverified. See
docs/specs/leech.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from .charge_sources import wording
from .client_constants import CHARACTER, ES_RECHARGE_STAT, parse_ot

SCHEMA = "catalog.leech/2"
SCHEMAS = ("catalog.leech/1", SCHEMA)  # /1 has no vampiric constant: a vampiric strike is then refused
CSD = "Data/StatDescriptions/stat_descriptions.csd"
MANA_REGEN_STAT = "character_inherent_mana_regeneration_rate_per_minute_%"
VAMPIRIC = "VampiricStrikePhysicalAttackDamageLeechedAsLifePermyriad"
CONSTANTS = ("EffectiveMaxDamageForLeech", "BaseShieldRegenCooldownTimeMs", VAMPIRIC)
POPUPS = ("Leech", "LifeLeech", "ManaLeech", "EnergyShieldLeech", "ESRecharge", "Recoup", "VaalPact")
TABLES = (("GameConstants", ("Id", "Value", "Divisor")),
          ("KeywordPopups", ("Id", "Term", "Definition")),
          ("DefaultMonsterStats", ("DisplayLevel", "LeechResistance", "RareUniqueLeechResistance")),
          ("Stats", ("Id",)))

# Engine vocabulary: what each client stat id means to the model. Roles:
#   amount: leech of a share (permyriad, 100 = 1%) of the damage dealt, (resource, types, scope, local) with scope attack or spell;
#   any: Life leech of a share of every damage type of an attack; it replaces the share "also" gives to elemental damage (combat.leech);
#   per_rage: physical leech per point of Rage the build holds (`combat.leech.Scenario.rage`);
#   amount_inc, rate_inc: increased amount and speed of a resource's leech ("all" for every resource);
#   also, instead: damage types a resource's physical leech also reads, or reads instead of physical;
#   instant: share of the leech that is instant (percent), instant_hand (the weapon's hits), instant_crit (critical hits);
#   cannot: no leech of that resource; convert: life leech becomes energy shield leech;
#   hit: flat recovery per landed hit (resource, scope, local); kill: flat recovery per kill; kill_pct: percent of the maximum per kill;
#   kill_level: flat recovery per kill per character level;
#   vaal_pact: the keystone (its client text: more Life leech amount, slower Life leech, no Life recovery but leech);
#   regen_*: regeneration (see combat.leech).
_P = ("physical",)
_ALL = ("physical", "fire", "cold", "lightning", "chaos")
_EL = ("fire", "cold", "lightning")
VOCAB = {
    "base_life_leech_from_physical_attack_damage_permyriad": ("amount", "life", _P, "attack", False),
    "local_life_leech_from_physical_damage_permyriad": ("amount", "life", _P, "attack", True),
    "base_life_leech_from_any_attack_damage_permyriad": ("any", "life", _ALL, "attack", False),
    "life_leech_from_physical_attack_damage_permyriad_per_rage": ("per_rage", "life", _P, "attack", False),
    "base_life_leech_from_all_spell_damage_permyriad": ("amount", "life", _ALL, "spell", False),
    "base_mana_leech_from_physical_attack_damage_permyriad": ("amount", "mana", _P, "attack", False),
    "local_mana_leech_from_physical_damage_permyriad": ("amount", "mana", _P, "attack", True),
    "base_leech_amount_+%": ("amount_inc", "all"),
    "base_life_leech_amount_+%": ("amount_inc", "life"),
    "base_mana_leech_amount_+%": ("amount_inc", "mana"),
    "base_life_leech_rate_+%": ("rate_inc", "life"),
    "base_mana_leech_rate_+%": ("rate_inc", "mana"),
    "base_energy_shield_leech_rate_+%": ("rate_inc", "energy_shield"),
    "leech_rate_+%": ("rate_inc", "all"),
    "life_leech_also_recovers_based_on_fire_damage": ("also", "life", ("fire",)),
    "life_leech_also_recovers_based_on_cold_damage": ("also", "life", ("cold",)),
    "life_leech_also_recovers_based_on_lightning_damage": ("also", "life", ("lightning",)),
    "life_leech_also_recovers_based_on_elemental_damage_types": ("also", "life", _EL),
    "mana_leech_also_recovers_based_on_lightning_damage": ("also", "mana", ("lightning",)),
    "mana_leech_also_recovers_based_on_other_damage_types": ("also", "mana", (*_EL, "chaos")),
    "mana_leech_from_elemental_instead": ("instead", "mana", _EL),
    "life_leech_recovers_based_on_your_chaos_damage_instead_of_physical_damage": ("instead", "life", ("chaos",)),
    "leech_%_is_instant": ("instant", "all"),
    "local_life_leech_is_instant": ("instant_hand", "life"),
    "base_leech_is_instant_on_critical": ("instant_crit", "all"),
    "base_cannot_leech_mana": ("cannot", "mana"),
    "cannot_leech_or_regenerate_mana": ("cannot", "mana"),
    "base_cannot_leech": ("cannot", "all"),
    "convert_all_life_leech_to_energy_shield_leech": ("convert", "life", "energy_shield"),
    "base_life_gain_per_target": ("hit", "life", "attack", False),
    "local_life_gain_per_target": ("hit", "life", "attack", True),
    "mana_gain_per_target": ("hit", "mana", "attack", False),
    "local_mana_gain_per_target": ("hit", "mana", "attack", True),
    "local_life_and_mana_gain_per_target": ("hit", ("life", "mana"), "attack", True),
    "base_life_gained_on_spell_hit": ("hit", "life", "spell", False),
    "base_life_gained_on_enemy_death": ("kill", "life"),
    "base_mana_gained_on_enemy_death": ("kill", "mana"),
    "base_energy_shield_gained_on_enemy_death": ("kill", "energy_shield"),
    "life_gained_on_enemy_death_per_level": ("kill_level", "life"),
    "mana_gained_on_enemy_death_per_level": ("kill_level", "mana"),
    "energy_shield_gained_on_enemy_death_per_level": ("kill_level", "energy_shield"),
    "recover_%_maximum_life_on_kill": ("kill_pct", "life"),
    "recover_%_maximum_mana_on_kill": ("kill_pct", "mana"),
    "maximum_mana_%_gained_on_kill": ("kill_pct", "mana"),
    "recover_energy_shield_%_on_kill": ("kill_pct", "energy_shield"),
    # regeneration and recovery
    "base_life_regeneration_rate_per_minute": ("regen_flat", "life"),
    "life_regeneration_rate_per_minute_%": ("regen_percent", "life"),
    "base_mana_regeneration_rate_per_minute": ("regen_flat", "mana"),
    "life_regeneration_rate_+%": ("regen_inc", ("life",)),
    "life_recovery_rate_+%": ("recovery_inc", ("life",)),
    "mana_regeneration_rate_+%": ("regen_inc", ("mana",)),
    "mana_recovery_rate_+%": ("recovery_inc", ("mana",)),
    "life_and_mana_regeneration_rate_+%": ("regen_inc", ("life", "mana")),
    "energy_shield_recharge_rate_+%": ("recharge_inc", ("energy_shield",)),
    "energy_shield_recovery_rate_+%": ("recovery_inc", ("energy_shield",)),
    "energy_shield_delay_-%": ("delay_faster",),
    "energy_shield_recharge_starts_X_ms_sooner": ("delay_sooner",),
    "no_life_regeneration": ("no_regen", "life"),
    "keystone_vaal_pact": ("vaal_pact",),
    "no_mana_regeneration": ("no_regen", "mana"),
}
# Stats the client names whose rule it does not state in a readable form, or that need a state nothing here evaluates.
UNMODELLED = {
    "life_leech_can_overcap_life": "Life Leech overflowing maximum Life: no overflow pool is modelled",
    "life_leech_excess_goes_to_energy_shield": "excess leech goes to Energy Shield: the pool-full split is not modelled",
    "energy_shield_recharge_delay_override_ms": "a recharge delay override is not read",
}
STATS = tuple(sorted(set(VOCAB) | set(UNMODELLED)))
RESOURCES = ("life", "mana", "energy_shield")


def _grab(pattern, text, what):
    m = re.search(pattern, text, re.S)
    if not m:
        raise ValueError(f"popup text lacks {what}")
    return m


def rules_from_text(popups):
    """The numbers and rules the popups state."""
    leech = popups["LifeLeech"]
    duration = {"one": 1, "two": 2, "three": 3}.get(_grab(r"over a period of (\w+) second", leech, "leech duration").group(1))
    if duration is None:
        raise ValueError("leech duration is not a small whole number of seconds")
    cap = int(_grab(r"more than ([\d,]+) total damage", leech, "damage cap").group(1).replace(",", ""))
    for key in ("ManaLeech", "EnergyShieldLeech"):
        t = popups[key]
        if "over a period of one second" not in t or "single instance" not in t or "is removed when" not in t:
            raise ValueError(f"{key} popup no longer states the one-second, single-instance and removal rules")
        if int(_grab(r"more than ([\d,]+) total damage", t, "damage cap").group(1).replace(",", "")) != cap:
            raise ValueError(f"{key} damage cap differs from LifeLeech")
    if "single instance" not in leech or "is removed when" not in leech or "Leech Resistance" not in leech:
        raise ValueError("the LifeLeech popup no longer states the instance, removal and resistance rules")
    es = _grab(r"rate of ([\d.]+)% per second after a base delay of (\d+) seconds", popups["ESRecharge"], "recharge")
    vp = popups["VaalPact"]
    more = int(_grab(r"(\d+)% more amount of Life", vp, "Vaal Pact amount").group(1))
    slower = int(_grab(r"Leech Life\] (\d+)% less quickly", vp, "Vaal Pact speed").group(1))
    if "Cannot Recover Life other than from" not in vp or "not removed when" not in vp:
        raise ValueError("the VaalPact popup no longer states its recovery and removal rules")
    return {"vaal_pact_more_amount_percent": more, "vaal_pact_slower_percent": slower, "leech_duration_s": duration, "leech_damage_cap": cap, "es_recharge_percent_per_s": float(es.group(1)),
            "es_recharge_delay_s": int(es.group(2)), "single_instance": True, "removed_when_full": True}


def build(constants, popups, character, resistance, rare_resistance, stat_ids, csd_text):
    """The snapshot body (pure; `capture` reads the tables). constants: {id: (value, divisor)}."""
    known = set(stat_ids)
    missing = [s for s in STATS if s not in known]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    for name in CONSTANTS:
        if name not in constants:
            raise ValueError(f"GameConstants lacks {name}")
        if constants[name][1] != 1:
            raise ValueError(f"GameConstants {name} has a divisor")
    r = rules_from_text(popups)
    cap, delay = constants["EffectiveMaxDamageForLeech"][0], constants["BaseShieldRegenCooldownTimeMs"][0]
    if r["leech_damage_cap"] != cap:
        raise ValueError("the leech damage cap in the popup differs from EffectiveMaxDamageForLeech")
    if r["es_recharge_delay_s"] * 1000 != delay:
        raise ValueError("the recharge delay in the popup differs from BaseShieldRegenCooldownTimeMs")
    if character.get(ES_RECHARGE_STAT) is None or character.get(MANA_REGEN_STAT) is None:
        raise ValueError("Character.ot lacks the recharge or the mana regeneration rate")
    if abs(character[ES_RECHARGE_STAT] / 60 - r["es_recharge_percent_per_s"]) > 1e-9:
        raise ValueError("the recharge rate in the popup differs from Character.ot")
    if not (len(resistance) == len(rare_resistance) and resistance):
        raise ValueError("monster leech resistance tables differ in length")
    return {"schema": SCHEMA, "constants": {k: constants[k][0] for k in sorted(constants)}, "rules": r,
            "regen": {"mana_per_minute_percent": character[MANA_REGEN_STAT], "es_recharge_per_minute_percent": character[ES_RECHARGE_STAT],
                      "es_recharge_delay_ms": delay},
            "popups": {k: popups[k] for k in sorted(popups)},
            "leech_resistance": resistance, "leech_resistance_rare_unique": rare_resistance,
            "stats": {s: {"wording": wording(csd_text, s)} for s in STATS}}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (CSD, CHARACTER), TABLES)
    for path in (CSD, CHARACTER):
        if raw["contents"].get(path) is None:
            raise ValueError(f"{path} not found in the client")
    t = raw["tables"]
    constants = {x["Id"]: (x["Value"], x["Divisor"]) for x in t["GameConstants"] if x["Id"] in CONSTANTS}
    popups = {x["Id"]: x["Definition"] for x in t["KeywordPopups"] if x["Id"] in POPUPS}
    for name in POPUPS:
        if name not in popups:
            raise ValueError(f"KeywordPopups lacks {name}")
    levels = [(int(x["DisplayLevel"]), x["LeechResistance"], x["RareUniqueLeechResistance"]) for x in t["DefaultMonsterStats"]]
    if [lv for lv, _, _ in levels] != list(range(1, len(levels) + 1)):
        raise ValueError("DefaultMonsterStats: levels are not 1..n")
    character = parse_ot(raw["contents"][CHARACTER], CHARACTER)["stats"]
    body = build(constants, popups, character, [a for _, a, _ in levels], [b for _, _, b in levels],
                 [x["Id"] for x in t["Stats"]], raw["contents"][CSD])
    return {**body, "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                                "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") not in SCHEMAS or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("rules"), dict)):
        raise ValueError("invalid or stale leech snapshot")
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
