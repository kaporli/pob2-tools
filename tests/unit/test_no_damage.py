"""A stat set the client says deals no damage never gets a dps, by default (#391). Synthetic snapshots only."""
import copy
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
from test_client_score import bare, build, scorer  # noqa: E402

from pob2opt.catalog import no_damage  # noqa: E402

STATS = [{"Id": "other"}, {"Id": no_damage.FLAG}]


def stat_set(sid, implicit=(), constant=(), ignored=()):
    return {"Id": sid, "ImplicitStats": list(implicit), "ConstantStats": list(constant), "IgnoredStats": list(ignored)}


def effect(eid, first, *more, support=False):
    return {"Id": eid, "IsSupport": support, "StatSet": first, "AdditionalStatSets": list(more)}


def tables(**over):
    return {"Stats": STATS, "GrantedEffectStatSetsPerLevel": [], "GrantedEffectQualityStats": [],
            "GrantedEffectStatSets": [stat_set("plain"), stat_set("flag", [1]), stat_set("ignores", [0], ignored=[1])],
            "GrantedEffects": [effect("Plain", 0, 0), effect("Slam", 1, 2, 0), effect("Second", 0, 1), effect("Only", 1)], **over}


def test_a_later_set_takes_over_the_flag_unless_it_ignores_it():
    assert no_damage.project(tables()) == {"Only": [True], "Second": [False, True], "Slam": [True, False, True]}


@pytest.mark.parametrize("over", [
    {"GrantedEffectStatSets": [stat_set("plain", constant=[1]), stat_set("flag", [1]), stat_set("ignores")]},
    {"GrantedEffectStatSetsPerLevel": [{"StatSet": 0, "FloatStats": [], "AdditionalStats": [], "AdditionalFlags": [1]}]},
    {"GrantedEffectQualityStats": [{"GrantedEffect": 0, "Stats": [1]}]},
    {"GrantedEffects": [effect("Sup", 1, support=True)]}])
def test_the_flag_from_another_place_stops_the_capture(over):
    with pytest.raises(ValueError, match="not modelled"):
        no_damage.project(tables(**over))


def test_the_score_of_such_a_set_is_refused_and_names_the_other_sets():
    s = scorer()
    plain = s.score(build(), bare())
    s.replay.no_damage = {"fire": [False, True], "other": [True]}
    assert plain.status == "scored" and s.score(build(), bare()).digest == plain.digest
    s.replay.no_damage = {"fire": [True, False, True, False]}
    got = s.score(build(), bare())
    assert got.status == "refused" and not got.dps
    assert got.reasons == ("hit: stat set 1 deals no damage (base_deal_no_damage); without that flag: 2, 4 (each can still be refused for its own reason)",)
    s.replay.no_damage = {"fire": [True]}
    assert "no other stat set" in s.score(build(), bare()).reasons[0]


def test_the_snapshot_must_come_from_the_client_of_the_damage_snapshot():
    snap = {"schema": no_damage.SCHEMA, "sources": {"steam_build": "1"}, "sets": {"Slam": [True]}}
    assert no_damage.load(snap, {"steam_build": "1"}) == {"Slam": [True]}
    with pytest.raises(ValueError, match="another Steam build"):
        no_damage.load(snap, {"steam_build": "2"})
    for sets in (None, {"Slam": []}, {"Slam": [1]}):
        bad = copy.deepcopy(snap)
        bad["sets"] = sets
        with pytest.raises(ValueError, match="invalid"):
            no_damage.load(bad, {"steam_build": "1"})
