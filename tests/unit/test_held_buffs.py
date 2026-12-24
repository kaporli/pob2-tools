"""Held buffs (#351, opt-in): the snapshot, the Archon cycle, timed, stacking and staged buffs, and `ClientScorer.score_held_buffs`.
Synthetic client data in own words where the wording is not the parsed pattern."""
import copy
import math
import random
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402
import test_skill_buffs as tsb  # noqa: E402
from damage_fixtures import sets  # noqa: E402
from hit4_fixtures import NODES, conversions2, passive_snapshot  # noqa: E402
from test_client_score import bare, build, class_with  # noqa: E402
from test_curse_warcry import POPUPS as CURSE_POPUPS  # noqa: E402
from test_typed_hit6 import gear2  # noqa: E402

from pob2opt.catalog import held_buffs as cat, hit_supports  # noqa: E402
from pob2opt.combat import buffs as B, conversion, granted_buffs, guard_buffs, held_buffs as hb  # noqa: E402
from pob2opt.combat.damage_replay import DamageReplay  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402


def kind_text(word):
    return (f"Synthetic {word}: 25% more {word} for a Spell; 100% of Elemental by Spell to {word}; cannot hit Non-{word} by Spell; "
            "non-instant Attack = removed")


POPUPS = {
    "Archon": "Synthetic: it lasts 10 seconds; the recovery lasts 20 seconds",
    "FlameArchon": kind_text("Fire"), "IceArchon": kind_text("Cold"), "LightningArchon": kind_text("Lightning"),
    "ElementalArchon": "Synthetic: 25% more Elemental for a Spell; cannot hit Non-Elemental by Spell",
    "NatureArchon": "Synthetic: 25% more Plant", "UndeadArchon": "Synthetic: 25% more Undead Minion",
    "Power": CURSE_POPUPS["Power"], "Glory": "Synthetic: every 0.5 seconds per monster",
    "UnboundFury": "Synthetic: Igniting = 1 Unbound Fury; Electrocuting = 6 Unbound Fury", "Affinity": "Synthetic: maximum of 100",
    "ArcaneSurge": "Synthetic: 15% increased Cast Speed for 8 seconds", "HighMana": "Synthetic: 65% of your Maximum Mana",
    "CriticalWeakness": "Synthetic: +1% to Crit, up to 10 times", "CorruptedBlood": "Synthetic: equal amount to double",
    "Recently": "Synthetic: past 4 seconds", "Jade": "Synthetic: Maximum of 10 Jade"}
DEMON = "Synthetic: one Demonflame every second it is held. Maximum 10 Demonflame"
PLATING = "Synthetic: unique enemies grant 10 stacks | rare enemies grant 4 stacks | magic enemies grant 3 stacks | normal enemies grant 1 stack"
OWN = {
    "ArchmagePlayer": (4, 610), "ArchonOfChayulaPlayer": (20, 100, 100), "ArcticTombPlayer": (10, 10, 870), "AttritionPlayer": (1, 59),
    "BlessingOfLunarisPlayer": (10000, 53), "ChargeRegulationPlayer": (19, 30, 20), "ChargedStaffPlayer": (6000, 1, 22),
    "ElementalConfluxPlayer": (59,), "PinnacleOfPowerPlayer": (12000, 15), "PyromanticPactPlayer": (4, 610),
    "ShockAndAwePlayer": (10000, 50, 500, 2, 47), "TimeOfNeedPlayer": (8100, 628, 1), "TrinityPlayer": (13, 3, 6, 8000, 10),
    "UnboundAvatarPlayer": (9900, 50, 100), "WindDancerPlayer": (3, 10, 1120),
    "MalicePlayer": (4000, 500), "LifeRemnantsPlayer": (3000, 400), "GhostDancePlayer": (10000, 120, 1), "ScavengedPlatingPlayer": (8000, 4, 10),
    "BloodSacrificePlayer": (8000, 25, 1000, 130), "SigilOfPowerPlayer": (10000, 4, 50, 14), "SacredGroundPlayer": (10000, 4, 35, 1000, 14, 1300),
    "VirtuousBarrierPlayer": (1500, 2, 5, 5, 5),
    # those of #351 that hand on a stat, guard or ramp
    "WarmthPlayer": (10, 8, 20), "TransiencePlayer": (15,), "AlchemistsBoonPlayer": (6,), "EternalRagePlayer": (300,), "BerserkPlayer": (50,),
    "MagmaBarrierPlayer": (30,), "SirensScalesPlayer": (-40, -30, 600), "OverwhelmingPresencePlayer": (-20, -10), "HeartOfIcePlayer": (-25,),
    "SorceryWardPlayer": (25, 1000, 4000), "StoneWardActivePlayer": (6000,), "EncaseInJadePlayer": (3, 5000), "StoneWardPlayer": (30, 400),
    "CloakOfDarknessPlayer": (10, 4000), "BarkskinPlayer": (40, 8000), "SelfSacrificePlayer": (20, 150, 4000), "DemonFormPlayer": (25, 3, 600, 1),
    "LeylinesPlayer": (30, 6000, 8000), "OakswornFlamePlayer": (50, 4000, 8000), "JaggedEdgePlayer": (2, 4, 10, 8000),
    "BastionOfLightPlayer": (3000, 2500, 8000), "FeastOfFleshPlayer": (100, 40, 5, 4000)}
