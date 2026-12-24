"""The monsters behind the minions whose monster is a choice (#330): the snapshot, the own stats of a minion's monster and the survival of
spectres, tamed beasts, bound undead, the Dead Ringer, the ancestral spirits and the Squire in `ClientScorer.score_minions`."""
import dataclasses
import functools
import sys
from fractions import Fraction as F
from math import inf
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_minion_score as t  # noqa: E402
from test_client_score import build  # noqa: E402
from test_minions import DATA, V  # noqa: E402

from pob2opt.catalog import minion_monsters as mo, monster_resistances as mr  # noqa: E402
from pob2opt.combat import incoming, minion_mods as mm, minion_own as own, minions as mn  # noqa: E402
from pob2opt.combat.minion_reach import Reach  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import minion_score as ms  # noqa: E402

RAW, M = t.MONSTERS_RAW, t.MONSTERS
GHOUL, WOLF, HAG = V + "Ghouls/Ghoul", V + "Wolves/Wolf1", V + "Hags/CreepyHag"
SQUIRE = V + "Companions/SquirePlayerSummoned"


def minion(skill, variety, *stats, scorer=None, **kw):
    kw.setdefault("enemy", t.ENEMY)
    enemy = kw.pop("enemy")
    out = (scorer or t.SCORER).score_minions(kw.pop("player", build()), enemy, ms.Scenario(skill, 10, variety, stats=tuple(("d", k, v) for k, v in stats),
                                                                                          enemy_level=20, **kw))
    assert out.status == "scored", out.reasons
    return out


def refused(skill, variety, **kw):
    out = t.SCORER.score_minions(build(), t.ENEMY, ms.Scenario(skill, 10, variety, enemy_level=20, **kw))
    assert out.status == "refused"
    return out.reasons[0]


def giving(variety, *rows, **changes):
    """The scorer with the own stats of one monster replaced."""
    s = t.make()
    s.minion_monsters = dataclasses.replace(M, own={**M.own, variety: tuple(rows)}, **changes)
    return s


def life(out):
    return out.minion["survival"]["life"]


# ---- snapshot -------------------------------------------------------------------------------------------------------------------

def test_the_snapshot_is_the_captured_one():
    assert content_hash(RAW) == "20f623763bec483bc6b95908e7ec6773b942b92e0b2b0e63695580459090c886"
    assert (len(M.own), len(M.free), len(M.kept_mods)) == (1780, 1711, 124)
    assert RAW["no_object_file"] == []
    with pytest.raises(ValueError, match="stale"):
        mo.load({**RAW, "own": []}, content_hash(RAW))


def test_every_monster_of_the_minion_snapshot_is_the_same_in_both():
    for k in set(DATA.varieties) & set(M.varieties):
        a, b = DATA.varieties[k], M.varieties[k]
        same = dict(effects=(), mods=(), name="", attack_crit=0)
        assert dataclasses.replace(a, **same) == dataclasses.replace(b, **same) and a.attack_crit == pytest.approx(b.attack_crit, abs=1e-6), k


def test_an_object_file_reads_over_the_files_it_extends():
    text = 'version 2\nextends "Metadata/Base"\n\nStats\n{\n\tset_cannot_die = true // c\n\tbase_strength = 5\n}\nLife\n{\n\tx = 1\n}\n'
    assert mo._ot_chain(text.replace("\n", "\r\n")) == (["metadata/base.ot"], {"cannot_die": 1, "base_strength": 5})
    files = {"metadata/a.ot": mo._ot_chain(text), "metadata/base.ot": (["metadata/a.ot"], {"base_strength": 1, "level": 3})}  # and back: no loop
    assert mo.ot_stats(files, "metadata/a.ot") == {"cannot_die": 1, "base_strength": 5, "level": 3}
    assert mo.ot_stats({**files, "x.ot": None}, "x.ot") is None


def test_all_files_a_monster_extends_are_read_in_calls_a_command_line_can_hold(monkeypatch):
    monkeypatch.setattr(mo, "CHUNK", 40)
    calls, texts = [], {"a.ot": 'extends "B"', "b.ot": 'extends "nothing"', "c.ot": None}

    def read(paths):
        calls.append(paths)
        return {p: texts[p] for p in paths}

    assert mo.read_ot(read, ["a.ot", "c.ot"]) == {"a.ot": (["b.ot"], {}), "b.ot": ([], {}), "c.ot": None} and calls == [["a.ot", "c.ot"], ["b.ot"]]
    monkeypatch.setattr(mo, "CHUNK", 6)
    calls.clear()
    mo.read_ot(read, ["a.ot", "c.ot"])
    assert calls == [["a.ot"], ["c.ot"], ["b.ot"]]


