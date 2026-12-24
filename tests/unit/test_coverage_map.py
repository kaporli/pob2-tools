"""The coverage map (scripts/coverage_map.py): classification, aggregation, backlog and the pin check on a synthetic collection."""
import json
import re
import sys
from pathlib import Path

import pytest

from pob2opt.catalog import stat_text as T

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import coverage_map as cm  # noqa: E402
import standard_units  # noqa: E402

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

description
\t1 low_life_damage_+%
\t1
\t\t# "{0}% increased Damage while Fortified"

description
\t1 full_life_damage_+%
\t1
\t\t# "{0}% increased Damage while on [FullLife|Full Life]"

description
\t1 base_maximum_mana
\t1
\t\t# "{0:+d} to maximum Mana"

description
\t1 base_spirit
\t1
\t\t# "{0:+d} to Spirit"
"""
ENTRIES = T.parse_csd(CSD)


def srow(stat, semantic=1, local=False):
    return {"Id": stat, "IsLocal": local, "IsWeaponLocal": False, "Semantic": semantic}


H = {k: c * 64 for k, c in (("a", "a"), ("b", "b"), ("c", "c"), ("d", "d"), ("s", "e"))}
PINS = {"steam_build": "1", "schema_sha256": H["s"],
        "snapshots": {"client_stats": H["a"], "support_text": H["b"], "passives": H["c"], "keystones": H["d"], "triggers": H["a"]}}


def collection():
    names = ["damage_+%", "base_maximum_life", "minion_damage_+%", "local_accuracy_rating", "unknown_stat_x",
             "spell_minimum_base_fire_damage", "spell_maximum_base_fire_damage", "support_totem_life_+%",
             "minion_skill_stat", "keystone_resolute_technique", "low_life_damage_+%", "full_life_damage_+%", "base_maximum_mana",
             "base_spirit", "support_neutral_x", "support_gate_x"]
    stats = {s: {"row": srow(s), "entry": ENTRIES.get(s)} for s in names}
    return {
        "schema": cm.SCHEMA,
        "pins": PINS,
        "excluded_mod_domains": {"6": 3},
        "stats": stats,
        "skills": [
            {"id": "Fireball", "name": "Fireball", "types": ["Spell", "Hit"],
             "stats": ["spell_minimum_base_fire_damage", "spell_maximum_base_fire_damage"]},
            {"id": "FireballPlus", "name": "FireballPlus", "types": ["Spell", "Hit"],
             "stats": ["spell_minimum_base_fire_damage", "unknown_stat_x"]},
            {"id": "Raise", "name": "Raise", "types": ["Minion", "CreatesMinion"], "stats": ["minion_skill_stat"]},
            {"id": "HeraldOfIcePlayer", "name": "Herald of Ice", "types": ["Hit", "Attack", "Herald", "Buff", "Persistent"],
             "stats": ["spell_minimum_base_fire_damage"], "source": "item"},
        ],
        "supports": [
            {"id": "SupportA", "name": "SupportA", "modeled": True, "reasons": [], "stats": {"damage_+%": ["modeled", ""]}},
            {"id": "SupportBuckets", "name": "SupportBuckets", "modeled": True, "reasons": [],
             "stats": {"damage_+%": ["modeled", ""], "support_neutral_x": ["neutral", ""], "support_gate_x": ["gate", ""]}},
            {"id": "SupportTotem", "name": "SupportTotem", "modeled": False, "reasons": ["totem"],
             "stats": {"support_totem_life_+%": ["totem", "added skill type"], "damage_+%": ["modeled", ""]}},
        ],
        "mods": [
            {"id": "M1", "domain": "item", "kind": "prefix", "stats": ["damage_+%", "local_accuracy_rating"], "granted": False},
            {"id": "M2", "domain": "item", "kind": "unique", "stats": ["minion_damage_+%", "unknown_stat_x"], "granted": True},
            {"id": "M3", "domain": "item", "kind": "suffix",
             "stats": ["low_life_damage_+%", "full_life_damage_+%", "base_maximum_mana", "base_spirit"], "granted": False},
        ],
        "nodes": [
            {"graph_id": 1, "id": "n1", "kind": "small", "stats": ["base_maximum_life"], "granted_skill": False},
            {"graph_id": 2, "id": "k1", "kind": "keystone", "stats": ["keystone_resolute_technique"], "granted_skill": False},
            {"graph_id": 3, "id": "k2", "kind": "ascendancy notable", "stats": ["unknown_stat_x"], "granted_skill": False},
        ],
        "keystones": {"keystone_resolute_technique": {"status": "partial", "reason": "no x model"}},
    }


@pytest.fixture(scope="module", autouse=True)
def the_bench_tried_every_skill():
    """The skills here are made up, so the record of the standard mode does not have them."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(standard_units, "tried", lambda record: {s["id"] for s in collection()["skills"]} | {"Dot"})
        yield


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


