"""The uptime of a banner (#333, opt-in: `ClientScorer.score_banner`).

A banner costs Glory, which the banner skill earns while the character attacks, and stands for its skill effect duration. This module
gives its duration and the cycle of placing the same banner again and again. The Glory comes from the resources model (`resource_score.glory_rate`,
#375), the buff of the banner from `combat.buffs`. The rules and the model choices are in docs/specs/deployables.md.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

from . import effect_duration

READER = "combat/banners.py (opt-in banner model, score_banner)"
BASE_DURATION = "base_skill_effect_duration"
DURATION = (effect_duration.BANNER,)
EFFECT = ("banner_aura_effect_+%", "war_banner_aura_effect_+%")  # applied by combat.buffs

# The banners of the player that cost Glory. Only the first has a buff that changes the dps of an attack.
BANNERS = {"WarBannerPlayer": True, "DefianceBannerPlayer": False, "DreadBannerPlayer": False}
SCORED = f"changes the dps with {sum(BANNERS.values())} of {len(BANNERS)} banners (War Banner): the buffs of Defiance and Dread Banner hold no dps"
PARTIAL_MOD_STATS = dict.fromkeys((*DURATION, *EFFECT), SCORED)
# The own stats of a banner whose buff changes the dps of an attack.
SKILL_STATS = {"WarBannerPlayer": (BASE_DURATION, "base_skill_buff_attack_damage_+%_final_to_apply",
                                   "base_skill_buff_banner_accuracy_+%_to_apply", "base_skill_buff_banner_attack_speed_+%_to_apply")}


@dataclass(frozen=True)
class Scenario:
    """enemies: how many monsters of the build's enemy rarity each attack use can hit; each gives its own Glory.
    every_s: the character places a banner once in this many seconds, gain or not (None: as soon as it can, if that gains dps).
    counts: what the duration terms per a count need (`combat.curses.COUNTS`).
    events, rares_in_presence: what the Glory of `combat.resources.Scenario` needs of the same names."""

    enemies: int = 1
    every_s: float | None = None
    counts: dict | None = None
    events: dict = field(default_factory=dict)
    rares_in_presence: int = 0


def duration(own, raw, types=(), counts=None):
    """(milliseconds, rows read, (source, stat, why) of the duration rows left out) of a banner. own: {stat: value} of the skill at its level and
    of its supports; raw: [(source, stat, value)] of the build; types: the skill's client types."""
    if not own.get(BASE_DURATION):
        raise ValueError("the skill has no duration")
    rows = [*raw, *(("banner", st, v) for st, v in own.items())]
    added, longer, final, used = effect_duration.terms(rows, types, counts, DURATION)
    return (effect_duration.milliseconds(own[BASE_DURATION], added, longer, final), tuple(r for r in used if r[0] != "banner"),
            tuple(effect_duration.unread(rows, types, counts)))


def cycle(place_s, stands_s, on, off, every_s=None):
    """The steady cycle of placing one banner again and again. on, off: `glory_rate` of the build with and without the banner's buff. The next
    banner is placed when this one has ended and its Glory is there. `on` says how long the Glory takes when the character always attacks as
    it does under the banner; what is missing when the banner ends is earned at the pace without it. every_s: place one banner in this
    many seconds instead, no faster than that.
    {"uptime", "attacking", "off_s", "cycle_s"}: the share of the time the banner stands, the share the character attacks, the seconds
    without a banner beside the placement, and the length of a cycle. None: the Glory never comes."""
    place, stands = Fraction(place_s), Fraction(stands_s)
    if not on["uses_per_s"]:
        return None
    gap = max(Fraction(0), 1 / Fraction(on["uses_per_s"]) - place - stands)
    if gap < Fraction(1, 10 ** 6):  # the rates are rounded to 12 digits
        gap = Fraction(0)
    elif not off["glory_per_s"]:
        return None
    else:
        gap = gap * Fraction(on["glory_per_s"]) / Fraction(off["glory_per_s"])
    whole = place + stands + gap
    if every_s is not None:
        if Fraction(every_s) < whole:
            raise ValueError(f"a banner every {float(every_s):g} s: its Glory and its duration allow one every {float(whole):.3f} s")
        whole = Fraction(every_s)
        gap = whole - place - stands
    return {"uptime": stands / whole, "attacking": (stands + gap) / whole, "off_s": gap, "cycle_s": whole}


def claims():
    """({mod or passive stat: (status, reader, reason)}, {effect id: {own stat: reader}}) for the coverage map. The Glory stats are the
    resources model's (`combat.resources`)."""
    return ({s: ("partial", READER, why) for s, why in PARTIAL_MOD_STATS.items()},
            {eff: {s: READER for s in stats} for eff, stats in SKILL_STATS.items()})
