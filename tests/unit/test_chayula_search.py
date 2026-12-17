import copy
import inspect
import json
from itertools import islice
from pathlib import Path

import pytest

from pob2opt.chayula import search as SR, encounter as E
from pob2opt.chayula.branches import Branch, branches, size

FIX = Path(__file__).resolve().parents[2] / "benchmarks/chayula/joint.json"



def fresh():
    return json.loads(FIX.read_text(encoding="utf-8"))


def dump(x):
    return json.dumps(x, sort_keys=True)


def imported(d):
    i = d["imported"]
    return Branch(**{**i, "items": tuple(i["items"])})


def mut_rule(d):
    d["rules"]["mitigation"] = 60


def mut_roll(d):
    d["links"]["g0"]["attack.damage"] = 1
    d["links"]["g1"]["attack.damage"] = 451


def mut_attr(d):
    d["problem"]["trees"][0]["stats"] = {"dex": 3}


def mut_policy(d):
    d["policies"]["p0"]["pop_at"] = 9


@pytest.fixture(scope="module")
def base():
    cache, locks, tel = {}, {}, {}
    arc = SR.search(fresh(), 1, 7, cache=cache, locks=locks, telemetry=tel)
    assert arc["candidates"], "first expansion must be feasible"
    return arc, cache, locks, tel


def stream(d, seed):
    p = SR.domain(d)
    pol = sorted(d["policies"])
    return p, pol, list(branches(p, pol, seed, imported(d), d["anchors"]))


def test_import_surface():
    for name in ("search", "replay", "main", "development", "project", "domain"):
        assert callable(getattr(SR, name))
    assert SR.KINDS == ("route", "stationary_boss", "moving_boss")


def test_branch_enumeration_deterministic_and_complete():
    d = fresh()
    p, pol, a = stream(d, 3)
    _, _, b = stream(d, 3)
    _, _, c = stream(d, 11)
    assert a == b
    ids = lambda s: {dump(SR.plain(x)) for _, x in s}
    assert len(ids(a)) == size(p, pol)
    assert ids(a) == ids(c)
    assert len(list(islice(branches(p, pol, 3, imported(d), d["anchors"]), 2))) == 2


def test_cache_hits_and_hash_parity(base):
    arc, cache, _, _ = base
    assert dump(SR.search(fresh(), 1, 7)) == dump(arc)
    t = {}
    again = SR.search(fresh(), 1, 7, cache=cache, telemetry=t)
    assert dump(again) == dump(arc)
    assert t["hits"] == len(arc["candidates"]) and t["executed_timelines"] == 0


@pytest.mark.parametrize("mutate", [mut_rule, mut_roll, mut_attr, mut_policy])
def test_mutation_invalidates_scores(base, mutate):
    arc, cache, _, _ = base
    d = fresh()
    mutate(d)
    t = {}
    new = SR.search(d, 1, 7, cache=cache, telemetry=t)
    old = {r["cache_key"] for r in arc["candidates"]}
    assert new["candidates"] and t["hits"] == 0
    assert not old & {r["cache_key"] for r in new["candidates"]}
    assert new["context"] != arc["context"]


def test_project_digest_tracks_rule_roll_policy():
    d = fresh()
    ref = SR.project(d, SR.domain(d), imported(d)).digest
    for m in (mut_rule, mut_roll, mut_policy):
        d2 = fresh()
        m(d2)
        assert SR.project(d2, SR.domain(d2), imported(d2)).digest != ref


def test_budget_is_not_infeasible():
    arc = SR.search(fresh(), 0, 1)
    assert arc["status"] == "budget" and arc["expansions"] == 0
    assert arc["candidates"] == [] and arc["timeline_runs"] == 0


def test_infeasible_is_not_budget():
    d = fresh()
    d["problem"]["loadouts"] = [{"id": "g0", "demands": {"dex": 99}},
                                {"id": "g1", "demands": {"dex": 99}}]
    arc = SR.search(d, 10 ** 6, 1)
    assert arc["status"] == "infeasible"
    assert arc["candidates"] == [] and arc["timeline_runs"] == 0
    assert arc["expansions"] == arc["total"] and arc["reasons"]


