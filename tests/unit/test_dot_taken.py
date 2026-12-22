"""Damage over time taken by the player (#392). The factors are the client's (docs/specs/damage-over-time-taken.md); every expected value is
worked out in its test. Values stay off the .5 boundary, where the client's single precision could round the other way."""
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402
import test_leech as tl  # noqa: E402
from test_client_score import bare, build  # noqa: E402

from pob2opt.combat import dot_taken as m, leech  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs, dot_taken_score as ds  # noqa: E402

HALF = "additional_elemental_damage_reduction_as_half_of_chaos_resistance"
SHAVRONNE = "unique_body_armour_shavronnes_wrappings_damage_cannot_bypass_energy_shield"
UNFALTERING = "unique_body_armour_unfaltering_faith_damage_over_time_does_not_bypass_energy_shield"
BLACK_DOUBT = "unique_body_armour_black_doubt_drain_%_mana_to_recover_life_until_full_and_dot_bypasses_es"
SOFT = "base_chaos_damage_does_not_damage_energy_shield_extra_hard"


def inputs(*rows, **facts):
    return m.Inputs([("item:x", s, v) for s, v in rows], m.Facts(**facts))


def taken(kind, amount, *rows, nonlethal=False, final=0, **defence):
    return m.taken(kind, amount, m.Defence(**defence), inputs(*rows), nonlethal, final)


# ---------------------------------------------------------------- one type

def test_rounding_is_half_away_from_zero_and_capped():
    assert [m.rhaz(F(x)) for x in ("2.5", "-2.5", "2.4", "-0.4")] == [3, -3, 2, 0] and m.rhaz(10 ** 12) == 2 ** 31 - 1


@pytest.mark.parametrize("kind", ("fire", "cold"))
def test_the_elemental_reduction_lowers_lethal_and_raises_nonlethal_damage(kind):
    # chaos resistance 75: half, truncated, is 37. Lethal 100000 x (100 - 37) / 100, nonlethal 100000 x (100 + 37) / 100 (0x26f0800 and
    # 0x26f0fc0 for fire, 0x26f1cd0 and 0x26f2490 for cold).
    res = {"resistances": {"chaos": 75}}
    assert taken(kind, 100000, (HALF, 1), **res) == 63000
    assert taken(kind, 100000, (HALF, 1), nonlethal=True, **res) == 137000
    # without the stat both are the same
    assert taken(kind, 100000, **res) == taken(kind, 100000, nonlethal=True, **res) == 100000
    # it multiplies with the resistance: 100000 x 0.25 x 0.63 and x 1.37
    both = {"resistances": {"chaos": 75, kind: 75}}
    assert taken(kind, 100000, (HALF, 1), **both) == 15750 and taken(kind, 100000, (HALF, 1), nonlethal=True, **both) == 34250
    # negative chaos resistance gives no reduction
    assert taken(kind, 100000, (HALF, 1), resistances={"chaos": -60}) == 100000


def test_nonlethal_lightning_and_chaos_have_no_elemental_reduction():
    res = {"resistances": {"chaos": 40}}
    assert taken("lightning", 1000, (HALF, 1), **res) == 800 and taken("lightning", 1000, (HALF, 1), nonlethal=True, **res) == 1000
    assert taken("chaos", 1000, (HALF, 1), **res) == taken("chaos", 1000, (HALF, 1), nonlethal=True, **res) == 600


