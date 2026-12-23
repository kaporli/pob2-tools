"""Damage over time rules (#315): the client's vocabulary and formulas. Synthetic snapshots; every expected value is stated."""
import math
import random
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_ailments as old  # noqa: E402
from test_client_score import ALL_V3, attack_engine, bare, build  # noqa: E402

from pob2opt.catalog import dot_rules as cat  # noqa: E402
from pob2opt.combat import ailments as am, dot_rules as dr  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

# Own words around the key fragments the catalog reads, not the client's text.
POPUPS = {"Recently": "the past 4 seconds", "Surpassing": "they cap at 100% chance", "Aggravate": "they deal 100% extra damage",
          "CrimsonAssault": "Duration is 1 second, 50% more"}


def text(stat):
    value = getattr(cat.VOCAB.get(stat), "value", 0)
    return f"{value}% chance to inflict" if value else f"text of {stat}"


CSD = "\n".join(f"\t1 {s}\n\t\tdescription\n\t\t1 \"{text(s)}\"" for s in cat.STATS)
SKILLS = [{"effect_id": "ContagionPlayer", "level": 20, "part": 1,
           "stats": {"base_chaos_damage_to_deal_per_minute": 6000, "base_decay_to_inflict_per_minute": 1200, cat.SPELL_FLAG: 1}},
          {"effect_id": "SoulrendPlayer", "level": 20, "part": 2,
           "stats": {cat.DECAY_CONSUME: 600, cat.DECAY_DAMAGE: 6000}}]
SUPPORTS = {
    "Ignite": {"allowed": [], "excluded": [], "added": [], "weapons": 0, "sets": 0, "levels": {"1": {"base_chance_to_inflict_bleeding_%": 50}}},
    "SpellOnly": {"allowed": ["Spell"], "excluded": [], "added": [], "weapons": 0, "sets": 0, "levels": {"1": {"faster_bleed_%": 50}}},
    "Mixed": {"allowed": [], "excluded": [], "added": [], "weapons": 0, "sets": 0, "levels": {"1": {"faster_bleed_%": 5, "hit_stat": 1}}},
}


def snapshot(**over):
    args = {"stat_ids": cat.STATS, "csd_text": CSD, "popups": POPUPS, "skills": SKILLS, "supports": SUPPORTS, **over}
    return cat.build(**args)


RULES = snapshot()["rules"]
AIL = old.snap()
LIMITS = SimpleNamespace(monster_max_resist=75)
SPELL = dr.Facts(types=frozenset({"Spell"}))


def attack(**kw):
    base = dict(types=frozenset({"Attack", "Melee"}), weapons=(("Weapon 1", "One Hand Axe"),))
    return dr.Facts(**{**base, **kw})


def rows(*pairs, source="amulet"):
    return [(source, s, v) for s, v in pairs]


def run(name, pairs, h, facts=SPELL, scenario=None, enemy=Enemy(), taken=F(0), source="amulet"):
    inp = dr.read(rows(*pairs, source=source), facts)
    out = dr.ailment(name, RULES, AIL, [(inp, h)], scenario or dr.Scenario(enemy_level=82), enemy, LIMITS, F(taken))
    out["used"] = {r.stat for r in inp.used}
    out["skipped"] = {s[1]: s[3] for s in inp.skipped}
    return out


HIT = old.hit([("physical", 100, 100)])  # one hit a second, no crit


# ---------------------------------------------------------------- the snapshot

def test_the_snapshot_reads_the_popup_rules_and_checks_the_percent_a_flag_states():
    assert RULES == {"recently_seconds": 4, "aggravated_extra_percent": 100, "crimson_assault_duration_seconds": 1,
                     "crimson_assault_more_percent": 50, "chance_cap_percent": 100}
    snap = snapshot()
    assert cat.load(snap, content_hash(snap))["skills"]["ContagionPlayer", 20, 1][cat.SPELL_FLAG] == 1
    with pytest.raises(ValueError, match="stale"):
        cat.load(snap, "0" * 64)
    with pytest.raises(ValueError, match="missing from the client"):
        snapshot(stat_ids=cat.STATS[1:])
    with pytest.raises(ValueError, match="no longer states 25%"):
        snapshot(csd_text=CSD.replace("25% chance", "30% chance"))
    with pytest.raises(ValueError, match="Surpassing"):
        snapshot(popups={**POPUPS, "Surpassing": "x"})


def test_line_endings_of_the_descriptions_do_not_matter():
    assert snapshot(csd_text=CSD.replace("\n", "\r\n"))["stats"] == snapshot()["stats"]


# ---------------------------------------------------------------- the same answers as the first model on its vocabulary

@pytest.mark.parametrize("name,pairs,ranges", [
    ("bleed", [("base_chance_to_inflict_bleeding_%", 35), ("ailment_chance_+%", 20), ("base_bleeding_effect_+%", 30)], [("physical", 80, 160)]),
    ("poison", [("base_chance_to_poison_on_hit_%", 60), ("number_of_additional_poison_stacks", 2), ("base_poison_duration_+%", 40),
                ("damaging_ailments_deal_damage_+%_faster", 10)], [("physical", 80, 160), ("chaos", 10, 20)]),
    ("ignite", [("base_chance_to_ignite_%", 5), ("ignite_duration_+%", 25), ("base_ignite_effect_+%", 50)], [("fire", 300, 900)]),
])
def test_it_gives_the_numbers_of_the_first_model_where_both_read_the_stats(name, pairs, ranges):
    h = old.hit(ranges, crit=F(1, 5), mult=F(5, 2), hit_chance=F(9, 10), rate=3)
    want = am.ailment(name, AIL, old.read(*pairs), h, am.Scenario(enemy_level=82), Enemy(), LIMITS)
    got = run(name, pairs, h)
    assert want["applies"] and got["applies"]
    assert got["dps"] == pytest.approx(want["dps"], rel=1e-11)
    assert (got["chance_per_hit"], got["duration_s"], got["concurrent"]) == (want["chance_per_hit"], want["duration_s"], want["concurrent"])


# ---------------------------------------------------------------- chance

def test_flammability_magnitude_scales_the_base_and_the_damage_part_and_more_multiplies():
    # 1000 fire over a threshold of 10000 x 20 = 2 percent, plus base 8 = 10. 50% increased and 30% more: 19.5. One hit in 10 s: no carry.
    h = old.hit([("fire", 1000, 1000)], rate=F(1, 10))
    pairs = [("base_chance_to_ignite_%", 8), ("ignite_chance_+%", 50), ("support_ignition_chance_to_ignite_+%_final", 30)]
    assert run("ignite", pairs, h)["chance_on_hit"] == F(39, 2)
    assert run("ignite", pairs + [("chance_to_ignite_is_doubled", 1)], h)["chance_on_hit"] == 39


