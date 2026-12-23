"""One-off rules of ascendancy notables and keystones that change how another model works (#381, opt-in).

`ClientScorer` with a `catalog.ascendancy_rules/1` snapshot builds one `Plan` per scored build from the client stats of its nodes, items
and jewels. The plan feeds the existing models and holds no damage or survival model of its own:

* hit: extra rows, an added base critical chance and more multipliers of the hit request (`Plan.rows`, `Plan.run`);
* defence totals: the hooks `combat.defences.defences(asc=)` calls (`Plan.slot`, `Plan.base_life`, `Plan.per_life`, `Plan.resistances`);
* mitigation: the #381 fields of `incoming.MitigatedDefences`, and changes to the enemy hit (`Plan.pools`, `Plan.enemy_hit`);
* pools and time to death: a `PoolOrder` that `incoming.survival` applies (damage from Mana, bypass, damage taken later).

Every stat the plan used is in `Plan.consumed`; a stat whose rule does not hold (body armour grants without a Normal body armour) stays
unread. Rules, sources and model choices: docs/specs/ascendancy-rules.md.
"""
from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass, replace
from fractions import Fraction

from . import client_rules, incoming, modifiers

SUFFIX = "+ascendancy"
READER = "ascendancy rules (opt-in, ClientScorer.ascendancy)"
MARK = "ascendancy:"  # source prefix of the rows a plan adds; they are not coverage units

ELEMENTS = ("fire", "cold", "lightning")
TITLE = {"fire": "Fire", "cold": "Cold", "lightning": "Lightning", "chaos": "Chaos", "physical": "Physical"}
COLOURS = ("red", "green", "blue")

# "Body Armour grants X": the row of the ordinary stat X, applied while a Normal body armour is worn.
GRANT_ROWS = {
    "body_armour_grants_x_base_fire_damage_resistance_%": ("FireResist", "BASE"),
    "body_armour_grants_x_strength_+%": ("Str", "INC"),
    "body_armour_grants_x_maximum_life_+%": ("Life", "INC"),
}
GRANT_CRIT = "body_armour_grants_x_base_self_critical_strike_multiplier_-%"
GRANT_AS_FIRE = "body_armour_grants_x_physical_damage_taken_%_as_fire"
GRANT_ELEMENTAL = "body_armour_grants_armour_%_applies_to_fire_cold_lightning_damage"
GRANT_CHAOS = "body_armour_grants_base_armour_applies_to_chaos_damage"
GRANTS = (*GRANT_ROWS, GRANT_CRIT, GRANT_AS_FIRE, GRANT_ELEMENTAL, GRANT_CHAOS)
NORMAL_ONLY = "cannot_use_non_normal_body_armour"

ROWS = {"base_physical_damage_reduction_rating_no_display": ("Armour", "BASE")}
TAKEN_AS = {f"{a}_hit_and_dot_damage_%_taken_as_{b}": (a, b) for a, b in
            [("physical", t) for t in ("fire", "cold", "lightning", "chaos")] + [("cold", "fire"), ("lightning", "fire")]}
RESERVED_LIFE = "life_reserved_by_stat_only_for_midnight_bargain_and_infernalist_%"
PER_LIFE = {"ascendancy_beidats_hand_energy_shield_+_per_X_maximum_life": "EnergyShield",
            "ascendancy_beidats_gaze_mana_+_per_X_maximum_life": "Mana"}
BODY_ES_LIFE = "gain_%_life_from_body_es"
DOUBLE_CHAOS = "chaos_damage_resistance_is_doubled"
FIRE_SHARE = "modifiers_to_fire_resistance_also_apply_to_cold_lightning_resistance_at_%_value"
FIRE_MAX = "modifiers_to_maximum_fire_resistance_apply_to_maximum_cold_and_lightning_resistance"
PER_AUGMENT = "resist_all_elements_%_per_socketed_non_idol_augment"
BODY_ARMOUR = "ascendancy_titan_damage_reduction_rating_from_body_armour_+%_final"
EVASION_DOUBLED = "double_evasion_rating_from_gloves_helmets_boots"
EVASION_HALVED = "halve_evasion_rating_from_body"
MAX_PER_SUPPORT = {f"maximum_{e}_resistance_+1_per_X_corresponding_support": (e, c)
                   for e, c in (("fire", "red"), ("lightning", "green"), ("cold", "blue"))}
SMALL = "small_passives_effect_+%"
JEWELLERY = "equipped_jewellery_effect_of_bonuses_+%"
FOCUS = "focus_mod_effect_+%"
PHYLACTERY = "phylactery_jewel_socket_effect_+%"
PHYLACTERY_OWN = frozenset({"phylactery_can_only_contain_non_unique_jewel", "lich_mana_cost_+%_final_if_you_have_no_energy_shield"})  # of its passive
SCALERS = (SMALL, JEWELLERY, FOCUS, PHYLACTERY)

ELEMENTAL_EVASION = "elemental_damage_reduction_%_from_evasion_rating"
PHYSICAL_EVASION = "evasion_rating_also_reduces_physical_damage"
SHIELD_ARMOUR = "current_energy_shield_%_as_physical_damage_reduction"
DOUBLE_ARMOUR = "double_armour_effect"
CAP_PHYSICAL = "maximum_physical_damage_reduction_is_50%"
FALLOFF = "enemy_hits_against_you_have_distance_based_accuracy_falloff"
UNLUCKY_DAMAGE = "damage_taken_from_hits_is_unlucky"
UNLUCKY_CRIT = "critical_chance_vs_self_is_unlucky"
JADE, JADE_MAX, JADE_TIME = "additional_physical_damage_reduction_%_per_jade", "max_jade_stacks", "buildup_jade_every_x_ms"
ADAPT = "ascendancy_druid_shaman_elemental_damage_taken_+%_final_per_matching_adaptation"
ADAPT_GAIN, ADAPT_MAX = "gain_X_adaptation_matching_type_when_hit_by_elemental_damage", "base_max_adaptations"
ADAPT_TIME, ADAPT_DOUBLE = "adaptation_duration_ms", "double_adaptation_effect"
ELEMENTAL_TAKEN = "ascendancy_shaman_reactive_growth_elemental_damage_taken_+%_final"
MANA_FIRST, MANA_FIRST_ELEMENTAL = "base_damage_removed_from_mana_before_life_%", "elemental_damage_removed_from_mana_before_life_%"
MANA_WHILE_HIGHER = "hit_damage_remove_from_mana_before_life_while_mana_higher_than_life"
BYPASS, ETERNAL = "base_all_damage_bypass_energy_shield_%", "your_life_cannot_change_while_you_have_energy_shield"
LATER_LESS, LATER = "chronomancer_damage_taken_+%_final", "chronomancer_take_%_of_hit_damage_4_seconds_after_being_hit"
SPREAD = "lose_%_of_life_loss_over_4_seconds_instead"
# A rule left unread when its node also has a stat no model reads: one side of a node is not scored alone.
SIDED = {BYPASS: "regenerate_mana_equal_to_x%_of_life_per_minute"}
LATER_S = 4  # the seconds in the names and the wording of LATER and SPREAD
NO_CRIT_RED = "no_self_critical_strike_multiplier_if_red_support_count_highest"

