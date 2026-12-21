"""Spirit pool, reservation, efficiency and legality (#351): the snapshot, `combat.spirit` and the score. Synthetic client tables."""
import copy
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_client_score import bare, build, scorer  # noqa: E402

from pob2opt.catalog import client_executable as exe  # noqa: E402
from pob2opt.catalog import spirit_reservation as sr  # noqa: E402
from pob2opt.combat import spirit as S  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

EFFICIENCY = ("Efficiency modifiers act as divisors to the stat they modify. For example, 50% increased Reservation Efficiency causes "
              "your Reservations to be 67% of their base value, 100% increased Reservation Efficiency causes your Reservations to be "
              "50% of their base value, and so on.")
TYPES = ["Aura", "Herald", "Meta", "CreatesMinion", "Companion", "CreatesSkeletonMinion", "CreatesUndeadMinion", "GeneratesRemnants",
         "HasReservation", "Persistent", "Minion", "Spell", "SummonsTotem", "MultipleReservation"]
EXTRA = ["skill_no_spirit_reservation"]


def tables(efficiency=EFFICIENCY):
    stats = sorted(set(sr.RESERVE_STATS + sr.BUILD_STATS + tuple(EXTRA)))
    sid = {s: i for i, s in enumerate(stats)}
    t = {i: n for n, i in enumerate(TYPES)}
    effects = [("AuraPlayer", False, "Aura skill", ["Aura", "HasReservation", "Persistent"]),
               ("HeraldPlayer", False, "Herald skill", ["Herald", "HasReservation", "Persistent"]),
               ("MinionPlayer", False, "Minion skill", ["CreatesMinion", "HasReservation", "Persistent"]),
               ("FreePlayer", False, "Free skill", ["Aura", "Persistent"]),
               ("CursesPlayer", False, "Blasphemy", ["Aura", "HasReservation", "Persistent"]),
               ("TotemPlayer", False, "Totem skill", ["SummonsTotem", "HasReservation", "Persistent"]),
               ("SkeletonsPlayer", False, "Skeletons", ["CreatesMinion", "MultipleReservation", "HasReservation", "Persistent"]),
               ("LifeSupport", True, None, []),
               ("DiscountSupport", True, None, []), ("HeavySupport", True, None, []), ("ExtraSupport", True, None, []),
               ("AuraOnlySupport", True, None, ["Aura"])]
    ge, sets, per_set, active, per_level = [], [], [], [], []
    for i, (eid, support, name, kinds) in enumerate(effects):
        ref = -1
        if not support:
            ref = len(active)
            active.append({"Id": eid, "DisplayedName": name, "ActiveSkillTypes": [t[k] for k in kinds]})
        const, constv = [], []
        if eid == "FreePlayer":
            const, constv = [sid["skill_no_spirit_reservation"]], [1]
        if eid == "SkeletonsPlayer":
            const, constv = [sid["first_X_minions_have_0_base_spirit_reservation"]], [2]
        if eid == "LifeSupport":
            const, constv = [sid["skill_reserves_life_instead_of_spirit"], sid[S.LIFE_PER_SPIRIT]], [1, 66]
        if eid == "CursesPlayer":
            const, constv = [sid["blasphemy_base_spirit_reservation_per_socketed_curse"]], [60]
        sets.append({"Id": eid + "Set", "ImplicitStats": [], "ConstantStats": const, "ConstantStatsValues": constv})
        ge.append({"Id": eid, "IsSupport": support, "StatSet": i, "AdditionalStatSets": [], "ActiveSkill": ref if ref >= 0 else None,
                   "AllowedActiveSkillTypes": [t[k] for k in kinds] if support else [],
                   "ExcludedActiveSkillTypes": []})
    levels = {"AuraPlayer": [(1, 30, 100), (2, 31, 100)], "HeraldPlayer": [(1, 30, 100)], "MinionPlayer": [(1, 40, 100)],
              "FreePlayer": [(1, 30, 100)], "CursesPlayer": [(1, 0, 100)], "TotemPlayer": [(1, 40, 100)], "SkeletonsPlayer": [(1, 30, 100)], "LifeSupport": [(1, 0, 100)], "DiscountSupport": [(1, 0, 90)],
              "HeavySupport": [(1, 0, 140)], "ExtraSupport": [(1, 10, 100)], "AuraOnlySupport": [(1, 0, 110)]}
    for eid, rows in levels.items():
        n = [e["Id"] for e in ge].index(eid)
        per_level += [{"GrantedEffect": n, "Level": lv, "Reservation": r, "ReservationMultiplier": m} for lv, r, m in rows]
    return {"Stats": [{"Id": s} for s in stats], "GrantedEffects": ge, "GrantedEffectStatSets": sets, "GrantedEffectStatSetsPerLevel": per_set,
            "GrantedEffectsPerLevel": per_level, "ActiveSkills": active, "ActiveSkillType": [{"Id": k} for k in TYPES],
            "ItemSpirit": [{"BaseItemType": 0, "SpiritGranted": 100}], "BaseItemTypes": [{"Id": "Metadata/Items/Weapons/Sceptres/Sceptre1"}],
            "KeywordPopups": [{"Id": "Efficiency", "Definition": efficiency}]}


