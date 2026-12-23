"""Unique and radius jewels (#380): distances, radii, changed and conquered passives, counts, limits, the opt-in and the coverage
claims. Synthetic tables only; the client run is scripts/check_unique_jewels.py (docs/evidence/UNIQUE-JEWELS/README.md)."""
import base64
import copy
import importlib
import inspect
import pkgutil
import struct
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
from hand_stat_text import stat_text  # noqa: E402
from test_client_score import bare, build  # noqa: E402
from test_jewels import PLAIN, SINISTER, SOCKET_A, SOCKET_B, jewel, scorer, snapshot as jewel_snapshot  # noqa: E402

from pob2opt import evaluation  # noqa: E402
from pob2opt.catalog import jewels, unique_jewels as catalog  # noqa: E402
from pob2opt.catalog.passive_tree import TreeIndex  # noqa: E402
from pob2opt.catalog.passives import PassiveIndex  # noqa: E402
from pob2opt.combat import unique_jewels as uj  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

SMALL, SMALL2, NOTABLE, KEY, ATTR, FAR = 201, 202, 203, 204, 205, 206
BASE = "Metadata/Items/Jewels/Ruby"
SWAP = "local_jewel_nearby_passives_str_to_dex"
BLOCK, FRENZY = uj.SCALED, "local_unique_jewel_cold_resistance_also_grants_frenzy_charge_on_kill_chance"
GRANT = "local_jewel_small_passives_grant_x"
EXTRA = "local_historic_abyss_jewel_conquered_small_passives_grant_x"
STAT_ROWS = {
    "URadius": [(uj.BASE_RADIUS, 1000, 1000)], "UEffect": [(uj.EFFECT_ANY, 0, 100)], "UNone": [(uj.NOTHING_NOTABLE, 1, 1)],
    "USwap": [(SWAP, 1, 1)], "UBlock": [(BLOCK, 1, 100)], "UFrenzy": [(FRENZY, 1, 1)],
    "UInt": [("local_unique_jewel_chaos_damage_+%_per_10_int_in_radius", 1, 5)],
    "ULife": [("local_unique_jewel_additional_life_per_X_int_in_radius", 1, 50)],
    "USlam": [("local_unique_jewel_ground_slam_angle_+%_with_50_str_in_radius", 1, 50)], "UCopy": [(uj.COPY, 1, 1)],
    "UBare": [(uj.NOTHING_SMALL, 1, 1)], "URing": [(uj.RING, 1, 3)], "UFree": [(uj.DISCONNECTED, 1, 1)],
    "UStart": [("local_jewel_can_allocate_passives_from_dex_start", 1, 1)], "UVoices": [(uj.VOICES, 1, 2)],
    "UStack": [("elemental_damage_+%_per_stackable_unique_jewel", 1, 20), (uj.STACKS, 1, 1)],
    "UTime": [(uj.CONQUERED, 1, 2), (uj.SEED, 1, 9), (uj.CONQUEROR, 1, 2), (uj.REVISION, 1, 1), (uj.HIDDEN_SEED, 0, 0)],
    "ULight": [("local_unique_jewel_one_additional_maximum_lightning_damage_per_X_dex", 1, 50), (uj.LIGHTNING, 1, 9)],
    "UGrant": [(GRANT, 1, 9)], "UExtra": [(EXTRA, 1, 9)], "UFire": [("local_unique_jewel_damage_increases_applies_to_fire_damage", 1, 1)],
    "USkill": [(uj.SKILL, 0, 0), (uj.SKILL_LEVEL, 1, 3)],
    "UNotable": [(uj.NOTABLES[0], NOTABLE, NOTABLE)], "UAdorned": [(uj.ADORNED["Magic"], 1, 100)],
}
CONQUEST = {
    "versions": [["None", {k: [0, [0, 0]] for k in ("attribute", "small", "notable")} | {"keystone": [100, [0, 0]]}],
                 ["First", {"attribute": [0, [1, 1]], "small": [100, [0, 0]], "notable": [100, [0, 0]], "keystone": [100, [0, 0]]}],
                 ["Second", {"attribute": [0, [0, 0]], "small": [0, [0, 0]], "notable": [0, [1, 1]], "keystone": [100, [0, 0]]}]],
    "passives": [
        {"id": i, "version": 1, "kinds": k, "stats": s, "conqueror": c, "revisions": r, "additions": [0, 0]} for i, k, s, c, r in (
            ("small_1", ["small"], [["tribute", [5, 5]]], 0, [0, 100]), ("notable_1", ["notable"], [["damage_+%", [10, 20]]], 0, [0, 100]),
            ("notable_2", ["notable"], [["tribute", [9, 9]]], 0, [0, 100]), ("key_1", ["keystone"], [["key_a", [1, 1]]], 1, [0, 100]),
            ("key_2_old", ["keystone"], [["key_old", [1, 1]]], 2, [0, 0]), ("key_2", ["keystone"], [["key_b", [1, 1]]], 2, [1, 100]))],
    "additions": [{"id": i, "version": v, "kinds": k, "stats": s, "conqueror": 0, "revisions": [0, 255], "additions": [0, 0]} for i, v, k, s in (
        ("attr_add", 1, ["attribute"], [["tribute", [3, 3]]]), ("add_a", 2, ["notable"], [["base_maximum_life", [5, 10]]]),
        ("add_b", 2, ["notable"], [["base_strength", [4, 4]]]))],
    "extra": [[EXTRA, "tribute", "small", 1]]}


