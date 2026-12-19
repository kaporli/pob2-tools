"""typed-hit/7: condition strings (`HitRequest.conditions`, `defences(conditions=...)`) enable rows by their `requires`."""
import sys
from pathlib import Path

import pytest

from pob2opt.catalog import gear, passives
from pob2opt.combat import modifiers
from pob2opt.combat.damage_replay import DamageReplay, HitRequest
from pob2opt.combat.defences import defences
from pob2opt.combat.encounter import Actor, Target
from pob2opt.domain.identity import content_hash
from damage_fixtures import LIMIT
from hand_stat_text import entry, stat_text
from hit4_fixtures import GEAR_MODS, conversions2, damage, gear_snapshot, passive_snapshot

sys.path.insert(0, str(Path(__file__).parent))
import test_defences as TD  # noqa: E402  (its class index, passive tables and gear)

LOW = "while on Low Life"
KILLED = "if you've Killed Recently"
TEXT = {
    "cond_damage": entry("cond_damage", "{0}% increased Damage while on Low Life"),
    "cond_two": entry("cond_two", "{0}% increased Damage while on Low Life if you've Killed Recently"),
    "cond_per": entry("cond_per", "{0}% increased Damage per Frenzy Charge"),
    "cond_mixed": entry("cond_mixed", "{0}% increased Damage per Frenzy Charge while on Low Life"),
    "cond_never": entry("cond_never", "{0}% increased Damage while Shapeshifted"),
}
NODES = ((1, [("cond_damage", 20)]), (2, [("cond_two", 30)]), (3, [("cond_never", 40)]), (4, [("damage_+%", 10)]),
         (5, [("cond_per", 2)]), (6, [("cond_mixed", 3)]))


def gear2():
    snap = gear_snapshot()
    stats = {s for v in GEAR_MODS.values() for s, _ in v}
    return {**snap, "schema": gear.SCHEMA2, "stat_text": stat_text(stats)}


def engine(nodes=NODES, gears=None):
    pas = passive_snapshot(*nodes, extra=TEXT)
    gears = gears or gear2()
    return DamageReplay(*damage(True), passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)),
                        conversions=conversions2())


def go(eng, node_ids=(), **kw):
    return eng.run(Actor(30), (Target("t", 10**6),),
                   [HitRequest(0, "fire", 1, "t", accuracy=700, nodes=tuple(node_ids), **kw)], LIMIT, weapon_id="bow1")


def run(eng, node_ids=(), **kw):
    out = go(eng, node_ids, **kw)
    assert out.status == "modeled", out.gaps
    return out


def test_no_conditions_keeps_the_rule_and_the_result():
    eng = engine()
    base = run(eng, (4,))
    same = run(eng, (4,), conditions=frozenset())
    assert base.rule == same.rule == "typed-hit/6"
    assert base.hits == same.hits and base.damage_hash == same.damage_hash
    off = run(eng, (1, 4))
    assert off.hits[0].damage == base.hits[0].damage
    assert [u[4] for u in off.hits[0].breakdown.unapplied] == [f"requires {LOW}"]
    assert off.hits[0].breakdown.conditions == () and off.hits[0].breakdown.enabled == ()


def test_a_supplied_condition_applies_the_row_and_selects_typed_hit_7():
    eng = engine()
    on = run(eng, (1, 4), conditions=frozenset({LOW}))
    b = on.hits[0].breakdown
    assert on.rule == "typed-hit/7"
    assert b.conditions == (LOW,) and [e[:4] for e in b.enabled] == [("passive:1", "Damage", "INC", 20)]
    assert b.enabled[0][4] == (LOW,) and ("passive:1", "Damage", "INC", 20) in b.applied
    # the same hit with the 20% as an unconditional row
    flat = run(engine(((1, [("damage_+%", 20)]), (4, [("damage_+%", 10)]))), (1, 4))
    assert on.hits[0].damage == flat.hits[0].damage and b.ranges == flat.hits[0].breakdown.ranges
    assert on.hits[0].damage > run(eng, (4,)).hits[0].damage