def test_a_chance_is_read_only_for_its_kind_of_skill_and_the_weapon_that_carries_it():
    attack_stat = [("bleed_on_hit_with_attacks_%", 20)]
    assert run("bleed", attack_stat, HIT, attack())["chance_per_hit"] == F(1, 5)
    off = run("bleed", attack_stat, HIT)
    assert not off["applies"] and off["skipped"] == {"bleed_on_hit_with_attacks_%": "needs: attack"}
    local = [("local_chance_to_bleed_on_hit_25%", 1)]
    assert run("bleed", local, HIT, attack(), source="item:Weapon 1:x")["chance_per_hit"] == F(1, 4)
    assert not run("bleed", local, HIT, attack(), source="item:Weapon 2:x")["applies"]
    assert not run("bleed", local, HIT, SPELL, source="item:Weapon 1:x")["applies"]


def test_chance_of_a_critical_hit_adds_to_the_chance_on_hit_for_critical_hits_only():
    h = old.hit([("physical", 100, 100)], crit=F(1, 4), mult=2, rate=F(1, 10))
    out = run("bleed", [("base_chance_to_inflict_bleeding_%", 10), ("bleed_on_crit_%_with_attacks", 40)], h, attack())
    assert (out["chance_on_hit"], out["chance_on_crit"]) == (10, 50) and out["chance_per_hit"] == F(1, 5)
    # the instances: 0.75 x 10 at 100 damage, 0.25 x 50 at 200: (750 + 2500) / 20 = 162.5
    assert out["source_damage"] == F(325, 2)


def test_always_never_and_the_exchanged_base_chance():
    assert run("poison", [("global_poison_on_hit", 1)], HIT)["chance_per_hit"] == 1
    crit = old.hit([("physical", 100, 100)], crit=F(1, 4))
    assert run("poison", [("poison_on_critical_strike", 1)], crit)["chance_per_hit"] == F(1, 4)
    out = run("bleed", [("global_bleed_on_hit", 1), ("cannot_cause_bleeding", 1)], HIT)
    assert not out["applies"] and out["dps"] == 0 and out["used"] == {"cannot_cause_bleeding"}
    pairs = [("base_chance_to_poison_on_hit_%", 30), ("base_bleed_chance_is_poison_chance_instead", 1)]
    assert run("bleed", pairs, HIT)["chance_per_hit"] == F(3, 10)
    both = pairs + [("base_poison_chance_is_bleed_chance_instead", 1), ("base_chance_to_inflict_bleeding_%", 10)]
    assert run("poison", both, HIT)["chance_per_hit"] == F(1, 10) and run("bleed", both, HIT)["chance_per_hit"] == F(3, 10)


def test_chance_stops_at_100_percent_unless_a_stat_lets_poison_apply_more_than_once():
    pairs = [("base_chance_to_poison_on_hit_%", 250)]
    assert run("poison", pairs, HIT)["chance_per_hit"] == 1
    out = run("poison", pairs + [("chance_to_poison_on_hit_can_apply_multiple_stacks", 1), ("number_of_additional_poison_stacks", 20)], HIT)
    assert out["chance_per_hit"] == F(5, 2) and out["concurrent"] == 10 == out["active"]
    low = run("poison", [("base_chance_to_poison_on_hit_%", 50), ("chance_to_poison_on_hit_can_apply_multiple_stacks", 1)], HIT)
    assert "chance_to_poison_on_hit_can_apply_multiple_stacks" not in low["used"]  # below 100 percent it changes nothing


# ---------------------------------------------------------------- the strongest of several instances

def simulate(limit, hits, kinds, n=40000):
    """(instances active, their value) at random moments: hits at a steady pace, an instance alive for `hits` hits, the best `limit` count."""
    rng, held, value = random.Random(5), 0, 0.0
    for _ in range(n):
        alive = []
        for _ in range(math.floor(float(hits) + rng.random())):
            roll = rng.random()
            for share, chance, lo, hi in kinds:
                if roll < share:
                    alive += [float(lo + (hi - lo) * rng.random())] * (math.floor(chance) + (rng.random() < chance % 1))
                    break
                roll -= share
        alive = sorted(alive, reverse=True)[:limit]
        held, value = held + len(alive), value + sum(alive)
    return held / n, value / n


@pytest.mark.parametrize("limit, hits, kinds", [
    (1, 24, [(0.7, 0.1, 100, 100), (0.3, 1, 300, 300)]), (1, 7.7, [(0.5, 0.4, 100, 200), (0.3, 1, 300, 600)]),
    (3, 7.7, [(0.5, 0.4, 100, 200), (0.3, 1, 150, 600)]), (4, 6.5, [(0.5, 2.5, 100, 200), (0.3, 3.4, 150, 600)]),
    (None, 5, [(1, 0.5, 1, 3)]), (1, 0.5, [(1, 1, 1, 3)]), (11, 29, [(0.46, 1, 95, 5017), (0.54, 1, 285, 15051)])])
def test_the_expected_strongest_instances_agree_with_a_simulation(limit, hits, kinds):
    active, value = am.strongest(limit, F(str(hits)), [tuple(F(str(x)) for x in k) for k in kinds])
    held, total = simulate(limit, hits, kinds)
    assert float(active) == pytest.approx(held, rel=0.01) and float(value) == pytest.approx(total, rel=0.01)


def alternate(limit, window, kinds, n=40000):
    """(active, value) of strikes that alternate between the hands. window: hits an instance lasts; kinds: (chance, low, high) of each hand."""
    rng, held, value = random.Random(7), 0, 0.0
    for _ in range(n):
        alive, start = [], rng.randrange(len(kinds))
        for k in range(math.floor(window + rng.random())):
            chance, lo, hi = kinds[(start + k) % len(kinds)]
            alive += [lo + (hi - lo) * rng.random()] * (rng.random() < chance)
        alive = sorted(alive, reverse=True)[:limit]
        held, value = held + len(alive), value + sum(alive)
    return held / n, value / n


@pytest.mark.parametrize("limit, window, kinds", [
    (1, 8, [(0.5, 100, 200), (0.2, 300, 400)]), (2, 12, [(0.5, 100, 200), (0.2, 150, 400)]), (1, 6, [(1, 100, 100), (0.5, 50, 300)]),
    (3, 3, [(1, 100, 100), (1, 100, 100)]), (1, 1, [(1, 100, 100), (1, 100, 100)]), (2, 2.6, [(0.9, 100, 200), (0.6, 150, 400)]), (2, 4.4, [(0.7, 50, 90), (1, 60, 300)])])
def test_hands_that_strike_in_turn_agree_with_a_simulation(limit, window, kinds):
    active, value = am.strongest_of(limit, [(F(str(window)) / 2, [(F(1), *(F(str(x)) for x in k))]) for k in kinds])
    held, total = alternate(limit, window, kinds)
    assert float(active) == pytest.approx(held, rel=0.01) and float(value) == pytest.approx(total, rel=0.01)


