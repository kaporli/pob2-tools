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
  energy shield recharge are 0 unless declared; `Recovery.from_report` takes them from `recovery_model` (client data, opt-in).
* Energy shield recharge (`energy_shield_recharge_per_s`, `energy_shield_recharge_delay_s`): it adds the rate per second
  once the delay has passed since the last hit that took energy shield or life, and runs until the pool is full or the
  next such hit. A hit that only takes Mana (Mind Over Matter) does not restart it. Before the first hit the delay counts
  from the start of the clock. The rate is linear, not a share of what is missing.
* `life_left`, `energy_shield_left` and `mana_left` are the values at `end_us` (recovery runs on after the last hit).
* Evasion (`Scenario.evasion`, opt-in): each hit is scaled by its chance to land, `1 - incoming.evade_chance`, an expected
  value and not a roll. A hit with any chance to land restarts the recharge delay (worst case for recharge). Block and
  deflection are applied only when the caller's `incoming.Defences` carries them (the opt-in of docs/specs/defence-stats.md, #316,
  built from client rows by `combat.defence_taken`): each hit's damage is scaled by `Incoming.damage_chance` and a block gives back
  its average gain (`block_gain` x block chance) after the hit. The client files hold the caps and magnitudes
  (`object_inherent_base_maximum_block_%`, `BasePercentDamageDeflected`), not a chance, so without those fields none is applied.
  Recoup is not applied in the timeline.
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
    energy_shield_recharge_per_s: float = 0
    energy_shield_recharge_delay_s: float = 0
    from_client: bool = False

    def __post_init__(self):
        for f in self.__dataclass_fields__:
            if f != "from_client":
                _rate(getattr(self, f), f)
        if type(self.from_client) is not bool:
            raise ValueError("from_client must be a bool")

    @classmethod
    def from_report(cls, report, mana_per_s=0):
        """The recovery of a `recovery_model.report`: client Life regeneration and Energy Shield recharge with its delay."""
        return cls(life_per_s=report["life_regeneration"], mana_per_s=mana_per_s,
                   energy_shield_recharge_per_s=report["energy_shield_recharge"],
                   energy_shield_recharge_delay_s=report["energy_shield_recharge_delay_s"], from_client=True)


