"""Glory, Combo, Infusions and Darkness: generation, maximum, decay, spending (#375). Pure; the numbers come from `catalog.resources`.

How often each is available is what the model gives: uses per second of a skill that spends Glory (`glory_trace`), uses of the main skill
it takes to build Combo (`combo_uses`), the share of uses that consume an Infusion (`infusion_chain`), the Darkness an Ambushing attack
expends (`darkness_spent`). `evaluation.resource_score` puts the damage on them. The formulas are the client's (executable, RVAs in
docs/specs/resources.md); a statement marked "model choice" there is the engine's.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from fractions import Fraction

from . import uptime

TYPES = ("fire", "cold", "lightning")
RESOURCES = ("glory", "combo", "infusion", "darkness")
READER = "evaluation/resource_score.py (opt-in resources score)"

# ---- the stats the model reads, by what they do

DIFFICULTY = "difficulty_of_meeting_conditional_requirement_+%"  # raises the Glory and the Combo a skill needs
# events that give Glory equal to a percent of the monster's Power, and flat Glory in hundredths, both per monster
POWER_EVENTS = {"active_skill_generates_mp_%_glory_per_attack_hit": "attack_hit",
                "active_skill_generates_mp_%_glory_per_chaos_hit": "chaos_hit",
                "active_skill_generates_mp_%_glory_per_elemental_hit": "elemental_hit",
                "active_skill_generates_mp_%_glory_per_freeze": "freeze",
                "active_skill_generates_mp_%_glory_per_heavy_stun": "heavy_stun",
                "active_skill_generates_mp_%_glory_per_ignite": "ignite",
                "active_skill_generates_mp_%_glory_per_armour_break": "armour_break"}
HUNDREDTH_EVENTS = {"active_skill_hundred_times_generates_glory_per_ignite": "ignite",
                    "active_skill_hundred_times_generates_glory_per_shock": "shock"}
FLAT_EVENTS = {"gain_X_glory_when_an_enemy_is_killed": "kill", "gain_X_glory_when_hit_by_an_enemy": "hit_taken",
               "active_skill_generates_X_glory_per_boosted_skill_use": "boosted_use", "gain_X_glory_when_a_shade_is_created": "shade",
               "glory_skills_generate_X_glory_when_you_warcry": "warcry"}
# percent of an amount per second the scenario gives (Scenario.events holds the amount: Life, Ward, Darkness or Rage per second)
AMOUNT_EVENTS = {"active_skill_generates_%_of_life_spent_as_glory": "life_spent", "active_skill_generates_%_of_ward_spent_as_glory": "ward_spent",
                 "active_skill_generates_%_of_darkness_gained_as_glory": "darkness_gained",
                 "active_skill_generates_%_of_excess_rage_gained_as_glory": "excess_rage"}
PER_2S = ("skill_glory_gain_per_2_seconds",)
PER_2S_PRESENCE = "gain_X_glory_every_2_seconds_per_rare_unique_monster_in_presence"
PER_S_FLASK = "glory_skills_generate_x_glory_per_second_if_you_have_used_a_life_flask_recently"
PER_S_BANNER = "banners_gain_X_glory_per_second"
GENERATION = ("glory_generation_+%",)
GENERATION_BODY = "body_armour_grants_glory_generation_+%"
GENERATION_BANNER = "glory_generation_+%_for_banners"
UNIQUE_FINAL = "glory_generated_from_unique_monsters_+%_final"
KEEP_GLORY = "chance_to_not_consume_glory_%"
RETAIN_GLORY, RETAINED_PCT = "chance_to_retain_40%_of_glory_on_use_%", 40
DOUBLE_GLORY = "skills_maximum_glory_is_double_required_glory"
REQUIRED_GLORY, REQUIRED_FINAL = "active_skill_requires_X_glory", "support_glory_required_+%_final"
WHILE_ACTIVE = "active_skill_can_generate_glory_even_if_an_instance_of_this_skill_is_active"
EXPIRY_GLORY = "on_banner_expiry_recover_%_of_required_glory"
PEN_PER_GLORY = "damage_penetrates_x%_of_elemental_resistances_per_glory_skill_used_in_last_6_seconds"
ATTACK_PER_GLORY, ATTACK_PER_GLORY_CAP, ATTACK_PER_GLORY_S = "%_attack_damage_per_glory_consumed_for_6_seconds_up_to_100", 60, 6

REQUIRED_COMBO = ("active_skill_required_number_of_combo_stacks", "support_combo_finisher_required_number_of_combo_stacks")
MAX_COMBO = "skill_maximum_number_of_combo_stacks"
COMBO_CHANCE, COMBO_EXTRA = "additional_combo_gain_chance_%", "additional_combo_gain_on_hit"
COMBO_FALLOFF, COMBO_ANY_HIT = "combo_falloff_speed_+%", "can_gain_combo_from_any_attack_hit"
COMBO_SHARE = "share_combo_across_weapon_sets_and_weapon_types"
COMBO_INC, COMBO_INC_CAPPED, COMBO_INC_CAP = "damage_+%_per_combo_consumed", "combo_finisher_damage_+%_up_to_40%", 40
COMBO_MORE, COMBO_MORE_PER = "support_combo_finisher_damage_+%_final", "support_culmination_damage_+%_final_per_combo_stack"

# more damage of a support that only a skill paid by a resource can have (the hit model takes none of these supports)
SUPPORT_MORE = ("support_meginord_damage_+%_final", "support_zerphis_legacy_damage_+%_final")

CONSUMES = {t: f"active_skill_consumes_a_{t}_infusion" for t in TYPES}
CANNOT_CONSUME = {t: f"cannot_consume_{t}_infusions" for t in TYPES}
CANNOT_CONSUME_ANY = "cannot_consume_infusions"
MAX_INFUSION = {t: f"maximum_{t}_infusion_stacks" for t in TYPES}
MAX_INFUSION_ALL = "additional_maximum_infusion_stacks"
INFUSION_DURATION = "infusion_duration_+%"
KEEP_INFUSION, KEEP_INFUSION_ARCHON = "chance_to_not_consume_infusion_%", "chance_to_not_consume_infusion_%_if_lost_archon_in_past_6_seconds"
MORE_INFUSED = {"arc_damage_+%_final_from_infusion_consumption": "lightning", "firestorm_damage_+%_final_if_consumed_fire_infusion": "fire"}
SPELL_CONSUMED = "spell_damage_+%_if_have_consumed_infusion_recently"
COLLECTED = {"fire_damage_+%_if_fire_infusion_collected_last_8_seconds": "fire", "cold_damage_+%_cold_infusion_collected_last_8_seconds": "cold",
             "lightning_damage_+%_if_lightning_infusion_collected_last_8_seconds": "lightning"}
# more damage while an Infusion is held: {stat: (the held type or None for any, the damage types it raises or None for all)}
HELD_MORE = {"support_infusion_inhibitor_damage_+%_final_if_you_have_infusion": (None, None),
             "support_fire_inhibitor_cold_and_lightning_damage_+%_final_if_you_have_a_fire_infusion": ("fire", ("cold", "lightning")),
             "support_cold_inhibitor_fire_and_lightning_damage_+%_final_if_you_have_a_cold_infusion": ("cold", ("fire", "lightning")),
             "support_lightning_inhibitor_fire_and_cold_damage_+%_final_if_you_have_a_lightning_infusion": ("lightning", ("fire", "cold"))}
VERISIUM_EVERY = "gain_1_verisium_infusion_every_X_seconds"
VERISIUM_GRANT = "verisium_infusion_skill_number_of_verisium_infusion_to_grant"
MANA_FLASK_INFUSION = "gain_random_infusion_on_mana_flask_use_%_chance"
SIPHON = {"infusion_remnants_%_chance_to_spawn_fire_infusion_on_igniting_an_enemy": ("ignite", "fire"),
          "infusion_remnants_%_chance_to_spawn_cold_infusion_on_freezing_an_enemy": ("freeze", "cold"),
          "infusion_remnants_%_chance_to_spawn_lightning_infusion_on_shocking_an_enemy": ("shock", "lightning")}
# what multiplies the Infusions a Remnant gives
MORE_REMNANTS = "chance_%_to_create_additional_remnant"
DUPLICATE_REMNANT = "created_remnants_have_%_chance_to_duplicate_pick_up_results"
REAPPEAR_REMNANT = "remnants_you_create_reappear_X_ms_after_being_collected"
SAME_INFUSION, OTHER_INFUSION = "additional_infusion_gain_chance_%", "chance_%_for_extra_infusion_on_infused_remnant_pickup"

MAX_DARKNESS = "maximum_darkness"
DARKNESS_REGEN, DARKNESS_REGEN_CRIT = "base_darkness_regeneration_per_minute", "skill_buff_grants_base_darkness_regeneration_per_minute_if_have_crit_recently"
DARKNESS_GAINED, DARKNESS_ON_HIT = "darkness_gained_+%", "gain_X_darkness_on_hit_with_chaos_skills"
DARKNESS_ON_STEALTH = "support_enter_shadow_gain_darkness_on_entering_stealth"
DARKNESS_COUNT = ("skills_count_as_consuming_darkness_amount_+%", "skill_buff_grants_skills_count_as_consuming_darkness_amount_+%")
DARKNESS_COUNT_FINAL = "skill_count_as_consuming_darkness_amount_+%_final"
CHAOS_PER_DARKNESS, CHAOS_PER_DARKNESS_CAP, CHAOS_PER_DARKNESS_S = "chaos_damage_+%_per_darkness_spent_in_the_past_8_seconds_up_to_30%", 30, 8

GENERATORS = {**POWER_EVENTS, **HUNDREDTH_EVENTS, **FLAT_EVENTS, **AMOUNT_EVENTS}
GLORY_STATS = (DIFFICULTY, *GENERATORS, *PER_2S, PER_2S_PRESENCE, PER_S_FLASK, PER_S_BANNER, *GENERATION, GENERATION_BODY, GENERATION_BANNER,
               UNIQUE_FINAL, KEEP_GLORY, RETAIN_GLORY, DOUBLE_GLORY, REQUIRED_GLORY, REQUIRED_FINAL, WHILE_ACTIVE, EXPIRY_GLORY,
               PEN_PER_GLORY, ATTACK_PER_GLORY, *SUPPORT_MORE)
COMBO_STATS = (*REQUIRED_COMBO, MAX_COMBO, COMBO_CHANCE, COMBO_EXTRA, COMBO_FALLOFF, COMBO_ANY_HIT, COMBO_SHARE, COMBO_INC,
               COMBO_INC_CAPPED, COMBO_MORE, COMBO_MORE_PER)
INFUSION_STATS = (*CONSUMES.values(), *CANNOT_CONSUME.values(), CANNOT_CONSUME_ANY, *MAX_INFUSION.values(), MAX_INFUSION_ALL,
                  INFUSION_DURATION, KEEP_INFUSION, KEEP_INFUSION_ARCHON, *MORE_INFUSED, SPELL_CONSUMED, *COLLECTED, *HELD_MORE,
                  VERISIUM_EVERY, VERISIUM_GRANT, MANA_FLASK_INFUSION, *SIPHON, MORE_REMNANTS, DUPLICATE_REMNANT, REAPPEAR_REMNANT,
                  SAME_INFUSION, OTHER_INFUSION)
DARKNESS_STATS = (MAX_DARKNESS, DARKNESS_REGEN, DARKNESS_REGEN_CRIT, DARKNESS_GAINED, DARKNESS_ON_HIT, DARKNESS_ON_STEALTH,
                  *DARKNESS_COUNT, DARKNESS_COUNT_FINAL, CHAOS_PER_DARKNESS)
VOCAB = {**dict.fromkeys(GLORY_STATS, "glory"), **dict.fromkeys(COMBO_STATS, "combo"), **dict.fromkeys(INFUSION_STATS, "infusion"),
         **dict.fromkeys(DARKNESS_STATS, "darkness")}


@dataclass(frozen=True)
class Use:
    """A skill beside the build's own: a client effect id, its gem level, its supports ((effect id, level), ...) and the stat set part.
    use_s: seconds one use takes when the hit model has no time for it (a banner); None reads the client's use time."""

    skill: str
    level: int
    supports: tuple = ()
    part: int = 1
    use_s: float | None = None


