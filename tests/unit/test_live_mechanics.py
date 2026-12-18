import pytest
from fractions import Fraction

import pob2opt.chayula.live_mechanics as M
from pob2opt.chayula.live_proxy import compare

DEV = {"route_dev", "moving_boss_dev", "stationary_boss_dev"}


def tables(*nodes):
    stats = [{"Id": "other"}, {"Id": M.DOUBLE}]
    return {"Stats": stats, "PassiveSkills": [
        {"PassiveSkillGraphId": g, "Stats": [i], "Stat1Value": v} for g, i, v in nodes]}


def test_double_chance_sums_nothing_when_absent():
    assert M.double_chance(tables((1, 0, 9)), {1}) == 0
    assert M.double_chance(tables((1, 1, 20)), set()) == 0


def test_double_chance_single_source():
    assert M.double_chance(tables((1, 1, 20), (2, 0, 7)), {1, 2}) == 20


def test_double_chance_rejects_duplicates_and_bad_index():
    with pytest.raises(ValueError):
        M.double_chance(tables((1, 1, 20), (2, 1, 10)), {1, 2})
    with pytest.raises(ValueError):
        M.double_chance(tables((1, 5, 20)), {1})


def test_volley_exact_quality_no_dual():
    v = M.volley({"base_number_of_projectiles": 4},
                 {"quality": 20, "perQuality": 0.1}, False, 0, False, 1)
    assert v["quality_bonus"] == 2 and v["multiplier"] == 1
    assert set(v["cases"]) == {6}
    case = v["cases"][6]
    assert case["expected_projectiles_fired"] == 6 and "chain_from_bleeding" not in case


def test_volley_bounds_rounding_with_dual():
    stats = {"base_number_of_projectiles": 4, M.DUAL: 50}
    v = M.volley(stats, {"quality": 5, "perQuality": 0.5}, True, 50, True, 20)
    assert v["multiplier"] == Fraction(3, 2)
    assert set(v["cases"]) == {9, 10, 11}
    assert v["cases"][9]["expected_projectiles_fired"] == Fraction(27, 2)
    assert "chain_from_bleeding" in v["cases"][9]


def test_ownership_filters_effects_and_merges_grants(monkeypatch):
    seen = {}

    def fake(effects, grants):
        seen["effects"], seen["grants"] = effects, grants
        return {"skills": {"ok": 1}, "rejected": []}

    monkeypatch.setattr(M, "reconcile", fake)
    cap = {"effects": [{"skill": s} for s in (M.HERALD, M.SACRIFICE, "A", "B")],
           "items": [{"skill": "A"}]}
    assert M.ownership(cap, [{"skill": "C"}]) == {"ok": 1}
    assert [e["skill"] for e in seen["effects"]] == [M.HERALD, M.SACRIFICE, "A"]
    assert seen["grants"] == [{"skill": "C"}, {"skill": "A"}]


@pytest.mark.parametrize("life", [1, 50, 1000, 10**7])
@pytest.mark.parametrize("hit,rate,speed", [(100, 2, 1.2), (5000, 4, 0.8)])
def test_exposure_zero_defense_matches_compare_deaths(life, hit, rate, speed):
    row = dict(hit=hit, rate=rate, mana=100, cost=10, regen=5, speed=speed, life=life,
               es=0, fire=0, cold=0, lightning=0)
    args = [row[k] for k in ("hit", "rate", "mana", "cost", "regen", "speed", "life")]
    base = {(r["scenario"], r["seed"], r["order"]): r
            for r in compare(*args, mitigation=0)["runs"]}
    out = M.exposure(row, 0, 0)
    assert {r["scenario"] for r in out} == DEV
    assert {(r["scenario"], r["seed"], r["order"]) for r in out} == set(base)
    for r in out:
        ref = base[(r["scenario"], r["seed"], r["order"])]
        died = r["death_ms"] is not None
        assert died == (ref["status"] == "death")
        if died:
            assert r["death_ms"] == ref["elapsed_ms"]
            assert r["death_ms"] <= r["window_ms"]
            assert r["life_min"] <= 0
        assert r["avoided"] == 0 and r["shield_end"] == 0


@pytest.mark.parametrize("craftable,drop", [(True, False), (False, True), (False, False)])
def test_probe_grant_trial_checks_identity_and_links(monkeypatch, craftable, drop):
    from types import SimpleNamespace
    xml = b"""<PathOfBuilding2><Build level="10"/>
        <Skills><Skill><Gem skillId="HeraldOfChayulaPlayer" level="3" gemId="same"/>
          <Gem skillId="Support"/></Skill>
          <Skill source="Tree:1"><Gem skillId="HeraldOfChayulaPlayer" gemId="same"/></Skill>
        </Skills></PathOfBuilding2>"""
    grant = dict(skill=M.HERALD, source="Tree:1", gem_id="same", craftable=craftable)
    captured = dict(dual=True, items=[], avoid=0, regen=0, onHit=0, onKill=0)
    effect = dict(skill=M.HERALD, active=True, level=3)
    calls = []

    def evaluate(code):
        if code != M.CAPTURE:
            calls.append(code)
            return True
        if calls:
            return dict(captured, effects=[dict(effect, group=1, source="Tree:1")])
        return dict(captured, effects=[dict(effect, group=1, source=""),
                                      dict(effect, group=2, source="Tree:1")])

    links = [dict(skillId=M.HERALD)]
    if not drop:
        links.append(dict(skillId="Support", enabled=True))
    session = SimpleNamespace(engine=SimpleNamespace(eval_lua=evaluate),
                              load_exact_build=lambda _: None,
                              legality_state=lambda: dict(socketGroups=[dict(index=1, gems=links)]))
    monkeypatch.setattr(M, "owned_pool", lambda _: dict(errors=[], pool=[]))
    monkeypatch.setattr(M, "parse_xml", lambda _: dict(allocations=[1]))
    monkeypatch.setattr(M, "tree_grants", lambda *_: [grant])
    monkeypatch.setattr(M, "effect_stats", lambda *_: {M.DECAY: 9})
    monkeypatch.setattr(M, "exposure", lambda *a, **k: [])
    monkeypatch.setattr(M, "replay", lambda *_: (
        dict(accepted=True, hit=25, rate=1, speed=1, life=10, dps=25, accuracy=100),
        dict(weaponSet1PointsUsed=0, weaponSet2PointsUsed=0)))
    if drop:
        with pytest.raises(ValueError, match="linked skills"):
            M.probe(session, xml, tables())
        return
    report = M.probe(session, xml, tables())
    assert report["original"][M.HERALD]["unresolved"]
    if craftable:
        assert calls == [] and "base_decay_per_eligible_hit" not in report
    else:
        assert len(calls) == 1
        assert report["base_decay_per_eligible_hit"] == 9
        assert report["support_ids"][M.HERALD] == ["Support"]
