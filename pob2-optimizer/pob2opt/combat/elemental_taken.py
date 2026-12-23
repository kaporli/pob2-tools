"""Shock, Chill and Freeze the enemy's hits put on the player (#344, opt-in, part of `ClientScorer.score_elemental`).

Client rules (`catalog.elemental_ailments`; the executable's functions are listed in docs/specs/elemental-ailments.md):
* the player's Ailment Threshold is `PlayerAilmentThresholdLifeFactor` (0.5) of maximum Life, plus the flat sources (a share of maximum
  Energy Shield among them), times the increases;
* Shock and Chill follow the same rules as on a monster (`combat.elemental`), with the player durations (4 and 2 seconds). The magnitude
  modifiers come before the limits of a Chill (30 percent at least, 50 at most), as in the client's own Chill estimate (0x28151d0);
* the Freeze bar of a player is maximum Life. A hit fills `FreezeDamageScalePlayer` (2) times its cold damage over it, divided by
  (1 + flat freeze and ailment threshold / Life) x (1 + the increases of both); 2 seconds; the threshold modifier of a Freeze is the monster
  one; the bar loses 50 percent a second after 2 seconds without buildup (Character.ot);
* avoidance is a chance that a hit does not apply the ailment; an immunity stops it;
* the Chill on the player is a Slow (`combat.action_speed`, 0x2793450 and 0x2793040): its magnitude is a whole percent, Slowing Potency scales
  it, the result is cut to a whole percent and no slow takes more than 75 percent of the speed.
Effects: Shock raises the damage taken; Chill slows the player's actions and Freeze stops them, which lowers the player's dps.

Engine choices: every landing hit of the enemy is average (its crits are in the average), a blocked hit applies nothing, the enemy is
allowed to inflict each ailment, a frozen player keeps its evasion and block, and the effect of ailments on the player is one of the
magnitude modifiers (no client code reads it: unverified).
"""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from . import action_speed, incoming, poise_bar
from .ailments import TYPES
from .elemental import NEVER_FULL, _frac, _round, strongest

AILMENTS = ("shock", "chill", "freeze")
SOURCE = {"shock": "lightning", "chill": "cold", "freeze": "cold"}
READER = "elemental ailments taken (opt-in, score_elemental; scenario inputs: the enemy's hit, its rate and its level)"
# Roles that change a number whenever the enemy deals the damage; the others need the ailment to land.
_ALWAYS_READ = ("threshold_inc", "threshold_add", "threshold_es", "chance", "avoid", "immune")
# Names the stat lexicon gives these stats in a score's unapplied rows.
ROW_NAMES = {
    "ailment_threshold_+%": ("ElementalAilmentThreshold",), "freeze_threshold_+%": ("FreezeThreshold",),
    "add_%_maximum_energy_shield_to_ailment_threshold": ("AilmentThresholdFromEnergyShield",),
    "base_slow_potency_+%": ("SlowPotencyOnYou",), "chill_effectiveness_on_self_+%": ("ChillEffectOnYou",),
    "base_self_freeze_duration_-%": ("FreezeDurationOnYou",), "base_self_shock_duration_-%": ("ShockDuration",),
    "base_self_chill_duration_-%": ("ChillDuration",), "base_avoid_chill_%": ("AvoidChillChance",),
    "base_avoid_freeze_%": ("AvoidFreezeChance",), "base_avoid_shock_%": ("AvoidShockChance",),
    "avoid_all_elemental_status_%": ("AvoidElementalAilmentChance",),
}


class Inputs:
    """The player's side of the elemental ailment stats, summed per ailment."""

    def __init__(self):
        for role in ("threshold_inc", "threshold_add", "threshold_es", "chance", "avoid", "duration", "effect_inc", "potency"):
            setattr(self, role, {a: Fraction(0) for a in AILMENTS})
        self.immune, self.no_potency, self.reversed = set(), False, False
        self.rows = []


