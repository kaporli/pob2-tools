import hashlib
from fractions import Fraction as F

import pytest

from pob2opt.chayula import audit as a

IDS = [i for i in range(1000, 1100) if i not in a.scenarios.DEV_SEEDS][:10]
H = lambda b: hashlib.sha256(b).hexdigest()


def pack(case="A", rep=False, ids=IDS, nonce="n", **over):
    blobs = {k: k.encode() for k in a.REQUIRED}
    blobs["case"] = case.encode()
    blobs["comparator"] = b"imp"
    if rep:
        blobs["repair"] = b"rep"
    blobs.update(over)
    man = {"sha256": {k: H(v) for k, v in blobs.items()}, "case": case,
           "sealed": a.scenarios._commit(nonce, "seeds", sorted(ids))}
    return man, blobs


def run(seed, **kw):
    d = dict(legal=True, supported=True, done=10, total=10, died=False, boss_ok=True,
             dps=100, time=100, mobile=1, setup=1)
    d.update(kw)
    return a.Run(seed, **d)


def side(id, spend=0, ids=IDS, **kw):
    if id == "c":
        kw.setdefault("time", 99)
    return a.Side(id, F(spend), tuple(run(s, **kw) for s in ids))


imp = lambda **kw: side("imp", **kw)


def go(chosen, imported, case="A", repair=None, chal=(), **pk):
    man, blobs = pack(case, repair is not None, **pk)
    return a.compare(man, blobs, IDS, "n", chosen, imported, repair, chal)


def pre(man, blobs, ids=IDS, nonce="n", rep=False):
    return a.preflight(man, blobs, ids, nonce, rep)


def test_preflight_pass_and_seed_order_irrelevant():
    man, blobs = pack()
    assert pre(man, blobs).status == a.PASS
    assert pre(man, blobs, ids=IDS[::-1]).status == a.PASS


def test_preflight_hash_extra_and_map():
    man, blobs = pack()
    blobs["patch"] = b"x"
    assert "hash mismatch patch" in pre(man, blobs).reasons
    man, blobs = pack()
    blobs["extra"] = b"x"
    assert pre(man, blobs).status == a.FAIL
    man, blobs = pack()
    man["sha256"] = None
    assert pre(man, blobs).status == a.FAIL


def test_preflight_missing_is_inconclusive():
    man, blobs = pack()
    del blobs["market"]
    v = pre(man, blobs)
    assert (v.status, v.reasons) == (a.INCONCLUSIVE, ("missing market",))
    man, blobs = pack()
    del man["sha256"]["rules"]
    assert pre(man, blobs).status == a.INCONCLUSIVE
    man, blobs = pack()
    assert pre(man, blobs, rep=True).reasons == ("missing repair",)


def test_preflight_blind_inputs_and_seed_seal():
    dev = next(iter(a.scenarios.DEV_SEEDS))
    for ids in (IDS[:9], IDS[:9] + [IDS[0]], IDS[:9] + [dev], IDS[:9] + [-1], IDS[:9] + ["x"]):
        man, blobs = pack()
        assert pre(man, blobs, ids=ids).status == a.FAIL
    man, blobs = pack()
    assert pre(man, blobs, nonce="other").status == a.FAIL
    assert pre(man, blobs, nonce="").status == a.FAIL
    man, blobs = pack(patch=b"")
    assert pre(man, blobs).status == a.FAIL


def test_audit_stops_on_preflight_failure():
    man, blobs = pack()
    blobs["patch"] = b"x"
    assert a.audit(man, blobs, IDS, "n", side("c"), imp()).status == a.FAIL


@pytest.mark.parametrize("t,d,ok", [(99, 90, True), (F(9901, 100), 90, False), (99, F(8999, 100), False)])
def test_exact_thresholds(t, d, ok):
    assert (go(side("c", time=t, dps=d), imp()).status == a.PASS) is ok


def test_time_rule_skipped_when_comparator_fails_a_route():
    assert go(side("c", time=1000), imp(done=9)).status == a.PASS


@pytest.mark.parametrize("case,spend,ok", [("A", 0, True), ("A", F(1, 100), False),
                                           ("B", 5, True), ("B", F(501, 100), False)])
def test_case_caps(case, spend, ok):
    assert (go(side("c", spend), imp(), case=case).status == a.PASS) is ok


