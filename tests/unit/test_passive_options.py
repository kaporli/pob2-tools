"""Switchable passive nodes (#289): class and ascendancy options in the passive reader."""
import json
import sys
from pathlib import Path

import pytest

from pob2opt.catalog import passives
from pob2opt.catalog.passives import SCHEMA_OPTIONS, load, node_modifiers, project_overrides, resolve_node
from pob2opt.domain.identity import content_hash

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import hand_stat_text  # noqa: E402
import check_switchable_pob  # noqa: E402

EVIDENCE = ROOT / "docs/evidence/P09/switchable"
EXCERPT_HASH = "01c87026cc90e1fcaf0e2e7349606d97c61e753a2df890a6d8f9558b3ba07e9d"

STATS = {1: [("damage_+%", 10)], 2: [("base_strength", 7)], 3: [("critical_strike_chance_+%", 5)], 4: [("accuracy_rating_+%", 8)]}


def _snapshot(options):
    nodes = [{"graph_id": g, "id": f"n{g}", "name": f"Node {g}", "stats": [[s, v] for s, v in st]}
             for g, st in sorted(STATS.items())]
    return {"schema": SCHEMA_OPTIONS, "sources": {"steam_build": 1}, "nodes": nodes,
            "stat_text": hand_stat_text.stat_text(sorted({s for st in STATS.values() for s, _ in st})),
            "overrides": options}


OPTIONS = {"characters": ["Witch", "Ranger"], "ascendancies": ["Witch3b", "Ranger1"],
           "class": [{"character": "Witch", "id": "Metadata/Characters/Int/IntFour", "node": 1, "to": 2}],
           "ascendancy": [{"ascendancy": "Witch3b", "node": 3, "to": 4}]}


def _index(options=OPTIONS):
    snap = _snapshot(options)
    return load(snap, content_hash(snap))


def _names(index, node, **kw):
    return [r["name"] for r in node_modifiers(index, [node], **kw)["rows"]]


def test_class_and_ascendancy_options_resolve():
    ix = _index()
    assert _names(ix, 1) == ["Damage"]                       # default reading: nothing switched
    assert _names(ix, 1, character="Witch") == ["Str"]
    assert _names(ix, 1, character="Ranger") == ["Damage"]   # a class without an option reads the node
    assert _names(ix, 3, character="Witch") == ["CritChance"]
    assert _names(ix, 3, character="Witch", ascendancy="Witch3b") == ["Accuracy"]
    assert _names(ix, 3, ascendancy="Ranger1") == ["CritChance"]
    assert node_modifiers(ix, [1], character="Witch")["rows"][0]["source"] == "passive:1"
    assert resolve_node(ix, 1) == 1 and resolve_node(ix, 1, "Witch") == 2 and resolve_node(ix, 2, "Witch") == 2


def test_class_option_wins_over_ascendancy_option():
    options = {**OPTIONS, "ascendancy": [{"ascendancy": "Witch3b", "node": 1, "to": 4}]}
    assert _names(_index(options), 1, character="Witch", ascendancy="Witch3b") == ["Str"]


def test_unknown_class_and_missing_options_refuse():
    ix = _index()
    with pytest.raises(ValueError, match="unknown class 'Sorceress'"):
        node_modifiers(ix, [1], character="Sorceress")
    with pytest.raises(ValueError, match="unknown ascendancy"):
        node_modifiers(ix, [1], ascendancy="Nope")
    plain = hand_stat_text.index(passives.project_passives(
        {"Stats": [{"Id": "damage_+%"}], "PassiveSkills": [
            {"Id": "a", "Name": "A", "PassiveSkillGraphId": 1, "Stats": [0], "Stat1Value": 5}]}))
    assert _names(plain, 1) == ["Damage"]
    with pytest.raises(ValueError, match="no node options"):
        node_modifiers(plain, [1], character="Witch")


def test_load_validates_options():
    for bad in ({**OPTIONS, "class": [{"character": "Witch", "node": 1, "to": 9}]},
                {**OPTIONS, "class": [{"character": "Nobody", "node": 1, "to": 2}]},
                {**OPTIONS, "class": OPTIONS["class"] * 2},
                {**OPTIONS, "class": [{"character": "Witch", "node": True, "to": 2}]},
                {"class": [], "ascendancy": []}):
        snap = _snapshot(bad)
        with pytest.raises(ValueError):
            load(snap, content_hash(snap))
    snap = _snapshot(OPTIONS)
    del snap["overrides"]
    with pytest.raises(ValueError, match="invalid or stale"):
        load(snap, content_hash(snap))
    snap = {**_snapshot(OPTIONS), "schema": passives.SCHEMA}
    with pytest.raises(ValueError, match="invalid or stale"):
        load(snap, content_hash(snap))


