"""What the standard mode changes in the coverage map (`scripts/standard_units.py`, #388). Synthetic units."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pob2-optimizer")]
import standard_units as su  # noqa: E402

from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import modes  # noqa: E402

OPEN = "only with open_skills on"
MANA = "Mana is scored only in an opt-in model"
ON = frozenset({"open_skills", "mana", "hit_rules"})


def unit(reason=OPEN, category="skills", entity="Boom", stat="s", status="partial", reader="skill geometry"):
    return {"category": category, "entity": entity, "stat": stat, "status": status, "reader": reader, "reason": reason}


def run(u, stats=(), skills=None, gaps=None, on=ON):
    out = su.apply([u], {"stats": stats, "skills": skills or {}, "gap": gaps or {}}, on)
    return u["status"], len(out["up"]), len(out["down"])


def test_a_second_option_is_no_ground_once_the_mode_has_it_and_the_score_moved():
    assert run(unit(), skills={"Boom": ["s"]}) == ("modeled", 1, 0)
    assert run(unit(MANA, "mods", "Ring"), stats={"s": 1}) == ("modeled", 1, 0)


@pytest.mark.parametrize("skills, stats", [({}, ()), ({"Boom": ["other"]}, ()), ({"Other": ["s"]}, ()), ({}, {"s": 1})])
def test_a_stat_that_was_not_seen_to_move_this_skill_stays_partial(skills, stats):
    assert run(unit(), stats, skills) == ("partial", 0, 0)


def test_an_option_outside_the_mode_stays_a_ground():
    assert run(unit(), skills={"Boom": ["s"]}, on=ON - {"open_skills"}) == ("partial", 0, 0)


@pytest.mark.parametrize("reason", ["scored for 2 of 3 skills, one of them " + OPEN, OPEN + "; a missing rule", MANA + "; scored for 1 of 2"])
def test_a_reason_that_names_anything_else_stays_partial(reason):
    assert run(unit(reason), stats={"s": 1}, skills={"Boom": ["s"]}) == ("partial", 0, 0)


@pytest.mark.parametrize("status", ["missing", "conditional", "neutral", "ignored", "gate"])
def test_only_partial_units_move_up(status):
    assert run(unit(status=status), skills={"Boom": ["s"]}) == (status, 0, 0)


def test_a_movement_stat_becomes_declared():
    u = unit(reader="movement model (opt-in, score_movement)")
    assert run(u, skills={"Boom": ["s"]}) == ("modeled_declared", 1, 0) and u["reason"] == su.MOVE_WHILE


def test_a_skill_with_a_gap_is_not_covered_and_does_not_move_up():
    gaps = {"Boom": {"1": ["a", "b"], "2": ["b"]}}
    for status in ("modeled", "modeled_declared"):
        u = unit("", status=status)
        assert run(u, gaps=gaps) == ("partial", 0, 1) and u["reason"].endswith("(a; b)")
    assert run(unit(), skills={"Boom": ["s"]}, gaps=gaps) == ("partial", 0, 0)
    assert run(unit(status="missing"), gaps=gaps) == ("missing", 0, 0)
    assert run(unit("", "mods", status="modeled"), gaps=gaps) == ("modeled", 0, 0)  # only a skill has the gap


def test_the_record_is_of_the_present_mode():
    """After a new pin or option, run scripts/check_second_options.py with --json again (under a minute): the map must not rest on an older measurement."""
    record = su.read()
    assert record["mode"] == modes.MODE and record["pins"] == content_hash(modes.HASHES)
    census = json.loads((ROOT / "docs/evidence/OPEN-SKILLS/census.json").read_text(encoding="utf-8"))
    assert set(census["summary"]["refused_only_when_opened"]) <= set(record["gap"]) and not set(record["gap"]) & set(record["skills"])


def test_every_ground_names_options_of_the_mode():
    for _, needs, status, _ in su.GROUNDS:
        assert set(needs) <= su.options() and status in ("modeled", "modeled_declared")
