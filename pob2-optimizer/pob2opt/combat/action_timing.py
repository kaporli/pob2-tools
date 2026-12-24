"""Cooldown, stored uses, duration, channel times and cost by the client's own functions (#353). The rules of `ClientScorer.score_timing`
whenever the scorer has the action stats snapshot (`from_client` loads it with the durations hash). See docs/specs/action-rules.md.

Executable rules (static analysis, build 27491293, RVAs, no code kept). "Rounded" is half away from zero to a whole number:
* Cooldown time before recovery (0x2795aa0): X = max(0, base + modifiers); with `unique_cooldown_modifier_ms` U it is
  min(X, max(100, X + U)). The modifiers (0x2795040) are `base_cooldown_modifier_ms`, `warcry_cooldown_modifier_ms` on a warcry and
  `projectile_spell_cooldown_modifier_ms` on a projectile spell.
* Recovery (0x2793f50): 100 + the sum of the increases, times each final multiplier. An increase that names a kind of skill counts when
  the skill is one: spell, warcry, grenade, trap thrower, movement, travel, guard, persistent, command. Per 10 tribute (truncated).
* Uses (0x2793cc0, 0x27d9e80): (max(base count, 1 when the modifiers add a cooldown) + added) x 3, x 2 or x 1, at least 1; from build
  27615557 on it can be 0 and the skill cannot be used (`combat.client_build.stored_uses`). Added:
  `base_added_cooldown_count`, `added_cooldown_count_if_not_instant` unless the skill is instant, `grenade_skill_cooldown_count_+` on a grenade,
  `trap_skill_added_cooldown_count` on a trap thrower.
* Duration (0x272e9a0, secondary 0x272ef40): (base + added) x (100 + increases) / 100 x (100 + finals) / 100, rounded; with
  `fixed_skill_effect_duration` it is base + added. The finals multiply (0x2732510). No tick is in it.
* Channel (0x27f8fc0, 0x27f95f0): the minimum is the base minimum over the action speed, rounded, plus a truncated percent of the base use time,
  over the attack or cast speed (rounded) when the skill scales with it; the skill is sustained every truncated percent of its use time.
* Cost with supports (0x27cf400 per use, 0x27cf730 per minute, 0x27cf920 Life): the multiplier is a whole number of parts per ten
  thousand. A use costs the truncated product; the cost per minute is the product rounded half away from zero. The half away rounding at
  0x27cf32e is the product of two such multipliers (the gem's own and the one of its other skill), not a cost.

**Model choices.** The product of the supports' multipliers is rounded half away to parts per ten thousand (the joined value is
a stat no client function calculates, 0x27cf2c0 only reads it). The cooldown keeps the engine's tick rule. The recovery and duration finals are rounded once, at the end.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from . import client_build, skill_kinds, skill_timing_mods as tm

READER = "client timing rules (opt-in, score_timing)"
WHY_TRIBUTE = "needs a declared amount of Tribute"
WHY_REPORT = "reported by the timing score, no score number uses it"
# stat id: the skill type it needs (None: every skill; "spell": a cast)
RECOVERY = {"base_cooldown_speed_+%": None, "support_cooldown_reduction_cooldown_recovery_+%": None, "base_spell_cooldown_speed_+%": "spell",
            "warcry_cooldown_speed_+%": "Warcry", "grenade_skill_cooldown_speed_+%": "Grenade",
            "placing_traps_cooldown_recovery_+%": "ThrowsTrap", "movement_skills_cooldown_speed_+%": "Movement",
            "travel_skill_cooldown_speed_+%": "Travel", "guard_skill_cooldown_recovery_+%": "Guard",
            "persistent_skill_cooldown_recovery_rate_+%": "Persistent", "command_skill_cooldown_speed_+%": "CommandableMinion"}
RECOVERY_PER_10_TRIBUTE = "base_cooldown_speed_+%_per_10_tribute"
RECOVERY_FINAL = ("base_cooldown_speed_+%_final",)
MODIFIER_MS = {"base_cooldown_modifier_ms": None, "warcry_cooldown_modifier_ms": "Warcry", "projectile_spell_cooldown_modifier_ms": "projectile spell"}
UNIQUE_MS = "unique_cooldown_modifier_ms"
ADDED = {"base_added_cooldown_count": None, "added_cooldown_count_if_not_instant": "not instant", "grenade_skill_cooldown_count_+": "Grenade",
         "trap_skill_added_cooldown_count": "ThrowsTrap"}
MULTIPLY = {"support_double_number_of_cooldown_uses": 2, "support_triple_number_of_cooldown_uses": 3}
DURATION = {"skill_effect_duration_+%": None, "warcry_duration_+%": "Warcry", "mark_skill_duration_+%": "Mark",
            "grenade_skill_duration_+%": "Grenade", "plant_skill_effect_duration_+%": "Plant", "fissure_skill_duration_+%": "CreatesFissure",
            "guard_skill_effect_duration_+%": "Guard", "persistent_skill_effect_duration_+%": "Persistent",
            "curse_skill_effect_duration_+%": "AppliesCurse", "chaos_skill_effect_duration_+%": "Chaos"}
DURATION_PER_10_TRIBUTE = "skill_effect_duration_+%_per_10_tribute"
DURATION_FINAL = ("active_skill_quality_duration_+%_final", "support_more_duration_skill_effect_duration_+%_final",
                  "support_reduced_duration_skill_effect_duration_+%_final", "support_limit_skill_effect_duration_+%_final",
                  "support_chaotic_assassination_skill_effect_duration_+%_final",
                  "support_swift_affliction_skill_effect_and_damaging_ailment_duration_+%_final")
SECONDARY_INCREASE = "secondary_skill_effect_duration_+%"
FIXED = "fixed_skill_effect_duration"
BASE_DURATION = ("base_skill_effect_duration", "base_secondary_skill_effect_duration")
CHANNEL = ("base_minimum_channel_time_ms", "channel_start_lock_cancelling_of_attack_time_%", "channel_start_lock_cancelling_of_cast_time_%",
           "channel_start_lock_cancelling_scales_with_attack_speed", "channel_start_lock_cancelling_scales_with_cast_speed",
           "main_channelling_action_sustains_every_%_of_attack_time", "main_channelling_action_sustains_every_%_of_cast_time")
SCORED = (*RECOVERY, RECOVERY_PER_10_TRIBUTE, *RECOVERY_FINAL, *MODIFIER_MS, UNIQUE_MS, *ADDED, *MULTIPLY)
REPORTED = (*DURATION, DURATION_PER_10_TRIBUTE, *DURATION_FINAL, SECONDARY_INCREASE, FIXED, *BASE_DURATION, *CHANNEL)


@dataclass(frozen=True)
class Scenario(tm.Scenario):
    """`skill_timing_mods.Scenario`, scored with the client's functions. tribute: the character's Tribute (declared). client_cost: the
    support cost multiplier is applied as the client does; False keeps the replay's rule (both amounts rounded down)."""

    tribute: int = 0
    client_cost: bool = True