def body(**over):
    near = [[0.0, SOCKET_A], [100.0, SMALL], [200.0, SMALL2], [300.0, NOTABLE], [400.0, KEY], [500.0, ATTR], [840.0, PLAIN], [841.0, FAR]]
    out = {
        "schema": catalog.SCHEMA, "sources": {"steam_build": "27491293"}, "multiplier": [84, 100],
        "radii": [["Small", 300, 0, 1000], ["Medium", 500, 200, 1150], ["Large", 1200, 600, 1300]],
        "names": {"Lone": 1, "Plain Name": None, "Spectrum": 3},
        "mods": [{"id": i, "radius": 3, "stats": [[s, [lo, hi]] for s, lo, hi in rows]} for i, rows in STAT_ROWS.items()]
        + [{"id": "URare1", "radius": catalog.SMALL, "stats": [["damage_+%", [1, 9]]]}],
        "transforms": [["local_jewel_transform_x", "cold_damage_+%", "lightning_damage_+%"]],
        "grants": [{"stat": GRANT, "grants": "damage_+%", "replaces": False, "small": True, "notable": False, "keystone": False}],
        "attributes": {"Str": ["base_strength", 5], "Dex": ["base_dexterity", 5], "Int": ["base_intelligence", 5]},
        "skills": {"1": ["other"], "2": ["fire"]}, "conquest": CONQUEST,
        "kinds": {str(k): v for k, v in {SOCKET_A: "socket", SOCKET_B: "socket", SMALL: "small", SMALL2: "small", NOTABLE: "notable",
                                         KEY: "keystone", ATTR: "attribute", PLAIN: "small", FAR: "small"}.items()},
        "distances": {"sockets": {str(SOCKET_A): near, str(SOCKET_B): [[0.0, SOCKET_B], [10.0, SMALL]], str(SINISTER): [[0.0, SINISTER]]},
                      "keystones": {str(KEY): [[0.0, KEY], [50.0, FAR]]}},
        "fixed": ["flag"], "stat_text": stat_text({"damage_+%", "elemental_damage_+%_per_stackable_unique_jewel"})}
    return {**out, **over}


def index(**over):
    snap = body(**over)
    return catalog.load(snap, content_hash(snap))


def base_index():
    return jewels.load(*jewel_snapshot())


def passives(**stats):
    rows = {SOCKET_A: [], SOCKET_B: [], SINISTER: [], SMALL: [["cold_damage_+%", 10], ["flag", 1]], SMALL2: [["base_strength", 21]],
            NOTABLE: [["damage_+%", 20], ["base_cold_damage_resistance_%", 7], ["base_fire_damage_resistance_%", 7]], KEY: [["key_own", 1]],
            ATTR: [[uj.ANY_ATTRIBUTE, 1]], PLAIN: [["damage_+%", 1]], FAR: [["damage_+%", 3]]}
    rows.update({int(k[1:]): v for k, v in stats.items()})
    out = PassiveIndex({g: {"id": str(g), "stats": s} for g, s in rows.items()})
    out.derived = {}
    return out


def unique(*mods, node=SOCKET_A, name="Plain Name", **extra):
    return {"node": node, "base_id": BASE, "rarity": "Unique", "name": name,
            "mods": [{"mod_id": m, "values": [v] if type(v) is int else list(v)} for m, v in mods], **extra}


def apply(*held, nodes=(), pas=None, idx=None, choices=(), **kw):
    b = cs.Build("Monk", 90, "fire", 1, nodes=tuple({j["node"] for j in held}) + tuple(nodes), jewels=held, choices=choices, **kw)
    return uj.apply(idx or index(), base_index(), pas or passives(), b)


def after(out, node):
    return dict(out[0][node]["stats"])


RADIUS = ("URadius", 1000)


# ---------------------------------------------------------------- the snapshot

def distances(sockets, keystones):
    head, rows = b"", b""
    first = 0
    for c, listed in list(sockets.items()) + list(keystones.items()):
        head += struct.pack("<3H", c, first, len(listed))
        rows += b"".join(struct.pack("<fHH", d, n, 0) for d, n in listed)
        first += len(listed)
    return struct.pack("<3H", len(sockets), len(keystones), first) + head + rows