RED_DAMAGE = "skills_gain_damage_+%_per_sockted_or_adjacent_red_support_gem"
GREEN_SPEED = "skills_gain_skill_speed_+%_per_sockted_or_adjacent_green_support_gem"
BLUE_CRIT = "skills_gain_critical_strike_chance_+%_per_sockted_or_adjacent_blue_support_gem"
PER_LINKED = {RED_DAMAGE: ("red", "Damage"), GREEN_SPEED: ("green", "Speed"), BLUE_CRIT: ("blue", "CritChance")}
WEAPON_ACCURACY = "real_weapon_attack_added_physical_damage_%_of_weapon_item_accuracy"
EXCESS_CRIT = "gain_additional_crit_chance_from_%_chance_to_hit_over_100"
SPELL_CRIT = "base_spell_critical_strike_chance_override_permyriad"
INEVITABLE = "oracle_hits_eventually_crit_with_critical_strike_multiplier_+%_final_per_failed_roll"
LUCKY_PHYSICAL = "physical_damage_is_lucky"
TAILWIND = "gain_tailwind_stack_on_skill_use"
ARCANE_SURGE = "base_should_have_arcane_surge_from_stat"
FOCUS_MORE, FOCUS_LIFE = "witchhunter_up_to_damage_+%_final_against_targets_with_missing_focus", "%_maximum_life_as_focus"
HITS_TO_KILL, JADE_COUNT = "Hits to Kill", "Jade"  # `Build.counts`
FOCUS_DRAIN = "drain_focus_%_of_damage_dealt_on_hit"
PAIN, WILDSURGE = "keystone_pain_attunement", "keystone_wildsurge_incantation"

MODELED = (*GRANTS, *ROWS, *TAKEN_AS, RESERVED_LIFE, "ascendancy_beidats_hand_energy_shield_+_per_X_maximum_life", BODY_ES_LIFE,
           DOUBLE_CHAOS, FIRE_SHARE, FIRE_MAX, PER_AUGMENT, BODY_ARMOUR, EVASION_DOUBLED, EVASION_HALVED, SMALL, JEWELLERY, FOCUS, PHYLACTERY,
           ELEMENTAL_EVASION, PHYSICAL_EVASION, SHIELD_ARMOUR, DOUBLE_ARMOUR, CAP_PHYSICAL, UNLUCKY_DAMAGE, UNLUCKY_CRIT,
           MANA_FIRST, MANA_FIRST_ELEMENTAL, MANA_WHILE_HIGHER, LATER, *PER_LINKED, WEAPON_ACCURACY, EXCESS_CRIT, SPELL_CRIT, INEVITABLE,
           LUCKY_PHYSICAL)
DECLARED = {**{s: "the socketed support gems of the other skills are declared (Build.counts '<Colour> Support Gem Socketed')"
               for s in (*MAX_PER_SUPPORT, NO_CRIT_RED)},
            FALLOFF: "the distance to the enemy is declared (Build.distance)",
            **{s: "the hits that kill the enemy are declared (Build.counts 'Hits to Kill'); without them the stat is not read"
               for s in (FOCUS_MORE, FOCUS_LIFE, FOCUS_DRAIN)},
            **{s: "the stacks are declared (Build.counts 'Jade'); without them the maximum is taken and shown in the score" for s in (JADE, JADE_MAX)},
            PAIN: "its more damage needs the Low Life condition declared; the enemy's critical damage bonus is always read"}
PARTIAL = {
    **{s: "read for hits; the damage over time it also names is not read with them"
       for s in (ADAPT, ADAPT_MAX, ADAPT_TIME, ADAPT_DOUBLE, ELEMENTAL_TAKEN, BYPASS, ETERNAL, LATER_LESS, SPREAD)},
    "ascendancy_beidats_gaze_mana_+_per_X_maximum_life": "Mana is in the score only when damage is taken from Mana or with the opt-in mana model",
    NORMAL_ONLY: "a legality check: a build with another body armour is refused, no number uses it",
    ADAPT_GAIN: "only turns the adaptation rule on",
    JADE_TIME: "Jade is taken at its maximum, the time to build it up is not in the score",
    TAILWIND: "skill speed and Evasion are read; movement speed and prevented deflected damage are not",
    ARCANE_SURGE: "the cast speed is read; the Mana regeneration is not",
    WILDSURGE: "read only for the damage of Storm and Plant spells; their duration and cost are not read",
}
GATE = "ascendancy_shaman_gain_additional_socketable_mods"  # not read by a plan: `modifiers.collect` reads it with a socketables snapshot
GATE_READER = "Bonded lines of socketed augments (opt-in, combat.modifiers.collect)"
VOCAB = tuple(dict.fromkeys((*MODELED, *DECLARED, *PARTIAL)))


def claims():
    """{stat id: reader} of the stats that change a score: those a plan reads."""
    return {s: READER for s in MODELED}


def declared_claims():
    """{stat id: (reader, reason)}: read with an input the caller declares."""
    return {s: (READER, why) for s, why in DECLARED.items()}