@dataclass(frozen=True)
class Source:
    """A skill that gives Infusions. infusion: its type ("verisium" too). uses_per_s: None uses it as often as the client's cooldown (or,
    with none, its duration) allows. supports: ((effect id, level), ...) on it."""

    skill: str
    level: int
    infusion: str
    uses_per_s: float | None = None
    supports: tuple = ()


@dataclass(frozen=True)
class Scenario:
    """What the build and the client do not state. Every value given here is reported as declared.

    resource: "glory", "combo", "infusion" or "darkness". spender: the skill the resource pays for (glory, combo). supports: supports on
    the build's own skill that the hit model does not take. rarity: the target's (Monster Power). monsters: how many monsters each use of
    the main skill hits. events: {name: per second} for what no model derives (kill, hit_taken, warcry, ...; an amount per second for
    life_spent, ward_spent, excess_rage, darkness_gained), which replace a derived rate of the same name. stats: extra (source, stat,
    value) rows. persistent: ((effect id, level), ...) persistent skills whose resource stats hold (Grim Bargain).
    glory: rares_in_presence. combo: stacks spent per use (None: the best count), other_weapon_set: the spender is bound to the other set.
    infusion: sources (`Source` values), pickup: share of the Remnants collected, lost_archon_uptime: share of time within 6 seconds of
    losing an Archon. darkness: ambush_share: share of the uses that are Ambushing attacks."""

    resource: str
    spender: Use | None = None
    supports: tuple = ()
    rarity: str = "Unique"
    monsters: int = 1
    events: dict = field(default_factory=dict)
    stats: tuple = ()
    persistent: tuple = ()
    enemy_level: int | None = None
    rares_in_presence: int = 0
    stacks: int | None = None
    other_weapon_set: bool = False
    sources: tuple = ()
    pickup: float = 1.0
    lost_archon_uptime: float = 0.0
    ambush_share: float = 1.0


