"""Shock, chill, freeze and electrocute the build puts on the enemy, from client rules (#344, opt-in).

Rules read from the client (`catalog.elemental_ailments`; the places in the executable are listed in docs/specs/elemental-ailments.md):
* Shock: a hit has 1 percent chance per 4 percent of the target's Ailment Threshold dealt as lightning damage (`ShockChanceMultiplier`
  25), worked out from the damage after resistance and penetration; a Shock makes the target take 20 percent increased damage
  (`BaseShockMagnitude`) for 8 seconds (4 on players).
* Chill: cold hits chill without a chance; the magnitude is `ChillEffectMultiplier` percent of the mitigated damage over the Ailment
  Threshold, at least 30 percent (smaller chills are ignored) and at most `ChillMaxEffect` (50) by default; 8 seconds (2 on players).
* Freeze: cold damage builds Freeze up. A hit adds `FreezeDamageScale` (2.1) times its damage over the monster's Poise Threshold; at
  100 percent the target is Frozen (cannot move or act) for 4 seconds.
* Electrocute: the same with `ElectrocuteDamageScale` 1.7, also 4 seconds, from lightning damage of hits that are allowed to build
  Electrocution only. An Electrified Impale explosion (40 percent of the stored damage) builds `ElectrifiedImpaleAOEMoreElectrocutionBuildup`
  (800) percent more.
* Each Freeze and Electrocute makes the next ones 6 times harder for 14 or 15 seconds, for both bars, and these add up
  (`combat.poise_bar`).
* "Unless otherwise stated, Debuffs of the same type do not stack": the strongest instance applies.
What the rules leave open is declared in `Scenario` or stated as an engine model choice in docs/specs/elemental-ailments.md. The
player side (what the enemy's hits do to the player) is `combat.elemental_taken`.

All arithmetic is exact (`Fraction`), except one real power per ailment (the share of time at least one hit applied it).
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from . import poise_bar
from .ailments import TYPES, HitInput  # noqa: F401  (HitInput is the hit the scorer builds for every ailment model)

MODEL = ("engine model choice: expected value over the hit and crit chance; hits arrive at a steady rate; the strongest instance of a "
         "debuff applies; the share of time an ailment is on is 1 - (1 - chance per hit) ^ (hits in one duration); freeze and "
         "electrocute are followed hit by hit, averaged over the phase of the hits (`combat.poise_bar`)")


# Row names the hit model's vocabulary gives the stats this model reads (`catalog/fixtures/stat_lexicon.json`): an unapplied row of
# the build's score with one of these names, the same source and value is the same unit as the stat, so it counts as read.
ROW_NAMES = {
    "shock_chance_+%": ("ShockChance",), "ailment_chance_+%": ("AilmentChance",), "elemental_ailment_chance_+%": ("AilmentChance",),
    "projectile_ailment_chance_+%": ("AilmentChance",), "one_handed_attack_ailment_chance_+%": ("AilmentChance",),
    "ailment_chance_+%_vs_rare_or_unique_enemy": ("AilmentChance",), "ailment_effect_+%": ("AilmentMagnitude",),
    "base_debuff_slow_magnitude_+%": ("SlowMagnitude",), "quarterstaff_hit_damage_freeze_multiplier_+%": ("FreezeBuildup",),
    "fragment_skill_hit_damage_freeze_multiplier_+%": ("FreezeBuildup",),
    "hit_damage_freeze_multiplier_+%_with_empowered_attacks": ("FreezeBuildup",),
    "shock_effect_+%": ("ShockMagnitude",), "chill_effect_+%": ("ChillMagnitude",),
    "non_damaging_ailment_effect_+%": ("AilmentMagnitude",), "elemental_ailment_magnitude_+%": ("AilmentMagnitude",),
    "shock_duration_+%": ("ShockDuration",), "chill_duration_+%": ("ChillDuration",), "freeze_duration_+%": ("FreezeDuration",),
    "hit_damage_freeze_multiplier_+%": ("FreezeBuildup",), "hit_damage_electrocute_multiplier_+%": ("ElectrocuteBuildup",),
}


@dataclass(frozen=True)
class Scenario:
    """What the build and the client do not state. Every entry is declared and reported with its label.

    enemy_level: monster level whose Ailment Threshold and Poise Threshold are used (required).
    threshold_inc: ((label, percent), ...) increased Ailment Threshold of the enemy (a modifier of the monster; no rarity has one). The
    executable adds it to the freeze and electrocute thresholds as well;
    drenched: the enemy is Drenched (more chance to shock and more freeze buildup, from the client popup);
    stats: ((source, stat id, value), ...) stat rows that are not on a node or item (a skill's own stats, a support);
    impale_explosions: ((label, stored damage, explosions per second), ...) Electrified Impale explosions on the target;
    conditions: the conditions that hold (`catalog.elemental_ailments.CONDITION` names the ones a stat asks for);
    rarity: "normal", "magic", "rare" or "unique" (more Poise Threshold and less slow effect on higher rarities; the enemy profile
    holds no rarity, so the caller states it); players: players in the area (more Poise Threshold and less slow effect for each
    beyond the first); poise_percent: `MonsterVarieties.PoiseThreshold` of the monster, a percent (100 for most, several hundred for bosses);
    consumed: ((ailment, seconds it lasts before the build consumes it), ...) for freeze or electrocute: the Consume popup gives the enemy
    1 second of immunity to a debuff after it is consumed."""

    enemy_level: int | None = None
    threshold_inc: tuple = ()
    drenched: bool = False
    stats: tuple = ()
    impale_explosions: tuple = ()
    conditions: frozenset = frozenset()
    rarity: str = "normal"
    players: int = 1
    consumed: tuple = ()
    poise_percent: int = 100


@dataclass(frozen=True)
class Context:
    """What the skill is, for stats that apply to some hits only: attack, spell, projectile, fragment (tags of the skill), weapon_class (item
    class id of the main hand), rarity of the enemy, conditions that hold."""

    attack: bool = False
    spell: bool = False
    projectile: bool = False
    fragment: bool = False
    weapon_class: str | None = None
    rarity: str = "normal"
    conditions: frozenset = frozenset()

    def holds(self, scope):
        w = self.weapon_class or ""
        return {"projectile": self.projectile, "spell": self.spell, "fragment": self.fragment, "quarterstaff": self.attack and w == "Warstaff",
                "one_handed_attack": self.attack and (w.startswith("One Hand") or w in ONE_HANDED),
                "rare_or_unique": self.rarity in ("rare", "unique")}[scope]


NEVER_FULL = f"the buildup never fills the bar (within {poise_bar.HITS} hits)"
ONE_HANDED = ("Claw", "Dagger", "Spear", "Flail")   # martial one-handed classes not named "One Hand ..."
AILMENTS = ("shock", "chill", "freeze", "electrocute")


def context(tags, weapon_class, scenario):
    return Context("Attack" in tags, "Spell" in tags, "Projectile" in tags, "Fragment" in tags, weapon_class, scenario.rarity,
                   frozenset(scenario.conditions))


class Inputs:
    """The build's elemental ailment stats, read from raw stat rows with the engine vocabulary."""

    def __init__(self):
        def zero():
            return {a: 0 for a in AILMENTS}

        def none():
            return {a: [] for a in AILMENTS}
        self.chance_base, self.chance_inc, self.chance_more, self.damage_more = zero(), zero(), none(), none()
        self.always = {"shock": False}
        self.never = set()
        self.freeze_chance = 0
        self.effect_inc, self.effect_inc_crit, self.effect_more, self.min_effect = zero(), zero(), none(), zero()
        self.duration_inc, self.duration_more = zero(), none()
        self.buildup_inc, self.buildup_more = zero(), none()
        self.enable = set()
        self.taken = zero()
        self.taken_magnitude = set()
        self.can = {a: set() for a in AILMENTS}
        self.consumed = []
        self.feeds = {}
        self.skipped = []


_SUMS = ("chance_base", "chance_inc", "effect_inc", "effect_inc_crit", "duration_inc", "buildup_inc", "taken")
_FINALS = ("chance_more", "damage_more", "effect_more", "duration_more", "buildup_more")


def read_stats(rows, ctx=Context()):
    """Inputs of the raw rows [(source, stat id, value)] for a skill described by `ctx`."""
    from ..catalog.elemental_ailments import CONDITION, LOCAL, SCOPE, UNMODELLED, VOCAB
    out = Inputs()
    for source, stat, value in rows:
        if stat in UNMODELLED:
            out.skipped.append((source, stat, value, UNMODELLED[stat]))
            continue
        entry = VOCAB.get(stat)
        if entry is None:
            continue
        if stat in LOCAL and not (ctx.attack and source.startswith("item:Weapon")):
            out.skipped.append((source, stat, value, "weapon stat: needs an attack with the worn weapon"))
            continue
        if stat in SCOPE and not ctx.holds(SCOPE[stat]):
            out.skipped.append((source, stat, value, f"does not apply to this hit: {SCOPE[stat]}"))
            continue
        if stat in CONDITION and CONDITION[stat] not in ctx.conditions:
            out.skipped.append((source, stat, value, f"condition not declared: {CONDITION[stat]}"))
            continue
        role, target = entry
        names = (target,) if isinstance(target, str) else tuple(target)
        if role in _SUMS:
            for a in names:
                getattr(out, role)[a] += value
        elif role in _FINALS:
            for a in names:
                getattr(out, role)[a].append(value)
        elif role == "always":
            out.always[target] = out.always[target] or bool(value)
        elif role == "never":
            if value:
                out.never |= set(names)
        elif role == "freeze_chance":
            out.freeze_chance += value
        elif role == "min_effect":
            out.min_effect[target] = max(out.min_effect[target], value)
        elif role == "enable":
            out.enable.add(target)
            names = ("electrocute",)
        elif role == "taken_magnitude":
            out.taken_magnitude |= set(names)
        elif role == "can":
            out.can[target[0]].add(target[1])
            names = (target[0],)
        out.consumed.append((source, stat, value))
        out.feeds[(source, stat, value)] = names
    return out


def skill_stats(snapshot, skill, level, part=1):
    """[(source, stat id, value)] of the ailment stats in the skill's own stat set."""
    for effect, lv, pt, stats in snapshot["skills"]:
        if effect == skill and lv == level and pt == part:
            return [(f"skill:{skill}", stat, stats[stat]) for stat in sorted(stats)]
    return []


def used(inp, applied):
    """(consumed, skipped): a stat that feeds only an ailment that did not apply changed nothing, so it is not counted read. `applied`
    also names the ailments a "cannot inflict" stat of the build stopped."""
    keep, drop = [], list(inp.skipped)
    for row in inp.consumed:
        feeds = inp.feeds[row]
        if any(f in applied for f in feeds):
            keep.append(row)
        else:
            drop.append((*row, "feeds " + ", ".join(feeds) + ": not inflicted"))
    return keep, drop


def _threshold(table, level, what):
    if type(level) is not int or not 1 <= level <= len(table):
        raise ValueError(f"enemy level must be 1..{len(table)} ({what})")
    return table[level - 1]


def _frac(x):
    return Fraction(str(x)) if isinstance(x, float) else Fraction(x)


def _power(base, exponent):
    """base ** exponent for Fractions, the one real power of the model (rounded to 12 digits, then exact again)."""
    if base <= 0:
        return Fraction(0) if exponent > 0 else Fraction(1)
    return Fraction(str(round(float(base) ** float(exponent), 12)))


def _types(base, inp, ailment):
    out = set(base)
    for t in inp.can.get(ailment, ()):
        out |= set(TYPES) if t == "all" else {"fire", "cold", "lightning"} if t == "elemental" else {t}
    return tuple(t for t in TYPES if t in out)


def _product(finals):
    out = Fraction(1)
    for m in finals:
        out *= max(Fraction(100 + m, 100), Fraction(0))
    return out


def _averages(hit, types, dealt):
    """(average damage of a hit, of a critical hit) summed over the damage types. dealt: ({type: damage}, {type: damage}) after the
    enemy's mitigation (`stun.hit_averages`); None: the hit as it is."""
    if dealt is not None:
        return tuple(sum((_frac(d.get(t, 0)) for t in types), Fraction(0)) for d in dealt)
    ranges = {t: (lo, hi) for t, lo, hi in hit.ranges}
    avg = sum((Fraction(ranges[t][0]) + ranges[t][1] for t in types if t in ranges), Fraction(0)) / 2
    return avg, avg * hit.crit_multiplier


def _round(x):
    """To the nearest whole number, a half up (the client adds 0.5 and cuts)."""
    return (x + Fraction(1, 2)) // 1


def _raw_threshold(snapshot, scenario):
    thr = Fraction(_threshold(snapshot["ailment_threshold"], scenario.enemy_level, "Ailment Threshold"))
    return thr * _threshold_factor(scenario)


def _threshold_factor(scenario):
    factor = 1 + sum((Fraction(v) for _, v in scenario.threshold_inc), Fraction(0)) / 100
    if factor <= 0:
        raise ValueError("threshold_inc must leave a threshold above 0")
    return factor


def poise_threshold(snapshot, scenario):
    """The maximum of the enemy's bars: the level's row, times the monster's own percent, the rarity's final modifier and the one for
    additional players. Whole numbers as in the client: the first product is cut, the next two are rounded. The increases
    (`threshold_inc`) divide the buildup in the client; here they multiply the maximum, which gives the same share."""
    if scenario.rarity not in ("normal", "magic", "rare", "unique"):
        raise ValueError("rarity must be normal, magic, rare or unique")
    if type(scenario.players) is not int or scenario.players < 1:
        raise ValueError("players must be 1 or more")
    if type(scenario.poise_percent) is not int or scenario.poise_percent < 1:
        raise ValueError("poise_percent must be 1 or more")
    p = snapshot["poise"]
    base = Fraction(_threshold(snapshot["poise_threshold"], scenario.enemy_level, "Poise Threshold"))
    per_player = p["ot"]["monster"]["poise_threshold_+%_final_per_additional_player"] + p["per_player_final"].get(scenario.rarity, 0)
    whole = _round(base * scenario.poise_percent // 100 * Fraction(100 + p["rarity_final"].get(scenario.rarity, 0), 100))
    return _round(whole * (1 + Fraction(per_player * (scenario.players - 1), 100))) * _threshold_factor(scenario)


def _stopped(name, inp, out):
    """Mark `out` as stopped by a "cannot inflict" stat, if one holds."""
    if name in inp.never:
        out.update(stopped=True, reason=f"the build cannot inflict {name}")
        return True
    return False


def strongest(classes, n):
    """Expected strongest magnitude over n hits (a time share): classes [(chance per hit, magnitude)]. Also the share
    of time at least one applied. A hit that applies nothing is the rest of the chance. Returns (uptime, time average magnitude)."""
    live = sorted((c for c in classes if c[0] > 0 and c[1] > 0), key=lambda c: -c[1])
    total = sum((c[0] for c in live), Fraction(0))
    if not live or n <= 0:
        return Fraction(0), Fraction(0)
    uptime, mean, whole = Fraction(0), Fraction(0), n // 1
    for k, share in ((whole, 1 - (n - whole)), (whole + 1, n - whole)):   # a duration holds one of the two whole numbers of hits around n
        uptime += share * (1 - _power(1 - total, k))
        above = Fraction(0)
        for p, m in live:
            mean += share * m * (_power(1 - above, k) - _power(1 - above - p, k))
            above += p
    return uptime, mean


def shock(snapshot, inp, hit, scenario, dealt=None):
    """Shock of a skill's hits: chance per hit, magnitude, duration, time on the enemy, damage taken multiplier. A dict."""
    c, r = snapshot["constants"], snapshot["rules"]
    out = {"ailment": "shock", "applies": False, "damage_taken_multiplier": Fraction(1)}
    types = _types(("lightning",), inp, "shock")
    avg, avg_crit = _averages(hit, types, dealt)
    always = inp.always["shock"]
    if avg <= 0 and not always and not inp.chance_base["shock"]:
        out.update(reason="no lightning damage", chance_per_hit=Fraction(0))
        return out
    if _stopped("shock", inp, out):
        out["chance_per_hit"] = Fraction(0)
        return out
    thr = _raw_threshold(snapshot, scenario)
    mult = Fraction(c["ShockChanceMultiplier"]) * _product(inp.damage_more["shock"])
    base, inc = Fraction(inp.chance_base["shock"]), Fraction(inp.chance_inc["shock"])
    final = _product(inp.chance_more["shock"])
    base = _round(base * final)   # the client puts the finals in the flat chance already and applies them to the total again
    more = (1 + Fraction(r["drenched_shock_more_percent"], 100) if scenario.drenched else Fraction(1)) * final

    def chance(dmg):
        return Fraction(100) if always else max(Fraction(0), min(Fraction(100), (dmg * mult / thr + base) * (100 + inc) / 100 * more))
    ch, cr = chance(avg), chance(avg_crit)
    p = (ch * (1 - hit.crit) + cr * hit.crit) / 100
    out.update(chance_on_hit=ch, chance_on_crit=cr, chance_per_hit=p, threshold=thr, source_types=list(types),
               source_average=avg, drenched=scenario.drenched)
    if p <= 0:
        out.update(reason="no chance to inflict")
        return out
    duration = Fraction(c["BaseShockDuration"]) * max(Fraction(100 + inp.duration_inc["shock"], 100), Fraction(0)) * _product(inp.duration_more["shock"])
    final = _product(inp.effect_more["shock"])

    def magnitude(extra):
        return max(Fraction(c["BaseShockMagnitude"]) * max(Fraction(100 + inp.effect_inc["shock"] + extra, 100), Fraction(0)) * final,
                   Fraction(inp.min_effect["shock"]))
    mn, mc = magnitude(0), magnitude(inp.effect_inc_crit["shock"])
    n = hit.hit * hit.rate * duration
    uptime, average = strongest([(hit.hit * (1 - hit.crit) * ch / 100, mn), (hit.hit * hit.crit * cr / 100, mc)], hit.rate * duration)
    out.update(applies=True, duration_s=duration, magnitude_percent=average / uptime if uptime else mn, magnitude_on_hit=mn,
               magnitude_on_crit=mc, hits_in_duration=n, uptime=uptime, damage_taken_multiplier=1 + average / 100,
               stacking="strongest instance applies (client Debuff popup); a second Shock is not modelled")
    return out


def chill(snapshot, inp, hit, scenario, dealt=None):
    """Chill of a skill's hits: magnitude per hit, duration, time on the enemy, enemy action speed. A dict."""
    c, r = snapshot["constants"], snapshot["rules"]
    out = {"ailment": "chill", "applies": False, "action_speed_factor": Fraction(1), "damage_taken_percent": Fraction(0)}
    types = _types(("cold",), inp, "chill")
    avg, avg_crit = _averages(hit, types, dealt)
    if avg <= 0:
        out.update(reason="no cold damage")
        return out
    if _stopped("chill", inp, out):
        return out
    thr = _raw_threshold(snapshot, scenario)
    final = _product(inp.effect_more["chill"])
    floor_stat = Fraction(inp.min_effect["chill"])
    minimum = Fraction(r["chill_minimum_percent"])
    maximum = Fraction(c["ChillMaxEffect"])

    def effect(extra):
        return max(Fraction(100 + inp.effect_inc["chill"] + extra, 100), Fraction(0)) * final

    def magnitude(dmg, extra):
        m = Fraction(c["ChillEffectMultiplier"]) * dmg / thr * effect(extra)
        if floor_stat:
            m = max(m, floor_stat)  # "always reduce Action Speed by at least": a smaller chill is not ignored
        return Fraction(0) if m < minimum and not floor_stat else min(m, maximum)
    mn, mc = magnitude(avg, 0), magnitude(avg_crit, inp.effect_inc_crit["chill"])
    out.update(magnitude_on_hit=mn, magnitude_on_crit=mc, threshold=thr, source_types=list(types), source_average=avg)
    if mn <= 0 and (mc <= 0 or hit.crit <= 0):
        out.update(reason="chill smaller than the minimum is ignored",
                   threshold_needed_for_minimum=avg * Fraction(c["ChillEffectMultiplier"]) * effect(0) / minimum)
        return out
    duration = Fraction(c["BaseChillDuration"]) * max(Fraction(100 + inp.duration_inc["chill"], 100), Fraction(0)) * _product(inp.duration_more["chill"])
    n = hit.hit * hit.rate * duration
    uptime, average = strongest([(hit.hit * (1 - hit.crit), mn), (hit.hit * hit.crit, mc)], hit.rate * duration)
    slow, less = slow_effect(snapshot, average, scenario)
    out.update(applies=True, duration_s=duration, hits_in_duration=n, uptime=uptime, magnitude_percent=average,
               slow_percent=slow, slow_less_percent=less, action_speed_factor=1 - slow / 100, maximum_percent=maximum, minimum_percent=minimum,
               damage_taken_percent=average if "chill" in inp.taken_magnitude else Fraction(0),
               stacking="strongest instance applies (client Debuff popup); a second Chill is not modelled")
    return out


def slow_effect(snapshot, slow, scenario):
    """(slow percent, percent less) after the Slow popup's rules: less effect on higher rarities and for each player beyond the first,
    and a monster is never slowed below the floor (25 percent of its base speed). Slows multiply, so the factor is 1 - slow."""
    r = snapshot["rules"]
    if scenario.rarity not in ("normal", "magic", "rare", "unique"):
        raise ValueError("rarity must be normal, magic, rare or unique")
    if type(scenario.players) is not int or scenario.players < 1:
        raise ValueError("players must be 1 or more")
    keep = Fraction(100 - (0 if scenario.rarity == "normal" else r[f"slow_less_{scenario.rarity}_percent"]), 100)
    keep *= max(Fraction(100 - r["slow_less_per_extra_player_percent"] * (scenario.players - 1), 100), Fraction(0))
    slow = min(slow * keep, Fraction(100 - r["slow_floor_percent_of_base_speed"]))
    return slow, 100 - keep * 100


def _events(hit, scenario):
    """(seconds between two events, [chance of a normal hit, of a critical hit, of each Electrified Impale explosion]): the one stream both
    bars see. What is left of the chances is a miss."""
    rates = [Fraction(rate) for _, _, rate in scenario.impale_explosions]
    total = hit.rate + sum(rates, Fraction(0))
    if total <= 0:
        return Fraction(0), []
    land = hit.rate * hit.hit
    return 1 / total, [x / total for x in (land * (1 - hit.crit), land * hit.crit, *rates)]


def _bar(name, snapshot, inp, hit, scenario, dealt):
    """(what a hit builds, the `poise_bar.Bar` or None) of Freeze or Electrocute."""
    c, r = snapshot["constants"], snapshot["rules"]
    out = {"ailment": name, "applies": False, "downtime": Fraction(0), "events_per_s": Fraction(0)}
    if name == "freeze":
        types = _types(("cold",), inp, "freeze")
    elif "all" in inp.enable:
        types = TYPES
    else:
        types = tuple(t for t in TYPES if t in inp.enable)
    avg, avg_crit = _averages(hit, types, dealt)
    explosions = [(lbl, Fraction(dmg), Fraction(rate)) for lbl, dmg, rate in scenario.impale_explosions] if name == "electrocute" else []
    outright = min(Fraction(inp.freeze_chance, 100), Fraction(1)) if name == "freeze" else Fraction(0)
    if avg <= 0 and not explosions and outright <= 0:
        out.update(reason=("no cold damage" if name == "freeze" else "no lightning damage allowed to build Electrocution"))
        return out, None
    if _stopped(name, inp, out):
        return out, None
    poise = poise_threshold(snapshot, scenario)
    scale = _frac(c["FreezeDamageScale" if name == "freeze" else "ElectrocuteDamageScale"])
    inc = Fraction(inp.buildup_inc[name] + inp.chance_inc[name])
    more = _product(inp.buildup_more[name])
    if name == "freeze" and scenario.drenched:
        more *= 1 + Fraction(r["drenched_freeze_more_percent"], 100)
    per_damage = scale / poise * 100 * max(100 + inc, Fraction(0)) / 100 * more   # percent of the bar per point of damage
    mean = (avg * (1 - hit.crit) + avg_crit * hit.crit) * per_damage
    landing = hit.hit * hit.rate
    expl_per_s = Fraction(0)
    expl_rows = []
    for lbl, stored, rate in explosions:
        dmg = stored * Fraction(r["electrified_explosion_percent"], 100)
        buildup = dmg * per_damage * (1 + Fraction(c["ElectrifiedImpaleAOEMoreElectrocutionBuildup"], 100))
        expl_per_s += buildup * rate
        expl_rows.append({"label": lbl, "damage": dmg, "buildup_percent": buildup, "per_second": rate})
    duration = Fraction(c["FreezeDuration"])   # for both: the client's Electrocute starts with the Freeze duration (function 0x221b880)
    duration *= max(Fraction(100 + inp.duration_inc[name], 100), Fraction(0)) * _product(inp.duration_more[name])
    held, immune = duration, Fraction(0)
    for ail, secs in scenario.consumed:
        if ail == name:
            held, immune = min(duration, Fraction(str(secs))), Fraction(r["consume_immunity_s"])
    ot = snapshot["poise"]["ot"]["monster"]
    interval, weights = _events(hit, scenario)
    gains = [(avg * per_damage, outright), (avg_crit * per_damage, outright)]
    gains += [(x["buildup_percent"], Fraction(0)) for x in expl_rows] or [(Fraction(0), Fraction(0))] * len(scenario.impale_explosions)
    key = "Freeze" if name == "freeze" else "Electrocute"
    modifier, modifier_s = _frac(c[key + "ThresholdModifier"]), _frac(c[key + "ModifierDuration"])
    bar = poise_bar.Bar(name, held, modifier, modifier_s, tuple((w, g, x) for w, (g, x) in zip(weights, gains)), immune,
                        Fraction(ot["poise_decay_%_per_second"]), Fraction(ot["poise_decay_delay_ms"], 1000))
    out.update(source_types=list(types), source_average=avg, poise_threshold=poise, scale=scale, buildup_per_hit_percent=mean,
               buildup_on_hit_percent=avg * per_damage, buildup_on_crit_percent=avg_crit * per_damage,
               buildup_per_second_percent=mean * landing + expl_per_s, increased_percent=inc, more_factor=more, explosions=expl_rows,
               outright_chance=outright, duration_s=duration, held_s=held, consume_immunity_s=immune, threshold_modifier_percent=modifier,
               threshold_modifier_s=modifier_s, decay_per_interval_percent=bar.average(interval)[3])
    return out, bar


def buildup(snapshot, inp, hit, scenario, dealt=None):
    """Freeze and Electrocute together: they share the threshold modifiers each trigger leaves (`combat.poise_bar`). Returns
    (freeze dict, electrocute dict, share of time the enemy has at least one)."""
    r = snapshot["rules"]
    outs, bars = {}, []
    for name in ("freeze", "electrocute"):
        outs[name], bar = _bar(name, snapshot, inp, hit, scenario, dealt)
        if bar is not None:
            bars.append(bar)
    res = poise_bar.run(bars, _events(hit, scenario)[0]) if bars else {"bars": {}, "share": Fraction(0)}
    for name, got in res["bars"].items():
        out = outs[name]
        if not got["events_per_s"]:
            out["reason"] = NEVER_FULL
            continue
        per_s = got["events_per_s"]
        out.update(applies=True, downtime=got["share"], events_per_s=per_s, cycle_s=1 / per_s, time_to_fill_s=got["first_s"],
                   window_s=res["window_s"],
                   primed_at_percent=r["primed_percent"]["PrimedFreeze" if name == "freeze" else "PrimedElectrocution"],
                   consumes_extra={"rare": r[f"{name}_extra_consumes_rare"], "unique": r[f"{name}_extra_consumes_unique"]})
    fr, el = outs["freeze"], outs["electrocute"]
    for name, out in outs.items():
        out["damage_taken_percent"] = out["downtime"] * inp.taken[name]
    # Jolt (client popup): each Electrocute applies a Jolt, 5 percent more lightning damage taken for the Electrocute duration
    el["jolt_lightning_taken_percent"] = r["jolt_lightning_taken_percent"] if el["applies"] else 0
    return fr, el, res["share"]


def inflicted(snapshot, skill, tags, weapon_class, rows, hit, scenario, dealt):
    """What a build's hits do: (rows read, inputs, shock, chill, freeze, electrocute, share of time frozen or electrocuted). skill: (id,
    level, part), its own ailment stats are added to the raw `rows`; dealt: the damage after the enemy's mitigation."""
    _threshold_factor(scenario)   # refuses a declared threshold of 0 whatever the hit deals
    rows = list(rows) + skill_stats(snapshot, *skill)
    inp = read_stats(rows, context(tags, weapon_class, scenario))
    return (rows, inp, shock(snapshot, inp, hit, scenario, dealt), chill(snapshot, inp, hit, scenario, dealt),
            *buildup(snapshot, inp, hit, scenario, dealt))


def applied(res):
    """The ailments that applied or that a "cannot inflict" stat stopped (the stats read then changed the result)."""
    return {k for k, v in res.items() if v["applies"] or v.get("stopped")}


def combine(shock_out, chill_out, freeze_out, electrocute_out, downtime, lightning_share=Fraction(0)):
    """The effects the scorer uses: damage taken multiplier, enemy action speed and downtime, enemy output factor. Increases of the
    damage taken add up, each weighted by its share of time (the client sums the shock value with the other increases)."""
    speed = chill_out["action_speed_factor"]
    jolt = lightning_share * electrocute_out["downtime"] * electrocute_out["jolt_lightning_taken_percent"]
    taken = (shock_out["damage_taken_multiplier"]
             + (chill_out["damage_taken_percent"] + freeze_out["damage_taken_percent"] + electrocute_out["damage_taken_percent"] + jolt) / 100)
    return {"damage_taken_multiplier": taken, "enemy_action_speed": speed, "enemy_downtime": downtime,
            "enemy_output_factor": (1 - downtime) * speed, "jolt_damage_taken_percent": jolt,
            "downtime_basis": "share of time frozen or electrocuted, both bars simulated together"}


READER = "elemental ailment model (opt-in, score_elemental; scenario inputs: the enemy's level and rarity)"


def claims():
    """{stat id: reader} of the stats `ClientScorer.score_elemental` consumes for every build and skill they apply to: what the build
    inflicts, and what the enemy's hits inflict on the player."""
    from ..catalog.elemental_ailments import CONDITION, PARTIAL, SELF_VOCAB, VOCAB
    from .elemental_taken import READER as SELF_READER
    return {s: reader for vocab, reader in ((SELF_VOCAB, SELF_READER), (VOCAB, READER)) for s in vocab if s not in CONDITION and s not in PARTIAL}


def partial_claims():
    """{stat id: (reader, reason)} of the stats this model reads for a part of what they do."""
    from ..catalog.elemental_ailments import PARTIAL, SELF_VOCAB
    from .elemental_taken import READER as SELF_READER
    return {s: (SELF_READER if s in SELF_VOCAB else READER, why) for s, why in sorted(PARTIAL.items())}


def declared_claims():
    """{stat id: (reader, reason)} of the stats read only when the scenario declares their condition."""
    from ..catalog.elemental_ailments import CONDITION
    return {s: (READER, f"applies only when the scenario declares the condition {c}") for s, c in sorted(CONDITION.items())}


def skill_claims():
    """{stat id: reader} of the stats read from the skill's own stat set (`skill_stats`)."""
    from ..catalog.elemental_ailments import CONDITION, PARTIAL, SKILL_STATS, UNMODELLED
    return {s: READER for s in SKILL_STATS if s not in CONDITION and s not in UNMODELLED and s not in PARTIAL}
