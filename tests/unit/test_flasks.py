"""Flasks and charms (#332): the client snapshot, the opt-in model, the uptime wordings, the defence and survival feeds, the importer."""
import copy
import json
import math
import sys
from pathlib import Path

import pytest

from pob2opt.catalog import flasks as catalog
from pob2opt.combat import flasks as model
from pob2opt.combat import incoming, survival_run, uptime
from pob2opt.domain.identity import content_hash

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs" / "evidence" / "flasks-332"
sys.path.insert(0, str(ROOT / "scripts"))
import check_flasks_pob  # noqa: E402
import flask_import  # noqa: E402

SNAP = json.loads((EVIDENCE / "flasks-snapshot.json").read_text(encoding="utf-8"))
INDEX = catalog.load(SNAP, content_hash(SNAP))
ONE_SLOT = (("s", "num_charm_slots", 1),)


def one(base, stats=(), quality=0, glob=(), **scenario):
    item = model.Item(INDEX.base(base)["id"], model.from_mods(INDEX, base, []).stats + tuple(stats), quality)  # a charm keeps its trigger
    rep = model.report(INDEX, [item], model.Scenario(**{"kill_rate": 1.0, "stats": ONE_SLOT + tuple(glob), **scenario}))
    return rep, rep["flasks"][0]


# ---- catalog ---------------------------------------------------------------------------------------------------------------

def tables():
    return {
        "Flasks": [{"BaseItemType": 0, "Name": "Lesser Life Flask", "Type": 1, "LifePerUse": 50, "ManaPerUse": 0, "RecoveryTime": 30,
                    "RecoveryTime2": 30, "GrantedEffect": None, "UtilityBuff": []},
                   {"BaseItemType": 1, "Name": "Ruby Charm", "Type": 3, "LifePerUse": 0, "ManaPerUse": 0, "RecoveryTime": 40,
                    "RecoveryTime2": 40, "GrantedEffect": None, "UtilityBuff": [0]}],
        "ComponentCharges": [{"BaseItemTypesKey": "L", "MaxCharges": 60, "PerCharge": 10, "MaxCharges2": 60, "PerCharge2": 10},
                             {"BaseItemTypesKey": "C", "MaxCharges": 40, "PerCharge": 20, "MaxCharges2": 40, "PerCharge2": 20}],
        "UtilityFlaskBuffs": [{"BuffDefinition": 0, "StatValues": [25], "StatValues2": []}],
        "BuffDefinitions": [{"Id": "utility_charm_fire_resistance", "Stats": [0]}],
        "BaseItemTypes": [{"Id": "L", "Name": "Lesser Life Flask", "ItemClass": 0, "ModDomain": 2, "Implicit_Mods": []},
                          {"Id": "C", "Name": "Ruby Charm", "ItemClass": 1, "ModDomain": 2, "Implicit_Mods": [0]}],
        "ItemClasses": [{"Id": "LifeFlask"}, {"Id": "UtilityFlask"}],
        "Stats": [{"Id": "base_fire_damage_resistance_%"}, {"Id": "local_flask_use_on_fire_damage_taken"}],
        "Mods": [{"Id": "CharmUse", "Domain": 2, "GenerationType": 3, "Level": 1, "Stat1": 1, "Stat1Value": [1, 1],
                  **{f"Stat{n}": None for n in range(2, 9)}, **{f"Stat{n}Value": [] for n in range(2, 9)}}],
        "KeywordPopups": [
            {"Id": "Flask", "Definition": "[Rarity|Normal] enemies grant Flask charges equal to half their [Power]\r\n"
                                           "[Rarity|Magic] enemies grant Flask charges equal to their [Power]\r\n"
                                           "[Rarity|Rare] and [Rarity|Unique] enemies grant Flask charges equal to twice their [Power]"},
            {"Id": "Charm", "Definition": "Charm charges can be regained by killing monsters, granting charges equal to half of the monster's "
                                           "[Power]. The maximum number of Charm slots is capped at 3."},
            {"Id": "Power", "Definition": "multiplied:\r\n\r\nNormal: 1\r\nMagic: 2\r\nRare: 5\r\n\r\nUnique monsters always have 20 Power."}]}