def test_the_tables_give_the_monsters_and_their_own_stats():
    """A monster's own stats are its object file over the monster base plus its modifiers; one without an object file is named."""
    def variety(name, kind=0, mods=(), closed=False, special=(), stances=()):
        return {"Id": "Metadata/Monsters/" + name, "MonsterType": 0, "LifeMultiplier": 100, "DamageMultiplier": 90, "AttackSpeed": 1500, "AttackCrit": 0.05,
                "BaseMonsterTypeIndex": "Metadata/Monsters/" + name, "NotSpectre": closed, "MonsterCategory": kind,
                "Mods": list(mods), "Special_Mods": list(special), "Mods2": list(stances), "Part1_Mods": [], "Part2_Mods": [], "Endgame_Mods": []}

    def mod(name, **stats):
        rows = list(stats.items())
        return {"Id": name, **{f"Stat{n}": ids.index(rows[n - 1][0]) if n <= len(rows) else None for n in range(1, 9)},
                **{f"Stat{n}Value": [rows[n - 1][1]] * 2 if n <= len(rows) else [0, 0] for n in range(1, 9)}}

    ids = ["cannot_die", "monster_no_drops", "additional_life_scaling_index", "base_maximum_life"]
    tables = {
        "Stats": [{"Id": i} for i in ids], "MonsterCategories": [{"Name": "Beast"}, {"Name": "Undead"}],
        "MonsterVarieties": [variety("A", mods=(0,), special=(1,), stances=(4, 4)), variety("Gone"), variety("Closed", closed=True), variety("B", kind=None, mods=(2,)),
                             {**variety("Totem", closed=True), "BaseMonsterTypeIndex": "Metadata/Monsters/B"}, {**variety("Ring", closed=True), "BaseMonsterTypeIndex": "Metadata/Monsters/Lost"}],
        "MonsterTypes": [{"Armour": 10, "Evasion": 20, "EnergyShieldFromLife": 0, "DamageSpread": 30, "MonsterResistances": [0, 0], "BaseDamageIgnoresAttackSpeed": True}],
        "MonsterResistances": [{"Id": "R", **{f"{e}{n}": [n] for e in ("Fire", "Cold", "Lightning", "Chaos") for n in range(1, 5)},
                                **{f"{e}5": [0] for e in ("Fire", "Cold", "Lightning", "Chaos")}, "Cold4": [4, 9], "Cold5": [0, 10]}],
        "Mods": [mod("M1", base_maximum_life=5), mod("M2", base_maximum_life=2, monster_no_drops=1), mod("M3", additional_life_scaling_index=6),
                 mod("PlayerMonsterX", cannot_die=1), mod("Praying", cannot_die=1, monster_no_drops=1)],
        "SpectreOverrides": [{"Monster": 1, "Spectre": 0}, {"Monster": 0, "Spectre": 0}, {"Monster": 0, "Spectre": 2}],
        "TotemDefenderVarieties": [{"Monster": 4, "_col1": 50}], "Characters": [{"Name": "Witch", "DeadRinger": 5}, {"Name": "Old", "DeadRinger": None}],
        "AdditionalLifeScaling": [{"IntId": 6, "ID": "BossLifeScalingPerLevel"}], "BossLifeScalingPerLevel": [{"LifeMultiplier": 0}],
        "MinionType": [], "ActiveSkillType": [], "ActiveSkills": [], "GrantedEffects": [], **{name: [] for name, _ in mo.ART_TABLES}}
    base = mo.BASE.removesuffix(".ot") + ".ot"
    files = {base: ([], {"cannot_die": 0}), "metadata/monsters/a.ot": ([base], {"cannot_die": 1, "base_maximum_life": 1}),
             **{f"metadata/monsters/{x}.ot": ([base], {}) for x in ("b",)}, "metadata/monsters/gone.ot": None,
             "metadata/monsters/lost.ot": None, "metadata/monsters/ring.ot": ([base], {"base_maximum_life": 4})}
    body = mo.build(tables, files)
    got = mo.load(body, content_hash(body))
    a, b = V + "A", V + "B"
    assert body["no_object_file"] == ["Gone"] and V + "Closed" not in got.own and got.free == {a, b}
    assert got.own[a] == (("base_maximum_life", 8), ("cannot_die", 1)) and got.own[b] == ()  # no drops; a scaling table without a percent
    assert got.stances == {a: ("cannot_die",)}  # one modifier per stance: never a sum
    assert got.categories[a] == "Beast" and got.categories[b] is None
    assert got.own[V + "Ring"] == (("base_maximum_life", 4),)  # its base file is not in the client: the one of its own id
    v = got.varieties[a]
    assert (v.life_multiplier, v.damage_multiplier, v.attack_speed, v.armour, v.evasion, v.damage_spread) == (100, 90, 1500, 10, 20, 30)
    cold = dict(v.resistances)["cold"]  # two rows, which add
    assert v.ignores_attack_speed and [mr.percent(cold, r, 5) for r in mr.RARITIES] == [2, 4, 6, 13] and mr.percent(cold, "unique", 10) == 18
    assert got.spectre_overrides == {V + "Gone": a} and got.totem_defenders == {V + "Totem": 50} and got.dead_ringers == {"Witch": V + "Ring"}
    assert got.kept_mods == {"PlayerMonsterX": (("cannot_die", 1),)}
    tables["MonsterVarieties"][0]["Part2_Mods"] = [0]
    with pytest.raises(ValueError, match="part of the campaign"):
        mo.build(tables, files)
    tables["MonsterVarieties"][0]["Part2_Mods"] = []
    tables["BossLifeScalingPerLevel"] = [{"LifeMultiplier": 3}]
    body = mo.build(tables, files)
    assert own.refusal(mo.load(body, content_hash(body)).own[b])  # a table with percents is not read: the monster is refused


