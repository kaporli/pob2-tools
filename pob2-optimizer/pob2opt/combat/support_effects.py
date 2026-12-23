"""What the supports of a build do that the hit support catalog does not apply (#379, opt-in; `ClientScorer.score_supported`).

`plan` reads each support of a skill from the `catalog.support_effects/2` snapshot. A support of the replay's own catalog keeps its hit rows
there; every other support gives its rows here, and the stats of both go to the model that reads them. See docs/specs/support-effects.md
for the rules and the model choices. A support that changes who uses the skill, or when, refuses the plan.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..catalog import dot_rules as dot_catalog, elemental_ailments, hit_supports as hs
from ..catalog.support_effects import DRAWBACKS, REFUSED_STATS, REFUSED_TYPES, SHAPE, SHAPE_UP, SPECTRAL_DAMAGE, USAGE_STATS, VOCAB
from . import condition_states, conditions, dot_rules, elemental, skill_kinds, uptime
from .support_eligibility import matches

READER = "support effects (opt-in, score_supported)"
NO_CONSUMER = "no consumer in the default hit (support effects)"  # round 3 takes gain, penetration and state effect rows by this prefix
TAKEN = ("EXTRA", "PENETRATE")
RECENTLY_S = 4  # client: "Recently" is the past 4 seconds (used by the coverage claims only)


@dataclass(frozen=True)
class HitEffects:
    """What the supports change in one hit request and its timing. rows: modifier rows. no_damage: types not dealt. max_more: ((type,
    percent more maximum damage), ...). cost_pct: cost multipliers as a percent. cooldown: (ms, uses) given to a skill without a
    cooldown, or (). hits: hits of one use on one target, one with less damage counted by its share. pace: uses per second against
    the pace without a pause. unread: (source, stat, reason) of the stats the hit does not read. duration: the (source, stat, value) rows of
    the supports for an object the skill places (`combat.open_skills.Open.lasts`)."""

    rows: tuple = ()
    no_damage: tuple = ()
    max_more: tuple = ()
    cost_pct: Fraction = Fraction(100)
    cooldown: tuple = ()
    hits: Fraction = Fraction(1)
    unread: tuple = ()
    pace: Fraction = Fraction(1)
    duration: tuple = ()

    def plus(self, rows):
        return replace(self, rows=self.rows + tuple(rows))


@dataclass(frozen=True)
class Buff:
    """A buff or debuff an event of the skill gives. event: see `evaluation.support_score`; effect: ("row", row) or a named effect."""

    source: str
    stat: str
    event: str
    effect: tuple
    value: int
    duration_s: Fraction | None = None
    stats: tuple = ()  # the (source, stat, value) rows it reads


@dataclass
class Plan:
    catalog: tuple = ()       # supports the replay's catalog applies
    read: tuple = ()          # supports whose hit rows are read here
    hit: HitEffects = field(default_factory=HitEffects)
    level: int = 0            # gem levels added
    raw: list = field(default_factory=list)     # every (source, stat, value) of the supports, for the ailment and elemental models
    stats: list = field(default_factory=list)   # (source, stat, value) for the stun, leech and delivery models
    character: list = field(default_factory=list)  # (source, stat id the models read, value) of persistent supports
    renamed: dict = field(default_factory=dict)  # the row of `character` -> the support's own row
    buffs: list = field(default_factory=list)
    hits: dict = field(default_factory=dict)     # rule -> (row, value)
    seals: tuple = ()         # (rows, repeats per seal, most seals, interval percent of the cast time, percent more damage of a repeat)
    spectral: tuple = ()      # (rows, damage % of the spectral projectile, of the skill's own, duration s, delay s, most)
    move: tuple = ()          # (row, metres to move before each use)
    states: list = field(default_factory=list)   # (rule, rows, {part: value})
    used: list = field(default_factory=list)     # rows the plan itself reads as numbers (levels, cooldown)
    skipped: list = field(default_factory=list)  # (source, stat, value, reason)
    shape: list = field(default_factory=list)    # rows of a drawback of reach or time (`catalog.support_effects.SHAPE`)


def _hit_row(source, stat, name, kind, value, types=None, requires=(), tags=()):
    row = {"source": source, "stat": stat, "name": name, "kind": kind, "value": value, "damage_types": types, "requires": tuple(requires),
           "tags_required": tuple(tags), "keywords_required": ()}
    if kind in TAKEN or name == "ExposureEffect":
        row["unapplied"] = NO_CONSUMER
    return row


def _damage_rows(source, stat, name, kind, value, types, requires, tags):
    """The rows of a damage multiplier: one per type when it names types."""
    if name == "Damage" and types:
        return [_hit_row(source, stat, t.capitalize() + "Damage", kind, value, (t,), requires, tags) for t in types]
    if name == "PhysicalDamage":
        return [_hit_row(source, stat, name, kind, value, ("physical",), requires, tags)]
    return [_hit_row(source, stat, name, kind, value, types, requires, tags)]


def eligible(snapshot, tags, supports, weapon=None):
    """The skill's types with those its supports add. Raises ValueError naming a support that is unknown, needs a weapon class or cannot
    support the skill (client type expressions; a type a support adds can allow another). weapon: the item class in the main hand."""
    data = snapshot["supports"]
    for eid, _ in supports:
        if eid not in data:
            raise ValueError(f"{eid}: not a support the client data describes")
        if data[eid]["weapons"] and weapon not in data[eid]["weapons"]:
            raise ValueError(f"{eid}: needs a weapon of the class {' or '.join(map(str, data[eid]['weapons']))}, not {weapon}")
        if data[eid]["gems_only"]:
            raise ValueError(f"{eid}: supports gems only: not modelled")
    own, accepted, grew = set(tags), set(), True

    def fits(info):
        return not (info["excluded"] and matches(info["excluded"], own)) and (not info["allowed"] or matches(info["allowed"], own))
    while grew:
        grew = False
        for eid, _ in supports:
            if eid not in accepted and fits(data[eid]):
                accepted.add(eid)
                own |= set(data[eid]["added"])
                grew = True
    bad = [eid for eid, _ in supports if eid not in accepted or not fits(data[eid])]
    if bad:
        raise ValueError("cannot support this skill: " + ", ".join(sorted(bad)))
    return own


def _changes(added, stats):
    """The types and stats of a support that change who uses the skill or when, in a way the score does not know."""
    known = {"HasUsageCondition"} if set(stats) & set(USAGE_STATS) else set()
    return sorted((set(added) & set(REFUSED_TYPES)) - known) + sorted(set(stats) & set(REFUSED_STATS))


def _distance(args, value, distance_dm):
    """(value, reason): the stat's value at the declared distance (tenths of a metre)."""
    side, near, far = args[:3]
    if distance_dm is None:
        return None, "distance not declared"
    if side == "near":
        return (value, "") if distance_dm <= near else (None, f"the target is further than {Fraction(near, 10)} metres")
    if distance_dm <= near:
        return None, f"the target is within {float(near) / 10} metres"
    share = min(Fraction(distance_dm - near, far - near), Fraction(1))
    return int(value * share), ""


