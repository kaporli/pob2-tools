"""Support catalog v4 (opt-in): usage conditions, distance ramps, cost multipliers, and declared conditions of reference rows."""
from fractions import Fraction

import pytest

from pob2opt.catalog.hit_supports import GATE, gate_wording, project_supports, ramp_of, ramp_value, v3_rows
from pob2opt.combat import modifiers
from test_hit_supports_v3 import _client, _tables

GATE_TEXT = "Supported Skills become usable after you have moved {0} metres\\nSupported Skills become unusable again after use"
RAMP_STAT = "support_close_combat_attack_damage_+%_final_from_distance"
RAMP_TEXT = ("Supported Skills deal {0}% more [Attack] Damage to \\nenemies within 1 metre of you, scaling down to\\n"
             "no bonus at 3.5 metres or further")
SPEED_STAT = "support_mobile_assault_skill_speed_+%_final"


def _merge(*clients):
    return {"stats": {k: v for c in clients for k, v in c["stats"].items()},
            "text": {k: v for c in clients for k, v in c["text"].items()}}


def _hit_and_run(distance=100):
    t = _tables([("SupportHitAndRunPlayer", [(SPEED_STAT, 40), (GATE, distance)])])
    t["ActiveSkillType"].append({"Id": "HasUsageCondition"})
    t["GrantedEffects"][0]["AddedActiveSkillTypes"] = [1]
    client = _merge(_client(SPEED_STAT, "Supported Skills have {0}% more Skill Speed"), _client(GATE, GATE_TEXT))
    return t, client


def _close_combat(cost=120, reservation=100):
    t = _tables([("SupportCloseCombatPlayerTwo", [(RAMP_STAT, 30)])])
    t["GrantedEffectsPerLevel"][0].update(CostMultiplier=cost, ReservationMultiplier=reservation)
    return t, _client(RAMP_STAT, RAMP_TEXT)


def test_gate_wording_from_client_text():
    c = _client(GATE, GATE_TEXT)
    assert gate_wording(100, c) == "after you have moved 10 metres"
    assert gate_wording(105, c) == "after you have moved 10.5 metres"
    assert gate_wording(0, c) is None
    assert gate_wording(100, _client(GATE, "Supported Skills are unusable")) is None


def test_hit_and_run_refused_in_v3_admitted_in_v4_with_declared_condition():
    t, client = _hit_and_run()
    assert project_supports(t, "v3", client) == []
    (entry,) = project_supports(t, "v4", client)
    assert entry["gates"] == [GATE] and entry["cost_pct"] == 100
    (mod,) = entry["mods"]
    assert (mod["name"], mod["kind"], mod["value"], mod["requires"]) == ("Speed", "MORE", 40, ["after you have moved 10 metres"])


def test_usage_marker_needs_the_gate():
    t, client = _hit_and_run()
    t["GrantedEffectStatSets"][0]["ConstantStats"] = [0]
    t["GrantedEffectStatSets"][0]["ConstantStatsValues"] = [40]
    assert project_supports(t, "v4", client) == []


def test_speed_more_applies_only_when_declared():
    t, client = _hit_and_run()
    (entry,) = project_supports(t, "v4", client)
    rows = v3_rows(("SupportHitAndRunPlayer", 1), entry)
    b = modifiers.bucket(rows, {"Attack", "Hit"}, True, support_more=True)
    assert b.speed_more == [] and b.speed_factor_pct() == 100
    assert b.unapplied[0][4] == "requires after you have moved 10 metres"
    b = modifiers.bucket(rows, {"Attack", "Hit"}, True, conditions=frozenset({"after you have moved 10 metres"}),
                         support_more=True)
    assert b.speed_more == [40] and b.speed_factor_pct() == 140
    # Without the opt-in the MORE Speed row stays listed and unapplied, as before.
    b = modifiers.bucket(rows, {"Attack", "Hit"}, True, conditions=frozenset({"after you have moved 10 metres"}))
    assert b.speed_more == [] and b.unapplied[0][4] == "MORE Speed not modeled"


def test_speed_factor_rounds_the_product_to_a_whole_percent():
    b = modifiers.Bucket(speed_inc=3, speed_more=[40])
    assert b.speed_factor_pct() == 144  # 1.03 * 1.4 = 1.442
    assert modifiers.Bucket(speed_inc=0, speed_more=[40]).speed_factor_pct() == 140
    assert modifiers.Bucket(speed_inc=10).speed_factor_pct() == 110


def test_ramp_read_from_text():
    assert ramp_of(RAMP_STAT, _client(RAMP_STAT, RAMP_TEXT)) == ("Attack", 10, 35)
    assert ramp_of(RAMP_STAT, _client(RAMP_STAT, "Supported Skills deal {0}% more [Attack] Damage")) is None


@pytest.mark.parametrize("d, want", [(0, 30), (10, 30), (15, 24), (20, 18), (25, 12), (12, 28), (34, 1), (35, 0), (50, 0)])
def test_ramp_value(d, want):
    assert ramp_value(30, 10, 35, d) == want


