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

from ..catalog import client_values, client_values_pinned
from ..catalog import skill_geometry as catalog
from ..catalog.skill_geometry import RADIUS, stats_at
from . import geometry_model as model
from . import support_eligibility as eligibility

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
    forks: int = 0  # each fork adds one projectile with the same pierce and chain budget (model choice)
    chain_range_units: int | None = None
    chain_range_source: str = "none"  # "declared", "client" or "none"
    secondary_radius_units: int | None = None
    tertiary_radius_units: int | None = None
    part: int = 1  # the stat set the numbers come from
    counts_unlisted: bool = False  # a later part that lists no count the primary has: contact use is refused

    @property
    def contact_cap(self):
        """Most distinct targets projectiles can hit per use: each projectile hits one, pierces `pierce` more and
        chains `chains` times, one new target per hit, and each fork adds a projectile with the same budget. A ceiling,
        not the number a layout yields."""
        return self.projectiles * (1 + self.forks) * (1 + self.pierce + self.chains)

    def radius_of(self, which="primary"):
        """The primary, secondary or tertiary radius in radius units; None when the skill part lacks it."""
        try:
            return {"primary": self.radius_units, "secondary": self.secondary_radius_units,
                    "tertiary": self.tertiary_radius_units}[which]
        except KeyError:
            raise ValueError("radius is 'primary', 'secondary' or 'tertiary'") from None


def skill_geometry(snapshot, effect_id, level, radius_units=None, *, part=None, supports=(), area_rows=None,
                   chain_range_units=None, client_chain_range=False, inherit_counts=False, own_area=False,
                   minion_types=()):
    """Read the effect from a skill geometry snapshot. `radius_units` replaces the client radius (a declared value);
    the counts always come from the client.

    Options (schema /3 snapshot; a plain call reads the primary stat set as before):
    part: the stat set, 1 is the primary, 2 and up the additional sets. None takes the only part that has any of the
      tracked stats and refuses when several do.
    supports: ((support effect id, gem level), ...). Their chain, additional projectile, additional fork and pierce
      counts add to the skill's (**model choice**), a fork flag turns forking on. A support with any other tracked stat
      is refused.
    area_rows: modifier rows (see `geometry_model.area_rows`); every radius scales as `geometry_model.scale_radius`.
      Refused with `radius_units` (a declared radius is final).
    own_area: also apply the area stats of the skill's stat set and of the supports (`geometry_model.own_area`), through the same
      rule. Without `own_area` and `area_rows` the radius is the client base radius, and a support that carries an area stat is
      refused rather than ignored. Refused with `radius_units`.
    On a /4 snapshot every support is checked against the skill's types (`support_eligibility`) and an ineligible one is
    refused; `minion_types` (**declared**) are the types of a minion skill. On a /3 snapshot the caller declares which supports apply.
    chain_range_units: a declared chain range, in radius units, final.
    client_chain_range: use the client's chain distance stat (`arc_chain_distance` or `exsanguinate_base_chain_distance`)
      times (100 + `chaining_range_+%`) / 100, floored (**model choice**: the unit is the radius unit, the files read
      here do not state it). Refused when the skill has no such stat or with a declared range.
    inherit_counts: a part above 1 takes the projectile, pierce and chain counts of the primary set that it does not list
      (**declared**). Without it such a part still reads its own counts, and a contact use of it is refused.
    """
    if (part, supports, area_rows, chain_range_units, client_chain_range, inherit_counts, own_area, minion_types) != (
            None, (), None, None, False, False, False, ()):
        return _skill_geometry_3(snapshot, effect_id, level, radius_units, part, supports, area_rows,
                                 chain_range_units, client_chain_range, inherit_counts, own_area, minion_types)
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