def two_hands(name, pairs, first, second, scenario=None):
    """`run` for strikes that alternate: each hand strikes half of the time. first, second: [(stat, value)] of that hand's weapon."""
    sc, half = scenario or dr.Scenario(enemy_level=82), old.hit([("physical", 100, 100)], rate=F(1, 2))
    raw = rows(*pairs) + rows(*first, source="item:Weapon 1") + rows(*second, source="item:Weapon 2")
    hands = [(dr.read(raw, attack(weapons=(("Weapon 1", "One Hand Axe"), ("Weapon 2", "One Hand Axe")), hand=h)), half) for h in ("Weapon 1", "Weapon 2")]
    return dr.ailment(name, RULES, AIL, hands, sc, Enemy(), LIMITS, F(0))


def test_each_hand_inflicts_with_its_own_weapon_and_both_share_the_limit():
    bleed = ("local_chance_to_bleed_on_hit_%", 40)
    one = run("bleed", [bleed], HIT, attack(), source="item:Weapon 1")
    both, first, second = two_hands("bleed", [], [bleed], [bleed]), two_hands("bleed", [], [bleed], []), two_hands("bleed", [], [], [bleed])
    assert float(both["dps"]) == pytest.approx(float(one["dps"]), rel=1e-6) and both["chance_per_hit"] == one["chance_per_hit"]
    assert first["dps"] == second["dps"] < both["dps"] and first["chance_per_hit"] == F(1, 5)
    assert first["hands"][1]["reason"] == "no chance to inflict" and "reason" not in first["hands"][0]


def test_a_weapon_that_ignores_the_poison_limit_adds_its_poisons_to_the_limited_ones():
    sure, free = ("chance_to_poison_on_hit_%", 100), ("local_hits_with_this_weapon_ignore_poison_limit", 1)
    limited, mixed, free_both = (two_hands("poison", [sure], *x) for x in (([], []), ([free], []), ([free], [free])))
    assert (limited["active"], mixed["active"], free_both["active"]) == (1, 3, 4)


def dps(name, base, stat, values, h, facts=SPELL):
    return [run(name, base + ([(stat, v)] if v else []), h, facts)["dps"] for v in values]


def test_more_of_a_helpful_stat_never_lowers_the_damage():
    crits = [("physical", 100, 100)], [("chaos", 100, 100)], [("fire", 95, 5017)]
    bleed, poison = old.hit(crits[0], crit=F(3, 10), mult=3, rate=3), old.hit(crits[1], crit=F(3, 10), mult=3, rate=5)
    ignite = old.hit(crits[2], crit=F(54, 100), mult=3, rate=F(58, 10))
    recent = "ignites_you_inflict_deal_damage_+%_faster_per_ignite_inflicted_recently_up_to_200%"
    chance = [("base_chance_to_ignite_%", 10)]
    for out in (dps("bleed", [("bleed_on_crit_%_with_attacks", 100)], "base_chance_to_inflict_bleeding_%", (0, 1, 10, 50, 100), bleed, attack()),
                dps("poison", [("poison_on_critical_strike", 1)], "base_chance_to_poison_on_hit_%", (0, 1, 20, 100), poison),
                dps("ignite", [("always_ignite", 1)], "number_of_additional_ignites_allowed", range(30), ignite),
                dps("ignite", [("always_ignite", 1)], "faster_burn_%", (0, 5, 20, 100, 300), ignite),
                dps("ignite", chance, "ignite_duration_+%", (0, 5, 20, 100, 300), ignite),
                dps("ignite", chance, recent, range(0, 12, 2), ignite)):
        assert all(b >= a * (1 - F(1, 10 ** 11)) for a, b in zip(out, out[1:])) and out[-1] > out[0]


@pytest.mark.parametrize("seed", range(4))
def test_a_random_build_never_loses_damage_from_one_more_helpful_stat(seed):
    rng = random.Random(seed)
    roles = {"chance", "chance_crit", "chance_inc", "chance_more", "magnitude_inc", "magnitude_crit", "magnitude_more", "duration_inc",
             "duration_more", "faster", "stacks_add"}
    good = [s for s, r in cat.VOCAB.items() if r.role in roles]
    source = {"ignite": ("fire", "base_chance_to_ignite_%"), "bleed": ("physical", "base_chance_to_inflict_bleeding_%"),
              "poison": ("chaos", "base_chance_to_poison_on_hit_%")}
    for _ in range(60):
        name = rng.choice(sorted(source))
        lo, base = rng.choice([10, 100]), [(source[name][1], rng.choice([5, 30, 100]))]
        base += [(s, rng.choice([5, 20, 60])) for s in rng.sample(good, rng.randint(0, 6))]
        h = old.hit([(source[name][0], lo, lo * rng.choice([1, 2, 50]))], crit=F(rng.choice([0, 5, 30, 80]), 100), mult=rng.choice([2, 3, 5]),
                    rate=F(rng.choice([1, 5, 30, 80]), 10), hit_chance=F(rng.choice([6, 10]), 10))
        stat, facts = rng.choice(good), rng.choice([attack(), SPELL])
        before, after = run(name, base, h, facts)["dps"], run(name, base + [(stat, 10)], h, facts)["dps"]
        assert after >= before * (1 - F(1, 10 ** 11)), (name, stat, base, h)


@pytest.mark.parametrize("stat, value", [("no_extra_bleeding_damage_while_moving", 1), ("bleeding_stacks_up_to_x_times", 2)])
def test_a_stat_that_takes_the_extra_damage_of_a_moving_target_away(stat, value):
    """100 physical, always bleeds, one hit in 8 s: 30 a second, 60 while the target moves or when Aggravated; 30 again with the stat."""
    h, moving = old.hit([("physical", 100, 100)], rate=F(1, 8)), dr.Scenario(enemy_level=82, moving=True)
    bleeds = [("global_bleed_on_hit", 1)]
    assert run("bleed", bleeds, h, scenario=moving)["dps"] == run("bleed", bleeds + [("aggravate_inflicted_bleeding", 1)], h)["dps"] == 60
    out = run("bleed", bleeds + [(stat, value)], h, scenario=moving)
    assert out["dps"] == 30 and stat in out["used"]
    assert run("bleed", bleeds + [("aggravate_inflicted_bleeding", 1), (stat, value)], h)["dps"] == 30
    first = am.Scenario(moving=True)
    inp = old.read(("base_chance_to_inflict_bleeding_%", 100), (stat, value))
    assert am.ailment("bleed", AIL, inp, h, first, Enemy(), LIMITS)["dps"] == 30


