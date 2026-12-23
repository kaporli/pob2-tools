"""Stats classified as non_scoring or server_side (scripts/stat_status.py, #377)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(Path(__file__).parent)]
import coverage_map as cm  # noqa: E402
import stat_status as ss  # noqa: E402
from test_coverage_map import collection  # noqa: E402

GOOD = {"status": "non_scoring", "reason": "sound", "evidence": [{"kind": "executable", "ref": ["0x1"]}]}


def unit(stat, status):
    return {"stat": stat, "status": status, "reader": "r", "reason": ""}


@pytest.mark.parametrize("change", [
    {"evidence": []}, {"evidence": None}, {"evidence": [{"kind": "name", "ref": ["x"]}]},
    {"evidence": [{"kind": "table", "ref": []}]}, {"reason": " "}, {"status": "modeled"},
])
def test_a_stat_cannot_be_classified_without_a_reason_and_evidence(tmp_path, change):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"stats": {"a": {**GOOD, **change}}}), encoding="utf-8")
    with pytest.raises(ValueError, match="stat_status"):
        ss.load(path, closure=None)


SEARCHES = {"dump": {"terms": ["a"], "result": "no rule"},
            "executable": {"result": "one reader", "functions": ["0x1"]}}


def test_server_side_needs_the_dump_and_the_executable_search_with_their_results():
    entry = {**GOOD, "status": "server_side"}
    assert ss.check({"a": entry})
    assert not ss.check({"a": {**entry, "searches": SEARCHES}})
    for side, key in (("dump", "terms"), ("dump", "result"), ("executable", "result"), ("executable", "functions")):
        for blank in (None, "", " ", [], [""]):
            searches = {**SEARCHES, side: {**SEARCHES[side], key: blank}}
            assert ss.check({"a": {**entry, "searches": searches}}), (side, key, blank)


def test_blank_references_and_duplicate_keys_are_rejected(tmp_path):
    for ref in ("", "  ", [""], ["0x1", " "]):
        assert ss.check({"a": {**GOOD, "evidence": [{"kind": "table", "ref": ref}]}})
    path = tmp_path / "s.json"
    path.write_text('{"stats": {"a": %s, "a": %s}}' % (json.dumps(GOOD), json.dumps(GOOD)), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        ss.load(path, closure=None)


def test_an_unknown_stat_id_is_rejected(tmp_path):
    data = ss.read(ss.DATA)
    data["stats"]["no_such_stat"] = {**GOOD, "search": {"index": 1}}
    path = tmp_path / "s.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="no_such_stat"):
        ss.load(path)


def test_the_committed_walk_matches_the_data_and_holds_ids_only():
    data, closure = ss.read(ss.DATA), ss.read(ss.CLOSURE)
    assert not ss.check_closure(data, closure)
    text = ss.CLOSURE.read_text(encoding="utf-8")
    assert '"index"' not in text and '"0x' not in text and "verdicts" not in closure


def test_a_grant_rule_needs_the_grant_unit_of_its_modifier():
    rule = {**GOOD, "stat": "a", "entities": ["m1"], "needs_unit": "<grants a skill>"}
    have = [{**unit(s, "missing"), "entity": "m1"} for s in ("a", "<grants a skill>")]
    assert ss.apply(have, {}, rules=[rule])[0]["status"] == "non_scoring"
    with pytest.raises(ValueError, match="rests on"):
        ss.apply([{**unit("a", "missing"), "entity": "m1"}], {}, rules=[rule])


def test_a_client_name_in_a_stat_id_is_found(monkeypatch):
    import stat_status_build as build
    rows = {"KeywordPopups": [{"Term": "Widgets Lesson"}], "BuffDefinitions": [{"Name": "Skill"}], "ActiveSkills": [{"DisplayedName": None}]}
    monkeypatch.setattr(build, "table", lambda dump, name: rows[name])
    assert build.named_in(None, "maximum_widgets_lessons") == ["KeywordPopups: Widgets Lesson"]
    assert build.named_in(None, "skill_lesson_of_widgets") == []


@pytest.mark.parametrize("link", ["derived", "feeds"])
def test_a_stat_that_feeds_a_read_or_open_stat_cannot_be_classified(link):
    closure = {"stats": {"a": {"derived": [], "feeds": [], link: ["b"]}}}
    for units, claimed in (([unit("a", "missing"), unit("b", "missing")], set()),
                           ([unit("a", "missing"), unit("b", "modeled")], set()),
                           ([unit("a", "missing")], {"b"})):
        with pytest.raises(ValueError, match="a -> b"):
            ss.apply(units, {"a": GOOD}, claimed=claimed, closure=closure)
    ss.apply([unit("a", "missing"), unit("b", "missing")], {"a": GOOD, "b": GOOD}, closure=closure)


def test_a_converter_input_kept_open_cannot_be_moved_back():
    opened = ss.read(ss.CLOSURE)["open"]
    fed = {s: w["feeds"] for s, w in opened.items() if w["feeds"]}
    assert {"light_radius_+%", "item_found_quantity_+%_when_on_low_life", "base_item_found_rarity_+%"} <= set(fed)
    for stat, targets in fed.items():
        units = [unit(stat, "missing")] + [unit(t, "missing") for t in targets]
        with pytest.raises(ValueError, match="feed"):
            ss.apply(units, {stat: GOOD}, closure={"stats": {stat: {"derived": [], "feeds": targets}}})


@pytest.mark.parametrize("claims", ["aura_mod_claims", "aura_partial", "aura_skill_claims", "charge_claims"])
def test_the_coverage_map_rejects_a_classified_stat_in_an_aura_or_charge_claim(monkeypatch, claims):
    stat = "sound_on_kill_wolf_call"
    patched = {"aura_mod_claims": lambda: ({stat: "r"}, {}), "aura_partial": lambda: ({}, {stat: ("r", "why")}),
               "aura_skill_claims": lambda routes: {"effect": {stat: ("modeled", "r", "")}},
               "charge_claims": lambda: ({stat: "r"}, {})}[claims]
    monkeypatch.setattr(cm, "aura_mod_claims" if claims == "aura_partial" else claims, patched)
    with pytest.raises(ValueError, match=stat):
        cm.analyse(collection())


@pytest.mark.parametrize("status", ss.READ)
def test_a_stat_a_scorer_reads_cannot_be_classified(status):
    with pytest.raises(ValueError, match="reads"):
        ss.apply([unit("a", "missing"), unit("a", status)], {"a": GOOD})


def test_a_claimed_stat_cannot_be_classified():
    with pytest.raises(ValueError, match="reads"):
        ss.apply([unit("a", "missing")], {"a": GOOD}, claimed={"a"})


def test_only_unread_units_of_a_classified_stat_change():
    units = ss.apply([unit("a", s) for s in ss.OPEN] + [unit("b", "missing")], {"a": GOOD})
    assert [u["status"] for u in units] == ["non_scoring"] * len(ss.OPEN) + ["missing"]


# Ids engine code names without reading a number from them.
NAMED_NOT_READ = {
    "impale_art_variation", "impale_visuals_are_ice",  # combat/impale.py lists them among the stats it does not need
    "local_item_found_rarity_+%_per_rune_or_soul_core",  # catalog/item_properties.py scales it into a rarity row nothing consumes
    "support_scouring_flame_ignite_art_variation",  # catalog/dot_rules.py lists it among the support stats that change no damage
    "dummy_stat_display_nothing",  # catalog/campaign_rewards.py MARKER_STATS: marks an event and changes nothing
    # combat/minion_mods.py lists them among the stats that only change the skill panel or a frame
    "display_statset_hide_usage_stats", "hide_minion_frame", "command_skill_no_command_marker",
    # catalog/item_properties.py lists them among the stats of an item that no score needs
    "local_item_allow_modification_while_corrupted", "local_force_corruption_outcome_two_enchants", "corrupted_gem_experience_gain_+%",
    "skill_show_decay_indicator_when_enemies_have_X_decay",  # combat/ailments.py and dreamers_wrath_score.py print it in a note only
}


def test_every_committed_entry_has_evidence_and_no_engine_code_names_the_stat():
    stats = ss.load()
    assert stats
    stats = set(stats) | {r["stat"] for r in ss.load_rules()}
    # the engine reads a stat by its quoted id: none of the classified ids may appear in it
    source = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "pob2-optimizer" / "pob2opt").rglob("*.py"))
    assert not [s for s in stats - NAMED_NOT_READ - set(ss.HONOURED) if f'"{s}"' in source or f"'{s}'" in source]


def test_a_table_is_evidence_only_when_it_maps_art_or_lays_out_the_panel():
    import stat_status_build as build
    allowed = set(build.VISUAL_TABLES + build.PANEL_TABLES)
    refs = [r for e in ss.load().values() if e["status"] == "non_scoring"
            for x in e["evidence"] if x["kind"] == "table" for r in x["ref"]]
    assert refs and not [r for r in refs if r.split(".")[0] not in allowed]


def test_no_coverage_claim_names_a_classified_stat():
    claims = [cm.skill_claims(), cm.gear_claims(), *cm.flask_claims(), *cm.stun_claims(), *cm.elemental_claims(),
              *cm.timing_claims(), cm.spirit_claims(), *cm.leech_claims(), *cm.delivery_claims(), cm.trigger_claims(),
              *cm.minion_claims(), *cm.wrath_claims().values()]
    assert set(ss.load()) & set().union(*claims) <= set(ss.HONOURED)


@pytest.mark.parametrize("flag", sorted(ss.HONOURED))
def test_a_flag_the_engine_honours_keeps_the_claimed_units_and_settles_the_rest(flag):
    assert flag in ss.load()
    units = [{"stat": flag, "entity": str(i), "status": s, "reader": "", "reason": "x"} for i, s in enumerate(("modeled", "partial", *ss.OPEN))]
    got = [u["status"] for u in ss.apply(units, claimed={flag})]
    assert got == ["modeled", "partial"] + ["non_scoring"] * len(ss.OPEN)


def test_a_record_counts_discovered_apart_from_modeled():
    record = cm.aggregate(cm.analyse(collection()))
    for c in (*record["categories"].values(), record["overall"]):
        assert c["discovered_units"] >= c["modeled"]
    pins = {"steam_build": "1", "schema_sha256": "0" * 64, "snapshots": {n: "0" * 64 for n in cm.SNAPSHOT_NAMES}}
    record.update(schema=cm.SCHEMA, pins=pins)
    assert not cm.validate_record(record)
    record["overall"]["discovered_units"] += 1
    assert any("discovered" in p for p in cm.validate_record(record))


NO_READER = {"index_status": "no reference found", "unresolved_sites": 3, "description_entries": 0, "description_text": ""}


def server(**change):
    searches = {"dump": {"terms": ["a"], "result": "no rule"}, "executable": {"result": "no reader", "functions": []},
                "no_reader": {**NO_READER, **change}}
    return {**GOOD, "status": "server_side", "searches": searches}


def test_no_reader_is_a_search_result_only_without_a_reader_and_without_a_rule_text():
    assert not ss.check({"a": server()})
    for change in ({"index_status": "read in code"}, {"unresolved_sites": 0}, {"description_text": "10% more Damage"},
                   {"description_text": None}, {"description_entries": None}):
        assert ss.check({"a": server(**change)}), change
    data = {"stats": {"a": {**server(), "search": {"index": 1}}}}
    closure = {"stats": {"a": {"derived": [], "feeds": [], "read": True}}, "open": {}}
    assert any("no reader" in p for p in ss.check_closure(data, closure))


@pytest.mark.parametrize("stat", sorted(ss.HELD))
def test_a_stat_held_open_for_thin_evidence_cannot_be_added_back(stat):
    for entry in (GOOD, server()):
        assert any("held open" in p for p in ss.check({stat: entry}))


def test_a_unit_rule_reaches_only_the_entities_it_names():
    rule = {**GOOD, "stat": "a", "entities": ["m1"]}
    assert not ss.check_rules([rule])
    for bad in ({**rule, "entities": []}, {**rule, "entities": [" "]}, {**rule, "evidence": []}):
        assert ss.check_rules([bad]), bad
    assert ss.check_rules([rule, rule])
    units = [{**unit("a", "missing"), "entity": x} for x in ("m1", "m2")]
    assert [u["status"] for u in ss.apply(units, {}, rules=[rule])] == ["non_scoring", "missing"]
    with pytest.raises(ValueError, match="scoring path"):
        ss.apply([{**unit("a", "modeled"), "entity": "m1"}], {}, rules=[rule])
    with pytest.raises(ValueError, match="scoring path"):
        ss.apply([], {}, claimed=["a"], rules=[rule])


def test_an_excepted_entity_keeps_its_unit_open():
    stats = {"a": {**GOOD, "except": {"s2": "its own text states a rule"}}}
    assert not ss.check(stats)
    units = [{**unit("a", "missing"), "entity": x} for x in ("s1", "s2")]
    assert [u["status"] for u in ss.apply(units, stats)] == ["non_scoring", "missing"]
    for bad in ({" ": "why"}, {"s2": " "}):
        assert ss.check({"a": {**GOOD, "except": bad}}), bad
    assert set(ss.load()["display_statset_no_hit_damage"]["except"]) == {"RefutationPlayer"}


def test_a_wording_rests_on_the_stat_that_states_the_rule():
    import stat_status_build as build
    rules = {(r["stat"], r["needs_unit"]): r["entities"] for r in ss.load_rules() if r["stat"] in build.CARRIED}
    assert rules == {(s, c): ids for s, (_, carriers) in build.CARRIED.items() for c, ids in carriers.items()}


def test_new_executable_evidence_holds_no_address():
    import stat_status_build as build
    for stat, e in ss.load().items():
        for x in e["evidence"]:
            if x["kind"] == "executable":
                assert (stat in build.READERS) == any("0x" in r for r in x["ref"]), stat


def test_every_placeholder_modifier_rule_names_what_it_searched():
    rules = [r for r in ss.load_rules() if r["stat"] == "dummy_stat_display_nothing"]
    assert {r["status"] for r in rules} == set(ss.STATUSES)
    grant, server_rule = sorted(rules, key=lambda r: r["status"])
    assert not set(grant["entities"]) & set(server_rule["entities"])
    held = [x for x in server_rule["entities"] if x.startswith("UniqueDomhan")]  # rows UniqueSoulEntrapment holds
    assert len(held) == 24 and sorted(set(server_rule["entities"]) - set(held)) == [
        "UniqueInsanity1", "UniqueMutatedVaalHiddenNonStat", "UniqueMutatedVaalHiddenNonStat1"]


def test_the_attribute_choice_is_declared_and_the_ailment_flags_are_modeled():
    claims = cm.ailment_claims()
    assert "all_damage_can_poison" in claims and "base_ignite_effect_+%" not in claims
    data = collection()
    data["mods"] = [{"id": "m", "domain": "item", "kind": "prefix", "granted": False,
                     "stats": [cm.ANY_ATTRIBUTE, "all_damage_can_poison"]}]
    data["nodes"] = [{"id": 1, "kind": "normal", "stats": [cm.ANY_ATTRIBUTE], "granted_skill": False}]
    for stat in data["mods"][0]["stats"]:
        data["stats"].setdefault(stat, {"row": None, "entry": None})
    got = {(u["entity"], u["stat"]): u["status"] for u in cm.analyse(data)["units"] if u["entity"] in ("m", 1)}
    assert got == {("m", cm.ANY_ATTRIBUTE): "missing", ("m", "all_damage_can_poison"): "modeled",
                   (1, cm.ANY_ATTRIBUTE): "modeled_declared"}
