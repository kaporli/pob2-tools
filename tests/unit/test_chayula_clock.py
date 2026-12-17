"""Synthetic timer, state and trace checks for chayula.clock (#160).

Fixtures: scn() with packs A and B, no #158 geometry. Expected values are literals.
"""
import copy

import pytest

from pob2opt.chayula.clock import ClockError, finish, new_state, run


def scn(**kw):
    base = {
        "start": {"pos": [0, 0], "speed": 10, "life": 100, "mana": 50,
                  "charges": {"frenzy": 1}, "flasks": {"f": 1}},
        "actions": {"walk": {}, "dash": {"range": 20, "ms": 200},
                    "attack": {"ms": 500, "damage": 10},
                    "flask": {"heal": 30, "effect_ms": 2000}},
        "packs": [{"id": p, "pos": [100, 0], "offsets": [[0, 0], [1, 0]],
                   "members": {"life": 10}} for p in "AB"],
        "required": ["A"], "finish": {"pos": [100, 0], "radius": 5},
        "timeout_ms": 60000,
    }
    base.update(kw)
    return base


def go(s, script, **kw):
    return run(s, new_state(s), script, **kw)


def walk(x, y=0, **kw):
    return {"op": "walk", "to": [x, y], **kw}


def dash(x, y=0, **kw):
    return {"op": "dash", "to": [x, y], **kw}


def setup(p):
    return {"op": "setup", "pack": p}


def hit(t):
    return {"op": "attack", "target": t}


def ivs(tr, act=None):
    return [e for e in tr if e["ev"] == "interval" and act in (None, e["act"])]


def mono(tr):
    ts = [e["t"] for e in tr]
    assert ts == sorted(ts)


@pytest.mark.parametrize("step,pos", [
    (walk(100), (100.0, 0.0)),
    ({"op": "walk", "path": [[60, 0], [60, 40]]}, (60.0, 40.0))])
def test_100m_cases_charge_elapsed_once(step, pos):
    st, tr = go(scn(), [step])
    assert tr == [{"t": 10000, "ev": "interval", "act": "walk", "t0": 0, "t1": 10000, "m": 100.0}]
    assert (st.t, st.pos, st.active) == (10000, pos, None)


def test_speed_override():
    st, _ = go(scn(), [walk(100, speed=20)])
    assert st.t == 5000


def test_blocked_dash_costs_nothing_and_walk_is_allowed():
    s = scn(obstacles=[{"id": "wall", "rect": [40, -5, 50, 5], "blocks": ["dash"]}])
    cd = {"id": "d", "ms": 9000}
    s["actions"]["dash"]["range"] = 100
    st, tr = go(s, [dash(60, cooldown=cd)])
    assert tr[0] == {"t": 0, "ev": "blocked", "op": "dash", "obstacle": "wall"}
    assert len(ivs(tr, "walk")) == 1
    assert (st.t, st.pos, st.cooldowns, st.active) == (6000, (60.0, 0.0), {}, None)
    assert go(s, [walk(60)])[0].t == 6000
    st, tr = go(s, [dash(60, 20, range=100)])  # skirts the wall
    assert st.t == 200 and len(ivs(tr, "dash")) == 1


def test_kill_while_travelling_adds_no_time():
    kill = [{"target": "A.0", "after_ms": 3000}]
    st, tr = go(scn(), [setup("A"), walk(100, kills=kill)])
    assert [(e["t"], e["ev"]) for e in tr] == [(0, "setup"), (3000, "kill"), (10000, "interval")]
    assert st.t == 10000 and sorted(st.enemies) == ["A.1"]
    assert sum(e["t1"] - e["t0"] for e in ivs(tr)) == 10000


def test_pending_kill_is_carried_across_runs():
    s = scn()
    st, tr = go(s, [setup("A"), walk(100, kills=[{"target": "A.0", "after_ms": 20000}])])
    assert st.pending == [[20000, 1, "A.0"]] and "A.0" in st.enemies
    st, tr = run(s, st, [walk(200)])
    assert [(e["t"], e["ev"]) for e in tr] == [(20000, "kill"), (20000, "interval")]
    assert "A.0" not in st.enemies


SCRIPT = [setup("A"), walk(100, kills=[{"target": "A.0", "after_ms": 3000}]), hit("A.1"),
          {"op": "cleanup", "pack": "A"}, setup("B"), walk(100, 50), {"op": "cleanup", "pack": "B"}]