def test_faster_bleeding_can_lose_the_time_it_is_aggravated():
    """The one case where a helpful stat lowers the damage: a Bleeding that ends sooner has less time to be Aggravated by a later hit.
    100 physical, a hit a second, 5% to bleed, 10% to Aggravate the Bleeding that is there; the simulation keeps the strongest instance."""
    pairs = [("base_chance_to_inflict_bleeding_%", 5), ("base_aggravate_bleeding_on_attack_hit_chance_%", 10)]
    out, seen = [], []
    for faster in (0, 200):
        got = run("bleed", pairs + [("faster_bleed_%", faster)], old.hit([("physical", 100, 100)]), attack())
        out.append(float(got["dps"]))
        seconds, rng, alive, damage, n = 8 / (1 + faster / 100), random.Random(2), [], 0.0, 200000
        for t in range(n):  # one hit a second
            again = rng.random() < 0.1
            alive = [(end, aggravated or again) for end, aggravated in alive if end > t]
            if rng.random() < 0.05:
                alive.append((t + seconds, False))
            for fast in (False, True):  # 30 a second x faster while there is one, twice that while an Aggravated one is there
                damage += 30 * (1 + faster / 100) * max((min(end - t, 1) for end, aggravated in alive if aggravated or not fast), default=0)
        seen.append(damage / n)
    assert out[1] < out[0] and seen[1] < seen[0]
    assert out == pytest.approx(seen, rel=0.04)  # the model takes the later hits at a constant rate


# ---------------------------------------------------------------- magnitude, duration, faster

@pytest.mark.parametrize("percent, chance", [(49, F(1, 5)), (50, F(2, 5)), (149, F(2, 5)), (150, F(3, 5)), (-60, F(0))])
def test_increased_poison_chance_is_rounded_to_a_whole_multiplier_as_the_client_does(percent, chance):
    """0x27977e0 rounds (100 + x) / 100 before it multiplies; only the chances it adds up are multiplied, not those with attacks."""
    pairs = [("base_chance_to_poison_on_hit_%", 20), ("poison_chance_+%", percent)]
    assert run("poison", pairs, HIT)["chance_per_hit"] == chance
    with_attacks = run("poison", pairs + [("chance_to_poison_on_hit_with_attacks_%", 10)], HIT, attack())
    assert with_attacks["chance_per_hit"] == chance + F(1, 10)


def test_increased_magnitudes_add_and_more_magnitudes_multiply():
    pairs = [("global_bleed_on_hit", 1), ("ailment_effect_+%", 10), ("base_damaging_ailment_effect_+%", 20), ("base_bleeding_effect_+%", 20),
             ("support_deep_cuts_bleeding_effect_+%_final", 30), ("active_skill_bleeding_effect_+%_final", 50)]
    out = run("bleed", pairs, HIT)
    assert out["magnitude_factor"] == F(3, 2) * F(13, 10) * F(3, 2)
    assert out["dps"] == 100 * F(3, 10) * out["magnitude_factor"]


def test_each_family_of_more_stats_is_a_whole_percent():
    chance = ("base_chance_to_inflict_bleeding_%", 100)
    shared = [("active_skill_damaging_ailment_effect_+%_final", 13), ("support_swift_affliction_damaging_ailment_effect_+%_final", 13)]
    own = ("support_deep_cuts_bleeding_effect_+%_final", 13)
    assert run("bleed", [chance, *shared, own], HIT)["magnitude_factor"] == F(128, 100) * F(113, 100)  # 27.69 percent is 28
    assert run("bleed", [chance, own, ("keystone_crimson_assault", 1)], HIT)["magnitude_factor"] == F(170, 100)  # one family: 69.5 is 70
    longer = [("support_swift_affliction_skill_effect_and_damaging_ailment_duration_+%_final", -20),
              ("support_unending_ailments_all_ailment_duration_+%_final", 13)]
    assert run("bleed", [chance, *longer], HIT)["duration_s"] == 8 * F(90, 100)  # 0.904
    ignite = [("support_ignition_chance_to_ignite_+%_final", 13), ("active_skill_ignite_chance_+%_final", 13)]
    fire = old.hit([("fire", 100, 100)], rate=F(1, 100))
    base = run("ignite", [], fire)["chance_on_hit"]
    assert run("ignite", ignite, fire)["chance_on_hit"] == base * F(128, 100)
    assert run("ignite", [*ignite, ("chance_to_ignite_is_doubled", 1)], fire)["chance_on_hit"] == base * F(255, 100)  # 2.5538


def test_critical_hit_magnitude_joins_the_increases_of_critical_instances_only():
    # every hit is a crit for 200: 200 x 20% x (100 + 50 + 100)%; with no crit the stat does nothing
    pairs = [("global_poison_on_hit", 1), ("base_poison_effect_+%", 50), ("critical_hit_damaging_ailment_effect_+%", 100)]
    out = run("poison", pairs, old.hit([("physical", 100, 100)], crit=1, mult=2))
    assert out["dps"] == 200 * F(1, 5) * F(5, 2)
    none = run("poison", pairs, HIT)
    assert none["dps"] == 100 * F(1, 5) * F(3, 2) and "critical_hit_damaging_ailment_effect_+%" not in none["used"]


def test_faster_adds_up_raises_the_damage_and_shortens_the_duration():
    pairs = [("base_chance_to_poison_on_hit_%", 10), ("faster_poison_%", 15), ("damaging_ailments_deal_damage_+%_faster", 10)]
    slow = old.hit([("physical", 100, 100)], rate=F(1, 4))
    out = run("poison", pairs, slow)
    assert out["damage_rate_factor"] == F(5, 4) and out["duration_s"] == 4 / F(5, 4)
    assert out["dps"] == run("poison", pairs[:1], slow)["dps"]  # one instance at a time: the same total damage, sooner
    assert run("poison", pairs, HIT)["dps"] > run("poison", pairs[:1], HIT)["dps"]  # four hits in 4 s: less of it is replaced


def test_duration_more_multiplies_and_counted_rows_use_whole_steps():
    facts = dr.Facts(types=frozenset({"Spell"}), attributes={"Int": 155}, counts={"Power Charge": 3})
    pairs = [("global_poison_on_hit", 1), ("poison_duration_+%_with_over_150_intelligence", 10), ("poison_duration_+%_per_power_charge", 5),
             ("pathfinder_poison_duration_+%_final", 20)]
    assert run("poison", pairs, HIT, facts)["duration_s"] == 4 * F(5, 4) * F(6, 5)
    out = run("poison", pairs, HIT)
    assert out["skipped"] == {"poison_duration_+%_with_over_150_intelligence": "does not hold: 150 Intelligence",
                              "poison_duration_+%_per_power_charge": "fewer than 1 Power Charge"}
    # 155 Intelligence is 12 whole steps of 12
    assert run("bleed", [("global_bleed_on_hit", 1), ("bleed_duration_per_12_intelligence_+%", 1)], HIT, facts)["duration_s"] == 8 * F(112, 100)


