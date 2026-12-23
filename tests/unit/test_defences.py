"""Character defences (#252) and their audit."""
import json
import sys
from pathlib import Path

import pytest

from pob2opt.catalog import class_base, gear, passives
from pob2opt.combat import defences as D
from pob2opt.combat import modifiers
from pob2opt.combat.defences import defences
from pob2opt.domain.identity import content_hash

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_defences  # noqa: E402
import campaign_fixture as camp  # noqa: E402
import client_constants_fixture as cc  # noqa: E402
import hand_stat_text  # noqa: E402

# name, integer id, Str, Dex, Int (bases 16 and 30 as in the client).
CLASSES = (("Witch", 1, 7, 7, 15), ("Ranger", 2, 7, 15, 7), ("Duelist", 3, 11, 11, 7), ("Warrior", 6, 15, 7, 7))


def index():
    rows = [{"id": f"Metadata/{n}", "name": n, "integer_id": i, "base_life": 16, "base_mana": 30, "strength": a,
             "dexterity": b, "intelligence": c, "unarmed_min": 2, "unarmed_max": 5, "unarmed_speed": 606}
            for n, i, a, b, c in CLASSES]
    snap = {"schema": class_base.SCHEMA, "sources": {},
            "client_constants": cc.SNAPSHOT, "client_constants_sha256": cc.HASH,
            "constants": {k: v for k, (v, _) in class_base.UNSOURCED.items()},
            "campaign_rewards": camp.SNAPSHOT, "campaign_rewards_sha256": camp.HASH, "classes": rows}
    return class_base.load(snap, content_hash(snap))


def passive_tables(nodes):
    ids = sorted({s for _, stats in nodes for s, _ in stats})
    rows = []
    for graph, stats in nodes:
        row = {"Id": f"n{graph}", "Name": f"Node {graph}", "PassiveSkillGraphId": graph,
               "Stats": [ids.index(s) for s, _ in stats]}
        row.update({f"Stat{k}Value": v for k, (_, v) in enumerate(stats, 1)})
        rows.append(row)
    return {"Stats": [{"Id": s} for s in ids], "PassiveSkills": rows}


NODES = {
    1: [("base_maximum_life", 40)], 2: [("maximum_life_+%", 10)], 3: [("base_maximum_mana", 20)],
    4: [("maximum_mana_+%", 8)], 5: [("base_maximum_energy_shield", 30)], 6: [("maximum_energy_shield_+%", 25)],
    7: [("base_evasion_rating", 50)], 8: [("evasion_rating_+%", 20)], 9: [("base_physical_damage_reduction_rating", 100)],
    10: [("physical_damage_reduction_rating_+%", 30)], 11: [("evasion_and_physical_damage_reduction_rating_+%", 10)],
    12: [("global_armour_evasion_energy_shield_+%", 5)], 13: [("base_fire_damage_resistance_%", 30)],
    14: [("base_cold_damage_resistance_%", 45)], 15: [("base_resist_all_elements_%", 20)],
    16: [("base_chaos_damage_resistance_%", -10)], 17: [("additional_maximum_all_elemental_resistances_%", 5)],
    18: [("base_maximum_fire_damage_resistance_%", 2)], 19: [("base_spirit", 30)], 20: [("spirit_+%", 10)],
    21: [("base_strength", 10), ("strength_+%", 10)], 22: [("bow_damage_+%", 20), ("damage_+%", 10)],
    23: [("synthetic_unmodeled_deflection_rating", 10), ("base_maximum_life", 5)],
    24: [("synthetic_unmodeled_block_%", 3)], 25: [("base_lightning_damage_resistance_%", 80)],
}
PASSIVES = hand_stat_text.index(passives.project_passives(passive_tables(sorted(NODES.items()))))
MODS = {"Life1": [("base_maximum_life", (10, 20))], "Fire1": [("base_fire_damage_resistance_%", (10, 40))],
        "Dmg1": [("physical_damage_+%", (1, 9)), ("base_maximum_mana", (1, 9))],
        "Junk1": [("base_maximum_life", (1, 9)), ("some_new_stat", (1, 2))],
        "Loc1": [("local_accuracy_rating", (1, 9))]}
