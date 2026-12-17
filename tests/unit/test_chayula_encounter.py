from dataclasses import replace
from fractions import Fraction

import pytest

from pob2opt.chayula import encounter as E, encounter_stats as stats
from pob2opt.chayula import rotations as R, scenarios as S, chains as C


def build():
    kit = R.Kit((
        R.Spec("attack", lock=500, damage=1000, duration=4000),
        R.Spec("pop", lock=500, need=1, per_stack=600),
        R.Spec("move", lock=500, step=5),
        R.Spec("wait", lock=500),
        R.Spec("curse", lock=500, duration=4000),
        R.Spec("buff", lock=500, duration=60000),
        R.Spec("flask", lock=500, uses=0)),
        100, max_stacks=10)
    return E.Build(kit, R.Policy(10, ()))


def sample(name, b=None, seed=11, order=C.ORDERS[0]):
    return E.develop(b or build(), S.load(S.DEV_DIR / (name+".json")), seed, order)


def diagnostic():
    b = build()
    specs = tuple(replace(s, reach=10, per_stack=110) for s in b.kit.specs)
    return replace(b, mitigation=70, regen=80, kit=replace(b.kit, specs=specs))


def matrix(b):
    return [sample(path.stem, b, seed, order) for path in sorted(S.DEV_DIR.glob("*.json"))
            for seed in S.DEV_SEEDS for order in C.ORDERS]


def test_two_pack():
    r = sample("trace_two_pack")
    assert r.kills == (("p1.0", 4000), ("p2.0", 9500))
    assert r.clear_ms == 12500 and r.cleanup_ms == 3000
    assert [(h["t"], h["hp"]) for h in r.incoming] == [(3379, 980), (7643, 960)]
    slower = sample("trace_two_pack", replace(build(), policy=R.Policy(10, ("buff",))))
    assert slower.clear_ms == 13000 and slower.setup_ms == 500
    for hp, status in ((40, "death"), (41, "success")):
        result = sample("trace_two_pack", replace(build(), life=hp))
        assert result.status == status
        assert (result.clear_ms is None) == (hp == 40)
    assert sample("trace_two_pack", replace(build(), life=40, mitigation=50)).life_min == 20
    assert sample("trace_two_pack", replace(build(), life=40, regen=10)).life_min == 20


def test_failure_metrics():
    b = build()
    def change(**kw):
        return replace(b, kit=replace(b.kit, specs=(replace(b.kit.specs[0], **kw),)+b.kit.specs[1:]))
    stall = sample("trace_two_pack", change(damage=0, duration=0))
    assert stall.status == "stall" and stall.clear_ms is None
    sc = S.load(S.DEV_DIR / "trace_two_pack.json")
    sc.update(timeout_ms=6000, stall_ms=5000)
    timeout = E.develop(b, sc, 11, C.ORDERS[0])
    assert timeout.status == "timeout" and timeout.clear_ms is None
    assert stats.summary([timeout], [11])["median_ms"] is None
    r = sample("trace_two_pack", seed=23)
    other = replace(r, seed=47, elapsed=13500)
    m = stats.summary([timeout, r, other], S.DEV_SEEDS)
    assert (m["count"], m["total"], m["failure"]) == (2, 3, Fraction(1,3))
    assert (m["median_ms"], m["p90_ms"]) == (13000, 13500)
    with pytest.raises(ValueError):
        stats.summary([r, r], [23,47])


def test_frozen_and_lock():
    b = diagnostic()
    runs = matrix(b)
    assert len(runs) == 48
    for run in runs:
        sc = S.load(S.DEV_DIR / (run.scenario+".json"))
        assert run.clear_ms and set(dict(run.kills)) == {e["id"] for e in S.entities(sc)}
        assert len(run.kills) == len(dict(run.kills))
    first, second = [sample("route_dev", b, order=o) for o in C.ORDERS]
    assert first.packs[0][1] < second.packs[0][1]
    assert first.packs[1][1]-first.packs[0][1] == second.packs[1][1]-second.packs[0][1]
    assert first.tail_ms > 0
    a, m = [sample(x+"_boss_dev", b) for x in ("stationary","moving")]
    assert a.dps > m.dps > 0
    assert not stats.observation(first, a, m).supported
    locked = E.lock(b, runs)
    with pytest.raises(ValueError):
        E.lock(b, [first])
    with pytest.raises(ValueError):
        replace(locked, build=build())
    with pytest.raises(ValueError, match="policy changed"):
        replace(locked, digest="corrupt")
    with pytest.raises(ValueError, match="validation split"):
        locked.replay(S.load(S.DEV_DIR / "route_dev.json"), 11, C.ORDERS[0])
    for sc in S.sealed_bundle(10161, "synthetic", set()).values():
        with pytest.raises(ValueError):
            E.develop(b, sc, 10161, C.ORDERS[0])
        for order in C.ORDERS:
            r = locked.replay(sc, 10161, order)
            assert r.status == "success"
            assert r.policy_hash == locked.digest and r == locked.replay(sc, 10161, order)


def test_order_effect_and_control():
    b = diagnostic()
    sc = S.load(S.DEV_DIR / "route_dev.json")
    assert [p["kind"] for p in sc["packs"][:2]] == ["dense", "scattered"]
    def spans(candidate):
        r = E.develop(candidate, sc, 11, C.ORDERS[0])
        return r.packs[0][1], r.packs[1][1] - r.packs[0][1]
    assert spans(b) == (5000, 6500)
    assert spans(replace(b, transfer=0)) == (5500, 6500)


def test_same_tick_and_resource_stall():
    b = build()
    def change(**kw):
        return replace(b, kit=replace(b.kit, specs=(replace(b.kit.specs[0], **kw),)+b.kit.specs[1:]))
    run = sample("trace_two_pack", change(cost=101))
    assert run.resource_stall_ms == 30000 and run.clear_ms is None
    run = sample("trace_two_pack", replace(change(lock=379, damage=2000), life=20))
    assert run.status == "death" and not run.kills and run.elapsed == 3379


def test_window_is_not_a_kill():
    b = diagnostic()
    kit = replace(b.kit, specs=(replace(b.kit.specs[0], damage=10),)+b.kit.specs[1:])
    b = replace(b, kit=kit)
    run = sample("stationary_boss_dev", b)
    assert run.status == "window" and not run.kills and run.clear_ms is None
    assert run.dps > 0 and run.elapsed == 60000
