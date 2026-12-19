"""Jewels in allocated passive sockets (#247): socket legality, refusals, opt-in identity, stat kinds applied, pinned snapshots.
Synthetic client tables only; the client run is docs/evidence/P07/jewels-2e216b1/README.md."""
import copy
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
from damage_fixtures import sets  # noqa: E402
from hand_stat_text import stat_text  # noqa: E402
from hit4_fixtures import NODES, conversions2, passive_snapshot, wear  # noqa: E402
from test_client_score import bare, build, class_with  # noqa: E402
from test_typed_hit6 import gear2  # noqa: E402

from pob2opt.catalog import jewels  # noqa: E402
from pob2opt.combat.damage_replay import DamageReplay, HitRequest  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

SOCKET_A, SOCKET_B, PLAIN, MISSING = 100, 101, 102, 999
ANOINT, SINISTER = 103, 104
TAGS = ["jewel", "strjewel", "dexjewel", "radius_jewel", "not_for_sale", "default", "str_radius_jewel"]
STATS = ["damage_+%", "attack_damage_+%", "attack_speed_+%", "base_critical_strike_multiplier_+",
         "physical_damage_reduction_rating_+%", "base_maximum_fire_damage_resistance_%", "maximum_life_+%",
         "some_new_stat", "additional_strength", "fire_damage_+%"]
# id, generation, stats [(stat, (lo, hi))], spawn [(tag, weight)], radius value, family
MODS = [
    ("JAttack", 1, [("attack_damage_+%", (8, 12))], [("strjewel", 1), ("default", 0)], 3, "fam_attack"),
    ("JSpeed", 2, [("attack_speed_+%", (2, 4))], [("strjewel", 1), ("default", 0)], 3, "fam_speed"),
    ("JCrit", 2, [("base_critical_strike_multiplier_+", (12, 18))], [("strjewel", 1), ("default", 0)], 3, "fam_crit"),
    ("JArmour", 1, [("physical_damage_reduction_rating_+%", (12, 18))], [("strjewel", 1), ("default", 0)], 3, "fam_armour"),
    ("JMaxFire", 2, [("base_maximum_fire_damage_resistance_%", (1, 1))], [("strjewel", 1), ("default", 0)], 3, "fam_maxfire"),
    ("JLife", 1, [("maximum_life_+%", (4, 6))], [("strjewel", 1), ("default", 0)], 3, "fam_life"),
    ("JUnread", 1, [("some_new_stat", (5, 6))], [("strjewel", 1), ("default", 0)], 3, "fam_unread"),
    ("JAttack2", 1, [("attack_damage_+%", (13, 20))], [("strjewel", 1), ("default", 0)], 3, "fam_attack"),
    ("JFire", 1, [("fire_damage_+%", (8, 12))], [("strjewel", 1), ("default", 0)], 3, "fam_fire"),
    ("JDamage", 1, [("damage_+%", (3, 5))], [("strjewel", 1), ("default", 0)], 3, "fam_damage"),
    ("JDexOnly", 1, [("damage_+%", (3, 5))], [("dexjewel", 1), ("default", 0)], 3, "fam_dexonly"),
    ("JRadius", 1, [("damage_+%", (3, 5))], [("str_radius_jewel", 1), ("default", 0)], 1, "fam_radius"),
    ("JCorrupt", 5, [("additional_strength", (7, 10))], [], 3, "fam_corrupt"),
    ("JUnique", 3, [("damage_+%", (30, 40))], [], 3, "fam_unique"),
]
BASES = [("Ruby", ["jewel", "strjewel"], []), ("Emerald", ["jewel", "dexjewel"], []),
         ("Time-Lost Ruby", ["jewel", "not_for_sale", "str_radius_jewel", "radius_jewel"], ["JRadius"]),
         ("Timeless Jewel", ["jewel", "strjewel", "dexjewel", "not_for_sale"], [])]
GEN = {1: "PREFIX", 2: "SUFFIX", 3: "UNIQUE", 5: "CORRUPTED"}