def gear_index():
    ids = sorted({s for stats in MODS.values() for s, _ in stats})
    rows = []
    for mod_id, stats in MODS.items():
        row = {"Id": mod_id, "Level": 1, "Domain": 1, "GrantedEffectsPerLevel": []}
        for k in range(1, 9):
            stat = stats[k - 1] if k <= len(stats) else None
            row[f"Stat{k}"] = ids.index(stat[0]) if stat else None
            row[f"Stat{k}Value"] = list(stat[1]) if stat else None
        rows.append(row)
    return hand_stat_text.gear_index(gear.project_item_mods({"Stats": [{"Id": s} for s in ids], "Mods": rows}))


GEAR = gear_index()
WEAPONS = [{"base_id": "Bow1"}]


def wear(slot, base, *mods):
    return {"slot": slot, "base_id": base, "mods": [{"mod_id": m, "values": v} for m, v in mods]}


def run(cls="Witch", level=50, nodes=(), items=(), **kw):
    return defences(index(), cls, level, tuple(nodes), tuple(items), PASSIVES, GEAR, weapons=WEAPONS, **kw)


@pytest.mark.parametrize("cls", [c[0] for c in CLASSES])
@pytest.mark.parametrize("level", (1, 30, 77, 100))
def test_naked_equals_class_base(cls, level):
    got, base = run(cls, level), class_base.character(index(), cls, level)
    assert {k: got[k] for k in ("Life", "Mana", "EnergyShield", "Spirit", "Armour", "Evasion")} == {
        k: base[k] for k in ("Life", "Mana", "EnergyShield", "Spirit", "Armour", "Evasion")}
    assert got["attributes"] == {k: base[k] for k in ("Str", "Dex", "Int")}
    assert got["applied"] == [] and got["refused"] == [] and got["partial"] == []


def test_naked_resistances_have_the_endgame_penalty_and_quest_bonus():
    r = run()["resistances"]
    assert {k: r[k]["capped"] for k in r} == {"Fire": -50, "Cold": -50, "Lightning": -50, "Chaos": 0}
    assert r["Fire"] == {"total": -50, "max": 75, "capped": -50, "overcap": 0}
    r = run(rewards=None, resistance_penalty=-30)["resistances"]
    assert {k: r[k]["total"] for k in r} == {"Fire": -30, "Cold": -30, "Lightning": -30, "Chaos": 0}
    assert run(rewards=None)["Spirit"] == 1 and run(rewards=None)["Life"] == class_base.character(
        index(), "Witch", 50, rewards=None)["Life"]


def test_pools_follow_pob_arithmetic():
    # Witch 50: Str 7, Int 15. Life base 16 + 600 + 14 + 20 + 40 + 5, inc 5 + 10. Rounded half up.
    got = run(nodes=(1, 2, 23))
    assert got["Life"] == int((16 + 600 + 14 + 20 + 40 + 5) * (1 + 15 / 100) + 0.5)
    got = run(nodes=(3, 4))
    assert got["Mana"] == int((30 + 200 + 30 + 20) * (1 + 13 / 100) + 0.5)
    got = run(nodes=(19, 20))
    assert got["Spirit"] == int((100 + 30) * 1.1 + 0.5)
    assert run(nodes=(5, 6, 12))["EnergyShield"] == int(30 * (1 + 30 / 100) + 0.5)
    assert run(nodes=(9, 10, 11, 12))["Armour"] == int(100 * (1 + 45 / 100) + 0.5)
    assert run(nodes=(7, 8, 11, 12))["Evasion"] == int((7 + 50) * (1 + 35 / 100) + 0.5)


def _more(name, value):
    return {"source": "t", "name": name, "kind": "MORE", "value": value}


def test_more_rows_are_rounded_per_name_then_multiplied():
    # ModDB.lua 254-290: round(product, 2) per name, then the product over the names.
    mores = D._mores([_more("Life", 15), _more("Life", -15), _more("Mana", -15)])
    assert D.more_factor(mores, ("Life",)) == 0.98  # 1.15 * 0.85 = 0.9775
    assert D.more_factor(mores, ("Mana",)) == 0.85
    assert D.more_factor(D._mores([_more("Evasion", -25), _more("ArmourAndEvasion", -50)]),
                         ("Evasion", "ArmourAndEvasion")) == 0.75 * 0.5
    assert D.more_factor({}, ("Life",)) == 1.0


def test_pool_applies_more_after_inc():
    # Evasion 7 with 35% increased and 25% less: 7 * 1.35 * 0.75 = 7.09, PoB 7.
    mores = D._mores([_more("Evasion", -25)])
    assert D._pool({("Evasion", "INC"): 35}, ("Evasion",), 7, 0, 0, mores=mores) == 7
    assert D._pool({}, ("Evasion",), 7, 0, 0, mores=D._mores([_more("Evasion", 100)])) == 14
    # slots take inc and more too (CalcDefence.lua 1431-1442)
    assert D._pool({}, ("Armour",), 0, 0, 0, (100, 50), D._mores([_more("Armour", 100)])) == 300


