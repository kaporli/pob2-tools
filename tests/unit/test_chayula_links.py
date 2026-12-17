"""Tests for the availability index of local skill-support links (#151).

Synthetic fixtures and an independent fixed-point oracle.
"""

import itertools
import random

import pytest

from pob2opt.chayula import links


# ---------------------------------------------------------------- helpers

def idx(skills, grants, supports, catalog, patch=None):
    return links.build_index(skills, grants, supports, catalog, patch=patch)


def by_key(index):
    """Map (active_instance_id, support_id) -> list of entries."""
    out = {}
    for e in index.entries:
        out.setdefault((e.active_instance_id, e.support_id), []).append(e)
    return out


def single(index, act, sup):
    found = by_key(index)[(act, sup)]
    assert len(found) == 1
    return found[0]


# ------------------------------------------------- hand-written matrix world

def matrix_world(drop_grants=()):
    grants = [
        links.Grant("g_item", source="class"),
        links.Grant("g_trig", source="skill", via="i_a"),
    ]
    grants = [g for g in grants if g.grant_id not in drop_grants]
    skills = [
        links.Skill("i_a", "act_a", name="Act A", level=10,
                    tags=frozenset({"attack"}), sockets=3, tier_limit=2,
                    grant_id="g_item"),
        links.Skill("i_trig", "trig", name="Trig", level=10,
                    tags=frozenset({"spell"}), sockets=2, tier_limit=None,
                    grant_id="g_trig"),
    ]
    supports = [
        links.Support("c_ok", "sup_ok", tier=1, socket_cost=1,
                      effect={"dmg": 1.0}),
        links.Support("c_t2", "sup_t2", tier=2, socket_cost=1,
                      effect={"dmg": 1.0}),
        links.Support("c_t3", "sup_t3", tier=3, socket_cost=1,
                      effect={"dmg": 1.0}),
        links.Support("c_tag", "sup_tag", excluded_tags=frozenset({"spell"}),
                      effect={"dmg": 1.0}),
        links.Support("c_lvl", "sup_lvl", min_skill_level=15,
                      effect={"dmg": 1.0}),
        links.Support("c_big", "sup_big", socket_cost=3, effect={"dmg": 1.0}),
    ]
    catalog = [links.CatalogPair(a, s)
               for a in ("act_a", "trig")
               for s in ("sup_ok", "sup_t2", "sup_t3", "sup_tag", "sup_lvl",
                         "sup_big")]
    return skills, grants, supports, catalog


# Independent expected matrix: (instance, support_id) -> (status, reasons).
EXPECTED_MATRIX = {
    ("i_a", "sup_ok"): (links.LINK, set()),
    ("i_a", "sup_t2"): (links.LINK, set()),
    ("i_a", "sup_t3"): (links.EXCLUDED, {links.TIER_EXCEEDED}),
    ("i_a", "sup_tag"): (links.LINK, set()),
    ("i_a", "sup_lvl"): (links.EXCLUDED, {links.LEVEL_TOO_LOW}),
    ("i_a", "sup_big"): (links.LINK, set()),
    ("i_trig", "sup_ok"): (links.LINK, set()),
    ("i_trig", "sup_t2"): (links.LINK, set()),
    ("i_trig", "sup_t3"): (links.LINK, set()),
    ("i_trig", "sup_tag"): (links.EXCLUDED, {links.INCOMPATIBLE_TAG}),
    ("i_trig", "sup_lvl"): (links.EXCLUDED, {links.LEVEL_TOO_LOW}),
    ("i_trig", "sup_big"): (links.EXCLUDED, {links.TOO_FEW_SOCKETS}),
}


def test_matrix_matches_independent_expectation():
    index = idx(*matrix_world())
    assert len(index.entries) == len(EXPECTED_MATRIX)
    for (act, sup), (status, reasons) in EXPECTED_MATRIX.items():
        e = single(index, act, sup)
        assert e.status == status, (act, sup, e.reasons)
        assert set(e.reasons) == reasons, (act, sup)
        assert len(e.reasons) == len(set(e.reasons))


