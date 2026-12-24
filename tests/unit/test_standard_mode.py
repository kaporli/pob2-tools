"""The standard mode (#388): one named set of options, kept captures, the two kinds of refusal and the gaps of skills that are not settled.
Synthetic snapshots only; `scripts/check_standard_mode.py` runs the mode on the client."""
import argparse
import json
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(Path(__file__).resolve().parent)]
import check_scorer_options as live  # noqa: E402
import test_chayula_engine as dual  # noqa: E402
import test_leech as leech  # noqa: E402
import test_open_skills as opens  # noqa: E402
from hit4_fixtures import wear  # noqa: E402
from test_client_score import bare, build  # noqa: E402
from test_item_properties import BOW, PROPS, SOC, index, worn  # noqa: E402

from pob2opt.catalog import kept, repeats  # noqa: E402
from pob2opt.combat import item_requirements  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs, modes, refusals  # noqa: E402

BOUND = {"fire": {"interval_ms": 4000, "lasts_ms": 12000, "limit": 1}}
INTERVAL = ("orb_of_storms_base_bolt_frequency_ms",)  # a stat that leaves the hits of a use open


# ---------------------------------------------------------------- the named set

def test_the_mode_holds_every_option_and_every_snapshot():
    """An option or snapshot added to `from_client` and to scripts/check_scorer_options.py has to be added to the mode."""
    assert set(modes.HASHES) == set(cs.PIN_KEYS) | set(live.SNAPSHOTS) | {"actions"} | set(modes.OWN)
    assert set(modes.OPTIONS) == {k for keywords, _, _ in live.OPTIONS.values() for k in keywords}
    assert set(modes.MINIMAL_HASHES) == set(cs.PIN_KEYS)
    assert all(len(h) == 64 and int(h, 16) for h in (*modes.HASHES.values(), *modes.MINIMAL_HASHES.values(), *modes.TEXTS))


@pytest.fixture
def started(monkeypatch):
    """The arguments `from_client` gets, with a bare scorer in its place."""
    calls = []

    def from_client(install, tools, hashes, threshold=cs.THRESHOLD, **kw):
        calls.append((dict(hashes), threshold, kw))
        return opens.scorer(opened=opens.snapshot())
    monkeypatch.setattr(cs, "from_client", from_client)
    return calls


def test_standard_and_minimal_name_their_hashes_and_the_score_names_the_mode(started, monkeypatch):
    events = {"effects": {"herald": {}}, "primary": {}, "secondary": {}}
    for module, snap in ((modes.repeats, BOUND), (modes.triggered_effects, {"effects": {"boom": {}}}), (modes.event_effects, events)):
        monkeypatch.setattr(module, "load", lambda _, pin, snap=snap: snap)
    s = modes.standard("game", "tools", reader=lambda capture, *a, **k: {})
    hashes, _, options = started[-1]
    assert hashes == modes.HASHES and {k: v for k, v in options.items() if k != "read"} == modes.OPTIONS
    assert s.mode == modes.MODE and dict(s.pins)["mode"] == modes.MODE and dict(s.pins)["repeats"] == modes.HASHES["repeats"]
    assert s.open_skills.keep_default and s.open_skills.repeats == BOUND
    assert set(s.triggered["effects"]) == {"boom", "herald"} and set(modes.OWN) <= set(dict(s.pins))
    s = modes.minimal("game", "tools", {"cost": "x"}, mana=True)
    hashes, _, options = started[-1]
    assert hashes == {**modes.MINIMAL_HASHES, "cost": "x"} and options == {"mana": True} and s.mode == ""


@pytest.mark.parametrize("name", sorted(modes.OWN))
def test_a_snapshot_the_mode_reads_itself_is_refused_when_the_client_gives_another(started, monkeypatch, name):
    for other in set(modes.OWN) - {name}:
        monkeypatch.setattr(modes.OWN[other], "load", lambda snap, pin: {"effects": {}, "primary": {}, "secondary": {}})
    snap = {"schema": modes.OWN[name].SCHEMA, "effects": {}, "skills": {}, "primary": {}, "secondary": {}}
    with pytest.raises(ValueError, match="stale"):
        modes.standard("game", "tools", reader=lambda capture, *a, **k: snap)


def arguments(*argv):
    ap = argparse.ArgumentParser()
    modes.add_arguments(ap)
    return ap.parse_args(argv)