def test_attribute_more_rows_feed_the_attributes():
    # Gemling Legionnaire: Str 11 with INC 6 and MORE -20: 11 * 1.06 * 0.8 = 9.33, PoB 9.
    rows = [{"source": "t", "name": "Str", "kind": k, "value": v, "tags_required": (), "keywords_required": ()}
            for k, v in (("INC", 3), ("INC", 3), ("MORE", -20))]
    assert class_base.attributes(index(), "Duelist", rows)["Str"] == 9
    assert {"Str", "Dex", "Int", "Life", "Mana", "EnergyShield", "Armour", "Evasion"} <= D.MORE_NAMES


def test_strength_feeds_life_and_attributes_use_pob_doubles():
    got = run("Warrior", 50, nodes=(21,))
    assert got["attributes"]["Str"] == class_base.attributes(index(), "Warrior", [
        {"source": "t", "name": "Str", "kind": "BASE", "value": 10, "tags_required": (), "keywords_required": ()},
        {"source": "t", "name": "Str", "kind": "INC", "value": 10, "tags_required": (), "keywords_required": ()}])["Str"]
    s = got["attributes"]["Str"]
    assert got["Life"] == int((16 + 600 + 2 * s + 20) * 1.05 + 0.5)


def test_resistance_total_max_and_capped():
    r = run(nodes=(13, 14, 15, 16))["resistances"]
    assert r["Fire"] == {"total": 0, "max": 75, "capped": 0, "overcap": 0}
    assert r["Cold"]["total"] == 15 and r["Chaos"]["total"] == -10
    r = run(nodes=(25, 15, 17, 18))["resistances"]
    assert r["Lightning"] == {"total": 50, "max": 80, "capped": 50, "overcap": 0}
    assert r["Fire"]["max"] == 82 and r["Cold"]["max"] == 80 and r["Chaos"]["max"] == 75
    ring = (wear("Ring 1", "R", ("Fire1", [40])),)
    assert run(nodes=(13,), items=ring)["resistances"]["Fire"] == {"total": 20, "max": 75, "capped": 20, "overcap": 0}
    big = run(nodes=(25, 13, 14, 15), items=ring)["resistances"]
    assert big["Fire"]["total"] == 40 and big["Lightning"]["total"] == 50


def test_cap_90_floor_200_and_overcap():
    index_ = hand_stat_text.index({**PASSIVES, 90: {"graph_id": 90, "id": "n90", "name": "N", "stats": [
        ["base_maximum_fire_damage_resistance_%", 30], ["base_fire_damage_resistance_%", 150]]},
        91: {"graph_id": 91, "id": "n91", "name": "N", "stats": [["base_chaos_damage_resistance_%", -400]]}})
    got = defences(index(), "Witch", 50, (90, 91), (), index_, GEAR)
    assert got["resistances"]["Fire"] == {"total": 100, "max": 90, "capped": 90, "overcap": 10}
    assert got["resistances"]["Chaos"] == {"total": -400, "max": 75, "capped": -200, "overcap": 0}


def test_applied_refused_partial_and_ignored_lists():
    items = (wear("Ring 1", "R", ("Junk1", [5, 1])), wear("Helmet", "Hat", ("Life1", [12])),
             wear("Weapon 1", "Bow1", ("Dmg1", [3, 4]), ("Loc1", [2])))
    got = run(nodes=(22, 23, 24), items=items)
    assert ("item:Ring 1:Junk1", "Life", "BASE", 5) in got["applied"]
    assert ("item:Weapon 1:Dmg1", "Mana", "BASE", 4) in got["applied"]
    assert got["partial"] == [("item:Ring 1:Junk1", ("some_new_stat",))]
    refused = {(s, st) for s, st, _ in got["refused"]}
    assert ("passive:24", "synthetic_unmodeled_block_%") in refused
    assert ("passive:23", "synthetic_unmodeled_deflection_rating") in refused
    assert ("item:Helmet", "Hat") in refused
    assert got["ignored"].count(("passive:22", "Damage", "not a defence stat")) == 2
    assert ("item:Weapon 1:Dmg1", "PhysicalDamage", "not a defence stat") in got["ignored"]
    # A weapon-class row changes nothing here.
    assert run(nodes=(22,))["Life"] == run()["Life"]