def test_required_skill_distinct_from_granting_skill():
    index = idx(*matrix_world())
    trig = single(index, "i_trig", "sup_ok")
    assert trig.required_skill_id == "trig"
    assert trig.granting_skill_id == "act_a"
    act = single(index, "i_a", "sup_ok")
    assert act.required_skill_id == "act_a"
    assert act.granting_skill_id is None


def test_removing_root_grant_invalidates_dependents():
    index = idx(*matrix_world(drop_grants=("g_item",)))
    assert not index.links
    for sup in ("sup_ok", "sup_t2", "sup_big"):
        assert links.GRANT_MISSING in single(index, "i_a", sup).reasons
        assert links.GRANTOR_UNAVAILABLE in single(index, "i_trig", sup).reasons


def test_removing_trigger_grant_leaves_grantor_intact():
    index = idx(*matrix_world(drop_grants=("g_trig",)))
    assert single(index, "i_a", "sup_ok").status == links.LINK
    t = single(index, "i_trig", "sup_ok")
    assert t.status == links.EXCLUDED
    assert links.GRANT_MISSING in t.reasons
    assert links.GRANTOR_UNAVAILABLE not in t.reasons


def test_grant_removal_regression_flips_status():
    with_grant = single(idx(*matrix_world()), "i_trig", "sup_ok")
    without = single(idx(*matrix_world(drop_grants=("g_item",))),
                     "i_trig", "sup_ok")
    assert (with_grant.status, without.status) == (links.LINK, links.EXCLUDED)


def test_grant_chain_three_deep():
    grants = [links.Grant("g1"), links.Grant("g2", via="a"),
              links.Grant("g3", via="b")]
    skills = [links.Skill("a", "A", grant_id="g1", sockets=1),
              links.Skill("b", "B", grant_id="g2", sockets=1),
              links.Skill("c", "C", grant_id="g3", sockets=1)]
    sup = [links.Support("s", "S")]
    cat = [links.CatalogPair(x, "S") for x in "ABC"]
    ok = idx(skills, grants, sup, cat)
    assert len(ok.links) == 3
    broken = idx(skills, grants[1:], sup, cat)
    assert not broken.links
    assert links.GRANT_MISSING in single(broken, "a", "S").reasons
    assert links.GRANTOR_UNAVAILABLE in single(broken, "b", "S").reasons
    assert links.GRANTOR_UNAVAILABLE in single(broken, "c", "S").reasons


def test_grant_cycle_and_self_grant_terminate_unavailable():
    grants = [links.Grant("ga", via="b"), links.Grant("gb", via="a"),
              links.Grant("gs", via="s")]
    skills = [links.Skill("a", "A", grant_id="ga", sockets=1),
              links.Skill("b", "B", grant_id="gb", sockets=1),
              links.Skill("s", "S0", grant_id="gs", sockets=1)]
    sup = [links.Support("x", "X")]
    cat = [links.CatalogPair(k, "X") for k in ("A", "B", "S0")]
    index = idx(skills, grants, sup, cat)
    assert not index.links
    for inst, sk in (("a", "A"), ("b", "B"), ("s", "S0")):
        assert links.GRANTOR_UNAVAILABLE in single(index, inst, "X").reasons


def test_grantor_instance_missing_from_skills():
    skills = [links.Skill("t", "T", grant_id="g", sockets=1)]
    grants = [links.Grant("g", via="ghost")]
    index = idx(skills, grants, [links.Support("s", "S")],
                [links.CatalogPair("T", "S")])
    e = single(index, "t", "S")
    assert e.status == links.EXCLUDED
    assert links.GRANTOR_UNAVAILABLE in e.reasons
    assert e.granting_skill_id is None


# ---------------------------------------------------- instances and names

def test_duplicate_names_resolve_by_instance():
    skills = [
        links.Skill("n1", "fire", name="Same", sockets=1),
        links.Skill("n2", "fire", name="Same", sockets=3),
        links.Skill("n3", "ice", name="Same", sockets=3),
    ]
    sup = [links.Support("s", "S", socket_cost=2)]
    cat = [links.CatalogPair("fire", "S"), links.CatalogPair("ice", "S")]
    index = idx(skills, [], sup, cat)
    assert single(index, "n1", "S").status == links.EXCLUDED
    assert links.TOO_FEW_SOCKETS in single(index, "n1", "S").reasons
    assert single(index, "n2", "S").status == links.LINK
    assert single(index, "n3", "S").status == links.LINK
    assert single(index, "n3", "S").required_skill_id == "ice"
    ids = [e.pair_id for e in index.entries]
    assert len(ids) == len(set(ids))


