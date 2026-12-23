"""The last open condition wordings of #357: build facts (block, Spirit, charms, keystones, augments), Runic Ward, flask uses, the time an
enemy has been ignited, the declared counts and states, and the stat text reader's joins. Synthetic snapshots; each expected value is
worked out in the test."""
import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_condition_derivations as tcd  # noqa: E402
from test_client_score import cs, wear  # noqa: E402

from pob2opt.catalog import client_stats, condition_keywords as ck, flasks as flask_catalog  # noqa: E402
from pob2opt.combat import condition_states as cond_states  # noqa: E402
from pob2opt.combat import conditions as cond  # noqa: E402
from pob2opt.combat import flasks as flask_model  # noqa: E402
from pob2opt.combat import uptime as up  # noqa: E402
from pob2opt.combat import ward  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402

FLASK_SNAP = json.loads((Path(__file__).resolve().parents[2] / "docs/evidence/flasks-332/flasks-snapshot.json").read_text(encoding="utf-8"))
KW = {**tcd.keywords(), **ck.items(shields=[("shield1", 25)], cores=[("idol1", "Idol"), ("rune1", "Rune"), ("core1", "SoulCore")],
                                   keystones=[7, 9], block_max=50)}


def derive(w, facts, scenario=None, window=10.0):
    scenario = scenario or up.Scenario(10)
    rates = up.trigger_rates(1.0, 100, 0, False, scenario, 1.0, facts=facts)
    return cond.derive(up.classify(w, 4), facts, rates, scenario, window)


# ---------------------------------------------------------------- the /3 snapshot

def test_the_snapshot_reads_the_ward_rules_and_checks_the_item_facts():
    assert KW["schema"] == "catalog.condition_keywords/3" and KW["ward"] == {"regen_pct_per_s": 5, "low_pct": 35}
    assert KW["shield_block"] == {"shield1": 25} and KW["augment_types"]["idol1"] == "Idol" and KW["keystones"] == [7, 9]
    assert KW["block_max_base"] == 50
    odd = [{**p, "Definition": "Runic Ward regenerates."} if p["Id"] == "Ward" else p for p in tcd.POPUPS]
    with pytest.raises(ValueError):
        ck.build(odd, tcd.STAT_IDS, tcd.TYPE_IDS, tcd.CLASS_IDS)
    with pytest.raises(ValueError):
        ck.items(shields=[("s", 25), ("s", 26)])
    with pytest.raises(ValueError):
        ck.items(shields=[("s", 101)])
    with pytest.raises(ValueError):
        ck.items(block_max=0)


# ---------------------------------------------------------------- the stat text reader

def entry(text):
    return {"stats": ["s"], "variants": [{"conds": [[None, None, None]], "modes": [], "text": text, "handlers": {}}]}


ROW = {"IsLocal": False, "IsWeaponLocal": False, "Semantic": 0}


def test_a_scope_that_cannot_stand_alone_takes_the_next_piece():
    lex = client_stats.lexicon(2)
    got = client_stats.derive("s", ROW, entry("Enemies take {0}% increased Damage for each [ElementalAilments|Elemental Ailment] type among\\nyour "
                                              "Ailments on them"), lex)
    assert got["requires"] == ("for Enemies for each Elemental Ailment type among your Ailments on them",)
    got = client_stats.derive("s", ROW, entry("When you [Shapeshift] to Human form, gain {0}% increased [Spell] Damage per second you were "
                                              "[Shapeshift|Shapeshifted], up to a maximum of 80%, for 8 seconds"), lex)
    assert got["requires"] == ("for When you Shapeshift to Human form, per second you were Shapeshifted, up to a maximum of 80%, for 8 seconds",)
    assert client_stats._join_scope(["for Minions"], ["per 10 Strength"]) == ["for Minions", "per 10 Strength"]