# ---- which monster ----------------------------------------------------------------------------------------------------------------

def choices(skill):
    return set(M.choices(DATA.skill(skill)))


def test_a_skill_takes_the_monsters_the_client_allows():
    assert choices("SummonSpectrePlayer") == set(M.free) and {GHOUL, WOLF, HAG} <= M.free
    assert WOLF in choices("SummonBeastPlayer") and not {GHOUL, HAG} & choices("SummonBeastPlayer")
    assert HAG in choices("SoulCrystalPlayer") and not {GHOUL, WOLF} & choices("SoulCrystalPlayer")
    assert len(choices("DeadRingerPlayer")) == 12 and len(choices("AncestralSpiritsPlayer")) == 4
    assert choices("RaiseZombiePlayer") == set()  # the client names it
    assert "is not a monster SummonBeastPlayer can have" in refused("SummonBeastPlayer", HAG)
    assert "is not a monster SummonSpectrePlayer can have" in refused("SummonSpectrePlayer", V + "DeadRinger/DeadRingerMonk")
    assert "is not a monster AncestralSpiritsPlayer can have" in refused("AncestralSpiritsPlayer", GHOUL)


def test_a_spectre_of_a_dead_body_is_the_living_monster():
    dead, living = next(iter(M.spectre_overrides.items()))
    assert minion("SummonSpectrePlayer", dead).minion["variety"] == living != dead


def test_the_dead_ringer_is_the_one_of_the_class():
    out = minion("DeadRingerPlayer", None)
    assert out.minion["variety"] == M.dead_ringers[build().class_name] and M.own[out.minion["variety"]] == (("base_strength", 1000),)
    base, _ = mn.base_pool(M.extend(DATA), out.minion["variety"], out.minion["level"])
    assert life(out) == base + 2000  # two life per strength
    assert out.minion_dps is None and any("declare Scenario.sockets" in n for n in out.notes)  # it casts the player's spells


def test_a_monster_that_is_not_declared_leaves_the_minion_out():
    out = minion("SummonBeastPlayer", None)
    assert out.minion is None and any("is one of" in n for n in out.notes)


# ---- the own stats ----------------------------------------------------------------------------------------------------------------

