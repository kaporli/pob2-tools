"""Keystone flags (#258): snapshot validation, rule table, hit and defence effects. Synthetic data only; the client run is
docs/evidence/P07/keystones-2e216b1/README.md."""
import copy
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_defences as TD  # noqa: E402

from pob2opt.catalog import keystones as K  # noqa: E402
from pob2opt.combat import defences as D, modifiers  # noqa: E402
from pob2opt.combat.damage_replay import DamageReplay  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402


def node(graph, nid, name, stat, text, on_tree=True):
    return {"graph_id": graph, "id": nid, "name": name, "stats": [[stat, 1]], "on_tree": on_tree, "popup": None,
            "definition": text}


def snapshot(stale=False, extra=()):
    nodes = []
    for i, (stat, (lines, _, _)) in enumerate(K.MODELED.items(), 1):
        text = "\r\n".join(lines) + ("x" if stale and i == 1 else "")
        nodes.append(node(i, "passive_keystone_" + stat, stat, stat, text))
    base = len(nodes)
    for j, stat in enumerate(K.REFUSED, 1):
        nodes.append(node(base + j, "passive_keystone_" + stat, stat, stat, "text", on_tree=stat != "keystone_dance_with_death"
                          and stat != "convert_all_life_leech_to_energy_shield_leech"))
    nodes.append(node(999, "AtlasThing", "Atlas", "dummy_display_x", None, on_tree=False))
    nodes += list(extra)
    return {"schema": K.SCHEMA, "sources": {"steam_build": "1"}, "nodes": nodes}


def index(**kw):
    s = snapshot(**kw)
    return K.load(s, content_hash(s))


def row(stat, source="passive:1", **kw):
    return {"source": source, "stat": stat, "name": stat, "kind": "FLAG", "value": 1, "damage_types": None,
            "tags_required": (), "keywords_required": (), "requires": (), "unapplied": "open subject", **kw}


def test_statuses_and_counts():
    idx = index()
    states = {r[3]: r[4] for r in K.table(idx)}
    assert states["resolute_technique"] == "modeled" and states["keystone_blood_magic"] == "partial"
    assert states["keystone_eldritch_battery"] == "refused" and states["dummy_display_x"] == "refused"
    assert idx["resolute_technique"].flags == ("accuracy_doubled", "never_crit")
    assert "keystone_dance_with_death" not in idx  # not on the tree


def test_stale_snapshot_and_definition_are_refused():
    s = snapshot()
    with pytest.raises(ValueError, match="stale"):
        K.load(s, "0" * 64)
    with pytest.raises(ValueError, match="definition changed"):
        index(stale=True)
    with pytest.raises(ValueError, match="no rule"):
        index(extra=[node(1000, "passive_keystone_new", "New", "keystone_new", "text")])


def test_pairing_refuses_another_build():
    idx = index()
    with pytest.raises(ValueError, match="another Steam build"):
        K.check_pairing(idx, {i: 1 for i in idx.nodes}, {"steam_build": "2"})
    with pytest.raises(ValueError, match="not passive nodes"):
        K.check_pairing(idx, {}, {"steam_build": "1"})


def test_read_consumes_flags_and_reasons_for_the_rest():
    idx = index()
    rows = [row("resolute_technique"), row("keystone_vaal_pact", "item:Amulet:X"), {**row("x"), "kind": "INC", "name": "Damage"}]
    e = K.read(idx, rows)
    assert e.flags == {"accuracy_doubled", "never_crit"}
    assert [r["stat"] for r in e.rows] == ["keystone_vaal_pact", "x"]
    assert e.rows[0]["unapplied"].startswith("keystone keystone_vaal_pact: no life leech")
    assert e.applied(K.HIT_FLAGS) == [("passive:1", "resolute_technique", "FLAG", 1)]
    # a conditional row is not a keystone grant
    assert K.read(idx, [row("resolute_technique", requires=("while x",))]).flags == frozenset()
    assert K.read(idx, [row("keystone_blood_magic")]).partial == [("passive:1", ("keystone_blood_magic",))]


