"""Model-tier clear and boss workloads (G3M, #132 item 2, #89 item 1). See docs/specs/workloads.md.

A workload is a versioned, hashed definition: a target layout and route, a monster level read from the client table
`catalog.monster_stats` (DefaultMonsterStats: life, armour, evasion, accuracy, damage), and the incoming hits and boss windows
the client does not state. Every value the client does not state is an explicit assumption with a basis and at least one
alternative, and `sensitivity` runs the alternatives. Nothing here reads an owner recording, an encounter name or an Observation.

The result is a model-tier result: proxy clear time (or proxy boss time), survival pass or fail, and the assumptions. It is
never labelled an actual map completion time, and `gameplay_validated` is always False.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from ..catalog import monster_stats
from ..combat import geometry, incoming, survival_run
from ..combat.enemy_presets import natural
from ..domain.identity import content_hash

SCHEMA = "workload/1"
RESULT_SCHEMA = "workload-result/1"
SET_SCHEMA = "workload-set/1"
SET_VERSION = "p09-model-workloads/1"
TIER = "G3M"
VALIDATION = "model_estimate"
LABEL = "model-tier proxy time; not actual map completion time"
MONSTER_STATS_SHA256 = "896307cbabff01851c876ebff0f7f535841f89dc0cf50301e47e99c0d6e4e723"
US = 1_000_000
KINDS = ("clear", "boss")
NOT_MODELED = (
    "monster behaviour, pathing and collision (every living target attacks on a fixed interval)",
    "encounter scripting: adds, phase triggers, telegraphed attacks and dodging (windows are stated, not derived)",
    "monster rarity and modifiers: life multiplier and resistances are assumptions, not client data",
    "block, suppression, flasks, leech, recoup (see combat/incoming and combat/survival_run)",
    "player movement skills, terrain and loot pickup",
)
_TYPES = ("physical", "fire", "cold", "lightning", "chaos")


def _a(value, alternatives, basis):
    return {"value": value, "alternatives": alternatives, "basis": basis}


@dataclass(frozen=True)
class WorkloadDef:
    id: str
    kind: str
    layout: str  # "dense" (grid) or "spread" (line): the geometry presets
    assumptions: dict = field(compare=True)

    def __post_init__(self):
        if self.kind not in KINDS or self.layout not in ("dense", "spread"):
            raise ValueError("kind is clear or boss, layout is dense or spread")
        for key, a in self.assumptions.items():
            if set(a) != {"value", "alternatives", "basis"} or not a["alternatives"] or not a["basis"]:
                raise ValueError(f"assumption {key}: value, a non-empty alternatives list and a basis are required")
            if a["value"] in a["alternatives"]:
                raise ValueError(f"assumption {key}: an alternative equals the value")
        missing = _REQUIRED - set(self.assumptions)
        if missing:
            raise ValueError(f"missing assumptions: {sorted(missing)}")
        if self.kind == "boss" and self.layout != "spread":
            raise ValueError("a boss workload is one target")

    def value(self, key):
        return self.assumptions[key]["value"]

    def to_dict(self):
        return {"schema": SCHEMA, "set_version": SET_VERSION, "id": self.id, "kind": self.kind, "layout": self.layout,
                "sources": {"monster_stats": monster_stats.SCHEMA, "monster_stats_sha256": MONSTER_STATS_SHA256,
                            "client_columns": ["life", "armour", "evasion", "accuracy", "damage"],
                            "route_unit": "ten units are one metre (client area radius unit)"},
                "assumptions": self.assumptions, "tier": TIER, "gameplay_validated": False}

    @property
    def hash(self):
        return content_hash(self.to_dict())

    def variant(self, key, value):
        """The same workload with one assumption set to one of its listed alternatives (a new hash)."""
        a = self.assumptions.get(key)
        if a is None or value not in a["alternatives"]:
            raise ValueError(f"{key}: {value!r} is not a listed alternative")
        return WorkloadDef(f"{self.id}~{key}={json.dumps(value, sort_keys=True, separators=(',', ':'))}", self.kind, self.layout,
                           {**self.assumptions, key: {**a, "value": value, "alternatives": [a["value"]] +
                                                      [x for x in a["alternatives"] if x != value]}})


_REQUIRED = frozenset({"monster_level", "layout_count", "layout_spacing_units", "route_stops", "route_leg_units",
                       "route_speed_units_per_s", "life_multiplier_pct", "resistances", "attack_interval_us",
                       "attack_multiplier_pct", "attack_shares_pct", "hit_horizon_s", "threshold_min_life_pct",
                       "threshold_timeout_s"})

_B_LEVEL = "the monster level is chosen; its life, armour, evasion, accuracy and damage are client values (DefaultMonsterStats)"
_B_LIFE = "the captured client table holds no rarity or variety life multiplier; 100 is the table value as stored"
_B_RES = "the captured client table holds no natural resistances (monster resistances are not in DefaultMonsterStats)"
_B_INT = "the client files read here state no monster attack interval"
_B_MULT = "the client files read here do not turn the level's damage into one hit; the multiplier is a declared percent of it"
_B_SHARES = "the split of one hit over damage types is not client data"
_B_ROUTE = "route length and speed are not client data; Character.ot Pathfinding.base_speed 37 has no stated unit"
_B_LAYOUT = "layout presets are geometry inputs (combat/geometry dense_layout and spread_layout); packs are not client data"
_B_HORIZON = "the incoming hits are declared for this long; a clear that outlasts it fails rather than escapes the hits"
_B_THRESH = "a stated pass threshold, not game data"


def _common(level, count, spacing, stops, leg, speed, life, res, interval, mult, shares, horizon, timeout, floor=0):
    return {
        "monster_level": _a(level, [level - 5, level + 4], _B_LEVEL),
        "layout_count": _a(count, [count // 2, count + count // 2], _B_LAYOUT),
        "layout_spacing_units": _a(spacing, [spacing // 2 + 1, spacing * 2], _B_LAYOUT),
        "route_stops": _a(stops, [1, stops + 1], _B_ROUTE),
        "route_leg_units": _a(leg, [leg // 2, leg * 2], _B_ROUTE),
        "route_speed_units_per_s": _a(speed, [speed * 3 // 5, speed * 3 // 2], _B_ROUTE),
        "life_multiplier_pct": _a(life, [life * 3 // 2, life * 3], _B_LIFE),
        "resistances": _a(res, [{"fire": 25, "cold": 25, "lightning": 25, "chaos": 0}], _B_RES),
        "attack_interval_us": _a(interval, [interval * 2 // 3, interval * 5 // 3], _B_INT),
        "attack_multiplier_pct": _a(mult, [mult // 2, mult * 2], _B_MULT),
        "attack_shares_pct": _a(shares, [{"fire": 100}, {"physical": 50, "fire": 50}] if shares != {"fire": 100}
                                else [{"physical": 100}], _B_SHARES),
        "hit_horizon_s": _a(horizon, [horizon * 2], _B_HORIZON),
        "threshold_min_life_pct": _a(floor, [10, 25], _B_THRESH),
        "threshold_timeout_s": _a(timeout, [timeout // 2, timeout * 2], _B_THRESH),
    }


def _definitions():
    zero = {"fire": 0, "cold": 0, "lightning": 0, "chaos": 0}
    clear_dense = WorkloadDef("p09-model-clear-dense", "clear", "dense", _common(
        80, 24, 12, 2, 300, 100, 100, zero, 1_200_000, 100, {"physical": 100}, 120, 90))
    clear_spread = WorkloadDef("p09-model-clear-spread", "clear", "spread", _common(
        80, 12, 60, 3, 300, 100, 100, zero, 1_200_000, 100, {"physical": 100}, 120, 90))
    boss_open = _common(80, 1, 1, 1, 200, 100, 2500, {"fire": 30, "cold": 30, "lightning": 30, "chaos": 20},
                        2_500_000, 300, {"physical": 100}, 300, 240)
    boss_open["layout_count"] = _a(1, [2], "a boss workload is one target; the alternative adds a second boss body (a test only)")
    boss_open.pop("layout_spacing_units")
    boss_open["layout_spacing_units"] = _a(1, [2], _B_LAYOUT)
    boss_open["route_stops"] = _a(1, [2], _B_ROUTE)
    boss_phased = _common(83, 1, 1, 1, 200, 100, 4000, {"fire": 40, "cold": 40, "lightning": 40, "chaos": 20},
                          1_500_000, 150, {"physical": 100}, 300, 240)
    boss_phased["layout_count"] = boss_open["layout_count"]
    boss_phased["layout_spacing_units"] = boss_open["layout_spacing_units"]
    boss_phased["route_stops"] = boss_open["route_stops"]
    boss_phased["targetable_windows_s"] = _a(
        [[0, 20], [30, 50], [60, 300]], [[[0, 20], [35, 55], [70, 300]], [[0, 300]]],
        "invulnerability windows are stated relative to the boss's arrival; the client files read here state no encounter timing")
    boss_phased["slam_interval_us"] = _a(6_000_000, [4_000_000, 9_000_000], _B_INT)
    boss_phased["slam_multiplier_pct"] = _a(400, [200, 800], _B_MULT)
    boss_phased["slam_shares_pct"] = _a({"fire": 100}, [{"physical": 100}], _B_SHARES)
    boss_open["targetable_windows_s"] = _a([[0, 300]], [[[0, 60], [75, 300]]],
                                           "a boss that is always targetable; the alternative adds one invulnerable gap")
    return (clear_dense, clear_spread,
            WorkloadDef("p09-model-boss-open", "boss", "spread", boss_open),
            WorkloadDef("p09-model-boss-phased", "boss", "spread", boss_phased))


WORKLOADS = _definitions()
BY_ID = {w.id: w for w in WORKLOADS}


def workload_set():
    return {"schema": SET_SCHEMA, "version": SET_VERSION, "tier": TIER, "gameplay_validated": False,
            "monster_stats_sha256": MONSTER_STATS_SHA256,
            "workloads": [w.to_dict() for w in WORKLOADS], "hashes": {w.id: w.hash for w in WORKLOADS},
            "set_hash": content_hash([w.hash for w in WORKLOADS])}


# ------------------------------------------------------------------ the monster side

def _monsters(snapshot_pair):
    snapshot, digest = snapshot_pair
    if digest != MONSTER_STATS_SHA256:
        raise ValueError("the workloads are defined against monster stats " + MONSTER_STATS_SHA256)
    return monster_stats.load(snapshot, digest)


def _fractions(shares_pct):
    if not shares_pct or any(t not in _TYPES or type(p) is not int or p < 0 for t, p in shares_pct.items()) \
            or sum(shares_pct.values()) != 100:
        raise ValueError("shares are whole percents of the damage types and sum to 100")
    return {t: Fraction(p, 100) for t, p in shares_pct.items()}


def _resistances(res):
    if any(t not in _TYPES[1:] or type(p) is not int for t, p in res.items()):
        raise ValueError("resistances name elements or chaos with whole percents")
    return tuple(sorted(res.items()))


def preset(wl, snapshot_pair, rules):
    """The natural client monster of the workload's level with the workload's resistances (`combat.enemy_presets`)."""
    return natural(_monsters(snapshot_pair), rules, wl.value("monster_level"), _resistances(wl.value("resistances")))


def enemy_profile(wl, snapshot_pair, rules):
    """The enemy a build is scored against for this workload: `evaluation.client_score.EnemyProfile`. Imported here so the
    module stays light for callers that only run workloads."""
    from . import client_score
    p = preset(wl, snapshot_pair, rules)
    return client_score.profile(p, _fractions(wl.value("attack_shares_pct")), Fraction(wl.value("attack_multiplier_pct"), 100),
                                hit_rate=US / wl.value("attack_interval_us"))


# ------------------------------------------------------------------ the build side

@dataclass(frozen=True)
class ManaInputs:
    """Opt-in mana sustain: pool, total regeneration and gain per second, whole Mana per use."""

    pool: int
    gain_per_s: float
    cost_per_use: int

    def __post_init__(self):
        if type(self.pool) is not int or self.pool < 0 or type(self.cost_per_use) is not int or self.cost_per_use < 0:
            raise ValueError("pool and cost_per_use are whole numbers >= 0")
        if isinstance(self.gain_per_s, bool) or not isinstance(self.gain_per_s, (int, float)) or not 0 <= self.gain_per_s < math.inf:
            raise ValueError("gain_per_s is a finite number >= 0")


@dataclass(frozen=True)
class BuildInputs:
    """What a build brings to a workload. `damage_per_hit` is the expected damage of one use against this workload's enemy
    (`enemy_profile`); `scored_against` is that workload's hash, or None when the caller does not say."""

    defences: incoming.Defences
    geometry: geometry.SkillGeometry
    mode: str
    interval_us: int
    damage_per_hit: int
    hit_delay_us: int = 0
    stacking: str = "refuse"
    max_casts: int = 100_000
    recovery: survival_run.Recovery = survival_run.Recovery()
    evasion: bool = False
    mana: ManaInputs | None = None
    scored_against: str | None = None

    @classmethod
    def from_score(cls, score, geom, mode, *, hit_delay_us=0, scored_against=None, **kw):
        """From a `client_score.Score`: expected damage of one use, the use rate, the defences and (if the score has a mana
        report that pays in Mana) the mana sustain inputs. Mind Over Matter is read from the score's mana report."""
        if score.status != "scored" or score.damage is None or not score.rate:
            raise ValueError("the score is refused: " + "; ".join(score.reasons))
        s = score.survival
        res = tuple((k, v) for k, v in s["resistances"]) if not isinstance(s["resistances"], dict) else tuple(s["resistances"].items())
        m = s.get("mana")
        mom = bool(m and m.get("mind_over_matter"))
        d = incoming.Defences(s["life"], s["energy_shield"], s["armour"], s["evasion"], res,
                              mana=m["mana"] if mom else 0, mana_share=100 if mom else 0)
        mana = None
        if m and not mom and m.get("cost_resource") == "mana":
            mana = ManaInputs(int(m["mana"]), float(m["gain"]), int(m["cost_per_use"]))
        return cls(d, geom, mode, max(1, round(US / score.rate)), max(1, int(score.damage)), hit_delay_us=hit_delay_us,
                   mana=mana, scored_against=scored_against, **kw)