def _need(stats, name, eid):
    if name not in stats:
        raise ValueError(f"{eid}: the support lacks {name}")
    return stats[name]


def plan(snapshot, tags, supports, catalog=(), distance_dm=None, seconds=None, persistent=(), level_final=False, weapon=None):
    """The `Plan` of `supports` ((effect id, level), ...) on a skill with the client types `tags`. catalog: the support keys the replay
    applies itself. distance_dm: the declared distance to the target. seconds: declared times ({"channelling": s, "stationary": s}).
    persistent: supports of the persistent skills that are active. level_final: the skill's level already holds what its supports add
    (`Build.level_final`). weapon: the item class in the main hand. Which supports may be together is `combat.gem_levels.socketing`'s to say."""
    data, seconds = snapshot["supports"], seconds or {}
    out = Plan()
    types = eligible(snapshot, tags, supports, weapon)
    moving = {eid for eid, i in data.items() for lv in i["levels"].values() for s, _ in lv["stats"] if VOCAB.get(s, ("",))[0] in ("states", "usage")}
    # their rows change from use to use, or the hit catalog waits for a declared condition that the pace of the uses stands for: read here
    catalog = {k for k in catalog if k[0] not in moving}
    out.catalog = tuple(k for k in supports if k in catalog)
    out.read = tuple(k for k in supports if k not in catalog)
    rows, unread, no, max_more = [], [], [], []
    cost, cooldown = Fraction(100), ()
    for key in supports:
        eid, level = key
        info, source = data[eid], f"support:{eid}"
        lv = info["levels"].get(str(level))
        if lv is None:
            raise ValueError(f"{eid} has no level {level}")
        stats = {}
        for stat, value in lv["stats"]:
            stats[stat] = stats.get(stat, 0) + value
        bad = _changes(info["added"], stats)
        if bad:
            raise ValueError(f"{eid}: changes who uses the skill or when ({', '.join(bad)}): not modelled")
        costs = _drawbacks(stats)
        if costs:
            raise ValueError(f"{eid}: a drawback that is not scored: {'; '.join(costs)}")
        mine = key not in catalog
        if mine:
            cost = cost * lv["cost_pct"] / 100
            if "cooldown_ms" in lv:
                if cooldown:
                    raise ValueError("two supports give the skill a cooldown")
                cooldown = (lv["cooldown_ms"], lv["stored_uses"])
        known = snapshot["rows"].get(eid, {})
        for stat, value in stats.items():
            row = (source, stat, value)
            entry = VOCAB.get(stat)
            out.raw.append(row)
            if stat in SHAPE and value < 0 or stat in SHAPE_UP and value > 0:
                out.shape.append(row)
            if entry is None:
                if stat in known:
                    if mine:
                        c = known[stat]
                        mod = {"stat": stat, "value": value, **c, "types": tuple(c["types"]) if c["types"] else None}
                        rows += hs.v3_rows(key, {"mods": [mod]}, None, distance_dm)
                elif not mine and stat in hs._IMPLICIT_APPLIED:
                    out.used.append(row)  # the hit catalog applies it
                elif stat not in hs._IMPLICIT_NEUTRAL:
                    unread.append((source, stat, "no channel in the support vocabulary"))
                continue
            channel, args, _ = entry
            if channel == "row":
                name, kind, row_types, requires, need = args
                rows += _damage_rows(source, stat, name, kind, value, row_types, requires, need)
            elif channel == "fixed":
                name, kind, row_types, requires, need, fixed = args
                rows += _damage_rows(source, stat, name, kind, fixed, row_types, requires, need)
            elif channel == "distance":
                got, why = _distance(args, value, distance_dm)
                if got is None:
                    unread.append((source, stat, why))
                else:
                    rows += _damage_rows(source, stat, args[3], args[4], got, args[5], (), args[6])
            elif channel == "seconds":
                state, cap, per_second, name, kind, need = args
                if state not in seconds:
                    unread.append((source, stat, f"seconds spent {state} not declared"))
                    continue
                cap_value = _need(stats, cap, eid)
                got = min(int(Fraction(str(seconds[state])) * per_second) * value, cap_value)
                rows += _damage_rows(source, stat, name, kind, got, None, (), need)
                out.used.append((source, cap, cap_value))
                unread.append((source, cap, "the cap of " + stat))
            elif channel == "level":
                kind, others = args
                if level_final:
                    out.skipped.append((*row, "already in the level of the skill (Build.level_final)"))
                elif (kind is None or kind in types) and (others is None or len(supports) - 1 == others):
                    out.level += value
                    out.used.append(row)
                else:
                    out.skipped.append((*row, f"the skill is not {kind}" if kind else "another number of supports"))
                unread.append((source, stat, "gem levels of the supported skill"))
            elif channel == "no":
                no += [t for t in args if t not in no]
                out.used.append(row)
                unread.append((source, stat, "the types the skill deals"))
            elif channel == "max_more":
                max_more.append((args[0], value))
                out.used.append(row)
                unread.append((source, stat, "the maximum damage of a type"))
            elif channel == "cooldown":
                if args[0] == "added" and value != (cooldown or (None,))[0]:
                    raise ValueError(f"{eid}: the cooldown it shows is not the one its level gives")
                out.used.append(row)
                unread.append((source, stat, "cooldown"))
            elif channel == "hits":
                out.hits.setdefault(args[0], []).append((row, value))
                unread.append((source, stat, "hits of one use"))
            elif channel in ("model", "side"):
                if channel == "model" and set(args) <= {"ailments", "elemental"}:
                    pass  # both read `raw`
                elif args[1:2] == ("buildup_every",):
                    every = _need(stats, args[2], eid)
                    out.stats.append((source, stat, Fraction(value, every)))
                    out.renamed[(source, stat, Fraction(value, every))] = [row, (source, args[2], every)]
                else:
                    out.stats.append(row)
                unread.append((source, stat, "read by the " + "/".join(args if channel == "model" else (args[0],)) + " model"))
            elif channel == "buff":
                event, effect, duration = args
                gate = effect[2] if effect[0] == "ancestral" else None
                if gate is not None and stats.get(gate, 0) != 1:
                    if stats.get(gate, 0) > 1:
                        raise ValueError(f"{eid}: more than one stored boost is not modelled")
                    out.skipped.append((*row, f"needs {gate}"))
                    unread.append((source, stat, f"needs {gate}"))
                    continue
                if event == "one_use_each" and value < 1:
                    raise ValueError(f"{eid}: {stat} must be positive")
                number = stats.get(duration) if duration not in (None, "own") else value if duration == "own" else None
                if duration not in (None, "own"):
                    _need(stats, duration, eid)
                used = [row] + ([(source, duration, number)] if duration not in (None, "own") else [])
                extra = "support_ice_bite_vs_unique_buff_duration_+%_final"
                if event == "freeze" and extra in stats:
                    used.append((source, extra, stats[extra]))
                if effect[0] == "ancestral":
                    used += [(source, s, stats[s]) for s in (gate, DOUBLE) if s in stats]
                out.buffs.append(Buff(source, stat, event, effect, value, None if number is None else Fraction(number), tuple(used)))
                unread.append((source, stat, "a buff or debuff the skill gives"))
            elif channel == "seals":
                if out.seals:
                    raise ValueError("two supports give the skill seals")
                numbers = [_need(stats, s, eid) for s in args]
                out.seals = ([row] + [(source, s, v) for s, v in zip(args, numbers)], value, *numbers)
                unread.append((source, stat, "seals"))
            elif channel == "spectral":
                if out.spectral:
                    raise ValueError("two supports give the skill Spectral Projectiles")
                numbers = [_need(stats, s, eid) for s in args]
                if numbers[1] <= -100:
                    raise ValueError(f"{eid}: the skill's own projectile deals no damage")
                rows_ = [row] + [(source, s, v) for s, v in zip(args, numbers) if s != SPECTRAL_DAMAGE[1]]  # the hit counts that one
                out.spectral = (rows_, *numbers[:2], Fraction(numbers[2], 1000), Fraction(numbers[3], 1000), numbers[4])
                unread.append((source, stat, "Spectral Projectiles"))
            elif channel == "usage":
                if args[0] == "stationary":
                    if Fraction(str(seconds.get("stationary", 0))) * 1000 < value:
                        raise ValueError(f"{eid}: needs {float(value) / 1000} seconds stationary before a use (Scenario.seconds)")
                    out.used.append(row)
                elif value < 0 or out.move:
                    raise ValueError(f"{eid}: a distance below zero, or two supports that need one")
                elif "Channel" in types:
                    raise ValueError(f"{eid}: the client data does not tell what one use of a channelled skill is, so the move before each use is not scored")
                else:
                    out.move = (row, Fraction(value, 10))
                unread.append((source, stat, "what a use needs first"))
            elif channel == "states":
                for name in args[1:2] if args[0] == "since_crit" and args[2] not in stats else args[1:]:
                    _need(stats, name, eid)  # the growing critical damage is the only optional part
                parts = {s: stats[s] for s in args[1:] if s in stats}
                out.states.append((args[0], source, stat, value, [row] + [(source, s, v) for s, v in parts.items()], [parts.get(s) for s in args[1:]]))
                unread.append((source, stat, "a value that changes from use to use"))
            elif channel == "with":
                if args[0] not in stats:
                    out.skipped.append((*row, f"needs {args[0]}"))
                if VOCAB[args[0]][0] != "seconds":
                    unread.append((source, stat, f"a number of {args[0]}"))
            elif channel == "global":
                unread.append((source, stat, "needs a persistent skill"))
            else:
                raise ValueError(f"{stat}: unknown channel {channel!r}")
    for eid, level in persistent:
        _persistent(snapshot, eid, level, out, rows, unread)
    out.hit = HitEffects(tuple(rows), tuple(no), tuple(max_more), cost, cooldown, Fraction(1), tuple(unread))
    return out