def test_a_stat_that_is_the_divisor_of_its_condition_adds_the_stated_amount():
    lex = client_stats.lexicon(2)
    got = client_stats.derive("s", ROW, entry("+1 to Maximum [EnergyShield|Energy Shield] per {0} Maximum Life"), lex)
    assert got["per_value"] == 1
    (row,) = client_stats.rows("s", 25, "x", got)
    assert row["requires"] == ("per 25 Maximum Life",) and row["value"] == 1
    info = up.classify("per 25 Maximum Life", 4)
    assert info == ("derived", "pool", "Life", 25)
    plain = client_stats.derive("s", ROW, entry("{0}% increased Damage per 10 Strength"), lex)
    assert "per_value" not in plain and client_stats.rows("s", 7, "x", plain)[0]["value"] == 7


# ---------------------------------------------------------------- build facts

def test_block_from_the_shield_base_its_local_stats_and_the_global_ones():
    b = tcd.build(items=(wear("Weapon 1", "bow1"), {"slot": "Weapon 2", "base_id": "shield1", "mods": ()}))
    stats = [("item:Weapon 2:m", "local_additional_block_chance_%", 5), ("item:Weapon 2:m", "local_block_chance_+%", 20),
             ("passive:1", "additional_block_%", 10), ("passive:2", "block_chance_+%", 50), ("passive:3", "additional_maximum_block_%", 5)]
    # shield (25 + 5) x 1.2 = 36; + 10 = 46; x 1.5 = 69; maximum 50 + 5 = 55: 55 and 14 over
    assert tcd.cs.ClientScorer._block(b, stats, KW) == (55, 14)
    assert tcd.cs.ClientScorer._block(tcd.build(), [("passive:1", "additional_block_%", 10)], KW) == (10, 0)  # no shield
    assert tcd.cs.ClientScorer._block(b, stats, {**KW, "block_max_base": None}) is None
    odd = [("item:Weapon 2:m", "local_additional_block_chance_%", 8), ("item:Weapon 2:m", "local_block_chance_+%", 20)]
    assert tcd.cs.ClientScorer._block(b, odd, KW) == (39, 0)  # (25 + 8) x 120 / 100 = 39.6: the item's block is truncated
    assert tcd.cs.ClientScorer._block(b, [("passive:1", "block_chance_+%", 10)], KW) == (28, 0)  # 25 x 1.1 = 27.5: rounded half away from zero
    assert tcd.cs.ClientScorer._block(b, [("item:Weapon 2:m", "local_no_block_chance", 1)], KW) == (0, 0)
    f = cond.Facts(KW, pools={"Block": 55, "OvercappedBlock": 14})
    assert derive("per 5% Chance to Block Attack Damage", f)[2]["count"] == 11
    assert derive("per 1% Chance to Block", f)[2]["count"] == 55
    assert derive("per 2% Chance to Block Attack Damage", f)[2]["count"] == 55  # the row multiplies first (#372)
    assert derive("per Overcapped Block chance", f)[2]["count"] == 14


def test_the_maximum_block_overrides_replace_the_base_and_the_added_maximum():
    b = tcd.build(items=(wear("Weapon 1", "bow1"), {"slot": "Weapon 2", "base_id": "shield1", "mods": ()}))
    block = tcd.cs.ClientScorer._block
    base = [("passive:1", "additional_block_%", 45), ("passive:2", "additional_maximum_block_%", 5)]  # uncapped 25 + 45 = 70
    assert block(b, base, KW) == (55, 15)
    assert block(b, base + [("passive:3", "maximum_block_chance_override", 75)], KW) == (70, 0)
    assert block(b, base + [("passive:3", "maximum_block_chance_override", 30)], KW) == (30, 40)  # an override can lower it, the +5 is not added
    link = ("buff", "override_maximum_block_%_from_bulwark_link", 65)
    assert block(b, base + [link], KW) == (65, 5)
    assert block(b, base + [link, ("passive:3", "maximum_block_chance_override", 60)], KW) == (60, 10)  # the first override wins
    instead = ("item:Weapon 2:u", "maximum_block_modifiers_apply_to_maximum_resistances_instead", 1)
    assert block(b, base + [instead], KW) == (50, 20)  # the added maximum goes to the resistances
    assert block(b, base + [instead, ("passive:3", "maximum_block_chance_override", 75)], KW) == (70, 0)
    # `cannot_block` zeroes the roll of a hit, not the `block_%` the per-block stats read
    assert block(b, base + [("item:Weapon 2:u", "cannot_block", 1)], KW) == (55, 15)
    merit = ("buff", "unique_merit_of_service_block_%_override", 40)  # replaces the block chance itself, the overcap stays
    assert block(b, base + [merit], KW) == (40, 15)
    assert block(b, base + [merit, ("buff", "override_block_%_from_bulwark_link", 60)], KW) == (60, 15)