def partial_claims():
    return {**{s: (READER, why) for s, why in PARTIAL.items()}, GATE: (GATE_READER, "needs the opt-in socketables")}


RULED = ("armour_factor", "physical_rating", "elemental_rating", "armour_chaos", "physical_cap", "order")  # fields of `MitigatedDefences`


def _ruled(pools, **fields):
    held = {f.name: getattr(pools, f.name) for f in dataclasses.fields(pools)}
    return incoming.MitigatedDefences(**{**held, **fields})


def unit_claim(status, reader, reason, mod_id="", stats=()):
    """The claim of one coverage unit: a stat this module reads, on the mod `mod_id` or on a node with all its `stats`."""
    if reader != READER or status == "missing":
        return status, reader, reason
    if mod_id.startswith("soulcore:"):
        return "partial", reader, "on an augment it also needs the opt-in socketables"
    if mod_id.startswith(REFUSED_MODS):
        return "missing", "", "a Conqueror jewel mod: the scorer refuses the jewel"
    if any(mine in stats and other in stats for mine, other in SIDED.items()):
        return "missing", "", "its node also has a stat no model reads: one side is not scored alone"
    return status, reader, reason


def row(stat, name, kind, value):
    return {"source": MARK + stat, "stat": stat, "name": name, "kind": kind, "value": value, "damage_types": None, "tags_required": [],
            "keywords_required": [], "requires": ()}


def excess(value, percent):
    """What `percent` increased effect adds to a stat value: trunc(value x (100 + percent) / 100) - value."""
    return math.trunc(Fraction(value) * (100 + percent) / 100) - value


def tailwind_stacks(uses_per_s, hits_per_s, maximum):
    """Mean whole stacks over time: one stack per skill use, all lost at every enemy hit, `maximum` at most."""
    if hits_per_s <= 0:
        return maximum
    span = 1 / hits_per_s
    step = 1 / uses_per_s
    total = sum(max(span - n * step, 0) for n in range(1, maximum + 1))  # stack n is there from its use to the hit
    return total / span


def concentration_factor(more, life_share, drain=100, hits=1):
    """Mean damage multiplier of the `hits` equal hits that kill a target. A hit's multiplier grows with the Concentration the hits before it
    removed, from 1 to 1 + more / 100. Concentration is `life_share` percent of maximum life, removed at `drain` percent of the damage dealt."""
    m, c = max(more, 0) / 100, life_share / max(drain, 1)

    def dealt(base):
        total = 0.0
        for _ in range(hits):
            total += base * (1 + m * (min(total / c, 1) if c > 0 else 1))
        return total
    low, high = 1 / (hits * (1 + m)), 1 / hits  # the share of the target's life one hit deals without the rule
    for _ in range(60):
        mid = (low + high) / 2
        low, high = (mid, high) if dealt(mid) < 1 else (low, mid)
    return 1 / (hits * high)


def inevitable(chance, multiplier, less):
    """(critical chance in percent, mean critical multiplier) of a hit that rolls again until it crits, with `less` percent less bonus per
    failed roll: mean bonus = bonus x sum p (1 - p)^k q^k = bonus x p / (1 - (1 - p) q), q = 1 - less / 100. A hit that cannot crit stays so."""
    if not chance:
        return chance, multiplier
    p, q = Fraction(chance) / 100, 1 - Fraction(less, 100)
    return Fraction(100), 1 + (multiplier - 1) * p / (1 - (1 - p) * q)


def later(time, share, seconds, spread):
    """Time to death when `share` of every hit's damage is taken `seconds` later (spread: evenly over those seconds instead), from
    `time`, the time to death without it. Damage is taken as a constant rate."""
    if not share or time in (0, math.inf):
        return time
    if spread:
        # within the seconds: (1 - a) t + a t^2 / (2 s) = time; after them the delay is s / 2 on average
        a = share / (2 * seconds)
        early = share and (-(1 - share) + math.sqrt((1 - share) ** 2 + 4 * a * time)) / (2 * a)
        return early if early <= seconds else time + share * seconds / 2
    early = time / (1 - share) if share < 1 else math.inf
    return early if early <= seconds else time + share * seconds


@dataclass(frozen=True)
class PoolOrder:
    """Which pool a hit takes from and when, for the hits-to-die count of `incoming.survival`. A timeline of flasks, leech or recovery runs on
    the real pools and is aligned with that count (`combat.window`); the one of damage over time reads the stats itself, without this."""

    mana: int = 0
    mana_first: int = 0             # percent of the damage to Life taken from Mana first
    mana_first_elemental: int = 0   # the same for elemental damage, `mana_first` included
    mana_while_higher: bool = False
    bypass: int = 0                 # percent that goes around Energy Shield
    eternal: bool = False           # Life cannot change while there is Energy Shield
    now: float = 1                  # factor on the damage taken at once
    after: float = 0                # share of the hit taken LATER_S later
    spread: float = 0               # share of the Life loss taken evenly over LATER_S

    def counted(self, pools, hit, rules):
        """The pools an unchanged order would need to last as long."""
        inc = incoming.taken_per_hit(pools, hit, rules=rules)
        dealt = {k: v * inc.damage_chance / 100 for k, v in inc.taken.items()}
        total = sum(dealt.values())
        life, shield = pools.life, pools.energy_shield
        if not total:
            return pools
        share = self.bypass / 100
        eternal = self.eternal and shield > 0
        own = dict(incoming._opt(pools, "bypass", ()))
        if own:
            # `client_pools.bypass` (#388) read the stats per damage type and `incoming.survival` applies them to each hit. Only with a Life
            # that cannot change does the order apply them instead: the share of what Energy Shield would pay.
            cost = {k: v * (incoming.CHAOS_ES_MULTIPLIER if k == "chaos" else 1) for k, v in dealt.items()}
            share = sum(v * own.get(k, 0) for k, v in cost.items()) / sum(cost.values()) / 100 if eternal else 0
            if eternal:
                pools = replace(pools, bypass=())
        if share and shield > 0:
            if eternal:
                shield = shield / (1 - share) if share < 1 else shield  # what bypasses finds a Life that cannot change
            else:
                shield = min(shield, max(life / share - life, 0))  # Life runs out first when the bypassing share exceeds it
        if eternal:
            per_hit = total + dealt["chaos"] * (incoming.CHAOS_ES_MULTIPLIER - 1)
            shield = math.ceil(shield / per_hit - 1e-9) * per_hit  # the rest of the hit that empties it does not reach Life
        if self.mana_while_higher:
            life += self.mana  # the higher pool pays, so both are empty at death
        elif self.mana:
            part = sum(v * min(max(self.mana_first_elemental if k in ELEMENTS else self.mana_first, 0), 100) / 100
                       for k, v in dealt.items()) / total
            life = min(life / (1 - part) if part < 1 else math.inf, life + self.mana)
        return replace(pools, life=max(math.floor(life + 1e-9), 1), energy_shield=math.floor(shield + 1e-9))

    def survival(self, pools, hit, window_s, rules):
        """`incoming.survival` of pools without an order, with this one."""
        pools = self.counted(pools, hit, rules)
        s = incoming.survival(pools, hit, window_s, rules=rules)
        return self.delayed(s, pools.life / (pools.life + pools.energy_shield), window_s)

    def delayed(self, s, life, window_s):
        """The `Survival` s with the damage taken later and the loss of Life spread. life: the share of the pools that is Life."""
        time = s.time_to_death
        if self.after:
            time = later(time / (self.now + self.after), self.after / (self.now + self.after), LATER_S, False)
        if self.spread:  # only the loss of Life is spread, not that of Energy Shield
            time = time * (1 - life) + later(time * life, self.spread, LATER_S, True) if time != math.inf else time
        if time == s.time_to_death:
            return s
        factor = time / s.time_to_death
        return replace(s, hits=s.hits * factor, total_hits=s.total_hits * factor, ehp=s.ehp * factor, time_to_death=time,
                       dies_before=time < window_s)