def tables():
    stats = sorted({s for m in MODS for s, _ in m[2]})
    return {
        "ItemClasses": [{"Id": "Ring"}, {"Id": "Jewel"}],
        "Tags": [{"Id": t} for t in TAGS],
        "Stats": [{"Id": s} for s in stats],
        "ModFamily": [{"Id": m[5]} for m in MODS],
        "Rarity": [{"Id": "Normal", "MinMods": 0, "MaxMods": 0, "MaxPrefix": 0, "MaxSuffix": 0},
                   {"Id": "Magic", "MinMods": 1, "MaxMods": 2, "MaxPrefix": 1, "MaxSuffix": 1},
                   {"Id": "Rare", "MinMods": 4, "MaxMods": 6, "MaxPrefix": 3, "MaxSuffix": 3},
                   {"Id": "Unique", "MinMods": 0, "MaxMods": 0, "MaxPrefix": 0, "MaxSuffix": 0}],
        "Mods": [{"Id": m[0], "Level": 1, "Domain": 11, "GenerationType": m[1], "Families": [i],
                  "SpawnWeight_Tags": [TAGS.index(t) for t, _ in m[3]], "SpawnWeight_Values": [w for _, w in m[3]],
                  "GrantedEffectsPerLevel": [], "RadiusJewelType": m[4],
                  **{f"Stat{n}": (stats.index(m[2][n - 1][0]) if n <= len(m[2]) else None) for n in range(1, 9)},
                  **{f"Stat{n}Value": (list(m[2][n - 1][1]) if n <= len(m[2]) else [0, 0]) for n in range(1, 9)}}
                 for i, m in enumerate(MODS)] + [{"Id": "Gear", "Level": 1, "Domain": 1, "GenerationType": 1, "Families": [],
                                                   "SpawnWeight_Tags": [], "SpawnWeight_Values": [],
                                                   "GrantedEffectsPerLevel": [], "RadiusJewelType": 3,
                                                   **{f"Stat{n}": None for n in range(1, 9)},
                                                   **{f"Stat{n}Value": [0, 0] for n in range(1, 9)}}],
        "BaseItemTypes": [{"Id": f"Metadata/Items/Jewels/{n}", "ItemClass": 1, "Name": n, "DropLevel": 20, "ModDomain": 11,
                           "Tags": [TAGS.index(t) for t in tags], "Implicit_Mods": [[m[0] for m in MODS].index(i) for i in imp]}
                          for n, tags, imp in BASES] + [{"Id": "Ring1", "ItemClass": 0, "Name": "Ring", "DropLevel": 1,
                                                         "ModDomain": 1, "Tags": [], "Implicit_Mods": []}],
        "PassiveSkills": [{"Id": "a", "PassiveSkillGraphId": SOCKET_A, "Name": "S", "IsJewelSocket": True, "IsAnointmentOnly": False},
                          {"Id": "b", "PassiveSkillGraphId": SOCKET_B, "Name": "S", "IsJewelSocket": True, "IsAnointmentOnly": False},
                          {"Id": "c", "PassiveSkillGraphId": PLAIN, "Name": "N", "IsJewelSocket": False, "IsAnointmentOnly": False},
                          {"Id": "d", "PassiveSkillGraphId": ANOINT, "Name": "A", "IsJewelSocket": True, "IsAnointmentOnly": True},
                          {"Id": "e", "PassiveSkillGraphId": SINISTER, "Name": "V", "IsJewelSocket": True, "IsAnointmentOnly": False}],
        "PassiveJewelSlots": [{"Slot": 0, "SinisterJewelSocket": False}, {"Slot": 4, "SinisterJewelSocket": True}],
    }


def snapshot(mutate=None, build_no="27491293"):
    body = jewels.project(tables(), GEN)
    snap = {"schema": jewels.SCHEMA, "sources": {"steam_build": build_no}, **body,
            "stat_text": stat_text({s for m in body["mods"] for s, _ in m["stats"]})}
    if mutate:
        mutate(snap)
    return snap, content_hash(snap)