NAMES = {**hb.SKILL_READ, **{e: tuple(own for own, _, _ in g) for e, g in granted_buffs.GRANTS.items()}, guard_buffs.AEGIS: guard_buffs.AEGIS_READ,
         "StoneWardActivePlayer": (guard_buffs.STONE_DURATION,)}
KINDS = {"PinnacleOfPowerPlayer": ["Buff", "Instant"], "UnboundAvatarPlayer": ["Buff", "Instant"],
         **{e: ["Buff", "Duration"] for e in ("EncaseInJadePlayer", "BarkskinPlayer", "JaggedEdgePlayer", "BastionOfLightPlayer")}}
COST = {"EncaseInJadePlayer": 15, "DemonFormPlayer": 65}  # Mana
QUALITY = {e: (500,) for e in ("WarmthPlayer", "EncaseInJadePlayer", "SorceryWardPlayer", "OverwhelmingPresencePlayer", "BastionOfLightPlayer")}  # permille of the first stat
COOLDOWN = {"PinnacleOfPowerPlayer": 4000, "BlessingOfLunarisPlayer": 20000, "UnboundAvatarPlayer": 12000, "SigilOfPowerPlayer": 10000, "SacredGroundPlayer": 10000,
            "DemonFormPlayer": 15000}


# {effect: the attribute percents of its gems}: a variant without attributes does not count, two different ones leave the effect out
GEMS = {"ArchmagePlayer": [(0, 0, 100)], "ArcticTombPlayer": [(25, 0, 75), (0, 0, 0)], "ChargedStaffPlayer": [(0, 50, 50)], "AttritionPlayer": [(100, 0, 0)],
        "MalicePlayer": [(0, 100, 0)], "TrinityPlayer": [(100, 0, 0), (0, 100, 0)], "VirtuousBarrierPlayer": [(0, 0, 0)], "SupportInnervatePlayer": [(100, 0, 0)]}


def tables():
    stats = sorted({s for names in NAMES.values() for s in names} | {"flag_stat", "support_stat", *hb.GAINS})
    ix = {n: i for i, n in enumerate(stats)}
    effects, sets_, per, levels, active = [], [], [], [], []
    for n, (effect, names) in enumerate(sorted(NAMES.items())):
        sets_.append({"Id": effect, "ImplicitStats": [ix["flag_stat"]], "ConstantStats": [ix[names[0]]], "ConstantStatsValues": [OWN[effect][0]]})
        effects.append({"Id": effect, "IsSupport": False, "StatSet": n, "AdditionalStatSets": [], "ActiveSkill": n, "CastTime": 1000, "CostTypes": [0] if effect in COST else []})
        active.append({"Id": effect, "DisplayedName": effect[:-6], "Description": DEMON if effect == "DemonFormPlayer" else PLATING, "ActiveSkillTypes": [0]})
        per.append({"StatSet": n, "GemLevel": 20, "AdditionalStats": [ix[s] for s in names[1:2]], "AdditionalStatsValues": list(OWN[effect][1:2]),
                    "FloatStats": [ix[s] for s in names[2:]], "BaseResolvedValues": list(OWN[effect][2:])})
        levels.append({"GrantedEffect": n, "Level": 20, "Cooldown": COOLDOWN.get(effect, 0), "StoredUses": 1,
                       "CostAmounts": [COST[effect]] if effect in COST else []})
    for sid in (*cat.SUPPORTS, "SupportOfIgnitionPlayer"):
        stat = "support_stat" if sid in cat.SUPPORTS else "gain_archon_elemental_when_you_ignite_enemy_chance_%"
        effects.append({"Id": sid, "IsSupport": True, "AllowedActiveSkillTypes": [], "ExcludedActiveSkillTypes": [], "StatSet": len(sets_), "AdditionalStatSets": [], "ActiveSkill": None, "CastTime": 0, "CostTypes": []})
        sets_.append({"Id": sid, "ImplicitStats": [], "ConstantStats": [ix[stat]], "ConstantStatsValues": [7]})
        per.append({"StatSet": len(sets_) - 1, "GemLevel": 1, "AdditionalStats": [], "AdditionalStatsValues": [], "FloatStats": [], "BaseResolvedValues": []})
    owner = {e["Id"]: i for i, e in enumerate(effects)}
    return {"CostTypes": [{"Id": "Mana"}],
            "GrantedEffectQualityStats": [{"GrantedEffect": owner[e], "Stats": [ix[NAMES[e][0]]], "StatsValuesPermille": list(v)} for e, v in QUALITY.items()],
            "Stats": [{"Id": s} for s in stats], "ActiveSkillType": [{"Id": "Buff"}], "GrantedEffects": effects, "GrantedEffectStatSets": sets_,
            "GrantedEffectStatSetsPerLevel": per, "GrantedEffectsPerLevel": levels, "ActiveSkills": active,
            "BuffDefinitions": [{"Id": b, "BuffCategory": 1} for b in cat.BUFFS],
            "GemEffects": [{"GrantedEffect": next(i for i, e in enumerate(effects) if e["Id"] == n)} for n in GEMS],
            "SkillGems": [{"GemEffects": [n], **dict(zip(cat.ATTRIBUTES, p))} for n, rows in enumerate(GEMS.values()) for p in rows]}


CHARGES = {"power": 3, "frenzy": 3, "endurance": 3}


