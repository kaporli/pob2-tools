"""#147 input manifest checks. Offline: no PoB, network or private files."""

import copy
import json
import re

import pytest

from pob2opt.chayula import inputs
from pob2opt.chayula.inputs import (InputError, Unresolved, approve, build_manifest, cost_of,
                                    generation, load_twin, make_signoff, manifest_digest,
                                    options, quest_reward, redact, unresolved, verify)


@pytest.fixture(scope="module")
def twin_dir(repo_root):
    return repo_root / "benchmarks" / "chayula" / "inputs"


@pytest.fixture(scope="module")
def protocol(repo_root):
    return json.loads((repo_root / "benchmarks/chayula/protocol.json").read_bytes())


@pytest.fixture()
def xml(twin_dir):
    return (twin_dir / "twin.xml").read_bytes()


@pytest.fixture()
def facts(twin_dir):
    return json.loads((twin_dir / "twin-facts.json").read_bytes())


@pytest.fixture()
def twin(twin_dir, protocol):
    return load_twin(twin_dir, protocol)


def code(exc_info):
    return exc_info.value.code


# ------------------------------------------------------------- reimport ===

def test_reimport_twice_is_identical(xml, facts, protocol):
    a = build_manifest(xml, facts, protocol, id="ci_twin")
    b = build_manifest(xml, json.loads(json.dumps(facts)), protocol, id="ci_twin")
    assert manifest_digest(a) == manifest_digest(b)
    assert a["save"]["allocations"] == b["save"]["allocations"]
    assert a["save"]["items"] == b["save"]["items"]
    assert a["save"]["gem_links"] == b["save"]["gem_links"]
    assert len(a["save"]["allocations"]) == 40 and a["save"]["regular_passives"] == 38
    assert a["save"]["items"]["item_1"]["lines"][4] == "+40 to maximum Life"


def test_node_order_is_not_identity_but_gem_order_is(xml, facts, protocol):
    base = build_manifest(xml, facts, protocol, id="ci_twin")
    nodes = re.search(rb'nodes="([0-9,]+)"', xml).group(1)
    shuffled = xml.replace(nodes, b",".join(reversed(nodes.split(b","))))
    assert shuffled != xml
    other = build_manifest(shuffled, facts, protocol, id="ci_twin")
    assert other["save"] == base["save"]
    assert other["source"] != base["source"]
    a = b'<Gem nameSpec="Rapid Attacks II" level="1" quality="0" enabled="true"/>'
    b = b'<Gem nameSpec="Efficiency II" level="1" quality="0" enabled="true"/>'
    swapped = xml.replace(a, b"@@").replace(b, a).replace(b"@@", b)
    assert swapped != xml
    assert build_manifest(swapped, facts, protocol, id="ci_twin")["save"] != base["save"]


def test_xml_rejects_dtd_and_duplicate_nodes(xml, facts, protocol):
    with pytest.raises(InputError) as e:
        build_manifest(b'<!DOCTYPE x [<!ENTITY a "b">]>' + xml, facts, protocol, id="ci_twin")
    assert code(e) == "xml"
    with pytest.raises(InputError) as e:
        build_manifest(xml.replace(b'nodes="900001,', b'nodes="900002,'), facts, protocol, id="ci_twin")
    assert code(e) == "xml"


# ------------------------------------------------------------- A and B ===

def test_dawn_absent_in_a_and_available_once_in_b(twin):
    assert options(twin, "A") == []
    (dawn,) = options(twin, "B")
    assert (dawn["name"], dawn["spirit"], dawn["cost"], dawn["quantity"], dawn["optional"]) == \
        ("Enfolding Dawn", 100, 0, 1, True)
    assert all("Enfolding Dawn" not in line for item in twin["save"]["items"].values()
               for line in item["lines"])
    names = lambda case: [o["name"] for o in json.loads(generation(twin, case))["options"]]
    assert names("A") == [] and names("B") == ["Enfolding Dawn"]


def test_caps_and_save_state(twin):
    assert [twin["cases"][c]["spend_cap_exalted"] for c in "AB"] == [0, 5]
    save = twin["save"]
    assert (save["level"], save["class"], save["regular_passives"]) == (31, "Monk", 38)
    assert save["ascendancy_allocations"] == [900039, 900040]
    assert save["passive_sockets"] == [{"node": 900010, "item": "item_3"}]
    assert save["currency"] == {"exalted": 0}
    assert unresolved(twin, "A") == [] and unresolved(twin, "B") == []


def test_dawn_text_must_match_protocol(facts, xml, protocol):
    facts["owned_options"][0]["spirit"] = 99
    with pytest.raises(InputError) as e:
        build_manifest(xml, facts, protocol, id="ci_twin")
    assert code(e) == "protocol"


