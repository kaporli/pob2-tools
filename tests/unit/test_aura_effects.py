"""What auras and persistent buffs do once reserved (#351, opt-in), and the decoded reservation steps. Synthetic client tables; expected
values stated in each test."""
import copy
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_skill_buffs as tsb  # noqa: E402
import test_spirit_reservation as tsr  # noqa: E402
from test_client_score import bare, build, profile  # noqa: E402

from pob2opt.catalog import aura_effects as AC  # noqa: E402
from pob2opt.catalog import skill_buffs as sb, stat_text  # noqa: E402
from pob2opt.combat import aura_effects as A  # noqa: E402
from pob2opt.combat import buffs as B  # noqa: E402
from pob2opt.combat import spirit as S  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

PRESENCE = "Your Presence is the area around you. By default this has a 4 metre radius. The size of this area can be modified."
AURA_STATS = ["base_fire_damage_resistance_%", "base_total_maximum_energy_shield_+", "base_life_regeneration_rate_per_minute",
              "base_skill_buff_fire_damage_resistance_%_to_apply", "base_skill_buff_total_maximum_energy_shield_+_to_apply",
              "base_skill_buff_life_regeneration_rate_per_minute_to_apply", "skill_buff_grants_maximum_jagged_edges_+", "presence_area_+%",
              "unique_double_presence_radius", "base_reservation_efficiency_+%", "buff_effect_on_self_+%",
              "skill_aura_buff_fire_damage_resistance_%_magnitude_to_apply", "support_tempered_valour_%_armour_to_apply", "armour_%",
              "base_skill_buff_cold_damage_resistance_%_to_apply", "base_cold_damage_resistance_%", "cold_damage_resistance_%"]
PURITY_CSD = '''description
	1 base_skill_buff_fire_damage_resistance_%_to_apply
	1
		# "[Aura] grants {0:+d}% to [Fire|Fire] Resistance"
description
	1 base_skill_buff_total_maximum_energy_shield_+_to_apply
	1
		# "[Aura] grants {0:+d} to Total Maximum Energy Shield"
description
	1 base_skill_buff_life_regeneration_rate_per_minute_to_apply
	1
		# "[Aura] grants {0} Life Regeneration per second" per_minute_to_per_second 1
'''


def aura_tables():
    """The aura effects tables. Purity's own buff row ("Purity Aura") grants Fire Resistance, Total Energy Shield and regeneration; a
    buff row of another name lists the cold resistance stat, so Purity's cold statement has no link; "Other" lists both cold ids (two
    candidates: no link). One quality row."""
    ix = {n: i for i, n in enumerate(AURA_STATS)}
    purity_stats = ["base_skill_buff_fire_damage_resistance_%_to_apply", "base_skill_buff_total_maximum_energy_shield_+_to_apply",
                    "base_skill_buff_life_regeneration_rate_per_minute_to_apply", "skill_buff_grants_maximum_jagged_edges_+",
                    "skill_aura_buff_fire_damage_resistance_%_magnitude_to_apply", "support_tempered_valour_%_armour_to_apply",
                    "base_skill_buff_cold_damage_resistance_%_to_apply"]
    return {"Stats": [{"Id": n} for n in AURA_STATS],
            "BuffDefinitions": [
                {"Id": "player_aura_purity", "Name": "Purity Aura", "Stats": [ix["base_fire_damage_resistance_%"], ix["armour_%"]],
                 "GrantedStats": [ix["base_total_maximum_energy_shield_+"], ix["base_life_regeneration_rate_per_minute"]]},
                {"Id": "charm_cold", "Name": "Sapphire Charm", "Stats": [ix["base_cold_damage_resistance_%"]], "GrantedStats": []},
                {"Id": "other_buff", "Name": "[DNT] Other", "Stats": [ix["base_cold_damage_resistance_%"], ix["cold_damage_resistance_%"]],
                 "GrantedStats": []}],
            "GrantedEffects": [{"Id": "AuraPlayer", "IsSupport": False, "StatSet": None, "AdditionalStatSets": [], "ActiveSkill": None},
                               {"Id": "PurityPlayer", "IsSupport": False, "StatSet": 0, "AdditionalStatSets": [], "ActiveSkill": 0},
                               {"Id": "OtherPlayer", "IsSupport": False, "StatSet": 1, "AdditionalStatSets": [], "ActiveSkill": 1}],
            "GrantedEffectStatSets": [{"Id": "PurityPlayer", "ImplicitStats": [], "ConstantStats": [ix[n] for n in purity_stats[3:]]},
                                      {"Id": "OtherPlayer", "ImplicitStats": [], "ConstantStats": [ix["base_skill_buff_cold_damage_resistance_%_to_apply"]]}],
            "GrantedEffectStatSetsPerLevel": [{"StatSet": 0, "AdditionalStats": [ix[n] for n in purity_stats[:3]]}],
            "ActiveSkills": [{"Id": "purity", "DisplayedName": "Purity"}, {"Id": "other", "DisplayedName": "Other"}],
            "GrantedEffectQualityStats": [{"GrantedEffect": 0, "Stats": [ix["base_reservation_efficiency_+%"], ix["presence_area_+%"]],
                                           "StatsValuesPermille": [500, 2000]}],
            "KeywordPopups": [{"Id": "BuffMagnitude", "Definition": "Magnitudes"}, {"Id": "Aura", "Definition": "Auras apply Buffs"},
                              {"Id": "Presence", "Definition": PRESENCE}]}


