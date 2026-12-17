import copy

import pytest

from pob2opt.chayula import reconcile as R


def rows():
    return {
        "nodes": {
            "n1": {"name": "Alpha", "kind": "notable", "effects": ["+10 life"]},
            "n2": {"name": "Beta", "kind": "small", "effects": ["+5 str"]},
        },
        "edges": {"e1": {"a": "n1", "b": "n2"}},
        "gem_levels": {"g1:1": {"gem": "g1", "level": 1, "costs": {"mana": 5}}},
        "grants": {"gr1": {"source": "item1", "skill": "g1", "level": 3}},
        "support_restrictions": {"s1": {"support": "s1", "requires": ["attack"], "excludes": ["spell"]}},
        "item_rolls": {"i1": {"level": 10, "ranges": [[1, 3]], "lines": ["Adds # damage"]}},
        "rules": {"r1": {"value": 4}},
    }


def tables_of(data):
    t = R.empty()
    for fam, items in data.items():
        for key, f in items.items():
            R.add(t, fam, key, f"src:{fam}/{key}", **copy.deepcopy(f))
    return t


def build(data=None, kind="captured_rows", patch="0.4.0"):
    data = rows() if data is None else data
    return R.snapshot(tables_of(data), source_hash="h-" + kind, patch=patch, kind=kind)


def pair(client_data=None, pob_data=None, **kw):
    return build(client_data, **kw), build(pob_data, kind="pob_engine")


def test_identical_sides_are_fully_supported_and_accounted():
    out = R.reconcile(*pair())
    assert out["patch_verified"] is True
    assert out["quarantine"] == {}
    assert out["supported"]["nodes"] == rows()["nodes"]
    assert out["supported"]["edges"] == rows()["edges"]
    assert out["accounted"] == 21
    assert out["families"]["nodes"] == dict(client=2, pob=2, equal=6, conflict=0, gap=0, required=6)
    for counts in out["families"].values():
        assert counts["equal"] == counts["required"]


def test_changed_value_is_a_field_level_conflict_and_quarantined():
    client = rows()
    client["nodes"]["n1"]["effects"] = ["+11 life"]
    out = R.reconcile(*pair(client_data=client))
    row = next(f for f in out["fields"] if f["path"] == "nodes/n1.effects")
    assert row["status"] == "conflict"
    assert row["unit"] == "native_stat"
    assert row["client"] == ["+11 life"] and row["pob"] == ["+10 life"]
    assert out["families"]["nodes"]["conflict"] == 1
    assert out["families"]["nodes"]["equal"] == 5
    assert out["quarantine"]["nodes/n1"] == ["conflict"]
    assert list(out["supported"]["nodes"]) == ["n2"]


def test_edge_to_quarantined_node_is_dropped_from_supported():
    client = rows()
    client["nodes"]["n1"]["name"] = "Changed"
    out = R.reconcile(*pair(client_data=client))
    assert out["quarantine"]["edges/e1"] == ["unverified_endpoint"]
    assert out["supported"]["edges"] == {}


def test_edge_with_unknown_endpoint_is_quarantined_even_if_both_sides_agree():
    data = rows()
    data["edges"]["e1"] = {"a": "n1", "b": "missing"}
    out = R.reconcile(*pair(data, copy.deepcopy(data)))
    assert out["quarantine"] == {"edges/e1": ["unverified_endpoint"]}
    assert "e1" not in out["supported"]["edges"]


def test_removed_edge_is_gap_on_both_fields():
    pob = rows()
    pob["edges"] = {}
    out = R.reconcile(*pair(pob_data=pob))
    assert out["families"]["edges"] == dict(client=1, pob=0, equal=0, conflict=0, gap=2, required=2)
    assert out["quarantine"]["edges/e1"] == ["gap"]
    assert out["supported"]["edges"] == {}
    assert out["renamed"] == []
    statuses = {f["path"]: f["status"] for f in out["fields"] if f["path"].startswith("edges/")}
    assert statuses == {"edges/e1.a": "gap", "edges/e1.b": "gap"}


