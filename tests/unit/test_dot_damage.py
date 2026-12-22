"""Conditional damage rows of the hit model in skill damage over time (#315)."""
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_client_score import bare, build  # noqa: E402
from test_dot_rules import scorer  # noqa: E402

from pob2opt.catalog import dot_rules as cat  # noqa: E402
from pob2opt.combat import dot_damage as dd, dot_rules as dr, modifiers  # noqa: E402

SPELL_DOT = {"base_chaos_damage_to_deal_per_minute": 60000, cat.SPELL_FLAG: 1}


def row(stat, value=10, name="Damage", kind="INC", requires=(), tags=(), keywords=(), **kw):
    return {"source": "amulet", "stat": stat, "name": name, "kind": kind, "value": value, "damage_types": None, "tags_required": tags,
            "keywords_required": keywords, "requires": requires, **kw}


def held(rows, types=("Spell",), conds=(), counts=None, flags=(), main=True):
    return dd.read(rows, cat.VOCAB, frozenset(types), frozenset(flags), frozenset(conds), counts or {}, main)


def test_every_stat_is_in_one_place():
    assert not set(dd.TERM) & set(dd.GATED) and not set(dd.TERM) & set(cat.VOCAB) and not set(dd.GATED) & set(cat.VOCAB)
    assert all(("_final" in s) == (kind == "MORE") for s, (_, kind) in dd.TERM.items())


def test_a_condition_counts_when_declared_and_is_named_when_not():
    low = row("damage_+%_when_on_low_life", requires=("while on Low Life",))
    out = held([low])
    assert not out.held and out.skipped == (("amulet", "damage_+%_when_on_low_life", 10, "condition not declared: while on Low Life"),)
    assert held([low], conds=("while on Low Life",)).held[0].amount == 10


def test_a_count_multiplies_and_stops_at_the_cap_of_the_text():
    word = "for each Hazard triggered in the last 8 seconds, up to 50%"
    r = row("damage_+%_per_hazard_triggered_in_last_8_seconds_up_to_50%", 4, requires=(word,))
    assert [held([r], counts={word: n}).held[0].amount for n in (1, 12, 13, 40)] == [4, 48, 50, 50]
    assert "count not declared" in held([r]).skipped[0][3] and "count is 0" in held([r], counts={word: 0}).skipped[0][3]
    two = row("damage_+%_per_power_charge", requires=("per Power Charge", "per Rage"))
    assert "several counts" in held([two], counts={"per Power Charge": 1, "per Rage": 1}).skipped[0][3]


def test_the_types_of_the_skill_settle_a_kind_of_skill():
    r = row("channelled_skill_damage_+%", requires=("for Channelling Skills",))
    assert held([r], ("Spell", "Channel")).held and held([r], ("Spell", "Channel"), main=False).held
    assert held([r]).skipped[0][3] == "needs: for Channelling Skills"
    assert held([r], conds=("for Channelling Skills",)).held  # declared for the main skill
    assert not held([r], conds=("for Channelling Skills",), main=False).held  # not for another one
    attack = row("elemental_damage_with_attack_skills_+%", name="ElementalDamage", keywords=("Attack",))
    assert held([attack]).skipped[0][3] == "needs: attack" and held([attack], ("Attack",)).held
    spear = row("projectile_damage_+%_with_spears_while_there_no_enemies_surrounding_you", weapon_class=("Spear",))
    assert not held([spear], ("Attack",), flags=("Bow",)).held and held([spear], ("Attack",), flags=("Spear",)).held


def test_rows_for_hits_and_rows_behind_a_gate_say_so():
    out = held([row("melee_damage_+%"), row("totem_damage_+%", name="TotemDamage"), row("base_maximum_life", name="Life", kind="BASE"),
                row("spell_damage_+%"), row("damage_+%_while_leeching", unapplied="open subject")])
    assert not out.held and [s[1:] for s in out.skipped] == [
        ("melee_damage_+%", 10, dd.HIT_ONLY), ("totem_damage_+%", 10, dd.TOTEM),
        ("damage_+%_while_leeching", 10, "the row is not the damage modifier the client reads: open subject")]


def factor(lines, stats, damage_type="chaos"):
    inp = dr.Inputs([])
    inp.lines = dd.Lines(tuple(lines))
    return dr._dot_factor(damage_type, stats, inp)