def read_stats(rows):
    """Inputs of the raw rows [(source, stat id, value)]."""
    from ..catalog.elemental_ailments import SELF_VOCAB
    out = Inputs()
    for source, stat, value in rows:
        entry = SELF_VOCAB.get(stat)
        if entry is None:
            continue
        role, names = entry
        if role == "immune":
            if value:
                out.immune |= set(names)
        elif role == "no_potency":
            out.no_potency = out.no_potency or bool(value)
        elif role == "reversed":
            out.reversed = out.reversed or bool(value)
        else:
            sums = out.duration if role in ("duration_less", "duration_inc") else getattr(out, role)
            for a in names:
                sums[a] += -Fraction(value) if role == "duration_less" else Fraction(value)
        out.rows.append((source, stat, value, role, names))
    return out


def _times(percent):
    return max(1 + Fraction(percent) / 100, Fraction(0))


def threshold(snapshot, inp, life, energy_shield):
    """The player's Ailment Threshold."""
    base = _frac(life) * _frac(snapshot["constants"]["PlayerAilmentThresholdLifeFactor"])
    return max((base + inp.threshold_add["shock"] + _frac(energy_shield) * inp.threshold_es["shock"] / 100)
               * _times(inp.threshold_inc["shock"]), Fraction(1))


def taken(snapshot, inp, life, energy_shield, damage, hits_per_s):
    """damage: {type: damage one landing hit deals after mitigation}; hits_per_s: enemy hits a second that land and are not blocked.
    A dict: one entry per ailment, "damage_taken_multiplier", "action_speed_factor", "frozen_share", "player_output_factor"."""
    c, r = snapshot["constants"], snapshot["rules"]
    rate = _frac(hits_per_s)
    thr = threshold(snapshot, inp, life, energy_shield)
    out = {"threshold": thr, "hits_per_s": rate}
    dealt = {a: _frac(damage.get(SOURCE[a], 0)) for a in AILMENTS}
    land = {a: 1 - min(max(inp.avoid[a], Fraction(0)), Fraction(100)) / 100 for a in AILMENTS}

    def start(name, seconds):
        e = {"ailment": name, "applies": False, "damage": dealt[name], "avoid_percent": 100 * (1 - land[name]),
             "duration_s": _frac(seconds) * _times(inp.duration[name]), "faced": rate > 0 and dealt[name] > 0}
        e["reason"] = ("no enemy hit deals " + SOURCE[name] + " damage" if not e["faced"] else
                       "the player cannot have it" if name in inp.immune else "" if land[name] > 0 else "always avoided")
        return e, not e["reason"]
    # Shock
    shock, possible = start("shock", c["BaseShockDurationPlayer"])
    multiplier = Fraction(1)
    if possible:
        p = min(dealt["shock"] * _frac(c["ShockChanceMultiplier"]) / thr + inp.chance["shock"], Fraction(100)) / 100 * land["shock"]
        magnitude = _frac(c["BaseShockMagnitude"]) * _times(inp.effect_inc["shock"])
        two = strongest([(p, magnitude)], rate * shock["duration_s"])
        uptime, average = two["uptime"], two["first"]
        shock.update(applies=p > 0, chance_per_hit=p, magnitude_percent=magnitude, uptime=uptime)
        multiplier += average / 100
    # Chill
    chill, possible = start("chill", c["BaseChillDurationPlayer"])
    speed = Fraction(1)
    if possible:
        inflicted = min(_frac(c["ChillEffectMultiplier"]) * dealt["chill"] / thr * _times(inp.effect_inc["chill"]), _frac(c["ChillMaxEffect"]))
        if inflicted < r["chill_minimum_percent"]:
            chill.update(reason="chill smaller than the minimum is ignored", magnitude_percent=inflicted)
        else:
            potency = -100 if inp.no_potency else max(inp.potency["chill"], Fraction(-100))
            slow = Fraction(min(int((100 + potency) * _round(inflicted) / 100), -action_speed.LOWEST))
            two = strongest([(land["chill"], slow)], rate * chill["duration_s"])
            uptime, average = two["uptime"], two["first"]
            chill.update(applies=True, magnitude_percent=inflicted, slow_percent=slow, uptime=uptime, reversed=inp.reversed)
            speed = 1 + average / 100 if inp.reversed else 1 - average / 100
    # Freeze
    freeze, possible = start("freeze", c["FreezeDurationPlayer"])
    frozen = Fraction(0)
    if possible:
        pool = max(_frac(life), Fraction(1))
        flat = (inp.threshold_add["freeze"] + _frac(energy_shield) * inp.threshold_es["freeze"] / 100) / pool
        harder = max((1 + flat) * _times(inp.threshold_inc["freeze"]), Fraction(1, 100))   # the client's own floor
        per_hit = _frac(c["FreezeDamageScalePlayer"]) * dealt["freeze"] / pool * 100 / harder
        ot = snapshot["poise"]["ot"]["character"]
        bar = poise_bar.Bar("freeze", freeze["duration_s"], _frac(c["FreezeThresholdModifier"]), _frac(c["FreezeModifierDuration"]),
                            ((land["freeze"], per_hit, Fraction(0)),), Fraction(0), _frac(ot["poise_decay_%_per_second"]),
                            Fraction(ot["poise_decay_delay_ms"], 1000))   # an avoided hit builds nothing
        got = poise_bar.run([bar], 1 / rate)
        frozen = got["share"]
        entry = got["bars"]["freeze"]
        freeze.update(applies=entry["events_per_s"] > 0, buildup_per_hit_percent=per_hit, events_per_s=entry["events_per_s"],
                      share=frozen, first_s=entry["first_s"])
        if not freeze["applies"]:
            freeze["reason"] = NEVER_FULL
    out.update(shock=shock, chill=chill, freeze=freeze, damage_taken_multiplier=multiplier, action_speed_factor=speed, frozen_share=frozen,
               player_output_factor=(1 - frozen) * speed)
    return out