AURA = AC.build(aura_tables())


def buff_tables():
    """The skill buff tables of test_skill_buffs plus Purity: an aura that grants Fire Resistance, Total Energy Shield and regeneration."""
    t = copy.deepcopy(tsb.tables())
    base = len(t["Stats"])
    for n in AURA_STATS[3:6]:
        t["Stats"].append({"Id": n, "IsLocal": False, "IsWeaponLocal": False, "Semantic": 1})
    ix = {r["Id"]: i for i, r in enumerate(t["Stats"])}
    t["GrantedEffectStatSets"].append({"Id": "PurityPlayer", "ImplicitStats": [], "ConstantStats": [], "ConstantStatsValues": []})
    ss = len(t["GrantedEffectStatSets"]) - 1
    t["GrantedEffectStatSetsPerLevel"].append({"StatSet": ss, "GemLevel": 20, "AdditionalStats": [base, base + 1, base + 2],
                                               "AdditionalStatsValues": [40, 300, 2400], "FloatStats": [], "FloatStatsValues": []})
    t["ActiveSkills"].append({"Id": "a5", "DisplayedName": "Purity", "ActiveSkillTypes": [tsb.TYPES.index(x) for x in ("Buff", "Persistent", "Aura")],
                              "StatDescription": "purity"})
    t["GrantedEffects"].append({"Id": "PurityPlayer", "IsSupport": False, "StatSet": ss, "AdditionalStatSets": [], "ActiveSkill": 5,
                                "AllowedActiveSkillTypes": [], "ExcludedActiveSkillTypes": []})
    assert ix["base_skill_buff_fire_damage_resistance_%_to_apply"] == base
    return t


def buff_snap():
    texts = tsb.texts()
    texts["purity"] = {s: e for s, e in stat_text.parse_csd(PURITY_CSD).items() if e}
    return sb.build(buff_tables(), texts, tsb.POPUPS)


BUFFS = buff_snap()


# ---------------------------------------------------------------- the snapshot

def test_granted_links_are_per_skill_through_its_own_buff_row():
    link = lambda g, b="player_aura_purity": {"granted": g, "buff": b}  # noqa: E731
    assert AURA["granted"] == {"PurityPlayer": {
        "base_skill_buff_fire_damage_resistance_%_to_apply": link("base_fire_damage_resistance_%"),
        "base_skill_buff_life_regeneration_rate_per_minute_to_apply": link("base_life_regeneration_rate_per_minute"),
        "base_skill_buff_total_maximum_energy_shield_+_to_apply": link("base_total_maximum_energy_shield_+")}}
    # not linked: a stat no own buff row lists (jagged edges, cold: only a charm lists it), the derived magnitude stat, a support's
    # apply stat, and Other's cold statement (its own row lists both base_ and bare ids)
    assert AC.own_name("[DNT] Other") == "other" and AC.own_name("Purity of Fire Aura") == "purity of fire"


def test_presence_radius_and_quality_come_from_the_client():
    assert AURA["presence"]["metres"] == 4
    assert AURA["quality"] == {"AuraPlayer": [["base_reservation_efficiency_+%", 500]]}  # presence_area_+% is not a reservation stat
    t = aura_tables()
    t["KeywordPopups"][2]["Definition"] = "Your Presence is the area around you."
    with pytest.raises(ValueError, match="Presence popup"):
        AC.build(t)
    with pytest.raises(ValueError, match="stale"):
        AC.load(AURA, "0" * 64)


# ---------------------------------------------------------------- presence and effect on self

