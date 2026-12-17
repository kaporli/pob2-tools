"""Round-trip comparison tests on synthetic data. No engine is started.

Tolerances: discrete values (ids, nodes, tiers, weapon sets, levels, grants,
rolls) are compared exactly. No numeric rounding tolerance is applied to
anything here, so any difference in a compared field is a failure.

Native lane and sidecar tests live elsewhere. Here `fresh` is replaced by a
fake, so nothing in this file proves anything about the engine.
"""
from __future__ import annotations

import copy
import dataclasses
import json
import xml.etree.ElementTree as ET
from types import SimpleNamespace

import pytest

from p02_t05_fixtures import supported_build, SYNTHETIC_NAMING

from pob2opt.chayula import roundtrip
from pob2opt.chayula.roundtrip import check, compare, compatible, finalist, inspect_native
from pob2opt.domain.enums import Compatibility
from pob2opt.domain.identity import build_identity, item_identity
from pob2opt.evaluation import export_build



@pytest.fixture
def supported():
    b, items = supported_build()
    root = ET.fromstring(export_build(b, items, SYNTHETIC_NAMING).xml)
    for gem in root.iter("Gem"):
        if "Support" in gem.get("skillId", ""):
            gem.attrib.update(level="2", quality="0")
    src = roundtrip.import_build(ET.tostring(root, encoding="unicode"), SYNTHETIC_NAMING,
        record_id="fixture", created_at="1970-01-01T00:00:00Z", catalog_hash=b.catalog_hash)
    return dataclasses.replace(src.build, declared_patch="synthetic"), src.items


@pytest.fixture
def xml(supported):
    return export_build(*supported, SYNTHETIC_NAMING).xml


def test_reorder(supported, xml):
    reordered = xml.replace('nodes="101,102,103,104,201"', 'nodes="104,103,102,101,201"')
    assert reordered != xml
    compare(*supported, reordered, SYNTHETIC_NAMING)


@pytest.mark.parametrize("old,new", [
    ('nodes="101,102,103,104,201"', 'nodes="101,103,104,201"'),
    ('level="2"', 'level="3"'),
    ('set1="true" set2="false"', 'set1="false" set2="true"'),
    ('FixtureSupportTempo', 'FixtureSupportConcentrated'),
    ('dexNodes="104" intNodes=""', 'dexNodes="" intNodes="104"'),
])
def test_mutations(supported, xml, old, new):
    damaged = xml.replace(old, new, 1)
    assert damaged != xml
    with pytest.raises(ValueError, match="semantic differences"):
        compare(*supported, damaged, SYNTHETIC_NAMING)


def make_profile(build, **over):
    fields = dict(
        compatibility=Compatibility.VERIFIED,
        patch_id=build.declared_patch,
        patch_evidence_ids=["ev-patch"],
        compatibility_evidence_ids=["ev-compat"],
        pob_commit=roundtrip.PIN,
        pob_dirty_hash=None,
        catalog_hash=build.catalog_hash,
    )
    fields.update(over)
    return SimpleNamespace(**fields)


def test_verified_profile_is_accepted(supported):
    build, _ = supported
    assert build.declared_patch
    compatible(make_profile(build), build)


@pytest.mark.parametrize("status", [c for c in Compatibility if c != Compatibility.VERIFIED])
def test_non_verified_compatibility_rejected(supported, status):
    build, _ = supported
    with pytest.raises(ValueError, match="incompatible or unverified"):
        compatible(make_profile(build, compatibility=status), build)


@pytest.mark.parametrize("over", [
    dict(patch_id=None),
    dict(patch_id=""),
    dict(patch_id="some-other-patch"),
    dict(patch_evidence_ids=[]),            # unverified grant of patch
    dict(patch_evidence_ids=None),
    dict(compatibility_evidence_ids=[]),    # unverified compatibility
    dict(compatibility_evidence_ids=None),
    dict(pob_commit="0" * 40),
    dict(pob_dirty_hash="dirty"),
    dict(catalog_hash="other-catalog"),
])
def test_unverified_or_mismatched_profile_rejected(supported, over):
    build, _ = supported
    with pytest.raises(ValueError, match="incompatible or unverified"):
        compatible(make_profile(build, **over), build)