def snap(**kw):
    body = sr.build(tables(**kw))
    body["sources"] = {"steam_build": 1}
    return body


SNAP = snap()


def reserve(*reserves, raw=(), rewards=(), items=(), attrs=None):
    info = S.pool(SNAP, list(raw), list(rewards), items, attrs)
    return S.resolve(SNAP, tuple(reserves), list(raw), info)


R100 = [{"name": "Spirit", "kind": "BASE", "value": 100, "source": "reward"}]


# ---------------------------------------------------------------- the snapshot

def test_snapshot_keeps_reserving_effects_item_spirit_and_the_client_formula():
    assert SNAP["schema"] == sr.SCHEMA
    assert SNAP["effects"]["AuraPlayer"]["levels"]["2"] == [31, 100] and SNAP["effects"]["AuraPlayer"]["types"] == ["Aura", "HasReservation", "Persistent"]
    assert SNAP["effects"]["DiscountSupport"]["levels"]["1"] == [0, 90] and SNAP["effects"]["DiscountSupport"]["support"]
    assert SNAP["item_spirit"] == {"Sceptre1": 100}
    assert SNAP["efficiency_examples"] == [[50, 67], [100, 50]] or SNAP["efficiency_examples"] == [(50, 67), (100, 50)]
    assert SNAP["exe"] == dict(sorted(exe.RESERVATION.items()))


def test_an_efficiency_text_the_client_divisor_does_not_give_is_refused():
    with pytest.raises(ValueError, match="divisor does not give"):
        snap(efficiency=EFFICIENCY.replace("67%", "70%"))
    with pytest.raises(ValueError, match="not the recorded wording"):
        snap(efficiency="Nothing here")


def test_a_stat_missing_from_the_client_is_refused():
    t = tables()
    t["Stats"] = [r for r in t["Stats"] if r["Id"] != "base_spirit"]
    with pytest.raises(ValueError, match="stats missing"):
        sr.build(t)


def test_load_checks_the_digest():
    assert sr.load(SNAP, content_hash(SNAP)) is SNAP
    with pytest.raises(ValueError, match="stale"):
        sr.load({**SNAP, "item_spirit": {}}, content_hash(SNAP))


def test_the_efficiency_kinds_are_the_client_flag_stats_and_every_flag_has_a_skill_type():
    assert set(sr.FLAG_TYPES) == set(exe.EFFICIENCY_KINDS.values())
    assert all(k in sr.BUILD_STATS for k in exe.EFFICIENCY_KINDS)