def test_inputs_are_validated():
    for kw in ({"resistance_penalty": -55}, {"resistance_penalty": True}, {"resistance_penalty": -60.0},
               {"rewards": 1}, {"rewards": True}, {"rewards": "most"}, {"rewards": ["nope"]}):
        with pytest.raises(ValueError):
            run(**kw)
    for bad in (0, 101, True, 50.0):
        with pytest.raises(ValueError, match="level"):
            run(level=bad)
    with pytest.raises(ValueError, match="unknown class"):
        run("Nobody")
    with pytest.raises(ValueError, match="tuples"):
        defences(index(), "Witch", 50, [1], (), PASSIVES, GEAR)
    with pytest.raises(ValueError, match="unknown passive node"):
        run(nodes=(999,))
    with pytest.raises(ValueError, match="non-weapon"):
        run(items=(wear("Ring 1", "R", ("Loc1", [2])),))


def test_passive_rows_are_the_lexicons_in_both_scopes():
    """Every readable passive stat is a row in either scope; the consumers decide. A weapon-class row carries its
    class (the lexicon leaves out PoB's Hit tag), and so are gear's."""
    rows = modifiers.collect(PASSIVES, GEAR, WEAPONS, (1, 22, 24), (wear("Ring 1", "R", ("Life1", [12])),))
    assert [(r["source"], r["name"]) for r in rows.rows] == [
        ("passive:1", "Life"), ("passive:22", "Damage"), ("passive:22", "Damage"), ("item:Ring 1:Life1", "Life")]
    assert [r.get("weapon_class") for r in rows.rows if r["source"] == "passive:22"] == [("Bow",), None]
    assert [(s, st, r) for s, st, r in rows.refused if st in ("synthetic_unmodeled_block_%",)] == [
        ("passive:24", "synthetic_unmodeled_block_%", "stat not in the Stats table")]
    assert not [r for r in rows.refused if r[0] == "item:Ring 1:Life1"]
    both = modifiers.collect(PASSIVES, GEAR, WEAPONS, (22,), (), scope="all")
    assert [(r["name"], r["weapon_class"]) for r in both.rows if r["name"] == "Damage" and "weapon_class" in r] == [
        ("Damage", ("Bow",))]


RUNS = Path(__file__).resolve().parents[3]
EXCERPTS = (RUNS / "passive-excerpt" / "passives.json", RUNS / "gear-excerpt" / "mods.json",
            RUNS / "base-excerpt" / "class_stats.json", RUNS / "defence-excerpt" / "pob_def_raw.json",
            RUNS / "defence-excerpt" / "scenarios_in.json", RUNS / "lexicon-excerpt" / "client_stats_snapshot.json")


@pytest.mark.skipif(not all(p.is_file() for p in EXCERPTS), reason="defence excerpts not present")
def test_audit_against_pob_excerpts(capsys, tmp_path):
    pas_path, mods_path, stats_path, pob_path, scn_path, text_path = EXCERPTS
    constants = tmp_path / "constants.json"
    constants.write_text(json.dumps(cc.SNAPSHOT), encoding="utf-8")
    rewards = tmp_path / "rewards.json"
    rewards.write_text(json.dumps(camp.FULL), encoding="utf-8")
    check_defences.main(["--constants-snapshot", str(constants), "--constants-hash", cc.HASH,
                         "--campaign-snapshot", str(rewards), "--campaign-hash", camp.FULL_HASH,
                         "--passives-excerpt", str(pas_path), "--client-stats", str(text_path), "--gear-excerpt", str(mods_path),
                         "--class-stats", str(stats_path), "--pob-defences", str(pob_path),
                         "--scenarios", str(scn_path)])
    out = capsys.readouterr().out
    assert "{'pob': {'ok': 39}}" in out and "50 naked rows" in out