def test_spirit_charms_keystones_and_augments_are_counted_from_the_build():
    sc = tcd.scorer()
    b = tcd.build(nodes=(7, 8, 9), items=(dict(wear("Weapon 1", "bow1"), soul_cores=("idol1", "rune1", "core1")),))
    probe = {"totals": {"Spirit": 100}}
    rep = {"flasks": [{"kind": "charm"}, {"kind": "charm"}, {"kind": "life"}]}
    got = sc._fact_pools(b, [], KW, probe, rep)
    assert got["Keystone"] == 2 and got["Idol"] == 1 and got["NonIdolAugment"] == 2 and got["Charm"] == 2
    assert got["UnreservedSpirit"] == 100  # no persistent skill: nothing is reserved
    assert sc._fact_pools(b, [], KW, {"spirit": {"free": 40}}, None)["UnreservedSpirit"] == 40
    assert "Charm" not in sc._fact_pools(b, [], KW, probe, None)  # no flask model: no source
    unknown = tcd.build(items=(dict(wear("Weapon 1", "bow1"), soul_cores=("mystery",)),))
    assert "Idol" not in sc._fact_pools(unknown, [], KW, probe, None)
    f = cond.Facts(KW, pools={"UnreservedSpirit": 95, "Charm": 2})
    assert derive("per 10 Unreserved Spirit", f)[2]["count"] == 9 and derive("per Charm", f)[2]["count"] == 2
    assert derive("per allocated Keystone", cond.Facts(KW))[1] == "no source"


def test_a_worn_idol_without_a_charge_stat_reaches_the_weighted_score():
    engine, costs = tcd.attack_engine((*tcd.SUPPORTS, tcd.v3_entry("SupIdol", ("x_idol", "Damage", "INC", 10, None, (), ("per_idol_in_your_equipment",), None))), "v3")
    sc = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, uptime=tcd.tcu.snap())
    sc.conditions = KW

    def score(*cores):
        return sc.score_uptime(tcd.build(supports=(("SupIdol", 1),), items=(dict(wear("Weapon 1", "bow1"), soul_cores=cores),)), tcd.bare(), up.Scenario(10))
    none, two = score("rune1"), score("idol1", "idol1")
    assert none.reasons == () and two.reasons == ()
    assert tcd.conds(two)["per idol in your equipment"]["count"] == 2
    assert two.weighted_dps > none.weighted_dps
    refused = score("mystery")
    assert refused.weighted_dps is None and "soul core mystery" in refused.reasons[0]


def test_no_mana_is_reserved_without_a_reserving_stat_and_weapons_need_an_attack_with_a_martial_weapon():
    u, basis, d = derive("while no Mana is Reserved", cond.Facts(KW))
    assert (u, basis) == (1.0, "sources") and "Reservation" in d["note"]
    for st in cond_states.MANA_RESERVES:
        u, basis, d = derive("while no Mana is Reserved", cond.Facts(KW, stat_totals={st: 1}))
        assert (u, basis) == (0.0, "no source") and d["stats"] == [st]
    bow = (("Weapon 1", "Bow"),)
    assert derive("with Weapons", cond.Facts(KW, tags=frozenset({"Attack"}), weapons=bow))[0] == 1.0
    assert derive("with Weapons", cond.Facts(KW, tags=frozenset({"Spell"}), weapons=bow))[0] == 0.0
    assert derive("with Weapons", cond.Facts(KW, tags=frozenset({"Attack"})))[0] == 0.0


