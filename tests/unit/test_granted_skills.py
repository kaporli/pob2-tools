"""Skills another skill of the build releases (#329): the projection, the rules and the scored build.
Synthetic snapshots only; the client run is in docs/evidence/TRIGGERED/README.md."""
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402
from test_event_triggers import with_ailments  # noqa: E402
from test_triggered_skills import effect, part, snapshot  # noqa: E402

from pob2opt.catalog import granted_effects as ge  # noqa: E402
from pob2opt.combat import event_rules, granted_rules as gr, incoming, timed_replay, triggered as trd, triggered_claims as claims, uptime as up, warcries  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.evaluation import client_score as cs, triggered_score as ts  # noqa: E402

USES = F(2)  # of the synthetic source, every one of which hits


def scorer(name, source="fire", tags=("Hit", "Triggered"), types=()):
    """The synthetic scorer with a copy of its only skill for the released skill, of the client types `tags`, and one for its source."""
    s = tcs.scorer()
    for obj in (s.replay, s.replay._timed):
        for key, value in list(vars(obj).items()):
            if not hasattr(value, "keys"):
                continue
            new = dict(value)
            for k, v in value.items():
                if k == "fire":
                    new[source] = v
                    new[name] = frozenset(tags) if isinstance(v, frozenset) else (False, frozenset(tags))
                elif isinstance(k, tuple) and k and k[0] == "fire":
                    new[(source, *k[1:])] = new[(name, *k[1:])] = v
            if len(new) != len(value):
                setattr(obj, key, new)
    s._drain = {**s._drain, (name, 1): False, (source, 1): s._drain["fire", 1]}
    real = s.replay.skill_tags
    s.replay.skill_tags = lambda k: real(k) | set(types) if k == source else real(k)  # what the source counts as, not how it is used
    return s


ATTACK, RELEASED = ("Attack", "Hit", "Triggered"), ("Hit", "Triggered")  # hits with the synthetic weapon; carries its own damage


def scored(name, entry, owner=None, *, types=(), source="fire", events=(), amounts=(), states=(), rarity="rare", enemy=None, stats=(), ailments=False, sc=None, **spec):
    """The `TriggeredScore` of one skill, whose source has the client types `types` too."""
    snap = {**snapshot(**{name: entry}), "owners": {ge.OWNERS[name]: owner} if owner else {}}
    sc = sc or scorer(name, source, entry["types"], types)
    sc = with_ailments(sc) if ailments else sc
    sce = ts.TriggeredScenario(rarity, 50, assume_granted=True, amounts=dict(amounts), state_uptime=dict(states), events=up.Scenario(events=dict(events), stats=tuple(stats)))
    return ts.score_triggered(sc, snap, replace(tcs.build(), skill=source), (ts.TriggeredSkill(name, 1, **spec),), enemy or tcs.bare(), sce)


def rate(*a, **kw):
    out = scored(*a, **kw)
    assert out.status == "scored", out.reasons
    return out.skills[0].rate


# ---------------------------------------------------------------- the rules alone

def test_the_interval_is_a_whole_millisecond_after_the_frequency():
    assert gr.interval_us(750) == 750000 and gr.interval_us(750, 15) == 652000 and gr.interval_us(1, 1000) == 1000
    with pytest.raises(ValueError):
        gr.interval_us(750, -100)


def test_a_buff_is_up_for_its_duration_of_each_cooldown_and_never_more_than_always():
    assert gr.buff_share(10000, 20 * 10 ** 6) == F(1, 2) and gr.buff_share(30000, 20 * 10 ** 6) == 1 == gr.buff_share(1, 0)


def test_the_next_ignite_waits_for_the_last_one():
    assert gr.ignites(2, 1, 4) == F(1, 4 + F(1, 2)) and gr.ignites(2, F(1, 4), 4) == F(1, 6) and gr.ignites(2, 9, 4) == gr.ignites(2, 1, 4)
    assert gr.ignites(0, 1, 4) == gr.ignites(1, 0, 4) == 0


def test_creatures_are_held_to_their_limit():
    assert gr.held_at_once(F(1, 2), 12, 9) == 6 and gr.held_at_once(2, 12, 9) == 9
    assert gr.bolts(F(1, 10), 5, 3, F(5, 2)) == F(3, 10) and gr.bolts(4, 5, 3, F(5, 2)) == 2


def test_the_tomb_spends_no_more_stages_than_it_gains():
    last = 0
    for hits in (0.01, 0.1, 0.5, 1, 2, 5, 50):
        times, stages = gr.tomb(hits, 0.87, 10)
        assert times <= min(F(hits), 1 / F(0.87)) + F(1, 10 ** 6) and 1 <= stages <= 10
        assert last <= float(times * stages) < 1 / 0.87 + 1e-6
        last = float(times * stages)
    assert gr.tomb(0, 0.87, 10) == (0, 0)


# ---------------------------------------------------------------- the client projection

def _tables():
    names = ["spell_minimum_base_fire_damage", "spell_maximum_base_fire_damage", "base_chaos_damage_to_deal_per_minute"]
    level = {"FloatStats": [], "BaseResolvedValues": [], "AdditionalStats": [], "AdditionalStatsValues": []}
    empty = {"ImplicitStats": [], "ConstantStats": [], "ConstantStatsValues": [], "IgnoredStats": []}
    return {"Stats": [{"Id": n} for n in names],
            "GrantedEffects": [{"Id": "ApocalypseFirePlayer", "StatSet": 0, "AdditionalStatSets": [1, 2]}, {"Id": "TriggeredWastingHexPlayer", "StatSet": 3, "AdditionalStatSets": []},
                               {"Id": "Other", "StatSet": 0, "AdditionalStatSets": [1]}],
            "GrantedEffectStatSets": [empty, empty, {**empty, "IgnoredStats": [0, 1]}, {**empty, "ConstantStats": [2], "ConstantStatsValues": [5000]}],
            "GrantedEffectStatSetsPerLevel": [
                {**level, "StatSet": 0, "GemLevel": 1, "FloatStats": [0, 1], "BaseResolvedValues": [10, 20]}, {**level, "StatSet": 1, "GemLevel": 1, "FloatStats": [0, 1], "BaseResolvedValues": [1, 2]},
                {**level, "StatSet": 2, "GemLevel": 1, "FloatStats": [0, 1], "BaseResolvedValues": [5, 6]}, {**level, "StatSet": 3, "GemLevel": 1, "FloatStats": [2], "BaseResolvedValues": [600]}]}