def _number(name, x, low=0.0, high=float("inf")):
    if isinstance(x, bool) or not isinstance(x, (int, float, Fraction)) or not low <= x <= high or x == float("inf"):
        raise ValueError(f"{name}: expected a number from {low:g} to {high:g}")


def check(scenario):
    """Refuse a scenario that names nothing the model can use."""
    if not isinstance(scenario, Scenario):
        raise TypeError("expected a combat.resources.Scenario")
    if scenario.resource not in RESOURCES:
        raise ValueError(f"resource: one of {', '.join(RESOURCES)}")
    if scenario.resource in ("glory", "combo") and not isinstance(scenario.spender, Use):
        raise ValueError(f"{scenario.resource}: name the skill that spends it (spender)")
    if scenario.rarity not in ("Normal", "Magic", "Rare", "Unique"):
        raise ValueError("rarity: Normal, Magic, Rare or Unique")
    if type(scenario.monsters) is not int or scenario.monsters < 1:
        raise ValueError("monsters: expected an integer from 1")
    for name, v in scenario.events.items():
        _number(f"events[{name!r}]", v)
    if type(scenario.rares_in_presence) is not int or scenario.rares_in_presence < 0:
        raise ValueError("rares_in_presence: expected an integer from 0")
    for name in ("pickup", "lost_archon_uptime", "ambush_share"):
        _number(name, getattr(scenario, name), 0.0, 1.0)
    if scenario.stacks is not None and (type(scenario.stacks) is not int or scenario.stacks < 1):
        raise ValueError("stacks: expected an integer from 1")


