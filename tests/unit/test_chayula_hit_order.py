import dataclasses
from fractions import Fraction

import pytest

from pob2opt.chayula.hit_order import Trace, all_orders, traces

TTC = "transfer_then_consume"
CTT = "consume_then_transfer"
POLICIES = ("per_use", "per_hit")
ORDERS = (TTC, CTT)


def pick(result, policy, include_lethal, order):
    found = [t for t in result
             if t.policy == policy and t.include_lethal is include_lethal
             and t.order == order]
    assert len(found) == 1
    return found[0]


def run(uses=(1, 1, 3, 1), lethal=5, amount=10, **kw):
    return traces(uses, lethal=lethal, amount=amount, **kw)


# (policy, include_lethal, lethal) -> (applications, stored)
# amount 10 per application, initial 0, so stored = 10 * len(applications).
TEMPEST = {
    ("per_use", True, 5): ((1, 2, 3), 30),
    ("per_use", False, 5): ((1, 2, 3), 30),
    ("per_hit", True, 5): ((1, 2, 3, 4, 5), 50),
    ("per_hit", False, 5): ((1, 2, 3, 4), 40),
    ("per_use", True, 6): ((1, 2, 3, 6), 40),
    ("per_use", False, 6): ((1, 2, 3), 30),
    ("per_hit", True, 6): ((1, 2, 3, 4, 5, 6), 60),
    ("per_hit", False, 6): ((1, 2, 3, 4, 5), 50),
}


def test_returns_eight_distinct_frozen_traces():
    result = run()
    assert isinstance(result, tuple)
    assert len(result) == 8
    assert all(isinstance(t, Trace) for t in result)
    keys = {(t.policy, t.include_lethal, t.order) for t in result}
    assert keys == {(p, i, o) for p in POLICIES for i in (True, False)
                    for o in ORDERS}


def test_trace_is_frozen():
    t = run()[0]
    with pytest.raises(dataclasses.FrozenInstanceError):
        t.stored = Fraction(0)


def test_field_types_and_synthetic():
    for t in run():
        assert isinstance(t.policy, str)
        assert isinstance(t.include_lethal, bool)
        assert isinstance(t.order, str)
        assert isinstance(t.applications, tuple)
        assert all(type(a) is int for a in t.applications)
        assert isinstance(t.stored, Fraction)
        assert isinstance(t.explosion, Fraction)
        assert isinstance(t.received, Fraction)
        assert t.synthetic is True


@pytest.mark.parametrize("lethal", [5, 6])
@pytest.mark.parametrize("policy", POLICIES)
@pytest.mark.parametrize("include", [True, False])
@pytest.mark.parametrize("order", ORDERS)
def test_tempest_sequence(lethal, policy, include, order):
    apps, stored = TEMPEST[(policy, include, lethal)]
    t = pick(run(lethal=lethal), policy, include, order)
    assert t.applications == apps
    assert t.stored == stored
    assert t.explosion == stored
    # transfer 1/5 reads the snapshot only when transfer precedes consumption
    assert t.received == (Fraction(stored, 5) if order == TTC else 0)


def test_initial_added_once_to_snapshot():
    t = pick(run(lethal=5, initial=7), "per_hit", False, TTC)
    assert t.applications == (1, 2, 3, 4)
    assert t.stored == 47
    assert t.explosion == 47
    assert t.received == Fraction(47, 5)


def test_initial_with_no_applications_before_lethal():
    # per_use, lethal 1: lethal is the first contact of action 1.
    ex = pick(traces((1, 1), lethal=1, amount=10, initial=3),
              "per_use", False, TTC)
    inc = pick(traces((1, 1), lethal=1, amount=10, initial=3),
               "per_use", True, TTC)
    assert ex.applications == ()
    assert ex.stored == 3
    assert inc.applications == (1,)
    assert inc.stored == 13


def test_distinct_actions_apply_independently():
    r = traces((2, 2), lethal=4, amount=1)
    assert pick(r, "per_use", True, TTC).applications == (1, 3)
    assert pick(r, "per_use", False, TTC).applications == (1, 3)
    assert pick(r, "per_hit", True, TTC).applications == (1, 2, 3, 4)
    assert pick(r, "per_hit", False, TTC).applications == (1, 2, 3)


def test_lethal_on_non_first_contact_of_action_per_use():
    r = traces((3,), lethal=2, amount=4)
    assert pick(r, "per_use", True, TTC).applications == (1,)
    assert pick(r, "per_use", True, TTC).stored == 4


def test_no_postmortem_stack_after_lethal():
    r = run(lethal=5)
    for t in r:
        assert all(a <= 5 for a in t.applications)


def test_amount_rational_forms():
    a = pick(traces((1,), lethal=1, amount="1/2"), "per_hit", True, TTC)
    b = pick(traces((1,), lethal=1, amount=Fraction(1, 2)), "per_hit", True, TTC)
    assert a.stored == b.stored == Fraction(1, 2)
    assert a.received == Fraction(1, 10)


