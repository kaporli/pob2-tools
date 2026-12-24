"""Hit rules read from the client's own functions (#388): critical hits rolled twice, double damage, whole damage and accuracy at a distance.

Opt-in (`DamageReplay.hit_rules`, `from_client(hit_rules=True)`): without it these stats stay unread. Each rule names the function of
`PathOfExileSteam.exe`, build 27491293 (static reading). `take` of `client_rules` moves the rows.

* Two critical rolls (0x2743980 the chance to be critical, 0x2743bd0 the chance to be double critical; off hand 0x2743df0, 0x2744040): when the
  weapon that hits or its base rolls twice, a hit is critical with 1 - (1 - p)^2 and double critical with p^2, both rounded half away to a
  hundredth of a percent. Off when the chance cannot be rolled again. The client's text says the critical bonus then applies twice; no function
  read here applies it, so 1 + 2 x bonus is a model choice. A hit that rolls until it is critical (`ascendancy.inevitable`, off by the same stat
  in 0x27448b0) fails an attempt when both rolls fail; the share of double critical hits is that of one attempt (model choice).
* Double damage (0x27bc7b0): the chances add, the total is at most 100 here. One stat gives its percent for each whole 500 Strength; two state it
  without a chance, against enemies on Full Life and, for the weapon that carries it, against Chilled enemies. Those count when the caller
  declares the enemy's state. The hit is doubled before mitigation (model choice: the function gives the chance only).
* Whole damage (0x2691a10 and siblings): after every increase and multiplier, the minimum and the maximum of each damage type round to a whole
  number, half away from zero, at least 0. Critical hits, luck, double damage and mitigation work on those. That the server rolls between the
  whole numbers is inferred: the client holds no roll (docs/evidence/CLIENT-DIFF-388/ROUNDING.md).
* Accuracy at a distance (0x270ba20 the percent, 0x2755970 and siblings its use): the percent at full range is -90 (Character.ot) x (100 + the
  increased penalty) / 100, rounded half away, at most 0. Beyond 2 metres the accuracy is multiplied by 1 + percent x (distance - 2 m) / 10 m,
  rounded half away, at least 0. Two stats turn it off, one of them the weapon's or its base's. It needs a declared distance. The combat function
  0x2314e40 stops the share at 1 (12 metres). The client's text gives 9 metres for the full 90%; the functions give 63% there.
* Skills that always hit: the stat set of the skill holds `ALWAYS_HIT` as a fixed stat (GrantedEffectStatSets, `catalog.block`). A further stat set of the
  skill takes the stats of the first one except those its IgnoredStats names. Such an attack makes no accuracy roll, not for the critical hit either.
"""
from __future__ import annotations

from fractions import Fraction

from .client_rules import _drop, _take_local, take

READER = "combat/client_hits.py (client functions)"
ALWAYS_HIT = "global_always_hit"
TWICE = "local_weapon_roll_crits_twice"
NO_REROLL = "critical_strike_chance_cannot_be_rerolled"
DOUBLE_PER_STR = "chance_to_deal_double_damage_%_per_500_strength"
DOUBLE_FULL_LIFE = "deal_double_damage_to_enemies_on_full_life"
DOUBLE_CHILLED = "local_double_damage_to_chilled_enemies"
FAR_PENALTY = "distance_scaled_accuracy_rating_penalty_+%"
FAR_NEVER = "deadeye_accuracy_unaffected_by_range"
FAR_NEVER_WEAPON = "local_weapon_accuracy_is_unaffected_by_distance"
AT_MAX_RANGE, NEAR_DM, SPAN_DM = -90, 20, 100  # percent; tenths of a metre
FULL_LIFE, CHILLED = "on Full Life", "against Chilled Enemies"
LOCAL = frozenset({TWICE, DOUBLE_CHILLED, FAR_NEVER_WEAPON})  # item-local: the lexicon refuses them, the hit reads them
IMPLICIT = frozenset({TWICE, FAR_NEVER_WEAPON})  # read from a weapon base's implicit


def sure_parts(listed, parts):
    """{(skill, stat set)} that always hit. listed: the [skill, stat set] pairs whose own fixed stats hold `ALWAYS_HIT` (`catalog.block`); parts:
    the further stat sets of the damage snapshot, which take the stat from the first one unless they ignore it."""
    own = {tuple(p) for p in listed}
    return frozenset(own | {(p["effect_id"], p["part"]) for p in parts if (p["effect_id"], 1) in own and ALWAYS_HIT not in p["ignored"]})


def _hundredth(x):
    """Percent rounded half away to a hundredth (the client's permyriad)."""
    return Fraction(int(x * 100 + Fraction(1, 2)), 100)


def whole(ranges, unit=10_000):
    """{type: (minimum, maximum)} in 1/`unit` of a damage point, each rounded to a whole point, half away from zero and at least 0."""
    return {t: tuple(Fraction(max(int(Fraction(x) / unit + Fraction(1, 2)), 0) * unit) for x in r) for t, r in ranges.items()}


