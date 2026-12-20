"""Protocol bundle `p09-flicker-v2` (#132 items 3 and 4, #89 items 2 to 4): offline load, history preserved, no silent default."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from objective_fixtures import CASES
from workload_fixtures import STRONG, client_data

from client_constants_fixture import RULES
from pob2opt.domain import RECORD_TYPES, from_jsonable
from pob2opt.domain.enums import AcceptanceTier, ValidationLabel
from pob2opt.domain.identity import content_hash
from pob2opt.domain.validation import validate_record
from pob2opt.evaluation import workloads

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import p09_protocol_v2 as proto  # noqa: E402

V1 = ROOT / "benchmarks" / "p09-flicker-v1"
V1_SUITE_HASH = "c1652b4cac4214c5dc720562b145e6099ba36528fa3ac0807872d346067a260d"
V1_FILES = {"protocol.md": "5ec6f6400d1e00d6b3150267e766f65ff0050e324cde9197b5b50cc5d0264b17",
            "scenarios.json": "e7db8d66e047450d3d8b67e0f2c254a2def18bd5f76614c6741da0f374eabad2",
            "references.json": "d063c88d22fffe495b05f7b509ad4ca691d6dfda369a83924282d40cd1cde4e8",
            "suite.json": "4c1d0d94305a954952d4b39fa27562d6d95a3725c013ffbed473653b6ba10f5d"}
BENCHMARK_HASH = "b89a46a01aecc2270b845e0e9a8bb862c87232bc62408262c54729cfdffb1f9a"
SET_HASH = "fd80e0b081f0da3240d91685410becadb3c5cb76a4bc08360feeb77b2283e347"


@pytest.fixture(scope="module")
def suite():
    return proto.verify()


def load():
    return json.loads(proto.SUITE.read_text(encoding="utf-8"))


def test_the_committed_suite_is_what_the_generator_writes(suite):
    assert proto.build() == suite


def test_v1_is_preserved_byte_for_byte_and_recorded_in_v2(suite):
    assert {n: proto.sha256_of(V1 / n) for n in V1_FILES} == V1_FILES
    assert {n: r["sha256"] for n, r in suite["supersedes"]["files"].items()} == V1_FILES
    assert suite["supersedes"]["suite_hash"] == V1_SUITE_HASH
    assert json.loads((V1 / "suite.json").read_text(encoding="utf-8"))["suite_hash"] == V1_SUITE_HASH
    assert suite["suite_hash"] != V1_SUITE_HASH and suite["suite_id"] == "p09-flicker-v2"


def test_the_four_workloads_bind_to_the_pinned_set(suite):
    assert suite["workload_set"]["set_hash"] == SET_HASH == workloads.workload_set()["set_hash"]
    ids = [w["id"] for w in suite["workloads"]]
    assert ids == ["p09-model-clear-dense", "p09-model-clear-spread", "p09-model-boss-open", "p09-model-boss-phased"]
    assert [w["kind"] for w in suite["workloads"]] == ["clear", "clear", "boss", "boss"]
    assert {w["replaces_v1_scenario"] for w in suite["workloads"]} == {
        "p09-flk-clear-dense", "p09-flk-clear-spread", "p09-flk-boss-short", "p09-flk-boss-sustained"}
    assert {w["id"]: w["workload_hash"] for w in suite["workloads"]} == {w.id: w.hash for w in workloads.WORKLOADS}


def test_initial_states_are_exact_and_resolved_from_the_client_captures(suite):
    data = client_data()
    for entry in suite["workloads"]:
        wl = workloads.BY_ID[entry["id"]]
        state = entry["initial_state"]
        assert state["clock_us"] == 0
        assert state["target_life_each"] == workloads.life(wl, data) > 0
        assert state["attack_interval_us"] == workloads.interval_us(wl, data)
        assert state["resistances_percent"] == workloads.resistances(wl, data)
        assert [[t["name"], t["x"], t["y"]] for t in state["targets_per_stop"]] == wl.positions()
        assert all(t["life"] == state["target_life_each"] for t in state["targets_per_stop"])
    phased = next(e for e in suite["workloads"] if e["id"] == "p09-model-boss-phased")
    windows = phased["initial_state"]["targets_per_stop"][0]["targetable"]
    assert len(windows) == 3 and all(a < b for a, b in windows)
    open_boss = next(e for e in suite["workloads"] if e["id"] == "p09-model-boss-open")
    assert len(open_boss["initial_state"]["targets_per_stop"][0]["targetable"]) == 1


def test_thresholds_and_timeout_match_the_workload_definitions(suite):
    for entry in suite["workloads"]:
        wl = workloads.BY_ID[entry["id"]]
        t = entry["thresholds"]
        assert (t["min_life_percent_of_maximum"], t["timeout_s"], t["hit_horizon_s"]) == (
            wl.value("threshold_min_life_pct"), wl.value("threshold_timeout_s"), wl.value("hit_horizon_s"))
        assert entry["timeout_rule"] and entry["completion_event"]


def test_the_benchmark_is_carried_unchanged_with_its_windows_and_method(suite):
    b = suite["benchmark"]
    assert b["definition_hash"] == BENCHMARK_HASH
    assert b["windows_s"] == {"sustained": [0.0, 120.0], "burst": [0.0, 5.0]}
    assert b["method"]["primary"] == b["method"]["community_method_id"] == "pob-community-v2"
    assert b["timeout_rule"].startswith("fixed window of 120 s")
    assert "only" in b["scope_rule"] and "not extended" in b["scope_rule"]
    assert b["initial_state"]["resources"] == {"power_charges": 0, "combo": 0, "energy_shield": "full", "mana": "full"}
    assert b["gameplay_validated"] is False


def test_tiers_are_g3m_and_never_gameplay_validated(suite):
    assert suite["tier"] == AcceptanceTier.G3M.value and suite["gameplay_validated"] is False
    for w in suite["workloads"]:
        assert w["tier"] == AcceptanceTier.G3M.value
        assert w["validation"] == ValidationLabel.MODEL_ESTIMATE.value
        assert w["gameplay_validated"] is False
        assert "not actual map completion time" in w["label"]
    assert "tier G3" in suite["not_usable_for"][1]
    assert "gameplay_validated" not in json.dumps(suite).replace('"gameplay_validated": false', "").replace(
        "gameplay_validated label", "")


def test_no_owner_recording_or_encounter_name_is_a_prerequisite(suite):
    text = json.dumps({"workloads": suite["workloads"], "workload_set": suite["workload_set"]}).lower()
    for word in ("recording", "q11", "owner", "observation", "clip"):
        assert word not in text
    assert suite["no_recording_prerequisite"]
    assert "not a prerequisite" in proto.PROTOCOL.read_text(encoding="utf-8").lower()


def test_the_reference_slots_are_honest(suite):
    b = suite["benchmark"]["reference"]
    assert b["status"] == "candidate_owner_approval_pending" and b["gap_id"] == "gap-p09-t011-reference-result"
    assert b["diagnostic_result"]["status"] == "not_eligible_diagnostic"
    assert len(b["diagnostic_result"]["evaluation_id"]) == 64
    assert len(b["candidate_build"]["configuration_sha256"]) == 64
    c = b["candidate_result"]
    assert len(c["build_hash"]) == 64 and c["ranked"] is False and c["charge_method"] == ["pob-community-v2", 5]
    assert set(c["assumption_sets"]) == {"set_a", "set_b"} and "neither is chosen" in c["choice"]
    for v in c["assumption_sets"].values():
        assert len(v["result_hash"]) == 64 and v["ranked"] is False
    for w in suite["workloads"]:
        ref = w["reference"]
        assert ref["status"] == "invented_software_fixture_not_a_reference"
        assert len(ref["build_hash"]) == len(ref["result_hash"]) == 64


def test_the_seed_reference_attempt_is_a_candidate_pending_approval(suite):
    ra = suite["reference_attempt"]
    assert ra["status"] == "candidate_reference_coverage_below_threshold" and ra["recorded_as_reference"] is None
    assert "owner approval pending" in ra["label"]
    assert ra["seed_facts"] == {"items": 18, "unique_items": 10, "items_with_client_mod_ids": 0, "allocated_passives": 126,
                                "chaos_inoculation_allocated": True}
    assert ra["gap_id"] == "gap-p09-t011-reference-result" and ra["mapping"] and ra["diagnostic_not_a_reference"]
    assert ra["main_skill"]["charge_method"] == ["pob-community-v2", 5]
    assert set(ra["assumption_sets"]) == {"set_a", "set_b"} and "neither chosen" in ra["label"]
    assert ra["assumption_sets"]["set_a"]["declared"]["conditions"] == []
    assert "while on Full Life" in ra["assumption_sets"]["set_b"]["declared"]["conditions"] and ra["set_b_assumptions"]
    for st in ra["assumption_sets"].values():
        bm = st["benchmark_flicker_sustained_v1"]
        assert st["ranked"] is False
        assert bm["status"] == "ok" and bm["uses_in_sustained"] > 1 and len(bm["result_hash"]) == 64
        assert bm["sustained_dps"] > 0 and bm["burst_dps"] > 0
    assert ra["refusals"]["tree_connected"] == "refused" and ra["refusals"]["item_quality"]
    per = ra["model_tier_workload_diagnostics"]
    assert "NOT p09-flicker-v2" in per["label"]
    for k in ("set_a", "set_b"):
        assert set(per["per_set"][k]) == {w["id"] for w in suite["workloads"]}
    assert ra["diagnostic_not_a_reference"]["ranked"] is False
    for w in suite["workloads"]:
        assert "approved" not in w["reference"]["status"].replace("not_a_reference", "")


def test_every_v1_gap_is_reconciled_and_none_is_weakened(suite):
    v1 = json.loads((V1 / "suite.json").read_text(encoding="utf-8"))
    gaps = {g["gap_id"]: g for g in suite["gaps"]}
    assert set(gaps) == set(v1["open_gaps"]) | set(v1["resolved_gaps"]) and len(gaps) == 30
    open_in_v1 = [g for g in gaps.values() if g["v1_status"] == "open"]
    assert len(open_in_v1) == 21
    carried = {g["gap_id"] for g in gaps.values() if g["model_tier"] == "carried_open"}
    assert len(carried) == 9 and "gap-p09-t011-reference-result" in carried
    assert {"gap-p09-t011-attribution-rules", "gap-p09-t011-patch-profile", "gap-p09-t011-config-conditions",
            "gap-p09-t011-hit-and-run-movement"} <= carried
    for g in open_in_v1:
        assert g["tier_g3"].startswith("open"), g["gap_id"]
    partly = {g for g, x in gaps.items() if x["model_tier"] == "partly_addressed"}
    assert partly == {"gap-p09-t011-survival-threshold", "gap-p09-t011-enemy-defenses", "gap-p09-t011-movement-model"}
    # the v1 records themselves were not edited
    assert proto.sha256_of(V1 / "scenarios.json") == V1_FILES["scenarios.json"]


def test_dependent_evaluations_are_listed_as_stale_and_left_unchanged(suite):
    files = {f["path"]: f for f in suite["invalidates"]["files"]}
    assert "docs/evidence/P07-T01/seed-evaluation.json" in files
    assert files["docs/evidence/P07-T01/seed-evaluation.json"]["evaluation_id"] == \
        "c2ad302cc3bfd9bd23d759b2903bbd9a8f417b567485aa674523a17e09c14504"
    assert any(p.startswith("docs/evidence/P06/seed-coverage-") for p in files)
    for f in files.values():
        assert f["status_under_v2"].startswith("stale")
        assert proto.sha256_lf(ROOT / f["path"]) == f["sha256_lf"]


# ---------------------------------------------------- loader: no silent default, tamper evidence

def corrupt(mutate, tmp_path):
    data = load()
    mutate(data)
    data["suite_hash"] = content_hash({k: v for k, v in data.items() if k != "suite_hash"})
    path = tmp_path / "suite.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.parametrize("key", [k for k in proto.REQUIRED_WORKLOAD_KEYS if k != "id"])
def test_a_missing_or_empty_required_workload_field_is_refused(key, tmp_path):
    for value in (None, ""):
        def mutate(d, key=key, value=value):
            d["workloads"][0][key] = value
        with pytest.raises(proto.ProtocolError, match="required field"):
            proto.verify(corrupt(mutate, tmp_path))

    def drop(d):
        del d["workloads"][1][key]
    with pytest.raises(proto.ProtocolError, match="required field"):
        proto.verify(corrupt(drop, tmp_path))


def test_an_edited_suite_fails_its_hash(tmp_path):
    data = load()
    data["workloads"][0]["thresholds"]["timeout_s"] += 1
    path = tmp_path / "suite.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(proto.ProtocolError, match="suite_hash"):
        proto.verify(path)


@pytest.mark.parametrize("mutate,match", [
    (lambda d: d["workloads"][0].update(workload_hash="0" * 64), "hash differs"),
    (lambda d: d["workloads"][0].update(gameplay_validated=True), "tier"),
    (lambda d: d["workloads"][0].update(validation="gameplay_validated"), "tier"),
    (lambda d: d.update(gameplay_validated=True), "tier or id"),
    (lambda d: d["benchmark"].update(definition_hash="1" * 64), "benchmark definition"),
    (lambda d: d["benchmark"]["windows_s"].update(sustained=[0.0, 60.0]), "benchmark windows"),
    (lambda d: d["benchmark"]["method"].update(primary="pob-cycle-v1"), "benchmark method"),
    (lambda d: d["supersedes"]["files"]["scenarios.json"].update(sha256="2" * 64), "v1 file changed"),
    (lambda d: d["workload_set"].update(set_hash="3" * 64), "workload set hash"),
    (lambda d: d["benchmark"]["reference"].update(status="approved"), "benchmark reference"),
    (lambda d: d["workloads"][0]["reference"].update(status="approved_reference"), "reference status"),
    (lambda d: d["gaps"][0]["assumption_keys"].append("no_such_key"), "unknown assumption key"),
    (lambda d: d["reference_attempt"].update(status="not_scored"), "reference attempt"),
    (lambda d: d["reference_attempt"]["seed_facts"].update(items=19), "seed facts"),
    (lambda d: d["invalidates"]["files"].pop(), "dependent evaluation list"),
])
def test_a_tampered_suite_is_refused(mutate, match, tmp_path):
    with pytest.raises(proto.ProtocolError, match=match):
        proto.verify(corrupt(mutate, tmp_path))


def test_a_fresh_worker_loads_the_protocol_offline(tmp_path):
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(ROOT / "pob2-optimizer"), str(ROOT / "tests")]))
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "p09_protocol_v2.py"), "--verify"], cwd=tmp_path, env=env,
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-500:]
    assert out.stdout.split()[:2] == ["ok", "p09-flicker-v2"]


# ---------------------------------------------------- model-only end to end, no Observation

def test_a_model_run_becomes_a_g3m_record_without_any_observation():
    wl = workloads.BY_ID["p09-model-clear-dense"]
    result = workloads.run(wl, STRONG, client_data(), RULES)
    assert result["tier"] == "G3M" and result["gameplay_validated"] is False
    payload = deepcopy(CASES["evaluation_result"]["valid"])
    payload.update(schema_version=2, validation=result["validation"], acceptance_tier=result["tier"], observation_ids=[],
                   coverage="supported", gap_ids=[])
    payload["metrics"]["survival"] = result["survival"]
    report = validate_record(payload, kind="evaluation_result")
    assert report.ok, report.errors
    record = from_jsonable(RECORD_TYPES["evaluation_result"], payload)
    assert record.acceptance_tier is AcceptanceTier.G3M and record.observation_ids == []
    payload["validation"] = "gameplay_validated"
    assert not validate_record(payload, kind="evaluation_result").ok
