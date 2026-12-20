"""Survival gate of a geometry run (#82). Opt-in: `geometry.simulate(..., survival=Scenario(...))` calls `evaluate`.

The incoming workload is a declared scenario input: no client file or spec lists what enemies hit with or when, so
every hit (time, damage per type, repeat, source) is stated by the caller. The engine computes what each hit does to the
build's pools, through `incoming.taken_per_hit` (armour, resistances, penetration, overwhelm, expected crit) and the pool
order of `incoming._reduce` (energy shield, then mana when Mind Over Matter is on, then life), and whether the build is
alive when the last target dies. See docs/specs/scenario-geometry.md.

Engine model choices (the client files read here settle none of them):
* Every declared hit lands: evasion is not applied (worst case). Crit is the expected crit effect of `taken_per_hit`.
* Hits and the player's kills at one instant: incoming resolves first. A hit at the very end of the clear time counts,
  and a source hits up to and including the instant it dies.
* Recovery is a declared per-second rate (`Recovery`, default 0), applied continuously between hits and capped at the
  pool. The client mana regeneration of `mana_model.regeneration` may be passed as `mana_per_s`. Life regeneration and
  energy shield recharge are not modeled from client data: they are 0 unless declared.
* Invulnerability windows (`Place.windows`) only stop the player's damage. Incoming hits continue unless the source is
  declared dead.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import incoming

MAX_EXPANDED = 100_000
NOT_MODELED = ("evasion (every hit lands)",
               "life regeneration and energy shield recharge from client data (0 unless declared)",
               "block, suppression, recoup, leech, flasks, damage taken modifiers (see incoming)")


def _int(value, what, lo=0):
    if type(value) is not int or value < lo:
        raise ValueError(f"{what}: expected integer >= {lo}, got {value!r}")
    return value


def _rate(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value < float("inf"):
        raise ValueError(f"{what}: expected a finite number >= 0, got {value!r}")
    return value


@dataclass(frozen=True)
class EnemyHit:
    """One declared enemy hit, or `count` hits `interval_us` apart from `at_us` (route clock, microseconds).
    `source` is a target name at route stop `stop`: its hits only happen from the moment the stop is reached until
    that target dies. Without a source the hits happen on the route clock whatever the targets do."""

    at_us: int
    hit: incoming.Hit
    count: int = 1
    interval_us: int | None = None
    stop: int | None = None
    source: str | None = None

    def __post_init__(self):
        _int(self.at_us, "at_us")
        if not isinstance(self.hit, incoming.Hit):
            raise ValueError("hit must be an incoming.Hit")
        _int(self.count, "count", 1)
        if self.count > 1 and self.interval_us is None:
            raise ValueError("a repeated hit needs interval_us")
        if self.interval_us is not None:
            _int(self.interval_us, "interval_us", 1)
        if (self.stop is None) != (self.source is None):
            raise ValueError("stop and source are declared together")
        if self.stop is not None:
            _int(self.stop, "stop")
            if type(self.source) is not str or not self.source:
                raise ValueError("source must be a non-empty target name")

    def times(self):
        return [self.at_us + i * (self.interval_us or 0) for i in range(self.count)]


@dataclass(frozen=True)
class Workload:
    hits: tuple

    def __post_init__(self):
        if not self.hits or not all(isinstance(h, EnemyHit) for h in self.hits):
            raise ValueError("a workload is a non-empty tuple of EnemyHit")
        if sum(h.count for h in self.hits) > MAX_EXPANDED:
            raise ValueError(f"a workload expands to at most {MAX_EXPANDED} hits")


@dataclass(frozen=True)
class Recovery:
    """Declared recovery per second. Not client data, except a mana figure taken from `mana_model.regeneration`."""

    life_per_s: float = 0
    energy_shield_per_s: float = 0
    mana_per_s: float = 0

    def __post_init__(self):
        for f in self.__dataclass_fields__:
            _rate(getattr(self, f), f)


@dataclass(frozen=True)
class Scenario:
    """The build's pools (`incoming.Defences`; `mana` and `mana_share=100` for Mind Over Matter), the client rules for
    `taken_per_hit`, the declared workload and the declared recovery."""

    defences: incoming.Defences
    rules: object
    workload: Workload
    recovery: Recovery = Recovery()

    def __post_init__(self):
        if not isinstance(self.defences, incoming.Defences) or not isinstance(self.workload, Workload):
            raise ValueError("defences must be Defences and workload a Workload")
        if not isinstance(self.recovery, Recovery):
            raise ValueError("recovery must be a Recovery")


def _active(eh, t, arrivals, kills, end_us):
    if t > end_us:
        return False
    if eh.source is None:
        return True
    # A repeat before the stop is reached is dropped, not shifted to the arrival.
    arrive = arrivals.get(eh.stop)
    return arrive is not None and t >= arrive and t <= kills.get((eh.stop, eh.source), end_us)


def evaluate(scenario, route, arrivals, kills, end_us, clear_complete, clear_reason):
    """Run the workload against the pools over the route clock.

    arrivals: {stop index: time the stop was reached}; kills: {(stop index, target): time it died}; end_us: the end of the
    clear (the last kill, or where an incomplete run stopped). Returns the `survival` dict of the geometry result."""
    d, wl = scenario.defences, scenario.workload
    for eh in wl.hits:
        if eh.source is not None:
            if eh.stop >= len(route.stops) or eh.source not in {p.name for p in route.stops[eh.stop].layout.places}:
                raise ValueError(f"hit source {eh.source!r} is not a target of stop {eh.stop}")
    events = []
    skipped = 0
    for idx, eh in enumerate(wl.hits):
        for t in eh.times():
            if _active(eh, t, arrivals, kills, end_us):
                events.append((t, idx))
            else:
                skipped += 1
    events.sort()
    taken = [incoming.taken_per_hit(d, eh.hit, rules=scenario.rules).taken for eh in wl.hits]
    life, es = float(d.life), float(d.energy_shield)
    mana = [float(d.mana)] if d.mana_share else None
    rec = scenario.recovery
    now = 0
    applied = 0
    died = None
    min_life = life
    for t, idx in events:
        dt = (t - now) / 1_000_000
        now = t
        life = min(d.life, life + rec.life_per_s * dt)
        es = min(d.energy_shield, es + rec.energy_shield_per_s * dt)
        if mana is not None:
            mana[0] = min(d.mana, mana[0] + rec.mana_per_s * dt)
        life, es, _ = incoming._reduce(life, es, {k: v for k, v in taken[idx].items() if v > 0}, mana)
        applied += 1
        min_life = min(min_life, life)
        if life <= 0:
            died = t
            break
    if died is not None:
        gate = False
        reason = f"build dies at {died} us" + (" before the last target dies" if clear_complete else "")
    elif not clear_complete:
        gate, reason = False, f"clear incomplete: {clear_reason}"
    else:
        gate, reason = True, "build is alive when the last target dies"
    return {"modeled": True, "died_at_us": died, "completed": clear_complete and died is None, "practical_gate": gate,
            "reason": reason, "hits_applied": applied, "hits_skipped": skipped, "end_us": end_us,
            "life_left": round(life, 6), "energy_shield_left": round(es, 6),
            "mana_left": None if mana is None else round(mana[0], 6), "min_life": round(min_life, 6),
            "not_modeled": list(NOT_MODELED)}