def test_project_reads_the_client_rows():
    out = catalog.project(tables())
    charm, life = out["bases"]  # sorted by id
    assert (life["kind"], life["life"], life["recovery_time"], life["max_charges"], life["charges_used"]) == ("life", 50, 30, 60, 10)
    assert charm["kind"] == "charm" and charm["buffs"] == [{"id": "utility_charm_fire_resistance",
                                                           "stats": [["base_fire_damage_resistance_%", 25]]}]
    assert charm["implicit_mods"] == ["CharmUse"]
    assert out["mods"][0]["stats"] == [["local_flask_use_on_fire_damage_taken", [1, 1]]]
    assert out["charge_rules"] == {"power_by_rarity": {"normal": 1, "magic": 2, "rare": 5, "unique": 20},
                                   "flask_share_of_power": {"normal": 0.5, "magic": 1.0, "rare": 2.0, "unique": 2.0},
                                   "charm_share_of_power": 0.5, "charm_slots_cap": 3}


@pytest.mark.parametrize("edit", [
    lambda t: t["ComponentCharges"][0].update(MaxCharges2=61),
    lambda t: t["Flasks"][0].update(RecoveryTime2=31),
    lambda t: t["ComponentCharges"].pop(),
    lambda t: t["KeywordPopups"][0].update(Definition="nothing"),
    lambda t: t["KeywordPopups"][2].update(Definition="Normal: 1"),
    lambda t: t["Mods"][0].update(Stat1Value=[1]),
])
def test_project_fails_closed(edit):
    t = copy.deepcopy(tables())
    edit(t)
    with pytest.raises(ValueError):
        catalog.project(t)


def test_load_refuses_a_stale_snapshot():
    with pytest.raises(ValueError):
        catalog.load(SNAP, "0" * 64)
    with pytest.raises(ValueError):
        catalog.load({**SNAP, "schema": "x"}, content_hash({**SNAP, "schema": "x"}))


def test_the_client_snapshot_has_every_base():
    assert len(INDEX.bases) == 32 and len(INDEX.mods) == 182
    assert INDEX.charge_rules["power_by_rarity"] == {"normal": 1, "magic": 2, "rare": 5, "unique": 20}
    assert INDEX.base("Thawing Charm")["implicit_mods"] == ["CharmImplicitUseOnFreeze1"]
    with pytest.raises(ValueError):
        INDEX.base("No Such Flask")


# ---- recovery, duration, charges -------------------------------------------------------------------------------------------

def test_base_flask_is_the_client_row():
    _, r = one("Greater Life Flask")
    assert (r["amount"], r["recovery_time_s"], r["max_charges"], r["charges_used"]) == (150, 4.0, 70, 10)
    assert r["instant_share"] == 0 and r["gradual_per_s"] == 37.5


def test_amount_speed_instant_and_more():
    _, r = one("Greater Life Flask", [("local_flask_amount_to_recover_+%", 20), ("local_flask_life_to_recover_+%", 10),
                                      ("local_flask_life_to_recover_+%_final", 20), ("local_flask_recovery_speed_+%", 100),
                                      ("local_flask_recovery_amount_%_to_recover_instantly", 40)])
    assert r["amount"] == pytest.approx(150 * 1.3 * 1.2)
    assert r["recovery_time_s"] == pytest.approx(2.0) and r["instant_share"] == 0.4
    assert r["gradual_per_s"] == pytest.approx(150 * 1.3 * 1.2 * 0.6 / 2.0)
    _, mana = one("Medium Mana Flask", [("local_flask_life_to_recover_+%", 50), ("local_flask_mana_to_recover_+%", 10)])
    assert mana["amount"] == pytest.approx(77)  # a Life line does not touch a Mana flask
    _, inst = one("Medium Mana Flask", [("local_flask_recovers_instantly", 1)])
    assert inst["instant_share"] == 1 and inst["duration_s"] == 0


def test_low_life_more_needs_the_declared_state():
    stat = [("local_flask_amount_to_recover_+%_when_on_low_life", 50)]
    assert one("Lesser Life Flask", stat)[1]["amount"] == 50
    assert one("Lesser Life Flask", stat, states=frozenset({"low_life"}))[1]["amount"] == pytest.approx(75)


