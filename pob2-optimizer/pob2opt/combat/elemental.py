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
* A hit's buildup reaches the client as a one byte share (`combat.hit_share`): steps of about 3 percent, at most 31/16.
* A skill that freezes or electrocutes "Primed" enemies does so at 40, 50, 60 or 70 percent of the bar (Normal, Magic, Rare, Unique).
* "Unless otherwise stated, Debuffs of the same type do not stack": the strongest instance applies. With "affected by two of your Shocks
  (Chills)" the two strongest apply: Shocks add up, Chills multiply (executable, 0x276ec80 and 0x2793b70).
* A consuming skill removes the Freeze or Shock its hits meet and deals more damage with that hit (`combat.consume`).
What the rules leave open is declared in `Scenario` or stated as an engine model choice in docs/specs/elemental-ailments.md. The
player side (what the enemy's hits do to the player) is `combat.elemental_taken`.

All arithmetic is exact (`Fraction`), except one real power per ailment (the share of time at least one hit applied it).
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from . import consume, granted_buffs, hit_share, poise_bar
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
    threshold_more: percent final Ailment Threshold of the monster (the client has one for map bosses, 0 in this build); poise_more: percent
    final Poise Threshold from the area's difficulty (no table of the client states a value); freeze_more: percent final Freeze Threshold;
    share_rounding: how the server rounds the share of a hit (`combat.hit_share.MODES`);
    supplied: (("freeze", times a second), ("shock", times a second, percent of increased damage taken), ...): a debuff another skill puts on the
    enemy, which the hits of a consuming skill use up. A Shock without a magnitude is refused; one above the maximum counts as the maximum. Only the consuming hits' own bonus counts, the debuff's other effects belong to that skill;
    consumed: ((ailment, seconds it lasts before something of the build consumes it), ...) for freeze or electrocute: the Consume popup gives the
    enemy 1 second of immunity to a debuff after it is consumed. It replaces the consuming by the skill's own hits, which then gain nothing."""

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
    threshold_more: int = 0
    poise_more: int = 0
    freeze_more: int = 0
    share_rounding: str = "nearest"
    supplied: tuple = ()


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
                "rare_or_unique": self.rarity in ("rare", "unique"), "rare": self.rarity == "rare",
                "unique": self.rarity == "unique"}[scope]


NEVER_FULL = f"the buildup never fills the bar (within {poise_bar.HITS} hits)"
ONE_HANDED = ("Claw", "Dagger", "Spear", "Flail")   # martial one-handed classes not named "One Hand ..."
SHOCK_MAXIMUM = 50   # percent: the stat `shock_maximum_magnitude_is_60%` adds 10 to it (executable, 0x27cba80)
STRONGEST = "strongest instance applies (client Debuff popup)"
PRIMED = {"freeze": "PrimedFreeze", "electrocute": "PrimedElectrocution"}
RARITY_ORDER = ("normal", "magic", "rare", "unique")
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
        self.max_add, self.max_override, self.consumptions = zero(), zero(), zero()
        self.second, self.primed, self.consume = set(), set(), set()
        self.full_percent = 0
        self.consume_more = {"freeze": [], "shock": []}
        self.taken_magnitude = set()
        self.can = {a: set() for a in AILMENTS}
        self.consumed = []
        self.feeds = {}
        self.skipped = []


_SUMS = ("chance_base", "chance_inc", "effect_inc", "effect_inc_crit", "duration_inc", "buildup_inc", "taken", "consumptions")
_FINALS = ("chance_more", "damage_more", "effect_more", "duration_more", "buildup_more")