def test_distance_list():
    data = distances({1: [(0.0, 1), (5.5, 2)]}, {9: [(0.0, 9)]})
    assert catalog.parse_distances(data) == {"sockets": {1: [[0.0, 1], [5.5, 2]]}, "keystones": {9: [[0.0, 9]]}}
    with pytest.raises(ValueError, match="size"):
        catalog.parse_distances(data + b"\0")
    with pytest.raises(ValueError, match="malformed"):
        catalog.parse_distances(distances({1: [(5.0, 1), (0.0, 2)]}, {}))


def test_project_reads_every_table():
    stats = [uj.EFFECT_ANY, "plain", "a", "b", "base_strength", "damage_+%", EXTRA]
    mod = lambda i, domain, gen, stat, radius=3: {
        "Id": i, "Domain": domain, "GenerationType": gen, "GrantedEffectsPerLevel": [], "RadiusJewelType": radius,
        **{f"Stat{n}": stats.index(stat) if n == 1 else None for n in range(1, 9)}, **{f"Stat{n}Value": [1, 2] for n in range(1, 9)}}
    node = lambda g, **k: {"Id": f"n{g}", "PassiveSkillGraphId": g, "IsKeystone": False, "IsNotable": False, "IsJewelSocket": False,
                           "IsAttribute": False, "Characters": [], "Stats": [], "Stat1Value": 0, **k}
    alt = {"Id": "alt", "AlternateTreeVersion": 1, "PassiveType": [3], "Stats": [2], "SpawnWeight": 100, "ConquerorIndex": 0, "Random": [0, 0],
           "ConquerorVersion": 0, "ConquerorSpawnWeight": 100, **{f"Stat{n}": [n, n] for n in range(1, 7)}}
    tables = {
        "Mods": [mod("Keep", 1, 3, uj.EFFECT_ANY), mod("Plain", 1, 3, "plain"), mod("Granted", 1, 3, "plain", 1), mod("Prefix", 1, 1, uj.EFFECT_ANY)],
        "Stats": [{"Id": s, "Semantic": 4 if s == "a" else 1, "IsScalable": s != "b"} for s in stats],
        "PassiveSkills": [node(1, IsJewelSocket=True), node(2, IsNotable=True), node(3, IsAttribute=True, Stats=[4], Stat1Value=5), node(4, Characters=[0])],
        "PassiveSkillVariants": [{"Type": 0, "Variant": 2}], "PassiveSkillVariantTypes": [{"Id": "GenericAttribute"}],
        "PassiveJewelRadii": [{"ID": "S", "RingOuterRadius": 2, "RingInnerRadius": 1, "Radius": 3}],
        "PassiveJewelTransformations": [{"Stat": 0, "BaseStat": 2, "TransformedStat": 3}],
        "PassiveJewelNodeModifyingStats": [{"JwelStat": 0, "Stat": 1}], "UniqueJewelLimits": [{"JewelName": 0, "Limit": 1}],
        "Words": [{"Text": "One"}, {"Text": "Two"}, {"Text": "Ring"}],
        "UniqueStashLayout": [{"WordsKey": 1, "UniqueStashTypesKey": 1}, {"WordsKey": 2, "UniqueStashTypesKey": 0}],
        "UniqueStashTypes": [{"Id": "Ring"}, {"Id": "Jewel"}], "GameConstants": [{"Id": "PassiveTreeJewelDistanceMultiplier", "Value": 84, "Divisor": 100}],
        "SkillGemsForUniqueStat": [{"Index": 0, "SkillGems": [0]}], "SkillGems": [{"GemEffects": [0]}], "GemEffects": [{"GrantedEffect": 0}],
        "GrantedEffects": [{"Id": "fire"}],
        "AlternateTreeVersions": [{"ConquerorType": "First", "SmallAttributeReplaced": True, "SmallNormalPassiveReplaced": False,
                                   "SmallAttributePassiveSkillAdditions": [0, 0], "SmallNormalPassiveSkillAdditions": [1, 1], "NotableAdditions": [1, 2],
                                   "NotableReplacementSpawnWeight": 20}],
        "AlternatePassiveSkills": [alt, {**alt, "Id": "never", "SpawnWeight": 0}],
        "AlternatePassiveAdditions": [{k: alt[k] for k in ("AlternateTreeVersion", "SpawnWeight", "Stats", "Stat1", "Stat2", "Stat3", "PassiveType")} | {"Id": "add"}],
        "AlternateTreeExtraAdditionsFromJewelStats": [{"Id": 6, "Stat": 5, "NodeType": 2, "JewelType": 1}]}
    raw = {"tables": tables, "binary": {
        catalog.DISTANCES: base64.b64encode(distances({1: [(0.0, 1), (9.0, 2), (10.0, 3), (11.0, 4)]}, {})),
        catalog.MODIFYING: base64.b64encode(struct.pack("<I", 1) + bytes(32) + bytes([0, 1, 0, 1]))}}
    got = catalog.project(raw, {1: "PREFIX", 3: "UNIQUE"}, {1: "ITEM"})
    assert [m["id"] for m in got["mods"]] == ["Granted", "Keep"] and got["kinds"] == {"1": "socket", "2": "notable", "3": "attribute", "4": "start"}
    assert got["names"] == {"One": 1, "Two": None} and got["fixed"] == ["a", "b"] and got["skills"] == {"0": ["fire"]}
    assert got["grants"] == [{"stat": uj.EFFECT_ANY, "grants": "plain", "replaces": False, "small": True, "notable": False, "keystone": True}]
    assert got["conquest"]["versions"][0][1]["notable"] == [20, [1, 2]] and [r["id"] for r in got["conquest"]["passives"]] == ["alt"]
    assert got["conquest"]["extra"] == [[EXTRA, "damage_+%", "small", 1]] and got["attributes"] == {"Str": ["base_strength", 5]}