def snapshot():
    snap = cat.build(tables(), POPUPS, CHARGES)
    for effect, kinds in KINDS.items():
        snap["skills"][effect]["types"] = kinds
    for sid, (magnitude, duration, *_) in hb.SUPPORT_RULES.items():
        own = {duration: 5000, **{s: 25 for s in ((magnitude,) if isinstance(magnitude, str) else magnitude)}}
        snap["supports"][sid]["levels"] = {"1": {**own, **({hb.VS_UNIQUE: 50} if "IceBite" in sid else {})}}
    snap["supports"][hb.SURGE]["levels"] = {"1": {hb.SURGE_SHARE: 40, hb.SURGE_DURATION: 8000}}
    return snap


# ---------------------------------------------------------------- the snapshot

def test_the_snapshot_reads_the_archons_the_rules_and_the_skills():
    snap = cat.build(tables(), POPUPS, CHARGES)
    assert snap["archon"]["duration_ms"] == 10000 and snap["archon"]["recovery_ms"] == 20000
    assert snap["archon"]["kinds"]["flame"] == {"percent": 25, "type": "fire", "convert_percent": 100}
    assert snap["archon"]["kinds"]["undeath"] == {"percent": 25, "type": "minion", "convert_percent": 0}
    assert snap["rules"]["power"]["unique"] == 20 and snap["rules"]["glory_interval_ms"] == 500 and snap["rules"]["high_mana_percent"] == 65
    trinity = snap["skills"]["TrinityPlayer"]["levels"]["20"]["stats"]
    assert [trinity[s] for s in hb.SKILL_READ["TrinityPlayer"]] == list(OWN["TrinityPlayer"])
    assert snap["skills"]["PinnacleOfPowerPlayer"]["levels"]["20"]["cooldown_ms"] == 4000
    assert snap["skills"]["DemonFormPlayer"]["levels"]["20"]["cost"] == {"Mana": 65} and snap["skills"]["TrinityPlayer"]["levels"]["20"]["cost"] == {}
    assert snap["skills"]["WarmthPlayer"]["quality"] == [[NAMES["WarmthPlayer"][0], 500]] and snap["skills"]["TrinityPlayer"]["quality"] == []
    assert snap["gems"] == {"ArchmagePlayer": [0, 0, 100], "ArcticTombPlayer": [25, 0, 75], "AttritionPlayer": [100, 0, 0], "ChargedStaffPlayer": [0, 50, 50],
                            "MalicePlayer": [0, 100, 0], "VirtuousBarrierPlayer": [0, 0, 0]}
    assert snap["sigil_supports"]["SupportInnervatePlayer"] == {"allowed": [], "excluded": [], "levels": {"1": {"support_stat": 7}}}
    assert "SupportOfIgnitionPlayer" in snap["supports"]  # by its stat, whatever its name
    assert cat.load(snap, content_hash(snap)) is snap
    with pytest.raises(ValueError):
        cat.load({**snap, "charges": {}}, content_hash(snap))


@pytest.mark.parametrize("name", cat.POPUPS)
def test_a_changed_keyword_text_refuses_the_snapshot(name):
    with pytest.raises(ValueError, match=name):
        cat.build(tables(), {**POPUPS, name: "something else"}, CHARGES)


# ---------------------------------------------------------------- the rules

def rows(*pairs):
    return [("t", s, v) for s, v in pairs]


def test_expiry_speed_has_a_floor_and_asks_the_category():
    assert hb.expiry_speed(rows((hb.EXPIRE_CATEGORY, -20))) == F(4, 5)
    assert hb.expiry_speed(rows((hb.EXPIRE_CATEGORY, -20)), category=2) == 1
    assert hb.expiry_speed(rows((hb.EXPIRE_CATEGORY, -90))) == F(1, 4)
    assert hb.expiry_speed(rows((hb.EXPIRE_DELAY, 50))) == 1 and hb.expiry_speed(rows((hb.EXPIRE_DELAY, 50)), delay=True) == F(3, 2)


def test_the_archon_cycle():
    snap = snapshot()
    plain = hb.archon_cycle(snap, [], "flame")
    assert plain == {"duration_s": 10, "recovery_s": 20, "wait_s": 0, "uptime": F(1, 3)}
    longer = hb.archon_cycle(snap, rows((hb.ARCHON_DURATION, 50), (hb.EXPIRE_DELAY, 100)), "flame")
    assert (longer["duration_s"], longer["recovery_s"], longer["uptime"]) == (15, 10, F(3, 5))
    assert hb.archon_cycle(snap, rows((hb.ARCHON_NO_RECOVERY, 1)), "flame")["uptime"] == 1
    assert hb.archon_cycle(snap, [], "flame", [hb.Event(F(1, 2), F(1, 5))])["uptime"] == F(10, 40)  # ten seconds of waiting
    assert hb.archon_cycle(snap, [], "flame", [hb.Event(period_s=F(20))])["uptime"] == F(10, 50)  # the whole period after the recovery
    assert hb.archon_cycle(snap, [], "chayula", gather_s=F(40))["uptime"] == F(1, 5)  # Glory is gathered during the recovery
    # edges: no duration, no event
    assert hb.archon_cycle(snap, rows((hb.ARCHON_DURATION, -100)), "flame")["uptime"] == 0
    assert hb.archon_cycle(snap, [], "flame", [hb.Event(F(0), F(1))])["uptime"] == 0