def test_support_buckets_are_not_modeled_and_make_the_entity_partial(result):
    assert find(result, "supports", "SupportBuckets", "support_neutral_x")["status"] == "neutral"
    assert find(result, "supports", "SupportBuckets", "support_gate_x")["status"] == "gate"
    by = {e["entity"]: e for e in result["entities"] if e["category"] == "supports"}
    assert by["SupportBuckets"]["status"] == "partial"  # the catalog models it, but two stats are not applied


def test_conditions_are_modeled_only_when_the_uptime_model_evaluates_them(result):
    low = find(result, "mods", "M3", "low_life_damage_+%")
    assert low["status"] == "conditional" and "while Fortified" in low["reason"] and low["family"] == "conditions and enemy states"
    full = find(result, "mods", "M3", "full_life_damage_+%")
    assert full["status"] == "modeled" and "uptime model" in full["reader"]


def test_a_row_is_modeled_only_with_a_traced_scoring_path(result):
    mana = find(result, "mods", "M3", "base_maximum_mana")
    # #316: the opt-in Mana score paces the skill with the pool, but no deployed skill and none the community score refuses
    assert mana["status"] == "partial" and "score_mana" in mana["reader"] and mana["reason"].startswith("scored for ")
    spirit = find(result, "mods", "M3", "base_spirit")
    assert spirit["status"] == "modeled" and "Spirit and reservation model" in spirit["reader"]  # #351: the opt-in spirit model reads it


def test_stats_of_radius_and_unique_jewels_are_not_claimed():
    """`catalog.jewels` refuses those jewels, whatever model reads the stat (#316)."""
    data = collection()
    stat = "thorns_damage_+%"
    data["stats"][stat] = {"row": srow(stat), "entry": None}
    for name, kind in (("JewelThorns", "prefix"), ("JewelRadiusThorns", "prefix"), ("ThornsUniqueJewel", "unique")):
        data["mods"].append({"id": name, "domain": "jewel", "kind": kind, "stats": [stat], "granted": False})
    got = cm.analyse(data)
    assert find(got, "mods", "JewelThorns", stat)["status"] == "modeled"
    for name in ("JewelRadiusThorns", "ThornsUniqueJewel"):
        unit = find(got, "mods", name, stat)
        assert unit["status"] == "missing" and "score_hit_taken" not in unit["reader"]


def test_a_herald_is_a_standing_effect_not_a_hit_skill(result):
    by = {e["entity"]: e for e in result["entities"] if e["category"] == "skills"}
    assert by["HeraldOfIcePlayer"]["status"] == "missing" and by["HeraldOfIcePlayer"]["family"] == "auras, buffs and reservation"
    u = find(result, "skills", "HeraldOfIcePlayer", "spell_minimum_base_fire_damage")
    assert u["status"] == "missing" and u["group"] == "item effect"


