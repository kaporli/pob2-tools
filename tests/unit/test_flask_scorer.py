"""Flasks and charms in the ClientScorer (#332, opt-in): the effects reach the defence pools, the recovery the survival timeline and the
flask uptimes the hit rows through `score` and `score_uptime`. Synthetic snapshots, the real flask snapshot of the evidence."""
import json
import math
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402
from test_client_score import ALL_V3, attack_engine, bare, build, profile, v3_entry  # noqa: E402
from test_condition_uptime import snap  # noqa: E402

from pob2opt.catalog import flasks as catalog  # noqa: E402
from pob2opt.combat import flasks as model  # noqa: E402
from pob2opt.combat import incoming  # noqa: E402
from pob2opt.combat import uptime as up  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

EVIDENCE = Path(__file__).resolve().parents[2] / "docs" / "evidence" / "flasks-332"
SNAP = json.loads((EVIDENCE / "flasks-snapshot.json").read_text(encoding="utf-8"))
INDEX = catalog.load(SNAP, content_hash(SNAP))
SLOTS = (("belt", "local_additional_charm_slots", 3),)

DURING = v3_entry("SupDuring", ("x_during", "Damage", "MORE", 50, None, (), ("during_any_flask_effect",), None))
USED = v3_entry("SupUsed", ("x_used", "Damage", "MORE", 40, None, (), ("if_you've_used_a_life_flask_in_the_past_8_seconds",), None))
CHARM = v3_entry("SupCharm", ("x_charm", "Damage", "MORE", 30, None, (), ("while_you_have_an_active_charm",), None))
SUPPORTS = (*ALL_V3, DURING, USED, CHARM)


def scorer(flasks=INDEX, uptime=True):
    engine, costs = attack_engine(SUPPORTS, "v3")
    return cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, uptime=snap() if uptime else None, flasks=flasks)


def item(name, stats=()):
    it = model.from_mods(INDEX, name, [])
    return model.Item(it.base, it.stats + tuple(stats))


def fb(*names, scenario=None, **kw):
    sc = scenario or model.Scenario(kill_rate=2.0, stats=SLOTS, events=tuple((e, 0.3) for e in model.TRIGGERS.values()))
    return build(flasks=tuple(item(n) if isinstance(n, str) else n for n in names), flask_scenario=sc, **kw)


def res(score):
    return dict(score.survival["resistances"])


# ---- the default and the opt-in switch ------------------------------------------------------------------------------------------

def test_the_rule_id_names_the_opt_in_and_a_build_without_flasks_is_unchanged():
    plain = tcs.scorer()
    on = scorer()
    assert on.rule == plain.rule + "+flasks" and "+flasks" not in plain.rule
    a, b = plain.score(build(), profile()), on.score(build(), profile())
    assert (a.dps, a.survival, a.applied, a.unapplied) == (b.dps, b.survival, b.applied, b.unapplied)
    assert "flasks" not in b.survival and a.rule != b.rule


def test_flasks_need_the_snapshot_and_a_valid_index():
    off = tcs.scorer().score(fb("Ruby Charm"), profile())
    assert off.status == "refused" and "no flasks snapshot" in off.reasons[0]
    engine, costs = attack_engine()
    with pytest.raises(ValueError):
        cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, flasks=SNAP)


# ---- defence ------------------------------------------------------------------------------------------------------------------

def test_a_charm_changes_the_resistances_and_the_ehp_in_the_score():
    base = scorer().score(build(), profile())
    got = scorer().score(fb("Ruby Charm", "Amethyst Charm"), profile())
    assert res(base)["fire"] == -60 and res(got)["fire"] == -35 and res(got)["chaos"] == 18
    assert got.survival["ehp"] > base.survival["ehp"]
    assert [i["name"] for i in got.survival["flasks"]["items"]] == ["Ruby Charm", "Amethyst Charm"]


def test_the_effect_share_scales_the_resistance():
    sc = scorer()
    full, half, none = (res(sc.score(fb("Ruby Charm", flask_active=a), profile()))["fire"]
                        for a in (True, {"flask": 0, "charm": 0.5}, False))
    assert (full, half, none) == (-35, math.trunc(-60 + 12.5), -60)


def test_charm_effect_and_slots_come_from_the_build_stats():
    sc = scorer()
    stats = SLOTS + (("ring", "charm_effect_+%", 20),)
    sce = model.Scenario(kill_rate=1.0, stats=stats)
    assert res(sc.score(fb("Ruby Charm", scenario=sce), profile()))["fire"] == -30  # 25 x 1.2
    one = model.Scenario(kill_rate=1.0, stats=(("belt", "local_additional_charm_slots", 1),))
    got = sc.score(fb("Ruby Charm", "Sapphire Charm", scenario=one), profile())
    assert res(got)["fire"] == -35 and res(got)["cold"] == -60  # the second charm has no slot
    assert got.survival["flasks"]["refused"][0][1].endswith("charm slots (1)")


def test_during_effect_lines_of_a_flask_reach_the_pools():
    stats = (("local_flask_additional_physical_damage_reduction_%", 15),
             ("local_unique_flask_resist_all_elements_%_during_flask_effect", 10))
    got = scorer().score(fb(item("Greater Life Flask", stats)), profile())
    assert res(got)["fire"] == -50 and res(got)["lightning"] == -50
    base = scorer().score(build(), profile())
    assert got.survival["ehp"] > base.survival["ehp"]