# ------------------------------------------------------------ integrity ===

def test_twin_verifies(twin, protocol):
    verify(twin, make_signoff(twin), protocol)


def test_rejects_wrong_level(twin, protocol):
    bad = copy.deepcopy(twin)
    bad["save"]["level"] = 30
    with pytest.raises(InputError) as e:
        verify(bad, make_signoff(bad), protocol)
    assert code(e) == "level"
    other = copy.deepcopy(protocol)
    other["parents"]["A"]["level"] = 30
    with pytest.raises(InputError) as e:
        verify(twin, make_signoff(twin), other)
    assert code(e) == "level"


def test_rejects_wrong_patch(twin, protocol):
    signoff = make_signoff(twin)
    bad = copy.deepcopy(twin)
    bad["patch"] = "pob2-0.27.0"
    with pytest.raises(InputError) as e:
        verify(bad, signoff, protocol)
    assert code(e) == "patch"
    bad["patch"] = None
    with pytest.raises(InputError) as e:
        verify(bad, signoff, protocol)
    assert code(e) == "patch"


def test_rejects_changed_protocol_and_counts(twin, protocol):
    other = copy.deepcopy(protocol)
    other["protocol_id"] = "chayula-compare-v2"
    with pytest.raises(InputError) as e:
        verify(twin, make_signoff(twin), other)
    assert code(e) == "protocol"
    bad = copy.deepcopy(twin)
    bad["save"]["regular_passives"] = 37
    with pytest.raises(InputError) as e:
        verify(bad, make_signoff(bad), protocol)
    assert code(e) == "protocol"
    bad = copy.deepcopy(twin)
    bad["cases"]["A"]["spend_cap_exalted"] = 1
    with pytest.raises(InputError) as e:
        verify(bad, make_signoff(bad), protocol)
    assert code(e) == "protocol"
    bad = copy.deepcopy(twin)
    bad["cases"]["A"]["options"] = copy.deepcopy(bad["cases"]["B"]["options"])
    with pytest.raises(InputError) as e:
        verify(bad, make_signoff(bad), protocol)
    assert code(e) == "protocol"


@pytest.mark.parametrize("where", ["equipped", "owned_option"])
def test_roll_change_without_signed_off_hash_fails(twin, protocol, where):
    signoff = make_signoff(twin)
    bad = copy.deepcopy(twin)
    if where == "equipped":
        bad["save"]["items"]["item_1"]["lines"][4] = "+41 to maximum Life"
    else:
        bad["cases"]["B"]["options"][0]["lines"][5] = "+18% to all Elemental Resistances"
    with pytest.raises(InputError) as e:
        verify(bad, signoff, protocol)
    assert code(e) == "item_hash"
    # Updating only the item hash is still caught by the manifest approval.
    signoff["items"] = make_signoff(bad)["items"]
    with pytest.raises(InputError) as e:
        verify(bad, signoff, protocol)
    assert code(e) == "approval"


@pytest.mark.parametrize("edit", [
    lambda m: m["save"]["allocations"].__setitem__(0, 1),
    lambda m: m["save"]["gem_links"][0]["gems"][0].__setitem__("level", 8),
    lambda m: m["save"].__setitem__("currency", {"exalted": 5}),
    lambda m: m["save"]["quests"].__setitem__("act2_attribute", True),
])
def test_altered_content_fails_approval(twin, protocol, edit):
    signoff = make_signoff(twin)
    bad = copy.deepcopy(twin)
    edit(bad)
    with pytest.raises(InputError) as e:
        verify(bad, signoff, protocol)
    assert code(e) == "approval"


def test_unlisted_signoff_item_fails(twin, protocol):
    signoff = make_signoff(twin)
    signoff["items"]["item_9"] = "0" * 64
    with pytest.raises(InputError) as e:
        verify(twin, signoff, protocol)
    assert code(e) == "item_hash"


@pytest.mark.parametrize("approved", [None, "", "abc", "0" * 64, "A" * 64])
def test_approval_requires_exact_hash(twin, approved):
    with pytest.raises(InputError) as e:
        approve(twin, approved)
    assert code(e) == "approval"
    assert approve(twin, manifest_digest(twin)) == manifest_digest(twin)


def test_committed_signoff_matches_twin(twin_dir, protocol, twin):
    path = twin_dir / "signoff.json"
    # Fails until the lead runs: python -m pob2opt.chayula.inputs seal
    assert path.is_file(), "signoff.json missing: run `python -m pob2opt.chayula.inputs seal`"
    signoff = json.loads(path.read_bytes())
    verify(twin, signoff, protocol)
    assert signoff == make_signoff(twin)
    assert json.loads((twin_dir / "twin.redacted.json").read_bytes()) == redact(twin)


# ------------------------------------------------------------ unresolved ===