def test_load_refuses_a_stale_snapshot_and_another_build():
    snap = body()
    with pytest.raises(ValueError, match="stale"):
        catalog.load(snap, "0")
    with pytest.raises(ValueError, match="another Steam build"):
        catalog.check_pairing(index(sources={"steam_build": "1"}), base_index(), passives())
    with pytest.raises(ValueError, match="not nodes"):
        catalog.check_pairing(index(), base_index(), {})


# ---------------------------------------------------------------- the radius

def test_radius():
    idx = index()
    assert uj.radius(idx, {uj.BASE_RADIUS: 1000}) == (0, 840) and uj.radius(idx, {}) is None
    assert uj.radius(idx, {uj.BASE_RADIUS: 1000}, increase=25) == (0, 1050)
    assert uj.radius(idx, {uj.RING: 2}) == (168, 420)
    assert uj.radius(idx, {uj.BASE_RADIUS: 1000, uj.INNER_GAP: 200}) == (672, 840)
    with pytest.raises(ValueError, match="ring"):
        uj.radius(idx, {uj.RING: 9})


def test_both_ends_of_the_radius_are_in_and_sockets_are_not_changed():
    _, _, report = apply(unique(RADIUS, ("UEffect", 100)))
    assert report.jewels[0]["nodes"] == (SMALL, SMALL2, NOTABLE, KEY, ATTR, PLAIN)  # 840 is in, 841 is not
    assert apply(unique(("URing", 2)))[2].jewels[0]["nodes"] == (SMALL2, NOTABLE, KEY)


# ---------------------------------------------------------------- changed passives

def test_effect_scales_everything_but_flags_and_keystones():
    out = apply(unique(RADIUS, ("UEffect", 50)), nodes=(SMALL, NOTABLE, KEY))
    assert after(out, SMALL) == {"cold_damage_+%": 15, "flag": 1}
    assert after(out, NOTABLE)["damage_+%"] == 30 and after(out, NOTABLE)["base_cold_damage_resistance_%"] == 10  # 10.5 cut
    assert KEY not in out[2].passives
    assert uj.scaled(-7, 50) == -10


def test_notables_and_small_passives_that_grant_nothing():
    out = apply(unique(RADIUS, ("UNone", 1)), nodes=(SMALL, NOTABLE))
    assert after(out, NOTABLE) == {} and SMALL not in out[2].passives
    out = apply(unique(RADIUS, ("UBare", 1)), nodes=(SMALL, NOTABLE))
    assert after(out, SMALL) == {} and NOTABLE not in out[2].passives


def test_transformed_and_added_stats():
    fire = apply(unique(RADIUS, ("UFire", 1)), nodes=(SMALL, NOTABLE))
    assert after(fire, SMALL) == {"fire_damage_+%": 10, "flag": 1} and NOTABLE not in fire[2].passives
    assert after(apply(unique(RADIUS, ("UBlock", 50)), nodes=(NOTABLE,)), NOTABLE)["monster_base_block_%"] == 3
    assert after(apply(unique(RADIUS, ("UFrenzy", 1)), nodes=(NOTABLE,)), NOTABLE)["add_frenzy_charge_on_kill_%_chance"] == 7
    assert after(apply(unique(RADIUS, ("UGrant", 4)), nodes=(SMALL, NOTABLE)), SMALL)["damage_+%"] == 4
    small = apply(unique(RADIUS, ("URare1", 4)), nodes=(SMALL, NOTABLE, ATTR))
    assert after(small, SMALL)["damage_+%"] == 4 and set(small[2].passives) == {SMALL}


def test_rare_jewels_take_the_time_lost_bases_of_one_attribute():
    refused = lambda *tags: uj._affix_reasons([], {"name": "x", "tags": ["jewel", *tags]}, "Rare", base_index())
    assert refused("strjewel") == refused("str_radius_jewel", "radius_jewel", "not_for_sale") == []
    for tags in (("strjewel", "dexjewel", "not_for_sale"), ("str_radius_jewel", "dex_radius_jewel", "radius_jewel", "not_for_sale")):
        assert refused(*tags) == ["x: not a regular drop base"]