def test_the_own_stats_of_the_monster_reach_its_pools():
    plain = minion("SummonSpectrePlayer", GHOUL).minion["survival"]
    assert M.own[GHOUL] == ()

    def one(*rows, stats=(), **kw):
        return minion("SummonSpectrePlayer", GHOUL, *stats, scorer=giving(GHOUL, *rows), **kw).minion["survival"]

    assert one(("base_maximum_life", 70))["life"] == plain["life"] + 70
    assert one(("maximum_life_+%", 50))["life"] == pytest.approx(plain["life"] * 1.5, abs=1)
    assert one(("base_maximum_life_is_one", 1))["life"] == 1
    more = (("minion_maximum_life_+%", 100),)
    assert one(("base_maximum_life_is_one", 1), stats=more)["life"] == 1
    assert one(("unaffected_by_life_modifiers", 1), stats=more)["life"] == plain["life"] == one(
        ("unaffected_by_life_modifiers", 1), ("base_maximum_life_is_one", 1), stats=more)["life"]  # the first of the two in the client
    assert one(("base_maximum_life_%_to_gain_as_total_energy_shield", 20))["energy_shield"] == round(plain["life"] / 5)
    shield = ("base_maximum_energy_shield", 30)
    assert one(shield)["energy_shield"] == 30
    for off in ("start_at_zero_energy_shield", "no_energy_shield", "armour_evasion_energy_shield_are_zero"):
        assert one(shield, (off, 1))["energy_shield"] == 0, off
    flat = one(("base_physical_damage_reduction_rating", 40), ("base_evasion_rating", 60))
    assert (flat["armour"], flat["evasion"]) == (plain["armour"] + 40, plain["evasion"] + 60)
    ratio = one(("monster_additional_strength_ratio_%_for_armour", 100), ("monster_additional_dexterity_ratio_%_for_evasion", 100))
    v, base = M.varieties[GHOUL], DATA.base
    assert ratio["armour"] == base.armour(mn.minion_level(DATA, 10), v.armour + 100) > plain["armour"]
    assert ratio["evasion"] == base.evasion(mn.minion_level(DATA, 10), v.evasion + 100) > plain["evasion"]
    none = one(("base_physical_damage_reduction_rating", 40), ("base_evasion_rating", 60), ("armour_evasion_energy_shield_are_zero", 1))
    assert (none["armour"], none["evasion"]) == (0, 0)
    assert one(("no_physical_damage_reduction_rating", 1), ("base_physical_damage_reduction_rating", 40))["armour"] == 0
    assert one(("base_cannot_evade", 1), ("base_evasion_rating", 60))["evasion"] == 0
    assert dict(one(("base_resist_all_elements_%", 20), ("base_maximum_fire_damage_resistance_%", 5), ("base_fire_damage_resistance_%", 99))["resistances"]) \
        == {**{k: x + 20 for k, x in {**dict.fromkeys(("cold", "lightning"), 0), **dict(plain["resistances"])}.items() if k in ("cold", "lightning")},
            **{k: x for k, x in plain["resistances"] if k == "chaos"}, "fire": 80}


def test_the_own_stats_of_the_monster_change_what_it_takes():
    def one(*rows, stats=(), enemy=t.ENEMY):
        return minion("SummonSpectrePlayer", GHOUL, *stats, scorer=giving(GHOUL, *rows), enemy=enemy).minion["survival"]

    hit = one()["taken_per_hit"]
    assert one(("base_damage_taken_+%", -50))["taken_per_hit"] == pytest.approx(hit / 2)
    assert one(("base_damage_taken_+%", -50), ("monster_inherent_damage_taken_+%_final", -80))["taken_per_hit"] == pytest.approx(hit / 10)
    assert one(("additional_physical_damage_reduction_%", 100))["taken_per_hit"] < hit
    assert one(("monster_base_block_%", 30))["taken_per_hit"] == hit  # the enemy's hit names no source: nothing to block
    enemy = dataclasses.replace(t.ENEMY, hit=incoming.sourced(t.ENEMY.hit, "strike"))
    plain, one = one, functools.partial(one, enemy=enemy)
    assert one(("monster_base_block_%", 30))["taken_per_hit"] == pytest.approx(hit * 0.7)
    assert one(("monster_base_block_%", 90))["taken_per_hit"] == pytest.approx(hit * 0.5)  # the cap of every monster
    assert one(("monster_base_block_%", 90), ("additional_maximum_block_%", 10))["taken_per_hit"] == pytest.approx(hit * 0.4)
    assert one(("monster_base_block_%", 30), ("base_block_%_damage_taken", 50))["taken_per_hit"] == pytest.approx(hit * 0.85)
    one = plain
    assert one(("base_cannot_be_damaged", 1))["seconds"] == one(("cannot_die", 1))["seconds"] == inf
    crit = dataclasses.replace(t.ENEMY, hit=dataclasses.replace(t.ENEMY.hit, crit_chance=50, crit_bonus=100))
    less, full = one(("base_self_critical_strike_multiplier_-%", 80), enemy=crit), one(enemy=crit)
    assert less["taken_per_hit"] < full["taken_per_hit"]
    assert one(("base_self_critical_strike_multiplier_-%", 100), enemy=crit)["taken_per_hit"] == pytest.approx(
        one(enemy=dataclasses.replace(crit, hit=dataclasses.replace(crit.hit, crit_bonus=0)))["taken_per_hit"])