def test_unknown_stock_is_named_never_free(twin):
    assert cost_of(twin, "Whirling Blades") == 0
    assert cost_of(twin, "War Banner") == 2
    bad = copy.deepcopy(twin)
    bad["save"]["gem_stock"]["Precision II"] = None
    assert cost_of(bad, "Precision II") == Unresolved("save.gem_stock.Precision II")
    assert cost_of(bad, "Never Listed") == Unresolved("save.gem_stock.Never Listed")
    assert "save.gem_stock.Precision II" in unresolved(bad, "A")
    bad["prices"] = {}
    assert cost_of(bad, "War Banner") == Unresolved("prices.gem.War Banner")
    bad["save"]["gem_stock"] = None
    assert cost_of(bad, "Whirling Blades") == Unresolved("save.gem_stock.Whirling Blades")


def test_unknown_quest_and_currency_are_named_and_add_no_budget(twin):
    bad = copy.deepcopy(twin)
    bad["save"]["quests"]["act1_spirit_30"] = None
    bad["save"]["currency"]["exalted"] = None
    assert quest_reward(bad, "act1_spirit_30") == Unresolved("save.quests.act1_spirit_30")
    assert quest_reward(bad, "act2_attribute") is False
    named = unresolved(bad, "A")
    assert {"save.quests.act1_spirit_30", "save.currency.exalted"} <= set(named)
    payload = json.loads(generation(bad, "A"))
    assert payload["spend_cap_exalted"] == 0 and payload["unresolved"] == named


def test_missing_facts_stay_explicit(xml, protocol):
    m = build_manifest(xml, {}, protocol, id="local")
    assert m["patch"] is None and m["save"]["quests"] is None
    assert {"save.quests", "save.gem_stock", "save.currency", "save.refund",
            "save.regular_passives", "save.ascendancy_allocations",
            "cases.B.options.0.lines"} <= set(unresolved(m, "B"))
    assert "cases.B.options.0.lines" not in unresolved(m, "A")
    with pytest.raises(InputError) as e:
        verify(m, make_signoff(m), protocol)
    assert code(e) == "patch"


def test_partial_save_is_not_resolved(protocol):
    m = build_manifest(b'<PathOfBuilding2><Build level="31"/></PathOfBuilding2>', {}, protocol, id="local")
    assert {"save.allocations", "save.class", "save.attributes.Str"} <= set(unresolved(m, "A"))


# ---------------------------------------------------- generation isolation ===

def test_generation_bytes_are_stable_and_isolated(twin_dir, protocol, twin):
    again = load_twin(twin_dir, protocol)
    for case in "AB":
        assert generation(twin, case) == generation(again, case)
    assert generation(twin, "A") != generation(twin, "B")
    text = generation(twin, "B").decode().lower()
    regression = twin_dir / "regression"
    challengers = json.loads((regression / "manual-challengers.json").read_bytes())["challengers"]
    for banned in [c["label"].lower() for c in challengers] + [
            "winner", "expected", "challenger", "regression", "topology"]:
        assert banned not in text
    for path in twin_dir.glob("twin*"):
        assert b"challenger" not in path.read_bytes().lower()


def test_expected_answers_cannot_enter_through_facts(xml, facts, protocol):
    for extra in ({"expected": {"winner": "x"}}, {"winner": "x"}, {"challengers": []}):
        with pytest.raises(InputError) as e:
            build_manifest(xml, {**facts, **extra}, protocol, id="ci_twin")
        assert code(e) == "schema"
    bad = copy.deepcopy(facts)
    bad["owned_options"][0]["winner"] = True
    with pytest.raises(InputError) as e:
        build_manifest(xml, bad, protocol, id="ci_twin")
    assert code(e) == "schema"
    bad = copy.deepcopy(facts)
    bad["quests"]["note"] = "best build is X"
    with pytest.raises(InputError) as e:
        build_manifest(xml, bad, protocol, id="ci_twin")
    assert code(e) == "schema"
    with pytest.raises(InputError) as e:
        build_manifest(xml, {**facts, "version": "chayula.facts/0"}, protocol, id="ci_twin")
    assert code(e) == "schema"


# ------------------------------------------------------------- regression ===

def test_regression_files_are_separate_and_consistent(twin_dir, twin):
    topology = json.loads((twin_dir / "regression" / "dawn-topology.json").read_bytes())
    assert "regression only" in topology["purpose"].lower()
    spirit = topology["spirit"]
    (dawn,) = options(twin, "B")
    assert spirit["owned_option"] == dawn["spirit"]
    assert spirit["quest_reward"] == 30 and quest_reward(twin, "act1_spirit_30") is True
    assert spirit["total"] == spirit["owned_option"] + spirit["quest_reward"] >= spirit["reserved"]
    attrs = topology["attributes"]
    assert all(attrs["profile"][k] >= attrs["required"][k] for k in attrs["required"])
    challengers = json.loads((twin_dir / "regression" / "manual-challengers.json").read_bytes())
    assert len(challengers["challengers"]) == 5 and "evaluation only" in challengers["purpose"].lower()