def resolve_use(places, geom, mode, aim, origin=(0, 0), t_us=0, center="aim", stacking="refuse", radius="primary",
                paths=None):
    """Targets one use hits. `places` are the living targets.

    area: every target within radius of the center (the aim point, or the position of the target nearest the aim
    when `center` is "primary"). The client sets no target count for an area hit, so none applies.
    contact: the `contact_cap` targets nearest `origin`, ties by order. Untargetable targets are not selectable.
    A mode "area" use of a skill without a radius is refused.
    When fewer targets are selectable than the skill has projectiles, the extra projectiles may hit the same
    targets. `stacking="stack"` assigns them round-robin over the selected targets, nearest first, one more hit
    each; `"refuse"` (default) raises, because counting one hit per target would undercount.
    radius: which radius an area use takes, "primary", "secondary" or "tertiary" (a part can hold several).
    paths: a `geometry_model.Paths`; a contact use then follows projectile paths (pierce, chain range, forks) instead of
    taking the nearest targets up to the ceiling.
    """
    if mode == "area":
        reach = geom.radius_of(radius)
        if reach is None:
            raise ValueError(f"{geom.effect_id} has no {radius} area radius")
        cx, cy = aim
        if center == "primary":
            near = min(range(len(places)), key=lambda i: (_d2(places[i], *aim), i))
            cx, cy = places[near].x, places[near].y
        elif center != "aim":
            raise ValueError("center is 'aim' or 'primary'")
        inside = [p for p in places if _d2(p, cx, cy) <= reach ** 2]
        return Hits(tuple(p.name for p in inside if p.targetable(t_us)),
                    tuple(p.name for p in inside if not p.targetable(t_us)), None)
    if mode != "contact":
        raise ValueError("mode is 'area' or 'contact'")
    if geom.counts_unlisted:
        raise ValueError(f"{geom.effect_id} part {geom.part} lists no projectile, pierce or chain count that the primary "
                         "stat set has; declare inherit_counts=True or use an area use")
    ok = [p for p in places if p.targetable(t_us)]
    if paths is not None:
        return Hits(model.resolve_paths(ok, geom, origin, paths, stacking), (), model.path_cap(geom, paths))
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
    radius: str = "primary"  # area uses: which radius ("primary", "secondary", "tertiary")
    paths: object = None  # a geometry_model.Paths: contact uses follow projectile paths

    def __post_init__(self):
        if self.mode not in ("area", "contact"):
            raise ValueError("mode is 'area' or 'contact'")
        _int(self.interval_us, "interval_us", 1)
        _int(self.damage_per_hit, "damage_per_hit", 1)
        _int(self.hit_delay_us, "hit_delay_us")
        _int(self.max_casts, "max_casts", 1)
        if self.stacking not in ("refuse", "stack"):
            raise ValueError("stacking is 'refuse' or 'stack'")
        if self.radius not in ("primary", "secondary", "tertiary"):
            raise ValueError("radius is 'primary', 'secondary' or 'tertiary'")
        if self.paths is not None and not isinstance(self.paths, model.Paths):
            raise ValueError("paths is a geometry_model.Paths")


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


def _best_aim(alive, geom, t_us, center, radius="primary"):
    """Aim at the living target position whose use hits most targets; ties go to the earlier target."""
    best = None
    for p in alive:
        n = len(resolve_use(alive, geom, "area", (p.x, p.y), t_us=t_us, center=center, radius=radius).targets)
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
            aim = _best_aim(alive, geom, hit_t, cast.center, cast.radius) if cast.mode == "area" else stop.origin
            h = resolve_use(alive, geom, cast.mode, aim, stop.origin, hit_t, cast.center, cast.stacking,
                            cast.radius, cast.paths)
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


_CHAIN_FLAGS = ("base_projectiles_cannot_chain", "skill_cannot_chain_from_enemies")
_SUPPORT_STATS = ("number_of_chains", "number_of_additional_projectiles", "number_of_additional_forks_base",
                  "projectile_base_number_of_targets_to_pierce", "chaining_range_+%")
_COUNT_STATS = ("base_number_of_projectiles", "number_of_additional_projectiles", "number_of_projectiles_override",
                "projectile_base_number_of_targets_to_pierce", "number_of_chains")
CHAIN_DEFAULT_M = client_values.load(client_values_pinned.SNAPSHOT, client_values_pinned.DIGEST)["values"]["chain_distance_m"]
UNITS_PER_METRE = 10
_CHAIN_BASE = ("arc_chain_distance", "exsanguinate_base_chain_distance")


