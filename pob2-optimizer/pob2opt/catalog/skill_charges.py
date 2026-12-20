"""Charge-consuming skills read from the client (#298).

Per active skill with the `ConsumesCharges` skill type: its charge-consumption types (`SkillConsumes<X>ChargesOnUse`,
`RequiresCharges`, `GeneratesCharges`) and the constant stats of its primary stat set that word what the charges do. Only the
stats named in `STATS` are read, and `combat.charges` models only the skills whose rule it knows from them. `Character.ot`
supplies the base maximum of each charge type (`max_power_charges` and so on). The charge count assumed per use is not a client
value: the caller states it (`combat.charges.ChargeMethod`). See docs/specs/charge-skills.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.skill_charges/1"
CHARACTER = "Metadata/Characters/Character.ot"
CSD = "Data/StatDescriptions/skill_stat_descriptions.csd"
TYPE = "ConsumesCharges"
TYPES = ("SkillConsumesPowerChargesOnUse", "SkillConsumesFrenzyChargesOnUse", "SkillConsumesEnduranceChargesOnUse",
         "RequiresCharges", "GeneratesCharges", "CannotConsumeCharges")
FLICKERS = "flicker_strike_additional_flickers_from_power_charges"
REPEAT_SPEED = "flicker_strike_repeat_attack_speed_+%_final"
STATS = (FLICKERS, REPEAT_SPEED)
MAXIMA = ("max_power_charges", "max_frenzy_charges", "max_endurance_charges")
TABLES = (("Stats", ("Id",)), ("GrantedEffects", ("Id", "IsSupport", "StatSet", "ActiveSkill")),
          ("GrantedEffectStatSets", ("ConstantStats", "ConstantStatsValues")),
          ("ActiveSkillType", ("Id",)), ("ActiveSkills", ("Id", "ActiveSkillTypes")))


def maxima(ot_text):
    """{stat id: value} of the base charge maxima in Character.ot."""
    text = ot_text.replace("\r", "")
    out = {}
    for name in MAXIMA:
        found = re.findall(r"^\s*" + name + r"\s*=\s*(\d+)\s*$", text, re.M)
        if len(found) != 1:
            raise ValueError(f"{name} not found once in Character.ot")
        out[name] = int(found[0])
    return out


def wording(csd_text):
    """The client text of the two flicker stats, kept in the snapshot so the rule it models can be read there."""
    text = csd_text.replace("\r", "")
    at = text.find(FLICKERS)
    if at < 0:
        raise ValueError("flicker stat description not found")
    block = text[text.rfind("description", 0, at):text.find("\ndescription", at)].strip("\n")
    block = re.split(r"\n\s*lang ", block)[0]  # the default (English) text
    if REPEAT_SPEED not in block:
        raise ValueError("flicker stat description does not hold the repeat speed stat")
    return [line.strip() for line in block.splitlines() if line.strip()]


def project(tables):
    """{effect id: {"types": [...], "constants": {stat id: value}}} for every active skill with the ConsumesCharges type."""
    stat_ids = [r["Id"] for r in tables["Stats"]]
    wanted = {i: n for i, n in enumerate(stat_ids) if n in STATS}
    kinds = [r["Id"] for r in tables["ActiveSkillType"]]
    skills, sets = tables["ActiveSkills"], tables["GrantedEffectStatSets"]
    out, seen = {}, set()
    for effect in tables["GrantedEffects"]:
        eid = effect["Id"]
        if eid in seen:
            raise ValueError(f"duplicate GrantedEffects Id {eid}")
        seen.add(eid)
        ref = effect["ActiveSkill"]
        if effect["IsSupport"] or type(ref) is not int or not 0 <= ref < len(skills):
            continue
        refs = skills[ref]["ActiveSkillTypes"]
        if any(type(r) is not int or not 0 <= r < len(kinds) for r in refs):
            raise ValueError(f"{eid}: skill type reference out of range")
        types = {kinds[r] for r in refs}
        if TYPE not in types:
            continue
        const = {}
        if 0 <= effect["StatSet"] < len(sets):
            row = sets[effect["StatSet"]]
            const = {wanted[s]: v for s, v in zip(row["ConstantStats"], row["ConstantStatsValues"]) if s in wanted}
        out[eid] = {"types": sorted(types & set(TYPES)), "constants": const}
    return dict(sorted(out.items()))


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (CHARACTER, CSD), TABLES)
    for path in (CHARACTER, CSD):
        if raw["contents"].get(path) is None:
            raise ValueError(f"{path} not found in the client")
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            "character_maxima": maxima(raw["contents"][CHARACTER]),
            "flicker_wording": wording(raw["contents"][CSD]),
            "effects": project(raw["tables"])}


def load(snapshot, digest):
    """Validate a snapshot against `digest`."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("effects"), dict) or not isinstance(snapshot.get("character_maxima"), dict)):
        raise ValueError("invalid or stale skill charges snapshot")
    return snapshot


def capture_pinned(install, tools, digest):
    snapshot = capture(install, tools)
    if content_hash(snapshot) != digest:
        raise SystemExit("stale skill charges snapshot: " + content_hash(snapshot))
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