def test_resistance_reduction_increases_and_more_multiply():
    assert taken("fire", 1000, resistances={"fire": 75}) == 250 and taken("chaos", 1000, resistances={"chaos": -60}) == 1600
    assert taken("fire", 1000, resistances={"fire": -500}) == 3000                      # at least -200
    # physical: no resistance, additional reduction 20, increased 10 (sum) + 15 over time, 30 more: 1000 x 0.8 x 1.25 x 1.3
    more = {"reduction": 20, "increased": {"physical": 10}, "more": {"physical": 1.3}}
    assert taken("physical", 1000, ("base_physical_damage_over_time_taken_+%", 15), **more) == 1300
    assert taken("fire", 1000, ("base_physical_damage_over_time_taken_+%", 15)) == 1000
    assert taken("cold", 1000, ("chronomancer_damage_taken_+%_final", 20), more={"cold": 1.1}) == 1320
    assert taken("physical", 1000, increased={"physical": -130}) == 0                   # a factor stops at 0
    assert taken("physical", 1000, reduction=-20) == 1000                               # negative reduction counts as none
    assert taken("chaos", 1000, ("keystone_chaos_inoculation", 1)) == 0
    assert taken("fire", 1000, ("keystone_chaos_inoculation", 1)) == 1000


# ---------------------------------------------------------------- conversion and pools

def test_damage_taken_as_another_type_moves_before_the_defences():
    rows = (("physical_hit_and_dot_damage_%_taken_as_fire", 30), ("physical_hit_and_dot_damage_%_taken_as_chaos", 20))
    assert m.convert({"physical": 1000}, inputs(*rows)) == {"physical": 500, "fire": 300, "chaos": 200}
    assert m.convert({"cold": 1000, "fire": 100}, inputs(("all_damage_taken_%_as_fire_damage", 40))) == {"fire": 500, "cold": 600}
    # shares above 100 together leave nothing, and each target still gets its own share
    much = (("physical_hit_and_dot_damage_%_taken_as_fire", 80), ("physical_hit_and_dot_damage_%_taken_as_cold", 60))
    assert m.convert({"physical": 1000}, inputs(*much)) == {"fire": 800, "cold": 600}
    # a "from Hits" stat is not read
    assert m.convert({"physical": 1000}, inputs(("physical_damage_taken_%_as_fire", 30))) == {"physical": 1000}


def flow(channels, *rows, facts=None, **defence):
    return m.pools_of(channels, m.Defence(**defence), inputs(*rows, **(facts or {})))[0]


def test_damage_meets_energy_shield_and_chaos_meets_it_twice_as_hard():
    assert flow({"damage": {"fire": 600, "chaos": 300}}) == m.Flow(life_normal=600, life_extra=300)
    assert flow({"damage": {"chaos": 300}}, (SOFT, 1)) == m.Flow(life_normal=300)
    soft = "chaos_damage_does_not_damage_energy_shield_extra_hard_while_not_low_life"
    assert flow({"damage": {"chaos": 300}}, (soft, 1)) == m.Flow(life_normal=300)
    assert flow({"damage": {"chaos": 300}}, (soft, 1), facts={"conditions": frozenset({"while on Low Life"})}) == m.Flow(life_extra=300)


def test_bleeding_and_poison_go_around_energy_shield_unless_a_body_armour_forbids_it():
    both = {"around": {"physical": 500}, "poison": {"chaos": 200}}
    assert flow(both) == m.Flow(life_bypass=700)
    for flag in (SHAVRONNE, UNFALTERING):
        inp = inputs((flag, 1))
        assert m._channel({"kind": "bleeding"}, inp) == ("damage", "physical")
        assert flow({"damage": {"physical": 500}, "poison": {"chaos": 200}}, (flag, 1)) == m.Flow(life_normal=500, life_extra=200)


def test_the_bypass_share_and_the_two_absolute_flags():
    assert flow({"damage": {"fire": 1001}}, ("base_all_damage_bypass_energy_shield_%", 30)) == m.Flow(life_normal=701, life_bypass=300)
    chaos = (("base_all_damage_bypass_energy_shield_%", 30), ("base_chaos_damage_bypass_energy_shield_%", 50))
    assert flow({"damage": {"fire": 1000, "chaos": 1000}}, *chaos) == m.Flow(life_normal=700, life_bypass=1100, life_extra=200)
    assert flow({"damage": {"fire": 1000}}, (BLACK_DOUBT, 5), (SHAVRONNE, 1)) == m.Flow(life_bypass=1000)
    assert flow({"damage": {"fire": 1000}}, ("base_all_damage_bypass_energy_shield_%", 30), (SHAVRONNE, 1)) == m.Flow(life_normal=1000)


