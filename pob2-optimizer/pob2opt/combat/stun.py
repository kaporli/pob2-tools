"""Stun, heavy stun, poise, daze and pin, dealt and taken (#345, opt-in). Client data only; see docs/specs/stun.md.

Dealt: a hit builds Heavy Stun on the enemy by its damage over the enemy's poise threshold; when the bar is full the enemy is Heavy
Stunned for a few seconds and cannot act, and it is harder to stun again for a while. Pin is the same machine with its own scale and
threshold; Daze makes the enemy take more buildup. Taken: a hit that hits the player has a chance to Light Stun them (damage over the
stun threshold); a stunned player cannot act or block for the stun's duration.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from . import granted_buffs, support_stats
from .mitigation import mitigate

NON_STUN = ("cold",)  # damage types that cannot build up Heavy Stun (Cold popup)
TYPES = ("physical", "fire", "cold", "lightning", "chaos")


@dataclass(frozen=True)
class Scenario:
    """What the build and the client do not state. enemy_level: the monster level whose poise threshold the hits face. rarity: normal,
    magic, rare or unique (primed share and threshold). variety: (index, id) of a monster variety, whose poise percent scales the
    level's row (none: 100 percent). stats: extra (source, stat id, value) rows. conditions: those that hold, for stats that name one.
    pins: the skill's hits build up Pin (declared: the client states which skills pin in their own stat sets, which this model does not
    read). enemy_melee: the enemy's hit on the player is a Melee hit (None: a hit of source "strike" is)."""

    enemy_level: int | None = None
    rarity: str = "normal"
    variety: tuple | None = None
    stats: tuple = ()
    conditions: frozenset = frozenset()
    pins: bool = False
    enemy_melee: bool | None = None


class Inputs:
    """The build's stun stats, read from raw stat rows with the engine vocabulary."""

    def __init__(self):
        self.buildup_inc = Fraction(0)
        self.pin_inc = Fraction(0)
        self.pin_duration_inc = Fraction(0)
        self.daze_chance = Fraction(0)
        self.daze_magnitude = Fraction(0)
        self.daze_duration = Fraction(0)
        self.daze_permyriad = Fraction(0)
        self.threshold_inc = Fraction(0)
        self.threshold_add = Fraction(0)
        self.threshold_es_pct = Fraction(0)
        self.threshold_from_es = False
        self.avoid = Fraction(0)
        self.cannot_stun = False
        self.cannot_light_stun = False
        self.recovery_inc = Fraction(0)
        self.duration_self_inc = Fraction(0)
        self.consumed = []  # (source, stat, value)
        self.feeds = {}     # (source, stat, value) -> the parts of the model that use it: "heavy", "pin", "daze", "taken"
        self.skipped = []   # (source, stat, value, reason)
        self.enemy_threshold = Fraction(1)  # what the build's auras make of the enemy's Stun Threshold (#351)
        support_stats.neutral(self)  # #379: what only supports carry


_PART = {"buildup_inc": "heavy", "pin_inc": "pin", "pin_duration_inc": "pin", "daze_chance": "daze", "daze_magnitude": "daze",
         "daze_duration": "daze", "daze_permyriad": "daze"}


def read_stats(snapshot, stats, melee=False, projectile=False, weapon_class=None, attack=False, conditions=frozenset()):
    """Inputs of the raw rows [(source, stat id, value)]. melee, projectile: tags of the skill; weapon_class: class id of the main
    hand; attack: the skill is an attack (a local weapon stat applies); conditions: those that hold."""
    from ..catalog.stun import CONDITION, MELEE, PROJECTILE, VOCAB, WEAPON_SCOPE
    for stat in VOCAB:
        if stat not in snapshot["stats"]:
            raise ValueError(f"the stun snapshot lacks {stat}")
    out = Inputs()
    stats = list(stats)
    out.enemy_threshold = granted_buffs.factor(stats, granted_buffs.ENEMY_STUN)
    for source, stat, value in stats:
        entry = VOCAB.get(stat)
        if entry is None:
            continue
        role, local = entry
        if local and not (attack and source.startswith("item:Weapon")):
            out.skipped.append((source, stat, value, "weapon stat: needs an attack with the worn weapon"))
            continue
        if stat in CONDITION and CONDITION[stat] not in conditions:
            out.skipped.append((source, stat, value, f"condition not declared: {CONDITION[stat]}"))
            continue
        if stat in MELEE and not melee:
            out.skipped.append((source, stat, value, "melee hits only"))
            continue
        if stat in PROJECTILE and not projectile:
            out.skipped.append((source, stat, value, "projectile hits only"))
            continue
        if stat in WEAPON_SCOPE and weapon_class not in WEAPON_SCOPE[stat]:
            out.skipped.append((source, stat, value, "needs a " + " or ".join(WEAPON_SCOPE[stat]) + " in the main hand"))
            continue
        v = Fraction(value)
        if role in ("buildup_inc", "pin_inc", "pin_duration_inc", "daze_chance", "daze_magnitude", "daze_duration", "daze_permyriad", "threshold_inc",
                    "threshold_add", "threshold_es_pct", "avoid", "recovery_inc", "duration_self_inc"):
            setattr(out, role, getattr(out, role) + v)
        elif role == "threshold_from_es":
            out.threshold_from_es = True
        elif role == "cannot_stun":
            out.cannot_stun = True
        elif role == "cannot_light_stun":
            out.cannot_light_stun = True
        out.consumed.append((source, stat, value))
        out.feeds[(source, stat, value)] = (_PART.get(role, "taken"),)
    support_stats.apply(out, stats)
    return out