def test_half_away_rounds_the_way_the_client_adds_or_subtracts_a_half():
    assert [sr.half_away(F(x, 2)) for x in (1, 3, 5, -1, -3)] == [1, 2, 3, -1, -2]


# ---------------------------------------------------------------- reservation

def test_a_skill_reserves_the_client_amount_of_its_level():
    assert reserve(S.Reserve("AuraPlayer", 1))["reserved"] == 30
    assert reserve(S.Reserve("AuraPlayer", 2))["reserved"] == 31
    with pytest.raises(ValueError, match="no level 3"):
        reserve(S.Reserve("AuraPlayer", 3))
    with pytest.raises(ValueError, match="not a reserving skill"):
        reserve(S.Reserve("DiscountSupport", 1))
    with pytest.raises(ValueError, match="not a reserving skill"):
        reserve(S.Reserve("Unknown", 1))


def test_efficiency_divides_and_rounds_half_away_from_zero():
    eff = ("reservation_efficiency_+%", 7)
    got = reserve(S.Reserve("AuraPlayer", 1), raw=[("p", *eff)])
    assert got["reserved"] == 28 and got["skills"][0]["efficiency_percent"] == 7  # 30 x 100 / 107 = 28.04
    assert reserve(S.Reserve("AuraPlayer", 1), raw=[("p", "reservation_efficiency_+%", 50)])["reserved"] == 20
    assert reserve(S.Reserve("AuraPlayer", 1), raw=[("p", "reservation_efficiency_+%", 100)])["reserved"] == 15
    # 31 x 100 / 150 = 20.67 -> 21; 15 x 100 / 130 -> 11.5 half away -> 12 in the client formula
    assert reserve(S.Reserve("AuraPlayer", 2), raw=[("p", "reservation_efficiency_+%", 50)])["reserved"] == 21
    assert reserve(S.Reserve("AuraPlayer", 1), raw=[("p", "reservation_efficiency_+%", 150)])["reserved"] == 12


def test_the_efficiency_stats_add_and_a_final_efficiency_multiplies_the_divisor():
    raw = [("a", "reservation_efficiency_+%", 20), ("b", "spirit_reservation_efficiency_+%", 10), ("c", "base_spirit_reservation_efficiency_+%", 10),
           ("d", "base_reservation_efficiency_+%", 20)]
    assert reserve(S.Reserve("AuraPlayer", 1), raw=raw)["skills"][0]["efficiency_percent"] == 60
    assert reserve(S.Reserve("AuraPlayer", 1), raw=raw)["reserved"] == 19  # 30 / 1.6 = 18.75
    got = reserve(S.Reserve("AuraPlayer", 1), raw=[("a", "combined_reservation_efficiency_+%_final", 50)])
    assert got["reserved"] == 20 and got["skills"][0]["combined_final_efficiency_percent"] == 50
    two = reserve(S.Reserve("AuraPlayer", 1), raw=[("a", "combined_reservation_efficiency_+%_final", 20), ("b", "combined_reservation_efficiency_+%_final", 25)])
    assert two["skills"][0]["combined_final_efficiency_percent"] == 50  # 1.2 x 1.25 - 1


def test_efficiency_by_kind_follows_the_skill_types_and_non_minion_is_the_rest():
    raw = [("a", "reservation_efficiency_+%_of_aura_skills", 25), ("b", "reservation_efficiency_+%_of_herald_skills", 100),
           ("c", "reservation_efficiency_+%_of_minion_skills", 50), ("d", "reservation_efficiency_+%_of_non_minion_skills", 5)]
    got = {s["effect"]: s for s in reserve(S.Reserve("AuraPlayer", 1), S.Reserve("HeraldPlayer", 1), S.Reserve("MinionPlayer", 1), raw=raw)["skills"]}
    assert got["AuraPlayer"]["efficiency_percent"] == 30 and got["HeraldPlayer"]["efficiency_percent"] == 105
    assert got["MinionPlayer"]["efficiency_percent"] == 50
    assert got["AuraPlayer"]["reserved"] == 23 and got["HeraldPlayer"]["reserved"] == 15 and got["MinionPlayer"]["reserved"] == 27