def test_one_more_archon_source_never_waits_longer():
    sources = [hb.Event(period_s=F(6)), hb.Event(period_s=F(40)), hb.Event(F(1, 4), F(2)), hb.Event(F(1), F(1, 10)), hb.Event(F(0), F(1))]
    waits = {}
    for n in range(1, 2 ** len(sources)):
        got = hb.archon_wait([e for i, e in enumerate(sources) if n >> i & 1])
        waits[n] = math.inf if got is None else got
    assert waits[1] == 6 and waits[4] == 2 and waits[16] == math.inf
    for n in waits:
        for i in range(len(sources)):
            if not n >> i & 1:
                assert waits[n | 1 << i] <= waits[n]
    rng, total, runs = random.Random(11), 0, 60000
    for _ in range(runs):
        total += min(6, rng.expovariate(0.5))
    assert float(waits[5]) == pytest.approx(total / runs, abs=0.03)


def test_the_archon_effect_adds_increases_and_multiplies_the_final_one():
    assert hb.archon_effect(rows((hb.ARCHON_EFFECT, 20), (hb.ARCHON_EFFECT, 30), (hb.ARCHON_EFFECT_MORE, 50))) == F(9, 4)
    assert hb.archon_effect(rows((hb.ARCHON_EFFECT, -150))) == 0


def test_buff_duration_uses_the_shared_rule_without_the_curse_stats():
    raw = rows(("skill_effect_duration_+%", 20), ("buff_duration_+%", 30), ("base_curse_duration_+%", 100))
    assert hb.duration_s(10000, raw) == 15
    assert hb.duration_s(10000, raw, buff_increases=False) == 12
    assert hb.duration_s(10000, raw + rows((hb.EXPIRE_CATEGORY, -50))) == 30
    assert hb.duration_s(0, raw) == 0 and hb.duration_s(10000, rows(("buff_duration_+%", -300))) == 0


def test_event_uptime():
    assert hb.event_uptime(F(5), hb.Event(period_s=F(20))) == F(1, 4) and hb.event_uptime(F(50), hb.Event(period_s=F(20))) == 1
    assert float(hb.event_uptime(F(5), hb.Event(F(1, 5), F(2)))) == pytest.approx(1 - 0.8 ** 10)
    assert hb.event_uptime(F(0), hb.Event(F(1), F(2))) == 0 and hb.event_uptime(F(5), None) == 0
    assert hb.event_uptime(F(5), hb.Event(F(1), F(1, 10))) == F(1, 2)


def test_stages_are_the_simulated_mean_at_a_hit():
    rng, held, n, rate, every = random.Random(3), 0, 40000, 0.6, 1.12
    for _ in range(n):
        held += min(3, int(rng.expovariate(rate) / every))
    assert float(hb.stage_mean(3, 1120, rate)) == pytest.approx(held / n, abs=0.02)
    assert hb.stage_mean(3, 1120, 0) == 3
    with pytest.raises(ValueError):
        hb.stage_mean(3, 0, 1)


def test_affinity_matches_a_simulation_of_the_hits():
    ranges = (("fire", 10, 30), ("cold", 5, 40), ("physical", 100, 200))
    p = hb.highest_type(ranges)
    rng, wins, n = random.Random(5), 0, 60000
    for _ in range(n):
        wins += rng.uniform(10, 30) > rng.uniform(5, 40)
    assert p["fire"] == pytest.approx(wins / n, abs=0.01) and sum(p.values()) == pytest.approx(1)
    steps, means = hb.trinity_steps(ranges, 3, 13, 3, 8000, 10, 100)
    count, seen = {"fire": 0, "cold": 0}, {"fire": 0, "cold": 0}
    acc, rng = 0, random.Random(7)
    for i in range(80000):
        acc += sum(count.values()) // 30
        for t in seen:
            seen[t] += count[t]
        top = "fire" if rng.random() < p["fire"] else "cold"
        for t in count:
            count[t] = min(100, count[t] + 13) if t == top else max(0, count[t] - 3)
    for t in seen:
        assert float(means[t]) == pytest.approx(seen[t] / 80000, abs=1.0)
    assert float(steps) == pytest.approx(acc / 80000, abs=0.15)  # the counts are taken as independent (model choice 4)


def test_affinity_of_one_type_is_full_and_decays_when_the_hits_are_rare():
    one = (("lightning", 1, 9),)
    assert hb.trinity_steps(one, 2, 13, 3, 8000, 10, 100)[0] == 3
    assert hb.trinity_steps(one, F(1, 20), 13, 3, 8000, 10, 100)[0] == 0  # twelve seconds of loss between the hits
    assert hb.trinity_steps((("physical", 1, 9),), 2, 13, 3, 8000, 10, 100)[0] == 0 and hb.trinity_steps(one, 0, 13, 3, 8000, 10, 100)[0] == 0


def test_attrition_grows_every_two_seconds_up_to_its_maximum():
    assert hb.attrition_mean(1, 59, 10) == 2 and hb.attrition_mean(1, 59, 2) == 0
    assert hb.attrition_mean(1, 3, 10) == F(0 + 1 + 2 + 3 + 3, 5)
    assert hb.attrition_mean(1, 59, 0) == 0


def test_bracket_keeps_the_mean():
    for mean in (F(0), F(7, 3), F(5), F(1, 9)):
        assert sum(p * v for p, v in hb.bracket(mean)) == mean