# ---------------------------------------------------------------- Runic Ward

def test_the_ward_pool_from_the_worn_bases_and_the_stats():
    armour = {"body1": {"id": "body1", "name": "Body", "item_class": "Body Armour", "armour": 0, "evasion": 0, "energy_shield": 0, "ward": 100}}
    items = ({"slot": "Body Armour", "base_id": "body1"},)
    stats = [("item:Body Armour:m", "local_ward", 20), ("item:Body Armour:m", "local_ward_+%", 50), ("passive:1", "base_maximum_ward", 30),
             ("passive:2", "base_maximum_life_%_to_gain_as_maximum_ward", 10), ("passive:3", "maximum_ward_+%", 20),
             ("passive:4", "ward_regeneration_rate_+%", 100)]
    p = ward.pool(stats, items, armour, 1000, KW, {"flat": 10}, 2.0)
    # body (100 + 20) x 1.5 = 180; + 30 + 1000 x 10% = 310; x 1.2 = 372; regen 372 x 5% x 2 = 37.2 per second; spend 10 x 2 = 20 per second
    assert p["maximum"] == 372 and p["regen_per_s"] == pytest.approx(37.2) and p["spend_per_s"] == 20 and p["cost_per_use"] == 10
    assert ward.pool(stats, items, armour, 1000, {k: v for k, v in KW.items() if k != "ward"}) is None


def test_ward_is_full_until_spent_or_a_fatal_hit_and_low_after_the_threshold():
    sc = up.Scenario(10)
    keep = {"maximum": 100, "regen_per_s": 5.0, "spend_per_s": 0.0, "cost_per_use": 0.0, "uses_per_s": 0.0, "low_pct": 35}
    safe = {"life": 500, "energy_shield": 0, "time_to_death": float("inf")}
    assert ward.state("full", keep, safe, sc, 10)[0] == 1.0 and ward.state("missing", keep, safe, sc, 10)[0] == 0.0
    assert ward.state("low", keep, safe, sc, 10)[0] == 0.0
    spent = {**keep, "spend_per_s": 2.0, "cost_per_use": 2.0, "uses_per_s": 1.0}
    assert ward.state("full", spent, safe, sc, 10)[0] == pytest.approx(1 - 2 / 5)  # 2 per second regenerates at 5 per second
    dies = {"life": 400, "energy_shield": 100, "time_to_death": 5.0}
    # full until the fatal hit at 5 s; after it the Ward takes 500 / 5 = 100 per second, less 5 regeneration: 65 lost in 65 / 95 s
    assert ward.state("full", keep, dies, sc, 10)[0] == pytest.approx(0.5)
    assert ward.state("low", keep, dies, sc, 10)[0] == pytest.approx((10 - (5 + 65 / 95)) / 10)
    assert ward.state("full", {**keep, "maximum": 0}, safe, sc, 10)[0] == 0.0
    assert ward.state("full", None, safe, sc, 10)[1] == "no source"
    f = cond.Facts(KW, ward=keep, survival=safe)
    assert derive("while missing Runic Ward", f)[0] == 0.0 and derive("while on full Runic Ward", f)[0] == 1.0


# ---------------------------------------------------------------- flasks

FLASK = {"kind": "life", "name": "Life Flask", "max_charges": 60, "charges_used": 20, "free_chance_percent": 0, "gain": {"per_s": 1.0},
         "recovery_time_s": 3.0}