def read_stats(rows, ctx=Context()):
    """Inputs of the raw rows [(source, stat id, value)] for a skill described by `ctx`."""
    from ..catalog.elemental_ailments import CONDITION, LOCAL, SCOPE, SHOCK_MAXIMUM_FLAGS, UNMODELLED, VOCAB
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
            if role == "consumptions":
                names = tuple("consume_" + a for a in names)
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
        elif role == "max_add":
            if stat not in SHOCK_MAXIMUM_FLAGS:
                out.max_add[target] += value
            elif value and not any(s == stat and v for _, s, v in out.consumed):   # a flag counts once, whatever its sources
                out.max_add[target] += SHOCK_MAXIMUM_FLAGS[stat]
        elif role == "max_override":
            out.max_override[target] = max(out.max_override[target], value)
        elif role in ("second", "primed", "consume"):
            if value:
                getattr(out, role).update(names)
            if role == "consume":
                names = tuple("consume_" + a for a in names)
        elif role == "consume_more":
            out.consume_more[target].append(value)
            out.consume.add(target)
            names = ("consume_" + target,)
        elif role == "full_percent":
            out.full_percent += value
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
    return thr * _threshold_factor(scenario) * Fraction(100 + scenario.threshold_more, 100)


def _threshold_factor(scenario):
    factor = 1 + sum((Fraction(v) for _, v in scenario.threshold_inc), Fraction(0)) / 100
    if factor <= 0:
        raise ValueError("threshold_inc must leave a threshold above 0")
    return factor


def poise_points(snapshot, scenario):
    """(the threshold a hit's share is taken of, the maximum of the enemy's bars), both in points: the level's row, times the monster's own
    percent and the rarity's final modifier; the maximum also has the final modifiers of the difficulty and of additional players. Whole
    numbers as in the client: the first product is cut, the next two are rounded."""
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
    return whole, _round(whole * Fraction(100 + scenario.poise_more, 100) * (1 + Fraction(per_player * (scenario.players - 1), 100)))


def poise_threshold(snapshot, scenario):
    """The buildup that fills the enemy's bars. The increases (`threshold_inc`) divide the buildup in the client; here they multiply the
    maximum, which gives the same share."""
    return poise_points(snapshot, scenario)[1] * _threshold_factor(scenario)


def _stopped(name, inp, out):
    """Mark `out` as stopped by a "cannot inflict" stat, if one holds."""
    if name in inp.never:
        out.update(stopped=True, reason=f"the build cannot inflict {name}")
        return True
    return False


def _two(live, k):
    """[(chance, strongest, second strongest)] of `k` independent hits; live: [(chance per hit, magnitude)], strongest first."""
    rest = 1 - sum((p for p, _ in live), Fraction(0))
    below = [sum((p for p, _ in live[i:]), rest) for i in range(len(live) + 1)]   # chance of a hit of class i or weaker
    out = []
    for i, (p, m) in enumerate(live):
        one = 0   # exactly one hit of class i, none stronger, split by the best of the others
        for j in range(i + 1, len(live) + 1):
            here = _power(below[j], k - 1) - (_power(below[j + 1], k - 1) if j < len(live) else 0)
            out.append((k * p * here, m, live[j][1] if j < len(live) else Fraction(0)))
            one += k * p * here
        out.append((_power(below[i], k) - _power(below[i + 1], k) - one, m, m))
    return out


