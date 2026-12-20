"""EvaluationResult schema version 2: the G3M model tier and the G3 empirical tier (#132 item 1).

Contract work. Version 1 results keep their meaning and bytes; the version 2 form adds
``acceptance_tier`` and ``observation_ids`` and refuses a G3 claim without observations.
Fixtures are synthetic placeholders, not game data.
"""

from __future__ import annotations

from copy import deepcopy

import pytest
from objective_fixtures import CASES

from pob2opt.domain import RECORD_TYPES, from_jsonable, to_jsonable
from pob2opt.domain.absent import ABSENT
from pob2opt.domain.enums import AcceptanceTier, ValidationLabel
from pob2opt.domain.migrate import upgrade_evaluation_result
from pob2opt.domain.records import supported_schema_versions
from pob2opt.domain.schemas import UnknownSchemaVersion, check_schema_version
from pob2opt.domain.validation import RecordIndex, validate_record
from pob2opt.evaluation import workloads

KIND = "evaluation_result"


def v1(**changes):
    payload = deepcopy(CASES[KIND]["valid"])
    payload.update(changes)
    return payload


def v2(tier="G3M", validation="model_estimate", observation_ids=(), **changes):
    return v1(schema_version=2, acceptance_tier=tier, validation=validation,
              observation_ids=list(observation_ids), **changes)


def codes(payload):
    return {e.code for e in validate_record(payload, kind=KIND).errors}


def test_versions_one_and_two_are_read_and_three_is_not():
    assert supported_schema_versions(KIND) == (1, 2)
    assert check_schema_version(2, KIND) == 2
    with pytest.raises(UnknownSchemaVersion):
        check_schema_version(3, KIND)


def test_version_one_is_unchanged_and_cannot_carry_tier_fields():
    assert validate_record(v1(), kind=KIND).ok
    assert "schema_violation" in codes(v1(acceptance_tier="G3M"))
    assert "schema_violation" in codes(v1(observation_ids=[]))
    record = from_jsonable(RECORD_TYPES[KIND], v1())
    assert record.acceptance_tier is ABSENT and record.observation_ids is ABSENT
    assert to_jsonable(record) == v1()


def test_version_two_requires_both_fields():
    for key in ("acceptance_tier", "observation_ids"):
        payload = v2()
        del payload[key]
        assert "schema_violation" in codes(payload)


def test_a_model_result_is_g3m_without_any_observation():
    assert validate_record(v2(), kind=KIND).ok
    assert validate_record(v2(tier=None, validation="synthetic_only"), kind=KIND).ok
    assert validate_record(v2(tier=None, validation="stale"), kind=KIND).ok


def test_the_workload_result_labels_are_the_contract_values():
    assert workloads.TIER == AcceptanceTier.G3M.value
    assert workloads.VALIDATION == ValidationLabel.MODEL_ESTIMATE.value


def test_gameplay_validated_without_g3_and_observations_is_refused():
    assert codes(v2(tier=None, validation="gameplay_validated")) == {
        "unevidenced_gameplay_validation"}
    assert codes(v2(tier="G3M", validation="gameplay_validated")) == {
        "unevidenced_gameplay_validation", "tier_label_mismatch"}
    assert codes(v2(tier="G3", validation="gameplay_validated")) == {
        "g3_without_observation"}
    assert codes(v2(tier="G3", validation="model_estimate",
                    observation_ids=["obs-x"])) >= {"tier_label_mismatch"}


def test_g3_observations_must_resolve_to_observation_records():
    observation = from_jsonable(RECORD_TYPES["observation"],
                                deepcopy(CASES["observation"]["valid"]))
    scenario = from_jsonable(RECORD_TYPES["scenario_spec"],
                             deepcopy(CASES["scenario_spec"]["valid"]))
    payload = v2(tier="G3", validation="gameplay_validated",
                 observation_ids=[observation.observation_id])
    assert "g3_without_observation" not in codes(payload)

    def unresolved(index):
        report = validate_record(payload, kind=KIND, index=index)
        return {e.code for e in report.errors
                if e.field_path.startswith("/observation_ids")}

    assert unresolved(RecordIndex().add(observation)) == set()
    assert unresolved(RecordIndex()) == {"unresolved_reference"}
    # a record of another kind with that id does not count as an observation
    payload["observation_ids"] = [scenario.record_id]
    assert unresolved(RecordIndex().add(scenario)) == {"unresolved_reference"}