def test_presence_area_scales_the_radius_by_the_square_root_and_a_doubled_radius_doubles_it():
    assert A.presence(AURA, [])["metres"] == 4
    assert A.presence(AURA, [("n", "presence_area_+%", 44)])["metres"] == 4.8  # 40 units x sqrt(1.44) = 48
    assert A.presence(AURA, [("n", "presence_area_+%", 44), ("i", "unique_double_presence_radius", 1)])["metres"] == 9.6
    assert A.presence(AURA, [("n", "presence_area_+%", -25)])["metres"] == 3.4  # sqrt(0.75) = 0.866, floor to hundredths 0.86: 34.4 units
    assert A.presence(AURA, [("n", "presence_area_+%", 10)])["metres"] == 4.2  # sqrt(1.1) = 1.04: 41.6 units, to the nearest
    assert A.presence(AURA, [("n", "presence_area_+%", -200)])["metres"] == 0.1  # never below one unit
    per = [("n", "presence_area_+%_per_10_tribute", 4)]
    assert A.presence(AURA, per)["metres"] == 4 and A.presence(AURA, per, 119)["metres"] == 4.8  # 11 whole tens x 4 = 44


def test_effect_on_self_multiplies_the_magnitude_of_self_rows_not_curses():
    assert A.effect_on_self([("n", "buff_effect_on_self_+%", 20)]) == (F(6, 5), 20)
    plain = B.resolve(BUFFS, (B.BuffSkill("PurityPlayer", 20),), [("n", "aura_effect_+%", 50)])
    more = B.resolve(BUFFS, (B.BuffSkill("PurityPlayer", 20), B.BuffSkill("DespairPlayer", 18)), [("n", "aura_effect_+%", 50)],
                     effect_on_self=(F(6, 5), 20))
    fire = lambda a: next(r["value"] for r in a.rows if r["name"] == "FireResist")  # noqa: E731
    assert fire(plain) == 60 and fire(more) == 72  # 40 x 1.5 = 60; x 1.2 = 72
    assert dict(more.enemy)["chaos"] == 47  # the curse keeps its points: the effect on you is not the curse's


# ---------------------------------------------------------------- routes

def test_defence_rows_granted_recovery_and_total_energy_shield():
    applied = B.resolve(BUFFS, (B.BuffSkill("PurityPlayer", 20),), [("n", "aura_effect_+%", 10)], effect_on_self=(F(1), 0))
    got = A.resolve(AURA, BUFFS, applied, ("base_life_regeneration_rate_per_minute",))
    assert [(r["name"], r["kind"], r["value"]) for r in got.defence_rows] == [("FireResist", "BASE", 44)]
    assert got.recovery == (("buff:PurityPlayer", "base_life_regeneration_rate_per_minute", 2640),)  # 2400 x 1.1
    assert got.total_energy_shield == 330  # 300 x 1.1
    without = A.resolve(AURA, BUFFS, applied)
    assert without.recovery == () and any(r.get("why") == "no model reads the granted stat" for r in without.report)


def test_unreserved_life_takes_the_client_ceiling_of_the_reserved_part():
    assert A.unreserved_life(1000, F(198, 10)) == 802  # ceil(1980 x 1000 x 1e-4) = 198
    assert A.unreserved_life(999, F(198, 10)) == 801  # ceil(197.80) = 198
    assert A.unreserved_life(100, 150) == 0


def test_skill_routes_name_the_row_or_the_granted_consumer():
    routes = A.skill_routes(BUFFS, AURA, ("base_life_regeneration_rate_per_minute",))
    assert routes["PurityPlayer"] == {"base_skill_buff_fire_damage_resistance_%_to_apply": "FireResist",
                                      "base_skill_buff_life_regeneration_rate_per_minute_to_apply": "granted:recovery",
                                      "base_skill_buff_total_maximum_energy_shield_+_to_apply": "granted:energy shield"}
    assert "DespairPlayer" not in routes  # a curse acts on the enemy


# ---------------------------------------------------------------- decoded reservation steps (client executable)

def test_life_reservation_uses_the_generic_and_life_efficiency_not_the_spirit_efficiency():
    support = (("LifeSupport", 1),)
    plain = tsr.reserve(S.Reserve("AuraPlayer", 1, support), rewards=tsr.R100)["skills"][0]["reserved_life_percent"]
    spirit_eff = tsr.reserve(S.Reserve("AuraPlayer", 1, support), rewards=tsr.R100,
                             raw=[("n", "spirit_reservation_efficiency_+%", 100)])["skills"][0]["reserved_life_percent"]
    generic = tsr.reserve(S.Reserve("AuraPlayer", 1, support), rewards=tsr.R100,
                          raw=[("n", "reservation_efficiency_+%", 50), ("n", "base_life_reservation_efficiency_+%", 50)])
    assert plain == spirit_eff == F(198, 10)  # Spirit efficiency does not reach Life
    assert generic["skills"][0]["reserved_life_percent"] == F(99, 10)  # 1980 / 2 = 990 permyriad