# The names the stat lexicon gives the rows of these stats in a score's unapplied list (the coverage count moves them to applied).
ROW_NAMES = {"stun_threshold_+%": ("StunThreshold",), "stun_threshold_+": ("StunThreshold",),
             "add_%_maximum_energy_shield_to_stun_threshold": ("StunThresholdFromEnergyShield",),
             "base_avoid_stun_%": ("AvoidStunChance",)}


def used(inp, applied):
    """(consumed, skipped): a stat that feeds a part that did not run (no pin declared, no daze chance, nothing taken) changed
    nothing, so it is not counted read."""
    keep, drop = [], list(inp.skipped)
    for row in inp.consumed:
        feeds = inp.feeds[row]
        if any(f in applied for f in feeds):
            keep.append(row)
        else:
            drop.append((*row, "feeds " + ", ".join(feeds) + ": not modelled for this scenario"))
    return keep, drop


def _sig(x):
    """A number as the Fraction of its 12 significant decimal digits (3.10 and 3.12 sum floats differently, and a binary float is
    not a readable fraction)."""
    return Fraction(f"{float(x):.12g}")


def tidy(x):
    """`x` with every Fraction (and float) reduced to 12 significant digits; dicts and tuples are walked."""
    if isinstance(x, (Fraction, float)):
        return _sig(x)
    if isinstance(x, dict):
        return {k: tidy(v) for k, v in x.items()}
    if isinstance(x, (tuple, list)):
        return type(x)(tidy(v) for v in x)
    return x


def _fl(x):
    return Fraction(math.floor(x))


def poise_threshold(snapshot, level, rarity="normal", variety=None):
    """The enemy's poise threshold: the level's row of DefaultMonsterStats, times the variety percent, times the rarity modifier
    (`poise_threshold_+%_final_from_rarity`). As the client: the variety product is truncated (0x282b9b0), then the rarity product is rounded
    (0x2643be0, #388). The client's flat `base_poise_threshold` has no source."""
    table = snapshot["poise_threshold"]
    if type(level) is not int or not 1 <= level <= len(table):
        raise ValueError(f"enemy level must be 1..{len(table)}")
    pct = 100
    if variety is not None:
        index, vid = variety
        rows = snapshot["varieties"]
        if type(index) is not int or not 0 <= index < len(rows) or rows[index][0] != vid:
            raise ValueError(f"monster variety {index} is not {vid!r} in this snapshot")
        pct = rows[index][1]
    if rarity != "normal" and rarity not in snapshot["rarity_poise_final"]:
        raise ValueError("rarity is normal, magic, rare or unique")
    more = Fraction(100 + (snapshot["rarity_poise_final"][rarity] if rarity != "normal" else 0), 100)
    return _fl(_fl(Fraction(table[level - 1] * pct, 100)) * more + Fraction(1, 2))


def primed_percent(snapshot, rarity):
    return snapshot["rules"]["primed_" + rarity]


def hit_averages(ranges, crit_multiplier, enemy, rules):
    """(hit, crit): {type: average damage after the enemy's armour and resistances} of a hit and of a crit."""
    avg = {t: (Fraction(lo) + Fraction(hi)) / 2 for t, lo, hi in ranges}
    return mitigate(avg, enemy, rules), mitigate({t: v * Fraction(crit_multiplier) for t, v in avg.items()}, enemy, rules)


