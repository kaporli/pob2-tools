"""Skills that no trigger stat of the client names but an event sets off, read from the client (#329): the heralds, and the skills whose
gem also carries a triggered skill they release at an interval.

The effects have the shape of `catalog.triggered_effects`, which stays as it is, and `joined` puts both in one snapshot for
`evaluation.triggered_score`, with the base damage by level of the triggered skills that are neither attack nor spell. A triggered skill another skill of its gem releases gets that skill's id in `primary`. A herald any gem
gives has a grant of kind "gem": listing it is the statement that the build has it. The rules are in `combat.event_rules`. See
docs/specs/heralds-and-events.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from . import triggered_effects as te

SCHEMA = "catalog.event_effects/1"
HERALD = "Herald"
BY_PRIMARY = "secondary_skill_triggered_by_primary_skill_of_gem"


_SECONDARY = re.compile(r"^secondary_(minimum|maximum)_base_\w+_damage$")  # base damage of a skill that is neither an attack nor a spell


def _secondary(tables, triggered):
    """{triggered effect: {stat: {level: value}}} of the secondary base damage in its first stat set, which the triggered snapshot leaves out."""
    names, out = [r["Id"] for r in tables["Stats"]], {}
    sets = {e["StatSet"]: e["Id"] for e in tables["GrantedEffects"] if e["Id"] in triggered}
    for r in tables["GrantedEffectStatSetsPerLevel"]:
        if r["StatSet"] in sets:
            for s, v in zip(r["FloatStats"], r["BaseResolvedValues"]):
                if _SECONDARY.match(names[s]):
                    out.setdefault(sets[r["StatSet"]], {}).setdefault(names[s], {})[str(r["GemLevel"])] = v
    return dict(sorted(out.items()))


def project(tables):
    """(effects, {triggered effect: primary effects of its gem}, secondary base damage of triggered effects) of a read."""
    triggered = te.project(tables)[0]
    released = {name for name, e in triggered.items() if any(BY_PRIMARY in (*p["implicit"], *p["constants"], *p["levels"]) for p in e["parts"])}
    releases = {}

    def keep(name, kinds, mates):
        if te.TRIGGERED in kinds or not (HERALD in kinds or mates & released):
            return False
        releases[name] = mates & released
        return True

    effects = te.project(tables, keep)[0]
    for e in effects.values():
        if HERALD in e["types"] and not e["grants"]:
            e["grants"] = [{"kind": "gem", "id": "", "stats": {}}]
    primary = {}
    for name in sorted(releases):
        for child in sorted(releases[name]):
            primary.setdefault(child, []).append(name)
    return effects, dict(sorted(primary.items())), _secondary(tables, triggered)


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), te.TABLES)
    effects, primary, secondary = project(raw["tables"])
    return {"schema": SCHEMA, "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest, "files": raw["files"],
                                          "bundles": raw["bundles"]}, "effects": effects, "primary": primary, "secondary": secondary}


def load(snapshot, digest):
    """Validate a snapshot against `digest`."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("effects"), dict)):
        raise ValueError("invalid or stale event effects snapshot")
    return snapshot


def joined(triggered, events):
    """The `catalog.triggered_effects` snapshot with these skills in it, for `score_triggered` and `triggered_claims.modeled`."""
    both = set(triggered["effects"]) & set(events["effects"])
    if both:
        raise ValueError(f"in both snapshots: {sorted(both)}")
    effects = {**triggered["effects"], **events["effects"]}
    for name, primaries in events["primary"].items():
        if name in triggered["effects"]:
            effects[name] = {**effects[name], "primary": list(primaries)}
    for name, stats in events["secondary"].items():
        if name in triggered["effects"]:
            first, *rest = effects[name]["parts"]
            effects[name] = {**effects[name], "parts": [{**first, "levels": {**first["levels"], **stats}}, *rest]}
    return {**triggered, "effects": effects, "events": content_hash(events)}


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="write the snapshot here (keep it out of the repository: client content)")
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snap, sort_keys=True), encoding="utf-8")
    print(snap["sources"]["steam_build"], len(snap["effects"]), content_hash(snap))


if __name__ == "__main__":
    main()