def test_recently_rows_count_the_expected_events_of_four_seconds_up_to_their_cap():
    stat = "bleeding_magnitude_+%_for_each_time_you_have_hit_recently_up_to_50%"
    slow = old.hit([("physical", 100, 100)], rate=2, hit_chance=F(1, 2))  # 4 hits land in 4 seconds
    assert run("bleed", [("global_bleed_on_hit", 1), (stat, 3)], slow)["magnitude_factor"] == F(112, 100)
    assert run("bleed", [("global_bleed_on_hit", 1), (stat, 30)], slow)["magnitude_factor"] == F(3, 2)
    burn = "ignites_you_inflict_deal_damage_+%_faster_per_ignite_inflicted_recently_up_to_200%"
    out = run("ignite", [("always_ignite", 1), (burn, 10)], old.hit([("fire", 100, 100)], rate=5))
    assert out["damage_rate_factor"] == 3  # 20 ignites x 10 = 200


def test_a_condition_counts_only_when_the_caller_declares_it():
    pairs = [("global_poison_on_hit", 1), ("base_poison_effect_+%_while_poisoned", 40)]
    assert run("poison", pairs, HIT)["skipped"] == {"base_poison_effect_+%_while_poisoned": "condition not declared: while Poisoned"}
    held = dr.Facts(types=frozenset({"Spell"}), conditions=frozenset({"while Poisoned"}))
    assert run("poison", pairs, HIT, held)["magnitude_factor"] == F(7, 5)


# ---------------------------------------------------------------- instances, Aggravated, types

def test_the_client_starts_from_one_poison_and_doubles_the_sum():
    pairs = [("global_poison_on_hit", 1), ("number_of_additional_poison_stacks", 2), ("double_number_of_poison_you_can_inflict", 1)]
    out = run("poison", pairs, old.hit([("physical", 100, 100)], rate=10))
    assert out["max_stacks"] == 6 == out["active"] and "client: 1 plus" in out["max_stacks_basis"]  # 2 x 2 + 2
    dual = [("global_poison_on_hit", 1), ("number_of_additional_poison_stacks_while_dual_wielding", 1)]
    two = attack(weapons=(("Weapon 1", "Dagger"), ("Weapon 2", "Dagger")))
    assert run("poison", dual, HIT, two)["max_stacks"] == 2 and run("poison", dual, HIT, attack())["max_stacks"] == 1
    one = [("global_poison_on_hit", 1), ("number_of_additional_poison_stacks", 5), ("cannot_poison_enemies_poisoned_by_non_necrotic_poison", 1)]
    assert run("poison", one, HIT)["max_stacks"] == 1


def test_aggravated_bleeding_deals_the_moving_damage_unless_the_target_moves_already():
    base = [("global_bleed_on_hit", 1)]
    plain = run("bleed", base, HIT)["dps"]
    always = base + [("aggravate_inflicted_bleeding", 1)]
    assert run("bleed", always, HIT)["dps"] == 2 * plain
    moving = dr.Scenario(moving=True)
    assert run("bleed", always, HIT, scenario=moving)["dps"] == 2 * plain
    # a 25% chance per hit, one hit a second, 8 seconds: x = 2, the share is 1 - (1 - e^-2) / 2
    out = run("bleed", base + [("base_aggravate_bleeding_on_attack_hit_chance_%", 25)], HIT, attack())
    assert float(out["aggravated_share"]) == pytest.approx(1 - (1 - math.exp(-2)) / 2)
    assert float(out["dps"]) == pytest.approx(float(plain * (1 + out["aggravated_share"])))


def test_crimson_assault_is_aggravated_one_second_and_half_as_much_again():
    out = run("bleed", [("global_bleed_on_hit", 1), ("keystone_crimson_assault", 1)], HIT)
    assert out["duration_s"] == 1 and out["magnitude_factor"] == F(3, 2) and out["dps"] == 100 * F(3, 10) * F(3, 2) * 2


def test_contributing_types_are_added_and_removed_and_the_dealt_type_meets_its_resistance():
    h = old.hit([("physical", 100, 100), ("chaos", 50, 50), ("cold", 30, 30)])
    pairs = [("global_poison_on_hit", 1), ("base_cold_damage_can_poison", 1), ("physical_damage_cannot_poison", 1)]
    out = run("poison", pairs, h)
    assert out["source_types"] == ["cold", "chaos"] and out["source_damage"] == 80
    enemy = Enemy(resistances=(("fire", 50), ("chaos", 20)))
    burn = [("always_ignite", 1), ("base_ignite_deals_chaos_instead", 1)]
    fire = old.hit([("fire", 100, 100)])
    assert run("ignite", burn, fire, enemy=enemy)["dps"] == 100 * F(1, 5) * F(4, 5)
    assert run("ignite", burn[:1], fire, enemy=enemy)["dps"] == 100 * F(1, 5) * F(1, 2)


# ---------------------------------------------------------------- Withered, skill damage over time, Decay

def wither(pairs, h=HIT, facts=SPELL, **kw):
    return dr.withered(AIL, AIL["rules"], [(dr.read(rows(*pairs), facts), h)], dr.Scenario(enemy_level=82, **kw))[0]


def test_withered_stacks_are_kept_up_by_the_hits_or_declared_and_scale_with_the_magnitude():
    chance = [("withered_on_hit_for_4_seconds_%_chance", 50)]
    assert wither(chance)["stacks"] == 2 and wither(chance)["percent"] == 10  # 0.5 a second x 4 s, 5 percent each
    assert wither(chance + [("withered_magnitude_+%", 20)])["percent"] == 12
    assert wither(chance, old.hit([("physical", 1, 1)], rate=50))["stacks"] == 10
    assert wither(chance + [("wither_never_expires", 1)])["stacks"] == 10 and wither([("wither_never_expires", 1)])["stacks"] == 0
    assert wither([("withered_magnitude_+%", 20)], withered=5)["percent"] == 30
    with pytest.raises(ValueError, match="0 to 10"):
        wither([], withered=11)


def test_withered_from_chaos_damage_follows_the_ailment_threshold_and_may_surpass_100_percent():
    # 10000 chaos over a threshold of 10000 at 150 percent: 1 stack a hit, 1.5 when the chance can surpass 100 percent; 2 seconds each
    pairs = [("withered_on_hit_chance_%_for_every_100%_target_ailment_threshold_dealt_as_chaos_damage", 150),
             ("support_withered_base_duration_ms", 2000)]
    h = old.hit([("chaos", 10000, 10000)])
    assert wither(pairs, h)["stacks"] == 2 and wither(pairs + [("wither_on_hit_chance_rollovercapped", 1)], h)["stacks"] == 3