def test_a_monster_that_cannot_recover_gets_no_regeneration():
    def one(*rows):
        return minion("SummonSpectrePlayer", GHOUL, ("minion_life_regeneration_rate_per_minute_%", 600), scorer=giving(GHOUL, *rows)).minion["survival"]

    plain, own_too = one(), one(("life_regeneration_rate_per_minute_%", 600))
    assert own_too["regeneration_per_s"] == 2 * plain["regeneration_per_s"] > 0
    assert one(("cannot_recover_life", 1))["regeneration_per_s"] == 0


def test_an_own_stat_nobody_reads_refuses_the_monster_and_its_kinds():
    s = giving(GHOUL, ("some_new_stat", 1))
    out = s.score_minions(build(), t.ENEMY, ms.Scenario("SummonSpectrePlayer", 10, GHOUL))
    assert out.status == "refused" and "some_new_stat" in out.reasons[0]
    reach = Reach(DATA, t.SUMMONS, t.MODEL, s.minion_monsters, t.LEFT_OUT, t.SKILLS, t.SURVEY)
    status, why = reach.status("minion_maximum_life_+%")
    assert status == "partial" and why == "scored for 35 of 36 minion kinds (SummonSpectrePlayer): 0 report-only, 1 with a survival the score does not read"
    assert "a survival the score does not read" in reach.status("spectre_maximum_life_+%")[1]
    lone = dataclasses.replace(M, own={k: v for k, v in M.own.items() if k != WOLF})
    assert "1 with a survival" in Reach(DATA, t.SUMMONS, t.MODEL, lone, t.LEFT_OUT, t.SKILLS, t.SURVEY).status("companion_maximum_life_+%")[1]
    unread = [k for k in M.own if own.refusal(M.own[k])]
    assert unread == []


def test_protection_that_is_not_read_is_named():
    leech = V + "PlagueBringer/PlagueBringer"
    assert any("lasts longer than this: leech" in n for n in minion("SummonSpectrePlayer", leech).notes)


def test_a_monster_with_stances_is_scored_without_one():
    praying = V + "BloodBathers/BloodBatherMace/BloodBatherMace"
    assert M.own[praying] == () and M.stances[praying] == ("base_damage_taken_+%",)
    assert any("without a stance" in n and "base_damage_taken_+%" in n for n in minion("SummonSpectrePlayer", praying).notes)


def percents(name, level):
    rows = (M.varieties.get(name) or DATA.varieties[name]).resistances
    return {r: {e: x for e, c in rows if (x := mr.percent(c, r, level))} for r in mr.RARITIES}


def test_a_minion_has_the_resistances_of_its_rarity():
    great = V + "GreatWhiteOne/GreatWhiteOneCampaignSTANDALONE"  # a major resistance: 75, 60, 50 and 30 to 90
    for skill, monster, rarity in (("SummonBeastPlayer", great, "rare"), ("SummonSpectrePlayer", great, "normal"), ("WerewolfPackPlayer", None, "normal")):
        out = minion(skill, monster)
        name = monster or out.minion["variety"]
        want = percents(name, out.minion["level"])
        assert mn.rarity(DATA.skill(skill)) == rarity and want["normal"] != want["unique"]
        assert dict(out.minion["survival"]["resistances"]) == {e: min(x, 75) for e, x in want[rarity].items()}
        assert any(n.startswith(name) and f"{rarity} is read" in n and ("captures a rare monster" if rarity == "rare" else "a choice") in n for n in out.notes)
    assert percents(great, 80)["rare"] != percents(great, 80)["normal"]
    for skill in ("SummonBeastPlayer", "SummonSkeletalStormMagesPlayer"):
        assert not any("differ per rarity" in n for n in minion(skill, WOLF if skill == "SummonBeastPlayer" else None).notes)