def test_quality_is_a_more_on_recovery_and_increased_duration_on_a_charm():
    assert one("Lesser Life Flask", quality=20)[1]["amount"] == pytest.approx(60)
    assert one("Ruby Charm", quality=10)[1]["duration_s"] == pytest.approx(4.4)
    with pytest.raises(ValueError):
        model.Item("x", (), 21)


def test_global_rows_scale_every_flask():
    g = (("p", "flask_life_to_recover_+%", 20), ("p", "flask_life_and_mana_to_recover_+%", 10), ("p", "flask_life_recovery_rate_+%", 50),
         ("p", "flask_charges_used_+%", 50), ("p", "life_flask_charges_gained_+%", 100))
    _, r = one("Greater Life Flask", glob=g)
    assert r["amount"] == pytest.approx(195) and r["recovery_time_s"] == pytest.approx(4 / 1.5)
    assert r["charges_used"] == 15
    assert r["gain"]["from_kills_per_s"] == pytest.approx(0.5 * 2)


def test_charges_round_down_and_free_use():
    _, r = one("Greater Life Flask", [("local_max_charges_+%", 25), ("local_charges_used_+%", -15)])
    assert (r["max_charges"], r["charges_used"]) == (87, 8)
    assert one("Greater Life Flask", [("unique_local_flask_uses_no_charges", 1)])[1]["charges_used"] == 0
    _, c = one("Ruby Charm", glob=(("s", "charms_use_no_charges", 1),))
    assert c["charges_used"] == 0


def test_kill_charges_follow_the_glossary_and_the_declared_mix():
    mix = (("normal", 0.5), ("rare", 0.5))
    _, r = one("Greater Life Flask", kill_rate=2.0, rarity_mix=mix, monster_power=2.0)
    # normal: 2 x 1 x half = 1; rare: 2 x 5 x 2 = 20; mean 10.5 charges per kill
    assert r["gain"]["charges_per_kill"] == pytest.approx(10.5) and r["gain"]["from_kills_per_s"] == pytest.approx(21)
    _, c = one("Ruby Charm", kill_rate=1.0, rarity_mix=(("unique", 1.0),))
    assert c["gain"]["charges_per_kill"] == pytest.approx(10)  # a charm: half of Power 20


def test_gain_sources_add():
    _, r = one("Greater Life Flask", [("local_flask_gain_X_charges_every_minute", 30), ("local_%_chance_to_gain_flask_charge_on_kill", 50),
                                      ("local_charges_added_+%", 100)], kill_rate=2.0)
    g = r["gain"]
    assert g["per_minute_per_s"] == 0.5 and g["kill_chance_per_s"] == 1.0 and g["from_kills_per_s"] == pytest.approx(2.0)
    assert g["per_s"] == pytest.approx(3.5)
    _, r2 = one("Greater Life Flask", glob=(("p", "generate_x_charges_for_life_flasks_per_minute", 60),
                                            ("p", "generate_x_charges_for_mana_flasks_per_minute", 600)), kill_rate=0)
    assert r2["gain"]["per_s"] == 1.0


# ---- use rate and uptime ------------------------------------------------------------------------------------------------------

def test_flask_use_rate_is_charges_then_recovery_time():
    _, r = one("Greater Life Flask", kill_rate=2.0)  # 1 charge/s, 10 per use: 0.1 uses/s, recovery lasts 4 s
    assert r["uses_per_s"] == pytest.approx(0.1) and r["use_basis"] == "charges"
    _, fast = one("Greater Life Flask", kill_rate=100.0)
    assert fast["uses_per_s"] == pytest.approx(0.25) and fast["use_basis"] == "recovery time"
    _, capped = one("Greater Life Flask", kill_rate=100.0, use_rate_cap=0.05)
    assert capped["uses_per_s"] == 0.05 and capped["use_basis"] == "declared cap"
    assert one("Greater Life Flask", kill_rate=0)[1]["uses_per_s"] == 0