def test_life_flask_uses_run_out_when_the_charges_do_not_keep_up():
    # uses at 0, 3, 6 s (60 to 40, 43 to 23, 26 to 6, one charge a second); 6 charges: empty 6 to 20 s; a use at 20 s; empty 20 to 30 s
    assert cond_states._empty_spans(FLASK, 30.0) == [(6.0, 20.0), (20.0, 30.0)]
    u, basis, _ = derive("while you have no Life Flask uses left", cond.Facts(KW, flasks=(FLASK,)), window=30.0)
    assert basis == "sources" and u == pytest.approx(24 / 30)
    mana = {**FLASK, "kind": "mana"}
    for f in (cond.Facts(KW), cond.Facts(KW, flasks=()), cond.Facts(KW, flasks=(mana,)),  # no Life flask, with or without another flask
              cond.Facts(KW, flasks=(mana,), life_flasks_refused=("unknown",)), cond.Facts(KW, flasks=(FLASK,), life_flasks_refused=("unknown",))):
        assert derive("while you have no Life Flask uses left", f)[:2] == (0.0, "no source")
    fast = {**FLASK, "gain": {"per_s": 10.0}}
    assert cond_states._empty_spans(fast, 30.0) == []  # 20 charges in 2 s, a use every 3 s
    assert cond_states.opt_in_model(up.classify("while you have no Life Flask uses left", 4)) == "flasks"
    assert cond_states.opt_in_model(up.classify("per Charm", 4)) == "flasks"
    assert cond_states.opt_in_model(up.classify("while on Full Mana", 4)) == "mana"
    assert cond_states.opt_in_model(up.classify("per allocated Keystone", 4)) == ""


def test_a_use_needs_the_full_charges_and_the_declared_cap_spaces_the_uses():
    free = {**FLASK, "free_chance_percent": 50, "gain": {"per_s": 0.0}}
    # a use removes 10 on average but needs 20: 60, 50, 40, 30, 20 to 10 at 0, 3, 6, 9, 12 s
    assert cond_states._empty_spans(free, 30.0) == [(12.0, 30.0)]
    small = {**free, "max_charges": 15}  # above the mean cost of 10, below the 20 a use needs
    assert cond_states._empty_spans(small, 30.0) == [(0.0, 30.0)]
    assert cond_states._empty_spans({**small, "free_chance_percent": 100}, 30.0) == [(0.0, 30.0)]
    assert cond_states._empty_spans({**free, "free_chance_percent": 100}, 30.0) == []
    still = {**FLASK, "gain": {"per_s": 0.0}}
    assert cond_states._empty_spans(still, 30.0) == [(6.0, 30.0)]
    assert cond_states._empty_spans(still, 30.0, 0.1) == [(20.0, 30.0)]  # a use every 10 s
    assert cond_states._empty_spans(still, 30.0, 10.0) == [(6.0, 30.0)]  # the recovery time is the longer wait
    assert cond_states._empty_spans(still, 30.0, 0.0) == []  # never used
    f = cond.Facts(KW, flasks=(still,), flask_use_cap=0.1)
    assert derive("while you have no Life Flask uses left", f, window=30.0)[0] == pytest.approx(1 / 3)


NO_USES = tcd.v3_entry("SupDry", ("x_dry", "Damage", "MORE", 50, None, (), ("while_you_have_no_life_flask_uses_left",), None))


def flask_scorer():
    engine, costs = tcd.attack_engine((*tcd.SUPPORTS, NO_USES), "v3")
    sc = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, uptime=tcd.tcu.snap())
    sc.conditions, sc.monsters, sc.flasks = KW, tcd.monster_stats.load(*tcd.monsters()), flask_catalog.load(FLASK_SNAP, content_hash(FLASK_SNAP))
    return sc


def worn(sc, *names):
    return tuple(flask_model.from_mods(sc.flasks, n, []) for n in names)


