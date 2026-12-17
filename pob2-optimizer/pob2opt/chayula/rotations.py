"""Synthetic rotation model: integer ms, integer mana, 1D integer positions."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

ACTIONS = ("attack", "pop", "move", "wait", "curse", "buff", "flask")
RANGED = ("attack", "pop", "curse")
FOREVER = 1 << 62
_FIELDS = ("cost", "lock", "cooldown", "reach", "damage", "per_stack", "need",
           "duration", "uses", "step", "gain")


def _isint(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


@dataclass(frozen=True)
class Spec:
    """One action. cost: mana paid at start. lock: ms from start to impact.
    cooldown: ms from start until reusable. reach: max distance (ranged).
    damage/per_stack: base and per live stack. need: stacks pop requires.
    duration: stack (attack), curse or buff length. uses: -1 unlimited.
    step: max move per action. gain: mana a flask restores."""
    name: str
    cost: int = 0
    lock: int = 0
    cooldown: int = 0
    reach: int = 0
    damage: int = 0
    per_stack: int = 0
    need: int = 0
    duration: int = 0
    uses: int = -1
    step: int = 0
    gain: int = 0

    def __post_init__(self):
        if self.name not in ACTIONS:
            raise ValueError(f"unknown action {self.name!r}")
        for f in _FIELDS:
            v = getattr(self, f)
            if not _isint(v):
                raise TypeError(f"{self.name}.{f} must be int")
            if v < 0 and not (f == "uses" and v == -1):
                raise ValueError(f"{self.name}.{f} must be >= 0")
        if self.name == "flask" and self.uses < 0:
            raise ValueError("finite flask uses required")
        if self.lock < 1:
            raise ValueError(f"{self.name}.lock must be >= 1")
        if self.name == "move" and self.step < 1:
            raise ValueError("move.step must be >= 1")
        if self.name == "pop" and self.need < 1:
            raise ValueError("pop.need must be >= 1")


@dataclass(frozen=True)
class Kit:
    """Loadout. specs holds one Spec per action name. regen is mana per second.
    A buff is always on only with always_on_buff and an explicit synthetic grant ID."""
    specs: tuple
    mana_max: int
    regen: int = 0
    mana0: int = -1
    pos0: int = 0
    max_stacks: int = 0
    curse_pct: int = 0
    buff_pct: int = 0
    auto_curse: bool = False
    always_on_buff: bool = False
    evidence: str = ""

    def __post_init__(self):
        if not all(isinstance(s, Spec) for s in self.specs):
            raise TypeError("specs must be Spec instances")
        names = sorted(s.name for s in self.specs)
        if names != sorted(ACTIONS):
            raise ValueError("specs need exactly one Spec per action")
        object.__setattr__(self, "specs", tuple(sorted(self.specs, key=lambda s: ACTIONS.index(s.name))))
        for f in ("mana_max", "regen", "mana0", "pos0", "max_stacks", "curse_pct", "buff_pct"):
            if not _isint(getattr(self, f)):
                raise TypeError(f"{f} must be int")
        if self.mana0 == -1:
            object.__setattr__(self, "mana0", self.mana_max)
        if min(self.mana_max, self.regen, self.max_stacks, self.curse_pct, self.buff_pct) < 0:
            raise ValueError("negative kit value")
        if not 0 <= self.mana0 <= self.mana_max:
            raise ValueError("mana0 outside 0..mana_max")
        if type(self.auto_curse) is not bool or type(self.always_on_buff) is not bool:
            raise TypeError("boolean flags required")
        if not isinstance(self.evidence, str):
            raise TypeError("evidence must be str")
        if self.always_on_buff and (not self.evidence.startswith("synthetic:") or not self.evidence[10:].strip()):
            raise ValueError("always-on buff needs evidence")


@dataclass(frozen=True)
class State:
    t: int
    mana: int
    carry: int          # regen remainder in mana*ms/1000 units, 0 <= carry < 1000
    pos: int
    ready: tuple        # per action, absolute ms when usable again
    uses: tuple         # per action, remaining uses (-1 unlimited)
    stacks: tuple       # sorted expiry ms of live stacks
    curse_until: int
    buff_until: int


@dataclass(frozen=True)
class Event:
    action: str
    t0: int
    t1: int             # ms the step ended (interrupt time if interrupted)
    outcome: str        # ok, interrupted, out_of_range, fizzle
    damage: int
    mana0: int
    cost: int
    regen: int
    restored: int
    auto_cost: int
    mana1: int          # mana1 == mana0 - cost + regen + restored - auto_cost
    pos0: int
    pos1: int
    tpos: int           # target position at t1 (or at t0 if interrupted)
    stacks: tuple       # live expiries after the step
    expired: tuple      # expiries that lapsed during the step
    traces: tuple       # (effect, start_ms, until_ms) for each activation


def initial(kit: Kit) -> State:
    return State(0, kit.mana0, 0, kit.pos0, (0,) * len(ACTIONS),
                 tuple(s.uses for s in kit.specs), (), 0,
                 FOREVER if kit.always_on_buff else 0)


def _tpos(target: Callable[[int], int], t: int) -> int:
    v = target(t)
    if not _isint(v):
        raise TypeError("target(t) must return int")
    return v


def _check(kit, state, target):
    if not isinstance(kit, Kit) or not isinstance(state, State):
        raise TypeError("kit must be Kit and state must be State")
    if not callable(target):
        raise TypeError("target must be callable")


def _why(kit: Kit, s: State, a: str, tp: int) -> Optional[str]:
    i = ACTIONS.index(a)
    sp = kit.specs[i]
    if s.mana < sp.cost:
        return "mana"
    if s.ready[i] > s.t:
        return "cooldown"
    if s.uses[i] == 0:
        return "uses"
    if a in RANGED and abs(s.pos - tp) > sp.reach:
        return "range"
    if a == "pop" and sum(e > s.t for e in s.stacks) < sp.need:
        return "stacks"
    if a == "curse" and (kit.auto_curse or s.curse_until > s.t):
        return "curse"
    if a == "buff" and s.buff_until > s.t:
        return "buff"
    if a == "move" and s.pos == tp:
        return "there"
    if a == "flask" and s.mana >= kit.mana_max:
        return "full"
    return None


def legal(kit: Kit, state: State, target: Callable[[int], int]) -> tuple:
    _check(kit, state, target)
    tp = _tpos(target, state.t)
    return tuple(a for a in ACTIONS if _why(kit, state, a, tp) is None)


def step(kit: Kit, state: State, action: str, target: Callable[[int], int],
         interrupt: Optional[int] = None) -> tuple:
    _check(kit, state, target)
    if action not in ACTIONS:
        raise ValueError(f"unknown action {action!r}")
    s = state
    tp0 = _tpos(target, s.t)
    why = _why(kit, s, action, tp0)
    if why:
        raise ValueError(f"{action} illegal: {why}")
    i = ACTIONS.index(action)
    sp = kit.specs[i]
    t0, t1 = s.t, s.t + sp.lock
    if interrupt is None:
        t_end = t1
    elif _isint(interrupt) and t0 <= interrupt < t1:
        t_end = interrupt
    else:
        raise ValueError("interrupt must be an int ms inside [start, finish)")
    ready, uses = list(s.ready), list(s.uses)
    ready[i] = t0 + sp.cooldown
    if uses[i] > 0:
        uses[i] -= 1
    mana0 = s.mana
    mana = mana0 - sp.cost
    total = s.carry + kit.regen * (t_end - t0)
    capped = min(kit.mana_max, mana + total // 1000)
    regen, carry, mana = capped - mana, total % 1000, capped
    if mana == kit.mana_max:
        carry = 0
    live = tuple(e for e in s.stacks if e > t_end)
    expired = tuple(e for e in s.stacks if e <= t_end)
    pos, dmg, restored, auto, traces = s.pos, 0, 0, 0, []
    cu, bu, tp1 = s.curse_until, s.buff_until, tp0
    if interrupt is not None:
        out = "interrupted"
    else:
        tp1 = _tpos(target, t1)
        if action in RANGED and abs(s.pos - tp1) > sp.reach:
            out = "out_of_range"
        elif action == "pop" and len(live) < sp.need:
            out = "fizzle"
        else:
            out = "ok"
            if action == "move":
                pos += max(-sp.step, min(sp.step, tp1 - pos))
            elif action == "flask":
                restored = min(sp.gain, kit.mana_max - mana)
                mana += restored
            elif action == "buff":
                bu = t1 + sp.duration
                traces.append(("buff", t1, bu))
            elif action == "curse":
                cu = t1 + sp.duration
                traces.append(("curse", t1, cu))
            elif action in ("attack", "pop"):
                ci = ACTIONS.index("curse")
                cs = kit.specs[ci]
                if (kit.auto_curse and cu <= t1 and ready[ci] <= t1
                        and abs(pos - tp1) <= cs.reach and uses[ci] != 0 and mana >= cs.cost):
                    mana -= cs.cost
                    auto = cs.cost
                    ready[ci] = t1 + cs.cooldown
                    if uses[ci] > 0:
                        uses[ci] -= 1
                    cu = t1 + cs.duration
                    traces.append(("curse", t1, cu))
                if action == "attack":
                    base = sp.damage
                    if kit.max_stacks and sp.duration:
                        live = tuple(sorted(live + (t1 + sp.duration,)))[-kit.max_stacks:]
                else:
                    base = sp.damage + sp.per_stack * len(live)
                    live = ()
                m = (100 + kit.curse_pct if cu > t1 else 100) * (100 + kit.buff_pct if bu > t1 else 100)
                dmg = base * m // 10000
    if mana == kit.mana_max:
        carry = 0
    new = State(t_end, mana, carry, pos, tuple(ready), tuple(uses), live, cu, bu)
    ev = Event(action, t0, t_end, out, dmg, mana0, sp.cost, regen, restored, auto,
               mana, s.pos, pos, tp1, live, expired, tuple(traces))
    return new, ev


def optimum(kit, target, depth):
    """Exact finite decision horizon. Equal states share the best suffix."""
    from functools import lru_cache

    if not _isint(depth) or depth < 0:
        raise ValueError("invalid depth")

    @lru_cache(None)
    def visit(s, left):
        best = (0, ())
        if left:
            for a in legal(kit, s, target):
                nxt, event = step(kit, s, a, target)
                score, path = visit(nxt, left - 1)
                best = max(best, (event.damage + score, (a,) + path))
        return best

    return visit(initial(kit), depth)


@dataclass(frozen=True)
class Policy:
    pop_at: int
    prepare: tuple = ("curse", "buff")

    def __post_init__(self):
        if not _isint(self.pop_at) or self.pop_at < 1:
            raise ValueError("invalid threshold")
        if type(self.prepare) is not tuple or not set(self.prepare) <= {"curse", "buff"}:
            raise ValueError("invalid setup")

    def choose(self, kit, state, target):
        choices = legal(kit, state, target)
        for action in self.prepare:
            if action in choices:
                return action
        if "pop" in choices and len(state.stacks) >= self.pop_at:
            return "pop"
        if "attack" in choices:
            return "attack"
        if "move" in choices and abs(target(state.t) - state.pos) > kit.specs[0].reach:
            return "move"
        for a in ("flask", "pop", "wait"):
            if a in choices:
                return a
        raise ValueError("stalled rotation")


def simulate(kit, policy, target, until=120000):
    if not _isint(until) or until <= 0:
        raise ValueError("invalid window")
    s = initial(kit)
    events = []
    while s.t < until:
        s, ev = step(kit, s, policy.choose(kit, s, target), target)
        events.append(ev)
    return tuple(events)


def ledger(kit, events, target, until):
    """Verify every action, then count starts and impacts strictly before until."""
    if not _isint(until) or until <= 0:
        raise ValueError("invalid window")
    s = initial(kit)
    counts = dict.fromkeys(ACTIONS, 0)
    damage = dict.fromkeys(("attack", "pop"), 0)
    paid = recovered = triggered = 0
    uptime = {"buff": 0, "curse": 0}
    for e in events:
        interrupt = e.t1 if e.outcome == "interrupted" else None
        nxt, expected = step(kit, s, e.action, target, interrupt)
        if expected != e:
            raise ValueError("inconsistent timeline")
        if s.t < until:
            counts[e.action] += 1
            paid += e.cost
            for key, end in (("buff", s.buff_until), ("curse", s.curse_until)):
                uptime[key] += max(0, min(e.t1, end, until) - s.t)
            if e.t1 < until:
                if e.action in damage:
                    damage[e.action] += e.damage
                paid += e.auto_cost
                triggered += int(kit.auto_curse and bool(e.traces) and e.action in damage)
                recovered += e.regen + e.restored
            else:
                # Whole mana credited through the last included integer tick.
                recovered += min(kit.mana_max - s.mana + e.cost,
                                 (s.carry + kit.regen * (until - 1 - s.t)) // 1000)
        s = nxt
    if s.t < until:
        raise ValueError("incomplete timeline")
    return dict(counts=counts, damage=damage, paid=paid, recovered=recovered,
                mana=kit.mana0 + recovered - paid, triggered=triggered, uptime=uptime)