def test_bucket_flags_accuracy_once_and_never_crit():
    e = K.read(index(), [row("resolute_technique"), row("resolute_technique", "item:Ring:Y")])
    b = modifiers.bucket([], {"Hit", "Attack"}, True, keystones=e)
    assert b.acc_more == [100] and b.never_crit
    assert b.accuracy(1000) == 2000 and b.accuracy_pob(1000) == 2000
    assert b.crit_chance(5) == 0
    assert len(b.applied) == 2
    spell = modifiers.bucket([], {"Hit", "Spell"}, False, keystones=e)
    assert spell.acc_more == [] and spell.never_crit
    plain = modifiers.bucket([], {"Hit", "Attack"}, True)
    assert plain.acc_more == [] and not plain.never_crit and plain.crit_chance(5) == 5 and plain.accuracy(1000) == 1000


def test_keystone_conversion_rows():
    e = K.read(index(), [row("keystone_avatar_of_fire")])
    rows = DamageReplay._keystone_conversion(e, False, {"Hit", "Spell"})
    assert ("SkillPhysicalDamageConvertToFire", 75) in rows and len(rows) == 4
    with pytest.raises(ValueError, match="converts damage itself"):
        DamageReplay._keystone_conversion(e, True, {"Hit"})
    bc = K.read(index(), [row("keystone_fire_spells_become_chaos_spells")])
    assert DamageReplay._keystone_conversion(bc, False, {"Hit", "Spell", "Fire"}) == [("SkillFireDamageConvertToChaos", 100)]
    assert DamageReplay._keystone_conversion(bc, False, {"Hit", "Spell"}) == []
    assert DamageReplay._keystone_conversion(None, False, set()) == []


def defend(stats, nodes=(1, 5, 7, 9), **kw):
    """defences() with keystone FLAG rows added to what the nodes give."""
    real = modifiers.collect

    def collect(*a, **k):
        c = real(*a, **k)
        c.rows = c.rows + [row(s, f"passive:{900 + i}") for i, s in enumerate(stats)]
        return c
    modifiers.collect = collect
    try:
        return TD.run(nodes=nodes, keystone_index=index(), **kw)
    finally:
        modifiers.collect = real


def test_no_keystone_is_identical():
    base = TD.run(nodes=(1, 5, 7, 9))
    got = defend([])
    assert {k: v for k, v in got.items() if k != "keystones"} == base
    assert "keystones" not in base and got["keystones"]["flags"] == []


def test_defence_flags():
    base = TD.run(nodes=(1, 5, 7, 9))
    ir = defend(["keystone_iron_reflexes"])
    assert ir["Evasion"] == 0 and ir["Armour"] > base["Armour"]
    assert ir["Armour"] == D._pool({("Armour", "BASE"): 100}, ("Armour",), base["Evasion"], 0, 0) or ir["Armour"] >= 100 + base["Evasion"] - 1
    ci = defend(["keystone_chaos_inoculation"])
    assert ci["Life"] == 1 and ci["keystones"]["immune"] == ["chaos"] and ci["EnergyShield"] == base["EnergyShield"]
    assert defend(["keystone_blood_magic"])["Mana"] == 0
    assert defend(["keystone_darkness"])["Spirit"] == 0
    gb = defend(["keystone_giants_blood"], level=60)
    assert gb["Life"] < TD.run(level=60, nodes=(1, 5, 7, 9))["Life"]
    assert ("passive:900", "keystone_iron_reflexes", "FLAG", 1) in ir["applied"]
    assert ("passive:900", ("keystone_giants_blood",)) in gb["partial"]


def test_unmodeled_keystone_changes_nothing():
    base = TD.run(nodes=(1, 5, 7, 9))
    got = defend(["keystone_vaal_pact", "resolute_technique"])
    assert {k: got[k] for k in ("Life", "Mana", "Armour", "Evasion", "EnergyShield")} == {
        k: base[k] for k in ("Life", "Mana", "Armour", "Evasion", "EnergyShield")}
