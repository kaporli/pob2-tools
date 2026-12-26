"""Whole-build score from client data: expected damage per second, survival against an enemy hit, coverage.

A build is a class, a level, allocated nodes, worn items, a skill with its level and supports, campaign rewards and the
conditions and counts that hold. `ClientScorer.score(build, enemy)` runs the connected hit (typed-hit/7 rows, expected
hit with hit chance and crit), the timed action rate, `defences()` and `incoming.survival()` on one set of client
snapshots. Path of Building is not read. See docs/specs/client-score.md.

Coverage is applied / (applied + unapplied + refused + partial unread), counted once per modifier row or stat id over
both consumers (the hit and the defences). A build below the scorer's threshold is not ranked: `Score.ranked` is False and
`to_candidate` marks it unsupported for `chayula.frontier`. Everything is deterministic and carries the snapshot hashes.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..catalog import armour_bases, class_base, client_constants, gear, implicits, monster_stats
from ..catalog import passives as passives_catalog
from ..catalog.passives import DEFENCE_NAMES
from ..catalog import dot_rules as dot_rules_catalog
from ..combat import spirit as spirit_module, ailments as ailments_module, charges as charges_module, elemental as elemental_module, elemental_taken as elemental_taken_module, defence_taken, incoming, leech as leech_module, mana_model, modifiers, open_skills as open_skills_module, paid_pools, window as window_module
from . import blast_score, combo_score, refusals as refusals_module, repeat_score, sustain_score, weapon_score
from ..combat import sustain as sustain_module
from ..combat import ascendancy as ascendancy_module, client_hits, client_rules, dot_damage
from ..combat import coins, damage_matrix, equipment_counts, flasks as flask_module, granted_buffs, item_requirements
from ..combat import stun as stun_module, unique_jewels as unique_jewels_module
from ..combat.damage_replay import DamageReplay, HitRequest
from ..combat.defences import defences
from ..combat.encounter import Actor, Target
from ..combat.enemy_presets import EnemyPreset
from ..combat.mitigation import Enemy
from ..domain.identity import content_hash

RULE = "client-score/1"
# Opt-in coverage (`coverage="defence-read"`): a stat the hit refuses as item-local but the defences apply (local armour,
# evasion and energy shield on an armour piece) is not counted unread. The default rule counts it, as in the pinned parity.
RULE_DEFENCE_READ = "client-score/1+defence-read"
# "settled" (the standard mode): such a stat also leaves the refused list, so every later count agrees with it, a dual wield one too.
COVERAGES = {"rows": RULE, "defence-read": RULE_DEFENCE_READ, "settled": "client-score/1+settled"}
THRESHOLD = Fraction(9, 10)  # declared default: a build below it is refused from ranking
MANA = 100_000  # the replay's actor has unlimited mana for a single skill: payment is not scored
WINDOW_US = 120_000_000
LOW_LIFE_STAT = "you_count_as_low_life"
# The player's Low Life wordings the lexicon gives (verbatim); a build that counts as on Low Life holds them. Enemy wordings
# ("against enemies on Low Life") are not here.
LOW_LIFE_WORDS = frozenset({"while on Low Life", "on Low Life"})
PIN_KEYS = ("cost", "timing", "profile", "damage", "passives", "gear", "conversions", "constants", "class_base",
            "armour", "monsters")
_RESIST = {"Fire": "fire", "Cold": "cold", "Lightning": "lightning", "Chaos": "chaos"}


@dataclass(frozen=True)
class Build:
    """class_name, level, skill (client effect id) and skill_level are required. nodes: graph ids; items: worn items as
    `catalog.gear.item_modifiers` takes them (slot, base_id, mods, quality); supports: ((effect id, level), ...);
    rewards: "all" (the client preset), None or reward ids; conditions, counts: as `HitRequest`."""

    class_name: str
    level: int
    skill: str
    skill_level: int
    nodes: tuple = ()
    items: tuple = ()
    supports: tuple = ()
    rewards: object = "all"
    conditions: frozenset = frozenset()
    counts: dict = field(default_factory=dict)
    part: int = 1
    resistance_penalty: int = -60
    jewels: tuple = ()  # jewels in allocated sockets as catalog.jewels.resolve takes them (needs a jewels snapshot)
    enemy_states: tuple = ()  # round 3: enemy states that hold ("Fully Broken Armour"); needs an enemy states snapshot
    choices: tuple = ()  # round 3: ((passive graph id, "Str" | "Dex" | "Int"), ...), the attribute of each "+5 to any Attribute" node
    ascendancy: str | None = None  # client ascendancy id ("Witch3b"); read only with passives="v3" (switchable node options)
    charges: object = None  # #298, opt-in: a combat.charges.ChargeMethod for a skill that consumes charges (needs the charges snapshot)
    extra_increased: tuple = ()  # #329 (opt-in): ((percent, None), ...) extra increased damage of every type, in the build's own pool
    extra_more: tuple = ()  # #329 (opt-in): ((percent, None), ...) extra more damage multipliers
    distance: object = None  # metres to the target: accuracy at a distance (#388) and, support catalog v4, damage that scales with distance
    buffs: tuple = ()  # #320, opt-in: `combat.buffs.BuffSkill` values (buff and persistent skills the build keeps up); needs the buffs snapshot
    flasks: tuple = ()  # #332, opt-in: worn `combat.flasks.Item`s (flasks and charms); needs `ClientScorer(flasks=)`, the rule id gains `+flasks`
    flask_scenario: object = None  # #332: a `combat.flasks.Scenario` (kills per second, rarity mix, charm trigger events); default Scenario()
    flask_active: object = True  # #332: True (the community method: every flask effect holds), False, an uptime 0..1 or {"flask": u, "charm": u}
    rarity: str = "Normal"  # #320: the enemy's rarity, which lessens curses (client text); read only with buffs
    enemy_level: int | None = None  # #320: the enemy's level, against a curse's level cap (needed when the curse has one at its level)
    curses: tuple = ()  # #320: effect ids of the curses to apply when the build has more than the curse limit; else the strongest
    derive_weapon_neutrals: bool = False  # opt-in: weapon base stats that need a skill tag the skill lacks are skipped (`implicits.neutral_for`)
    derive_low_life: bool = False  # opt-in: a worn "You count as on Low Life" mod (client stat you_count_as_low_life) declares LOW_LIFE_WORDS
    speed_pct: int = 100  # #333: the skill's attack or cast speed as a whole percent (the deployables model gives the totem's)
    extra_rows: tuple = ()  # #333: extra modifier rows for the hit (`HitRequest.extra_rows`)
    neutral_weapon_stats: frozenset = frozenset()  # #333: weapon implicit stat ids another model reads (the hit skips them)
    recovery_pct: int = 100  # #353 (`score_timing`): cooldown recovery as a whole percent; 100 changes nothing
    stored_add: int = 0  # #353 (`score_timing`): cooldown uses added to a skill that has a cooldown
    level_final: bool = False  # #373 (`score_gems`): skill_level already holds the gem level stats of the build and its supports
    level_granted: bool = False  # #373 (`GrantedSkill.scored_build`): skill_level holds the build's level stats; `score_gems` refuses it
    action_timing: object = None  # #353 (`score_timing` with an action_timing.Scenario): a `combat.action_timing.Rules`
    spirit_inputs: tuple = ()  # #351: declared counts the build does not hold, ((name, n), ...) with name in `combat.spirit.DECLARED` (tribute, idols, unique_jewels)
    reservations: tuple = ()  # #351, opt-in: `combat.spirit.Reserve` values (persistent skills that reserve Spirit); needs the spirit snapshot
    triggered_us: int | None = None  # #329, opt-in (`score_triggered`): the time between two uses of a Triggered skill
    base_damage: tuple = ()  # #329, opt-in (`score_triggered`): `HitRequest.base_damage` of a triggered attack without a weapon
    always_hit: bool = False  # #329, opt-in (`score_triggered`): `HitRequest.always_hit`
    extra_gain: tuple = ()  # #329, #368, opt-in (`score_empowered`, `score_warcry`): `HitRequest.extra_gain`, the only place it is applied
    hits_per_use: int = 1  # #333: the hits of one use on one target; `blast_score` sets it for a skill that hits with both weapons
    support_effects: object = None  # #379, opt-in: a `combat.support_effects.HitEffects`; `score_supported` makes it from the supports
    extra_stats: tuple = ()  # #379, opt-in: (source, stat, value) rows the character has beside its nodes, items and jewels (persistent supports)
    hands: tuple = ()  # opt-in dual wield: the weapon slots a strike alternates between, e.g. ("Weapon 1", "Weapon 2"); see `_score_hands`
    extra_defence_rows: tuple = ()  # #351 (`score_held_buffs`): extra modifier rows for the defences (`defences(extra_rows=)`)
    extra_life_per_s: float = 0.0  # #351 (`score_held_buffs`): Life a held buff recovers per second, added to the survival timeline. Below 0: Life spent (#316)
    extra_energy_shield_per_s: float = 0.0  # #351 (`score_held_buffs`): Energy Shield a held buff regenerates per second, in the same timeline
    extra_player: tuple = ()  # #351 (`score_held_buffs`): `combat.player_line` uses and stacks: what the player does in the same timeline
    only_types: tuple = ()  # #351 (`score_held_buffs`): `HitRequest.only_types`, the only damage types the hit deals
    sustain: object = None  # #354: the `combat.sustain.Context` `score_uptime` sets for its averaged survival; None reads `conditions`
    attacker: object = None  # #330 (`minion_gem_score`): `HitRequest.attacker`
    cost_pct: object = 100  # #378 (`score_debuffs`): cost multiplier (percent) of supports another model reads; 100 changes nothing


@dataclass(frozen=True)
class EnemyProfile:
    """The enemy a build is scored against: the hit side (`Enemy`: armour, evasion, resistances), the enemy's hit on the
    player and the survival window in seconds. All explicit; `profile()` builds one from a client preset."""

    name: str
    enemy: Enemy
    hit: incoming.Hit
    window_s: float = 10.0
    level: int | None = None  # the enemy's level; the standard mode reads it for a build that declares none (`Build.enemy_level`)


def profile(preset: EnemyPreset, shares, multiplier, *, window_s=10.0, **hit):
    """EnemyProfile of a client preset: shares and multiplier turn the level's damage into one hit (see EnemyPreset.hit)."""
    return EnemyProfile(preset.name, preset.enemy, preset.hit(shares, multiplier, **hit), window_s, preset.level)


@dataclass(frozen=True)
class Score:
    status: str  # "scored" or "refused"
    reasons: tuple  # why refused, else why not ranked (coverage below the threshold)
    ranked: bool
    dps: Fraction | None = None  # expected damage per second: expected damage of one use x uses per second
    damage: Fraction | None = None  # expected damage of one use (hit chance and crit included)
    average_hit: Fraction | None = None  # expected damage of one hit that lands (damage / hit chance)
    rate: Fraction | None = None  # uses per second from the timed replay
    hit_pct: int | None = None
    survival: dict | None = None  # life, energy_shield, armour, evasion, resistances, ehp, total_hits, time_to_death, survives
    coverage: Fraction = Fraction(0)
    threshold: Fraction = THRESHOLD
    applied: tuple = ()
    unapplied: tuple = ()
    refused: tuple = ()
    partial: tuple = ()
    rule: str = ""
    pins: tuple = ()
    digest: str = ""
    charges: dict | None = None  # #298: the charge assumption and what a use consumes; left out of as_dict (and the digest) when None
    buffs: dict | None = None  # #320: what the buff skills changed and what was not read; left out of as_dict (and the digest) when None
    spirit: dict | None = None  # #351: the Spirit pool, what each persistent skill reserves and the verdict; left out of as_dict when None
    auras: dict | None = None  # #351: what the buff skills changed beyond the hit (defences, recovery, unreserved Life); left out when None
    gaps: dict | None = None  # #391: the skill's own stats the hit does not read (needs the open skills snapshot); left out when None
    refusals: tuple | None = None  # standard mode: ({"kind", "reason"}, ...) of a refusal (`evaluation.refusals`); left out when None

    @property
    def not_covered(self):
        """What the model misses of a skill that still has a number (standard mode), as `refusals.not_covered` gives it, else None."""
        return (self.gaps or {}).get("not_covered")

    @property
    def fully_covered(self):
        """Ranked, and nothing about how the skill is used is missing."""
        return self.status == "scored" and self.ranked and self.not_covered is None

    def as_dict(self):
        def plain(x):
            if isinstance(x, Fraction) or (isinstance(x, float) and x != x or x in (float("inf"), float("-inf"))):
                return str(x)
            if isinstance(x, dict):
                return {k: plain(v) for k, v in x.items()}
            if isinstance(x, (tuple, list)):
                return [plain(i) for i in x]
            return x
        return {k: plain(getattr(self, k)) for k in self.__dataclass_fields__
                if (k != "charges" or self.charges is not None) and (k != "buffs" or self.buffs is not None)
                and (k != "spirit" or self.spirit is not None) and (k != "auras" or self.auras is not None)
                and (k != "gaps" or self.gaps is not None) and (k != "refusals" or self.refusals is not None)}


