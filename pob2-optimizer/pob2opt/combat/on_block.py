"""What the player's blocks and parries set off (#372, opt-in). Pure.

`combat.block` counts the blocks; this module turns the count into the events, chances and time shares other models read:
* the event rates `block`, `active_block` and `parry` of `combat.uptime` (charges on block, "if you've Blocked Recently" rows);
* a charge generator the charge snapshot does not hold (Frenzy Charges on block), as a declared source of the same model;
* the share of the skill's hits that land on a Parried enemy, from the parry cadence `combat.block` chose;
* a Shock on the attacker for the 4 s the stat states;
* the damage a Parry gives to the next attack of the other kind.

One pass: the charges and conditions a block gives do not change the block chance back.
"""
from __future__ import annotations

RULE = "on-block/1"
READER = "ClientScorer.score_on_block (combat.on_block, opt-in)"
RECENTLY_S = 4
SHOCK_S = 4                                                       # the stat's text
FRENZY = "chance_to_gain_frenzy_charge_on_block_%"
SHOCK = "shock_attackers_for_4_seconds_on_block_%_chance"
ARMOUR = "X_armour_if_you_have_blocked_recently"
CRIT_LUCK = "critical_chance_luck_against_parry_debuffed_enemies"
PENETRATION = "fire_penetration_%_if_you_have_blocked_recently"
# stat -> (the kind of enemy hit that has to be parried, the tag the next attack needs)
NEXT = {"parry_successfully_parrying_melee_attack_gives_damage_+%_to_your_next_ranged_attack": ("strike", "Projectile"),
        "parry_successfully_parrying_projectile_gives_damage_+%_to_your_next_melee_attack": ("projectile", "Melee")}
# Rows the gear index already words "if you've Blocked Recently" or "if you've Parried Recently": the events above are their source.
EVENT_STATS = {
    "chance_to_gain_endurance_charge_on_block_%": "block", "power_charge_on_block_%_chance": "block",
    "minimum_added_fire_damage_if_blocked_recently": "block", "maximum_added_fire_damage_if_blocked_recently": "block",
    PENETRATION: "block", "attack_speed_+%_if_have_blocked_recently": "block",
    "parry_attack_speed_+%_if_youve_parried_recently": "parry",
}
STATS = frozenset({FRENZY, SHOCK, ARMOUR, CRIT_LUCK, *NEXT, *EVENT_STATS})


def total(stats, name):
    return sum(v for _, s, v in stats if s == name)


def window(hits_per_s, chance, seconds):
    """Share of time with at least one success in the last `seconds`: a trial per enemy hit, `hits_per_s` of them, each `chance` 0..1."""
    if hits_per_s <= 0 or chance <= 0:
        return 0.0
    return 1.0 - (1.0 - min(chance, 1.0)) ** (hits_per_s * seconds)


def parried_share(active, duration_s, use_s, once):
    """Share of the attacking time in which the enemy is Parried. active: `block.evaluate`'s chosen cadence (gap and cost of one parry, the
    rolls between two, the part of the attacking time that is not spent Stunned or Frozen); once: the first use consumes the debuff."""
    if not active.get("every"):
        return 0.0
    free = active["gap_s"] - active["cost_s"] - active.get("roll_s", 0.0)
    if free <= 0:
        return 0.0
    lasts = min(duration_s, active.get("parried_s", duration_s))
    return min(use_s if once else lasts, lasts, free) / free * active.get("attack_share", 1.0)


def crit_luck(crit, multiplier, luck, share):
    """Damage multiplier of `luck` extra (or, negative, worse) crit rolls on `share` of the hits. crit 0..1, multiplier of a crit."""
    if not luck:
        return 1.0
    better = 1 - (1 - crit) ** 2 if luck > 0 else crit ** 2
    return 1.0 + share * ((1 + better * (multiplier - 1)) / (1 + crit * (multiplier - 1)) - 1)


def next_attack(active, use_s, ratio):
    """Damage multiplier of a bonus the next attack spends: one use of those that fit between two parries. ratio: damage of a use with the
    bonus over one without."""
    if not active.get("every"):
        return 1.0
    free = active["gap_s"] - active["cost_s"] - active.get("roll_s", 0.0)
    return 1.0 + min(1.0, use_s / free) * active.get("attack_share", 1.0) * (ratio - 1) if free > 0 else 1.0


def claims():
    """{stat id: (status, reader, reason)} of the stats that change the dps or survival of `score_on_block`."""
    parries = {CRIT_LUCK, *NEXT, *(s for s, event in EVENT_STATS.items() if event == "parry")}
    out = {s: ("modeled_declared", READER, "applies while the player parries, a choice of the player") if s in parries else ("modeled", READER, "")
           for s in sorted(STATS)}
    return {**out, SHOCK: ("partial", READER, "needs the elemental snapshot, a second opt-in"),
            PENETRATION: ("partial", READER, "needs the damage conversion snapshot, a second opt-in")}
