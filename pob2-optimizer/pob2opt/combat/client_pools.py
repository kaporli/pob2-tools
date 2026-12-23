"""Energy Shield bypass, read from the client's own functions (#388), `PathOfExileSteam.exe` build 27491293 (static reading).

Per damage type (0x2791bb0, 0x2791c10, 0x2791dc0, 0x27920a0): 0 when damage cannot bypass, else clamp(the percent of all damage + for chaos
its own percent, 0, 100). A hit adds one more percent when Energy Shield is below half (0x2792300, 0x2792410, 0x2792570, 0x27926c0,
0x2792820): that state is a declared condition, the hits-to-die search does not follow it (`combat.hit_taken` does).

Opt-in (`DamageReplay.hit_rules`). With it this module owns the stats in the pools: the pool order of the ascendancy rules leaves them out,
`incoming.survival` and every timeline read `MitigatedDefences.bypass`. `combat.hit_taken` walks the pools from the stats and does not read the
field; `combat.dot_taken` reads the stats for damage over time and the field for hits. The coverage map counts the stats as
`combat.hit_taken` claims them.

Not read, because no passive, mod, skill or support in the coverage collection carries them: `keystone_divine_flesh` (100),
`%_physical_damage_bypasses_energy_shield`, `base_elemental_hit_damage_bypass_energy_shield_%`. The stats for damage over time are not
read: the survival model takes hits.
"""
from __future__ import annotations

ALL = "base_all_damage_bypass_energy_shield_%"
CHAOS = "base_chaos_damage_bypass_energy_shield_%"
LOW = "hit_damage_bypass_energy_shield_%_when_below_half_energy_shield"
NEVER = "unique_body_armour_shavronnes_wrappings_damage_cannot_bypass_energy_shield"
BELOW_HALF = "if Energy Shield is below half"
STATS = frozenset({ALL, CHAOS, LOW, NEVER})
MANA_FROM_LIFE = "regenerate_mana_equal_to_x%_of_life_per_minute"  # Soulless Form: Mana regeneration, which no default score reads
TYPES = ("physical", "lightning", "cold", "fire", "chaos")


def bypass(got, conditions):
    """(fields of `incoming.MitigatedDefences`, applied rows); the rows read leave `got.rows`."""
    # A passive is not scored with its drawback alone: Soulless Form's bypass stays unread beside its unread Mana regeneration.
    refused = getattr(got, "refused", ())
    sided = {r["source"] for r in got.rows if r.get("stat") == MANA_FROM_LIFE} | {r[0] for r in refused if MANA_FROM_LIFE in r[1].split(",")}
    use = [r for r in got.rows if r.get("stat") in STATS and r["value"] and (r["stat"] != LOW or BELOW_HALF in conditions)
           and r["source"] not in sided and (r["stat"] == LOW or all(c in conditions for c in r.get("requires") or ()))]
    if not use:
        return {}, []
    got.rows = [r for r in got.rows if not any(r is u for u in use)]
    total = {s: sum(r["value"] for r in use if r["stat"] == s) for s in STATS}
    share = {} if total[NEVER] else {t: min(max(total[ALL] + total[LOW] + (total[CHAOS] if t == "chaos" else 0), 0), 100) for t in TYPES}
    share = tuple((t, p) for t, p in share.items() if p)
    return ({"bypass": share} if share else {}), [(r["source"], r["name"], r["kind"], r["value"]) for r in use]
