"""Synthetic transition and guard tests for pob2opt.chayula.rotations."""
import pytest

from pob2opt.chayula.rotations import (ACTIONS, FOREVER, Kit, Spec, initial,
                                       legal, step)

I = ACTIONS.index


def mk(over=None, **kit):
    base = {
        "attack": dict(lock=100, damage=100, duration=1000, reach=10),
        "pop": dict(lock=100, need=1, damage=100, per_stack=50, reach=10),
        "move": dict(lock=100, step=5),
        "wait": dict(lock=100),
        "curse": dict(lock=100, duration=1000, reach=10),
        "buff": dict(lock=100, duration=1000),
        "flask": dict(lock=100, uses=1, gain=50),
    }
    for k, v in (over or {}).items():
        base[k].update(v)
    kit.setdefault("mana_max", 100)
    return Kit(specs=tuple(Spec(n, **base[n]) for n in ACTIONS), **kit)


def run(kit, acts, target=lambda t: 0, s=None):
    s, evs = s or initial(kit), []
    for a in acts:
        s, e = step(kit, s, a, target)
        evs.append(e)
    return s, evs


@pytest.mark.parametrize("over,mana0,cost", [
    ({"cost": 10, "reach": 3}, 100, 10), ({"cost": 10, "reach": 3, "uses": 0}, 100, 0),
    ({"cost": 10, "reach": 3}, 9, 0), ({"cost": 10, "reach": 3}, 10, 10)])
def test_auto_curse_guards(over, mana0, cost):
    k = mk({"curse": over}, auto_curse=True, curse_pct=50, mana0=mana0)
    _, (e,) = run(k, ["attack"], lambda t: 3)
    assert e.auto_cost == cost
    assert e.damage == (150 if cost else 100)
    assert e.mana1 == mana0 - cost
    assert bool(e.traces) == bool(cost)


def test_auto_curse_reach_boundary():
    k = mk({"curse": {"cost": 10, "reach": 3}}, auto_curse=True)
    assert run(k, ["attack"], lambda t: 3)[1][0].traces == (("curse", 100, 1100),)
    assert run(k, ["attack"], lambda t: 4)[1][0].traces == ()


@pytest.mark.parametrize("cd,dur,cost", [(1000, 50, 0), (0, 50, 10), (0, 1000, 0)])
def test_auto_curse_cooldown_and_uptime(cd, dur, cost):
    k = mk({"curse": {"cost": 10, "cooldown": cd, "duration": dur}}, auto_curse=True)
    _, evs = run(k, ["attack", "attack"])
    assert evs[0].auto_cost == 10 and evs[1].auto_cost == cost


def test_manual_curse_blocked_when_auto():
    k = mk(auto_curse=True)
    assert "curse" not in legal(k, initial(k), lambda t: 0)
    with pytest.raises(ValueError, match="curse"):
        step(k, initial(k), "curse", lambda t: 0)


def test_manual_curse_window_and_no_overlap():
    k = mk({"attack": {"lock": 99}, "curse": {"duration": 100}}, curse_pct=100)
    s, (e,) = run(k, ["curse"])
    assert e.traces == (("curse", 100, 200),) and s.curse_until == 200
    assert "curse" not in legal(k, s, lambda t: 0)
    assert run(k, ["attack"], s=s)[1][0].damage == 200
    s2, _ = run(k, ["wait"], s=s)
    assert "curse" in legal(k, s2, lambda t: 0)
    assert run(k, ["attack"], s=s2)[1][0].damage == 100  # half-open expiry


def test_cooldown_gates_action():
    k = mk({"attack": {"cooldown": 500}})
    s, _ = run(k, ["attack"])
    assert "attack" not in legal(k, s, lambda t: 0)
    with pytest.raises(ValueError, match="cooldown"):
        step(k, s, "attack", lambda t: 0)
    s, _ = run(k, ["wait"] * 4, s=s)
    assert s.t == 500 and "attack" in legal(k, s, lambda t: 0)


def test_stack_expiry_half_open():
    k = mk({"attack": {"duration": 100}}, max_stacks=3)
    _, (a, b) = run(k, ["attack", "attack"])
    assert a.stacks == (200,) and b.expired == (200,) and b.stacks == (300,)


def test_pop_consumes_stacks_and_scales():
    k = mk(max_stacks=3)
    _, (_, p) = run(k, ["attack", "pop"])
    assert p.damage == 150 and p.stacks == ()
    with pytest.raises(ValueError, match="stacks"):
        step(k, initial(k), "pop", lambda t: 0)


def test_pop_fizzles_when_stack_lapses_mid_lock():
    k = mk({"attack": {"duration": 150}, "pop": {"lock": 200, "cost": 7}}, max_stacks=3)
    _, (_, p) = run(k, ["attack", "pop"])
    assert (p.outcome, p.damage, p.cost, p.expired) == ("fizzle", 0, 7, (250,))


def test_interrupted_buff_pays_but_grants_nothing():
    k = mk({"buff": {"cost": 10, "cooldown": 300}}, buff_pct=100)
    s, e = step(k, initial(k), "buff", lambda t: 0, interrupt=50)
    assert (e.outcome, e.t1, e.traces, s.t, s.buff_until) == ("interrupted", 50, (), 50, 0)
    assert s.mana == 90 and s.ready[I("buff")] == 300
    assert "buff" not in legal(k, s, lambda t: 0)
    assert run(k, ["attack"], s=s)[1][0].damage == 100