@pytest.mark.parametrize("mods", [(), (("SkillPhysicalDamageConvertToCold", 60),), (("SkillFireDamageConvertToChaos", 40),),
                                  (("SkillFireDamageConvertToCold", 50), ("SkillPhysicalDamageConvertToFire", 30))])
def test_an_archon_moves_all_elemental_damage_to_its_element(mods):
    base = {"physical": (100, 100), "fire": (50, 50), "cold": (20, 20), "chaos": (10, 10)}
    before = conversion.apply(base, list(mods))
    after = conversion.apply(base, list(mods) + list(hb.conversion_to(mods, "cold")))
    elemental = sum(before.get(t, (0, 0))[0] for t in ("fire", "cold", "lightning"))
    assert after["cold"][0] == elemental and "fire" not in after and "lightning" not in after
    assert after.get("physical") == before.get("physical") and after.get("chaos") == before.get("chaos")


# ---------------------------------------------------------------- score_held_buffs

def with_skills():
    snap = copy.deepcopy(tsb.SNAP)
    for effect in hb.SKILL_READ:
        snap["skills"][effect] = {"name": effect, "types": ["Buff"], "buffs": [], "csd": "none",
                                  "sets": [{"set": 0, "id": effect, "implicit": [], "constants": {}, "levels": {"20": {}}}]}
    return snap


def attack_scorer():
    s = tsb.buff_scorer(with_skills())
    s.held_buffs = snapshot()
    return s


def spell_scorer():
    def conv(d):
        d["schema"] = "catalog.typed_damage/3"
        d["supports_catalog"] = "v2"
        d["crit"] = [{"effect_id": "fire", "level": 1, "part": 1, "attack_raw": 0, "spell_raw": 0, "crit_raw": 700}]
        d["levels"][0]["spell"] = {"fire": [10, 30], "physical": [10, 30]}
    args = sets(mut=conv)
    pas, gears = passive_snapshot(*NODES), gear2()
    engine = DamageReplay(*args, passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)), conversions=conversions2(),
                          class_base=class_with(tcs.camp.SNAPSHOT))
    s = cs.ClientScorer(engine, args[0], None, {"damage": "t"}, cs.THRESHOLD, buffs=with_skills())
    s.held_buffs = snapshot()
    return s


def spell(*effects, **kw):
    return cs.Build(**{**dict(class_name="Witch", level=50, skill="fire", skill_level=1, rewards=None,
                              buffs=tuple(B.BuffSkill(e, 20) for e in effects)), **kw})


def attack(*effects, **kw):
    return build(buffs=tuple(B.BuffSkill(e, 20) for e in effects), **kw)


def held(s, b, scenario=None, enemy=None):
    got = s.score_held_buffs(b, enemy or bare(), scenario)
    assert got.status == "scored", got.reasons
    return got


def test_default_scoring_is_unchanged_and_the_method_needs_the_snapshot():
    s = tcs.scorer()
    plain = s.score(build(), bare()).as_dict()
    s.held_buffs = snapshot()
    assert s.score(build(), bare()).as_dict() == plain
    with pytest.raises(ValueError, match="held buffs snapshot"):
        tcs.scorer().score_held_buffs(build(), bare())


def test_without_a_held_buff_the_score_is_the_community_one():
    got = held(spell_scorer(), spell())
    assert got.dps == got.community.dps and got.rule.endswith("+held-buffs") and got.using_share == 0 and not got.buffs
    assert got.survival == got.community.survival and got.as_dict()["community_digest"] == got.community.digest


def test_an_archon_is_mixed_by_its_uptime_and_an_attack_loses_it():
    s = spell_scorer()
    got = held(s, spell(), hb.Scenario(archon="elemental"))
    base = got.community.dps  # half fire, half physical: 25% more fire and no physical is less, so it is left out
    assert got.dps == base and got.buffs[-1]["left_out"] == "it lowers the damage per second"
    strong = rows((hb.ARCHON_EFFECT, 700))  # 25 x 8 = 200% more
    got = held(s, spell(), hb.Scenario(archon="elemental", stats=tuple(strong)))
    assert got.dps == base * F(2, 3) + base / 2 * 3 * F(1, 3)
    assert got.buffs[0]["percent"] == 200 and strong[0] in got.consumed
    flame = held(s, spell(), hb.Scenario(archon="flame", stats=tuple(strong)))
    assert flame.dps == got.dps  # nothing to convert
    lost = held(attack_scorer(), attack(), hb.Scenario(archon="flame", stats=tuple(strong)))
    assert lost.dps == lost.community.dps


@pytest.mark.parametrize("stat", [hb.ARCHON_DURATION, hb.ARCHON_EFFECT, hb.ARCHON_EFFECT_MORE, hb.EXPIRE_DELAY, hb.ARCHON_NO_RECOVERY, hb.ARCHON_CRIT])
def test_more_of_an_archon_stat_never_lowers_the_score(stat):
    s, strong = spell_scorer(), rows((hb.ARCHON_EFFECT, 700))
    values = [held(s, spell(), hb.Scenario(archon="elemental", stats=tuple(strong + (rows((stat, n)) if n else [])))).dps for n in (0, 1, 30, 100, 400)]
    assert values == sorted(values) and values[-1] > values[0]