def test_mana_before_life_splits_both_parts():
    rows = (("base_damage_removed_from_mana_before_life_%", 10), ("elemental_damage_removed_from_mana_before_life_%", 15),
            ("base_all_damage_bypass_energy_shield_%", 50))
    assert flow({"damage": {"fire": 1000}}, *rows) == m.Flow(life_normal=375, mana_normal=125, life_bypass=375, mana_bypass=125)
    assert flow({"around": {"physical": 1000}}, *rows) == m.Flow(life_bypass=900, mana_bypass=100)
    assert flow({"poison": {"chaos": 1000}}, mana_share=100) == m.Flow(mana_bypass=1000)
    low = ("base_damage_removed_from_mana_before_life_%_when_not_on_low_mana", 20)
    assert flow({"poison": {"chaos": 1000}}, low) == m.Flow(life_bypass=800, mana_bypass=200)
    assert flow({"poison": {"chaos": 1000}}, low, facts={"conditions": frozenset({"on Low Mana"})}) == m.Flow(life_bypass=1000)


def test_nonlethal_damage_is_kept_apart():
    assert flow({"nonlethal": {"fire": 600, "chaos": 60}}) == m.Flow(life_normal_n=600, life_extra_n=60)


# ---------------------------------------------------------------- sources

def test_a_source_checks_its_type_and_times():
    with pytest.raises(ValueError, match="bleeding is physical"):
        m.Source("bleeding", 5, "fire")
    with pytest.raises(ValueError, match="needs a damage type"):
        m.Source("skill", 5)
    with pytest.raises(ValueError, match="every_s needs"):
        m.Source("ignite", 5, every_s=1)
    with pytest.raises(ValueError, match="declare no duration"):
        m.Source("burning_ground", 5, duration_s=1)
    with pytest.raises(ValueError, match="not nonlethal"):
        m.Source("poison", 5, nonlethal=True)
    with pytest.raises(ValueError, match="per_second"):
        m.Source("poison", -1)


def test_duration_on_you_and_faster_expiry():
    bleed = m.Source("bleeding", 10, duration_s=6)
    # 6 s x (100 + 20 - 50) / 100 = 4.2 s, debuffs expire 40 percent faster: 3 s
    rows = (("base_all_ailment_duration_on_self_+%", 20), ("self_bleed_duration_+%", -50), ("debuff_time_passed_+%", 40))
    assert m.effective(bleed, inputs(*rows))["duration_s"] == 3
    assert m.effective(m.Source("poison", 10, duration_s=6), inputs(*rows, ("self_poison_duration_+%", 30)))["duration_s"] == F(9, 1) / F(14, 10)
    # ignite: the reductions add up, less the increase: 20 + 10 x 2 + 30 - 20 = 50 percent less
    ignite = (("base_self_ignite_duration_-%", 20), ("self_elemental_status_duration_-%", 30),
              ("self_elemental_status_duration_-%_per_10_devotion", 10), ("base_all_ailment_duration_on_self_+%", 20))
    assert m.effective(m.Source("ignite", 10, duration_s=4), inputs(*ignite, counts={"per 10 Devotion": 2}))["duration_s"] == 2
    assert m.effective(m.Source("other", 10, "cold", duration_s=6), inputs(*rows))["duration_s"] == F(6) / F(14, 10)


def test_repeated_applications_count_by_their_share_of_time_and_avoidance_thins_them():
    once = m.effective(m.Source("ignite", 10, duration_s=1, every_s=4), inputs())
    assert once["uptime"] == F(1, 4) and once["average_per_minute"] == 150 and once["duration_s"] is None
    assert m.effective(m.Source("ignite", 10, duration_s=4, every_s=2), inputs())["uptime"] == 1
    # 5 s every 2 s, half avoided: the last 2.5 applications count; half the time 2 of them (0.25 all avoided), half the time 3 (0.125)
    avoided = m.effective(m.Source("ignite", 10, duration_s=5, every_s=2), inputs(("base_avoid_ignite_%", 50)))
    assert avoided["uptime"] == 1 - (F(1, 2) * F(1, 4) + F(1, 2) * F(1, 8)) and avoided["avoid_percent"] == 50
    assert m.effective(m.Source("ignite", 10, duration_s=5, every_s=2), inputs(("base_avoid_ignite_%", 100)))["average_per_minute"] == 0