def test_a_later_stat_set_adds_to_the_damage_of_the_first_unless_it_ignores_it():
    assert ge._added(_tables()) == {"ApocalypseFirePlayer": {"2": {"fire": [{"1": 11}, {"1": 22}]}}}


def test_a_stat_held_twice_counts_as_the_sum():
    assert ge._dots(_tables()) == [{"effect_id": "TriggeredWastingHexPlayer", "level": 1, "part": 1, "stats": {"base_chaos_damage_to_deal_per_minute": 5600}}]


def test_the_joined_snapshot_has_the_skills_their_owners_and_what_the_first_stat_set_lacks():
    got = {"schema": ge.SCHEMA, "effects": {"new": effect()}, "owners": {"o": effect()}, "supports": {"s": 1, "t": 2}, "secondary": {"new": {"x": {"1": 3}}},
           "added": {"new": {"2": {}}}, "dots": [{"effect_id": "d", "level": 1, "part": 1, "stats": {"a": 1}}, {"effect_id": "e", "level": 1, "part": 1, "stats": {"a": 1}}]}
    both = ge.joined(snapshot({"s": 9}, old=effect()), got)
    assert set(both["effects"]) == {"old", "new"} and both["effects"]["new"]["parts"][0]["levels"] == {"x": {"1": 3}} and both["effects"]["new"]["added"] == {"2": {}}
    assert both["supports"] == {"s": 9, "t": 2} and set(both["owners"]) == {"o"} and "added" not in both["effects"]["old"]
    with pytest.raises(ValueError, match="in both"):
        ge.joined(snapshot(new=effect()), got)
    assert ge.with_dots({"skills": {("e", 1, 1): {"a": 7}}}, got)["skills"] == {("d", 1, 1): {"a": 1}, ("e", 1, 1): {"a": 7}}


def test_every_rule_has_a_skill_and_every_owner_a_stat():
    assert set(gr.RULES) - {"TriggeredBurningRunesPlayer"} | {"TriggeredSoulbreakerPlayer"} == set(ge.NAMES)
    assert gr.UNTYPED <= set(ge.NAMES) and set(ge.OWNERS) <= set(gr.RULES) and not set(gr.RULES) & set(trd.REFUSED)


# ---------------------------------------------------------------- the scored build

APOCALYPSE = effect({gr.INTERVAL: 750}, types=("Spell", "Buff"), quality={gr.FREQUENCY: 750})


def test_apocalypse_releases_one_of_three_skills_per_interval_while_its_buff_is_up():
    out = scored("ApocalypseFirePlayer", effect(), APOCALYPSE)
    assert out.skills[0].rate == F(1000, 750) / 3 / 2 and out.skills[0].declared
    assert "apocalypse: 0.5 of the time (default, declare it with TriggeredScenario.state_uptime)" in out.skills[0].notes
    assert any("equal chance (inferred)" in n for n in out.skills[0].notes)
    assert rate("ApocalypseFirePlayer", effect(), APOCALYPSE, states={"apocalypse": 1}) == F(1000, 750) / 3
    assert rate("ApocalypseFirePlayer", effect(), APOCALYPSE, states={"apocalypse": 1}, quality=20) == F(1000, 652) / 3
    assert rate("ApocalypseFirePlayer", effect(), APOCALYPSE, states={"apocalypse": 1}, stats=((gr.FREQUENCY, 100, "x"),)) == F(1000, 375) / 3
    assert rate("ApocalypseFirePlayer", effect(), APOCALYPSE, states={"apocalypse": 0}) == 0
    assert "between 0 and 1" in scored("ApocalypseFirePlayer", effect(), APOCALYPSE, states={"apocalypse": 1.5}).reasons[0]


def test_crash_lightning_has_its_pulses_and_a_final_strike_with_the_damage_of_both_sets():
    entry = {**effect({gr.PULSES: 3}, types=RELEASED, parts=[part()]), "added": {"1": {"lightning": [{"1": 50}, {"1": 50}]}, "2": {"lightning": [{"1": 100}, {"1": 100}]}}}
    out = scored("ApocalypseLightningPlayer", entry, APOCALYPSE, states={"apocalypse": 1}).skills[0]
    first = scored("ApocalypseLightningPlayer", entry, APOCALYPSE, states={"apocalypse": 1}, part=1).skills[0]
    last = scored("ApocalypseLightningPlayer", entry, APOCALYPSE, states={"apocalypse": 1}, part=2).skills[0]
    assert out.rate == F(1000, 750) / 3 and (out.hits, first.hits, last.hits) == (4, 3, 1) and out.dps == first.dps + last.dps and 100 <= last.damage < 110
    assert "not covered yet: stat set 3" in scored("ApocalypseLightningPlayer", entry, APOCALYPSE, part=3).reasons[0]


def test_a_large_meteor_falls_every_so_many_meteors():
    owner = effect({gr.METEOR: 500, gr.LARGE: 4})
    meteor = {**effect(types=RELEASED, parts=[part()]), "added": {"2": {"fire": [{"1": 50}, {"1": 50}]}}}
    assert rate("WalkingCalamityMeteorPlayer", meteor, owner, states={"walking_calamity": 1}, types=("Bear",)) == F(1, 2)
    assert "triggered by Bear skills only" in scored("WalkingCalamityMeteorPlayer", meteor, owner).reasons[0]


LUNARIS = effect({gr.DURATION: 10000}, types=("Buff", "Cooldown"), cooldown=[20000, 1])