def of(scenario):
    """The scenario as a `Scenario` of this module (a `skill_timing_mods.Scenario` declares no Tribute)."""
    return scenario if isinstance(scenario, Scenario) else Scenario(scenario.stats, client_cost=False)


def rounded(x):
    """Half away from zero to a whole number."""
    x = Fraction(x)
    return int(x + Fraction(1, 2)) if x >= 0 else -int(-x + Fraction(1, 2))


@dataclass(frozen=True)
class Rules:
    """What the timed replay changes for a request (`TimedRequest.action_timing`)."""

    add_ms: int = 0
    unique_ms: int = 0
    added: int = 0
    multiply: int = 1
    client_cost: bool = False

    def row(self, row, new=False):
        """The timing row with the cooldown time before recovery and the stored uses of the client's functions. new: the row's snapshot is of a
        build with the new rules (`client_build.is_new`)."""
        base = Fraction(row["cooldown_us"], 1000)
        x = max(Fraction(0), base + self.add_ms)
        if self.unique_ms:
            x = min(x, max(Fraction(100), x + self.unique_ms))
        if x <= 0:
            return {**row, "cooldown_us": 0, "stored_uses": 0}
        uses = client_build.stored_uses((max(row["stored_uses"], 1 if self.add_ms > 0 else 0) + self.added) * self.multiply, new)
        return {**row, "cooldown_us": int(x * 1000), "stored_uses": uses}

    def cost(self, amount, per_minute, mult, pct):
        """(cost of a use, cost per minute or None)."""
        return cost(amount, per_minute, mult, pct, "client" if self.client_cost else "replay")