# ------------------------------------------------------------------ the run

def _layout(wl, level):
    p = wl.value
    hp = level.life * p("life_multiplier_pct") // 100
    if hp < 1:
        raise ValueError("monster life rounds to zero")
    if wl.kind == "boss":
        win = p("targetable_windows_s")
        arrive = -(-p("route_leg_units") * US // p("route_speed_units_per_s"))
        windows = tuple((arrive + a * US, arrive + b * US) for a, b in win)
        places = (geometry.Place("boss", 0, 0, hp, windows),)
        if p("layout_count") > 1:
            places += tuple(geometry.Place(f"boss{i}", i * p("layout_spacing_units"), 0, hp, windows)
                            for i in range(1, p("layout_count")))
        return geometry.Layout(places)
    make = geometry.dense_layout if wl.layout == "dense" else geometry.spread_layout
    return make(p("layout_count"), p("layout_spacing_units"), hp)


def _hits(wl, pre, route):
    p = wl.value
    horizon_us = p("hit_horizon_s") * US
    streams = [(p("attack_interval_us"), p("attack_multiplier_pct"), p("attack_shares_pct"))]
    if "slam_interval_us" in wl.assumptions:
        streams.append((p("slam_interval_us"), p("slam_multiplier_pct"), p("slam_shares_pct")))
    out = []
    for interval, mult, shares in streams:
        hit = pre.hit(_fractions(shares), Fraction(mult, 100), hit_rate=US / interval)
        count = -(-horizon_us // interval)
        for si, stop in enumerate(route.stops):
            for place in stop.layout.places:
                out.append(survival_run.EnemyHit(0, hit, count, interval, si, place.name))
    return tuple(out)


def _mana_check(mana, uses, hit_delay_us):
    """Can the pool pay every use? Regeneration is continuous and capped at the pool; a use is paid at its cast time."""
    have, last, low = float(mana.pool), 0, float(mana.pool)
    for _, hit_t, *_rest in uses:
        t = hit_t - hit_delay_us
        have = min(mana.pool, have + mana.gain_per_s * (t - last) / US)
        last = t
        if have < mana.cost_per_use:
            return {"pass": False, "first_short_at_us": t, "min_mana": round(min(low, have), 3)}
        have -= mana.cost_per_use
        low = min(low, have)
    return {"pass": True, "first_short_at_us": None, "min_mana": round(low, 3)}


def run(wl, build, snapshot_pair, rules, *, mana_sustain=False):
    """Run one workload for one build and return the G3M result dict. `build` is a `BuildInputs`.
    `mana_sustain=True` (opt-in) also requires the build to pay every use (see `_mana_check`); it is refused with Mind Over
    Matter, where mana is also the damage pool."""
    if not isinstance(wl, WorkloadDef) or not isinstance(build, BuildInputs):
        raise TypeError("expected a WorkloadDef and BuildInputs")
    if build.scored_against is not None and build.scored_against != wl.hash:
        raise ValueError("the build's damage was scored against another workload")
    if mana_sustain and build.mana is None:
        raise ValueError("mana sustain needs BuildInputs.mana (a build that pays in Mana, without Mind Over Matter)")
    if mana_sustain and build.defences.mana_share:
        raise ValueError("mana sustain is not combined with Mind Over Matter: mana is also the damage pool")
    pre = preset(wl, snapshot_pair, rules)
    layout = _layout(wl, pre.stats)
    p = wl.value
    stops = tuple(geometry.Stop(layout, p("route_leg_units")) for _ in range(p("route_stops")))
    route = geometry.Route(stops, p("route_speed_units_per_s"))
    scen = survival_run.Scenario(build.defences, rules, survival_run.Workload(_hits(wl, pre, route)), build.recovery,
                                 build.evasion)
    cast = geometry.Cast(build.mode, build.interval_us, build.damage_per_hit, build.hit_delay_us, stacking=build.stacking,
                         max_casts=build.max_casts)
    proxy = geometry.simulate(route, build.geometry, cast, scen)
    s = proxy.survival
    horizon_us = p("hit_horizon_s") * US
    checks = {"complete": proxy.complete, "alive": s["died_at_us"] is None,
              "life_floor": s["min_life"] >= build.defences.life * p("threshold_min_life_pct") / 100,
              "within_timeout": proxy.complete and proxy.clear_time_us <= p("threshold_timeout_s") * US,
              "within_hit_horizon": s["end_us"] <= horizon_us, "mana": None}
    mana = None
    if mana_sustain:
        mana = _mana_check(build.mana, proxy.uses, build.hit_delay_us)
        checks["mana"] = mana["pass"]
    reasons = []
    if not checks["complete"]:
        reasons.append("clear incomplete: " + proxy.reason)
    if not checks["alive"]:
        reasons.append(s["reason"])
    elif not checks["life_floor"]:
        reasons.append(f"life fell to {s['min_life']}, below the {p('threshold_min_life_pct')} percent floor")
    if checks["complete"] and not checks["within_timeout"]:
        reasons.append(f"proxy time above the {p('threshold_timeout_s')} s timeout")
    if not checks["within_hit_horizon"]:
        reasons.append(f"the clear outlasts the {p('hit_horizon_s')} s of declared hits")
    if mana is not None and not mana["pass"]:
        reasons.append(f"mana cannot pay a use at {mana['first_short_at_us']} us")
    ok = all(v for v in checks.values() if v is not None)
    time_key = "proxy_clear_time_us" if wl.kind == "clear" else "proxy_boss_time_us"
    survival = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in s.items() if k not in ("not_modeled",)}
    return {"schema": RESULT_SCHEMA, "tier": TIER, "validation": VALIDATION, "gameplay_validated": False, "label": LABEL,
            "workload": {"id": wl.id, "hash": wl.hash, "kind": wl.kind, "set_version": SET_VERSION},
            "monster_stats_sha256": MONSTER_STATS_SHA256, time_key: proxy.clear_time_us, "complete": proxy.complete,
            "pass": ok, "reasons": reasons, "checks": checks, "survival": survival, "mana": mana,
            "geometry": {"casts": proxy.casts, "kills": proxy.kills, "travel_us": proxy.travel_us, "fight_us": proxy.fight_us,
                         "wait_us": proxy.wait_us, "blocked_hits": proxy.blocked_hits,
                         "max_targets_in_a_use": proxy.max_targets_in_a_use, "label": proxy.label},
            "build": {"damage_per_hit": build.damage_per_hit, "interval_us": build.interval_us, "life": build.defences.life,
                      "energy_shield": build.defences.energy_shield, "damage_scored_against": build.scored_against},
            "assumptions": {k: a["value"] for k, a in sorted(wl.assumptions.items())},
            "not_modeled": list(NOT_MODELED) + list(s["not_modeled"])}


def sensitivity(wl, build, snapshot_pair, rules, *, mana_sustain=False):
    """Run the workload and each listed alternative of each assumption, one at a time. `build` is a `BuildInputs` or a
    function of a workload returning one (rescore a build when the enemy changes). Rows: key, value, pass, time, reasons."""
    def one(w, key, value):
        b = build(w) if callable(build) else build
        r = run(w, b, snapshot_pair, rules, mana_sustain=mana_sustain)
        t = r.get("proxy_clear_time_us", r.get("proxy_boss_time_us"))
        return {"key": key, "value": value, "pass": r["pass"], "time_us": t, "reasons": r["reasons"]}
    rows = [one(wl, None, None)]
    for key in sorted(wl.assumptions):
        for alt in wl.assumptions[key]["alternatives"]:
            rows.append(one(wl.variant(key, alt), key, alt))
    return rows


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="Write the workload set definitions.")
    parser.add_argument("--write", type=Path, required=True)
    args = parser.parse_args(argv)
    args.write.write_text(json.dumps(workload_set(), indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(workload_set()["set_hash"])


if __name__ == "__main__":
    main()
