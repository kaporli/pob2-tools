"""Consumers of the lexicon's passive rows (#259): what applies, what is listed, and the coverage report."""
import sys
from pathlib import Path

import campaign_fixture as camp
from pob2opt.catalog import campaign_rewards, passives
from pob2opt.combat import modifiers
from pob2opt.combat.defences import defences

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_passives  # noqa: E402
import hand_stat_text  # noqa: E402
import lexicon_targets  # noqa: E402

ATTACK = {"Hit", "Attack", "Melee"}


def row(stat, value=10, **extra):
    index = hand_stat_text.index({1: {"graph_id": 1, "id": "n", "name": "N", "stats": [[stat, value]]}}, extra=extra or None)
    return passives.node_modifiers(index, [1])["rows"]


def test_weapon_class_and_scaled_and_open_rows_stay_unapplied_in_the_hit():
    b = modifiers.bucket(row("bow_damage_+%"), ATTACK, True)
    assert b.applied == [] and b.unapplied[0][4] == "weapon class: needs Bow"
    scaled = {**row("damage_+%")[0], "scale": "1/100", "name": "CritChance", "kind": "BASE"}
    b = modifiers.bucket([scaled], ATTACK, True)
    assert b.applied == [] and b.unapplied[0][4] == "value scale 1/100 not converted"
    opened = {**row("damage_+%")[0], "unapplied": "open subject"}
    assert modifiers.bucket([opened], ATTACK, True).unapplied[0][4] == "open subject"
    assert modifiers.bucket(row("damage_+%"), ATTACK, True).applied == [("passive:1", "Damage", "INC", 10)]


def test_defence_rows_of_a_node_are_unapplied_in_the_hit_not_refused():
    b = modifiers.bucket(row("base_maximum_life"), ATTACK, True)
    assert b.applied == [] and b.unapplied[0][4] == "modifier name not used by the hit"


def test_defences_list_weapon_class_and_scaled_rows_as_ignored():
    import check_defences
    import client_constants_fixture as cc
    texts = {"synthetic_life_bow": hand_stat_text.entry("synthetic_life_bow", "{0}% increased maximum Life with Bows"),
             "synthetic_life_scaled": hand_stat_text.entry("synthetic_life_scaled", (
                 "{0}% increased maximum Life", {"divide_by_one_hundred": [1]}))}
    nodes = {1: {"graph_id": 1, "id": "a", "name": "A", "stats": [["maximum_life_+%", 10]]},
             2: {"graph_id": 2, "id": "b", "name": "B", "stats": [["synthetic_life_bow", 10]]},
             3: {"graph_id": 3, "id": "c", "name": "C", "stats": [["synthetic_life_scaled", 1000]]}}
    index = hand_stat_text.index(nodes, extra=texts)
    classes = check_defences.excerpt_class_index([{"class": "Witch", "class_id": 1, "Str": 7, "Dex": 7, "Int": 15}], cc.RULES,
                                            campaign_rewards.load(*camp.PAIR))
    got = defences(classes, "Witch", 50, (1, 2, 3), (), index, {})
    assert [a[0] for a in got["applied"]] == ["passive:1"]
    assert {(s, why) for s, _, why in got["ignored"]} == {("passive:2", "conditional row"), ("passive:3", "unapplied row")}


def test_new_rows_counts_the_unconditional_named_rows_the_hand_table_lacks():
    texts = {"synthetic_life_more": hand_stat_text.entry("synthetic_life_more", "{0}% more maximum Life"),
             "synthetic_dmg_bow": hand_stat_text.entry("synthetic_dmg_bow", "{0}% increased Damage with Bows"),
             "synthetic_dmg_while": hand_stat_text.entry("synthetic_dmg_while", "{0}% increased Damage while on Low Life")}
    stats = ["damage_+%", "synthetic_life_more", "synthetic_dmg_bow", "synthetic_dmg_while"]
    index = hand_stat_text.index({1: {"graph_id": 1, "id": "a", "name": "A", "stats": [[x, 5] for x in stats]}}, extra=texts)
    got = check_passives.new_rows(index)
    assert (got["rows"], got["stats"], got["hit"], got["defence"], got["defence MORE (not summed)"],
            got["weapon class"]) == (2, 2, 0, 0, 1, 1)


def test_target_status_classes():
    rows = [{"stat": "a", "name": "X"}, {"stat": "b", "name": "Y"}]
    refusals = [("s", "c,d", "why c")]
    outcome = lambda r: ("applied", "") if r["stat"] == "a" else ("unapplied", "no consumer")  # noqa: E731
    assert lexicon_targets.status(rows, refusals, "a", outcome) == ("applied", "")
    assert lexicon_targets.status(rows, refusals, "b", outcome) == ("unapplied", "no consumer")
    assert lexicon_targets.status(rows, refusals, "d", outcome) == ("refused", "why c")
    assert lexicon_targets.status(rows, refusals, "z", outcome) == ("absent", "")


def test_summarize_takes_the_best_class_over_scenarios(capsys):
    targets = {"a": {"class": "pob_has_template"}, "b": {"class": "no_pob_template"}, "c": {"class": "no_pob_template"}}
    cov = {"a": [("s1", "unapplied", "x"), ("s2", "applied", "")], "b": [("s1", "refused", "y")]}
    final = lexicon_targets.summarize("hit", cov, targets)
    assert final == {"a": "applied", "b": "refused", "c": "not run"}
    out = capsys.readouterr().out
    assert "3 targeted stats: 1 applied, 1 refused, 1 not run" in out and "refused: y (1): b" in out