def test_a_script_starts_the_standard_mode_and_a_hash_flag_names_the_minimal_one(monkeypatch):
    monkeypatch.setattr(modes, "standard", lambda *a: ("standard", a[2]))
    monkeypatch.setattr(modes, "minimal", lambda install, tools, hashes, threshold, **kw: ("minimal", hashes, kw))
    assert modes.of_arguments(arguments(), "g", "t", F(1, 2), round3=False) == ("standard", F(1, 2))
    assert modes.of_arguments(arguments("--mode", "minimal"), "g", "t", round3=True) == ("minimal", {}, {"round3": True})
    assert modes.of_arguments(arguments("--gear-hash", "ab"), "g", "t", hashes={"enemy_states": "cd"}) == (
        "minimal", {"gear": "ab", "enemy_states": "cd"}, {})
    with pytest.raises(SystemExit, match="own pins"):
        modes.of_arguments(arguments("--mode", "standard", "--gear-hash", "ab"), "g", "t")


# ---------------------------------------------------------------- kept captures

SNAP = {"schema": "x/1", "rows": [1, (2, "a")], "by": {3: "c", 4: None}, "text": "é"}


@pytest.fixture
def game(tmp_path, monkeypatch):
    monkeypatch.setattr(kept, "installation", lambda root: "27")
    index_file = tmp_path / "game" / kept.INDEX
    index_file.parent.mkdir(parents=True)
    index_file.write_bytes(b"one")
    return tmp_path / "game", tmp_path / "kept", index_file


def capture(install, tools, version=1):
    capture.reads += 1
    return capture.snap


def reader(game, pins, **kw):
    capture.reads, capture.snap = 0, SNAP
    return kept.Reader(game[0], pins, root=game[1], **kw)


def test_a_pinned_capture_is_read_once_and_comes_back_as_it_was(game):
    pins = [content_hash(SNAP)]
    r = reader(game, pins)
    assert r(capture, "g", "t") == SNAP and capture.reads == 1 and r.read and not r.kept
    r = reader(game, pins)
    got = r(capture, "g", "t")
    assert got == SNAP and content_hash(got) == pins[0] and capture.reads == 0 and isinstance(got["rows"][1], tuple) and 3 in got["by"]
    assert r(capture, "g", "t", version=2) == SNAP and capture.reads == 1  # other arguments are another capture
    assert reader(game, pins, fresh=True)(capture, "g", "t") == SNAP and capture.reads == 1


def test_a_kept_capture_is_not_used_for_another_client_another_pin_or_when_it_is_damaged(game):
    pins = [content_hash(SNAP)]
    reader(game, pins)(capture, "g", "t")
    reader(game, ["other"])(capture, "g", "t")
    assert capture.reads == 1
    file = next(game[1].rglob("*.json"))
    for damage in ("{", json.dumps(kept.encode({**SNAP, "text": "changed"}))):
        file.write_text(damage, encoding="utf-8")
        assert reader(game, pins)(capture, "g", "t") == SNAP and capture.reads == 1
    game[2].write_bytes(b"three")  # the client changed
    assert reader(game, pins)(capture, "g", "t") == SNAP and capture.reads == 1


def test_a_capture_without_a_pinned_hash_is_never_kept(game):
    reader(game, ["other"])(capture, "g", "t")
    assert not list(game[1].rglob("*.json"))


# ---------------------------------------------------------------- the two kinds of refusal

@pytest.mark.parametrize("reason, possible", [
    ("item requirements: Weapon 1 needs 31 Dex, the build has 15", False), ("hit: incompatible weapon class", False),
    ("passives: passive node 5 is not on the passive tree", False), ("spirit: reserved Spirit 120 exceeds the pool of 100", False),
    ("hit: a skill takes one support of the category X: A, B", False), ("count 6 reserves 180 Spirit and the build has 0 free", False),
    ("hit: stat set 1 deals no damage (base_deal_no_damage)", False), ("hit: unknown weapon base", False),
    ("hand Weapon 1: hit: incompatible weapon class; hand Weapon 2: hit: unresolved spell multiplier", False),
    ("hit: skill damage conversion refused: x (no unconditional engine stat mapping)", True), ("hit: unresolved spell multiplier", True),
    ("hit: skill is not settled: it needs a corpse; the client tables do not say when stat set 2 hits", True),
    ("hit: missing weapon or unsupported requirement", True), ("hit: Avatar of Fire with Blackflame Covenant is not modeled", True),
    ("buffs: the scorer has no skill buffs snapshot (buffs=, catalog.skill_buffs)", True), ("a reason nobody has written yet", True)])
