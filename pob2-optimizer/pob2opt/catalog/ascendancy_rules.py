"""Client data the ascendancy and keystone rules need (#381): which nodes are Small Passives, the colour of support gems, which
augments are Idols, the damage spread of monsters and the numbers of the keyword texts.

Sources:
* Small Passives: KeywordPopups SmallPassive (not a Notable, a Keystone, an Ascendancy passive or one where an Attribute can be selected);
  PassiveSkills gives the kind of every node.
* Support colour: SkillGems.GemColour (1 red, 2 green, 3 blue: the attribute requirement columns of the same rows agree) of the gem
  whose GemEffects row grants the effect.
* Idols: SoulCores.Type = SoulCoreTypes Idol; every SoulCores row is an augment.
* Damage spread: the most common MonsterTypes.DamageSpread, in percent either side of the mean.
* Tailwind, ArcaneSurge, Jade, PainAttunement, InevitableCriticalHits, KeystoneWildsurgeIncantation, Adaptation: KeywordPopups texts.
Each parse must match once, else the capture refuses.
"""
from __future__ import annotations

from collections import Counter

from ..chayula.client import read_files
from ..domain.identity import content_hash
from .condition_keywords import _once, _text

SCHEMA = "catalog.ascendancy_rules/1"
TABLES = (("Stats", ("Id",)), ("KeywordPopups", ("Id", "Definition")),
          ("PassiveSkills", ("PassiveSkillGraphId", "IsKeystone", "IsNotable", "IsJustIcon", "IsJewelSocket", "Ascendancy", "IsAttribute", "Stats")),
          ("SkillGems", ("GemColour", "GemEffects", "StrengthRequirementPercent", "DexterityRequirementPercent", "IntelligenceRequirementPercent")),
          ("GemEffects", ("GrantedEffect",)), ("GrantedEffects", ("Id", "IsSupport")),
          ("SoulCores", ("BaseItemType", "Type")), ("SoulCoreTypes", ("Id",)), ("BaseItemTypes", ("Id",)),
          ("MonsterTypes", ("DamageSpread",)))
COLOURS = {1: ("red", "StrengthRequirementPercent"), 2: ("green", "DexterityRequirementPercent"), 3: ("blue", "IntelligenceRequirementPercent")}


def numbers(popups):
    """The numbers of the keyword texts."""
    tail = _once(_text(popups, "Tailwind"), r"(\d+)% increased movement speed, (\d+)% increased \[SkillSpeed\|Skill Speed\], (\d+)% increased "
                 r"\[Evasion\] Rating and prevents (\d+)% of Damage from .*? per stack\. Maximum (\d+) stacks\. .*?Lose all Tailwind stacks when \[Hit\]",
                 "Tailwind").groups()
    surge = _once(_text(popups, "ArcaneSurge"), r"grants (\d+)% increased Cast Speed and (\d+)% more Mana Regeneration Rate", "ArcaneSurge").groups()
    jade = _once(_text(popups, "Jade"), r"grants (\d+)% additional Physical Damage Reduction per stack\. Maximum of (\d+) Jade stacks", "Jade").groups()
    pain = _text(popups, "PainAttunement")
    adapt = _once(_text(popups, "Adaptation"), r"you can have (\d+) Adaptations at a time, and Adaptations do not have a duration", "Adaptation")
    fail = _once(_text(popups, "InevitableCriticalHits"), r"(\d+)% less \[CriticalDamageBonus\|Critical Damage Bonus\] for each time", "InevitableCriticalHits")
    wild = _once(_text(popups, "KeystoneWildsurgeIncantation"), r"^\[Storm\|Storm\] and \[Plant\|Plant\] \[Spell\|Spells\] deal (\d+)% more damage",
                 "KeystoneWildsurgeIncantation")
    for row, word in (("Lucky", "better"), ("Unlucky", "worse")):
        _once(_text(popups, row), rf"rolled twice and the {word} result used", row)
    return {"tailwind": dict(zip(("movement_speed", "skill_speed", "evasion", "deflect", "maximum"), map(int, tail))),
            "arcane_surge": {"cast_speed": int(surge[0]), "mana_regeneration": int(surge[1])},
            "jade": {"reduction": int(jade[0]), "maximum": int(jade[1])},
            "pain_attunement": {"damage": int(_once(pain, r"Deal (\d+)% more Damage for \d+ seconds when you are", "PainAttunement").group(1)),
                                "enemy_crit_bonus": int(_once(pain, r"Hits against you have (\d+)% more \[CriticalDamageBonus", "PainAttunement").group(1))},
            "adaptations": int(adapt.group(1)), "inevitable_less_per_roll": int(fail.group(1)), "wildsurge_damage": int(wild.group(1))}


def small_passives(nodes):
    """Graph ids of the Small Passives that hold a stat."""
    return sorted(n["PassiveSkillGraphId"] for n in nodes
                  if n["Stats"] and not (n["IsKeystone"] or n["IsNotable"] or n["IsJustIcon"] or n["IsJewelSocket"] or n["IsAttribute"])
                  and n["Ascendancy"] is None)


def support_colours(tables):
    """{support effect id: "red" | "green" | "blue"}. A gem of no single colour is left out."""
    out = {}
    for gem in tables["SkillGems"]:
        colour = COLOURS.get(gem["GemColour"])
        for ref in gem["GemEffects"]:
            effect = tables["GemEffects"][ref]["GrantedEffect"]
            if effect is None or not tables["GrantedEffects"][effect]["IsSupport"] or colour is None:
                continue
            if any(gem[c] for _, c in COLOURS.values()) and not gem[colour[1]]:
                raise ValueError(f"gem colour and attribute requirement disagree: {tables['GrantedEffects'][effect]['Id']}")
            if out.setdefault(tables["GrantedEffects"][effect]["Id"], colour[0]) != colour[0]:
                raise ValueError(f"two colours for {tables['GrantedEffects'][effect]['Id']}")
    return dict(sorted(out.items()))


def build(tables, vocabulary=()):
    known = {r["Id"] for r in tables["Stats"]}
    missing = sorted(set(vocabulary) - known)
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    idol = [n for n, r in enumerate(tables["SoulCoreTypes"]) if r["Id"] == "Idol"]
    if len(idol) != 1:
        raise ValueError("SoulCoreTypes has no single Idol row")
    base = [r["Id"] for r in tables["BaseItemTypes"]]
    spread = Counter(r["DamageSpread"] for r in tables["MonsterTypes"]).most_common(1)[0][0]
    return {"schema": SCHEMA, "small_passives": small_passives(tables["PassiveSkills"]), "support_colours": support_colours(tables),
            "idols": sorted(base[r["BaseItemType"]] for r in tables["SoulCores"] if r["Type"] == idol[0]),
            "monster_damage_spread_pct": spread, "numbers": numbers(tables["KeywordPopups"])}


def capture(install, tools):
    from ..combat.ascendancy import VOCAB
    build_id, versions, digest, raw = read_files(install, tools, (), TABLES)
    return {**build(raw["tables"], VOCAB), "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                                                       "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("numbers"), dict)):
        raise ValueError("invalid or stale ascendancy rules snapshot")
    return snapshot