def passives_with(build_no=None, sockets=(SOCKET_A, SOCKET_B, ANOINT, SINISTER), extra=()):
    snap = passive_snapshot(*NODES, *((s, []) for s in sockets), (PLAIN, [("damage_+%", 1)]), *extra)
    if build_no:
        snap["sources"] = {"steam_build": build_no}
    return snap


def engine(jewel_snap="default", passive_build="27491293"):
    pas = passives_with(passive_build)
    gears = gear2()
    d = sets(attack=True, mut=lambda d: d.update(schema="catalog.typed_damage/3", supports_catalog="v2", supports=[],
                                                crit=[{"effect_id": "fire", "level": 1, "part": 1, "attack_raw": 0,
                                                       "spell_raw": 0, "crit_raw": None}]) or d["weapons"].append(
        {**__import__("damage_fixtures").BOW, "base_id": "bow2", "weapon_row": 1, "base_row": 4}))
    snap = snapshot() if jewel_snap == "default" else jewel_snap
    return DamageReplay(*d, passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)),
                        conversions=conversions2(), class_base=class_with(__import__("campaign_fixture").SNAPSHOT),
                        jewels=snap), d[0]


def scorer(**kw):
    eng, costs = engine(**kw)
    return cs.ClientScorer(eng, costs, None, {"damage": "t"}, F(0))


def jewel(node=SOCKET_A, base="Ruby", rarity="Rare", mods=(("JAttack", [10]),)):
    return {"node": node, "base_id": f"Metadata/Items/Jewels/{base}", "rarity": rarity,
            "mods": [{"mod_id": m, "values": v} for m, v in mods]}


def score(sc, jewels_=(), nodes=(SOCKET_A, SOCKET_B), **kw):
    return sc.score(build(nodes=tuple(nodes), jewels=tuple(jewels_), **kw), bare())


def refused_with(sc, text, jewels_, nodes=(SOCKET_A, SOCKET_B)):
    out = score(sc, jewels_, nodes)
    assert out.status == "refused" and any(text in r for r in out.reasons), out.reasons


# ---------------------------------------------------------------- the snapshot

def test_project_reads_bases_mods_limits_and_sockets():
    body = jewels.project(tables(), GEN)
    assert body["class"] == "Jewel" and body["domain"] == 11 and body["radius_none"] == 3
    assert [b["name"] for b in body["bases"]] == ["Emerald", "Ruby", "Time-Lost Ruby", "Timeless Jewel"]
    assert len(body["mods"]) == len(MODS)  # the domain-1 mod and the ring are not jewel data
    assert body["rarity"]["Rare"] == {"min_mods": 4, "max_mods": 6, "max_prefix": 3, "max_suffix": 3}
    assert [s["graph_id"] for s in body["sockets"]] == [SOCKET_A, SOCKET_B, ANOINT, SINISTER]
    assert [(s["anointment_only"], s["sinister"]) for s in body["sockets"]] == [(False, False)] * 2 + [(True, False), (False, True)]
    assert next(m for m in body["mods"] if m["id"] == "JAttack")["generation"] == "PREFIX"


def test_load_pins_the_digest():
    snap, digest = snapshot()
    index = jewels.load(snap, digest)
    assert index.bases["Metadata/Items/Jewels/Ruby"]["tags"] == ["jewel", "strjewel"] and set(index.sockets) == {100, 101, 103, 104}
    for bad in ("0" * 64, content_hash({})):
        with pytest.raises(ValueError, match="stale"):
            jewels.load(snap, bad)
    edited = copy.deepcopy(snap)
    edited["mods"][0]["stats"][0][1] = [1, 99]
    with pytest.raises(ValueError, match="stale"):
        jewels.load(edited, digest)


def test_stale_pairing_is_refused():
    with pytest.raises(ValueError, match="another Steam build"):
        engine(passive_build="27491294")
    with pytest.raises(ValueError, match="not passive nodes"):
        engine(jewel_snap=snapshot(lambda s: s["sockets"].append({"graph_id": 555, "id": "x", "name": "x"})))


