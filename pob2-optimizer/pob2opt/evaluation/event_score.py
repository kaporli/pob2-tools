"""What the triggered skill score takes from `combat.event_rules` and the scorer (#329): the stream of Surges, the share of time of
the states no model gives, declared amounts, unscalable damage and the Ignite of Herald of Ash. Called by `evaluation.triggered_score`."""
from __future__ import annotations

from fractions import Fraction

from ..combat import ailments as ailments_module, event_rules as ev, triggered as trd
from ..combat.mitigation import mitigate


def amount(scenario, name, effect):
    """The declared amount `name`, a number that is not negative."""
    if name not in scenario.amounts:
        raise ValueError(f"{effect}: the amount {name!r} is not known: declare it (TriggeredScenario.amounts)")
    value = Fraction(str(scenario.amounts[name]))
    if value < 0:
        raise ValueError(f"the amount {name!r} must not be negative")
    return value


def state(scenario, name):
    """(share, basis) of a state of `event_rules.STATES` the scenario does not declare."""
    if name == "blood_loss":
        have = Fraction(str(scenario.amounts.get("blood_loss", 0))) > 0
        return Fraction(int(have)), "every kill has the declared Blood Loss," if have else "no Blood Loss declared (TriggeredScenario.amounts),"
    raise ValueError(f"the share of time in the state {name!r} is not known: declare it (TriggeredScenario.state_uptime)")


def projectiles(events, scenario, effect):
    """(projectiles a use of the source fires, basis): declared, else counted by the delivery model."""
    if "projectiles" in scenario.amounts:
        return max(amount(scenario, "projectiles", effect), Fraction(1)), "declared projectiles a use"
    from ..combat import delivery, geometry
    try:
        out = events.scorer.score_delivery(events.source, events.enemy, delivery.Scenario((geometry.Place("target", 0, 0, 1),)))
        count = out.expected["projectiles"] if out.status == "scored" else None
    except (ValueError, KeyError, TypeError):
        count = None
    if not count:
        raise ValueError(f"{effect}: how many projectiles a use fires is not known: declare it (TriggeredScenario.amounts['projectiles'])")
    return max(Fraction(count), Fraction(1)), "projectiles a use (delivery model)"


def surges(events, plan, entry, stats):
    """(Stream of blasts on the target, ((stat set, share), ...)) of a Surge (`event_rules` choice 5)."""
    declared, event = events.scenario.events.events, ev.SURGE[plan.stat]
    if event in declared:
        rate = Fraction(str(declared[event]))
    elif event == "charge_spent" and any(n.endswith("_charge_spent") for n in declared):
        rate = sum((Fraction(str(v)) for n, v in declared.items() if n.endswith("_charge_spent")), Fraction(0))
    else:
        raise ValueError(f"{plan.effect}: the rate of {event!r} is not known: declare it (TriggeredScenario.events)")
    supply = ev.surge_supply(plan.effect, stats, rate)
    total = sum(supply.values(), Fraction(0))
    if not total:
        return trd.Stream(Fraction(0), "nothing on the build gives this Surge"), ()
    limit = trd.stat_value(entry["parts"], ev.ONE_PROJECTILE, plan.level) or None
    count, why = projectiles(events, events.scenario, plan.effect)
    keep = sum(v for _, s, v in stats if s == ev.KEEP_SURGE)
    got = ev.surge_rate(total, keep, events.uses, count, limit)
    basis = (f"{float(total):.4g} Surges per second from {event}, {float(count):g} {why}, "
             f"{'all' if limit is None else f'at most {limit}'} of them with a Surge, one lands on the target (inferred), {float(events.uses):.4g} uses per second")
    return trd.Stream(got, basis), tuple((part, x / total) for part, x in sorted(supply.items()))


def pools(entry, part, level, scenario, effect, own):
    """The amounts a stat set's base damage is a percent of: the build's own pools and the declared amounts it names."""
    p = entry["parts"][part - 1]
    named = {name for stat, (name, _) in ev.SCALED.items() if trd.stat_value((p,), stat, level)}
    return {**own, **{name: amount(scenario, name, effect) for name in named}}


def unscaled(scorer, entry, spec, part, scenario, enemy):
    """(damage of one hit after the target's mitigation, notes) of the unscalable part of a stat set (`event_rules` choice 4)."""
    total, notes = Fraction(0), ()
    for stat, (name, kind, whole) in ev.UNSCALED.items():
        value = trd.stat_value((entry["parts"][part - 1],), stat, spec.level)
        if value is None:
            continue
        raw = amount(scenario, name, spec.effect) * (value + trd.quality_value(entry, stat, spec.quality)) / whole
        total += sum(mitigate({kind: raw}, enemy.enemy, scorer.rules).values(), Fraction(0))
        notes += (f"{float(raw):.6g} unscalable {kind} damage of the declared {name}",)
    return total, notes


def unread_supports(scorer, spec):
    """Notes that name the stats of the supports of a skill whose damage does not pass the hit model."""
    return tuple(f"not covered yet: {sid} on this skill ({', '.join(scorer.replay.support_stats(sid, level)) or 'its stats'})" for sid, level in spec.supports)


def ash_ignite(scorer, entry, spec, part, source, scenario, enemy, stats, rate):
    """The ailment row of the Ignite of Herald of Ash, or None for a stat set without it, and notes. The Ignite is that of a hit that deals
    the percent of the declared Overkill damage as fire, always ignites and does not crit. The client text calls that damage unscalable, so
    damage modifiers do not apply; the build's modifiers of the Ignite itself do."""
    percent = trd.stat_value((entry["parts"][part - 1],), ev.IGNITES, spec.level)
    if percent is None:
        return None, ()
    if scorer.ailments is None:
        raise ValueError(f"{spec.effect}: its Ignite needs the ailments snapshot (ailments=)")
    dealt = amount(scenario, "overkill", spec.effect) * (percent + trd.quality_value(entry, ev.IGNITES, spec.quality)) / 100
    settings = scenario.ailments or ailments_module.Scenario(enemy_level=scenario.enemy_level)
    rows = [*stats, *(tuple(r) for r in settings.stats)]
    inp = ailments_module.read_stats(scorer.ailments, rows, True, False, frozenset(settings.conditions), False)
    if trd.stat_value((entry["parts"][part - 1],), ev.ALWAYS_IGNITE, spec.level):  # whatever else changes the chance
        inp.chance["ignite"], inp.chance_inc, inp.chance_inc_own["ignite"], inp.chance_more["ignite"] = Fraction(100), 0, 0, Fraction(1)
    hit = ailments_module.HitInput((("fire", dealt, dealt),), Fraction(1), Fraction(0), Fraction(1), rate)
    got = ailments_module.ailment("ignite", scorer.ailments, inp, hit, settings, enemy.enemy, scorer.rules)
    return ("ignite", got["dps"], got.get("max_stacks")), (f"Ignites as {float(dealt):.6g} fire damage (declared overkill)",)
