"""Tests for pob2opt.chayula.rules. Synthetic fixtures only, no client data."""
import json

import pytest

from pob2opt.chayula.rules import (
    ORDERS, RULE_NAMES, Register, RegisterError, UnsupportedRule,
    consumption_alternatives, consumption_trace)


def obs(i="syn-1", src="execution", ref="execution/synthetic.csv:7",
        value=1, patch="SYN-1"):
    return {"id": i, "patch": patch, "source_type": src,
            "reference": ref, "value": value}


def supported(*observations):
    return {"status": "supported", "units": "percent", "outcomes": ["damage"],
            "observations": list(observations) or [obs()], "assumptions": []}


def unknown(name):
    return {"status": "unknown", "units": "order", "outcomes": ["damage"], "references": [],
            "unresolved_orders": list(ORDERS) if name in ("consumption", "transfer") else [],
            "unknown": {"field": "order", "reason": "not observed"},
            "assumptions": ["tooltip suggests transfer first"]}


def doc():
    rules = {n: unknown(n) for n in RULE_NAMES}
    rules["application"] = supported()
    return {"schema_version": 1, "patch": {"id": "SYN-1", "verified": True},
            "rules": rules}


def app(d):
    return d["rules"]["application"]


# ---- fixture SYN-1: loading and lookup ----

def test_loads_supported_and_unknown_rules():
    reg = Register.load(doc())
    assert reg.patch == "SYN-1"
    assert reg.is_supported("application")
    entry = reg.require("application")
    assert entry["units"] == "percent"
    assert entry["outcomes"] == ("damage",)
    assert entry["observations"][0]["value"] == "1"
    assert not reg.is_supported("death")


@pytest.mark.parametrize("wrap", [json.dumps, lambda d: json.dumps(d).encode()])
def test_loads_from_json_text_and_bytes(wrap):
    assert Register.load(wrap(doc())).is_supported("application")


def test_unknown_rule_cannot_be_required_even_with_assumptions():
    reg = Register.load(doc())
    assert reg.rule("death")["assumptions"] == ("tooltip suggests transfer first",)
    with pytest.raises(UnsupportedRule, match="not observed"):
        reg.require("death")


def test_unlisted_rule_name_is_rejected():
    with pytest.raises(RegisterError):
        Register.load(doc()).rule("bogus")


# ---- fail-closed negatives ----

BAD = {
    "missing_rule": lambda d: d["rules"].pop("death"),
    "extra_rule": lambda d: d["rules"].update(bogus=unknown("bogus")),
    "extra_top_key": lambda d: d.update(x=1),
    "schema_2": lambda d: d.update(schema_version=2),
    "schema_true": lambda d: d.update(schema_version=True),
    "patch_unverified": lambda d: d["patch"].update(verified=False),
    "patch_verified_truthy": lambda d: d["patch"].update(verified="yes"),
    "patch_blank": lambda d: d["patch"].update(id=" "),
    "obs_patch_mismatch": lambda d: app(d)["observations"][0].update(patch="OTHER"),
    "client_text_only": lambda d: app(d)["observations"][0].update(source_type="client_text"),
    "no_observations": lambda d: app(d).update(observations=[]),
    "unknown_source_type": lambda d: app(d)["observations"][0].update(source_type="tooltip"),
    "reference_is_rule_name": lambda d: app(d)["observations"][0].update(reference="application"),
    "reference_not_pointer": lambda d: app(d)["observations"][0].update(reference="tooltip text"),
    "conflicting_values": lambda d: app(d)["observations"].append(obs("syn-2", value=2)),
    "text_contradicts_table": lambda d: app(d)["observations"].append(
        obs("syn-2", src="client_text", ref="tooltips.txt#3", value=2)),
    "duplicate_obs_id": lambda d: app(d)["observations"].append(obs("syn-1")),
    "assumption_on_supported": lambda d: app(d).update(assumptions=["guess"]),
    "extra_entry_key": lambda d: app(d).update(extra=1),
    "bad_status": lambda d: app(d).update(status="maybe"),
    "unknown_without_reason": lambda d: d["rules"]["death"]["unknown"].pop("reason"),
}


@pytest.mark.parametrize("name", BAD)
def test_invalid_register_is_never_loaded(name):
    d = doc()
    BAD[name](d)
    with pytest.raises(RegisterError):
        Register.load(d)