def test_finalist_rejects_bad_profile_before_any_native_work(supported, xml, monkeypatch):
    build, items = supported

    def boom(*a, **k):
        raise AssertionError("native inspection ran despite incompatible profile")

    monkeypatch.setattr(roundtrip, "inspect_native", boom)
    bad = make_profile(build, compatibility=Compatibility.VERIFIED, patch_evidence_ids=[])
    with pytest.raises(ValueError, match="incompatible or unverified"):
        finalist("root", build, items, SYNTHETIC_NAMING, xml, bad,
                 catalog=None, model=None, scenes=None, saved=None)


# ---------------------------------------------------------------- engine pin

def test_require_pin_rejects_unpinned_checkout(monkeypatch):
    monkeypatch.setattr(roundtrip, "resolve_checkout",
                        lambda root: SimpleNamespace(is_pinned=False, commit=roundtrip.PIN))
    with pytest.raises(ValueError, match="unverified engine pin"):
        roundtrip.require_pin("root")


def test_require_pin_rejects_wrong_commit(monkeypatch):
    monkeypatch.setattr(roundtrip, "resolve_checkout",
                        lambda root: SimpleNamespace(is_pinned=True, commit="f" * 40))
    with pytest.raises(ValueError, match="unverified engine pin"):
        roundtrip.require_pin("root")


def test_fresh_refuses_before_spawning_when_unpinned(monkeypatch, tmp_path):
    monkeypatch.setattr(roundtrip, "resolve_checkout",
                        lambda root: SimpleNamespace(is_pinned=False, commit="f" * 40))

    def no_spawn(*a, **k):
        raise AssertionError("subprocess started for an unpinned engine")

    monkeypatch.setattr(roundtrip.subprocess, "run", no_spawn)
    with pytest.raises(ValueError, match="unverified engine pin"):
        roundtrip.fresh(tmp_path, "<PathOfBuilding/>")


# ------------------------------ native comparison with a fake `fresh` (no engine)

def _native_result(xml, **over):
    result = dict(
        state={"levelAutoMode": False, "calculated": True, "allocatedNodes": ["node-a", "node-b"],
               "ascendancyNodes": ["node-asc"]},
        effective=[{"group": 1, "index": 1, "id": "skill-spear", "level": 20}],
        skills=[{"id": "skill-spear", "level": 20, "grants": ["grant-1", "grant-2"],
                 "reservations": [{"resource": "spirit", "amount": 30}]}],
        xml=xml,
    )
    result.update(over)
    return result


def _install_fake_fresh(monkeypatch, source_xml, export_xml, after_over=None):
    after_over = after_over or {}

    def fake(root, xml):
        if xml == source_xml:
            return _native_result(export_xml)
        return _native_result(export_xml, **copy.deepcopy(after_over))

    monkeypatch.setattr(roundtrip, "fresh", fake)


def test_inspect_native_accepts_equal_runs(supported, xml, monkeypatch):
    build, items = supported
    # Source and export are the same canonical xml here.
    _install_fake_fresh(monkeypatch, source_xml=xml, export_xml=xml)
    out_xml, restored, state = inspect_native("root", build, items, SYNTHETIC_NAMING, xml)
    assert "characterLevelAutoMode" in out_xml
    assert state["calculated"]


def test_inspect_native_fails_on_lost_grant(supported, xml, monkeypatch):
    build, items = supported
    lost = [{"id": "skill-spear", "level": 20, "grants": ["grant-1"],
             "reservations": [{"resource": "spirit", "amount": 30}]}]
    _install_fake_fresh(monkeypatch, xml, xml, after_over=dict(skills=lost))
    with pytest.raises(ValueError, match="semantic differences"):
        inspect_native("root", build, items, SYNTHETIC_NAMING, xml)


def test_inspect_native_fails_on_changed_reservation(supported, xml, monkeypatch):
    build, items = supported
    changed = [{"id": "skill-spear", "level": 20, "grants": ["grant-1", "grant-2"],
                "reservations": [{"resource": "spirit", "amount": 31}]}]
    _install_fake_fresh(monkeypatch, xml, xml, after_over=dict(skills=changed))
    with pytest.raises(ValueError, match="semantic differences"):
        inspect_native("root", build, items, SYNTHETIC_NAMING, xml)