def test_audit_reports_a_mismatch_with_evidence():
    idx = check_defences.excerpt_class_index([{"class": "Witch", "class_id": 1, "Str": 7, "Dex": 7, "Int": 15}], cc.RULES,
                                            index().rewards)
    scn = {"name": "s", "class": "Witch", "level": 50, "nodes": [1], "items": []}
    ok = {"name": "s", "out": check_defences.flat(defences(idx, "Witch", 50, (1,), (), PASSIVES, GEAR))}
    bad = {"name": "s", "out": {**ok["out"], "Life": ok["out"]["Life"] + 1}}
    mods = GEAR
    good = check_defences.compare(idx, PASSIVES, mods, scn, ok)
    assert good["status"] == "ok"
    res = check_defences.compare(idx, PASSIVES, mods, scn, bad)
    assert res["status"] == "mismatch" and any("applied" in e for e in res["evidence"])
    failures, results = check_defences.run(idx, PASSIVES, mods, [], {"scenarios": [scn]}, {"results": [bad]}, {"s"})
    assert failures == [] and results[0]["status"] == "allowed:mismatch"
    failures, _ = check_defences.run(idx, PASSIVES, mods, [], {"scenarios": [scn]}, {"results": [bad]}, set())
    assert failures == ["scenario s: mismatch"]
    unmapped = check_defences.compare(idx, PASSIVES, mods, {**scn, "nodes": [4040]}, ok)
    assert unmapped["status"] == "unmapped"


def test_local_defence_mods_on_armour_slots_are_refused_not_applied():
    index_ = hand_stat_text.gear_index({**GEAR, "Eva1": {"id": "Eva1", "level": 1, "granted": False, "stats": [
        ["base_evasion_rating", [1, 99]], ["evasion_rating_+%", [1, 99]]]},
        "Es1": {"id": "Es1", "level": 1, "granted": False, "stats": [["maximum_energy_shield_+%", [1, 99]]]}})
    mods = [("Eva1", [30, 40])]
    naked = defences(index(), "Witch", 50, (), (), PASSIVES, index_)
    for slot in ("Helmet", "Body Armour", "Gloves", "Boots", "Weapon 2"):
        got = defences(index(), "Witch", 50, (), (wear(slot, "Base", *mods),), PASSIVES, index_)
        assert got["Evasion"] == naked["Evasion"] and got["applied"] == []
        assert (f"item:{slot}:Eva1", "base_evasion_rating,evasion_rating_+%", D.BASE_DEFENCES) in got["refused"]
        assert sum(1 for r in got["refused"] if r[0] == f"item:{slot}:Eva1") == 1
    ring = defences(index(), "Witch", 50, (), (wear("Ring 1", "R", *mods),), PASSIVES, index_)
    assert ring["Evasion"] == int((7 + 30) * 1.4 + 0.5) and len(ring["applied"]) == 2
    # A Global-tagged mod stays global on an armour slot.
    es = defences(index(), "Witch", 50, (5,), (wear("Helmet", "Hat", ("Es1", [50])),), PASSIVES, index_)
    assert es["EnergyShield"] == int(30 * 1.5 + 0.5)
    # A shield-less Weapon 2 that is a weapon base is not an armour slot.
    bow = defences(index(), "Witch", 50, (), (wear("Weapon 2", "Bow1", *mods),), PASSIVES, index_, weapons=WEAPONS)
    assert bow["Evasion"] == int(37 * 1.4 + 0.5)


def test_audit_fails_a_field_pob_does_not_report():
    idx = check_defences.excerpt_class_index([{"class": "Witch", "class_id": 1, "Str": 7, "Dex": 7, "Int": 15}], cc.RULES,
                                            index().rewards)
    scn = {"name": "s", "class": "Witch", "level": 50, "nodes": [], "items": []}
    full = check_defences.flat(defences(idx, "Witch", 50, (), (), PASSIVES, GEAR))
    pob = {"name": "s", "out": {k: v for k, v in full.items() if k != "Spirit"}}
    assert check_defences.compare(idx, PASSIVES, GEAR, scn, pob)["status"] == "mismatch"
    assert check_defences.compare(idx, PASSIVES, GEAR, scn, pob, {"Spirit"})["status"] == "ok"


@pytest.mark.parametrize("block, more", [(2, 5), (3, 7), (55, 137)])
def test_per_two_percent_block_multiplies_before_it_divides(block, more):
    """5% per 2% block is 5 x block / 2, also where the count is a single step (#372)."""
    from hit4_fixtures import passive_snapshot
    two = "per 2% Chance to Block"
    snap = passive_snapshot((1, [("base_maximum_life", 1000)]), (2, [("made_up", 5)]), (3, [("maximum_life_+%", 100)]),
                            extra={"made_up": hand_stat_text.entry("made_up", "{0}% increased maximum Life per 2% Chance to Block")})
    found = passives.load(snap, content_hash(snap))

    def life(nodes, **kw):
        return defences(index(), "Witch", 50, nodes, (), found, GEAR, **kw)["Life"]
    plain = life((1,))
    assert life((1, 2), counts={two: block}) == pytest.approx(plain + (life((1, 3)) - plain) * more / 100, abs=1)
