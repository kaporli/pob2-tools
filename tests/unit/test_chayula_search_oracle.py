"""Independent tiny Cartesian reference. The encounter physics are shared."""
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
from statistics import median

from pob2opt.chayula import search, rotations as R, encounter as E, scenarios as S
from pob2opt.domain.identity import content_hash


def test_every_legal_candidate_and_score():
    path = Path(__file__).resolve().parents[2] / "benchmarks/chayula/joint.json"
    data = json.loads(path.read_text())
    actual = search.search(data, 32, 19)
    assert actual["status"] == "exhausted"
    rows = {r["id"]:r["scores"] for r in actual["candidates"]}
    assert len(rows) == len(actual["candidates"]) == 16
    assert {e["origin"] for e in actual["trace"]} >= {
        "start", "import", "anchor:i0", "repair:start", "swap"}
    cases = [S.load(S.DEV_DIR / (k+"_dev.json"))
             for k in ("route", "stationary_boss", "moving_boss")]
    for tree, gem, a, b, policy in product((0, 1), repeat=5):
        if b and not (a or tree):
            continue
        if gem and 2*tree+2*a+b < 5:
            continue
        key = content_hash(dict(tree=f"t{tree}", links=f"g{gem}", weapon="w",
                                items=["i0"]*a+["i1"]*b, policy=f"p{policy}"))
        scores = rows.pop(key)
        dmg = 1000-100*tree-50*a+200*b+450*gem
        kit = R.Kit((
            R.Spec("attack", lock=500, damage=dmg, reach=10, duration=4000),
            R.Spec("pop", lock=500, per_stack=110, need=1, reach=10),
            R.Spec("move", lock=500, step=5), R.Spec("wait", lock=500),
            R.Spec("curse", lock=500, duration=4000, reach=10),
            R.Spec("buff", lock=500, duration=4000), R.Spec("flask", lock=500, uses=0)),
            mana_max=100, max_stacks=10, curse_pct=15)
        build = E.Build(kit, R.Policy(6, ("curse",)) if policy else R.Policy(10, ()), 70, 80)
        for order, result in scores.items():
            runs = [[E.develop(build, s, seed, order) for seed in (11,23,47)] for s in cases]
            times = [Fraction(r.clear_ms, 1000) for r in runs[0]]
            expected = dict(stat_dps=median(r.dps for r in runs[1]),
                            mob_dps=median(r.dps for r in runs[2]),
                            spend=b, clear_med=median(times), clear_p90=max(times),
                            setup=median(Fraction(r.setup_ms,1000) for r in runs[0]),
                            survival=1, route_success=1)
            assert all(Fraction(result[k]) == v for k,v in expected.items())
            assert not result["supported"] and not result["complete"]
        assert set(scores) == set(E.C.ORDERS)
    assert not rows