def test_skill_damage_over_time_adds_increases_adds_multipliers_and_multiplies_more():
    stats = {"base_fire_damage_to_deal_per_minute": 6000, cat.SPELL_FLAG: 1}
    pairs = [("damage_over_time_+%", 10), ("fire_damage_+%", 20), ("elemental_damage_+%", 10), ("spell_damage_+%", 10),
             ("projectile_damage_+%", 99), ("cold_damage_+%", 99), ("dot_multiplier_+", 20), ("fire_dot_multiplier_+", 30),
             ("support_rapid_decay_damage_over_time_+%_final", 30)]
    inp = dr.read(rows(*pairs), SPELL)
    out, = dr.skill_dot(("x", 1, 1), stats, inp, Enemy(resistances=(("fire", 50),)), LIMITS, F(10))
    assert out["dps"] == 100 * F(3, 2) * F(3, 2) * F(13, 10) * F(1, 2) * F(11, 10)
    assert {r.stat for r in inp.used} == {p[0] for p in pairs} - {"projectile_damage_+%", "cold_damage_+%"}
    stopped = dr.read(rows(("base_deal_no_damage_over_time", 1)), SPELL)
    assert dr.skill_dot(("x", 1, 1), stats, stopped, Enemy(), LIMITS, F(0)) == [] and len(stopped.used) == 1


def test_decay_is_consumed_up_to_the_capacity_and_life_scales_what_is_inflicted():
    facts = dr.Facts(types=frozenset({"Spell"}), life=1250)
    source = dr.read(rows(("decay_inflicted_+%", 10), ("decay_inflicted_+%_per_100_max_life", 2)), facts)
    spender = dr.read([], facts)
    skills = [(("a", 1, 1), {cat.DECAY_INFLICT: 600}, source, True), (("b", 1, 1), {cat.DECAY_CONSUME: 6000, cat.DECAY_DAMAGE: 12000}, spender, False)]
    out = dr.decay(skills, HIT, Enemy(), LIMITS, F(0))
    # 10 a second x (100 + 10 + 24)% = 13.4 of a capacity of 100, 2 damage each
    assert out["inflicted_per_second"] == F(67, 5) and out["dps"] == F(134, 5) and len(source.used) == 2
    source.used.clear()
    skills[1][1][cat.DECAY_CONSUME] = 60
    assert dr.decay(skills, HIT, Enemy(), LIMITS, F(0))["consumed_per_second"] == 1 and not source.used
    assert dr.decay([(("a", 1, 1), {}, source, True)], HIT, Enemy(), LIMITS, F(0)) is None


# ---------------------------------------------------------------- the scorer

def scorer(engine_supports=(), **over):
    engine, costs = attack_engine((*ALL_V3, *engine_supports), "v3")
    sc = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, ailments=AIL)
    snap = snapshot(**over)
    sc.dot_rules = cat.load(snap, content_hash(snap))
    return sc


def declared(*pairs):
    return tuple(("declared", s, v) for s, v in pairs)


def test_the_score_is_the_hit_plus_the_parts_and_leaves_the_community_score_alone():
    sc = scorer()
    plain = sc.score(build(), bare())
    out = sc.score_dot(build(), bare(), dr.Scenario(stats=declared(("base_chance_to_inflict_bleeding_%", 10), ("damage_over_time_+%", 20),
                                                                   ("base_ignite_effect_+%", 5)),
                                                    dot_skills=(("ContagionPlayer", 20),)))
    assert out.status == "scored" and out.community.digest == plain.digest and out.rule == cs.RULE + "+dot-rules"
    assert out.dot_dps == 120 and out.ailment_dps == out.ailments["bleed"]["dps"] > 0 and out.decay_dps == 0
    assert out.dps == plain.dps + out.ailment_dps + 120 and out.digest
    assert [c[1] for c in out.consumed] == ["base_chance_to_inflict_bleeding_%", "damage_over_time_+%"]
    assert ("declared", "base_ignite_effect_+%", 5, "changed no number here") in out.skipped


def test_a_stat_set_that_deals_no_damage_has_no_damage_over_time_either():
    sc = scorer()
    listed = dr.Scenario(dot_skills=(("ContagionPlayer", 20),))
    sc.replay.no_damage = {"ContagionPlayer": [False, True]}
    assert sc.score_dot(build(), bare(), listed).dot_dps == 100
    sc.replay.no_damage = {"ContagionPlayer": [True, False]}
    out = sc.score_dot(build(), bare(), listed)
    assert out.status == "refused" and "ContagionPlayer stat set 1 deals no damage" in out.reasons[0]
    decay = [{"effect_id": "ContagionPlayer", "level": 20, "part": 1, "stats": {"base_decay_inflicted_on_hit": 10}}]
    sc = scorer(skills=decay)
    sc.replay.no_damage = {"ContagionPlayer": [True]}  # it only gives Decay to other hits
    assert sc.score_dot(build(), bare(), listed).status == "scored"


def test_a_support_with_only_ailment_stats_is_read_here_and_refused_when_it_cannot_support_the_skill():
    sc = scorer()
    assert sc.score(build(supports=(("Ignite", 1),)), bare()).status == "refused"
    out = sc.score_dot(build(supports=(("Ignite", 1),)), bare(), dr.Scenario())
    assert out.status == "scored" and out.supports == (("Ignite", 1),) and out.ailments["bleed"]["chance_per_hit"] == F(1, 2)
    assert out.coverage >= out.coverage_before
    for name, why in (("SpellOnly", "cannot support fire"), ("Mixed", "stats not read: hit_stat")):
        bad = sc.score_dot(build(supports=((name, 1),)), bare(), dr.Scenario())
        assert bad.status == "refused" and why in bad.reasons[0] and bad.dps is None


def test_more_damage_that_reaches_hits_reaches_skill_damage_over_time():
    """#388: 100 a second, 50 percent increased, 30 percent more is 195 (0x26d6d30). Spell and projectile multipliers need the skill's flag."""
    stats = {"base_physical_damage_to_deal_per_minute": 6000}

    def dps(pairs, stats=stats):
        return dr.skill_dot(("x", 1, 1), stats, dr.read(rows(*pairs), SPELL), Enemy(), LIMITS, F(0))[0]["dps"]
    inc = ("damage_over_time_+%", 50)
    assert dps([inc, ("support_deliberation_damage_+%_final", 30)]) == dps([inc, ("support_brutality_physical_damage_+%_final", 30)]) == 195
    wand = [inc, ("wand_mod_all_spell_damage_+%_final", 30)]
    assert dps(wand) == 150 and dps(wand, {**stats, cat.SPELL_FLAG: 1}) == 195
    pair = [("support_cold_and_fire_damage_+%_final", 30)]
    assert dps(pair) == 100 and dps(pair, {"base_fire_damage_to_deal_per_minute": 6000}) == 130


def test_a_support_that_also_changes_the_hit_is_never_taken_out_of_the_hit():
    record = {**SUPPORTS["Ignite"], "levels": {"1": {"support_deliberation_damage_+%_final": 30}}}
    assert dr.support_route(record) == ("refused", "changes the hit too: support_deliberation_damage_+%_final")