def test_a_row_reaches_the_types_and_the_modifiers_the_skill_lets_in():
    lines = held([row("damage_+%_while_leeching", 10), row("elemental_damage_+%_per_level", 20, "ElementalDamage"),
                  row("chaos_damage_+%_per_level", 30, "ChaosDamage"), row("spell_damage_+%_while_shocked", 40),
                  row("projectile_damage_+%_per_power_charge", 50)]).held
    assert factor(lines, {})[0] == 40 and factor(lines, {}, "cold")[0] == 30
    assert factor(lines, {cat.SPELL_FLAG: 1})[0] == 80 and factor(lines, {cat.PROJECTILE_FLAG: 1})[0] == 90


def test_each_function_of_the_client_gives_a_whole_percent():
    assert [dd.whole(F(x, 1000)) for x in (1204, 1205, 795, 796, -5)] == [F(120, 100), F(121, 100), F(79, 100), F(80, 100), 0]
    # stable 1.13 x 1.13 = 1.2769 -> 1.28, into all x 1.1 = 1.408 -> 1.41; more damage over time 1.05 apart
    assert dd.more({"stable": [13, 13], "all": [10], "dot": [5]}, {}) == F(141, 100) * F(105, 100)
    parts = {"spell": [13, 13], "projectile": [10], "fire": [5]}
    assert dd.more(parts, {}) == F(105, 100) and dd.more(parts, {"spell": True}) == F(128, 100) * F(105, 100)
    assert dd.more(parts, {"spell": True, "projectile": True}) == F(141, 100) * F(105, 100)


def dotted(extra, **kw):
    sc = scorer()
    b = build(extra_rows=tuple(extra), **kw)
    sc.dot_rules["skills"][(b.skill, b.skill_level, b.part)] = dict(SPELL_DOT)
    return sc, b


LEECH = row("damage_+%_while_leeching", 50, requires=("while Leeching",))


def test_one_condition_moves_the_hit_and_the_damage_over_time():
    sc, b = dotted([LEECH, row("melee_damage_+%", 40)])
    off = sc.score_dot(b, bare(), dr.Scenario())
    on = sc.score_dot(replace(b, conditions=frozenset({"while Leeching"})), bare(), dr.Scenario())
    assert on.hit_dps > off.hit_dps and on.dot_dps == off.dot_dps * F(3, 2) == 1500
    assert ("amulet", "damage_+%_while_leeching", 50) in on.consumed and not on.unread
    assert [u[1:] for u in off.unread] == [("damage_+%_while_leeching", 50, "condition not declared: while Leeching")]
    assert ("amulet", "melee_damage_+%", 40, dd.HIT_ONLY) in on.skipped


def test_what_is_not_read_is_named():
    sc, b = dotted([row("ambushing_skill_damage_+%", requires=("with Ambushing Skills",))], extra_more=((20, None),))
    out = sc.score_dot(b, bare(), dr.Scenario(stats=(("declared", "boosted_skills_damage_+%", 30), ("declared", "damage_+%_while_shapeshifted", 5))))
    assert {u[1] for u in out.unread} == {"ambushing_skill_damage_+%", "extra_more", "boosted_skills_damage_+%", "damage_+%_while_shapeshifted"}
    # without damage over time of the skill none of it changes this score
    del sc.dot_rules["skills"][(b.skill, b.skill_level, b.part)]
    assert not sc.score_dot(b, bare(), dr.Scenario()).unread


def test_a_stat_of_the_skill_itself_that_is_not_read_is_named(monkeypatch):
    sc, b = dotted([])
    full = sc.score_dot(b, bare(), dr.Scenario()).coverage
    monkeypatch.setitem(dd.OWN_UNREAD, b.skill, (("damage_per_stage", "damage per stage"),))
    out = sc.score_dot(b, bare(), dr.Scenario())
    assert [u[1:] for u in out.unread] == [("damage_per_stage", 0, "the skill's own stat, not read: damage per stage")]
    assert out.coverage < full


def test_a_support_with_conditional_more_damage_is_read_or_named_and_never_silent():
    """100 a second; a support with 30% more on low Life: 130 with the condition, else 100 with the row in `unread` and less than full coverage."""
    from test_client_score import v3_entry
    from test_dot_rules import scorer as make
    stat, word = "support_executioner_damage_+%_final_while_on_low_life", "while_on_low_life"
    sup = v3_entry("Executioner", (stat, "Damage", "MORE", 30, None, (), (word,), None))
    sc = make(engine_supports=(sup,))
    b = build(supports=(("Executioner", 1),))
    sc.dot_rules["skills"][(b.skill, b.skill_level, b.part)] = {"base_chaos_damage_to_deal_per_minute": 6000}
    held_word = word.replace("_", " ")
    off, on = (sc.score_dot(replace(b, conditions=frozenset(c)), bare(), dr.Scenario()) for c in ((), (held_word,)))
    assert (off.dot_dps, on.dot_dps) == (100, 130) and not on.unread
    assert [u[:3] for u in off.unread] == [("support:Executioner", stat, 30)] and off.coverage < 1


