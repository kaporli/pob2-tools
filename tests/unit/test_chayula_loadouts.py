"""#152 loadouts. Run: pytest tests/unit/test_chayula_loadouts.py -q
Fixtures: F-CART (dw grants a,b; u optional; one copy each of S1,S2), F-BAN, F-SPIRIT,
F-COST (one S1 copy + 1 uncut), F-EXCL (copy s1x excluded by tag), F-LIMIT (two S1 copies).
All synthetic; none is real-save coverage. Expected values are computed here, not by generation.
Limit: tiny-world only, scoring is out of scope, so "inactive support earns nothing" is checked
as absence from every plan."""
import itertools

import pytest

from pob2opt.chayula.links import CatalogPair, Grant, Skill, Support, build_index
from pob2opt.chayula.loadouts import (UNCUT, Group, LocalSkill, Option, Restrictions,
                                      enumerate_loadouts)

SPEC = [("dw", "Dreamer", 0, None, 0.0), ("a", "A", 1, "dw", 0.0),
        ("b", "B", 1, "dw", 0.0), ("u", "U", 1, None, 0.0)]
ONE = (("s1c", "S1"), ("s2c", "S2"))


def build(spec=SPEC, stock=ONE, tags=None, excl=None):
    tags, excl = tags or {}, excl or {}
    skills = [Skill(i, s, sockets=n, grant_id="g_" + i if g else None,
                    tags=frozenset(tags.get(i, ()))) for i, s, n, g, _ in spec]
    grants = [Grant("g_" + i, via=g) for i, _, _, g, _ in spec if g]
    sups = [Support(c, s, excluded_tags=frozenset(excl.get(c, ()))) for c, s in stock]
    cat = [CatalogPair(s, sid) for s in {x[1] for x in spec} for sid in {x[1] for x in stock}]
    local = [LocalSkill(i, s, n, sp, g) for i, s, n, g, sp in spec]
    return build_index(skills, grants, sups, cat), local


def run(groups, spec=SPEC, stock=ONE, tags=None, excl=None, **kw):
    idx, local = build(spec, stock, tags, excl)
    return enumerate_loadouts(idx, groups, local, **kw)


def opts(act, sups, **kw):
    return tuple(Option(act, (s,), **kw) for s in sups)


def proj(w):
    return frozenset((p.active_instance_id, p.support_ids) for p in w.groups)


def reasons(r):
    return [x for _, rs in r.rejected for x in rs]


def clean(r):
    return [w for w in r.worlds if not w.deficits]


CART = [Group("deliver", opts("a", ("S1", "S2")) + opts("b", ("S1", "S2"))),
        Group("util", opts("u", ("S1", "S2")), optional=True)]


def cartesian():
    out = set()
    for d, ds, u in itertools.product("ab", ("S1", "S2"), (None, "S1", "S2")):
        used = [ds] + ([u] if u else [])
        if len(set(used)) < len(used):  # one copy of each support
            continue
        out.add(frozenset({("dw", ()), (d, (ds,))} | ({("u", (u,))} if u else set())))
    return out


def test_all_unique_loadouts_match_cartesian_oracle():
    r = run(CART, required=("dw",))
    projs = [proj(w) for w in clean(r)]
    assert len(projs) == len(set(projs))
    assert set(projs) == cartesian()
    assert {proj(w) for w in clean(run(CART, required=("dw",), allow_deficits=False))} == cartesian()


def test_paired_swap_generated_when_each_single_swap_loses():
    r = run(CART, required=("dw",))
    base = {("dw", ()), ("a", ("S1",)), ("u", ("S2",))}
    single_a = frozenset(base - {("a", ("S1",))} | {("a", ("S2",))})
    single_u = frozenset(base - {("u", ("S2",))} | {("u", ("S1",))})
    paired = frozenset(base - {("a", ("S1",)), ("u", ("S2",))} | {("a", ("S2",)), ("u", ("S1",))})
    good = {proj(w) for w in clean(r)}
    assert frozenset(base) in good and paired in good
    assert single_a not in good and single_u not in good
    bad = [w for w in r.worlds if proj(w) == single_a]
    assert [w.deficits for w in bad] == [(("support_stock", "S2", 1),)]  # repairable, not silent


