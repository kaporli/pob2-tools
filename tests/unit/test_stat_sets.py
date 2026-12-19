import sys
from decimal import Decimal
from pathlib import Path

import pytest

from pob2opt.catalog.damage_levels import project_levels
from pob2opt.catalog.stat_sets import project_parts
from pob2opt.combat.damage_replay import DamageReplay, HitRequest
from damage_fixtures import go, make, part, sets

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from compare_typed_exports import set_multipliers  # noqa: E402


def hit(n):
    return HitRequest(0, "fire", 1, "t", part=n)


def damage(args, n, weapon="bow1"):
    out = go(args, weapon, [hit(n)])
    assert out.status == "modeled", out.gaps
    return out.hits[0]


def refused(args, n, reason, weapon="bow1"):
    out = go(args, weapon, [hit(n)])
    assert out.status == "unsupported" and out.result is None and out.hits == ()
    assert reason in out.gaps[0]


ATTACK = dict(attack=True)


def test_single_set_skill_unchanged():
    out = go(sets(**ATTACK), "bow1", [hit(1)])
    assert out.rule == "typed-hit/2" and out.hits[0].part == 1
    assert out.hits[0].damage == 22  # mean 15 * 1.5
    assert go(sets(**ATTACK), "bow1", [HitRequest(0, "fire", 1, "t")]).hits == out.hits


def test_primary_part_of_multi_set_skill():
    args = sets(part(2), part(3, multiplier_bp=20000), **ATTACK)
    h = damage(args, 1)
    assert (h.part, h.stat_level_row, h.damage) == (1, 9, 22)
    assert (h.low_bp, h.high_bp) == (150000, 300000)


@pytest.mark.parametrize("flag", [True, False])
def test_attack_part_uses_set_multiplier_whatever_the_flag(flag):
    args = sets(part(2, use_set_attack_multi=flag), part(3, multiplier_bp=20000), **ATTACK)
    h2, h3 = damage(args, 2), damage(args, 3)
    assert (h2.part, h2.stat_level_row, h2.damage) == (2, 12, 18)  # mean 15 * 1.2
    assert (h3.stat_level_row, h3.damage) == (13, 30)  # mean 15 * 2.0


def test_spell_part_uses_merged_range():
    # base fire 10..20 plus set cold 4..8: means 15 + 6
    args = sets(part(2, multiplier_bp=10000, spell={"fire": [10, 20], "cold": [4, 8]}),
                spell={"fire": [10, 20]})
    assert damage(args, 2, None).damage == 21
    assert damage(args, 1, None).damage == 15


def test_spell_part_with_set_multiplier_refused():
    args = sets(part(2, spell={"fire": [10, 20]}), spell={"fire": [10, 20]})
    refused(args, 2, "unresolved spell multiplier", None)


def test_attack_part_with_damage_stats_refused():
    refused(sets(part(2, spell={"fire": [1, 2]}), **ATTACK), 2, "additional damage rules")


@pytest.mark.parametrize("status", ["no damage evidence", "invalid damage stats", "no stat level", "level list differs",
                                    "unlisted stat level", "unresolved primary level"])
def test_unusable_part_refused_with_its_status(status):
    args = sets(part(2, status=status, stat_level_row=None, multiplier_bp=None), **ATTACK)
    refused(args, 2, status)
    assert damage(args, 1).damage == 22


def test_unknown_part_refused():
    args = sets(part(2), **ATTACK)
    for n in (3, 0, -1):
        refused(args, n, "part")
    refused(sets(**ATTACK), 2, "unknown stat set part")
    refused(args, True, "invalid stat set part")


def test_ignored_damage_stat_refused_other_ignored_allowed():
    refused(sets(part(2, ignored=["spell_minimum_base_fire_damage"]), **ATTACK), 2, "ignores damage")
    assert damage(sets(part(2, ignored=["base_is_projectile"]), **ATTACK), 2).damage == 18


def test_stale_hash_and_bad_parts_raise():
    *rest, dmg, _ = sets(part(2), **ATTACK)
    with pytest.raises(ValueError):
        DamageReplay(*rest, dmg, "0" * 64)
    for mut in (lambda d: d["parts"].clear(), lambda d: d["parts"].append(part(3)),
                lambda d: d["parts"].append(part(2)), lambda d: d["parts"][0].update(status="maybe"),
                lambda d: d["parts"][0].update(multiplier_bp=True),
                lambda d: d["parts"][0].update(use_set_attack_multi=1)):
        with pytest.raises(ValueError):
            DamageReplay(*sets(part(2), mut=mut, **ATTACK))