def _persistent(snapshot, eid, level, out, rows, unread):
    """The stats the character has while the persistent skill with this support is active."""
    info = snapshot["supports"].get(eid)
    if info is None or str(level) not in info["levels"]:
        raise ValueError(f"{eid} level {level}: not a support the client data describes")
    source = f"support:{eid}"
    for stat, value in info["levels"][str(level)]["stats"]:
        entry = VOCAB.get(stat)
        if entry is None or entry[0] != "global":
            if stat not in hs._IMPLICIT_NEUTRAL:
                unread.append((source, stat, "not read on a persistent skill"))
            continue
        args = entry[1]
        if args[0] == "row":
            _, name, kind, requires, need = args
            rows += _damage_rows(source, stat, name, kind, value, None, requires, need)
        elif args[0] == "mysticism":
            rows += _damage_rows(source, stat, "Damage", "MORE", snapshot["rules"]["mysticism_spell_damage_more"], None,
                                 ("while on Full Energy Shield",), ("Spell",))
        else:
            out.character.append((source, args[1], value))
            out.renamed[(source, args[1], value)] = [(source, stat, value)]
            unread.append((source, stat, "read by the recovery and flask models"))


def hit_count(plan_, tags, use_time_s, overlap=1):
    """(hits of one use on one target, rows read). Client popup: an Aftershock deals the damage of the initial impact in the same area
    after it, and only Attacks cause them; the increased chance multiplies every chance (client 0x2801280); an Echo of a Cascadable skill affects the same location again. overlap: the share of them
    that hit the target. **Model choice**: the chances of several additional Aftershocks are separate rolls."""
    rules, read = plan_.hits, []
    if not rules:
        return Fraction(1), []
    n = Fraction(1)
    chance = sum((v for _, v in rules.get("aftershock", ())), 0)
    quarter = int(Fraction(use_time_s) * 4)
    inc = sum((v for _, v in rules.get("aftershock_time", ())), 0) * quarter
    if "Attack" in tags:
        n += Fraction(chance, 100) * Fraction(100 + inc, 100)
        read += [r for r, _ in rules.get("aftershock", ())]
        if quarter and (chance or any(rules.get(f"aftershock_{n}") for n in (1, 2, 3))):
            read += [r for r, _ in rules.get("aftershock_time", ())]
        for extra in (1, 2, 3):
            for row, v in rules.get(f"aftershock_{extra}", ()):
                n += Fraction(v * extra, 100) * Fraction(100 + inc, 100)
                read.append(row)
    for row, v in rules.get("echo", ()):
        n += v
        read.append(row)
    return 1 + (n - 1) * Fraction(str(overlap)), read