def _daze(snapshot, inp, rate_landing):
    """(chance per landing hit as a fraction, magnitude factor of the extra buildup, uptime of Daze)."""
    r = snapshot["rules"]
    p = min(inp.daze_chance, Fraction(100)) / 100
    if p == 0 or rate_landing == 0:
        return p, Fraction(0), Fraction(0)
    duration = r["daze_duration"] * max(Fraction(100) + inp.daze_duration, Fraction(0)) / 100
    uptime = _sig(1 - math.exp(-float(p * rate_landing * duration)))
    if inp.daze_permyriad:
        # The build sets the buff's own stat: a final change of the threshold in permyriad, so the buildup is its inverse.
        extra = Fraction(10000, 10000 + max(inp.daze_permyriad, Fraction(-9999))) - 1
    else:
        extra = Fraction(r["daze_more_buildup"], 100) * max(Fraction(100) + inp.daze_magnitude, Fraction(0)) / 100
    return p, extra, uptime


def cycle(per_hit, hits_per_s, duration, modifier, modifier_duration, decay_delay, decay_rate, prime):
    """The enemy's bar. per_hit: percent of the bar one landing hit builds; hits_per_s: landing hits a second; duration: seconds stunned;
    modifier: percent added to the threshold after a stun, for modifier_duration seconds counted from the stun's start (the bar
    does not fill while stunned); decay: after decay_delay seconds without a hit the bar empties decay_rate percent a second, taken
    off each gap between hits; prime: the share of the bar that primes. Steady state of stun after stun. A dict."""
    out = {"stuns": False, "downtime": Fraction(0), "fill_s": None, "cycle_s": None, "primed_uptime": Fraction(0),
           "net_per_hit": Fraction(0), "hits_to_fill": None, "penalty_window_s": Fraction(0)}
    if per_hit <= 0 or hits_per_s <= 0:
        out["reason"] = "no buildup"
        return out
    gap = 1 / hits_per_s
    lost = decay_rate * max(gap - decay_delay, Fraction(0))
    net = per_hit - lost
    out["net_per_hit"] = net
    if net <= 0:
        out["reason"] = "the bar empties between hits"
        return out
    mult = 1 + Fraction(modifier) / 100
    window = max(Fraction(modifier_duration) - duration, Fraction(0))
    slow = net * hits_per_s / mult   # percent a second while harder to stun
    fast = net * hits_per_s
    acc = window * slow
    if acc >= 100:
        fill = 100 / slow
        t_prime = prime / slow
    else:
        fill = window + (100 - acc) / fast
        t_prime = prime / slow if prime <= acc else window + (prime - acc) / fast
    cyc = fill + duration
    out.update(stuns=True, fill_s=fill, cycle_s=cyc, downtime=duration / cyc, hits_to_fill=100 / net,
               primed_uptime=min((fill - t_prime + duration) / cyc, Fraction(1)), penalty_window_s=window)
    return out