def strongest(classes, n):
    """The strongest two magnitudes present over the hits of one duration, as time averages: a dict uptime, first, both (sum of the two) and
    product. classes: [(chance per hit, magnitude)]; n: hits in one duration. Hits come at a steady rate, so a duration holds the whole
    number below n or the one above it, in the proportion that averages n."""
    live = sorted((c for c in classes if c[0] > 0 and c[1] > 0), key=lambda c: -c[1])
    out = dict.fromkeys(("uptime", "first", "both", "product"), Fraction(0))
    if not live or n <= 0:
        return out
    whole = n // 1
    for k, share in ((whole, 1 - (n - whole)), (whole + 1, n - whole)):
        if k < 1 or share <= 0:
            continue
        for p, a, b in _two(live, int(k)):
            out["uptime"] += share * p
            out["first"] += share * p * a
            out["both"] += share * p * (a + b)
            out["product"] += share * p * a * b
    return out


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
    out.update(chance_on_hit=ch, chance_on_crit=cr, chance_per_hit=p, applied_per_hit=p, threshold=thr, source_types=list(types),
               source_average=avg, drenched=scenario.drenched)
    if p <= 0:
        out.update(reason="no chance to inflict")
        return out
    duration = Fraction(c["BaseShockDuration"]) * max(Fraction(100 + inp.duration_inc["shock"], 100), Fraction(0)) * _product(inp.duration_more["shock"])
    final = _product(inp.effect_more["shock"])

    def magnitude(extra):
        m = max(Fraction(c["BaseShockMagnitude"]) * max(Fraction(100 + inp.effect_inc["shock"] + extra, 100), Fraction(0)) * final,
                Fraction(inp.min_effect["shock"]))
        return min(m, maximum)
    maximum = Fraction(SHOCK_MAXIMUM + inp.max_add["shock"])
    mn, mc = magnitude(0), magnitude(inp.effect_inc_crit["shock"])
    n = hit.rate * duration
    kinds = [((1 - hit.crit) * ch / 100, mn), (hit.crit * cr / 100, mc)]
    two = strongest([(hit.hit * q, m) for q, m in kinds], n)
    uptime, average = two["uptime"], two["both" if "shock" in inp.second else "first"]
    landing = hit.hit * hit.rate
    if "shock" in inp.consume and landing > 0 and duration > 1 / landing:   # each landing hit removes the Shock it meets
        share, uptime = consume.shock_cycle(p, 1 / landing, Fraction(r["consume_immunity_s"]), duration)
        average = uptime * sum((q * m for q, m in kinds), Fraction(0)) / p
        out.update(consuming_share=share, applied_per_hit=share,   # one Shock a cycle: the hits in the immunity apply none
                   magnitude_square=sum((q * m * m for q, m in kinds), Fraction(0)) / p)
    out.update(applies=True, duration_s=duration, magnitude_percent=average / uptime if uptime else mn, magnitude_on_hit=mn,
               magnitude_on_crit=mc, hits_in_duration=hit.hit * n, uptime=uptime, damage_taken_multiplier=1 + average / 100,
               maximum_percent=maximum, stacking="two strongest instances add up" if "shock" in inp.second else STRONGEST)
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
    maximum = Fraction(inp.max_override["chill"] or c["ChillMaxEffect"])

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
    n = hit.rate * duration
    two = strongest([(hit.hit * (1 - hit.crit), mn), (hit.hit * hit.crit, mc)], n)
    uptime = two["uptime"]
    if "chill" in inp.second:   # each Chill is a factor of the action speed
        average = two["both"] - two["product"] / 100
        slow, less = slow_effect(snapshot, two["both"], scenario, two["product"])
    else:
        average = two["first"]
        slow, less = slow_effect(snapshot, average, scenario)
    out.update(applies=True, duration_s=duration, hits_in_duration=hit.hit * n, uptime=uptime, magnitude_percent=average,
               slow_percent=slow, slow_less_percent=less, action_speed_factor=1 - slow / 100, maximum_percent=maximum, minimum_percent=minimum,
               damage_taken_percent=average if "chill" in inp.taken_magnitude else Fraction(0),
               stacking="two strongest instances multiply" if "chill" in inp.second else STRONGEST)
    return out