def test_duplicate_instance_id_rejected():
    with pytest.raises(ValueError):
        idx([links.Skill("x", "A"), links.Skill("x", "B")], [], [], [])


def test_duplicate_support_copies_each_get_an_entry():
    skills = [links.Skill("a", "A", sockets=2)]
    sup = [links.Support("c1", "S"), links.Support("c2", "S")]
    index = idx(skills, [], sup, [links.CatalogPair("A", "S")])
    assert {e.support_instance_id for e in index.links} == {"c1", "c2"}
    assert len({e.pair_id for e in index.entries}) == 2


# ------------------------------------------------------------ accounting

def test_every_catalog_pair_accounted_incl_absent_and_no_instance():
    skills = [links.Skill("a", "A", sockets=2)]
    sup = [links.Support("c1", "S_here"), links.Support("x1", "S_extra")]
    cat = [links.CatalogPair("A", "S_here"),
           links.CatalogPair("A", "S_gone"),
           links.CatalogPair("A", "S_bad", compatible=False),
           links.CatalogPair("NoInst", "S_here")]
    index = idx(skills, [], sup, cat)
    seen = {(e.active_skill_id, e.support_id) for e in index.entries}
    assert seen == {(p.active_skill_id, p.support_id) for p in cat}
    assert not any(e.support_id == "S_extra" for e in index.entries)


def test_compatible_support_absent_from_import_is_unresolved():
    skills = [links.Skill("a", "A", sockets=2)]
    index = idx(skills, [], [], [links.CatalogPair("A", "S_gone")])
    assert not index.links and not index.excluded
    (e,) = index.unresolved
    assert e.reasons == (links.ABSENT_FROM_IMPORT,)
    assert e.active_instance_id == "a"
    assert e.support_instance_id is None


def test_no_active_instance_is_unresolved_with_reason():
    index = idx([], [], [links.Support("c", "S")],
                [links.CatalogPair("A", "S")])
    (e,) = index.unresolved
    assert e.reasons == (links.NO_ACTIVE_INSTANCE,)
    assert e.active_instance_id is None


def test_catalog_incompatible_is_excluded_even_when_absent():
    skills = [links.Skill("a", "A", sockets=2)]
    index = idx(skills, [], [], [links.CatalogPair("A", "S", compatible=False)])
    (e,) = index.excluded
    assert links.CATALOG_INCOMPATIBLE in e.reasons
    assert not index.unresolved


def test_catalog_incompatible_with_stock_is_excluded_per_copy():
    skills = [links.Skill("a", "A", sockets=2)]
    sup = [links.Support("c1", "S"), links.Support("c2", "S")]
    index = idx(skills, [], sup, [links.CatalogPair("A", "S", compatible=False)])
    assert len(index.excluded) == 2
    assert all(links.CATALOG_INCOMPATIBLE in e.reasons for e in index.excluded)


def test_all_reasons_reported_not_only_first():
    skills = [links.Skill("a", "A", level=1, tags=frozenset({"t"}), sockets=0,
                          tier_limit=1)]
    sup = [links.Support("c", "S", min_skill_level=5, tier=2, socket_cost=1,
                         excluded_tags=frozenset({"t"}))]
    e = idx(skills, [], sup, [links.CatalogPair("A", "S")]).entries[0]
    assert set(e.reasons) == {links.INCOMPATIBLE_TAG, links.LEVEL_TOO_LOW,
                              links.TIER_EXCEEDED, links.TOO_FEW_SOCKETS}


def test_boundaries_are_inclusive():
    skills = [links.Skill("a", "A", level=5, sockets=2, tier_limit=2)]
    sup = [links.Support("c", "S", min_skill_level=5, tier=2, socket_cost=2)]
    assert single(idx(skills, [], sup, [links.CatalogPair("A", "S")]),
                  "a", "S").status == links.LINK


