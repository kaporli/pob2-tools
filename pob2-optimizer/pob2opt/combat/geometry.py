"""Scenario geometry and a proxy clear time (#82). Opt-in; nothing else imports it.

Integer units throughout: positions and radii in radius units (ten per metre, see catalog.skill_geometry), speed in
units per second, time in microseconds. The target layout, the aim policy, the hit delay, damage per hit, the route
and the boss targetability windows are declared scenario inputs, not game data. The client supplies the skill area
radius and the projectile, pierce and chain counts. See docs/specs/scenario-geometry.md for what is and is not modeled.

The result is a proxy clear time. It is not a map clear time. It has a survival gate only when `simulate` is given a declared
incoming workload (combat/survival_run.py).
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isqrt

from ..catalog.skill_geometry import RADIUS, stats_at

LABEL = "proxy clear time"
NOT_MAP_TIME = "not actual map clear time"
SURVIVAL = {"modeled": False, "practical_gate": False,
            "reason": "no declared incoming-damage workload (P09) and no survival gate in this model"}
US = 1_000_000


def _int(value, what, lo=0):
    if type(value) is not int or value < lo:
        raise ValueError(f"{what}: expected integer >= {lo}, got {value!r}")
    return value


@dataclass(frozen=True)
class Place:
    """A target. `windows` are the half-open [start, end) microsecond ranges it can be hit; None means always.
    Windows are absolute microseconds on the route clock (0 at the start of the route, travel and waiting included)."""

    name: str
    x: int
    y: int
    hp: int
    windows: tuple | None = None

    def __post_init__(self):
        if type(self.name) is not str or not self.name:
            raise ValueError("target name must be a non-empty string")
        _int(self.x, "x", -10**9)
        _int(self.y, "y", -10**9)
        _int(self.hp, "hp", 1)
        if self.windows is not None:
            last = None
            for w in self.windows:
                if len(w) != 2 or _int(w[0], "window start") >= _int(w[1], "window end"):
                    raise ValueError("a window is (start_us, end_us) with start < end")
                if last is not None and w[0] < last:
                    raise ValueError("windows must be sorted and not overlap")
                last = w[1]

    def targetable(self, t_us):
        return self.windows is None or any(a <= t_us < b for a, b in self.windows)

    def next_start(self, t_us):
        """First window start after t_us, or None."""
        if self.windows is None:
            return None
        return next((a for a, _ in self.windows if a > t_us), None)


@dataclass(frozen=True)
class Layout:
    places: tuple

    def __post_init__(self):
        names = [p.name for p in self.places]
        if not names or len(set(names)) != len(names):
            raise ValueError("a layout needs at least one target and unique names")


def dense_layout(n, spacing_units, hp, prefix="t"):
    """Declared preset: a square-ish grid, `spacing_units` between neighbours."""
    _int(n, "n", 1)
    _int(spacing_units, "spacing_units", 1)
    cols = isqrt(n - 1) + 1
    return Layout(tuple(Place(f"{prefix}{i}", (i % cols) * spacing_units, (i // cols) * spacing_units, hp)
                        for i in range(n)))


def spread_layout(n, spacing_units, hp, prefix="t"):
    """Declared preset: a line, `spacing_units` between neighbours."""
    _int(n, "n", 1)
    _int(spacing_units, "spacing_units", 1)
    return Layout(tuple(Place(f"{prefix}{i}", i * spacing_units, 0, hp) for i in range(n)))


@dataclass(frozen=True)
class SkillGeometry:
    """Client radius and counts of one skill at one gem level. A radius of None means no area stat."""

    effect_id: str
    level: int
    radius_units: int | None
    projectiles: int
    pierce: int
    chains: int

    @property
    def contact_cap(self):
        """Most distinct targets projectiles can hit per use: each projectile hits one, pierces `pierce` more and
        chains `chains` times, one new target per hit. A ceiling, not the number a layout yields."""
        return self.projectiles * (1 + self.pierce + self.chains)


def skill_geometry(snapshot, effect_id, level, radius_units=None):
    """Read the effect from a skill geometry snapshot. `radius_units` replaces the client radius (for example the
    radius after area modifiers); the counts always come from the client."""
    stats = stats_at(snapshot, effect_id, level)
    radius = stats.get(RADIUS) if radius_units is None else _int(radius_units, "radius_units", 1)
    if radius is not None and radius < 1:
        radius = None  # a zero radius stat means no area
    if "number_of_projectiles_override" in stats:
        projectiles = stats["number_of_projectiles_override"]
    elif "base_number_of_projectiles" in stats or "number_of_additional_projectiles" in stats:
        projectiles = stats.get("base_number_of_projectiles", 0) + stats.get("number_of_additional_projectiles", 0)
    else:
        projectiles = 1
    return SkillGeometry(effect_id, level, radius, max(projectiles, 1),
                         stats.get("projectile_base_number_of_targets_to_pierce", 0), stats.get("number_of_chains", 0))


def _d2(p, x, y):
    return (p.x - x) ** 2 + (p.y - y) ** 2


@dataclass(frozen=True)
class Hits:
    targets: tuple  # names hit and dealt damage, one entry per hit (a name repeats when projectiles stack)
    blocked: tuple  # names inside the area but not targetable: zero damage
    cap: int | None  # the client ceiling that applied, None for an area use


def resolve_use(places, geom, mode, aim, origin=(0, 0), t_us=0, center="aim", stacking="refuse"):
    """Targets one use hits. `places` are the living targets.

    area: every target within radius of the center (the aim point, or the position of the target nearest the aim
    when `center` is "primary"). The client sets no target count for an area hit, so none applies.
    contact: the `contact_cap` targets nearest `origin`, ties by order. Untargetable targets are not selectable.
    A mode "area" use of a skill without a radius is refused.
    When fewer targets are selectable than the skill has projectiles, the extra projectiles may hit the same
    targets. `stacking="stack"` assigns them round-robin over the selected targets, nearest first, one more hit
    each; `"refuse"` (default) raises, because counting one hit per target would undercount.
    """
    if mode == "area":
        if geom.radius_units is None:
            raise ValueError(f"{geom.effect_id} has no area radius")
        cx, cy = aim
        if center == "primary":
            near = min(range(len(places)), key=lambda i: (_d2(places[i], *aim), i))
            cx, cy = places[near].x, places[near].y
        elif center != "aim":
            raise ValueError("center is 'aim' or 'primary'")
        inside = [p for p in places if _d2(p, cx, cy) <= geom.radius_units ** 2]
        return Hits(tuple(p.name for p in inside if p.targetable(t_us)),
                    tuple(p.name for p in inside if not p.targetable(t_us)), None)
    if mode != "contact":
        raise ValueError("mode is 'area' or 'contact'")
    ok = [p for p in places if p.targetable(t_us)]
    order = sorted(range(len(ok)), key=lambda i: (_d2(ok[i], *origin), i))
    names = [ok[i].name for i in order[:geom.contact_cap]]
    extra = geom.projectiles - len(names)
    if extra > 0 and names:
        if stacking != "stack":
            raise ValueError(f"{geom.effect_id}: {geom.projectiles} projectiles but {len(names)} selectable targets; "
                             "declare stacking='stack' to let several hit one target")
        names += [names[j % len(names)] for j in range(extra)]
    return Hits(tuple(names), (), geom.contact_cap)


@dataclass(frozen=True)
class Cast:
    """Declared per-use inputs. `damage_per_hit` is whatever the damage replay gives for one hit."""

    mode: str
    interval_us: int
    damage_per_hit: int
    hit_delay_us: int = 0
    center: str = "aim"
    max_casts: int = 10_000
    stacking: str = "refuse"  # several projectiles on one target: "refuse" or "stack"

    def __post_init__(self):
        if self.mode not in ("area", "contact"):
            raise ValueError("mode is 'area' or 'contact'")
        _int(self.interval_us, "interval_us", 1)
        _int(self.damage_per_hit, "damage_per_hit", 1)
        _int(self.hit_delay_us, "hit_delay_us")
        _int(self.max_casts, "max_casts", 1)
        if self.stacking not in ("refuse", "stack"):
            raise ValueError("stacking is 'refuse' or 'stack'")


@dataclass(frozen=True)
class Stop:
    """Travel `leg_units` to a layout, then fight it. `origin` is where the caster stands (contact ordering)."""

    layout: Layout
    leg_units: int
    origin: tuple = (0, 0)


@dataclass(frozen=True)
class Route:
    stops: tuple
    speed_units_per_s: int  # declared; the client file's Pathfinding.base_speed has no stated unit


@dataclass(frozen=True)
class ProxyClear:
    label: str
    clear_time_us: int | None
    complete: bool
    reason: str
    travel_us: int
    fight_us: int
    wait_us: int
    casts: int
    kills: int
    damage: int
    blocked_hits: int
    max_targets_in_a_use: int
    uses: tuple  # (stop index, hit time us, targets hit, targets blocked)
    survival: dict | None = None  # set when simulate() is given a survival scenario (combat/survival_run.py)

    def to_dict(self):
        d = {k: getattr(self, k) for k in self.__dataclass_fields__ if k not in ("uses", "survival")}
        d.update(uses=[[s, t, list(h), list(b)] for s, t, h, b in self.uses], note=NOT_MAP_TIME,
                 survival=SURVIVAL if self.survival is None else self.survival)
        return d


def _best_aim(alive, geom, t_us, center):
    """Aim at the living target position whose use hits most targets; ties go to the earlier target."""
    best = None
    for p in alive:
        n = len(resolve_use(alive, geom, "area", (p.x, p.y), t_us=t_us, center=center).targets)
        if best is None or n > best[0]:
            best = (n, (p.x, p.y))
    return best[1]


def simulate(route, geom, cast, survival=None):
    """Proxy clear time of `route` with one skill: travel, then casts until every target at the stop is dead.
    `survival` (a survival_run.Scenario) adds the declared incoming workload: the result's `survival` then says whether the
    build is alive when the last target dies."""
    _int(route.speed_units_per_s, "speed_units_per_s", 1)
    t = travel = wait = casts = kills = damage = blocked = widest = 0
    uses = []
    arrivals, killed = {}, {}

    def result(done, reason):
        gate = None
        if survival is not None:
            from .survival_run import evaluate
            gate = evaluate(survival, route, arrivals, killed, t, done, reason)
        return ProxyClear(LABEL, t if done else None, done, reason, travel, t - travel - wait, wait, casts, kills,
                          damage, blocked, widest, tuple(uses), gate)

    for si, stop in enumerate(route.stops):
        _int(stop.leg_units, "leg_units")
        leg = -(-stop.leg_units * US // route.speed_units_per_s)
        t += leg
        travel += leg
        arrivals[si] = t
        hp = {p.name: p.hp for p in stop.layout.places}
        stop_casts = 0
        while hp:
            alive = [p for p in stop.layout.places if p.name in hp]
            hit_t = t + cast.hit_delay_us
            ready = [p for p in alive if p.targetable(hit_t)]
            if not ready:
                starts = [s for s in (p.next_start(hit_t) for p in alive) if s is not None]
                if not starts:
                    return result(False, "remaining targets are never targetable again")
                nt = min(starts) - cast.hit_delay_us
                wait += nt - t
                t = nt
                continue
            if stop_casts >= cast.max_casts:
                return result(False, "max_casts reached")
            aim = _best_aim(alive, geom, hit_t, cast.center) if cast.mode == "area" else stop.origin
            h = resolve_use(alive, geom, cast.mode, aim, stop.origin, hit_t, cast.center, cast.stacking)
            for name in h.targets:
                hp[name] -= cast.damage_per_hit
                damage += cast.damage_per_hit
            for name in [n for n in dict.fromkeys(h.targets) if hp[n] <= 0]:
                del hp[name]
                killed[(si, name)] = hit_t
                kills += 1
            blocked += len(h.blocked)
            widest = max(widest, len(set(h.targets)))
            uses.append((si, hit_t, h.targets, h.blocked))
            casts += 1
            stop_casts += 1
            t = t + cast.interval_us if hp else hit_t
    return result(True, "all stops cleared")
