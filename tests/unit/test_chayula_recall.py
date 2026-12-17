"""CH-164 independent reference enumeration and threshold checks."""
from fractions import Fraction as F

import pytest

from pob2opt.chayula import recall_metrics as m, recall as r, recall_oracle as o

EXPECTED = {"paths": 5, "links": 6, "gear": 3}


def line(n, skip=()):
    # n mutually nondominated points: dps and clear time both rise together
    return {f"id{i}": (F(1000 + i), F(1000 + i), F(0)) for i in range(n) if i not in skip}


def test_recall_threshold_boundary():
    ref = line(10)
    ok = m.compare(ref, line(10, skip={4}))
    bad = m.compare(ref, line(10, skip={4, 5}))
    assert ok["frontier_recall"] == "9/10" and ok["passed"]
    assert bad["frontier_recall"] == "4/5" and not bad["passed"]


def test_regret_threshold_boundary():
    ref = {"a": (F(100), F(100), F(0))}
    assert m.compare(ref, {"a": (F(100), F(100), F(0))})["passed"]
    ref2 = {"a": (F(100), F(100), F(0)), "b": (F(95), F(90), F(0))}
    out = m.compare(ref2, {"a": ref2["a"]})
    assert out["boss"]["regret_ok"] and out["clear"]["regret"] == "1/9"
    assert not out["clear"]["regret_ok"] and not out["passed"]


def test_tied_winners_reported_and_exact_fails():
    ref = {"a": (F(10), F(5), F(1)), "b": (F(10), F(6), F(0))}
    out = m.compare(ref, {"a": ref["a"]})
    assert out["boss"]["tied_winners"] == ["a", "b"]
    assert out["boss"]["tied_winners_missed"] == ["b"]
    assert not out["boss"]["winners_match"]
    assert not m.compare(ref, {"a": ref["a"]}, exact=True)["passed"]
    assert m.compare(ref, dict(ref), exact=True)["passed"]


def test_dominated_ids_excluded_and_identical_vectors_both_kept():
    ref = {"a": (F(10), F(5), F(1)), "b": (F(9), F(6), F(2)),
           "c": (F(10), F(5), F(1))}
    out = m.compare(ref, dict(ref))
    assert out["frontier_size"] == 2 and out["frontier_misses"] == []


def test_forced_missing_enabling_pair_detected():
    ref = line(10)
    out = m.compare(ref, {k: v for k, v in ref.items() if k not in ("id0", "id9")})
    assert out["missing_ids"] == ["id0", "id9"]
    assert out["frontier_misses"] == ["id0", "id9"]
    assert not out["passed"]


def test_exact_requires_every_identity():
    ref = {**line(10), "dom": (F(1), F(5000), F(9))}
    obs = {k: v for k, v in ref.items() if k != "dom"}
    assert m.compare(ref, obs)["passed"]
    out = m.compare(ref, obs, exact=True)
    assert out["missing_ids"] == ["dom"] and not out["passed"]


def test_zero_reference_requires_exact_match():
    ref = {"a": (F(10), F(0), F(1)), "b": (F(5), F(1), F(0))}
    out = m.compare(ref, {"b": ref["b"]})
    assert out["clear"]["reference_best"] == "0" and not out["clear"]["regret_ok"]
    assert not out["passed"]
    assert m.compare(ref, dict(ref))["passed"]


@pytest.mark.parametrize("obs", [{}, None, [], "failed"])
def test_empty_or_failed_observed_fails(obs):
    assert m.compare(line(3), obs)["passed"] is False


@pytest.mark.parametrize("ref", [{}, None, {"a": (1, 2, 3)}, {"a": (F(1), F(1))}])
def test_invalid_reference_fails(ref):
    assert m.compare(ref, line(3))["passed"] is False


def test_illegal_and_changed_ids_fail():
    ref = line(10)
    out = m.compare(ref, {**ref, "ghost": (F(1), F(1), F(1))})
    assert out["illegal_ids"] == ["ghost"] and not out["passed"]
    out = m.compare(ref, {**ref, "id3": (F(1), F(1), F(1))})
    assert out["changed_ids"] == ["id3"] and not out["passed"]
    out = m.compare(ref, {**ref, "id3": (1, 1, 1)})
    assert out["illegal_ids"] == ["id3"] and not out["passed"]


def test_domain_names_frozen():
    assert set(r.domains()) >= set(EXPECTED)


@pytest.mark.parametrize("name,count", sorted(EXPECTED.items()))
def test_domain_enumeration_count_and_legality(name, count):
    data, case = r.domains()[name], name
    ref = o.enumerate(data, case)
    assert len(ref) == count
    assert all(isinstance(b, r.E.Build) and spend >= 0 for b,spend in ref.values())


def test_gear_omission_in_model():
    data = r.domains()["gear"]
    ref = r.reference(data, "gear")
    run = r.trial(data, 11, ref, True)
    assert run["passed"] and run["proposals"] >= run["unique"] == 4
    for scores in ref.values():
        assert not m.compare(scores, {i:v for i,v in scores.items() if not v[2]})["passed"]