# ------------------------------------------------------------------ effect

def test_zero_effect_link_distinct_from_missing_effect():
    skills = [links.Skill("a", "A", sockets=4)]
    sup = [links.Support("z1", "Z1", effect={"dmg": 0.0}),
           links.Support("z2", "Z2", effect={}),
           links.Support("m", "M", effect=None),
           links.Support("p", "P", effect={"dmg": 1.5})]
    cat = [links.CatalogPair("A", s) for s in ("Z1", "Z2", "M", "P")]
    index = idx(skills, [], sup, cat)
    assert len(index.links) == 4
    got = {e.support_id: e.effect_state for e in index.links}
    assert got == {"Z1": links.EFFECT_ZERO, "Z2": links.EFFECT_ZERO,
                   "M": links.EFFECT_MISSING, "P": links.EFFECT_PRESENT}


def test_effect_state_helper():
    assert links.effect_state(None) == links.EFFECT_MISSING
    assert links.effect_state({}) == links.EFFECT_ZERO
    assert links.effect_state({"a": 0, "b": 0.0}) == links.EFFECT_ZERO
    assert links.effect_state({"a": 0, "b": -2.0}) == links.EFFECT_PRESENT


def test_excluded_entries_carry_no_effect_state():
    skills = [links.Skill("a", "A", sockets=0)]
    sup = [links.Support("c", "S", effect={"d": 1.0})]
    (e,) = idx(skills, [], sup, [links.CatalogPair("A", "S")]).entries
    assert e.status == links.EXCLUDED and e.effect_state is None


# ------------------------------------------------------- scope boundaries

def test_no_global_socket_reservation():
    skills = [links.Skill("a", "A", sockets=3)]
    sup = [links.Support("c1", "S1", socket_cost=2),
           links.Support("c2", "S2", socket_cost=2)]
    cat = [links.CatalogPair("A", "S1"), links.CatalogPair("A", "S2")]
    assert len(idx(skills, [], sup, cat).links) == 2


def test_no_scoring_fields_on_entries():
    names = set(links.Entry.__dataclass_fields__)
    assert not names & {"score", "rank", "weight", "reserved", "dps", "value"}


# ------------------------------------------------------------------- patch

def test_patch_restrictions():
    skills = [links.Skill("a", "A", sockets=2,
                          patches_blocked=frozenset({"p1"}))]
    sup = [links.Support("c", "S", patches_blocked=frozenset({"p2"}))]
    cat = [links.CatalogPair("A", "S")]
    assert idx(skills, [], sup, cat, patch=None).entries[0].status == links.UNRESOLVED
    assert idx(skills, [], sup, cat, patch="p3").entries[0].status == links.LINK
    for p in ("p1", "p2"):
        e = idx(skills, [], sup, cat, patch=p).entries[0]
        assert e.status == links.EXCLUDED
        assert links.PATCH_RESTRICTED in e.reasons


# ------------------------------------------------------------ determinism

def test_input_order_does_not_change_result():
    skills, grants, supports, catalog = matrix_world()
    base = idx(skills, grants, supports, catalog).entries
    rng = random.Random(7)
    for _ in range(10):
        s, g, u, c = (list(x) for x in (skills, grants, supports, catalog))
        for lst in (s, g, u, c):
            rng.shuffle(lst)
        assert idx(s, g, u, c).entries == base


def test_index_partitions_entries():
    index = idx(*matrix_world())
    total = len(index.links) + len(index.excluded) + len(index.unresolved)
    assert total == len(index.entries)


# ------------------------------------------- regressions for material bugs

def test_pair_ids_unique_across_instances_for_unresolved():
    # Two instances of one skill, support absent: pair_id must tell them apart.
    skills = [links.Skill("a1", "A", sockets=1), links.Skill("a2", "A", sockets=1)]
    index = idx(skills, [], [], [links.CatalogPair("A", "S")])
    assert len(index.unresolved) == 2
    ids = [e.pair_id for e in index.entries]
    assert len(ids) == len(set(ids))