def test_only_the_two_skills_that_capture_a_rare_monster_have_a_rare_minion():
    assert {s for s in DATA.skills if mn.rarity(DATA.skill(s)) == "rare"} == {"SummonBeastPlayer", "SoulCrystalPlayer"}


def test_how_many_monsters_depend_on_their_rarity():
    allowed = {v for s in t.REACH.kinds for v in M.choices(s)}
    read = {v: percents(v, 0) for v in allowed}
    assert sum(any(x != p["normal"] for x in p.values()) for p in read.values()) == 752
    assert sum(p["rare"] != p["normal"] for p in read.values()) == 116


def test_a_unique_beast_is_named_as_not_read():
    unique = ("tame_beast_can_target_unique_beasts", 1)
    assert any("a unique beast would have" in n for n in minion("SummonBeastPlayer", WOLF, unique).notes)
    assert not any("a unique beast would have" in n for n in minion("SummonSpectrePlayer", WOLF, unique).notes)


def test_the_tier_search_reads_a_row_as_four_pairs():
    sys.path.insert(0, str(t.ROOT / "scripts"))
    import monster_resistance_tiers as mt
    fire = [[75], [0], [60], [0], [50], [0], [30, 30, 50, 90], [0, 45, 64, 76]]
    row = ["Major"] + fire + [[0], [0]] * 12
    assert mt.pairs(row)["Fire"][3] == ([30, 30, 50, 90], [0, 45, 64, 76]) and mt.pairs_hold([row])
    assert mt.first_values([row], [0, 0])[0] == ("Fire", [150, 120, 100, 60])
    assert not mt.pairs_hold([["Major"] + fire[:-1] + [[0, 45, 64]] + [[0], [0]] * 12])


# ---- what a scenario cannot declare --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("skill, variety, kw, why", [
    ("RaiseZombiePlayer", WOLF, {}, "unknown"), ("RaiseZombiePlayer", GHOUL, {}, "unknown"), ("SummonFireDjinnPlayer", WOLF, {}, "unknown"),
    ("SummonBeastPlayer", None, dict(kept_mods=("x",)), "unknown kept modifier 'x'"),
    ("SummonBeastPlayer", None, dict(kept_mods=("PlayerMonsterExtraArmour1",)), "kept_mods need Scenario.variety"),
    ("SummonSpectrePlayer", None, dict(kept_mods=("PlayerMonsterExtraArmour1",)), "keeps no modifiers"),
    ("SummonSpectrePlayer", GHOUL, dict(kept_mods=("PlayerMonsterExtraArmour1",)), "keeps no modifiers"),
    ("SummonSpectrePlayer", None, dict(equipment=(("foo", 1),)), "has no equipment"),
    ("SquireCompanionPlayer", None, dict(equipment=(("foo", 1),)), "equipment: not read: foo"),
])
def test_what_the_minion_cannot_have_is_refused(skill, variety, kw, why):
    out = t.SCORER.score_minions(build(), t.ENEMY, ms.Scenario(skill, 10, variety, **kw))
    assert out.status == "refused" and why in out.reasons[0]


def test_a_dead_ringer_of_another_class_is_refused():
    mine = M.dead_ringers[build().class_name]
    other = next(v for c, v in sorted(M.dead_ringers.items()) if v != mine)
    assert minion("DeadRingerPlayer", mine).minion["variety"] == minion("DeadRingerPlayer", None).minion["variety"] == mine
    out = t.SCORER.score_minions(build(), t.ENEMY, ms.Scenario("DeadRingerPlayer", 10, other))
    assert out.status == "refused" and f"for the class {build().class_name}" in out.reasons[0]


def test_the_life_stats_of_spectres_reach_spectres_only():
    plain = life(minion("SummonSpectrePlayer", GHOUL))
    for stat in ("spectre_maximum_life_+%", "base_spectre_maximum_life_+%"):
        assert life(minion("SummonSpectrePlayer", GHOUL, (stat, 100))) == pytest.approx(2 * plain, abs=1), stat
        assert life(minion("SummonBeastPlayer", WOLF, (stat, 100))) == life(minion("SummonBeastPlayer", WOLF)), stat


