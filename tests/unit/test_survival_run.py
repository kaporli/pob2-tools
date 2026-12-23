"""Survival gate of a geometry run (#82): synthetic fixtures, plus a replay of saved PoB rows (no PoB access)."""
import json
import math
from pathlib import Path

import pytest

from client_constants_fixture import RULES
from pob2opt.combat import geometry as g
from pob2opt.combat import incoming
from pob2opt.combat import survival_run as sr

ORACLE = Path(__file__).resolve().parents[2] / "docs" / "evidence" / "P09" / "survival-run" / "oracle.json"
GEOM = g.SkillGeometry("Nova", 1, 100, 1, 0, 0)
S = 1_000_000


def phys(n):
    return incoming.Hit((("physical", n),), 1)


def route(*places):
    return g.Route((g.Stop(g.Layout(tuple(places)), 0),), 1)


# Three casts, one a second: the target (300 hp, 100 a hit) dies at 2 s.
CAST = g.Cast("area", S, 100)
PACK = route(g.Place("a", 0, 0, 300))


def run(defences, hits, recovery=sr.Recovery(), rt=PACK, cast=CAST):
    return g.simulate(rt, GEOM, cast, sr.Scenario(defences, RULES, sr.Workload(tuple(hits)), recovery))


def pressure(n, **kw):
    return sr.EnemyHit(0, phys(100), count=n, interval_us=S // 2, **kw)


def test_no_workload_leaves_result_unmodeled():
    r = g.simulate(PACK, GEOM, CAST).to_dict()
    assert r["survival"] == g.SURVIVAL and r["survival"]["modeled"] is False and r["survival"]["practical_gate"] is False


def test_dies_before_completion_fails():
    r = run(incoming.Defences(250), [pressure(5)])
    s = r.to_dict()["survival"]
    assert r.complete and r.clear_time_us == 2 * S
    assert s["modeled"] and s["died_at_us"] == S and s["completed"] is False
    assert s["practical_gate"] is False and "before the last target dies" in s["reason"]


def test_survives_passes():
    s = run(incoming.Defences(1000), [pressure(5)]).to_dict()["survival"]
    assert s["died_at_us"] is None and s["completed"] is True and s["practical_gate"] is True
    assert s["hits_applied"] == 5 and s["life_left"] == 500


def test_hit_at_the_instant_of_the_last_kill_counts():
    s = run(incoming.Defences(100), [sr.EnemyHit(2 * S, phys(100))]).to_dict()["survival"]
    assert s["died_at_us"] == 2 * S and s["practical_gate"] is False


def test_no_workload_output_equals_main():
    """Full to_dict() without a workload equals the JSON saved from origin/main code before this change."""
    geom = g.SkillGeometry("Nova", 1, 20, 1, 0, 0)
    cases = {
        "area_two_stops": (g.Route((g.Stop(g.dense_layout(5, 10, 250), 30), g.Stop(g.spread_layout(3, 15, 120, "s"), 50)), 20),
                           geom, g.Cast("area", 700_000, 100, 150_000)),
        "boss_windows": (g.Route((g.Stop(g.Layout((g.Place("boss", 0, 0, 300, windows=((1_000_000, 2_500_000), (4_000_000, 9_000_000))),)), 0),), 10),
                         geom, g.Cast("area", 500_000, 100)),
        "incomplete": (g.Route((g.Stop(g.Layout((g.Place("x", 0, 0, 100, windows=()),)), 5),), 10), geom, g.Cast("area", 500_000, 100)),
    }
    got = json.loads(json.dumps({k: g.simulate(*v).to_dict() for k, v in cases.items()}, sort_keys=True))
    assert got == json.loads((Path(__file__).parent / "geometry_golden.json").read_text(encoding="utf-8"))


def test_hits_after_the_clear_do_not_count():
    s = run(incoming.Defences(100), [sr.EnemyHit(2 * S + 1, phys(100))]).to_dict()["survival"]
    assert s["practical_gate"] is True and s["hits_applied"] == 0 and s["hits_skipped"] == 1


def test_recovery_between_hits_saves_the_build():
    hits = [sr.EnemyHit(0, phys(100), count=3, interval_us=S)]
    assert run(incoming.Defences(250), hits).to_dict()["survival"]["died_at_us"] == 2 * S
    s = run(incoming.Defences(250), hits, sr.Recovery(life_per_s=100)).to_dict()["survival"]
    assert s["practical_gate"] is True and s["life_left"] == 150  # topped up to the 250 cap before each hit


def test_energy_shield_recharge_is_capped_and_taken_first():
    hits = [sr.EnemyHit(0, phys(80), count=3, interval_us=S)]
    s = run(incoming.Defences(100, energy_shield=100), hits, sr.Recovery(energy_shield_per_s=1000)).to_dict()["survival"]
    assert s["life_left"] == 100 and s["energy_shield_left"] == 20


def test_mind_over_matter_mana_is_spent_before_life_and_regenerates():
    hits = [sr.EnemyHit(0, phys(100), count=3, interval_us=S)]
    plain = incoming.Defences(100)
    mom = incoming.Defences(100, mana=200, mana_share=100)
    assert run(plain, hits).to_dict()["survival"]["died_at_us"] == 0
    s = run(mom, hits).to_dict()["survival"]
    assert s["died_at_us"] == 2 * S and s["mana_left"] == 0 and s["life_left"] == 0
    s = run(mom, hits, sr.Recovery(mana_per_s=100)).to_dict()["survival"]
    assert s["practical_gate"] is True and s["life_left"] == 100 and s["mana_left"] == 100


def test_mitigation_applies_to_each_hit():
    d = incoming.Defences(100, resistances=(("fire", 50),))
    s = run(d, [sr.EnemyHit(0, incoming.Hit((("fire", 100),), 1), count=2, interval_us=S)]).to_dict()["survival"]
    assert s["life_left"] == 0 and s["died_at_us"] == S


def test_invulnerability_windows_do_not_stop_incoming_damage():
    boss = g.Place("boss", 0, 0, 100, windows=((S, 5 * S),))
    rt = route(boss)
    sourceless = run(incoming.Defences(50), [sr.EnemyHit(S // 2, phys(100))], rt=rt).to_dict()
    assert sourceless["clear_time_us"] == S and sourceless["survival"]["died_at_us"] == S // 2
    from_boss = run(incoming.Defences(50), [sr.EnemyHit(S // 2, phys(100), stop=0, source="boss")], rt=rt).to_dict()
    assert from_boss["survival"]["died_at_us"] == S // 2 and from_boss["survival"]["practical_gate"] is False


def test_source_hits_end_when_the_source_dies():
    s = run(incoming.Defences(10**6), [sr.EnemyHit(0, phys(1), count=10, interval_us=S, stop=0, source="a")]).to_dict()["survival"]
    assert s["hits_applied"] == 3 and s["hits_skipped"] == 7  # 0, 1 s and 2 s (the instant it dies)


def test_source_hits_wait_for_the_stop():
    rt = g.Route((g.Stop(g.Layout((g.Place("a", 0, 0, 100),)), 0), g.Stop(g.Layout((g.Place("b", 0, 0, 200),)), 10)), 10)
    s = run(incoming.Defences(10**6), [sr.EnemyHit(0, phys(1), count=5, interval_us=S, stop=1, source="b")], rt=rt).to_dict()["survival"]
    assert s["hits_applied"] == 2 and s["hits_skipped"] == 3  # stop 1 is reached at 1 s, b dies at 2 s


def test_incomplete_clear_fails_with_its_reason():
    rt = route(g.Place("ghost", 0, 0, 100, windows=()))
    r = run(incoming.Defences(10**6), [sr.EnemyHit(0, phys(1))], rt=rt)
    s = r.to_dict()["survival"]
    assert r.complete is False and s["completed"] is False and s["practical_gate"] is False
    assert s["reason"].startswith("clear incomplete")


def test_death_in_an_incomplete_run_is_reported():
    rt = route(g.Place("ghost", 0, 0, 100, windows=()))
    s = run(incoming.Defences(50), [sr.EnemyHit(0, phys(100))], rt=rt).to_dict()["survival"]
    assert s["died_at_us"] == 0 and s["practical_gate"] is False


def test_unknown_source_and_bad_inputs_are_refused():
    with pytest.raises(ValueError, match="not a target"):
        run(incoming.Defences(10), [sr.EnemyHit(0, phys(1), stop=0, source="nobody")])
    with pytest.raises(ValueError, match="not a target"):
        run(incoming.Defences(10), [sr.EnemyHit(0, phys(1), stop=3, source="a")])
    bad = [lambda: sr.EnemyHit(-1, phys(1)), lambda: sr.EnemyHit(0, phys(1), count=2),
           lambda: sr.EnemyHit(0, phys(1), count=0), lambda: sr.EnemyHit(0, phys(1), count=2, interval_us=0),
           lambda: sr.EnemyHit(0, phys(1), stop=0), lambda: sr.EnemyHit(0, phys(1), source="a"),
           lambda: sr.EnemyHit(0, "hit"), lambda: sr.EnemyHit(0.5, phys(1)), lambda: sr.Workload(()),
           lambda: sr.Workload((sr.EnemyHit(0, phys(1), count=sr.MAX_EXPANDED + 1, interval_us=1),)),
           lambda: sr.Recovery(life_per_s=-1), lambda: sr.Recovery(mana_per_s=math.inf), lambda: sr.Recovery(life_per_s=True),
           lambda: sr.Scenario(incoming.Defences(1), RULES, sr.Workload((sr.EnemyHit(0, phys(1)),)), "x")]
    for make in bad:
        with pytest.raises(ValueError):
            make()


def test_pob_hits_to_die_replay():
    """Saved PoB 0.26.0 rows: one hit repeating, no recovery. The timeline's hit count is PoB's hits to die (rounded up).
    PoB batches after 50 iterations, so rows at or above 50 hits are not compared (scripts/check_survival_run.py lists them)."""
    rows = json.loads(ORACLE.read_text(encoding="utf-8"))["rows"]
    assert len(rows) == 63
    assert json.loads(ORACLE.read_text(encoding="utf-8"))["skipped_rows"] == 0
    batched = {r["name"]: r["timeline_hits"] for r in rows if r["pob_batched"]}
    assert batched == {"es_2k_life_1k_None": 170, "hybrid_None": 171}
    compared = 0
    for r in rows:
        if r["pob_batched"]:
            continue
        d = incoming.Defences(r["life"], r["energy_shield"], r["armour"], r["evasion"], tuple(map(tuple, r["resistances"])))
        hit = incoming.Hit(tuple(map(tuple, r["damage"])), r["accuracy"], r["crit_chance"], r["crit_bonus"],
                           tuple(map(tuple, r["penetration"])))
        wl = sr.Workload((sr.EnemyHit(0, hit, count=60, interval_us=S),))
        s = sr.evaluate(sr.Scenario(d, RULES, wl), None, {}, {}, 60 * S, True, "")
        assert s["died_at_us"] // S + 1 == math.ceil(r["pob_mitigated_hits"] - 1e-9), r["name"]
        if r["evade_chance"] == 0:
            assert s["died_at_us"] // S + 1 == math.ceil(r["pob_total_hits"] - 1e-9), r["name"]
        compared += 1
    assert compared == 61


def test_damage_past_energy_shield_reaches_life():
    # 5 hits of 100: half of each past the shield is 250 of 260 Life, the shield holds the rest; all of it past the shield kills at the third
    d = incoming.Defences(260, 1000)
    half, whole = (run(incoming.mitigated(d, bypass=(("physical", p),)), [pressure(5)]).to_dict()["survival"] for p in (50, 100))
    assert half["died_at_us"] is None and half["min_life"] == 10 and whole["died_at_us"] == S
    assert run(d, [pressure(5)]).to_dict()["survival"]["min_life"] == 260


def test_block_and_deflection_scale_the_hits_only_when_the_defences_carry_them():
    # 5 hits of 100 half a second apart against 250 life: dies at the third without block; a 60% block share lets 40 through per hit.
    def spressure(n):
        return sr.EnemyHit(0, incoming.sourced(phys(100), "strike"), count=n, interval_us=S // 2)

    plain = run(incoming.Defences(250), [spressure(5)]).to_dict()["survival"]
    blocked = incoming.MitigatedDefences(250, block=tuple((s, 60.0) for s in incoming.BLOCK_SOURCES))
    got = run(blocked, [spressure(5)], sr.Recovery(from_client=True)).to_dict()["survival"]
    assert plain["died_at_us"] is not None and got["died_at_us"] is None
    assert got["min_life"] == pytest.approx(250 - 5 * 40)
    assert got["avoidance"]["block"] == "expected share of each hit" and got["avoidance"]["deflection"].startswith("off")
    # a block that gives back life: 60% of 30 after each hit
    heals = incoming.MitigatedDefences(250, block=blocked.block, block_gain=(30, 0, 0))
    assert run(heals, [spressure(5)]).to_dict()["survival"]["min_life"] == pytest.approx(122)  # 250, -40, +18 each time: the lowest value is right after the fifth hit, before its gain
    # without the fields the result is the old one
    assert run(incoming.Defences(250), [spressure(5)]).to_dict()["survival"] == plain