def used(inp, result):
    """(consumed, skipped) rows: a stat counts as read when the ailment it feeds could happen (thresholds, avoidance, immunity) or did
    (its duration, effect and potency)."""
    keep, drop = [], []
    for source, stat, value, role, names in inp.rows:
        hit = any(result is not None and result[a]["faced"] and (role in _ALWAYS_READ or result[a]["applies"]) for a in names)
        if hit:
            keep.append((source, stat, value))
        else:
            drop.append((source, stat, value, "feeds " + ", ".join(names) + " on the player: "
                         + ("no enemy hit" if result is None else "not suffered")))
    return keep, drop


def _sig(x):
    """A float of the survival model to 12 significant digits (the last bit differs between Python versions)."""
    return float(f"{x:.12g}")


def from_enemy(snapshot, rows, survival, probe, hit_rate, output_factor, rules):
    """(`taken` or None without an enemy hit, consumed rows, skipped rows) of a scored build. survival: its survival block; probe: its
    defences ("pools") and the enemy hit; output_factor: the share of its hits the enemy still makes."""
    inp, result = read_stats(rows), None
    if survival is not None and hit_rate and "pools" in probe:
        one = incoming.taken_per_hit(probe["pools"], probe["enemy_hit"], rules=rules)
        lands = Fraction(str(round((1 - one.evade_chance / 100) * (1 - one.block_chance / 100), 9)))
        faced = Fraction(str(round(float(Fraction(hit_rate) * lands * output_factor), 9)))
        result = taken(snapshot, inp, survival["life"], survival["energy_shield"], {t: _sig(v) for t, v in one.taken.items()}, faced)
    return (result, *used(inp, result))


def total_hits(community, result, probe, window_s, rules):
    """The enemy hits the player survives: `community`, or fewer when the player is shocked (every damage type hits harder)."""
    if result is None or result["damage_taken_multiplier"] == 1:
        return community
    up, pools = float(result["damage_taken_multiplier"]), probe["pools"]
    have = dict(getattr(pools, "taken", ()))
    raised = tuple((t, have.get(t, 1.0) * up) for t in TYPES)
    pools = replace(pools, taken=raised) if hasattr(pools, "taken") else incoming.mitigated(pools, taken=raised)
    hits = incoming.survival(pools, probe["enemy_hit"], window_s, rules=rules).total_hits
    return hits if hits == float("inf") else _sig(hits)