def test_every_scoring_path_names_a_module_that_mentions_the_row():
    root = Path(__file__).resolve().parents[2] / "pob2-optimizer" / "pob2opt"
    for name, path in {**cm.SCORED, **cm.OPT_IN, **cm.UNSCORED}.items():
        files = re.findall(r"[a-z_]+/[a-z_0-9]+\.py", path)
        assert files, name
        text = "".join((root / f).read_text(encoding="utf-8") for f in files)
        stem = name.replace("Fire", "").replace("Cold", "").replace("Lightning", "").replace("Chaos", "")
        assert name in text or stem in text, (name, path)


def test_aggregate_headlines_and_weights(result):
    rep = cm.aggregate(result)
    cat = rep["categories"]
    assert cat["skills"]["units"] == 6 and cat["skills"]["modeled"] == 3
    assert cat["skills"]["coverage"] == pytest.approx(0.5)
    assert cat["skills"]["entities"] == {"total": 4, "modeled": 1, "partial": 1, "missing": 2, "coverage": pytest.approx(0.25)}
    assert cat["supports"]["by_status"]["neutral"] == 1 and cat["supports"]["by_status"]["gate"] == 1
    total = sum(c["units"] for c in cat.values())
    assert rep["overall"]["units"] == total
    assert rep["overall"]["modeled"] == sum(c["modeled"] for c in cat.values())
    assert rep["overall"]["coverage"] == pytest.approx(rep["overall"]["modeled"] / total, abs=1e-6)
    assert rep["overall"]["balanced"] == pytest.approx(sum(c["coverage"] for c in cat.values()) / 4, abs=1e-6)
    assert cat["passives"]["by_status"]["partial"] == 1  # the partial keystone does not count as modeled
    for v in cat.values():
        assert sum(v["by_status"].values()) == v["units"]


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
    now = {"steam_build": "2", "schema_sha256": H["s"], "snapshots": {**PINS["snapshots"], "keystones": H["a"]}}
    assert cm.compare_pins(now, PINS) == ["run: steam_build 2 (recorded 1)", "run: snapshot keystones hash differs"]
    assert cm.compare_pins(PINS, PINS) == []
    assert cm.compare_pins({**PINS, "schema_sha256": H["a"]}, PINS) == [
        f"run: schema_sha256 {H['a']} (recorded {H['s']})"]


def written(tmp_path):
    (tmp_path / "cache").mkdir(exist_ok=True)
    (tmp_path / "cache" / "collection.json").write_text(json.dumps(collection()), encoding="utf-8")
    out = tmp_path / "out.json"
    args = ["--cache", str(tmp_path / "cache"), "--json", str(out), "--md", str(tmp_path / "out.md")]
    assert cm.main(args) == 0
    return args, out, json.loads(out.read_text(encoding="utf-8"))


def test_a_written_record_passes_the_offline_check_and_a_broken_one_fails_cleanly(tmp_path, capsys):
    args, out, report = written(tmp_path)
    assert cm.validate_record(report) == []
    assert cm.main(["--check-record", str(out)]) == 0
    broken = json.loads(json.dumps(report))
    broken["categories"]["mods"]["modeled"] += 1
    assert any("mods" in p for p in cm.validate_record(broken))
    del broken["categories"]["skills"]
    assert cm.validate_record(broken)
    for bad in ({}, {"schema": cm.SCHEMA}, {"schema": cm.SCHEMA, "pins": 3}):
        assert cm.validate_record(bad)
    junk = tmp_path / "junk.json"
    junk.write_text("not json", encoding="utf-8")
    assert cm.main(["--check-record", str(junk)]) == 1
    assert cm.main(["--check-record", str(tmp_path / "missing.json")]) == 1
    assert "FAIL" in capsys.readouterr().err