def cost(amount, per_minute, mult, pct, rule):
    """A cost under the supports' multiplier `pct` (percent). rule: "client" (module text), "replay" (both rounded down) or "half-away"
    (both rounded half away from zero: what the first reading of 0x27cf32e suggested; for the comparison of recorded rows only)."""
    if rule == "client":
        parts = rounded(Fraction(pct) * 100)
        use, rate = int(Fraction(amount * mult * parts, 10000)), None if per_minute is None else rounded(Fraction(per_minute * mult * parts, 10000))
    elif rule in ("replay", "half-away"):
        f = int if rule == "replay" else rounded
        use, rate = f(amount * mult * Fraction(pct) / 100), None if per_minute is None else f(per_minute * mult * Fraction(pct) / 100)
    else:
        raise ValueError("unknown cost rule")
    return use, rate


def _product(values):
    out = Fraction(1)
    for v in values:
        out *= max(Fraction(100 + v, 100), Fraction(0))
    return out


def read(rows, tags, attack, scenario):
    """The timing numbers of a skill from raw rows [(source, stat, value)], with what was used, reported and skipped."""
    tribute = int(scenario.tribute / 10)
    sums = {k: 0 for k in ("recovery", "add_ms", "unique_ms", "added", "duration", "secondary")}
    finals, duration_finals, multiply = [], [], 1
    base, channel, fixed = {}, {}, False
    scored, reported, skipped = [], [], []
    tables = ((RECOVERY, "recovery", scored), (MODIFIER_MS, "add_ms", scored), (ADDED, "added", scored), (DURATION, "duration", reported))
    for row in rows:
        _, stat, value = row
        table = next((t for t in tables if stat in t[0]), None)
        if table is not None:
            need = table[0][stat]
            if not skill_kinds.holds(need, tags, attack):
                skipped.append((*row, f"the skill is not of the kind: {need}"))
                continue
            sums[table[1]] += value
            table[2].append(row)
        elif stat in (RECOVERY_PER_10_TRIBUTE, DURATION_PER_10_TRIBUTE):
            if not tribute:
                skipped.append((*row, "no Tribute declared"))
                continue
            sums["recovery" if stat == RECOVERY_PER_10_TRIBUTE else "duration"] += value * tribute
            (scored if stat == RECOVERY_PER_10_TRIBUTE else reported).append(row)
        elif stat == UNIQUE_MS:
            sums["unique_ms"] += value
            scored.append(row)
        elif stat in RECOVERY_FINAL:
            finals.append(value)
            scored.append(row)
        elif stat in MULTIPLY:
            multiply = max(multiply, MULTIPLY[stat])
            scored.append(row)
        elif stat in DURATION_FINAL:
            duration_finals.append(value)
            reported.append(row)
        elif stat == SECONDARY_INCREASE:
            sums["secondary"] += value
            reported.append(row)
        elif stat == FIXED:
            fixed = True
            reported.append(row)
        elif stat in BASE_DURATION:
            base[stat] = base.get(stat, 0) + value
            reported.append(row)
        elif stat in CHANNEL:
            channel[stat] = value
            reported.append(row)
    return {"recovery_percent": rounded(max(100 + sums["recovery"], 0) * _product(finals)), "add_ms": sums["add_ms"],
            "unique_ms": sums["unique_ms"], "added": sums["added"], "multiply": multiply, "duration_increase": sums["duration"],
            "duration_final": rounded(_product(duration_finals) * 100) - 100, "secondary_increase": sums["secondary"], "fixed": fixed,
            "base": base, "channel": channel, "scored": scored, "reported": reported, "skipped": skipped}