def test_a_jewels_snapshot_needs_the_rules_that_read_gear_text():
    pas = passives_with()
    d = sets(attack=True)
    with pytest.raises(ValueError, match="typed-hit/6"):
        DamageReplay(*d, jewels=snapshot())
    assert pas  # the passive fixture itself is valid


# ---------------------------------------------------------------- sockets

def test_a_jewel_in_an_allocated_socket_counts():
    sc = scorer()
    base, got = score(sc), score(sc, [jewel()])
    assert got.status == "scored" and got.dps > base.dps
    assert any(r[0] == f"item:Jewel {SOCKET_A}:JAttack" for r in got.applied)


@pytest.mark.parametrize("node, nodes, text", [
    (SOCKET_B, (SOCKET_A,), "socket 101 is not allocated"),
    (PLAIN, (PLAIN, SOCKET_A), "node 102 is not a jewel socket"),
    (MISSING, (SOCKET_A,), "node 999 is unknown"),
    (ANOINT, (ANOINT, SOCKET_A), "socket 103 is not a tree socket"),
    (SINISTER, (SINISTER, SOCKET_A), "socket 104 is not a tree socket"),
])
def test_a_jewel_in_a_bad_socket_is_refused_with_the_reason(node, nodes, text):
    refused_with(scorer(), text, [jewel(node)], nodes)


def test_a_socket_holds_one_jewel():
    refused_with(scorer(), "holds more than one jewel", [jewel(), jewel(mods=(("JSpeed", [3]),))])


def test_two_sockets_two_jewels_add_up():
    sc = scorer()
    one = score(sc, [jewel()])
    two = score(sc, [jewel(), jewel(SOCKET_B, mods=(("JSpeed", [3]),))])
    assert two.status == "scored" and two.rate > one.rate and two.dps > one.dps


# ---------------------------------------------------------------- refusals

@pytest.mark.parametrize("j, text", [
    (jewel(base="Time-Lost Ruby"), "radius jewel"),
    (jewel(base="Timeless Jewel"), "not a regular drop base"),
    (jewel(rarity="Unique"), "unique jewel"),
    (jewel(rarity="Gold"), "unknown rarity"),
    (jewel(base="Nope"), "unknown jewel base"),
    (jewel(mods=(("JRadius", [4]),)), "radius mod"),
    (jewel(mods=(("JUnique", [35]),)), "unique mod"),
    (jewel(mods=(("JCorrupt", [8]),)), "corrupted mod"),
    (jewel(mods=(("JDexOnly", [4]),)), "cannot roll on Ruby"),
    (jewel(mods=(("JAttack", [10]), ("JAttack2", [15]))), "family already on the jewel"),
    (jewel(mods=(("JNope", [1]),)), "unknown jewel mod"),
    (jewel(rarity="Normal"), "Normal allows 0 prefixes"),
    (jewel(rarity="Magic", mods=(("JAttack", [10]), ("JArmour", [14]))), "Magic allows 1 prefixes, 1 suffixes"),
    (jewel(rarity="Rare", mods=(("JAttack", [10]), ("JArmour", [14]), ("JLife", [5]), ("JFire", [9]))), "Rare allows 3 prefixes"),
])
def test_out_of_scope_jewels_are_refused_with_a_reason(j, text):
    refused_with(scorer(), text, [j])


def test_minimum_mods_are_not_enforced_but_maximums_are():
    one = jewel(rarity="Rare", mods=(("JAttack", [10]),))  # Rare lists 4 to 6 mods in the client: an under-rolled rare is legal
    assert score(scorer(), [one]).status == "scored"


def test_a_value_outside_the_client_range_is_refused():
    refused_with(scorer(), "outside 8..12", [jewel(mods=(("JAttack", [13]),))])


def test_a_jewel_without_a_snapshot_is_refused_and_the_scorer_is_unchanged():
    plain = scorer(jewel_snap=None)
    refused_with(plain, "jewels need", [jewel()])
    assert plain.replay.jewel_index is None