def dry(sc, flasks, scenario, **extra):
    out = sc.score_uptime(tcd.build(supports=(("SupDry", 1),), enemy_level=50, flasks=flasks, **extra), replace(tcd.bare(), window_s=60), scenario)
    assert out.reasons == ()
    return out, next(c for w, c in tcd.conds(out).items() if "life flask uses" in w)


def test_derived_kills_fill_the_flasks_like_the_same_declared_kill_rate():
    sc = flask_scorer()
    dps = float(sc._score(tcd.build(supports=(("SupDry", 1),), enemy_level=50), tcd.bare()).dps)
    sc.monsters = {**sc.monsters, 50: replace(sc.monsters[50], life=dps / 2)}  # two kills a second
    life = worn(sc, "Greater Life Flask")
    got, c = dry(sc, life, up.Scenario(10, derive_kills=True))
    same, d = dry(sc, life, up.Scenario(10, kill_rate=2.0))
    none, z = dry(sc, life, up.Scenario(10))
    assert c["uptime"] == pytest.approx(d["uptime"]) and got.weighted_dps == pytest.approx(same.weighted_dps)
    assert c["uptime"] < z["uptime"]  # without kills the flask runs dry earlier and stays dry
    unknown = (flask_model.Item("Metadata/Items/Flasks/NoSuchFlask"),)
    for flasks in ((), worn(sc, "Greater Mana Flask"), unknown):  # none worn, only a Mana flask, a refused one: the same, no reward
        out, n = dry(sc, flasks, up.Scenario(10))
        assert (n["uptime"], n["basis"]) == (0.0, "no source")
    own, o = dry(sc, life, up.Scenario(10, derive_kills=True), flask_scenario=flask_model.Scenario(kill_rate=0.0))
    assert o["uptime"] == pytest.approx(z["uptime"])  # the flask scenario of the build wins


# ---------------------------------------------------------------- ignite time, declared counts and states

def test_the_seconds_ever_ignited_come_from_the_ignite_state_over_one_kill():
    w = "for Enemies Ignited by you permanently for each second they have ever been Ignited by you, up to a maximum of 10%"
    states = {"ignite": {"chance": 1.0, "duration_s": 4.0, "basis": "test"}}
    f = cond.Facts(KW, states=states, monster_life=1000.0, dps=50.0)
    _, basis, d = derive(w, f)
    # always ignited (a hit a second, 4 s duration); a kill takes 1000 / 50 = 20 s; at its middle 10 s ignited
    assert basis == "sources" and d["count"] == 10 and d["seconds_per_kill"] == 20
    assert derive(w, cond.Facts(KW, states=states))[1] == "no source"
    from pob2opt.combat import modifiers
    assert modifiers.resolve({"requires": (w,), "value": 2}, frozenset(), {w: 10})[1] == 5  # the 10% cap


def test_declared_counts_and_states_of_the_remaining_wordings():
    assert derive("per Grand Spectrum", cond.Facts(KW, declared_counts={"unique_jewels": 2}))[1:] == (
        "declared", {"count": 2, "label": "Build.spirit_inputs"})
    assert derive("per Grand Spectrum", cond.Facts(KW))[1] == "no source"
    sc = up.Scenario(10, counts={"red_sockets": (3, "layout"), "minion_missing_life_pct": (50, "x"), "seconds_shapeshifted": (6, "x")})
    assert derive("per Red Socket", cond.Facts(KW), sc)[2]["count"] == 3
    assert derive("per 5% of maximum Life they have missing", cond.Facts(KW), sc)[2]["count"] == 10
    shape = "for When you Shapeshift to Human form, per second you were Shapeshifted, up to a maximum of 80%, for 8 seconds"
    assert derive(shape, cond.Facts(KW), sc)[2]["count"] == 6
    bone = "for Bone Spells remove 1 Defiler if able to"
    assert derive(bone, cond.Facts(KW, tags=frozenset({"Spell"})))[:2] == (0.0, "sources")  # not a Bone skill
    assert derive(bone, cond.Facts(KW, tags=frozenset({"Bone", "Spell"})))[1] == "no source"
    lich = "for Spells which do not already consume Power Charges consume a Power Charge if able to"
    assert derive(lich, cond.Facts(KW, tags=frozenset({"Attack"})))[:2] == (0.0, "sources")
    for w in ("per Grand Spectrum", "per Red Socket", shape, bone, lich):
        assert cond.scenario_only(up.classify(w, 4)), w
    for w in ("per Charm", "while missing Runic Ward", "while no Mana is Reserved", "per Overcapped Block chance"):
        assert not cond.scenario_only(up.classify(w, 4)), w