def test_archon_resistance_reaches_the_defences_at_its_uptime():
    s = spell_scorer()
    stats = tuple(rows((hb.ARCHON_RESIST, 30), (hb.ARCHON_EFFECT, 700)))
    got = held(s, spell(), hb.Scenario(archon="elemental", stats=stats))
    before = dict(got.community.survival["resistances"])
    after = dict(got.survival["resistances"])
    assert {t: after[t] - before[t] for t in ("fire", "cold", "lightning")} == dict.fromkeys(("fire", "cold", "lightning"), 80)  # 30 x 8 x 1/3


def test_a_declared_archon_condition_is_refused():
    """It would apply the granted crit and resistance at full strength next to their expected value."""
    s = spell_scorer()
    for words in ("for Archon Buffs", "FOR archon  buffs"):
        got = s.score_held_buffs(spell(conditions=frozenset({words})), bare(), hb.Scenario(archon="elemental"))
        assert got.status == "refused" and "Archon condition" in got.reasons[0]


def test_time_of_need_can_turn_a_death_into_survival():
    s, seen = attack_scorer(), set()
    preset = tcs.enemy_presets.natural(tcs.monster_stats.load(*tcs.monsters()), tcs.cc.RULES, 50)
    for n in range(1, 41):
        enemy = cs.profile(preset, {"physical": 1}, F(n, 40), crit_chance=0, hit_rate=1)
        got = held(s, attack("TimeOfNeedPlayer"), enemy=enemy)
        seen.add((got.community.survival["survives"], got.survival["survives"]))
    assert (False, True) in seen and (True, False) not in seen


def test_the_archon_of_undeath_raises_the_declared_minion_damage():
    s = spell_scorer()
    got = held(s, spell(), hb.Scenario(archon="undeath", minion_dps=300))
    assert got.minion_dps == 300 * (1 + F(25, 300)) and got.dps == got.community.dps


def test_natures_archon_raises_plant_skills_only():
    s = spell_scorer()
    assert held(s, spell(), hb.Scenario(archon="nature")).dps == held(s, spell()).dps


def test_mana_spent_gives_elemental_archon_and_declared_events_give_the_rest():
    s = spell_scorer()
    base = tuple(rows((hb.ARCHON_EFFECT, 700), ("gain_archon_elemental_after_spending_100%_of_your_maximum_mana", 1)))
    got = held(s, spell(), hb.Scenario(stats=base))
    axis = got.buffs[0]
    probe = {}
    s._score(spell(), bare(), probe)
    cost_per_s = probe["bound"].amount * probe["rate"]
    assert cost_per_s and axis["wait_s"] == F(probe["totals"]["Mana"]) / cost_per_s
    recharge = tuple(rows((hb.ARCHON_EFFECT, 700), ("gain_archon_elemental_when_energy_shield_recharge_starts", 1)))
    none = held(s, spell(), hb.Scenario(stats=recharge))
    assert none.dps == none.community.dps and "declare" in none.buffs[0]["left_out"]
    assert held(s, spell(), hb.Scenario(stats=recharge, events=(("recharge", F(1, 10)),))).buffs[0]["wait_s"] == 10
    ignite = held(s, spell(), hb.Scenario(stats=tuple(rows((hb.ARCHON_EFFECT, 700))), supports=(("SupportOfIgnitionPlayer", 1),), events=(("ignite", 1),)))
    assert ignite.buffs[0]["wait_s"] == F(100, 7)  # a chance of 7%


def test_every_combination_of_archon_sources_scores_at_least_its_parts():
    s, strong = spell_scorer(), rows((hb.ARCHON_EFFECT, 700))
    stats = [("gain_archon_elemental_after_spending_100%_of_your_maximum_mana", 1), ("gain_archon_elemental_when_energy_shield_recharge_starts", 1)]
    dps = {}
    for n in range(8):
        for rate in (F(1, 100), F(1, 10), 2):
            dps[n, rate] = held(s, spell(), hb.Scenario(
                stats=tuple(strong + rows(*(x for i, x in enumerate(stats) if n >> i & 1))), events=(("recharge", rate), ("ignite", rate)),
                supports=(("SupportOfIgnitionPlayer", 1),) if n & 4 else ())).dps
    for n, rate in dps:
        assert all(dps[n | 1 << i, rate] >= dps[n, rate] for i in range(3))
    # a declared Elemental Archon with a slow source is one more source too
    slow = held(s, spell(), hb.Scenario(archon="elemental", stats=tuple(strong + rows(stats[0])), events=(("archon", F(1, 1000)),)))
    assert slow.dps >= dps[1, 2]


def test_trinity_conflux_pinnacle_and_unbound_scale_the_elemental_part():
    s = spell_scorer()
    base = held(s, spell()).dps
    trinity = held(s, spell("TrinityPlayer"))
    assert trinity.buffs[0]["mean_steps"] == 3 and trinity.dps == base / 2 * (1 + F(118, 100))
    conflux = held(s, spell("ElementalConfluxPlayer"))
    assert conflux.dps == base / 2 * (1 + 1 + F(59, 300))
    pinnacle = held(s, spell("PinnacleOfPowerPlayer"))
    assert pinnacle.buffs[0]["uptime"] == 1 and pinnacle.dps == base / 2 * (1 + F(145, 100))  # three charges, 12 s over a cooldown of 4 s
    slow = held(s, spell("PinnacleOfPowerPlayer"), hb.Scenario(charge_rates=(("power", F(1, 8)),)))
    assert slow.buffs[0]["uptime"] == F(12, 24)
    never = held(s, spell("PinnacleOfPowerPlayer"), hb.Scenario(charges=(("power", 0),)))
    assert never.dps == base
    unbound = held(s, spell("UnboundAvatarPlayer"), hb.Scenario(events=(("ignite", 10), ("shock", 0), ("chill", 0), ("freeze", 0), ("electrocute", 0))))
    assert unbound.buffs[0]["ready_s"] == F(199, 10) and unbound.dps == base * (1 + F(1, 4) * F(99, 199))