def test_strings_match_verbatim_and_every_entry_is_needed():
    eng = engine()
    for given in ({"while on low life"}, {"while on Low Life "}, {"while Shapeshifted"}, set()):
        got = run(eng, (1,), conditions=frozenset(given))
        assert got.hits[0].breakdown.enabled == ()
        assert [u[4] for u in got.hits[0].breakdown.unapplied] == [f"requires {LOW}"]
    one = run(eng, (2,), conditions=frozenset({LOW}))
    assert one.hits[0].breakdown.enabled == ()
    both = run(eng, (2,), conditions=frozenset({LOW, KILLED}))
    assert [e[:4] for e in both.hits[0].breakdown.enabled] == [("passive:2", "Damage", "INC", 30)]
    assert both.hits[0].breakdown.conditions == tuple(sorted((LOW, KILLED)))
    # a supplied condition that no row needs enables nothing and changes nothing
    extra = run(eng, (4,), conditions=frozenset({"while Surrounded"}))
    assert extra.rule == "typed-hit/7" and extra.hits == run(eng, (4,)).hits
    assert extra.hits[0].breakdown.conditions == ()


def test_a_condition_does_not_lift_other_unapplied_reasons():
    got = run(engine(), (3,), conditions=frozenset({"while Shapeshifted"}))
    assert [e[:4] for e in got.hits[0].breakdown.enabled] == [("passive:3", "Damage", "INC", 40)]
    row = {"source": "x", "name": "Frobnicate", "kind": "INC", "value": 5, "damage_types": None, "tags_required": (),
           "keywords_required": (), "requires": (LOW,)}
    b = modifiers.bucket([row], {"Attack", "Hit"}, True, conditions=frozenset({LOW}))
    assert b.applied == [] and b.enabled == [] and b.unapplied[0][4] == "modifier name not used by the hit"


def test_conditions_need_typed_hit_6_snapshots_and_a_frozenset():
    old = engine(gears=gear_snapshot())
    assert run(old, (4,)).rule == "typed-hit/5"
    out = go(old, (4,), conditions=frozenset({LOW}))
    assert out.status == "unsupported" and "typed-hit/6" in out.gaps[0]
    for bad in ({LOW}, [LOW], frozenset({1})):
        out = go(engine(), (4,), conditions=bad)
        assert out.status == "unsupported" and "frozenset" in out.gaps[0]


DEF_TEXT = {"cond_life": entry("cond_life", "{0}% increased maximum Life while on Low Life"),
            "cond_ev": entry("cond_ev", "{0}% increased Evasion Rating while Surrounded")}


def def_index(nodes, extra=None):
    return TD.hand_stat_text.index(passives.project_passives(TD.passive_tables(sorted(nodes.items()))), extra=extra)


COND_NODES = {1: [("cond_life", 25)], 2: [("cond_ev", 50)], 3: [("maximum_life_+%", 10)], 4: [("base_evasion_rating", 40)]}


def run_def(conditions=frozenset(), nodes=(), index=None, **kw):
    return defences(TD.index(), "Witch", 50, tuple(nodes), (), index or def_index(COND_NODES, DEF_TEXT), TD.GEAR,
                    weapons=TD.WEAPONS, conditions=conditions, **kw)


def test_defences_default_keeps_conditional_rows_ignored():
    base = run_def(nodes=(3, 4))
    got = run_def(nodes=(1, 2, 3, 4))
    assert {k: got[k] for k in ("Life", "Evasion")} == {k: base[k] for k in ("Life", "Evasion")}
    assert [x[2] for x in got["ignored"]] == ["conditional row", "conditional row"] and got["enabled"] == []