# --------------------------------------------------------------- redaction ===

def test_redacted_manifest_hides_content(twin):
    r = redact(twin, nonce="n1")
    text = json.dumps(r)
    for secret in ("900001", "Synthetic Crown", "Whirling Blades", "+40 to maximum Life", "Rapid Attacks"):
        assert secret not in text
    assert r["manifest"] == manifest_digest(twin)
    assert r["counts"]["allocations"] == 40 and r["unresolved"] == {"A": [], "B": []}
    assert redact(twin, nonce="n2")["hashes"] != r["hashes"]
    assert redact(twin, nonce="n1") == r
    bad = copy.deepcopy(twin)
    bad["save"]["quests"]["act2_attribute"] = None
    assert redact(bad)["unresolved"]["A"] == ["save.quests.act2_attribute"]


# ---------------------------------------------------------------- the CLI ===

def test_reproduce_entrypoint(twin_dir, protocol, tmp_path, capsys):
    src = tmp_path / "src"  # only the three inputs, no regression files
    src.mkdir()
    for name in ("twin.xml", "twin-facts.json"):
        (src / name).write_bytes((twin_dir / name).read_bytes())
    (src / "protocol.json").write_text(json.dumps(protocol), encoding="utf-8")
    argv = ["reproduce", "--xml", str(src / "twin.xml"), "--facts", str(src / "twin-facts.json"),
            "--protocol", str(src / "protocol.json"), "--id", "ci_copy", "--out", str(tmp_path / "out")]
    assert inputs.main(argv) == 0
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_bytes())
    digest = manifest_digest(manifest)
    assert json.loads(capsys.readouterr().out)["generation"] is False
    assert not list((tmp_path / "out").glob("generation_*"))
    assert inputs.main(argv + ["--approve", "0" * 64]) == 2
    assert "approval" in capsys.readouterr().err
    assert not list((tmp_path / "out").glob("generation_*"))
    assert inputs.main(argv + ["--approve", digest]) == 0
    expected = build_manifest((src / "twin.xml").read_bytes(), json.loads((src / "twin-facts.json").read_bytes()),
                              protocol, id="ci_copy")
    for case in "AB":
        assert (tmp_path / "out" / f"generation_{case}.json").read_bytes() == generation(expected, case)


def test_reproduce_refuses_output_inside_checkout(twin_dir, repo_root, capsys):
    argv = ["reproduce", "--xml", str(twin_dir / "twin.xml"), "--out", str(repo_root / "runs-private")]
    assert inputs.main(argv) == 2
    assert "outside the checkout" in capsys.readouterr().err
    assert not (repo_root / "runs-private").exists()

def test_no_extra_owned_copy(xml, facts, protocol):
    facts["owned_options"] *= 2
    with pytest.raises(InputError, match="duplicate"):
        build_manifest(xml, facts, protocol, id="duplicate")


def test_dawn_in_original_rejected(xml, facts, protocol):
    bad = xml.replace(b"Synthetic Plate", b"Enfolding Dawn")
    with pytest.raises(InputError, match="original"):
        build_manifest(bad, facts, protocol, id="duplicate")


def test_negative_stock_rejected(xml, facts, protocol):
    facts["gem_stock"]["bad"] = -1
    with pytest.raises(InputError, match="gem_stock"):
        build_manifest(xml, facts, protocol, id="invalid")


def test_hash_alone_cannot_authorize_unknown_patch(twin_dir, tmp_path):
    xml = twin_dir / "twin.xml"
    data = build_manifest(xml.read_bytes(), {}, inputs._read_json(inputs.PROTOCOL), id="local")
    assert "patch" in unresolved(data, "A")
    assert inputs.main(["reproduce", "--xml", str(xml), "--out", str(tmp_path),
                        "--approve", manifest_digest(data)]) == 2
    assert not list(tmp_path.glob("generation_*"))


def test_attribute_choices_survive_import(xml, facts, protocol):
    changed = xml.replace(b"</Spec>", b'<Overrides><AttributeOverride dexNodes="900001,900002" '
                                      b'intNodes="900003"/></Overrides></Spec>')
    m = build_manifest(changed, facts, protocol, id="ci_twin")
    assert m["save"]["attribute_choices"] == {"900001": "dex", "900002": "dex", "900003": "int"}


def test_reject_wide_xml(xml):
    with pytest.raises(InputError, match="UTF-8"):
        inputs.parse_xml(xml.decode().encode("utf-16"))