def test_baseline_guards_each_category_and_the_pins_and_rejects_a_malformed_record(tmp_path, capsys):
    args, out, report = written(tmp_path)
    assert cm.main(args + ["--baseline", str(out)]) == 0
    base = tmp_path / "base.json"
    skewed = json.loads(json.dumps(report))
    skewed["categories"]["mods"]["coverage"] += 0.05
    skewed["categories"]["supports"]["coverage"] -= 0.05
    assert cm.guard(report, skewed) == [f"mods coverage fell: {cm.pct(report['categories']['mods']['coverage'])} < "
                                        f"{cm.pct(skewed['categories']['mods']['coverage'])}"]
    assert cm.guard(report, skewed, tolerance=0.1) == []
    moved = {**report, "pins": {**report["pins"], "steam_build": "9"}}
    base.write_text(json.dumps(moved), encoding="utf-8")
    assert cm.main(args + ["--baseline", str(base)]) == 1
    schema = {**report, "pins": {**report["pins"], "schema_sha256": H["a"]}}
    base.write_text(json.dumps(schema), encoding="utf-8")
    assert cm.main(args + ["--baseline", str(base)]) == 1
    base.write_text(json.dumps({"schema": cm.SCHEMA, "overall": {}}), encoding="utf-8")
    assert cm.main(args + ["--baseline", str(base)]) == 2
    base.write_text("{", encoding="utf-8")
    assert cm.main(args + ["--baseline", str(base)]) == 2
    assert "FAIL" in capsys.readouterr().err


def test_baseline_reads_the_pins_from_the_live_client_when_one_is_given(tmp_path, monkeypatch, capsys):
    args, out, report = written(tmp_path)
    live = {**PINS, "snapshots": {**PINS["snapshots"], "passives": H["d"]}}
    monkeypatch.setattr(cm, "live_pins", lambda install, tools: live)
    live_args = args + ["--baseline", str(out), "--install", str(tmp_path), "--tools", str(tmp_path)]
    assert cm.main(live_args) == 1  # the cache matches the record but the live client does not
    err = capsys.readouterr().err
    assert "live client: snapshot passives hash differs" in err and "collection: snapshot passives" in err
    monkeypatch.setattr(cm, "live_pins", lambda install, tools: PINS)
    assert cm.main(live_args) == 0
    assert cm.main(args + ["--baseline", str(out)]) == 0
    assert "no client given" in capsys.readouterr().err


def test_the_committed_record_is_well_formed():
    record = Path(__file__).resolve().parents[2] / "docs" / "evidence" / "COVERAGE-MAP" / "coverage-map.json"
    assert cm.validate_record(json.loads(record.read_text(encoding="utf-8"))) == []


def test_flask_stats_are_claimed_from_the_engine_model():
    """The flask and charm stats the opt-in model reads (#332) are imported from the engine, never listed here."""
    from pob2opt.combat import flasks
    own, glob, part_own, part_glob = cm.flask_claims()
    assert own == flasks.claims(True) and glob == flasks.claims(False) and set(glob) < set(own)
    assert part_own == flasks.partial_claims(True) and not set(part_own) & set(own)
    assert "local_flask_mana_to_recover_+%" in part_own and "flask_mana_to_recover_+%" in part_glob
    assert part_glob["flask_mana_to_recover_+%"][1].startswith("Mana recovery reaches the score only")
    assert glob["flask_charges_gained_+%"] == flasks.READER and "ClientScorer" in flasks.READER
    assert "local_flask_use_on_affected_by_freeze" in own and "local_flask_use_on_affected_by_freeze" not in glob
    assert "local_flask_amount_to_recover_+%" not in glob  # an item or a node cannot carry a flask's own stat for the model


def test_flask_wordings_count_as_evaluated_conditions():
    for w in ("during any Flask Effect", "during any Mana Flask Effect", "while you have an active Charm",
              "if you've used a Life Flask in the past 8 seconds", "if you've used a Flask in the past 8 seconds"):
        assert cm.evaluated_condition(w), w
    assert not cm.evaluated_condition("while you have an active Spirit")

