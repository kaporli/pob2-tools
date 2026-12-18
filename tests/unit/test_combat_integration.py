import pytest

from pob2opt.chayula import combat

STAB = dict(avoid=0, life=1000, es=0, fire=0, cold=0, lightning=0, life_regen=0,
            recharge=0, delay=0, duration=1, hit=10, accuracy=100, onhit=0,
            onkill=0, leech=0)


def make_case(lethal=True):
    return combat.Case("route_dev", 1.5, 0.6, 0.5, False, lethal, False)


def enemy(life, x, interval=10**9, damage=1, res=(0, 0)):
    return {"pack": 0, "life": life, "pos": (x, 0.0), "res": list(res),
            "hit": {"interval_ms": interval, "damage": damage}}


def go(monkeypatch, enemies, times, lethal=True):
    monkeypatch.setattr(combat, "packs", lambda fixture: [enemies])
    plan = {"events": [(t, "stab") for t in times]}
    return combat.run({"stab": dict(STAB)}, plan, {}, 0, 10, make_case(lethal), 1000)


def test_death_beats_tie(monkeypatch):
    # The lethal enemy hit and the killing stab both land at 100 ms.
    r = go(monkeypatch, [enemy(10, 0, interval=200, damage=5000)], [100])
    assert r["death_ms"] is not None
    assert r["clear_ms"] is None
    assert r["survival_ms"] == r["death_ms"]
    assert r["kills"] == 0


def test_no_postmortem_credit(monkeypatch):
    # Player dies at 100 ms; stabs at 150 and 200 ms must not be counted.
    r = go(monkeypatch, [enemy(25, 0, interval=200, damage=5000)], [50, 150, 200])
    assert r["death_ms"] is not None
    assert (r["damage"], r["actions"], r["contacts"], r["kills"]) == (10, 1, 1, 0)


@pytest.mark.parametrize("lethal,damage", [(True, 20), (False, 10)])
def test_lethal_hit_included_or_not(monkeypatch, lethal, damage):
    # Killing A stores decay only when lethal hits count, which then blasts B.
    r = go(monkeypatch, [enemy(10, 0), enemy(15, 1)], [100], lethal)
    assert r["death_ms"] is None
    assert r["damage"] == damage
    assert r["kills"] == 1


def test_simultaneous_blast_stacks():
    enemies = [enemy(1, 0), enemy(1, 0.5), enemy(10, 1)]
    hp = [0, 0, 10]
    combat.burst(hp, [5, 5, 0], enemies, [0, 1])
    assert hp == [0, 0, 0]


def test_blast_does_not_chain_and_respects_resist():
    enemies = [enemy(1, 0), enemy(1, 1), enemy(10, 2.5, res=(0, 50))]
    hp = [0, 10, 10]
    combat.burst(hp, [10, 99, 0], enemies, [0])
    # B dies from the blast, but its stored damage never fires.
    assert hp == [0, 0, 10]
    hp = [0, 0, 10]
    combat.burst(hp, [0, 0, 0], enemies, [])
    assert hp == [0, 0, 10]
    hp = [0, 10, 10]
    combat.burst(hp, [0, 0, 0], [enemy(1, 0), enemy(1, 1), enemy(1, 1, res=(0, 50))], [])
    enemies = [enemy(1, 0), enemy(10, 1, res=(0, 50))]
    hp = [0, 10]
    combat.burst(hp, [8, 0], enemies, [0])
    assert hp == [0, 6]


def test_aim_stab_takes_first_alive():
    enemies = [enemy(1, 0), enemy(1, 1), enemy(1, 2)]
    assert combat.aim(enemies, [0, 5, 5], "stab", make_case(), 1) == [(1, 1)]


@pytest.mark.parametrize("name", ["fan", "spin"])
def test_aim_area_only_targets_survivors(name):
    enemies = [enemy(1, 0), enemy(1, 1), enemy(1, 2)]
    hits = combat.aim(enemies, [0, 5, 5], name, make_case(), 8)
    assert all(i in (1, 2) and n > 0 for i, n in hits)


def test_contact_limit():
    from dataclasses import replace
    target = [enemy(100, 0)]
    case = make_case()
    assert combat.aim(target, [100], "fan", case, 20)[0][1] > 1
    assert combat.aim(target, [100], "fan", replace(case, single_contact=True), 20) == [(0, 1)]


def test_optimizer_preserves_matrix_and_blocked_plans():
    row = dict(STAB, mana=1, regen=0, rate=1, cost=0, accepted=True, spirit=0)
    option = dict(skills=dict(stab=row, spin=row, fan=dict(row, cost=2)),
                  counts=dict(fan=(3, 5), spin=(1, 2)), chance=10, decay=5)
    result = combat.optimize({"x": option}, [("stab",), ("fan",)], horizon=2000)
    assert result["plans"]["x/fan"]["blocked"]
    assert result["ranking"][0]["candidate"] == "x/stab"
    assert len(result["rows"]) == 2 * len(list(combat.cases()))
    row["accepted"] = False
    with pytest.raises(ValueError):
        combat.optimize({"x": option}, [("stab",)])


def test_native_links_must_be_active(monkeypatch):
    from pob2opt.chayula import combat_native as N
    from types import SimpleNamespace
    ids = ("MeleeDaggerDaggerPlayer", "EtherealKnivesPlayer", "WhirlingBladesPlayer")
    xml = ("<PathOfBuilding2><Build/><Skills>" + "".join(
        f'<Skill><Gem skillId="{s}"/><Gem skillId="Support"/></Skill>'
        for s in ids) + "</Skills></PathOfBuilding2>").encode()
    monkeypatch.setattr(N, "owned_pool", lambda _: {"errors": [], "pool": []})
    monkeypatch.setattr(N, "replay", lambda *args: (dict(
        accepted=True, hit=1, dps=1, rate=1, speed=1, life=10), {}))
    links = iter([[s, "Support"] for s in ids] + [[ids[0]]])
    session = SimpleNamespace(engine=SimpleNamespace(eval_lua=lambda _: {"links": next(links)}))
    assert set(N.capture(session, xml, {})) == {"stab", "fan", "spin"}
    with pytest.raises(ValueError, match="inactive"):
        N.capture(session, xml, {})
