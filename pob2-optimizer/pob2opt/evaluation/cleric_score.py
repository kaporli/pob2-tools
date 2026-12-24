"""Skeletal Clerics beside the minions of the score (#330): `minion_score.score_minions` with `Scenario.clerics`.

A Cleric deals no damage. The client gives it two spells (texts of the summon skill and of the effects): one gives another minion life regeneration for its duration,
the other revives a fallen Skeleton. So a Cleric is worth what the minions it helps are worth while the enemy attacks: only `dps_attacked` moves. Model choices
(docs/specs/minion-score.md, choice 35):

* the enemy's hits are spread over both kinds of minions by their number, and within a kind go to one minion until it dies, as in the plain score;
* the minion that is hit has the regeneration of one heal, from a cast time after the first hit. It counts for the share of the time the Clerics are alive;
* a Cleric revives a Skeleton as often as the spell's cooldown and cast time allow, and a dead one waits a cast time. The deaths above that wait for the revive timer;
* the Clerics have no heal from each other.
"""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from ..combat import minions
from ..combat.timing import _TICK_US
from . import minion_score as ms

CLERICS, HEAL, REVIVE = "SummonSkeletalClericsPlayer", "HealSkeletonClericMinion", "ResurrectSkeletonClericMinion"
SHARES = 100
READER = "evaluation/cleric_score.py (Clerics of the opt-in minion score, Scenario.clerics)"


def heal_per_minute(skills, effect, level):
    """The life regeneration a minute of a healing effect for a monster of this level: its row with the highest level at most that."""
    rows = skills.heals[effect]
    return max((r for r in rows if r[0] <= level), key=lambda r: r[0], default=rows[0])[1]


def _us(ms_, percent):
    """Milliseconds at a speed or recovery of `percent`, in whole microseconds."""
    if percent <= 0:
        raise ValueError("the Clerics' cast speed or cooldown recovery is not positive")
    return -(-Fraction(ms_ * 1000 * 100) // Fraction(percent))


def casts(model, m, popups):
    """(seconds of a heal's cast, seconds of a revive's cast, revives a second of one Cleric)."""
    speed, timing = ms._speed(m, popups, True), model["timing"]
    heal, back = (_us(timing[e]["cast_ms"], speed) for e in (HEAL, REVIVE))
    cooldown = -(-_us(timing[REVIVE]["cooldown_ms"], 100 + m.get("cooldown")) // _TICK_US) * _TICK_US
    return Fraction(heal, 10 ** 6), Fraction(back, 10 ** 6), Fraction(10 ** 6, max(cooldown, back))


def lasts(pool, mine, hit, rules, facts, heal_minute, after_s):
    """Seconds a minion lasts under `hit` with a heal that starts after_s after the first hit; None: longer than the limit."""
    plain = ms.lasts(pool, mine, hit, rules, facts)[0]
    if plain is None or plain <= after_s or not heal_minute:
        return plain
    healed = ms.lasts(pool, replace(mine, sums={**mine.sums, "regen_minute": mine.sums.get("regen_minute", 0) + heal_minute}), hit, rules, facts)[0]
    return None if healed is None else float(after_s) + (1 - float(after_s) / plain) * healed


def alive(count, lasts_s, revive_s, extra_s, duration_s, revives, cast_s):
    """The share of `count` minions alive when Clerics revive up to `revives` a second, each after cast_s."""
    if lasts_s is None:
        return 1.0
    def with_share(x):  # x: the share of the deaths a Cleric undoes
        rest = None if x >= 1 else lasts_s / (1 - x)
        return ms.uptime(count, rest, revive_s, extra_s, duration_s) - x * min(cast_s / (lasts_s * count), 1.0)

    most = int(min(revives * lasts_s, 1.0) * SHARES)  # in whole steps, so that one more revive never costs a minion
    return max(with_share(k / SHARES) for k in range(most + 1))


def score(scorer, build, enemy, scenario, data, model, rule):
    """The `MinionScore` of the minions of `scenario` with the Clerics of `scenario.clerics` beside them."""
    other = scenario.clerics
    if not isinstance(other, ms.Scenario) or other.skill != CLERICS or other.clerics is not None:
        raise ValueError(f"Scenario.clerics is a Scenario of {CLERICS}")
    if scenario.skill == CLERICS:
        raise ValueError(f"{CLERICS} heals and revives other minions: name those in Scenario.skill")
    main = ms.Held(reserved={CLERICS: 0})  # what the build reserves for its Clerics is for those of the scenario
    base = ms._score(scorer, build, enemy, replace(scenario, clerics=None), data, model, rule, main)
    helper = ms.Held(reserved={scenario.skill: main.seen.get("spirit", 0)})  # the Clerics have the Spirit the minions leave
    help_ = ms._score(scorer, build, enemy, other, data, model, rule, helper)
    n, k, seen, theirs = base.count, help_.count, main.seen, helper.seen
    if base.dps_attacked is None or base.minion_dps is None or not n or not k:
        return replace(base, notes=(*base.notes, "the Clerics change nothing: no minion with a scored dps is there for them, or no Cleric is"))
    skill, facts, rules = data.skill(scenario.skill), ms._facts(scorer, build)[1], scorer.rules
    hit_by = lambda hit, share: replace(hit, hit_rate=hit.hit_rate * share / (n + k))  # noqa: E731
    cleric_lasts = ms.lasts(theirs["pool"], theirs["mine"], hit_by(theirs["hit"], k), rules, facts)[0]
    up = ms.uptime(k, cleric_lasts, None if help_.revive_s is None else float(help_.revive_s), theirs["extra"])
    heal_s, back_s, rate = casts(model, theirs["mine"], model["popups"])
    heal = heal_per_minute(scorer.minion_skills, HEAL, theirs["level"])
    lasts_s = lasts(seen["pool"], seen["mine"], hit_by(seen["hit"], n), rules, facts, heal * Fraction(up).limit_denominator(10 ** 9), heal_s)
    revives = float(k * rate) * up if "CreatesSkeletonMinion" in skill.types else 0.0
    share = alive(n, lasts_s, None if base.revive_s is None else float(base.revive_s), seen["extra"], seen["again"],
                  revives, float(back_s))
    attacked = base.minion_dps * Fraction(share).limit_denominator(10 ** 9) + base.dps - base.minion_dps
    notes = [*base.notes, "the enemy's hits are spread over the minions and the Clerics by their number (assumption)"]
    notes += [f"Clerics: {x}" for x in help_.notes if "Spirit" in x]
    if minions.UNDAMAGEABLE in skill.types:
        notes.append("the Clerics change nothing: these minions take no damage")
    report = {"count": k, "level": theirs["level"], "heal_per_s": Fraction(heal, 60), "uptime": up, "lasts_s": cleric_lasts, "heal_cast_s": heal_s, "revive_cast_s": back_s,
              "revives_per_s": revives, "minion_lasts_s": lasts_s, "minion_uptime": share, "dps_attacked_without": base.dps_attacked}
    return replace(base, dps_attacked=attacked, consumed=tuple(sorted({*base.consumed, *help_.consumed}, key=str)),
                   skipped=tuple(sorted({*base.skipped, *help_.skipped}, key=str)), notes=tuple(notes), clerics=report)
