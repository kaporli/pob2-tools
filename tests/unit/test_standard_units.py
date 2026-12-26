"""What the standard mode changes in the coverage map (`scripts/standard_units.py`, #388). Synthetic units."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pob2-optimizer"), str(Path(__file__).parent)]
import coverage_map as cm  # noqa: E402
import standard_units as su  # noqa: E402

from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import modes  # noqa: E402

OPEN = "only with open_skills on"
MANA = "Mana is scored only in an opt-in model"
ON = frozenset({"open_skills", "mana", "hit_rules"})
SECOND, THIRD = su.RADII


def unit(reason=OPEN, category="skills", entity="Boom", stat="s", status="partial", reader="skill geometry"):
    return {"category": category, "entity": entity, "stat": stat, "status": status, "reader": reader, "reason": reason}


def record(**kw):
    return {"stats": {}, "skills": {}, "gap": {}, "refused": {}, "part": {}, "radii": {}, "dots": [], "also": [], **kw}


def run(u, on=ON, known=("Boom",), **kw):
    out = su.apply([u], record(**kw), on, set(known))
    assert sum(map(len, out.values())) <= 1
    return u["status"], next((k for k, v in out.items() if v), None)


def test_a_second_option_is_no_ground_once_the_mode_has_it_and_the_score_moved():
    assert run(unit(), skills={"Boom": ["s"]}) == ("modeled", "up")
    assert run(unit(MANA, "mods", "Ring"), stats={"s": 1}) == ("modeled", "up")


@pytest.mark.parametrize("skills, stats", [({}, {}), ({"Boom": ["other"]}, {}), ({"Other": ["s"]}, {}), ({}, {"s": 1})])
def test_a_stat_that_was_not_seen_to_move_this_skill_stays_partial(skills, stats):
    u = unit()
    assert run(u, stats=stats, skills=skills) == ("partial", None) and u["reason"] == su.NO_MOVE


def test_an_option_outside_the_mode_stays_a_ground():
    assert run(unit(), skills={"Boom": ["s"]}, on=ON - {"open_skills"}) == ("partial", None)


@pytest.mark.parametrize("reason", ["scored for 2 of 3 skills, one of them " + OPEN, OPEN + "; a missing rule", MANA + "; scored for 1 of 2"])
def test_a_reason_that_names_anything_else_stays_partial(reason):
    assert run(unit(reason), stats={"s": 1}, skills={"Boom": ["s"]}) == ("partial", None)


@pytest.mark.parametrize("status", ["missing", "conditional", "neutral", "ignored", "gate"])
def test_only_partial_units_move_up(status):
    assert run(unit(status=status), skills={"Boom": ["s"]}) == (status, None)


def test_a_movement_stat_becomes_declared():
    u = unit(reader="movement model (opt-in, score_movement)")
    assert run(u, skills={"Boom": ["s"]}) == ("modeled_declared", "up") and u["reason"] == su.MOVE_WHILE


# every whole reason a unit may have, and the status it gets: an entry that goes, or a wording that changes, fails here
REASONS = {
    "the shot also needs the links2 snapshots": "modeled",
    OPEN: "modeled",
    "read only when the main skill freezes or electrocutes the target (it needs the elemental ailments snapshot)": "modeled",
    "needs the elemental ailment snapshot or a declared rate of the ailment": "modeled",
    MANA: "modeled",
    "changes maximum Mana only, which is scored only in the opt-in mana model": "modeled",
    "a condition is derived only with the opt-in mana model (ClientScorer(mana=True)): full Mana": "modeled",
    "both lines are read only with the opt-in defence stats, together": "modeled",
    "read for damage over time, and only with defence_stats=True": "modeled",
    "read; needs a hit that can be blocked: a source in the enemy profile, or score_block with this model on (a second opt-in)": "modeled",
    "read by the block score for the scored part; the default scores 13 of 33 gem skill parts that have it and refuses the rest": "modeled"}


@pytest.mark.parametrize("reason", REASONS)
def test_each_ground_holds_for_its_reason_in_the_mode(reason):
    assert run(unit(reason, "mods", "Ring"), on=su.options(), stats={"s": 1}) == (REASONS[reason], "up")


def test_each_ground_has_one_reason_and_names_options_of_the_mode():
    assert [sum(bool(text.fullmatch(r)) for r in REASONS) for text, *_ in su.GROUNDS] == [1] * len(REASONS)
    for _, needs, status, _ in su.GROUNDS:
        assert set(needs) <= su.options() and status in su.COUNTED


def test_a_skill_with_a_gap_on_every_set_is_not_covered_and_does_not_move_up():
    gap = {"Boom": ["a", "b"]}
    for status in su.COUNTED:
        for reader in ("skill geometry", "held buffs model"):
            u = unit("", status=status, reader=reader)
            assert run(u, gap=gap) == ("partial", "down") and u["reason"].endswith("(a; b)")
    for reason, left in ((OPEN, su.GAP.format("a; b")), ("a missing rule", "a missing rule")):  # an option of the mode is no longer the reason, anything else is
        u = unit(reason)
        assert run(u, skills={"Boom": ["s"]}, gap=gap) == ("partial", None) and u["reason"] == left
    assert run(unit(status="missing"), gap=gap) == ("missing", None)
    assert run(unit("", "mods", status="modeled"), gap=gap) == ("modeled", None)  # only a skill has the gap


def test_a_refused_skill_loses_what_only_its_hit_reads():
    no = {"why": ["Boom"]}
    u = unit("", status="modeled")
    assert run(u, refused=no) == ("partial", "down") and u["reason"] == su.REFUSED.format("why")
    assert run(unit(), refused=no, skills={"Boom": ["s"]}) == ("partial", None)
    assert run(unit("", status="modeled_declared", reader="kind of the hit"), refused=no) == ("partial", "down")
    for reader in ("held buffs model", "curse model", "triggered skill model (opt-in, score_triggered): skill geometry", su.DOT + ": " + su.AURA):
        assert run(unit("", status="modeled", reader=reader), refused=no) == ("modeled", None)


def test_the_own_damage_over_time_of_a_refused_skill_counts_when_the_caller_lists_it():
    no, dot = {"why": ["Boom"]}, {"status": "modeled_declared", "reader": su.DOT + " (opt-in, score_dot)"}
    assert run(unit("", **dot), refused=no, dots=["Boom"]) == ("modeled_declared", None)
    assert run(unit("", **dot), refused=no) == ("partial", "down")
    assert run(unit("", **{**dot, "status": "modeled"}), refused=no, dots=["Boom"]) == ("partial", "down")


def test_a_gap_on_one_stat_set_brings_down_the_stats_of_that_set_only():
    part = {"Boom": {"why": ["stat set 2: x"], "stats": ["s"]}}
    u = unit("", status="modeled")
    assert run(u, part=part) == ("partial", "down") and "stat set 2: x" in u["reason"]
    assert run(unit("", status="modeled", stat="other"), part=part) == ("modeled", None)
    assert run(unit(), part=part, skills={"Boom": ["s"]}) == ("partial", None)
    assert run(unit("", status="modeled", reader="curse model"), part=part) == ("modeled", None)


def test_a_skill_the_bench_never_scored_is_not_covered():
    u = unit("", status="modeled")
    assert run(u, known=()) == ("partial", "down") and su.UNTRIED in u["reason"]
    assert run(unit("", status="modeled", reader="curse model"), known=()) == ("modeled", None)


@pytest.mark.parametrize("how, got", [("undeclared", ("modeled", None)), ("declared", ("modeled_declared", "declared")), ("no move", ("partial", "down")),
                                      ("no scored build", ("partial", "down")), (None, ("partial", "down"))])
@pytest.mark.parametrize("stat", [SECOND, THIRD])
def test_a_second_or_third_radius_counts_where_it_moves_a_score(stat, how, got):
    assert run(unit("", status="modeled", stat=stat), radii={"Boom": {stat: how}} if how else {}) == got
    assert run(unit("", status="modeled", stat=stat, reader="curse model")) == ("modeled", None)  # the area of the curse, not of a hit


def test_the_length_of_a_cone_taken_for_a_circle_is_partial():
    from pob2opt.catalog.skill_geometry import RADIUS
    from pob2opt.combat import hit_kind
    skill = next(iter(hit_kind.CONES))[0]
    u = unit("", status="modeled", entity=skill, stat=RADIUS)
    assert run(u, known=(skill,)) == ("partial", "down") and u["reason"] == hit_kind.CONE
    assert run(unit("", status="modeled", stat=RADIUS)) == ("modeled", None)


def test_a_radius_that_goes_up_is_declared_too():
    assert run(unit(stat=SECOND), skills={"Boom": [SECOND]}, radii={"Boom": {SECOND: "declared"}}) == ("modeled_declared", "up")
    assert run(unit(stat=SECOND), skills={"Boom": [SECOND]}, radii={"Boom": {SECOND: "no move"}}) == ("partial", None)


def test_the_map_applies_the_rules(monkeypatch):
    """`coverage_map.analyse` has to call them: a skill of the record loses its units there."""
    from test_coverage_map import collection, find
    monkeypatch.setattr(su, "tried", lambda record: {"Fireball"})
    assert find(cm.analyse(collection()), "skills", "Fireball", "spell_minimum_base_fire_damage")["status"] == "modeled"
    real = su.read()
    monkeypatch.setattr(su, "read", lambda: {**real, "gap": {**real["gap"], "Fireball": ["a rule"]}})
    got = find(cm.analyse(collection()), "skills", "Fireball", "spell_minimum_base_fire_damage")
    assert got["status"] == "partial" and "(a rule)" in got["reason"]


def test_the_record_is_of_the_present_mode():
    """After a new pin or another option, run scripts/check_second_options.py with --json again: the map must not rest on an older measurement."""
    got = su.read()
    assert (got["mode"], got["pins"], got["options"]) == (modes.MODE, content_hash(modes.HASHES), content_hash(modes.OPTIONS))


def test_another_option_is_seen(monkeypatch):
    monkeypatch.setitem(modes.OPTIONS, next(iter(modes.OPTIONS)), "other")
    assert su.read()["options"] != content_hash(modes.OPTIONS)


@pytest.mark.parametrize("change", [lambda r: r["stats"].update(x=["mod", "m"]), lambda r: r["gap"].popitem(), lambda r: r["dots"].append("Boom"), lambda r: r.pop("digest")])
def test_a_record_that_was_edited_by_hand_is_refused(tmp_path, monkeypatch, change):
    got = su.read()
    change(got)
    (tmp_path / "units.json").write_text(json.dumps(got), encoding="utf-8")
    monkeypatch.setattr(su, "RECORD", tmp_path / "units.json")
    with pytest.raises(ValueError, match="run it again"):
        su.read()


def test_the_parts_of_the_record_do_not_overlap():
    got, census = su.read(), json.loads(su.CENSUS.read_text(encoding="utf-8"))
    refused = [s for skills in got["refused"].values() for s in skills]
    assert len(refused) == len(set(refused)) and not set(refused) & set(got["gap"]) and not set(got["part"]) & {*refused, *got["gap"]}
    assert set(census["summary"]["refused_only_when_opened"]) - set(got["gap"]) == {"OrbOfStormsPlayer"}  # `combat.repeats` settles its hits
    texts = [*got["refused"], *(w for x in got["part"].values() for w in x["why"])]
    assert not [w for w in texts if re.search(r"item requirements|it needs two weapons|incompatible weapon class|missing weapon", w)]  # the bench's own refusals
    # only a skill that needs two weapons is refused for them
    assert {s for w, skills in got["refused"].items() if "its hits with two weapons" in w for s in skills} == {"GladiatorsProwessPlayer"}
    assert not [m for m in got["no_move"] if m.split(":")[0] in refused and m.split(":")[0].endswith("AmmoPlayer")]  # a refused shot measures nothing