def test_schema_2_snapshot_loads_unchanged():
    snap = _snapshot(OPTIONS)
    del snap["overrides"]
    snap["schema"] = passives.SCHEMA
    ix = load(snap, content_hash(snap))
    assert ix.overrides is None and _names(ix, 1) == ["Damage"]


def _tables():
    chars = [{"Id": "Metadata/Characters/Int/IntFour", "Name": "Witch"}, {"Id": "R", "Name": "Ranger"}]
    nodes = [{"Id": f"n{g}", "Name": f"N{g}", "PassiveSkillGraphId": g, "Stats": []} for g in (10, 20, 30)]
    return {"PassiveSkills": nodes, "Characters": chars, "Ascendancy": [{"Id": "Witch3b"}],
            "ClassPassiveSkillOverrides": [{"CharacterToOverrideFor": 0, "SkillToOverride": 0, "Override": 1}],
            "AscendancyPassiveSkillOverrides": [{"AscendancyToOverrideFor": 0, "SkillToOverride": 1, "Override": 2}]}


def test_project_overrides_reads_graph_ids():
    assert project_overrides(_tables()) == {
        "characters": ["Witch", "Ranger"], "ascendancies": ["Witch3b"],
        "class": [{"character": "Witch", "id": "Metadata/Characters/Int/IntFour", "node": 10, "to": 20}],
        "ascendancy": [{"ascendancy": "Witch3b", "node": 20, "to": 30}]}
    bad = _tables()
    bad["ClassPassiveSkillOverrides"][0]["Override"] = 99
    with pytest.raises(ValueError):
        project_overrides(bad)


def _excerpt():
    snap = json.loads((EVIDENCE / "passives_options_excerpt.json").read_text(encoding="utf-8"))
    return load(snap, EXCERPT_HASH)


def test_client_node_17973_is_living_death_for_a_witch():
    ix = _excerpt()
    assert ix.overrides["class"]["Witch"][17973] == 48926
    assert ix[48926]["name"] == "Living Death"
    rows = node_modifiers(ix, [17973], character="Witch")["rows"]
    assert [(r["name"], r["value"], r["requires"]) for r in rows] == [
        ("Life", 15, ("for Minions",)), ("MinionReviveSpeed", 15, ())]
    for other in (None, "Sorceress", "Ranger", "Templar"):
        assert [(r["name"], r["value"]) for r in node_modifiers(ix, [17973], character=other)["rows"]] == [
            ("EnergyShieldRecharge", 12)]


def test_client_options_counts():
    ix = _excerpt()
    assert {c: len(d) for c, d in ix.overrides["class"].items() if d} == {
        "Druid": 20, "Duelist": 30, "Huntress": 18, "Marauder": 32, "Mercenary": 30, "Monk": 35, "Shadow": 35,
        "Warrior": 32, "Witch": 23}
    assert {c: len(d) for c, d in ix.overrides["ascendancy"].items() if d} == {"Witch3b": 13}
    assert not ({n for d in ix.overrides["class"].values() for n in d}
                & {n for d in ix.overrides["ascendancy"].values() for n in d})


def test_default_reading_ignores_options():
    """Without a class the rows are what they were before options existed, for every node of the excerpt."""
    ix = _excerpt()
    for g in sorted(ix):
        assert node_modifiers(ix, [g])["rows"] == node_modifiers(ix, [g], character=None, ascendancy=None)["rows"]
        assert [r["source"] for r in node_modifiers(ix, [g], character="Witch")["rows"]] == [
            f"passive:{g}"] * len(node_modifiers(ix, [g], character="Witch")["rows"])


def test_pob_oracle_replay():
    """The saved PoB results (PoB 0.26.0) against the excerpt: exit 0, no problems."""
    assert check_switchable_pob.main([
        "--excerpt", str(EVIDENCE / "passives_options_excerpt.json"), "--excerpt-hash", EXCERPT_HASH,
        "--pob-results", str(EVIDENCE / "pob_switchable.json")]) == 0


def test_collect_passes_the_class_through():
    import inspect
    from pob2opt.combat import modifiers
    sig = inspect.signature(modifiers.collect)
    assert sig.parameters["character"].default is None and sig.parameters["ascendancy"].default is None