def test_duplicate_catalog_pair_accounted_once():
    skills = [links.Skill("a", "A", sockets=1)]
    sup = [links.Support("c", "S")]
    cat = [links.CatalogPair("A", "S"), links.CatalogPair("A", "S")]
    index = idx(skills, [], sup, cat)
    ids = [e.pair_id for e in index.entries]
    assert len(ids) == len(set(ids)) == 1


def test_absent_support_on_ungranted_skill_reports_grant_problem():
    # A skill with no valid grant cannot become usable by importing the
    # missing support; the entry must say so, not only "absent".
    skills = [links.Skill("a", "A", sockets=1, grant_id="gone")]
    index = idx(skills, [], [], [links.CatalogPair("A", "S")])
    (e,) = index.entries
    assert links.ABSENT_FROM_IMPORT in e.reasons
    assert links.GRANT_MISSING in e.reasons


# ------------------------------------------------------- brute-force oracle

TAGS = ("t1", "t2", "t3")
PATCHES = ("p1", "p2")


def gen_world(seed):
    r = random.Random(seed)
    skill_ids = ["A%d" % i for i in range(r.randint(1, 3))]
    n_inst = r.randint(0, 5)
    inst_ids = ["i%d" % i for i in range(n_inst)]
    grant_ids = ["g%d" % i for i in range(r.randint(0, 4))]
    grants = []
    for gid in grant_ids:
        if r.random() < 0.15:
            continue  # leave dangling references
        via = None
        if inst_ids and r.random() < 0.5:
            via = r.choice(inst_ids + ["nope"])
        grants.append(links.Grant(gid, via=via))
    skills = []
    for iid in inst_ids:
        gid = None
        if grant_ids and r.random() < 0.6:
            gid = r.choice(grant_ids)
        skills.append(links.Skill(
            iid, r.choice(skill_ids + ["Unlisted"]),
            level=r.randint(1, 20),
            tags=frozenset(t for t in TAGS if r.random() < 0.4),
            sockets=r.randint(0, 4),
            tier_limit=r.choice([None, 1, 2, 3]),
            grant_id=gid,
            patches_blocked=frozenset(p for p in PATCHES if r.random() < 0.2)))
    sup_ids = ["S%d" % i for i in range(r.randint(1, 4))]
    supports = []
    for sid in sup_ids:
        for k in range(r.choice([0, 0, 1, 1, 2])):
            supports.append(links.Support(
                "%s_c%d" % (sid, k), sid,
                min_skill_level=r.randint(0, 20),
                tier=r.randint(1, 3),
                socket_cost=r.randint(1, 3),
                excluded_tags=frozenset(t for t in TAGS if r.random() < 0.2),
                effect=r.choice([None, {}, {"d": 0.0}, {"d": 2.0}]),
                patches_blocked=frozenset(p for p in PATCHES
                                          if r.random() < 0.15)))
    catalog = [links.CatalogPair(a, s, compatible=r.random() > 0.2)
               for a in skill_ids + ["NoInst"] for s in sup_ids]
    patch = r.choice([None, "p1", "p2", "p3"])
    return skills, grants, supports, catalog, patch