def test_a_moonbeam_waits_for_its_cooldown_and_the_buff_for_its_own():
    beam = effect(cooldown=[2500, 1])
    cold = {"types": ("Cold", "Spell")}
    lasts = F(10 ** 7, trd._tick(20000, 100))
    got = rate("BlessingOfLunarisBeamSpellPlayer", beam, LUNARIS, **cold)
    assert got == pytest.approx(float(1 / (F(trd._tick(2500, 100), 10 ** 6) + 1 / (USES * lasts))))
    more = rate("BlessingOfLunarisBeamSpellPlayer", beam, LUNARIS, stats=(("skill_effect_duration_+%", 50, "x"),), **cold)
    assert got < more < rate("BlessingOfLunarisBeamSpellPlayer", beam, LUNARIS, states={"blessing_of_lunaris": 1}, **cold) < F(2, 5)
    assert "triggered by Cold Spell skills only" in scored("BlessingOfLunarisBeamSpellPlayer", beam, LUNARIS).reasons[0]


def test_rage_makes_the_wolf_buff_longer():
    owner, wolf = effect({gr.DURATION: 5000, gr.PER_RAGE: 200}, cooldown=[20000, 1]), {"types": ("Melee", "Wolf")}
    short, long = (rate("WolfLunarBlessingBeamAttackPlayer", effect(), owner, amounts=a, **wolf) for a in ({}, {"rage": 25}))
    tick = F(trd._tick(20000, 100), 10 ** 6)
    assert (short, long) == (USES * 5 / tick, USES * 10 / tick)


def test_a_release_needs_its_own_source():
    pillar = effect()
    assert "released by EarthrendPlayer or BladePlungePlayer only" in scored("TriggeredBladePillarPlayer", pillar).reasons[0]
    assert rate("TriggeredBladePillarPlayer", pillar, source="EarthrendPlayer") == USES
    assert "released by RainOfSteelPlayer only" in scored("TriggeredBladePillarPlayerHighLimit", pillar).reasons[0]
    for name, own in (("ChargedStaffShockwavePlayer", "ChargedStaffPlayer"), ("SlicingWindsShockwavePlayer", "SlicingWindsPlayer"), ("StaggeringPalmProjectilePlayer", "StaggeringPalmPlayer")):
        assert f"not released by {own} itself" in scored(name, pillar, source=own).reasons[0] and rate(name, pillar) == USES / 2
    assert "no gem level 3" in _level(3) and not _level(1)


def _level(n):
    snap = snapshot(TriggeredFrostflamePlayer=effect())
    sce = ts.TriggeredScenario("rare", 50, assume_granted=True, state_uptime={"ignited": 1})
    return "; ".join(ts.score_triggered(scorer("TriggeredFrostflamePlayer", tags=ATTACK), snap, tcs.build(), (ts.TriggeredSkill("TriggeredFrostflamePlayer", n),), tcs.bare(), sce).reasons)


def test_fragments_never_fire_more_often_than_the_shard_is_cast():
    def got(n):
        return rate("ShardOfWinterFragmentsPlayer", effect(), source="ShardOfWinterPlayer", events={"cold_infusion_consumed": n})
    assert got(0.5) == F(1, 2) and got(50) == USES
    assert "'cold_infusion_consumed' is not known: declare it" in scored("ShardOfWinterFragmentsPlayer", effect(), source="ShardOfWinterPlayer").reasons[0]


def test_every_third_strike_sends_each_shade():
    one = scored("ShadowAssaultShadeStabPlayer", effect(), source="ShadowAssaultPlayer").skills[0]
    assert one.rate == USES / 3 and one.declared and any(n.startswith("shades: 1 (default") for n in one.notes)
    assert rate("ShadowAssaultShadeStabPlayer", effect(), source="ShadowAssaultPlayer", amounts={"shades": 3}) == USES


def test_shades_are_held_to_their_limit():
    def got(n, *stats, items=()):
        sc = scorer("ShadowAssaultShadeStabPlayer", "ShadowAssaultPlayer", ATTACK)
        snap = snapshot(ShadowAssaultShadeStabPlayer=effect())
        sce = ts.TriggeredScenario("rare", 50, assume_granted=True, amounts={"shades": n}, events=up.Scenario(stats=stats))
        return ts.score_triggered(sc, snap, replace(tcs.build(), skill="ShadowAssaultPlayer", items=tcs.build().items + items), (ts.TriggeredSkill("ShadowAssaultShadeStabPlayer", 1),), tcs.bare(), sce).skills[0]
    assert got(1000).rate == got(3).rate == USES and "shades: at most 3, 1000 are declared" in got(1000).notes
    assert got(1000, ("base_number_of_shades_limit_+", 2, "x")).rate == USES * 5 / 3
    assert got(1000, ("shade_limit_doubled_while_no_helmet", 1, "x")).rate == USES * 2


def test_the_limits_count_what_the_client_adds():
    assert gr.shade_limit({}, (), False) == 3 and gr.shade_limit({"base_limit_+": 1, "base_number_of_shades_limit_+": 2}, (), True) == 6
    bare = {"shade_limit_doubled_while_no_helmet": 1}
    assert gr.shade_limit(bare, (), True) == 3 and gr.shade_limit(bare, (), False) == 6 == gr.shade_limit({"skill_has_double_limit": 1}, (), True)
    assert gr.shade_limit({"base_number_of_shades_limit_+": -9}, (), True) == 0
    both = {"fire_skill_limit_+": 1, "elemental_skill_limit_+": 1, "cold_skill_limit_+": 50, "temporary_minion_limit_+": 2}
    assert gr.creature_limit(9, both, ("Fire",)) == 13 and gr.creature_limit(9, both, ()) == 11
    assert gr.creature_limit(9, {"skill_has_double_limit": 1, "temporary_minion_limit_+": 1}, ()) == 20
    assert gr.creature_limit(9, {"temporary_minion_limit_+%_final_from_archon_of_undeath": 50}, ()) == 13  # 13.5, toward zero
    assert gr.creature_limit(0, both, ("Fire",)) == 0 == gr.creature_limit(9, {"you_cannot_have_non_golem_minions": 1}, ())
    spirits, owner = {**effect(), "cast_ms": 1000}, effect({gr.DURATION: 90000, gr.SOLERAI: 9}, types=("Fire",))
    fire = {"types": ("Fire", "Spell")}
    assert rate("SpiritsOfSoleraiSpell", spirits, owner, stats=(("fire_skill_limit_+", 1, "x"), ("temporary_minion_limit_+", 1, "x")), **fire) == 11
    assert "cannot have these creatures" in scored("SpiritsOfSoleraiSpell", spirits, owner, stats=(("you_cannot_have_non_spectre_minions", 1, "x"),), **fire).reasons[0]
    bolt = {**effect(), "cast_ms": 2500}
    assert rate("LivingLightningZapSpell", bolt, effect({gr.BOLTS: 5, gr.ATTACKS: 30}, cooldown=[200, 5]), types=("Lightning",), stats=(("temporary_minion_limit_+", 5, "x"),)) == 4


