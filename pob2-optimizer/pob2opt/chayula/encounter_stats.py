"""Per-seed encounter runs and their summaries for the chayula rotation model."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from .frontier import Obs

SUCCESS = "success"
_INTS = ("seed", "elapsed", "tail_ms", "setup_ms", "wait_ms", "cleanup_ms", "resource_stall_ms")


def _num(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)):
        raise ValueError(f"{name} must be an int or Fraction")
    return Fraction(value)


@dataclass(frozen=True)
class Run:
    scenario: str
    seed: int
    status: str
    elapsed: int
    life_min: Fraction
    kills: tuple
    packs: tuple
    tail_ms: int
    setup_ms: int
    wait_ms: int
    cleanup_ms: int
    damage: Fraction
    incoming: tuple
    flags: tuple
    policy_hash: str
    order: str
    resource_stall_ms: int = 0
    setup_actions: tuple = ()

    def __post_init__(self):
        for key in _INTS:
            value = getattr(self, key)
            if type(value) is not int:
                raise ValueError(f"{key} must be an integer")
            if value < 0 and key != "seed":
                raise ValueError(f"negative {key}")
        for key in ("scenario", "status", "policy_hash", "order"):
            if not isinstance(getattr(self, key), str):
                raise ValueError(f"{key} must be a string")
        for key in ("life_min", "damage"):
            object.__setattr__(self, key, _num(getattr(self, key), key))
        if self.damage < 0:
            raise ValueError("negative damage")
        for key in ("kills", "packs", "incoming", "flags"):
            object.__setattr__(self, key, tuple(getattr(self, key)))

    @property
    def alive(self):
        return self.life_min > 0

    @property
    def clear_ms(self):
        """Elapsed ms for a successful run that ended alive, else None."""
        return self.elapsed if self.status == SUCCESS and self.alive else None

    @property
    def dps(self):
        """Damage per second of elapsed time, None for a zero-length run."""
        return self.damage / Fraction(self.elapsed, 1000) if self.elapsed else None


def _rank(times, num, den):
    """Nearest-rank percentile (rank = ceil(n * num / den)) of sorted times."""
    return times[max(1, -(-len(times) * num // den)) - 1]


def summary(runs, seeds):
    runs, seeds = list(runs), list(seeds)
    if not runs or not seeds:
        raise ValueError("no runs or seeds")
    for key in ("scenario", "policy_hash", "order"):
        if len({getattr(r, key) for r in runs}) != 1:
            raise ValueError(f"runs mix more than one {key}")
    run_seeds = [r.seed for r in runs]
    if len(set(seeds)) != len(seeds) or len(set(run_seeds)) != len(run_seeds):
        raise ValueError("duplicate seeds")
    if set(seeds) != set(run_seeds):
        raise ValueError("runs do not cover exactly the requested seeds")
    times = sorted(t for t in (r.clear_ms for r in runs) if t is not None)
    total = len(runs)
    return {
        "scenario": runs[0].scenario,
        "policy_hash": runs[0].policy_hash,
        "order": runs[0].order,
        "seeds": [(r.seed, r.status, r.clear_ms) for r in sorted(runs, key=lambda r: r.seed)],
        "count": len(times),
        "total": total,
        "failure": Fraction(total - len(times), total),
        "median_ms": Fraction(times[(len(times)-1)//2] + times[len(times)//2], 2) if times else None,
        "p90_ms": _rank(times, 9, 10) if times else None,
    }


def _flagged(run, prefix):
    return any(str(f).startswith(prefix) for f in run.flags)


def observation(route, stationary, moving):
    """Combine the route, stationary boss and moving boss runs of one seed."""
    parts = (route, stationary, moving)
    if any(p is None for p in parts):
        seed = next(p.seed for p in parts if p is not None)
        return Obs(seed=seed, supported=False, ok=False)
    if len({p.seed for p in parts}) != 1:
        raise ValueError("runs belong to different seeds")
    if len({(p.policy_hash, p.order) for p in parts}) != 1:
        raise ValueError("runs mix policies or orders")
    supported = False  # unresolved contact and death ordering
    legal = not any(_flagged(p, "illegal") for p in parts)
    ok = legal and all(p.status in (SUCCESS, "timeout", "death", "window") for p in parts)
    done = route.clear_ms is not None
    return Obs(
        seed=route.seed,
        legal=legal,
        supported=supported,
        ok=ok,
        route_survived=route.alive,
        route_done=done,
        stat_ok=stationary.alive and stationary.status in (SUCCESS, "window"),
        mob_ok=moving.alive and moving.status in (SUCCESS, "window"),
        stat_dps=stationary.dps,
        mob_dps=moving.dps,
        clear=Fraction(route.clear_ms, 1000) if done else None,
        setup=Fraction(route.setup_ms, 1000),
    )