def oracle(skills, grants, supports, catalog, patch):
    """Expected {(skill_id, support_id, act, sup): (status, reasons, effect)}."""
    gmap = {g.grant_id: g for g in grants}
    smap = {s.instance_id: s for s in skills}
    avail = set()
    changed = True
    while changed:  # least fixpoint, so cycles never become available
        changed = False
        for s in skills:
            if s.instance_id in avail:
                continue
            ok = s.grant_id is None
            if not ok and s.grant_id in gmap:
                via = gmap[s.grant_id].via
                ok = via is None or via in avail
            if ok:
                avail.add(s.instance_id)
                changed = True

    def grant_reason(s):
        if s.grant_id is not None and s.grant_id not in gmap:
            return links.GRANT_MISSING
        if s.instance_id not in avail:
            return links.GRANTOR_UNAVAILABLE
        return None

    def eff(e):
        if e is None:
            return links.EFFECT_MISSING
        return (links.EFFECT_ZERO if all(v == 0 for v in e.values())
                else links.EFFECT_PRESENT)

    want = {}
    for pair in catalog:
        acts = [s for s in skills if s.skill_id == pair.active_skill_id]
        copies = [u for u in supports if u.support_id == pair.support_id]
        if not acts:
            want[(pair.active_skill_id, pair.support_id, None, None)] = (
                links.UNRESOLVED, {links.NO_ACTIVE_INSTANCE}, None)
            continue
        for a in acts:
            for u in copies or [None]:
                rs = set()
                g = grant_reason(a)
                if g:
                    rs.add(g)
                if not pair.compatible:
                    rs.add(links.CATALOG_INCOMPATIBLE)
                if u is not None:
                    if a.tags & u.excluded_tags:
                        rs.add(links.INCOMPATIBLE_TAG)
                    if a.level < u.min_skill_level:
                        rs.add(links.LEVEL_TOO_LOW)
                    if a.tier_limit is not None and u.tier > a.tier_limit:
                        rs.add(links.TIER_EXCEEDED)
                    if a.sockets < u.socket_cost:
                        rs.add(links.TOO_FEW_SOCKETS)
                bans = set(u.patches_blocked) if u else set()
                parent, seen = a, set()
                while parent and parent.instance_id not in seen:
                    seen.add(parent.instance_id)
                    bans.update(parent.patches_blocked)
                    source = gmap.get(parent.grant_id)
                    parent = smap.get(source.via) if source else None
                if patch in bans:
                    rs.add(links.PATCH_RESTRICTED)
                status = links.EXCLUDED if rs else links.LINK
                if bans and patch is None:
                    rs.add(links.PATCH_UNKNOWN)
                    if status == links.LINK:
                        status = links.UNRESOLVED
                if not u and pair.compatible:
                    if not rs:
                        status = links.UNRESOLVED
                    rs.add(links.ABSENT_FROM_IMPORT)
                e = eff(u.effect) if (u is not None and not rs) else None
                want[(pair.active_skill_id, pair.support_id, a.instance_id,
                      u.instance_id if u else None)] = (status, rs, e)
    return want, gmap, smap


@pytest.mark.parametrize("seed", range(200))
def test_oracle_agreement(seed):
    skills, grants, supports, catalog, patch = gen_world(seed)
    want, gmap, smap = oracle(skills, grants, supports, catalog, patch)
    index = idx(skills, grants, supports, catalog, patch=patch)
    got = {}
    for e in index.entries:
        key = (e.active_skill_id, e.support_id, e.active_instance_id,
               e.support_instance_id)
        assert key not in got, "entry collision %r" % (key,)
        got[key] = e
    assert set(got) == set(want)
    for key, (status, reasons, effect) in want.items():
        e = got[key]
        assert e.status == status, key
        assert len(e.reasons) == len(set(e.reasons)), key
        assert set(e.reasons) == reasons, key
        assert e.effect_state == effect, key
        if e.active_instance_id is not None:
            act = smap[e.active_instance_id]
            assert e.required_skill_id == act.skill_id
            via = gmap[act.grant_id].via if act.grant_id in gmap else None
            expect = smap[via].skill_id if via in smap else None
            assert e.granting_skill_id == expect, key


def test_oracle_worlds_exercise_every_reason_and_status():
    reasons, statuses, effects = set(), set(), set()
    for seed in range(200):
        want, _, _ = oracle(*gen_world(seed))
        for status, rs, eff in want.values():
            statuses.add(status)
            reasons |= rs
            effects.add(eff)
    assert statuses == {links.LINK, links.EXCLUDED, links.UNRESOLVED}
    assert reasons == {
        links.GRANT_MISSING, links.GRANTOR_UNAVAILABLE,
        links.CATALOG_INCOMPATIBLE, links.INCOMPATIBLE_TAG,
        links.LEVEL_TOO_LOW, links.TIER_EXCEEDED, links.TOO_FEW_SOCKETS,
        links.PATCH_RESTRICTED, links.NO_ACTIVE_INSTANCE,
        links.ABSENT_FROM_IMPORT, links.PATCH_UNKNOWN}
    assert {links.EFFECT_PRESENT, links.EFFECT_ZERO,
            links.EFFECT_MISSING} <= effects