def test_ignite_magnitude_and_immunities():
    ignite, bleed, poison = m.Source("ignite", 10), m.Source("bleeding", 10), m.Source("poison", 10)
    assert m.effective(ignite, inputs(("ignite_effect_on_self_+%", -30)))["per_minute"] == 420
    assert m.effective(bleed, inputs(("ignite_effect_on_self_+%", -30)))["per_minute"] == 600
    for source, stat in ((bleed, "immune_to_bleeding"), (bleed, "keystone_chaos_inoculation"), (bleed, "base_unaffected_by_bleeding"),
                         (poison, "cannot_be_poisoned"), (poison, "immune_to_poison"), (ignite, "base_cannot_be_ignited"),
                         (ignite, "unaffected_by_ignite"), (m.Source("burning_ground", 10), "immune_to_burning_shocks_and_chilled_ground")):
        row = m.effective(source, inputs((stat, 1)))
        assert row["immune"] and row["average_per_minute"] == 0, stat
    assert not m.effective(poison, inputs(("immune_to_bleeding", 1)))["immune"]


@pytest.mark.parametrize("kind, stat, yes, no", (
    ("bleeding", "immune_to_bleeding_while_archon", {"conditions": frozenset({"while affected by an Archon Buff"})}, {}),
    ("ignite", "cannot_be_ignited_with_strength_higher_than_dex", {"strength": 50, "dexterity": 40}, {"strength": 40, "dexterity": 40}),
    ("ignite", "unaffected_by_ignite_and_shock_while_max_life_mana_within_500", {"life": 1500, "mana": 1000}, {"life": 1501, "mana": 1000}),
    ("poison", "body_armour_grants_unaffected_by_damaging_ailments", {"body_armour": True}, {})))
def test_an_immunity_with_a_condition_needs_it(kind, stat, yes, no):
    assert m.effective(m.Source(kind, 1), inputs((stat, 1), **yes))["immune"]
    out = inputs((stat, 1), **no)
    assert not m.effective(m.Source(kind, 1), out)["immune"] and out.skipped


# ---------------------------------------------------------------- the build's own damage and losses

def test_own_damage_is_mitigated_and_loss_is_not():
    rows = (("self_chaos_damage_taken_per_minute_per_endurance_charge", 6000), ("life_degeneration_%_per_minute_not_in_grace", 300),
            ("life_loss_%_per_minute_while_sprinting", 100), ("energy_shield_lost_per_minute_%", 250), ("mana_degeneration_per_minute_%", 250))
    facts = {"counts": {"per Endurance Charge": 3}, "life": 1015, "mana": 101, "energy_shield": 101}
    inp = inputs(*rows, **facts)
    out = m.plan((), m.Defence({"chaos": 50}), inp, m.Facts(**facts))
    (until, f, report), = out["phases"]
    assert until is None and report == {"self": {"chaos": 9000}} and f.life_extra == 9000
    # Life truncates (1015 x 3 = 3045), Energy Shield and Mana round (252.5 up to 253); not sprinting
    assert (f.life_loss, f.energy_shield_loss, f.mana_loss) == (3045, 253, 253)
    assert m.losses(inputs(("life_degeneration_%_per_minute_not_in_grace", 155)), m.Facts(life=101))["life"] == 156  # 156.55


def test_heartstopper_halves_the_first_second_and_adds_half_after_it():
    facts = m.Facts()
    out = m.plan((m.Source("caustic_ground", 10),), m.Defence(), inputs(("keystone_heartstopper", 1)), facts)
    assert [(u, r) for u, _, r in out["phases"]] == [(1.0, {"damage": {"chaos": 300}}), (None, {"damage": {"chaos": 900}})]