# ---- modifiers a captured monster keeps ----------------------------------------------------------------------------------------------

def test_a_captured_rare_monster_keeps_up_to_four_modifiers():
    plain = minion("SummonBeastPlayer", WOLF)
    assert any("no kept_mods" in n for n in plain.notes)
    kept = minion("SummonBeastPlayer", WOLF, kept_mods=("PlayerMonsterExtraEnergyShield1", "PlayerMonsterChaosResistance1"))
    a, b = plain.minion["survival"], kept.minion["survival"]
    assert b["energy_shield"] == a["energy_shield"] + round(F(a["life"] * 25, 100))
    assert dict(b["resistances"])["chaos"] == dict(a["resistances"]).get("chaos", 0) + 50
    assert minion("SoulCrystalPlayer", HAG, kept_mods=("PlayerMonsterExtraArmour1",)).minion["survival"]["armour"] \
        > minion("SoulCrystalPlayer", HAG).minion["survival"]["armour"]
    skill_mod = next(k for k, v in M.kept_mods.items() if not v)
    assert any(skill_mod in n and "not read" in n for n in minion("SummonBeastPlayer", WOLF, kept_mods=(skill_mod,)).notes)


def test_kept_modifiers_that_cannot_be_are_refused():
    names = tuple(sorted(M.kept_mods))
    assert "at most 4" in refused("SummonBeastPlayer", WOLF, kept_mods=names[:5]) and "at most 4" in refused("SummonBeastPlayer", WOLF, kept_mods=names[:1] * 2)
    assert "unknown kept modifier" in refused("SummonBeastPlayer", WOLF, kept_mods=("nope",))
    assert "keeps no modifiers" in refused("SummonSpectrePlayer", WOLF, kept_mods=names[:1])


# ---- the Squire -------------------------------------------------------------------------------------------------------------------------

def test_the_squire_has_the_level_below_the_players():
    out = minion("SquireCompanionPlayer", None)
    assert out.minion["variety"] == SQUIRE and out.minion["level"] == max(build().level - 1, 1)
    first = minion("SquireCompanionPlayer", None, player=dataclasses.replace(build(), level=1))
    assert first.minion["level"] == 1


def test_increased_life_makes_the_squire_tankier_instead():
    plain, more = (minion("SquireCompanionPlayer", None, *s) for s in ((), (("minion_maximum_life_+%", 60),)))
    assert life(plain) == life(more) and plain.factors["life"] == more.factors["life"]
    m = SimpleNamespace(lists={"taken_final": [-80]}, get=lambda f: {"life_inc": 60}.get(f, 0))
    assert own.tankiness(60, 100) == F(10000, 160) and own.taken(m, 100) == F(13, 100) and own.taken(m) == F(20, 100)  # 12.5 rounds up
    a, b = plain.minion["survival"]["taken_per_hit"], more.minion["survival"]["taken_per_hit"]
    assert b / a == pytest.approx(13 / 20)
    assert own.tankiness(-30, 100) == 130


def test_the_squire_has_the_attributes_of_its_skill():
    given = dict(dict(DATA.skill("SquireCompanionPlayer").level_stats)[10])["additional_all_attributes"]
    out = minion("SquireCompanionPlayer", None)
    base, _ = mn.base_pool(M.extend(DATA), SQUIRE, out.minion["level"])
    assert given and life(out) == base + 2 * given


def test_the_squire_wears_the_declared_equipment():
    plain = minion("SquireCompanionPlayer", None)
    assert any("no equipment is declared" in n for n in plain.notes)
    worn = minion("SquireCompanionPlayer", None, equipment=(("base_physical_damage_reduction_rating", 500), ("base_maximum_life", 100)))
    assert worn.minion["survival"]["armour"] == plain.minion["survival"]["armour"] + 500 and life(worn) > life(plain)
    assert not any("no equipment is declared" in n for n in worn.notes)
    assert "equipment: not read: attack_speed_+%" in refused("SquireCompanionPlayer", None, equipment=(("attack_speed_+%", 5),))
    assert "has no equipment" in refused("RaiseZombiePlayer", None, equipment=(("base_maximum_life", 5),))
    assert "whole number" in refused("SquireCompanionPlayer", None, equipment=(("base_maximum_life", 1.5),))