def test_reservation_increase_and_final_truncate_in_the_client_order():
    got = reserve(S.Reserve("AuraPlayer", 2), raw=[("a", "reservation_+%", 10), ("b", "reservation_+%_final", -50)])
    # 31 + trunc(31 x 10 / 100) = 34; then 34 + trunc(34 x -50 / 100) = 17
    assert got["skills"][0]["base_after_modifiers"] == 17 and got["reserved"] == 17


def test_supports_add_their_reservation_and_multiply_by_their_multiplier_and_must_fit_the_skill():
    got = reserve(S.Reserve("AuraPlayer", 1, (("ExtraSupport", 1),)))
    assert got["reserved"] == 40 and got["skills"][0]["supports"][0]["reservation"] == 10
    assert reserve(S.Reserve("AuraPlayer", 1, (("DiscountSupport", 1),)))["reserved"] == 27
    # two multipliers: 0.9 x 1.4 = 1.26 -> permyriad 12600; 30 x 12600 / 10000 = 37.8 -> 37 (truncated)
    got = reserve(S.Reserve("AuraPlayer", 1, (("DiscountSupport", 1), ("HeavySupport", 1))))
    assert got["reserved"] == 37 and ["multiplier_permyriad", 12600] in got["skills"][0]["steps"]
    with pytest.raises(ValueError, match="does not support"):
        reserve(S.Reserve("HeraldPlayer", 1, (("AuraOnlySupport", 1),)))
    with pytest.raises(ValueError, match="once"):
        reserve(S.Reserve("AuraPlayer", 1, (("DiscountSupport", 1), ("DiscountSupport", 1))))
    with pytest.raises(ValueError, match="no level 2"):
        reserve(S.Reserve("AuraPlayer", 1, (("DiscountSupport", 2),)))
    got = reserve(S.Reserve("AuraPlayer", 1, (("Unrelated", 1),)))
    assert got["reserved"] == 30 and "no reservation" in got["skills"][0]["supports"][0]["note"]


def test_a_skill_that_reserves_per_socketed_curse_needs_the_declared_count():
    with pytest.raises(ValueError, match="declare `socketed`"):
        reserve(S.Reserve("CursesPlayer", 1))
    assert reserve(S.Reserve("CursesPlayer", 1, socketed=2))["reserved"] == 120


def test_a_skill_the_client_marks_as_reserving_nothing_is_free():
    assert reserve(S.Reserve("FreePlayer", 1))["reserved"] == 0


def test_a_skill_that_reserves_life_instead_reserves_no_spirit_and_a_share_of_life():
    got = reserve(S.Reserve("AuraPlayer", 1, (("LifeSupport", 1),)), rewards=R100)
    assert got["reserved"] == 0 and got["legal"]
    assert got["skills"][0]["reserved_life_percent"] == F(198, 10)  # 66 permyriad x 30 = 1980 permyriad = 19.8%
    two = reserve(*[S.Reserve(n, 1, (("LifeSupport", 1),)) for n in ("AuraPlayer", "HeraldPlayer", "MinionPlayer")], rewards=R100)
    assert two["life_reserved_percent"] == F(198 + 198 + 264, 10)