def durations(got):
    """{stat: {"base_ms", "ms"}} of the primary and secondary durations."""
    out = {}
    for stat, ms in got["base"].items():
        inc = got["duration_increase"] + (got["secondary_increase"] if stat == BASE_DURATION[1] else 0)
        out[stat] = {"base_ms": ms, "increase": inc, "final": got["duration_final"],
                     "ms": ms if got["fixed"] else rounded(Fraction(ms) * max(100 + inc, 0) / 100 * max(100 + got["duration_final"], 0) / 100)}
    return out


def channel_times(channel, base_use_ms, use_ms, attack):
    """{"minimum_ms", "sustained_every_ms"} of a channelled skill. base_use_ms, use_ms: its use time without and with the speed modifiers."""
    kind = "attack" if attack else "cast"
    out = {}
    lock, scales = channel.get(f"channel_start_lock_cancelling_of_{kind}_time_%", 0), channel.get(f"channel_start_lock_cancelling_scales_with_{kind}_speed")
    if lock or "base_minimum_channel_time_ms" in channel:
        ms = channel.get("base_minimum_channel_time_ms", 0) + int(Fraction(base_use_ms) * lock / 100)
        out["minimum_ms"] = rounded(ms * Fraction(use_ms) / Fraction(base_use_ms)) if scales else ms
    every = channel.get(f"main_channelling_action_sustains_every_%_of_{kind}_time", 0)
    if every:
        out["sustained_every_ms"] = int(Fraction(use_ms) * every / 100)
    return out


