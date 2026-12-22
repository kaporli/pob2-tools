"""Shock, chill, freeze and electrocute from client rules (#344, opt-in).

Rules read from the client (`catalog.elemental_ailments`):
* Shock: a hit has 1 percent chance per 4 percent of the target's Ailment Threshold dealt as lightning damage (`ShockChanceMultiplier`
  25); a Shock makes the target take 20 percent increased damage (`BaseShockMagnitude`) for 8 seconds (4 on players).
* Chill: cold hits chill without a chance; the magnitude is `ChillEffectMultiplier` percent of the damage over the Ailment Threshold,
  at least 30 percent (smaller chills are ignored) and at most `ChillMaxEffect` (50) by default; 8 seconds (2 on players).
* Freeze: cold damage builds Freeze up. The bar is the monster's Poise Threshold, a hit adds `FreezeDamageScale` times its damage over
  that threshold (2.1); at 100 percent the target is Frozen (cannot move or act) for 4 seconds (2 on players).
* Electrocute: the same with `ElectrocuteDamageScale` 1.7 and 5 seconds, from lightning damage of hits that are allowed to build
  Electrocution only. An Electrified Impale explosion (40 percent of the stored damage) builds `ElectrifiedImpaleAOEMoreElectrocutionBuildup`
  (800) percent more.
* "Unless otherwise stated, Debuffs of the same type do not stack": the strongest instance applies.
What the rules leave open is declared in `Scenario` or stated as an engine model choice in docs/specs/elemental-ailments.md.

All arithmetic is exact (`Fraction`), except one real power per ailment (the share of time at least one hit applied it).
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from . import support_stats
from .ailments import TYPES, HitInput  # noqa: F401  (HitInput is the hit the scorer builds for every ailment model)

MODEL = ("engine model choice: expected value over the hit and crit chance; hits arrive at a steady rate; the strongest instance of a "
         "debuff applies; the share of time an ailment is on is 1 - (1 - chance per hit) ^ (hits in one duration); freeze and "
         "electrocute buildup has no decay (the client states none), the bar fills in whole hits and an ailment's own buildup is not "
         "counted while it is on the target")


# Row names the hit model's vocabulary gives the stats this model reads (`catalog/fixtures/stat_lexicon.json`): an unapplied row of
# the build's score with one of these names, the same source and value is the same unit as the stat, so it counts as read.
ROW_NAMES = {
    "shock_chance_+%": ("ShockChance",), "ailment_chance_+%": ("AilmentChance",), "elemental_ailment_chance_+%": ("AilmentChance",),
    "shock_effect_+%": ("ShockMagnitude",), "chill_effect_+%": ("ChillMagnitude",),
    "non_damaging_ailment_effect_+%": ("AilmentMagnitude",), "elemental_ailment_magnitude_+%": ("AilmentMagnitude",),
    "shock_duration_+%": ("ShockDuration",), "chill_duration_+%": ("ChillDuration",), "freeze_duration_+%": ("FreezeDuration",),
    "hit_damage_freeze_multiplier_+%": ("FreezeBuildup",), "hit_damage_electrocute_multiplier_+%": ("ElectrocuteBuildup",),
}


@dataclass(frozen=True)
class Scenario:
    """What the build and the client do not state. Every entry is declared and reported with its label.

    enemy_level: monster level whose Ailment Threshold and Poise Threshold are used (required).
    threshold_inc: ((label, percent), ...) increased Ailment Threshold of the enemy (rarity, boss: the client holds no rarity value
    for it; the exe shows `virtual_ailment_threshold_+%` feeding the freeze and electrocute thresholds as well);
    drenched: the enemy is Drenched (more chance to shock and more freeze buildup, from the client popup);
    stats: ((source, stat id, value), ...) stat rows that are not on a node or item (a skill's own stats, a support);
    impale_explosions: ((label, stored damage, explosions per second), ...) Electrified Impale explosions on the target;
    conditions: the conditions that hold (reserved: no elemental stat of the vocabulary names one);
    rarity: "normal", "magic", "rare" or "unique" (the Slow popup: less slow effect on higher rarities; the enemy profile holds no
    rarity, so the caller states it); players: players in the area (10 percent less slow effect for each beyond the first);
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


class Inputs:
    """The build's elemental ailment stats, read from raw stat rows with the engine vocabulary."""

    def __init__(self):
        self.chance_base = {"shock": 0}
        self.chance_inc = {a: 0 for a in ("shock", "freeze", "electrocute")}
        self.always = {"shock": False}
        self.effect_inc = {"shock": 0, "chill": 0}
        self.min_effect = {"shock": 0, "chill": 0}
        self.duration_inc = {a: 0 for a in ("shock", "chill", "freeze", "electrocute")}
        self.buildup_inc = {"freeze": 0, "electrocute": 0}
        self.buildup_more = {"freeze": []}
        self.cond_buildup = {"freeze": 0}
        self.enable = set()
        self.taken = 0
        self.can = {a: set() for a in ("shock", "chill", "freeze")}
        self.consumed = []
        self.feeds = {}
        self.skipped = []
        support_stats.neutral(self, "elemental")  # #379: what only supports carry


def read_stats(rows):
    """Inputs of the raw rows [(source, stat id, value)]."""
    from ..catalog.elemental_ailments import UNMODELLED, VOCAB
    out = Inputs()
    for source, stat, value in rows:
        if stat in UNMODELLED:
            out.skipped.append((source, stat, value, UNMODELLED[stat]))
            continue
        entry = VOCAB.get(stat)
        if entry is None:
            continue
        role, target = entry
        names = (target,) if isinstance(target, str) else tuple(target)
        if role == "chance_base":
            out.chance_base[target] += value
        elif role == "chance_inc":
            for a in names:
                out.chance_inc[a] += value
        elif role == "always":
            out.always[target] = out.always[target] or bool(value)
        elif role == "effect_inc":
            for a in names:
                out.effect_inc[a] += value
        elif role == "min_effect":
            out.min_effect[target] = max(out.min_effect[target], value)
        elif role == "duration_inc":
            for a in names:
                out.duration_inc[a] += value
        elif role == "buildup_inc":
            for a in names:
                out.buildup_inc[a] += value
        elif role == "buildup_more":
            out.buildup_more[names[0]].append(value)
        elif role == "cond_buildup":
            out.cond_buildup[names[0]] += value
        elif role == "enable":
            out.enable.add(target)
        elif role == "taken":
            out.taken += value
        elif role == "can":
            out.can[target[0]].add(target[1])
        out.consumed.append((source, stat, value))
        out.feeds[(source, stat, value)] = ("electrocute",) if role in ("enable", "taken") else names if role != "can" else (target[0],)
    support_stats.apply("elemental", out, rows)
    return out


def used(inp, applied):
    """(consumed, skipped): a stat that feeds only an ailment that did not apply changed nothing, so it is not counted read."""
    keep, drop = [], list(inp.skipped)
    for row in inp.consumed:
        feeds = inp.feeds[row]
        if any(f in applied or f == support_stats.ALWAYS for f in feeds):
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


def _average(hit, types):
    ranges = {t: (lo, hi) for t, lo, hi in hit.ranges}
    lo = sum((ranges[t][0] for t in types if t in ranges), Fraction(0))
    hi = sum((ranges[t][1] for t in types if t in ranges), Fraction(0))
    return (lo + hi) / 2


def strongest(classes, n):
    """Expected strongest magnitude over n independent hits (a time share): classes [(chance per hit, magnitude)]. Also the share
    of time at least one applied. A hit that applies nothing is the rest of the chance. Returns (uptime, time average magnitude)."""
    live = sorted((c for c in classes if c[0] > 0 and c[1] > 0), key=lambda c: -c[1])
    total = sum((c[0] for c in live), Fraction(0))
    if not live or n <= 0:
        return Fraction(0), Fraction(0)
    uptime = 1 - _power(1 - total, n)
    above, mean = Fraction(0), Fraction(0)
    for p, m in live:
        mean += m * (_power(1 - above, n) - _power(1 - above - p, n))
        above += p
    return uptime, mean


def shock(snapshot, inp, hit, scenario):
    """Shock of a skill's hits: chance per hit, magnitude, duration, time on the enemy, damage taken multiplier. A dict."""
    c, r = snapshot["constants"], snapshot["rules"]
    out = {"ailment": "shock", "applies": False}
    types = _types(("lightning",), inp, "shock")
    avg = _average(hit, types)
    always = inp.always["shock"]
    if "shock" in inp.cannot:
        out.update(reason="a support stops the skill from inflicting it", chance_per_hit=Fraction(0), damage_taken_multiplier=Fraction(1))
        return out
    if avg <= 0 and not always:
        out.update(reason="no lightning damage", chance_per_hit=Fraction(0), damage_taken_multiplier=Fraction(1))
        return out
    thr = _threshold(snapshot["ailment_threshold"], scenario.enemy_level, "Ailment Threshold")
    thr = Fraction(thr) * (1 + sum((Fraction(v) for _, v in scenario.threshold_inc), Fraction(0)) / 100)
    mult = Fraction(c["ShockChanceMultiplier"])
    base, inc = Fraction(inp.chance_base["shock"]), Fraction(inp.chance_inc["shock"])
    more = 1 + Fraction(r["drenched_shock_more_percent"], 100) if scenario.drenched else Fraction(1)
    more *= inp.chance_more["shock"]

    def chance(dmg):
        return Fraction(100) if always else min(Fraction(100), (dmg * mult / thr + base) * (100 + inc) / 100 * more)
    ch, cr = chance(avg), chance(avg * hit.crit_multiplier)
    p = (ch * (1 - hit.crit) + cr * hit.crit) / 100
    out.update(chance_on_hit=ch, chance_on_crit=cr, chance_per_hit=p, threshold=thr, source_types=list(types),
               source_average=avg, drenched=scenario.drenched)
    if p <= 0:
        out.update(reason="no chance to inflict", damage_taken_multiplier=Fraction(1))
        return out
    duration = Fraction(c["BaseShockDuration"]) * max(Fraction(100 + inp.duration_inc["shock"], 100), Fraction(0)) * inp.duration_more["shock"]
    magnitude = max(Fraction(c["BaseShockMagnitude"]) * max(Fraction(100 + inp.effect_inc["shock"], 100), Fraction(0)) * inp.effect_more["shock"],
                    Fraction(inp.min_effect["shock"]))
    n = hit.hit * hit.rate * duration
    uptime, _ = strongest([(p, magnitude)], n)
    out.update(applies=True, duration_s=duration, magnitude_percent=magnitude, hits_in_duration=n, uptime=uptime,
               damage_taken_multiplier=1 + uptime * magnitude / 100,
               stacking="strongest instance applies (client Debuff popup); a second Shock is not modelled")
    return out


def chill(snapshot, inp, hit, scenario):
    """Chill of a skill's hits: magnitude per hit, duration, time on the enemy, enemy action speed. A dict."""
    c, r = snapshot["constants"], snapshot["rules"]
    out = {"ailment": "chill", "applies": False}
    types = _types(("cold",), inp, "chill")
    avg = _average(hit, types)
    if "chill" in inp.cannot:
        out.update(reason="a support stops the skill from inflicting it", action_speed_factor=Fraction(1))
        return out
    if avg <= 0:
        out.update(reason="no cold damage", action_speed_factor=Fraction(1))
        return out
    thr = _threshold(snapshot["ailment_threshold"], scenario.enemy_level, "Ailment Threshold")
    thr = Fraction(thr) * (1 + sum((Fraction(v) for _, v in scenario.threshold_inc), Fraction(0)) / 100)
    eff = max(Fraction(100 + inp.effect_inc["chill"], 100), Fraction(0)) * inp.effect_more["chill"]
    floor_stat = Fraction(inp.min_effect["chill"])
    minimum = Fraction(r["chill_minimum_percent"])
    maximum = Fraction(c["ChillMaxEffect"])

    def magnitude(dmg):
        m = Fraction(c["ChillEffectMultiplier"]) * dmg / thr * eff
        if floor_stat:
            m = max(m, floor_stat)  # "always reduce Action Speed by at least": a smaller chill is not ignored
        return Fraction(0) if m < minimum and not floor_stat else min(m, maximum)
    mn, mc = magnitude(avg), magnitude(avg * hit.crit_multiplier)
    out.update(magnitude_on_hit=mn, magnitude_on_crit=mc, threshold=thr, source_types=list(types), source_average=avg)
    if mn <= 0 and (mc <= 0 or hit.crit <= 0):
        out.update(reason="chill smaller than the minimum is ignored", action_speed_factor=Fraction(1),
                   threshold_needed_for_minimum=avg * Fraction(c["ChillEffectMultiplier"]) * eff / minimum)
        return out
    duration = Fraction(c["BaseChillDuration"]) * max(Fraction(100 + inp.duration_inc["chill"], 100), Fraction(0)) * inp.duration_more["chill"]
    n = hit.hit * hit.rate * duration
    uptime, average = strongest([(1 - hit.crit, mn), (hit.crit, mc)], n)
    slow, less = slow_effect(snapshot, average, scenario)
    out.update(applies=True, duration_s=duration, hits_in_duration=n, uptime=uptime, magnitude_percent=average,
               slow_percent=slow, slow_less_percent=less, action_speed_factor=1 - slow / 100, maximum_percent=maximum, minimum_percent=minimum,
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


def _buildup(name, snapshot, inp, hit, scenario, chill_uptime):
    """Freeze or electrocute: buildup per hit, hits to fill, duration, time out of action. A dict."""
    c, r = snapshot["constants"], snapshot["rules"]
    out = {"ailment": name, "applies": False}
    if name in inp.cannot:
        out.update(reason="a support stops the skill from inflicting it", downtime=Fraction(0))
        return out
    if name == "freeze":
        types = _types(("cold",), inp, "freeze")
    elif "all" in inp.enable:
        types = TYPES
    else:
        types = tuple(t for t in TYPES if t in inp.enable)
    avg = _average(hit, types)
    explosions = [(lbl, Fraction(dmg), Fraction(rate)) for lbl, dmg, rate in scenario.impale_explosions] if name == "electrocute" else []
    if avg <= 0 and not explosions:
        out.update(reason=("no cold damage" if name == "freeze" else "no lightning damage allowed to build Electrocution"),
                   downtime=Fraction(0))
        return out
    poise = _threshold(snapshot["poise_threshold"], scenario.enemy_level, "Poise Threshold")
    poise = Fraction(poise) * (1 + sum((Fraction(v) for _, v in scenario.threshold_inc), Fraction(0)) / 100)
    scale = _frac(c["FreezeDamageScale" if name == "freeze" else "ElectrocuteDamageScale"])
    inc = Fraction(inp.buildup_inc[name] + inp.chance_inc[name])
    cond = Fraction(0)
    if name == "freeze" and inp.cond_buildup["freeze"]:
        cond = inp.cond_buildup["freeze"] * chill_uptime   # while the target is chilled: weighted by the time it is
    more = inp.chance_more[name]
    for m in (inp.buildup_more["freeze"] if name == "freeze" else ()):
        more *= Fraction(100 + m, 100)
    if name == "freeze" and scenario.drenched:
        more *= 1 + Fraction(r["drenched_freeze_more_percent"], 100)
    per_damage = scale / poise * 100 * (100 + inc + cond) / 100 * more   # percent of the bar per point of damage
    mean = avg * (1 - hit.crit) * per_damage + avg * hit.crit * hit.crit_multiplier * per_damage
    landing = hit.hit * hit.rate
    expl_per_s = Fraction(0)
    expl_rows = []
    for lbl, stored, rate in explosions:
        dmg = stored * Fraction(r["electrified_explosion_percent"], 100)
        buildup = dmg * per_damage * (1 + Fraction(c["ElectrifiedImpaleAOEMoreElectrocutionBuildup"], 100))
        expl_per_s += buildup * rate
        expl_rows.append({"label": lbl, "damage": dmg, "buildup_percent": buildup, "per_second": rate})
    duration_base = Fraction(c["FreezeDuration"]) if name == "freeze" else Fraction(c["ElectrocuteDuration"], 1000)
    duration = duration_base * max(Fraction(100 + inp.duration_inc[name], 100), Fraction(0)) * inp.duration_more[name]
    per_s = mean * landing + expl_per_s
    out.update(source_types=list(types), source_average=avg, poise_threshold=poise, scale=scale, buildup_per_hit_percent=mean,
               buildup_on_hit_percent=avg * per_damage, buildup_on_crit_percent=avg * hit.crit_multiplier * per_damage,
               buildup_per_second_percent=per_s, increased_percent=inc + cond, more_factor=more, explosions=expl_rows,
               duration_s=duration, bar_decay="none stated by the client")
    if per_s <= 0:
        out.update(reason="no buildup", downtime=Fraction(0))
        return out
    if expl_per_s == 0 and landing > 0:
        hits = -(-Fraction(100) // mean) if mean else None   # ceiling of 100 / mean
        fill = hits / landing
        out["hits_to_fill"] = hits
    else:
        fill = Fraction(100) / per_s
    held, immune = duration, Fraction(0)
    for ail, secs in scenario.consumed:
        if ail == name:
            held, immune = min(duration, Fraction(str(secs))), Fraction(r["consume_immunity_s"])
    out.update(applies=True, time_to_fill_s=fill, downtime=held / (held + fill + immune), cycle_s=held + fill + immune,
               held_s=held, consume_immunity_s=immune,
               primed_at_percent=r["primed_percent"]["PrimedFreeze" if name == "freeze" else "PrimedElectrocution"],
               consumes_extra={"rare": r[f"{name}_extra_consumes_rare"], "unique": r[f"{name}_extra_consumes_unique"]})
    return out


def freeze(snapshot, inp, hit, scenario, chill_uptime=Fraction(0)):
    return _buildup("freeze", snapshot, inp, hit, scenario, chill_uptime)


def electrocute(snapshot, inp, hit, scenario):
    out = _buildup("electrocute", snapshot, inp, hit, scenario, Fraction(0))
    taken = Fraction(inp.taken)
    out["damage_taken_multiplier"] = 1 + (out["downtime"] * taken / 100 if out.get("applies") else 0)
    # Jolt (client popup): each Electrocute applies a Jolt, 5 percent more lightning damage taken for the Electrocute duration
    out["jolt_lightning_taken_percent"] = snapshot["rules"]["jolt_lightning_taken_percent"] if out.get("applies") else 0
    out["jolt_uptime"] = out["downtime"] if out.get("applies") else Fraction(0)
    out["damage_taken_percent"] = taken
    return out


def combine(shock_out, chill_out, freeze_out, electrocute_out, lightning_share=Fraction(0)):
    """The effects the scorer uses: damage taken multiplier, enemy action speed and downtime, enemy output factor."""
    downtime = 1 - (1 - freeze_out.get("downtime", Fraction(0))) * (1 - electrocute_out.get("downtime", Fraction(0)))
    speed = chill_out.get("action_speed_factor", Fraction(1))
    taken = shock_out.get("damage_taken_multiplier", Fraction(1)) * electrocute_out.get("damage_taken_multiplier", Fraction(1))
    jolt = 1 + lightning_share * electrocute_out.get("jolt_uptime", Fraction(0)) * electrocute_out.get("jolt_lightning_taken_percent", 0) / 100
    taken *= jolt
    return {"damage_taken_multiplier": taken, "enemy_action_speed": speed, "enemy_downtime": downtime,
            "enemy_output_factor": (1 - downtime) * speed,
            "jolt_multiplier": jolt, "downtime_basis": "freeze and electrocute are independent: 1 - (1 - freeze) x (1 - electrocute)"}
