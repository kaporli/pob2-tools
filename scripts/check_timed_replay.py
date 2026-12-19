"""Offline synthetic timing and payment audit. No character data required."""
import argparse
from collections import Counter
from fractions import Fraction
from math import ceil
from pathlib import Path

from pob2opt.catalog import action_profiles, skill_costs, skill_timing
from pob2opt.combat.encounter import Actor, Action, Target
from pob2opt.combat.timed_replay import TimedReplay, TimedRequest
from pob2opt.domain.identity import content_hash


def check(install, tools, cost_hash, timing_hash, profile_hash):
    costs, timing, profiles = [m.capture(install, tools)
                               for m in (skill_costs, skill_timing, action_profiles)]
    engine = TimedReplay(costs, cost_hash, timing, timing_hash, profiles, profile_hash)
    types = {x["effect_id"]: x["tags"] for x in profiles["profiles"]}
    rows = {r["level_row"]: r for r in timing["levels"]}
    stats, gaps = Counter(), Counter()
    records = []
    effects = set()
    for row in costs["levels"]:
        eid, source = row["effect_id"], row["level_row"]
        kind = "attack" if "Attack" in types.get(eid, ()) else "cast"
        amounts = {c["type_id"]: c["amount"] for c in row["components"]}
        rate = "ManaPerMinute" in amounts
        request = TimedRequest(Action(0, eid, "target", 1, 0), row["level"], kind,
                               weapon_us=800_000 if kind == "attack" else 0,
                               drain_during_action=rate)
        report = engine.run(Actor(100_000), [Target("target", 2)], [request], 120_000_000)
        result = report.result
        if report.status == "unsupported" and result is None:
            gaps[report.gaps[0]] += 1
            records.append([source, report.status])
            continue

        binding, = report.bindings
        data = rows[source]
        duration = data["cast_us"]
        if kind == "attack":
            base = data["attack_time_raw"] * 1000 or 800_000
            duration = ceil(Fraction(base * 100, 100 + data["attack_speed_multiplier_raw"]))
        cooldown = data["cooldown_us"]
        if data["stored_uses"] == 1:
            cooldown = ceil(Fraction(cooldown, 33_000)) * 33_000
        uses = max(1, data["stored_uses"])
        drain = duration * amounts.get("ManaPerMinute", 0)
        expected = 100_000 - amounts.get("Mana", 0) - Fraction(drain, 60_000_000)
        actor = result.actor
        actual = actor.mana + Fraction(actor.mana_remainder * 60 + actor.mana_subunit, 60_000_000)
        if (result.effective != 1 or result.trace[-1].time_us != duration or expected != actual
                or binding.duration_us != duration or binding.cooldown_us != cooldown
                or binding.stored_uses != uses or result.drained_units != drain):
            raise ValueError(f"replay mismatch on level row {source}")
        effects.add(eid)
        stats[kind] += 1
        stats["cooldown"] += int(bool(cooldown))
        stats["multiple_uses"] += int(uses > 1)
        stats["rate"] += int(rate)
        records.append([source, report.status, duration, cooldown, uses, drain])

    print("effects", len(effects), "levels", len(records), "unsupported", sum(gaps.values()))
    print(dict(stats), dict(gaps), content_hash(records))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    for name in ("cost", "timing", "profile"):
        parser.add_argument("--" + name + "-hash", required=True)
    args = parser.parse_args()
    check(args.install.resolve(), args.tools.resolve(), args.cost_hash, args.timing_hash, args.profile_hash)