# ---------------------------------------------------------------- end to end

MISSING = tcd.row("SupMissingWard", "x_missing_ward", 50, "while_missing_runic_ward")
SPIRIT = tcd.v3_entry("SupSpirit", ("x_spirit", "Damage", "INC", 1, None, (), ("per_10_unreserved_spirit",), None))


def scorer():
    engine, costs = tcd.attack_engine((*tcd.ALL_V3, MISSING, SPIRIT), "v3")
    sc = tcd.cs.ClientScorer(engine, costs, None, {"damage": "t"}, tcd.cs.THRESHOLD, uptime=tcd.tcu.snap())
    sc.conditions = KW
    sc.monsters = tcd.monster_stats.load(*tcd.monsters())
    return sc


def test_missing_ward_and_unreserved_spirit_weight_the_score():
    sc = scorer()
    b = tcd.build(supports=(("SupMissingWard", 1), ("SupSpirit", 1)))
    out = sc.score_uptime(b, tcd.bare(), up.Scenario(10, stats=(("base_maximum_ward", 100, "test"),)))
    assert out.reasons == ()
    c = tcd.conds(out)
    ward_c, spirit_c = c["while missing runic ward"], c["per 10 unreserved spirit"]
    assert ward_c["basis"] == "sources" and ward_c["maximum_ward"] == 100 and 0 <= ward_c["uptime"] <= 1
    assert spirit_c["basis"] == "sources" and spirit_c["count"] == spirit_c["total"] // 10
    off = float(sc._score(tcd.build(supports=b.supports, counts={"per 10 unreserved spirit": spirit_c["count"]}), tcd.bare()).dps)
    assert out.weighted_dps == pytest.approx(off * (1 + 0.5 * ward_c["uptime"]))
    assert sc.score(b, tcd.bare()).dps == out.community.dps  # the community score is unchanged


def test_a_per_two_percent_block_row_reaches_the_score_multiplied_first():
    text = entry("{0}% increased Damage per 2% Chance to Block [Attack] Damage")  # the counted part as the client words it (#372)
    two = "per 2% Chance to Block Attack Damage"
    assert two in client_stats.derive("s", ROW, text, client_stats.lexicon(4))["requires"]
    row = tcd.v3_entry("SupBlock", ("x_block", "Damage", "INC", 3, None, (), (two,), None))
    engine, costs = tcd.attack_engine((*tcd.ALL_V3, row), "v3")
    sc = tcd.cs.ClientScorer(engine, costs, None, {"damage": "t"}, tcd.cs.THRESHOLD, uptime=tcd.tcu.snap())
    sc.conditions, sc.monsters = KW, tcd.monster_stats.load(*tcd.monsters())
    b = tcd.build(supports=(("SupBlock", 1),), items=(wear("Weapon 1", "bow1"), {"slot": "Weapon 2", "base_id": "shield1", "mods": ()}))
    out = sc.score_uptime(b, tcd.bare(), up.Scenario(10, stats=(("additional_block_%", 24, "test"),)))
    # block 25 + 24 = 49; 3 x 49 / 2 = 73 percent, where whole steps give 72 and the undivided count 147
    assert out.weighted_dps == pytest.approx(float(out.community.dps) * 1.73)