def test_close_combat_refused_in_v3_admitted_in_v4():
    t, client = _close_combat()
    assert project_supports(t, "v3", client) == []
    (entry,) = project_supports(t, "v4", client)
    assert entry["cost_pct"] == 120
    (mod,) = entry["mods"]
    assert mod["ramp"] == {"near_dm": 10, "far_dm": 35} and mod["tags"] == ["Attack"] and mod["requires"] == []


def test_reservation_multiplier_stays_refused():
    t, client = _close_combat(cost=120, reservation=120)
    assert project_supports(t, "v4", client) == []


def test_ramp_row_needs_a_declared_distance():
    t, client = _close_combat()
    (entry,) = project_supports(t, "v4", client)
    key = ("SupportCloseCombatPlayerTwo", 1)
    b = modifiers.bucket(v3_rows(key, entry), {"Attack", "Hit"}, True)
    assert b.more == [] and b.unapplied[0][4] == "distance not declared"
    for dm, want in ((20, 18), (10, 30), (40, 0)):
        b = modifiers.bucket(v3_rows(key, entry, distance_dm=dm), {"Attack", "Hit"}, True)
        assert b.more == [(want, None)]
    # A spell is out of the Attack scope.
    b = modifiers.bucket(v3_rows(key, entry, distance_dm=20), {"Spell", "Hit"}, False)
    assert b.more == []


# The conditional rows of the P09 reference candidate (#305), as the client words them. Each applies when the caller declares
# its wording and not otherwise.
REFERENCE_ROWS = (
    ("passive:28835", "Damage", "INC", 12, "while affected by a Herald", ()),
    ("passive:56847", "Damage", "INC", 12, "while affected by a Herald", ()),
    ("passive:28044", "LightningDamage", "INC", 40, "while affected by Herald of Thunder", ()),
    ("passive:28044", "ColdDamage", "INC", 40, "while affected by Herald of Ice", ()),
    ("passive:28044", "FireDamage", "INC", 40, "while affected by Herald of Ash", ()),
    ("passive:56453", "Damage", "INC", 40, "while on Full Life", ("Attack",)),
    ("passive:3336", "CritMultiplier", "INC", 20, "if you've consumed a Power Charge in the past 8 seconds", ()),
    ("passive:30615", "CritMultiplier", "INC", 20, "if you've consumed a Power Charge in the past 8 seconds", ()),
    ("passive:36231", "CritMultiplier", "INC", 20, "if you've consumed a Power Charge in the past 8 seconds", ()),
    ("passive:17548", "CritMultiplier", "INC", 40, "if you haven't dealt a Critical Hit Recently", ()),
)


def _reference_rows():
    return [{"source": s, "stat": "x", "name": n, "kind": k, "value": v, "requires": (w,), "tags_required": tags,
             "keywords_required": (), "damage_types": None} for s, n, k, v, w, tags in REFERENCE_ROWS]


@pytest.mark.parametrize("source, name, kind, value, wording, tags", REFERENCE_ROWS)
def test_reference_condition_rows_apply_when_declared(source, name, kind, value, wording, tags):
    rows = [r for r in _reference_rows() if r["source"] == source and r["name"] == name]
    assert modifiers.bucket(rows, {"Attack", "Hit"}, True).applied == []
    b = modifiers.bucket(rows, {"Attack", "Hit"}, True, conditions=frozenset({wording}))
    assert [(a[0], a[1], a[3]) for a in b.applied] == [(source, name, value)]
    assert b.enabled[0][4] == (wording,)
    # Another condition does not enable it.
    assert modifiers.bucket(rows, {"Attack", "Hit"}, True, conditions=frozenset({"while on Low Life"})).applied == []


def _row(source, name, kind, value):
    return {"source": source, "stat": "x", "name": name, "kind": kind, "value": value, "requires": (), "tags_required": (),
            "keywords_required": (), "damage_types": None}


def test_support_more_accuracy_applies_in_v4_only_for_attacks():
    rows = [_row("support:SupportHeightenedAccuracyPlayer", "Accuracy", "MORE", 50)]
    assert modifiers.bucket(rows, {"Attack", "Hit"}, True, support_more=True).acc_more == [50]
    assert modifiers.bucket(rows, {"Attack", "Hit"}, True).acc_more == []
    b = modifiers.bucket(rows, {"Spell", "Hit"}, False, support_more=True)
    assert b.acc_more == [] and b.unapplied[0][4] == "spell hits cannot miss"
    other = [_row("passive:1", "Accuracy", "MORE", 50)]
    assert modifiers.bucket(other, {"Attack", "Hit"}, True, support_more=True).acc_more == []


def test_penetration_only_support_is_not_modeled_in_v4():
    t = _tables([("SupportElementalPenetrationPlayer", [("base_penetrate_elemental_resistances_%", 20)])])
    assert len(project_supports(t, "v3")) == 1
    assert project_supports(t, "v4") == []