# ---- survival -----------------------------------------------------------------------------------------------------------------

def test_flask_recovery_feeds_the_survival_timeline():
    hard = profile(window=60.0)
    sc = scorer()
    plain = sc.score(build(), hard)
    none = sc.score(fb("Ultimate Life Flask", scenario=model.Scenario(kill_rate=0)), hard)
    assert none.survival["survives"] == plain.survival["survives"]  # no uses, no recovery: the hits-to-die answer
    assert none.survival["flasks"]["life_per_s"] == 0
    fed = sc.score(fb("Ultimate Life Flask", "Ultimate Life Flask", scenario=model.Scenario(kill_rate=20.0)), hard)
    assert fed.survival["flasks"]["life_per_s"] > 100
    assert not plain.survival["survives"] and fed.survival["survives"]


def test_survival_timeline_equals_the_hit_count_without_recovery():
    sc = scorer()
    hit = profile(window=60.0).hit
    d = sc.score(build(), profile(window=60.0)).survival
    pools = incoming.Defences(d["life"], d["energy_shield"], d["armour"], d["evasion"], tuple(d["resistances"]))
    want = incoming.survival(pools, hit, 60.0, rules=sc.rules)
    got = model.survives(pools, hit, sc.rules, 60.0)
    assert got["survives"] == (not want.dies_before)
    if not got["survives"]:
        # the search counts a fraction of the last hit; the timeline dies at the whole hit that kills
        assert want.time_to_death <= got["died_at_s"] < want.time_to_death + 1 / (hit.hit_rate * 1.0) + 1e-9


# ---- hit rows through the uptime wordings ---------------------------------------------------------------------------------------

def test_community_score_holds_the_flask_wordings_and_the_plain_score_does_not():
    sc = scorer()
    sup = (("SupDuring", 1),)
    plain = sc.score(build(supports=sup), bare()).dps
    held = sc.score(fb("Greater Life Flask", supports=sup), bare()).dps
    assert held > plain


def test_score_uptime_gives_the_flask_wordings_a_source():
    sc = scorer()
    sup = (("SupDuring", 1), ("SupUsed", 1), ("SupCharm", 1))
    scen = up.Scenario(10, kill_rate=2.0, enemy_hits=False)
    none = sc.score_uptime(build(supports=sup), bare(), scen)
    got = sc.score_uptime(fb("Greater Life Flask", "Ruby Charm", supports=sup), bare(), scen)
    words = {c["condition"]: c for c in got.conditions}
    assert words["during any flask effect"]["basis"] == "declared" and 0 < words["during any flask effect"]["uptime"] < 1
    assert words["while you have an active charm"]["basis"] == "declared"
    used = words["if you've used a life flask in the past 8 seconds"]
    assert used["basis"] == "sources" and used["uptime"] == pytest.approx(1 - math.exp(-0.1 * 8), rel=1e-6)
    assert none.weighted_dps < got.weighted_dps <= float(got.community.dps)
    assert got.flasks["uptime"]["life"] == pytest.approx(0.4) and got.flasks["average_survival"]["flasks"]["items"]
    assert "flasks" in got.as_dict() and "flasks" not in none.as_dict()


def test_a_scenario_declaration_wins_over_the_flask_model():
    sc = scorer()
    declared = up.Scenario(10, kill_rate=2.0, enemy_hits=False, declared={"during any Flask Effect": (1, "always")})
    got = sc.score_uptime(fb("Greater Life Flask", supports=(("SupDuring", 1),)), bare(), declared)
    c = next(c for c in got.conditions if c["condition"] == "during any flask effect")
    assert c["uptime"] == 1 and c["label"] == "always"


def test_score_uptime_refuses_flasks_without_a_snapshot():
    out = scorer(flasks=None).score_uptime(fb("Ruby Charm"), bare(), up.Scenario(10))
    assert out.weighted_dps is None and "no flasks snapshot" in out.community.reasons[0]


# ---- reference rows through the scorer ---------------------------------------------------------------------------------------------

def test_charm_resistances_match_the_reference_through_the_scorer():
    """PoB 0.26.0 at 2e216b1 (test oracle): the change of each resistance from wearing charms, with Charm Effect on a ring."""
    rows = json.loads((EVIDENCE / "pob_charm_resist.json").read_text(encoding="utf-8"))
    base = rows[0]["stats"]
    sc = scorer()
    ref0 = sc.score(build(), profile())
    checked = 0
    for case in rows[1:]:
        stats = SLOTS + ((("ring", "charm_effect_+%", case["effect"]),) if case.get("effect") else ())
        got = sc.score(fb(*case["charms"], scenario=model.Scenario(kill_rate=1.0, stats=stats)), profile())
        for engine_key, pob_key in (("fire", "FireResist"), ("cold", "ColdResist"), ("lightning", "LightningResist"),
                                    ("chaos", "ChaosResist")):
            want = case["stats"][pob_key] - base[pob_key]
            have = res(got).get(engine_key, 0) - res(ref0).get(engine_key, 0)
            assert have == want, (case["name"], engine_key, have, want)
            checked += 1
    assert checked == 4 * (len(rows) - 1)
