"""Helpers of scripts/check_conditions.py (the parity run itself needs the client and is not part of the offline suite)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_conditions as cc  # noqa: E402
import check_typed_v4 as v4  # noqa: E402


def test_line_values_follow_the_template_ranges():
    assert cc.line_values("(4-7) to (9-12) Added Cold Damage per Frenzy Charge", "4 to 10 Added Cold Damage per Frenzy Charge") \
        == [4.0, 10.0]
    assert cc.line_values("(1.3-1.6)% increased Thing", "1.45% increased Thing") == [1.45]
    assert cc.line_values("+(-10--5)% to Fire Resistance", "+-8% to Fire Resistance") == [-8.0]
    assert cc.line_values("(4-7)% increased Damage", "5% reduced Damage") is None


def scenario(requires, inverted=False):
    return {"requires": requires, "condition_inverted": inverted, "pob_config_vars": ["conditionX"],
            "config_on": {"conditionX": True}}


def cmap(*requires, inverted=False):
    return {r: {"inverted": inverted, "pob_vars": ["conditionX"], "on": {"conditionX": True}} for r in requires}


def test_engine_conditions_hold_where_the_game_condition_holds():
    got = cc.engine_conditions(scenario(["while Ignited"]), cmap("while Ignited"))
    assert got == {"off": (frozenset(), {}), "on": (frozenset({"while Ignited"}), {})}
    # a negated game condition holds while PoB's config is off
    neg = "if you haven't been Stunned Recently"
    got = cc.engine_conditions(scenario([neg], True), cmap(neg, inverted=True))
    assert got == {"off": (frozenset({neg}), {}), "on": (frozenset(), {})}
    # the dataset joins the entries of one requires tuple with " ; "
    got = cc.engine_conditions(scenario(["against Enemies that are ; on Low Life"]),
                               cmap("against Enemies that are ; on Low Life"))
    assert got["on"] == (frozenset({"against Enemies that are", "on Low Life"}), {})
    # a counted wording goes to the counts, with PoB's maximum charges
    got = cc.engine_conditions(scenario(["per Frenzy Charge"]), cmap("per Frenzy Charge"))
    assert got["on"] == (frozenset(), {"per Frenzy Charge": cc.COUNT})


def test_engine_conditions_refuse_a_disagreeing_map():
    with pytest.raises(v4.Unmapped):
        cc.engine_conditions(scenario(["while Ignited"], True), cmap("while Ignited"))
    with pytest.raises(v4.Unmapped):
        cc.engine_conditions(scenario(["while Ignited"]), {"while Ignited": {"inverted": False, "pob_vars": ["other"],
                                                                             "on": {"conditionX": True}}})


def test_counted_conditions_are_recognised():
    row = lambda *r: {"requires": r}
    assert cc.scaled(row("per Frenzy Charge")) and cc.scaled(row("for each of your empty Charm slots"))
    assert cc.scaled(row("for Every 2 Rage")) and not cc.scaled(row("while Ignited", "against Blinded Enemies"))