def test_the_totem_branch_replaces_the_base_with_7500_over_the_totem_efficiency():
    key = ("p", "keystone_ancestral_bond", 1)
    assert reserve(S.Reserve("TotemPlayer", 1), raw=[key])["reserved"] == 75
    assert reserve(S.Reserve("TotemPlayer", 1))["reserved"] == 40  # without the keystone the skill's own amount
    assert reserve(S.Reserve("AuraPlayer", 1), raw=[key])["reserved"] == 30  # not a totem skill
    got = reserve(S.Reserve("TotemPlayer", 1), raw=[key, ("q", "totem_reservation_efficiency_+%", 50)])
    assert got["reserved"] == 50 and got["skills"][0]["note"].startswith("keystone_ancestral_bond")  # 7500 / 150
    both = reserve(S.Reserve("TotemPlayer", 1, (("DiscountSupport", 1),)), raw=[key])
    assert both["reserved"] == 67  # trunc(75 x 9000 / 10000)
    assert reserve(S.Reserve("TotemPlayer", 1), raw=[key, ("q", "totem_reservation_efficiency_+%", -100)])["reserved"] > 10 ** 9


def test_minion_skills_reserve_per_minion_beyond_the_free_ones():
    got = reserve(S.Reserve("SkeletonsPlayer", 1, minions=5))
    assert got["reserved"] == 90 and got["skills"][0]["minions"] == {"count": 5, "free": 2, "paid": 3, "basis": "declared"}
    assert reserve(S.Reserve("SkeletonsPlayer", 1, minions=2))["reserved"] == 0
    with pytest.raises(ValueError, match="declare `minions`"):
        reserve(S.Reserve("SkeletonsPlayer", 1))

    class Data:
        def skill(self, i):
            raise KeyError(i)
    with pytest.raises(ValueError, match="minion model has no summon count"):
        S.resolve(SNAP, (S.Reserve("SkeletonsPlayer", 1),), [], S.pool(SNAP, [], R100), Data())


def test_the_minion_model_gives_the_count(monkeypatch):
    from pob2opt.combat import minions as M
    monkeypatch.setattr(M, "summon", lambda data, effect, level: type("Sm", (), {"initial": 4})())
    got = S.resolve(SNAP, (S.Reserve("SkeletonsPlayer", 1),), [], S.pool(SNAP, [], R100), object())
    assert got["reserved"] == 60 and got["skills"][0]["minions"]["basis"] == "minion model: minions per use"


def test_a_meta_skill_takes_its_supports_from_the_trigger_plan():
    plan = type("P", (), {"meta": "AuraPlayer", "meta_level": 1, "supports": (("DiscountSupport", 1, "stat", 5),), "support": "HeavySupport"})()
    r = S.from_plan(SNAP, plan)
    assert r == S.Reserve("AuraPlayer", 1, (("DiscountSupport", 1), ("HeavySupport", 1)))
    assert reserve(r)["reserved"] == 37


def test_float32_arithmetic_is_the_clients():
    assert S.f32(0.1) != 0.1 and S.round_f32(2.5) == 3 and S.round_f32(-2.5) == -3 and S.round_f32(11.538) == 12
    assert S._factor(-150) == 0.0 and S._factor(50) == 1.5  # the client's max(x, 0)
    assert S.round_f32(16777217.0) == 16777216  # not representable in float32


def test_a_divisor_of_zero_or_less_reserves_everything_and_a_skill_is_kept_up_once():
    got = reserve(S.Reserve("AuraPlayer", 1), raw=[("a", "reservation_efficiency_+%", -100)])
    assert got["reserved"] == S.HUGE and not got["legal"]
    with pytest.raises(ValueError, match="once"):
        reserve(S.Reserve("AuraPlayer", 1), S.Reserve("AuraPlayer", 2))


def test_bad_reservation_arguments_are_refused():
    for args in (("x", 0), (3, 1), ("x", 1, [("a", 1)])):
        with pytest.raises(ValueError):
            S.Reserve(*args)
    with pytest.raises(ValueError):
        S.Reserve("x", 1, (("a", 0),))
    with pytest.raises(ValueError):
        S.Reserve("x", 1, socketed=-1)


# ---------------------------------------------------------------- the pool