def test_cap_applies_to_challengers_and_case_must_be_valid():
    assert go(side("c"), imp(), chal=[side("x", 1)]).reasons == ("budget exceeded",)
    assert go(side("c"), imp(), case="C").reasons == ("invalid case",)


def test_missed_challenger_reported_not_failed_and_order_free():
    v = go(side("c"), imp(), chal=[side("hi", dps=200)])
    assert (v.status, v.missed) == (a.PASS, ("hi",))
    chal = [side("fast", time=50), side("slow", time=200), side("dead", dps=300, died=True), side("weak", dps=50)]
    assert go(side("c"), imp(), chal=chal).missed == ("fast",)
    assert go(side("c"), imp(), chal=chal[::-1]).missed == ("fast",)


@pytest.mark.parametrize("kw", [dict(done=9), dict(died=True), dict(boss_ok=False),
                                dict(supported=False), dict(legal=False)])
def test_chosen_must_complete_every_route_cleanly(kw):
    v = go(side("c", **kw), imp())
    assert v.status == a.FAIL and v.reasons[0].startswith("chosen not")


def test_seed_set_mismatch():
    c = side("c", ids=IDS[:9] + [IDS[9] + 1000])
    assert go(c, imp()).reasons == ("seed set mismatch",)
    assert go(side("c", ids=IDS[:9]), imp()).status == a.FAIL


def test_missing_and_unverified_comparator():
    assert go(side("c"), None).reasons == ("comparator missing",)
    assert go(side("c"), imp(supported=False)).reasons == ("unverified comparator",)
    assert go(side("c"), side("other")).status == a.FAIL


def test_preregistered_repair():
    bad = imp(legal=False)
    assert go(side("c"), bad).status == a.INCONCLUSIVE
    assert go(side("c"), bad, repair=side("rep")).status == a.PASS
    assert go(side("c"), bad, repair=side("other")).reasons == ("unregistered repair",)
    for r in (side("rep", supported=False), side("rep", legal=False)):
        assert go(side("c"), bad, repair=r).status == a.INCONCLUSIVE


def test_repair_is_the_baseline_when_import_is_illegal():
    assert go(side("c", dps=95), imp(legal=False, dps=500), repair=side("rep")).status == a.PASS


@pytest.mark.parametrize("kw", [dict(total=9), dict(done=11), dict(time=-1), dict(seed=True),
                                dict(time=0), dict(dps=float("nan")), dict(died=1)])
def test_run_validation(kw):
    with pytest.raises(ValueError):
        run(kw.pop("seed", 1), **kw)


def test_side_needs_identity():
    with pytest.raises(ValueError):
        a.Side(" ", 0, ())


def test_exact_decimals_and_stats():
    assert a.loads(b'{"x": 0.1}') == {"x": F(1, 10)}
    with pytest.raises(ValueError):
        a.loads(b"NaN")
    assert a.median([1, 2, 3, 4]) == F(5, 2) and a.median([3, 1, 2]) == 2
    assert a.p90(range(1, 11)) == 9


class Reg:
    def __init__(self, bad=()): self.bad = set(bad)
    def is_supported(self, n): return n not in self.bad


def test_gaps_report_categories_only():
    facts = {k: 1 for k in a.inputs.FACT_KEYS}
    assert a.gaps(facts, Reg(), case="A", signed=True) == []
    assert a.gaps(facts, Reg(), case="A") == ["approved input"]
    name = sorted(a.rules.RULE_NAMES)[0]
    assert "rule:" + name in a.gaps(facts, Reg([name]), case="A", signed=True)
    assert a.gaps(facts, Reg(), case="B", signed=True) == ["frozen market"]
    assert a.gaps(facts, Reg(), case="B", signed=True, market=True) == []
    with pytest.raises(ValueError):
        a.gaps(facts, Reg(), case="C")


def test_budgets():
    rows = [dict(case=c, method=m, seed=s, phase=p, expansion_limit=n, ms_limit=t,
                 machine="same", cold=True, workers=1, expansions=n, ms=50,
                 stop="expansions", archive=H(b"fixture"))
            for c in "AB" for m in ("imported","greedy","hand_built","search")
            for s in (11,23,47)
            for p,n,t in (("tuning",10000,60000),("comparison",100000,1800000))]
    assert len(rows) == 48 and a.check_budgets(rows).status == a.PASS
    assert a.check_budgets(rows[:-1]).status == a.INCONCLUSIVE
    assert a.check_budgets(rows + rows[:1]).status == a.FAIL
    for changes in (dict(ms=60001), dict(workers=2), dict(expansion_limit=20000),
                    dict(machine="different"), dict(cold=False), dict(archive="")):
        assert a.check_budgets([{**rows[0], **changes}] + rows[1:]).status == a.FAIL