def test_defences_apply_the_supplied_conditions():
    plain = run_def(nodes=(3, 4))
    on = run_def(frozenset({LOW}), (1, 2, 3, 4))
    assert on["Life"] > plain["Life"] and on["Evasion"] == plain["Evasion"]
    assert on["enabled"] == [("passive:1", "Life", "INC", 25, (LOW,))]
    both = run_def(frozenset({LOW, "while Surrounded"}), (1, 2, 3, 4))
    assert both["Evasion"] > plain["Evasion"] and len(both["enabled"]) == 2
    # the same Life and Evasion as unconditional increases
    sums = def_index({1: [("maximum_life_+%", 25)], 2: [("evasion_rating_+%", 50)], 3: [("maximum_life_+%", 10)],
                      4: [("base_evasion_rating", 40)]})
    flat = run_def(nodes=(1, 2, 3, 4), index=sums)
    assert (both["Life"], both["Evasion"]) == (flat["Life"], flat["Evasion"])
    with pytest.raises(ValueError, match="frozenset"):
        run_def({LOW})


FRENZY = "per Frenzy Charge"


def test_counted_rows_apply_value_times_count_and_never_by_condition_alone():
    eng = engine()
    for given in (dict(conditions=frozenset({FRENZY})), dict(), dict(counts={"per Power Charge": 3})):
        got = run(eng, (5,), **given)
        assert got.hits[0].breakdown.enabled == ()
        assert [u[4] for u in got.hits[0].breakdown.unapplied] == ["count required"]
    on = run(eng, (5,), counts={FRENZY: 3})
    b = on.hits[0].breakdown
    assert on.rule == "typed-hit/7" and b.conditions == (FRENZY,) and b.counts == ((FRENZY, 3),)
    assert [e[:4] for e in b.enabled] == [("passive:5", "Damage", "INC", 6)]
    flat = run(engine(((5, [("damage_+%", 6)]),)), (5,))
    assert on.hits[0].damage == flat.hits[0].damage and b.ranges == flat.hits[0].breakdown.ranges


def test_mixed_rows_need_the_condition_and_the_count():
    eng = engine()
    both = run(eng, (6,), conditions=frozenset({LOW}), counts={FRENZY: 2})
    assert [e[:4] for e in both.hits[0].breakdown.enabled] == [("passive:6", "Damage", "INC", 6)]
    assert [u[4] for u in run(eng, (6,), conditions=frozenset({LOW})).hits[0].breakdown.unapplied] == ["count required"]
    only = run(eng, (6,), counts={FRENZY: 2})
    assert only.hits[0].breakdown.enabled == () and only.hits[0].breakdown.unapplied[0][4].startswith("requires ")


def test_counts_validation_and_rule():
    assert go(engine(gears=gear_snapshot()), (4,), counts={FRENZY: 1}).status == "unsupported"
    for bad in ({FRENZY: -1}, {FRENZY: True}, {FRENZY: 1.5}, {1: 1}, [FRENZY]):
        out = go(engine(), (4,), counts=bad)
        assert out.status == "unsupported" and "counts" in out.gaps[0]
    assert run(engine(), (4,), counts={}).rule == "typed-hit/6"


def test_defences_counts():
    nodes = {1: [("cond_per", 5)], 3: [("maximum_life_+%", 10)]}
    text = {"cond_per": entry("cond_per", "{0}% increased maximum Life per Frenzy Charge")}
    idx = def_index(nodes, text)
    plain = defences(TD.index(), "Witch", 50, (3,), (), idx, TD.GEAR, weapons=TD.WEAPONS)
    no = defences(TD.index(), "Witch", 50, (1, 3), (), idx, TD.GEAR, weapons=TD.WEAPONS, conditions=frozenset({FRENZY}))
    assert no["Life"] == plain["Life"] and no["enabled"] == []
    on = defences(TD.index(), "Witch", 50, (1, 3), (), idx, TD.GEAR, weapons=TD.WEAPONS, counts={FRENZY: 3})
    assert on["enabled"] == [("passive:1", "Life", "INC", 15, (FRENZY,))]
    flat = def_index({1: [("maximum_life_+%", 15)], 3: [("maximum_life_+%", 10)]})
    assert on["Life"] == defences(TD.index(), "Witch", 50, (1, 3), (), flat, TD.GEAR, weapons=TD.WEAPONS)["Life"]
    with pytest.raises(ValueError, match="counts"):
        defences(TD.index(), "Witch", 50, (), (), idx, TD.GEAR, weapons=TD.WEAPONS, counts={FRENZY: -2})
