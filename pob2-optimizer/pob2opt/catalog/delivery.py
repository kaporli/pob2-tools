"""Skill delivery rules read from the client (#361): projectile count, pierce, chain, fork and the shotgun rule.

What the client holds, and where:
* KeywordPopups `Projectile`: "only one Projectile in the group can hit each target unless otherwise specified";
  `Surpassing`: a chance over 100% occurs once per 100% and rolls the rest; `Fork`: a projectile splits into two the first time
  it collides; `Chain`: Split, Pierce and Fork take priority over Chain, 6 m for projectiles, a target is not chained to twice;
  `Pierce`, `Split`, `Return`: recorded as found.
* `Data/StatDescriptions/stat_descriptions.csd`: the English wording of each mod and passive stat in `VOCAB`. The role of a stat
  comes from its wording; a wording that no longer matches refuses the capture.
* GrantedEffects -> GrantedEffectStatSets (ImplicitStats, ConstantStats): the skill flags in `SKILL_FLAGS` per effect and part
  (part 1 the primary stat set, then `AdditionalStatSets` in order, as `catalog.skill_geometry` numbers them). `projectiles_can_shotgun` is the "unless otherwise specified" of the Projectile popup (CharacterPanelStats `Shotgun`).
* The executable (static analysis, docs/specs/delivery-model.md): the derived stats that read the stats here, by registration RVA.
Skill counts, radii and support counts come from `catalog.skill_geometry/4`, not from here.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash


def unlink(text):
    """The text with the keyword links resolved: "[Pierce|Piercing]" reads "Piercing", "[Chain]" reads "Chain"."""
    return re.sub(r"\[([^\]|]*)\]", r"\1", re.sub(r"\[[^\]|]*\|([^\]]*)\]", r"\1", text))


def wording(csd_text, stat):
    """First English line of the description block that lists `stat` (alone or with other stats), links resolved; "" when none."""
    text = csd_text.replace("\r", "")
    m = re.search(r"^\t\d+ (?:\S+ )*" + re.escape(stat) + r"$", text, re.M)
    if not m:
        return ""
    found = re.search(r'\n\t\t[^\n"]*"([^"]*)"', text[m.end():m.end() + 900])
    return unlink(found.group(1)) if found else ""


SCHEMA = "catalog.delivery/1"
CSD = "Data/StatDescriptions/stat_descriptions.csd"
POPUPS = ("Projectile", "Surpassing", "Chain", "Pierce", "Fork", "Split", "Return")
TABLES = (("Stats", ("Id",)), ("KeywordPopups", ("Id", "Term", "Definition")),
          ("GrantedEffects", ("Id", "StatSet", "AdditionalStatSets")),
          ("GrantedEffectStatSets", ("ImplicitStats", "ConstantStats", "ConstantStatsValues")))

# Roles: projectiles (added), projectiles_surpass (Surpassing chance of one more), projectiles_two_chance (chance of two more),
# pierce (added targets), pierce_surpass (Surpassing chance to pierce a target), always_pierce, chains (added), chain_chance
# (chance of one more chain), fork (projectiles fork), forks (additional forks), fork_chance, fork_extra_chance (chance of an
# additional projectile when forking), area_inc (increased area of effect). Scope: the skill types (ActiveSkillType ids) a skill needs for the stat to apply. The
# wording pattern is matched against the client's English text; it decides the role.
VOCAB = {
    "number_of_additional_projectiles": ("projectiles", (), r"^Skills fire an additional Projectile$"),
    "attacks_number_of_additional_projectiles": ("projectiles", ("Attack",), r"^Attacks fire an additional Projectile"),
    "spells_number_of_additional_projectiles": ("projectiles", ("Spell",), r"^Spells fire an additional Projectile"),
    "number_of_additional_arrows": ("projectiles", ("Attack", "Bow"), r"^Bow Attacks fire an additional Arrow"),
    "grenade_skill_number_of_additional_projectiles": ("projectiles", ("Grenade",), r"^Grenade Skills Fire an additional Projectile"),
    "melee_attacks_number_of_additional_projectiles": ("projectiles", ("Attack", "Melee"), r"^Melee Attacks fire an additional Projectile"),
    "chance_to_fire_1_additional_projectile_%_with_rollover": ("projectiles_surpass", (), r"^\{0:\+d\}% Surpassing chance to fire an additional Projectile$"),
    "chance_to_fire_1_additional_projectile_%_with_rollover_with_bow_attacks": ("projectiles_surpass", ("Attack", "Bow"), r"^Bow Attacks have \{0:\+d\}% Surpassing chance to fire an additional Projectile$"),
    "spell_skills_fire_2_additional_projectiles_final_chance_%": ("projectiles_two_chance", ("Spell",), r"^\{0\}% chance for Spell Skills to fire 2 additional Projectiles$"),
    "projectile_base_number_of_targets_to_pierce": ("pierce", (), r"Pierce (an additional Target|\{0\} additional Targets?)"),
    "arrow_base_number_of_targets_to_pierce": ("pierce", ("Bow",), r"^Arrows Pierce (an additional Target|\{0\} additional Targets)"),
    "base_chance_to_pierce_%": ("pierce_surpass", (), r"\{0:\+d\}% Surpassing chance to Pierce a(n Enemy| target)"),
    "base_arrows_always_pierce": ("always_pierce", ("Bow",), r"^Arrows Pierce all Targets$"),
    "number_of_chains": ("chains", (), r"Chain \{0:\+d\} times|Chain an additional time"),
    "attacks_num_of_additional_chains": ("chains", ("Attack",), r"^Attacks Chain an additional time"),
    "lightning_skill_additional_chains": ("chains", ("Lightning",), r"^Lightning Skills Chain (\{0:\+d\} times|an additional time)"),
    "number_of_additional_chains_for_spell_projectiles": ("chains", ("Spell",), r"^Projectiles from Spells Chain (\+\{0\} times|an additional time)"),
    "base_additional_chain_chance_%": ("chain_chance", (), r"^Projectiles have \{0\}% additional chance to Chain$"),
    "lightning_skill_additional_chain_chance_%": ("chain_chance", ("Lightning",), r"^\{0\}% chance for Lightning Skills to Chain an additional time$"),
    "attack_projectiles_fork": ("fork", ("Attack",), r"^Projectiles from Attacks Fork$"),
    "projectiles_from_spells_fork": ("fork", ("Spell",), r"^Projectiles from Spells Fork$"),
    "arrows_fork": ("fork", ("Bow",), r"^Arrows Fork$"),
    "attack_projectiles_fork_additional_times": ("forks", ("Attack",), r"^Projectiles from Attacks Fork an additional time"),
    "projectile_chance_to_fork_%": ("fork_chance", (), r"^Projectiles have \{0\}% chance to Fork$"),
    "chance_to_fork_extra_projectile_%": ("fork_extra_chance", (), r"\{0\}% chance for an additional Projectile when Forking$"),
    "base_skill_area_of_effect_+%": ("area_inc", (), r"^\{0\}% increased Area of Effect$"),
    "attack_area_of_effect_+%": ("area_inc", ("Attack",), r"^\{0\}% increased Area of Effect for Attacks$"),
    "spell_area_of_effect_+%": ("area_inc", ("Spell",), r"^Spell Skills have \{0\}% increased Area of Effect$"),
}
ROLES = ("projectiles", "projectiles_surpass", "projectiles_two_chance", "pierce", "pierce_surpass", "always_pierce", "chains",
         "chain_chance", "fork", "forks", "fork_chance", "fork_extra_chance", "area_inc")
# Skill stats read per effect and part. always_pierce: the skill's projectiles pierce every target. SHOTS: the skill fires its projectiles one after
# the other, and each needs a free use of its cooldown (0x1cf5410). The grenades have both.
SHOTS = ("projectiles_crossbow_barrage", "crossbow_barrage_uses_manual_cooldown_each_time")
SKILL_FLAGS = ("projectiles_can_shotgun", "always_pierce", *SHOTS)
# Skill types that gate the model: a projectile skill; one whose projectile count is not modified; one that cannot chain.
GATE_TYPES = ("Projectile", "ProjectilesNumberModifiersNotApplied", "CannotChain")

# Executable, Steam build 27491293 (static analysis; stats by Stats row + 1). Derived stats whose registration lists the stats
# read here: (registration RVA, calculating function RVA, stats read).
EXECUTABLE = {
    "virtual_chance_to_fire_1_additional_projectile_%_with_rollover": (
        "0xf5e40", "0x278e750", ("chance_to_fire_1_additional_projectile_%_with_rollover",
                                 "chance_to_fire_1_additional_projectile_%_with_rollover_with_bow_attacks")),
    "virtual_chance_to_fire_2_additional_projectiles_%": (
        "0xf5f40", "0x278e810", ("spell_skills_fire_2_additional_projectiles_final_chance_%",
                                 "projectile_attacks_%_chance_to_fire_2_additional_projectiles_while_moving")),
    "virtual_projectile_chance_to_fork_%": (
        "0x108a90", "0x27ca940", ("projectile_chance_to_fork_%", "projectiles_fork_chance_%_if_youve_dealt_melee_hit_recently")),
    "virtual_chance_to_fork_extra_projectile_%": (
        "0x126160", "0x2826750", ("chance_to_fork_extra_projectile_%", "chance_to_fork_extra_projectile_%_per_10_tribute")),
    "virtual_always_pierce": ("0x1018d0", "0x27b6800", ("always_pierce", "projectiles_pierce_while_phasing")),
    "unscaled_number_of_chains_for_projectiles_from_modifiers": (
        "0xf6b91", "0x2790750", ("intermediary_number_of_chains_from_modifiers", "number_of_additional_chains_for_spell_projectiles",
                                 "number_of_additional_chains_for_projectiles_while_phasing", "virtual_phase_through_objects",
                                 "arrow_chains_+", "skill_projectiles_are_arrows")),
}


def rules_from_text(popups):
    """The rules the popups state. Refuses a popup whose wording changed."""
    p = {k: v.replace("\r", "") for k, v in popups.items()}
    checks = {
        "one_hit_per_target": ("Projectile", "only one Projectile in the group can hit each target unless otherwise specified"),
        "surpassing": ("Surpassing", "will occur once for each 100% chance for that event you have, and then have a normal percentage "
                                     "chance for it to occur again based on the remaining value"),
        "fork_into_two": ("Fork", "split into two the first time they collide with an enemy"),
        "chain_after_pierce_and_fork": ("Chain", "[Pierce|Piercing] or [Fork|Forking] take priority over Chaining"),
        "chain_once_per_target": ("Chain", "Enemies cannot be targeted more than once in the same Chain"),
    }
    out = {}
    for key, (popup, text) in checks.items():
        if text not in p[popup]:
            raise ValueError(f"the {popup} popup does not state: {text}")
        out[key] = True
    m = re.search(r"aim at different targets within (\d+) metres", p["Split"])
    if not m:
        raise ValueError("the Split popup does not state its range")
    out["split_range_m"] = int(m.group(1))
    return out


def build(popups, stat_ids, csd_text, effects):
    """The snapshot body (pure). popups: {id: definition}; effects: {effect id: {part: [flag stat ids]}}."""
    known = set(stat_ids)
    missing = [s for s in (*VOCAB, *SKILL_FLAGS) if s not in known]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    stats = {}
    for stat, (role, scope, pattern) in VOCAB.items():
        text = wording(csd_text, stat)
        if not re.search(pattern, text):
            raise ValueError(f"{stat}: client wording {text!r} does not match its role {role}")
        stats[stat] = {"role": role, "scope": list(scope), "wording": text}
    return {"schema": SCHEMA, "rules": rules_from_text(popups), "popups": {k: popups[k] for k in sorted(popups)},
            "stats": stats, "skill_flags": {k: {p: sorted(f) for p, f in sorted(v.items())} for k, v in sorted(effects.items()) if v}}


def project_flags(tables):
    """{effect id: {part: [skill flag ids]}}: per stat set, an implicit stat, or a constant stat with a value other than 0."""
    ids = [r["Id"] for r in tables["Stats"]]
    sets = tables["GrantedEffectStatSets"]
    out = {}
    for effect in tables["GrantedEffects"]:
        refs = [effect["StatSet"]] + list(effect["AdditionalStatSets"] or ())
        parts = {}
        for k, ref in enumerate(refs, 1):
            if type(ref) is not int or not 0 <= ref < len(sets):
                continue
            row = sets[ref]
            found = {ids[s] for s in row["ImplicitStats"] or () if 0 <= s < len(ids) and ids[s] in SKILL_FLAGS}
            found |= {ids[s] for s, v in zip(row["ConstantStats"] or (), row["ConstantStatsValues"] or ())
                      if 0 <= s < len(ids) and ids[s] in SKILL_FLAGS and v}
            if found:
                parts[str(k)] = sorted(found)
        if parts:
            out[effect["Id"]] = parts
    return out


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (CSD,), TABLES)
    if raw["contents"].get(CSD) is None:
        raise ValueError(f"{CSD} not found in the client")
    t = raw["tables"]
    popups = {r["Id"]: r["Definition"] for r in t["KeywordPopups"] if r["Id"] in POPUPS}
    for name in POPUPS:
        if name not in popups:
            raise ValueError(f"KeywordPopups lacks {name}")
    body = build(popups, [r["Id"] for r in t["Stats"]], raw["contents"][CSD], project_flags(t))
    return {**body, "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                                "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("rules"), dict) or not isinstance(snapshot.get("stats"), dict)):
        raise ValueError("invalid or stale delivery snapshot")
    return snapshot


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snap, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(snap["sources"]["steam_build"], len(snap["stats"]), len(snap["skill_flags"]), content_hash(snap))


if __name__ == "__main__":
    main()