def test_life_reservation_truncates_the_summed_increases_once():
    # 1980 x (13 + 13) / 100 = 514.8 -> 514 (two steps would give 257 + 290 = 547)
    got = tsr.reserve(S.Reserve("AuraPlayer", 1, (("LifeSupport", 1),)), rewards=tsr.R100,
                      raw=[("n", "reservation_+%", 13), ("n", "life_reservation_+%", 13)])
    assert got["skills"][0]["reserved_life_percent"] == F(1980 + 514, 100)


def test_minus_two_percent_per_one_and_per_100_life_efficiency_and_the_final_terms():
    base = tsr.reserve(S.Reserve("AuraPlayer", 1), rewards=tsr.R100)["reserved"]
    assert base == 30
    # reservation_efficiency_-2%_per_1 10 is -20%: 30 x 100 / 80 = 37.5 -> 38
    assert tsr.reserve(S.Reserve("AuraPlayer", 1), rewards=tsr.R100, raw=[("n", "reservation_efficiency_-2%_per_1", 10)])["reserved"] == 38
    # per 100 maximum Life on a Buff skill: the synthetic aura has no Buff type, so nothing; refused without Life on a Buff skill
    snap = copy.deepcopy(tsr.SNAP)
    snap["effects"]["AuraPlayer"]["types"].append("Buff")
    raw = [("n", "buff_skills_spirit_reservation_efficiency_+%_per_100_maximum_life", 2)]
    info = S.pool(snap, [], tsr.R100 if isinstance(tsr.R100, list) else list(tsr.R100))
    with pytest.raises(ValueError, match="maximum Life"):
        S.resolve(snap, (S.Reserve("AuraPlayer", 1),), raw, info)
    got = S.resolve(snap, (S.Reserve("AuraPlayer", 1),), raw, info, max_life=1250)  # trunc(12.5) x 2 = 24%: 30 / 1.24 = 24.19 -> 24
    assert got["reserved"] == 24
    # halved and tactician (persistent buff): round half away (100 x 0.5 x 1.2 - 100) = -40: 30 - 12 = 18
    raw = [("i", "unique_spirit_reservations_are_halved", 1), ("n", "tactician_spirit_reservation_+%_final_for_permanent_buffs", 20)]
    assert S.resolve(snap, (S.Reserve("AuraPlayer", 1),), raw, info)["reserved"] == 18
    assert S.resolve(tsr.SNAP, (S.Reserve("AuraPlayer", 1),), raw, info)["reserved"] == 15  # no Buff type: only halved


def test_gem_quality_gives_its_reservation_efficiency_from_the_quality_table():
    info = S.pool(tsr.SNAP, [], list(tsr.R100))
    with pytest.raises(ValueError, match="quality table"):
        S.resolve(tsr.SNAP, (S.Reserve("AuraPlayer", 1, quality=20),), [], info)
    got = S.resolve(tsr.SNAP, (S.Reserve("AuraPlayer", 1, quality=20),), [], info, quality=AURA["quality"])
    assert got["skills"][0]["quality"] == {"quality": 20, "stats": [["base_reservation_efficiency_+%", 10]]}
    assert got["reserved"] == 27  # 30 / 1.1 = 27.27
    with pytest.raises(ValueError):
        S.Reserve("AuraPlayer", 1, quality=-1)


# ---------------------------------------------------------------- in the score (opt-in, defaults unchanged)

def aura_scorer(auras=True):
    s = tsb.buff_scorer(BUFFS)
    if auras:
        s.auras = AURA
    return s


def test_without_buffs_the_aura_opt_in_changes_nothing_but_its_report():
    plain = aura_scorer(False).score(build(), bare())
    got = aura_scorer().score(build(), bare())
    assert "auras" not in plain.as_dict()
    assert {**plain.as_dict(), "digest": ""} == {k: v for k, v in {**got.as_dict(), "digest": ""}.items() if k != "auras"}
    assert got.auras["presence"]["metres"] == 4 and got.auras["routes"] == []


