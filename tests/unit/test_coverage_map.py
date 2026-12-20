"""The coverage map (scripts/coverage_map.py): classification, aggregation, backlog and the pin check on a synthetic collection."""
import json
import sys
from pathlib import Path

import pytest

from pob2opt.catalog import stat_text as T

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import coverage_map as cm  # noqa: E402

CSD = """description
\t1 damage_+%
\t1
\t\t# "{0}% increased Damage"

description
\t1 base_maximum_life
\t1
\t\t# "{0:+d} to maximum Life"

description
\t1 minion_damage_+%
\t1
\t\t# "Minions deal {0}% increased Damage"
"""
ENTRIES = T.parse_csd(CSD)


def srow(stat, semantic=1, local=False):
    return {"Id": stat, "IsLocal": local, "IsWeaponLocal": False, "Semantic": semantic}


def collection():
    names = ["damage_+%", "base_maximum_life", "minion_damage_+%", "local_accuracy_rating", "unknown_stat_x",
             "spell_minimum_base_fire_damage", "spell_maximum_base_fire_damage", "support_totem_life_+%",
             "minion_skill_stat", "keystone_resolute_technique"]
    stats = {s: {"row": srow(s), "entry": ENTRIES.get(s)} for s in names}
    return {
        "schema": cm.SCHEMA,
        "pins": {"steam_build": "1", "schema_sha256": "x", "snapshots": {"passives": "aa", "keystones": "bb"}},
        "excluded_mod_domains": {"6": 3},
        "stats": stats,
        "skills": [
            {"id": "Fireball", "name": "Fireball", "types": ["Spell", "Hit"],
             "stats": ["spell_minimum_base_fire_damage", "spell_maximum_base_fire_damage"]},
            {"id": "FireballPlus", "name": "FireballPlus", "types": ["Spell", "Hit"],
             "stats": ["spell_minimum_base_fire_damage", "unknown_stat_x"]},
            {"id": "Raise", "name": "Raise", "types": ["Minion", "CreatesMinion"], "stats": ["minion_skill_stat"]},
        ],
        "supports": [
            {"id": "SupportA", "name": "SupportA", "modeled": True, "reasons": [], "stats": {"damage_+%": ["modeled", ""]}},
            {"id": "SupportTotem", "name": "SupportTotem", "modeled": False, "reasons": ["totem"],
             "stats": {"support_totem_life_+%": ["totem", "added skill type"], "damage_+%": ["modeled", ""]}},
        ],
        "mods": [
            {"id": "M1", "domain": "item", "kind": "prefix", "stats": ["damage_+%", "local_accuracy_rating"], "granted": False},
            {"id": "M2", "domain": "item", "kind": "unique", "stats": ["minion_damage_+%", "unknown_stat_x"], "granted": True},
        ],
        "nodes": [
            {"graph_id": 1, "id": "n1", "kind": "small", "stats": ["base_maximum_life"], "granted_skill": False},
            {"graph_id": 2, "id": "k1", "kind": "keystone", "stats": ["keystone_resolute_technique"], "granted_skill": False},
            {"graph_id": 3, "id": "k2", "kind": "ascendancy notable", "stats": ["unknown_stat_x"], "granted_skill": False},
        ],
        "keystones": {"keystone_resolute_technique": {"status": "partial", "reason": "no x model"}},
    }


@pytest.fixture(scope="module")
def result():
    return cm.analyse(collection())


def find(result, category, entity, stat):
    return next(u for u in result["units"] if (u["category"], u["entity"], u["stat"]) == (category, entity, stat))


def test_skill_stats_are_modeled_only_when_an_engine_reader_claims_them(result):
    assert find(result, "skills", "Fireball", "spell_minimum_base_fire_damage")["status"] == "modeled"
    assert find(result, "skills", "FireballPlus", "unknown_stat_x")["status"] == "missing"
    by = {e["entity"]: e for e in result["entities"] if e["category"] == "skills"}
    assert by["Fireball"]["status"] == "modeled"
    assert by["FireballPlus"]["status"] == "partial"
    assert by["Raise"]["status"] == "missing" and by["Raise"]["family"] == "minions and companions"


def test_a_skill_without_an_engine_model_gives_its_delivery_family_to_every_stat(result):
    u = find(result, "skills", "Raise", "minion_skill_stat")
    assert (u["status"], u["family"]) == ("missing", "minions and companions")


def test_supports_follow_the_v4_verdict_and_count_covered_stats(result):
    by = {e["entity"]: e for e in result["entities"] if e["category"] == "supports"}
    assert by["SupportA"]["status"] == "modeled"
    assert by["SupportTotem"]["status"] == "partial" and by["SupportTotem"]["reason"] == "totem"
    assert find(result, "supports", "SupportTotem", "damage_+%")["status"] == "modeled"
    assert find(result, "supports", "SupportTotem", "support_totem_life_+%")["family"] == "totems, ballistae and banners"