def test_report_fields_and_pruning_rationale(base):
    arc, _, _, tel = base
    for k in ("topologies", "link_sets", "repairs", "reasons", "timeline_runs",
              "trace", "status", "diagnostic_only"):
        assert k in arc
    assert arc["diagnostic_only"] is True and arc["status"] == "budget"
    assert all(e["reason"] and "attempts" in e for e in arc["trace"])
    assert sum(arc["reasons"].values()) == arc["expansions"] == len(arc["trace"])
    scored = [e for e in arc["trace"] if "best" in e]
    assert len(scored) == len(arc["candidates"])
    for k in ("seconds", "expansions_per_second", "hits", "executed_timelines"):
        assert k in tel


@pytest.mark.parametrize("bad", [(-1, 1), (1, -1), (True, 1), (1, 1.5)])
def test_invalid_limits_rejected(bad):
    with pytest.raises(ValueError):
        SR.search(fresh(), *bad)


def test_no_answer_reads(monkeypatch):
    seen = []
    rt, op = Path.read_text, Path.open
    monkeypatch.setattr(Path, "read_text", lambda s, *a, **k: (seen.append(str(s)), rt(s, *a, **k))[1])
    monkeypatch.setattr(Path, "open", lambda s, *a, **k: (seen.append(str(s)), op(s, *a, **k))[1])
    SR.search(fresh(), 1, 1)
    bad = ("sealed", "answer", "winner", "oracle", "expected")
    assert not [p for p in seen if any(w in Path(p).name.lower() for w in bad)]


def test_replay_accepts_locked_only(base):
    _, _, locks, _ = base
    with pytest.raises(TypeError):
        SR.replay(object(), {})
    locked = next(iter(locks.values()))
    assert isinstance(locked, E.Locked)
    with pytest.raises(ValueError):
        SR.replay(locked, {})
    mixed = {k: {"kind": k, "split": "sealed", "seeds": [i]} for i, k in enumerate(SR.KINDS)}
    with pytest.raises(ValueError):
        SR.replay(locked, mixed)
    dev = {k: {"kind": k, "split": "dev", "seeds": [1]} for k in SR.KINDS}
    with pytest.raises(ValueError):
        SR.replay(locked, dev)
    src = inspect.getsource(SR.replay)
    for w in ("development(", "domain(", "branches(", "search(", "complete(", "score("):
        assert w not in src


def test_main_writes_once_and_refuses_overwrite(tmp_path, capsys):
    out = tmp_path / "archive.json"
    argv = [str(FIX), str(out), "--budget", "0", "--seed", "1"]
    assert SR.main(argv) == 0
    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert line["status"] == "budget" and "sha256" in line
    assert json.loads(out.read_text(encoding="utf-8"))["status"] == "budget"
    with pytest.raises(FileExistsError):
        SR.main(argv)


def test_input_data_not_mutated():
    d = fresh()
    before = copy.deepcopy(d)
    SR.search(d, 0, 1)
    assert d == before


def test_joint_budget_and_import():
    d = fresh()
    partial = SR.search(d, 32, 19, repair_limit=0)
    assert partial["status"] == "budget" and partial["reasons"]["budget"] > 0
    d["imported"]["items"] = ["missing"]
    with pytest.raises(ValueError):
        SR.search(d, 3, 19)
    with pytest.raises(ValueError):
        SR.search(d, 0, 19)


def test_locked_replay_without_generation(base, monkeypatch):
    _, _, locks, _ = base
    locked = next(iter(locks.values()))
    bundle = SR.S.sealed_bundle(10163, "test", set())
    def forbidden(*args, **kwargs):
        raise AssertionError("validation attempted generation")
    for name in ("search", "score", "project", "domain", "branches", "complete"):
        monkeypatch.setattr(SR, name, forbidden)
    results = SR.replay(locked, bundle)
    assert len(results) == 6 and all(r.policy_hash == locked.digest for r in results)


def test_unaffected_cache_entry_and_equipment_roll(base):
    _, cache, _, _ = base
    d = fresh()
    d["anchors"] = []
    d["problem"]["trees"][1]["stats"]["dex"] = 99
    tel = {}
    SR.search(d, 1, 7, cache=cache, telemetry=tel)
    assert tel["hits"] == 1
    d = fresh()
    memo = {}
    SR.search(d, 2, 7, cache=memo)
    d["problem"]["items"][1]["attrs"]["attack.damage"] += 1
    SR.search(d, 2, 7, cache=memo, telemetry=tel)
    assert tel["hits"] == 1 and tel["executed_timelines"] == 18