def test_two_swaps_of_one_attribute_take_it_twice():
    """The client keeps one change per passive and adds each jewel's, worked out from the passive's own stats (0x22be720, 0x22c5580)."""
    held = [unique(RADIUS, ("USwap", 1), node=n) for n in (SOCKET_A, SOCKET_B)]
    near = {"sockets": {str(n): [[9.0, SMALL2]] for n in (SOCKET_A, SOCKET_B)}, "keystones": {}}
    assert after(apply(*held, nodes=(SMALL2,), idx=index(distances=near)), SMALL2) == {"base_strength": -21, "base_dexterity": 42}


def test_the_lightning_of_dexterity_counts_the_jewels_own_twice():
    out = apply(unique(RADIUS, ("USwap", 1), ("ULight", [10, 3])), nodes=(SMALL2,))
    assert after(out, SOCKET_A)[uj.LIGHTNING] == 3 + 3 + 21 // 10  # 0x22c8385


def test_attributes_swap_and_a_stat_of_both_doubles():
    assert uj._swap("base_strength", "Str", "Dex") == ("base_dexterity", 1)
    assert uj._swap("base_strength_and_dexterity", "Str", "Dex") == ("base_dexterity", 2)
    assert uj._swap("base_strength_and_intelligence", "Str", "Dex") == ("base_dexterity_and_intelligence", 1)
    out = apply(unique(RADIUS, ("USwap", 1)), nodes=(SMALL2, ATTR), choices=((ATTR, "Str"),))
    assert after(out, SMALL2) == {"base_dexterity": 21} and after(out, ATTR) == {"base_dexterity": 5}
    assert out[1].choices == ()  # the choice is spent, the base scorer does not add it again


def test_every_jewel_changes_the_original_stats():
    held = (unique(RADIUS, ("UFire", 1)), unique(RADIUS, ("UEffect", 100), node=SOCKET_B))
    assert after(apply(*held, nodes=(SMALL,)), SMALL) == after(apply(*held[::-1], nodes=(SMALL,)), SMALL) == {"fire_damage_+%": 20, "flag": 1}


# ---------------------------------------------------------------- counts

def test_stats_per_attribute_count_allocated_passives():
    pas = passives(**{f"n{SMALL}": [["base_intelligence", 14]], f"n{SMALL2}": [["base_intelligence", 100]]})
    gives = lambda nodes, *mods, **kw: apply(unique(RADIUS, *mods), nodes=nodes, pas=pas, **kw)[2].jewels[0]["gives"]
    assert gives((SMALL,), ("UInt", 3)) == {"chaos_damage_+%": 4}  # 3 * 14 / 10
    assert gives((SMALL, ATTR), ("ULife", 5), choices=((ATTR, "Int"),)) == {"base_maximum_life": 3}  # 19 / 5
    assert gives((), ("UInt", 3)) == {}


def test_threshold_counts_unallocated_passives_and_needs_40():
    enough = passives(**{f"n{SMALL}": [["base_strength", 19]]})
    assert apply(unique(RADIUS, ("USlam", 30)), pas=enough)[2].jewels[0]["gives"] == {"ground_slam_angle_+%": 30}
    short = passives(**{f"n{SMALL}": [["base_strength", 18]]})
    assert apply(unique(RADIUS, ("USlam", 30)), pas=short)[2].jewels[0]["gives"] == {}


def test_copies_unallocated_small_passives():
    out = apply(unique(RADIUS, ("UCopy", 1)), nodes=(SMALL,))
    assert out[2].jewels[0]["gives"] == {"base_strength": 21, "damage_+%": 1}  # SMALL2 and PLAIN, not the notable or the attribute choice
    assert after(out, SOCKET_A) == {"base_strength": 21, "damage_+%": 1}


def test_grand_spectrum_counts_itself():
    row = {"requires": ("per Grand Spectrum",)}
    idx = index()
    idx.derived = {"elemental_damage_+%_per_stackable_unique_jewel": row}
    held = [unique(("UStack", (12, 1)), node=n, name="Spectrum") for n in (SOCKET_A, SOCKET_B)]
    _, b, report = apply(*held, idx=idx)
    assert b.counts == {"per Grand Spectrum": 2} == report.counts and dict(b.spirit_inputs) == {"unique_jewels": 2}
    with pytest.raises(ValueError, match="its jewels are 2"):
        apply(*held, idx=idx, counts={"per Grand Spectrum": 3})


def test_granted_notable_counts_once():
    out = apply(unique(("UNotable", NOTABLE)))
    assert after(out, SOCKET_A) == dict(passives()[NOTABLE]["stats"])
    assert after(apply(unique(("UNotable", NOTABLE)), nodes=(NOTABLE,)), SOCKET_A) == {}


