"""Direct-attack proxy over the development fixtures."""
from dataclasses import replace
from fractions import Fraction

from . import chains as C, encounter as E, rotations as R, scenarios as S

REACH = 2
BASE_SPEED = 5  # m/s, multiplied by `speed`
MOVE_LOCK = 1000  # ms, so the step is whole metres
FIELDS = ("cleanup_ms", "setup_ms", "wait_ms", "tail_ms",
          "resource_stall_ms", "life_min", "damage")


def _plain(v):
    if isinstance(v, Fraction):
        return str(v) if v.denominator != 1 else int(v)
    if isinstance(v, (tuple, list)):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    return v


def build(hit, rate, mana, cost, regen):
    """Attack only build. rate is attacks per second. No stacks, no transfer."""
    lock = max(1, round(1000 / rate))
    return E.Build(
        R.Kit((
            R.Spec("attack", cost=cost, lock=lock, reach=REACH, damage=hit),
            R.Spec("pop", lock=lock, reach=REACH, need=1),
            R.Spec("move", lock=MOVE_LOCK, step=1),  # step set by compare
            R.Spec("wait", lock=100),
            R.Spec("curse", lock=lock, reach=REACH),
            R.Spec("buff", lock=lock),
            R.Spec("flask", lock=lock, uses=0)),
            mana, regen=regen),
        R.Policy(1, ()),
        transfer=0, blast=0)


def compare(hit, rate, mana, cost, regen, speed, life, *, mitigation=0, capture_hits=False):
    if capture_hits and mitigation != 100:
        raise ValueError("incoming capture needs an uninterrupted trace")
    b = replace(build(round(hit), rate, round(mana), round(cost), round(regen)), life=round(life),
                mitigation=mitigation)
    step = max(1, round(BASE_SPEED * speed * MOVE_LOCK / 1000))
    specs = tuple(replace(s, step=step) if s.name == "move" else s for s in b.kit.specs)
    b = replace(b, kit=replace(b.kit, specs=specs))
    runs = []
    for path in sorted(S.DEV_DIR.glob("*_dev.json")):
        sc = S.load(path)
        if capture_hits:
            raw = {e["id"]: e["hit"]["damage"] for e in S.entities(sc)}
        for seed in S.DEV_SEEDS:
            for order in C.ORDERS:
                attacks = [] if capture_hits else None
                r = E.develop(b, sc, seed, order, attack_times=attacks)
                row = {"scenario": r.scenario, "seed": seed, "order": str(order),
                       "status": r.status, "elapsed_ms": r.elapsed,
                       "kills": len(r.kills)}
                row.update({f: _plain(getattr(r, f)) for f in FIELDS})
                if capture_hits:
                    row["attack_times"] = attacks
                    row["kill_times"] = [t for _, t in r.kills]
                    row["incoming"] = [{"id": e["id"], "t": e["t"], "raw": raw[e["id"]]}
                                       for e in r.incoming]
                runs.append(row)
    if {r["scenario"] for r in runs} != {"route_dev", "moving_boss_dev", "stationary_boss_dev"}:
        raise ValueError("unexpected development fixtures")
    ok = [r for r in runs if r["status"] == "success"]
    return {"inputs": {"mitigation": mitigation, "life": life, "hit": hit, "rate": _plain(rate), "mana": mana, "cost": cost,
                       "regen": regen, "speed": _plain(speed), "reach": REACH,
                       "move_step_m": step, "attack_lock_ms": next(s.lock for s in specs if s.name == "attack")},
            "count": len(runs), "successes": len(ok),
            "failures": sorted({r["status"] for r in runs} - {"success"}),
            "total_elapsed_ms": sum(r["elapsed_ms"] for r in runs),
            "resource_stall_ms": sum(r["resource_stall_ms"] or 0 for r in runs),
            "runs": runs}