def test_illegal_duplicates_and_missing_grants_rejected():
    dup = run([Group("g1", opts("a", ("S1",))), Group("g2", opts("a", ("S2",)))])
    assert not dup.worlds and "duplicate_active_instance" in reasons(dup)
    sup = run([Group("g", (Option("a", ("S1", "S1")),))])
    assert not sup.worlds and "duplicate_support:a" in reasons(sup)
    no_grant = run([Group("g", opts("u", ("S1",)))], required=("dw",))
    assert not no_grant.worlds and "required_missing:dw" in reasons(no_grant)
    orphan = run([Group("g", (Option("c", ()),))], spec=SPEC + [("c", "C", 1, "zz", 0.0)])
    assert not orphan.worlds and "grant_missing:zz" in reasons(orphan)


def test_skills_dropped_by_restriction_and_unused_skill_selected():
    spec = [("dw", "Dreamer", 0, None, 0.0)] + [(i, s, 1, None, 0.0) for i, s in
                                                 (("vs", "ViperStrike"), ("sa", "ShadowAssault"), ("x", "X"))]
    g = [Group("main", tuple(Option(i, ()) for i in ("vs", "sa", "x")))]
    assert {proj(w) for w in run(g, spec=spec).worlds} == {frozenset({(i, ())}) for i in ("vs", "sa", "x")}
    r = run(g, spec=spec, restrictions=Restrictions(banned_skills=frozenset({"ViperStrike", "ShadowAssault"})))
    assert [proj(w) for w in r.worlds] == [frozenset({("x", ())})]
    assert {"banned_skill:ViperStrike", "banned_skill:ShadowAssault"} <= set(reasons(r))


def test_spirit_unlocks_persistent_setup():
    spec = SPEC + [("p", "P", 0, None, 30.0)]
    g = [Group("deliver", opts("a", ("S1",))), Group("pers", (Option("p", ()),), optional=True)]
    has_p = lambda r: [w for w in r.worlds if "p" in {p.active_instance_id for p in w.groups}]
    low = run(g, spec=spec, spirit_limit=20)
    assert [w.deficits for w in has_p(low)] == [(("spirit", "", 10.0),)]
    assert not has_p(run(g, spec=spec, spirit_limit=20, allow_deficits=False))
    assert "deficit:spirit:" in reasons(run(g, spec=spec, spirit_limit=20, allow_deficits=False))
    high = has_p(run(g, spec=spec, spirit_limit=50))
    assert [(w.deficits, w.spirit) for w in high] == [((), 30.0)]


def test_costs_grant_chain_and_unused_support_absent():
    stock = (("s1c", "S1"), ("s3c", "S3"))
    g = [Group("d", (Option("a", ("S1",), cost=2.0),)), Group("u", opts("u", ("S1",)))]
    cut, _ = build(stock=(("cut", "S1"),))
    r = run(g, stock=stock, uncut_index=cut, uncut={"S1": 1}, cut_cost={"S1": 5.0})
    assert len(r.worlds) == 2 and not any(w.deficits for w in r.worlds)
    w = next(w for w in r.worlds if {p.group_id: p.copies for p in w.groups}["d"] == (UNCUT,))
    by = {p.group_id: p for p in w.groups}
    assert (by["d"].cost, by["u"].cost, w.cost) == (7.0, 0.0, 7.0)
    assert by["u"].copies == ("s1c",) and (None, "dw") == (by[None].group_id, by[None].active_instance_id)
    assert ("a", ("dw",)) in w.grant_chains
    assert all("S3" not in p.support_ids for x in r.worlds for p in x.groups)


def test_exclusions_emitted_and_excluded_only_support_unavailable():
    stock = (("s1c", "S1"), ("s1x", "S1"))
    g = [Group("d", opts("a", ("S1",)))]
    r = run(g, stock=stock, tags={"a": ("t",)}, excl={"s1x": ("t",)})
    (w,) = r.worlds
    (p,) = [p for p in w.groups if p.group_id == "d"]
    assert p.copies == ("s1c",)
    assert p.exclusions == (("S1", "s1x", ("incompatible_tag",)),)
    only = run(g, stock=(("s1x", "S1"),), tags={"a": ("t",)}, excl={"s1x": ("t",)})
    assert not only.worlds and "unavailable:a:S1:incompatible_tag" in reasons(only)


def test_global_support_limit_guard():
    stock = (("s1c", "S1"), ("s1d", "S1"))
    g = [Group("d", opts("a", ("S1",))), Group("u", opts("u", ("S1",)))]
    assert len(clean(run(g, stock=stock))) == 2  # guard removed: both copies get used
    r = run(g, stock=stock, restrictions=Restrictions(max_per_support={"S1": 1}))
    assert not r.worlds and "support_limit:S1" in reasons(r)


def test_manual_and_automated_curse_modes_are_distinct():
    groups = [Group("curse", (Option("u", label="manual"),
                              Option("u", label="automated", spirit=20)))]
    result = run(groups, spirit_limit=10)
    assert {w.groups[0].mode: w.deficits for w in result.worlds} == {
        "manual": (), "automated": (("spirit", "", 10),)}


