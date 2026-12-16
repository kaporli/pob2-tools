"""Compare fixed Whirling Blades rotations within a single encounter assumption."""

from __future__ import annotations

from .dreamer import simulate
from .values import FlaskValues


def feasible(row):
    """Old diagnostic captures may lack Spirit and support observations."""
    return (row["changes"] is not None and not row["unmet"]
            and row["stats"].get("SpiritUnreserved", 0) >= 0
            and not row.get("inactive_supports"))


def evaluate(row, contacts, seconds, attacks_per_pop, *, trace=False, use_flask=False):
    """Estimate only damage contributed by consumed Decay. No flat intercept."""
    if not feasible(row):
        raise ValueError("Unresolved requirements, Spirit deficit or inactive damage support")
    stats = row["stats"]
    pop = row["trigger"]
    if use_flask and not row.get("flask"):
        raise ValueError("No mana flask captured")
    return simulate(
        flask=FlaskValues(**row["flask"]) if use_flask else None,
        attack_rate=stats["Speed"], hit_chance=stats["HitChance"] / 100,
        contacts=contacts, decay_per_hit=row["decay_per_hit"],
        damage_per_decay=row["chaos_per_decay"], mana=stats["ManaUnreserved"],
        regen=stats["ManaRegen"], attack_cost=stats["ManaCost"],
        pop_seconds=pop["Time"], pop_cost=pop["ManaCost"],
        attacks_per_pop=attacks_per_pop, seconds=seconds, trace=trace,
    )


def compare(rows, *, contacts=1, seconds=120, blind=False, budget=2, life_floor=0, use_flask=False):
    """One best cadence per feasible candidate, then rank within this scenario."""
    ranking = []
    for index, row in enumerate(rows):
        if (row["blind"] != blind or not feasible(row)
                or len(row["items"]) > budget or row["stats"]["Life"] < life_floor):
            continue
        rotations = []
        for attacks in range(1, 9):
            result = evaluate(row, contacts, seconds, attacks, use_flask=use_flask)
            del result["trace"]
            rotations.append(dict(attacks_per_pop=attacks, **result))
        # Equal delivered damage favors less idle time, then the shorter rotation.
        best = min(rotations, key=lambda r: (-round(r["damage"], 8), r["wait_seconds"]))
        ranking.append(dict(index=index, route=row["route"], profile=row.get("profile", "source"), items=row["items"],
                            changes=row["changes"], life=row["stats"]["Life"], **best))
    ranking.sort(key=lambda r: (-round(r["damage"], 8), len(r["items"]), -r["life"], r["index"]))
    return ranking