def test_what_a_rule_leaves_out_or_assumes_is_in_the_score():
    apparition = effect({gr.PER_POWER: 5, "secondary_minimum_base_physical_damage": 100, "secondary_maximum_base_physical_damage": 100}, types=RELEASED)
    notes = scored("HarbingerOfMadnessPlayer", apparition, types=("Melee",)).skills[0].notes
    assert [n for n in notes if n.startswith("not covered yet: ")] == ["not covered yet: " + g for g in gr.RULES["HarbingerOfMadnessPlayer"].gaps]
    ngamahu = scored("SpiritOfNgamahuSpell", {**effect(), "cast_ms": 1000}, effect({gr.DURATION: 12000}), types=("Fire", "Spell")).skills[0].notes
    assert any("one spirit at a time" in n for n in ngamahu)


CRY = effect({warcries.PER_X: 10, warcries.CAP: 50}, cooldown=[8000, 1])


def near(attacks, seconds):
    return pytest.approx(attacks / seconds, rel=0.01)  # the cooldown ends on a server tick


def test_a_warcry_empowers_as_many_attacks_as_the_power_near_it_gives():
    def got(owner=CRY, **kw):
        return rate("TriggeredIntimidateShockwavePlayer", effect(), owner, types=("Melee",), **kw)
    assert got(rarity="unique") == near(2, 8) and got() == 0 == got(rarity="magic")  # Power 20, 5 and 2 of the enemy alone, one attack per 10
    assert got(amounts={"warcry_power": 39}) == near(3, 8) and got(amounts={"warcry_power": 1000}) == near(5, 8)  # the client counts at most 50
    assert got(rarity="unique", stats=(("warcry_monster_power_+%", 50, "x"),)) == near(3, 8)
    assert got(rarity="unique", stats=(("warcry_empowers_next_x_melee_attacks", 1, "x"),)) == near(3, 8)
    assert got(rarity="unique", stats=(("warcry_cooldown_speed_+%", 100, "x"),)) == near(2, 4)
    assert got(rarity="unique", stats=((warcries.KEEP, 50, "x"),)) > 3 / 8
    assert got(effect({warcries.PER_X: 1}, cooldown=[8000, 1]), rarity="unique") == USES  # 20 attacks for the 16 of the 8 s
    least = effect({warcries.PER_X: 10, warcries.CAP: 50, warcries.MINIMUM: 1}, cooldown=[8000, 1])
    assert got(least) == near(1, 8) and got(least, rarity="unique") == near(2, 8) and got(least, amounts={"warcry_power": 0}) == 0
    assert got(states={"intimidate": 1}) == USES
    notes = scored("TriggeredIntimidateShockwavePlayer", effect(), CRY, types=("Melee",), rarity="unique").skills[0].notes
    assert any("the Power near it is 20, the scored enemy alone" in n and "2 Empowered attacks per 8.019 s" in n for n in notes)
    assert "must not be negative" in scored("TriggeredIntimidateShockwavePlayer", effect(), CRY, types=("Melee",), amounts={"warcry_power": -1}).reasons[0]


def test_the_share_of_empowered_attacks_is_their_count_over_the_uses_of_a_cooldown():
    assert gr.empowered_share(4, 12 * 10 ** 6, 2) == F(1, 6) and gr.empowered_share(4, 10 ** 6, 2) == 1 == gr.empowered_share(4, 0, 2)
    assert gr.empowered_share(4, 12 * 10 ** 6, 4) * 4 == gr.empowered_share(4, 12 * 10 ** 6, 2) * 2  # a faster attack has no more of them
    assert gr.empowered_share(0, 0, 2) == 0


def test_an_empowered_attack_releases_at_most_once_per_use():
    for name, kinds in (("TemperWeaponCombustionPlayer", ()), ("TriggeredViperStrikeNovaPlayer", ("Melee",))):
        assert rate(name, effect(), types=kinds) == USES / 2 and rate(name, effect(), types=kinds, states={gr.RULES[name].share[0]: 1}) == USES
    assert rate("HonourboundBladeShockwavePlayer", effect(), types=("Strike",), states={"honourbound": 0.25}) == USES / 4
    assert "triggered by Strike skills only" in scored("HonourboundBladeShockwavePlayer", effect()).reasons[0]
    assert rate("EscapeShotIceFragmentPlayer", effect(), source="EscapeShotPlayer") == USES
    assert "released by EscapeShotPlayer only" in scored("EscapeShotIceFragmentPlayer", effect()).reasons[0]


def test_an_empowered_attack_that_hits_several_times_releases_once(monkeypatch):
    real = ts._Events.__init__

    def thrice(self, *a):
        real(self, *a)
        self.trials *= 3
    monkeypatch.setattr(ts._Events, "__init__", thrice)
    full = {"types": ("Melee",), "states": {"intimidate": 1, "staggering_palm": 1, "virulent_burst": 1, "temper_weapon": 1}}
    assert rate("TriggeredViperStrikeNovaPlayer", effect(), **full) == USES == rate("TemperWeaponCombustionPlayer", effect(), **full)
    assert rate("TriggeredIntimidateShockwavePlayer", effect(), CRY, **full) == USES and rate("StaggeringPalmProjectilePlayer", effect(), **full) == 3 * USES