def test_a_source_that_ends_starts_a_new_phase():
    out = m.plan((m.Source("bleeding", 10, duration_s=2), m.Source("other", 5, "cold")), m.Defence(), inputs(), m.Facts())
    assert [(u, f.life_bypass, f.life_normal) for u, f, _ in out["phases"]] == [(2.0, 600, 300), (None, 0, 300)]


# ---------------------------------------------------------------- the pools over time

def run(f, seconds, rec=m.Recovery(), **pools):
    p = m.Pools(**{"max_life": 100, **pools})
    return p, m.advance(p, [(None, f, {})], rec, 0.0, seconds)


def test_energy_shield_drains_first_and_chaos_drains_it_twice():
    p, died = run(m.Flow(life_extra=600), 3, max_energy_shield=40)        # 10 per second: 40 Energy Shield last 2 s, then Life
    assert died is None and p.energy_shield == 0 and p.life == pytest.approx(90)
    p, died = run(m.Flow(life_normal=600), 3, max_energy_shield=40)
    assert died is None and p.energy_shield == pytest.approx(10) and p.life == 100
    p, died = run(m.Flow(life_bypass=600), 100, max_energy_shield=40)
    assert died == pytest.approx(10) and p.energy_shield == 40


def test_only_what_is_aimed_at_energy_shield_delays_its_recharge():
    rec = m.Recovery(recharge=10, delay_s=2)
    half = {"max_energy_shield": 40, "energy_shield": 0.0}
    assert run(m.Flow(life_bypass=60), 5, rec, **half)[0].energy_shield == pytest.approx(30)      # 5 - 2 s of recharge
    assert run(m.Flow(life_normal=60), 5, rec, **half)[0].energy_shield == 0                      # also while it is empty
    assert run(m.Flow(energy_shield_loss=60), 5, rec, **half)[0].energy_shield == 0
    assert run(m.Flow(life_loss=60), 5, rec, **half)[0].energy_shield == pytest.approx(30)
    # damage for 3 s, then nothing: the delay runs from the end of the damage
    p = m.Pools(100, max_energy_shield=40)
    m.advance(p, [(3.0, m.Flow(life_normal=600), {}), (None, m.Flow(), {})], rec, 0.0, 6.0)
    assert p.energy_shield == pytest.approx(20)


def test_recovery_absorbs_at_an_empty_energy_shield_chaos_first():
    d_life, _, d_shield = m.rates(m.Flow(life_extra=600, life_normal=600), m.Recovery(energy_shield=24), energy_shield=False, mana=False,
                                  life="", recharging=False)
    assert d_shield == 0 and d_life == pytest.approx(-(10 + 10 - 10 - 4))    # 20 for the 10 chaos, the last 4 for the rest


def test_mana_takes_its_share_until_it_is_empty():
    p, died = run(m.Flow(life_bypass=300, mana_bypass=300), 4, max_mana=10)        # 5 and 5 per second: Mana is empty after 2 s
    assert died is None and p.mana == 0 and p.life == pytest.approx(100 - 5 * 4 - 5 * 2)
    p, _ = run(m.Flow(mana_bypass=300), 4, m.Recovery(mana=2), max_mana=6)         # -3 per second for 2 s, then 3 per second on to Life
    assert p.mana == 0 and p.life == pytest.approx(94)


def test_nonlethal_damage_stops_at_one_life_and_lethal_damage_does_not():
    p, died = run(m.Flow(life_bypass_n=6000), 10)
    assert died is None and p.life == 1
    assert run(m.Flow(life_bypass=6000), 10)[1] == pytest.approx(1)
    p, died = run(m.Flow(life_bypass_n=6000, life_loss=60), 10)                    # 101 per second to 1, then 1 per second
    assert died == pytest.approx(99 / 101 + 1)
    p, died = run(m.Flow(life_bypass_n=6000, life_loss=60), 10, m.Recovery(life=5))  # recovery covers the loss: never dies
    assert died is None and p.life == 1