def test_a_reason_has_one_of_two_kinds_and_an_unknown_one_is_not_covered_yet(reason, possible):
    assert refusals.kind(reason) == (refusals.NOT_COVERED if possible else refusals.NOT_POSSIBLE)


def test_a_missing_weapon_is_impossible_only_when_the_build_wears_none():
    assert refusals.kind("hit: missing weapon or unsupported requirement", weaponless=True) == refusals.NOT_POSSIBLE


def test_a_refusal_carries_its_kinds_only_in_the_mode():
    s = modes.set_mode(opens.opened(stats=("is_ice_crystal_explosion",), tags=("SummonsTotem",)))
    s.open_skills.keep_default = False
    got = opens.score(s)
    assert got.status == "refused" and [x["kind"] for x in got.refusals] == [refusals.NOT_COVERED] and got.refusals[0]["reason"] == got.reasons[0]
    plain = opens.score(opens.opened(stats=("is_ice_crystal_explosion",)))
    assert plain.refusals is None and "refusals" not in plain.as_dict() and not plain.not_covered


# ---------------------------------------------------------------- skills that are not settled

def test_a_skill_the_minimal_scorer_takes_keeps_its_number_with_a_gap():
    refused, kept_ = opens.score(opens.opened(stats=INTERVAL)), opens.score(modes.set_mode(opens.opened(stats=INTERVAL)))
    assert refused.status == "refused" and kept_.status == "scored" and kept_.dps == opens.PLAIN.dps
    assert kept_.not_covered["kind"] == refusals.NOT_COVERED and kept_.not_covered["hits_err"] == refusals.UNKNOWN
    assert "after an interval" in kept_.not_covered["missing"][0]
    assert kept_.ranked and not kept_.fully_covered
    settled = opens.score(modes.set_mode(opens.opened()))
    assert settled.not_covered is None and settled.fully_covered == settled.ranked


def test_the_interval_bounds_the_hits_and_says_the_number_is_low():
    got = opens.score(modes.set_mode(opens.opened(stats=INTERVAL), BOUND))
    assert got.rate == F(1, 12) and got.damage == 3 * opens.PLAIN.damage and got.not_covered["hits_err"] == refusals.LOW


def test_a_skill_the_minimal_scorer_refuses_stays_refused_when_it_is_not_settled():
    s = opens.opened(stats=INTERVAL, group=7)
    assert opens.score(opens.off(opens.opened(stats=INTERVAL, group=7))).status == "refused"
    assert "not settled" in opens.score(modes.set_mode(s)).reasons[0]


@pytest.mark.parametrize("reasons, errs", [
    (["it needs a corpse"], "high"), (["it needs a corpse", "it needs Glory for each use"], "high"),
    (["it needs a corpse", "the client tables do not say when stat set 2 hits"], "unknown"), (["it hits again after an interval while it lasts"], "unknown")])
def test_which_way_the_count_of_hits_errs(reasons, errs):
    assert refusals.errs("X", reasons) == errs
    assert refusals.errs("X", ["it hits again after an interval while it lasts"], {"X"}) == "low"


def test_a_ranking_keeps_an_unsettled_skill_and_a_frontier_leaves_it_out():
    whole = opens.score(modes.set_mode(opens.opened()))
    partly = opens.score(modes.set_mode(opens.opened(stats=INTERVAL)))
    a, b = replace(whole, ranked=True), replace(partly, ranked=True, dps=2 * whole.dps)
    ranking, excluded, report = cs.rank([("a", 1, a), ("b", 1, b)])
    assert [r[0] for r in ranking] == ["b", "a"] and not excluded
    assert not cs.to_candidate("b", 1, b).obs[0].supported and cs.to_candidate("a", 1, a).obs[0].supported


# ---------------------------------------------------------------- pairs of options that refused each other

def test_two_weapons_are_scored_with_the_settled_coverage():
    s = dual.scorer()
    base = s.score(dual.two_bows(hands=dual.HANDS), dual.profile())
    s.coverage_rule = "settled"
    got = s.score(dual.two_bows(hands=dual.HANDS), dual.profile())
    assert got.status == "scored" and got.dps == base.dps