def score(scorer, build, enemy, scenario):
    """`ClientScorer.score_timing` by the client's functions: a `TimingScore` with the rule suffix `+timing+client`."""
    from ..evaluation import client_score as cs

    rule = scorer.rule + "+timing+client"
    probe = {}
    community = scorer._score(build, enemy, probe)

    def refused(*why):
        return cs.TimingScore(community, "refused", reasons=why, rule=rule)

    if build.hands:
        return refused("timing: dual wield (Build.hands) is not read")
    if community.status != "scored":
        return refused("community score refused", *community.reasons)
    if not {"bound", "flags", "rate"} <= set(probe) or "steps" in probe:  # each step of a combo has its own time (#391)
        return refused("timing: the score gave no use timing")
    tags = scorer.replay.skill_tags(build.skill)
    attack = "Attack" in tags
    raw = list(scorer.raw_stats(build)) + scorer._action_rows(build, scenario.stats) + [tuple(r) for r in scenario.stats]
    got = read(raw, tags, attack, scenario)
    costs = tm.read(raw, tags, attack, probe["flags"])
    if got["recovery_percent"] <= 0:
        return refused("timing: cooldown recovery leaves no positive percent")
    base = probe["bound"]
    rules = Rules(got["add_ms"], got["unique_ms"], got["added"], got["multiply"], scenario.client_cost)
    after = {"declared": tuple(scenario.stats)}
    has_cd = base.cooldown_us > 0 or got["add_ms"] > 0
    timed = scorer._score(replace(build, recovery_pct=got["recovery_percent"] if has_cd else 100, action_timing=rules), enemy, after)
    if timed.status != "scored":
        return refused("timing: " + "; ".join(timed.reasons))
    end, rate = after["bound"], after["rate"]
    try:
        paid, drains = tm.cost(end.amount, costs), tm.drain(end.rate_per_minute, costs)
        plain = tm.cost(base.amount, costs)
    except ValueError as exc:
        return refused("timing: " + str(exc))
    length = durations(got)
    use_ms = Fraction(end.duration_us, 1000)
    channel = {}
    if "Channel" in tags and got["channel"]:
        local = dict(getattr(after["breakdown"], "local", None) or ())
        try:
            base_use = scorer.replay.use_time_us(build.skill, build.skill_level, "attack" if attack else "cast", local.get("attack_time_us", 0))[0]
        except ValueError as exc:
            return refused("timing: channel: " + str(exc))
        channel = channel_times(got["channel"], Fraction(base_use, 1000), use_ms, attack)
    report = {
        "cooldown": None if not has_cd else {
            "base_us": base.cooldown_us, "recovery_percent": got["recovery_percent"], "cooldown_us": end.cooldown_us,
            "stored_uses_added": got["added"], "added_ms": got["add_ms"], "unique_ms": got["unique_ms"], "stored_uses_base": base.stored_uses, "stored_uses": end.stored_uses,
            "uses_per_second_base": probe["rate"], "uses_per_second": rate},
        "duration": {str(build.part - 1): length} if length else None, "channel": channel or None,
        "cost": {"resource": "life" if costs["blood_magic"] else "mana", "paid": end.amount, "mana": paid["mana"], "life": paid["life"],
                 "energy_shield": paid["energy_shield"], "mana_replay_rule": plain["mana"],
                 **{f"{r}_per_second": paid[r] * rate + Fraction(drains[r], 60) for r in paid}, "mana_increase": costs["mana_increase"],
                 "mana_efficiency": costs["mana_efficiency"] + costs["cost_efficiency"], "life_increase": costs["life_increase"],
                 "life_efficiency": costs["life_efficiency"] + costs["cost_efficiency"], "converted_percent": costs["converted_pct"],
                 "base_life_cost": costs["base_life_cost"],
                 "drain_per_minute": end.rate_per_minute or 0, "drain_per_minute_replay_rule": base.rate_per_minute or 0}}
    skipped = list(got["skipped"])
    consumed = []
    for row in dict.fromkeys(got["scored"]):
        if has_cd:
            consumed.append(row)
        else:
            skipped.append((*row, "the skill has no cooldown"))
    reported = []
    for row in dict.fromkeys(got["reported"]):
        if (row[1] in CHANNEL and channel) or (row[1] not in CHANNEL and length):
            reported.append(row)
        else:
            skipped.append((*row, "the skill has no channel time" if row[1] in CHANNEL else "the skill has no duration"))
    for row in costs["consumed"]:  # shown in the cost report, no score number
        if tm.VOCAB[row[1]] == "cost":
            if end.amount or end.rate_per_minute:
                reported.append(row)
            else:
                skipped.append((*row, "the skill has no cost"))
    cov, moved = scorer._count_consumed(community, consumed, tm.ROW_NAMES)
    out = cs.TimingScore(community, "scored", timed.dps, rate, report, timed.survival, tuple(consumed), tuple(skipped), moved, cov,
                         cov >= scorer.threshold, (), rule, reported=tuple(reported))
    return replace(out, digest=cs.content_hash(out.as_dict()))


def claims(kinds):
    """({mod, passive or support stat id: (status, reader, reason)}, {skill or support stat id: (reader, reason)}, no reason: modeled). The
    cooldown and the uses of every skill are modeled; a stat that names a kind of skill is partial while skills of the kind are refused
    (`kinds`: `skill_kinds.counts`), and is not claimed when none scores. A stat that is only reported is partial."""
    from ..catalog.action_stats import STATS
    need = {s: kind for table in (RECOVERY, MODIFIER_MS, ADDED, DURATION) for s, kind in table.items()}
    out = {}
    for s in (*SCORED, *REPORTED):
        got = skill_kinds.claim(need.get(s), kinds, *(("partial", WHY_REPORT) if s in REPORTED else ("modeled_declared", WHY_TRIBUTE)
                                                      if s == RECOVERY_PER_10_TRIBUTE else ("modeled", "")))
        if got:
            out[s] = (got[0], READER, got[1])
    return out, {s: v[1:] for s, v in out.items() if s in STATS}  # a skill's own stats come from the snapshot