def test_the_balance_says_what_holds():
    pools = m.Pools(100, 50, 40)
    b = m.balance(m.Flow(life_normal=600), m.Recovery(life=12), pools)
    assert b["with_energy_shield"]["energy_shield"] == -10 and not b["energy_shield_holds"] and b["at_the_end"]["life"] == 2 and b["sustained"]
    assert not m.balance(m.Flow(life_normal=600), m.Recovery(life=9), pools)["sustained"]
    assert m.balance(m.Flow(life_normal_n=600), m.Recovery(), pools)["sustained"]


# ---------------------------------------------------------------- the scorer

NODES = ((19, [("life_regeneration_rate_per_minute_%", 120)]), (20, [("life_degeneration_%_per_minute_not_in_grace", 300)]),
         (21, [("base_maximum_energy_shield", 400)]), (22, [("self_bleed_duration_+%", -50)]))


def scorer(monkeypatch, nodes=NODES):
    return tl.scorer(monkeypatch, scenario=leech.Scenario(enemy_level=30), nodes=nodes)[0]


def light(window):
    enemy = bare(window)
    return replace(enemy, hit=replace(enemy.hit, damage=tuple((k, v / 20) for k, v in enemy.hit.damage)))


def test_the_score_is_unchanged_and_the_degeneration_of_the_build_counts_without_a_declaration(monkeypatch):
    sc = scorer(monkeypatch)
    b = build(nodes=(19, 20, 21))
    out = sc.score_dot_taken(b, bare())
    assert out.community.digest == sc.score(b, bare()).digest and out.rule == cs.RULE + "+leech" + ds.SUFFIX and out.sources == ()
    life = out.community.survival["life"]
    assert out.own["lost_per_second"]["life"] == life * 300 // 100 * 1 / 60 == pytest.approx(out.net["at_the_end"]["life"] * -1 + life * 0.02)
    assert not out.net["sustained"] and out.net["energy_shield_holds"]
    assert [c[1] for c in out.consumed] == ["life_degeneration_%_per_minute_not_in_grace"] and out.coverage > out.community.coverage
    assert out.without_hits["life_left"] == pytest.approx(life - 10 * (life * 0.05 - life * 0.02), rel=1e-3)
    plain = sc.score_dot_taken(build(nodes=(19, 21)), bare())
    assert plain.without_hits["life_left"] == life and plain.net["sustained"]
    # hits of a twentieth: with the degeneration they kill in a window that each of them alone survives
    soft = light(32.0)
    with_loss, alone = sc.score_dot_taken(b, soft).survival, sc.score_dot_taken(build(nodes=(19, 21)), soft).survival
    assert with_loss["died_at_s"] < 32 and alone["survives"] and sc.score_dot_taken(b, soft).without_hits["survives"]


def test_without_damage_over_time_the_timeline_is_the_one_of_the_leech_model(monkeypatch):
    sc = scorer(monkeypatch)
    for enemy in (bare(1.0), bare(), light(10.0), light(40.0)):
        out = sc.score_dot_taken(build(nodes=(19, 21)), enemy)
        old = out.community.survival["recovery"]["timeline"]
        assert out.survival["died_at_s"] == (None if old["died_at_s"] is None else pytest.approx(old["died_at_s"]))
        assert out.survival["life_left"] == pytest.approx(old["life_left"])


def test_a_declared_bleeding_and_ground_reach_the_pools(monkeypatch):
    sc = scorer(monkeypatch)
    sources = (m.Source("bleeding", 5, duration_s=4), m.Source("caustic_ground", 10))
    out = sc.score_dot_taken(build(nodes=(19, 21, 22)), bare(), m.Scenario(sources=sources))
    assert out.sources[0]["duration_s"] == 2 and [p["until_s"] for p in out.taken["phases"]] == [2, None]
    assert out.taken["by_channel"] == {"around": {"physical": 5}, "damage": {"chaos": 10}}
    assert out.pools["energy_shield"]["drained"] == 20 and out.pools["life"]["bypassing_energy_shield"] == 5
    assert out.without_hits["energy_shield_left"] == 400 - 20 * 10
    assert out.digest == sc.score_dot_taken(build(nodes=(19, 21, 22)), bare(), m.Scenario(sources=sources)).digest
    faster = sc.score_dot_taken(build(nodes=(19, 21, 22)), bare(), m.Scenario(sources=(m.Source("poison", 90),)))
    assert faster.survival["died_at_s"] <= out.survival["died_at_s"] and faster.without_hits["energy_shield_left"] == 400