def half_away(x):
    """Round half away from zero, as the client rounds these amounts."""
    x = Fraction(x)
    return int(x + Fraction(1, 2)) if x >= 0 else -int(-x + Fraction(1, 2))


def _pct(total):
    return Fraction(max(100 + total, 0), 100)


# ---------------------------------------------------------------- Glory

def glory_required(base, difficulty=0, final=()):
    """The Glory one use needs: truncated after the difficulty and the supports' final percents."""
    x = Fraction(base) * _pct(difficulty)
    for f in final:
        x *= _pct(f)
    return int(x)


def glory_gain(hundredths, generation):
    """Glory of one event: hundredths x (100 + generation) / 100, rounded to a hundredth."""
    return Fraction(half_away(Fraction(hundredths) * _pct(generation)), 100)


def gated_interval(trial_s, p, gate_s):
    """Mean seconds between counted events when a trial every `trial_s` seconds succeeds with chance p and an event within `gate_s` of the
    last counted one does not count: the first trial that is late enough, then a wait for a success. None: no event ever."""
    trial_s, p, gate_s = Fraction(trial_s), Fraction(p), Fraction(gate_s)
    if p <= 0:
        return None
    first = max(1, math.ceil(gate_s / trial_s))
    return trial_s * (first - 1 + 1 / min(p, Fraction(1)))