def _skill_geometry_3(snapshot, effect_id, level, radius_units, part, supports, area_rows, chain_range, client_chain,
                      inherit_counts, own_area=False, minion_types=()):
    if snapshot.get("schema") not in (catalog.SCHEMA_3, catalog.SCHEMA_4):
        raise ValueError("part, supports, area rows and chain range need a catalog.skill_geometry/3 snapshot")
    if part is None:
        have = catalog.geometry_parts(snapshot, effect_id)
        if len(have) > 1:
            raise ValueError(f"{effect_id}: stat sets {have} all carry geometry stats; declare a part")
        part = have[0] if have else 1
    stats = stats_at(snapshot, effect_id, level, part)
    flags = set(catalog.flags_at(snapshot, effect_id, part))
    if "projectile_randomly_fork_chain_or_pierce" in flags or "chance_to_fork_extra_projectile_%" in stats:
        raise ValueError(f"{effect_id}: random fork, chain or pierce is not modeled")
    unlisted = False
    if part != 1:
        inherited = {n: v for n, v in stats_at(snapshot, effect_id, level, 1).items()
                     if n in _COUNT_STATS and n not in stats}
        if inherit_counts:  # declared: the part takes the primary's counts it does not list
            stats = {**inherited, **stats}
        else:  # the part lists no such count; a contact use of it is refused rather than read as one projectile
            unlisted = bool(inherited)
    sources = [(effect_id, dict(stats))]
    if supports and snapshot.get("schema") == catalog.SCHEMA_4:
        eligibility.require(snapshot, effect_id, [sid for sid, _ in supports], minion_types)
    elif minion_types:
        raise ValueError("minion_types need a /4 snapshot and supports")
    for sid, slevel in supports:
        extra = stats_at(snapshot, sid, slevel)
        stray = sorted(n for n in extra if n not in _SUPPORT_STATS and n not in model.AREA_STATS)
        if stray:
            raise ValueError(f"support {sid}: stats {stray} are not modeled")
        sflags = set(catalog.flags_at(snapshot, sid))
        if "projectile_randomly_fork_chain_or_pierce" in sflags:
            raise ValueError(f"support {sid}: random fork, chain or pierce is not modeled")
        if "number_of_projectiles_override" in stats and "number_of_additional_projectiles" in extra:
            raise ValueError(f"{effect_id}: a fixed projectile count ignores support {sid}'s additional projectiles; "
                             "refused")
        flags |= sflags
        sources.append((sid, extra))
        stats = {**stats, **{n: stats.get(n, 0) + v for n, v in extra.items() if n not in model.AREA_STATS}}
    scaling = area_rows is not None or own_area
    if radius_units is not None and scaling:
        raise ValueError("a declared radius is final; it cannot take area rows or own area stats")
    rows, radius_more, extra_radius = list(area_rows or ()), [], 0
    for source, st in sources[1:] if not scaling else sources:
        r, m, x = model.own_area(source, st)
        if r or m or x:
            if not scaling:
                raise ValueError(f"support {source} carries area stats; pass own_area=True or area_rows to apply them")
            rows += r
            radius_more += m
            extra_radius += x
    radii = [stats.get(RADIUS), stats.get("active_skill_base_secondary_area_of_effect_radius"),
             stats.get("active_skill_base_tertiary_area_of_effect_radius")]
    if radius_units is not None:
        radii[0] = _int(radius_units, "radius_units", 1)
    if scaling:
        radii = [model.scale_radius(r, rows, radius_more, extra_radius) if r else r for r in radii]
    radii = [r if r and r >= 1 else None for r in radii]
    if "number_of_projectiles_override" in stats:
        projectiles = stats["number_of_projectiles_override"]
    elif "base_number_of_projectiles" in stats or "number_of_additional_projectiles" in stats:
        projectiles = stats.get("base_number_of_projectiles", 0) + stats.get("number_of_additional_projectiles", 0)
    else:
        projectiles = 1
    chains = 0 if flags & set(_CHAIN_FLAGS) else stats.get("number_of_chains", 0)
    forks = 0 if "projectiles_cannot_fork" in flags else (
        (1 if "projectiles_fork" in flags else 0) + stats.get("number_of_additional_forks_base", 0))
    if chain_range is not None and client_chain:
        raise ValueError("declare a chain range or take the client's, not both")
    source, reach = "none", None
    if chain_range is not None:
        source, reach = "declared", _int(chain_range, "chain_range_units", 1)
    elif client_chain:
        bases = [n for n in _CHAIN_BASE if n in stats]
        if len(bases) > 1:
            raise ValueError(f"{effect_id}: no single client chain distance stat ({bases})")
        if bases:
            base = stats[bases[0]]
        else:
            # No distance stat: the client's default (KeywordPopups `Chain`): 6 metres for a skill with the Projectile type, 4 otherwise.
            # arc_chain_distance 40 is that 4 metres, so a metre is 10 radius units.
            types = (snapshot.get("skill_types") or {}).get("active", {})
            if effect_id not in types:
                raise ValueError(f"{effect_id}: no single client chain distance stat ({bases}); the client default needs the "
                                 "skill's types (a catalog.skill_geometry/4 snapshot)")
            is_projectile = "Projectile" in types[effect_id]
            base = CHAIN_DEFAULT_M["projectile" if is_projectile else "other"] * UNITS_PER_METRE
        source, reach = "client", base * (100 + stats.get("chaining_range_+%", 0)) // 100
        if reach < 1:
            raise ValueError(f"{effect_id}: client chain range is not positive")
    return SkillGeometry(effect_id, level, radii[0], max(projectiles, 1),
                         stats.get("projectile_base_number_of_targets_to_pierce", 0), chains, forks, reach, source,
                         radii[1], radii[2], part, unlisted)