def test_the_minion_model_claims_minion_skill_stats_and_minion_mod_stats():
    """#330: stats the opt-in minion model reads are modeled, the others of a minion skill stay missing, the skill is partial."""
    data = collection()
    data["stats"]["base_skill_effect_duration"] = {"row": srow("base_skill_effect_duration", 3), "entry": None}
    data["skills"][2]["stats"] = ["minion_skill_stat", "base_skill_effect_duration"]
    out = cm.analyse(data)
    claimed = find(out, "skills", "Raise", "base_skill_effect_duration")
    assert (claimed["status"], claimed["reader"]) == ("modeled", "combat/minions.py (minion model, opt-in)")
    other = find(out, "skills", "Raise", "minion_skill_stat")
    assert other["status"] == "missing" and "minion model does not read" in other["reason"]
    entity = next(e for e in out["entities"] if e["entity"] == "Raise")
    assert entity["status"] == "partial"
    mod = find(out, "mods", "M2", "minion_damage_+%")
    assert (mod["status"], mod["reader"]) == ("partial", "combat/minions.py (minion model, opt-in)")
    assert mod["reason"].startswith("scored for ")  # of the minion kinds (combat.minion_reach)


def test_every_minion_claim_names_a_stat_the_minion_module_applies():
    skill, mod = cm.minion_claims()
    assert "base_skill_effect_duration" in skill and "display_minion_monster_type" not in skill
    assert "minion_damage_+%" in mod and "minion_maximum_life_+%" in mod


@pytest.mark.parametrize("stat, want", [
    ("display_passive_attribute_text", "attributes and requirements"),
    ("local_display_trigger_level_x_storm_cascade_on_attack", "triggers and meta skills"),
    ("local_display_nearby_enemies_cannot_crit", "auras, buffs and reservation"),
    ("local_weapon_implicit_hidden_%_base_damage_is_cold", "penetration and conversion"),
    ("base_physical_damage_reduction_rating_no_display", "damage taken, reflect and thorns"),
    ("display_skill_hits_with_both_weapons_when_dual_wielding", "accuracy, hit chance and weapon rules"),
    ("local_display_summon_harbinger_x_on_equip", "granted skills and slots"),
    ("display_statset_hide_usage_stats", cm.LIGHT_FAMILY), ("light_radius_+%", cm.LIGHT_FAMILY), ("dummy_stat_display_nothing", cm.LIGHT_FAMILY),
])
def test_a_display_word_does_not_hold_a_combat_stat_in_the_light_family(stat, want):
    assert cm.family_of(stat)[0] == want
    assert {f for _, f in cm.NOT_LIGHT} <= set(cm.FAMILY_PACKAGE)


def test_scope_wordings_take_the_family_of_their_entity_and_states_stay_conditions():
    pre = cm.OPEN_PREFIX
    assert cm.scope_family(pre + "for Minions") == "minions and companions"
    assert cm.scope_family(pre + "for Allies in your Presence; for Companions") == "minions and companions"
    assert cm.scope_family(pre + "for Attacks used by Totems") == "totems, ballistae and banners"
    assert cm.scope_family(pre + "for Hits against you") == "damage taken, reflect and thorns"
    assert cm.scope_family(pre + "for Minions; while no Mana is Reserved") == ""  # one open wording is a state: the unit is a condition
    assert cm.scope_family(pre + "for Minions; for Totems") == ""  # two entities: no single family
    assert cm.scope_family("") == ""


