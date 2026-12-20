"""Support rows from the gem description files (#292): the English text filter, the support-first text, lexicon version 3."""
import pytest

from pob2opt.catalog import client_stats, stat_text
from pob2opt.catalog.hit_supports import stat_class, text_rows

FILE = "\r\r\n".join([
    "include \"Data/StatDescriptions/stat_descriptions.csd\"",
    "description",
    "\t1 support_foo_cold_and_fire_damage_+%_final",
    "\t2",
    "\t\t1|# \"Supported Skills deal {0}% more [Cold|Cold] and [Fire|Fire] Damage\"",
    "\t\t#|-1 \"Supported Skills deal {0}% less [Cold|Cold] and [Fire|Fire] Damage\" negate 1",
    "\tlang \"Russian\"",
    "\t2",
    "\t\t1|# \"russian text\"",
    "description",
    "\t1 damage_+%",
    "\t2",
    "\t\t1|# \"Supported Skills deal {0}% increased Damage\"",
    "\t\t#|-1 \"Supported Skills deal {0}% reduced Damage\" negate 1",
    ""])


def test_english_drops_the_other_languages():
    text = client_stats.english("﻿" + FILE)
    assert "russian" not in text and "Supported Skills deal" in text
    parsed = stat_text.parse_csd(text)
    assert len(parsed["damage_+%"]["variants"]) == 2 and len(parsed["support_foo_cold_and_fire_damage_+%_final"]["variants"]) == 2


def _stat(stat):
    return {"Id": stat, "IsLocal": False, "IsWeaponLocal": False, "Semantic": 1, "IsVirtual": False, "Category": 1,
            "IsScalable": True, "ContextFlags": [], "DotFlag": []}


def _snapshot(descriptions, build="1"):
    stats = [_stat(s) for s in ("damage_+%", "support_foo_cold_and_fire_damage_+%_final")]
    return {"schema": "catalog.client_stats/1", "steam_build": build, "stats": stats,
            "descriptions": {"stat_descriptions": descriptions, "passive_skill_stat_descriptions": "",
                             "advanced_mod_stat_descriptions": ""}}


def _support(text, build="1"):
    return {"schema": client_stats.SUPPORT_SCHEMA, "steam_build": build,
            "descriptions": {"gem_stat_descriptions": client_stats.english(text), "meta_gem_stat_descriptions": ""}}


ITEM_TEXT = "\n".join(["description", "\t1 damage_+%", "\t2", "\t\t1|# \"{0}% increased Damage\"",
                       "\t\t#|-1 \"{0}% reduced Damage\" negate 1", ""])


def test_gem_text_comes_first_and_the_other_files_fill_the_gaps():
    snap = _snapshot(ITEM_TEXT)
    plain = client_stats.load(snap)
    both = client_stats.load_support(snap, _support(FILE))
    assert plain["text"]["damage_+%"]["variants"][0]["text"] == "{0}% increased Damage"
    assert both["text"]["damage_+%"]["variants"][0]["text"] == "Supported Skills deal {0}% increased Damage"
    assert "support_foo_cold_and_fire_damage_+%_final" in both["text"]
    only = client_stats.load_support(snap, _support(""))
    assert only["text"]["damage_+%"]["variants"][0]["text"] == "{0}% increased Damage"  # the item wording, no gem text


def test_support_text_must_match_the_build_and_schema():
    with pytest.raises(ValueError):
        client_stats.load_support(_snapshot(ITEM_TEXT), _support(FILE, build="2"))
    with pytest.raises(ValueError):
        client_stats.load_support(_snapshot(ITEM_TEXT), {**_support(FILE), "schema": "x"})


def test_the_global_text_is_not_changed_by_the_support_text():
    snap = _snapshot(ITEM_TEXT)
    before = client_stats.load(snap)
    client_stats.load_support(snap, _support(FILE))
    assert client_stats.load(snap) == before


def test_lexicon_3_adds_the_support_wording_and_leaves_1_alone():
    v1, v3 = client_stats.lexicon(1), client_stats.lexicon(3)
    assert "cold and fire damage" not in v1["subjects"] and "cold and fire damage" in v3["subjects"]
    assert "supported spells" not in v1["scopes"] and v3["scopes"]["supported spells"] == {"tags": ["Spell"]}
    assert v1["tails"]["with hits"] == {"keywords": ["Hit"]} and v3["tails"]["with hits"] == {"tags": ["Hit"]}
    assert "stat_rows" not in v1 and client_stats.lexicon(1) is v1


def _client(stat, text):
    entry = {"stats": [stat], "variants": [{"conds": [(1, None, None)], "modes": [], "text": text, "handlers": {}}]}
    return {"stats": {stat: _stat(stat)}, "text": {stat: entry}}


@pytest.mark.parametrize("stat, text, names, tags", [
    ("support_foo_cold_and_fire_damage_+%_final", "Supported Skills deal {0}% more Cold and Fire Damage",
     ["ColdDamage", "FireDamage"], ()),
    ("support_foo_hit_damage_+%_final", "Supported Spells deal {0}% more Hit Damage", ["Damage"], ("Hit", "Spell")),
    ("support_foo_hit_damage_+%_final", "Supported Skills deal {0}% more Damage with Hits", ["Damage"], ("Hit",)),
    ("support_foo_hazard_damage_+%_final", "Hazards created by Supported Skills deal {0}% more Damage", ["Damage"],
     ("Hazard",)),
])
def test_support_wording_reads_to_rows(stat, text, names, tags):
    rows, state = text_rows(stat, _client(stat, text))
    assert state == "read" and [r["name"] for r in rows] == names
    assert tuple(sorted({t for r in rows for t in r["tags_required"]})) == tags
    assert not any(r["keywords_required"] for r in rows)


def test_stat_rows_read_a_text_without_a_negate_handler_only_when_it_is_the_recorded_one():
    stat = "support_hourglass_damage_+%_final"
    entry = {"stats": [stat], "variants": [
        {"conds": [(1, None, None)], "modes": [], "text": "Supported Skills deal {0}% more Damage", "handlers": {}},
        {"conds": [(None, -1, None)], "modes": [], "text": "Supported Skills deal {0}% less Damage", "handlers": {}}]}
    client = {"stats": {stat: _stat(stat)}, "text": {stat: entry}}
    rows, state = text_rows(stat, client)
    assert state == "read" and [(r["name"], r["kind"]) for r in rows] == [("Damage", "MORE")]
    assert client_stats.derive(stat, client["stats"][stat], entry)["templates"] is None  # lexicon 1 refuses it
    entry["variants"][1]["text"] = "Supported Skills deal {0}% less Damage to Bosses"
    assert text_rows(stat, client)[1] == "unreadable"


def test_an_id_word_that_is_not_a_hit_stays_refused_unless_the_text_and_the_gem_name_agree():
    stat = "support_foo_minion_damage_+%_final"
    client = _client(stat, "Supported Skills deal {0}% more Damage")
    assert stat_class(stat, client, "SupportOtherPlayer")["status"] == "refused"
    assert stat_class(stat, client, "SupportFooMinionPlayer")["status"] == "modeled"
    ail = "support_foo_poison_hit_damage_+%_final"
    c = _client(ail, "Supported Skills deal {0}% more Damage with Hits")
    assert stat_class(ail, c, "SupportOtherPlayer")["status"] == "modeled"  # an ailment word before `hit damage`
    assert stat_class(ail, _client(ail, "Supported Skills deal {0}% more Damage"), "SupportOtherPlayer")["status"] == "refused"