def test_the_level_pair_of_a_skill_stays_a_pair_per_jewel():
    out = apply(unique(("USkill", (2, 3))), unique(("USkill", (1, 2)), node=SOCKET_B))
    assert after(out, SOCKET_A) == {uj.SKILL: 2, uj.SKILL_LEVEL: 3} and after(out, SOCKET_B) == {uj.SKILL: 1, uj.SKILL_LEVEL: 2}
    with pytest.raises(ValueError, match="unknown skill number 0"):
        apply(unique(("USkill", (0, 3))))


def test_a_socket_that_holds_no_unique_jewel():
    own = passives(**{f"n{SOCKET_A}": [[uj.NO_UNIQUE, 1]]})
    with pytest.raises(ValueError, match="holds no unique jewel"):
        apply(unique(("UNotable", NOTABLE)), pas=own)
    assert after(apply(jewel(rarity="Magic", mods=[("JAttack", [11])]), pas=own), SOCKET_A)["attack_damage_+%"] == 11


def test_corrupted_magic_jewels_give_more():
    adorned = unique(("UAdorned", 50), node=SOCKET_B)
    rare = jewel(rarity="Magic", mods=[("JAttack", [11])])
    assert after(apply(adorned, {**rare, "corrupted": True}), SOCKET_A) == {"attack_damage_+%": 16}
    assert after(apply(adorned, rare), SOCKET_A) == {"attack_damage_+%": 11}


# ---------------------------------------------------------------- conquered passives

def timeless(version=1, conqueror=2, rows=(), extra=(), **kw):
    return unique(RADIUS, ("UTime", (version, 1, conqueror, 1, 0)), *extra, conquered=rows, **kw)


def test_conquered_passives_without_a_draw():
    out = apply(timeless(extra=[("UExtra", 2)]), nodes=(SMALL, KEY, ATTR), choices=((ATTR, "Dex"),))
    assert after(out, SMALL) == {"tribute": 7} and after(out, KEY) == {"key_b": 1}  # revision 1 leaves the old keystone out
    assert after(out, ATTR) == {"base_dexterity": 5, "tribute": 3}


def test_drawn_passives_are_declared():
    with pytest.raises(ValueError, match="declare in the jewel's `conquered`"):
        apply(timeless(), nodes=(NOTABLE,))
    row = {"node": NOTABLE, "passive": "notable_1", "values": [15]}
    assert after(apply(timeless(rows=[row]), nodes=(NOTABLE,)), NOTABLE) == {"damage_+%": 15}
    for bad, text in (({**row, "values": [21]}, "within"), ({**row, "passive": "key_1"}, "cannot become"), ({**row, "node": FAR}, "not in its radius")):
        with pytest.raises(ValueError, match=text):
            apply(timeless(rows=[bad]), nodes=(NOTABLE,))
    added = {"node": NOTABLE, "additions": [["add_a", [6]]]}
    assert after(apply(timeless(2, rows=[added]), nodes=(NOTABLE,)), NOTABLE)["base_maximum_life"] == 6
    with pytest.raises(ValueError, match="additions"):
        apply(timeless(2, rows=[{**added, "additions": []}]), nodes=(NOTABLE,))


def test_a_conquered_passive_ignores_the_other_jewels():
    other = unique(RADIUS, ("UEffect", 100), node=SOCKET_B)
    for held in ((timeless(), other), (other, timeless())):
        assert after(apply(*held, nodes=(SMALL,)), SMALL) == {"tribute": 5}
    with pytest.raises(ValueError, match="two timeless"):
        apply(timeless(), timeless(node=SOCKET_B), nodes=(SMALL,))


# ---------------------------------------------------------------- placement and limits

def test_refusals():
    for held, text in (
            ((unique(("UEffect", 101)),), "outside 0..100"), ((unique(("UEffect", 5), name="Nobody"),), "unknown unique jewel name"),
            ((unique(("JAttack", 10)),), "prefix mod on a unique jewel"), ((unique(("UEffect", 5), ("UEffect", 5)),), "repeats"),
            ((unique(("UEffect", 5)), unique(("UEffect", 5))), "more than one jewel"), ((unique(("UEffect", 5), conquered=[{"node": 1}]),), "conquers none"),
            ((unique(("UEffect", 5), name="Lone"), unique(("UEffect", 5), name="Lone", node=SOCKET_B)), "limited to 1, got 2"),
            ((unique(("UEffect", 5), node=PLAIN),), "not a jewel socket"), (({**jewel(), "name": "Lone"},), "only a unique jewel has a name"),
            ((jewel(mods=[("UEffect", [5])]),), "not a prefix or suffix")):
        with pytest.raises(ValueError, match=text):
            apply(*held)