def test_its_companion_share_protects_the_player():
    kw = dict(supports=("SupportLoyaltyPlayer",), count=1)
    assert minion("SquireCompanionPlayer", None, **kw).player["companion_share_pct"] > 0


# ---- the ancestral spirits --------------------------------------------------------------------------------------------------------------

def test_totem_life_reaches_the_ancestral_spirits_only():
    turtle = V + "LeagueAncestral/AncestralTurtleTotemSpirit"
    plain, more = (life(minion("AncestralSpiritsPlayer", turtle, *s)) for s in ((), (("totem_life_+%", 100),)))
    assert more == pytest.approx(2 * plain, abs=1)
    final = life(minion("AncestralSpiritsPlayer", turtle, ("support_totem_life_+%_final", 50)))
    assert final == pytest.approx(1.5 * plain, abs=1)
    assert life(minion("RaiseZombiePlayer", None, ("totem_life_+%", 100))) == life(minion("RaiseZombiePlayer", None))


# ---- all monsters ------------------------------------------------------------------------------------------------------------------------

def test_more_life_or_resistance_never_makes_a_minion_last_shorter():
    picks = {"SummonSpectrePlayer": sorted(M.free)[::120], "SummonBeastPlayer": sorted(choices("SummonBeastPlayer"))[::60],
             "SoulCrystalPlayer": sorted(choices("SoulCrystalPlayer"))[::60], "AncestralSpiritsPlayer": sorted(choices("AncestralSpiritsPlayer")),
             "DeadRingerPlayer": [None], "SquireCompanionPlayer": [None]}
    for skill, varieties in picks.items():
        for v in varieties:
            for stat in ("minion_maximum_life_+%", "minion_elemental_resistance_%"):
                got = [minion(skill, v, *([(stat, x)] if x else [])).minion["survival"]["seconds"] for x in (0, 20, 80)]
                got = [inf if x is None else x for x in got]
                assert got == sorted(got), (skill, v, stat)


def test_every_own_stat_and_skill_stat_is_read():
    """A stat the tables claim changes the modifiers of the minion."""
    empty = mm.read(DATA, t.MODEL, DATA.skill("RaiseZombiePlayer"), [], facts=t.FACTS)
    for stat in own.READS:
        assert own.add(empty, [(stat, 7)]) != own.add(empty, []), stat
    assert not set(own.LEFT_OUT) & set(own.READS) and not mo.OTHER & (set(own.READS) | set(own.LEFT_OUT))
    for stat in own.SKILL_STATS:
        users = [s for s in DATA.skills.values() if stat in {**dict(s.constants), **dict.fromkeys(s.implicit)} or any(stat in dict(r) for _, r in s.level_stats)]
        assert users, stat


def test_the_mercenary_companion_has_the_level_and_strength_of_its_skill():
    skill = DATA.skill("SummonMercenaryCompanionPlayer")
    stats = {**dict(skill.constants), **dict(dict(skill.level_stats)[10])}
    out = minion("SummonMercenaryCompanionPlayer", None)
    assert out.minion["level"] == stats["mercenary_companion_level"] != mn.minion_level(DATA, 10)
    base, _ = mn.base_pool(M.extend(DATA), out.minion["variety"], out.minion["level"])
    more = minion("SummonMercenaryCompanionPlayer", None, equipment=(("base_strength", 50),))
    assert life(more) == life(out) + 100 and life(out) == base + 2 * stats["base_strength"]


def test_the_search_finds_the_modifiers_that_state_a_rarity_and_their_monsters():
    sys.path.insert(0, str(t.ROOT / "scripts"))
    import monster_resistance_tiers as mt
    names = ["Id"] + [f"Stat{n}{x}" for n in range(1, 9) for x in ("", "Value")]
    mods = [["Rare", {"r": 1, "id": "monster_rarity"}, [2, 2]] + [None, [0, 0]] * 7, ["Other", {"r": 2, "id": "x"}, [1, 1]] + [None, [0, 0]] * 7]
    assert mt.rarity_mods(names, mods) == {"Rare": {"monster_rarity": 2}}
    assert mt.carriers(["Id", "Mods"], [["A", [{"r": 0, "id": "Rare"}]], ["B", [{"r": 1, "id": "Other"}]]], {"Rare"}) == ["A"]