def test_a_support_counts_once():
    sc = scorer()
    out = sc.score_dot(build(supports=(("Ignite", 1), ("Ignite", 1))), bare(), dr.Scenario())
    assert out.status == "refused" and "support Ignite: listed twice" in out.reasons and out.dps is None
    out = sc.score_dot(build(supports=(("Ignite", 1),)), bare(), dr.Scenario(stats=(("support:Ignite", "faster_bleed_%", 5),)))
    assert out.status == "refused" and "support Ignite: in the build and in Scenario.stats" in out.reasons


def test_another_part_of_the_main_skill_gets_its_supports_and_another_skill_does_not():
    dots = [{"effect_id": e, "level": 1, "part": p, "stats": {"base_chaos_damage_to_deal_per_minute": 6000}} for e, p in (("fire", 2), ("Else", 1))]
    more = {"More": {**SUPPORTS["Ignite"], "levels": {"1": {"support_rapid_decay_damage_over_time_+%_final": 30}}}}
    sc = scorer(skills=dots, supports=more)
    out = sc.score_dot(build(supports=(("More", 1),)), bare(), dr.Scenario(dot_skills=(("fire", 1, 2), ("Else", 1))))
    assert [d["dps"] for d in out.dots] == [130, 100]


def test_what_the_parts_of_a_skill_share_counts_once():
    stat = "base_chaos_damage_to_deal_per_minute"
    dots = [{"effect_id": "Wall", "level": 1, "part": p, "stats": {stat: v}} for p, v in ((1, 6000), (2, 6000), (3, 9000))]
    out = scorer(skills=dots).score_dot(build(), bare(), dr.Scenario(dot_skills=(("Wall", 1), ("Wall", 1, 2), ("Wall", 1, 3))))
    assert [d["dps"] for d in out.dots] == [100, 50] and out.dot_dps == 150  # part 3 holds 3000 of its own


def test_refusals_state_what_is_missing():
    sc = scorer()
    out = sc.score_dot(build(), bare(), dr.Scenario(dot_skills=(("Nothing", 1),)))
    assert out.status == "refused" and "no damage over time stats for Nothing" in out.reasons[0]
    out = sc.score_dot(build(), bare(), dr.Scenario(stats=declared(("all_damage_can_ignite", 1))))
    assert out.status == "refused" and "enemy level" in out.reasons[0]
    twice = dr.Scenario(dot_skills=(("ContagionPlayer", 20), ("ContagionPlayer", 20, 1)))
    assert sc.score_dot(build(), bare(), twice).status == "refused"
    sc.dot_rules = None
    with pytest.raises(ValueError, match="dot_rules"):
        sc.score_dot(build(), bare(), dr.Scenario())


# ---------------------------------------------------------------- claims

def test_a_stat_counts_as_modeled_only_when_the_build_alone_settles_it():
    c = dr.claims()
    assert c["base_poison_effect_+%"][0] == c["poison_duration_+%_with_over_150_intelligence"][0] == "modeled"
    assert c["bleed_on_hit_with_attacks_%"][0] == c["local_poison_on_hit_%"][0] == "partial"  # some attacks are refused
    assert c["poison_duration_+%_per_power_charge"][0] == c["base_poison_effect_+%_while_poisoned"][0] == "modeled_declared"
    assert all(status in ("modeled", "modeled_declared", "partial") and (status == "modeled" or why) for status, _, why in c.values())


def test_a_stat_of_all_ailments_is_partial_until_the_elemental_model_reads_it_too(monkeypatch):
    from pob2opt.catalog import elemental_ailments
    from pob2opt.combat import elemental
    both, half = "ailment_chance_+%", "ailment_effect_+%"
    assert dr.ALSO_ELEMENTAL <= set(cat.VOCAB)
    # A model without claims of its own: its vocabulary counts.
    for name in ("claims", "skill_claims"):
        monkeypatch.delattr(elemental, name, raising=False)
    monkeypatch.setattr(elemental_ailments, "VOCAB", {both: None})
    c = dr.claims()
    assert c[both][0] == "modeled" and c[half][0] == "partial" and c[half][2] == dr.HALF
    assert dr.skill_claims(("Spell",), True, (both, half))[half][0] == "partial"
    # With claims: they count, and a stat declared there stays partial.
    monkeypatch.setattr(elemental, "claims", lambda: {half: "x"}, raising=False)
    monkeypatch.setattr(elemental, "skill_claims", lambda: {both: "x"}, raising=False)
    c = dr.claims()
    assert c[both][0] == "partial" and c[half][0] == "modeled"
    assert dr.skill_claims(("Spell",), True, (both, half))[both][0] == "modeled"
    assert c["base_poison_effect_+%"][0] == "modeled"  # poison's own stat needs no second model
    assert dr.claims("supports")[both][0] == dr.claims("supports")[half][0] == "partial"  # it reads no support stats


# Stats read in full for the damaging ailments, `partial` or not for the elemental ones.
READ = sorted(s for s in cat.VOCAB if s in dr.claims())


@pytest.mark.parametrize("stat", READ)
def test_every_claimed_stat_changes_the_score(stat):
    """The claim's own test: with the stat the total differs from without it, in at least one setting. A stat for one kind of skill is read
    for that kind, a weapon's own for the hand that holds it."""
    rule = cat.VOCAB[stat]
    local, main = rule.scope == "weapon", {"bow": "Bow", "one handed attack": "One Hand Axe"}.get(rule.scope, "Wand")
    kinds = {"Projectile", "Melee", "Fire", "Cold", "Lightning", "Physical"} | {"Attack" if local or "attack" in rule.scope or rule.scope == "bow" else "Spell"}
    facts = dict(types=frozenset(kinds), hand="Weapon 2" if local else "Weapon 1", attributes={"Int": 200, "Dex": 100}, life=1000, rarity="Rare",
                 weapons=(("Weapon 1", main), ("Weapon 2", "Wand")),
                 shield=True, counts={k: 100 for k in dr.DECLARED_COUNTS}, conditions=frozenset({rule.when}))
    ranges = [(t, 100, 200) for t in am.TYPES]
    low = {"base_chance_to_ignite_%": 5, "base_chance_to_inflict_bleeding_%": 7, "base_chance_to_poison_on_hit_%": 20,
           "number_of_additional_poison_stacks": 1, "withered_on_hit_for_4_seconds_%_chance": 20, "withered_on_hit_chance_%": 5,
           "base_decay_inflicted_on_hit": 5}
    high = {**low, "base_chance_to_poison_on_hit_%": 150, "withered_on_hit_chance_%": 150}
    skill = {s: 6000 for s in cat.SKILL_DOT} | {cat.SPELL_FLAG: 1, cat.PROJECTILE_FLAG: 1, cat.DECAY_CONSUME: 60000, cat.DECAY_DAMAGE: 6000}

    def total(pairs, rate):
        inp = dr.read(rows(*pairs, source="item:Weapon 2" if local else "amulet"), dr.Facts(**facts))
        h, sc = old.hit(ranges, crit=F(1, 4), rate=rate), dr.Scenario(enemy_level=82, moving=rule.role == "no_moving")
        w, _ = dr.withered(AIL, AIL["rules"], [(inp, h)], sc)
        parts = [dr.ailment(n, RULES, AIL, [(inp, h)], sc, Enemy(resistances=(("fire", 40),)), LIMITS, w["percent"])["dps"] for n in dr.AILMENTS]
        parts += [d["dps"] for d in dr.skill_dot(("s", 1, 1), skill, inp, Enemy(), LIMITS, w["percent"])]
        return sum(parts) + dr.decay([(("s", 1, 1), skill, inp, True)], h, Enemy(), LIMITS, w["percent"])["dps"]
    value = 60 if rule.role == "chance_whole" else 30  # under 50 the client's rounding gives no change
    assert any(total(list(b.items()), r) != total(list({**b, stat: value}.items()), r) for b in (low, high) for r in (F(1, 10), 3))