def test_pinnacle_of_power_needs_maximum_charges_and_more_than_the_maximum_is_refused():
    s = spell_scorer()
    for n in (0, 1, 2):
        got = held(s, spell("PinnacleOfPowerPlayer"), hb.Scenario(charges=(("power", n),)))
        assert got.dps == got.community.dps and "maximum Power Charges" in got.buffs[0]["left_out"]
    assert held(s, spell("PinnacleOfPowerPlayer"), hb.Scenario(charges=(("power", 3),))).dps == held(s, spell("PinnacleOfPowerPlayer")).dps
    got = s.score_held_buffs(spell(), bare(), hb.Scenario(charges=(("power", 4),)))
    assert got.status == "refused" and "at most 3" in got.reasons[0]


def test_archmage_and_the_pact_gain_damage_for_mana_and_cost_mana():
    s = spell_scorer()
    base = held(s, spell())
    probe = {}
    s._score(spell(), bare(), probe)
    mana = probe["totals"]["Mana"]
    got = held(s, spell("ArchmagePlayer"))
    assert got.buffs[0]["gain_percent"] == 4 * (mana // 100) and got.dps == base.dps * (1 + F(4 * (mana // 100), 100))
    assert got.mana["extra_base_cost"] == math.floor(mana * 0.061 + 0.5) and got.mana["cost_per_use"] > probe["bound"].amount
    pact = held(s, spell("PyromanticPactPlayer"))
    assert pact.buffs[0]["gain_percent"] == 2 * got.buffs[0]["gain_percent"]
    low = held(s, spell("PyromanticPactPlayer"), hb.Scenario(mana_percent=50))
    assert low.buffs[0]["gain_percent"] == 4 * (mana // 2 // 100) and low.mana["extra_base_cost"] == got.mana["extra_base_cost"]
    assert held(attack_scorer(), attack("ArchmagePlayer")).buffs[0]["left_out"]


def test_blessing_of_lunaris_costs_its_use_time():
    s = spell_scorer()
    base = held(s, spell()).dps
    got = held(s, spell("BlessingOfLunarisPlayer"))
    assert got.buffs[0]["uptime"] == F(1, 2) and got.using_share == F(1, 20)
    assert got.dps == base * (1 + F(53, 200)) * F(19, 20)
    out = held(attack_scorer(), attack("BlessingOfLunarisPlayer"))  # it raises spells only: not used
    assert out.dps == out.community.dps and out.using_share == 0


def test_attrition_needs_a_rare_or_unique_enemy_and_charge_regulation_its_charges():
    s = attack_scorer()
    base = held(s, attack())
    assert held(s, attack("AttritionPlayer")).dps == base.dps
    assert held(s, attack("AttritionPlayer", rarity="Unique")).dps == base.dps * F(102, 100)
    got = held(s, attack("ChargeRegulationPlayer"))
    assert got.dps > base.dps and got.survival["evasion"] > base.survival["evasion"]
    none = held(s, attack("ChargeRegulationPlayer"), hb.Scenario(charges=(("power", 0), ("frenzy", 0), ("endurance", 0))))
    assert none.dps == base.dps and none.survival == base.survival


def test_added_damage_buffs_need_an_attack_and_charged_staff_a_quarterstaff():
    s = attack_scorer()
    base = held(s, attack()).dps
    awe = held(s, attack("ShockAndAwePlayer"), hb.Scenario(events=(("shock", 10),)))
    assert awe.buffs[0]["ready_s"] == 15 and awe.dps > base  # 50 Glory at 5 a shock, two shocks a second count
    assert held(s, attack("ShockAndAwePlayer")).dps == base
    assert held(s, attack("ChargedStaffPlayer")).dps == base  # a bow: its use time would only cost


def test_stages_raise_evasion_and_armour_and_time_of_need_gives_life():
    s = attack_scorer()
    base = held(s, attack())
    dancer = held(s, attack("WindDancerPlayer"))
    assert dancer.survival["evasion"] == math.floor(base.survival["evasion"] * (1 + dancer.buffs[0]["more"] / 100) + 0.5)
    assert 0 < dancer.buffs[0]["more"] < 30 and dancer.dps == base.dps
    need = held(s, attack("TimeOfNeedPlayer"), hb.Scenario(stats=tuple(rows(("base_cooldown_speed_+%", 100)))))
    assert need.buffs[0]["every_s"] == F(405, 100) and float(need.buffs[0]["life_per_s"]) == pytest.approx(628 / 4.05)


def test_the_archon_of_chayula_gathers_glory_with_chaos_hits():
    s = attack_scorer()
    none = held(s, attack("ArchonOfChayulaPlayer"))
    assert none.dps == none.community.dps and "Glory" in none.buffs[0]["left_out"]
    got = held(s, attack("ArchonOfChayulaPlayer", rarity="Unique", extra_gain=(("DamageGainAsChaos", 50),)))
    assert got.buffs[0]["uptime"] == F(1, 3) and got.using_share == F(1, 30)
    assert got.dps == got.community.dps * (1 + F(20, 300)) * F(29, 30)


@pytest.mark.parametrize("sid,event", [("SupportIceBitePlayer", "freeze"), ("SupportInnervatePlayer", "shock"), ("SupportOverpoweringFuryPlayer", "heavy_stun"),
                                       ("SupportThrillOfTheKillPlayer", "cull_shocked"), ("SupportCombustionPlayer", "kill_ignited")])
def test_event_supports_raise_the_score_with_their_event(sid, event):
    s = attack_scorer()
    out = [held(s, attack(), hb.Scenario(supports=((sid, 1),), events=((event, r),))) for r in (0, F(1, 20), F(1, 10), 5)]
    assert out[0].dps == out[0].community.dps and out[0].dps < out[1].dps < out[2].dps < out[3].dps
    assert out[2].buffs[0]["uptime"] == F(1, 2) and out[3].buffs[0]["uptime"] == 1


def test_ice_bite_lasts_longer_against_a_unique_and_practical_magic_and_arcane_surge_are_for_spells():
    s = attack_scorer()
    scenario = hb.Scenario(supports=(("SupportIceBitePlayer", 1),), events=(("freeze", F(1, 10)),))
    assert held(s, attack(rarity="Unique"), scenario).buffs[0]["uptime"] == F(3, 4)
    magic = hb.Scenario(supports=(("SupportPracticalMagicPlayer", 1),), events=(("heavy_stun", F(1, 5)),))
    assert held(s, attack(), magic).dps == held(s, attack()).dps
    sp = spell_scorer()
    assert held(sp, spell(), magic).dps == held(sp, spell()).dps * F(5, 4)
    surge = held(sp, spell(), hb.Scenario(supports=((hb.SURGE, 1),)))
    assert surge.dps > surge.community.dps and 0 < surge.buffs[0]["uptime"] <= 1


def test_an_event_support_counts_the_own_hits_only_of_a_skill_it_supports():
    s = spell_scorer()
    scenario = dict(stats=tuple(rows((hb.ARCHON_EFFECT, 700))), supports=(("SupportOfIgnitionPlayer", 1), (hb.SURGE, 1), ("SupportInnervatePlayer", 1)))
    for sid in ("SupportOfIgnitionPlayer", hb.SURGE, "SupportInnervatePlayer"):
        s.held_buffs["supports"][sid]["allowed"] = ["Attack"]
    got = held(s, spell(), hb.Scenario(**scenario))
    assert got.dps == got.community.dps and sum("cannot support" in str(b.get("left_out")) for b in got.buffs) == 3
    got = held(s, spell(), hb.Scenario(**scenario, events=(("ignite", 1), ("shock", 1))))  # another skill of the player makes them
    assert got.dps > got.community.dps and sum("cannot support" in str(b.get("left_out")) for b in got.buffs) == 1


def test_refusals():
    s = spell_scorer()
    for b, scenario, why in ((spell(buffs=(B.BuffSkill("TrinityPlayer", 20, uptime=0.5),)), None, "derives"),
                             (spell(), hb.Scenario(supports=(("Nope", 1),)), "not an event support"),
                             (spell(), hb.Scenario(supports=(("SupportIceBitePlayer", 1), ("SupportIceBitePlayer", 2))), "twice"),
                             (spell(), hb.Scenario(supports=(("SupportIceBitePlayer", 1),) * 2), "twice"),
                             (spell(), hb.Scenario(supports=(("SupportIceBitePlayer", 1), ("SupportIceBitePlayerTwo", 1))), "twice"),
                             (spell(), hb.Scenario(supports=(("SupportIceBitePlayer", 9),)), "level 9")):
        got = s.score_held_buffs(b, bare(), scenario)
        assert got.status == "refused" and why in got.reasons[0] and got.dps is None
    for bad in (dict(archon="chayula"), dict(archon="x"), dict(events=(("shock", -1),)), dict(events=(("x", 1),)), dict(charges=(("power", 1.5),)),
                dict(mana_percent=101), dict(minion_dps=-1), dict(events=(("shock", 1), ("shock", 2))), dict(skill_gems=("x", "x"))):
        with pytest.raises(ValueError):
            hb.Scenario(**bad)
    with pytest.raises(TypeError):
        s.score_held_buffs(spell(), bare(), "x")


def test_the_result_does_not_depend_on_the_order_of_the_buffs():
    s = spell_scorer()
    names = ("TrinityPlayer", "ArchmagePlayer", "PinnacleOfPowerPlayer")
    assert held(s, spell(*names)).dps == held(s, spell(*reversed(names))).dps


def test_the_hit_model_still_refuses_a_multiplier_of_minus_100():
    with pytest.raises(ValueError, match="invalid more multiplier"):
        hit_supports.scale({"fire": (10, 20)}, set(), (), {}, more=((-100, ("fire",)),))


def test_claims_are_read_by_the_model():
    assert set(hb.skill_claims()) == {*cat.SKILLS, "WitheringPresencePlayer", "UniqueWitheringPresencePlayer"}
    part = hb.support_claims()
    assert set(part) == {*cat.SUPPORTS, "SupportArbitersIgnitionPlayer"} and not set(hb.claims()) & set(hb.partial_claims())