@dataclass(frozen=True)
class Income:
    """One source of Glory: `amount` every `every_s` seconds. clock: "main" only runs while the main skill is used, "wall" always."""

    name: str
    amount: Fraction
    every_s: Fraction
    clock: str = "main"
    basis: str = ""


def glory_trace(required, incomes, use_s, *, idle_after_s, idle_loss_per_s, maximum=None, kept=Fraction(0), active_s=Fraction(0),
                gain_while_active=False, cooldown_s=Fraction(0), expiry_refund=Fraction(0), horizon_s=1200):
    """Follow one skill's Glory through its sources and uses. Every source is regular at its mean interval, the skill is used as soon as
    it can be, and the main skill waits for the use time. kept: the Glory a use leaves, as a share of what it costs (the mean over the
    keep and retain chances). expiry_refund: Glory given back when the use's effect ends. Returns a dict with uses per second."""
    maximum = required if maximum is None else maximum
    if required <= 0:
        raise ValueError("the skill needs no Glory")
    incomes = [i for i in incomes if i.amount > 0]
    use_s, active_s, cooldown_s = Fraction(use_s), Fraction(active_s), Fraction(cooldown_s)
    horizon = Fraction(horizon_s)
    t = main = Fraction(0)  # `main` is the time spent on the main skill
    due = [i.every_s for i in incomes]  # on each source's own clock
    glory = last = Fraction(0)
    blocked = refund_at = None  # end of the running instance; when its refund comes
    ready = Fraction(0)
    uses, wasted = [], Fraction(0)

    def pass_time(now, to, held):
        """Glory after the idle loss between two moments."""
        start = max(now, last + idle_after_s)
        return max(Fraction(0), held - max(Fraction(0), to - start) * idle_loss_per_s)

    while t < horizon and (incomes or glory >= required):
        if glory >= required and t >= ready:
            uses.append(t)
            glory -= required * (1 - kept)
            end = t + use_s
            # wall sources go on during the use; an active instance of the skill blocks them unless the skill is a banner
            for n, i in enumerate(incomes):
                while i.clock == "wall" and due[n] <= end:
                    if gain_while_active:
                        got = min(i.amount, maximum - glory)
                        wasted += i.amount - got
                        glory, last = glory + got, due[n]
                    due[n] += i.every_s
            t = end
            if active_s:
                blocked = refund_at = t + active_s
            ready = max(ready, uses[-1] + max(cooldown_s, use_s))
            continue
        times = [due[n] if i.clock == "wall" else t + due[n] - main for n, i in enumerate(incomes)]
        if refund_at is not None and expiry_refund:
            times.append(refund_at)
        if glory >= required:
            times.append(ready)
        if not times:
            break
        now = min(times)
        glory = pass_time(t, now, glory)
        main, t = main + now - t, now
        if refund_at is not None and refund_at <= now:
            if expiry_refund:
                glory, last = min(maximum, glory + expiry_refund), now
            refund_at = None
        for n, i in enumerate(incomes):
            if (due[n] if i.clock == "wall" else due[n] - main + t) <= now:
                due[n] += i.every_s
                if gain_while_active or blocked is None or now >= blocked:
                    got = min(i.amount, maximum - glory)
                    wasted += i.amount - got
                    glory, last = glory + got, now
    if len(uses) >= 2:
        rate = Fraction(len(uses) - 1) / (uses[-1] - uses[0])
    else:
        rate = Fraction(0)  # the Glory is not reached again within the horizon
    return {"uses_per_s": rate, "uses": len(uses), "first_use_s": uses[0] if uses else None, "horizon_s": horizon, "wasted": wasted}