def dealt(snapshot, inp, scenario, hit, crit, crit_p, hit_p, rate, melee):
    """The enemy side. hit, crit: {type: damage after mitigation} (see `hit_averages`); crit_p, hit_p: chances (Fractions in 0..1);
    rate: attempts a second; melee: the skill is a Melee skill. A dict (heavy stun, pin, daze)."""
    r, c = snapshot["rules"], snapshot["constants"]
    if scenario.rarity not in ("normal", "magic", "rare", "unique"):
        raise ValueError("rarity is normal, magic, rare or unique")
    if scenario.enemy_level is None:
        raise ValueError("stun needs the enemy level (its poise threshold divides the damage)")
    poise = poise_threshold(snapshot, scenario.enemy_level, scenario.rarity, scenario.variety)
    land = Fraction(rate) * Fraction(hit_p)
    if inp.daze_on_crit and hit.get("physical", 0) > 0:
        inp.daze_chance = 100 - (100 - min(inp.daze_chance, Fraction(100))) * (1 - Fraction(crit_p))
    p_daze, daze_extra, daze_up = _daze(snapshot, inp, land)
    out = {"poise_threshold": poise, "landing_hits_per_s": land, "daze": {"chance_per_hit": p_daze, "uptime": daze_up,
                                                                           "extra_buildup": daze_extra}}
    def weighted(types, scale_physical):
        total = Fraction(0)
        for t in types:
            d = (1 - Fraction(crit_p)) * hit.get(t, 0) + Fraction(crit_p) * crit.get(t, 0)
            total += d * (1 + Fraction(r["player_physical_more"], 100) if t == "physical" and scale_physical else 1)
        return total
    ot = snapshot["ot"]["monster"]
    # heavy stun
    types = tuple(t for t in TYPES if t not in NON_STUN)
    dmg = weighted(types, True) * (1 + Fraction(r["player_physical_more"], 100) if melee else 1)
    heavy_per_hit = (dmg * Fraction(c["HeavyStunDamageScale"]).limit_denominator(10 ** 6) / poise * 100
                     * (100 + inp.buildup_inc) / 100 * inp.buildup_more * (1 + daze_up * daze_extra))
    if not inp.enemy_threshold:
        raise ValueError("the build's auras leave the enemy no Stun Threshold: not covered yet")
    heavy_per_hit /= inp.enemy_threshold
    if inp.cannot_fill:  # #379: a support whose hits cannot fill the bar
        heavy_per_hit = Fraction(0)
    prime = Fraction(primed_percent(snapshot, scenario.rarity if scenario.rarity != "normal" else "normal"))
    heavy = cycle(heavy_per_hit, land, Fraction(ot["base_heavy_stun_duration_ms"], 1000), Fraction(c["HeavyStunThresholdModifier"]),
                  Fraction(c["HeavyStunModifierDuration"]).limit_denominator(1000), Fraction(ot["poise_decay_delay_ms"], 1000),
                  Fraction(ot["poise_decay_%_per_second"]), prime)
    heavy.update(per_hit=heavy_per_hit, prime_percent=prime, duration_s=Fraction(ot["base_heavy_stun_duration_ms"], 1000))
    out["heavy_stun"] = heavy
    if scenario.pins:
        pd = weighted(("physical",), False)
        pin_per_hit = (pd * Fraction(c["PinDamageScale"]).limit_denominator(10 ** 6) / poise * 100 * (100 + inp.pin_inc) / 100)
        duration = Fraction(c["PinDuration"]) * max(100 + inp.pin_duration_inc, Fraction(0)) / 100
        pin = cycle(pin_per_hit, land, duration, Fraction(c["PinThresholdModifier"]), Fraction(c["PinModifierDuration"]),
                    Fraction(ot["poise_decay_delay_ms"], 1000), Fraction(ot["poise_decay_%_per_second"]), Fraction(0))
        pin.update(per_hit=pin_per_hit, duration_s=duration)
        out["pin"] = pin
    return out


RAMP_STAT = "light_stun_threshold_+%_final_per_number_of_times_stunned_in_past_duration_from_ot"
RAMP_WINDOW = "x_ms_for_number_of_times_stunned_in_past_duration_from_ot"


def taken(snapshot, inp, life, energy_shield, damage, hit_rate, evade_pct, melee, shield_pool=None):
    """The player side. damage: {type: damage taken from one landing hit} (after mitigation, before block); hit_rate: enemy hits a
    second; evade_pct: chance to evade. shield_pool: the pool the "percent of maximum Energy Shield" stat takes its share of (default the
    energy shield; Mana with its keystone); the share is rounded half away from zero (0x27df7b0). A dict: chance per hit, duration, stunned share.

    Repeat rule (Character.ot): each stun in the past 4 s multiplies the threshold by one more 50 percent (linear: 100 + 50 x N). In
    steady state N is 4 s times the stun rate and the rate depends on N, so N solves `s N^2 + N = window x rate x raw`. A chance
    under the minimum is no stun: the count then rests where the chance equals the minimum, with stuns often enough to hold it."""
    ot = snapshot["ot"]["character"]
    base = Fraction(energy_shield if inp.threshold_from_es else life)
    pool = energy_shield if shield_pool is None else shield_pool
    share = int(Fraction(pool) * max(inp.threshold_es_pct, 0) / 100 + Fraction(1, 2))
    threshold = (base + inp.threshold_add + share) * max(100 + inp.threshold_inc, 0) / 100 * inp.threshold_more
    mon = snapshot["ot"]["monster"]
    phys_w = 1 + Fraction(mon["physical_hit_damage_stun_multiplier_+%_final_from_ot"], 100)
    melee_w = 1 + Fraction(mon["melee_hit_damage_stun_multiplier_+%_final_from_ot"], 100) if melee else 1
    weighted = sum((_sig(v) * (phys_w if t == "physical" else 1) for t, v in damage.items()), Fraction(0)) * melee_w
    raw0 = Fraction(10 ** 9) if threshold <= 0 else weighted / threshold      # uncapped: the ramp can bring it under 1
    minimum = Fraction(snapshot["constants"]["LightStunMinimumChancePlayer"], 100)
    avoid = Fraction(100) if inp.cannot_stun or inp.cannot_light_stun else min(inp.avoid, Fraction(100))
    keep = (100 - avoid) / 100
    duration = (Fraction(ot["stun_base_duration_override_ms"], 1000) * max(100 + inp.duration_self_inc, Fraction(0)) / 100
                / max(Fraction(100) + inp.recovery_inc, Fraction(1)) * 100)
    step, window = Fraction(ot[RAMP_STAT], 100), Fraction(ot[RAMP_WINDOW], 1000)
    rate = Fraction(hit_rate) * (1 - Fraction(evade_pct) / 100) * keep      # stuns a second at chance 1
    n, p = Fraction(0), min(raw0, Fraction(1)) if min(raw0, Fraction(1)) >= minimum else Fraction(0)
    if p and rate > 0 and step > 0:
        n = window * rate
        if raw0 / (1 + step * n) >= 1:
            p = Fraction(1)
        else:
            n = _sig((-1 + math.sqrt(1 + 4 * float(step * window * rate * raw0))) / (2 * float(step)))
            p = raw0 / (1 + step * n)
            if p < minimum:
                n = (raw0 / minimum - 1) / step
                p = n / (window * rate)
    elif p and rate > 0:
        n = window * rate * p
    chance = keep * p
    lam = Fraction(hit_rate) * (1 - Fraction(evade_pct) / 100) * chance
    return {"threshold": threshold, "weighted_damage": weighted, "chance_before_minimum": min(raw0, Fraction(1)), "chance_per_hit": chance,
            "avoid": avoid, "recent_stuns": n, "threshold_final_multiplier": 1 + step * n, "duration_s": duration,
            "stuns_per_s": lam, "stunned_share": lam * duration / (1 + lam * duration)}