def test_zero_amount_allowed():
    t = pick(traces((2,), lethal=2, amount=0, initial=5), "per_hit", True, TTC)
    assert t.stored == 5
    assert t.received == 1


@pytest.mark.parametrize("transfer,expected", [("1/2", 30), (1, 60), (0, 0)])
def test_transfer_values(transfer, expected):
    t = pick(run(lethal=6, transfer=transfer), "per_hit", True, TTC)
    assert t.stored == 60
    assert t.received == Fraction(expected)


def test_consume_then_transfer_is_zero_for_any_transfer():
    for t in run(transfer=1):
        if t.order == CTT:
            assert t.received == 0


def test_survivors_zero_gives_no_received():
    for t in run(survivors=0):
        assert t.received == 0
        assert t.stored > 0


@pytest.mark.parametrize("bad", [2, -1, True, 1.0, "1"])
def test_bad_survivors(bad):
    with pytest.raises(ValueError):
        run(survivors=bad)


@pytest.mark.parametrize("bad", [2, "6/5", -1, 0.2, True])
def test_bad_transfer(bad):
    with pytest.raises(ValueError):
        run(transfer=bad)


@pytest.mark.parametrize("bad", [-1, "-1/2", 1.5, True, "abc", None])
def test_bad_amount(bad):
    with pytest.raises(ValueError):
        run(amount=bad)


@pytest.mark.parametrize("bad", [-1, 1.5, True, "x"])
def test_bad_initial(bad):
    with pytest.raises(ValueError):
        run(initial=bad)


@pytest.mark.parametrize("bad", [(), (0,), (-1, 2), (True,), (1.0,), (1, "2"),
                                 (1, None)])
def test_bad_uses(bad):
    with pytest.raises(ValueError):
        traces(bad, lethal=1, amount=1)


@pytest.mark.parametrize("bad", [0, -1, 7, True, 1.0, "2", None])
def test_bad_lethal(bad):
    with pytest.raises(ValueError):
        run(lethal=bad)


def test_total_contacts_limit():
    ok = traces((128, 128), lethal=256, amount=1)
    assert pick(ok, "per_hit", True, TTC).stored == 256
    assert pick(ok, "per_use", True, TTC).applications == (1, 129)
    with pytest.raises(ValueError):
        traces((128, 129), lethal=1, amount=1)
    with pytest.raises(ValueError):
        traces((257,), lethal=1, amount=1)


def test_lethal_beyond_total_rejected():
    with pytest.raises(ValueError):
        traces((1, 1, 3, 1), lethal=7, amount=1)


def test_no_silent_defaults():
    with pytest.raises(TypeError):
        traces((1, 1), amount=1)
    with pytest.raises(TypeError):
        traces((1, 1), lethal=1)
    with pytest.raises(TypeError):
        traces(lethal=1, amount=1)


def test_deterministic():
    assert run() == run()


@pytest.mark.parametrize("lethal,distinct", [(5, 7), (6, 10)])
def test_interleaved_transfer(lethal, distinct):
    rows = all_orders((1, 1, 3, 1), lethal=lethal, amount=25)
    assert len(rows) == 10
    assert len({(t.explosion, t.received) for t in rows}) == distinct
    split = {t.policy: (t.explosion, t.received) for t in rows
             if t.transfer_before_application}
    assert split == ({"per_hit": (150, 25), "per_use": (100, 15)} if lethal == 6
                     else {"per_hit": (125, 20), "per_use": (75, 15)})


def test_one_shot_with_prior_store_and_no_recipient():
    for survivors in (0, 1):
        rows = all_orders((1,), lethal=1, initial=10, amount=25, survivors=survivors)
        for t in rows:
            if t.transfer_before_application:
                assert t.received == 2 * survivors
                assert t.explosion == 35


def test_independent_event_replay_all_six_contact_partitions():
    # Replay individual adds, copies and clears without using the rules helper.
    from itertools import product

    for boundary in product((False, True), repeat=5):
        counts = [1]
        for new_use in boundary:
            if new_use:
                counts.append(1)
            else:
                counts[-1] += 1
        for lethal in range(1, 7):
            for t in all_orders(tuple(counts), lethal=lethal, amount="7/3",
                                initial=2, transfer="2/7"):
                pool, received = Fraction(2), Fraction()
                start = t.transfer_before_application
                for hit in range(1, lethal + 1):
                    last = hit == lethal
                    if last and start:
                        received = pool * Fraction(2, 7)
                    eligible = t.policy == "per_hit" or hit == 1 or boundary[hit - 2]
                    if eligible and (not last or t.include_lethal):
                        pool += Fraction(7, 3)
                if not start and t.order == TTC:
                    received = pool * Fraction(2, 7)
                blast, pool = pool, Fraction()
                if t.order == CTT:
                    received = pool * Fraction(2, 7)
                assert (t.explosion, t.received) == (blast, received)