def repeats(plan_, cast_s, base_cast_s, cooldown_s, time_pct):
    """(repeats of one use, damage of a repeat as a share, how much slower the uses are) of a sealed skill used on repeat. A use breaks every
    seal and repeats for each; a repeat makes the use `time_pct` percent longer (client popups). Seals come at a fixed interval: a percent of
    the base cast time, whatever the cast speed (executable, calc 0x27ca350). **Model choice**: the interval runs on through the uses, so
    a use finds use time / interval seals on average, up to the most the skill holds."""
    if not plan_.seals:
        return Fraction(0), Fraction(1), Fraction(1)
    _, per_seal, most, interval_pct, damage = plan_.seals
    interval, longer = Fraction(base_cast_s) * interval_pct / 100, Fraction(time_pct * per_seal, 100)
    if interval <= 0:
        raise ValueError("the seal interval must be positive")
    seals = min(cooldown_s / interval if cooldown_s else Fraction(0), Fraction(most))
    if cast_s * (1 + longer * seals) > cooldown_s:  # the cast time sets the pace: seals = cast time x (1 + longer x seals) / interval
        free = interval / cast_s - longer
        seals = min(1 / free, Fraction(most)) if free > 0 else Fraction(most)
    period = max(cast_s * (1 + longer * seals), cooldown_s)
    return seals * per_seal, Fraction(100 + damage, 100), max(Fraction(cast_s), Fraction(cooldown_s)) / period


