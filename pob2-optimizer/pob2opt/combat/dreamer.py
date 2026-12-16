"""Dreamer's Wrath single-boss cycle (diagnostic only).

The rotation repeats ``attacks_per_pop`` Whirling Blades uses, then one
Dreamer's Wrath pop, until the horizon. Each attack lands at the end of its
use and adds ``hit_chance * contacts * decay_per_hit`` expected Decay. A pop
lands ``pop_seconds`` after it starts and consumes all accrued Decay for
``decay * damage_per_decay`` damage. Only impacts strictly before the horizon
count. Mana starts full, is paid when a use starts, and regenerates at
``regen`` per second up to the pool; an unaffordable use waits for regen. If
it can never be afforded the rest of the horizon is waiting.

Not modelled: Eclipse, Decay expiry, passive loss, automatic pops.
"""

from __future__ import annotations

import math

from .events import DECIDE, IMPACT, US_PER_S, EventLoop, to_us
from .mana import ManaState
from .values import FlaskValues

ATTACK, POP, CURSE = "attack", "pop", "curse"


def _check(name: str, value, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("%s must be a number, got %r" % (name, value))
    if not math.isfinite(value) or value < 0 or (positive and value == 0):
        raise ValueError("%s must be finite and %s, got %r"
                         % (name, "> 0" if positive else ">= 0", value))
    return float(value)


def simulate(*, attack_rate: float, hit_chance: float, contacts: float, decay_per_hit: float,
             damage_per_decay: float, mana: float, regen: float, attack_cost: float,
             pop_seconds: float, pop_cost: float, attacks_per_pop: int, seconds: float,
             trace: bool = False, flask: FlaskValues | None = None,
             curse=None, attrition_cap=0) -> dict:
    """Keep manual Despair up for detonations and ramp Attrition in continuous presence."""
    attrition_cap = _check("attrition_cap", attrition_cap)
    attack_rate = _check("attack_rate", attack_rate, positive=True)
    hit_chance = _check("hit_chance", hit_chance)
    if hit_chance > 1:
        raise ValueError("hit_chance must be a fraction in [0, 1], got %r" % hit_chance)
    contacts = _check("contacts", contacts)
    decay_per_hit = _check("decay_per_hit", decay_per_hit)
    damage_per_decay = _check("damage_per_decay", damage_per_decay)
    pool = _check("mana", mana)
    regen = _check("regen", regen)
    costs = {ATTACK: _check("attack_cost", attack_cost), POP: _check("pop_cost", pop_cost)}
    pop_seconds = _check("pop_seconds", pop_seconds, positive=True)
    seconds = _check("seconds", seconds, positive=True)
    if isinstance(attacks_per_pop, bool) or not isinstance(attacks_per_pop, int) \
            or attacks_per_pop < 1:
        raise ValueError("attacks_per_pop must be an int >= 1, got %r" % (attacks_per_pop,))

    durations = {ATTACK: to_us(1.0 / attack_rate), POP: to_us(pop_seconds)}
    if curse:
        costs[CURSE] = _check("curse cost", curse["ManaCost"])
        durations[CURSE] = to_us(_check("curse time", curse["Time"], positive=True))
        curse_duration = to_us(_check("curse duration", curse["Duration"], positive=True))
        if curse_duration <= durations[POP]:
            raise ValueError("Curse would expire before detonation")
    for kind, us in durations.items():
        if us <= 0:
            raise ValueError("%s takes no time at microsecond resolution: no progress" % kind)
    limit = to_us(seconds)
    if limit < 1:
        raise ValueError("horizon must be at least one microsecond")
    decay_per_attack = _check("expected Decay", hit_chance * contacts * decay_per_hit)

    loop = EventLoop(limit)
    pool_state = ManaState.start(pool, regen, flask)
    state = {"decay": 0.0, "damage": 0.0, "attacks": 0, "pops": 0, "wait_us": 0, "in_cycle": 0}
    state["curse_end"] = 0
    log: list[dict] = []

    def note(kind: str, **data) -> None:
        if trace:
            log.append({"t": loop.now_us / US_PER_S, "event": kind, **data})

    def decide() -> None:
        t = loop.now_us
        pool_state.advance(t)
        kind = ATTACK if state["in_cycle"] < attacks_per_pop else POP
        if curse and kind == POP and t + durations[POP] >= state["curse_end"]:
            kind = CURSE
        cost = costs[kind]
        if pool_state.maybe_flask(cost):
            note("flask", charges=pool_state.charges)
        if pool_state.mana + 1e-9 < cost:
            wait = pool_state.time_to_afford_us(cost)
            ready = pool_state.flask_ready_us()
            if ready is not None and ready > t and (wait is None or ready - t < wait):
                wait = ready - t
            if wait is None or t + wait >= limit:
                state["wait_us"] += limit - t
                note("starved", action=kind, mana=pool_state.mana, cost=cost)
                return
            wait = max(wait, 1)  # Always move forward.
            state["wait_us"] += wait
            note("wait", action=kind, seconds=wait / US_PER_S, mana=pool_state.mana)
            loop.schedule(t + wait, DECIDE, "decide")
            return
        pool_state.pay(cost)
        if kind != CURSE:
            state["in_cycle"] = 0 if kind == POP else state["in_cycle"] + 1
        note("start", action=kind, mana=pool_state.mana)
        loop.schedule(t + durations[kind], IMPACT, kind)

    def impact(kind: str) -> None:
        if loop.now_us >= limit:
            return  # Impacts at or after the horizon do not count.
        if kind == CURSE:
            state["curse_end"] = loop.now_us + curse_duration
            note("curse", expires=state["curse_end"] / US_PER_S)
        elif kind == ATTACK:
            state["attacks"] += 1
            state["decay"] = _check("accumulated Decay", state["decay"] + decay_per_attack)
            note("attack", decay=state["decay"])
        else:
            state["pops"] += 1
            hit = state["decay"] * damage_per_decay
            hit *= 1 + min(attrition_cap, loop.now_us // (2 * US_PER_S)) / 100
            state["damage"] = _check("total damage", state["damage"] + hit)
            note("pop", consumed=state["decay"], damage=hit)
            state["decay"] = 0.0
        loop.schedule(loop.now_us, DECIDE, "decide")

    def handle(event) -> None:
        if event.phase == DECIDE:
            decide()
        else:
            impact(event.kind)

    loop.schedule(0, DECIDE, "decide")
    loop.run(handle)
    return {
        "damage": state["damage"],
        "dps": _check("dps", state["damage"] / seconds),
        "attacks": state["attacks"],
        "pops": state["pops"],
        "wait_seconds": state["wait_us"] / US_PER_S,
        "remaining_decay": state["decay"],
        "trace": log,
    }