def slow_effect(snapshot, slow, scenario, product=0):
    """(slow percent, percent less) after the Slow popup's rules: less effect on higher rarities and for each player beyond the first,
    and a monster is never slowed below the floor (25 percent of its base speed). Slows multiply, so the factor is 1 - slow. Two slows:
    `slow` is their sum and `product` their product; each has the lesser effect."""
    r = snapshot["rules"]
    if scenario.rarity not in ("normal", "magic", "rare", "unique"):
        raise ValueError("rarity must be normal, magic, rare or unique")
    if type(scenario.players) is not int or scenario.players < 1:
        raise ValueError("players must be 1 or more")
    keep = Fraction(100 - (0 if scenario.rarity == "normal" else r[f"slow_less_{scenario.rarity}_percent"]), 100)
    keep *= max(Fraction(100 - r["slow_less_per_extra_player_percent"] * (scenario.players - 1), 100), Fraction(0))
    slow = min(slow * keep - product * keep * keep / 100, Fraction(100 - r["slow_floor_percent_of_base_speed"]))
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
    of, points = poise_points(snapshot, scenario)
    poise = poise_threshold(snapshot, scenario) * (Fraction(100 + scenario.freeze_more, 100) if name == "freeze" else 1)
    scale = _frac(c["FreezeDamageScale" if name == "freeze" else "ElectrocuteDamageScale"])
    inc = Fraction(inp.buildup_inc[name] + inp.chance_inc[name])
    more = _product(inp.buildup_more[name])
    if name == "freeze" and scenario.drenched:
        more *= 1 + Fraction(r["drenched_freeze_more_percent"], 100)
    per_damage = scale / poise * 100 * max(100 + inc, Fraction(0)) / 100 * more   # percent of the bar per point of damage
    per_share = scale * of / poise * 100   # percent of the bar per 1 of share
    ranges = [(Fraction(lo), Fraction(hi)) for t, lo, hi in hit.ranges if t in types]
    middle = sum((lo + hi for lo, hi in ranges), Fraction(0)) / 2
    low, high = ((sum(x[i] for x in ranges) / middle for i in (0, 1)) if middle else (Fraction(1), Fraction(1)))

    def built(dmg):
        share = dmg * per_damage / per_share
        return hit_share.average(share * low, share * high, scenario.share_rounding) * per_share
    on_hit, on_crit = built(avg), built(avg_crit)
    mean = (1 - hit.crit) * on_hit + hit.crit * on_crit
    landing = hit.hit * hit.rate
    expl_per_s = Fraction(0)
    expl_rows = []
    for lbl, stored, rate in explosions:
        dmg = stored * Fraction(r["electrified_explosion_percent"], 100)
        share = dmg * per_damage * (1 + Fraction(c["ElectrifiedImpaleAOEMoreElectrocutionBuildup"], 100)) / per_share
        buildup = hit_share.stored(share, scenario.share_rounding) * per_share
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
    uses = 0
    declared = any(ail == name for ail, _ in scenario.consumed)
    if name in inp.consume and landing > 0 and not declared:   # each landing hit consumes the Freeze once, after the hit that applied it
        uses, removed = consume.freeze_uses(duration, 1 / landing, freeze_consumptions(snapshot, inp, scenario))
        if removed:
            held, immune = uses / landing, Fraction(r["consume_immunity_s"])
    gains = [(on_hit, outright), (on_crit, outright)]
    gains += [(x["buildup_percent"], Fraction(0)) for x in expl_rows] or [(Fraction(0), Fraction(0))] * len(scenario.impale_explosions)
    key = "Freeze" if name == "freeze" else "Electrocute"
    modifier, modifier_s = _frac(c[key + "ThresholdModifier"]), _frac(c[key + "ModifierDuration"])
    full = Fraction(min(inp.full_percent or 100, 100))
    if name in inp.primed:
        full = min(full, Fraction(r["primed_percent"][PRIMED[name]][RARITY_ORDER.index(scenario.rarity)]))
    whole = 0 if scenario.share_rounding == "exact" else int(points)
    bar = poise_bar.Bar(name, held, modifier, modifier_s, tuple((w, g, x) for w, (g, x) in zip(weights, gains)), immune,
                        Fraction(ot["poise_decay_%_per_second"]), Fraction(ot["poise_decay_delay_ms"], 1000), full, whole)
    out.update(source_types=list(types), source_average=avg, poise_threshold=poise, scale=scale, buildup_per_hit_percent=mean,
               buildup_on_hit_percent=on_hit, buildup_on_crit_percent=on_crit, triggers_at_percent=full,
               share_cut=max(avg, avg_crit) * high * per_damage / per_share > hit_share.LARGEST and whole > 0, consuming_hits=uses,
               buildup_per_second_percent=mean * landing + expl_per_s, increased_percent=inc, more_factor=more, explosions=expl_rows,
               outright_chance=outright, duration_s=duration, held_s=held, consume_immunity_s=immune, threshold_modifier_percent=modifier,
               threshold_modifier_s=modifier_s, decay_per_interval_percent=bar.average(interval)[3])
    return out, bar


def freeze_consumptions(snapshot, inp, scenario):
    """How often one Freeze can be consumed before it is removed: once, more on Rare and Unique enemies and with the build's stats."""
    return 1 + snapshot["rules"].get(f"freeze_extra_consumes_{scenario.rarity}", 0) + inp.consumptions["freeze"]