def test_an_aura_reaches_the_defences_and_the_total_energy_shield_only_with_the_opt_in():
    b = build(buffs=(B.BuffSkill("PurityPlayer", 20),))
    enemy = profile()
    only_buffs = aura_scorer(False).score(b, enemy)
    got = aura_scorer().score(b, enemy)
    none = aura_scorer(False).score(build(), enemy)
    assert only_buffs.survival["resistances"] == none.survival["resistances"]  # the buff layer alone feeds the hit only
    assert dict(got.survival["resistances"])["fire"] == dict(none.survival["resistances"]).get("fire", 0) + 40
    assert got.survival["energy_shield"] == none.survival["energy_shield"] + 300
    assert got.survival["ehp"] > only_buffs.survival["ehp"]
    routes = {r["stat"]: r for r in got.auras["routes"]}
    assert routes["base_skill_buff_life_regeneration_rate_per_minute_to_apply"]["why"] == "needs the leech model (leech=)"


def test_the_scaled_presence_radius_decides_the_presence_condition():
    import test_condition_derivations as tcd
    from pob2opt.combat import conditions as cond
    kw = tcd.keywords()
    radius = A.presence(AURA, [("n", "presence_area_+%", 44)])["metres"]
    scaled = {**kw, "presence_metres": radius}  # what ClientScorer._condition_facts passes with auras=
    assert tcd.derive("against targets in your Presence", cond.Facts(kw, distance=4.5))[0] == 0
    assert tcd.derive("against targets in your Presence", cond.Facts(scaled, distance=4.5))[0] == 1
    assert tcd.derive("against targets in your Presence", cond.Facts(scaled, distance=5.0))[0] == 0


def test_the_scorer_passes_the_scaled_radius_to_the_condition_model(monkeypatch):
    import test_condition_derivations as tcd
    s = aura_scorer()
    s.conditions = tcd.keywords()
    monkeypatch.setattr(cs.ClientScorer, "_enemy_states", lambda self, *a, **k: {})
    stats = [("n", "presence_area_+%", 44)]
    b = build(distance=4.5)
    base = s.score(b, bare())
    facts = s._condition_facts(b, bare(), None, base, {}, stats)
    assert facts.keywords["presence_metres"] == 4.8
    s.auras = None
    assert s._condition_facts(b, bare(), None, base, {}, stats).keywords["presence_metres"] == 4


def test_the_coverage_map_claims_only_routes_with_a_scoring_path():
    import coverage_map as cm
    got = cm.aura_skill_claims({"PurityPlayer": {"a": "FireResist", "b": "granted:recovery", "c": "ElementalAilmentThreshold",
                                                 "d": "granted:energy shield"}})
    assert {k: v[0] for k, v in got["PurityPlayer"].items()} == {"a": "modeled", "b": "partial", "d": "modeled"}
    assert "leech" in got["PurityPlayer"]["b"][2]
    assert cm.aura_skill_claims(None) == {} and cm.aura_skill_claims({"X": {"c": "MovementSpeed"}}) == {}
    modeled, declared = cm.aura_mod_claims()
    assert set(modeled) == {"aura_effect_+%", "buff_effect_on_self_+%"}
    assert set(declared) == {"presence_area_+%", "unique_double_presence_radius"} and "Build.distance" in declared["presence_area_+%"][0]


def test_defence_recovery_and_energy_shield_are_weighted_by_the_buff_uptime():
    applied = B.resolve(BUFFS, (B.BuffSkill("PurityPlayer", 20),), [])
    got = A.resolve(AURA, BUFFS, applied, ("base_life_regeneration_rate_per_minute",), {"PurityPlayer": 0.3})
    assert [(r["name"], r["value"], r["uptime"]) for r in got.defence_rows] == [("FireResist", 40 * 0.3, 0.3)]
    assert got.recovery == (("buff:PurityPlayer", "base_life_regeneration_rate_per_minute", 2400 * 0.3),)
    assert got.total_energy_shield == 90  # 300 x 0.3


def test_a_buff_with_a_declared_uptime_adds_its_expected_defences_in_the_score():
    enemy = profile()
    none = aura_scorer().score(build(), enemy)
    full = aura_scorer().score(build(buffs=(B.BuffSkill("PurityPlayer", 20),)), enemy)
    half = aura_scorer().score(build(buffs=(B.BuffSkill("PurityPlayer", 20, uptime=0.5),)), enemy)
    fire = lambda s: dict(s.survival["resistances"]).get("fire", 0)  # noqa: E731
    assert fire(full) - fire(none) == 40 and fire(half) - fire(none) == 20
    assert half.survival["energy_shield"] - none.survival["energy_shield"] == 150
    assert {r["uptime"] for r in half.auras["routes"]} == {0.5}