def test_voices_sockets():
    base = base_index()
    base.sockets[SINISTER].update(id="voices_jewel_slot1", anointment_only=True)
    b = lambda *held: cs.Build("Monk", 90, "fire", 1, nodes=tuple(j["node"] for j in held), jewels=held)
    inside = unique(("UEffect", 5), node=SINISTER)
    with pytest.raises(ValueError, match="1 sinister sockets used, the build's jewels grant 0"):
        uj.apply(index(), base, passives(), b(inside))
    uj.apply(index(), base, passives(), b(inside, unique(("UVoices", 1))))
    base.sockets[SINISTER]["id"] = "anoint"
    with pytest.raises(ValueError, match="anointment"):
        uj.apply(index(), base, passives(), b(inside, unique(("UVoices", 1))))


def test_disconnected_passives_and_other_class_starts():
    pas = passives()
    pas.tree = TreeIndex(frozenset(pas), {1: {2}, 2: {1}, 3: {4}, 4: {3}}, {"Monk": 1, "Ranger": 3}, {}, frozenset({1, 3}))
    out = apply(unique(RADIUS, ("UFree", 1)), nodes=(SMALL,), pas=pas)[0].tree
    assert SMALL in out.loose and FAR not in out.loose and not pas.tree.loose
    assert apply(unique(("UStart", 1)), pas=pas)[0].tree.extra_starts == (3,)


# ---------------------------------------------------------------- the scorer

def test_opt_in_scores_a_unique_jewel_the_default_refuses():
    sc = scorer()
    held = unique(("JUnique", 35), RADIUS, ("UEffect", 100))
    b = build(nodes=(SOCKET_A, PLAIN), jewels=(held,))
    assert sc.score(b, bare()).status == "refused"
    empty = build(nodes=(SOCKET_A, PLAIN))
    plain = sc.score(empty, bare())
    sc.unique_jewels = index(distances={"sockets": {str(SOCKET_A): [[9.0, PLAIN]]}, "keystones": {}})
    assert sc.score(empty, bare()) == plain  # a build without jewels keeps its score and rule
    out = sc.score(b, bare())
    assert out.status == "scored" and out.rule.endswith(uj.SUFFIX) and out.dps > plain.dps
    assert (f"passive:{SOCKET_A}", "damage_+%", 35) in {tuple(r) for r in sc.raw_stats(b)} and sc.passives[PLAIN]["stats"] == [["damage_+%", 1]]
    assert sc.score(empty, bare()) == plain and sc.score(b, bare()) == out  # a scored jewel leaves nothing behind
    ordinary = build(nodes=(SOCKET_A,), jewels=(jewel(rarity="Magic", mods=[("JAttack", [10])]),))
    old = scorer().score(ordinary, bare())
    assert old.status == "scored" and sc.score(ordinary, bare()).dps == old.dps  # the same number as the jewel's own rows


def takes_a_build(fn):
    return inspect.isfunction(fn) and bool(set(uj.BUILD) & set(inspect.signature(fn).parameters))


METHODS = sorted(n for n, f in vars(cs.ClientScorer).items() if inspect.isfunction(f) and (n.startswith("score") or not n.startswith("_") and takes_a_build(f)))


@pytest.mark.parametrize("opt_in", (True, False))
@pytest.mark.parametrize("name", METHODS)
def test_a_refused_jewel_refuses_every_score(name, opt_in):
    sc = scorer()
    sc.unique_jewels = index() if opt_in else None
    b = build(nodes=(SOCKET_A,), jewels=(unique(("UEffect", 500)),))
    more = [bare() if n == "enemy" else None for n, p in list(inspect.signature(getattr(cs.ClientScorer, name)).parameters.items())[2:]
            if p.default is p.empty and p.kind is not p.VAR_KEYWORD]
    try:
        out = getattr(sc, name)(b, *more)
    except ValueError as exc:
        assert str(exc).startswith("jewel refused: ")
    else:
        assert out.status == "refused"  # some name a missing snapshot first
        assert name != "score" or "jewel refused: " in out.reasons[0]


def test_a_score_that_forgets_the_refusal_still_refuses():
    class Careless:
        def score_new(self, enemy, *, build):
            return SimpleNamespace(status="scored", dps=1)

        def score_uptime(self, build):
            return SimpleNamespace(weighted_dps=None)
    sc = uj.install(Careless)()
    base = scorer()
    sc.unique_jewels, sc.replay, sc.passives, sc.rule = index(), base.replay, base.passives, "r"
    bad, good = (build(nodes=(SOCKET_A,), jewels=(unique(("UEffect", v)),)) for v in (500, 5))
    with pytest.raises(ValueError, match="outside 0..100"):
        sc.score_new(bare(), build=bad)
    assert sc.score_new(bare(), build=good).dps == 1 and sc.score_uptime(bad).weighted_dps is None