@pytest.mark.parametrize("stat", sorted(dd.TERM))
def test_more_of_a_stat_never_lowers_the_damage_over_time(stat):
    term, kind = dd.TERM[stat]
    damage_type = term if term in ("physical", "fire", "cold", "lightning", "chaos") else "fire"
    flags = {cat.SPELL_FLAG: 1, cat.PROJECTILE_FLAG: 1}
    values = []
    for n in (0, 1, 7, 33, 100):
        inc, _, more, _ = factor([dd.Line("x", stat, n, F(n), term, kind)] if n else [], flags, damage_type)
        values.append((100 + inc) * more)
    assert values == sorted(values) and values[0] < values[-1]


def test_a_skill_without_a_hit_scores_its_damage_over_time_and_nothing_on_hit():
    sc, b = dotted([])
    real = sc._score

    def no_hit(build_, enemy, probe=None):
        out = real(build_, enemy, probe)
        probe["ailment_hit"] = ((), probe["ailment_hit"][1], 0, 100, F(2))
        return replace(out, dps=F(0))
    sc._score = no_hit
    stats = tuple(("declared", s, 50) for s in ("base_chance_to_poison_on_hit_%", "withered_on_hit_chance_%", "base_decay_inflicted_on_hit"))
    out = sc.score_dot(b, bare(), dr.Scenario(enemy_level=82, stats=stats))
    assert out.status == "scored" and out.dps == out.dot_dps == 1000 and out.withered["stacks"] == 0 and not out.decay_dps
    assert {s[1] for s in out.skipped if s[3] == "the skill does not hit"} == {s[1] for s in stats} and not out.consumed


def test_uptime_weights_the_hit_and_the_damage_over_time_together():
    asked = dd.asked([LEECH, row("channelled_skill_damage_+%", requires=("for Channelling Skills",)), row("damage_+%", requires=("x",)),
                      row("elemental_damage_with_attack_skills_+%_while_using_flask", keywords=("Attack",), requires=("during any Flask Effect",))],
                     cat.VOCAB, frozenset({"Spell"}))
    assert asked == {"while Leeching"}  # the skill's types settle the second, the vocabulary reads the third, a spell has no use for the last
    sc, b = dotted([LEECH])
    with modifiers.record_requires() as seen:
        sc.score_dot(b, bare(), dr.Scenario())
    assert "while Leeching" in seen


def test_the_ailment_stats_of_runes_and_cores_are_read_with_the_socketables_snapshot(monkeypatch):
    """A soul core with 25% increased Poison magnitude in a bow, from the hit model's row; a stat it has no row for comes from the refused ones."""
    import test_socketables as ts
    source, bow = f"item:Weapon 1:socket0:{ts.P}SoulCoreChaos", [{"base_id": ts.BOW}]
    worn = ts.worn("Weapon 1", ts.BOW, ["SoulCoreChaos"])
    got = modifiers.collect({}, ts.index(), bow, (), (worn,))
    assert [(r["source"], r["stat"], r["value"]) for r in got.rows] == [(source, "base_poison_effect_+%", 25)] and not got.left
    assert not modifiers.collect({}, ts.index(socketed=False), bow, (), (worn,)).rows
    left = [("item:Ring 1:socket0:x", "faster_poison_%", 10), ("item:Ring 1:m", "faster_poison_%", 90)]  # the second is an item's own mod
    sc, b = dotted([])
    chance = dr.Scenario(stats=(("declared", "base_chance_to_poison_on_hit_%", 50),))
    plain, real = sc.score_dot(b, bare(), chance), sc.replay.modifier_rows
    monkeypatch.setattr(sc.replay, "modifier_rows", lambda r: (real(r)[0] + got.rows, real(r)[1], left))
    out = sc.score_dot(b, bare(), chance)
    assert out.ailments["poison"]["magnitude_factor"] == F(5, 4) and out.ailments["poison"]["damage_rate_factor"] == F(11, 10)
    assert plain.ailments["poison"]["magnitude_factor"] == 1 and {(source, "base_poison_effect_+%", 25), left[0]} <= set(out.consumed)