@pytest.mark.parametrize("bad", [100, -1, 150])
def test_interrupt_must_fall_inside_lock(bad):
    k = mk()
    with pytest.raises(ValueError, match="interrupt"):
        step(k, initial(k), "wait", lambda t: 0, interrupt=bad)


def test_interrupted_attack_adds_no_stack_and_no_auto_curse():
    k = mk({"curse": {"cost": 10}}, auto_curse=True, max_stacks=3)
    s, e = step(k, initial(k), "attack", lambda t: 0, interrupt=10)
    assert e.stacks == () and e.auto_cost == 0 and e.damage == 0 and s.curse_until == 0


def test_partial_regen_carry_survives_interrupt():
    k = mk(regen=10, mana0=50)
    s, e = step(k, initial(k), "wait", lambda t: 0, interrupt=50)
    assert (e.regen, s.carry, s.mana) == (0, 500, 50)
    s, e = step(k, s, "wait", lambda t: 0)
    assert (e.regen, s.carry, s.mana) == (1, 500, 51)


def test_regen_cap_clears_carry():
    k = mk(regen=15, mana0=99)
    s, (e,) = run(k, ["wait"])
    assert (e.regen, s.mana, s.carry) == (1, 100, 0)


def test_insufficient_mana():
    k = mk({"attack": {"cost": 30}}, mana0=20)
    assert "attack" not in legal(k, initial(k), lambda t: 0)
    with pytest.raises(ValueError, match="mana"):
        step(k, initial(k), "attack", lambda t: 0)


def test_flask_limits():
    k = mk(mana0=90)
    s, (e,) = run(k, ["flask"])
    assert (e.restored, s.mana, s.uses[I("flask")]) == (10, 100, 0)
    low = mk(mana0=10)
    s, (e,) = run(low, ["flask"])
    assert (e.restored, s.mana) == (50, 60)
    assert "flask" not in legal(low, s, lambda t: 0)
    with pytest.raises(ValueError, match="uses"):
        step(low, s, "flask", lambda t: 0)
    with pytest.raises(ValueError, match="full"):
        step(mk(), initial(mk()), "flask", lambda t: 0)


def test_target_leaves_range_during_lock():
    k = mk({"attack": {"cost": 5}}, max_stacks=3)
    s, (e,) = run(k, ["attack"], lambda t: 0 if t < 100 else 50)
    assert (e.outcome, e.damage, e.tpos, e.stacks, s.mana) == ("out_of_range", 0, 50, (), 95)


def test_move_follows_target_with_step_cap():
    k = mk()
    assert run(k, ["move"], lambda t: 100)[0].pos == 5
    assert run(k, ["move"], lambda t: -2)[0].pos == -2
    assert "move" not in legal(k, initial(k), lambda t: 0)


def test_buff_needs_trace_or_evidence():
    k = mk(buff_pct=100)
    assert run(k, ["attack"])[1][0].damage == 100  # no free prebuff
    s, (b,) = run(k, ["buff"])
    assert b.traces == (("buff", 100, 1100),)
    assert run(k, ["attack"], s=s)[1][0].damage == 200
    with pytest.raises(ValueError, match="buff"):
        step(k, s, "buff", lambda t: 0)
    short = mk({"buff": {"duration": 100}}, buff_pct=100)
    s, _ = run(short, ["buff"])
    assert run(short, ["attack"], s=s)[1][0].damage == 100  # lapses at t1


@pytest.mark.parametrize("ev", ["", "   ", "unknown", "synthetic:"])
def test_always_on_needs_evidence(ev):
    with pytest.raises(ValueError, match="evidence"):
        mk(always_on_buff=True, evidence=ev)


def test_evidenced_always_on_buff():
    k = mk(buff_pct=100, always_on_buff=True, evidence="synthetic:gear-line")
    s = initial(k)
    assert s.buff_until == FOREVER and "buff" not in legal(k, s, lambda t: 0)
    assert run(k, ["attack"])[1][0].damage == 200


def test_ledger_contiguity_and_replay():
    k = mk({"attack": {"cost": 5}}, regen=13, mana0=60, max_stacks=3)
    tgt = lambda t: 5 if t < 300 else 7
    acts = ["attack", "wait", "flask", "move", "buff", "attack"]
    s, evs = run(k, acts, tgt)
    assert (s, evs) == run(k, acts, tgt)
    for p, e in zip([None] + evs, evs):
        assert e.mana1 == e.mana0 - e.cost + e.regen + e.restored - e.auto_cost >= 0
        assert p is None or (e.t0 == p.t1 and e.mana0 == p.mana1 and e.pos0 == p.pos1)


@pytest.mark.parametrize("make", [
    lambda: Spec("jump"), lambda: Spec("wait", lock=0), lambda: Spec("wait", lock=True),
    lambda: Spec("wait", lock=1, cost=-1), lambda: Spec("flask", lock=1),
    lambda: Spec("move", lock=1), lambda: Spec("pop", lock=1),
    lambda: mk(mana0=101), lambda: mk(regen=-1),
    lambda: Kit(specs=(Spec("wait", lock=1),), mana_max=1)])
def test_invalid_construction_rejected(make):
    with pytest.raises((ValueError, TypeError)):
        make()