def test_ice_tipped_arrows_need_a_bow_or_a_spear():
    sc = scorer("IceTippedArrowsIceFragmentPlayer", tags=ATTACK, types=("Projectile",))
    held, sc.replay.weapon_class = {"types": ("Projectile",), "sc": sc}, lambda base: "Crossbow"
    arrows = effect({gr.ARROWS: 4}, cooldown=[12000, 1])
    assert "released by attacks with a Bow or Spear only" in scored("IceTippedArrowsIceFragmentPlayer", effect(), arrows, **held).reasons[0]
    sc.replay.weapon_class = lambda base: "Bow"
    assert rate("IceTippedArrowsIceFragmentPlayer", effect(), arrows, **held) == near(4, 12)
    faster = rate("IceTippedArrowsIceFragmentPlayer", effect(), arrows, stats=(("base_cooldown_speed_+%", 50, "x"),), **held)
    assert faster == near(4, 8)
    assert rate("IceTippedArrowsIceFragmentPlayer", effect(), arrows, states={"ice_tipped_arrows": 0.5}, **held) == USES / 2


def test_gale_force_deals_more_per_stage_it_spends():
    owner = effect({gr.WIND_STAGE: 1000, gr.WIND_STAGES: 3})

    def got(per, every=0.05):
        return scored("TriggeredWindDancerPlayer", effect({gr.WIND_DAMAGE: per}), owner, enemy=replace(tcs.bare(), hit=replace(tcs.bare().hit, hit_rate=every))).skills[0]
    plain, more, often = got(0), got(50), got(50, 20)
    assert more.damage == pytest.approx(float(plain.damage) * 2.5, rel=0.03) and often.damage == pytest.approx(float(plain.damage) * 1.5, rel=0.03)
    assert often.rate == pytest.approx(1, abs=0.01)  # a hit without a stage triggers nothing


# ---------------------------------------------------------------- the level, the Spirit and the supports

COPIES = {"schema": "", "copies": {"Copy": 40, "boom": 40}, "gems": {n: {"cap": 1, "family": [f], "carries": []} for n, f in (("Copy", "A"), ("Copy2", "A"), ("Own", "B"))}}


def leveled(scorer_=None, skill="boom", source_level=1, skills=None, **spec):
    sup = {n: {**part({"support_frozen_fragments_create_ice_fragment_every_X_life_lost": 1000}), "allowed": [], "excluded": []} for n in ("Copy", "Copy2", "Own")}
    names = [s.effect for s in skills or ()] or [skill]
    entries = {n: effect(grants=[{"kind": "support", "id": s, "stats": {}} for s in sup]) for n in names}
    sc = scorer_ or scorer(names[0], tags=ATTACK)
    sc.gems = COPIES
    return ts.score_triggered(sc, snapshot(sup, **entries), replace(tcs.build(), skill_level=source_level), skills or (ts.TriggeredSkill(skill, **spec),), tcs.bare(),
                              ts.TriggeredScenario("rare", 50, assume_granted=True, events=up.Scenario(events={"crystal_life_lost": 1000})))


def test_a_support_and_the_skill_it_grants_have_the_level_of_the_supported_skill():
    got = leveled(by=("Copy", None))
    assert got.status == "scored" and got.skills[0].level == 1
    assert "support level 9, it has that of the skill it is with (1)" in leveled(level=1, by=("Copy", 9)).reasons[0]
    assert "skill level 9, it has that of the skill it is with (1)" in leveled(level=9, by=("Copy", 1)).reasons[0]
    assert "support level 2, the gem of the support has at most 1" in leveled(by=("Own", 2)).reasons[0]
    assert "state the level of the skill the support is in" in leveled(by=("Copy", None), on="fire").reasons[0]
    assert "state its level" in leveled().reasons[0]
    old = scorer("boom", tags=ATTACK)
    snap = snapshot({"Sup": {**part({}), "allowed": [], "excluded": []}}, boom=effect())
    for spec in (ts.TriggeredSkill("boom"), ts.TriggeredSkill("boom", 1, by=("Sup", None))):  # no gem levels snapshot: nothing to derive them from
        assert "state its level" in ts.score_triggered(old, snap, tcs.build(), (spec,), tcs.bare(), ts.TriggeredScenario("rare", 50, assume_granted=True)).reasons[0]


def test_a_level_the_client_gives_takes_no_further_level_stats():
    sc, seen = scorer("boom", tags=ATTACK), []
    real = sc._score
    sc._score = lambda build, *a, **kw: seen.append((build.skill, build.level_final)) or real(build, *a, **kw)
    leveled(sc, by=("Copy", None))
    assert ("boom", True) in seen and ("fire", False) in seen and ("boom", False) not in seen


def test_the_level_of_the_source_is_its_final_one_and_ends_at_the_cap(monkeypatch):
    from pob2opt.evaluation import granted_levels as gl
    stub = SimpleNamespace(gems=COPIES)
    monkeypatch.setattr(gl, "final_level", lambda s, b: 23 if b.skill_level == 20 else b.skill_level)
    source = replace(tcs.build(), skill_level=20)

    def got(level, by, src=source, same=False, effect="boom", **kw):
        spec, final = gl.settle(stub, src, ts.TriggeredSkill(effect, level, by=by, **kw), same)
        return spec.level, spec.by and spec.by[1], final
    assert got(None, ("Copy", None)) == got(20, ("Copy", 20)) == got(23, ("Copy", 23)) == (23, 23, True)
    assert got(None, ("Copy", None), replace(source, skill_level=55)) == (40, 40, True)
    assert got(None, ("Own", None)) == (23, 1, True) and got(None, ("Own", None), effect="other") == (1, 1, True)
    assert got(None, None, same=True, effect="other") == (23, None, True) and got(7, None, effect="other") == (7, None, False)
    assert got(12, ("Copy", None), on="elsewhere") == (12, 12, True)
    with pytest.raises(ValueError, match="not possible in the game"):
        got(12, ("Copy", 1), on="elsewhere")