def test_renamed_identity_is_reported_not_merged():
    client, pob = rows(), rows()
    extra = {"name": "Renamed", "kind": "small", "effects": ["+5 dex"]}
    client["nodes"]["old"] = copy.deepcopy(extra)
    pob["nodes"]["new"] = copy.deepcopy(extra)
    out = R.reconcile(*pair(client, pob))
    assert out["renamed"] == [["nodes", "old", "new"]]
    assert out["quarantine"]["nodes/old"] == ["gap"]
    assert out["quarantine"]["nodes/new"] == ["gap"]
    assert set(out["supported"]["nodes"]) == {"n1", "n2"}


def test_different_values_under_different_keys_are_not_a_rename():
    client, pob = rows(), rows()
    client["nodes"]["old"] = {"name": "X", "kind": "small", "effects": ["a"]}
    pob["nodes"]["new"] = {"name": "X", "kind": "small", "effects": ["b"]}
    out = R.reconcile(*pair(client, pob))
    assert out["renamed"] == []
    assert "nodes/old" in out["quarantine"] and "nodes/new" in out["quarantine"]


def test_nullable_value_is_a_gap_not_equal():
    client = rows()
    client["nodes"]["n2"]["effects"] = None
    out = R.reconcile(*pair(client_data=client))
    row = next(f for f in out["fields"] if f["path"] == "nodes/n2.effects")
    assert row["status"] == "gap"
    assert out["quarantine"]["nodes/n2"] == ["gap"]
    assert "n2" not in out["supported"]["nodes"]


@pytest.mark.parametrize("kind", ["synthetic_fixture", "pob_engine", "unknown"])
def test_non_captured_client_source_cannot_be_supported(kind):
    client = build(kind=kind)
    pob = build(kind="pob_engine")
    out = R.reconcile(client, pob)
    assert out["supported"] == R.empty()
    assert len(out["quarantine"]) == 8
    assert all("patch_or_provenance_unverified" in r for r in out["quarantine"].values())


def test_synthetic_pob_side_is_rejected():
    client = build()
    pob = build(kind="synthetic_fixture")
    out = R.reconcile(client, pob)
    assert out["supported"] == R.empty()
    assert all("patch_or_provenance_unverified" in r for r in out["quarantine"].values())


def test_patch_mismatch_or_blank_quarantines_everything():
    out = R.reconcile(build(patch="0.4.0"), build(kind="pob_engine", patch="0.3.0"))
    assert out["patch_verified"] is False
    assert out["supported"] == R.empty()
    out = R.reconcile(build(patch=""), build(kind="pob_engine", patch=""))
    assert out["patch_verified"] is False
    assert out["supported"] == R.empty()


def test_empty_family_on_both_sides_is_one_accounted_gap():
    data = rows()
    data["rules"] = {}
    out = R.reconcile(*pair(data, copy.deepcopy(data)))
    assert out["families"]["rules"] == dict(client=0, pob=0, equal=0, conflict=0, gap=1, required=1)
    assert out["quarantine"]["rules"] == ["gap"]
    assert out["supported"]["rules"] == {}
    assert out["accounted"] == 21


def test_accounting_always_covers_every_required_field():
    client = rows()
    client["nodes"]["n1"]["effects"] = ["x"]
    client["rules"] = {}
    pob = rows()
    pob["grants"]["extra"] = {"source": "i", "skill": "s", "level": 1}
    out = R.reconcile(*pair(client, pob))
    for counts in out["families"].values():
        assert counts["equal"] + counts["conflict"] + counts["gap"] == counts["required"]
    assert out["accounted"] == sum(c["required"] for c in out["families"].values())
    assert len(out["fields"]) == out["accounted"]


