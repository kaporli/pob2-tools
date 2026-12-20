"""Eclipse resource diagnostic (Dreamer's Wrath benchmark).

Standalone replay of a timestamped trace against explicit parameters. Nothing
here reads a build or assumes a game value; every number is a parameter.

Inputs are Darkness gains (unpenalized, supplied by the caller), Glory gains
(additional to any conversion) and cast attempts, all in integer microseconds
inside ``[0, horizon)``.

Rules:
- A cast activates Eclipse if it is not active and Glory >= ``activation_glory``.
  Glory is then set to the next ``retention_sequence`` value. Only successful
  casts consume the sequence; running out raises. Darkness is not spent.
- With ``end_on_empty_darkness``, a cast at 0 Darkness is refused.
- While active, Darkness gains are scaled by ``active_darkness_gain_factor``
  and drain begins after grace, optionally stepping up each second.
- Glory from Darkness uses the penalized gain, optionally counting overflow.
- Impales are supplied only for Engulfed targets, in fixed one-second bins.
- Eclipse expires at start + ``duration_s``, or when Darkness reaches 0 if
  ``end_on_empty_darkness``. The window is ``[start, end)``.
- Both resources cap at their max; the excess is recorded as wasted.
- Same-timestamp order: expiry, Darkness gains, Glory gains, casts; input
  order breaks remaining ties.
- Other activation blockers are unknown and not modelled.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, fields

from .events import US_PER_S

IMPALE = "engulfed_impales"
DARKNESS, GLORY, CAST = "darkness", "glory", "cast"
SPEND = "spend"  # an Ambushing attack outside Eclipse expends all Darkness; while Eclipse lasts it only counts as consuming it
_ORDER = {DARKNESS: 0, IMPALE: 0, GLORY: 1, SPEND: 1, CAST: 2}
EXPIRY = "expiry"  # trace rows only, not an input kind

ACTIVATED = "activated"
ALREADY_ACTIVE = "already_active"
INSUFFICIENT_GLORY = "insufficient_glory"
INSUFFICIENT_DARKNESS = "insufficient_darkness"
GAINED = "gained"
EXPIRED_DURATION = "expired_duration"
EXPIRED_EMPTY = "expired_empty"


@dataclass(frozen=True)
class EclipseParams:
    horizon_s: float
    activation_glory: float
    retention_sequence: tuple[float, ...]
    duration_s: float
    darkness_drain_per_s: float
    active_darkness_gain_factor: float
    darkness_max: float
    glory_max: float
    end_on_empty_darkness: bool = False
    darkness_start: float = 0.0
    glory_start: float = 0.0
    grace_s: float = 0.0
    drain_step_per_s: float = 0.0
    glory_per_darkness: float = 0.0
    count_overflow: bool = False
    impale_cap_per_s: int = 50  # Impales per second that count toward Darkness (the client's cap: `catalog.darkness.impale_cap_per_s`)

    def __post_init__(self) -> None:
        for f in fields(self):
            value = getattr(self, f.name)
            if f.name in ("end_on_empty_darkness", "count_overflow"):
                if not isinstance(value, bool):
                    raise ValueError(f"{f.name} must be a bool")
                continue
            for v in value if f.name == "retention_sequence" else (value,):
                _check_number(f.name, v)
        if self.horizon_s <= 0 or self.duration_s <= 0:
            raise ValueError("horizon_s and duration_s must be positive")
        if _us(self.horizon_s) < 1 or _us(self.duration_s) < 1:
            raise ValueError("horizon_s and duration_s must be at least 1 us")
        if self.activation_glory > self.glory_max:
            raise ValueError("activation_glory exceeds glory_max")
        if self.darkness_start > self.darkness_max or self.glory_start > self.glory_max:
            raise ValueError("start values exceed their max")
        if any(r > self.glory_max for r in self.retention_sequence):
            raise ValueError("retention value exceeds glory_max")


@dataclass(frozen=True)
class TraceEvent:
    t_us: int
    kind: str
    amount: float = 0.0


@dataclass(frozen=True)
class TraceRow:
    """One processed event or expiry; resource values are after the event."""
    t_us: int
    kind: str
    amount: float
    outcome: str
    active: bool
    darkness: float
    glory: float
    wasted: float = 0.0


@dataclass(frozen=True)
class EclipseResult:
    horizon_us: int
    windows: tuple[tuple[int, int], ...]
    uptime_us: int
    longest_gap_us: int
    activations: int
    refusals: dict[str, int]
    darkness_wasted: float
    glory_wasted: float
    trace: tuple[TraceRow, ...]
    darkness_spent: float = 0.0

    @property
    def uptime_fraction(self) -> float:
        return self.uptime_us / self.horizon_us


def simulate_eclipse(params: EclipseParams, events: list[TraceEvent]) -> EclipseResult:
    horizon = _us(params.horizon_s)
    for e in events:
        _check_event(e, horizon)
    ordered = sorted(enumerate(events), key=lambda p: (p[1].t_us, _ORDER[p[1].kind], p[0]))
    run = _Run(params)
    for _, e in ordered:
        run.advance(e.t_us)
        run.apply(e)
    run.advance(horizon)
    if run.active:
        run.windows.append((run.start, horizon))
    windows = tuple(run.windows)
    gap, prev = 0, 0
    for start, end in windows:
        gap, prev = max(gap, start - prev), end
    gap = max(gap, horizon - prev)
    return EclipseResult(
        horizon_us=horizon, windows=windows, uptime_us=sum(e - s for s, e in windows),
        longest_gap_us=gap, activations=run.activations, refusals=dict(run.refusals),
        darkness_wasted=run.darkness_wasted, glory_wasted=run.glory_wasted,
        trace=tuple(run.trace), darkness_spent=run.darkness_spent)


class _Run:
    def __init__(self, p: EclipseParams) -> None:
        self.p = p
        self.duration_us = _us(p.duration_s)
        self.darkness, self.glory = p.darkness_start, p.glory_start
        self.t_us, self.active, self.start = 0, False, 0
        self.retention_used = self.activations = 0
        self.refusals: dict[str, int] = {}
        self.darkness_wasted = self.glory_wasted = self.darkness_spent = 0.0
        self.windows: list[tuple[int, int]] = []
        self.trace: list[TraceRow] = []
        self.impales: dict[int, int] = {}

    def advance(self, to_us: int) -> None:
        if self.active:
            start_drain = self.start + _us(self.p.grace_s)
            deadline = self.start + self.duration_us
            stop = min(to_us, deadline)
            self.t_us = min(stop, max(self.t_us, start_drain))
            while self.t_us < stop:
                step = (self.t_us - start_drain) // US_PER_S
                rate = self.p.darkness_drain_per_s + step * self.p.drain_step_per_s
                boundary = min(stop, start_drain + (step + 1) * US_PER_S)
                if self.p.end_on_empty_darkness and rate > 0:
                    empty = self.t_us + _ceil_us(self.darkness / rate)
                    if empty <= boundary:
                        self.darkness = 0.0
                        self.expire(empty, EXPIRED_EMPTY)
                        break
                spent = rate * (boundary - self.t_us) / US_PER_S
                self.darkness = max(0.0, self.darkness - spent)
                self.t_us = boundary
            if self.active and deadline <= to_us:
                self.expire(deadline, EXPIRED_DURATION)
        self.t_us = to_us

    def expire(self, end: int, reason: str) -> None:
        self.active = False
        self.windows.append((self.start, end))
        self._row(end, EXPIRY, 0.0, reason)

    def gain_glory(self, amount: float) -> None:
        total = self.glory + amount
        self.glory = min(self.p.glory_max, total)
        self.glory_wasted += total - self.glory

    def apply(self, e: TraceEvent) -> None:
        p = self.p
        if e.kind in (DARKNESS, IMPALE):
            amount = e.amount
            if e.kind == IMPALE:
                bucket = e.t_us // US_PER_S
                used = self.impales.get(bucket, 0)
                amount = min(int(e.amount), p.impale_cap_per_s - used)
                self.impales[bucket] = used + amount
            gain = amount * (p.active_darkness_gain_factor if self.active else 1.0)
            total = self.darkness + gain
            self.darkness = min(p.darkness_max, total)
            self.darkness_wasted += total - self.darkness
            credited = gain if p.count_overflow else max(0.0, gain - (total - self.darkness))
            self.gain_glory(credited * p.glory_per_darkness)
            self._row(e.t_us, e.kind, e.amount, GAINED, total - self.darkness)
        elif e.kind == SPEND:
            if not self.active:
                self.darkness_spent += self.darkness
                self.darkness = 0.0
            self._row(e.t_us, e.kind, 0.0, "counted" if self.active else "spent")
        elif e.kind == GLORY:
            total = self.glory + e.amount
            self.gain_glory(e.amount)
            self._row(e.t_us, e.kind, e.amount, GAINED, total - self.glory)
        else:
            outcome = self._cast(e.t_us)
            if outcome != ACTIVATED:
                self.refusals[outcome] = self.refusals.get(outcome, 0) + 1
            self._row(e.t_us, e.kind, 0.0, outcome)

    def _cast(self, t_us: int) -> str:
        p = self.p
        if self.active:
            return ALREADY_ACTIVE
        if self.glory < p.activation_glory:
            return INSUFFICIENT_GLORY
        if p.end_on_empty_darkness and self.darkness <= 0:
            return INSUFFICIENT_DARKNESS
        if self.retention_used >= len(p.retention_sequence):
            raise ValueError(f"retention_sequence exhausted at activation {self.activations + 1}")
        self.glory = p.retention_sequence[self.retention_used]
        self.retention_used += 1
        self.activations += 1
        self.active, self.start = True, t_us
        return ACTIVATED

    def _row(self, t_us: int, kind: str, amount: float, outcome: str, wasted: float = 0.0) -> None:
        self.trace.append(TraceRow(t_us, kind, amount, outcome, self.active,
                                   self.darkness, self.glory, wasted))


def _check_number(name: str, value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be finite and non-negative")


def _check_event(e: TraceEvent, horizon_us: int) -> None:
    if e.kind not in _ORDER:
        raise ValueError(f"unknown event kind {e.kind!r}")
    if isinstance(e.t_us, bool) or not isinstance(e.t_us, int) or not 0 <= e.t_us < horizon_us:
        raise ValueError(f"event time {e.t_us!r} outside [0, {horizon_us})")
    _check_number("event amount", e.amount)
    if e.kind == IMPALE and int(e.amount) != e.amount:
        raise ValueError("impale count must be integral")
    if e.kind in (CAST, SPEND) and e.amount != 0:
        raise ValueError("cast and spend events carry no amount")


def _us(seconds: float) -> int:
    return int(round(seconds * US_PER_S))


def _ceil_us(seconds: float) -> int:
    us = seconds * US_PER_S
    whole = int(us)
    return whole if us - whole < 1e-6 else whole + 1


def level_13(*, horizon_s: float, retention: tuple[int, ...], count_overflow: bool,
             darkness: float = 30, glory: float = 100, capacity: float = 30) -> EclipseParams:
    """PoE 2 1.0, unmodified grace and drain. Cast events denote completion.

    Assume linear steps in base drain each second. Whether overcapped gains
    generate Glory is a scenario choice, never silently calibrated.
    """
    if any(value not in (0, 40) for value in retention):
        raise ValueError("each activation retains either 0 or 40 Glory")
    return EclipseParams(
        horizon_s=horizon_s, duration_s=horizon_s, activation_glory=100,
        retention_sequence=retention, darkness_drain_per_s=8, drain_step_per_s=8,
        grace_s=3, active_darkness_gain_factor=0.2, end_on_empty_darkness=True,
        darkness_max=capacity, glory_max=100, darkness_start=darkness, glory_start=glory,
        glory_per_darkness=1, count_overflow=count_overflow,
    )
