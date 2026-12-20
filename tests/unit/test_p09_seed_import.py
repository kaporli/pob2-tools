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


NL = chr(10)


def test_the_quality_header_is_read_and_defaults_to_zero():
    head = ["Rarity: RARE", "Name", "Base", "Quality: 22", "Implicits: 0", "10% increased Damage"]
    assert imp.parse_item(NL.join(head))["quality"] == 22
    assert imp.parse_item(NL.join(head[:3] + head[4:]))["quality"] == 0


class _Client:
    """Just enough of the importer's Client for `_choose`: mod rows and a base with no tags."""

    def __init__(self, kinds):
        self.mod_rows = {m: {"GenerationType": k, "SpawnWeight_Tags": [], "SpawnWeight_Values": []} for m, k in kinds.items()}
        self.bases = [{"Tags": []}]
        self.tags = []


def _choose(kinds, stats, cands, implicit=False, unique=False, slot="Weapon 1"):
    gear = {m: {"stats": [[s, (0, 99)] for s in stats[m]]} for m in kinds}
    cover = {m: {s: (0, v) for s, v in cands[m].items()} for m in kinds}
    return imp._choose(_Client(kinds), gear, cover, 0, unique, set(), {"implicit": implicit}, 0, slot)


def test_stat_equivalent_mods_map_to_the_lowest_id_and_list_the_others():
    kinds = {"B": 2, "A": 2}
    stats = {"A": ["local_attack_speed_+%"], "B": ["local_attack_speed_+%"]}
    cands = {"A": {"local_attack_speed_+%": 25}, "B": {"local_attack_speed_+%": 25}}
    pick, why = _choose(kinds, stats, cands)
    assert pick == "A" and "stat-equivalent with B" in why


def test_an_implicit_line_with_local_and_global_readings_takes_the_corruption_mod():
    kinds = {"Corr": 5, "Loc": 2, "Glob": 2}
    stats = {"Corr": ["local_attack_speed_+%"], "Loc": ["local_attack_speed_+%"], "Glob": ["attack_speed_+%"]}
    cands = {"Corr": {"local_attack_speed_+%": 8}, "Loc": {"local_attack_speed_+%": 8}, "Glob": {"attack_speed_+%": 8}}
    pick, _ = _choose(kinds, stats, cands, implicit=True)
    assert pick == "Corr"


def test_a_local_armour_stat_does_not_fit_a_ring():
    kinds = {"Loc": 1, "Glob": 1}
    stats = {"Loc": ["local_base_evasion_rating"], "Glob": ["base_evasion_rating"]}
    cands = {"Loc": {"local_base_evasion_rating": 233}, "Glob": {"base_evasion_rating": 233}}
    assert _choose(kinds, stats, cands, slot="Ring 1")[0] == "Glob"
    assert _choose(kinds, stats, cands, slot="Helmet")[0] is None  # both fit a helmet: still ambiguous