def since_crit(period_s, crit_per_use, seconds):
    """Share of the uses with 0, 1, ... `seconds` whole seconds since the last critical hit (the last state holds every longer time), for
    a skill used every `period_s` seconds. crit_per_use: the chance of a use to crit in each state. The time since the last critical hit
    starts again with each critical hit, so the share of a state is the expected number of uses in it between two critical hits."""
    weight, left, k = [Fraction(0)] * (seconds + 1), Fraction(1), 1
    while True:
        state = min(int(k * period_s), seconds)
        if state == seconds or left < Fraction(1, 10 ** 9):
            weight[state] += left / crit_per_use[state] if crit_per_use[state] else (1 if state == seconds else 0)
            if state == seconds and not crit_per_use[state]:
                return [Fraction(0)] * seconds + [Fraction(1)]
            break
        weight[state] += left
        left = Fraction(float(left * (1 - crit_per_use[state])))
        k += 1
    return [w / sum(weight) for w in weight]


PACES = 40  # paces a player is given to choose from


def recent_uses(use_s, window_s, limit, disabled_s, most=400):
    """(uses in each state, seconds they take, times unusable) of a skill whose use time depends on how often it was used in the last
    `window_s` seconds. use_s: the use time with 0 .. `limit` such uses. A use that makes it `limit`
    uses begun within the window leaves the skill unusable for `disabled_s` seconds after it, and the cycle starts again. Without that the last half of `most` uses is the steady state."""
    starts, recent, t, uses, half = [], [], Fraction(0), [0] * (limit + 1), None
    while len(starts) < most:
        recent = [s for s in recent if s > t - window_s]
        state = min(len(recent), limit)
        starts.append(t)
        recent.append(t)
        uses[state] += 1
        t += use_s[state]
        if len(recent) >= limit:
            return uses, t + disabled_s, 1
        if len(starts) == most // 2:
            uses, half = [0] * (limit + 1), t
    return uses, t - half, 0