def test_frozen_real_register_cannot_support_a_run():
    from pathlib import Path
    path = Path(__file__).resolve().parents[2]/"benchmarks/chayula/rules/steam-27404403.json"
    register = a.rules.Register.load(path.read_bytes())
    gaps = a.gaps({"version":1,"regular_passives":38}, register, case="B")
    assert len([x for x in gaps if x.startswith("rule:")]) == 10
    assert "frozen market" in gaps and "approved input" in gaps


def test_no_hidden_slack_or_malformed_receipts():
    row = dict(case="A", method="search", seed=11, phase="tuning",
               expansion_limit=10000, ms_limit=60000, machine="synthetic",
               cold=True, workers=1, expansions=8, ms=60000, stop="time",
               archive=H(b"fixture"))
    assert a.check_budgets([row]).status == a.INCONCLUSIVE
    for changes in (dict(seed=11.0),dict(ms=60007),dict(expansions="5"),dict(archive=5),dict(ms_limit=60000.0)):
        assert a.check_budgets([{**row, **changes}]).status == a.FAIL
    del row["machine"]
    assert a.check_budgets([row]).status == a.FAIL


def test_case_cannot_change_after_freeze():
    manifest, blobs = pack()
    manifest["case"] = "B"
    assert pre(manifest,blobs).status == a.FAIL


def test_bound_receipts_and_archives():
    from pob2opt.domain.identity import canonical_json, content_hash
    manifest, blobs = pack()
    args = manifest, blobs, IDS, "n", side("c"), imp()
    assert a.audit(*args).status == a.INCONCLUSIVE
    args += (None, (side("greedy"),side("hand_built")))
    rows, store = [], {}
    manifest["locks"] = {}
    for case in "AB":
        manifest["locks"][case] = {}
        for method in ("imported","greedy","hand_built","search"):
            candidate = {"imported":"imp", "search":"c"}.get(method,method)
            manifest["locks"][case][method] = [candidate, "fixed"]
            for seed in a.scenarios.DEV_SEEDS:
                for phase,n,t in (("tuning",10000,60000),("comparison",100000,1800000)):
                    key = dict(case=case, method=method, seed=seed, phase=phase, machine="one",
                               cold=True, workers=1, ms=50, expansions=n,
                               expansion_limit=n, ms_limit=t, stop="expansions")
                    raw = canonical_json(dict(key, candidate=candidate,
                                              policy="fixed", protocol=H(blobs["protocol"])))
                    store[H(raw)] = raw
                    rows.append(dict(key, archive=H(raw)))
    manifest["lock_hash"] = content_hash(manifest["locks"])
    manifest["receipt_hash"] = content_hash(rows)
    kw = dict(archives=store, receipts=rows, receipt_hash=content_hash(rows))
    assert a.audit(*args, **kw).status == a.PASS
    assert a.audit(*args[:4], side("substitute"), imp(), **kw).status == a.FAIL
    assert a.audit(*args[:5], side("other"), **kw).status == a.FAIL
    assert a.audit(*args, **{**kw, "receipt_hash":"wrong"}).status == a.FAIL
    first = store[rows[0]["archive"]]
    for mutation in (dict(ms=1), dict(seed=11.0), dict(policy=""), dict(protocol="bad"),
                     dict(candidate="other"), dict(cold=False)):
        changed = canonical_json({**a.loads(first), **mutation})
        store[H(changed)] = changed
        rows[0]["archive"] = H(changed)
        kw["receipt_hash"] = manifest["receipt_hash"] = content_hash(rows)
        assert a.audit(*args, **kw).status == a.FAIL
    store[rows[0]["archive"]] = b"changed"
    assert a.audit(*args, **kw).status == a.FAIL


def test_ambiguous_evidence():
    for raw in (b'{"x":1,"x":2}', b'1e999999999'):
        with pytest.raises(ValueError):
            a.loads(raw)
    man, blobs = pack()
    blobs["patch"] = "str"
    assert pre(man, blobs).status == a.FAIL