def test_two_supports_of_one_family_cannot_share_a_skill():
    def got(**second):
        return leveled(skills=(ts.TriggeredSkill("boom", by=("Copy", None)), ts.TriggeredSkill("bang", **second)), scorer_=None)
    both = got(by=("Copy2", None))
    assert both.status == "refused" and len(both.reasons) == 2 and all("both of the support family A" in r for r in both.reasons)
    assert got(by=("Copy2", 1), level=1, on="elsewhere").skills[0].effect == "boom" and not any("family" in r for r in got(by=("Own", None)).reasons)


def test_a_listed_skill_that_reserves_needs_the_spirit():
    from pob2opt.evaluation import granted_levels as gl
    seen = []

    def score(build, enemy):
        seen.append(build.reservations)
        over = sum(30 for _ in build.reservations) > 50
        return SimpleNamespace(status="refused" if over else "scored", reasons=("combo, stat set 1: spirit: too much",) if over else ())
    stub = SimpleNamespace(spirit={"effects": {"A": {}, "HolderB": {}}}, auras=None, _score=score, replay=SimpleNamespace(skill_tags=lambda n: {"HasReservation"} if n == "C" else set()))
    a, b, c = (ts.TriggeredSkill(n, 5, supports=(("S", 1),)) for n in ("A", "B", "C"))
    assert gl.reserved(stub, tcs.build(), (a,), {"B": "HolderB"}, None) == ({}, {}) and seen[-1][0].supports == (("S", 1),) and seen[-1][0].level == 5
    refused, notes = gl.reserved(stub, tcs.build(), (a, b, c), {"B": "HolderB"}, None)
    assert refused == {"A": "spirit: too much", "B": "spirit: too much"} and "what C reserves is not in the client data" in notes["C"]
    there = replace(tcs.build(), reservations=(seen[-1][0],))
    assert gl.reserved(stub, there, (a,), {}, None) == ({}, {})  # the build holds it already
    unread = gl.reserved(stub, there, (replace(a, supports=()),), {}, None)[1]["A"]
    assert "the supports of the reservation of A (S) do not count here" in unread
    both = gl.reserved(stub, replace(there, reservations=(replace(seen[-1][0], effect="C"),)), (replace(c, supports=()),), {}, None)[1]["C"]
    assert "supports of the reservation of C" in both and "the Spirit is not checked" in both
    assert gl.reserved(SimpleNamespace(), tcs.build(), (a,), {}, None) == ({}, {})


def test_a_reservation_that_is_not_read_is_named_and_one_over_the_pool_refused(monkeypatch):
    from pob2opt.evaluation import granted_levels as gl
    monkeypatch.setattr(gl, "reserved", lambda *a: ({}, {"ArcticArmourPlayer": "not checked"}))
    armour = effect({gr.ARMOUR_STAGE: 725, gr.ARMOUR_STAGES: 5}, cooldown=[250, 1])
    assert "not checked" in scored("ArcticArmourPlayer", armour).skills[0].notes
    monkeypatch.setattr(gl, "reserved", lambda *a: ({"ArcticArmourPlayer": "spirit: too much"}, {}))
    assert scored("ArcticArmourPlayer", armour).reasons == ("ArcticArmourPlayer: spirit: too much",)


def test_the_ice_shatters_no_more_often_than_it_is_put_on_or_the_damage_allows():
    def got(threshold, coats=50):
        return rate("ShatteringPalmExplosionPlayer", effect(), effect({gr.THRESHOLD: threshold}), events={"ice_coating": coats})
    dps = scorer("x").score(tcs.build(), tcs.bare()).dps
    assert got(1000) == dps / 1000 and got(1, 2) == 2


def test_arctic_armour_answers_melee_hits_and_spends_a_stage_each():
    armour = effect({gr.ARMOUR_STAGE: 725, gr.ARMOUR_STAGES: 5}, cooldown=[250, 1])
    hit = tcs.bare().hit

    def got(source=None, every=1.0, **kw):
        h = replace(hit, hit_rate=every) if source is None else incoming.SourcedHit(**{**vars(hit), "hit_rate": every}, source=source)
        return rate("ArcticArmourPlayer", armour, enemy=replace(tcs.bare(), hit=h), **kw)
    half = got()
    assert 0 < half < got(states={"melee_hits_taken": 1}) == got("strike") and got("projectile") == 0
    assert got("strike", 100) <= F(1000, 725)


def test_arctic_tomb_deals_the_damage_of_the_stages_it_spends():
    def got(low=50, every=1.0):
        entry = effect({gr.TOMB_LOW: low, gr.TOMB_HIGH: low}, types=RELEASED)
        return scored("TriggeredArcticTombPlayer", entry, effect({gr.TOMB_STAGE: 1000, gr.TOMB_STAGES: 10}), enemy=replace(tcs.bare(), hit=replace(tcs.bare().hit, hit_rate=every))).skills[0]
    slow, fast = got(every=0.05), got(every=20)
    assert slow.damage > 5 * fast.damage > 0 and fast.rate == pytest.approx(1, abs=0.01) and got(100).damage == pytest.approx(float(2 * got(50).damage), rel=0.02)


def test_an_apparition_grows_with_the_power_of_its_enemy():
    entry = effect({gr.PER_POWER: 5, "secondary_minimum_base_physical_damage": 100, "secondary_maximum_base_physical_damage": 100}, types=RELEASED)
    rare, unique = (scored("HarbingerOfMadnessPlayer", entry, types=("Melee",), rarity=r).skills[0].damage for r in ("rare", "unique"))
    assert unique / rare == pytest.approx(2 / 1.25, rel=0.01)
    assert "rare or unique enemies only" in scored("HarbingerOfMadnessPlayer", entry, types=("Melee",), rarity="normal").reasons[0]