def best_pace(use_s, window_s, limit, disabled_s, value):
    """The (uses in each state, seconds, times unusable) of `recent_uses` that gives the most, over the paces a player can keep: every use
    takes at least a chosen time (0, or up to the pace that never meets the limit). value: what a use in each state is worth."""
    slowest = Fraction(window_s) / max(limit - 1, 1)
    best = None
    for k in range(PACES + 1):
        got = recent_uses([max(Fraction(u), slowest * k / PACES) for u in use_s], window_s, limit, disabled_s)
        gain = sum(n * v for n, v in zip(got[0], value)) / got[1]
        if best is None or gain > best[0]:
            best = gain, got
    return best[1]


# ---------------------------------------------------------------------------------------------------------------------
# Coverage claims: what `score_supported` reads of each support stat (scripts/coverage_map.py imports them).
# ---------------------------------------------------------------------------------------------------------------------
# Channels whose number changes a score for every skill the support can support.
_SCORED = ("row", "fixed", "level", "no", "max_more", "cooldown", "hits", "side", "model", "buff", "with", "global", "seals", "states", "spectral", "usage")
DOUBLE = "double_ancestral_boost_effect"
DELIVERY = "read by the delivery model, only against declared targets and in the use it changes"
DECLARED = {
    "support_surprise_attack_ambushing_critical_strike_chance_+%_final": "Ambushing",
    "support_surprise_attack_ambushing_critical_strike_multiplier_+%_final": "Ambushing",
    "support_max_attack_damage_+%_final_if_current_poise_is_nonzero": "Stun Buildup on the player",
    "support_window_of_opportunity_perfect_timing_damage_+%_final": "Perfect Timing",
    "support_lightning_inhibitor_fire_and_cold_damage_+%_final_if_you_have_a_lightning_infusion": "a Lightning Infusion",
    "support_chanelling_damage_+%_final_per_second_channelling": "seconds spent channelling",
    "support_channelling_damage_cap": "seconds spent channelling",
    "support_unmoving_damage_+%_final_per_250_ms_stationary": "seconds spent stationary",
    "support_unmoving_damage_multiplier_cap": "seconds spent stationary",
}
MANA = "reported in the recovery; it moves the survival only of a build whose mana is taken before life"
LIFE = "moves only the timeline with recovery, and only against enemies 4 to 14 times weaker than the natural one of the level"
PARTIAL = {
    "base_life_leech_from_physical_attack_damage_permyriad": LIFE, "support_vitality_life_regeneration_rate_per_minute_%": LIFE,
    "support_herbalism_life_recovery_+%_from_life_flasks": LIFE,
    "always_pierce": DELIVERY, "base_chance_to_pierce_%": DELIVERY, "base_skill_area_of_effect_+%": DELIVERY,
    "support_cannibalism_recover_%_maximum_life_on_kill": "needs a declared kill rate",
    "base_mana_leech_from_physical_attack_damage_permyriad": MANA, "support_clarity_mana_regeneration_rate_+%": MANA,
    "support_hourglass_display_cooldown_time_ms": "display of the cooldown the support's level gives; the score reads the level's value",
}
# Stats a support carries that cannot move a score because of another stat of the same support, or of what the scorer can score.
SCOPED = {
    ("SupportPayloadPlayer", "base_cooldown_speed_+%"): "the support takes grenade skills only, which the scorer refuses",
    ("SupportPlannedFusePlayer", "support_long_fuse_detonation_damage_+%_final"): "the support takes grenade skills only, which the scorer refuses",
    ("SupportFrostfirePlayer", "ignite_effect_+%_final_against_frozen_enemies"): "the same support stops the skill's Freeze; Freeze of another skill is not read",
    ("SupportDecayPlayer", "support_decay_decay_inflicted_+%_final"): "Decay does damage only when another skill consumes it, which one skill's score does not hold",
    ("SupportUnleashPlayer", "base_maximum_seals_for_skill"): "read as a limit that a skill used without pause does not reach",
    ("SupportWeaverTrapPlayer", "base_cooldown_speed_+%"): "the support takes trap skills only, which the scorer refuses",
    ("SupportDauntlessPlayer", "skill_cannot_be_used_unless_stationary_for_X_ms"): "checked against the declared time, not a number of the score",
    **{("SupportSpectralTwinshotPlayer", s): "read, but the one projectile it allows fires before the next use of the skills checked" for s in (
        "support_spectral_arrows_base_duration_ms", "support_spectral_arrows_delay_between_projectiles_ms", "support_spectral_arrows_maximum_spectral_arrows")},
    ("SupportZarokhsRevoltPlayer", "support_%_of_total_cast_time_as_base_skill_seal_gain_interval"):
        "read, but the 10 second cooldown of the support fills every seal whatever the interval",
}
NO_HEAVY_STUN = "cannot_cause_stun_but_allow_stun_buildup"
MOVE = "skill_unusable_until_moved_X_distance"
MOVING = "needs the declared speed the player moves at between uses, and a channelled skill is refused"