class Plan:
    """The rules of one build. `refused`: reasons the build is not legal under them."""

    def __init__(self, scorer, build, conditions, counts, hand=None):
        self.snap, self.scorer, self.build, self.hand = scorer.ascendancy, scorer, build, hand
        self.numbers = self.snap["numbers"]
        self.conditions = conditions
        self.raw = {}
        self.all_raw = scorer.raw_stats(build)
        for source, stat, value in self.all_raw:
            if stat in _KNOWN:
                self.raw.setdefault(stat, []).append((source, value))
        self.consumed, self.report = [], {}
        self.counts = dict(counts)
        s = scorer
        got = modifiers.collect(s.passives, s.gear, s.weapons, tuple(build.nodes), tuple(build.items), scope="all", jewels=tuple(build.jewels),
                                jewel_index=s.replay.jewel_index, **modifiers.options_of(s.passives, build.class_name, build.ascendancy))
        self.lexicon = got.rows
        self.names = {}  # (source, stat): the names of the rows the stat lexicon makes of it
        for r in got.rows:
            key = r["source"], r["stat"]
            if ":socket" in r["source"] and r["stat"] in _KNOWN and key not in self.names:
                self.raw.setdefault(r["stat"], []).append((r["source"], r["value"]))  # `raw_stats` does not list socketed augments
            self.names.setdefault(key, set()).add(r["name"])
        self.items = {it["slot"]: it for it in build.items}
        self.body_es = self.focus_es = 0
        self.refused = []
        self._leave(got.rows)
        self.sockets = self._sockets()
        if any(r["source"].endswith(":bonded") for r in got.rows):  # the gate let a Bonded line in: it is read
            self.consumed += [(src, stat, value) for src, stat, value in self.all_raw if stat == GATE]
        if self.has(NORMAL_ONLY) and "Body Armour" in self.items and not self.normal_body():
            self.refused.append("only a Normal body armour may be worn")
        self.defence_rows = self._defence_rows()
        self.hit_rows = self._hit_rows()

    def _leave(self, rows):
        """Leave out what another reader applies or what is one side of a node. A row whose condition holds or whose count is known
        (declared by the build, the equipment counts, the uptime score) is applied by the hit and the defences, so the plan does not add it
        again."""
        gone = {(r["source"], r["stat"]) for r in rows if r["stat"] in _KNOWN and r.get("requires")
                and not modifiers.resolve(r, self.conditions, self.counts)[0]}
        for source, stat, _ in self.all_raw:
            if stat in SIDED.values():
                gone |= {(source, mine) for mine, other in SIDED.items() if other == stat}
        for stat in list(self.raw):
            self.raw[stat] = [(src, v) for src, v in self.raw[stat] if (src, stat) not in gone]
            if not self.raw[stat]:
                del self.raw[stat]

    # reading -----------------------------------------------------------------------------------------------------------

    def has(self, stat):
        return stat in self.raw

    def total(self, stat):
        """The stat's sum over its sources; reading it marks it consumed."""
        got = self.raw.get(stat, ())
        for source, value in got:
            if (source, stat, value) not in self.consumed:
                self.consumed.append((source, stat, value))
        return sum(v for _, v in got)

    def normal_body(self):
        """The worn body armour is Normal: declared by the item's "rarity", else an item without modifiers."""
        item = self.items.get("Body Armour")
        return item is not None and (item["rarity"] == "Normal" if "rarity" in item else not item["mods"])

    def grant(self, stat):
        return self.total(stat) if self.has(stat) and self.normal_body() else 0

    def _sockets(self):
        """{colour: socketed support gems}: this skill's supports, or the declared count of all skills when larger."""
        own = {c: sum(self.snap["support_colours"].get(s) == c for s, _ in self.build.supports) for c in COLOURS}
        self.linked = dict(own)
        for c in COLOURS:
            word = f"{c.capitalize()} Support Gem Socketed"  # with "per": the equipment counts' wording, which other rows read too
            own[c] = max(own[c], self.counts.pop(word, 0), self.counts.get("per " + word, 0))
        return own

    def highest(self, colour):
        return self.sockets[colour] > 0 and self.sockets[colour] == max(self.sockets.values())

    def tags(self):
        return self.scorer.replay.skill_tags(self.build.skill)

    # rows --------------------------------------------------------------------------------------------------------------

    def _defence_rows(self):
        out = [row(s, *shape, self.total(s)) for s, shape in ROWS.items() if self.has(s)]
        out += [row(s, *shape, self.grant(s)) for s, shape in GRANT_ROWS.items() if self.grant(s)]
        if self.has(PER_AUGMENT):
            idols = set(self.snap["idols"])
            n = sum(core not in idols for it in self.build.items for core in it.get("soul_cores", ()))
            if n:
                out.append(row(PER_AUGMENT, "ElementalResist", "BASE", self.total(PER_AUGMENT) * n))
        return out + self._scaled_rows()

    def scaled_sources(self):
        """[(percent, predicate on a row or raw stat source)] of the effect multipliers."""
        return scaled_sources(self.snap, self.raw, self.items, self.scorer.armour)

    def _scaled_rows(self):
        """The rows an increased effect adds, one per row of the scaled sources (a flag, a more value and a local armour row have none;
        `slot` scales the Focus itself)."""
        scaled = self.scaled_sources()
        if not scaled:
            return []
        for stat in SCALERS:
            self.total(stat)
        out = []
        from .defences import GLOBAL_ON_ITEMS, LOCAL_NAMES
        for r in self.lexicon:
            if r["kind"] not in ("BASE", "INC") or type(r["value"]) is not int:
                continue
            if r["source"].startswith("item:Weapon 2:") and r["name"] in LOCAL_NAMES and r["stat"] not in GLOBAL_ON_ITEMS:
                continue
            add = sum(excess(r["value"], pct) for pct, match in scaled if match(r["source"]))
            if add:
                out.append({**r, "source": MARK + r["source"], "value": add})
        return out

    def _hit_rows(self):
        out = list(self.defence_rows)
        for stat, (colour, name) in PER_LINKED.items():
            if self.has(stat) and self.linked[colour]:
                out.append(row(stat, name, "INC", self.total(stat) * self.linked[colour]))
        tags = self.tags()
        if self.has(WEAPON_ACCURACY) and "Attack" in tags:
            slot = self.hand or "Weapon 1"
            accuracy = sum(v for src, st, v in self.all_raw if st == "local_accuracy_rating" and src.startswith(f"item:{slot}:"))
            flat = math.floor(Fraction(accuracy * self.total(WEAPON_ACCURACY), 100) + Fraction(1, 2))
            if flat:
                out += [row(WEAPON_ACCURACY, "PhysicalMin", "BASE", flat), row(WEAPON_ACCURACY, "PhysicalMax", "BASE", flat)]
        if self.has(ARCANE_SURGE) and "Spell" in tags:
            self.total(ARCANE_SURGE)
            out.append(row(ARCANE_SURGE, "Speed", "INC", self.numbers["arcane_surge"]["cast_speed"]))
        return out

    # defence totals (combat.defences) ----------------------------------------------------------------------------------

    def slot(self, name, slot, value):
        """One defence of one worn armour piece."""
        if name == "EnergyShield" and slot == "Weapon 2" and self.has(FOCUS) and self._is_focus():
            self.focus_es = value * self.total(FOCUS) / 100
        if name == "EnergyShield" and slot == "Body Armour":
            self.body_es = value
        if name == "Armour" and slot == "Body Armour" and self.has(BODY_ARMOUR):
            return value * (100 + self.total(BODY_ARMOUR)) / 100
        if name == "Evasion" and slot == "Body Armour" and self.has(EVASION_HALVED) and self.total(EVASION_HALVED):
            return value / 2
        if name == "Evasion" and slot in ("Helmet", "Gloves", "Boots") and self.has(EVASION_DOUBLED) and self.total(EVASION_DOUBLED):
            return value * 2
        return value

    def focus_shield(self):
        """Energy Shield the effect of the Focus adds: the client sums it with the increases of Energy Shield, on the Focus alone."""
        return self.focus_es

    def _is_focus(self):
        return is_focus(self.items, self.scorer.armour)

    def base_life(self):
        return self.body_es * self.total(BODY_ES_LIFE) / 100 if self.has(BODY_ES_LIFE) else 0

    def per_life(self, pool, life):
        """Base `pool` from maximum life: one per X life, whole points."""
        return sum(life // self.total(s) for s, name in PER_LIFE.items() if name == pool and self.has(s))

    def resistances(self, sums, rows):
        """Add to the resistance sums, in place: the fire-only modifiers to cold and lightning, and one maximum per X socketed supports."""
        def fire_only(name, others):
            shared = {r.get("stat") for r in rows if r["name"] in others}
            return sum(r["value"] for r in rows if r["name"] == name and r["kind"] == "BASE" and r.get("stat") not in shared)
        add = {}
        for s, (element, colour) in MAX_PER_SUPPORT.items():
            if self.has(s) and self.sockets[colour]:
                add[f"{TITLE[element]}ResistMax"] = self.sockets[colour] // self.total(s)
        if self.has(FIRE_SHARE):
            share = math.trunc(fire_only("FireResist", ("ColdResist", "LightningResist")) * self.total(FIRE_SHARE) / 100)
            for e in ("Cold", "Lightning"):
                add[e + "Resist"] = share
        if self.has(FIRE_MAX) and self.total(FIRE_MAX):
            top = fire_only("FireResistMax", ("ColdResistMax", "LightningResistMax")) + add.get("FireResistMax", 0)
            for e in ("Cold", "Lightning"):
                add[e + "ResistMax"] = add.get(e + "ResistMax", 0) + top
        for name, value in add.items():
            sums[name, "BASE"] = sums.get((name, "BASE"), 0) + value

    def resist_total(self, name, total):
        return total * 2 if name == "Chaos" and self.has(DOUBLE_CHAOS) and self.total(DOUBLE_CHAOS) else total

    def usable_life(self, life):
        """Life left after the share these rules reserve."""
        if not self.has(RESERVED_LIFE):
            return life
        return max(life - math.floor(Fraction(life) * min(self.total(RESERVED_LIFE), 100) / 100), 1)

    # hit ---------------------------------------------------------------------------------------------------------------

    def run(self, request, run, defence_totals, enemy):
        """The replay result of the request with the rules. `run(request)` replays it; `defence_totals()` gives the defence
        totals of the build with the rules, `defence_totals(None)` those without. Rules that need a number of the hit itself read it from the run before."""
        rows = list(self.hit_rows)
        if "Attack" in self.tags() and any(r["name"] in ("Str", "Dex") for r in self.defence_rows):
            # the replay reads the inherent accuracy of the attributes from the nodes and items; the rules' part comes on top
            held = {st for _, st, v in self.all_raw if v and st in client_rules.INHERENT}
            on, off = (client_rules.accuracy_points(defence_totals(*a)["attributes"], held) for a in ((), (None,)))
            if on != off:
                rows.append(row("attributes", "Accuracy", "BASE", math.floor(self.scorer.index.unsourced["accuracy_per_dexterity"] * (on - off))))
        request = replace(request, extra_rows=tuple(request.extra_rows) + tuple(rows))
        if self.has(INEVITABLE):
            request = replace(request, crit_reroll_less=-self.total(INEVITABLE))
        res = run(request)
        if not res.result:
            return res
        if self.has(TAILWIND):
            stacks = self._tailwind(res, defence_totals(), enemy)
            if stacks:
                rows = [row(TAILWIND, "Speed", "INC", stacks * self.numbers["tailwind"]["skill_speed"])]
                request = replace(request, extra_rows=tuple(request.extra_rows) + tuple(rows))
                res = run(request)
        b = res.hits[0].breakdown
        crit = self._crit_add(request, b) if res.result else 0
        if crit:
            request = replace(request, crit_add=crit)
            res = run(request)
            b = res.hits[0].breakdown
        more = self._more(b) if res.result else ()
        if more:
            res = run(replace(request, extra_more=tuple(request.extra_more) + more))
        return res

    def _tailwind(self, res, d, enemy):
        bound = res.timed.bindings[0]
        uses = 10 ** 6 / max(bound.duration_us, bound.cooldown_us)
        landing = (enemy.hit.hit_rate or 0) * (1 - incoming.evade_chance(d["Evasion"], enemy.hit.accuracy, rules=self.scorer.rules) / 100)
        stacks = math.floor(tailwind_stacks(uses, landing, self.numbers["tailwind"]["maximum"]) + 1e-9)
        self.total(TAILWIND)
        self.report["tailwind_stacks"] = stacks
        self.assume("tailwind", "the mean between two hits taken, whole stacks")
        if stacks:
            self.defence_rows = self.defence_rows + [row(TAILWIND, "Evasion", "INC", stacks * self.numbers["tailwind"]["evasion"])]
        return stacks

    def _crit_add(self, request, b):
        """Percent added to the base critical chance."""
        tags = self.tags()
        if self.has(SPELL_CRIT) and "Spell" in tags:
            own = self.scorer.replay.base_crit_raw(request.skill, request.level, request.part)
            return Fraction(self.total(SPELL_CRIT) - own, 100) if own else 0
        if self.has(EXCESS_CRIT) and "Attack" in tags:
            accuracy = dict(b.base).get("accuracy")
            evasion = request.enemy.evasion
            if accuracy is None:
                return 0
            sums = {k: sum(v for _, name, kind, v in b.applied if name == "Accuracy" and kind == k) for k in ("BASE", "INC")}
            final = math.floor((accuracy + sums["BASE"]) * (1 + sums["INC"] / 100))
            if final <= 0:
                return 0
            chance = math.floor(Fraction(final) * 125 / (final + Fraction(3 * evasion, 10)) + Fraction(1, 2))
            got = Fraction(max(chance - 100, 0) * self.total(EXCESS_CRIT), 100)
            self.report["excess_hit_chance"] = max(chance - 100, 0)
            return got
        return 0

    def _more(self, b):
        """((percent, damage types or None), ...) more damage."""
        out, tags = [], self.tags()
        if self.has(LUCKY_PHYSICAL) and self.total(LUCKY_PHYSICAL):
            for name, lo, hi in b.ranges:
                if name == "physical" and hi:
                    out.append(((Fraction(2, 3) * (lo + 2 * hi) / (lo + hi) - 1) * 100, ("physical",)))
        hits = self.counts.get(HITS_TO_KILL)
        if hits and self.has(FOCUS_MORE) and self.has(FOCUS_LIFE) and self.has(FOCUS_DRAIN):
            factor = concentration_factor(self.total(FOCUS_MORE), self.total(FOCUS_LIFE), self.total(FOCUS_DRAIN), int(hits))
            self.report["concentration_factor"] = round(factor, 6)
            out.append((Fraction(round(factor * 10 ** 6) - 10 ** 6, 10 ** 4), None))
        if self.has(WILDSURGE) and "Spell" in tags and ("Storm" in tags or "Plant" in tags):
            self.total(WILDSURGE)
            out.append((self.numbers["wildsurge_damage"], None))
        if self.has(PAIN) and self.conditions & LOW_LIFE:
            out.append((self.numbers["pain_attunement"]["damage"], None))
        return tuple(m for m in out if m[0])

    # mitigation, pools and time to death (combat.incoming) ----------------------------------------------------------------

    def enemy_hit(self, hit):
        """The enemy hit as it meets the build."""
        if self.has(UNLUCKY_DAMAGE) and self.total(UNLUCKY_DAMAGE):
            # two rolls of a uniform range, the lower used: the mean falls by a third of the half-width
            keep = 1 - self.snap["monster_damage_spread_pct"] / 300
            self.report["unlucky_damage_factor"] = round(keep, 6)
            self.assume("unlucky_damage", f"{self.snap['monster_damage_spread_pct']} percent damage spread, the one most monsters have")
            hit = replace(hit, reduced_pct=100 - (100 - hit.reduced_pct) * keep)
        if self.has(UNLUCKY_CRIT) and self.total(UNLUCKY_CRIT):
            hit = replace(hit, crit_chance=hit.crit_chance ** 2 / 100)
        if self.has(FALLOFF) and self.build.distance is not None and self.total(FALLOFF):
            # -90% at 12 m, linear from 2 m
            away = min(max((float(self.build.distance) - FALLOFF_FROM_M) / FALLOFF_OVER_M, 0), 1)
            hit = replace(hit, accuracy=math.floor(hit.accuracy * (1 + FALLOFF_PCT / 100 * away)))
        bonus = hit.crit_bonus
        if self.has(PAIN):
            self.total(PAIN)
            bonus *= 1 + self.numbers["pain_attunement"]["enemy_crit_bonus"] / 100
        bonus *= max(1 - self.grant(GRANT_CRIT) / 100, 0)
        if self.has(NO_CRIT_RED) and self.highest("red") and self.total(NO_CRIT_RED):
            bonus = 0
        return hit if bonus == hit.crit_bonus else replace(hit, crit_bonus=bonus)

    def pools(self, pools, d, hit, flags):
        """The pools the enemy hit meets: `MitigatedDefences` when a rule changes them."""
        fields = {}
        read = {(src, name) for src, name, _, _ in d["applied"]}
        shift = {k: dict(v) for k, v in getattr(pools, "taken_as", ())}
        # the opt-in defence stats (#316) already read these rows: a source they applied is left to them
        moves = [(a, b, self.total(s)) for s, (a, b) in TAKEN_AS.items() if self.has(s)
                 and not any((src, name) in read for src, _ in self.raw[s] for name in self.names.get((src, s), ()))]
        if self.grant(GRANT_AS_FIRE):
            moves.append(("physical", "fire", self.grant(GRANT_AS_FIRE)))
        for a, b, pct in moves:
            shift.setdefault(a, {})
            shift[a][b] = shift[a].get(b, 0) + pct
        if moves:
            fields["taken_as"] = tuple((a, tuple(parts.items())) for a, parts in shift.items())
        if self.grant(GRANT_ELEMENTAL):
            fields["armour_elemental"] = min(pools.armour_elemental + self.grant(GRANT_ELEMENTAL), 100)
        if self.grant(GRANT_CHAOS):
            fields["armour_chaos"] = 100 * self.grant(GRANT_CHAOS)
        if self.has(DOUBLE_ARMOUR) and self.total(DOUBLE_ARMOUR):
            fields["armour_factor"] = 2
        if self.has(CAP_PHYSICAL) and self.total(CAP_PHYSICAL):
            fields["physical_cap"] = 50
        rating, order = 0, self.order(d)
        if self.has(PHYSICAL_EVASION) and self.total(PHYSICAL_EVASION):
            rating += pools.evasion
        if self.has(SHIELD_ARMOUR) and pools.energy_shield:
            # current Energy Shield falls from full to 0 while it takes damage and is 0 for the rest of the life pool
            # (with the Mana a rule puts before Life).
            other = pools.life + (0 if order is None else order.mana)
            mean = pools.energy_shield / 2 * pools.energy_shield / (pools.energy_shield + other)
            self.report["energy_shield_as_armour"] = incoming.pob_round(mean * self.total(SHIELD_ARMOUR) / 100)
            self.assume("energy_shield_as_armour", "the mean current Energy Shield until death, no recharge")
            rating += incoming.pob_round(mean * self.total(SHIELD_ARMOUR) / 100)
        if rating:
            fields["physical_rating"] = rating
        if self.has(ELEMENTAL_EVASION):
            fields["elemental_rating"] = incoming.pob_round(pools.evasion * min(max(self.total(ELEMENTAL_EVASION), 0), 100) / 100)
        if self.has(JADE) and self.has(JADE_MAX):
            stacks = min(self.total(JADE_MAX), self.numbers["jade"]["maximum"], self.counts.get(JADE_COUNT, math.inf))
            self.report["jade_stacks"] = stacks
            if JADE_COUNT not in self.counts:
                self.assume("jade", "at its maximum: one stack a second, not lost to a hit")
            fields["reduction"] = min(getattr(pools, "reduction", 0) + self.total(JADE) * stacks, 100)
        out = _ruled(pools, **fields) if fields else pools
        more = self._taken(out, hit, d["applied"])
        if more:
            taken = dict(getattr(out, "taken", ()))
            out = _ruled(out, taken=tuple((k, taken.get(k, 1) * more.get(k, 1)) for k in incoming.TYPES if k in taken or k in more))
        return out if order is None else _ruled(out, order=order)

    def elemental_taken(self, applied):
        """The percent of ELEMENTAL_TAKEN this plan applies: that of the sources whose row the opt-in defence stats (#316) did not read."""
        if not self.has(ELEMENTAL_TAKEN):
            return 0
        self.total(ELEMENTAL_TAKEN)
        read = {(src, name) for src, name, _, _ in applied}
        return sum(v for src, v in self.raw[ELEMENTAL_TAKEN]
                   if not any((src, name) in read for name in self.names.get((src, ELEMENTAL_TAKEN), ())))

    def _taken(self, pools, hit, applied):
        """{damage type: factor} of the damage taken rules."""
        out = {}
        if self.elemental_taken(applied):
            out = {e: 1 + self.elemental_taken(applied) / 100 for e in ELEMENTS}
        if self.has(ADAPT) and self.has(ADAPT_GAIN) and self.has(ADAPT_MAX):
            raw = incoming.converted(pools, dict(hit.damage))
            kind = max(ELEMENTS, key=lambda e: raw.get(e, 0))
            if raw.get(kind, 0) > 0:
                most = self.total(ADAPT_MAX)
                if self.has(ADAPT_TIME):
                    landing = (hit.hit_rate or 0) * (1 - incoming.taken_per_hit(pools, hit, rules=self.scorer.rules).evade_chance / 100)
                    most = min(most, landing * self.total(ADAPT_TIME) / 1000)  # the mean count, not whole stacks
                self.total(ADAPT_GAIN)
                each = self.total(ADAPT) * (2 if self.has(ADAPT_DOUBLE) and self.total(ADAPT_DOUBLE) else 1)
                self.report["adaptations"] = {"type": kind, "count": round(float(most), 6)}
                self.assume("adaptations", "at their steady state from the first hit")
                out[kind] = out.get(kind, 1) * max(1 + each * most / 100, 0)
        return out

    def order(self, d):
        """The `PoolOrder` of the build, or None. Mind Over Matter already takes all damage from Mana, so no Mana rule joins it."""
        fields = {}
        if self.has(ETERNAL) and self.total(ETERNAL):
            fields["eternal"] = True
        if self.has(BYPASS) and not getattr(self.scorer.replay, "hit_rules", False):  # else `client_pools` reads it into the pools
            fields["bypass"] = min(max(self.total(BYPASS), 0), 100)
        if d["Mana"] > 0 and "damage_from_mana_first" not in d.get("keystones", {}).get("flags", ()):
            if self.has(MANA_WHILE_HIGHER) and self.total(MANA_WHILE_HIGHER):
                fields.update(mana=d["Mana"], mana_while_higher=True)
            elif self.has(MANA_FIRST) or self.has(MANA_FIRST_ELEMENTAL):
                base = self.total(MANA_FIRST) if self.has(MANA_FIRST) else 0
                more = self.total(MANA_FIRST_ELEMENTAL) if self.has(MANA_FIRST_ELEMENTAL) else 0
                fields.update(mana=d["Mana"], mana_first=base, mana_first_elemental=base + more)
        if self.has(LATER) and self.has(LATER_LESS):
            fields.update(now=1 + self.total(LATER_LESS) / 100, after=self.total(LATER) / 100)
        if self.has(SPREAD):
            fields["spread"] = self.total(SPREAD) / 100
        return PoolOrder(**fields) if fields else None

    def describe(self, pools, hit, s):
        """Record in the report what the pool order did to the `Survival` s."""
        if getattr(pools, "order", None) is None:
            return
        plain = replace(pools, order=None)
        counted = pools.order.counted(plain, hit, self.scorer.rules)
        if (counted.life, counted.energy_shield) != (pools.life, pools.energy_shield):
            self.report["effective_pools"] = {"life": counted.life, "energy_shield": counted.energy_shield}
        time = incoming.survival(counted, hit, 1, rules=self.scorer.rules).time_to_death
        if s.time_to_death != time:
            self.report["delayed_damage_factor"] = float(f"{s.time_to_death / time:.9g}")
            self.assume("delayed_damage", "taken as a constant rate, not single hits")

    def assume(self, name, text):
        self.report.setdefault("assumptions", {})[name] = text

    # coverage ----------------------------------------------------------------------------------------------------------

    def count(self, applied, unapplied, refused, partial):
        """The coverage lists with the rows the plan added removed and every stat it consumed applied, once:
        (coverage, applied, unapplied, refused, partial)."""
        applied = [a for a in applied if not a[0].startswith(MARK)]
        unapplied = [u for u in unapplied if not u[0].startswith(MARK)]
        for source, stat, value in self.consumed:
            rows = [u for u in unapplied if u[0] == source and u[1] in (*self.names.get((source, stat), ()), stat) and u[3] == value]
            unread = [r for r in refused if r[0] == source and stat in r[1].split(",")] or [p for p in partial if p[0] == source and stat in p[1]]
            if rows:
                unapplied.remove(rows[0])
                applied.append(tuple(rows[0][:4]))
            elif unread:
                applied.append((source, stat, "", value))
                refused = [r for r in refused if not (r[0] == source and r[1] == stat)]
                partial = [(src, tuple(st for st in stats if not (src == source and st == stat))) for src, stats in partial]
        partial = [(src, stats) for src, stats in partial if stats]
        unread = {(r[0], st) for r in refused for st in r[1].split(",")} | {(src, st) for src, stats in partial for st in stats}
        units = len(applied) + len(unapplied) + len(unread)
        return (Fraction(len(applied), units) if units else Fraction(1), tuple(sorted(applied)), tuple(unapplied), tuple(refused), tuple(partial))


FALLOFF_FROM_M, FALLOFF_OVER_M, FALLOFF_PCT = 2, 10, -90  # executable constants (docs/specs/ascendancy-rules.md)
REFUSED_MODS = ("Conqueror",)
LOW_LIFE = frozenset({"while on Low Life", "on Low Life"})
_KNOWN = frozenset(VOCAB)


def is_focus(items, armour):
    from ..catalog import armour_bases
    item = items.get("Weapon 2")
    base = armour_bases.find(armour, item["base_id"]) if item is not None and armour is not None else None
    return base is not None and base["item_class"] == "Focus"


def scaled_sources(snap, raw, items, armour):
    """[(percent, predicate on a source)] of the increased effects. raw: {stat: [(source, value), ...]}."""
    total = {s: sum(v for _, v in raw[s]) for s in SCALERS if s in raw}
    out = []
    if total.get(SMALL):
        small = {f"passive:{g}" for g in snap["small_passives"]}
        out.append((total[SMALL], small.__contains__))
    if total.get(JEWELLERY):
        out.append((total[JEWELLERY], lambda s: s.startswith(("item:Ring", "item:Amulet"))))
    if total.get(FOCUS) and is_focus(items, armour):
        out.append((total[FOCUS], lambda s: s.startswith("item:Weapon 2:")))
    if total.get(PHYLACTERY):
        nodes = {src.split(":")[1] for src, _ in raw[PHYLACTERY]}
        out.append((total[PHYLACTERY], lambda s: s.startswith(("jewel:", "item:Jewel ")) and s.replace("item:Jewel ", "jewel:").split(":")[1] in nodes
                    or s in {f"passive:{n}" for n in nodes}))  # `combat.unique_jewels` puts a jewel's stats on its socket's passive
    return out


def scaled_raw(snap, rows, items, armour):
    """[(source, stat, added value)] an increased effect adds to the client stats `rows` [(source, stat, value)], for the models that read
    stats instead of rows."""
    raw = {}
    for source, stat, value in rows:
        if stat in SCALERS:
            raw.setdefault(stat, []).append((source, value))
    scaled = scaled_sources(snap, raw, {it["slot"]: it for it in items}, armour) if raw else ()
    if not scaled:
        return []
    out = [(MARK + src, st, sum(excess(v, pct) for pct, match in scaled if match(src))) for src, st, v in rows
           if st not in _KNOWN and st not in PHYLACTERY_OWN and type(v) is int]
    return [r for r in out if r[2]]