def test_quarantined_values_never_reach_supported():
    client = rows()
    client["gem_levels"]["g1:1"]["costs"] = {"mana": 6}
    client["rules"]["r1"]["value"] = 5
    out = R.reconcile(*pair(client_data=client))
    assert out["supported"]["gem_levels"] == {}
    assert out["supported"]["rules"] == {}
    assert set(out["quarantine"]) == {"gem_levels/g1:1", "rules/r1"}
    assert set(out["supported"]["nodes"]) == {"n1", "n2"}


def test_identical_duplicate_observation_is_deduplicated():
    t = R.empty()
    f = {"value": 1}
    R.add(t, "rules", "r1", "a", **f)
    R.add(t, "rules", "r1", "b", **f)
    assert t["rules"]["r1"]["sources"] == ["a", "b"]
    assert "ambiguous" not in t["rules"]["r1"]


def test_conflicting_duplicate_is_ambiguous_and_quarantined():
    client_t = tables_of(rows())
    R.add(client_t, "rules", "r1", "second", value=99)
    assert client_t["rules"]["r1"]["ambiguous"] is True
    client = R.snapshot(client_t, source_hash="h", patch="0.4.0", kind="captured_rows")
    out = R.reconcile(client, build(kind="pob_engine"))
    assert out["quarantine"]["rules/r1"] == ["ambiguous_identity"]
    assert out["supported"]["rules"] == {}


@pytest.mark.parametrize("key,source,fields", [
    ("", "s", {"value": 1}),
    ("r1", "", {"value": 1}),
    ("r1", "s", {}),
    ("r1", "s", {"value": 1, "extra": 2}),
])
def test_add_rejects_invalid_identity_locator_or_fields(key, source, fields):
    with pytest.raises(ValueError):
        R.add(R.empty(), "rules", key, source, **fields)


def test_snapshot_rejects_drifted_row_fields():
    t = tables_of(rows())
    del t["nodes"]["n1"]["values"]["kind"]
    with pytest.raises(ValueError, match="schema drift"):
        R.snapshot(t, source_hash="h", patch="p", kind="captured_rows")


def test_snapshot_rejects_row_without_sources():
    t = tables_of(rows())
    t["nodes"]["n1"]["sources"] = []
    with pytest.raises(ValueError, match="schema drift"):
        R.snapshot(t, source_hash="h", patch="p", kind="captured_rows")


def test_snapshot_rejects_missing_or_extra_family():
    t = tables_of(rows())
    del t["rules"]
    with pytest.raises(ValueError, match="required table mismatch"):
        R.snapshot(t, source_hash="h", patch="p", kind="captured_rows")
    t = tables_of(rows())
    t["bonus"] = {}
    with pytest.raises(ValueError, match="required table mismatch"):
        R.snapshot(t, source_hash="h", patch="p", kind="captured_rows")


def test_reconcile_rejects_drift_introduced_after_snapshot():
    client, pob = pair()
    client["tables"]["nodes"]["n1"]["values"]["extra"] = 1
    with pytest.raises(ValueError):
        R.reconcile(client, pob)


def test_reconcile_rejects_stale_snapshot_hash():
    client, pob = pair()
    client["tables"]["rules"]["r1"]["values"]["value"] = 123
    with pytest.raises(ValueError, match="stale"):
        R.reconcile(client, pob)


def test_reconcile_rejects_tampered_patch_or_kind_metadata():
    client, pob = pair()
    client["patch"] = "tampered"
    client["kind"] = "captured_rows"
    assert client["data_hash"]
    out_ok = R.snapshot(client["tables"], source_hash=client["source_hash"],
                        patch="tampered", kind="captured_rows")
    assert out_ok != client
    with pytest.raises(ValueError, match="stale"):
        R.reconcile(client, pob)
    client["data_hash"] = "0" * 8
    with pytest.raises(ValueError):
        R.reconcile(client, pob)


def test_expected_values_are_hardcoded_independent_of_generation():
    out = R.reconcile(*pair())
    assert out["schema"] == "chayula.reconcile/1"
    assert [f["unit"] for f in out["fields"] if f["path"].startswith("rules/")] == ["rule_specific"]
    assert sorted(out["families"]) == sorted(R.FIELDS)