# ---------------------------------------------------------------- Combo

def combo_delay_ms(base_ms, falloff=0, duration_inc=0):
    """Milliseconds without a gain until the Combo is lost."""
    return half_away(Fraction(base_ms) * _pct(duration_inc - falloff))


def combo_gain(chance, extra):
    """{Combo of one gain: probability}: 1, plus `extra`, plus 1 more with `chance` percent."""
    p = Fraction(min(max(chance, 0), 100), 100)
    return {n: q for n, q in ((1 + extra, 1 - p), (2 + extra, p)) if q}


def combo_uses(stacks, p, gain, use_s, delay_s):
    """Mean uses of the main skill until `stacks` Combo are held, from none. Each use lands with chance p; when no use lands for longer
    than `delay_s` the Combo is lost. None: never (a use takes longer than the delay)."""
    p = Fraction(p)
    if p <= 0:
        return None
    tries = int(Fraction(delay_s) / Fraction(use_s))  # uses that can still land in time after a gain
    reach = 1 - (1 - p) ** tries
    wait = reach / p  # mean uses until the next gain or the loss
    # E[s] = a[s] + b[s] * E[0]
    a, b = [Fraction(0)] * (stacks + 1), [Fraction(0)] * (stacks + 1)
    for s in range(stacks - 1, 0, -1):
        a[s] = wait + reach * sum(q * a[min(stacks, s + n)] for n, q in gain.items())
        b[s] = 1 - reach + reach * sum(q * b[min(stacks, s + n)] for n, q in gain.items())
    first = 1 / p + sum(q * a[min(stacks, n)] for n, q in gain.items())
    back = sum(q * b[min(stacks, n)] for n, q in gain.items())
    return None if back >= 1 else first / (1 - back)


# ---------------------------------------------------------------- Infusions

def infusion_maximum(base, extra, extra_all):
    return max(0, base + extra + extra_all)


def _pairs(stream, mean, count):
    """Generator pairs of `mean` gains of `count` per event of a stream: whole ones, and one more with the chance that is left."""
    whole, rest = divmod(Fraction(mean).limit_denominator(10 ** 6), 1)
    return [(stream, 1.0, count)] * int(whole) + ([(stream, float(rest), count)] if rest else [])


def _solve(rows):
    """The stationary distribution of a Markov chain (Gaussian elimination with pivoting)."""
    n = len(rows)
    a = [[rows[i][j] - (1.0 if i == j else 0.0) for i in range(n)] + [0.0] for j in range(n)]
    a[-1] = [1.0] * (n + 1)
    for c in range(n):
        piv = max(range(c, n), key=lambda q: abs(a[q][c]))
        if abs(a[piv][c]) < 1e-14:
            raise ValueError("the Infusion chain has no unique stationary distribution")
        a[c], a[piv] = a[piv], a[c]
        a[c] = [x / a[c][c] for x in a[c]]
        for q in range(n):
            if q != c and a[q][c]:
                f = a[q][c]
                a[q] = [x - f * y for x, y in zip(a[q], a[c])]
    return [min(1.0, max(0.0, a[i][n])) for i in range(n)]