def claim(support, stat, refused, stats=None, kinds=None):
    """`_claim`, at most partial for a support that needs a move before each use: its channelled skills are refused."""
    got = _claim(support, stat, refused, stats, kinds)
    return ("partial", MOVING) if got and got[0].startswith("modeled") and (stat == MOVE or MOVE in (stats or ())) else got


def _claim(support, stat, refused, stats, kinds):
    """(status, reason) of one stat of a support, or None when `score_supported` does not read it. refused: why a build with the support is
    refused ("" when it is not): its stats are then not read. stats: the support's stat ids; a number of another stat needs that stat.
    kinds: `skill_kinds.counts`; a stat that names a kind of skill is partial while the scorer refuses skills of the kind."""
    entry = VOCAB.get(stat) or (("model", ("ailments", "elemental"), None) if stat in dot_catalog.VOCAB or stat in elemental_ailments.VOCAB else None)
    if entry is None or refused or entry[0] == "with" and stats is not None and entry[1][0] not in stats:
        return None
    if stat in DECLARED:
        return "modeled_declared", "declared input: " + DECLARED[stat]
    if (support, stat) in SCOPED:
        return "partial", SCOPED[(support, stat)]
    if stats is not None and NO_HEAVY_STUN in stats and entry[0] == "side" and entry[1][1] in ("control", "buildup_every") and "stun_multiplier" in stat:
        return "partial", "the same support stops the Heavy Stun the buildup leads to"
    if entry[0] == "distance":
        return "modeled_declared", "declared input: the distance to the target"
    if stat in PARTIAL:
        return "partial", PARTIAL[stat]
    if entry[0] == "global":
        return "modeled_declared", "declared input: the support is on a persistent skill that is active"
    if entry[0] == "model" and set(entry[1]) <= {"ailments", "elemental"}:
        return _ailment_claim(stat)
    wording = entry[1][3] if entry[0] in ("row", "fixed") else entry[1][3] if entry[1][:1] == ("row",) else ()
    for w in wording:  # the rule of the modifier rows: the uptime model gives the condition's share of time, or the caller declares it
        info = uptime.classify(w, RECENTLY_S)
        if info is None:
            return "conditional", f"needs a condition nothing evaluates: {w}"
        if conditions.scenario_only(info):
            return "modeled_declared", f"declared input: {w}"
        if info[0] == "derived" and condition_states.needs_mana_model(info):
            return "partial", f"a condition is derived only with the opt-in mana model: {w}"
    if entry[0] not in _SCORED:
        return None
    return _kind_claim(_kind(stat, entry, kinds), kinds)


