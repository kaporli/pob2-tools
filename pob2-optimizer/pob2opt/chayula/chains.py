"""Synthetic chain resolution for one owner on a finite target set.

Inputs are synthetic parameters, not rules. Time is integer ms, amounts and
distances are exact Fractions (squared distances, no roots). Conventions:
a stack with expiry <= t is expired at t, before any event at t. Within a
step, applications precede pops, then damage. Target IDs break ties. Lethal targets
are batched per wave and marked dead before recipients are chosen, so a
dying target never receives, and each target dies once. Recipient: nearest
alive target within range (boundary counts), ties by id. Transfer and
consumption come from rules.consumption_trace. Blasts use a damage-per-consumed-unit coefficient and hit only alive
targets in range and are applied after the wave's transfers. Pops consume
all stored amount and deal it as damage. Both orders are unresolved, so
alternatives() runs both and flags disagreement.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import islice
from types import MappingProxyType

from .contact import Stack
from .rules import ORDERS, consumption_trace

OWNER = "owner"
MAX_TARGETS = 64
MAX_EVENTS = 256
KINDS = ("pop", "damage")
_ZERO = Fraction(0)


class ChainError(ValueError):
    """Invalid synthetic input."""


def _bounded(rows, limit):
    values = tuple(islice(rows, limit + 1))
    if len(values) > limit:
        raise ChainError("finite domain exceeded")
    return values


def _q(x, where, lo=None):
    if isinstance(x, (bool, float)):
        raise ChainError(f"{where}: use int, str or Fraction")
    try:
        v = Fraction(x)
    except (TypeError, ValueError, ZeroDivisionError) as exc:
        raise ChainError(f"{where}: not a rational") from exc
    if lo is not None and v < lo:
        raise ChainError(f"{where}: out of range")
    return v


def _ms(x, where):
    if type(x) is not int or x < 0:
        raise ChainError(f"{where}: non-negative integer ms required")
    return x


@dataclass(frozen=True, slots=True)
class Target:
    tid: str
    pos: tuple
    health: Fraction

    def __post_init__(self):
        s = object.__setattr__
        if not isinstance(self.tid, str) or not self.tid.strip():
            raise ChainError("tid: non-empty string required")
        if not isinstance(self.pos, tuple) or len(self.pos) != 2:
            raise ChainError("pos: (x, y) tuple required")
        s(self, "pos", tuple(_q(v, "pos") for v in self.pos))
        s(self, "health", _q(self.health, "health"))
        if self.health <= 0:
            raise ChainError("health: must start positive")


@dataclass(frozen=True, slots=True)
class Ev:
    t: int
    kind: str
    target: str
    amount: Fraction = _ZERO

    def __post_init__(self):
        _ms(self.t, "t")
        if self.kind not in KINDS:
            raise ChainError(f"kind must be one of {KINDS}")
        object.__setattr__(self, "amount", _q(self.amount, "amount", 0))


@dataclass(frozen=True, slots=True)
class Entry:
    time: int
    wave: int
    kind: str       # expire pop pop_empty pop_dead damage damage_dead death blast
    target: str
    other: str      # recipient for death, blast source for blast
    stored: Fraction    # owner's stored amount on target when resolved
    moved: Fraction     # amount handed to the recipient
    consumed: Fraction
    damage: Fraction
    health: Fraction    # target health after the entry
    steps: tuple        # consumption_trace steps for deaths
    flags: tuple


@dataclass(frozen=True, slots=True)
class Result:
    order: str
    ledger: tuple
    health: tuple       # ((id, health), ...)
    stored: tuple       # ((id, stored), ...)
    stacks: tuple       # timed Stack records, expiry kept per stack
    dead: tuple
    pending: tuple      # lethal but unresolved after a failure
    transferred: Fraction
    flags: frozenset
    failure: str | None
    diagnostic_only: bool = True


@dataclass(frozen=True, slots=True)
class Alternatives:
    results: object
    order_sensitive: bool
    flags: frozenset


def run(targets, stacks, events, order, *, transfer, radius, blast,
        blast_radius, until=None, max_waves=8, owner=OWNER,
        transfer_before_batch=False):
    """Optionally exclude this tick's applications from the first transfer read.

    Only for transfer before consumption. All stacks still fuel the blast.
    Later waves see transfers already made by earlier waves.
    """
    if type(transfer_before_batch) is not bool or (
            transfer_before_batch and order != "transfer_then_consume"):
        raise ChainError("early transfer requires transfer_then_consume")
    if not isinstance(owner, str) or not owner.strip():
        raise ChainError("owner required")
    if order not in ORDERS:
        raise ChainError(f"order must be one of {ORDERS}")
    targets, events = _bounded(targets, MAX_TARGETS), _bounded(events, MAX_EVENTS)
    if not 0 < len(targets) <= MAX_TARGETS or len(events) > MAX_EVENTS:
        raise ChainError("finite domain exceeded")
    if type(max_waves) is not int or not 1 <= max_waves <= MAX_TARGETS:
        raise ChainError("max_waves: 1..MAX_TARGETS")
    frac = _q(transfer, "transfer", 0)
    if frac > 1:
        raise ChainError("transfer: out of range")
    r2, b2 = _q(radius, "radius", 0) ** 2, _q(blast_radius, "blast_radius", 0) ** 2
    dmg = _q(blast, "blast", 0)
    hp, pos = {}, {}
    for g in targets:
        if not isinstance(g, Target) or g.tid in hp:
            raise ChainError("bad or duplicate target")
        hp[g.tid], pos[g.tid] = g.health, g.pos
    book, applications = [], {}
    for index, s in enumerate(stacks):
        if index >= MAX_EVENTS:
            raise ChainError("too many stacks")
        if (not isinstance(s, Stack) or s.owner != owner or s.target not in hp
                or type(s.applied) is not int or type(s.expiry) is not int
                or s.applied < 0 or not isinstance(s.instance, str) or not s.instance
                or s.expiry <= s.applied or _q(s.magnitude, "magnitude") <= 0):
            raise ChainError("invalid stack")
        applications.setdefault(s.applied, []).append(replace(s, magnitude=Fraction(s.magnitude)))
    if any(not isinstance(e, Ev) or e.target not in hp for e in events):
        raise ChainError("invalid event")
    by_t = {t: [] for t in applications}
    for _, e in sorted(enumerate(events), key=lambda p: (
            p[1].t, KINDS.index(p[1].kind), p[1].target, p[0])):
        by_t.setdefault(e.t, []).append(e)
    if until is not None:
        _ms(until, "until")
        if by_t and until < max(by_t):
            raise ChainError("until: before the last event")
        by_t.setdefault(until, [])

    dead, ledger, flags, moved, failure = set(), [], set(), [_ZERO], [None]

    def d2(a, b):
        (ax, ay), (bx, by) = pos[a], pos[b]
        return (ax - bx) ** 2 + (ay - by) ** 2

    def stored(tid):
        return sum((s.magnitude for s in book if s.target == tid), _ZERO)

    def log(t, wave, kind, tid, other="", held=_ZERO, mv=_ZERO, used=_ZERO,
            damage=_ZERO, steps=(), fl=()):
        ledger.append(Entry(t, wave, kind, tid, other, held, mv, used, damage,
                            hp[tid], steps, tuple(sorted(fl))))
        flags.update(fl)

    def expire(t):
        for s in sorted((s for s in book if s.expiry <= t),
                        key=lambda s: (s.expiry, s.target, s.instance)):
            held = stored(s.target)
            book.remove(s)
            log(s.expiry, 0, "expire", s.target, held=held)

    def pop(t, tid):
        if tid in dead:
            return log(t, 0, "pop_dead", tid)
        s = stored(tid)
        book[:] = [x for x in book if x.target != tid]
        hp[tid] -= s
        log(t, 0, "pop" if s else "pop_empty", tid, held=s, used=s, damage=s)

    def hit(t, tid, amount):
        if tid in dead:
            return log(t, 0, "damage_dead", tid)
        hp[tid] -= amount
        log(t, 0, "damage", tid, held=stored(tid), damage=amount)

    def wave(t, n, dying):
        dead.update(dying)
        power = {}
        for d in dying:
            s = stored(d)
            near = sorted((d2(d, r), r) for r in hp
                          if r not in dead and d2(d, r) <= r2)
            best = near[0] if near else None
            early = transfer_before_batch and n == 0
            mine = sorted((x for x in book if x.target == d and
                           (not early or x.applied < t)),
                          key=lambda x: (x.expiry, x.instance))
            basis = sum((x.magnitude for x in mine), _ZERO)
            tr = consumption_trace(basis, frac, order, 1 if best else 0)
            consumed = s
            if tr["stored_final"] != 0 or not 0 <= tr["per_survivor"] <= basis:
                raise ChainError("inconsistent transfer or partial consumption")
            power[d] = consumed * dmg
            fl = set()
            if early:
                fl.add("transfer_before_batch")
            if best and best[0] == r2:
                fl.add("range_boundary")
            if best and len(near) > 1 and near[1][0] == best[0]:
                fl.add("recipient_tie")
            ratio = tr["per_survivor"] / basis if basis else _ZERO
            book[:] = [x for x in book if x.target != d]
            if best and ratio:
                for index, x in enumerate(mine):
                    book.append(Stack(owner, best[1], t, x.expiry,
                                      x.magnitude * ratio,
                                      f"{len(d)}:{d}:{index}:{x.instance}>{best[1]}"))
                moved[0] += tr["per_survivor"]
            steps = tuple(tr["steps"])
            if early and basis != s:
                steps = (steps[0], ("apply", s), steps[1])
            log(t, n, "death", d, best[1] if best else "", s,
                tr["per_survivor"], consumed, steps=steps, fl=fl)
        for d in dying:
            if not power[d]:
                continue
            for r in sorted(hp):
                if r not in dead and d2(d, r) <= b2:
                    hp[r] -= power[d]
                    log(t, n, "blast", r, d, stored(r), damage=power[d],
                        fl={"blast_boundary"} if d2(d, r) == b2 else ())

    def settle(t):
        n = 0
        while True:
            dying = sorted(r for r in hp if r not in dead and hp[r] <= 0)
            if not dying:
                return True
            if n >= max_waves:
                failure[0] = "wave_limit"
                flags.add("wave_limit")
                return False
            wave(t, n, dying)
            n += 1

    for t in sorted(by_t):
        expire(t)
        for s in sorted(applications.get(t, ()), key=lambda a: (
                a.target, a.expiry, a.instance, a.magnitude)):
            if s.target in dead:
                log(t, 0, "apply_dead", s.target)
                continue
            book.append(s)
            log(t, 0, "apply", s.target, held=stored(s.target))
        for e in by_t[t]:
            pop(t, e.target) if e.kind == "pop" else hit(t, e.target, e.amount)
        if not settle(t):
            break
    pend = tuple(sorted(r for r in hp if r not in dead and hp[r] <= 0))
    final = tuple(sorted(book, key=lambda s: (s.target, s.expiry, s.instance)))
    return Result(order, tuple(ledger), tuple(sorted(hp.items())),
                  tuple((r, stored(r)) for r in sorted(hp)), final,
                  tuple(sorted(dead)), pend, moved[0], frozenset(flags),
                  failure[0])


def _signature(res):
    return (res.health, res.dead, res.pending, res.failure, res.transferred,
            tuple((s.target, s.expiry, s.magnitude) for s in res.stacks))


def alternatives(targets, stacks, events, **kw):
    """Run both registered orders. order_sensitive marks any disagreement."""
    targets = _bounded(targets, MAX_TARGETS)
    stacks, events = _bounded(stacks, MAX_EVENTS), _bounded(events, MAX_EVENTS)
    res = {o: run(targets, stacks, events, o, **kw) for o in ORDERS}
    a, b = (res[o] for o in ORDERS)
    differ = _signature(a) != _signature(b)
    flags = a.flags | b.flags | {"unresolved_consumption_order"} | (frozenset({"order_sensitive"}) if differ
                                 else frozenset())
    return Alternatives(MappingProxyType(res), differ, frozenset(flags))


def from_hits(result, params, owner=OWNER):
    """Adapt one #156 direct-hit bound. Pass manual pops to run separately.

    Reconstruct applications from hit deltas to retain stacks which expired
    before the end of the contact ledger. Contact timestamps are absolute.
    """
    stacks, events = [], []
    for row in result.steps:
        if row.owner != owner or row.kind.startswith("pop"):
            raise ChainError("expected single-owner hits before manual processing")
        if row.kind != "hit":
            continue
        if row.after > row.before:
            stacks.append(Stack(owner, row.target, row.time, row.time + params.duration_ms,
                                row.after - row.before, row.instance))
        events.append(Ev(row.time, "damage", row.target, row.post_mitigation))
    return tuple(stacks), tuple(events)