def consuming(snapshot, inp, hit, scenario, shock_out, freeze_out):
    """What the hits of a consuming skill gain: {"multiplier": average damage multiplier, "freeze_share", "shock_share": share of the landing
    hits that consume one, "covariance": what the average product of the hit's bonus and its damage taken has on top of the product of the two
    averages, because the hit that consumes the skill's own ailment is the one that meets it}. A debuff comes from the skill itself or is the
    declared one of another skill (`Scenario.supplied`). Only one benefit counts at once, and the two sources are not added up (a lower bound):
    the best one applies."""
    out = {"multiplier": Fraction(1), "covariance": Fraction(0), "freeze_share": Fraction(0), "shock_share": Fraction(0)}
    landing = hit.hit * hit.rate
    supplied = _supplied(inp, scenario)
    if not inp.consume or landing <= 0:
        return out
    interval, immune = 1 / landing, Fraction(snapshot["rules"]["consume_immunity_s"])
    found = []   # (multiplier, covariance, name, share of the landing hits)
    if "freeze" in inp.consume:
        more = (_product(inp.consume_more["freeze"]) - 1) * 100
        if freeze_out["applies"]:
            share = freeze_out["events_per_s"] * freeze_out["consuming_hits"] * interval
            taken = Fraction(inp.taken["freeze"])
            found.append((consume.bonus(share, more), share * more * taken * (1 - freeze_out["downtime"]) / 10 ** 4, "freeze", share))
        if "freeze" in supplied:
            share = consume.supplied_share(supplied["freeze"][0], freeze_consumptions(snapshot, inp, scenario), interval, immune,
                                           Fraction(snapshot["constants"]["FreezeDuration"]))
            found.append((consume.bonus(share, more), Fraction(0), "freeze", share))
    if "shock" in inp.consume:
        more = sum(inp.consume_more["shock"], Fraction(0)) / 5   # for each percent of the Shock
        if shock_out["applies"]:
            share = shock_out.get("consuming_share", Fraction(0))
            mean = shock_out["magnitude_percent"]
            found.append((consume.bonus(share, more * mean), share * more * (shock_out.get("magnitude_square", 0) - share * mean * mean) / 10 ** 4,
                          "shock", share))
        if "shock" in supplied:
            per_s, magnitude = supplied["shock"]
            share = consume.supplied_share(per_s, 1, interval, immune, Fraction(snapshot["constants"]["BaseShockDuration"]), True)
            found.append((consume.bonus(share, more * magnitude), Fraction(0), "shock", share))
    taken = shock_out["damage_taken_multiplier"]
    for multiplier, covariance, name, share in found:
        out[name + "_share"] = max(out[name + "_share"], share)
        if multiplier + covariance / taken > out["multiplier"] + out["covariance"] / taken:
            out["multiplier"], out["covariance"] = multiplier, covariance
    return out


def _supplied(inp, scenario):
    """{ailment: (times a second, magnitude)} of `Scenario.supplied`, checked: a Shock needs its magnitude, which counts up to the maximum the
    build's stats give."""
    out = {}
    for name, per_s, *magnitude in scenario.supplied:
        if name not in ("freeze", "shock") or name in out:
            raise ValueError("supplied names freeze and shock, each once")
        out[name] = Fraction(str(per_s)), min(Fraction(str(magnitude[0])) if magnitude else Fraction(0), Fraction(SHOCK_MAXIMUM + inp.max_add["shock"]))
        if out[name][0] <= 0:
            raise ValueError(f"supplied {name}: the times a second must be above 0")
        if name == "shock" and out[name][1] <= 0:
            raise ValueError("supplied shock: needs its magnitude, a percent above 0")
    return out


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
                   primed_at_percent=r["primed_percent"][PRIMED[name]],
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
    scenario = granted_buffs.on_thresholds(rows, scenario)
    if min(100 + scenario.threshold_more, 100 + scenario.poise_more, 100 + scenario.freeze_more) <= 0:
        raise ValueError("threshold_more, poise_more and freeze_more must leave a threshold above 0")
    _threshold_factor(scenario)   # refuses a declared threshold of 0 whatever the hit deals
    rows = list(rows) + skill_stats(snapshot, *skill)
    inp = read_stats(rows, context(tags, weapon_class, scenario))
    sh, ch = shock(snapshot, inp, hit, scenario, dealt), chill(snapshot, inp, hit, scenario, dealt)
    fr, el, stopped = buildup(snapshot, inp, hit, scenario, dealt)
    gain = consuming(snapshot, inp, hit, scenario, sh, fr)
    sh["consumed_by_hits"], fr["consumed_by_hits"], fr["consume_multiplier"] = gain["shock_share"], gain["freeze_share"], gain["multiplier"]
    fr["consume_covariance"] = gain["covariance"]
    return rows, inp, sh, ch, fr, el, stopped


