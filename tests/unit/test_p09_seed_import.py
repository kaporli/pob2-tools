"""The seed importer's text matching (scripts/p09_seed_import.py), on synthetic stat descriptions. No client files."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pob2-optimizer")]

import p09_seed_import as imp  # noqa: E402


def variant(text, handlers=None, conds=()):
    return {"text": text, "handlers": handlers or {}, "conds": list(conds), "modes": []}


def read(entry, v, line):
    c = imp._compile(entry, v)
    m = c["re"].fullmatch(line) if c else None
    return imp._claim(c, m) if m else None


def test_a_plain_percent_line_gives_the_raw_value():
    entry = {"stats": ["damage_+%"], "variants": []}
    assert read(entry, variant("{0}% increased Damage"), "15% increased Damage") == {"damage_+%": 15}


def test_a_reduced_line_negates_and_the_condition_must_admit_the_value():
    entry = {"stats": ["damage_+%"], "variants": []}
    v = variant("{0}% reduced Damage", {"negate": [1]}, [(None, -1, None)])
    assert read(entry, v, "10% reduced Damage") == {"damage_+%": -10}
    assert read(entry, variant("{0}% reduced Damage", {"negate": [1]}, [(1, None, None)]), "10% reduced Damage") is None


def test_scaled_values_come_back_as_whole_client_units():
    entry = {"stats": ["crit_+"], "variants": []}
    v = variant("{0}% to Critical Hit Chance", {"divide_by_one_hundred": [1]})
    assert read(entry, v, "4.99% to Critical Hit Chance") == {"crit_+": 499}


def test_a_two_stat_line_reads_both_values():
    entry = {"stats": ["min_cold", "max_cold"], "variants": []}
    assert read(entry, variant("Adds {0} to {1} Cold Damage"), "Adds 121 to 182 Cold Damage") == {"min_cold": 121, "max_cold": 182}


def test_other_text_does_not_match():
    entry = {"stats": ["damage_+%"], "variants": []}
    assert read(entry, variant("{0}% increased Damage"), "15% increased Area of Effect") is None


def test_item_lines_split_tags_and_headers():
    text = "\n".join(["Rarity: RARE", "Name", "Base", "Item Level: 80", "Implicits: 1", "{enchant}+5 to Strength", "{crafted}10% increased Damage",
               "Corrupted"])
    item = imp.parse_item(text)
    assert [(m["text"], m["tags"], m["implicit"]) for m in item["lines"]] == [
        ("+5 to Strength", ["enchant"], True), ("10% increased Damage", ["crafted"], False)]
    assert item["skipped"] == [("Corrupted", "state line")]