@dataclass(frozen=True)
class AilmentScore:
    """`ClientScorer.score_ailments` (#315, opt-in): the community score of the build, the damage per second of its ailments and
    of the damage over time skills the scenario names, their sum, and the coverage with the ailment stats counted as read.

    community: the `Score` as before (its dps is the hit). ailments: one entry per damaging ailment with a source and a chance
    (chance, duration, instances held, magnitude, damage per second; see `combat.ailments.ailment`). dots: one entry per skill
    damage over time. consumed: (source, stat, value) the ailment model read from the build. moved: the units that the
    ailment model turned from unapplied or unread into applied. not_modelled: what the client states and the model leaves out."""

    community: Score
    status: str = "scored"
    dps: Fraction | None = None
    hit_dps: Fraction | None = None
    ailment_dps: Fraction | None = None
    dot_dps: Fraction | None = None
    ailments: dict = field(default_factory=dict)
    dots: tuple = ()
    consumed: tuple = ()
    skipped: tuple = ()
    moved: tuple = ()
    coverage: Fraction = Fraction(0)
    ranked: bool = False
    not_modelled: tuple = ()
    reasons: tuple = ()
    rule: str = ""
    digest: str = ""
    decay: dict | None = None
    decay_dps: Fraction | None = None

    def as_dict(self):
        def plain(x):
            if isinstance(x, Fraction) or (isinstance(x, float) and x != x or x in (float("inf"), float("-inf"))):
                return str(x)
            if isinstance(x, dict):
                return {k: plain(v) for k, v in x.items()}
            if isinstance(x, (tuple, list, set)):
                return [plain(i) for i in x]
            return x
        out = {k: plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": "evaluation.ailment_score/1", **out, "community_digest": self.community.digest}


@dataclass(frozen=True)
class StunScore:
    """`ClientScorer.score_stun` (#345, opt-in): the community score of the build with stun dealt and taken applied.

    community: the `Score` as before. dps: its dps times the share of time the player is not Light Stunned. dealt: poise threshold,
    heavy stun (buildup per hit, hits to fill, fill time, downtime, primed uptime), daze and (declared) pin. taken: stun threshold,
    chance per hit, duration, stunned share. survival: the hit count and time to death with the enemy's hits stopped while it is Heavy
    Stunned and the player's block off while it is stunned (`community.survival` is the same without). consumed: (source, stat,
    value) the model read. moved: units moved from unapplied or unread to applied. not_modelled: what the client states and the
    model leaves out."""

    community: Score
    status: str = "scored"
    dps: Fraction | None = None
    hit_dps: Fraction | None = None
    enemy_downtime: Fraction | None = None
    player_stunned: Fraction | None = None
    dealt: dict = field(default_factory=dict)
    taken: dict = field(default_factory=dict)
    survival: dict = field(default_factory=dict)
    states: dict = field(default_factory=dict)
    consumed: tuple = ()
    skipped: tuple = ()
    moved: tuple = ()
    coverage: Fraction = Fraction(0)
    ranked: bool = False
    not_modelled: tuple = ()
    reasons: tuple = ()
    rule: str = ""
    digest: str = ""

    def as_dict(self):
        def plain(x):
            if isinstance(x, Fraction) or (isinstance(x, float) and x != x or x in (float("inf"), float("-inf"))):
                return str(x)
            if isinstance(x, dict):
                return {k: plain(v) for k, v in x.items()}
            if isinstance(x, (tuple, list, set)):
                return [plain(i) for i in x]
            return x
        out = {k: plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": "evaluation.stun_score/1", **out, "community_digest": self.community.digest}


@dataclass(frozen=True)
class DeliveryScore:
    """`ClientScorer.score_delivery` (#361, opt-in): the community score of the build with its skill delivered to a declared target
    layout. community: the `Score` as before (one hit per use on one target). hits: expected hits per use on the primary target,
    in all, and distinct targets hit. dps: community dps times the primary's hits per use; total_dps: times all hits per use.
    expected: the expected projectile, pierce, chain and fork counts of a contact use; radius_units: the area radius of an area use.
    consumed: (source, stat, value) the model read; moved: units moved from unapplied or unread to applied."""

    community: Score
    status: str = "scored"
    dps: Fraction | None = None
    total_dps: Fraction | None = None
    mode: str = ""
    hits: dict = field(default_factory=dict)
    expected: dict = field(default_factory=dict)
    radius_units: int | None = None
    shotgun: bool = False
    consumed: tuple = ()
    skipped: tuple = ()
    moved: tuple = ()
    coverage: Fraction = Fraction(0)
    ranked: bool = False
    not_modelled: tuple = ()
    reasons: tuple = ()
    rule: str = ""
    digest: str = ""

    def as_dict(self):
        def plain(x):
            if isinstance(x, Fraction):
                return str(x)
            if isinstance(x, dict):
                return {k: plain(v) for k, v in x.items()}
            if isinstance(x, (tuple, list, set)):
                return [plain(i) for i in x]
            return x
        out = {k: plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": "evaluation.delivery_score/1", **out, "community_digest": self.community.digest}


@dataclass(frozen=True)
class ElementalScore:
    """`ClientScorer.score_elemental` (#344, opt-in): shock, chill, freeze and electrocute of the build's hits and what they do, and
    the same ailments the enemy's hits put on the player (`taken`, None without an enemy hit).

    community: the `Score` as before. dps: the hit damage per second times `damage_taken_multiplier` (shock and the damage electrocuted
    enemies take). ailments: one entry per elemental ailment (see `combat.elemental`). effects: damage taken multiplier, enemy action
    speed, enemy downtime and the enemy output factor. survival: the community survival re-evaluated with the enemy hit rate times
    the output factor (None when the community score has none). consumed, skipped, moved, coverage: as in `AilmentScore`."""

    community: Score
    status: str = "scored"
    dps: Fraction | None = None
    hit_dps: Fraction | None = None
    ailments: dict = field(default_factory=dict)
    effects: dict = field(default_factory=dict)
    survival: dict | None = None
    consumed: tuple = ()
    skipped: tuple = ()
    moved: tuple = ()
    coverage: Fraction = Fraction(0)
    ranked: bool = False
    not_modelled: tuple = ()
    reasons: tuple = ()
    rule: str = ""
    digest: str = ""
    taken: dict | None = None

    def as_dict(self):
        def plain(x):
            if isinstance(x, Fraction) or (isinstance(x, float) and x != x or x in (float("inf"), float("-inf"))):
                return str(x)
            if isinstance(x, dict):
                return {k: plain(v) for k, v in x.items()}
            if isinstance(x, (tuple, list, set)):
                return [plain(i) for i in x]
            return x
        out = {k: plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": "evaluation.elemental_score/3", **out, "community_digest": self.community.digest}

@dataclass(frozen=True)
class TimingScore:
    """`ClientScorer.score_timing` (#353, opt-in): the build's cooldown recovery, stored uses, skill effect duration and skill cost.

    community: the `Score` with none of them. dps: the score with the cooldown recovery and the added uses in the timed replay
    (equal to the community dps for a skill with no cooldown). timing: cooldown, duration and cost of one use of the skill (see
    `combat.skill_timing_mods`). consumed, skipped, moved, coverage: as in `ElementalScore`."""

    community: Score
    status: str = "scored"
    dps: Fraction | None = None
    rate: Fraction | None = None
    timing: dict = field(default_factory=dict)
    survival: dict | None = None
    consumed: tuple = ()
    skipped: tuple = ()
    moved: tuple = ()
    coverage: Fraction = Fraction(0)
    ranked: bool = False
    reasons: tuple = ()
    rule: str = ""
    digest: str = ""
    reported: tuple = ()  # stats shown in the report that change no score number (duration, cost)

    def as_dict(self):
        def plain(x):
            if isinstance(x, Fraction) or (isinstance(x, float) and x != x or x in (float("inf"), float("-inf"))):
                return str(x)
            if isinstance(x, dict):
                return {k: plain(v) for k, v in x.items()}
            if isinstance(x, (tuple, list, set)):
                return [plain(i) for i in x]
            return x
        out = {k: plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": "evaluation.timing_score/1", **out, "community_digest": self.community.digest}


@dataclass(frozen=True)
class UptimeScore:
    """`ClientScorer.score_uptime`: the community score, the uptime-weighted dps, and each condition with its uptime and sources.

    community: the `Score` of the build as declared (charges assumed, conditions declared). weighted_dps: the time average over
    the condition states, or None with `reasons`. conditions: one entry per modelled condition (uptime, basis "sources",
    "declared" or "no source", and what it came from). charges: the charge state of every type a condition reads (maximum,
    duration, generators, distribution). not_modelled: conditions the model does not read; they keep the build's declared value."""

    community: Score
    weighted_dps: float | None
    conditions: tuple
    charges: dict
    not_modelled: tuple
    reasons: tuple
    states: int
    consuming: dict | None = None  # a skill that consumes charges: the charges a use gets and the steady-state rate and damage
    declared_supports: tuple = ()  # supports named in the scenario: declared, not checked against the build
    buff_states: tuple = ()  # #320: the joint states of the buff skills with their probability and weighted dps
    flasks: dict | None = None  # #332: the flask report, its uptimes and the survival with the effects scaled by their uptime
    sustain: dict | None = None  # #354: the weights of the conditional recovery stats and the survival they give
    rage: dict | None = None  # #363: the Rage state (a catalog.charge_sources/4 snapshot and a Rage source or a Rage row)

    def as_dict(self):
        return {"schema": "evaluation.uptime_score/1", "community_dps": str(self.community.dps), "weighted_dps": self.weighted_dps,
                "conditions": list(self.conditions), "charges": self.charges, "not_modelled": list(self.not_modelled),
                "reasons": list(self.reasons), "states": self.states, "community_digest": self.community.digest,
                **({"consuming": self.consuming} if self.consuming is not None else {}),
                **({"declared_supports": list(self.declared_supports)} if self.declared_supports else {}),
                **({"buff_states": list(self.buff_states)} if self.buff_states else {}),
                **({"flasks": self.flasks} if self.flasks is not None else {}),
                **({"sustain": self.sustain} if self.sustain is not None else {}),
                **({"rage": self.rage} if self.rage is not None else {})}


RAGE_KEY = "inherent Rage effect"  # #363: the weighted() count that carries the Rage of a state to the Attack damage multiplier


def _sig(x, digits=12):
    """A float to `digits` significant digits. Python 3.12 sums floats with compensation and 3.10 does not, so the survival
    numbers of `incoming` differ in the last bit between interpreters; rounding keeps the digest and the ranking the same."""
    return float(f"{x:.{digits}g}") if x == x and x not in (float("inf"), float("-inf")) else x


def _unread(refused, partial):
    """Unread units: one per (source, stat id) of the refused and partial lists (partial stats are usually also refused)."""
    out = set()
    for entry in list(refused) + list(partial):
        source, stats = entry[0], entry[1]
        for stat in (stats.split(",") if isinstance(stats, str) else stats):
            out.add((source, stat))
    return out


def coverage_of(hit_lists, defence_lists, reward_ignored, defence_read=False):
    """(coverage, applied, unapplied, refused, partial, units): one unit per modifier row or per unread stat id.

    A row is applied when either consumer applied it. A row neither applied is unapplied with the hit's reason, and the
    defences' reason when it is a defence or attribute row. The defences' "not a defence stat" entries and the hit's
    "name not used by the hit" entries for defence rows are not failures of the other consumer and are dropped.
    A build with no row and no unread stat has nothing unread: coverage 1. defence_read (opt-in): a local armour stat
    (`gear._LOCAL_ARMOUR`) whose rows the defences applied is not an unread unit; "settled": it leaves the refused and partial lists too."""
    h_applied, h_unapplied, refused, partial = hit_lists
    d_applied, d_ignored, d_refused, d_partial = defence_lists
    applied = {tuple(r[:4]) for r in h_applied} | {tuple(r[:4]) for r in d_applied}
    why_defence = {}
    for source, name, reason in d_ignored:
        if reason != "not a defence stat":
            why_defence.setdefault((source, name), reason)
    unapplied = {}
    for src, name, kind, value, reason in h_unapplied:
        key = (src, name, kind, value)
        if key in applied:
            continue
        if name in DEFENCE_NAMES or name in class_base.ATTRIBUTES:
            reason = why_defence.get((src, name), reason if "not used by the hit" not in reason else "not applied")
        unapplied[key] = reason
    unapplied = sorted(k + (v,) for k, v in unapplied.items())
    unapplied += [(s, st, "", 0, why) for s, st, why in sorted(reward_ignored)]
    all_refused = sorted({tuple(r) for r in list(refused) + list(d_refused)})
    all_partial = sorted({(s, tuple(st)) for s, st in list(partial) + list(d_partial)})
    all_refused, all_partial = client_rules.settle(applied, all_refused, all_partial)  # #388: read by the other consumer
    all_refused, all_partial = client_hits.settle(applied, all_refused, all_partial)
    unread = _unread(all_refused, all_partial)
    if defence_read:
        read = {(src, st) for src, st in unread if st in gear._LOCAL_ARMOUR
                and any((src, name, kind) == a[:3] for name, kind in gear._LOCAL_ARMOUR[st] for a in applied)}
        unread -= read
        if defence_read == "settled":
            all_refused, all_partial = damage_matrix.without(read, all_refused, all_partial)
    units = len(applied) + len(unapplied) + len(unread)
    return (Fraction(len(applied), units) if units else Fraction(1), tuple(sorted(applied)), tuple(unapplied),
            tuple(all_refused), tuple(all_partial), (len(applied), len(unapplied), len(unread)))


class ClientScorer:
    """Scores builds on one set of client snapshots. Build it once (a client capture takes seconds).

    replay: a DamageReplay with class base, passives, gear and conversions (typed-hit/5 or later). costs: its cost
    snapshot (which skill levels drain mana per minute). armour: armour_bases.load() index or None (armour pieces are then
    refused). pins: {name: snapshot hash}, recorded in every score. threshold: the coverage a build needs to be ranked."""

    def __init__(self, replay: DamageReplay, costs: dict, armour=None, pins=None, threshold=THRESHOLD, monsters=None,
                 snapshots=None, coverage="rows", mana=False, charges=None, tree="", mages_legacy=None, uptime=None, buffs=None,
                 ailments=None, skill_dot=None, flasks=None, stun=None, leech=None, leech_scenario=None, sustain=None):
        index, passives, gear, rules, weapon_rows = replay.inputs
        if index is None or passives is None or gear is None or replay.rule not in ("typed-hit/5", "typed-hit/6", "typed-hit/8"):
            raise ValueError("a whole-build score needs an engine with class base, passives and gear (typed-hit/5 or later)")
        if not isinstance(threshold, Fraction) or not 0 <= threshold <= 1:
            raise ValueError("threshold must be a Fraction in 0..1")
        self.replay, self.index, self.passives, self.gear = replay, index, passives, gear
        self.rules, self.weapons, self.armour, self.threshold = rules, weapon_rows, armour, threshold
        self.pins = tuple(sorted((pins or {}).items()))
        self.monsters, self.snapshots = monsters, snapshots
        if coverage not in COVERAGES:
            raise ValueError(f"unknown coverage {coverage!r}")
        if tree not in ("", "on-tree", "connected"):
            raise ValueError(f"unknown tree check {tree!r}")
        self.coverage_rule = coverage
        # The rule id names every opt-in that changes what a score means: the coverage rule and the v3 support wording.
        self.rule = (COVERAGES[coverage] + ("+support-wording" if getattr(replay, "support_wording", None) else "")
                     + ("+round3" if getattr(replay, "round3", False) else "")
                     + ("+defence" if getattr(replay, "defence_stats", False) else "") + ("+mana" if mana else "")
                     + ("+mages-legacy" if mages_legacy is not None else "")
                     + ("+quality" if getattr(replay, "item_quality", None) is not None else "")
                     + ("+socketables" if getattr(gear, "socketables", None) is not None else "")
                     + ("+item-properties" if getattr(gear, "itemprops", None) is not None else "")
                     + ("+options" if getattr(passives, "overrides", None) is not None else "")
                     + ("+buffs" if buffs is not None else "")
                     + ("+flasks" if flasks is not None else "")
                     + ("+leech" if leech is not None else "")
                     + ("+sustain" if sustain is not None else "")
                     + ("+hit-rules" if getattr(replay, "hit_rules", False) else "")
                     + ("+conversion" if getattr(replay, "conversion", None) is not None else "")
                     + {"": "", "on-tree": "+tree", "connected": "+tree-connected"}[tree])
        # #303 (opt-in): "on-tree" refuses a build that allocates a node off the passive tree; "connected" also one not joined
        # to the class start. Needs the passives snapshot with the tree (catalog.passives/4).
        if tree and getattr(passives, "tree", None) is None:
            raise ValueError("a tree check needs the passives snapshot with the tree (catalog.passives/4)")
        self.tree = tree
        self.mana = bool(mana)
        # #332, #352, #354, opt-in: a catalog.sustain.load() snapshot. It carries its own leech and flask snapshots, used where none is given.
        self.sustain = sustain
        if sustain is not None:
            leech = leech if leech is not None else sustain.leech
            flasks = flasks if flasks is not None else sustain.flasks
        self.leech = leech  # #354, opt-in: a catalog.leech/2 snapshot (leech, regeneration, recovery on hit and kill in the survival)
        self.leech_scenario = leech_scenario if leech_scenario is not None else leech_module.Scenario()
        # #298 (opt-in): the skill charges snapshot lets a build carry a charge method (`Build.charges`).
        self.charges = charges
        # (opt-in): the Mage's Legacy snapshot; `from_client` attaches it to the gear index of the replay it builds.
        self.mages_legacy = mages_legacy
        # #309 (opt-in): the charge sources snapshot (catalog.charge_sources/1) lets `score_uptime` read generators and the window.
        if uptime is not None:
            from ..catalog import charge_sources
            need = ("generators", "more", "duration", "maximum", "periodic", "skip_consume", "cannot_consume", "enablers",
                    "supports", "mods", "soul_cores", "character_maxima", "recently_seconds")
            if (not isinstance(uptime, dict) or uptime.get("schema") not in charge_sources.SCHEMAS
                    or any(k not in uptime for k in need)):
                raise ValueError(f"uptime must be a {charge_sources.SCHEMA} or {charge_sources.SCHEMA_DURATION} snapshot")
        self.uptime = uptime
        # #315 (opt-in): the ailments snapshot (catalog.ailments/1) and the skill damage over time rows (catalog.skill_dot/1).
        self.ailments, self.skill_dot = ailments, skill_dot
        self.minions = None  # #351 (opt-in): catalog.minion_stats data for the minion count of minion skills, set by from_client(hashes={'minions': ...})
        self.spirit = None  # #351 (opt-in): catalog.spirit_reservation/2, set by from_client(hashes={'spirit': ...})
        self.auras = None  # #351 (opt-in): catalog.aura_effects/2, set by from_client(hashes={'auras': ...}): buff effects beyond the hit
        self.elemental = None  # #344 (opt-in): catalog.elemental_ailments/2, set by from_client(hashes={'elemental': ...})
        if ailments is not None and (not isinstance(ailments, dict) or ailments.get("schema") != "catalog.ailments/1"):
            raise ValueError("ailments must be a catalog.ailments/1 snapshot")
        if skill_dot is not None and not isinstance(skill_dot, dict):
            raise ValueError("skill_dot must be the rows of load() of a catalog.skill_dot/1 snapshot")
        # #345 (opt-in): the stun snapshot (catalog.stun/1) enables `score_stun`.
        if stun is not None and (not isinstance(stun, dict) or stun.get("schema") != "catalog.stun/1"):
            raise ValueError("stun must be a catalog.stun/1 snapshot")
        self.stun = stun
        # #372 (opt-in): the block snapshot (catalog.block/1) enables `score_block`.
        self.block = None
        # #320 (opt-in): the skill buffs snapshot (catalog.skill_buffs/1) lets a build carry `Build.buffs`.
        self.buffs = buffs
        # #332 (opt-in): the flasks snapshot (catalog.flasks/1) lets a build carry `Build.flasks`.
        if flasks is not None:
            from ..catalog import flasks as flask_catalog
            if not isinstance(flasks, flask_catalog.Flasks):
                raise ValueError("flasks must be a catalog.flasks.load() index")
        self.flasks = flasks
        if charges is not None:
            replay.enable_charges(charges)
        if self.mana:
            replay.enable_mana()
        self._drain = {(r["effect_id"], r["level"]): any(c["type_id"] == "ManaPerMinute" for c in r["components"])
                       for r in costs["levels"]}
        # #357: the Ward a skill spends (CostTypes Ward per use, WardPercent of the maximum per use, WardPerMinute)
        self._ward_costs = {}
        for r in costs["levels"]:
            ward = {}
            for c in r["components"]:
                key = {"Ward": "flat", "WardPercent": "percent", "WardPerMinute": "per_s"}.get(c["type_id"])
                if key:
                    ward[key] = ward.get(key, 0) + c["amount"] / (c.get("divisor") or 1)  # WardPerMinute: divisor 60, per second
            if ward:
                self._ward_costs[(r["effect_id"], r["level"])] = tuple(sorted(ward.items()))

    ascendancy = None  # #381 (opt-in): the catalog.ascendancy_rules/1 snapshot, set by `from_client` when given an "ascendancy" hash
    darkness = None  # #311 (opt-in): the catalog.darkness/1 snapshot, set by `from_client` when given a "darkness" hash
    conditions = None  # #343 (opt-in): the catalog.condition_keywords/3 snapshot, set by `from_client` when given a "conditions" hash
    dreamers_wrath = None  # #338 (opt-in): the catalog.dreamers_wrath/1 snapshot (with `rules`), set by `from_client` for a "dreamers_wrath" hash
    granted = None  # #338 (opt-in): the catalog.granted_skills snapshot, set by `from_client` for a "granted" hash
    actions = None  # #345, #353, #361: the catalog.action_stats/1 snapshot, set by `from_client` with the stun, durations or delivery hash
    delivery = None  # #361 (opt-in): the catalog.delivery/1 snapshot, set by `from_client` for a "delivery" hash
    open_skills = None  # #391 (opt-in): a combat.open_skills.Open, set by `from_client` for an "open_skills" hash
    unique_jewels = None  # #380 (opt-in): the catalog.unique_jewels/1 index, set by `from_client` for a "unique_jewels" hash
    jewel_refusal, jewel_report = "", None  # #380: set on the copy that scores a build whose jewels are folded into the passives
    skill_geometry = None  # #361 (opt-in): the catalog.skill_geometry/4 snapshot, set with it (hash "skill_geometry")
    mode = ""  # the name of the mode (`evaluation.modes`), "" for a scorer made option by option
    triggered = None  # #329: the joined catalog.triggered_effects and catalog.event_effects snapshots `score_triggered` reads, set by the standard mode
    movement = None  # #370 (opt-in): the catalog.movement/2 snapshot, set by `from_client` for a "movement" hash

    minion_model = None  # #330 (opt-in): the catalog.minion_model/3 snapshot, set by `from_client` for a "minion_model" hash
    minion_monsters = None  # #330 (opt-in): catalog.minion_monsters, set with it by a "minion_monsters" hash
    minion_skills = None  # #330 (opt-in): catalog.minion_skills, set with it by a "minion_skills" hash

    def score_minions(self, build: Build, enemy: EnemyProfile, scenario):
        """The score of the build's minions with its own hit (#330, opt-in; needs the minions, minion_model, minion_monsters, ailments, elemental and stun
        snapshots). `scenario` is an `evaluation.minion_score.Scenario`. See `evaluation.minion_score`."""
        from . import minion_score
        return minion_score.score_minions(self, build, enemy, scenario)

    def score_dreamers_wrath(self, build: Build, enemy: EnemyProfile, scenario):
        """The rotation of the build's main attack and Dreamer's Wrath, with the explosion of the Herald of Chayula (#338, opt-in; needs the
        Dreamer's Wrath, granted skills, ailments and skill_dot snapshots and a links2 scorer). See `evaluation.dreamers_wrath_score`."""
        from . import dreamers_wrath_score
        return dreamers_wrath_score.score_dreamers_wrath(self, build, enemy, scenario)

    dot_rules = None  # #315 (opt-in): the catalog.dot_rules/1 snapshot, set by `from_client` for a "dot_rules" hash

    def score_dot(self, build: Build, enemy: EnemyProfile, scenario):
        """The hit, its ailments, Withered, Decay and damage over time with the full stat vocabulary (#315). See `evaluation.dot_score`."""
        from . import dot_score
        return dot_score.score_dot(self, build, enemy, scenario)

    debuffs = None  # #378 (opt-in): the catalog.debuffs/1 snapshot, set by `from_client` for a "debuffs" hash

    def score_debuffs(self, build: Build, enemy: EnemyProfile, scenario=None):
        """The score of `build` with the Armour Break, Exposure and other debuffs its hits put on the enemy (#378, opt-in; needs the
        debuffs snapshot). See `evaluation.debuff_score`."""
        from . import debuff_score
        return debuff_score.score_debuffs(self, build, enemy, scenario)

    def score_deployed(self, build: Build, enemy: EnemyProfile, scenario=None, socketed=None):
        """The score of a totem, ballista or trap skill (#333, opt-in; needs the deployables snapshot): `build.skill` is the deployer's
        effect id. See `evaluation.deployed_score`."""
        from . import deployed_score
        return deployed_score.score_deployed(self, build, enemy, scenario, socketed)

    def score_mana(self, build: Build, enemy: EnemyProfile):
        """The dps the build's Mana (and Life, for a skill that costs Life) can pay for over the fight window (#316, opt-in). See
        `evaluation.mana_score`."""
        from . import mana_score
        return mana_score.score_mana(self, build, enemy)

    def score_hit_taken(self, build: Build, enemy: EnemyProfile):
        """The hits to die counted hit by hit with the defence stats that depend on the hit or the state, and the Thorns damage (#316, opt-in).
        An `incoming.SourcedHit` in the enemy profile declares the kind of hit. See `evaluation.hit_taken_score`."""
        from . import hit_taken_score
        return hit_taken_score.score_hit_taken(self, build, enemy)

    support_effects = None  # #379 (opt-in): the catalog.support_effects/2 snapshot, set by `from_client` for a "support_effects" hash

    def score_supported(self, build: Build, enemy: EnemyProfile, scenario):
        """The score of `build` with every stat of its supports that a model reads (#379, opt-in; needs the support effects snapshot).
        `scenario` is an `evaluation.support_score.Scenario`. See `evaluation.support_score`."""
        from . import support_score
        return support_score.score_supported(self, build, enemy, scenario)

    def score_gems(self, build: Build, enemy: EnemyProfile, inputs=None, scenario=None):
        """The score of a build with its gems at the level and quality the client gives them (#373, opt-in; needs the gem levels
        snapshot). `inputs` is a `combat.gem_levels.Inputs`. See `evaluation.gem_score`."""
        from . import gem_score
        return gem_score.score_gems(self, build, enemy, inputs, scenario)

    def score_dot_taken(self, build: Build, enemy: EnemyProfile, scenario=None):
        """The survival of `build` under damage over time, declared or its own (#392, opt-in). See `evaluation.dot_taken_score`."""
        from . import dot_taken_score
        return dot_taken_score.score_dot_taken(self, build, enemy, scenario)

    def score_block(self, build: Build, enemy: EnemyProfile, scenario=None):
        """The community score with block, deflection, evasion caps, Runic Ward and Parry against a declared kind of enemy hit (#372,
        opt-in, `evaluation.block_score`; scenario: a `combat.block.Scenario`). Needs the block, conditions and stun snapshots."""
        from . import block_score
        return block_score.score_block(self, build, enemy, scenario)

    def score_on_block(self, build: Build, enemy: EnemyProfile, scenario=None, uptime=None):
        """`score_block` with the charges, conditions, Shock and bonuses its blocks and parries give (#372, opt-in,
        `evaluation.on_block_score`; uptime: a `combat.uptime.Scenario`). Needs the uptime snapshot too; the Shock the elemental one."""
        from . import on_block_score
        return on_block_score.score_on_block(self, build, enemy, scenario, uptime)

    def score_banner(self, build: Build, enemy: EnemyProfile, banner, scenario=None):
        """The dps of an attack build that places `banner` (a `combat.buffs.BuffSkill`) whenever its Glory is there (#333, opt-in; needs the
        skill buffs snapshot). See `evaluation.banner_score`."""
        from . import banner_score
        return banner_score.score_banner(self, build, enemy, banner, scenario)

    curse_warcry = None  # #368 (opt-in): the catalog.curse_warcry/4 snapshot, set by `from_client` for a "curse_warcry" hash

    def score_curses(self, build: Build, enemy: EnemyProfile, scenario=None):
        """The score of `build` with the duration, activation delay, casting time and uptime of its curses and their enemy effects (#368, opt-in;
        needs the curse and warcry and the skill buffs snapshots). See `evaluation.curse_warcry_score`."""
        from . import curse_warcry_score
        return curse_warcry_score.score_curses(self, build, enemy, scenario)

    def score_warcry(self, build: Build, enemy: EnemyProfile, scenario):
        """The score of `build` with a warcry it uses: Power counted in the declared layout, empowered uses, warcry speed and cooldown and the
        rotation (#368, opt-in; needs the curse and warcry snapshot). See `evaluation.curse_warcry_score`."""
        from . import curse_warcry_score
        return curse_warcry_score.score_warcry(self, build, enemy, scenario)

    held_buffs = None  # #351 (opt-in): the catalog.held_buffs/1 snapshot, set by `from_client` for a "held_buffs" hash

    def score_held_buffs(self, build: Build, enemy: EnemyProfile, scenario=None):
        """The score of `build` with its Archon buffs, its timed, stacking and staged buff skills and its event supports (#351, opt-in; needs
        the held buffs snapshot). See `evaluation.held_buffs_score`."""
        from . import held_buffs_score
        return held_buffs_score.score_held_buffs(self, build, enemy, scenario)

    def score_mark(self, build: Build, enemy: EnemyProfile, scenario):
        """The score of `build` with a mark it keeps on the target (#368, opt-in; needs the curse and warcry snapshot). See `evaluation.mark_score`."""
        from . import mark_score
        return mark_score.score_mark(self, build, enemy, scenario)

    def score_cursed(self, build: Build, enemy: EnemyProfile, scenario):
        """The score of `build` under curses on the player (#368, opt-in; needs the curse and warcry snapshot). See `evaluation.self_curse_score`."""
        from . import self_curse_score
        return self_curse_score.score_cursed(self, build, enemy, scenario)

    def score_eclipse(self, build: Build, enemy: EnemyProfile, scenario):
        """The score of `build` weighted by its Eclipse uptime (#311, opt-in; needs the darkness snapshot). See `evaluation.eclipse_score`."""
        from . import eclipse_score
        return eclipse_score.score_eclipse(self, build, enemy, scenario)

    resources = None  # #375 (opt-in): the catalog.resources/1 snapshot, set by `from_client` for a "resources" hash

    def score_resources(self, build: Build, enemy: EnemyProfile, scenario):
        """The score of `build` with Glory, Combo, Infusions or Darkness modelled (#375, opt-in; needs the resources snapshot; a skill
        that is a buff also the buffs one). See `evaluation.resource_score`."""
        from . import resource_score
        return resource_score.score_resources(self, build, enemy, scenario)

    def score_movement(self, build: Build, enemy: EnemyProfile, scenario):
        """The damage of `build` over a declared route, with the time it takes to move (#370, opt-in; needs the movement, uptime and
        conditions snapshots). `scenario` is a `combat.movement.Scenario`. See `evaluation.movement_score`."""
        from . import movement_score
        return movement_score.score_movement(self, build, enemy, scenario)

    def _refused(self, reasons, **extra):
        return Score("refused", tuple(reasons), False, threshold=self.threshold, rule=self.rule, pins=self.pins, **extra)

    def _gaps(self, build, unchecked=()):
        out = blast_score.report(self, build, None if self.open_skills is None else self.open_skills.gaps(build.skill, build.part, build.skill_level, open_skills_module.object_lasts(self, build)))
        if out is not None and (build.skill, build.part) in self.replay.always_hits:
            out = {**out, "unread": [s for s in out["unread"] if s != client_hits.ALWAYS_HIT]}
        if self.mode and out is not None:
            missing = self.replay.unsettled(HitRequest(0, build.skill, build.skill_level, "target", part=build.part, charges=build.charges,
                                                       triggered_us=build.triggered_us, hand=build.hands[0] if build.hands else None))
            if missing:
                out["not_covered"] = refusals_module.not_covered(build.skill, missing)
            out = weapon_score.report(self, build, repeat_score.report(self, build, out))
        if unchecked:
            out = {**(out or {}), "unchecked": sorted(unchecked)}
        return out

    def _finish(self, score):
        return Score(**{**score.__dict__, "digest": content_hash(Score(**{**score.__dict__, "digest": ""}).as_dict())})

    def _mana(self, build, d, strikes, rate, mom, flags, declared=()):
        """Mana pool, regeneration and sustain of the build (opt-in, `combat.mana_model`): reported, never a refusal. strikes: as `_leech`."""
        from .mana_score import skill_cost
        got = modifiers.collect(self.passives, self.gear, self.weapons, tuple(build.nodes), tuple(build.items), scope="all",
                                jewels=tuple(build.jewels), jewel_index=self.replay.jewel_index,
                                **modifiers.options_of(self.passives, build.class_name, build.ascendancy))
        opts = modifiers.options_of(self.passives, build.class_name, build.ascendancy)
        raw = mana_model.raw_stats(self.passives, self.gear, tuple(build.nodes), tuple(build.items), **opts)
        raw = list(raw) + [tuple(r) for r in build.extra_stats]
        attack = "Attack" in self.replay._tags[build.skill]
        bound, n = strikes[0][2], len(strikes)
        lands = Fraction(bound.strikes) * self._hits(build)  # hits of one use, which pays its cost once
        _, _, paid = skill_cost(self, build, bound, flags, declared)
        out = mana_model.report(self.rules, d["Mana"], got.rows, raw, flags, paid=bound.amount, cost=paid,
                                drain_per_minute=bound.rate_per_minute or 0, rate=rate, attack=attack,
                                physical_per_use=lands * sum(dict(b.after).get("physical", Fraction(0)) for _, b, _ in strikes) / n, hits=lands,
                                hit_pct=sum(Fraction(b.hit_pct or 0) for _, b, _ in strikes) / n,
                                conditions=build.conditions, counts=dict(build.counts))
        return {**{k: _sig(v) if isinstance(v, float) else v for k, v in out.items()}, "mind_over_matter": mom}

    def _leech(self, build, d, strikes, rate, flags, extra_raw=(), sustained=None):
        """(report, rates per second) of leech, regeneration and recovery on hit and on kill (opt-in, `combat.leech`, #354). strikes: the hands
        that strike in turn, ((slot or None, hit breakdown, bound skill), ...); the report is the mean of theirs at `rate` uses per second."""
        opts = modifiers.options_of(self.passives, build.class_name, build.ascendancy)
        raw = mana_model.raw_stats(self.passives, self.gear, tuple(build.nodes), tuple(build.items), **opts) + list(extra_raw)
        raw += [tuple(r) for r in build.extra_stats]
        scn = self.leech_scenario
        if sustained is not None:
            raw, scn = sustained.raw + list(extra_raw), replace(scn, kill_rate=sustained.kill_rate)
        scn = replace(scn, enemy_level=build.enemy_level if build.enemy_level is not None else scn.enemy_level,
                      rarity=build.rarity if build.rarity != "Normal" else scn.rarity)
        assumed = bool(self.mode) and scn.enemy_level is None
        if assumed:  # no level is declared: the highest one resists leech most, so the recovery is a lower bound
            scn = replace(scn, enemy_level=len(self.leech["leech_resistance"]))
        scope = "attack" if "Attack" in self.replay._tags[build.skill] else "spell"
        reps = []
        for hand, b, bound in strikes:
            landed = float(rate * bound.strikes * self._hits(build) * Fraction(b.hit_pct or 0, 100))
            # The expected hit of the breakdown mixes normal and critical hits; the leech caps each apart, so split it: the critical hit is the
            # normal hit times the crit multiplier (the enemy's mitigation of the larger hit is not redone).
            crit = Fraction(b.crit_pct) / 100
            base = 1 + crit * (Fraction(b.crit_multiplier) - 1)
            normal = {t: v / base for t, v in b.after}
            crit_hit = {t: v * Fraction(b.crit_multiplier) for t, v in normal.items()}
            reps.append(leech_module.report(
                self.leech, raw, {"life": d["Life"], "mana": d["Mana"], "energy_shield": d["EnergyShield"]}, normal, landed, float(crit), scope,
                build.level, scn, flags, hand or "Weapon 1", crit_after=crit_hit,
                adjust=None if sustained is None else sustained.adjust(float(rate))))
        rep = reps[0] if len(reps) == 1 else leech_module.mean(reps)
        if assumed:
            rep = {**rep, "scenario": {**rep["scenario"], "enemy_level_assumed": True}}
        per = rep["per_second"]
        rates = {"life": per["life"], "mana": per["mana"], "energy_shield": per["energy_shield"]}
        return rep, rates

    @staticmethod
    def _hits(build):
        """Hits of one use on the target: `Build.hits_per_use` times those the supports add (#379)."""
        return build.hits_per_use * (build.support_effects.hits if build.support_effects is not None else 1)

    @staticmethod
    def _plain(x):
        """A report with floats to 12 significant digits and keys as text."""
        if isinstance(x, dict):
            return {(k if isinstance(k, str) else "/".join(k)): ClientScorer._plain(v) for k, v in x.items()}
        if isinstance(x, (list, tuple, set, frozenset)):
            return [ClientScorer._plain(v) for v in (sorted(x) if isinstance(x, (set, frozenset)) else x)]
        return _sig(x) if isinstance(x, float) else x

    def _flask_report(self, build, stats=None):
        """#332: the `combat.flasks` report of the build's worn flasks and charms. The rest of the build's stats (nodes, worn mods, jewels)
        are the global flask stats."""
        scenario = build.flask_scenario if build.flask_scenario is not None else flask_module.Scenario()
        rows = tuple(self.raw_stats(build)) if stats is None else tuple(stats)
        scenario = replace(scenario, stats=tuple(scenario.stats) + rows)
        if self.sustain is not None:
            return sustain_score.flask_report(self, build, scenario, rows)
        return flask_module.report(self.flasks, tuple(build.flasks), scenario)

    @staticmethod
    def _flask_summary(rep, tl):
        def row(r):
            return {"slot": r["slot"], "name": r["name"], "kind": r["kind"], "uses_per_s": _sig(r["uses_per_s"]),
                    "use_basis": r["use_basis"], "effect_uptime": _sig(r["effect_uptime"]), "charges_used": r["charges_used"],
                    "max_charges": r["max_charges"], "duration_s": _sig(r["duration_s"])}
        return {"schema": flask_module.SCHEMA, "items": [row(r) for r in rep["flasks"]], "charm_slots": rep["charm_slots"],
                "life_per_s": _sig(rep["rates"]["life_per_s"]), "mana_per_s": _sig(rep["rates"]["mana_per_s"]),
                "uptime": {k: _sig(v) for k, v in rep["uptime"].items()}, "refused": [list(x) for x in rep["refused"]],
                "died_at_s": None if tl["died_at_s"] is None else _sig(tl["died_at_s"]), "life_left": _sig(tl["life_left"]),
                "declared": rep["declared"]}

    def _buff_mixture(self, build, enemy, scenario, community):
        """#320: the time average over the joint states of the buff skills (`combat.buffs.states`), each state scored by `score_uptime`
        with its buffs held on; None when every buff is always on (then nothing is mixed)."""
        from ..combat import buffs as buffs_module
        try:
            joint = buffs_module.states(self.buffs, tuple(build.buffs), self._buff_raw(build))
        except ValueError as exc:
            return UptimeScore(community, None, (), {}, (), (str(exc),), 0)
        if len(joint) == 1 and joint[0].buffs == tuple(build.buffs):
            return None
        total, parts, n = 0.0, [], 0
        for st in joint:
            sub = self.score_uptime(replace(build, buffs=st.buffs), enemy, scenario)
            if sub.weighted_dps is None:
                return UptimeScore(community, None, (), {}, (), tuple(f"buff state {st.label}: {r}" for r in sub.reasons), 0)
            total += st.probability * sub.weighted_dps
            n += sub.states
            parts.append({"state": st.label, "probability": _sig(st.probability), "weighted_dps": sub.weighted_dps})
        last = sub
        return UptimeScore(community, _sig(total), last.conditions, last.charges, last.not_modelled, (), n,
                           declared_supports=last.declared_supports, buff_states=tuple(parts))

    def _buff_raw(self, build):
        """The build's raw stats (nodes, worn mods): they size remnant and curse effect, the flame supply and the curse limit."""
        opts = modifiers.options_of(self.passives, build.class_name, build.ascendancy)
        try:
            raw = mana_model.raw_stats(self.passives, self.gear, tuple(build.nodes), tuple(build.items), **opts)
        except KeyError as exc:
            raise ValueError(f"item mod {exc} is not in the gear index") from None
        return raw

    def _empty_charm_slots(self, build, raw):
        """Charm slots (the stats of the build, capped by the client's limit) less the charms worn; None when the flask model cannot tell."""
        slots = sum(v for _, st, v in raw if st in ("num_charm_slots", "local_additional_charm_slots"))
        if dict(build.spirit_inputs).get("tribute", 0) >= 100:
            slots += sum(v for _, st, v in raw if st == "num_charm_slots_+_if_you_have_at_least_100_tribute")
        worn = 0
        if build.flasks:
            if self.flasks is None:
                return None
            try:
                worn = sum(1 for r in flask_module.report(self.flasks, tuple(build.flasks))["flasks"] if r["kind"] == "charm")
            except (ValueError, KeyError):
                return None
        cap = None if self.flasks is None else self.flasks.charge_rules.get("charm_slots_cap")
        return max((slots if cap is None else min(slots, cap)) - worn, 0)

    def _spirit(self, build, d):
        """#351: the Spirit pool of the build and the reservation of its persistent skills (`combat.spirit`): the explicit `Build.reservations`
        and the skills of `Build.buffs` that reserve Spirit in the client (the others are listed as reserving nothing)."""
        raw = self._buff_raw(build)
        taken, _ = class_base.reward_rows(self.index, build.rewards)
        info = spirit_module.pool(self.spirit, raw, taken, tuple(build.items), d["attributes"],
                                  "no_spirit" in d.get("keystones", {}).get("flags", ()), level=build.level, life=d["Life"],
                                  armour=self.armour, empty_charm_slots=self._empty_charm_slots(build, raw),
                                  declared=dict(build.spirit_inputs))
        listed = {r.effect for r in build.reservations}
        auto, free = [], []
        for b in build.buffs:
            eff = self.spirit["effects"].get(b.effect)
            if b.effect in listed:
                continue
            if eff is None or eff["support"] or not eff["levels"] and not eff["stats"]:
                free.append(b.effect)
            else:
                auto.append(spirit_module.Reserve(b.effect, b.level, b.supports))
        report = spirit_module.resolve(self.spirit, tuple(build.reservations) + tuple(auto), raw, info, self.minions, max_life=d["Life"],
                                       quality=self.auras["quality"] if self.auras is not None else None)
        report["buff_skills_without_reservation"] = free
        return report

    def _buff_uptimes(self, build):
        """#351: {effect: share of time on} of the buff skills that are not always on (a declared uptime, or a rate of a timed buff), from
        `combat.buffs.states` of each buff alone, as the buff states of `score_uptime` weight the hit."""
        from ..combat import buffs as buffs_module
        raw, out = self._buff_raw(build), {}
        for b in build.buffs:
            u = sum(st.probability for st in buffs_module.states(self.buffs, (b,), raw) if st.buffs)
            if abs(u - 1) > 1e-12:  # a stacking buff (the Flames) is held in every state
                out[b.effect] = u
        return out

    def _aura_report(self, build, aura, d):
        """#351 (opt-in): what the buff skills changed beyond the hit, and the Presence radius of the build."""
        from ..combat import aura_effects
        raw = self.raw_stats(build)
        out = {"schema": aura_effects.SCHEMA, "presence": aura_effects.presence(self.auras, raw, dict(build.spirit_inputs).get("tribute", 0)),
               "effect_on_self_increase": aura_effects.effect_on_self(raw)[1], "routes": [], "total_energy_shield": 0}
        if aura is not None:
            routes = [dict(r) for r in aura.report]
            for r in routes:
                if (r.get("route") or "").startswith("recovery") and self.leech is None:
                    r["route"], r["why"] = None, "needs the leech model (leech=)"
                if (r.get("route") or "").startswith("Energy Shield") and "es_to_mana" in d.get("keystones", {}).get("flags", ()):
                    r["route"], r["why"] = None, "Eldritch Battery: the build has no Energy Shield"
            out["routes"] = routes
            out["total_energy_shield"] = 0 if "es_to_mana" in d.get("keystones", {}).get("flags", ()) else aura.total_energy_shield
        return out

    def _resolve_buffs(self, build):
        """The `combat.buffs.Applied` of the build's buff skills."""
        from ..combat import buffs as buffs_module, held_buffs as held_module
        flat = sorted({b.effect for b in build.buffs if b.quality and (self.held_buffs is None or b.effect not in held_module.QUALITY_READ)})
        if flat:
            raise ValueError(f"{flat}: the quality of these gems is not covered yet")
        raw = self._buff_raw(build)
        effect = None
        if self.auras is not None:  # #351: "increased effect of Buffs on you" multiplies the magnitudes (KeywordPopups BuffEffect)
            from ..combat import aura_effects
            effect = aura_effects.effect_on_self(raw)
        return buffs_module.resolve(self.buffs, tuple(build.buffs), raw, build.rarity, build.enemy_level, tuple(build.curses),
                                    effect_on_self=effect)

    @staticmethod
    def _buff_report(applied, build):
        return {"schema": "combat.buffs/1", "rarity": build.rarity, "skills": list(applied.report),
                "rows": [[r["source"], r["name"], r["kind"], r["value"], list(r["requires"])] for r in applied.rows],
                "gain": [list(g) for g in applied.gain], "enemy_resistance_points": [[k, str(v)] for k, v in applied.enemy]}

    def _uptime_stats(self, build, scenario, snap):
        """[(source, stat id, value)] the build has: nodes, worn mods (the gear index, else the snapshot's Mods to Stats by mod id),
        socketed soul cores (`item["soul_cores"]`, base item ids), the supports' constant stats, and the scenario's own."""
        opts = modifiers.options_of(self.passives, build.class_name, build.ascendancy)
        stats = mana_model.raw_stats(self.passives, self.gear, tuple(build.nodes), (), **opts)
        missing = []
        known = (self.conditions or {}).get("augment_types", {})  # #357: a client augment without a charge stat adds none, it does not refuse
        for item in build.items:
            for mod in item["mods"]:
                mid, vals = mod["mod_id"], mod.get("values") or ()
                if mid in self.gear:
                    stats += [(f"item:{item['slot']}:{mid}", st, v) for (st, _), v in zip(self.gear[mid]["stats"], vals)]
                elif mid in snap["mods"]:
                    rows = snap["mods"][mid]
                    stats += [(f"item:{item['slot']}:{mid}", st, vals[i] if len(vals) == len(rows) else rng[0])
                              for i, (st, rng) in enumerate(rows)]
                else:
                    missing.append(f"mod {mid} is in neither the gear index nor the charge sources snapshot")
            for core in item.get("soul_cores", ()):
                if core not in snap["soul_cores"] and core not in known:
                    missing.append(f"soul core {core} has no charge stats in the snapshot (unknown or not a charge core)")
                stats += [(f"soul_core:{core}", st, v) for st, v in snap["soul_cores"].get(core, ())]
        for effect in [e for e, _ in build.supports] + list(scenario.supports):
            stats += [(f"support:{effect}", st, v) for st, v in snap["supports"].get(effect, ())]
        stats += granted_buffs.of(self, build)
        return stats + [(f"declared:{label}", st, v) for st, v, label in scenario.stats], missing

    def _declared_supports(self, build, scenario, snap):
        """The supports named in the scenario, as declared: their charge stats from the client, and why they are not checked."""
        return [{"effect": e, "declared": True, "charge_stats": [list(x) for x in snap["supports"].get(e, ())],
                 "in_build_supports": e in [x for x, _ in build.supports],
                 "checked": False, "why": "the build lists only the supports the hit model reads, so a declared support cannot be "
                 "checked against the skill's sockets or its tags"} for e in scenario.supports]

    def _consuming_uptime(self, build, enemy, scenario, snap, community, stats, enabled, bow, declared_supports, axe=False):
        """A skill that consumes charges (`Build.charges` is the community method): the charges a use actually gets.

        Per charge count n in 0..maximum the skill is scored with ChargeMethod(n): that gives the use rate, the damage of a use, the
        strikes and the crit chance at that count. The count at the start of a use is a Markov chain over 0..maximum
        (`combat.uptime.consume_chain`, solved exactly): a use removes the charges, except that with the skip chance it keeps them
        all (the client text: the skill "still counts as consuming them"), and the generators add charges over the use: a trial per
        strike for hit and crit triggers, time for the others. The weighted dps is total damage over total time in the stationary
        distribution. Declared: a fixed count (`Scenario.charges`) is used as the count of every use; the cannot consume flag
        means the skill gets no charge effect (its dps is the count 0 one) while charges still build up. Other conditions keep
        the build's declared values. #363: with the Rage rules (a `/4` snapshot) an Attack's weighted dps carries the expected Rage
        multiplier, Rage from the landed hits of the stationary uses and the enemy's hits."""
        from ..combat import uptime as up
        method = build.charges
        ctype = community.charges["charge_type"].lower()

        def at(n):
            probe = {}
            out = self._score(replace(build, charges=charges_module.ChargeMethod(method.method, n)), enemy, probe)
            return out, probe

        def streams_for(out, probe):
            rates = up.trigger_rates(float(out.rate), out.hit_pct, probe["crit_pct"], probe["melee"], scenario,
                                     enemy.hit.hit_rate, bow, enabled, per_hit=float(out.rate))
            return up.charge_state(ctype, stats, snap, rates, scenario)
        first, probe = at(0)
        if first.status != "scored":
            return UptimeScore(community, None, (), {}, (), ("uptime base score refused: " + "; ".join(first.reasons),), 0)
        state = streams_for(first, probe)
        keep, cannot, skip_parts = up.skip_consume(stats, snap, ctype)
        top = state.maximum
        if top > 30:
            return UptimeScore(community, None, (), {}, (), (f"{ctype} charge maximum {top} is above the model bound 30",), 0)
        scored, states = [first], [state]
        for n in range(1, top + 1):
            out, pr = at(n)
            if out.status != "scored":
                return UptimeScore(community, None, (), {}, (), (f"count {n} was not scored: " + "; ".join(out.reasons),), n)
            scored.append(out)
            states.append(streams_for(out, pr))  # the crit chance (and so the crit generators) can depend on the count
        times = [1.0 / float(o.rate) for o in scored]
        declared_count = scenario.charges.get(ctype)
        info = {"charge": ctype, "maximum": top, "keep_charges_pct": _sig(keep * 100), "cannot_consume": cannot,
                "skip_consume": [list(x) for x in skip_parts], "assumed_charges": method.charges,
                "skip_consume_model": 'per use, all or nothing (client text: "Skills have X% chance to not remove Charges but '
                                      'still count as consuming them")',
                "declared_supports": declared_supports}
        if declared_count is not None:
            pi = [0.0] * (top + 1)
            pi[declared_count] = 1.0
            info["count_basis"] = f"declared: {declared_count} {ctype} charges on every use (Scenario.charges)"
        else:
            pi = up.consume_chain(top, keep, state.duration_s,
                                  lambda k: (states[k].streams, scored[k].charges["strikes"], times[k]), state.more_pct)
            info["count_basis"] = "steady state of the generators of the build"
        held = sum(k * p for k, p in enumerate(pi))
        used = [0.0] * (top + 1) if cannot else pi  # cannot consume: no use gets a charge effect
        if cannot:
            used[0] = 1.0
        cycle = sum(p * t for p, t in zip(used, times))
        damage = sum(p * float(o.damage) for p, o in zip(used, scored))
        weighted = damage / cycle
        rage_out = None
        if "rage" in snap:  # #363: Rage is independent of the charge count in the model: the expected multiplier
            from ..combat import rage as rage_module
            attack = "Attack" in self.replay.skill_tags(build.skill)
            landed = sum(p * o.charges["strikes"] * float(o.hit_pct) / 100 for p, o in zip(used, scored)) / cycle
            declared = scenario.counts.get("rage")
            rage_facts = rage_module.facts_of(self.replay, self.weapons, build, scenario, stats, 1.0 / cycle)
            refused = rage_module.refusal(stats, rage_facts)
            if refused:
                return UptimeScore(community, None, (), {}, (), (refused,), 0)
            rs = rage_module.state(stats, snap, landed, float(enemy.hit.hit_rate or 0) if scenario.enemy_hits else 0.0, attack,
                                   probe["melee"], axe, None if declared is None else declared[0],
                                   rage_facts)
            effect = attack and not rs.druidic and rs.basis in ("sources", "declared")
            if effect:
                weighted *= rs.expected_multiplier()
            if effect or rs.basis == "sources":
                rage_out = {**rs.as_dict(), "attack": attack, "effect_weighted": bool(effect)}
        info.update({"charges_per_use": _sig(sum(k * p for k, p in enumerate(used))), "charges_held": _sig(held),
                     "distribution": [_sig(p) for p in pi], "uses_per_s": _sig(1.0 / cycle), "damage_per_use": _sig(damage),
                     "community_dps": _sig(float(community.dps)), "weighted_dps": _sig(weighted),
                     "by_charges": [{"charges": k, "strikes": o.charges["strikes"], "uses_per_s": _sig(float(o.rate)),
                                     "damage_per_use": _sig(float(o.damage)), "dps": _sig(float(o.dps))}
                                    for k, o in enumerate(scored)],
                     "model": "steady state of the charges at the start of a use; see docs/specs/condition-uptime.md"})
        shown = state.as_dict()
        shown.update(distribution=info["distribution"], average=info["charges_held"], at_least_one=_sig(1 - pi[0]),
                     at_maximum=_sig(pi[-1]))
        return UptimeScore(community, _sig(weighted), (), {ctype: shown}, (), (), top + 1, info,
                           declared_supports=tuple(declared_supports), rage=rage_out)

    def score_dot_uptime(self, build: Build, enemy: EnemyProfile, scenario, uptime) -> "UptimeScore":
        """`score_dot` weighted by the uptime of the build's conditions and counts (`score_uptime`): one state of the build moves the hit, its
        ailments and the damage over time together. scenario: `combat.dot_rules.Scenario`; uptime: `combat.uptime.Scenario`."""
        return self.score_uptime(build, enemy, uptime, lambda b, e: self.score_dot(b, e, scenario))

    def score_uptime(self, build: Build, enemy: EnemyProfile, scenario, scored=None) -> "UptimeScore":
        """The community score of `build` and its uptime-weighted score (#309, opt-in; needs the charge sources snapshot).

        community: `score(build)` as given (its conditions and counts are the declared, charges-assumed method). weighted: the
        time average of the score over the states of the build's conditions, each with an uptime from the build's own
        sources and the scenario (`combat.uptime`). A build with a charge method is refused (consumption is not modelled).
        scored: the score of one state, (build, enemy) -> a result with status, reasons and dps (default: the community score)."""
        from ..combat import uptime as up
        if scored is None:
            scored = self._score
        elif build.charges is not None or build.buffs:
            return UptimeScore(self.score(build, enemy), None, (), {}, (), ("a charge method or skill buffs with another score per state: not modelled",), 0)
        snap = self.uptime
        if snap is None:
            raise ValueError("score_uptime needs the charge sources snapshot (uptime=, catalog.charge_sources)")
        community = self.score(build, enemy)
        if community.status != "scored":
            return UptimeScore(community, None, (), {}, (), ("community score refused",), 0)
        if build.buffs and self.buffs is not None:
            mixed = self._buff_mixture(build, enemy, scenario, community)
            if mixed is not None:
                return mixed
        stats, missing = self._uptime_stats(build, scenario, snap)
        if missing:
            return UptimeScore(community, None, (), {}, (), tuple(missing), 0)
        asked_build, asked_scenario = build, scenario  # as the caller gave them: the flask inputs are worked out again with derived kills
        try:
            build, scenario, flask_rep = self._flask_inputs(build, scenario, stats)
        except ValueError as exc:
            return UptimeScore(community, None, (), {}, (), ("flasks: " + str(exc),), 0)
        enabled = up.enabled_triggers(stats, snap)
        declared_supports = self._declared_supports(build, scenario, snap)
        weapon = next((w for w in self.weapons if any(i.get("base_id") == w["base_id"] and i.get("slot") == "Weapon 1"
                                                      for i in build.items)), None)
        bow = weapon is not None and weapon["class_id"] == "Bow"
        if build.charges is not None:
            axe = weapon is not None and weapon["class_id"] in ("One Hand Axe", "Two Hand Axe")
            return self._consuming_uptime(build, enemy, scenario, snap, community, stats, enabled, bow, declared_supports, axe)
        probe = {}
        with modifiers.record_requires() as asked:
            base = self._score(replace(build, conditions=frozenset(), counts={}, flask_active=False), enemy, probe)
            if scored != self._score and base.status == "scored":
                scored(replace(build, conditions=frozenset(), counts={}, flask_active=False), enemy)  # the wordings its own rows ask for
        if base.status != "scored":
            return UptimeScore(community, None, (), {}, (), ("uptime base score refused: " + "; ".join(base.reasons),), 0)
        recently = snap["recently_seconds"]
        for w in scenario.declared:
            info = up.classify(w, recently)
            if info is not None and (info[0] == "count" or modifiers.is_counted(w)):
                return UptimeScore(community, None, (), {}, (), (
                    f"{w!r}: a counted wording has no uptime; declare the charge count (Scenario.charges)",), 0)
        row_words = set(asked)  # conditions a row asks for that would otherwise apply (counted ones included), as `bucket` saw them
        hit_rate = enemy.hit.hit_rate
        if scenario.derive_kills:
            try:
                scenario = self._derive_kills(build, scenario, base)
            except ValueError as exc:
                return UptimeScore(community, None, (), {}, (), (str(exc),), 0)
            if flask_rep is not None and asked_build.flask_scenario is None:
                # The derived kills give flask charges: the flask report, its events and the survival of the base score follow them. The kill
                # rate itself stays the one of the first base score (no flask effect counts in it).
                build, scenario, flask_rep = self._flask_inputs(asked_build, replace(
                    asked_scenario, kill_rate=scenario.kill_rate, derive_kills=False, kill_basis=scenario.kill_basis), stats)
                probe = {}
                base = self._score(replace(build, conditions=frozenset(), counts={}, flask_active=False), enemy, probe)
                if base.status != "scored":
                    return UptimeScore(community, None, (), {}, (), ("uptime base score refused: " + "; ".join(base.reasons),), 0)
        facts = self._condition_facts(build, enemy, scenario, base, probe, stats, flask_rep)
        rates = up.trigger_rates(float(base.rate), base.hit_pct, probe["crit_pct"], probe["melee"], scenario, hit_rate, bow, enabled,
                                 facts=facts)
        states = {t: up.charge_state(t, stats, snap, rates, scenario) for t in up.TYPES}
        rage_state = None
        attack = "Attack" in self.replay.skill_tags(build.skill)
        if "rage" in snap:
            # #363: Rage from the build's sources (combat.rage). The hit stream is the skill's landed hits, the hits taken the enemy's.
            from ..combat import rage as rage_module
            axe = weapon is not None and weapon["class_id"] in ("One Hand Axe", "Two Hand Axe")
            declared = scenario.counts.get("rage")
            rage_facts = rage_module.facts_of(self.replay, self.weapons, build, scenario, stats, float(base.rate))
            refused = rage_module.refusal(stats, rage_facts)
            if refused:
                return UptimeScore(community, None, (), {}, (), (refused,), 0)
            rage_state = rage_module.state(stats, snap, rates["hit"].events, rates.get("hit_taken", up.NONE).events, attack,
                                           probe["melee"], axe, None if declared is None else declared[0],
                                           rage_facts)
            states["rage"] = rage_state
        known = {}
        # Matching is verbatim: a counted row asks for the game's wording ("per Frenzy Charge") or, from a v3 support, its stat id words.
        counted = {f"per {t.capitalize()} Charge" for t in up.TYPES} | {f"per {t} charge" for t in up.TYPES}
        for w in sorted(row_words | counted):
            # #363: a Rage wording reads the Rage count when the snapshot has the Rage rules (and no Druidic Rage keystone); otherwise it
            # stays what `classify` makes of it (the declared count of #357)
            info = up.classify_rage(w) if rage_state is not None and not rage_state.druidic else None
            if info is None:
                info = up.classify(w, recently)
            if info is not None:
                known[w] = (info, up.evaluate_condition(w, info, states, rates, scenario, hit_rate, enemy.window_s, recently, facts))
        held = frozenset(w for w in build.conditions if w not in known)  # conditions the model does not read keep the declared value
        kept = {w: n for w, n in dict(build.counts).items() if w not in known}  # and so do counts
        # The inherent Rage effect (more Attack damage per Rage) applies to an Attack with a Rage source.
        rage_effect = rage_state is not None and attack and not rage_state.druidic and rage_state.basis in ("sources", "declared")
        if rage_effect and scored != self._score:  # Rage is more damage of the hits only, and it moves ailment chance too
            return UptimeScore(community, None, (), {}, (), ("the inherent effect of Rage with another score per state: not modelled",), 0)

        unscored = []

        def evaluate(conditions, counts):
            counts = {**kept, **dict(counts)}
            effective = counts.pop(RAGE_KEY, None)
            out = scored(replace(build, conditions=conditions, counts=counts, flask_active=False), enemy)
            if out.status != "scored":
                unscored.append((tuple(sorted(conditions)), tuple(sorted(counts.items())), "; ".join(out.reasons)))
                return Fraction(0)
            if effective is not None:  # #363: Rage grants more Attack damage per Rage (KeywordPopups `Rage`)
                return out.dps * (100 + Fraction(rage_state.more_per_rage_pct) * effective) / 100
            return out.dps

        # A counted wording no row asks for changes nothing: drop it so it adds no states.
        relevant = {w: v for w, v in known.items()
                    if w in row_words or (v[0][0] == "count" and evaluate(held, {w: 1}) != evaluate(held, {w: 0}))}
        rage_axis = rage_effect and any(len(v[0]) > 1 and v[0][1] == "rage" for v in relevant.values())
        if rage_axis:  # a Rage row and the inherent effect read the same count: one axis
            relevant[RAGE_KEY] = (("count", "rage", 1), up.Condition(RAGE_KEY, "count", None, rage_state.basis, {}))
        try:
            value, n = up.weighted(evaluate, relevant, states, held)
        except ValueError as exc:
            return UptimeScore(community, None, (), {}, (), (str(exc),), 0)
        if rage_effect and not rage_axis:  # Rage is independent of the other conditions: the expected multiplier
            value = value * rage_state.expected_multiplier()
        relevant.pop(RAGE_KEY, None)
        if unscored:
            reasons = tuple(f"a condition state was not scored ({len(unscored)}): {unscored[0][2]}" for _ in (0,))
            return UptimeScore(community, None, (), {}, (), reasons, n)
        used = {v[0][1] for v in relevant.values() if v[0][0] in ("count", "max", "have", "none")}
        used |= {v[0][2] for v in relevant.values() if v[0][0] == "recent" and v[0][1] in ("gain", "consume")}
        used.discard("rage")
        rage_out = None
        if rage_state is not None and (rage_effect or rage_state.basis != "no source"
                                       or any(len(v[0]) > 1 and v[0][1] == "rage" for v in relevant.values())):
            rage_out = {**rage_state.as_dict(), "attack": attack, "effect_weighted": bool(rage_effect)}
        flask_out = None
        if flask_rep is not None:
            # The survival with each effect scaled by its uptime (an average): the effect rows of items and passives are weighted above.
            avg = self._score(replace(build, flask_active={"flask": flask_rep["uptime"]["any"], "charm": flask_rep["uptime"]["charm"]}), enemy)
            flask_out = {"uptime": {k: _sig(v) for k, v in flask_rep["uptime"].items()},
                         "events": {k: _sig(v) for k, v in flask_module.uptime_inputs(flask_rep)[0].items()},
                         "average_survival": avg.survival if avg.status == "scored" else None,
                         "refused": [list(x) for x in flask_rep["refused"]]}
        sustained = None
        if self.sustain is not None:
            def ask(w, scn):
                info = (up.classify_rage(w) if rage_state is not None and not rage_state.druidic else None) or up.classify(w, recently)
                live = up.trigger_rates(float(base.rate), base.hit_pct, probe["crit_pct"], probe["melee"], scn, hit_rate, bow, enabled, facts=facts)
                if info is not None and info[:2] == ("count", "rage") and rage_state is not None:  # the mean of the whole counts per N Rage
                    mean = sum(p * (rage_state.effective(k) // info[2]) for k, p in enumerate(rage_state.dist))
                    return up.Condition(w, "count", None, rage_state.basis, {"count": float(mean)})
                return None if info is None else up.evaluate_condition(w, info, states, live, scn, hit_rate, enemy.window_s, recently, facts)
            sustained = sustain_score.average(self, build, enemy, scenario, flask_rep,
                                              {} if flask_rep is None else flask_module.uptime_inputs(flask_rep)[0], ask, rates,
                                              asked_build.flask_scenario is not None)
        return UptimeScore(community, _sig(value), tuple(c.as_dict() for _, c in relevant.values()),
                           {t: states[t].as_dict() for t in sorted(used)}, tuple(sorted(row_words - set(known) - (equipment_counts.WORDS if getattr(self.gear, "itemprops", None) else set()))), (), n,
                           declared_supports=tuple(declared_supports), flasks=flask_out, sustain=sustained, rage=rage_out)

    def _flask_inputs(self, build, scenario, stats):
        """(build, scenario, flask report) with the flask model of the worn flasks (#332), unchanged and None without flasks: it gives
        "during any Flask Effect", "while you have an active Charm" their uptime and the "used a flask" events their rate. What the caller
        declared in the scenario wins. The flask scenario takes the kill rate and the events of `scenario` unless the build has its own."""
        if not build.flasks:
            return build, scenario, None
        if self.flasks is None:
            raise ValueError("the scorer has no flasks snapshot (flasks=)")
        if build.flask_scenario is None:
            build = replace(build, flask_scenario=flask_module.Scenario(kill_rate=scenario.kill_rate, events=tuple(dict(scenario.events).items())))
        rep = self._flask_report(build, stats)
        f_events, f_declared = flask_module.uptime_inputs(rep)
        sources, use_events = sustain_score.charge_sources(rep)  # charges a flask or charm gives on use ("sustain" only)
        return build, replace(scenario, events={**f_events, **dict(scenario.events), **use_events},
                              declared={**f_declared, **dict(scenario.declared)}, sources=tuple(scenario.sources) + sources), rep

    def _derive_kills(self, build, scenario, base):
        """The scenario with kill_rate = dps / monster life (#343): the unconditioned dps against the life of a monster of the build's
        enemy level (DefaultMonsterStats, before monster type and rarity multipliers), one kill after another."""
        if self.monsters is None or build.enemy_level is None or build.enemy_level not in self.monsters:
            raise ValueError("derive_kills needs the monsters snapshot and Build.enemy_level")
        life = self.monsters[build.enemy_level].life
        rate = float(base.dps) / life
        return replace(scenario, kill_rate=rate, derive_kills=False,
                       kill_basis=f"derived: dps {float(base.dps):.6g} / monster life {life} at level {build.enemy_level} (DefaultMonsterStats)")

    def _condition_facts(self, build, enemy, scenario, base, probe, stats, flask_rep=None):
        """`combat.conditions.Facts`: the skill's types, the worn weapons, the pools and the states of the enemy the hits inflict.
        #357: block, unreserved Spirit, charms (the flask report), keystones and augments as counted pools, the Runic Ward pool, the
        flask rows and the counts the build declares."""
        from ..combat import conditions as cond
        kw = self.conditions
        if kw and self.auras is not None:
            # #351 (opt-in): the Presence radius of the build (KeywordPopups Presence, scaled by Presence area) in place of the base radius.
            from ..combat import aura_effects
            kw = {**kw, "presence_metres": aura_effects.presence(self.auras, stats, dict(build.spirit_inputs).get("tribute", 0))["metres"]}
        classes = {w["base_id"]: w["class_id"] for w in self.weapons}
        weapons, shield, offhand = [], False, True
        for item in build.items:
            slot, base_id = item.get("slot"), item.get("base_id")
            if base_id in classes and slot in gear.WEAPON_SLOTS:
                weapons.append((slot, classes[base_id]))
            if slot == "Weapon 2":
                offhand = False
                if base_id not in classes and self.armour:
                    row = armour_bases.find(self.armour, base_id)
                    shield = bool(row and row["item_class"] in armour_bases.SLOT_CLASSES["Weapon 2"] and row["item_class"] != "Focus")
        states = self._enemy_states(build, enemy, base, probe, stats, kw, scenario)
        pools = dict(probe.get("totals") or {})
        totals = {}
        for _, st, v in stats:
            totals[st] = totals.get(st, 0) + v
        attrs = [pools[k] for k in ("Str", "Dex", "Int") if k in pools]
        pools.update({"Devotion": totals.get("base_devotion", 0), **({"LowestAttribute": min(attrs)} if attrs else {})})
        if "Armour" in pools and "Evasion" in pools:
            pools["MinArmourEvasion"] = min(pools["Armour"], pools["Evasion"])
        for name, total in (probe.get("resist") or {}).items():
            pools[f"Resist:{name}"] = total
            pools[f"ResistAbove75:{name}"] = max(0, total - 75)
        for item in build.items:  # base defences of the worn armour pieces (local modifiers and quality are not added: a floor)
            if self.armour and item.get("slot") in armour_bases.SLOT_CLASSES:
                row = armour_bases.find(self.armour, item.get("base_id"))
                if row and not (item.get("slot") == "Weapon 2" and row["item_class"] == "Focus"):  # a Focus is not a Shield
                    for key in ("armour", "evasion", "energy_shield"):
                        pools[f"Slot:{item['slot']}:{key}"] = row[key]
                    pools[f"Slot:{item['slot']}:armour+evasion"] = row["armour"] + row["evasion"]
        pools.update(self._fact_pools(build, stats, kw, probe, flask_rep))
        from ..combat import ward as ward_module
        ward = ward_module.pool(stats, build.items, self.armour, pools.get("Life"), kw, self._ward_cost(build), float(base.rate),
                                level=build.level, item_defences=probe.get("items"),
                                sprinting="while sprinting" in {str(c).lower() for c in build.conditions})
        monster_life = None
        if self.monsters is not None and build.enemy_level in (self.monsters or {}):
            monster_life = float(self.monsters[build.enemy_level].life)
        hit_events = float(base.rate) * probe.get("strikes", 1) * base.hit_pct / 100 if base.hit_pct else 0.0
        taken, hit_rate = {}, None
        if probe.get("pools") is not None and probe.get("enemy_hit") is not None and enemy.hit.hit_rate:
            inc = incoming.taken_per_hit(probe["pools"], probe["enemy_hit"], rules=self.rules)
            taken = dict(inc.taken)
            hit_rate = enemy.hit.hit_rate * (1 - inc.evade_chance / 100)
        return cond.Facts(kw, frozenset(self.replay.skill_tags(build.skill)), tuple(weapons), shield, offhand, build.level, len(build.items),
                          pools, any(st == LOW_LIFE_STAT and v for _, st, v in stats), probe.get("survival"), states,
                          build.rarity, None if build.distance is None else float(build.distance), totals, monster_life,
                          float(base.dps) / hit_events if hit_events else None, taken, hit_rate, self.elemental, ward,
                          None if flask_rep is None else tuple(flask_rep["flasks"]), dict(build.spirit_inputs), float(base.dps),
                          self._refused_life_flasks(build, flask_rep), None if flask_rep is None else build.flask_scenario.use_rate_cap)

    def _refused_life_flasks(self, build, flask_rep):
        """Reasons of the worn flasks the flask model refuses that are, or may be (an unknown base), Life flasks."""
        out = []
        for i, why in (() if flask_rep is None else flask_rep["refused"]):
            try:
                kind = self.flasks.base(build.flasks[i].base)["kind"]
            except (KeyError, ValueError):
                kind = None
            if kind in ("life", None):
                out.append(why)
        return tuple(out)

    def _ward_cost(self, build):
        """{"flat", "percent", "per_s"} of the main skill's Ward cost (CostTypes Ward, WardPercent, WardPerMinute at its level), None when
        it costs no Ward."""
        row = self._ward_costs.get((build.skill, build.skill_level))
        return dict(row) if row else None

    def _fact_pools(self, build, stats, kw, probe, flask_rep):
        """Counted pools of the build for the conditions (#357): Block and OvercappedBlock (the worn shield base's block chance, its local
        and the global block stats, the client base maximum), UnreservedSpirit, Charm (worn charms the flask model keeps), Keystone
        (allocated keystone nodes) and Idol and NonIdolAugment (socketed augments by their client type). A pool without its source is left
        out, so the condition has no source."""
        out = {}
        kw = kw or {}
        if "shield_block" in kw:
            state = None
            if self.block is not None:
                from ..combat import block as block_module
                state = block_module.worn(self.block, build.items, {w["base_id"]: w["class_id"] for w in self.weapons})
            block = self._block(build, stats, kw, state, sum(v["Armour"] for v in (probe.get("items") or {}).values()))
            if block is not None:
                out["Block"], out["OvercappedBlock"] = block
        spirit = probe.get("spirit")
        if spirit is not None:
            out["UnreservedSpirit"] = spirit["free"]
        elif not build.reservations and not build.buffs and "Spirit" in (probe.get("totals") or {}):
            out["UnreservedSpirit"] = probe["totals"]["Spirit"]  # no persistent skill: nothing is reserved
        if flask_rep is not None:
            out["Charm"] = sum(1 for r in flask_rep["flasks"] if r["kind"] == "charm")
        if "keystones" in kw:
            keys = set(kw["keystones"])
            out["Keystone"] = sum(1 for n in set(build.nodes) if n in keys)
        if "augment_types" in kw:
            cores = [c for it in build.items for c in tuple(it.get("soul_cores", ())) + tuple(it.get("runes", ()))]
            kinds = [kw["augment_types"].get(c) for c in cores]
            if None not in kinds:
                out["Idol"] = sum(1 for k in kinds if k == "Idol")
                out["NonIdolAugment"] = len(kinds) - out["Idol"]
        return out

    @staticmethod
    def _block(build, stats, kw, state=None, item_armour=0):
        """(block chance, overcapped block) in whole percent, or None without the base maximum: `combat.block.counted`, the function
        `score_block` uses. state: `combat.block.worn`, which needs the block snapshot; without it only a shield is known. The conditional
        block stats are not read: a floor."""
        from ..combat import block
        if kw.get("block_max_base") is None:
            return None
        off = next((it for it in build.items if it.get("slot") == "Weapon 2"), None)
        shield = kw["shield_block"].get(off.get("base_id")) if off is not None else None
        return block.counted(stats, shield, kw["block_max_base"], state, item_armour)

    def _enemy_states(self, build, enemy, base, probe, stats, kw, scenario=None):
        """{state: {"chance", "duration_s", "basis", "reason"} or {"uptime", ...}} of the states the skill's hits put on the enemy.
        Ignite, bleed and poison: the ailment model (`combat.ailments`, needs the ailments snapshot; ignite needs Build.enemy_level).
        Shock, chill, freeze, electrocute: the elemental model (`combat.elemental`, needs the elemental snapshot and Build.enemy_level;
        inherent chances and durations from the client). Blind, daze, taunt, maim, hinder: the chance stats of the build
        (`catalog.condition_keywords`) and the client's default durations. A state without a chance has none."""
        out = {}
        tags = self.replay.skill_tags(build.skill)
        if kw:
            for state, ids in kw["chance_stats"].items():
                total = sum(v for _, st, v in stats for sid, need in ids
                            if st == sid and (need is None or any(t in tags for t in kw["skill_words"][need])))
                always = any(v and st in kw["always_stats"].get(state, ()) for _, st, v in stats)
                dur = kw["durations"].get(state)
                if (total or always) and dur:
                    out[state] = {"chance": 1.0 if always else min(100, total) / 100, "duration_s": float(dur["seconds"]),
                                  "basis": f"chance stats of the build ({'always' if always else str(total) + ' percent'}), client default duration"}
        if "ailment_hit" not in probe:
            return out
        ranges, crit_mult, crit_pct, hit_pct, rate = probe["ailment_hit"]
        hit = ailments_module.HitInput(tuple(ranges), Fraction(crit_mult), Fraction(crit_pct) / 100, Fraction(hit_pct, 100), Fraction(rate))
        if self.ailments is not None:
            inp = ailments_module.read_stats(self.ailments, list(stats), "Attack" in tags, "Spell" in tags, frozenset(), "Melee" in tags)
            amb = ailments_module.Scenario(enemy_level=build.enemy_level)
            for name in ailments_module.AILMENTS:
                try:
                    res = ailments_module.ailment(name, self.ailments, inp, hit, amb, enemy.enemy, self.rules)
                except ValueError as exc:
                    out[name] = {"chance": None, "reason": str(exc)}
                    continue
                if res["applies"]:
                    out[name] = {"chance": min(1.0, float(res["chance_per_hit"])), "duration_s": float(res["duration_s"]),
                                 "basis": "ailment model (combat.ailments, client rules)"}
        self._stun_states(build, enemy, probe, stats, hit, scenario, out)
        if self.elemental is None or build.enemy_level is None:
            why = "needs the elemental ailments snapshot (hashes['elemental'])" if self.elemental is None else "needs Build.enemy_level"
            for name in ("shock", "chill", "freeze", "electrocute"):
                out.setdefault(name, {"chance": None, "reason": why})
            return out
        esc = elemental_module.Scenario(enemy_level=build.enemy_level, rarity=build.rarity.lower())
        basis = "elemental model (combat.elemental, client rules)"
        try:
            given = [(f"declared:{label}", st, v) for st, v, label in (scenario.stats if scenario is not None else ())]
            _, _, sh, ch, fr, el, _ = self._elemental(build, enemy, self._ailment_rows(build, probe, given), probe, hit, esc)
        except ValueError as exc:
            for name in ("shock", "chill", "freeze", "electrocute"):
                out.setdefault(name, {"chance": None, "reason": str(exc)})
            return out
        if sh.get("applies"):
            out["shock"] = {"chance": min(1.0, float(sh["chance_per_hit"])), "duration_s": float(sh["duration_s"]), "basis": basis}
            if sh.get("consuming_share"):   # the skill's own hits remove it before it ends
                out["shock"].update(uptime=float(sh["uptime"]), basis=basis + ": share of time shocked")
        if ch.get("applies"):
            crit = float(hit.crit)
            share = (1 - crit) * (ch["magnitude_on_hit"] > 0) + crit * (ch["magnitude_on_crit"] > 0)  # a chill below the minimum is ignored
            shown = [(p, ch[k]) for p, k in ((1 - crit, "magnitude_on_hit"), (crit, "magnitude_on_crit")) if p and ch[k] > 0]
            out["chill"] = {"chance": share, "duration_s": float(ch["duration_s"]), "basis": basis,
                            "magnitude_pct": sum(p * float(m) for p, m in shown) / sum(p for p, _ in shown) if shown else 0.0}  # #376
        if fr.get("applies"):
            out["freeze"] = {"uptime": float(fr["downtime"]), "duration_s": float(fr["duration_s"]), "events_per_s": float(fr["events_per_s"]),
                             "basis": basis + ": share of time frozen"}
        if el.get("applies"):
            out["electrocute"] = {"uptime": float(el["downtime"]), "duration_s": float(el["duration_s"]), "basis": basis + ": share of time electrocuted"}
        for name, res in (("shock", sh), ("chill", ch), ("freeze", fr), ("electrocute", el)):
            out.setdefault(name, {"chance": None, "reason": res.get("reason") or "no chance to inflict it from the build's damage"})
        return out

    def _ailment_rows(self, build, probe, given):
        """The one list of raw stats the elemental model reads, for `score_elemental` and the enemy states: nodes, items and jewels, the declared
        rows, and the runes and cores (`raw_stats` has none)."""
        from . import dot_score
        hit_rows, _, left = self.replay.modifier_rows(probe["request"])
        return list(self.raw_stats(build)) + list(given) + dot_score._socketed(hit_rows, left)

    def _elemental(self, build, enemy, rows, probe, hit, scenario):
        """`combat.elemental.inflicted` of the build's hits, on the damage after the enemy's mitigation."""
        weapon = next((w["class_id"] for w in self.weapons if any(i.get("base_id") == w["base_id"] and i.get("slot") == "Weapon 1"
                                                                  for i in build.items)), None)
        dealt = stun_module.hit_averages(probe["ailment_hit"][0], probe["ailment_hit"][1], enemy.enemy, self.rules)
        return elemental_module.inflicted(self.elemental, (build.skill, build.skill_level, build.part), self.replay.hit_tags(build),
                                          weapon, rows, hit, scenario, dealt)

    def _stun_states(self, build, enemy, probe, stats, hit, scenario, out):
        """Heavy Stunned (a Stunned enemy is taken as Heavy Stunned, as the stun model does), Dazed and Pinned: the share of time in the
        state from the stun model (`combat.stun`: buildup over the poise threshold, client rules). Needs the stun snapshot and Build.enemy_level;
        Pinned needs `Scenario.pins` (the client states which skills pin in their own stat sets)."""
        why = ("needs the stun snapshot (stun=, catalog.stun)" if self.stun is None
               else "needs Build.enemy_level" if build.enemy_level is None else "")
        if not why:
            tags = self.replay.hit_tags(build)
            weapon = next((w for w in self.weapons if any(i.get("base_id") == w["base_id"] and i.get("slot") == "Weapon 1"
                                                          for i in build.items)), None)
            inp = stun_module.read_stats(self.stun, list(stats), "Melee" in tags, "Projectile" in tags, weapon["class_id"] if weapon else None,
                                         "Attack" in tags, frozenset())
            ssc = stun_module.Scenario(enemy_level=build.enemy_level, rarity=build.rarity.lower(),
                                       pins=bool(scenario is not None and scenario.pins))
            ranges, crit_mult, crit_pct, hit_pct, rate = probe["ailment_hit"]
            try:
                avg, crit = stun_module.hit_averages(ranges, crit_mult, enemy.enemy, self.rules)
                dealt = stun_module.dealt(self.stun, inp, ssc, avg, crit, Fraction(crit_pct) / 100, Fraction(hit_pct, 100), Fraction(rate),
                                          "Melee" in tags)
            except ValueError as exc:
                why = str(exc)
        if why:
            for name in ("heavy_stun", "daze", "pin"):
                out.setdefault(name, {"chance": None, "reason": why})
            return
        basis = "stun model (combat.stun, client rules): share of time in the state"
        heavy = dealt["heavy_stun"]
        out["heavy_stun"] = {"uptime": float(heavy["downtime"]), "duration_s": float(heavy["duration_s"]), "basis": basis}
        out["daze"] = {"uptime": float(dealt["daze"]["uptime"]), "basis": basis}
        if "pin" in dealt:
            out["pin"] = {"uptime": float(dealt["pin"]["downtime"]), "duration_s": float(dealt["pin"]["duration_s"]), "basis": basis}
        else:
            out["pin"] = {"chance": None, "reason": "no skill is declared to build Pin (Scenario.pins)"}

    def score_ailments(self, build: Build, enemy: EnemyProfile, scenario) -> "AilmentScore":
        """The community score of `build` with its ailments and damage over time added (#315, opt-in; needs the ailments snapshot).

        Ignite, bleed and poison come from the hit of the skill and the ailment stats of the build's nodes, items and jewels
        (`combat.ailments`); those of its supports are not read, and `skipped` and `not_modelled` name them; `scenario.dot_skills` adds the own damage over time of skills (needs the skill_dot snapshot). The sum is
        reported as `dps`; `community.dps` stays the hit alone, and `score()` and every digest are unchanged. A refused community score
        refuses this one."""
        snap = self.ailments
        if snap is None:
            raise ValueError("score_ailments needs the ailments snapshot (ailments=, catalog.ailments)")
        if scenario.dot_skills and self.skill_dot is None:
            raise ValueError("scenario.dot_skills needs the skill damage over time snapshot (skill_dot=, catalog.skill_dot)")
        rule = self.rule + "+ailments"
        probe = {}
        community = self._score(build, enemy, probe)
        if community.status != "scored":
            return AilmentScore(community, "refused", reasons=("community score refused",) + tuple(community.reasons), rule=rule)
        ranges, crit_mult, crit_pct, hit_pct, rate = probe["ailment_hit"]
        hit = ailments_module.HitInput(tuple(ranges), Fraction(crit_mult), Fraction(crit_pct) / 100, Fraction(hit_pct, 100), Fraction(rate))
        tags = self.replay.skill_tags(build.skill)
        raw = self.raw_stats(build)
        own = self.skill_dot.get((build.skill, build.skill_level, build.part)) if self.skill_dot else None
        rows = list(raw) + [tuple(r) for r in scenario.stats]
        if own:  # the ailment stats of the skill's own stat set
            rows += [(f"skill:{build.skill}", stat, value) for stat, value in sorted(own["stats"].items())]
        attack, spell = "Attack" in tags, "Spell" in tags
        inp = ailments_module.read_stats(snap, rows, attack, spell, frozenset(scenario.conditions), "Melee" in tags)
        res = {}
        try:
            for name in ailments_module.AILMENTS:
                out = ailments_module.ailment(name, snap, inp, hit, scenario, enemy.enemy, self.rules)
                if out["applies"]:
                    res[name] = out
            dots, skill_rows = [], []
            for key in scenario.dot_skills:
                eid, level, part = (tuple(key) + (1,))[:3]
                row = self.skill_dot.get((eid, level, part))
                if row is None:
                    raise ValueError(f"no skill damage over time row for {eid} level {level} part {part}")
                skill_rows.append(row)
                dots += ailments_module.skill_dot(row, inp, scenario, enemy.enemy, self.rules, spell, snap)
            dec = None
            if skill_rows or inp.decay_on_hit:
                dec = ailments_module.decay(skill_rows, inp, scenario, hit, enemy.enemy, self.rules, snap, attack, spell)
                if not (dec["gains"] or dec["consumers"] or len(dec["notes"]) > 1):
                    dec = None
        except ValueError as exc:
            return AilmentScore(community, "refused", reasons=(str(exc),), rule=rule)
        ailment_dps = sum((o["dps"] for o in res.values()), Fraction(0))
        dot_dps = sum((d["dps"] for d in dots), Fraction(0))
        decay_dps = dec["dps"] if dec else Fraction(0)
        applied = set(res) | ({"decay"} if dec else set())
        consumed, skipped = ailments_module.used(inp, applied, bool(dots))
        cov, moved = self._coverage_with_ailments(community, consumed)
        not_modelled = tuple(dec["notes"]) if dec else ()
        given = {(r[0], r[1]) for r in rows}
        # Damage modifiers of hits reach the damage over time of a skill too, which only `scenario.dot_skills` adds.
        known = set(dot_rules_catalog.VOCAB) | set(dot_damage.TERM) if dots else set(dot_rules_catalog.VOCAB) - set(dot_rules_catalog.HIT_MORE)
        unread = [(f"support:{eid}", stat, None, "a support's stat: read by score_dot only") for eid, level in build.supports
                  for stat in self.replay.support_stats(eid, level) if stat in known and (f"support:{eid}", stat) not in given]
        if dots:
            skipped += [(*r, "a damage modifier with a condition: read by score_dot only") for r in rows if r[1] in dot_damage.TERM and r[2]]
        if unread:
            skipped += unread
            not_modelled += ("Ailment and damage over time stats of supports are not read here: " + ", ".join(f"{s[8:]} {st}" for s, st, *_ in unread),)
        out = AilmentScore(community, "scored", community.dps + ailment_dps + dot_dps + decay_dps, community.dps, ailment_dps, dot_dps,
                           res, tuple(dots), tuple(consumed), tuple(skipped), moved, cov, cov >= self.threshold, not_modelled, (), rule,
                           decay=dec, decay_dps=decay_dps)
        return replace(out, digest=content_hash(out.as_dict()))

    def score_delivery(self, build: Build, enemy: EnemyProfile, scenario, supports=None) -> "DeliveryScore":
        """The community score of `build` with its skill delivered to the declared targets of `scenario` (a `combat.delivery.Scenario`;
        #361, opt-in; needs the delivery and skill geometry snapshots). The skill's projectile, pierce, chain and fork counts and its
        radius, plus the mod and passive stats of the delivery vocabulary, decide the hits each target takes per use; the dps on the
        primary target and over all targets are the community dps times those hits. `supports`: the supports of the geometry when the hit
        takes fewer (#379); None is the build's. `score()` and every digest stay as they were."""
        if self.delivery is None or self.skill_geometry is None:
            raise ValueError("score_delivery needs the delivery and skill geometry snapshots (hashes 'delivery', 'skill_geometry')")
        rule, probe = self.rule + "+delivery", {}
        community = self._score(build, enemy, probe)
        if community.status != "scored":
            return DeliveryScore(community, "refused", reasons=("community score refused",) + tuple(community.reasons), rule=rule)
        supports = build.supports if supports is None else supports
        opts = modifiers.options_of(self.passives, build.class_name, build.ascendancy)
        raw = mana_model.raw_stats(self.passives, self.gear, tuple(build.nodes), tuple(build.items), **opts)
        rows = list(raw) + [tuple(r) for r in scenario.stats]
        from ..combat import delivery as delivery_module, projectile_flight
        evaluate, (scenario, types, count) = delivery_module.evaluate, delivery_module.kind_of(self, build, scenario, supports)
        flight = projectile_flight.of(scenario, types) if self.actions is not None or isinstance(scenario, projectile_flight.Scenario) else None
        if flight is not None:  # the client's own order of flight events
            scenario, rows, rule, evaluate = flight, rows + self._action_rows(build, scenario.stats, supports), rule + "+flight", projectile_flight.evaluate
        each = self.delivery, self.skill_geometry, build.skill, build.skill_level, build.part, supports, rows, types, scenario
        try:
            got, cap = evaluate(*each, count=count), delivery_module.shot_cap(self.delivery, build.skill, build.part, community.rate, probe.get("bound"))
            if cap is not None:  # a grenade: each projectile needs a use of the cooldown
                got = delivery_module.held_back(got, evaluate(*each, single=True, count=count), cap, self.delivery["stats"])
        except ValueError as exc:
            return DeliveryScore(community, "refused", reasons=(str(exc),), rule=rule)
        cov, moved = self._coverage_with_ailments(community, got["consumed"], delivery_module.ROW_NAMES)
        hits = got["hits"]
        not_modelled = ("Return, Split and terrain chains: not modelled",
                        "projectile speed and travel time: not modelled (no base speed is read)",
                        "final multipliers of the projectile and chain counts (combined_projectile_count_+permyriad_final): not read",
                        "local weapon delivery stats and conditional delivery stats: not read")
        if evaluate is projectile_flight.evaluate:
            not_modelled = projectile_flight.NOT_MODELLED + not_modelled[2:]
        if cap is not None:
            not_modelled += ("the time between the grenades of one attack: not covered yet",)
        if count is not None:
            from ..combat import hit_kind, projectile_count
            not_modelled += (*projectile_count.notes(count), *hit_kind.notes(build.skill, build.part, got["mode"]))
        out = DeliveryScore(community, "scored", community.dps * hits["primary"], community.dps * hits["total"], got["mode"],
                            hits, got["expected"], got["radius_units"], got["shotgun"], got["consumed"], got["skipped"], moved,
                            cov, cov >= self.threshold, not_modelled, (), rule)
        return replace(out, digest=content_hash(out.as_dict()))

    def _action_rows(self, build: Build, declared=(), supports=None):
        """The skill's and supports' flight, timing, crowd control and cost stats (`catalog.action_stats`) as raw rows. A row carries its source: a
        stat of a source the caller already declares ((source, stat, value) rows) is not added again. `supports`: None is the build's."""
        if self.actions is None:
            raise ValueError("this scenario needs the action stats snapshot (ClientScorer.actions)")
        from ..catalog import action_stats
        given = {tuple(r)[:2] for r in declared}
        return [r for r in action_stats.rows(self.actions, build.skill, build.skill_level, build.part,
                                             build.supports if supports is None else supports) if r[:2] not in given]

    def _cost_rows(self, build: Build, declared=()):
        """The skill's and supports' own cost stats, none without the action stats snapshot (#353)."""
        from ..catalog.action_stats import COST
        return [] if self.actions is None else [r for r in self._action_rows(build, declared) if r[1] in COST]

    def score_stun(self, build: Build, enemy: EnemyProfile, scenario) -> "StunScore":
        """The community score of `build` with stun dealt and taken (#345, opt-in; needs the stun snapshot). With the
        action stats snapshot the rules are those of `combat.crowd_control`; what follows describes the first model.

        Dealt: the hit's buildup of Heavy Stun (and Pin when `scenario.pins`) over the enemy's poise threshold, Daze, and the share of
        time the enemy is Heavy Stunned; its hits stop meanwhile, so the survival is run again with the enemy's hit rate lowered by that
        share. Taken: the chance that a landing enemy hit Light Stuns the player (damage over the stun threshold, minus avoidance), its
        duration, and the share of time the player is stunned: the dps falls by that share and the block chance is off for it. The
        result is reported beside `community`; `score()` and every digest stay as they were. A refused community score
        refuses this one."""
        snap = self.stun
        if snap is None:
            raise ValueError("score_stun needs the stun snapshot (stun=, catalog.stun)")
        from ..combat import crowd_control
        if self.actions is not None or isinstance(scenario, crowd_control.Scenario):  # the client's own functions
            return crowd_control.score(self, build, enemy, crowd_control.of(scenario))
        rule = self.rule + "+stun"
        probe = {}
        community = self._score(build, enemy, probe)
        if community.status != "scored":
            return StunScore(community, "refused", reasons=("community score refused",) + tuple(community.reasons), rule=rule)
        if "ailment_hit" not in probe or "pools" not in probe:
            return StunScore(community, "refused", reasons=("stun: a build with several hands is not modelled",), rule=rule)
        ranges, crit_mult, crit_pct, hit_pct, rate = probe["ailment_hit"]
        tags = self.replay.skill_tags(build.skill)
        melee, attack = "Melee" in tags, "Attack" in tags
        opts = modifiers.options_of(self.passives, build.class_name, build.ascendancy)
        raw = mana_model.raw_stats(self.passives, self.gear, tuple(build.nodes), tuple(build.items), **opts)
        weapon = next((w for w in self.weapons if any(i.get("base_id") == w["base_id"] and i.get("slot") == "Weapon 1"
                                                      for i in build.items)), None)
        rows = list(raw) + [tuple(r) for r in scenario.stats]
        inp = stun_module.read_stats(snap, rows, melee, "Projectile" in tags, weapon["class_id"] if weapon else None, attack,
                                     frozenset(scenario.conditions))
        try:
            hit, crit = stun_module.hit_averages(ranges, crit_mult, enemy.enemy, self.rules)
            dealt = stun_module.dealt(snap, inp, scenario, hit, crit, Fraction(crit_pct) / 100, Fraction(hit_pct, 100), Fraction(rate),
                                      melee)
            pools, ehit = probe["pools"], probe["enemy_hit"]
            landing = incoming.taken_per_hit(pools, ehit, rules=self.rules)
            enemy_melee = scenario.enemy_melee if scenario.enemy_melee is not None else getattr(ehit, "source", "") == "strike"
            taken = stun_module.taken(snap, inp, community.survival["life"], community.survival["energy_shield"], landing.taken,
                                      ehit.hit_rate, landing.evade_chance, enemy_melee)
        except ValueError as exc:
            return StunScore(community, "refused", reasons=(str(exc),), rule=rule)
        down, stunned = dealt["heavy_stun"]["downtime"], taken["stunned_share"]
        dealt, taken = stun_module.tidy(dealt), stun_module.tidy(taken)
        # The enemy's hits stop while it is Heavy Stunned; the player's block is off while it is stunned.
        ehit2 = replace(ehit, hit_rate=ehit.hit_rate * float(1 - down))
        pools2 = pools
        if getattr(pools, "block", ()):
            pools2 = replace(pools, block=tuple((src, v * float(1 - stunned)) for src, v in pools.block))
        s2 = incoming.survival(pools2, ehit2, enemy.window_s, rules=self.rules)
        survival = {"hits": _sig(s2.hits), "total_hits": _sig(s2.total_hits), "time_to_death": _sig(s2.time_to_death),
                    "survives": not s2.dies_before, "window_s": enemy.window_s, "enemy_hit_rate": _sig(ehit2.hit_rate)}
        applied = {"heavy", "taken"} | ({"pin"} if scenario.pins else set()) | ({"daze"} if dealt["daze"]["chance_per_hit"] else set())
        consumed, skipped = stun_module.used(inp, applied)
        weighted = self._state_weighting(build, enemy, community, {"heavy": down, "dazed": dealt["daze"]["uptime"],
                                                                   "pinned": dealt["pin"]["downtime"] if "pin" in dealt else Fraction(0)})
        if weighted["refused"]:
            return StunScore(community, "refused", reasons=weighted["refused"], rule=rule)
        consumed = list(consumed) + weighted["consumed"]
        cov, moved = self._coverage_with_ailments(community, consumed, {**stun_module.ROW_NAMES, **stun_module.STATE_ROW_NAMES})
        dps = stun_module.tidy(weighted["dps"] * (1 - stunned))
        down, stunned = stun_module.tidy(down), stun_module.tidy(stunned)
        not_modelled = ("bonuses against stunned, dazed and pinned enemies that the stat lexicon does not word as a simple condition: not read",
                        "player Heavy Stun (shield raise, parry, mounts, sprint): not modelled",
                        "enemy Light Stun: not modelled", "stun triggers (Cast when Stunned, on Heavy Stun skills): not modelled")
        out = StunScore(community, "scored", dps, community.dps, down, stunned, dealt, taken, survival, weighted["states"], tuple(consumed), tuple(skipped),
                        moved, cov, cov >= self.threshold, not_modelled, (), rule)
        return replace(out, digest=content_hash(out.as_dict()))

    def _state_weighting(self, build: Build, enemy: EnemyProfile, community: Score, uptimes):
        """The dps weighted by the uptime of the enemy states (Heavy Stunned, Dazed, Pinned) that some hit rows need as a condition
        (`combat.stun.state_rows`): each combination of the states, with the states independent, is scored with its condition words
        and weighted by its probability. A dict: dps, the rows applied (`consumed`), the states used, a refusal."""
        rows = stun_module.state_rows(community.unapplied, build.conditions)
        out = {"dps": community.dps, "consumed": [], "states": {}, "refused": ()}
        used = sorted({stun_module.STATE_WORDS[w] for _, words in rows for w in words if w in stun_module.STATE_WORDS
                       and w not in build.conditions})
        used = [s for s in used if uptimes[s] > 0]
        if not used:
            return out
        words_of = {s: frozenset(w for w, st in stun_module.STATE_WORDS.items() if st == s) for s in used}
        total, applied = Fraction(0), set()
        for mask in range(1 << len(used)):
            prob, conditions = Fraction(1), set(build.conditions)
            for i, s in enumerate(used):
                on = bool(mask >> i & 1)
                prob *= uptimes[s] if on else 1 - uptimes[s]
                if on:
                    conditions |= words_of[s]
            if prob == 0:
                continue
            got = self._score(replace(build, conditions=frozenset(conditions)), enemy)
            if got.status != "scored":
                out["refused"] = ("a stun state was not scored: " + "; ".join(got.reasons),)
                return out
            total += prob * got.dps
            left = {tuple(u) for u in got.unapplied}
            applied |= {tuple(u) for u, _ in rows if tuple(u) not in left}
        out["dps"] = stun_module.tidy(total)
        out["consumed"] = [(u[0], u[1], u[3]) for u in sorted(applied, key=str)]
        out["states"] = {s: {"uptime": stun_module.tidy(uptimes[s]), "words": sorted(words_of[s])} for s in used}
        return out

    def score_elemental(self, build: Build, enemy: EnemyProfile, scenario) -> "ElementalScore":
        """The community score of `build` with shock, chill, freeze and electrocute applied (#344, opt-in; needs the snapshot).

        `scenario` is a `combat.elemental.Scenario`. Shock and the damage frozen and electrocuted enemies take multiply the hit damage per
        second; chill slows the enemy, freeze and electrocute stop it, and the enemy's hit rate in the survival model is scaled by that
        (`effects["enemy_output_factor"]`). When the enemy profile has a hit, what it does to the player counts too
        (`combat.elemental_taken`, `taken`): Shock raises the damage taken, Chill and Freeze lower the dps. `score()` and every digest are
        unchanged. A refused community score refuses this one."""
        from . import dot_score
        snap = self.elemental
        if snap is None:
            raise ValueError("score_elemental needs the elemental ailments snapshot (hashes={'elemental': ...})")
        rule = self.rule + "+elemental"
        probe = {}
        community = self._score(build, enemy, probe)
        given = [tuple(r) for r in scenario.stats]
        twice = tuple(dot_score._twice(build, replace(scenario, stats=()))) + tuple(   # the rule of score_dot; the build's supports are not read here
            f"{src} {stat}: given twice" for src, stat in sorted({r[:2] for r in given if r[0].startswith("support:")
                                                                  and sum(r[:2] == g[:2] for g in given) > 1}))
        if community.status != "scored" or twice:
            refused = () if community.status == "scored" else ("community score refused",) + tuple(community.reasons)
            return ElementalScore(community, "refused", reasons=twice + refused, rule=rule)
        if build.hands:
            return ElementalScore(community, "refused", reasons=("elemental: strikes that alternate between two weapons (Build.hands) are not read",), rule=rule)
        ranges, crit_mult, crit_pct, hit_pct, rate = probe["ailment_hit"]
        hit = ailments_module.HitInput(tuple(ranges), Fraction(crit_mult), Fraction(crit_pct) / 100, Fraction(hit_pct, 100), Fraction(rate))
        rows = self._ailment_rows(build, probe, given)
        try:
            rows, inp, sh, ch, fr, el, stopped = self._elemental(build, enemy, rows, probe, hit, scenario)
        except ValueError as exc:
            return ElementalScore(community, "refused", reasons=(str(exc),), rule=rule)
        res = {"shock": sh, "chill": ch, "freeze": fr, "electrocute": el}
        total = sum((hi + lo for _, lo, hi in hit.ranges), Fraction(0))
        light = sum((hi + lo for t, lo, hi in hit.ranges if t == "lightning"), Fraction(0))
        eff = elemental_module.combine(sh, ch, fr, el, stopped, light / total if total else Fraction(0))
        consumed, skipped = elemental_module.used(inp, elemental_module.applied(res))
        suffered, more, lost = elemental_taken_module.from_enemy(snap, rows, community.survival, probe, enemy.hit.hit_rate,
                                                                 eff["enemy_output_factor"], self.rules)
        consumed, skipped = [*consumed, *more], [*skipped, *lost]
        unapplied = {tuple(u[:4]) for u in community.unapplied}
        unread = _unread(community.refused, community.partial)
        applied_rows = {tuple(a[:4]) for a in community.applied}
        moved = []
        for source, stat, value in consumed:
            if (source, stat) in unread:
                unread.discard((source, stat))
                applied_rows.add((source, stat, "", value))
                moved.append((source, stat, value, "unread stat"))
                continue
            names = elemental_module.ROW_NAMES.get(stat) or elemental_taken_module.ROW_NAMES.get(stat, ())
            found = sorted(u for u in unapplied if u[0] == source and u[1] in names and u[3] == value)
            if found:
                unapplied.discard(found[0])
                applied_rows.add(found[0])
                moved.append((source, stat, value, "unapplied row " + found[0][1]))
        units = len(applied_rows) + len(unapplied) + len(unread)
        cov = Fraction(len(applied_rows), units) if units else Fraction(1)
        survival = None
        if community.survival is not None and enemy.hit.hit_rate:
            s = community.survival
            factor = float(eff["enemy_output_factor"])
            total_hits = elemental_taken_module.total_hits(s["total_hits"], suffered, probe, enemy.window_s, self.rules)
            ttd = total_hits / (enemy.hit.hit_rate * factor) if factor > 0 else float("inf")
            survival = {"time_to_death": _sig(ttd), "survives": not ttd < enemy.window_s, "enemy_hit_rate": enemy.hit.hit_rate * factor,
                        "total_hits": total_hits, "window_s": enemy.window_s, "community_time_to_death": s["time_to_death"],
                        "community_survives": s["survives"]}
        not_modelled = tuple(f"{src} {stat}: {why}" for src, stat, _, why in skipped if not why.startswith("feeds"))
        dps = community.dps * eff["damage_taken_multiplier"] * eff["consume_damage_multiplier"] * (suffered["player_output_factor"] if suffered else 1)
        out = ElementalScore(community, "scored", dps, community.dps, res, eff, survival,
                             tuple(consumed), tuple(skipped), tuple(moved), cov, cov >= self.threshold, not_modelled, (), rule,
                             taken=suffered)
        return replace(out, digest=content_hash(out.as_dict()))

    durations = None  # #353 (opt-in): the catalog.skill_durations/1 snapshot, set by `from_client` for a "durations" hash

    def score_timing(self, build: Build, enemy: EnemyProfile, scenario=None) -> "TimingScore":
        """The community score of `build` with its cooldown recovery and added cooldown uses in the timed replay, and the skill effect
        duration and cost of one use reported (#353, opt-in; the duration needs the durations snapshot). `scenario` is a
        `combat.skill_timing_mods.Scenario`. The cost is the one the mana sustain check uses (`ClientScorer(mana=True)` feeds the
        declared stats to it too). `score()` and every digest are unchanged. A refused community score refuses this one, and so does a
        dual wield build (`Build.hands`)."""
        from ..catalog import skill_durations
        from ..combat import action_timing, skill_timing_mods as tm
        scenario = scenario if scenario is not None else tm.Scenario()
        if self.actions is not None or isinstance(scenario, action_timing.Scenario):  # the client's own functions
            return action_timing.score(self, build, enemy, action_timing.of(scenario))
        rule = self.rule + "+timing"
        if build.hands:
            community = self._score(build, enemy)
            return TimingScore(community, "refused", reasons=("timing: dual wield (Build.hands) is not read",), rule=rule)
        probe = {}
        community = self._score(build, enemy, probe)
        if community.status != "scored":
            return TimingScore(community, "refused", reasons=("community score refused",) + tuple(community.reasons), rule=rule)
        if not {"bound", "flags", "rate"} <= set(probe) or "steps" in probe:  # each step of a combo has its own time (#391)
            return TimingScore(community, "refused", reasons=("timing: the score gave no use timing",), rule=rule)
        tags = self.replay.skill_tags(build.skill)
        attack = "Attack" in tags
        raw = list(self.raw_stats(build)) + [tuple(r) for r in scenario.stats]
        mods = tm.read(raw, tags, attack, probe["flags"])
        base = probe["bound"]
        has_cd = base.cooldown_us > 0
        try:
            pct = tm.recovery_pct(mods) if has_cd else 100
            after = {"declared": tuple(scenario.stats)}
            timed = self._score(replace(build, recovery_pct=pct, stored_add=mods["uses_added"] if has_cd else 0), enemy, after)
            if timed.status != "scored":
                return TimingScore(community, "refused", reasons=("timing: " + "; ".join(timed.reasons),), rule=rule)
            end = after["bound"]
            paid = end.amount  # with the scenario's rows, as the Mana report of `timed`
            cost, drains = tm.cost(paid, mods), tm.drain(base.rate_per_minute, mods)
            durations = {}
            if self.durations is not None:
                for position, stats in skill_durations.base_ms(self.durations, build.skill, build.skill_level).items():
                    durations[position] = {stat: {"base_ms": ms, "increase": mods["duration_increase"],
                                                  "ms": tm.duration_ms(ms, mods["duration_increase"])} for stat, ms in stats.items()}
        except ValueError as exc:
            return TimingScore(community, "refused", reasons=("timing: " + str(exc),), rule=rule)
        rate = after["rate"]
        report = {
            "cooldown": None if not has_cd else {
                "base_us": base.cooldown_us, "recovery_percent": pct, "cooldown_us": end.cooldown_us,
                "stored_uses_base": base.stored_uses, "stored_uses_added": mods["uses_added"], "stored_uses": end.stored_uses,
                "uses_per_second_base": probe["rate"], "uses_per_second": rate},
            "duration": durations or None,
            "cost": {"resource": "life" if mods["blood_magic"] else "mana", "paid": paid, "mana": cost["mana"], "life": cost["life"],
                     "energy_shield": cost["energy_shield"], **{f"{r}_per_second": cost[r] * rate + Fraction(drains[r], 60) for r in cost},
                     "drain_per_minute": base.rate_per_minute or 0, "mana_increase": mods["mana_increase"],
                     "mana_efficiency": mods["mana_efficiency"] + mods["cost_efficiency"],
                     "life_increase": mods["life_increase"], "life_efficiency": mods["life_efficiency"] + mods["cost_efficiency"],
                     "converted_percent": mods["converted_pct"], "base_life_cost": mods["base_life_cost"]},
        }
        has_duration = bool(durations)
        pays = bool(paid) or bool(base.rate_per_minute)
        consumed, reported, skipped = [], [], list(mods["skipped"])
        for source, stat, value in mods["consumed"]:
            kind = tm.VOCAB[stat]
            if kind in ("recovery", "uses") and not has_cd:
                skipped.append((source, stat, value, "the skill has no cooldown"))
            elif kind == "duration" and not has_duration:
                skipped.append((source, stat, value, "the skill has no skill effect duration in the snapshot"))
            elif kind == "cost" and not pays:
                skipped.append((source, stat, value, "the skill has no cost"))
            elif kind in tm.SCORED_KINDS:
                consumed.append((source, stat, value))
            else:
                reported.append((source, stat, value))  # shown in the report (and read by the mana sustain check): no score number
        cov, moved = self._count_consumed(community, consumed, tm.ROW_NAMES)
        out = TimingScore(community, "scored", timed.dps, rate, report, timed.survival, tuple(consumed), tuple(skipped), moved, cov,
                          cov >= self.threshold, (), rule, reported=tuple(reported))
        return replace(out, digest=content_hash(out.as_dict()))

    @staticmethod
    def _count_consumed(score: Score, consumed, row_names):
        """(coverage, moved): the score's coverage with each stat a model read counted as applied. A stat is either an unread unit
        (source, stat) or an unapplied row of the same source and value with one of the names `row_names` gives the stat."""
        unread = _unread(score.refused, score.partial)
        applied = {tuple(a[:4]) for a in score.applied}
        unapplied = {tuple(u[:4]) for u in score.unapplied}
        moved = []
        for source, stat, value in consumed:
            if (source, stat) in unread:
                unread.discard((source, stat))
                applied.add((source, stat, "", value))
                moved.append((source, stat, value, "unread stat"))
                continue
            found = sorted(u for u in unapplied if u[0] == source and u[1] in row_names.get(stat, ()) and u[3] == value)
            if found:
                unapplied.discard(found[0])
                applied.add(found[0])
                moved.append((source, stat, value, "unapplied row " + found[0][1]))
        units = len(applied) + len(unapplied) + len(unread)
        return (Fraction(len(applied), units) if units else Fraction(1)), tuple(moved)

    def _coverage_with_ailments(self, score: Score, consumed, row_names=None):
        """(coverage, moved): the score's coverage with each stat the ailment model read counted as applied. A stat is either an
        unread unit (source, stat) or an unapplied row of the same source and value with one of the names the stat gives."""
        unread = _unread(score.refused, score.partial)
        applied = {tuple(a[:4]) for a in score.applied}
        unapplied = {tuple(u[:4]) for u in score.unapplied}
        moved = []
        for source, stat, value in consumed:
            if (source, stat) in unread:
                unread.discard((source, stat))
                applied.add((source, stat, "", value))
                moved.append((source, stat, value, "unread stat"))
                continue
            names = (ailments_module.ROW_NAMES if row_names is None else row_names).get(stat, ())
            found = sorted(u for u in unapplied if u[0] == source and u[1] in names and u[3] == value)
            if found:
                unapplied.discard(found[0])
                applied.add(found[0])
                moved.append((source, stat, value, "unapplied row " + found[0][1]))
        units = len(applied) + len(unapplied) + len(unread)
        return (Fraction(len(applied), units) if units else Fraction(1)), tuple(moved)

    def score(self, build: Build, enemy: EnemyProfile) -> Score:
        for w in getattr(build, "counts", None) or ():
            if modifiers.MULTIPLY_FIRST.match(w):
                warnings.warn(f"{w!r}: this count is the block chance in percent, not the number of steps", stacklevel=2)
        out = self._score(build, enemy)
        if build.charges is None:
            return out
        # The rule id names the opt-in, also on a refusal.
        return self._finish(replace(out, rule=out.rule + "+charges", digest=""))

    def _score(self, build: Build, enemy: EnemyProfile, probe=None) -> Score:
        if not isinstance(build, Build) or not isinstance(enemy, EnemyProfile):
            raise TypeError("expected a Build and an EnemyProfile")
        if self.mode and build.enemy_level is None and enemy.level is not None:
            build = replace(build, enemy_level=enemy.level)
        derived = False
        if build.derive_low_life and any(st == LOW_LIFE_STAT and v for _, st, v in self.raw_stats(build)):
            build, derived = replace(build, conditions=frozenset(build.conditions) | LOW_LIFE_WORDS), True
        out = self._score_hands(build, enemy, probe) if build.hands else self._score_one(build, enemy, probe)
        if derived:
            out = self._finish(replace(out, rule=out.rule + "+low-life", digest=""))
        if self.mode and out.status == "refused":
            out = self._finish(replace(out, refusals=refusals_module.split(out.reasons, refusals_module.facts(self, build)), digest=""))
        return out

    def raw_stats(self, build: Build):
        """[(source, stat id, value)] of the build's nodes, worn items and jewels, as the client tables hold them."""
        opts = modifiers.options_of(self.passives, build.class_name, build.ascendancy)
        rows = mana_model.raw_stats(self.passives, self.gear, tuple(build.nodes), tuple(build.items), **opts)
        index = self.replay.jewel_index
        for jewel in build.jewels:
            for mod in jewel["mods"]:
                rows += [(f"jewel:{jewel['node']}:{mod['mod_id']}", stat, value)
                         for (stat, _), value in zip(index[mod["mod_id"]]["stats"], mod["values"])]
        scaled = [] if self.ascendancy is None else ascendancy_module.scaled_raw(self.ascendancy, rows, build.items, self.armour)
        rows += scaled + [tuple(r) for r in build.extra_stats]
        return rows + granted_buffs.rows(self, build, rows)

    def _score_hands(self, build: Build, enemy: EnemyProfile, probe=None, step=False, uses=None) -> Score:
        """Dual wield (opt-in, `Build.hands`): the skill's strikes alternate between the hands, so the build is scored once per hand
        (that hand's local stats; the other weapon's global rows apply to both) and one use of each hand is one cycle:
        damage per use is the mean of the hands, the rate the cycle's uses per second, dps their product. A skill that hits with
        both hands at once (an Ambush) is a different rule and is not modelled here. Coverage units are counted once over the hands.
        step: score the stat set alone (`_score_one`). uses: the uses per second of the recovery and cost reports, None for those of the cycle."""
        if not step and (blast := blast_score.parts_of(self, build)):
            return blast_score.score(self, build, enemy, blast, probe)
        if self.coverage_rule == "defence-read":
            return self._finish(self._refused(["hands: dual wield is scored with the rows coverage rule only, or the settled one"]))
        if len(set(build.hands)) != len(build.hands) or any(h not in gear.WEAPON_SLOTS for h in build.hands) or len(build.hands) < 2:
            return self._finish(self._refused(["hands: need two or more distinct weapon slots"]))
        build = repeat_score.both(self, build)
        given = {k: v for k, v in (probe or {}).items() if k in ("declared", "pace")}
        probes = [dict(given) for _ in build.hands]
        per = [self._score_one(build, enemy, probes[n], hand=h, step=step) for n, h in enumerate(build.hands)]
        bad = [s for s in per if s.status != "scored"]
        if bad:
            return self._finish(self._refused(["hand " + h + ": " + "; ".join(s.reasons) for h, s in zip(build.hands, per)
                                               if s.status != "scored"]))
        n = len(per)
        cycle = sum((1 / s.rate for s in per), Fraction(0))  # one use of each hand
        if self.leech is not None or self.mana:  # one recovery and cost report for the cycle, the mean of the hands' (`_leech`)
            strikes = tuple((h, p["breakdown"], p["bound"]) for h, p in zip(build.hands, probes))
            per = [replace(s, survival=self._score_one(build, enemy, p, hand=h, strikes=(strikes, uses or n / cycle), step=step).survival)
                   for h, s, p in zip(build.hands, per, probes)]
        if any(s.survival != per[0].survival for s in per):
            return self._finish(self._refused(["hands: the defences differ between the hands"]))
        if probe is not None:  # the mean crit chance over the hands (a hand's own is in its Score); melee is the skill's
            probe.update(crit_pct=sum(p["crit_pct"] for p in probes) / n, melee=probes[0]["melee"])
            probe["hands"] = [(h, p, 1 / s.rate / cycle) for h, p, s in zip(build.hands, probes, per)]  # with the part of the time a hand strikes
        applied = tuple(sorted({tuple(a) for s in per for a in s.applied}))
        done = {a[:4] for a in applied}
        unapplied = tuple(sorted({tuple(u) for s in per for u in s.unapplied if tuple(u[:4]) not in done}))
        refused = tuple(sorted({tuple(r) for s in per for r in s.refused}))
        partial = tuple(sorted({(src, tuple(st)) for s in per for src, st in s.partial}))
        units = len(applied) + len(unapplied) + len(_unread(refused, partial))
        cov = Fraction(len(applied), units) if units else Fraction(1)
        damage = sum((s.damage for s in per), Fraction(0)) / n
        ranked = cov >= self.threshold
        reasons = () if ranked else (f"coverage {float(cov):.4f} below threshold {float(self.threshold):.4f}",)
        hits = [s.hit_pct for s in per]
        return self._finish(Score(
            "scored", reasons, ranked, damage * n / cycle, damage, sum((s.average_hit or 0 for s in per), Fraction(0)) / n,
            n / cycle, round(sum(hits) / n) if all(h is not None for h in hits) else None, per[0].survival, cov, self.threshold,
            applied, unapplied, refused, partial, self.rule + "+dual-wield", self.pins, gaps=self._gaps(build)))

    def _request(self, build: Build, enemy: EnemyProfile, counts, hand=None, buffs=None, conditions=None):
        key = (build.skill, build.skill_level)
        return HitRequest(0, build.skill, build.skill_level, "target", drain_during_action=self._drain.get(key, False),
                             supports=tuple(build.supports), enemy=enemy.enemy, part=build.part,
                             character=(build.class_name, build.level), nodes=tuple(build.nodes),
                             items=tuple(build.items), conditions=build.conditions if conditions is None else conditions, counts=counts,
                             rewards=build.rewards, jewels=tuple(build.jewels), choices=tuple(build.choices),
                             enemy_states=tuple(build.enemy_states), ascendancy=build.ascendancy, charges=build.charges,
                             distance=build.distance, hand=hand, buffs=buffs, extra_increased=build.extra_increased, extra_more=build.extra_more,
                             speed_pct=build.speed_pct, extra_rows=tuple(build.extra_rows) + coins.area_rows(build.extra_stats), own_stats=coins.hit_stats(build.extra_stats),
                             triggered_us=build.triggered_us, base_damage=build.base_damage, always_hit=build.always_hit, extra_gain=build.extra_gain, only_types=build.only_types,
                             recovery_pct=build.recovery_pct, stored_add=build.stored_add, action_timing=build.action_timing, cost_pct=build.cost_pct,
                             level_final=build.level_final, attacker=build.attacker, support_effects=build.support_effects, lasts_ms=(open_skills_module.object_lasts(self, build) or (blast_score.wait_ms(self, build),))[0],
                             neutral_weapon_stats=((implicits.neutral_for(self.replay.skill_tags(build.skill))
                                                    if build.derive_weapon_neutrals else frozenset()) | build.neutral_weapon_stats))

    def _score_one(self, build: Build, enemy: EnemyProfile, probe=None, hand=None, strikes=None, step=False) -> Score:
        """strikes: (((hand, its hit breakdown, its bound skill), ...), uses per second) of a dual wield cycle, for the recovery and cost reports.
        probe gets what the score found; "declared" (cost rows) and "pace" (the share of the uses the pools pay for, `score_mana`) are read.
        step: score one stat set of a combo alone (`combo_score`, which scores the chain of a combo skill, #391)."""
        if not step and (steps := combo_score.steps_of(self, build)):
            return combo_score.score(self, build, enemy, steps, probe, hand, strikes)
        if not step and (blast := blast_score.parts_of(self, build)):
            return blast_score.score(self, build, enemy, blast, probe)
        if self.jewel_refusal:
            return self._finish(self._refused([self.jewel_refusal]))
        counts = dict(build.counts)
        if build.charges is not None:
            # Charges are assumed present, so every "per Power Charge" row counts them; a different count is a contradiction.
            frenzy = self.open_skills is not None and open_skills_module.FRENZY in self.replay.skill_tags(build.skill)
            word, kind = (open_skills_module.FRENZY_COUNT, "Frenzy") if frenzy else (charges_module.COUNT, "Power")
            if counts.get(word, build.charges.charges) != build.charges.charges:
                return self._finish(self._refused([f"charges: the build's count of {kind} Charges differs from the charge method"]))
            counts[word] = build.charges.charges
        if self.tree:
            try:
                passives_catalog.check_tree(self.passives, tuple(build.nodes), self.tree, build.class_name, build.ascendancy)
            except ValueError as exc:
                return self._finish(self._refused(["passives: " + str(exc)]))
        key = (build.skill, build.skill_level)
        flask_rep = None
        conditions, counts = equipment_counts.extend(build, self.gear, build.conditions, counts)  # #352: opt-in with the item properties
        if build.flasks:
            if self.flasks is None:
                return self._finish(self._refused(["flasks: the scorer has no flasks snapshot (flasks=, catalog.flasks)"]))
            try:
                flask_rep = self._flask_report(build)
            except ValueError as exc:
                return self._finish(self._refused(["flasks: " + str(exc)]))
            if build.flask_active is True:  # the community method: the effects hold, so the rows that ask for them apply
                conditions = frozenset(conditions) | flask_module.condition_words(flask_rep)
        applied_buffs = buff_report = None
        if build.buffs:
            if self.buffs is None:
                return self._finish(self._refused(["buffs: the scorer has no skill buffs snapshot (buffs=, catalog.skill_buffs)"]))
            try:
                applied_buffs = self._resolve_buffs(build)
            except ValueError as exc:
                return self._finish(self._refused(["buffs: " + str(exc)]))
            buff_report = self._buff_report(applied_buffs, build)
        aura = None
        if self.auras is not None and applied_buffs is not None:
            # #351 (opt-in): the buff rows a defence total reads, the granted recovery stats and the total Energy Shield.
            from ..combat import aura_effects
            from ..catalog.leech import VOCAB as LEECH_VOCAB
            try:
                aura = aura_effects.resolve(self.auras, self.buffs, applied_buffs, tuple(LEECH_VOCAB), self._buff_uptimes(build))
            except ValueError as exc:
                return self._finish(self._refused(["auras: " + str(exc)]))
        asc = None
        if self.ascendancy is not None:
            asc = ascendancy_module.Plan(self, build, conditions, counts, hand)
            counts = asc.counts
            if asc.refused:
                return self._finish(self._refused(["ascendancy: " + r for r in asc.refused]))
        request = self._request(build, enemy, counts, hand, applied_buffs, conditions)
        defence = bool(getattr(self.replay, "defence_stats", False))

        def totals(rules=asc):
            return defences(self.index, build.class_name, build.level, tuple(build.nodes), tuple(build.items),
                            self.passives, self.gear, build.resistance_penalty, build.rewards, self.weapons,
                            self.armour, conditions, counts, tuple(build.jewels),
                            self.replay.jewel_index, self.replay.keystone_index, self.replay.round3, tuple(build.choices), build.ascendancy,
                            item_quality=self.replay.item_quality, defence_stats=defence, rules=self.rules,
                            extra_rows=(tuple(aura.defence_rows) if aura is not None else ()) + tuple(build.extra_defence_rows) + coins.life_rows(build.extra_stats)
                            + (() if rules is None else tuple(rules.defence_rows)),
                            asc=rules, hit_rules=getattr(self.replay, "hit_rules", False))
        try:
            request = weapon_score.with_shield(self, request, totals)
            run = lambda r: self.replay.run(Actor(MANA), [Target("target", 10 ** 12)], [r], WINDOW_US)  # noqa: E731
            res = run(request) if asc is None else asc.run(request, run, totals, enemy)
        except ValueError as exc:
            return self._finish(self._refused(["hit: " + str(exc)]))
        if not res.result:
            return self._finish(self._refused(["hit: " + g for g in res.gaps]))
        b = res.hits[0].breakdown
        try:
            d = totals()
        except ValueError as exc:
            return self._finish(self._refused(["defences: " + str(exc)]))
        if getattr(self.replay, "conversion", None) is not None:  # #376 (opt-in): the stats the hit's conversion model decided
            d["refused"], d["partial"] = damage_matrix.without({r[:2] for r in self.replay.conversion_stats(request)}, d["refused"], d["partial"])
        aura_report = None
        if self.auras is not None:
            aura_report = self._aura_report(build, aura, d)
            if aura is not None and aura.total_energy_shield and "es_to_mana" not in d.get("keystones", {}).get("flags", ()):
                d = {**d, "EnergyShield": d["EnergyShield"] + aura.total_energy_shield}
        props, unchecked = getattr(self.gear, "itemprops", None), []
        if props is not None:  # #352, opt-in: an item whose attribute requirements the character does not meet cannot be worn
            try:
                short, asked = item_requirements.unmet(props, self.gear, getattr(self.gear, "socketables", None), build.items,
                                                       [(st, v) for _, st, v in self.raw_stats(build)], d["attributes"], build.level,
                                                       unchecked if self.mode else None)
            except ValueError as exc:
                return self._finish(self._refused(["item properties: " + str(exc)]))
            if short:
                return self._finish(self._refused([f"item requirements: {x['slot']} needs {x['needs']} {x['attribute']}, the build has {x['has']}"
                                                   for x in short]))
            if probe is not None:
                probe["requirements"] = asked
        spirit_report = None
        if build.reservations and self.spirit is None:
            return self._finish(self._refused(["spirit: the scorer has no spirit snapshot (hashes={'spirit': ...}, catalog.spirit_reservation)"]))
        if self.spirit is not None and (build.reservations or build.buffs):
            try:
                spirit_report = self._spirit(build, d)
            except ValueError as exc:
                return self._finish(self._refused(["spirit: " + str(exc)]))
            if not spirit_report["legal"]:
                return self._finish(self._refused(["spirit: " + g for g in spirit_module.reasons(spirit_report)]))
        free_spirit = spirit_report
        if free_spirit is None and probe is not None and self.spirit is not None:  # #357: nothing reserved, the pool with the items' base Spirit
            try:
                free_spirit = self._spirit(build, d)
            except ValueError:
                free_spirit = None  # the condition then falls back to the defence totals
        life_pool = d["Life"]
        if aura_report is not None and spirit_report is not None and spirit_report.get("life_reserved_percent"):
            # #351 (opt-in): reserved Life cannot be used (KeywordPopups Reservation): the hits-to-die pool is the unreserved Life.
            from ..combat import aura_effects
            life_pool = aura_effects.unreserved_life(d["Life"], spirit_report["life_reserved_percent"])
            aura_report["unreserved_life"] = {"maximum_life": d["Life"], "reserved_percent": str(spirit_report["life_reserved_percent"]),
                                              "unreserved": life_pool}
        if asc is not None:
            life_pool = asc.usable_life(life_pool)
        _, reward_ignored = class_base.reward_rows(self.index, build.rewards)
        cov, applied, unapplied, refused, partial, _ = coverage_of(
            (b.applied, b.unapplied, b.refused, b.partial), (d["applied"], d["ignored"], d["refused"], d["partial"]),
            [(s, st, why) for s, st, why in reward_ignored], self.coverage_rule != "rows" and self.coverage_rule)
        strike = sum(dict(b.after).values(), Fraction(0))
        bound = res.timed.bindings[0]
        damage = strike * bound.strikes  # one use: every strike of a charge-consuming skill (1 without a charge method)
        damage = damage * self._hits(build)
        charge_info = None
        if bound.charge_use is not None:
            charge_info = {**bound.charge_use, "damage_per_strike": strike, "scope": charges_module.SCOPE}
            if bound.charge_use["charges"] > bound.charge_use["client_base_maximum"]:
                charge_info["above_client_base_maximum"] = True
                charge_info["maximum_note"] = charges_module.MAXIMUM_NOTE
        # Steady-state uses per second as the replay schedules them (encounter.py): a use takes the action time, and the
        # cooldown (scaled by recovery) holds the next one back. Stored uses only add an opening burst, serial recharge keeps one
        # use per cooldown, so the period is the longer of the two.
        rate = Fraction(10 ** 6, bound.period_us)
        if build.support_effects is not None:  # #379 (opt-in): the pauses a support makes the player take
            rate *= build.support_effects.pace
        rate, bound = repeat_score.paced(self, build, enemy, bound, rate)  # #391 (standard mode): a channel's start and end hit nothing
        resistances = tuple((_RESIST[n].lower(), r["capped"]) for n, r in d["resistances"].items() if r["capped"])
        flags = d.get("keystones", {}).get("flags", ())
        # The base Mana cost a coin adds, once and here: every reader of a cost takes it from the bound use.
        cost_rows = [*build.extra_stats, *(probe or {}).get("declared", ())]
        bound = bound.plus_base(coins.mana_cost(cost_rows, self.replay.skill_tags(build.skill), d["Mana"]), "mana_cost_doubled" in flags)
        # Mind Over Matter (#280, engine model choice): all damage left after energy shield is taken from Mana before Life.
        mom = "damage_from_mana_first" in flags
        extra = {**(d["mitigation"]["fields"] if defence else {}), **d.get("rolls", {})}
        pools = incoming.mitigated(
            incoming.Defences(life_pool, d["EnergyShield"], d["Armour"], d["Evasion"], resistances,
                              d.get("armour_elemental", 0), mana=d["Mana"] if mom else 0, mana_share=100 if mom else 0), **extra)
        if flask_rep is not None:  # #332: charm and flask effects change the pools (resistances, reduction, block) by their share of time
            pools = flask_module.apply_defences(pools, flask_rep, build.flask_active,
                                                {_RESIST[n].lower(): r["max"] for n, r in d["resistances"].items()})
            resistances = tuple((n, v) for n, v in pools.resistances if v)  # the survival report shows what the pools hold
        hit = enemy.hit
        dealt = self.replay.intimidated_pct(request)
        if dealt:
            # Intimidated (round 3, engine model choice): the enemy deals that percent less of every damage type of its declared hit.
            hit = replace(hit, reduced_pct=float(dealt))
        immune = tuple(d.get("keystones", {}).get("immune", ()))
        if immune and self.mode:
            # #388: the enemy hit stays whole and the build takes nothing of these types, so the EHP counts the whole hit.
            pools = incoming.immune(pools, immune)
        elif "chaos" in immune:
            # The minimal scorer, whose digest is pinned: its EHP counts the hit without the chaos part, so the immunity lowers it.
            # Chaos Inoculation (#258, engine model choice): the client text says immune to Chaos Damage. Immunity is not a
            # resistance, so penetration does not lower it: the chaos part of the enemy hit is removed. The text does not settle
            # that; the oracle agrees on the pools (oracle.txt rows */keystone_chaos_inoculation), survival has no oracle row.
            hit = replace(hit, damage=tuple((k, v) for k, v in hit.damage if k != "chaos"))
            if not hit.damage:
                return self._finish(self._refused(["survival: the enemy hit is chaos damage only and the build is immune"]))
        if asc is not None:  # #381, opt-in: one-off ascendancy and keystone rules on the enemy hit, the pools and the time to death
            hit = asc.enemy_hit(hit)
            pools = asc.pools(pools, d, hit, flags)
        strikes, uses = strikes or (((hand, b, bound),), rate)
        pace = (probe or {}).get("pace", 1)
        mana_report = paid = None
        if self.mana:
            try:
                mana_report = self._mana(build, d, strikes, uses, mom, flags, (probe or {}).get("declared", ()))
            except ValueError as exc:
                return self._finish(self._refused(["mana: " + str(exc)]))
            if self.leech is not None:  # #353: the Life and Energy Shield the skill pays, once, in the recovery timeline
                paid = paid_pools.of(mana_report, uses, pace)
        s = incoming.survival(pools, hit, enemy.window_s, rules=self.rules)
        if asc is not None:
            asc.describe(pools, hit, s)
        spend = (paid.life if paid is not None else 0.0) - build.extra_life_per_s
        lasts, floor = not s.dies_before, 1.0 if spend > 0 else None
        drawn = (paid.energy_shield if paid is not None else 0.0) - build.extra_energy_shield_per_s
        if lasts and (spend > 0 or drawn > 0):  # #316: what is spent over the window gone from the start, read below only beside the ascendancy rules
            gone = [int(max(x, 0.0) * enemy.window_s) for x in (spend, drawn)]  # whole points
            less = replace(pools, life=max(pools.life - gone[0], 1), energy_shield=max(pools.energy_shield - gone[1], 0))
            lasts = not incoming.survival(less, hit, enemy.window_s, rules=self.rules).dies_before
        survival = {"life": d["Life"], "energy_shield": d["EnergyShield"], "armour": d["Armour"],
                    "evasion": d["Evasion"], "resistances": resistances, "ehp": _sig(s.ehp), "hits": _sig(s.hits),
                    "total_hits": _sig(s.total_hits), "time_to_death": _sig(s.time_to_death), "survives": lasts,
                    "window_s": enemy.window_s}
        if d.get("rolls"):  # #388: the evade cap and extra rolls, so a replay of these pools (evaluation.workloads) meets the same chance
            survival["rolls"] = dict(d["rolls"])
        if immune and self.mode:
            survival["immune"] = immune
        # Every timeline below counts from the same time to death, so none answers otherwise than the search when nothing recovers.
        again = None  # #372: runs the timeline once more for the pools and hit of `score_block`
        opted = flask_rep is not None or self.leech is not None or build.extra_life_per_s or build.extra_energy_shield_per_s
        fight = window_module.aligned(pools, hit, self.rules, enemy.window_s, s.time_to_death) if opted and hit.hit_rate else enemy.window_s
        if flask_rep is not None:
            # #332: the hits-to-die search becomes a timeline with the average flask recovery (the same answer with none).
            rates = flask_rep["rates"]
            tl = flask_module.survives(pools, hit, self.rules, fight, rates["life_per_s"] + build.extra_life_per_s, rates["mana_per_s"], floor,
                                       build.extra_energy_shield_per_s)
            survival["survives"] = tl["survives"]
            survival["flasks"] = self._flask_summary(flask_rep, tl)
            again = sustain_module.steady(rates["life_per_s"] + build.extra_life_per_s, rates["mana_per_s"], build.extra_energy_shield_per_s)
        if defence:
            # Opt-in (#316): what block, deflection and damage taken did to the hit, and the recoup rows (reported, not in the hit count).
            # Block and deflection apply only to a hit that declares its kind (`incoming.SourcedHit`); a plain profile hit gets neither.
            inc_hit = incoming.taken_per_hit(pools, hit, rules=self.rules)
            survival["mitigation"] = {"block_chance": inc_hit.block_chance, "deflect_chance": inc_hit.deflect_chance,
                                      "damage_chance": inc_hit.damage_chance,
                                      "recoup": (defence_taken.recoup_report(d["mitigation"]["sums"], s, self.rules.recoup_seconds)
                                                   if d["mitigation"]["sums"].recoup else {})}
        if (build.extra_life_per_s or build.extra_energy_shield_per_s) and self.leech is None and flask_rep is None and hit.hit_rate:
            survival["survives"] = leech_module.survives(pools, hit, self.rules, fight,
                                                         {"life": build.extra_life_per_s, "mana": 0.0,
                                                          "energy_shield": build.extra_energy_shield_per_s}, life_floor=floor)["survives"]
            again = sustain_module.steady(build.extra_life_per_s, 0.0, build.extra_energy_shield_per_s)
        if self.leech is not None:
            # Opt-in (#354): leech, regeneration, recovery on hit and on kill. The hits-to-die search becomes a timeline with them.
            sustained = None if self.sustain is None else sustain_score.Run(self, build, d["attributes"], flask_rep, conditions)
            try:
                rep, rates = self._leech(build, d, strikes, uses * pace, flags, aura.recovery if aura is not None else (), sustained)
            except ValueError as exc:
                return self._finish(self._refused(["leech: " + str(exc)]))
            if flask_rep is not None:  # the flask recovery of #332 keeps counting beside it
                rates = {**rates, "life": rates["life"] + flask_rep["rates"]["life_per_s"], "mana": rates["mana"] + flask_rep["rates"]["mana_per_s"]}
            if build.extra_energy_shield_per_s:
                rates = {**rates, "energy_shield": rates["energy_shield"] + build.extra_energy_shield_per_s}
            moving = any(rates.values()) or build.extra_life_per_s or paid is not None
            if build.extra_life_per_s:
                rates = {**rates, "life": rates["life"] + build.extra_life_per_s}
            recharge = rep["recharge_per_second"] if d["EnergyShield"] else 0.0
            tl = sustain_report = None
            if sustained is not None:  # opt-in (`combat.sustain`): one timeline with recoup, conditional recovery, Guard and the rest
                tl, sustain_report = sustained.finish(rep, rates, d, pools, hit, fight, uses * pace, bound, sum(x.crit_pct for _, x, _ in strikes) / len(strikes),
                                                      self.replay.skill_tags(build.skill), flags, paid)
                recharge, rep["recharge_delay_s"] = sustain_report["recharge_per_s"], sustain_report["recharge_delay_s"]
                again = sustained.again
                if tl is not None:
                    survival["survives"] = tl["survives"]
            elif hit.hit_rate and (moving or recharge):
                flow = (rates, recharge) if paid is None else paid.flow(rates, recharge, rep["recharge_delay_s"])
                tl = leech_module.survives(pools, hit, self.rules, fight, *flow, rep["recharge_delay_s"], life_floor=floor)
                survival["survives"] = tl["survives"]
                again = sustain_module.steady(flow[0]["life"], flow[0]["mana"], flow[0]["energy_shield"], flow[1], rep["recharge_delay_s"])
            survival["recovery"] = {k: (_sig(v) if isinstance(v, float) else v) for k, v in
                                    {"life_per_s": rates["life"], "mana_per_s": rates["mana"], "energy_shield_per_s": rates["energy_shield"],
                                     "energy_shield_recharge_per_s": recharge, "energy_shield_recharge_delay_s": rep["recharge_delay_s"]}.items()}
            survival["recovery"].update(
                leech=self._plain(rep["leech"]), regeneration=self._plain(rep["regeneration"]), on_hit=self._plain(rep["on_hit"]),
                on_kill=self._plain(rep["on_kill"]), stats_read=rep["stats_read"], unread=rep["unread"], scenario=rep["scenario"],
                timeline=None if tl is None else {"died_at_s": None if tl["died_at_s"] is None else _sig(tl["died_at_s"]),
                                                  "life_left": _sig(tl["life_left"]), "energy_shield_left": _sig(tl["energy_shield_left"])})
            if sustain_report is not None:
                survival["recovery"]["sustain"] = self._plain(sustain_report)
        if self.mana:
            survival["mana"] = mana_report
            if self.leech is not None:
                # Sustain with the leech model: its Mana per second (regeneration, leech, on hit, on kill) against the skill's Mana cost.
                cost = survival["mana"]["cost_per_second"] if pace == 1 else _sig(survival["mana"]["cost_per_second"] * float(pace))
                gain = rates["mana"]
                survival["recovery"]["mana_sustain"] = {"gain_per_s": _sig(gain), "cost_per_s": cost,
                                                        "ratio": None if not cost else _sig(gain / cost), "sustains": gain >= cost}
                survival["recovery"].update(self._plain(paid_pools.sustain(paid, rates, recharge, rep["recharge_delay_s"])))
        if asc is not None:
            survival["ascendancy"] = {"stats": sorted({st for _, st, _ in asc.consumed}), **asc.report}
            cov, applied, unapplied, refused, partial = asc.count(applied, unapplied, refused, partial)
        if probe is not None:
            probe.update(request=request, crit_pct=float(b.crit_pct), melee="Melee" in self.replay.skill_tags(build.skill), breakdown=b, strikes=bound.strikes, bound=bound, flags=flags, rate=rate,
                         totals={**{k: d[k] for k in ("Life", "Mana", "EnergyShield", "Spirit", "Armour", "Evasion")}, **d["attributes"]},
                         resist={name: v["capped"] for name, v in d["resistances"].items()}, resistances=d["resistances"],
                         survival=survival,
                         ailment_hit=(b.ranges, b.crit_multiplier, b.crit_pct, b.hit_pct, rate * bound.strikes * self._hits(build)),
                         pools=pools, enemy_hit=hit, spirit=free_spirit, taken_sums=d["mitigation"]["sums"] if defence else None,
                         raw_pools=(life_pool, d["EnergyShield"]), ascendancy=asc, defence_applied=d["applied"], items=d["items"],
                         recovery=again, fight=fight, spends=spend > 0 or drawn > 0,
                         mitigation=d["mitigation"]["fields"] if defence else {})
        ranked = cov >= self.threshold
        reasons = () if ranked else (f"coverage {float(cov):.4f} below threshold {float(self.threshold):.4f}",)
        return self._finish(Score(
            "scored", reasons, ranked, damage * rate, damage, strike * 100 / b.hit_pct if b.hit_pct else None, rate,
            b.hit_pct, survival, cov, self.threshold, applied, unapplied, refused, partial, self.rule, self.pins,
            charges=charge_info, buffs=buff_report, spirit=spirit_report, auras=aura_report, gaps=self._gaps(build, unchecked)))


def to_candidate(identity, spend, score: Score, seed=0):
    """A `chayula.frontier.Candidate` for one scored build. An unranked or refused build is unsupported (`Report.excluded`),
    never a low score. Only damage, survival and spend are measured: route, boss and clear axes stay unmeasured, and setup is
    zero because this model has no setup."""
    from ..chayula import frontier as F
    ok = score.status == "scored"
    live = ok and score.fully_covered
    survives = bool(live and score.survival["survives"])
    return F.Candidate(identity, spend, (F.Obs(
        seed, legal=True, supported=live, ok=ok, route_survived=survives, route_done=False, stat_ok=survives,
        mob_ok=survives, stat_dps=score.dps if live else None, setup=0 if live else None),))


def rank(entries, seed=0):
    """Deterministic ranking of [(identity, spend, Score)]: ranked builds by dps (descending), then identity; the rest are
    excluded with their reasons. Returns (ranking, excluded, frontier report). A build whose skill is not settled (`Score.not_covered`,
    standard mode) comes after every settled one, however high its dps, because that number may err; the frontier, which recommends, leaves it out."""
    from ..chayula import frontier as F
    ids = [e[0] for e in entries]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate candidate id")
    report = F.compare([to_candidate(i, s, sc, seed) for i, s, sc in entries], (seed,), F.Settings(cap=10 ** 9))
    ranking = sorted(((i, sc) for i, _, sc in entries if sc.status == "scored" and sc.ranked),
                     key=lambda e: (e[1].not_covered is not None, -e[1].dps, e[0]))
    excluded = {i: (sc.reasons or ("not scored",)) for i, _, sc in entries if not (sc.status == "scored" and sc.ranked)}
    return ranking, excluded, report


unique_jewels_module.install(ClientScorer)


def support_wording_hash(wording):
    """SHA-256 of a `hit_supports.game_requires` map."""
    return content_hash({k: list(v) for k, v in sorted(wording.items())})


def from_client(install, tools, hashes, threshold=THRESHOLD, supports="v3", coverage="rows", support_wording=None, round3=False,
                mana=False, passives="v2", tree="", links2=False, defence_stats=False, deployables=False, hit_rules=False, read=None):
    """A ClientScorer from a Steam install and the reader tools, every snapshot pinned to a given SHA-256.

    hashes: {name: hash} for PIN_KEYS, and optionally "jewels" (catalog.jewels/1, #247), "keystones" (catalog.keystones/1,
    #258) and "charges" (catalog.skill_charges/1, #298: lets a build carry a `combat.charges.ChargeMethod`), "uptime" (catalog.charge_sources/2, #309: enables `score_uptime`) and "mages_legacy" (catalog.mages_legacy/1, #301: the unique belt's
    legacy lines give their stats; the rule id gains `+mages-legacy`): without "jewels"
    a build with jewels is refused, without "keystones" a keystone flag stays unapplied, and every pin
    and digest is the same as before. Raises when a capture differs from its hash. supports: the support catalog of the
    damage snapshot ("v3", typed-hit/8: supports read from the client stat text; "v2" and "v1", a hand table, are retired). coverage: "rows" (the pinned rule) or "defence-read".
    support_wording (supports "v3" only): the SHA-256 of the wording map (`support_wording_hash`). v3 support rows then carry
    the game's condition words ("against Immobilised enemies") from the stat's client description instead of the stat id
    words, so a caller's lexicon conditions match them. The map is rebuilt from the client and must equal the hash; the score
    rule id gains `+support-wording` and the pins list the hash. round3: the round 3 rules (stat lexicon version 2, `combat.round3`); the
    score rule id gains `+round3`.
    hit_rules (#388): critical hits rolled twice, double damage, whole minimum and maximum damage, the accuracy of an attack at a declared distance and damage that bypasses
    Energy Shield are read (`combat.client_hits`, `combat.client_pools`); the rule gains "+hit-rules".
    defence_stats (#316, needs round3): damage taken, block, deflection, recoup and the other defence stat rows are read (stat lexicon
    version 4, `combat.defence_taken`); `hashes["constants"]` is then the hash of the client constants /3 snapshot; the rule id gains
    `+defence`; `survival["mitigation"]` reports the chances and the recoup rows.
    mana (#280): the mana pool, regeneration and sustain are reported in `survival["mana"]` and the rule id gains `+mana`.
    passives (#289): "v2" (the pinned snapshot) or "v3" (catalog.passives/3, with the switchable node options; the passives hash is that of
    the /3 snapshot). With "v3" the build's class and ascendancy select the option of a switchable node everywhere the passives are read
    (hit, defences, mana), and the rule id gains `+options`. "v4" is /3 plus the passive tree (catalog.passives/4). tree (#303, needs
    "v4"): "on-tree" or "connected" refuses a build with nodes off the tree (or not joined to the class start); the rule id gains
    `+tree` or `+tree-connected`. Optional hashes "item_quality" (catalog.item_quality/1, #305: worn items' "quality" is applied, 0 to the
    client maximum; the rule id gains `+quality`), "socketables" (catalog.socketables/1, #321: the items' `soul_cores` give their client stats by item class, Bonded ones with the Wisdom of the Maji node or a Fox Idol in the item; the rule id gains `+socketables`), "marks" (catalog.mark_effects/1, needs round3: the enemy state ("Marked", effect id)) and
    "buffs" (catalog.skill_buffs/1, #320: a build may carry `combat.buffs.BuffSkill` values; the rule id gains `+buffs`) and
    "spirit" (catalog.spirit_reservation/2, #351: the Spirit pool, what persistent skills reserve and a refusal when the reservation exceeds
    the pool; `Build.reservations` and the reserving skills of `Build.buffs`; the rule id gains `+spirit`) and
    "auras" (catalog.aura_effects/2, #351: the buff rows of `Build.buffs` reach the defences, granted recovery stats the leech model, "Total
    Maximum Energy Shield" the pool, the effect of buffs on you scales them, the Presence radius of the build replaces the base radius in
    `score_uptime`, and reserved Life leaves the hits-to-die pool; `Score.auras` reports it; the rule id gains `+auras`) and
    "flasks" (catalog.flasks/1, #332: a build may carry `combat.flasks.Item`s; the flask effects change the pools, the flask recovery the
    survival timeline and `score_uptime` takes the flask uptimes; the rule id gains `+flasks`).
    "unique_jewels" (catalog.unique_jewels/1, #380, needs "jewels": every jewel of a build, unique and radius jewels included, is folded
    into the passives; the rule id gains `+unique-jewels` when the build has jewels) and
    "ascendancy" (catalog.ascendancy_rules/1, #381: one-off rules of ascendancy notables and keystones on the hit, the defence totals, the
    pools and the time to death, `combat.ascendancy`; `survival["ascendancy"]` lists the stats used; the rule id gains `+ascendancy`),
    "leech" (catalog.leech/1, #354: leech, regeneration, recovery on hit and on kill in `survival["recovery"]` and in the survival timeline;
    the scorer's `leech_scenario` or the build's enemy level and rarity give the Leech Resistance; the rule id gains `+leech`) and
    "sustain" (catalog.sustain/1, #332, #352, #354: recoup, conditional recovery, Guard and the wider flask stats in one survival timeline; it
    carries its own leech and flask snapshots; the rule id gains `+sustain`).
    "open_skills" (catalog.open_skills/4, #391: spear, one-handed sword, crossbow and Talisman bases and more skills are read, skipped base stats
    count as unread and `Score.gaps` lists the skill's stats the hit does not read; the rule id gains `+open`; docs/specs/open-skills.md).
    links2 (#313): cost, timing, profile and damage snapshots are the /2 captures (`gem_links2`: the additional effects of gems, such as
    Dreamer's Wrath, are replayable) and conversions is /3; the hashes are those of the /2 snapshots. Default False keeps every pin.
    A stat set the client says deals no damage is always refused (catalog.no_damage, #391): read from the client on each call, no pin.
    read: a `catalog.kept.Reader`, else every capture reads the client. With no option on this is the minimal scorer of the older records;
    `evaluation.modes.standard` is the scorer with every finished model on, the one to start from."""
    from ..catalog import kept
    read = read or kept.direct
    from ..catalog import (action_profiles, enemy_states, gear, jewels, keystones, no_damage, passives as passives_catalog, skill_conversions, skill_costs, skill_timing, typed_v3)
    if "enemy_states" in hashes and not round3:
        raise ValueError("an enemy states hash needs round3")
    if deployables and "deployables" not in hashes:
        raise ValueError("deployables need the hash of the deployables snapshot")
    missing = [k for k in PIN_KEYS if k not in hashes]
    if missing:
        raise ValueError(f"missing snapshot hashes: {missing}")
    if defence_stats and not round3:
        raise ValueError("defence stats need round3")
    if deployables:  # #333, opt-in: the input snapshots made ready for deployed children; their hashes are their own
        from ..catalog import deployables as deployables_catalog
        promoted = read(deployables_catalog.captures, install, tools, supports)
    constants = read(client_constants.capture_pinned, install, tools, hashes["constants"], defence=defence_stats)
    inputs = []
    for module, key in ((skill_costs, "cost"), (skill_timing, "timing"), (action_profiles, "profile"), (typed_v3, "damage")):
        if deployables:
            snap = promoted[key]
        elif links2:  # #313: the /2 snapshots (additional effects of gems), pinned by the caller's hashes
            snap = (read(module.capture, install, tools, supports, links2=True) if module is typed_v3 else read(module.capture2, install, tools))
        else:
            snap = read(module.capture, install, tools, supports) if module is typed_v3 else read(module.capture, install, tools)
        inputs.extend((snap, hashes[key]))
    costs = inputs[0]
    if passives not in ("v2", "v3", "v4"):
        raise ValueError(f"unknown passives snapshot {passives!r}")
    pas, gears = read(passives_catalog.capture, install, tools, overrides=passives == "v3", tree=passives == "v4"), read(gear.capture, install, tools)
    conv = promoted["conversions"] if deployables else read(skill_conversions.capture, install, tools, links2=links2)
    classes = read(class_base.capture, install, tools)
    jewel_snap = read(jewels.capture, install, tools) if "jewels" in hashes else None
    keystone_snap = read(keystones.capture, install, tools) if "keystones" in hashes else None
    if "enemy_states" in hashes and not round3:
        raise ValueError("an enemy states hash needs round3")
    states_snap = read(enemy_states.capture, install, tools) if "enemy_states" in hashes else None
    if "marks" in hashes and not round3:
        raise ValueError("a marks hash needs round3")
    replay = DamageReplay(*inputs, passives=(pas, hashes["passives"]), gear=(gears, hashes["gear"]), constants=constants,
                          conversions=(conv, hashes["conversions"]), class_base=(classes, hashes["class_base"]),
                          jewels=(jewel_snap, hashes["jewels"]) if jewel_snap is not None else None,
                          keystones=(keystone_snap, hashes["keystones"]) if keystone_snap is not None else None, round3=round3,
                          defence_stats=defence_stats, enemy_states=(states_snap, hashes["enemy_states"]) if states_snap is not None else None)
    replay.hit_rules = bool(hit_rules)
    replay.no_damage = no_damage.load(read(no_damage.capture, install, tools), inputs[6]["sources"])
    if "damage_conversion" in hashes:  # #376, opt-in: two step conversion, gain as extra, penetration (`combat.damage_matrix`)
        from ..catalog import damage_conversion
        replay.enable_conversion(damage_conversion.load(read(damage_conversion.capture, install, tools, links2), hashes["damage_conversion"]))
    if "item_quality" in hashes:
        from ..catalog import item_quality
        replay.item_quality = item_quality.load(read(item_quality.capture, install, tools), hashes["item_quality"])
    if "marks" in hashes:
        from ..catalog import mark_effects
        replay.marks = mark_effects.load(read(mark_effects.capture, install, tools), hashes["marks"])
    if support_wording:
        if supports not in ("v3", "v4"):
            raise ValueError("support_wording needs the v3 or v4 support catalog")
        from ..catalog import client_stats, hit_supports
        wording = hit_supports.game_requires(inputs[6]["supports"], client_stats.load_support(
            read(client_stats.capture, install, tools), read(client_stats.capture_support, install, tools)))
        if support_wording_hash(wording) != support_wording:
            raise ValueError("stale support wording: " + support_wording_hash(wording))
        replay.support_wording = wording
    armour = armour_bases.load(read(armour_bases.capture, install, tools), hashes["armour"])
    snap = read(monster_stats.capture, install, tools)
    if content_hash(snap) != hashes["monsters"]:
        raise ValueError("stale monster stats snapshot: " + content_hash(snap))
    charge_snap = None
    if "charges" in hashes:
        from ..catalog import skill_charges
        charge_snap = skill_charges.load(read(skill_charges.capture, install, tools), hashes["charges"])
    ailments_snap = skill_dot_rows = None
    if "ailments" in hashes:
        from ..catalog import ailments as ailments_catalog
        ailments_snap = ailments_catalog.load(read(ailments_catalog.capture, install, tools), hashes["ailments"])
    if "skill_dot" in hashes:
        from ..catalog import skill_dot
        skill_dot_rows = skill_dot.load(read(skill_dot.capture, install, tools), hashes["skill_dot"])
    conditions_snap = None
    if "conditions" in hashes:  # #343, opt-in: thresholds, durations and vocabulary of the conditional wordings (`score_uptime`)
        from ..catalog import condition_keywords
        conditions_snap = condition_keywords.load(read(condition_keywords.capture, install, tools), hashes["conditions"])
    stun_snap = None
    if "stun" in hashes:  # #345, opt-in: `score_stun`
        from ..catalog import stun as stun_catalog
        stun_snap = stun_catalog.load(read(stun_catalog.capture, install, tools), hashes["stun"])
    uptime_snap = None
    if "uptime" in hashes:
        from ..catalog import charge_sources
        uptime_snap = charge_sources.load(read(charge_sources.capture, install, tools), hashes["uptime"])
    buffs_snap = None
    if "buffs" in hashes:
        from ..catalog import skill_buffs
        buffs_snap = skill_buffs.load(read(skill_buffs.capture, install, tools), hashes["buffs"])
    flasks_snap = None
    if "flasks" in hashes:
        from ..catalog import flasks as flask_catalog
        flasks_snap = flask_catalog.load(read(flask_catalog.capture, install, tools), hashes["flasks"])
    sustain_snap = None
    if "sustain" in hashes:  # #354, opt-in: the recovery model with its own leech and flask snapshots (`ClientScorer(sustain=)`)
        from ..catalog import sustain as sustain_catalog
        sustain_snap = sustain_catalog.load(read(sustain_catalog.capture, install, tools), hashes["sustain"])
    leech_snap = None
    if "leech" in hashes:  # #354, opt-in: leech, regeneration, recovery on hit and on kill (`ClientScorer(leech=)`)
        from ..catalog import leech as leech_catalog
        leech_snap = leech_catalog.load(read(leech_catalog.capture, install, tools), hashes["leech"])
    legacy_snap = None
    if "mages_legacy" in hashes:
        from ..catalog import mages_legacy
        legacy_snap = mages_legacy.load(read(mages_legacy.capture, install, tools), hashes["mages_legacy"])
    if legacy_snap is not None:
        replay.inputs[2].legacy = legacy_snap  # the index this call created, not a caller's
    if "socketables" in hashes:
        from ..catalog import socketables
        replay.inputs[2].socketables = socketables.load(read(socketables.capture, install, tools), hashes["socketables"])
    if "item_properties" in hashes:  # #352, opt-in: requirements, per-socket and per-corrupted-item stats, alternate quality
        from ..catalog import item_properties
        replay.inputs[2].itemprops = item_properties.load(read(item_properties.capture, install, tools), hashes["item_properties"])
    darkness_snap = None
    if "darkness" in hashes:  # #311, opt-in: the Darkness and Eclipse constants (`score_eclipse`)
        from ..catalog import darkness as darkness_catalog
        darkness_snap = darkness_catalog.load(read(darkness_catalog.capture, install, tools), hashes["darkness"])
    deployed_snap = None
    if deployables:  # #333, opt-in: totems, ballistae and traps (`ClientScorer.score_deployed`); its hash is "deployables"
        from ..catalog import deployables as deployables_catalog
        deployed_snap = deployables_catalog.load(promoted["deployables"], hashes["deployables"])
        replay.enable_deployables(deployed_snap)
    extra = ((("deployables",) if deployed_snap else ()) + (("jewels",) if jewel_snap else ()) + (("darkness",) if darkness_snap else ()) + (("keystones",) if keystone_snap else ())
             + (("enemy_states",) if states_snap else ()) + (("charges",) if charge_snap else ())
             + (("mages_legacy",) if legacy_snap else ()) + (("uptime",) if uptime_snap else ())
             + (("ailments",) if ailments_snap else ()) + (("skill_dot",) if skill_dot_rows else ()) + (("elemental",) if "elemental" in hashes else ())
             + (("durations",) if "durations" in hashes else ())
             + (("item_quality",) if "item_quality" in hashes else ()) + (("marks",) if "marks" in hashes else ()) + (("buffs",) if buffs_snap else ())
             + (("socketables",) if "socketables" in hashes else ()) + (("item_properties",) if "item_properties" in hashes else ())
             + (("flasks",) if flasks_snap else ()) + (("stun",) if stun_snap else ()) + (("conditions",) if conditions_snap else ())
             + (("leech",) if leech_snap else ()) + (("sustain",) if sustain_snap else ()))
    extra += tuple(k for k in ("dreamers_wrath", "granted", "spirit", "minions", "delivery", "skill_geometry", "auras", "gems", "dot_rules", "block", "actions", "open_skills", "support_effects") if k in hashes)  # #315, #338, #351, #361, #372, #373, opt-in pins
    extra += tuple(k for k in ("minion_model", "minion_monsters", "minion_skills") if k in hashes)  # #330, opt-in
    extra += ("damage_conversion",) if "damage_conversion" in hashes else ()  # #376, opt-in pin
    extra += ("resources",) if "resources" in hashes else ()  # #375, opt-in pin
    extra += ("curse_warcry",) if "curse_warcry" in hashes else ()  # #368, opt-in pin
    extra += ("held_buffs",) if "held_buffs" in hashes else ()  # #351, opt-in pin
    extra += ("ascendancy",) if "ascendancy" in hashes else ()  # #381, opt-in pin
    extra += ("debuffs",) if "debuffs" in hashes else ()  # #378, opt-in pin
    extra += ("movement",) if "movement" in hashes else ()  # #370, opt-in pin
    extra += ("unique_jewels",) if "unique_jewels" in hashes else ()  # #380, opt-in pin

    pins = {k: hashes[k] for k in PIN_KEYS + extra}
    if support_wording:
        pins["support_wording"] = support_wording
    scorer = ClientScorer(replay, costs, armour, pins, threshold,
                        monster_stats.load(snap, hashes["monsters"]),
                        {"costs": costs, "profiles": inputs[4], "damage": inputs[6], "passives": pas, "gear": gears,
                         **({"jewels": jewel_snap} if jewel_snap else {}),
                         **({"keystones": keystone_snap} if keystone_snap else {}),
                         **({"enemy_states": states_snap} if states_snap else {})},
                        coverage, mana, charge_snap, tree, legacy_snap, uptime_snap, buffs_snap, ailments_snap, skill_dot_rows,
                        flasks=flasks_snap, stun=stun_snap, leech=leech_snap, sustain=sustain_snap)
    scorer.darkness = darkness_snap
    scorer.conditions = conditions_snap
    if "dreamers_wrath" in hashes:  # #338, opt-in: the explosion of the Herald of Chayula and the rules of Consume (`score_dreamers_wrath`)
        from ..catalog import dreamers_wrath as dw_catalog
        scorer.dreamers_wrath = dw_catalog.load(read(dw_catalog.capture, install, tools), hashes["dreamers_wrath"])
    if "dot_rules" in hashes:  # #315, opt-in: the full ailment and damage over time vocabulary (`score_dot`)
        from ..catalog import dot_rules
        scorer.dot_rules = dot_rules.load(read(dot_rules.capture, install, tools), hashes["dot_rules"])
    if "granted" in hashes:
        from ..catalog import granted_skills
        scorer.granted = granted_skills.load(read(granted_skills.capture, install, tools), hashes["granted"])
    scorer.deployables = deployed_snap
    if "delivery" in hashes:  # #361, opt-in: projectiles, pierce, chain, fork and area against declared targets (`score_delivery`)
        from ..catalog import delivery as delivery_catalog, skill_geometry
        if "skill_geometry" not in hashes:
            raise ValueError("the delivery model also needs the skill geometry /4 hash (hashes['skill_geometry'])")
        scorer.delivery = delivery_catalog.load(read(delivery_catalog.capture, install, tools), hashes["delivery"])
        scorer.skill_geometry = skill_geometry.load(read(skill_geometry.capture, install, tools, 4), hashes["skill_geometry"])
    if "gems" in hashes:  # #373, opt-in: gem levels, quality and supports (`score_gems`)
        from ..catalog import gem_levels as gem_levels_catalog
        scorer.gems = gem_levels_catalog.load(read(gem_levels_catalog.capture, install, tools), hashes["gems"])
        if getattr(scorer, "granted", None) is None:  # who grants what (`Inputs.granted`), at its own pinned hash
            from ..catalog import granted_skills
            scorer.granted = granted_skills.load(read(granted_skills.capture, install, tools))
    if {"actions", "stun", "durations", "delivery"} & set(hashes):  # #345, #353, #361: what `score_stun`, `score_timing` and `score_delivery`
        from ..catalog import action_stats                          # read of the skill and its supports; checked against its hash when given
        found = read(action_stats.capture, install, tools)
        scorer.actions = action_stats.load(found, hashes.get("actions") or content_hash(found))
    if "resources" in hashes:  # #375, opt-in: Glory, Combo, Infusions and Darkness (`score_resources`)
        from ..catalog import resources as resources_catalog
        scorer.resources = resources_catalog.load(read(resources_catalog.capture, install, tools), hashes["resources"])
    if "movement" in hashes:  # #370, opt-in: movement speed and travel over a declared route (`score_movement`)
        from ..catalog import movement as movement_catalog
        if not {"uptime", "conditions"} <= set(hashes):
            raise ValueError("the movement model also needs the hashes 'uptime' and 'conditions'")
        scorer.movement = movement_catalog.load(read(movement_catalog.capture, install, tools), hashes["movement"])
    if "durations" in hashes:  # #353, opt-in: skill effect durations (`score_timing`)
        from ..catalog import skill_durations
        scorer.durations = skill_durations.load(read(skill_durations.capture, install, tools), hashes["durations"])
    if "block" in hashes:  # #372, opt-in: block, deflection, Runic Ward and Parry against a declared enemy hit (`score_block`)
        from ..catalog import block as block_catalog
        scorer.block = block_catalog.load(read(block_catalog.capture, install, tools), hashes["block"])
        if hit_rules:  # #388: the skills whose attacks make no accuracy roll
            replay.always_hits = client_hits.sure_parts(scorer.block["skills"][client_hits.ALWAYS_HIT], inputs[6]["parts"])
    if "minions" in hashes:  # #351, opt-in: the minion model's count of minions for minion skills that reserve Spirit
        from ..catalog import minion_stats
        scorer.minions = minion_stats.load(read(minion_stats.capture, install, tools), hashes["minions"])
    if "minion_model" in hashes:  # #330, opt-in: the score of the minions (`score_minions`)
        from ..catalog import minion_model
        if any(k not in hashes for k in ("minions", "minion_monsters", "minion_skills", "ailments", "elemental", "stun")):
            raise ValueError("the minion score also needs the minions, minion_monsters, minion_skills, ailments, elemental and stun hashes")
        scorer.minion_model = minion_model.load(read(minion_model.capture, install, tools), hashes["minion_model"])
    if "minion_monsters" in hashes:
        from ..catalog import minion_monsters
        scorer.minion_monsters = minion_monsters.load(read(minion_monsters.capture, install, tools), hashes["minion_monsters"])
    if "minion_skills" in hashes:
        from ..catalog import minion_skills
        scorer.minion_skills = minion_skills.load(read(minion_skills.capture, install, tools), hashes["minion_skills"])
    if "spirit" in hashes:  # #351, opt-in: the Spirit pool, reservation and legality (`Build.reservations`, persistent buffs)
        from ..catalog import spirit_reservation
        scorer.spirit = spirit_reservation.load(read(spirit_reservation.capture, install, tools), hashes["spirit"])
        scorer.rule += spirit_module.SUFFIX
    if "support_effects" in hashes:  # #379, opt-in: the support stats other models read (`score_supported`)
        from ..catalog import support_effects as support_catalog
        lacks = [n for n in ("gems", "ailments", "dot_rules", "elemental", "stun", "leech") if n not in hashes]
        if lacks:
            raise ValueError("the support effects also need the hashes " + ", ".join(repr(n) for n in lacks))
        scorer.support_effects = support_catalog.load(read(support_catalog.capture, install, tools), hashes["support_effects"])
    if "auras" in hashes:  # #351, opt-in: buff effects beyond the hit (defences, recovery, effect on self, Presence radius, unreserved Life)
        from ..catalog import aura_effects as aura_catalog
        from ..combat import aura_effects
        scorer.auras = aura_catalog.load(read(aura_catalog.capture, install, tools), hashes["auras"])
        scorer.rule += aura_effects.SUFFIX
    if "ascendancy" in hashes:  # #381, opt-in: one-off rules of ascendancy notables and keystones (`combat.ascendancy`)
        from ..catalog import ascendancy_rules
        scorer.ascendancy = ascendancy_rules.load(read(ascendancy_rules.capture, install, tools), hashes["ascendancy"])
        scorer.rule += ascendancy_module.SUFFIX
    if "open_skills" in hashes:  # #391, opt-in: weapon bases the hit refuses by default, and what the hit does not read of a skill
        from ..catalog import open_skills as open_catalog
        from ..combat import open_skills
        scorer.open_skills = replay.open_skills = open_skills.Open(open_catalog.load(read(open_catalog.capture, install, tools), hashes["open_skills"]))
        scorer.rule += open_skills.SUFFIX
    if "curse_warcry" in hashes:  # #368, opt-in: curse and warcry skills (`score_curses`, `score_warcry`)
        from ..catalog import curse_warcry
        scorer.curse_warcry = curse_warcry.load(read(curse_warcry.capture, install, tools), hashes["curse_warcry"])
    if "held_buffs" in hashes:  # #351, opt-in: Archon buffs, timed and staged buffs (`score_held_buffs`)
        from ..catalog import held_buffs
        scorer.held_buffs = held_buffs.load(read(held_buffs.capture, install, tools), hashes["held_buffs"])
    if "debuffs" in hashes:  # #378, opt-in: Armour Break, Exposure and other debuffs on the enemy (`score_debuffs`)
        from ..catalog import debuffs as debuffs_catalog
        scorer.debuffs = debuffs_catalog.load(read(debuffs_catalog.capture, install, tools), hashes["debuffs"])
    if "unique_jewels" in hashes:  # #380, opt-in: unique and radius jewels, folded into the passives (`combat.unique_jewels`)
        from ..catalog import unique_jewels as unique_catalog
        if jewel_snap is None:
            raise ValueError("unique jewels need the jewels hash")
        scorer.unique_jewels = unique_catalog.load(read(unique_catalog.capture, install, tools), hashes["unique_jewels"],
                                                  4 if defence_stats else 2 if round3 else 1)
        unique_catalog.check_pairing(scorer.unique_jewels, replay.jewel_index, scorer.passives)
    if "elemental" in hashes:  # #344, opt-in: shock, chill, freeze and electrocute (`score_elemental`)
        from ..catalog import elemental_ailments
        scorer.elemental = elemental_ailments.load(read(elemental_ailments.capture, install, tools), hashes["elemental"])
    return scorer
