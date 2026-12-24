"""Buffs the player holds for a time, by stacks or by stages: how long, how strong, how often (#351, opt-in; `ClientScorer.score_held_buffs`).

Three groups: the Archon buffs, the buff and persistent skills of `catalog.held_buffs.SKILLS` in `Build.buffs`, and the supports whose
supported hits give the player a buff on an event. The rules are pure functions here; `evaluation.held_buffs_score` turns them into rows of
the hit and of the defences and mixes the states.

Client data: `catalog.held_buffs` (skill, support and keyword numbers). Executable rules (static analysis of the client at build 27491293;
RVAs of function starts; no code kept):
* Expiry speed of a buff on the player (0x230b5d0): max(0.25, 1 + (T + C + A) / 100). T = `buff_time_passed_+%`; C =
  `buff_time_passed_+%_only_buff_category`, for a buff of BuffCategory 1, 7, 13 or 16; A = `archon_delay_expires_x%_faster`, for the Archon
  recovery buff only.
* Buff duration of a skill, `buff_effect_duration` (0x27334b0): the general skill effect duration rule of `combat.curses.duration_ms` without
  the curse stats. The supports' buffs use the same rule: Ice Bite 0x272f8d0, against a Unique enemy also x (100 +
  `support_ice_bite_vs_unique_buff_duration_+%_final`) / 100 (0x272fb60), Innervate 0x27b4440, Overpowering Fury 0x272fe70 and Combustion
  0x2730230 (these two without the buff duration increases), Thrill of the Kill 0x27b46d0, Arcane Surge 0x27b0f80.
* Trinity: the elemental damage multiplier takes trunc((fire + cold + lightning Affinity) / 30) x
  `elemental_damage_+%_final_per_50_resonance` (`combined_elemental_damage_+%_final`, 0x26cd3c0).
* Archmage: trunc(maximum Mana / 100) x the percent per 100 (0x281dee0), extra cost round half away of maximum Mana x permyriad / 10000
  (0x281df90). Pyromantic Pact: 100-Mana chunks of current Mana x the percent, both this and the cost doubled on High Mana (0x281e090, 0x281e160).
* Archon damage: more elemental or single type damage while casting a Spell (0x26cd3c0, 0x26cf5e0, 0x26d1d80, 0x26d3c60), conversion of
  elemental damage while casting a Spell (0x265ac70, 0x265b070), more physical and chaos for the Archon of Chayula (0x26c9c30). Nature's
  Archon holds `plant_skill_damage_+%`, which the damage sum adds as an increase (0x26b0100): the keyword text says more, the client adds it.
* A stage of Wind Dancer or Arctic Tomb is a factor of the Evasion Rating (0x2726dd0) or Armour (0x272b2b0); the element Elemental Conflux
  picked is a factor of that element's damage (0x26cf5e0, 0x26d1d80, 0x26d3c60); the Unbound buff one of elemental damage (0x26cd3c0).
* Ice Bite, Innervate and Thrill of the Kill: the buff's row grants `non_skill_base_all_damage_%_to_gain_as_<type>`, which the gain sum (cold:
  0x2660b20) adds for every hit, so Spells gain too. The stats for Attacks only are others; Combustion's buff holds such ones.
* Repeat interval (0x27952e0): round half away of the interval / max(0, (100 + cooldown recovery) / 100).
* Blessing of Lunaris: the percent x (100 + `warcry_buff_effect_+%`) / 100 (0x2828df0).

Model choices (also in docs/specs/held-buffs.md):
1. Archon cycle: gained, held for its duration, then the recovery period, then the wait for the next gaining event. Uptime = duration /
   (duration + recovery + wait). The wait is 1 / rate for a chance per hit, the whole period for an event that comes at a fixed period (the
   Mana spent counts from the end of the recovery: the client holds no code for the counter, and this is the lowest of the readings), the mean
   of the first to come for several sources, and 0 when no source is declared: the best rate. A buff that needs Glory gathers it during the
   recovery period.
2. A timed buff that an event refreshes: a chance per hit leaves it up with 1 - (1 - chance) ^ (hits in its duration); a periodic event for
   min(1, duration / period).
3. A buff the player uses is used again when it ends and is ready. Its use time is taken off the main skill. A use that lowers the damage per
   second is not made, and an Archon that lowers it is left out.
4. Affinity is a chain over the hits: the hit gives its highest elemental type the gain and takes the loss off the others. The type of a hit
   is the largest of independent uniform rolls. The three counts are taken as independent.
5. Stages are read at the moment of an enemy hit: hits are a Poisson stream, so a stage n is held with exp(-hit rate x n x interval).
6. Charges are held at their maximum unless `Scenario.charges` says otherwise; charges a buff consumes are assumed to come back in time
   unless `Scenario.charge_rates` gives their rate.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from fractions import Fraction

from . import curses, gathered_buffs as gathered, granted_buffs, guard_buffs, ramped_buffs, standing_buffs as standing
from .modifiers import rnd

SCHEMA = "combat.held_buffs/1"
SUFFIX = "+held-buffs"
TIMED_CATEGORIES = (1, 7, 13, 16)
EXPIRE = "buff_time_passed_+%"
EXPIRE_CATEGORY = "buff_time_passed_+%_only_buff_category"
EXPIRE_DELAY = "archon_delay_expires_x%_faster"
EXPIRY_FLOOR = Fraction(1, 4)
ARCHON_DURATION = "archon_duration_+%"
ARCHON_EFFECT = "archon_effect_on_you_+%"
ARCHON_EFFECT_MORE = "archon_effect_on_you_+%_final_from_passive"
ARCHON_NO_RECOVERY = "archon_no_recovery_period"
ARCHON_CRIT = "archon_grants_base_critical_strike_multiplier_+"
ARCHON_RESIST = "archon_grants_all_elemental_resistance_+%"
ARCHON_CONDITION = "for archon buffs"  # the condition the statement parser gives the crit and resistance an Archon grants
ARCHON_BUFF = {"flame": "archon_fire", "ice": "archon_cold", "lightning": "archon_lightning", "elemental": "archon_elemental",
               "nature": "archon_nature", "undeath": "archon_undeath", "chayula": "archon_of_chayula"}
# What gives Elemental Archon: stat -> event. The value is the chance, or 1 for a flag.
GAINS = {"gain_archon_elemental_when_you_ignite_enemy_chance_%": "ignite", "gain_archon_elemental_after_spending_100%_of_your_maximum_mana": "mana",
         "gain_archon_elemental_when_energy_shield_recharge_starts": "recharge"}
PLANT_GAIN = "chance_%_to_gain_archon_of_nature_on_overgrowing_plant"
# What gives the Archons whose event is something the player or its minions do: kind -> {stat: event}. The value is the chance.
PLAYER_GAINS = {"nature": {PLANT_GAIN: "overgrow"},
                "undeath": {"chance_%_to_gain_archon_of_undeath_on_using_command_skill": "command",
                            "chance_%_to_gain_archon_of_undeath_when_you_create_an_offering": "offering"}}
WARCRY_EFFECT = "warcry_buff_effect_+%"
CURSE_ONLY = frozenset({"curse_skill_effect_duration_+%", "base_curse_duration_+%", "curse_duration_+%_per_10_tribute",
                        "curse_duration_+%_if_you_have_at_least_100_tribute", *curses.CURSE_FINAL, curses.CONSUME, curses.CONSUMED,
                        curses.NEVER_EXPIRE})
BUFF_INC = frozenset({"buff_duration_+%", "buff_effect_duration_+%_per_removable_endurance_charge",
                      "buff_effect_duration_+%_per_removable_endurance_charge_limited_to_5"})
CHARGES = ("power", "frenzy", "endurance")
MAX_CHARGES = {t: f"max_{t}_charges" for t in CHARGES}
EVENTS = ("shock", "chill", "ignite", "freeze", "electrocute", "heavy_stun", "kill_ignited", "cull_shocked", "recharge", "overgrow", "command",
          "offering", "armour_broken", "archon", "darkness_consumed", "impale_extracted", "corpse")
STATES_MAX = 256
# The supports: magnitude stats, duration stat, event, what the magnitude does, and the text of a case that is not every use of the support.
SUPPORT_RULES = {
    "SupportIceBitePlayer": ("support_ice_bite_buff_grant_%_added_cold_attack_damage", "support_ice_bite_base_buff_duration", "freeze",
                             "DamageGainAsCold", "ice_bite"),
    "SupportInnervatePlayer": ("support_innervate_buff_grant_%_added_lightning_attack_damage", "support_innervate_buff_base_duration_ms",
                               "shock_or_electrocute", "DamageGainAsLightning", "innervate_support"),
    "SupportOverpoweringFuryPlayer": ("support_fury_buff_grant_%_added_physical_damage", "support_fury_base_buff_duration", "heavy_stun",
                                      "DamageGainAsPhysical", "fury"),
    "SupportPracticalMagicPlayer": ("support_stunning_magic_grant_spell_damage_+%_final_buff_on_heavy_stunning",
                                    "support_stunning_magic_buff_duration_ms", "heavy_stun", "spell_more", "stunning_magic_buff"),
    "SupportThrillOfTheKillPlayer": ("support_thrill_of_the_kill_buff_grant_%_added_lightning_damage",
                                     "support_thrill_of_the_kill_buff_base_duration_ms", "cull_shocked", "DamageGainAsLightning",
                                     "support_thrill_of_the_kill_buff"),
    "SupportCombustionPlayer": (("support_fiery_demise_buff_grant_minimum_added_fire_damage",
                                 "support_fiery_demise_buff_grant_maximum_added_fire_damage"), "support_fiery_demise_base_buff_duration",
                                "kill_ignited", "attack_fire", "fiery_demise")}
SUPPORT_RULES["SupportIceBitePlayerTwo"] = SUPPORT_RULES["SupportIceBitePlayer"]
SUPPORT_RULES["SupportPracticalMagicPlayerTwo"] = SUPPORT_RULES["SupportPracticalMagicPlayer"]
SUPPORT_RULES["SupportThrillOfTheKillPlayerTwo"] = SUPPORT_RULES["SupportThrillOfTheKillPlayer"]
SURGE = "SupportArcaneSurgePlayer"
SURGE_SHARE = "support_arcane_surge_gain_buff_on_%_of_maximum_mana_use_threshold"
SURGE_DURATION = "support_arcane_surge_base_duration_ms"
VS_UNIQUE = "support_ice_bite_vs_unique_buff_duration_+%_final"
NO_BUFF_INC = ("fury", "fiery_demise")  # their duration functions leave the buff duration increases out


@dataclass(frozen=True)
class Scenario:
    """What the build does not state. archon: the kind of Archon the build gains from a source this model does not read (`ARCHON_BUFF`,
    not "chayula", which is a skill of `Build.buffs`). events: ((event of EVENTS, times per second), ...); an event not given is derived from
    the build's hits where a model gives it, and "archon" is the rate of the declared kind's source. charges: ((type, held), ...), else the
    maximum. charge_rates: ((type, gained per second), ...). mana_percent: current Mana as a percent of the maximum. minion_dps: damage per
    second of the build's Undead minions, which the Archon of Undeath raises. remnants: share of the Life Remnants picked up. supports: ((effect id, level), ...) event supports that are not in
    `Build.supports`. stats: extra (source, stat id, value) rows. skill_gems: effect ids of the build's skill gems that are not its skill, its
    `buffs` or its `reservations`; they set the most Motes of Virtuous Barrier. darkness: Darkness one skill
    use consumes (Cloak of Darkness; the default is the client's maximum). on_path: share of the time a Leyline or Oaksworn Path is there, that the
    player stands on it. stationary: share of the time the player stands still (Bastion of Light)."""

    archon: str | None = None
    events: tuple = ()
    charges: tuple = ()
    charge_rates: tuple = ()
    mana_percent: int = 100
    minion_dps: object = 0
    remnants: object = 1
    supports: tuple = ()
    stats: tuple = ()
    skill_gems: tuple = ()
    darkness: int = 30
    on_path: object = 1
    stationary: object = 1

    def __post_init__(self):
        if type(self.darkness) is not int or self.darkness < 1:
            raise ValueError("darkness must be a whole number above 0")
        for name in ("on_path", "stationary"):
            x = getattr(self, name)
            if isinstance(x, bool) or not isinstance(x, (int, float, Fraction)) or not 0 <= x <= 1:
                raise ValueError(f"{name} must be a share, 0..1")
        if len(set(self.skill_gems)) != len(self.skill_gems):
            raise ValueError("skill_gems: each skill once")
        if self.archon is not None and self.archon not in ARCHON_BUFF or self.archon == "chayula":
            raise ValueError(f"archon must be one of {sorted(set(ARCHON_BUFF) - {'chayula'})}")
        for name, pairs, known in (("events", self.events, EVENTS), ("charges", self.charges, CHARGES), ("charge_rates", self.charge_rates, CHARGES)):
            for k, v in pairs:
                if k not in known or isinstance(v, bool) or not isinstance(v, (int, float, Fraction)) or v < 0 or v != v:
                    raise ValueError(f"{name} must hold nonnegative numbers of {known}, got {k!r}: {v!r}")
            if len({k for k, _ in pairs}) != len(pairs):
                raise ValueError(f"{name}: each name once")
        if any(type(v) is not int for _, v in self.charges):
            raise ValueError("charges must be whole numbers")
        if type(self.mana_percent) is not int or not 0 <= self.mana_percent <= 100:
            raise ValueError("mana_percent must be a whole percent, 0..100")
        if isinstance(self.minion_dps, bool) or not self.minion_dps >= 0:
            raise ValueError("minion_dps must be a nonnegative number")
        if isinstance(self.remnants, bool) or not isinstance(self.remnants, (int, float, Fraction)) or not 0 <= self.remnants <= 1:
            raise ValueError("remnants must be a share, 0..1")


@dataclass(frozen=True)
class Event:
    """When something happens. chance and hits_per_s: each hit has the chance; period_s: once every so many seconds."""

    chance: Fraction = Fraction(0)
    hits_per_s: Fraction = Fraction(0)
    period_s: Fraction | None = None
    basis: str = ""

    @property
    def rate(self):
        return 1 / self.period_s if self.period_s else self.chance * self.hits_per_s


@dataclass
class Axis:
    """One buff. states: [(probability, hit rows, gain rows)], the rest of the time nothing. defence: rows of the defences at their expected
    value. use_share: share of time spent using it. optional: the player can leave it out. crit_points: percent added to the total crit chance.
    blood_per_s: Corrupted Blood the enemy gains per second while the buff is up. report: what it did."""

    name: str
    states: list = field(default_factory=list)
    defence: list = field(default_factory=list)
    use_share: Fraction = Fraction(0)
    optional: bool = False
    only: tuple = ()  # the only damage types the hit deals while the buff is up; () is every type
    life_per_s: Fraction = Fraction(0)
    energy_shield_per_s: Fraction = Fraction(0)
    minion_more: Fraction = Fraction(0)
    crit_points: Fraction = Fraction(0)
    blood_per_s: Fraction = Fraction(0)
    uses: tuple = ()  # `player_line.Use` or `Stacks`: what the player does second by second in the survival timeline
    phases: tuple = ()  # ((from, to, hit rows, gain rows), ...) of a use, seconds after its cast
    cycle: tuple = ()  # the same in seconds of the fight, for a buff no use starts
    cycle_chance: Fraction = Fraction(1)  # the share of the time the build stands where `cycle` holds
    defensive: bool = False  # the player chooses its uses, or none, by the damage up to the death (`held_buffs_score`)
    choices: tuple = ()  # the same buff used at another time or less often
    counts: tuple = ()  # ((count of `Build.counts`, the most of it that is left), ...)
    report: dict = field(default_factory=dict)


def exact(x):
    """A Fraction of a number: a float at 12 decimals, so every interpreter gives the same one."""
    return x if isinstance(x, Fraction) else Fraction(x) if isinstance(x, int) else Fraction(str(round(float(x), 12)))


def total(raw, stat, used=None):
    got = [r for r in raw if r[1] == stat and r[2]]
    if used is not None:
        used += got
    return sum(r[2] for r in got)


def expiry_speed(raw, category=1, delay=False, used=None):
    """How fast a buff on the player runs out (0x230b5d0); 1 is normal."""
    pct = total(raw, EXPIRE, used)
    if category in TIMED_CATEGORIES:
        pct += total(raw, EXPIRE_CATEGORY, used)
    if delay:
        pct += total(raw, EXPIRE_DELAY, used)
    return max(EXPIRY_FLOOR, 1 + Fraction(pct, 100))


def duration_s(base_ms, raw, types=(), counts=None, category=1, buff_increases=True, used=None):
    """Seconds a buff of a skill lasts on the player: the shared duration rule (`combat.curses.duration_ms`), over the expiry speed."""
    rows = [r for r in raw if r[1] not in CURSE_ONLY and (buff_increases or r[1] not in BUFF_INC)]
    ms, read = curses.duration_ms(base_ms, rows, types=types, counts=counts)
    if used is not None:
        used += read
    return max(Fraction(ms, 1000), Fraction(0)) / expiry_speed(raw, category, used=used)


def debuff_s(base_ms, raw, types=(), counts=None, used=None):
    """Seconds a debuff of a skill lasts on the enemy: `duration_s` without the buff duration increases and the player's expiry speed."""
    rows = [r for r in raw if r[1] not in CURSE_ONLY and r[1] not in BUFF_INC]
    ms, read = curses.duration_ms(base_ms, rows, types=types, counts=counts)
    if used is not None:
        used += read
    return max(Fraction(ms, 1000), Fraction(0))


def event_uptime(duration, event):
    """Share of time a buff an event refreshes is up (choice 2)."""
    if duration <= 0 or event is None or event.rate <= 0:
        return Fraction(0)
    if event.period_s is not None:
        return min(Fraction(1), duration / event.period_s)
    if event.chance >= 1:
        return min(Fraction(1), duration * event.hits_per_s)
    return exact(1 - (1 - float(event.chance)) ** float(duration * event.hits_per_s))


def archon_effect(raw, used=None):
    """The factor of what an Archon buff grants: the increases of its effect, then the final one."""
    return (max(Fraction(100 + total(raw, ARCHON_EFFECT, used), 100), Fraction(0))
            * max(Fraction(100 + total(raw, ARCHON_EFFECT_MORE, used), 100), Fraction(0)))


def archon_wait(events):
    """Mean seconds until the first of the events gives an Archon, None when none ever does (choice 1). A periodic event counts from the end of
    the recovery and comes after its whole period; the others are one Poisson stream. More events never wait longer."""
    rate = sum((e.rate for e in events if e.period_s is None), Fraction(0))
    periods = [e.period_s for e in events if e.period_s is not None]
    if not periods:
        return 1 / rate if rate > 0 else None
    period = min(periods)
    if rate <= 0:
        return period
    return min(exact((1 - math.exp(-float(rate * period))) / float(rate)), period, 1 / rate)


def archon_cycle(snap, raw, kind, events=None, gather_s=Fraction(0), used=None):
    """{"duration_s", "recovery_s", "wait_s", "uptime"} of one Archon kind (choice 1). events: what gives it, None for as soon as it can be
    gained; gather_s: seconds of gathering that run during the recovery period."""
    a, category = snap["archon"], snap["buff_category"]
    increase = max(100 + total(raw, ARCHON_DURATION, used), 0)
    duration = Fraction(a["duration_ms"], 1000) * Fraction(increase, 100) / expiry_speed(raw, category[ARCHON_BUFF[kind]], used=used)
    if total(raw, ARCHON_NO_RECOVERY, used):
        recovery = Fraction(0)
    else:
        recovery = Fraction(a["recovery_ms"], 1000) / expiry_speed(raw, category["archon_delay"], delay=True, used=used)
    out = {"duration_s": duration, "recovery_s": recovery, "wait_s": Fraction(0), "uptime": Fraction(0)}
    if events is not None:
        out["wait_s"] = archon_wait(events)
        if out["wait_s"] is None:
            return out
    recovery = max(recovery, gather_s)
    if duration > 0:
        out["uptime"] = duration / (duration + recovery + out["wait_s"])
    return out


def use_cycle(duration, ready_s, use_s):
    """(uptime, share of time spent using) of a buff used again when it has ended and is ready."""
    period = max(duration, ready_s, use_s)
    if duration <= 0 or period <= 0:
        return Fraction(0), Fraction(0)
    return min(Fraction(1), duration / period), min(Fraction(1), use_s / period)


def stage_mean(maximum, every_ms, hits_per_s):
    """Mean stages held when an enemy hit lands, one more every `every_ms`, all lost to a hit (choice 5)."""
    if every_ms <= 0:
        raise ValueError("the client states no interval for the stages")
    step = every_ms / 1000 * float(hits_per_s)
    return exact(sum(math.exp(-step * n) for n in range(1, maximum + 1)))


def highest_type(ranges, steps=400):
    """{element: chance that its roll is the highest of the hit's elements}: independent uniform rolls over (lo, hi)."""
    parts = {t: (float(lo), float(hi)) for t, lo, hi in ranges if t in curses.ELEMENTS and hi > 0}
    if len(parts) < 2:
        return {t: 1.0 for t in parts}

    def below(x, lo, hi):
        return min(max((x - lo) / (hi - lo), 0.0), 1.0) if hi > lo else (1.0 if x > lo else 0.5 if x == lo else 0.0)

    out = {}
    for t, (lo, hi) in parts.items():
        acc = 0.0
        for i in range(steps):
            x = lo + (hi - lo) * (i + 0.5) / steps
            p = 1.0
            for other, (lo2, hi2) in parts.items():
                if other != t:
                    p *= below(x, lo2, hi2)
            acc += p
        out[t] = acc / steps
    whole = sum(out.values())
    return {t: v / whole for t, v in out.items()}


def affinity(chance, hit_s, gain, loss, decay_delay_s, decay_per_s, maximum):
    """Distribution {count: probability} of one type's Affinity as a hit finds it, for a chance per hit to be the type that gains (choice 4)."""
    if chance <= 0:
        return {0: 1.0}

    def after(v, misses):  # as the next hit finds it, `misses` hits of another type since the last gain
        idle = (misses + 1) * hit_s - decay_delay_s
        return max(0, int(math.floor(v - loss * misses - decay_per_s * max(idle, 0.0) + 0.5)))

    def runs(v):  # [(chance that the next gain comes after so many misses, count then)], the tail at 0 joined
        out, left, n = [], 1.0, 0
        while left > 1e-15:
            at = after(v, n)
            if chance >= 1:
                return [(1.0, at)]
            if at == 0:
                return out + [(left, 0)]
            out.append((left * chance, at))
            left *= 1 - chance
            n += 1
        return out

    table = {v: runs(v) for v in range(maximum + 1)}
    dist = {maximum: 1.0}
    for _ in range(5000):
        nxt = {}
        for v, p in dist.items():
            for q, at in table[v]:
                w = min(maximum, at + gain)
                nxt[w] = nxt.get(w, 0.0) + p * q
        # Half of the old one is kept, so a chain that cycles settles too.
        merged = {v: (dist.get(v, 0.0) + nxt.get(v, 0.0)) / 2 for v in set(dist) | set(nxt)}
        moved = sum(abs(merged.get(v, 0.0) - dist.get(v, 0.0)) for v in set(merged) | set(dist))
        dist = merged
        if moved < 1e-13:
            break
    # A hit finds the count after 0, 1, 2 ... misses since the last gain; hit n of a run is reached with (1 - chance) ^ n.
    seen, weight = {}, 0.0
    for v, p in dist.items():
        left, n = 1.0, 0
        while left > 1e-15:
            at = after(v, n)
            if at == 0:
                seen[0] = seen.get(0, 0.0) + p * left / chance
                weight += p * left / chance
                break
            seen[at] = seen.get(at, 0.0) + p * left
            weight += p * left
            left *= 1 - chance
            n += 1
    return {v: p / weight for v, p in seen.items()}


def trinity_steps(ranges, hits_per_s, gain, loss, decay_delay_ms, decay_per_s, maximum, per=30):
    """Mean of trunc(sum of the three counts / per) at a hit, and the mean count of each type."""
    if hits_per_s <= 0:
        return Fraction(0), {}
    chances = highest_type(ranges)
    joint, means = {0: 1.0}, {}
    for t, chance in sorted(chances.items()):
        dist = affinity(chance, 1 / float(hits_per_s), gain, loss, decay_delay_ms / 1000, decay_per_s, maximum)
        means[t] = exact(sum(v * p for v, p in dist.items()))
        nxt = {}
        for a, p in joint.items():
            for b, q in dist.items():
                nxt[a + b] = nxt.get(a + b, 0.0) + p * q
        joint = nxt
    return exact(sum(p * (n // per) for n, p in joint.items())), means


def attrition_mean(percent, max_seconds, window_s):
    """Mean percent over a fight of `window_s` that starts as the enemy enters the Presence: the percent for every 2 whole seconds, at most
    `max_seconds` percent."""
    window = exact(window_s)
    if window <= 0 or percent <= 0:
        return Fraction(0)
    acc, n = Fraction(0), 0
    while 2 * n < window:
        value = min(percent * n, max_seconds)
        if value == max_seconds:
            acc += value * (window - 2 * n)
            break
        acc += value * (min(Fraction(2 * n + 2), window) - 2 * n)
        n += 1
    return acc / window


def bracket(mean):
    """[(probability, whole percent)] with the mean `mean`: damage is linear in one factor, so the two whole numbers around it give the
    expectation of any spread."""
    low = math.floor(mean)
    part = exact(mean) - low
    return [(p, v) for p, v in ((1 - part, low), (part, low + 1)) if p and v]


def row(source, stat, name, kind, value, keywords=(), weapon=(), types=None):
    """One row of the shape of `catalog.client_stats.rows`."""
    out = {"source": source, "stat": stat, "name": name, "kind": kind, "value": int(value), "damage_types": types, "tags_required": (),
           "keywords_required": tuple(keywords), "requires": ()}
    if weapon:
        out["weapon_class"] = tuple(weapon)
    return out


def scaled(value, factor):
    """A whole number after a factor, half up, as `combat.buffs` rounds a scaled row."""
    return int(rnd(Fraction(value) * factor))


def conversion_to(mods, target):
    """Rows that turn the hit's conversion `mods` ((name, percent), ...) into one that ends in `target` for every elemental part: what a skill
    converts to another element goes to the target, and what is left of the other elements is converted."""
    elements, out = [t.capitalize() for t in curses.ELEMENTS], []
    word, kept = target.capitalize(), {t: 0 for t in elements}
    for name, value in mods:
        for origin in ("Physical", "Chaos", *elements):
            for to in ("Physical", "Chaos", *elements):
                if name != f"Skill{origin}DamageConvertTo{to}" or not value:
                    continue
                if to in elements and to != word:
                    out.append((name, -value))
                    if origin != word:
                        out.append((f"Skill{origin}DamageConvertTo{word}", value))
                elif to not in elements and origin in elements:
                    kept[origin] += value
    have = {}
    for name, value in (*mods, *out):
        have[name] = have.get(name, 0) + value
    for origin in elements:
        if origin != word:
            name = f"Skill{origin}DamageConvertTo{word}"
            out.append((name, max(100 - kept[origin], 0) - have.get(name, 0)))
    return tuple((n, v) for n, v in out if v)


# ---------------------------------------------------------------------------------------------------------------- coverage claims

READER = "held buffs model (opt-in, score_held_buffs)"
TIMER = "read for the Archon buffs, the timed buff skills and the event supports of this model; not for Onslaught, flasks and other timed buffs"
DECLARED = "the rate of the event is declared (Scenario.events)"
_CHARGES = "the charges held are declared, by default the maximum"
DECLARED_SKILLS = {"PyromanticPactPlayer": "current Mana is declared, by default full", "ChargeRegulationPlayer": _CHARGES,
                   "ChargedStaffPlayer": _CHARGES, "PinnacleOfPowerPlayer": _CHARGES, "AttritionPlayer": "scores only against a declared Rare or Unique enemy"}
_AILMENTS = "needs the elemental ailment snapshot or a declared rate of the ailment"
PARTIAL_SKILLS = {"ShockAndAwePlayer": _AILMENTS, "UnboundAvatarPlayer": _AILMENTS}
COST_ONLY = "the higher cost is reported and raises the rate of a buff gained by spending Mana; the score has no Mana limit"
NOT_IN_HIT = "the hit model reads none of the support's stats, so it reaches this score only as a declared support (Scenario.supports)"

SKILL_READ = {
    "ArchmagePlayer": ("archmage_all_damage_%_to_gain_as_lightning_to_grant_to_non_channelling_spells_per_100_max_mana",
                       "archmage_max_mana_permyriad_to_add_to_non_channelled_spell_mana_cost"),
    "ArchonOfChayulaPlayer": ("archon_of_chayula_physical_and_chaos_damage_+%_final", "active_skill_requires_X_glory",
                              "active_skill_generates_mp_%_glory_per_chaos_hit"),
    "ArcticTombPlayer": ("arctic_tomb_maximum_number_of_stages", "arctic_tomb_armour_+%_final_per_stage", "arctic_tomb_stages_gained_every_x_ms"),
    "AttritionPlayer": ("skill_attrition_hit_damage_+%_final_vs_rare_or_unique_enemy_per_second_ever_in_presence_up_to_max",
                        "skill_attrition_presence_max_seconds"),
    "BlessingOfLunarisPlayer": ("base_skill_effect_duration", "blessing_of_lunaris_spell_damage_%_to_gain_as_cold_damage"),
    "ChargeRegulationPlayer": ("charge_mastery_skill_speed_+%_with_frenzy_charges", "charge_mastery_crit_chance_+%_with_power_charges",
                               "charge_mastery_armour_evasion_energy_shield_+%_final_with_endurance_charges"),
    "ChargedStaffPlayer": ("charged_staff_buff_duration_per_stack_ms", "charged_staff_attack_minimum_added_lightning_damage_per_stack",
                           "charged_staff_attack_maximum_added_lightning_damage_per_stack"),
    "ElementalConfluxPlayer": ("skill_elemental_conflux_active_element_damage_+%_final",),
    "PinnacleOfPowerPlayer": ("elemental_power_buff_base_duration_ms", "elemental_power_elemental_damage_+%_final_per_power_charge"),
    "PyromanticPactPlayer": ("pyromantic_pact_all_damage_%_to_gain_as_fire_to_grant_to_non_channelling_spells_per_100_current_mana",
                             "pyromantic_pact_max_mana_permyriad_to_add_to_non_channelled_spell_mana_cost"),
    "ShockAndAwePlayer": ("base_skill_effect_duration", "active_skill_requires_X_glory", "active_skill_hundred_times_generates_glory_per_shock",
                          "skill_buff_minimum_added_attack_lightning_damage_to_grant", "skill_buff_maximum_added_attack_lightning_damage_to_grant"),
    "TimeOfNeedPlayer": (standing.REPEAT, "skill_time_of_need_gain_x_life", standing.REPEAT_RECOVERY),
    "TrinityPlayer": ("trinity_resonance_to_grant", "trinity_loss_per_hit", "trinity_damage_+%_final_to_grant_per_50_resonance",
                      "trinity_resonance_decay_delay_ms", "trinity_resonance_loss_per_second"),
    "UnboundAvatarPlayer": ("base_skill_effect_duration", "ailment_bearer_elemental_damage_+%_final", "ailment_bearer_required_stacks_to_use"),
    "WindDancerPlayer": ("wind_dancer_maximum_number_of_stages", "wind_dancer_evasion_rating_+%_final_per_stage",
                         "wind_dancer_stages_gained_every_x_ms"),
    **standing.SKILL_READ, **gathered.SKILL_READ, **guard_buffs.SKILL_READ, **ramped_buffs.SKILL_READ}


QUALITY_READ = frozenset({*granted_buffs.GRANTS, *guard_buffs.SKILL_READ, guard_buffs.AEGIS, *ramped_buffs.SKILL_READ})  # skills whose gem quality is read


def skill_claims():
    """{effect id: {stat id: (status, reader, reason)}} of the skills' own stats the score reads as numbers. modeled: only what the build gives
    for every case. modeled_declared: the number rests on held charges, current Mana or the enemy's rarity, which the caller states."""
    out = {}
    for effect, stats in SKILL_READ.items():
        status, reader, why = "modeled", READER, ""
        if effect in DECLARED_SKILLS:
            status, reader = "modeled_declared", f"{READER}; {DECLARED_SKILLS[effect]}; scenario input declared"
        elif effect in PARTIAL_SKILLS:
            status, why = "partial", PARTIAL_SKILLS[effect]
        elif effect == "TimeOfNeedPlayer":
            reader = f"{READER}: Life per second in the survival timeline (survives)"
        out[effect] = {s: ("partial", READER, COST_ONLY) if s.endswith("_spell_mana_cost") else (status, reader, why) for s in stats}
    return {**out, **standing.skill_claims(READER), **gathered.skill_claims(READER), **guard_buffs.skill_claims(), **ramped_buffs.skill_claims(),
            **granted_buffs.skill_claims()}


def claims():
    """{stat id: reader} of the mod and passive stats read for every build that holds them."""
    return {"gain_archon_elemental_after_spending_100%_of_your_maximum_mana": READER}


def partial_claims():
    """{stat id: (reader, reason)}."""
    return {EXPIRE_CATEGORY: (READER, TIMER), guard_buffs.AEGIS_EVERY: (guard_buffs.AEGIS_READER, guard_buffs.AEGIS_ORDER),
            **{s: (ramped_buffs.READER, guard_buffs.PLAY) for s in (ramped_buffs.FLAMES_MAX, ramped_buffs.FLAMES_FREE)}}


MINION_ONLY = ("undeath",)  # kinds that raise no damage of the player
MINION_WHY = "scales the declared minion_dps only: neither the dps nor score_minions takes it"
ARCHON_WIDE = (ARCHON_DURATION, ARCHON_EFFECT, ARCHON_EFFECT_MORE, ARCHON_NO_RECOVERY, EXPIRE_DELAY, ARCHON_CRIT, ARCHON_RESIST)
GAIN_STAT = re.compile(r"^(?:chance_%_to_)?gain_(?:archon_of_|archon_|)(fire|cold|lightning|elemental|nature|undeath)(?:_archon)?_")
GAIN_KIND = {"fire": "flame", "cold": "ice"}


def archon_kinds(stats):
    """({kind the stat ids can give: whether the score reads every one of its gain stats}). stats: every stat id a mod, passive, skill or
    support of the client holds. The Archon of Chayula is a skill. A kind of `MINION_ONLY` does not reach the score."""
    read = {*GAINS, *(s for own in PLAYER_GAINS.values() for s in own)}
    out = {"chayula": True} if SKILL_READ["ArchonOfChayulaPlayer"][0] in stats else {}
    for s in sorted(stats):
        m = GAIN_STAT.match(s)
        if m and "archon" in s:
            kind = GAIN_KIND.get(m[1], m[1])
            out[kind] = out.get(kind, True) and s in read and kind not in MINION_ONLY
    return out


def declared_claims(stats):
    """({stat id: (reader, reason)} scored with a declared rate, {stat id: (reader, reason)} partial) of the stats of every Archon and of the
    gain stats whose event the caller states. The stats of every Archon are partial while a kind the build can gain does not reach the score."""
    kinds = archon_kinds(stats)
    done = sum(kinds.values())
    out = {s: (f"{READER}; {DECLARED}; scenario input declared", "") for s in
           ("gain_archon_elemental_when_energy_shield_recharge_starts", *(s for k, own in PLAYER_GAINS.items() if k not in MINION_ONLY for s in own))}
    out[gathered.MOTES] = (f"{READER}; {gathered.GEMS}", "")
    short = {s: (READER, MINION_WHY) for k in MINION_ONLY for s in PLAYER_GAINS[k]}
    if done == len(kinds):
        why = f"{READER}: all {done} Archon kinds the client's stats can give; {DECLARED} for {' and '.join(sorted(set(PLAYER_GAINS) - set(MINION_ONLY)))}; scenario input declared"
        return {**out, **{s: (why, "") for s in ARCHON_WIDE}}, short
    return out, {**short, **{s: (READER, f"scored for {done} of the {len(kinds)} Archon kinds the client's stats can give") for s in ARCHON_WIDE}}


def support_claims():
    """{effect id: {stat id: (reader, reason)}} of the event supports: all partial, `NOT_IN_HIT`."""
    out = {"SupportArbitersIgnitionPlayer": {"gain_archon_elemental_when_you_ignite_enemy_chance_%": (READER, NOT_IN_HIT)},
           SURGE: {s: (READER, NOT_IN_HIT) for s in (SURGE_SHARE, SURGE_DURATION)}}
    for sid, (magnitude, duration, *_) in SUPPORT_RULES.items():
        stats = (*((magnitude,) if isinstance(magnitude, str) else magnitude), duration, *((VS_UNIQUE,) if "IceBite" in sid else ()))
        out[sid] = {s: (READER, NOT_IN_HIT) for s in stats}
    return out