def infusion_chain(maximum, verisium_maximum, own, verisium, use_s, duration_s, keep):
    """How often a use finds an Infusion of its type to consume. own, verisium: generator pairs (`combat.uptime` streams). A use takes one
    of its own type if there is one, else a Verisium one, and with chance `keep` does not remove it. Then the use time passes: each
    Infusion ages (it lasts duration_s) and the sources add theirs, up to the maximum. A dict: share (uses that consume), held (uses that
    find one of its own type)."""
    use_s = float(use_s)
    survive = max(0.0, 1.0 - use_s / float(duration_s))
    thin = min(1.0, float(duration_s) / use_s)
    gains = []
    for pairs, cap in ((own, maximum), (verisium, verisium_maximum)):
        pmf = uptime.events_pmf(pairs, 1, use_s, cap) if pairs else [1.0] + [0.0] * cap
        aged = [0.0] * (cap + 1)
        for g, x in enumerate(pmf):
            for r, y in enumerate(uptime._binomial(g, thin)):
                aged[r] += x * y
        gains.append(aged)

    def after(count, cap, which):
        stay = uptime._binomial(count, survive) + [0.0] * (cap - count)
        return uptime._convolve_capped(stay, gains[which], cap)

    m, v = maximum, verisium_maximum
    index = [(k, w) for k in range(m + 1) for w in range(v + 1)]
    rows = []
    for k, w in index:
        nxt = (k - 1, w) if k else (k, w - 1) if w else (k, w)
        row = [0.0] * len(index)
        for (a, b), p in (((k, w), keep if (k or w) else 1.0), (nxt, 1.0 - keep if (k or w) else 0.0)):
            if p:
                for x, px in enumerate(after(a, m, 0)):
                    for y, py in enumerate(after(b, v, 1)):
                        row[x * (v + 1) + y] += p * px * py
        rows.append(row)
    pi = _solve(rows)
    return {"share": 1.0 - pi[0], "held": sum(p for (k, _), p in zip(index, pi) if k),
            "mean": sum(p * k for (k, _), p in zip(index, pi)), "mean_verisium": sum(p * w for (_, w), p in zip(index, pi))}


# ---------------------------------------------------------------- Darkness

def darkness_income(regen_per_minute, gains_per_s, gained_inc):
    """Darkness per second: the regeneration and the gains. The increase applies to the gains and the regeneration alike (model choice)."""
    return (Fraction(regen_per_minute) / 60 + Fraction(gains_per_s)) * _pct(gained_inc)


def darkness_spent(income, interval_s, maximum):
    """What an Ambushing attack expends when one is made every `interval_s` seconds."""
    return min(Fraction(maximum), Fraction(income) * Fraction(interval_s))


def darkness_more(expended, per_darkness, count_inc=0, count_final=()):
    """Percent more damage of an attack that expends that Darkness."""
    x = Fraction(expended) * _pct(count_inc)
    for f in count_final:
        x *= _pct(f)
    return max(0, x) * per_darkness


# ---------------------------------------------------------------- coverage