def test_g3m_needs_the_model_label():
    assert "tier_label_mismatch" in codes(v2(tier="G3M", validation="synthetic_only"))


@pytest.mark.parametrize("changes", [
    {"legality": "unknown"}, {"legality": "illegal"}, {"coverage": "unsupported"},
    {"status": "timeout"},
])
def test_a_critical_unknown_blocks_the_tier(changes):
    assert "tier_without_coverage" in codes(v2(**changes))


def test_partial_coverage_needs_its_gaps_to_hold_a_tier():
    assert validate_record(v2(coverage="partial"), kind=KIND).ok
    assert "partial_tier_without_gap" in codes(v2(coverage="partial", gap_ids=[]))


# ------------------------------------------------------------- migration ===

def upgraded(**changes):
    old = from_jsonable(RECORD_TYPES[KIND], v1(**changes))
    return old, upgrade_evaluation_result(old, record_id="up-1", evaluation_id="up-1")


def test_the_upgrade_keeps_the_old_record_and_gives_new_ids():
    old, new = upgraded(validation="model_estimate")
    assert old.schema_version == 1 and old.acceptance_tier is ABSENT
    assert (new.schema_version, new.record_id, new.evaluation_id) == (2, "up-1", "up-1")
    assert new.observation_ids == []
    assert new.cache_key == old.cache_key and new.metrics == old.metrics
    with pytest.raises(ValueError):
        upgrade_evaluation_result(new, record_id="x", evaluation_id="x")


def test_a_model_estimate_becomes_g3m_and_validates():
    _, new = upgraded(validation="model_estimate")
    assert new.acceptance_tier is AcceptanceTier.G3M
    assert validate_record(to_jsonable(new), kind=KIND).ok


def test_synthetic_and_stale_get_no_tier():
    for label in ("synthetic_only", "stale"):
        _, new = upgraded(validation=label)
        assert new.acceptance_tier is None and new.validation.value == label
        assert validate_record(to_jsonable(new), kind=KIND).ok


def test_an_unevidenced_gameplay_claim_is_not_carried_into_g3():
    _, new = upgraded(validation="gameplay_validated")
    assert new.acceptance_tier is None
    assert new.validation is ValidationLabel.STALE
    assert new.observation_ids == []
    assert validate_record(to_jsonable(new), kind=KIND).ok


def test_a_model_estimate_that_cannot_hold_a_tier_stays_untiered():
    for changes in ({"legality": "unknown"}, {"coverage": "unsupported"}):
        _, new = upgraded(validation="model_estimate", **changes)
        assert new.acceptance_tier is None
        assert new.validation is ValidationLabel.MODEL_ESTIMATE
        assert validate_record(to_jsonable(new), kind=KIND).ok


# ------------------------------------------------- observations only with G3 ===

def g3(ids):
    return v2(tier="G3", validation="gameplay_validated", observation_ids=ids)


@pytest.mark.parametrize("tier,label", [("G3M", "model_estimate"), (None, "model_estimate"),
                                        (None, "synthetic_only"), (None, "stale")])
def test_observations_without_g3_are_refused(tier, label):
    payload = v2(tier=tier, validation=label, observation_ids=["obs-1"])
    assert "observation_without_g3" in codes(payload)


def test_g3_with_observations_does_not_raise_the_new_error():
    assert "observation_without_g3" not in codes(g3(["obs-1"]))


def test_duplicate_observation_ids_are_refused():
    assert "duplicate_observation_id" in codes(g3(["obs-1", "obs-1"]))
    assert "duplicate_observation_id" not in codes(g3(["obs-1", "obs-2"]))


@pytest.mark.parametrize("ids", [[""], ["obs-1", ""]])
def test_empty_observation_ids_are_refused_without_an_index(ids):
    assert "empty_observation_id" in codes(g3(ids))
    assert "empty_observation_id" in codes(v2(tier="G3M", observation_ids=ids))