def test_a_scorer_without_recovery_says_so_and_a_refused_build_stays_refused(monkeypatch):
    engine, costs = tcs.attack_engine(tl.ALL_V3, "v3")
    sc = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    out = sc.score_dot_taken(build(), bare(), m.Scenario(sources=(m.Source("burning_ground", 10),)))
    assert out.recovery is None and any("leech=" in n for n in out.not_modelled) and any("defence_stats" in n for n in out.not_modelled)
    assert out.taken["by_type"]["fire"] == pytest.approx(16)      # resistance -60 of the fixture
    assert sc.score_dot_taken(build(skill="nothing"), bare()).status == "refused"
    assert "skill buffs snapshot" in sc.score_dot_taken(build(), bare(), m.Scenario(skills=(("Berserk", 1),))).reasons[0]
    with pytest.raises(TypeError):
        sc.score_dot_taken(build(), bare(), {})


def test_buff_skills_give_their_own_loss(monkeypatch):
    sc = scorer(monkeypatch)
    sc.buffs = {"skills": {"Berserk": {"sets": [{"constants": {}, "levels": {
        "2": {"skill_base_life_loss_%_per_minute_per_rage_while_not_losing_rage_to_apply": 6}}}]}}}
    out = sc.score_dot_taken(build(), bare(), m.Scenario(skills=(("Berserk", 2),), counts={"per Rage": 10}))
    life = out.community.survival["life"]
    assert out.own["lost_per_second"]["life"] == life * 60 // 100 / 60
    assert sc.score_dot_taken(build(), bare(), m.Scenario(skills=(("Berserk", 3),))).status == "refused"


def test_damage_taken_stats_come_from_the_defence_model():
    from pob2opt.combat.damage_replay import DamageReplay
    args = tcs.sets(attack=True, mut=lambda d: d.update(schema="catalog.typed_damage/3", supports_catalog="v2", supports=[], crit=[
        {"effect_id": "fire", "level": 1, "part": 1, "attack_raw": 0, "spell_raw": 0, "crit_raw": None}]) or d["weapons"].append(
        {**tcs.BOW, "base_id": "bow2", "weapon_row": 1, "base_row": 4}))
    pas, gears = tcs.passive_snapshot(*tcs.NODES), tcs.gear2()
    engine = DamageReplay(*args, passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)), conversions=tcs.conversions2(),
                          class_base=tcs.class_with(tcs.camp.SNAPSHOT), round3=True, defence_stats=True)
    sc = cs.ClientScorer(engine, args[0], None, {"damage": "t"}, cs.THRESHOLD)
    seen = {}
    real = sc._score
    from types import SimpleNamespace

    def spy(b, e, probe=None):
        got = real(b, e, probe)
        probe["taken_sums"] = SimpleNamespace(taken_inc={"fire": 25}, taken_more={"fire": 1.2})
        seen.update(probe)
        return got
    sc._score = spy
    out = sc.score_dot_taken(build(), bare(), m.Scenario(sources=(m.Source("burning_ground", 10),)))
    assert out.taken["by_type"]["fire"] == pytest.approx(16 * 1.25 * 1.2) and not any("defence_stats" in n for n in out.not_modelled)


# ---------------------------------------------------------------- the coverage claims