def test_charm_use_follows_declared_events_and_charges():
    events = (("fire_damage_taken", 0.5),)
    _, r = one("Ruby Charm", kill_rate=0, events=events)
    assert r["trigger"] == ["fire_damage_taken"] and r["uses_per_s"] == 0 and r["use_basis"].startswith("no source") is False
    rep, r = one("Ruby Charm", kill_rate=100.0, events=events)  # plenty of charges: events decide, not used again while it lasts
    assert r["uses_per_s"] == pytest.approx(0.5 / (1 + 0.5 * 4)) and r["effect_uptime"] == pytest.approx(4 * 0.5 / 3)
    _, few = one("Ruby Charm", kill_rate=0.1, events=events)  # 0.05 charges/s, 20 per use
    assert few["uses_per_s"] == pytest.approx(0.0025) and few["use_basis"] == "events, charges"
    assert one("Ruby Charm", kill_rate=1.0, events=(("frozen", 5.0),))[1]["uses_per_s"] == 0  # a Fire charm ignores frozen
    assert rep["uptime"]["charm"] == pytest.approx(r["effect_uptime"])


def test_every_charm_base_has_a_trigger_from_the_client():
    for b in INDEX.bases.values():
        if b["kind"] == "charm":
            stats = {s for m in b["implicit_mods"] for s, _ in INDEX.mods[m]["stats"]}
            assert stats and stats <= set(model.TRIGGERS), b["name"]


def test_charm_slots_are_capped_and_refuse_extra_charms():
    items = [model.from_mods(INDEX, "Ruby Charm", []) for _ in range(3)]
    rep = model.report(INDEX, items, model.Scenario(stats=(("s", "num_charm_slots", 2), ("s", "local_charm_slots", 5))))
    assert rep["charm_slots"] == 3  # the client caps the slots at 3
    rep = model.report(INDEX, items, model.Scenario(stats=ONE_SLOT))
    assert len(rep["flasks"]) == 1 and "more charms than charm slots" in rep["refused"][0][1]


def test_flask_effect_uptime_and_recovery_rates():
    items = [model.from_mods(INDEX, "Greater Life Flask", []), model.from_mods(INDEX, "Medium Mana Flask", [])]
    rep = model.report(INDEX, items, model.Scenario(kill_rate=2.0))
    # life: 0.1 uses/s x 4 s = 0.4; mana: 0.1 x 3 = 0.3; independent: 1 - 0.6 x 0.7
    assert rep["uptime"]["life"] == pytest.approx(0.4) and rep["uptime"]["any"] == pytest.approx(1 - 0.6 * 0.7)
    assert rep["rates"]["life_per_s"] == pytest.approx(15) and rep["rates"]["mana_per_s"] == pytest.approx(7)
    events, declared = model.uptime_inputs(rep)
    assert events["use_life_flask"] == pytest.approx(0.1) and events["use_flask"] == pytest.approx(0.2)
    assert declared["during any Flask Effect"][0] == pytest.approx(0.58, abs=1e-12)


def test_charm_instant_recovery_counts_per_use():
    _, c = one("Ruby Charm", [("charm_recover_X_life_when_used", 40), ("charm_recover_X_mana_when_used", 10)], kill_rate=100.0,
               events=(("fire_damage_taken", 1.0),))
    rep = model.report(INDEX, [model.Item(c["base"], (("charm_recover_X_life_when_used", 40),) + tuple(
        (s, 1) for s in ("local_flask_use_on_fire_damage_taken",)))], model.Scenario(kill_rate=100.0, events=(("fire_damage_taken", 1.0),),
                                                                                    stats=ONE_SLOT))
    assert rep["rates"]["life_per_s"] == pytest.approx(40 * rep["flasks"][0]["uses_per_s"]) and rep["rates"]["life_instant_per_s"] > 0
    assert c["instant"] == {"life": 40, "mana": 10}


# ---- every claimed stat is read ---------------------------------------------------------------------------------------------

def _dump(rep):
    return json.dumps(rep, sort_keys=True, default=str)


