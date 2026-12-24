"""The player's offerings (#351, #330): Pain, Soul and Bone Offering, scored by `evaluation.offering_score` as part of the minion score.

Rules, from the client's skill rows, texts and the executable (docs/specs/minion-score.md, "Offerings"):
* An offering impales one of the player's Skeletons on a spike, a minion with its own life (MonsterVarieties OfferingSpike). Its buff lasts
  as long as the spike: the skill's duration, or until the spike is destroyed. One spike of each offering at a time, so a new use replaces it.
* Pain: increased damage, and attack and cast speed, of minions. Soul: increased spell damage of the player.
* The spike of Bone Offering holds the explosion of the shields as its own effect, so it deals it, with its level and modifiers.
* Bone: a shield on each minion. While it holds, hits deal a final percent less; a hit above a percent of the minion's maximum life is
  absorbed whole and removes the shield, and another final percent applies for some time after that. Both finals are among those the client
  rounds together (0x276fb00). A new use gives a new shield.

Choices, all of which make the offerings worth less than they can be: the impaled Skeleton is out of the fight while the spike stands and
then revives; the player's cast speed does not shorten the use; the first new shield comes a whole period after the first hit.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from . import incoming
from .modifiers import rnd

READER = "evaluation/offering_score.py (offerings of the opt-in minion score, ClientScorer.score_minions)"
PAIN, SOUL, BONE = "PainOfferingPlayer", "SoulOfferingPlayer", "BoneOfferingPlayer"
SPEED, DAMAGE, SPELL = "pain_offering_attack_and_cast_speed_+%", "pain_offering_damage_+%", "power_offering_buff_spell_damage_+%"
GUARD, AFTER = "bone_offering_damage_taken_+%_final", "bone_offering_damage_taken_+%_final_after_shield_loss"
THRESHOLD, LINGER = "bone_offering_hit_threshold_%_of_maximum_life", "bone_offering_after_shield_loss_buff_duration_ms"
DURATION = "base_skill_effect_duration"
EXPLOSION = "GSBoneOfferingExplosionMinion"
READ = {PAIN: (SPEED, DAMAGE), SOUL: (SPELL,), BONE: (GUARD, AFTER, THRESHOLD, LINGER)}
SCALED = frozenset({SPEED, DAMAGE, SPELL, GUARD, AFTER})  # what the effect of offerings scales
# Stats that change who gets the buffs (an ascendancy passive has the first): not modeled, so the offerings are refused with them.
REDIRECT = ("offerings_only_buff_you", "offerings_also_buff_you")
BONE_PERIODS = (60, 30, 20, 15, 12, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1)  # seconds
SHARES = 8  # the uses are searched in this many steps between never and as soon as the spike is gone


def buff(skill, stats, effect):
    """{stat: value} of an offering whose skill has `stats` at its level, with `effect` percent increased effect (truncated, as the client
    scales stat values)."""
    missing = [st for st in READ[skill] if st not in stats]
    if missing:
        raise ValueError(f"{skill}: no {', '.join(missing)} at this level")
    return {st: int(Fraction(stats[st] * max(100 + effect, 0), 100)) if st in SCALED else stats[st] for st in READ[skill]}


@dataclass(frozen=True)
class Spike:
    """One offering of the build: its buff, the seconds its spike stands and its use takes, and the seconds one use keeps a Skeleton of the
    scored minions away after the spike is gone (None: the Skeleton is not one of them)."""

    skill: str
    buff: dict
    stands_s: Fraction
    use_s: Fraction
    away_s: Fraction | None = None

    def periods(self):
        """Seconds from one use to the next worth trying (None: never), the longest first. Pain and Soul gain nothing from a use while the
        spike stands, so theirs are shares of the time it stands. Bone's gives a new shield, so its periods are the same whatever the spike
        stands: a longer lasting one then never takes a shorter period away."""
        if self.stands_s <= 0:
            return (None,)
        if self.skill == BONE:
            return (None, *(Fraction(s) for s in BONE_PERIODS if s > self.use_s), self.use_s)
        return (None, *(self.full() * SHARES / k for k in range(1, SHARES + 1)))

    def full(self):
        """The period of a use as soon as the spike is gone."""
        return max(self.stands_s, self.use_s)

    def at(self, period):
        """(share of time the buff is up, share of the player's time, Skeletons of the scored minions away on average) at one use a period. Bone
        Offering is charged a Skeleton for its whole period, also after the spike is gone: a longer lasting spike then never costs more."""
        if period is None:
            return Fraction(0), Fraction(0), Fraction(0)
        stands = min(self.stands_s, period)
        held = period if self.skill == BONE else stands
        return stands / period, self.use_s / period, Fraction(0) if self.away_s is None else (held + self.away_s) / period


def explosions_per_s(plain, guarded, hit, rules, bone, period, stands):
    """Explosions a second of Bone Offering's shields while the enemy hits minions: one per use when a hit is above the threshold and comes while the spike
    stands. A minion that dies leaves the next one with a shield of its own, which is left out."""
    inc = incoming.taken_per_hit(guarded, hit, rules=rules)
    lands = hit.hit_rate * (1 - inc.evade_chance / 100)
    if lands <= 0 or 1 / lands > stands or sum(v for v in inc.taken.values() if v > 0) * inc.damage_chance <= bone[THRESHOLD] * plain.life:
        return 0.0
    return 1 / max(float(period), 1 / lands)


def shield_death(plain, guarded, after, hit, rules, limit_s, rates, recoup, bone, period, stands):
    """Seconds until a minion with Bone Offering's shield dies when every hit goes to it, None: longer than limit_s. plain, guarded, after:
    its `incoming.Defences` without the buff, with the shield, and after its loss. rates: (life gained, life lost) a second; recoup: the
    percent of the damage taken that comes back until the next hit. period, stands: seconds between two uses and of one spike."""
    states = {}
    for name, p in (("plain", plain), ("guarded", guarded), ("after", after)):
        inc = incoming.taken_per_hit(p, hit, rules=rules)
        states[name] = {k: v * inc.damage_chance / 100 for k, v in inc.taken.items() if v > 0}
        if name == "plain":
            dt = 1 / (hit.hit_rate * (1 - inc.evade_chance / 100))
    life, shield, t, up, lost, used = float(plain.life), float(plain.energy_shield), 0.0, True, None, 0
    back = sum(states["plain"].values()) * recoup / 100
    while t < limit_s:
        t += dt
        life = min(plain.life, life + (rates[0] - rates[1]) * dt + back)
        if life <= 0:
            return t
        if int(t / period) > used:
            used, up, lost = int(t / period), True, None
        standing = t - used * period <= stands
        name = "guarded" if up and standing else "after" if lost is not None and t - lost <= bone[LINGER] / 1000 else "plain"
        taken = states[name]
        total = sum(taken.values())
        if name == "guarded" and total * 100 > bone[THRESHOLD] * plain.life:
            up, lost, back = False, t, 0.0
            continue
        life, shield, _ = incoming._reduce(life, shield, dict(taken), None, incoming._opt(plain, "bypass", ()))
        back = total * recoup / 100
        if life <= 0:
            return t
    return None


def skill_claims():
    """{skill: {stat: (status, reader, reason)}} for the coverage map."""
    limit = "one spike of each offering is scored; a second one of the same offering would only replace a destroyed one"
    out = {s: {**{st: ("modeled", READER, "") for st in (*READ[s], DURATION)}} for s in READ}
    for s, name in ((PAIN, "pain"), (SOUL, "power"), (BONE, "bone")):
        out[s][f"base_number_of_{name}_offerings_allowed"] = ("partial", READER, limit)
    out[PAIN]["active_skill_base_area_of_effect_radius"] = ("missing", "", "every minion is taken to be in the area of the offering")
    for s in (PAIN, BONE):
        out[s]["base_secondary_skill_effect_duration"] = ("missing", "", "the client states no use of the second duration that the buff does not already have")
    return out