def test_typed_one_still_refuses_part_two_and_multi_set_levels():
    def old(d):
        d.update(schema="catalog.typed_damage/1", supports=[], implicits=[], offsets=[
            {"effect_id": "fire", "level": 1, "level_row": 7, "offset_ms": 0, "prohibited": False}])
    args = make(mut=old)
    assert go(args).hits[0].damage == 22
    refused(args, 2, "typed_damage/2")
    refused(make(mut=lambda d: (old(d), d["levels"][0].update(additional_sets=1))), 1, "ownership rules")


def test_base_damage_refuses_part_two():
    refused(make(), 2, "typed_damage/2")
    assert go(make(), "bow1", [hit(1)]).rule == "primary-base-hit/1"


# project_parts on synthetic client rows

def tables(effect_rows=(0, 1)):
    stats = [{"Id": i} for i in ("spell_minimum_base_fire_damage", "spell_maximum_base_fire_damage",
                                 "spell_minimum_base_cold_damage", "spell_maximum_base_cold_damage", "other")]

    def row(s, bm, f, v):
        return {"StatSet": s, "GemLevel": 5, "GrantedEffects": list(effect_rows), "BaseMultiplier": bm,
                "FloatStats": f, "BaseResolvedValues": v}
    return {
        "Stats": stats,
        "GrantedEffects": [{"Id": "Other", "StatSet": 0, "AdditionalStatSets": []},
                           {"Id": "Fireball", "StatSet": 1, "AdditionalStatSets": [2, 3, 4]}],
        "GrantedEffectLabels": [{"Id": "l0", "Text": "Second"}],
        "GrantedEffectStatSets": [
            {"Id": "Other"}, {"Id": "Main"},
            {"Id": "Two", "Label": 0, "UseSetAttackMulti": False, "IgnoredStats": [4]},
            {"Id": "Three", "Label": None, "UseSetAttackMulti": True, "IgnoredStats": []},
            {"Id": "Four", "Label": None, "UseSetAttackMulti": True, "IgnoredStats": []}],
        "GrantedEffectStatSetsPerLevel": [
            row(1, -2500, [0, 1], [10, 20]), row(2, 5000, [2, 3], [4, 8]),
            row(3, 0, [], []), row(4, 300, [0, 1], [1, 2])],
    }


def parts(t):
    costs = [{"effect_id": "Fireball", "effect_row": 1, "level_row": 9, "level": 5, "cost": 1}]
    return project_parts(t, project_levels(t, costs, [{"effect_id": "Fireball", "effect_row": 1}]))


def test_project_parts_rows():
    two, three, four = parts(tables())
    assert two == {"effect_id": "Fireball", "level": 5, "part": 2, "set_row": 2, "set_id": "Two", "label": "Second",
                   "use_set_attack_multi": False, "ignored": ["other"], "stat_level_row": 1,
                   "multiplier_bp": 15000, "spell": {"fire": [10, 20], "cold": [4, 8]}, "status": "ok"}
    assert (three["part"], three["status"], three["label"], three["multiplier_bp"]) == (
        3, "no damage evidence", None, 10000)
    # fire damage on both the base and the set
    assert (four["status"], four["spell"], four["multiplier_bp"]) == ("invalid damage stats", {}, None)


def test_project_parts_unresolved_levels():
    t = tables()
    t["GrantedEffectStatSetsPerLevel"] = t["GrantedEffectStatSetsPerLevel"][:1]
    assert [p["status"] for p in parts(t)] == ["no stat level"] * 3
    t = tables()
    t["GrantedEffectStatSetsPerLevel"][1]["GrantedEffects"] = [0]
    assert parts(t)[0]["status"] == "unlisted stat level"


def test_project_parts_skips_single_set_levels_and_rejects_bad_flag():
    t = tables()
    t["GrantedEffects"][1]["AdditionalStatSets"] = []
    assert parts(t) == []
    t = tables()
    t["GrantedEffectStatSets"][2]["UseSetAttackMulti"] = 1
    with pytest.raises(ValueError):
        parts(t)