def test_inactive_required_grant_is_rejected_even_without_supports():
    child = Skill("x", "X", grant_id="missing")
    index = build_index([child], [], [], [])
    result = enumerate_loadouts(index, [Group("g", (Option("x"),))],
                                [LocalSkill("x", "X")], required=["x"])
    assert not result.worlds and "unavailable_active:x:grant_missing" in reasons(result)


def test_one_fungible_uncut_cannot_fund_two_different_gems():
    specs = [Skill("x", "X", sockets=2)]
    pairs = [CatalogPair("X", s) for s in ("S1", "S2")]
    idx = build_index(specs, [], [], pairs)
    cuts = build_index(specs, [], [Support("t1", "S1"), Support("t2", "S2")], pairs)
    args = idx, [Group("g", (Option("x", ("S1", "S2")),))], [LocalSkill("x", "X", 2)]
    counts = {"S1": 1, "S2": 1}
    assert not enumerate_loadouts(*args, uncut=counts, allow_deficits=False).worlds
    assert not enumerate_loadouts(*args, uncut=counts, uncut_index=cuts,
                                  uncut_total=1, allow_deficits=False).worlds
    (w,) = enumerate_loadouts(*args, uncut=counts, uncut_index=cuts, uncut_total=2).worlds
    assert not w.deficits and w.groups[0].copies == (UNCUT, UNCUT)


def test_multi_socket_copy_and_required_generator():
    skill = Skill("a", "A", sockets=2)
    index = build_index([skill], [], [Support("s", "S", socket_cost=2), Support("t", "T")],
                        [CatalogPair("A", "S"), CatalogPair("A", "T")])
    groups = [Group("one", (Option("a", ("S", "T")),), optional=True)]
    r = enumerate_loadouts(index, groups, [LocalSkill("a", "A", 2)], required=iter(["a"]))
    assert len(r.worlds) == 1 and r.worlds[0].deficits == (("sockets", "a", 1),)


def test_two_legal_losing_single_changes_do_not_prune_the_pair():
    stock = ONE + (("s1d", "S1"), ("s2d", "S2"))
    r = run(CART, stock=stock)
    # This external utility table is never used by enumeration.
    utility = {("S1", "S2"): 10, ("S1", "S1"): 6, ("S2", "S2"): 7, ("S2", "S1"): 14}
    found = set()
    for w in clean(r):
        groups = {p.active_instance_id: p.support_ids for p in w.groups}
        if "a" in groups and "u" in groups:
            found.add((groups["a"][0], groups["u"][0]))
    assert found == set(utility)
    assert max(utility["S1", "S1"], utility["S2", "S2"]) < utility["S1", "S2"] < utility["S2", "S1"]


def test_mixed_rejections_are_sortable():
    g = [Group("choice", (Option("u", ("S1", "S2")), Option("u", ("S1", "S1"))))]
    r = run(g, allow_deficits=False)
    assert not r.worlds
    assert set(reasons(r)) == {"duplicate_support:u", "deficit:sockets:u"}


def test_named_original_skills_can_both_be_dropped_without_restrictions():
    spec = SPEC + [("vs", "ViperStrike", 1, None, 0), ("sa", "ShadowAssault", 1, None, 0)]
    groups = [Group("original1", (Option("vs"),), optional=True),
              Group("original2", (Option("sa"),), optional=True),
              Group("delivery", (Option("a"), Option("b")))]
    result = run(groups, spec=spec, required=("dw",))
    assert frozenset({("b", ()), ("dw", ())}) in {proj(w) for w in clean(result)}
    assert len(result.worlds) == 8


def test_unassigned_and_unknown_effects_cannot_earn_fixture_score():
    supports = [Support("one", "S1", effect={"bonus": 2}),
                Support("two", "S2", effect={"bonus": 100}),
                Support("three", "S3")]
    idx = build_index([Skill("a", "A", sockets=2)], [], supports,
                      [CatalogPair("A", s.support_id) for s in supports])
    groups = [Group("attack", (Option("a", ("S1", "S3")),))]
    (w,) = enumerate_loadouts(idx, groups, [LocalSkill("a", "A", 2)]).worlds
    effects = {s.instance_id: s.effect for s in supports}
    assert sum(effects[e.support_instance_id]["bonus"] for e in w.effective_links(idx)) == 2
    with pytest.raises(ValueError):
        enumerate_loadouts(idx, [Group("mandatory", ())], [LocalSkill("a", "A", 2)])
