"""How often a channelled skill or the object of a repeating skill hits, and how long a use of it takes (#391, standard mode).

Read per skill of `SKILLS`: the constants of its first stat set and, for a channel, whether its animation names an end, and for one
that hits in its loop the `contact` events of its animation timeline. `combat.repeats` holds the rule of each kind. See docs/specs/open-skills.md, "Channels and repeated hits".
"""
from __future__ import annotations

import json

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.repeats/3"
LOOP, RELEASE, SHOWN, RECAST, PASSES = "loop", "release", "shown", "recast", "passes"
_END = {"end_pct": "channel_end_duration_as_%_of_use_time", "end_permyriad": "channel_skill_end_animation_duration_multiplier_permyriad"}
_START = {"start_pct": "channel_start_duration_as_%_of_use_time"}
_COST = {"cost_scales": "attack_speed_modifiers_apply_to_over_time_cost"}
# What is kept of each kind: ({field: stat}, the fields the client must state). A stat the skill lacks is 0.
FIELDS = {
    LOOP: ({**_COST, **_START, **_END, "dual_speed_pct": "active_skill_attack_speed_+%_final_while_dual_wielding",
            "end_ignores_dual": "channel_end_ignores_dual_wielding_attack_speed_modifiers"}, ()),
    RELEASE: ({**_COST, **_START, **_END, "lock_pct": "channel_start_lock_cancelling_of_attack_time_%", "least_ms": "base_minimum_channel_time_ms",
               "lock_scales": "channel_start_lock_cancelling_scales_with_attack_speed"}, ()),
    SHOWN: ({**_COST, "shown_pct": "display_attack_time_+%", "hits": "base_number_of_projectiles"}, ("shown_pct", "hits")),
    RECAST: ({"interval_ms": "orb_of_storms_base_bolt_frequency_ms", "lasts_ms": "base_skill_effect_duration",
              "limit": "orb_of_storms_base_maximum_number_of_orbs", "most_hits": "orb_of_storms_maximum_number_of_hits"},
             ("interval_ms", "lasts_ms", "limit", "most_hits")),
    PASSES: ({"interval_ms": "twister_hit_interval_ms", "lasts_ms": "base_skill_effect_duration"}, ("interval_ms", "lasts_ms")),
}
SKILLS = {"CyclonePlayer": LOOP, "ArcticCyclonePlayer": LOOP, "OilBarragePlayer": SHOWN, "OrbOfStormsPlayer": RECAST, "TwisterPlayer": PASSES,
          **dict.fromkeys(("CrushingEarthPlayer", "GatheringStormPlayer", "PerfectSquallPlayer", "SiegeOfSandsPlayer", "SiegeOfTimePlayer",
                           "StormhuntPlayer", "WorldcutterPlayer"), RELEASE)}
_CYCLONE = "Metadata/Characters/Timelines/Cyclone/"
LOOPS = {"CyclonePlayer": _CYCLONE + "cyclone.atl", "ArcticCyclonePlayer": _CYCLONE + "arctic_cyclone.atl"}
TABLES = (("Stats", ("Id",)), ("GrantedEffects", ("Id", "StatSet", "Animation")), ("Animation", ("Id", "AnimationEnd")),
          ("GrantedEffectStatSets", ("ImplicitStats", "ConstantStats", "ConstantStatsValues")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "FloatStats", "AdditionalStats", "AdditionalStatsValues")))


def loop_of(timeline):
    """{"contacts": `contact` events of one run of the loop, "starts": whether a start animation comes before it} of a timeline (.atl, JSON). The
    loops that inherit their events are the same loop at another speed. Refuses a timeline whose loops hold different numbers of them."""
    rows = json.loads(timeline)["animations"]
    counts = {sum(e.get("name") == "contact" for e in a.get("events", ())) for a in rows
              if (a.get("view") or {}).get("looping") and not a["view"].get("inherit_animation_events")}
    if len(counts - {0}) != 1:
        raise ValueError(f"the loop of a channel holds {sorted(counts)} contact events")
    return {"contacts": (counts - {0}).pop(), "starts": any("_start" in a.get("name", "") for a in rows)}


def project(tables, timelines):
    names = [s["Id"] for s in tables["Stats"]]
    out = {}
    for e in tables["GrantedEffects"]:
        kind = SKILLS.get(e["Id"])
        if kind is None:
            continue
        row = tables["GrantedEffectStatSets"][e["StatSet"]]
        held = {names[s]: v for s, v in zip(row["ConstantStats"] or (), row["ConstantStatsValues"] or ())}
        held.update({names[s]: 1 for s in row["ImplicitStats"] or ()})
        by_level = {names[s] for r in tables["GrantedEffectStatSetsPerLevel"] if r["StatSet"] == e["StatSet"]
                    for s in (*(r["FloatStats"] or ()), *(r["AdditionalStats"] or ()))}
        fields, needed = FIELDS[kind]
        if by_level & set(fields.values()):
            raise ValueError(f"{e['Id']}: {sorted(by_level & set(fields.values()))} changes with the gem level")
        got = {k: held.get(s, 0) for k, s in fields.items()}
        if any(got[k] < 1 for k in needed):
            raise ValueError(f"{e['Id']}: the client states no {[fields[k] for k in needed if got[k] < 1]}")
        if kind in (LOOP, RELEASE):
            if e["Animation"] is None:
                raise ValueError(f"{e['Id']}: a channel without an animation")
            got["ends"] = tables["Animation"][e["Animation"]]["AnimationEnd"] is not None
        out[e["Id"]] = {"kind": kind, **got, **(loop_of(timelines[e["Id"]]) if kind == LOOP else {})}
    if set(out) != set(SKILLS):
        raise ValueError(f"not in the client: {sorted(set(SKILLS) - set(out))}")
    return dict(sorted(out.items()))


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, tuple(sorted(LOOPS.values())), TABLES)
    return {"schema": SCHEMA, "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                                          "files": raw["files"], "bundles": raw["bundles"]},
            "skills": project(raw["tables"], {s: raw["contents"][p] for s, p in LOOPS.items()})}


def load(snapshot, snapshot_hash):
    if not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != snapshot_hash:
        raise ValueError("invalid or stale repeats snapshot")
    return snapshot["skills"]