def test_a_stored_amount_is_held_to_what_the_skill_stores():
    owner = effect({gr.VENOM_CAP: 700})

    def got(venom):
        return scored("SerpentBearerNovaPlayer", effect(types=RELEASED), owner, events={"sprint_end": 1}, amounts={"venom": venom})
    assert got(350).triggered_dps < got(700).triggered_dps == got(9000).triggered_dps
    assert "venom: at most 700, 9000 are declared" in got(9000).skills[0].notes and "no damage to deal" in got(0).reasons[0]
    assert "'venom' is not known" in scored("SerpentBearerNovaPlayer", effect(types=RELEASED), owner, events={"sprint_end": 1}).reasons[0]


def test_a_briarpatch_comes_at_most_once_per_interval_and_needs_a_spell():
    patch = effect({gr.PATCH_EVERY: 8000, gr.STORED_CAP: 256}, types=RELEASED)
    own = {"amounts": {"briarpatch_stored": 200}}
    assert "'spell_use' is not known" in scored("BriarpatchPlayer", patch, **own).reasons[0]
    assert rate("BriarpatchPlayer", patch, events={"spell_use": 1}, **own) == pytest.approx(1 / 9)
    assert rate("BriarpatchPlayer", patch, types=("Spell",), **own) == pytest.approx(1 / 8.5)


def test_spirits_and_bolts_are_held_to_their_limits():
    spirits = {**effect(), "cast_ms": 1000}
    fire = {"types": ("Fire", "Spell")}
    assert rate("SpiritsOfSoleraiSpell", spirits, effect({gr.DURATION: 1000, gr.SOLERAI: 9}), **fire) == 2
    assert rate("SpiritsOfSoleraiSpell", spirits, effect({gr.DURATION: 12000, gr.SOLERAI: 9}), **fire) == 9
    assert rate("SpiritOfNgamahuSpell", spirits, effect({gr.DURATION: 12000}), **fire) == 1
    assert rate("SpiritOfNgamahuSpell", spirits, effect({gr.DURATION: 12000}), states={"ancestral_boost": 0.01}, **fire) == F(24, 100)
    longer = effect({gr.DURATION: 12000}, quality={gr.DURATION: 600000})  # the quality of the gem counts for the stats of its owner
    assert rate("SpiritOfNgamahuSpell", spirits, longer, states={"ancestral_boost": 0.01}, quality=20, **fire) == F(48, 100)
    bolt = {**effect(cooldown=[250, 1]), "cast_ms": 2500}
    assert rate("LivingLightningZapSpell", bolt, effect({gr.BOLTS: 5, gr.ATTACKS: 3}, cooldown=[200, 5]), types=("Lightning",)) == 2
    assert rate("LivingLightningZapSpell", bolt, effect({gr.BOLTS: 500, gr.ATTACKS: 3}, cooldown=[200, 5]), types=("Lightning",)) <= 6


def test_volatile_ice_hits_while_the_ignite_lasts():
    assert rate("TriggeredFrostflamePlayer", effect(), states={"ignited": 0.5}) == 1  # a hit every half second of it
    never = scored("TriggeredFrostflamePlayer", effect(), ailments=True).skills[0]
    assert never.rate == 0 and "never Ignite" in never.basis


@pytest.mark.parametrize("name,share", [("RadiancePlayer", "in_radiance"), ("FlamewalkerPlayer", "on_ignited_ground")])
def test_a_place_that_ignites_deals_its_ignite_for_the_time_spent_in_it_and_no_hit(name, share):
    entry = effect({"secondary_minimum_base_fire_damage": 900, "secondary_maximum_base_fire_damage": 1100}, types=RELEASED)

    def got(up_, **kw):
        return scored(name, entry, ailments=True, states={share: up_}, **kw).skills[0]
    whole = got(1)
    assert whole.dps == 0 and whole.ailment_dps > 0 and got(0.25).ailment_dps == whole.ailment_dps / 4 and got(0).ailment_dps == 0
    assert whole.notes[1 if whole.notes[0].startswith("stat set") else 0].startswith("Ignites as ")
    assert whole.ailments[0][0] == "ignite"
    default = scored(name, entry, ailments=True).skills[0].notes
    assert sum(n.startswith(f"{share}: 0.5 of the time") for n in default) == 1


def test_a_burning_inscription_ignites_for_a_share_of_mana_at_the_declared_rate():
    name = "TriggeredBurningRunesPlayer"

    def got(events, percent=20):
        return scored(name, effect({gr.OF_MANA: percent}, types=RELEASED), ailments=True, events=events)
    one = got({"runic_inscription": 1}).skills[0].ailment_dps
    assert one > 0 and got({"runic_inscription": 0.05}).skills[0].ailment_dps < one and got({"runic_inscription": 1}, 40).skills[0].ailment_dps == pytest.approx(float(2 * one), rel=0.05)
    assert "not known: declare it" in got({}).reasons[0]
    said = next(n for n in got({"runic_inscription": 1}, 100).skills[0].notes if n.startswith("Ignites as "))
    probe = {}
    tcs.scorer()._score(tcs.build(), tcs.bare(), probe)
    assert probe["totals"]["Mana"] > 0 and float(said.split()[2]) == pytest.approx(probe["totals"]["Mana"], rel=0.05)


def test_only_a_triggered_spell_takes_the_wordings_for_triggered_spells(monkeypatch):
    seen = {}
    plain = cs.ClientScorer._score

    def spy(self, build, *a, **kw):
        seen[build.skill] = bool(trd.TRIGGERED_WORDS & set(build.conditions))
        return plain(self, build, *a, **kw)
    monkeypatch.setattr(cs.ClientScorer, "_score", spy)
    scored("ArcticArmourPlayer", effect({gr.ARMOUR_STAGE: 725, gr.ARMOUR_STAGES: 5}, types=("Spell", "Hit")))
    scored("ApocalypseFirePlayer", effect(types=("Spell", "Hit", "Triggered")), APOCALYPSE)
    assert seen == {"fire": False, "ArcticArmourPlayer": False, "ApocalypseFirePlayer": True}


def test_a_skill_without_the_client_type_can_be_released_only_when_it_is_listed():
    assert timed_replay.released("any", {"Triggered"}) and timed_replay.released("any", {"Herald"})
    assert timed_replay.released("ArcticArmourPlayer", {"Spell"}) and not timed_replay.released("any", {"Spell"})


