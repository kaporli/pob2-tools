"""Glory and the uptime of a banner (#333, opt-in: `ClientScorer.score_banner`).

A banner costs Glory, which the banner skill earns while the character attacks, and stands for its skill effect duration. This module
gives the Glory per second and the cycle of placing the same banner again and again. The buff of the banner itself is read by
`combat.buffs`; the numbers come from the skill's own stats, the build's stats and the client's Glory text (`catalog.client_values`).
The rules and the model choices are in docs/specs/deployables.md.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from ..catalog import client_values, client_values_pinned
from . import skill_timing_mods as tm

READER = "combat/banners.py (opt-in banner model, score_banner)"
REQUIRED = "active_skill_requires_X_glory"
REQUIRED_FINAL = "support_glory_required_+%_final"
REQUIRED_INC = "difficulty_of_meeting_conditional_requirement_+%"
PER_ATTACK_HIT = "active_skill_generates_mp_%_glory_per_attack_hit"
UNIQUE_FINAL = "glory_generated_from_unique_monsters_+%_final"
BASE_DURATION = "base_skill_effect_duration"
GENERATION = ("glory_generation_+%", "glory_generation_+%_for_banners")
PER_SECOND = "banners_gain_X_glory_per_second"
ON_EXPIRY = "on_banner_expiry_recover_%_of_required_glory"
DURATION = ("banner_duration_+%", "skill_effect_duration_+%")
EFFECT = ("banner_aura_effect_+%", "war_banner_aura_effect_+%")  # applied by combat.buffs

_KIND = "read only for a banner skill"
PARTIAL_MOD_STATS = {s: _KIND for s in ("glory_generation_+%", GENERATION[1], PER_SECOND, ON_EXPIRY, DURATION[0], *EFFECT)}
# The own stats of a banner whose buff changes the dps of an attack. The buffs of the other two banners change no dps.
SKILL_STATS = {"WarBannerPlayer": (REQUIRED, PER_ATTACK_HIT, BASE_DURATION, "base_skill_buff_attack_damage_+%_final_to_apply",
                                   "base_skill_buff_banner_accuracy_+%_to_apply", "base_skill_buff_banner_attack_speed_+%_to_apply")}


@dataclass(frozen=True)
class Scenario:
    """enemies: how many monsters of the build's enemy rarity each attack use can hit; each gives its own Glory."""

    enemies: int = 1


@dataclass(frozen=True)
class Banner:
    required: int  # Glory one placement costs
    duration_ms: int
    generation: int  # increased Glory generation, percent
    per_hit: Fraction  # Glory of one attack hit that counts
    per_second: Fraction  # Glory gained without attacking
    recovered: Fraction  # Glory given back when the banner expires
    interval_s: Fraction  # a monster gives Glory at most once in this time
    applied: tuple


def _half_away(x):
    return int(abs(x) + Fraction(1, 2)) * (1 if x >= 0 else -1)


def _hundredths(x):
    """The client holds Glory in hundredths: rounded half away from zero."""
    return Fraction(_half_away(x * 100), 100)


def banner(own, raw, rarity):
    """The `Banner` of a banner skill. own: {stat: value} of the skill at its level and of its supports; raw: [(source, stat, value)] of
    the build; rarity: the enemy's ("Normal", "Magic", "Rare", "Unique")."""
    if not own.get(REQUIRED) or not own.get(BASE_DURATION):
        raise ValueError("not a banner that costs Glory and has a duration")
    values = client_values.load(client_values_pinned.SNAPSHOT, client_values_pinned.DIGEST)["values"]
    applied = []

    def total(names):
        got = [(src, st, v) for src, st, v in raw if st in names]
        applied.extend(got)
        return sum(v for _, _, v in got) + sum(own.get(n, 0) for n in names)

    required = int(Fraction(own[REQUIRED] * (100 + total((REQUIRED_INC,))) * (100 + own.get(REQUIRED_FINAL, 0)), 10000))  # cut
    if required <= 0:
        raise ValueError("the banner costs no Glory")
    increased = total(GENERATION)
    scale = Fraction(max(100 + increased, 0), 100)
    power = Fraction(values["monster_power"][rarity.lower()])
    unique = Fraction(100 + own.get(UNIQUE_FINAL, 0), 100) if rarity == "Unique" else 1
    return Banner(required, tm.duration_ms(own[BASE_DURATION], total(DURATION)), increased,
                  _hundredths(power * own.get(PER_ATTACK_HIT, 0) / 100 * scale * unique), _hundredths(total((PER_SECOND,)) * scale),
                  Fraction(required * total((ON_EXPIRY,)), 100), Fraction(str(values["glory"]["interval_s"])), tuple(applied))


def glory_per_second(b, attack_rate, hit_chance, scenario=Scenario()):
    """Glory per second of attacking `attack_rate` times a second with hit chance `hit_chance` (0..1). After a hit that counted, the
    same monster counts again from the first use at least `interval_s` later that hits."""
    if type(scenario.enemies) is not int or scenario.enemies < 0:
        raise ValueError("enemies must be a nonnegative int")
    rate, chance = Fraction(attack_rate), Fraction(hit_chance)
    if not rate or not chance or not b.per_hit:
        return b.per_second
    period = 1 / rate
    uses = math.ceil(b.interval_s / period) + (1 - chance) / chance
    return b.per_second + scenario.enemies * b.per_hit / (period * uses)


def cycle(b, place_s, on, off):
    """The steady cycle of one banner placed whenever its Glory is there. on, off: Glory per second with and without the banner.
    {"uptime", "attacking", "off_s", "cycle_s"}: the share of the time the banner stands and the character attacks, the share it
    attacks at all, the seconds without a banner, and the length of a cycle. None: the Glory never comes."""
    place, stands = Fraction(place_s), Fraction(b.duration_ms, 1000)
    if stands <= place:
        raise ValueError("the banner does not outlast its placement")
    if on * (stands - place) >= b.required:  # the next one is placed before this one ends
        share = (stands - place) / stands
        return {"uptime": share, "attacking": share, "off_s": Fraction(0), "cycle_s": stands}
    missing = max(Fraction(0), b.required - b.recovered - on * stands)
    if missing and not off:
        return None
    gap = missing / off if missing else Fraction(0)
    whole = place + stands + gap
    return {"uptime": stands / whole, "attacking": (stands + gap) / whole, "off_s": gap, "cycle_s": whole}


def claims():
    """({mod or passive stat: (reader, reason)}, {support stat: (reader, reason)}, {effect id: {own stat: reader}}) for the coverage map."""
    return ({s: (READER, why) for s, why in PARTIAL_MOD_STATS.items()},
            {REQUIRED_FINAL: (READER, "read only on a banner skill, not on the other skills that cost Glory")},
            {eff: {s: READER for s in stats} for eff, stats in SKILL_STATS.items()})