# Conditions of the hit rows that name an enemy state, as the stat lexicon words them (the game's words, verbatim), and the state each
# one means. A Stunned enemy is taken as Heavy Stunned (the Light Stun of an enemy is not modelled), so both words share a state.
STATE_WORDS = {"against Heavy Stunned Enemies": "heavy", "against Stunned Enemies": "heavy",
               "against Dazed Enemies": "dazed", "against Pinned Enemies": "pinned"}
# Mod and passive stats whose rows those words enable and the hit path applies once the condition holds.
STATE_STATS = {"damage_+%_vs_dazed_enemies": "dazed", "hit_damage_+%_against_pinned_enemies": "pinned",
               "critical_strike_multiplier_+_vs_stunned_enemies": "heavy",
               "projectile_damage_+%_against_heavy_stunned_enemies": "heavy",
               "passive_tree_mace_damage_+%_final_vs_heavy_stunned_enemies": "heavy"}
# Row names (the lexicon's) of those stats, for moving their units to applied in a score's coverage.
STATE_ROW_NAMES = {"Damage": ("Damage",), "CritMultiplier": ("CritMultiplier",)}


def state_rows(unapplied, held):
    """[(unapplied entry, words)] of the rows whose only unmet conditions name an enemy state; held: conditions already given."""
    out = []
    for u in unapplied:
        reason = u[4] if len(u) > 4 else ""
        if not str(reason).startswith("requires "):
            continue
        words = str(reason)[len("requires "):].split(", ")
        if all(w in STATE_WORDS or w in held for w in words) and any(w in STATE_WORDS and w not in held for w in words):
            out.append((u, words))
    return out


READER = "stun model (opt-in, score_stun)"
# Stats the model reads and no scoring path consumes in full: the reason is stated.
PARTIAL = {
    "hit_damage_pin_multiplier_+%": "the Pin uptime is reported; no scoring path reads it",
    "pin_duration_+%": "the Pin uptime is reported; no scoring path reads it",
    "stun_threshold_+%_when_not_stunned_recently": "applies only when the scenario declares the condition",
    "stun_threshold_+%_when_on_full_life": "applies only when the scenario declares the condition",
    "stun_threshold_+%_while_channelling": "applies only when the scenario declares the condition",
}


def claims():
    """{stat id: reader} of the mod and passive stats the scorer consumes (the coverage map imports it)."""
    from ..catalog.stun import VOCAB
    return {s: READER for s in sorted({*VOCAB, *STATE_STATS}) if s not in PARTIAL}


def partial_claims():
    """{stat id: (reader, reason)} of the stats read but consumed only in part."""
    return {s: (READER, why) for s, why in sorted(PARTIAL.items())}
