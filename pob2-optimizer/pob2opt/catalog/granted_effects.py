"""Skills another skill or support of the build releases and no snapshot of the triggered skill model has yet, read from the client (#329).

Three kinds, all of the shape of `catalog.triggered_effects`, which stays as it is:

* companions: a triggered skill an active gem only adds (the Meteor of Apocalypse, the Moonbeam of Blessing of Lunaris),
* skills the client does not type as Triggered (Arctic Armour, the shockwave of Charged Staff, the spells of a Spirit),
* the skills that release them (`owners`), for their buff durations, intervals and limits.

`joined` adds them to the snapshot of `evaluation.triggered_score`, with the secondary base damage of those that deal it, and `dots` holds
the damage over time of two skills whose stat set the damage over time snapshot leaves out. The rules are in `combat.granted_rules`.
See docs/specs/granted-skills.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from . import event_effects as ee, triggered_effects as te

SCHEMA = "catalog.granted_effects/1"
TABLES = tuple((t, (*c, "IgnoredStats") if t == "GrantedEffectStatSets" else c) for t, c in te.TABLES)
_SPELL = re.compile(r"^spell_(minimum|maximum)_base_(\w+)_damage$")
# Companions of an active gem and skills that are not of the client type Triggered.
NAMES = ("ApocalypseFirePlayer", "ApocalypseLightningPlayer", "ArcticArmourPlayer", "ArohonguiBloodMoonFragmentsPlayer",
         "BlessingOfLunarisBeamSpellPlayer", "BriarpatchPlayer", "ChargedStaffShockwavePlayer",
         "EscapeShotIceFragmentPlayer", "FlamewalkerPlayer", "HarbingerOfMadnessPlayer",
         "HonourboundBladeShockwavePlayer", "IceTippedArrowsIceFragmentPlayer", "LivingLightningZapSpell", "LivingLightningZapSpellTwo",
         "RadiancePlayer", "SerpentBearerNovaPlayer", "ShadowAssaultShadeStabPlayer", "ShardOfWinterFragmentsPlayer",
         "ShatteringPalmExplosionPlayer", "SlicingWindsShockwavePlayer", "SpiritOfNgamahuSpell", "SpiritsOfSoleraiSpell",
         "StaggeringPalmProjectilePlayer", "TemperWeaponCombustionPlayer", "TriggeredArcticTombPlayer", "TriggeredBladePillarPlayer",
         "TriggeredBladePillarPlayerHighLimit", "TriggeredChargedflamePlayer", "TriggeredFrostflamePlayer", "TriggeredIntimidateShockwavePlayer",
         "TriggeredSoulbreakerPlayer", "TriggeredViperStrikeNovaPlayer", "TriggeredWindDancerPlayer", "WalkingCalamityMeteorPlayer",
         "WolfLunarBlessingBeamAttackPlayer")
# The skill whose stats say how often or how long, by the skill it releases.
OWNERS = {"ApocalypseFirePlayer": "ApocalypsePlayer", "ApocalypseLightningPlayer": "ApocalypsePlayer", "BlessingOfLunarisBeamSpellPlayer": "BlessingOfLunarisPlayer",
          "IceTippedArrowsIceFragmentPlayer": "IceTippedArrowsPlayer",
          "LivingLightningZapSpell": "TriggeredLivingLightningSpellPlayer", "LivingLightningZapSpellTwo": "TriggeredLivingLightningSpellPlayerTwo",
          "SerpentBearerNovaPlayer": "SerpentBearerPlayer", "ShatteringPalmExplosionPlayer": "ShatteringPalmPlayer",
          "SpiritOfNgamahuSpell": "SummonSpiritOfNgamahuPlayer", "SpiritsOfSoleraiSpell": "SpiritsOfSoleraiPlayer", "TriggeredArcticTombPlayer": "ArcticTombPlayer",
          "TriggeredIntimidateShockwavePlayer": "IntimidatePlayer",
          "TriggeredWindDancerPlayer": "WindDancerPlayer", "WalkingCalamityMeteorPlayer": "WalkingCalamityPlayer", "WolfLunarBlessingBeamAttackPlayer": "WolfLunarBlessingPlayer"}
DOTS = {"TriggeredCreepingChillPlayer": "base_cold_damage_to_deal_per_minute", "TriggeredWastingHexPlayer": "base_chaos_damage_to_deal_per_minute"}


def _dots(tables):
    """[{effect_id, level, part, stats}] of the skills of `DOTS`. A stat the set holds as a constant and by level counts as the sum (0x2b74d50)."""
    names = [r["Id"] for r in tables["Stats"]]
    sets, out = tables["GrantedEffectStatSets"], []
    for e in tables["GrantedEffects"]:
        stat = DOTS.get(e["Id"])
        if stat is None:
            continue
        s = sets[e["StatSet"]]
        fixed = sum(v for i, v in zip(s["ConstantStats"], s["ConstantStatsValues"]) if names[i] == stat)
        for r in tables["GrantedEffectStatSetsPerLevel"]:
            if r["StatSet"] == e["StatSet"]:
                rows = [*zip(r["FloatStats"], r["BaseResolvedValues"]), *zip(r["AdditionalStats"], r["AdditionalStatsValues"])]
                value = fixed + sum(v for i, v in rows if names[i] == stat)
                if value:
                    out.append({"effect_id": e["Id"], "level": r["GemLevel"], "part": 1, "stats": {stat: value}})
    return sorted(out, key=lambda r: (r["effect_id"], r["level"]))


def _added(tables):
    """{effect: {later stat set: {type: ({level: low}, {level: high})}}} of the skills whose later set has a spell damage stat the first one has
    too and does not ignore: the client adds the stats of both (0x2b74d50)."""
    names, sets, rows, out = [r["Id"] for r in tables["Stats"]], tables["GrantedEffectStatSets"], {}, {}
    for r in tables["GrantedEffectStatSetsPerLevel"]:
        found = {names[s]: v for s, v in zip(r["FloatStats"], r["BaseResolvedValues"]) if _SPELL.match(names[s])}
        if found:
            rows.setdefault(r["StatSet"], {})[str(r["GemLevel"])] = found
    for e in tables["GrantedEffects"]:
        first = rows.get(e["StatSet"])
        for part, s in enumerate(e["AdditionalStatSets"] if e["Id"] in NAMES and first else (), 2):
            skipped = {names[i] for i in sets[s]["IgnoredStats"]}
            for level, own in sorted(rows.get(s, {}).items(), key=lambda x: int(x[0])):
                for stat in sorted(set(own) & set(first.get(level, ())) - skipped):
                    end, kind = _SPELL.match(stat).groups()
                    ends = out.setdefault(e["Id"], {}).setdefault(str(part), {}).setdefault(kind, [{}, {}])
                    ends[end == "maximum"][level] = own[stat] + first[level][stat]
    return out


def project(tables):
    """{"effects", "owners", "supports", "secondary", "added", "dots"} of a read."""
    effects, supports, _ = te.project(tables, lambda name, kinds, mates: name in NAMES)
    owners = te.project(tables, lambda name, kinds, mates: name in OWNERS.values())[0]
    missing = sorted({*NAMES, *OWNERS.values()} - set(effects) - set(owners))
    if missing:
        raise ValueError(f"not on a gem of the client: {missing}")
    for e in effects.values():
        if not e["grants"]:  # the gem of the build that has it: listing the skill is the statement that it is there
            e["grants"] = [{"kind": "gem", "id": "", "stats": {}}]
    return {"effects": effects, "owners": owners, "supports": supports, "secondary": ee._secondary(tables, effects), "added": _added(tables),
            "dots": _dots(tables)}


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    return {"schema": SCHEMA, "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest, "files": raw["files"],
                                          "bundles": raw["bundles"]}, **project(raw["tables"])}


def load(snapshot, digest):
    """Validate a snapshot against `digest`."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("effects"), dict)):
        raise ValueError("invalid or stale granted effects snapshot")
    return snapshot


def joined(triggered, granted):
    """The snapshot of `score_triggered` with these skills and their owners in it."""
    both = set(triggered["effects"]) & set(granted["effects"])
    if both:
        raise ValueError(f"in both snapshots: {sorted(both)}")
    own = {}
    for name, e in granted["effects"].items():
        first, *rest = e["parts"]
        own[name] = {**e, "parts": [{**first, "levels": {**first["levels"], **granted["secondary"].get(name, {})}}, *rest], **({"added": granted["added"][name]} if name in granted["added"] else {})}
    return {**triggered, "effects": {**triggered["effects"], **own}, "supports": {**granted["supports"], **triggered["supports"]},
            "owners": granted["owners"], "granted": content_hash(granted)}


def with_dots(rules, granted):
    """The damage over time snapshot (`catalog.dot_rules.load`) with the rows of `dots`; a skill it has keeps its own."""
    rows = {(r["effect_id"], r["level"], r["part"]): r["stats"] for r in granted["dots"]}
    return {**rules, "skills": {**rows, **rules["skills"]}}