def test_split_at_any_time_equals_single_run():
    s = scn()
    full, ftr = go(s, SCRIPT)
    assert full.t == 15500 and ftr[-2]["m"] == 50.0
    for cut in range(0, 15500, 700):
        a, t1 = go(s, SCRIPT, until_ms=cut)
        b, t2 = run(s, a, SCRIPT)
        assert (b, t1 + t2) == (full, ftr), cut
    mono(ftr)
    assert sum(e["m"] for e in ivs(ftr, "walk")) == 150.0


def test_two_packs_with_carried_state_match_concatenated_trace():
    s = scn()
    full, ftr = go(s, SCRIPT)
    a, t1 = go(s, SCRIPT[:4])
    assert a.t == 10500 and a.packs == ["A"] and a.pos == (100.0, 0.0)
    b, t2 = run(s, a, SCRIPT[4:])
    assert (b, t1 + t2) == (full, ftr)


def test_mid_flight_state_has_no_movement_interval():
    st, tr = go(scn(), [walk(100)], until_ms=4000)
    assert tr == [] and st.t == 4000 and st.pos == pytest.approx((40, 0))
    assert st.active["t1"] == 10000
    st, tr = run(scn(), st, [walk(100)])
    assert [(e["t0"], e["t1"], e["m"]) for e in ivs(tr)] == [(0, 10000, 100.0)]


def test_long_cooldown_cannot_cover_every_pack():
    cd = {"id": "d", "ms": 30000}
    with pytest.raises(ClockError, match="cooldown"):
        go(scn(), [dash(10, cooldown=cd), walk(110), dash(120, cooldown=cd)])


@pytest.mark.parametrize("ms,ok", [(10200, True), (10201, False)])
def test_cooldown_recovers_during_travel_exactly_at_ready(ms, ok):
    cd = {"id": "d", "ms": ms}
    script = [dash(10, cooldown=cd), walk(110), dash(120, cooldown=cd)]
    if not ok:
        with pytest.raises(ClockError, match="cooldown"):
            go(scn(), script)
        return
    st, _ = go(scn(), script)
    assert st.cooldowns == {"d": 20400} and st.pos == (120.0, 0.0)


def test_exhausted_flask_stays_empty():
    s = scn()
    flask = {"op": "flask", "id": "f", "cost": {"life": 50}}
    st, tr = go(s, [flask])
    assert tr == [{"t": 0, "ev": "interval", "act": "flask", "id": "f", "t0": 0, "t1": 2000}]
    assert (st.t, st.flasks, st.res["life"]) == (0, {"f": 0}, 80)
    for script in ([flask], [walk(100), flask]):
        with pytest.raises(ClockError, match="empty"):
            run(s, st, script)
    assert st.flasks == {"f": 0}


def test_flask_overlaps_travel_without_extra_movement():
    st, tr = go(scn(), [{"op": "flask", "id": "f"}, walk(100)])
    assert [(e["act"], e["t0"], e["t1"]) for e in ivs(tr)] == [("flask", 0, 2000), ("walk", 0, 10000)]
    assert st.t == 10000 and sum(e.get("m", 0) for e in tr) == 100.0
    mono(tr)


def win(s):
    return go(s, [setup("A"), walk(100), hit("A.0"), hit("A.1")])[0]


def test_survivor_prevents_success_and_last_kill_allows_it():
    s = scn()
    st, tr = go(s, [setup("A"), walk(100), hit("A.0"), {"op": "cleanup", "pack": "A"}])
    assert tr[-1] == {"t": 10500, "ev": "cleanup", "pack": "A", "alive": ["A.1"]}
    assert finish(s, st) == {"ok": False, "reason": "survivors", "elapsed": 10500,
                             "survivors": ["A.1"], "unset": []}
    st, _ = run(s, st, [hit("A.1")])
    assert finish(s, st) == {"ok": True, "reason": None, "elapsed": 11000,
                             "survivors": [], "unset": []}


def test_other_finish_failures():
    s = scn()
    assert finish(s, go(s, [])[0])["unset"] == ["A"]
    assert finish(s, go(s, [walk(100)], until_ms=5000)[0])["reason"] == "unfinished"
    assert finish(scn(timeout_ms=10999), win(s))["reason"] == "timeout"
    off = go(s, [setup("A"), hit("A.0"), hit("A.1")])[0]
    assert finish(s, off)["reason"] == "off_finish"