def twice(chance):
    """(chance to be critical, chance to be double critical) in percent, of a critical chance in percent rolled twice."""
    p = Fraction(chance) / 100
    return _hundredth((1 - (1 - p) ** 2) * 100), _hundredth(p * p * 100)


def read(got, slot, implicit, strength, conditions, distance_dm, inevitable):
    """({field of `modifiers.Bucket`: value}, applied rows) of one hit; the rows read leave `got`. inevitable: the hit rolls until it is
    critical (`combat.ascendancy`), which the same stat turns off."""
    twice_, again, rows = rolls_twice(got, slot, implicit, inevitable)
    far, far_rows = accuracy_far(got, slot, distance_dm, implicit)
    double, double_rows = double_damage(got, slot, strength, conditions)
    return ({"crit_twice": twice_, "crit_reroll": again, "accuracy_far": far, "double_damage_pct": double}, rows + far_rows + double_rows)


def rolls_twice(got, slot, implicit=(), inevitable=False):
    """(whether the hit rolls its critical chance twice, whether it may roll again at all, applied rows). slot: the weapon slot of an
    attack's hit, else None. implicit: the (stat id, value) pairs of the weapon base."""
    rows = [] if slot is None else (
        _take_local(got, TWICE, slot) + [(f"item:{slot}:implicit", TWICE, "FLAG", v) for s, v in implicit if s == TWICE and v])
    if not rows and not inevitable:
        return False, True, []
    off, more = take(got, {NO_REROLL})
    return bool(rows) and not off, not off, rows + more


def _half_away(x):
    return int(abs(x) + Fraction(1, 2)) * (1 if x >= 0 else -1)


def accuracy_far(got, slot, distance_dm, implicit=()):
    """(factor on an attack's accuracy at a distance, applied rows). distance_dm: tenths of a metre, None when not declared (no factor).
    slot and implicit as in `rolls_twice`."""
    if slot is None or distance_dm is None:
        return Fraction(1), []
    never, rows = take(got, {FAR_NEVER})
    rows += _take_local(got, FAR_NEVER_WEAPON, slot)
    rows += [(f"item:{slot}:implicit", FAR_NEVER_WEAPON, "FLAG", v) for s, v in implicit if s == FAR_NEVER_WEAPON and v]
    mine = [r for r in got.rows if r.get("stat") == FAR_PENALTY]
    got.rows = [r for r in got.rows if r.get("stat") != FAR_PENALTY]
    rows += [(r["source"], r["name"], r["kind"], r["value"]) for r in mine]
    if distance_dm <= NEAR_DM or len(rows) > len(mine):
        return Fraction(1), rows
    percent = min(_half_away(AT_MAX_RANGE * max(Fraction(100 + sum(r["value"] for r in mine), 100), 0)), 0)
    return 1 + Fraction(percent, 100) * min(Fraction(distance_dm - NEAR_DM, SPAN_DM), 1), rows


def reads_strength(got):
    return any(r.get("stat") == DOUBLE_PER_STR for r in got.rows)


def double_damage(got, slot, strength, conditions):
    """(chance in percent to deal double damage, applied rows). strength: the character's Strength or None when it is not known."""
    chance, rows, left = 0, [], []
    for r in got.rows:
        if r.get("stat") == DOUBLE_PER_STR and strength is not None and type(r["value"]) is int:
            chance += strength // 500 * r["value"]
            rows.append((r["source"], r["name"], r["kind"], r["value"]))
        elif r.get("stat") == DOUBLE_FULL_LIFE and FULL_LIFE in conditions and r["value"]:
            chance += 100
            rows.append((r["source"], r["name"], r["kind"], r["value"]))
        else:
            left.append(r)
    if rows:
        got.rows = left
    if slot is not None and CHILLED in conditions:
        local = _take_local(got, DOUBLE_CHILLED, slot)
        chance += 100 if local else 0
        rows += local
    return min(chance, 100), rows


def settle(applied, refused, partial):
    """The refused and partial lists without the item-local stats the hit applied (`client_rules.settle`)."""
    gone = {(a[0], a[1]) for a in applied if a[1] in LOCAL}
    return _drop(refused, partial, gone) if gone else (refused, partial)


def claims():
    return {TWICE: ("modeled", READER, ""),
            NO_REROLL: ("partial", READER, "read only where a weapon rolls critical hits twice or a hit rolls until it is critical"),
            DOUBLE_PER_STR: ("modeled", READER, ""),
            **{s: ("modeled_declared", READER + "; distance declared (Build.distance)", "") for s in (FAR_PENALTY, FAR_NEVER, FAR_NEVER_WEAPON)},
            DOUBLE_FULL_LIFE: ("modeled_declared", READER + "; condition declared: " + FULL_LIFE, ""),
            DOUBLE_CHILLED: ("modeled_declared", READER + "; condition declared: " + CHILLED, "")}