def test_the_pool_is_base_spirit_with_equipment_then_increases_rounded_half_away():
    info = S.pool(SNAP, [("p", "base_spirit", 30), ("i", "base_spirit_from_equipment", 15), ("p2", "spirit_+%", 7)], R100)
    assert info["pool"] == 155 and info["base"] == 145  # 145 x 107 / 100 = 155.15
    assert S.pool(SNAP, [("p", "base_spirit", 30), ("p2", "spirit_+%", 20)], R100)["pool"] == 156


def test_equipment_spirit_is_lost_with_the_client_stat_and_a_pool_below_zero_is_zero():
    raw = [("i", "base_spirit_from_equipment", 30), ("p", "cannot_gain_spirit_from_equipment", 1)]
    got = S.pool(SNAP, raw, R100)
    assert got["pool"] == 100 and ["equipment", "cannot_gain_spirit_from_equipment", 0] in got["terms"]
    assert S.pool(SNAP, [("p", "base_spirit", -50)], [])["pool"] == 0


def test_a_base_item_gives_its_client_spirit_scaled_by_its_local_increase():
    items = [{"slot": "Weapon 1", "base_id": "Sceptre1"}, {"slot": "Weapon 2", "base_id": "Bow1"}]
    assert S.pool(SNAP, [], [], items)["pool"] == 100
    raw = [("item:Weapon 1:LocalSpirit1", "local_spirit_+%", 25), ("item:Weapon 2:X", "local_spirit_+%", 90)]
    assert S.pool(SNAP, raw, [], items)["pool"] == 125


def test_attribute_terms_need_200_and_unread_terms_are_listed():
    raw = [("a", "spirit_+_if_at_least_200_strength", 25), ("b", "spirit_+_per_empty_charm_slot", 5)]
    assert S.pool(SNAP, raw, [], (), {"Str": 199})["pool"] == 0
    got = S.pool(SNAP, raw, [], (), {"Str": 200})
    assert got["pool"] == 25 and got["unread"] == ["spirit_+_per_empty_charm_slot"]
    assert S.pool(SNAP, [("a", "base_spirit", 40)], [], (), None, no_spirit=True)["pool"] == 0


def test_legality_is_the_total_reserved_against_the_pool_and_the_reasons_name_the_skills():
    ok = reserve(S.Reserve("AuraPlayer", 1), S.Reserve("HeraldPlayer", 1), rewards=R100)
    assert ok["legal"] and ok["free"] == 40 and S.reasons(ok) == []
    full = reserve(S.Reserve("AuraPlayer", 1), S.Reserve("HeraldPlayer", 1), S.Reserve("MinionPlayer", 1), S.Reserve("FreePlayer", 1), rewards=R100)
    assert full["reserved"] == 100 and full["legal"] and full["free"] == 0
    over = reserve(S.Reserve("AuraPlayer", 2), S.Reserve("HeraldPlayer", 1), S.Reserve("MinionPlayer", 1), rewards=R100)
    assert not over["legal"] and over["reserved"] == 101 and "exceeds the Spirit pool 100" in S.reasons(over)[0]
    assert "Aura skill 31" in S.reasons(over)[0]


# ---------------------------------------------------------------- in the score (opt-in, defaults unchanged)

def spirit_scorer():
    s = scorer()
    s.spirit = SNAP
    return s


def test_without_reservations_the_score_and_its_digest_are_unchanged():
    plain = scorer().score(build(), bare())
    with_snapshot = spirit_scorer().score(build(), bare())
    assert plain.as_dict() == with_snapshot.as_dict() and "spirit" not in plain.as_dict()


def test_reservations_need_the_snapshot():
    out = scorer().score(build(reservations=(S.Reserve("AuraPlayer", 1),)), bare())
    assert out.status == "refused" and "no spirit snapshot" in out.reasons[0]