def test_only_what_the_build_supplies_is_modeled():
    got = m.claims()
    assert {s for s, c in got.items() if c[0] == "modeled"} == {"life_degeneration_%_per_minute_not_in_grace", "energy_shield_lost_per_minute_%"}
    assert got["self_bleed_duration_+%"][0] == got["immune_to_poison"][0] == "modeled_declared"
    assert got["mana_degeneration_per_minute_%"][0] == got["base_damage_taken_+%"][0] == "partial"
    assert HALF not in got and not any("removed_from_mana" in s for s in got) and not set(m.SKILL_STATS) & set(got)
    assert all(c[0] == "partial" and c[2] for c in m.skill_claims().values())


def test_a_claim_never_lowers_a_status():
    claim = ("modeled_declared", "r", "")
    assert m.better(("missing", "", "why"), claim) == claim and m.better(("modeled", "x", ""), claim)[0] == "modeled"
    assert m.better(("ignored", "", ""), claim)[0] == "ignored" and m.better(("missing", "", "why"), None) == ("missing", "", "why")


def test_a_scenario_refuses_what_the_model_does_not_read():
    for bad in ({"conditions": {"while Sprintin"}}, {"counts": {"per Endurance": 3}}, {"stats": (("x", "no_such_stat", 1),)},
                {"skills": (("Berserk", 1), ("Berserk", 2))}):
        with pytest.raises(ValueError):
            m.Scenario(**bad)
    m.Scenario(conditions={"while Sprinting", "on Low Life"}, counts={"per Entropic Wasting": 2, "per Rage": 0},
               stats=(("x", "self_poison_duration_+%", 1),), skills=(("Berserk", 1), ("Berserk", 1)))


def _dies(stats=(), life=1000, mana=300, shield=400, resistance=0, reduction=0, rec=(20, 30, 20, 120, 4)):
    f = m.Facts(frozenset(), {}, life, mana, shield)
    inp = m.Inputs([("x", s, v) for s, v in dict(stats).items()], f)
    sources = (m.Source("ignite", 200, duration_s=4, every_s=5), m.Source("bleeding", 150, duration_s=3), m.Source("caustic_ground", 120))
    phases = m.plan(sources, m.Defence({t: resistance for t in m.TYPES[1:]}, reduction), inp, f)["phases"]
    return m.advance(m.Pools(life, mana, shield), phases, m.Recovery(*rec), 0, 1000) or 1000


def test_more_of_a_helpful_stat_never_shortens_the_survival():
    sweeps = [[_dies(**{k: v}) for v in values] for k, values in (
        ("life", (500, 1000, 2000)), ("mana", (0, 300, 900)), ("shield", (0, 100, 400, 1500)), ("resistance", (-60, 0, 40, 75)),
        ("reduction", (0, 20, 60)), ("rec", ((0, 0, 0, 0, 4), (20, 0, 0, 0, 4), (20, 30, 0, 0, 4), (20, 30, 20, 0, 4), (20, 30, 20, 120, 4))))]
    sweeps += [[_dies({stat: v}) for v in values] for stat, values in (
        ("debuff_time_passed_+%", (0, 20, 60)), ("base_self_ignite_duration_-%", (0, 40, 100)), ("base_avoid_ignite_%", (0, 50, 100)),
        ("self_bleed_duration_+%", (0, -50, -100)), ("ignite_effect_on_self_+%", (0, -30, -100)))]
    for row in sweeps:
        assert row == sorted(row) and row[0] < 1000
    assert all(row[-1] > row[0] for row in sweeps[:1] + sweeps[2:5] + sweeps[6:])


def test_life_regeneration_is_wasted_while_life_is_full_so_less_bypass_can_be_worse():
    def dies(bypass, regeneration):
        f = m.Facts(frozenset(), {}, 1000, 0, 1000)
        inp = m.Inputs([("x", "base_all_damage_bypass_energy_shield_%", bypass)], f)
        phases = m.plan((m.Source("burning_ground", 150),), m.Defence({}), inp, f)["phases"]
        return m.advance(m.Pools(1000, 0, 1000), phases, m.Recovery(regeneration), 0, 60)
    assert dies(20, 20) > dies(10, 20) and dies(20, 0) == pytest.approx(dies(10, 0))