def test_the_spells_of_a_trigger_are_folded_with_the_source():
    @uj.folded
    def score_x(scorer, source, spells):
        return SimpleNamespace(status="scored", jewels=[b.jewels for b in (source, *spells)], node=scorer.passives[SOCKET_A]["stats"])
    sc = scorer()
    sc.unique_jewels = index()
    held = build(nodes=(SOCKET_A,), jewels=(unique(("JUnique", 35)),))
    out = score_x(sc, held, (held,))
    assert out.jewels == [(), ()] and ["damage_+%", 35] in out.node
    with pytest.raises(ValueError, match="needs the source's passives and jewels"):
        score_x(sc, held, (build(nodes=(SOCKET_A,)),))


def test_every_score_function_reads_the_build_through_the_fold():
    """A score of `evaluation` is a method of the scorer, or folds the jewels itself."""
    found = set()
    for m in pkgutil.iter_modules(evaluation.__path__):
        module = importlib.import_module(f"{evaluation.__name__}.{m.name}")
        found |= {(n, f) for n, f in vars(module).items() if n.startswith("score_") and takes_a_build(f) and f.__module__ == module.__name__}
    own = {n for n, f in found if getattr(f, "folds_jewels", False)}
    assert own == {"score_trigger", "score_triggered", "score_empowered", "score_impale"}
    assert {n for n, _ in found} - own <= set(METHODS)


# ---------------------------------------------------------------- the coverage claims

def test_claims():
    status = lambda s: (("modeled", "r", "") if s in ("damage_+%", "fire_damage_+%", "minion_damage_+%", "plain", "maximum_energy_shield_+%")
                        else ("conditional", "r", "needs a condition nothing evaluates: per Grand Spectrum")
                        if s.startswith("elemental_damage") else ("missing", "", "no"))
    mods = [{"id": i, "domain": "jewel", "kind": "unique", "stats": s} for i, s in (
        ("fire", ["local_unique_jewel_damage_increases_applies_to_fire_damage", uj.BASE_RADIUS]), ("implicit", [uj.BASE_RADIUS]),
        ("life", ["local_unique_jewel_life_increases_applies_to_energy_shield"]), ("time", [uj.CONQUERED, uj.SEED, uj.CONQUEROR, uj.HIDDEN_SEED]),
        ("slam", ["local_unique_jewel_ground_slam_angle_+%_with_50_str_in_radius", uj.BASE_RADIUS]), ("own", ["plain", "minion_damage_+%"]),
        ("stack", [uj.STACKS, "elemental_damage_+%_per_stackable_unique_jewel"]), ("free", [uj.DISCONNECTED]))]
    mods += [{"id": "ring", "domain": "item", "kind": "unique", "stats": ["plain", uj.NOTABLES[0]]}, {"id": "belt", "domain": "item", "kind": "unique", "stats": ["plain"]}]
    tables = {"transforms": [], "grants": [], "conquest": CONQUEST, "conquerors": {"time": 1}}
    seen = {"cold_damage_+%", "maximum_life_+%", "minion_maximum_life_+%"}
    got = uj.claims(tables, copy.deepcopy(mods), seen, status)
    kind = {k: v[0] for k, v in got.items()}
    assert kind["fire", mods[0]["stats"][0]] == kind["fire", uj.BASE_RADIUS] == kind["implicit", uj.BASE_RADIUS] == kind["own", "plain"] == "modeled"
    assert kind["life", mods[2]["stats"][0]] == "partial" and "minion_maximum_energy_shield_+%" in got["life", mods[2]["stats"][0]][2]
    assert kind["slam", uj.BASE_RADIUS] == "missing" and kind["free", uj.DISCONNECTED] == "partial"
    assert kind["own", "minion_damage_+%"] == kind["stack", uj.STACKS] == "modeled"
    odd = ("wand_damage_+%", "unarmed_melee_physical_damage_+%", "spell_staff_damage_+%")
    odd = uj.claims(tables, [{"id": "odd", "domain": "jewel", "kind": "unique", "stats": list(odd)}], seen, lambda s: ("modeled", "r", ""))
    assert [v[0] for v in odd.values()] == ["partial", "partial", "modeled_declared"]  # no build, or not all of the kind
    assert [kind["time", s] for s in mods[3]["stats"]] == ["partial", "missing", "missing", "missing"]
    mixed = [{"id": "m", "domain": "jewel", "kind": "unique", "stats": [mods[0]["stats"][0], mods[4]["stats"][0], uj.BASE_RADIUS]}]
    assert [v[0] for v in uj.claims(tables, mixed, seen, status).values()] == ["modeled", "missing", "partial"]  # a radius follows its worst stat
    never = [{"id": "JewelRadiusNotableEffect", "domain": "jewel", "kind": "suffix", "stats": [uj.EFFECT_KIND["small"]]}]
    assert [v[0] for v in uj.claims(tables, never, seen, status).values()] == ["partial"]
    assert kind["ring", uj.NOTABLES[0]] == "modeled" and ("ring", "plain") not in got and not any(m == "belt" for m, _ in got)
