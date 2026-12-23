"""Stat sets the client says deal no damage (#391): `base_deal_no_damage`. See docs/specs/open-skills.md.

The client calculates `deal_no_damage` (0x2703bc0) and returns 1 when the skill has `base_deal_no_damage`. In the tables only
`GrantedEffectStatSets.ImplicitStats` carries the flag for a skill: no constant, no level row, no gem quality and no support does.
The capture checks that on every run and stops when it no longer holds. A later stat set takes over the flag of the primary set
unless it is in its `IgnoredStats`.
"""
from __future__ import annotations

from ..chayula.client import read_files

SCHEMA = "catalog.no_damage/1"
FLAG = "base_deal_no_damage"
_PER_LEVEL = ("FloatStats", "AdditionalStats", "AdditionalFlags")
TABLES = (("Stats", ("Id",)), ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets")),
          ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats", "IgnoredStats")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet",) + _PER_LEVEL),
          ("GrantedEffectQualityStats", ("GrantedEffect", "Stats", "AltStats")))


def project(tables):
    """{effect id: [per stat set, primary first, whether it deals no damage]} of the effects with such a set."""
    flag = next(i for i, s in enumerate(tables["Stats"]) if s["Id"] == FLAG)
    sets, effects = tables["GrantedEffectStatSets"], tables["GrantedEffects"]

    def has(row, *columns):
        return any(flag in (row.get(c) or ()) for c in columns)

    elsewhere = [r["Id"] for r in sets if has(r, "ConstantStats")]
    elsewhere += [sets[r["StatSet"]]["Id"] for r in tables["GrantedEffectStatSetsPerLevel"] if has(r, *_PER_LEVEL)]
    elsewhere += [effects[r["GrantedEffect"]]["Id"] for r in tables["GrantedEffectQualityStats"] if has(r, "Stats", "AltStats")]
    out = {}
    for e in effects:
        own = [sets[s] for s in [e["StatSet"], *(e["AdditionalStatSets"] or ())] if s is not None]
        if not any(has(s, "ImplicitStats") for s in own):
            continue
        if e["IsSupport"]:
            elsewhere.append(e["Id"])
        primary = has(own[0], "ImplicitStats")
        out[e["Id"]] = [has(s, "ImplicitStats") or (primary and not has(s, "IgnoredStats")) for s in own]
    if elsewhere:
        raise ValueError(f"{FLAG} is not modelled as a constant or on a gem level, a quality or a support: {sorted(set(elsewhere))[:5]}")
    return dict(sorted(out.items()))


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    return {"schema": SCHEMA, "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                                          "files": raw["files"], "bundles": raw["bundles"]}, "sets": project(raw["tables"])}


def load(snapshot, damage_sources):
    """The sets of a snapshot that was read from the same client as the damage snapshot. It is no pin of the scorer: it only refuses."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or not isinstance(snapshot.get("sets"), dict)
            or any(not v or any(type(x) is not bool for x in v) for v in snapshot["sets"].values())):
        raise ValueError("invalid no damage snapshot")
    if snapshot["sources"]["steam_build"] != damage_sources["steam_build"]:
        raise ValueError("stale no damage snapshot: another Steam build than the damage snapshot")
    return snapshot["sets"]


def flagged(sets, skill, part):
    """Whether stat set `part` (1 is the primary) of the skill deals no damage."""
    flags = sets.get(skill, ())
    return 1 <= part <= len(flags) and flags[part - 1]


def check(sets, skill, part):
    """Raise when stat set `part` (1 is the primary) of the skill deals no damage. The reason names the sets
    without the flag. That is all it says of them: the hit judges each on its own."""
    if not flagged(sets, skill, part):
        return
    rest = [str(n) for n, no in enumerate(sets[skill], 1) if not no]
    raise ValueError(f"stat set {part} deals no damage ({FLAG}); "
                     + (f"without that flag: {', '.join(rest)} (each can still be refused for its own reason)" if rest else "the skill has no other stat set that deals damage"))