def applied(res):
    """The ailments that applied or that a "cannot inflict" stat stopped (the stats read then changed the result), and "consume_<ailment>" for
    one the hits consume."""
    return ({k for k, v in res.items() if v["applies"] or v.get("stopped")}
            | {"consume_" + k for k, v in res.items() if v.get("consumed_by_hits")})


def combine(shock_out, chill_out, freeze_out, electrocute_out, downtime, lightning_share=Fraction(0)):
    """The effects the scorer uses: damage taken multiplier, enemy action speed and downtime, enemy output factor. Increases of the
    damage taken add up, each weighted by its share of time (the client sums the shock value with the other increases)."""
    speed = chill_out["action_speed_factor"]
    jolt = lightning_share * electrocute_out["downtime"] * electrocute_out["jolt_lightning_taken_percent"]
    taken = (shock_out["damage_taken_multiplier"]
             + (chill_out["damage_taken_percent"] + freeze_out["damage_taken_percent"] + electrocute_out["damage_taken_percent"] + jolt) / 100)
    return {"damage_taken_multiplier": taken, "enemy_action_speed": speed, "enemy_downtime": downtime,
            "consume_damage_multiplier": freeze_out.get("consume_multiplier", Fraction(1)) + freeze_out.get("consume_covariance", Fraction(0)) / taken,
            "enemy_output_factor": (1 - downtime) * speed, "jolt_damage_taken_percent": jolt,
            "downtime_basis": "share of time frozen or electrocuted, both bars simulated together"}


READER = "elemental ailment model (opt-in, score_elemental; scenario inputs: the enemy's level and rarity)"


def claims():
    """{stat id: reader} of the stats `ClientScorer.score_elemental` consumes for every build and skill they apply to: what the build
    inflicts, and what the enemy's hits inflict on the player."""
    from ..catalog.elemental_ailments import CONDITION, DECLARED, PARTIAL, SELF_VOCAB, VOCAB
    from .elemental_taken import READER as SELF_READER
    return {s: reader for vocab, reader in ((SELF_VOCAB, SELF_READER), (VOCAB, READER)) for s in vocab
            if s not in CONDITION and s not in PARTIAL and s not in DECLARED}


def partial_claims():
    """{stat id: (reader, reason)} of the stats this model reads for a part of what they do."""
    from ..catalog.elemental_ailments import PARTIAL, SELF_VOCAB
    from .elemental_taken import READER as SELF_READER
    return {s: (SELF_READER if s in SELF_VOCAB else READER, why) for s, why in sorted(PARTIAL.items())}


def declared_claims():
    """{stat id: (reader, reason)} of the stats read only when the scenario declares their condition or the ailment their hits consume."""
    from ..catalog.elemental_ailments import CONDITION, DECLARED
    return {**{s: (READER, f"applies only when the scenario declares the condition {c}") for s, c in sorted(CONDITION.items())},
            **{s: (READER, why) for s, why in sorted(DECLARED.items())}}


def skill_claims():
    """{stat id: reader} of the stats read from the skill's own stat set (`skill_stats`)."""
    from ..catalog.elemental_ailments import CONDITION, DECLARED, PARTIAL, SKILL_STATS, UNMODELLED
    return {s: READER for s in SKILL_STATS if s not in CONDITION and s not in UNMODELLED and s not in PARTIAL and s not in DECLARED}