def test_mods_use_the_gear_locals_then_the_stat_lexicon(result):
    assert find(result, "mods", "M1", "local_accuracy_rating")["reader"] == "gear weapon local"
    assert find(result, "mods", "M1", "damage_+%")["status"] == "modeled"
    assert find(result, "mods", "M2", "unknown_stat_x")["reason"] == "no description text"
    assert find(result, "mods", "M2", "<grants a skill>")["status"] == "missing"


def test_keystone_rules_decide_a_keystone_stat(result):
    u = find(result, "passives", "k1", "keystone_resolute_technique")
    assert (u["status"], u["reader"], u["reason"]) == ("partial", "keystone rules", "no x model")


def test_aggregate_headlines_and_weights(result):
    rep = cm.aggregate(result)
    cat = rep["categories"]
    assert cat["skills"]["units"] == 5 and cat["skills"]["modeled"] == 3
    assert cat["skills"]["coverage"] == pytest.approx(0.6)
    assert cat["skills"]["entities"] == {"total": 3, "modeled": 1, "partial": 1, "missing": 1, "coverage": pytest.approx(1 / 3, abs=1e-5)}
    total = sum(c["units"] for c in cat.values())
    assert rep["overall"]["units"] == total
    assert rep["overall"]["modeled"] == sum(c["modeled"] for c in cat.values())
    assert rep["overall"]["coverage"] == pytest.approx(rep["overall"]["modeled"] / total, abs=1e-6)
    assert rep["overall"]["balanced"] == pytest.approx(sum(c["coverage"] for c in cat.values()) / 4, abs=1e-6)
    assert cat["passives"]["partial"] == 1  # the partial keystone does not count as modeled


def test_backlog_is_ranked_by_distinct_stats_then_units():
    rows = [("a", "x"), ("b", "x"), ("a", "x"), ("c", "y"), ("d", "z"), ("e", "z"), ("f", "z")]
    units = [{"category": "mods", "entity": f"m{i}", "group": "g", "stat": s, "status": "missing", "reader": "", "reason": "r",
              "family": f} for i, (s, f) in enumerate(rows)]
    units.append({"category": "mods", "entity": "m9", "group": "g", "stat": "g", "status": "modeled", "reader": "r", "reason": "",
                  "family": "z"})
    ranked = cm.backlog(units)
    assert [(p["package"], p["unlocks_stats"], p["unlocks_units"]) for p in ranked] == [("z", 3, 3), ("x", 2, 3), ("y", 1, 1)]
    assert [p["rank"] for p in ranked] == [1, 2, 3]


@pytest.mark.parametrize("stat,text,want", [
    ("totem_life_+%", "", "totems, ballistae and banners"),
    ("number_of_chains", "", "projectiles, chain and fork"),
    ("ignite_duration_+%", "", "ignite and burning"),
    ("energy_shield_recharge_rate_+%", "", "leech, regeneration and recovery"),
    ("zzz_nothing", "", "other"),
])
def test_family_grammar(stat, text, want):
    assert cm.family_of(stat, text)[0] == want


def test_every_family_has_a_work_package_text():
    assert all(cm.FAMILY_PACKAGE[n] for n in [f[0] for f in cm.FAMILIES] + ["other"])


def test_pin_comparison_names_each_difference():
    now = {"steam_build": "2", "snapshots": {"passives": "aa", "keystones": "zz"}}
    rec = {"steam_build": "1", "snapshots": {"passives": "aa", "keystones": "bb"}}
    assert cm.compare_pins(now, rec) == ["steam build 2 (recorded 1)", "snapshot keystones hash differs"]
    assert cm.compare_pins(rec, rec) == []


def test_cli_reads_a_cached_collection_and_checks_a_baseline(tmp_path, capsys):
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "collection.json").write_text(json.dumps(collection()), encoding="utf-8")
    out, md = tmp_path / "out.json", tmp_path / "out.md"
    args = ["--cache", str(tmp_path / "cache"), "--json", str(out), "--md", str(md)]
    assert cm.main(args) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["schema"] == cm.SCHEMA and report["pins"]["steam_build"] == "1"
    assert md.read_text(encoding="utf-8").startswith("# Coverage map")
    assert cm.main(args + ["--baseline", str(out)]) == 0
    better = {**report, "overall": {**report["overall"], "coverage": report["overall"]["coverage"] + 0.1}}
    base = tmp_path / "base.json"
    base.write_text(json.dumps(better), encoding="utf-8")
    assert cm.main(args + ["--baseline", str(base)]) == 1
    assert cm.main(args + ["--baseline", str(base), "--tolerance", "0.2"]) == 0
    moved = {**report, "pins": {**report["pins"], "steam_build": "9"}}
    base.write_text(json.dumps(moved), encoding="utf-8")
    assert cm.main(args + ["--baseline", str(base)]) == 1
    assert "FAIL" in capsys.readouterr().err