@pytest.mark.parametrize("stat", sorted(model.CLAIMED))
def test_a_claimed_stat_changes_the_report(stat):
    """The coverage map counts a stat as modeled only if the model reads it: its value must change some output."""
    scenario = dict(kill_rate=2.0, events=tuple((e, 0.3) for e in model.TRIGGERS.values()),
                    stats=ONE_SLOT)
    kinds = ["Greater Life Flask", "Medium Mana Flask", "Ruby Charm"]
    implicit = {"Ruby Charm": model.from_mods(INDEX, "Ruby Charm", []).stats}
    changed = False
    for base in kinds:
        item0 = model.Item(INDEX.base(base)["id"], implicit.get(base, ()))
        base_rep = model.report(INDEX, [item0], model.Scenario(**scenario))
        if stat in model.GLOBAL or stat in model.TRIGGERS:
            if stat in model.TRIGGERS:
                items = [model.Item(INDEX.base(base)["id"], item0.stats + ((stat, 1),))]
                rep = model.report(INDEX, items, model.Scenario(**scenario))
            else:
                extra = ((("g", stat, 25),) if stat != "num_charm_slots" else (("g", stat, 3),))
                rep = model.report(INDEX, [item0], model.Scenario(**{**scenario, "stats": scenario["stats"] + extra}))
        else:
            value = 50 if "instantly" in stat or "chance" in stat else 25
            rep = model.report(INDEX, [model.Item(INDEX.base(base)["id"], item0.stats + ((stat, value),))], model.Scenario(**scenario))
        if stat == "local_flask_amount_to_recover_+%_when_on_low_mana":
            rep = model.report(INDEX, [model.Item(INDEX.base(base)["id"], item0.stats + ((stat, 25),))],
                               model.Scenario(**{**scenario, "states": frozenset({"low_mana"})}))
        if stat == "local_flask_amount_to_recover_+%_when_on_low_life":
            rep = model.report(INDEX, [model.Item(INDEX.base(base)["id"], item0.stats + ((stat, 25),))],
                               model.Scenario(**{**scenario, "states": frozenset({"low_life"})}))
        if stat.startswith("local_flask_use_on") or stat == "local_charm_trigger_when_cursed":
            # a trigger changes a charm only if the base has none of its own: give it a charm with no trigger
            base_rep = model.report(INDEX, [model.Item(INDEX.base("Ruby Charm")["id"], ())], model.Scenario(**scenario))
            rep = model.report(INDEX, [model.Item(INDEX.base("Ruby Charm")["id"], ((stat, 1),))], model.Scenario(**scenario))
        if _dump(rep) != _dump(base_rep):
            changed = True
            break
    assert changed, f"{stat} changes nothing"


# ---- the uptime wordings ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("wording,info", [
    ("during any Flask Effect", ("flask_effect", "any")), ("during any Mana Flask Effect", ("flask_effect", "mana")),
    ("while you have an active Charm", ("flask_effect", "charm")),
    ("if you've used a Life Flask in the past 8 seconds", ("recent", "use_life_flask", None, 8, False)),
    ("if you've used a Flask in the past 8 seconds", ("recent", "use_flask", None, 8, False)),
    ("if you've used a Mana Flask in the past 10 seconds", ("recent", "use_mana_flask", None, 10, False))])
def test_uptime_reads_the_flask_wordings(wording, info):
    assert uptime.classify(wording, 4) == info


def test_flask_effect_condition_takes_the_model_uptime_or_is_absent():
    info = uptime.classify("during any Flask Effect", 4)
    scenario = uptime.Scenario(declared={"during any Flask Effect": (0.58, "flask model")})
    c = uptime.evaluate_condition("during any Flask Effect", info, {}, {}, scenario, 0, 10)
    assert c.uptime == 0.58 and c.basis == "declared"
    none = uptime.evaluate_condition("during any Flask Effect", info, {}, {}, uptime.Scenario(), 0, 10)
    assert none.uptime == 0.0 and none.basis == "no source"


def test_recent_flask_use_uses_the_use_rate():
    rep = model.report(INDEX, [model.from_mods(INDEX, "Greater Life Flask", [])], model.Scenario(kill_rate=2.0))
    events, _ = model.uptime_inputs(rep)
    rates = uptime.trigger_rates(1.0, 100, 0, False, uptime.Scenario(events=events), 0.0)
    info = uptime.classify("if you've used a Life Flask in the past 8 seconds", 4)
    c = uptime.evaluate_condition("if you've used a Life Flask in the past 8 seconds", info, {}, rates, uptime.Scenario(events=events), 0, 10)
    assert c.uptime == pytest.approx(1 - math.exp(-0.1 * 8), rel=1e-6)