def _kind_claim(kind, kinds):
    """`skill_kinds.claim` of a kind whose scored skills may need the open skills snapshot (#391). kinds: {kind: (scored, skills, how many of the
    scored ones need it)}, the last one 0 when left out. Skills only the opt-in scores never make a stat modeled."""
    if kind is None:
        return "modeled", ""
    scored, skills, *opened = kinds[kind]
    got = skill_kinds.claim(kind, {kind: (scored, skills)})
    if got is None or not sum(opened):
        return got
    return "partial", f"scored for {scored} of {skills} {skill_kinds.LABEL.get(kind, kind + ' skills')}, {sum(opened)} of them only with the open skills snapshot (open_skills)"


def _kind(stat, entry, kinds):
    """The kind of skill a stat names (a key of `kinds`), or None."""
    if not kinds:
        return None
    need = entry[1][4] if entry[0] == "row" else ()
    names = {"Spell": "spell"}
    return next((names.get(t, t) for t in need if names.get(t, t) in kinds), KIND.get(stat))


# Kinds of skill the supports of a boost or of Spectral Projectiles can support: types a skill has, types of which it has one, types it lacks.
SLAM, STRIKE, FIRE_SPELL, SHOT = "supported Slam", "supported Strike", "supported fire Spell", "supported bow or spear projectile"
_NOT = ("Triggered", "Persistent", "UsedByProxy")
SUPPORTED = {SLAM: (("Slam",), (), _NOT), STRIKE: (("Strike",), (), (*_NOT, "CannotSpiritStrike", "HasUsageCondition")),
             FIRE_SPELL: (("Hit", "Spell", "Fire"), (), _NOT), SHOT: (("Attack", "Projectile"), ("Bow", "Spear"), (*_NOT, "Rain", "Channel", "Jumping"))}


def supported_kinds(skills, scored, opened=()):
    """{kind of `SUPPORTED`: (scored, skills, how many of the scored ones need the open skills snapshot)}. skills: {player skill: its types};
    scored: the skills the score takes by default; opened: those it takes only with the open skills snapshot."""
    out = {}
    for kind, (every, one, none) in SUPPORTED.items():
        ids = [k for k, types in skills.items() if set(every) <= set(types) and (not one or set(one) & set(types)) and not set(none) & set(types)]
        need = sum(k in opened and k not in scored for k in ids)
        out[kind] = (sum(k in scored for k in ids) + need, len(ids), need)
    return out


KIND = {"ancestral_slam_interval_duration": SLAM, "support_ancestral_slam_big_hit_max_count": SLAM, DOUBLE: SLAM,
        "ancestral_call_spirit_strike_interval_ms": STRIKE, "support_ancestral_call_strike_is_ancestral_boosted": STRIKE,
        "strikes_are_ancestrally_boosted": STRIKE,
        "support_infernal_ancestors_spells_have_ancestral_boost_when_cast_interval_ms": FIRE_SPELL,
        "support_steadfast_stun_threshold_+%_final_while_channelling": "Channel", "spell_daze_on_critical_hit_dealing_physical_damage": "spell"}


KIND.update({s: SHOT for s, v in VOCAB.items() if v[0] == "spectral" or v[1][:1] == ("skill_has_spectral_arrows",)})


DERIVED = ("enemy Frozen", "enemy Poisoned", "enemy Bleeding")  # conditions `score_supported` weights by their share of time


def _ailment_claim(stat):
    """The status its reader gives a stat of the ailment models (both, for a stat that holds for damaging and elemental ailments)."""
    rule, got = dot_catalog.VOCAB.get(stat), []
    if rule is not None:
        got.append(("modeled", "") if rule.when in DERIVED and not rule.scope else dot_rules.status_of(rule))
    if stat in elemental_ailments.VOCAB and rule is None:
        partial = elemental.partial_claims().get(stat) or None
        declared = elemental.declared_claims().get(stat) or None
        got.append(("partial", partial[1]) if partial else ("modeled_declared", declared[1]) if declared else ("modeled", ""))
    return min(got, key=lambda c: dot_rules.RANK[c[0]])


def _drawbacks(stats):
    """What the supports with these stats take that no model of this score counts."""
    return sorted({DRAWBACKS[s] for s in stats if s in DRAWBACKS})


def refusal(added, stats):
    """Why every build with this support is refused, or "" (a weapon class it needs refuses only a build with another weapon)."""
    bad = _changes(added, stats)
    bad += ["not scored: " + w for w in _drawbacks(stats)]
    return ", ".join(bad)


def refusals(snapshot):
    """{support: refusal} of every support of the snapshot."""
    return {eid: refusal(i["added"], {s for lv in i["levels"].values() for s, _ in lv["stats"]}) for eid, i in snapshot["supports"].items()}