def test_a_skill_of_a_gem_is_there_when_it_is_listed_and_one_of_a_node_is_not():
    def got(kind):
        snap, sce = snapshot(TriggeredFrostflamePlayer=effect(grants=[{"kind": kind, "id": "", "stats": {}}])), ts.TriggeredScenario("rare", 50, state_uptime={"ignited": 1})
        return ts.score_triggered(scorer("TriggeredFrostflamePlayer", tags=ATTACK), snap, tcs.build(), (ts.TriggeredSkill("TriggeredFrostflamePlayer", 1),), tcs.bare(), sce)
    assert got("gem").skills[0].rate == 2 and "no node or item modifier of the build grants it" in got("mod").reasons[0]


def test_a_skill_without_a_rule_says_what_is_missing():
    snap, sce = snapshot(boom=effect()), ts.TriggeredScenario("rare", 50, assume_granted=True)

    def why(name):
        return ts.score_triggered(scorer("boom"), snap, tcs.build(), (ts.TriggeredSkill(name, 1),), tcs.bare(), sce).reasons[0]
    assert "random points" in why("ApocalypseColdPlayer") and "the player uses it" in why("IronWardNovaPlayer") and "not a triggered skill" in why("Other")
    assert not set(gr.MISSING) & (set(gr.RULES) | set(trd.REFUSED) | set(ge.NAMES))


# ---------------------------------------------------------------- the rows of `event_rules`

def supported(stat, value, **kw):
    snap = snapshot({"Sup": {**part({stat: value}), "allowed": [], "excluded": []}}, boom=effect(grants=[{"kind": "support", "id": "Sup", "stats": {}}]))
    sce = ts.TriggeredScenario("rare", 50, assume_granted=True, events=up.Scenario(**kw))
    return ts.score_triggered(scorer("boom", tags=ATTACK), snap, tcs.build(), (ts.TriggeredSkill("boom", 1, by=("Sup", 1)),), tcs.bare(), sce)


def test_an_ice_crystal_releases_a_fragment_each_time_it_lost_so_much_life():
    out = supported("support_frozen_fragments_create_ice_fragment_every_X_life_lost", 3000, events={"crystal_life_lost": 9000})
    assert out.skills[0].rate == 3 and out.skills[0].declared
    assert event_rules.RULES["support_frozen_fragments_create_ice_fragment_every_X_life_lost"].other  # the crystal need not be the source's


def test_fragments_of_a_frozen_corpse_and_broken_energy_shield_deal_their_percent():
    def got(stat, trigger, amounts, enemy=None, **kw):
        snap = snapshot(boom=effect({trigger: 100, stat: 10}, types=RELEASED))
        sce = ts.TriggeredScenario("rare", 50, assume_granted=True, amounts=amounts, **kw)
        return ts.score_triggered(scorer("boom"), snap, tcs.build(), (ts.TriggeredSkill("boom", 1),), enemy or tcs.bare(), sce)
    spite = got("ice_fragments_%_enemy_maximum_life_dealt_as_secondary_cold_damage", "triggered_by_frozen_spite_support_%", {"corpse_life": 5000},
                events=up.Scenario(kill_rate=1), state_uptime={"frozen": 0.5}).skills[0]
    assert spite.rate == F(1, 2) and 500 <= spite.damage < 550
    breaker = got("support_soulbreaker_%_enemy_energy_shield_dealt_as_chaos_damage", "triggered_by_soulbreaker_support_%", {"enemy_energy_shield": 5000},
                  events=up.Scenario(events={"energy_shield_broken": 2})).skills[0]
    assert breaker.rate == 2 and 500 <= breaker.damage < 550
    chaos = got("support_soulbreaker_%_enemy_energy_shield_dealt_as_chaos_damage", "triggered_by_soulbreaker_support_%", {"enemy_energy_shield": 5000},
                replace(tcs.bare(), enemy=Enemy(resistances=(("chaos", 50),))), events=up.Scenario(events={"energy_shield_broken": 2})).skills[0]
    assert chaos.damage == pytest.approx(float(breaker.damage) / 2, rel=0.02)


# ---------------------------------------------------------------- the coverage map

def test_a_number_is_as_settled_as_what_it_rests_on():
    assert gr.verdict("EscapeShotIceFragmentPlayer") == ("modeled", "") and all(gr.verdict(n)[0] == "partial" for n, rule in gr.RULES.items() if rule.gaps)
    assert "apparitions of enemies you kill" in gr.verdict("HarbingerOfMadnessPlayer")[1] and "charged blades" in gr.verdict("TriggeredBladePillarPlayer")[1]
    assert {gr.verdict(n)[0] for n in ("SpiritsOfSoleraiSpell", "TriggeredFrostflamePlayer", "TriggeredChargedflamePlayer", "ApocalypseFirePlayer", "WalkingCalamityMeteorPlayer")} == {"partial"}
    assert "Valour" in gr.verdict("HonourboundBladeShockwavePlayer")[1] and "Ambush" in gr.verdict("TriggeredViperStrikeNovaPlayer")[1]
    assert "to channel its strikes" in gr.verdict("TemperWeaponCombustionPlayer")[1]
    for name in ("ArcticArmourPlayer", "ShardOfWinterFragmentsPlayer", "ShadowAssaultShadeStabPlayer"):
        assert gr.verdict(name)[0] == "modeled_declared"
    snap = {**snapshot(ApocalypseLightningPlayer=effect({gr.PULSES: 3, "other": 1})), "owners": {"ApocalypsePlayer": APOCALYPSE}}
    got = claims.modeled(snap)
    assert got["skills"]["ApocalypseLightningPlayer"]["stats"] == [gr.PULSES] and set(got["owners"]["ApocalypsePlayer"]) == {gr.INTERVAL}
    assert claims.skill_stat(got["skills"]["ApocalypseLightningPlayer"], gr.PULSES, {}, {})[0] == "partial"