@pytest.mark.parametrize("script", [
    [walk(10, cost={"mana": 60})], [walk(10, cost={"mana": -5})],
    [walk(10, charge_cost={"frenzy": 2})], [dash(30)], [{"op": "jump"}], [hit("A.0")],
    [walk(10), walk(20, cost={"mana": 99})]])
def test_bad_steps_raise_and_leave_input_state_intact(script):
    s = scn()
    st0 = new_state(s)
    snap = copy.deepcopy(st0)
    with pytest.raises(ClockError):
        run(s, st0, script)
    assert st0 == snap


def test_costs_are_spent_on_a_copy():
    s = scn()
    st0 = new_state(s)
    st, _ = run(s, st0, [walk(10, cost={"mana": 20}, charge_cost={"frenzy": 1})])
    assert (st.res["mana"], st.charges["frenzy"]) == (30, 0)
    assert (st0.res["mana"], st0.charges["frenzy"]) == (50, 1)


def fixture(name):
    from pob2opt.chayula import scenarios
    return scenarios.load(scenarios.DEV_DIR / f"trace_{name}.json")


@pytest.mark.parametrize("speed,ms", [(5, 20000), (10, 10000)])
def test_public_line(speed, ms):
    s = fixture("line_100m")
    st, _ = go(s, [walk(100, speed=speed)])
    assert finish(s, st)["ok"] and st.t == ms


def test_public_blocked_dash():
    s = fixture("blocked_dash")
    st, trace = go(s, [dash(20)])
    assert trace[0]["ev"] == "blocked" and trace[1]["act"] == "walk"
    assert st.t == 2000 and finish(s, st)["ok"]
    s["obstacles"] = []
    assert go(s, [dash(20)])[0].t == 300


def test_public_two_pack_timers_and_recovery():
    s = fixture("two_pack")
    s["start"]["regen"] = {"mana": 3}
    first = [walk(0, 30), setup("p1"),
             {"op": "attack", "ms": 2000, "target": "p1.0", "damage": 2000,
              "cost": {"mana": 50}, "cooldown": {"id": "rare", "ms": 20000}},
             {"op": "cleanup", "pack": "p1"}]
    second = [walk(40, 30), setup("p2"),
              {"op": "attack", "ms": 3000, "target": "p2.0", "damage": 3000},
              {"op": "cleanup", "pack": "p2"}, walk(40, 60)]
    whole, log = go(s, first + second)
    carried, a = go(s, first)
    assert carried.res["mana"] == 56
    resumed, b = run(s, carried, second)
    assert (resumed, a + b) == (whole, log)
    assert whole.t == 15000 and whole.res["mana"] == 86
    assert whole.cooldowns == {"rare": 23000} and finish(s, whole)["ok"]
    assert sum(x["t1"] - x["t0"] for x in ivs(log, "walk")) == 10000


def test_public_leader_and_timed_setup():
    s = fixture("rare_solo")
    with pytest.raises(ClockError):
        go(s, [setup("p1")])
    st, tr = go(s, [walk(30), dict(setup("p1"), at=3200, ms=50), walk(60)])
    assert st.t == 6250 and st.enemies["p1.0"]["life"] == 3000
    assert ivs(tr, "setup")[0]["t0"] == 3200
    assert finish(s, st)["reason"] == "survivors"


@pytest.mark.parametrize("bad", [{"op": "walk", "to": [2, 0], "speed": -2},
                                 {"op": "walk", "to": [1, 0], "at": 0.1},
                                 {"op": "walk", "to": [1, 0], "cost": {"life": 100}},
                                 {"op": "walk", "to": [1, 0], "cooldown": {"id": "c", "ms": -1}}])
def test_bad_script_does_not_create_time_or_revive(bad):
    with pytest.raises(ClockError):
        go(scn(), [bad])


def test_any_spawned_survivor_blocks_route():
    s = scn()
    st, _ = go(s, [setup("A"), setup("B"), walk(100), hit("A.0"), hit("A.1"), hit("B.0")])
    result = finish(s, st)
    assert not result["ok"] and result["survivors"] == ["B.1"]


def test_cut_script_cannot_resume_against_another_sequence():
    st, _ = go(scn(), SCRIPT, until_ms=1000)
    with pytest.raises(ClockError, match="same script"):
        run(scn(), st, SCRIPT[4:])
