"""#148 synthetic checks. No PoB, game install, network or character files."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pob2opt.chayula.catalog import (ADAPTED, TABLES, VERSIONS, CatalogError,
                                     dependency_hash, from_export, hashes,
                                     normalize, provenance, row, unknown_effects)
from pob2opt.catalog.entities import catalog_hash
from pob2opt.domain.enums import Compatibility
from pob2opt.domain.identity import canonical_text, content_hash
from pob2opt.domain.records import CatalogEntity

DIR = Path(__file__).resolve().parents[2] / "benchmarks" / "chayula" / "catalog"


def raw():
    return json.loads((DIR / "synthetic.json").read_text(encoding="utf-8"))


def expected():
    return json.loads((DIR / "expected.json").read_text(encoding="utf-8"))


def test_round_trip_and_pins():
    cat = normalize(raw())
    again = normalize(json.loads(canonical_text(cat)))
    assert again == cat and hashes(again) == hashes(cat)
    assert hashes(cat)["catalog"] == "9d13b40b21a8363b17d76f3b204d80576a5a4f25663d539e66dc91a832a6c412"
    want = expected()
    assert {t: len(r) for t, r in cat["tables"].items()} == want["table_sizes"]
    for ref, pin in want["pins"].items():
        assert provenance(cat, ref) == pin, ref
    assert unknown_effects(cat) == [tuple(x) for x in want["unknown_effects"]]
    for ref, value in want["known_values"].items():
        found = row(cat, ref)
        values = found["effects"] if "effects" in found else [found]
        assert any(all(e.get(k) == v for k, v in value.items()) for e in values), ref


def test_row_order_does_not_change_hashes():
    base, shuffled = raw(), raw()
    for rows in shuffled["tables"].values():
        rows.reverse()
    shuffled["inputs"].reverse()
    shuffled["provenance"].reverse()
    shuffled["tables"]["gem_levels"][0]["effects"].reverse()
    shuffled["tables"]["support_restrictions"][0]["requires"].reverse()
    assert normalize(shuffled) == normalize(base)
    assert hashes(normalize(shuffled)) == hashes(normalize(base))


def _node_value(t):
    t["nodes"][0]["effects"][0]["value"] = 13


def _edge(t):
    t["edges"][1]["b"] = "node.decay_small"


def _rule(t):
    t["rules"][0]["value"] = 6


def _roll(t):
    t["item_rolls"][0]["value"] = 32


def _level(t):
    t["gem_levels"][1]["effects"][1]["value"] = 8


def _unknown(t):
    t["nodes"][1]["unknown_effects"][0] = "changed"


def _restriction(t):
    t["support_restrictions"][0]["excludes"].append("tag.minion")


def _grant(t):
    t["grants"][0]["level"] = 2


@pytest.mark.parametrize("ref, change", [
    ("nodes/node.decay_small", _node_value),
    ("edges/edge.2", _edge),
    ("rules/rule.support_sockets", _rule),
    ("item_rolls/roll.ring_res", _roll),
    ("gem_levels/gem.herald_synth.l2", _level),
    ("nodes/node.notable_a", _unknown),
    ("support_restrictions/sup.1", _restriction),
    ("grants/grant.1", _grant),
])
def test_one_change_invalidates_only_its_dependents(ref, change):
    data = raw()
    change(data["tables"])
    before, after = normalize(raw()), normalize(data)
    assert hashes(after)["catalog"] != hashes(before)["catalog"]
    assert dependency_hash(after, [ref]) != dependency_hash(before, [ref])
    unrelated = ["nodes/node.small_b"]
    assert dependency_hash(after, unrelated) == dependency_hash(before, unrelated)


def test_provenance_is_not_compatibility():
    base = hashes(normalize(raw()))
    pinned = raw()
    pinned["provenance"][0]["sha256"] = "f" * 64
    moved = hashes(normalize(pinned))
    assert moved["provenance"] != base["provenance"]
    assert {k: moved[k] for k in ("catalog", "data", "compat")} == {
        k: base[k] for k in ("catalog", "data", "compat")}
    for key in VERSIONS:
        data = raw()
        data["versions"][key] = "other"
        if key == "game_patch":
            for source in data["inputs"]:
                source["game_patch"] = "other"
        changed = hashes(normalize(data))
        assert changed["compat"] != base["compat"], key
        assert changed["catalog"] != base["catalog"], key
        assert changed["data"] == base["data"] and changed["provenance"] == base["provenance"], key
    verdict = raw()
    verdict["compatibility"] = "verified"
    assert hashes(normalize(verdict))["catalog"] != base["catalog"]


def _set(path, value):
    def apply(data):
        *parents, key = path.split(".")
        target = data
        for part in parents:
            target = target[int(part)] if part.isdigit() else target[part]
        target[int(key) if key.isdigit() else key] = value
    return apply


def _drop(path):
    def apply(data):
        *parents, key = path.split(".")
        target = data
        for part in parents:
            target = target[int(part)] if part.isdigit() else target[part]
        del target[int(key) if key.isdigit() else key]
    return apply


def _append(table, extra):
    return lambda data: data["tables"][table].append(extra)


@pytest.mark.parametrize("change, message", [
    (_set("inputs.1.game_patch", "synthetic-0.2"), "inputs[1].game_patch"),
    (_drop("tables.item_rolls"), "tables.item_rolls: missing required table"),
    (_set("tables.extra", []), "tables.extra: unexpected table"),
    (lambda d: d["tables"]["nodes"].append(dict(d["tables"]["nodes"][0])),
     "tables.nodes[3].id: duplicate of [0]"),
    (_append("edges", {"id": "edge.3", "a": "node.notable_a", "b": "node.decay_small"}),
     "tables.edges[2]: duplicate of [0]"),
    (_set("tables.edges.0.a", "node.missing"), "tables.edges[0].a: unknown node"),
    (_set("tables.edges.0.b", "node.decay_small"), "tables.edges[0]: edge endpoints"),
    (_set("tables.nodes.0.effects.0.unit", "percent"), "tables.nodes[0].effects[0].unit"),
    (_set("tables.rules.0.value", True), "tables.rules[0].value"),
    (_set("tables.rules.0.value", float("nan")), "tables.rules[0].value"),
    (_set("tables.item_rolls.0.value", 36), "tables.item_rolls[0].value: outside"),
    (_set("tables.nodes.0.colour", "red"), "tables.nodes[0].colour: unexpected field"),
    (_set("tables.nodes.0.id", "Bad Id"), "tables.nodes[0].id: invalid identifier"),
    (_drop("provenance.0"), "provenance: no entry for nodes/node.decay_small"),
    (_set("provenance.0.row", "nodes/node.nope"), "provenance[0].row: unknown row"),
    (_set("provenance.0.input", "in.nope"), "provenance[0].input: unknown input"),
    (lambda d: d["provenance"].append(dict(d["provenance"][0])),
     "provenance[12].row: duplicate of [0]"),
    (_set("inputs.0.sha256", "abc"), "inputs[0].sha256"),
    (lambda d: d["inputs"].append(dict(d["inputs"][0])), "inputs[4].id: duplicate of [0]"),
    (_drop("versions.pob_tree"), "versions.pob_tree: missing"),
    (_set("versions.extra", "x"), "versions.extra: unexpected field"),
    (_set("versions.game_patch", "unknown"), "versions.game_patch: unresolved"),
    (_set("compatibility", "guess"), "compatibility: must be one of"),
    (_set("schema", "chayula.catalog.normalized/0"), "schema:"),
    (_drop("tables"), "tables: missing"),
])
def test_rejects_with_field_path(change, message):
    data = raw()
    change(data)
    with pytest.raises(CatalogError) as caught:
        normalize(data)
    assert any(message in error for error in caught.value.errors), caught.value.errors


def test_reports_every_problem_at_once():
    data = raw()
    data["inputs"][1]["game_patch"] = "synthetic-0.2"
    del data["tables"]["rules"]
    data["tables"]["nodes"].append(dict(data["tables"]["nodes"][0]))
    with pytest.raises(CatalogError) as caught:
        normalize(data)
    text = str(caught.value)
    for part in ("inputs[1].game_patch", "tables.rules: missing required table",
                 "tables.nodes[3].id: duplicate"):
        assert part in text


def test_unknown_effects_stay_queryable_and_hashed():
    cat = normalize(raw())
    assert ("nodes/node.notable_a",
            "Decay spreads to nearby enemies when this is unmodeled") in unknown_effects(cat)
    data = raw()
    data["tables"]["nodes"][1]["unknown_effects"] = []
    assert hashes(normalize(data))["data"] != hashes(cat)["data"]


def _entity(table, key, **raw_row):
    return CatalogEntity(entity_id="poe2/%s/%s" % (table, key),
                         display_names=[raw_row.get("name", "")] if raw_row.get("name") else [],
                         aliases=[], raw_reference=raw_row, rule_references=[])


def _export(patch="synthetic-0.1", kind="captured_rows", node_text="12% increased Decay"):
    entities = {
        "passive_nodes": [
            _entity("passive_nodes", 1, id=1, name="Decay Damage", sd=[node_text]),
            _entity("passive_nodes", 2, id=2, name="Big One", isNotable=True, sd=["b", "a"]),
        ],
        "passive_edges": [_entity("passive_edges", "1-2", **{"from": 1, "to": 2})],
        "granted_skills": [_entity("granted_skills", "HeraldSynth", costs=[
            {"level": 1, "resource": "Mana", "amount": 20},
            {"level": 2, "resource": "Mana", "amount": 24}])],
    }
    return SimpleNamespace(
        profile=SimpleNamespace(record_id="profile", patch_id=patch,
                                catalog_hash=catalog_hash(entities),
                                compatibility=Compatibility.PARTIAL),
        catalog=SimpleNamespace(patch_profile_id="profile",
                                catalog_hash=catalog_hash(entities), entities=entities),
        reader={"kind": kind})


def _parse(line):
    return ({"stat": "decay_damage", "value": 12, "unit": "pct"}
            if line.startswith("12%") else None)


def _adapt(export, **kw):
    return from_export(export, client_build="c1", pob_tree="t1", worker_revision="w1", **kw)


def test_adapter_maps_existing_export():
    export = _export()
    cat = _adapt(export, parse_effect=_parse)
    assert ADAPTED == ("nodes", "edges", "gem_levels")
    assert [r["id"] for r in cat["tables"]["nodes"]] == [
        "poe2/passive_nodes/1", "poe2/passive_nodes/2"]
    first, second = cat["tables"]["nodes"]
    assert first["effects"] == [{"stat": "decay_damage", "value": 12, "unit": "pct"}]
    assert (second["kind"], second["unknown_effects"]) == ("notable", ["a", "b"])
    assert cat["tables"]["edges"][0]["a"] == "poe2/passive_nodes/1"
    assert [r["id"] for r in cat["tables"]["gem_levels"]] == [
        "poe2/granted_skills/HeraldSynth/level/1", "poe2/granted_skills/HeraldSynth/level/2"]
    assert all(not cat["tables"][t] for t in TABLES if t not in ADAPTED)
    assert cat["versions"] == {"client_build": "c1", "game_patch": "synthetic-0.1",
                               "pob_tree": "t1", "worker_revision": "w1"}
    pin = provenance(cat, "nodes/poe2/passive_nodes/1")
    assert pin["kind"] == "captured_rows" and pin["locator"] == "poe2/passive_nodes/1"
    assert pin["sha256"] == content_hash(export.catalog.entities["passive_nodes"][0].raw_reference)
    assert pin["input_sha256"] == export.catalog.catalog_hash
    assert unknown_effects(_adapt(export)) != unknown_effects(cat)


def test_adapter_change_invalidates_dependents():
    before = _adapt(_export())
    after = _adapt(_export(node_text="13% increased Decay"))
    ref = "nodes/poe2/passive_nodes/1"
    assert dependency_hash(before, [ref]) != dependency_hash(after, [ref])
    other = ["nodes/poe2/passive_nodes/2"]
    assert dependency_hash(before, other) == dependency_hash(after, other)


def test_adapter_refuses_unresolved_patch_and_unknown_reader():
    with pytest.raises(CatalogError, match=r"versions\.game_patch: unresolved"):
        _adapt(_export(patch="unknown"))
    with pytest.raises(CatalogError, match=r"reader\.kind"):
        _adapt(_export(kind="live_guess"))

def test_reject_spliced_and_tampered_exports():
    export = _export()
    export.profile.record_id = "another-patch"
    with pytest.raises(CatalogError, match="catalog.patch_profile_id"):
        _adapt(export)
    export = _export()
    export.catalog.entities["passive_nodes"][0].raw_reference["sd"] = ["changed"]
    with pytest.raises(CatalogError, match="catalog.catalog_hash"):
        _adapt(export)


def test_synthetic_source_hashes():
    data = raw()
    entities = {table + "/" + r["id"]: r
                for table, rows in data["tables"].items() for r in rows}
    for source in data["inputs"]:
        payload = {}
        for pin in data["provenance"]:
            if pin["input"] == source["id"]:
                record = entities[pin["row"]]
                assert content_hash(record) == pin["sha256"]
                payload[pin["locator"]] = record
        assert content_hash(payload) == source["sha256"]


@pytest.mark.parametrize("flag", [{"isJewelSocket": True}, {"type": "ClassStart"},
                                   {"isMastery": True}, {"isAscendancyStart": True}])
def test_special_nodes_are_not_small_passives(flag):
    export = _export()
    export.catalog.entities["passive_nodes"][0].raw_reference.update(flag)
    export.catalog.catalog_hash = export.profile.catalog_hash = catalog_hash(export.catalog.entities)
    assert _adapt(export)["tables"]["nodes"][0]["kind"] == "other"