LUA = """\tname = "X",
\tlevels = {
\t\t[1] = { baseMultiplier = 9, levelRequirement = 0, },
\t},
\tstatSets = {
\t\t[1] = {
\t\t\tlabel = "A",
\t\t\tlevels = {
\t\t\t\t[1] = { baseMultiplier = 1.5, actorLevel = 1, },
\t\t\t},
\t\t},
\t\t[2] = {
\t\t\tlabel = "B",
\t\t\tbaseFlags = {
\t\t\t},
\t\t\tlevels = {
\t\t\t\t[1] = { 3, 4, baseMultiplier = 1.25, statInterpolation = { 1, }, actorLevel = 1, },
\t\t\t\t[2] = { actorLevel = 3.4, },
\t\t\t},
\t\t},
\t}
"""


def test_set_multiplier_parser():
    assert set_multipliers(LUA) == {1: {1: Decimal("1.5")}, 2: {1: Decimal("1.25"), 2: None}}
    assert set_multipliers("\tname = 'none',\n") == {}


def test_audit_helpers_recompute_from_raw_rows():
    from check_stat_sets import expected_base, expected_range, level_index, raw_rows
    t = tables()
    t["GrantedEffectStatSetsPerLevel"][0]["GemLevel"] = 5
    index = level_index(t)
    assert [r["StatSet"] for r in raw_rows(t, index, 1, 5, 1)] == [1]
    rows = raw_rows(t, index, 1, 5, 2)
    assert [r["StatSet"] for r in rows] == [1, 2]
    # base fire 10..20 and set cold 4..8, multiplier 10000 + 5000
    assert expected_base(t, rows) == (14, 28, 15000)
    assert expected_range(t, rows, None) == (14 * 15000, 28 * 15000)
    assert expected_range(t, rows, (10, 20)) == (10 * 15000, 20 * 15000)
    assert expected_base(t, raw_rows(t, index, 1, 5, 1)) == (10, 20, 7500)
    with pytest.raises(KeyError):
        raw_rows(t, index, 1, 6, 1)


def lua_sets(*labels):
    body = "".join(f'\t\t[{i}] = {{\n\t\t\tlabel = "{t}",\n\t\t\tlevels = {{\n'
                   f'\t\t\t\t[1] = {{ baseMultiplier = {1 + i / 10}, actorLevel = 1, }},\n\t\t\t}},\n\t\t}},\n'
                   for i, t in enumerate(labels, 1))
    return "\tstatSets = {\n" + body + "\t}\n"


def compared(block, rows):
    from compare_typed_exports import _sets
    out = {"sets": {"comparable": 0, "missing": 0, "ambiguous": 0, "mismatched": 0}}
    _sets({"act_str": {("skills", "x"): [block]}, "act_int": {}, "act_dex": {}}, rows, out)
    return out["sets"]


def prow(part, label, bp, status="ok"):
    return {"effect_id": "x", "level": 1, "part": part, "label": label, "multiplier_bp": bp, "status": status}


def test_set_parity_matches_by_label_not_index():
    from compare_typed_exports import set_labels
    block = lua_sets("Strikes", "Drill", "Waves")
    assert set_labels(block) == {1: "Strikes", 2: "Drill", 3: "Waves"}
    # client part 4 is Drill; PoB lists it at index 2 (baseMultiplier 1.2)
    c = compared(block, [prow(4, "Drill", 12000), prow(5, "Waves", 13000), prow(6, "Gone", 10000)])
    assert (c["comparable"], c["mismatched"], c["missing"]) == (2, 0, 1)
    assert compared(block, [prow(4, "Drill", 13000)])["mismatched"] == 1


def test_set_parity_skips_unresolved_and_ambiguous_labels():
    block = lua_sets("Hidden", "Drill", "Drill")
    c = compared(block, [prow(2, "Hidden", 10000), prow(3, "Drill", 12000),
                         prow(4, "Waves", 10000, "no damage evidence"), prow(5, None, 10000)])
    assert (c["comparable"], c["mismatched"], c["ambiguous"], c["unresolved"]) == (0, 0, 3, 1)
    # one PoB label, two client parts with it
    c = compared(lua_sets("Drill"), [prow(2, "Drill", 11000), prow(3, "Drill", 11000)])
    assert (c["comparable"], c["ambiguous"]) == (0, 2)


def test_project_parts_level_list_differs():
    # Set 2 has an extra gem level the primary lacks; PoB pairs rows by position.
    t = tables()
    t["GrantedEffectStatSetsPerLevel"].append({**t["GrantedEffectStatSetsPerLevel"][1], "GemLevel": 6})
    assert parts(t)[0]["status"] == "level list differs"