@pytest.mark.parametrize("seed", range(0, 200, 10))
def test_oracle_world_permutation_invariant(seed):
    skills, grants, supports, catalog, patch = gen_world(seed)
    base = idx(skills, grants, supports, catalog, patch=patch).entries
    rng = random.Random(seed)
    parts = [list(x) for x in (skills, grants, supports, catalog)]
    for p in parts:
        rng.shuffle(p)
    assert idx(*parts, patch=patch).entries == base


def test_exhaustive_single_support_matrix():
    # Every combination of the four per-pair gates against one active skill.
    for tag_hit, lvl_ok, tier_ok, sock_ok in itertools.product([0, 1], repeat=4):
        skills = [links.Skill("a", "A", level=5, tags=frozenset({"t"}),
                              sockets=2 if sock_ok else 1, tier_limit=2)]
        sup = [links.Support(
            "c", "S", min_skill_level=5 if lvl_ok else 6,
            tier=2 if tier_ok else 3, socket_cost=2,
            excluded_tags=frozenset({"t"}) if tag_hit else frozenset())]
        e = single(idx(skills, [], sup, [links.CatalogPair("A", "S")]), "a", "S")
        expect = set()
        if tag_hit:
            expect.add(links.INCOMPATIBLE_TAG)
        if not lvl_ok:
            expect.add(links.LEVEL_TOO_LOW)
        if not tier_ok:
            expect.add(links.TIER_EXCEEDED)
        if not sock_ok:
            expect.add(links.TOO_FEW_SOCKETS)
        assert set(e.reasons) == expect
        assert (e.status == links.LINK) == (not expect)


def test_stock_outside_import_and_inherited_patch_restrictions():
    skills = [links.Skill("base", "B", patches_blocked=frozenset({"blocked"})),
              links.Skill("child", "C", grant_id="g", sockets=1)]
    grants = [links.Grant("g", source="skill", via="base")]
    copies = [links.Support("new", "X", imported=False, effect={"cost": 0})]
    pairs = [links.CatalogPair("C", "X")]
    args = skills, grants, copies, pairs
    (e,) = idx(*args, patch="allowed").links
    assert (e.imported, e.granting_instance_id, e.effect_state) == (False, "base", links.EFFECT_ZERO)
    assert idx(*args).unresolved[0].reasons == (links.PATCH_UNKNOWN,)
    assert idx(*args, patch="blocked").excluded[0].reasons == (links.PATCH_RESTRICTED,)


def test_collisions_and_invalid_levels():
    skills, grants, stock, pairs = matrix_world()
    with pytest.raises(ValueError):
        idx(skills, grants * 2, stock, pairs)
    with pytest.raises(ValueError):
        idx(skills, grants, stock * 2, pairs)
    with pytest.raises(ValueError):
        idx(skills, grants, stock, pairs + [links.CatalogPair("trig", "sup_ok", False)])
    with pytest.raises(ValueError):
        idx(skills, grants, [links.Support("x", "s", level=0)], pairs)


@pytest.mark.parametrize("grant,patch,status,reasons", [
    (True, "ok", "unresolved", {"absent_from_import"}),
    (True, None, "unresolved", {"absent_from_import", "patch_unknown"}),
    (False, "ok", "excluded", {"grant_missing", "absent_from_import"}),
    (True, "bad", "excluded", {"patch_restricted", "absent_from_import"}),
])
def test_absent_matrix(grant, patch, status, reasons):
    skill = links.Skill("a", "A", sockets=1, grant_id="item",
                        patches_blocked=frozenset({"bad"}))
    grants = [links.Grant("item")] if grant else []
    (entry,) = idx([skill], grants, [], [links.CatalogPair("A", "S")], patch).entries
    assert (entry.status, set(entry.reasons)) == (status, reasons)


def test_coverage_adapter():
    row = dict(issues=[], granted_skill_entity_id="A", supported_by_effect_ids=["X"])
    assert links.pairs_from_coverage(row, ["Z", "X"]) == (
        links.CatalogPair("A", "X"), links.CatalogPair("A", "Z", False))
    with pytest.raises(ValueError):
        links.pairs_from_coverage(dict(row, issues=["engine error"]), ["X"])