def test_damaging_ailment_stats_are_not_in_the_shock_family():
    assert cm.family_of("damaging_ailment_duration_+%")[0] == "damage over time"
    assert cm.family_of("support_x_+%_final", "more Damage with Damaging Ailments, freezes")[0] == "damage over time"
    assert cm.family_of("support_x_damage_over_time_+%_final", "more non-Ailment Damage over Time")[0] == "damage over time"
    assert cm.family_of("withered_on_hit_chance_%_for_every_100%_target_ailment_threshold")[0] == "bleeding and poison"
    for stat in ("your_slam_aftershock_chance_%", "sunder_shockwave_limit_per_cascade", "frost_wall_maximum_life"):  # names, not ailments
        assert cm.family_of(stat)[0] == "area, range and geometry"
    assert cm.family_of("shock_effect_+%")[0] == cm.family_of("chance_%_to_create_shocking_ground_on_shock")[0] == cm.SHOCK_FAMILY
    assert cm.family_of("ailment_effect_+%")[0] == cm.family_of("non_damaging_ailment_effect_+%")[0] == cm.SHOCK_FAMILY


def test_the_damage_over_time_rules_claim_what_they_read_and_never_lower_a_unit():
    from pob2opt.combat import dot_rules
    assert dot_rules.better(("modeled", "a", ""), ("partial", "b", "why")) == ("modeled", "a", "")
    assert dot_rules.better(("ignored", "", "x"), ("modeled_declared", "b", "why")) == ("modeled_declared", "b", "why")
    data = collection()
    dot = {"skills": {"Dot": [[], ["base_chaos_damage_to_deal_per_minute"]]}, "supports": {"Split": "split", "Refused": "stats not read: x"}}
    data["dot_rules"] = dot
    data["stats"]["faster_burn_%"] = {"row": srow("faster_burn_%"), "entry": None}
    data["skills"].append({"id": "Dot", "name": "Dot", "types": ["Spell", "Hit"], "stats": ["base_chaos_damage_to_deal_per_minute", "base_ignite_effect_+%"]})
    for name in ("Split", "Refused"):
        data["supports"].append({"id": name, "name": name, "modeled": False, "reasons": ["no modeled stat"],
                                 "stats": {"faster_burn_%": ["ignored", "x"]}})
    for domain in ("item", "rune", "flask"):
        data["mods"].append({"id": domain, "domain": domain, "kind": "x", "stats": ["faster_burn_%"], "granted": False})
    out = cm.analyse(data)
    assert find(out, "mods", "item", "faster_burn_%")["status"] == "modeled"
    assert find(out, "mods", "rune", "faster_burn_%")["status"] == "modeled"
    assert find(out, "mods", "flask", "faster_burn_%")["status"] == "missing"
    assert find(out, "supports", "Split", "faster_burn_%")["status"] == "modeled"
    assert find(out, "supports", "Refused", "faster_burn_%")["status"] == "ignored"
    assert find(out, "skills", "Dot", "base_chaos_damage_to_deal_per_minute")["status"] == "modeled_declared"
    assert find(out, "skills", "Dot", "base_ignite_effect_+%")["status"] == "missing"  # the skill's rows hold no value for it


def test_charge_and_rage_stats_are_claimed_from_the_uptime_model():
    """The charge and Rage stats `score_uptime` reads (#363) are imported from the engine; a Rage wording on a survival row is partial."""
    from pob2opt.combat import charge_economy, rage
    modeled, partial = cm.charge_claims()
    assert modeled == charge_economy.claims() and partial == charge_economy.partial_claims()
    assert modeled["max_frenzy_charges"] == charge_economy.READER and modeled["maximum_rage"] == rage.READER
    assert "declared" in partial["power_charge_on_block_%_chance"][1]
    root = Path(__file__).resolve().parents[2] / "pob2-optimizer" / "pob2opt"
    for reader in {*modeled.values(), *(r for r, _ in partial.values())}:
        assert (root / re.findall(r"[a-z_]+/[a-z_0-9]+\.py", reader)[0]).is_file(), reader
    assert cm.rage_wording("for Every 10 Rage") and cm.rage_wording("while at maximum Rage")
    assert not cm.rage_wording("per Frenzy Charge") and not cm.rage_wording("while moving")