def test_client_text_may_accompany_but_not_replace_evidence():
    d = doc()
    app(d)["observations"].append(obs("syn-2", src="client_text", ref="tooltips.txt#3"))
    assert Register.load(d).is_supported("application")


@pytest.mark.parametrize("text", ['{"a": 1, "a": 2}', '{"schema_version": NaN}', "{"])
def test_bad_json_is_rejected(text):
    with pytest.raises(RegisterError):
        Register.load(text)


def test_register_and_entries_are_read_only():
    reg = Register.load(doc())
    with pytest.raises(AttributeError):
        reg.patch = "X"
    with pytest.raises(AttributeError):
        reg._rules = {}
    with pytest.raises(TypeError):
        reg.rule("application")["status"] = "unknown"
    with pytest.raises(TypeError):
        reg.rule("application")["observations"][0]["value"] = "2"


# ---- consumption order, fixture SYN-ORDER: 100 stored, 20 percent, 1 survivor ----

def test_transfer_before_consumption_gives_20():
    t = consumption_trace(100, "1/5", "transfer_then_consume")
    assert t["per_survivor"] == 20
    assert t["pool"] == 20
    assert t["steps"] == (("transfer", 100), ("consume", 0))
    assert t["stored_final"] == 0


def test_consumption_before_transfer_gives_0():
    t = consumption_trace(100, "1/5", "consume_then_transfer")
    assert t["per_survivor"] == 0
    assert t["pool"] == 0
    assert t["steps"] == (("consume", 0), ("transfer", 0))
    assert t["stored_final"] == 0


def test_alternatives_show_both_orders_and_name_no_winner():
    alt = consumption_alternatives(100, "1/5")
    assert tuple(alt) == ORDERS == ("transfer_then_consume", "consume_then_transfer")
    assert [alt[o]["per_survivor"] for o in ORDERS] == [20, 0]
    assert all(alt[o]["synthetic"] is True for o in ORDERS)
    assert not any("winner" in k for k in alt[ORDERS[0]])


def test_no_recipient_and_ambiguous_recipient():
    with pytest.raises(RegisterError):
        consumption_trace(100, "1/5", ORDERS[0], survivors=2)
    assert consumption_trace(100, "1/5", ORDERS[0], survivors=0)["per_survivor"] == 0


@pytest.mark.parametrize("args", [
    (100.0, "1/5", ORDERS[0]),
    (100, 0.2, ORDERS[0]),
    (True, "1/5", ORDERS[0]),
    (None, "1/5", ORDERS[0]),
    ("x", "1/5", ORDERS[0]),
    (-1, "1/5", ORDERS[0]),
    (100, "6/5", ORDERS[0]),
    (100, "-1/5", ORDERS[0]),
    (100, "1/5", "either_order"),
    (100, "1/5", None),
])
def test_trace_rejects_bad_inputs(args):
    with pytest.raises(RegisterError):
        consumption_trace(*args)


@pytest.mark.parametrize("survivors", [-1, True, 1.5, "1"])
def test_trace_rejects_bad_survivor_counts(survivors):
    with pytest.raises(RegisterError):
        consumption_trace(100, "1/5", ORDERS[0], survivors)


@pytest.mark.parametrize("src", ["client_table", "readable_source"])
def test_descriptions_do_not_attest_execution(src):
    d = doc()
    d["rules"]["application"] = supported(obs(src=src))
    with pytest.raises(RegisterError):
        Register.load(d)


def test_build_audit_has_no_supported_rules():
    from pathlib import Path
    p = Path(__file__).parents[2] / "benchmarks/chayula/rules/steam-27404403.json"
    r = Register.load(p.read_bytes())
    assert not r.verified
    for name in RULE_NAMES:
        assert r.rule(name)["units"] and r.rule(name)["outcomes"]
        with pytest.raises(UnsupportedRule):
            r.require(name)


def test_orders_and_observation_provenance_are_required():
    d = doc()
    d["rules"]["transfer"]["unresolved_orders"].pop()
    with pytest.raises(RegisterError):
        Register.load(d)
    d = doc()
    d["rules"]["transfer"]["references"] = ["tooltip"]
    with pytest.raises(RegisterError):
        Register.load(d)
    d = doc()
    app(d)["observations"][0]["reference"] = "client:nodes/1"
    with pytest.raises(RegisterError):
        Register.load(d)