def test_existing_wordings_still_classify():
    assert uptime.classify("per Frenzy Charge", 4) == ("count", "frenzy")
    assert uptime.classify("while on Full Life", 4) == ("full_life",)
    assert uptime.classify("while you have an active Spirit", 4) is None


# ---- defence and survival feeds -----------------------------------------------------------------------------------------------

def test_charm_buffs_and_during_effect_lines_feed_the_defences():
    d = incoming.Defences(life=1000, resistances=(("fire", 40), ("cold", 40)))
    rep = model.report(INDEX, [model.Item(INDEX.base("Ruby Charm")["id"], (("local_unique_flask_resist_all_elements_%_during_flask_effect", 10),
                                                                          ("local_flask_additional_physical_damage_reduction_%", 15),
                                                                          ("local_unique_flask_block_%_while_healing", 20)))],
                       model.Scenario(stats=ONE_SLOT))
    out = model.apply_defences(d, rep)
    res = dict(out.resistances)
    assert res["fire"] == 75 and res["cold"] == 50  # Ruby +25 +10, capped at 75; cold +10
    assert isinstance(out, incoming.MitigatedDefences) and out.reduction == 15 and dict(out.block) == {"strike": 20, "projectile": 20}
    assert model.apply_defences(d, rep, active=False) is d
    half = dict(model.apply_defences(d, rep, active=0.5).resistances)
    assert half["fire"] == 40 + 17 and half["cold"] == 45
    with pytest.raises(ValueError):
        model.apply_defences(d, rep, active=2)


def test_maximum_resistance_line_raises_the_cap():
    d = incoming.Defences(life=1000, resistances=(("fire", 75),))
    rep = model.report(INDEX, [model.Item(INDEX.base("Ruby Charm")["id"], (("local_unique_flask_additional_maximum_all_elemental_resistances_%_while_healing", 5),
                                                                          ("local_unique_flask_resist_all_elements_%_during_flask_effect", 10)))],
                       model.Scenario(stats=ONE_SLOT))
    assert dict(model.apply_defences(d, rep).resistances)["fire"] == 80


def test_recovery_feed_is_opt_in_and_adds_to_the_base():
    rep = model.report(INDEX, [model.from_mods(INDEX, "Greater Life Flask", [])], model.Scenario(kill_rate=2.0))
    base = survival_run.Recovery(life_per_s=3, from_client=True)
    out = model.recovery(rep, base)
    assert out.life_per_s == pytest.approx(18) and out.flasks and out.from_client and not hasattr(survival_run.Recovery(), "flasks")
    assert not hasattr(survival_run.Recovery(), "flasks")


def test_flask_recovery_changes_the_timeline_only_when_opted_in():
    from client_constants_fixture import RULES
    from pob2opt.combat import geometry as g
    geom, cast = g.SkillGeometry("Nova", 1, 100, 1, 0, 0), g.Cast("area", 1_000_000, 100)
    rt = g.Route((g.Stop(g.Layout((g.Place("a", 0, 0, 300),)), 0),), 1)
    hits = survival_run.Workload((survival_run.EnemyHit(0, incoming.Hit((("physical", 100),), 1), count=5, interval_us=500_000),))
    rep = model.report(INDEX, [model.from_mods(INDEX, "Greater Life Flask", [])], model.Scenario(kill_rate=2.0))

    def go(rec):
        return g.simulate(rt, geom, cast, survival_run.Scenario(incoming.Defences(520), RULES, hits, rec)).to_dict()["survival"]
    plain, fed = go(survival_run.Recovery()), go(model.recovery(rep))
    assert "recovery" not in plain and plain["life_left"] < fed["life_left"]
    assert fed["recovery"]["flasks"] is True and "flasks, " not in " ".join(fed["not_modeled"])
    assert any("flasks" in n for n in plain["not_modeled"])


# ---- the reference rows --------------------------------------------------------------------------------------------------------