def test_a_skill_stat_is_modeled_when_the_skills_own_type_settles_it():
    first = ("bleed_on_hit_with_attacks_%", "spells_chance_to_poison_on_hit_%", "local_poison_on_hit_%")
    own = dr.skill_claims(("Attack", "Melee"), True, first)
    assert own["bleed_on_hit_with_attacks_%"][0] == "modeled" and own["global_bleed_on_hit"][0] == "partial"  # the second is on a later part
    assert own["base_chaos_damage_to_deal_per_minute"][0] == "modeled_declared"
    assert own["spells_chance_to_poison_on_hit_%"][0] == own["local_poison_on_hit_%"][0] == "partial"
    beside = dr.skill_claims(("Spell",), False, ())
    assert beside["base_chaos_damage_to_deal_per_minute"][0] == "modeled_declared" and "base_ignite_effect_+%" not in beside


def test_support_routes_name_the_reason():
    record = SUPPORTS["Ignite"]
    assert dr.support_route(record) == ("split", "")
    assert dr.support_route({**record, "weapons": 1})[1] == "weapon restriction"
    assert dr.support_route({**record, "added": ["Triggered"]})[1] == "added skill types: Triggered"
    assert dr.support_route({**record, "added": ["Duration", "SupportedByX"]})[0] == "split"
    assert dr.support_route(SUPPORTS["Mixed"]) == ("refused", "stats not read: hit_stat")


def test_the_formula_check_reports_a_stat_its_function_does_not_read(tmp_path):
    import json
    import sqlite3

    import check_dot_formulas as cf
    path = tmp_path / "table.json"
    path.write_text(json.dumps({"one": {"rva": "0x10", "stats": [cat.STATS[0]]}, "two": {"rva": "0x20", "stats": list(cat.STATS[1:3])}}))
    table = cf.load(path)
    assert table["one"] == (16, (cat.STATS[0],))
    db = sqlite3.connect(":memory:")
    db.execute("create table stats (idx, id, status)")
    db.execute("create table refs (stat, func)")
    db.executemany("insert into stats values (?, ?, 'read in code')", list(enumerate(cat.STATS)))
    db.executemany("insert into refs values (?, ?)", [(0, 16), (1, 32), (2, 32)])
    assert not any(f["missing"] for f in cf.check(db, table)["formulas"].values())
    db.execute("delete from refs where func = 16")
    assert [t for t, f in cf.check(db, table)["formulas"].items() if f["missing"]] == ["one"]


def test_a_keystone_flag_counts_in_the_coverage_of_the_score():
    """The hit model lists a keystone it does not read as an unapplied row under the stat's own id."""
    from pob2opt.catalog.dot_rules import VOCAB
    from pob2opt.evaluation.dot_score import ROW_NAMES
    assert all(s in ROW_NAMES[s] for s in VOCAB if s.startswith("keystone_"))


def test_uptime_weights_the_whole_score_and_keeps_what_it_does_not_read():
    from pob2opt.combat import uptime
    from pob2opt.combat.charges import ChargeMethod
    from test_charge_generators import snap
    sc = scorer()
    sc.uptime = snap()
    stats = dr.Scenario(enemy_level=82, stats=declared(("base_chance_to_poison_on_hit_%", 100), ("faster_poison_%_per_current_rage", 10)))
    plain, raging = (sc.score_dot(build(counts=c), bare(), stats) for c in ({}, {"per Rage": 10}))
    assert raging.dps > plain.dps
    for score, counts in ((plain, {}), (raging, {"per Rage": 10})):
        got = sc.score_dot_uptime(build(counts=counts), bare(), stats, uptime.Scenario(10))
        assert got.weighted_dps == pytest.approx(float(score.dps)) and got.not_modelled == ("per Rage",)
    frenzy = dr.Scenario(enemy_level=82, stats=declared(("base_chance_to_poison_on_hit_%", 100), ("poison_effect_+%_per_frenzy_charge", 20)))
    none, three = (float(sc.score_dot(build(counts={"per Frenzy Charge": n}), bare(), frenzy).dps) for n in (0, 3))
    got = sc.score_dot_uptime(build(), bare(), frenzy, uptime.Scenario(10, charges={"frenzy": 3}))
    assert none < three == pytest.approx(got.weighted_dps)
    refused = sc.score_dot_uptime(build(charges=ChargeMethod("pob-community-v2", 3)), bare(), frenzy, uptime.Scenario(10))
    assert refused.weighted_dps is None and "charge method" in refused.reasons[0]


def test_two_bows_strike_in_turn_in_the_whole_score():
    """Each hand has its own weapon, rate and share of the time; the ailment damage lies between the two bows alone."""
    from test_chayula_engine import HANDS, two_bows
    sc, sure = scorer(), dr.Scenario(enemy_level=82, stats=declared(("base_chance_to_poison_on_hit_%", 40)))
    both = two_bows()
    turned = replace(both, items=tuple({**i, "slot": {"Weapon 1": "Weapon 2", "Weapon 2": "Weapon 1"}.get(i["slot"], i["slot"])} for i in both.items))
    first, second, dual, swapped = (sc.score_dot(b, bare(), sure) for b in (
        replace(both, items=both.items[:1]), replace(turned, items=turned.items[1:]), replace(both, hands=HANDS), replace(turned, hands=HANDS)))
    assert {x.status for x in (first, second, dual, swapped)} == {"scored"} and first.hit_dps != second.hit_dps
    low, high = sorted((first.ailment_dps, second.ailment_dps))
    assert low < dual.ailment_dps < high and dual.dps == pytest.approx(float(swapped.dps))
    rates = [F(x.community.rate) for x in (first, second)]
    held = [x.ailments["poison"]["chance_per_hit"] for x in (first, second, dual)]
    assert held[0] == held[1] == held[2] and F(dual.community.rate) == pytest.approx(float(2 / sum(1 / r for r in rates)))