def test_leech_without_an_enemy_level_takes_the_highest_one_in_the_mode(monkeypatch):
    s, _ = leech.scorer(monkeypatch, scenario=leech.lm.Scenario(), nodes=((19, [("base_life_leech_from_physical_attack_damage_permyriad", 500)]),))
    assert "enemy_level" in s.score(build(nodes=(19,)), bare()).reasons[0]
    modes.set_mode(s)
    low = s.score(build(nodes=(19,)), bare()).survival["recovery"]
    told = s.score(build(nodes=(19,)), replace(bare(), level=30)).survival["recovery"]
    assert low["scenario"]["enemy_level_assumed"] and "enemy_level_assumed" not in told["scenario"]
    assert low["leech"]["life"]["amount_per_hit"] < told["leech"]["life"]["amount_per_hit"]


def test_a_base_the_client_tables_do_not_list_is_reported_not_refused():
    items = [worn("Weapon 1", "NotListed"), worn("Weapon 2", BOW)]
    with pytest.raises((ValueError, KeyError)):
        item_requirements.unmet(PROPS, index(), SOC, items[:1], [], {"Str": 0, "Dex": 0, "Int": 0})
    unknown = []
    short, asked = item_requirements.unmet(PROPS, index(), SOC, items[:1], [], {"Str": 0, "Dex": 0, "Int": 0}, unknown=unknown)
    assert short == [] and asked == {} and "NotListed" in unknown[0]


# ---------------------------------------------------------------- the interval snapshot

def tables(level_stats=(), values=(4000, 12000, 1)):
    stats = [{"Id": s} for s in repeats.SKILLS["OrbOfStormsPlayer"]]
    return {"Stats": stats, "GrantedEffects": [{"Id": "OrbOfStormsPlayer", "StatSet": 0}, {"Id": "Other", "StatSet": 0}],
            "GrantedEffectStatSets": [{"ConstantStats": [0, 1, 2], "ConstantStatsValues": list(values)}],
            "GrantedEffectStatSetsPerLevel": [{"StatSet": 0, "GemLevel": 1, "FloatStats": list(level_stats), "AdditionalStats": [], "AdditionalStatsValues": []}]}


def test_the_interval_comes_from_the_client_and_a_level_that_changes_it_is_refused():
    assert repeats.project(tables()) == {"OrbOfStormsPlayer": BOUND["fire"]}
    for bad in (tables(level_stats=[1]), tables(values=(4000, 12000, 0)), {**tables(), "GrantedEffects": []}):
        with pytest.raises(ValueError):
            repeats.project(bad)
    snap = {"schema": repeats.SCHEMA, "skills": BOUND}
    assert repeats.load(snap, content_hash(snap)) == BOUND
    with pytest.raises(ValueError):
        repeats.load(snap, "0" * 64)


def test_a_conversion_per_level_counts_the_level_of_the_character():
    from pob2opt.combat import damage_replay

    rows = [("mod", "stat", "GAIN", 1, ("per Level", "while on Low Life")), ("mod", "other", "INC", 1, ("per Power Charge",))]
    assert damage_replay.counted(rows, {"per Power Charge": 3}, 90) == (("per Level", 90), ("per Power Charge", 3))


def test_a_blast_that_is_not_counted_is_a_gap_that_errs_low():
    from pob2opt.evaluation import blast_score

    alone = refusals.with_open(None, blast_score.IMPACT)
    assert alone["kind"] == refusals.NOT_COVERED and alone["hits_err"] == "low" and not alone["missing"][0].startswith(refusals.NOT_COVERED)
    high = {"kind": refusals.NOT_COVERED, "missing": ["it needs a corpse"], "hits_err": "high"}
    both = refusals.with_open(high, blast_score.REPEATS)
    assert both["hits_err"] == "unknown" and both["missing"][0] == "it needs a corpse" and len(both["missing"]) == 2
    assert refusals.with_open(high, None) is high


@pytest.mark.parametrize("kind, scored", [("Triggered", True), ("Herald", True), ("Spell", False)])
def test_a_triggered_skill_with_a_weapon_requirement_is_judged_by_its_trigger(kind, scored):
    """The open skills rules ask when a later stat set hits; for a skill an event releases the triggered score has the answer."""
    s = opens.opened(tags=(kind,))
    s.open_skills.keep_default = True
    replay = s.replay
    replay._reqs = {k: {**v, "requirement_id": opens.MARTIAL} for k, v in replay._reqs.items()}
    req = replace(cs.HitRequest(0, "fire", 1, "target", part=2), triggered_us=1000)
    if scored:
        replay._settle(s.open_skills, req)
    else:
        with pytest.raises(ValueError, match="when stat set 2 hits"):
            replay._settle(s.open_skills, req)
    with pytest.raises(ValueError, match="when stat set 2 hits"):  # used by the player
        replay._settle(s.open_skills, replace(req, triggered_us=None))