_DECLARED = "read as a number, at a rate the scenario declares: {}"
_BANNER = "read for a Banner that spends Glory only"
_TIME_ONLY = "the score takes the time of its uses, not what the skill does"
_CONSUMES_ONLY = "the consumption is scored for the bonuses that ask for it, not what the Infusion does to this skill"
_REMNANTS = "read for the Remnants that give Infusions only (Life, Mana and Ward Remnants are not modelled here)"
_PARTIAL = {
    **{s: _DECLARED.format(e.replace("_", " ")) for s, e in {**FLAT_EVENTS, **AMOUNT_EVENTS}.items() if e != "hit_taken"},
    "active_skill_generates_mp_%_glory_per_armour_break": _DECLARED.format("armour break"),
    PER_2S_PRESENCE: _DECLARED.format("rare and unique monsters in your Presence"), PER_S_FLASK: _DECLARED.format("Life Flask uses"),
    PER_S_BANNER: _BANNER, GENERATION_BANNER: _BANNER, EXPIRY_GLORY: _BANNER, WHILE_ACTIVE: _BANNER,
    COMBO_ANY_HIT: "a flag: it lets an attack that is not a Strike build Combo and holds no number",
    COMBO_SHARE: "a flag: it only matters for a spender the scenario puts in the other weapon set",
    KEEP_INFUSION_ARCHON: _DECLARED.format("share of time after losing an Archon"),
    MANA_FLASK_INFUSION: _DECLARED.format("Mana Flask uses"),
    MORE_REMNANTS: _REMNANTS, DUPLICATE_REMNANT: _REMNANTS, REAPPEAR_REMNANT: _REMNANTS,
    DARKNESS_COUNT_FINAL: "read, but not the Darkness cost of the support that has it",
    DARKNESS_ON_STEALTH: _DECLARED.format("times you enter Stealth"),
}
# Skills the scorer was run with on the client (scripts/check_resources.py). Any other skill holding these stats stays open.
# The skill's own damage, or what its buff does to the main skill's, is in the score:
SPENDERS = ("HammerOfTheGodsPlayer", "RainOfSteelPlayer", "SandblastPlayer", "TempestBellPlayer", "WarBannerPlayer")
# Scored, but the hit model reads nothing the skill does: the score holds only the time its uses take
TIME_ONLY = ("AncestralCryPlayer", "ApocalypsePlayer", "ArchonOfChayulaPlayer", "DefianceBannerPlayer", "DreadBannerPlayer", "EclipsePlayer",
             "ShockAndAwePlayer", "WalkingCalamityPlayer")
CONSUMERS = ("ArcPlayer", "FirestormPlayer", "LightningTendrilsPlayer")
# Consumption is scored for the bonuses that ask for it, not what the Infusion does to the skill itself
CONSUMES_ONLY = ("ArohonguiBloodMoonPlayer", "CandlemakersIncineratePlayer", "FireballPlayer", "FlameWallPlayer", "IceNovaPlayer",
                 "ShardOfWinterPlayer")
SOURCES = {"SiphonElementsPlayer": tuple(SIPHON), "PoweredByVerisiumPlayer": (VERISIUM_GRANT,)}
UNREACHED_SUPPORTS = ("SupportConcealPlayer",)  # supports a skill that grants Stealth: a scenario has no place for one
PERSISTENT = {"GrimBargainPlayer": (DARKNESS_REGEN_CRIT, DARKNESS_COUNT[1])}


def claims():
    """{stat id: reader} of the mod, passive and support stats a scoring path reads as a number that changes the dps."""
    return {s: READER for s in VOCAB if s not in _PARTIAL}


def partial_claims():
    """{stat id: (reader, reason)}: read, but not for every build that has the stat."""
    return {s: (READER, why) for s, why in _PARTIAL.items()}


def skill_claims():
    """{effect id: {stat id: (status, reader, reason)}} of the skills whose own resource stats the score was run with."""
    spend = {REQUIRED_GLORY, REQUIRED_COMBO[0], UNIQUE_FINAL, WHILE_ACTIVE, *POWER_EVENTS, *HUNDREDTH_EVENTS, *AMOUNT_EVENTS}
    out = {}
    for skills, stats, why in ((SPENDERS, spend, ""), (TIME_ONLY, spend, _TIME_ONLY), (CONSUMERS, {*CONSUMES.values(), *MORE_INFUSED}, ""),
                               (CONSUMES_ONLY, CONSUMES.values(), _CONSUMES_ONLY)):
        for skill in skills:
            out.setdefault(skill, {}).update(dict.fromkeys(stats, why))
    for t in ("cold", "lightning"):  # the more damage of Firestorm asks for a Fire Infusion, the other two swap its stat set
        out["FirestormPlayer"][CONSUMES[t]] = _CONSUMES_ONLY
    for table in (SOURCES, PERSISTENT):
        for skill, stats in table.items():
            out.setdefault(skill, {}).update(dict.fromkeys(stats, ""))
    return {skill: {s: ("partial", READER, why or _PARTIAL[s]) if why or s in _PARTIAL else ("modeled", READER, "")
                    for s, why in stats.items()} for skill, stats in out.items()}