def test_a_legal_reservation_is_reported_and_leaves_the_damage_unchanged():
    base = spirit_scorer().score(build(rewards="all"), bare())
    got = spirit_scorer().score(build(rewards="all", reservations=(S.Reserve("AuraPlayer", 1),)), bare())
    assert got.status == "scored" and got.dps == base.dps
    assert got.spirit["pool"] == 100 and got.spirit["reserved"] == 30 and got.spirit["legal"]
    assert got.as_dict()["spirit"]["skills"][0]["effect"] == "AuraPlayer"


def test_a_build_that_reserves_more_than_its_pool_is_refused_with_the_reason():
    got = spirit_scorer().score(build(rewards="all", reservations=(S.Reserve("AuraPlayer", 2), S.Reserve("HeraldPlayer", 1),
                                                                    S.Reserve("MinionPlayer", 1))), bare())
    assert got.status == "refused" and "reserved Spirit 101 exceeds the Spirit pool 100" in got.reasons[0]
    none = spirit_scorer().score(build(rewards=None, reservations=(S.Reserve("AuraPlayer", 1),)), bare())
    assert none.status == "refused" and "exceeds the Spirit pool 0" in none.reasons[0]  # no minimum of 1: the client has none


def test_a_reservation_the_snapshot_cannot_read_is_refused_not_dropped():
    got = spirit_scorer().score(build(rewards="all", reservations=(S.Reserve("Unknown", 1),)), bare())
    assert got.status == "refused" and "not a reserving skill" in got.reasons[0]


def test_buff_skills_that_reserve_in_the_client_are_charged_and_the_others_are_listed():
    from pob2opt.combat import buffs as B
    s = spirit_scorer()
    s.buffs = {"schema": "catalog.skill_buffs/1", "skills": {"AuraPlayer": {"name": "Aura skill", "types": ["Aura"], "sets": [], "buffs": [], "csd": ""},
                                                                "WarBannerPlayer": {"name": "War Banner", "types": ["Banner"], "sets": [], "buffs": [], "csd": ""}},
               "supports": {}, "stats": {}, "text": {}, "popups": {}, "flames": None, "curse_rarity": {}, "curse_limit": 1, "lexicon_sha256": ""}
    got = s._spirit(build(rewards="all", buffs=(B.BuffSkill("AuraPlayer", 1), B.BuffSkill("WarBannerPlayer", 14))),
                    {"attributes": {"Str": 0, "Dex": 0, "Int": 0}, "Life": 100})
    assert got["reserved"] == 30 and got["buff_skills_without_reservation"] == ["WarBannerPlayer"]
    both = s._spirit(build(rewards="all", buffs=(B.BuffSkill("AuraPlayer", 1),), reservations=(S.Reserve("AuraPlayer", 2),)),
                     {"attributes": {"Str": 0, "Dex": 0, "Int": 0}, "Life": 100})
    assert both["reserved"] == 31  # the explicit reservation wins over the buff skill's own level


def test_the_claims_are_exactly_the_stats_the_model_reads():
    claims = sr.claims()
    assert set(claims) == set(sr.READ) and "spirit_+%" in claims and "reservation_efficiency_+%_of_aura_skills" in claims
    assert "spirit_+_per_2_levels" in claims and "body_armour_grants_spirit_+%" in claims and "spirit_does_not_exist" in claims
    assert set(sr.READ) <= set(sr.BUILD_STATS) | set(sr.RESERVE_STATS)


def test_the_rule_id_suffix_and_the_executable_steps_are_named():
    assert S.SUFFIX == "+spirit" and exe.RESERVATION["spirit_pool"] == 0x27f4340
    assert copy.deepcopy(SNAP)["terms"]["non_minion"] == exe.NON_MINION
    assert cs.Build.__dataclass_fields__["reservations"].default == ()


# ---------------------------------------------------------------- pool terms the client names

