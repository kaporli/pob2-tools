"""Deterministic encounter replay of pre-resolved actions in integer units.

The caller supplies damage, costs and timing. Buff requirements gate casting.
An optional flat impact bonus checks a named buff at impact time. Neither
mechanism infers rules from a skill name. Timed states have exclusive ends.

An action may carry an explicit finite plan of secondary hits. A ``contact``
follows an accepted primary impact. An ``on_hit`` explosion follows the
primary and every connected contact. An ``on_kill`` explosion follows the
primary or a contact that kills its target. Explosions never trigger anything
and contacts never trigger contacts. Secondary events run in the impact phase,
ordered by scheduling: contacts in plan order, then explosions in plan order.
Records of an action with a plan carry unique event ids and the id of the
event that triggered them. Each secondary hit is counted once in the totals.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace
from itertools import count

from .events import DEFAULT_MAX_EVENTS, DECIDE, IMPACT, EventLimitExceeded, EventLoop
from .payment import Balance
from .periodic import PeriodicEffects

Pairs = tuple[tuple[str, int], ...]
SCORE_WINDOW_US = 120_000_000
SECONDARY_KINDS = ("contact", "on_hit", "on_kill")


@dataclass(frozen=True)
class Actor:
    mana: int
    ready_us: int = 0
    cooldowns: Pairs = ()
    weapon_set: int = 1
    buffs: Pairs = ()
    summons: Pairs = ()
    mana_max: int | None = None
    mana_reserved: int = 0
    mana_regen_per_s: int = 0
    mana_remainder: int = 0  # millionths of a mana point
    mana_subunit: int = 0  # sixtieths of a millionth
    recharges: tuple[tuple[str, tuple[int, ...]], ...] = ()


@dataclass(frozen=True)
class Target:
    name: str
    hp: int
    debuffs: Pairs = ()


@dataclass(frozen=True)
class Secondary:
    kind: str
    target: str
    damage: int
    delay_us: int = 0
    source: str = ""
    before_mitigation: int | None = None


@dataclass(frozen=True)
class Action:
    at_us: int
    skill: str
    target: str
    damage: int
    duration_us: int
    delay_us: int = 0
    cooldown_us: int = 0
    cost: int = 0
    ticks: int = 0
    interval_us: int = 0
    tick_damage: int = 0
    required_buff: str = ""
    impact_buff: str = ""
    impact_bonus: int = 0
    effect_id: str = ""
    effect_mode: str = "stack"
    stored_uses: int = 1
    mana_per_minute: int = 0
    secondary: tuple[Secondary, ...] = ()
    before_mitigation: int | None = None


@dataclass(frozen=True)
class Record:
    time_us: int
    kind: str
    skill: str
    target: str
    raw: int = 0
    effective: int = 0
    mana_spent: int = 0
    effect_id: str = ""
    before_mitigation: int | None = None
    event_id: int = 0   # unique and positive when the action has a secondary plan
    parent_id: int = 0  # event_id of the triggering record, 0 for a primary impact
    owner: str = ""     # skill that owns the damage of a secondary hit


@dataclass(frozen=True)
class Result:
    trace: tuple[Record, ...]
    actor: Actor
    targets: tuple[Target, ...]
    end_us: int
    raw: int
    effective: int
    scored: int
    drained_units: int = 0


class _Done(Exception):
    pass


def _int(value, what, low=0):
    if type(value) is not int or value < low:
        raise ValueError("invalid %s: %r" % (what, value))
    return value


def _str(value, what):
    if not isinstance(value, str) or (not value and what not in ("required_buff", "impact_buff")):
        raise ValueError("invalid %s: %r" % (what, value))
    return value


def _pairs(pairs, what):
    if not isinstance(pairs, tuple):
        raise ValueError("invalid %s" % what)
    out = {}
    for item in pairs:
        if not isinstance(item, tuple) or len(item) != 2:
            raise ValueError("invalid %s entry: %r" % (what, item))
        name = _str(item[0], what)
        if name in out:
            raise ValueError("duplicate %s name %r" % (what, name))
        out[name] = _int(item[1], what)
    return out


def _live(state, end):
    return tuple((n, e) for n, e in state.items() if e > end)


def _secondaries(plan, hp):
    """Validate a plan. Return the most events it can schedule."""
    if not isinstance(plan, tuple):
        raise ValueError("invalid secondary plan")
    contacts = explosions = 0
    for s in plan:
        if not isinstance(s, Secondary):
            raise ValueError("secondary must be a Secondary")
        if type(s.kind) is not str or s.kind not in SECONDARY_KINDS:
            raise ValueError("invalid secondary kind: %r" % (s.kind,))
        if _str(s.target, "secondary target") not in hp:
            raise ValueError("unknown secondary target %r" % (s.target,))
        if s.source != "":
            _str(s.source, "source")
        if s.before_mitigation is not None:
            _int(s.before_mitigation, "pre-mitigation hit")
        _int(s.damage, "secondary damage")
        _int(s.delay_us, "secondary delay_us")
        if s.kind == "contact":
            contacts += 1
        else:
            explosions += 1
    # Each explosion can follow the primary and every contact.
    return contacts + explosions * (contacts + 1)


def simulate(actor, targets, actions, limit_us, *, max_events=DEFAULT_MAX_EVENTS) -> Result:
    """Replay once. Process limit effects. Score effective damage in [0, 120s)."""
    _int(limit_us, "limit_us")
    _int(max_events, "max_events", 1)
    if not isinstance(actor, Actor):
        raise ValueError("actor must be an Actor")
    balance = Balance(actor)
    _int(actor.ready_us, "ready_us")
    _int(actor.weapon_set, "weapon_set", 1)
    cooldowns = _pairs(actor.cooldowns, "cooldown")
    pending = {}
    if not isinstance(actor.recharges, tuple):
        raise ValueError("invalid recharge schedule")
    for entry in actor.recharges:
        if not isinstance(entry, tuple) or len(entry) != 2:
            raise ValueError("invalid recharge entry")
        name, times = entry
        _str(name, "skill")
        if name in cooldowns or name in pending or not isinstance(times, tuple) or not times:
            raise ValueError("inconsistent recharge schedule")
        for t in times:
            _int(t, "recharge time", 1)
        if any(a >= b for a, b in zip(times, times[1:])):
            raise ValueError("recharge times must increase")
        pending[name] = deque(times)
    profiles = {}
    buffs = _pairs(actor.buffs, "buff")
    summons = _pairs(actor.summons, "summon")
    hp, debuffs = {}, {}
    for t in targets:
        if not isinstance(t, Target):
            raise ValueError("target must be a Target")
        if _str(t.name, "target name") in hp:
            raise ValueError("duplicate target %r" % t.name)
        hp[t.name] = _int(t.hp, "hp", 1)
        debuffs[t.name] = _pairs(t.debuffs, "debuff")
    if not hp:
        raise ValueError("expected at least one target")
    loop = EventLoop(limit_us, max_events=max_events)
    effects = PeriodicEffects(loop)
    explosions = {}
    planned = 0
    for index, a in enumerate(actions):
        if index >= max_events:
            raise EventLimitExceeded("action script exceeds event budget")
        if not isinstance(a, Action):
            raise ValueError("action must be an Action")
        _str(a.skill, "skill")
        _str(a.required_buff, "required_buff")
        _str(a.impact_buff, "impact_buff")
        _int(a.impact_bonus, "impact_bonus")
        if a.impact_bonus and not a.impact_buff:
            raise ValueError("impact bonus requires an impact buff")
        if _str(a.target, "target") not in hp:
            raise ValueError("unknown target %r" % (a.target,))
        for v, n in ((a.at_us, "at_us"), (a.damage, "damage"), (a.delay_us, "delay_us"),
                     (a.cooldown_us, "cooldown_us"), (a.cost, "cost"), (a.ticks, "ticks"),
                     (a.tick_damage, "tick_damage")):
            _int(v, n)
        _int(a.duration_us, "duration_us", 1)
        _int(a.interval_us, "interval_us", 1 if a.ticks > 0 else 0)

        _int(a.mana_per_minute, "mana_per_minute")
        _int(a.stored_uses, "stored_uses", 1)
        profile = (a.stored_uses, a.cooldown_us if a.stored_uses > 1 else None)
        if profiles.setdefault(a.skill, profile) != profile:
            raise ValueError("inconsistent recharge profile")
        if a.stored_uses > 1:
            if not a.cooldown_us or a.skill in cooldowns:
                raise ValueError("stored uses require a positive serial cooldown")
            if len(pending.setdefault(a.skill, deque())) > a.stored_uses:
                raise ValueError("too many pending recharges")
        elif a.skill in pending:
            raise ValueError("single-use skill with pending recharges")
        if a.before_mitigation is not None:
            _int(a.before_mitigation, "pre-mitigation hit")
        effects.validate(a)
        planned += _secondaries(a.secondary, hp)
        if index + 1 + planned > max_events:
            raise EventLimitExceeded("secondary plans exceed event budget")
        if a.secondary:
            explosions[id(a)] = tuple(s for s in a.secondary if s.kind != "contact")
        if a.at_us < limit_us:
            loop.schedule(a.at_us, DECIDE, "decide", a)

    ready = actor.ready_us
    trace = []
    raw = effective = scored = 0
    living = len(hp)
    ids = count(1)

    def hit(now, kind, skill, target, damage, effect_id, event_id=0, parent_id=0, owner="", before=None):
        nonlocal living, raw, effective, scored
        if hp[target] <= 0:
            return False
        eff = min(damage, hp[target])
        hp[target] -= eff
        trace.append(Record(now, kind, skill, target, damage, eff, effect_id=effect_id,
                            event_id=event_id, parent_id=parent_id, owner=owner, before_mitigation=before))
        raw += damage
        effective += eff
        if now < SCORE_WINDOW_US:
            scored += eff
        if hp[target] == 0:
            living -= 1
            if not living:
                raise _Done
        return hp[target] > 0

    def follow(now, a, parent, killed, contacts):
        """Schedule the secondaries triggered by one connected hit."""
        for s in (a.secondary if contacts else ()):
            if s.kind == "contact":
                loop.schedule(now + s.delay_us, IMPACT, "secondary", (a, s, next(ids), parent))
        for s in explosions[id(a)]:
            if s.kind == "on_hit" or (killed and s.kind == "on_kill"):
                loop.schedule(now + s.delay_us, IMPACT, "secondary", (a, s, next(ids), parent))

    def handle(event):
        nonlocal ready
        now, p = loop.now_us, event.payload
        if event.kind == "decide":
            a = p
            queue = pending.get(a.skill)
            while queue and queue[0] <= now:
                queue.popleft()
            ok = (hp[a.target] > 0 and now >= ready
                  and now >= cooldowns.get(a.skill, 0)
                  and (queue is None or len(queue) < a.stored_uses)
                  and (not a.required_buff or buffs.get(a.required_buff, 0) > now))
            if not ok or not balance.try_start(now, a.cost, a.mana_per_minute, a.duration_us):
                trace.append(Record(now, "skip", a.skill, a.target))
                return
            ready = now + a.duration_us
            if queue is not None:
                queue.append((queue[-1] if queue else now) + a.cooldown_us)
            elif a.cooldown_us:
                cooldowns[a.skill] = now + a.cooldown_us
            trace.append(Record(now, "cast", a.skill, a.target, mana_spent=a.cost))
            loop.schedule(now + a.duration_us + a.delay_us, IMPACT, "impact", a)
        elif event.kind == "impact":
            bonus = p.impact_bonus if buffs.get(p.impact_buff, 0) > now else 0
            accepted = hp[p.target] > 0
            eid = next(ids) if p.secondary else 0
            alive = hit(now, "impact", p.skill, p.target, p.damage + bonus, p.effect_id, eid, before=p.before_mitigation)
            if accepted and eid:
                follow(now, p, eid, hp[p.target] == 0, True)
            if alive and p.ticks > 0:
                effects.apply(p)
        elif event.kind == "secondary":
            a, s, eid, parent = p
            accepted = hp[s.target] > 0
            hit(now, s.kind, a.skill, s.target, s.damage, "", eid, parent, s.source or a.skill, s.before_mitigation)
            if accepted and s.kind == "contact":
                follow(now, a, eid, hp[s.target] == 0, False)
        else:
            effects.tick(p, hit)

    end = limit_us
    try:
        loop.run(handle)
    except _Done:
        end = loop.now_us
    balance.advance(end)
    whole, remainder, subunit = balance.parts()
    maximum = actor.mana_max
    if maximum is None and (subunit or remainder):
        maximum = actor.mana
    recharges = tuple((name, tuple(t for t in q if t > end))
                      for name, q in pending.items() if q and q[-1] > end)
    return Result(
        trace=tuple(trace),
        actor=replace(actor, mana=whole, mana_remainder=remainder, ready_us=ready,
                      mana_subunit=subunit, recharges=recharges, mana_max=maximum,
                      cooldowns=_live(cooldowns, end), buffs=_live(buffs, end),
                      summons=_live(summons, end)),
        targets=tuple(Target(name, health, _live(debuffs[name], end)) for name, health in hp.items()),
        end_us=end, raw=raw, effective=effective, scored=scored,
        drained_units=balance.drained_units)