def test_the_reference_rows_match():
    rows, digest = check_flasks_pob.run(EVIDENCE)
    assert digest == content_hash(SNAP)
    assert len(rows) >= 400
    assert [r for r in rows if r[4] == "different"] == []
    assert {r[0] for r in rows if r[4] == "known"} == check_flasks_pob.KNOWN_DIFFERENT


# ---- importer --------------------------------------------------------------------------------------------------------------------

def test_character_export_maps_flasks_and_charms():
    char = {"equipment": [
        {"inventoryId": "Flask", "baseType": "Greater Life Flask", "typeLine": "Ample Greater Life Flask", "mods": {"explicit": [
            {"id": "x", "stats": {}}]}},
        {"inventoryId": "Flask", "baseType": "Ruby Charm", "mods": {}},
        {"inventoryId": "Flask", "baseType": "Mystery Flask"},
        {"inventoryId": "Ring", "baseType": "Ring"}]}
    rows = flask_import.from_character(char, INDEX)
    assert len(rows) == 3
    assert rows[0]["unmapped"] == [{"mod": "x", "reason": "not a flask-domain client mod"}]
    assert rows[1]["item"].stats == (("local_flask_use_on_fire_damage_taken", 1),)
    assert rows[2]["item"] is None and "Mystery Flask" in rows[2]["unmapped"][0]["reason"]
    mod = next(m for m in INDEX.mods.values() if [s for s, _ in m["stats"]] == ["local_max_charges_+%"] and m["generation"] == "prefix"
               or [s for s, _ in m["stats"]] == ["local_max_charges_+%"])
    char["equipment"][0]["mods"] = {"explicit": [{"id": mod["id"], "stats": {"local_max_charges_+%": mod["stats"][0][1][0]}}]}
    again = flask_import.from_character(char, INDEX)[0]
    assert again["mods"] == [(mod["id"], [mod["stats"][0][1][0]])] and again["item"].stats[0][0] == "local_max_charges_+%"


def test_build_xml_lines_map_by_stat_reading():
    mod = next(m for m in INDEX.mods.values() if [s for s, _ in m["stats"]] == ["local_flask_recovery_speed_+%"])
    value = mod["stats"][0][1][1]
    xml = ('<PathOfBuilding2><Items><Item id="1">Rarity: MAGIC\nFast Greater Life Flask\nGreater Life Flask\nImplicits: 0\n'
           f'{value}% increased Recovery rate\n{value}% weird unknown line</Item></Items>'
           '<ItemSet><Slot name="Flask 1" itemId="1"/><Slot name="Flask 2" itemId="0"/><Slot name="Ring 1" itemId="1"/></ItemSet>'
           '</PathOfBuilding2>')

    def match(line):
        return [{"local_flask_recovery_speed_+%": int(line.split("%")[0])}] if line.endswith("Recovery rate") else []
    rows = flask_import.from_xml(xml, INDEX, match)
    assert len(rows) == 1 and rows[0]["slot"] == "Flask 1"
    assert rows[0]["mods"] == [(mod["id"], [value])] and rows[0]["item"].stats == ((("local_flask_recovery_speed_+%", value),))
    assert rows[0]["unmapped"][0]["reason"] == "no flask-domain client mod reads this line"


def test_scenario_validation():
    for bad in ({"kill_rate": -1}, {"rarity_mix": (("normal", 0.5),)}, {"states": frozenset({"x"})}, {"use_rate_cap": -1},
                {"events": (("a", -1),)}, {"stats": (("s", "x"),)}):
        with pytest.raises(ValueError):
            model.Scenario(**bad)


def test_flask_block_has_no_cap_unless_the_reference_flag_is_set():
    d = incoming.MitigatedDefences(life=1000, block=(("strike", 80), ("projectile", 80)))
    rep = model.report(INDEX, [model.Item(INDEX.base("Ruby Charm")["id"], (("local_unique_flask_block_%_while_healing", 20),))],
                       model.Scenario(stats=ONE_SLOT))
    assert dict(model.apply_defences(d, rep).block) == {"strike": 100, "projectile": 100}
    assert dict(model.apply_defences(d, rep, reference_block_cap=True).block) == {"strike": 90, "projectile": 90}
    assert dict(model.apply_defences(d, rep, block_max=95).block) == {"strike": 95, "projectile": 95}