@dataclass(frozen=True)
class Scenario:
    """The build's pools (`incoming.Defences`; `mana` and `mana_share=100` for Mind Over Matter), the client rules for
    `taken_per_hit`, the declared workload and the declared recovery."""

    defences: incoming.Defences
    rules: object
    workload: Workload
    recovery: Recovery = Recovery()
    evasion: bool = False

    def __post_init__(self):
        if not isinstance(self.defences, incoming.Defences) or not isinstance(self.workload, Workload):
            raise ValueError("defences must be Defences and workload a Workload")
        if not isinstance(self.recovery, Recovery):
            raise ValueError("recovery must be a Recovery")
        if type(self.evasion) is not bool:
            raise ValueError("evasion must be a bool")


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
    hits = [incoming.taken_per_hit(d, eh.hit, rules=scenario.rules) for eh in wl.hits]
    # Expected value: each type is scaled by the chance the hit lands. The crit chance in `taken` already includes crit
    # confirmation (chance x (1 - evade), as typed-hit/3). Without `evasion` every hit lands.
    taken = [{k: v * (1 - h.evade_chance / 100) for k, v in h.taken.items()} if scenario.evasion else h.taken for h in hits]
    # Opt-in block and deflection (a `Defences` with those fields): the share of the damage that gets through. 100 changes nothing.
    taken = [{k: v * h.damage_chance / 100 for k, v in tk.items()} if h.damage_chance != 100 else tk for tk, h in zip(taken, hits)]
    block_gain = incoming._opt(d, "block_gain", (0, 0, 0))
    gains = [tuple(g * h.block_chance / 100 for g in block_gain) if any(block_gain) and h.block_chance else None for h in hits]
    life, es = float(d.life), float(d.energy_shield)
    mana = [float(d.mana)] if d.mana_share else None
    rec = scenario.recovery
    now = 0
    delay_us = round(rec.energy_shield_recharge_delay_s * 1_000_000)
    since = 0  # the clock time the recharge delay counts from: the last hit that took energy shield or life
    applied = 0
    died = None
    min_life = life
    for t, idx in events:
        dt = (t - now) / 1_000_000
        prev, now = now, t
        life = min(d.life, life + rec.life_per_s * dt)
        es = min(d.energy_shield, es + rec.energy_shield_per_s * dt)
        if rec.energy_shield_recharge_per_s:
            # the recharge runs over the part of the gap that is after `since + delay`
            gained = rec.energy_shield_recharge_per_s * max(0, t - max(prev, since + delay_us)) / 1_000_000
            es = min(d.energy_shield, es + gained)
        if mana is not None:
            mana[0] = min(d.mana, mana[0] + rec.mana_per_s * dt)
        before = (life, es)
        life, es, _ = incoming._reduce(life, es, {k: v for k, v in taken[idx].items() if v > 0}, mana, getattr(d, "bypass", ()))
        if (life, es) != before:
            since = t
        min_life = min(min_life, life)  # lowest right after the hit, before a block gives anything back
        if gains[idx] is not None and life > 0:
            life = min(d.life, life + gains[idx][0])
            es = min(d.energy_shield, es + gains[idx][2])
            if mana is not None:
                mana[0] = min(d.mana, mana[0] + gains[idx][1])
        applied += 1
        if life <= 0:
            died = t
            break
    if died is None and end_us > now:
        # values at end_us: recovery runs on from the last hit
        gap = (end_us - now) / 1_000_000
        life = min(d.life, life + rec.life_per_s * gap)
        es = min(d.energy_shield, es + rec.energy_shield_per_s * gap)
        if rec.energy_shield_recharge_per_s:
            es = min(d.energy_shield, es + rec.energy_shield_recharge_per_s * max(0, end_us - max(now, since + delay_us)) / 1_000_000)
        if mana is not None:
            mana[0] = min(d.mana, mana[0] + rec.mana_per_s * gap)
    if died is not None:
        gate = False
        reason = f"build dies at {died} us" + (" before the last target dies" if clear_complete else "")
    elif not clear_complete:
        gate, reason = False, f"clear incomplete: {clear_reason}"
    else:
        gate, reason = True, "build is alive when the last target dies"
    out = {"modeled": True, "died_at_us": died, "completed": clear_complete and died is None, "practical_gate": gate,
            "reason": reason, "hits_applied": applied, "hits_skipped": skipped, "end_us": end_us,
            "life_left": round(life, 6), "energy_shield_left": round(es, 6),
            "mana_left": None if mana is None else round(mana[0], 6), "min_life": round(min_life, 6),
            "not_modeled": list(NOT_MODELED)}
    if rec.from_client or rec.energy_shield_recharge_per_s or scenario.evasion or getattr(rec, "flasks", False):
        # Only an opted-in run reports these keys; the default result is unchanged.
        out["recovery"] = {"life_per_s": rec.life_per_s, "energy_shield_recharge_per_s": rec.energy_shield_recharge_per_s,
                           "energy_shield_recharge_delay_s": rec.energy_shield_recharge_delay_s,
                           "from_client": rec.from_client,
                           **({"flasks": True, "mana_per_s": rec.mana_per_s} if getattr(rec, "flasks", False) else {})}
        out["avoidance"] = {"evasion": scenario.evasion,
                            "block": "expected share of each hit" if incoming._opt(d, "block", ()) else "off: no block chance is computed from client data",
                            "deflection": ("expected share of each hit" if incoming._opt(d, "deflection", 0)
                                           else "off: no deflection chance is computed from client data")}
        out["not_modeled"] = [n.replace("flasks, ", "") if getattr(rec, "flasks", False) else n for n in NOT_MODELED
                              if not (scenario.evasion and n.startswith("evasion"))
                              and not (rec.from_client and n.startswith("life regeneration"))]
        out["not_modeled"] += (["block and deflection (no chance from client data)"] if not (incoming._opt(d, "block", ()) or incoming._opt(d, "deflection", 0)) else []) + (
            ["recoup (reported by combat.defence_taken, not applied in the timeline)"] if incoming._opt(d, "tracked", False) else [])
    return out