def test_dropped_spirit_stats_apply():
    assert S.pool(SNAP, [("p", "spirit_does_not_exist", 1)], R100)["pool"] == 0
    items = [{"slot": "Weapon 1", "base_id": "Sceptre1"}]
    got = S.pool(SNAP, [("item:Weapon 1:X", "local_cannot_give_spirit", 1)], [], items)
    assert got["pool"] == 0 and ["item:Weapon 1", "local_cannot_give_spirit", -100] in got["terms"]


def test_rune_and_flat_local_spirit_and_body_armour_grants():
    items = [{"slot": "Weapon 1", "base_id": "Sceptre1", "soul_cores": ["a", "b"]}, {"slot": "Body Armour", "base_id": "Chest1"}]
    raw = [("item:Weapon 1:X", "local_spirit_+_per_rune_or_soul_core", 10), ("item:Weapon 1:Y", "local_spirit", 5),
           ("item:Body Armour:Z", "base_spirit_from_equipment", 40), ("p", "body_armour_grants_spirit_+%", 50)]
    assert S.pool(SNAP, raw, [], items)["pool"] == 125 + 60  # (100 + 2 x 10 + 5) and 40 x 1.5


def test_life_level_charm_and_corrupted_terms():
    raw = [("a", "ascendancy_beidats_will_spirit_+_per_X_maximum_life", 25), ("b", "spirit_+_per_2_levels", 3),
           ("c", "spirit_+_per_empty_charm_slot", 4), ("d", "spirit_+%_per_equipped_corrupted_item", 10)]
    items = [{"slot": "Ring 1", "base_id": "R", "corrupted": True}, {"slot": "Ring 2", "base_id": "R", "corrupted": True}]
    got = S.pool(SNAP, raw, [], items, None, level=91, life=1000, empty_charm_slots=2)
    assert got["base"] == 184 and got["pool"] == 221  # 40 + 136 + 8 = 184, increased 20%: 220.8
    none = S.pool(SNAP, raw, [], items)
    assert set(none["unread"]) == {"ascendancy_beidats_will_spirit_+_per_X_maximum_life", "spirit_+_per_2_levels", "spirit_+_per_empty_charm_slot"}


def test_body_armour_energy_shield_and_evasion_per_x():
    armour = {"Chest1": {"id": "Chest1", "name": "Chest", "energy_shield": 100, "evasion": 250}}
    raw = [("a", "+1_spirit_per_X_energy_shield_on_body_armour", 8), ("b", "+1_spirit_per_X_evasion_rating_on_body_armour", 20)]
    items = [{"slot": "Body Armour", "base_id": "Chest1"}]
    assert S.pool(SNAP, raw, [], items, armour=armour)["pool"] == 12 + 12
    assert S.pool(SNAP, raw, [], [], armour=armour)["unread"] == sorted(s for _, s, _ in raw)


def test_life_conversion_lord_of_the_wilds_vivisection_and_declared_inputs():
    assert S.pool(SNAP, [("a", "max_life_%_as_spirit", 5)], R100, (), None, life=1000)["pool"] == 150  # 100 + 1000 x 5%
    got = S.pool(SNAP, [("a", "keystone_lord_of_the_wilds", 1), ("b", "vivisection_spirit_+%_final", 20)], R100)
    assert got["pool"] == 60 and got["lord_of_the_wilds"]  # 100 x 0.5 x 1.2
    raw = [("a", "spirit_+%_if_you_have_at_least_100_tribute", 30), ("b", "base_spirit_per_socketed_idol", 5),
           ("c", "spirit_+%_per_stackable_unique_jewel", 2)]
    assert set(S.pool(SNAP, raw, R100)["unread"]) == {s for _, s, _ in raw}
    got = S.pool(SNAP, raw, R100, declared={"tribute": 100, "idols": 2, "unique_jewels": 3})
    assert got["base"] == 110 and got["pool"] == 150  # 110 x 1.36 = 149.6
    with pytest.raises(ValueError, match="declared spirit inputs"):
        S.pool(SNAP, [], R100, declared={"x": 1})