def test_inspect_native_fails_on_changed_effective_level(supported, xml, monkeypatch):
    build, items = supported
    eff = [{"group": 1, "index": 1, "id": "skill-spear", "level": 19}]
    _install_fake_fresh(monkeypatch, xml, xml, after_over=dict(effective=eff))
    with pytest.raises(ValueError, match="semantic differences"):
        inspect_native("root", build, items, SYNTHETIC_NAMING, xml)


def test_inspect_native_fails_on_changed_allocated_node(supported, xml, monkeypatch):
    build, items = supported
    state = {"calculated": True, "allocatedNodes": ["node-a", "node-zz"],
             "ascendancyNodes": ["node-asc"]}
    _install_fake_fresh(monkeypatch, xml, xml, after_over=dict(state=state))
    with pytest.raises(ValueError, match="semantic differences"):
        inspect_native("root", build, items, SYNTHETIC_NAMING, xml)


def test_inspect_native_fails_when_not_calculated(supported, xml, monkeypatch):
    build, items = supported

    def fake(root, x):
        r = _native_result(xml)
        r["state"]["calculated"] = False
        return r

    monkeypatch.setattr(roundtrip, "fresh", fake)
    with pytest.raises(ValueError, match="missing effective levels or calculations"):
        inspect_native("root", build, items, SYNTHETIC_NAMING, xml)


def test_inspect_native_fails_on_missing_effective_level(supported, xml, monkeypatch):
    build, items = supported

    def fake(root, x):
        r = _native_result(xml)
        r["effective"] = [{"group": 1, "index": 1, "id": "skill-spear", "level": None}]
        return r

    monkeypatch.setattr(roundtrip, "fresh", fake)
    with pytest.raises(ValueError, match="missing effective levels or calculations"):
        inspect_native("root", build, items, SYNTHETIC_NAMING, xml)


def test_discrete_replay(supported, xml, monkeypatch):
    from pob2opt.chayula import search, sidecar
    from pathlib import Path
    data = json.loads((Path(__file__).resolve().parents[2]/"benchmarks/chayula/joint.json").read_text())
    problem = search.domain(data)
    branch = next(search.branches(problem, ["p0"], 11))[1]
    build = search.project(data, problem, branch)
    scenes = search.development()
    original, items = supported
    packet = roundtrip.bind(original, build, scenes)
    saved = packet["replay"]
    profile = make_profile(original)
    def deliver(candidate):
        return finalist("root", original, items, SYNTHETIC_NAMING, xml, profile,
                        None, build, scenes, candidate)

    for field in ("build_hash", "catalog_hash", "patch"):
        with pytest.raises(ValueError, match="unbound"):
            deliver({**packet, field:"wrong"})
    _install_fake_fresh(monkeypatch, xml, xml)
    report = SimpleNamespace(legality=roundtrip.Legality.LEGAL, unknowns=(), violations=())
    monkeypatch.setattr(roundtrip, "LegalityValidator", lambda **kw:
                        SimpleNamespace(validate=lambda b,p: report))
    assert deliver(packet)[1] is report
    report.unknowns = ("unknown grant",)
    with pytest.raises(ValueError, match="legality"):
        deliver(packet)
    report.unknowns = ()
    assert search.content_hash(saved) == "223790f81ad481e6e89ffcb6d038d474c0bc49f8a389e59e5baa549e452bd77a"
    assert len(saved["outcomes"]) == 18
    assert sidecar.verify(json.loads(json.dumps(saved)), build, scenes)
    saved["outcomes"][0]["run"]["elapsed"] += 1
    with pytest.raises(ValueError, match="outcome differs"):
        deliver(packet)


@pytest.mark.parametrize("field", ["skills", "effective"])
def test_empty_native_results_fail(supported, xml, monkeypatch, field):
    monkeypatch.setattr(roundtrip, "fresh", lambda *args: _native_result(xml, **{field:[]}))
    with pytest.raises(ValueError, match="empty native"):
        inspect_native("root", *supported, SYNTHETIC_NAMING, xml)
