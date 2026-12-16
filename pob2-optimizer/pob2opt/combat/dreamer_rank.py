"""Compare fixed Whirling Blades rotations within a single encounter assumption."""

from __future__ import annotations

from .dreamer import simulate
from .values import FlaskValues


def feasible(row):
    """Old diagnostic captures may lack Spirit and support observations."""
    return (row["changes"] is not None and not row["unmet"]
            and row["stats"].get("SpiritUnreserved", 0) >= 0
            and not row.get("overlevel")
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
        curse=row.get("manual_curse"), attrition_cap=row.get("attrition_cap", 0),
        attacks_per_pop=attacks_per_pop, seconds=seconds, trace=trace,
    )


def compare(rows, *, contacts=1, seconds=120, blind=False, budget=2, life_floor=0, use_flask=False):
    """One best cadence per feasible candidate, then rank within this scenario."""
    ranking = []
    for index, row in enumerate(rows):
        cost = row.get("cost", len(row["items"]))
        if (row["blind"] != blind or not feasible(row)
                or cost > budget or row["stats"]["Life"] < life_floor):
            continue
        rotations = []
        for attacks in range(1, 9):
            result = evaluate(row, contacts, seconds, attacks, use_flask=use_flask)
            del result["trace"]
            rotations.append(dict(attacks_per_pop=attacks, **result))
        # Equal delivered damage favors less idle time, then the shorter rotation.
        best = min(rotations, key=lambda r: (-round(r["damage"], 8), r["wait_seconds"]))
        ranking.append(dict(index=index, route=row["route"], profile=row.get("profile", "source"), items=row["items"],
                            cost=cost, changes=row["changes"], life=row["stats"]["Life"], **best))
    ranking.sort(key=lambda r: (-round(r["damage"], 8), r["cost"], -r["life"], r["index"]))
    return ranking


def shortfalls(row):
    stats = row["stats"]
    missing = {a: stats["Req" + a] - stats[a] for a in row["unmet"]}
    if stats.get("SpiritUnreserved", 0) < 0:
        missing["Spirit"] = -stats["SpiritUnreserved"]
    return missing


def unlocks(rows, ranking):
    """Find blocked subsets of the winner and minimum-cost ways to complete them.

    Check actual measured builds. Two items can be alternative solutions to the
    same deficit even if neither breaks the final build when removed alone.
    """
    if not ranking:
        return []
    winner = rows[ranking[0]["index"]]
    def same_scenario(row):
        return all(row.get(k) == winner.get(k) for k in ("profile", "route", "blind"))

    peers = [r for r in ranking if same_scenario(rows[r["index"]])]
    result = []
    for row in rows:
        if not same_scenario(row) or not row["items"].items() < winner["items"].items():
            continue
        missing = shortfalls(row)
        if not missing:
            continue
        completions = [r for r in peers if row["items"].items() < r["items"].items()]
        cheapest = min(r["cost"] for r in completions)
        fixes = []
        for r in completions:
            if r["cost"] != cheapest:
                continue
            added = {s: v for s, v in r["items"].items() if s not in row["items"]}
            fixes.append(dict(add=added, changes=r["changes"], damage=r["damage"]))
        result.append(dict(blocked=row["items"], shortfalls=missing, total_cost=cheapest,
                           cheapest_completions=fixes))
    return result


def dependencies(rows, winner):
    """Revert one item at a time, keeping route, skill profile and encounter fixed."""
    peers = {tuple(sorted(r["items"].items())): r for r in rows
             if all(r.get(k) == winner.get(k) for k in ("profile", "route", "blind"))}
    result = {}
    for slot in winner["items"]:
        key = tuple(sorted((s, v) for s, v in winner["items"].items() if s != slot))
        if key not in peers:
            result[slot] = {"tested": False}
            continue
        other = peers[key]
        result[slot] = dict(tested=True, feasible=feasible(other), shortfalls=shortfalls(other),
                            changes=other["changes"])
    return result
