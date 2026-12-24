"""Minions summoned by player skills (#330): client snapshot, minion modifiers, the basic attack through the hit and timed models,
summon count, duration and spirit reservation. The values come from the committed client snapshot (docs/evidence/MINIONS)."""
import dataclasses
import json
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import client_constants_fixture as cc  # noqa: E402

from pob2opt.catalog import minion_stats, monster_base  # noqa: E402
from pob2opt.combat import minions as mn  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402

SNAPSHOT = json.loads((ROOT / "docs/evidence/MINIONS/snapshot.json").read_text(encoding="utf-8"))
DIGEST = content_hash(SNAPSHOT)
DATA = minion_stats.load(SNAPSHOT, DIGEST)
V = "Metadata/Monsters/"
ZOMBIE = V + "Zombies/PlayerSummoned/PlayerSummonedZombie_"
SPIRIT = V + "RagingSpirit/RagingSpiritPlayerSummoned"
RHOA = V + "RhoaPlayerSummoned/RhoaPlayerSummoned"
UNEARTH = V + "SkeletalConstruct/BoneConstructPlayerSummoned"
BARE = Enemy()


def floor_(x):
    return int(x // 1)


def hit(variety, gem, parents=(), enemy=BARE, skill="RaiseZombiePlayer", **kw):
    s = DATA.skill(skill)
    c = mn.collect(DATA, parents, s.minion_type, s.types)
    level = mn.minion_level(DATA, gem + c.get("gem_levels"))
    return mn.hit(DATA, variety, level, c, enemy, cc.RULES, skill_conversions=mn.skill_conversions(DATA, skill),
                  more_damage=mn.skill_more(DATA, skill, gem), **kw), c


def test_snapshot_is_pinned_to_the_client_build_and_digest():
    assert SNAPSHOT["sources"]["steam_build"] == "27615557"
    assert DIGEST == "13b3c8ffd35da5585695df0cf3ac1bc30dd431e5e1e8019e70c8f04c34acf8c4"
    assert (len(DATA.levels), len(DATA.gem_levels)) == (100, 40)


def test_a_stale_or_tampered_snapshot_is_refused():
    with pytest.raises(ValueError, match="stale"):
        minion_stats.load(SNAPSHOT, "0" * 64)
    bad = json.loads(json.dumps(SNAPSHOT))
    bad["levels"][3][1] = -1
    with pytest.raises(ValueError):
        minion_stats.load(bad, content_hash(bad))
    gap = json.loads(json.dumps(SNAPSHOT))
    del gap["levels"][5]
    with pytest.raises(ValueError, match="1..n"):
        minion_stats.load(gap, content_hash(gap))


def test_gem_level_scales_to_a_minion_level_of_the_client_table():
    assert [mn.minion_level(DATA, g) for g in (1, 10, 20)] == [2, 20, 40]
    with pytest.raises(ValueError, match="outside"):
        mn.minion_level(DATA, 41)


def test_zombie_defences_at_minion_level_20():
    d = mn.defences(DATA, ZOMBIE, 20, cc.RULES)
    assert (d.life, d.armour, d.evasion) == (620, 89, 160)  # ally life 886 x 70%; armour and evasion of the level
    assert dict(d.resistances) == {"fire": 0, "cold": 0, "lightning": 0, "chaos": 0}


def test_type_ratio_adds_to_armour_and_evasion():
    d = mn.defences(DATA, RHOA, 20, cc.RULES)
    # level 20: base 37, ratio 50 x 3 = 150% of it is 55, x 2.41 = 221; evasion 138 + 138, x 1.16 = 320
    assert (d.armour, d.evasion, d.energy_shield) == (221, 320, 0)
    for level in (1, 20, 50, 82, 100):
        for value in (DATA.base.armour, DATA.base.evasion):
            got = [value(level, r) for r in range(0, 101, 5)]
            assert got == sorted(got) and got[0] < got[10] < got[20]  # more of the ratio never lowers it


def test_monster_base_follows_the_client_arithmetic():
    b = DATA.base
    assert [b.armour(82, r) for r in (0, 50, 100)] == [5356, 13372, 21425]
    assert [b.evasion(82, r) for r in (0, 50, 100)] == [938, 1876, 2815]
    assert b.armour(80, 0) == 3382 * 142 // 100  # 1.045 ^ 80 is 33.8300 in 64 bits, 33.82999 in the client's 32
    for n, row in DATA.levels.items():  # the table holds the same curves without the dropped fractions
        assert 0 <= row.armour - b.armour(n, 0) <= 2 + row.armour // 100 and 0 <= row.evasion - b.evasion(n, 0) <= 2 + row.evasion // 100


def test_a_type_with_energy_shield_takes_it_out_of_the_life():
    mage = V + "Skeletons/PlayerSummoned/SkeletonStormMagePlayerSummoned_"
    v = DATA.variety(mage)
    whole = DATA.levels[20].ally_life * v.life_multiplier // 100
    d = mn.defences(DATA, mage, 20, cc.RULES)
    assert v.es_from_life == 15 and (d.life, d.energy_shield) == (399, 70) and d.life + d.energy_shield == whole
    more = mn.defences(DATA, mage, 20, cc.RULES, mn.collect(DATA, [("minion_maximum_life_+%", 30)]))
    assert (more.life, more.energy_shield) == (518, 70)
    assert DATA.base.pool(1, 50) == (1, 0) and DATA.base.pool(10, 200) == (1, 9)
    out = mn.damage_taken(d, {"physical": 100}, cc.RULES)
    assert out["physical"] == 100 * (1 - F(89, 89 + 1000))


def test_monster_base_constants_are_checked():
    with pytest.raises(ValueError, match="lacks"):
        monster_base.capture([])
    with pytest.raises(ValueError, match="invalid"):
        monster_base.load({**SNAPSHOT["monster_base"], "armour_base": [0, 1]})


def test_life_rounds_down_before_and_after_the_increase():
    c = mn.collect(DATA, [("minion_maximum_life_+%", 30)])
    assert mn.defences(DATA, SPIRIT, 20, cc.RULES, c).life == 287  # floor(886 x 25% = 221.5) = 221, x 1.3 = 287.3


def test_defences_read_the_resistances_of_the_rarity():
    from pob2opt.catalog import monster_resistances as mr
    v = dataclasses.replace(DATA.variety(ZOMBIE), resistances=mr.cells([{"fire": [75, 60, 50, [30, 90], [0, 76]], **{e: [0] * 5 for e in ("cold", "lightning", "chaos")}}]))
    data = dataclasses.replace(DATA, varieties={**DATA.varieties, ZOMBIE: v})
    assert dict(mn.defences(data, ZOMBIE, 38, cc.RULES).resistances)["fire"] == 75
    assert [dict(mn.defences(data, ZOMBIE, 38, cc.RULES, rarity=r).resistances)["fire"] for r in mr.RARITIES] == [75, 60, 50, 60]


def test_resistances_add_and_cap():
    c = mn.collect(DATA, [("minion_elemental_resistance_%", 90), ("minion_chaos_resistance_%", 10), ("minion_cold_damage_resistance_%", 5)])
    assert dict(mn.defences(DATA, ZOMBIE, 20, cc.RULES, c).resistances) == {"fire": 75, "cold": 75, "lightning": 75, "chaos": 10}
    c = mn.collect(DATA, [("minion_elemental_resistance_%", 90), ("minion_maximum_all_elemental_resistances_%", 5)])
    assert dict(mn.defences(DATA, ZOMBIE, 20, cc.RULES, c).resistances)["fire"] == 80


def test_base_hit_is_the_level_damage_times_the_variety_percent_and_spread():
    assert mn.base_hit(DATA, ZOMBIE, 20) == (26, 48)  # floor(50.39) x 75% = 37, spread 30% = 11
    assert mn.base_hit(DATA, SPIRIT, 20) == (28, 42)  # 50 x 70% = 35, spread 20%
    assert mn.base_hit(DATA, ZOMBIE, 2) == (3, 3)  # the spread of 3 is 0.9, dropped


def test_variety_attack_time_multiplies_the_damage_unless_the_type_ignores_it():
    beetle = V + "Monsters/CorpseBeetlePlayerSummoned"
    v = DATA.variety(beetle)
    assert not v.ignores_attack_speed and DATA.variety(UNEARTH).ignores_attack_speed
    damage = floor_(DATA.levels[20].minion_damage * F(v.attack_speed, 1000)) * v.damage_multiplier // 100
    spread = damage * v.damage_spread // 100
    assert mn.base_hit(DATA, beetle, 20) == (damage - spread, damage + spread)


def test_hit_ranges_with_increased_damage_round_half_up_per_end():
    h, _ = hit(ZOMBIE, 10, [("minion_damage_+%", 50), ("minion_physical_damage_+%", 30)])
    assert h.ranges == (("physical", 47, 86),)  # increases add to x1.8: 26 -> 46.8 -> 47, 48 -> 86.4 -> 86


def test_a_hit_with_no_enemy_defence_is_the_average_times_the_crit_effect():
    h, _ = hit(ZOMBIE, 10)
    assert h.per_hit == F(37) * F(105, 100)  # crit 5% at 2x: 1 + 0.05 x 1
    assert (h.crit_pct, h.crit_multiplier, h.attack_us) == (5, 2, 1_250_000)


def test_crit_modifiers_scale_the_chance_and_the_damage_bonus():
    h, c = hit(ZOMBIE, 10, [("minion_critical_strike_chance_+%", 25), ("minion_critical_strike_multiplier_+", 40)])
    assert (h.crit_pct, h.crit_multiplier) == (F(25, 4), F(12, 5))  # 5% x 1.25, 1 + (30 + 70) x 1.4 / 100


def test_attack_speed_shortens_the_attack_to_a_whole_microsecond_ceiling():
    h, _ = hit(ZOMBIE, 10, [("minion_attack_speed_+%", 20)])
    assert h.attack_us == -(-1_250_000 * 100 // 120) and h.speed_pct == 120


def test_a_physical_conversion_of_the_skill_splits_the_hit():
    h, _ = hit(SPIRIT, 10, skill="RagingSpiritsPlayer")
    assert list(h.ranges) == [("fire", 20, 29), ("physical", 8, 13)]


def test_enemy_armour_and_resistance_mitigate_the_hit():
    h, _ = hit(SPIRIT, 10, enemy=Enemy(armour=8063, resistances=(("fire", 50),)), skill="RagingSpiritsPlayer")
    before, after = dict(h.before), dict(h.after)
    assert after["fire"] == before["fire"] / 2
    assert after["physical"] < before["physical"] / 3


def test_gain_as_extra_adds_a_type():
    h, _ = hit(ZOMBIE, 10, [("minion_physical_damage_%_to_gain_as_cold", 20)])
    assert dict((t, (lo, hi)) for t, lo, hi in h.ranges)["cold"] == (5, 10)  # 20% of 26 = 5.2, of 48 = 9.6


def test_the_variety_own_mods_set_the_attack_speed():
    s = DATA.skill("RagingSpiritsPlayer")
    c = mn.collect(DATA, [], s.minion_type, s.types)
    h = mn.hit(DATA, SPIRIT, 20, c, BARE, cc.RULES)  # Special_Mods: MonsterSummonedSkullFastAttack1, +40% attack speed final
    assert h.attack_us == -(-1_000_000 * 100 // 140)


def test_base_crit_chance_is_the_variety_attack_crit():
    assert DATA.variety(ZOMBIE).attack_crit == F(5, 100)
    assert {v.attack_crit for v in DATA.varieties.values()} == {F(5, 100), F(8, 100)}
    assert [v for v in DATA.varieties.values() if v.attack_crit == F(8, 100)][0].id.count("Hyena")


def test_a_variety_without_a_basic_attack_is_refused():
    frost = next(v for v in DATA.varieties if v.endswith("SkeletonFrostMagePlayerSummoned"))
    with pytest.raises(ValueError, match="no basic attack"):
        mn.hit(DATA, frost, 20, mn.collect(DATA, []), BARE, cc.RULES)
    with pytest.raises(ValueError, match="unknown player summoned variety"):
        mn.defences(DATA, "Metadata/Monsters/Nothing", 20, cc.RULES)


def test_the_timed_model_replays_the_attacks_of_every_minion():
    h, _ = hit(ZOMBIE, 10)
    r, total, scored = mn.timed(h, 2, 10_000_000)
    assert r.raw == 8 * 38  # 8 attacks of 1.25 s in 10 s, 38 whole damage each (37 x 1.05 = 38.85, rounded down)
    assert (total, scored) == (2 * 8 * 38, 2 * 8 * 38)
    with pytest.raises(ValueError):
        mn.timed(h, 0, 1)


def test_damage_taken_uses_the_minion_armour_and_resistances():
    d = mn.defences(DATA, ZOMBIE, 20, cc.RULES)
    out = mn.damage_taken(d, {"physical": 100, "fire": 100}, cc.RULES)
    assert out["physical"] == 100 * (1 - F(89, 89 + 1000))
    assert out["fire"] == 100


def test_collect_applies_the_client_scopes():
    zombie, skeleton = DATA.skill("RaiseZombiePlayer"), DATA.skill("SummonSkeletalWarriorsPlayer")
    stats = [("zombie_maximum_life_+%", 40), ("minion_damage_+%", 10), ("not_a_minion_stat", 5), ("minion_skill_gem_level_+", 2)]
    a = mn.collect(DATA, stats, zombie.minion_type, zombie.types)
    assert (a.get("life_inc"), a.get("damage_inc"), a.get("gem_levels"), a.unread, a.out_of_scope) == (40, 10, 2, ("not_a_minion_stat",), ())
    b = mn.collect(DATA, stats, skeleton.minion_type, skeleton.types)
    assert (b.get("life_inc"), b.get("damage_inc"), b.out_of_scope) == (0, 10, ("zombie_maximum_life_+%",))
    with pytest.raises(ValueError, match="integer"):
        mn.collect(DATA, [("minion_damage_+%", 1.5)])


def test_every_applied_parent_stat_is_in_the_clients_minion_stat_map_or_acts_on_the_skill():
    parents = {p for p, *_ in DATA.stat_map}
    for stat, (field, via) in mn.FIELDS.items():
        if via == "minion":
            assert stat in parents or mn.VIRTUAL.get(stat, "virtual_" + stat) in parents, stat
        elif via == "skill":
            assert field in mn.SKILL_SCOPE
        elif via == "companion":
            assert stat in parents
        else:
            assert stat == "minion_attack_and_cast_speed_+%"  # no row: the client text applies it to every minion


def test_summon_reads_count_limit_duration_and_spirit_from_the_skill():
    s = mn.summon(DATA, "RagingSpiritsPlayer", 10)
    assert (s.initial, s.limit, s.duration_us, s.spirit) == (1, 10, 5_016_000, 30)  # 5000 ms rounds up to 152 server ticks
    z = mn.summon(DATA, "RaiseZombiePlayer", 10, mn.collect(DATA, [("base_minion_duration_+%", 20)], "ZombieMinion", ("Minion",)))
    assert (z.limit, z.duration_us, z.spirit) == (10, 24_024_000, 0)
    e = mn.collect(DATA, [("reservation_efficiency_+%_of_minion_skills", 20)], None, ("Minion",))
    assert mn.summon(DATA, "RagingSpiritsPlayer", 10, e).spirit == 25
    w = mn.summon(DATA, "SummonSkeletalWarriorsPlayer", 1)
    assert (w.initial, w.resummons, w.no_hit_damage, w.spirit) == (2, True, True, 60)


def test_a_limit_stat_on_gear_adds_to_the_limit_of_its_minion_type():
    c = mn.collect(DATA, [("base_number_of_zombies_allowed", 3)], "ZombieMinion", ("Minion",))
    assert mn.summon(DATA, "RaiseZombiePlayer", 10, c).limit == 13
    other = mn.collect(DATA, [("base_number_of_zombies_allowed", 3)], "SkeletonMinion", ("Minion",))
    assert other.out_of_scope == ("base_number_of_zombies_allowed",)


def test_skill_more_reads_the_damage_multipliers_of_the_skill():
    assert mn.skill_more(DATA, "SummonSpectrePlayer", 1) == [25]
    assert mn.skill_more(DATA, "RaiseZombiePlayer", 1) == []


def test_claims_name_the_stats_the_model_reads():
    skill, mod = mn.skill_claims(DATA), mn.claims(DATA)
    assert {"base_skill_effect_duration", "base_number_of_zombies_allowed",
            "minion_skill_physical_damage_%_to_convert_to_fire"} <= set(skill)
    assert not {"is_resummoning_minion", "base_deal_no_damage", "display_statset_no_hit_damage"} & set(skill)  # reported, not scored
    assert "minion_damage_+%" in mod and "base_number_of_zombies_allowed" in mod and "display_minion_monster_type" not in skill


def test_companion_stats_apply_to_companion_skills_only():
    wolf, zombie = DATA.skill("WolfPackPlayer"), DATA.skill("RaiseZombiePlayer")
    stats = [("companion_maximum_life_+%", 20), ("companion_attack_speed_+%", 10), ("companion_elemental_resistance_%", 15)]
    a = mn.collect(DATA, stats, wolf.minion_type, wolf.types)
    assert (a.get("life_inc"), a.get("attack_speed_inc"), a.get("resist_elemental"), a.out_of_scope) == (20, 10, 15, ())
    b = mn.collect(DATA, stats, zombie.minion_type, zombie.types)
    assert b.out_of_scope == tuple(s for s, _ in stats) and b.get("life_inc") == 0


def test_resistance_caps_come_from_the_client_constants():
    c = mn.collect(DATA, [("minion_elemental_resistance_%", 90), ("minion_chaos_resistance_%", 90)])
    fixture = dict(mn.defences(DATA, ZOMBIE, 20, cc.RULES, c).resistances)
    assert (fixture["fire"], fixture["chaos"]) == (cc.RULES.monster_max_resist,) * 2


def test_a_duration_is_never_negative():
    s = mn.summon(DATA, "RaiseZombiePlayer", 10, mn.collect(DATA, [("base_minion_duration_+%", -150)], "ZombieMinion", DATA.skill("RaiseZombiePlayer").types))
    assert s.duration_us == 0


def test_the_client_links_a_skill_to_its_variety():
    assert DATA.variety_of("SummonAncestralWarriorPlayer") == V + "FallenKarui/PlayerSummoned/AncestralWarriorPlayerSummoned_"
    assert DATA.variety_of("RaiseZombiePlayer") == ZOMBIE  # its art row
    assert DATA.variety_of("SummonSpectrePlayer") is None  # any monster