def test_jewel_slots_are_not_worn_item_slots():
    items = (wear("Weapon 1", "bow1"), wear(f"Jewel {SOCKET_A}", "x", ("RingFire", [15])))
    out = scorer().score(build(items=items, nodes=(SOCKET_A,)), bare())
    assert out.status == "refused" and any("jewel slots go in jewels, not items" in r for r in out.reasons), out.reasons


# ---------------------------------------------------------------- opt-in

def test_a_build_without_jewels_scores_the_same_with_or_without_the_snapshot():
    with_snapshot, without = scorer(), scorer(jewel_snap=None)
    a, b = score(with_snapshot), score(without)
    assert a.digest == b.digest and a.as_dict() == b.as_dict()
    explicit = with_snapshot.score(build(nodes=(SOCKET_A,), jewels=()), bare())
    assert explicit.digest == with_snapshot.score(build(nodes=(SOCKET_A,)), bare()).digest
    req = HitRequest(0, "fire", 1, "t")
    assert req.jewels == () and cs.Build("Ranger", 50, "fire", 1).jewels == ()


# ---------------------------------------------------------------- stat kinds

def test_hit_rows_apply_inc_damage_attack_speed_and_crit_multiplier():
    sc = scorer()
    base = score(sc)
    dmg = score(sc, [jewel(mods=(("JAttack", [12]),))])
    speed = score(sc, [jewel(mods=(("JSpeed", [4]),))])
    crit = score(sc, [jewel(mods=(("JCrit", [18]),))])
    assert dmg.damage > base.damage and dmg.rate == base.rate
    assert speed.rate > base.rate and speed.damage == base.damage
    assert crit.status == "scored" and crit.damage >= base.damage
    assert any(r[1] == "Speed" and r[3] == 4 for r in speed.applied)
    assert any(r[1] == "CritMultiplier" and r[3] == 18 for r in crit.applied)


def test_defence_rows_apply_life_and_maximum_resistance():
    sc = scorer()
    base = score(sc).survival
    got = score(sc, [jewel(mods=(("JLife", [6]), ("JMaxFire", [1])))]).survival
    assert got["life"] > base["life"]
    d0 = defences_of(sc)
    d1 = defences_of(sc, [jewel(mods=(("JMaxFire", [1]),))])
    assert d1["resistances"]["Fire"]["max"] == d0["resistances"]["Fire"]["max"] + 1


def defences_of(sc, jewels_=()):
    from pob2opt.combat.defences import defences
    return defences(sc.index, "Ranger", 50, (SOCKET_A, SOCKET_B), (wear("Weapon 1", "bow1"),), sc.passives, sc.gear, -60,
                    None, sc.weapons, None, frozenset(), {}, tuple(jewels_), sc.replay.jewel_index)


def test_armour_percent_is_a_global_row_on_a_jewel():
    d = defences_of(scorer(), [jewel(mods=(("JArmour", [18]),))])
    assert (f"item:Jewel {SOCKET_A}:JArmour", "Armour", "INC", 18) in d["applied"]


def test_a_stat_the_lexicon_cannot_read_counts_against_coverage():
    sc = scorer()
    read = score(sc, [jewel(mods=(("JAttack", [10]),))])
    unread = score(sc, [jewel(mods=(("JAttack", [10]), ("JUnread", [5])))])
    assert any(r[0] == f"item:Jewel {SOCKET_A}:JUnread" for r in unread.refused)
    assert unread.coverage < read.coverage
    assert unread.dps == read.dps  # an unread stat adds nothing: it is listed, never guessed


def test_jewel_rows_do_not_touch_the_worn_weapon_blocks():
    sc = scorer()
    items = (wear("Weapon 1", "bow1"),)
    a = sc.score(build(items=items, nodes=(SOCKET_A,)), bare())
    b = sc.score(build(items=items, nodes=(SOCKET_A,), jewels=(jewel(),)), bare())
    assert a.status == b.status == "scored" and b.dps > a.dps
