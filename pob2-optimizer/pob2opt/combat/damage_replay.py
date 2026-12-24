"""Single connected base hits from validated client rows and timed actions."""
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..domain.identity import content_hash
from ..catalog import enemy_states as enemy_states_catalog
from ..catalog import class_base as class_catalog, client_constants, gear as gear_catalog, jewels as jewels_catalog, keystones as keystones_catalog, no_damage, passives as passives_catalog, skill_conversions
from ..catalog.implicits import weapon_ranges
from ..catalog.hit_supports import is_v3, scale as scale_supports, v3_rows
from ..catalog.stat_sets import DAMAGE_STATS, STATUSES
from .encounter import Action, Result
from .mitigation import Enemy
from .typed_hit import Breakdown, CritInput, FollowUp, resolve_hit
from ..catalog import item_quality as item_quality_catalog
from ..catalog import damage_conversion as conversion_vocab
from . import ascendancy as ascendancy_module, buffs as buffs_module, client_build, client_hits, client_rules, conversion, damage_matrix, modifiers, open_skills as open_module, repeats as repeats_module
from . import hit_kind, round3 as round3_module, weapon_needs
from .events import DEFAULT_MAX_EVENTS, EventLimitExceeded
from .timed_replay import TRIGGERS, TimedReplay, TimedRequest, TimedReport, released
from .triggers import TRIGGERED_WORDS


@dataclass(frozen=True)
class HitRequest:
    at_us: int
    skill: str
    level: int
    target: str
    delay_us: int = 0
    speed_pct: int = 100
    recovery_pct: int = 100
    drain_during_action: bool = False
    supports: tuple[tuple[str, int], ...] = ()
    enemy: Enemy = Enemy()
    followups: tuple[FollowUp, ...] = ()
    part: int = 1
    accuracy: int | None = None
    nodes: tuple[int, ...] = ()  # allocated passive graph ids (typed-hit/5 and later)
    items: tuple = ()  # worn items as catalog.gear.item_modifiers takes them (typed-hit/5 and later)
    character: tuple | None = None  # (class name, level) for the base accuracy when accuracy is None (typed-hit/5)
    # typed-hit/7: the game's condition strings that hold, matched verbatim against the rows' `requires` entries.
    conditions: frozenset = frozenset()
    # typed-hit/7: {counted wording: n} for rows that count something ("per Frenzy Charge"): value x n.
    counts: dict = field(default_factory=dict)
    # Campaign rewards taken ("all", a collection of reward ids, or None for none): their attribute rows (Dex) join the
    # base accuracy of a `character` hit, as `class_base.character` does. Default None keeps every earlier result.
    rewards: object = None
    # Jewels in allocated passive sockets, as catalog.jewels.resolve takes them (needs a jewels snapshot). Default () keeps
    # every earlier result.
    jewels: tuple = ()
    # Round 3 (engine built with round3=True): ((passive graph id, "Str" | "Dex" | "Int"), ...), the attribute each "+5 to any
    # Attribute" node gives. Default () leaves those rows unapplied.
    choices: tuple = ()
    # Round 3: the enemy states that hold ("Fully Broken Armour"), as names; their base effect is read from the client.
    enemy_states: tuple = ()
    # Ascendancy id (client, e.g. "Witch3b"). With `character` it selects switchable node options when the engine's passives are
    # catalog.passives/3; a /2 index ignores it. Default None.
    ascendancy: str | None = None
    # #298, opt-in: a combat.charges.ChargeMethod for a skill that consumes charges (needs `enable_charges`). Default None refuses it.
    charges: object = None
    # The distance to the target in metres (int or Fraction, whole tenths). Declared, an attack beyond 2 metres loses accuracy (#388, opt-in `hit_rules`), and
    # with catalog v4 a support whose damage scales with distance (Close Combat) applies. Default None keeps every earlier result.
    distance: object = None
    # #329 (opt-in): extra damage rows, ((percent, None), ...) for every damage type, joining the build's own increased and more
    # pools (a meta gem's hidden support gives the spells it triggers increased and more damage). Default () changes nothing.
    extra_increased: tuple = ()
    extra_more: tuple = ()
    # #320, opt-in: a `combat.buffs.Applied` (rows, gain-as rows and enemy resistance points of buff skills). Default None keeps every earlier result.
    buffs: object = None
    # Dual wield (opt-in): the worn weapon slot ("Weapon 1" or "Weapon 2") whose local stats this hit uses. Default None keeps every
    # earlier result, including the refusal of two worn weapons.
    hand: str | None = None
    # #391, standard mode: the worn shield's {"class", "Armour", "Evasion"}, for an attack that hits with it (`combat.weapon_needs`).
    shield: dict | None = None
    # Opt-in, declared by the caller: weapon base stat ids that cannot change this hit (a chain stat on a melee strike). They are
    # skipped like the neutral stats; a stat the engine refuses stays refused unless it is named here. Default () keeps earlier results.
    neutral_weapon_stats: frozenset = frozenset()
    # Opt-in (Dreamer's Wrath): the base damage of a hit that is not based on the weapon, ((damage type, amount), ...) with integer
    # amounts. The skill must be an Attack with the NonWeaponAttack type; the weapon, its local stats and flat added damage do not
    # apply, the hit always hits, and the crit chance is the stat set's own. Only `DamageReplay.unweighted_hit` reads it.
    # Default () keeps earlier results.
    # #329: an item (damage type, low, high) instead is the range the stat set carries in place of a weapon's
    # (`main_hand_weapon_minimum_<type>_damage`): the skill's multiplier, flat added damage and the hit chance then apply as to a weapon.
    base_damage: tuple = ()
    # #333, opt-in: extra modifier rows (as `hit_supports.v3_rows` makes them: source, stat, name, kind, value, damage_types, requires,
    # tags_required, keywords_required) judged with the character's rows. The deployables model gives the totem and trap damage rows.
    extra_rows: tuple = ()
    stored_add: int = 0  # #353, opt-in: cooldown uses added (`combat.skill_timing_mods`)
    crit_add: Fraction = Fraction(0)  # #381, opt-in: percent points added to the base critical chance (`combat.ascendancy`)
    crit_reroll_less: int = 0  # #381, opt-in: Inevitable Critical Hits, percent less critical damage bonus per failed roll
    # #329, opt-in: the microseconds between two uses of a skill of the client type Triggered (`combat.triggered`), in place of its
    # cast time and cooldown. Default None keeps the refusal of triggered skills.
    triggered_us: int | None = None
    always_hit: bool = False  # #329, opt-in: the skill's stat set says `global_always_hit`: no accuracy roll
    # #329, opt-in: conversion and gain rows ((row name, whole percent), ...) another skill gives this use (`combat.empower`, `combat.warcries`).
    extra_gain: tuple = ()
    support_effects: object = None  # #379, opt-in: a `combat.support_effects.HitEffects` (needs round3). None changes nothing
    # #351, opt-in: the only damage types the hit deals, as a buff that forbids the others says (`combat.held_buffs`). () is every type.
    only_types: tuple = ()
    level_final: bool = False  # #373, opt-in: `level` already holds the gem level stats (`combat.gem_levels`); round 3 adds none
    action_timing: object = None  # #353, opt-in: a `combat.action_timing.Rules`
    # #378, opt-in: the cost multiplier, as a percent, of supports another model reads (they are not in `supports`). 100 changes nothing.
    cost_pct: object = 100
    own_stats: tuple = ()  # (source, stat, value) rows of a coin the damage conversion model reads (`combat.coins.HIT`)
    lasts_ms: int | None = None  # #391, opt-in: how long the object the skill places lasts (`open_skills.Open.lasts`)
    attacker: object = None  # #330: the `weapon_needs.Source` a minion that uses this gem hits with, in place of any worn weapon


@dataclass(frozen=True)
class BaseHit:
    skill: str
    level: int
    stat_level_row: int
    weapon_id: str | None
    low_bp: int
    high_bp: int
    damage: int
    breakdown: Breakdown | None = None
    part: int = 1


@dataclass(frozen=True)
class DamageReport:
    status: str
    gaps: tuple[str, ...]
    result: Result | None
    hits: tuple[BaseHit, ...]
    timed: TimedReport | None
    damage_hash: str
    rule: str = "primary-base-hit/1"


_SIMPLE = weapon_needs.SIMPLE


# The player critical damage bonus is Character.ot base_critical_hit_damage_bonus, from the client constants.


_V5 = ("typed-hit/5", "typed-hit/6", "typed-hit/8")
_V6 = ("typed-hit/6", "typed-hit/8")


def _two_slots(requirements):
    """{client weapon class: needs two slots} from the skill requirements' wieldable classes."""
    out = {}
    for req in requirements:
        for choice in req["allowed"]:
            if out.setdefault(choice["class_id"], choice["two_slots"]) != choice["two_slots"]:
                raise ValueError(f"weapon class {choice['class_id']} is both one and two handed")
    return out


def hit_chance(accuracy, evasion):
    """Hit chance in whole percent: round(1.25 acc / (acc + 0.3 evasion)), within 5..100."""
    if accuracy < 0:
        return 5
    if accuracy == 0 and evasion == 0:
        raise ValueError("hit chance undefined for zero accuracy and zero evasion")
    raw = Fraction(accuracy) * Fraction(5, 4) / (accuracy + Fraction(3 * evasion, 10)) * 100
    return max(min(int(raw + Fraction(1, 2)), 100), 5)


def _number(value):
    if type(value) is not int or value < 0:
        raise ValueError("invalid nonnegative integer")
    return value


def _index(rows, fields):
    if not isinstance(rows, list):
        raise ValueError("expected catalog rows")
    out = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("invalid row")
        key = tuple(row.get(k) for k in fields)
        if not isinstance(key[0], str) or not key[0]:
            raise ValueError("missing identity")
        if len(key) > 1:
            _number(key[1])
        if key in out:
            raise ValueError("duplicate identity")
        out[key] = deepcopy(row)
    return out


def _check_sources(profiles, damage):
    sources = damage.get("sources")
    if not isinstance(sources, dict):
        raise ValueError("missing damage sources")
    for key, value in profiles["sources"].items():
        other = sources.get(key)
        if key in ("files", "bundles"):
            if not isinstance(other, dict) or any(other.get(k) != v for k, v in value.items()):
                raise ValueError("different client inputs")
        elif value != other:
            raise ValueError("different damage and profile sources")


_DAMAGE_TYPES = ("physical", "fire", "cold", "lightning", "chaos")


def _ranged(base):
    """True when every item of a `HitRequest.base_damage` is a (type, low, high) range."""
    return bool(base) and all(isinstance(x, tuple) and len(x) == 3 for x in base)


def _crit_of(weapon, source):
    """The row whose critical chance holds when the stat set has none: the weapon's, or what the hand of a `weapon_needs.Source` gives."""
    return weapon if source is None or source.crit_raw is None else {"crit_raw": source.crit_raw}


def _base_damage(base):
    """{type: (low, high)} of `HitRequest.base_damage`: positive integer amounts of known types, each type once; a flat amount is its own
    low and high."""
    out = {}
    for item in base:
        if (_ranged(base) and item[0] in _DAMAGE_TYPES and all(type(x) is int for x in item[1:]) and 0 <= item[1] <= item[2]
                and item[2] and item[0] not in out):
            out[item[0]] = (item[1], item[2])
            continue
        if (not isinstance(item, tuple) or len(item) != 2 or item[0] not in _DAMAGE_TYPES or type(item[1]) is not int
                or item[1] <= 0 or item[0] in out):
            raise ValueError("base damage must be ((damage type, positive whole amount), ...), each type once")
        out[item[0]] = (item[1], item[1])
    return out


def _spell_range(spell):
    if not isinstance(spell, dict) or not spell:
        raise ValueError("no resolved spell damage")
    lo = hi = 0
    for name, pair in spell.items():
        if name not in ("physical", "fire", "cold", "lightning", "chaos"):
            raise ValueError("unknown spell damage type")
        if not isinstance(pair, list) or len(pair) != 2 or _number(pair[0]) > _number(pair[1]):
            raise ValueError("invalid spell damage range")
        lo += pair[0]
        hi += pair[1]
    return lo, hi


def counted(enabled, counts, level):
    """((condition, count), ...) of the counted conditions of the enabled rows. The damage matrix counts the character level itself, so no caller declares it."""
    held = {**({} if level is None else {damage_matrix.LEVEL: level}), **counts}
    return tuple(sorted({(c, held[c]) for e in enabled for c in e[4] if modifiers.is_counted(c)}))


class DamageReplay:
    def __init__(self, costs, cost_hash, timing, timing_hash, profiles, profile_hash,
                 damage, damage_hash, passives=None, gear=None, conversions=None, class_base=None, constants=None, jewels=None,
                 keystones=None, round3=False, enemy_states=None, defence_stats=False):
        # Opt-in coverage round 3 (`combat.round3`, stat lexicon version 2): gain-as, skill level and attribute choice rows are
        # read, and a report's rule gains "+r3". Without it every result and digest is the same as before.
        self._round3 = bool(round3)
        # catalog.enemy_states/1 (hash-pinned): the client's base effect of the Fully Broken Armour enemy state (round 3 only).
        if enemy_states is not None and not self._round3:
            raise ValueError("an enemy states snapshot needs round3")
        self._states_base = enemy_states_catalog.load(*enemy_states) if enemy_states is not None else None
        # Opt-in (#316): stat lexicon version 4 adds the defence stat rows (recoup, block effect, deflect effect, gain on block); needs round3.
        if defence_stats and not self._round3:
            raise ValueError("defence stats need round3")
        self._defence_stats = bool(defence_stats)
        lexicon = 4 if self._defence_stats else 2 if self._round3 else 1
        self._timed = TimedReplay(costs, cost_hash, timing, timing_hash, profiles, profile_hash)
        # Opt-in (typed-hit/8): {support stat id: the game's condition words} so v3 support rows match a caller's lexicon
        # conditions (`hit_supports.game_requires`). None keeps the stat id words.
        self.support_wording = None
        # Opt-in: catalog.item_quality maxima ({"weapon": n, "armour": n}). With it a worn item's "quality" is applied (weapon physical
        # here, armour defences in `defences`) and the rule gains "+quality"; without it the weapon's quality is ignored as before.
        self.item_quality = None
        # Opt-in: catalog.mark_effects index ({effect id: {...}}) for the Marked enemy state named by an effect id (round 3).
        self.marks = None
        # #333, opt-in: weapon classes whose damage the hit model reads (the default refuses Crossbow, Talisman and TrapTool). Set by the deployables path.
        self.open_weapon_classes = frozenset()
        self.deployed_skills = frozenset()  # #333, opt-in: the skills these two apply to
        self.no_damage = None  # #391: the stat sets that deal no damage (catalog.no_damage), set by `from_client`; None checks nothing
        # #388, opt-in (`combat.client_hits`, `combat.client_pools`): critical hits rolled twice, double damage, whole damage, accuracy at a distance and,
        # in the defences, damage that bypasses Energy Shield. False leaves those stats unread.
        self.hit_rules = False
        self.hit_kinds = False  # #361, the standard mode: projectile and melee by the stat set of the hit (`combat.hit_kind`), not by the skill's types
        self.always_hits = frozenset()  # #388, with `hit_rules`: the (skill, stat set) pairs that make no accuracy roll (`client_hits.sure_parts`)
        self.open_requirements = frozenset()  # #333, opt-in: weapon requirement names beyond `_SIMPLE` (Trap, Crossbow, Any Martial Weapon)
        if (not isinstance(damage, dict) or damage.get("schema") not in ("catalog.base_damage/1", "catalog.typed_damage/1",
                                                                "catalog.typed_damage/2", "catalog.typed_damage/3", "catalog.typed_damage/4")
                or content_hash(damage) != damage_hash):
            raise ValueError("invalid or stale damage snapshot")
        _check_sources(profiles, damage)
        self._hash = damage_hash
        self._weapons = _index(damage.get("weapons"), ("base_id",))
        self._reqs = _index(damage.get("requirements"), ("effect_id",))
        self._levels = _index(damage.get("levels"), ("effect_id", "level"))
        for weapon in self._weapons.values():
            for field in ("weapon_row", "base_row", "class_row", "damage_min", "damage_max",
                          "speed_us", "crit_raw"):
                _number(weapon.get(field))
            if (not isinstance(weapon.get("class_id"), str) or not weapon["class_id"]
                    or not isinstance(weapon.get("implicit_rows"), list)
                    or not weapon["speed_us"] or weapon["damage_min"] > weapon["damage_max"]):
                raise ValueError("invalid weapon base")
        self._tags = {}
        for profile in profiles["profiles"]:
            eid = profile["effect_id"]
            self._tags[eid] = frozenset(profile["tags"])
            req = self._reqs.get((eid,))
            if req is None or any(_number(req.get(k)) != profile[k] for k in ("active_row", "effect_row")):
                raise ValueError("weapon requirement source mismatch")
            if not isinstance(req.get("allowed"), list) or "requirement_row" not in req:
                raise ValueError("missing weapon restrictions")
            if req["requirement_row"] is None:
                if req.get("requirement_id", "") is not None or req["allowed"]:
                    raise ValueError("inconsistent empty weapon restriction")
            else:
                _number(req["requirement_row"])
                if not isinstance(req.get("requirement_id"), str) or not req["requirement_id"]:
                    raise ValueError("missing requirement ID")
            for choice in req["allowed"]:
                if (not isinstance(choice, dict) or type(choice.get("two_slots")) is not bool
                        or not isinstance(choice.get("class_id"), str) or not choice["class_id"]):
                    raise ValueError("malformed wieldable class")
                _number(choice.get("class_row"))
                _number(choice.get("wield_row"))
        if len(self._reqs) != len(self._tags):
            raise ValueError("extra weapon requirement")
        expected = 0
        for row in costs["levels"]:
            if row["effect_id"] not in self._tags:
                continue
            expected += 1
            level = self._levels.get((row["effect_id"], row["level"]))
            if level is None or any(_number(level.get(k)) != row[k] for k in ("effect_row", "level_row")):
                raise ValueError("damage level source mismatch")
            _number(level.get("set_row"))
            if not isinstance(level.get("set_id"), str) or not isinstance(level.get("spell"), dict):
                raise ValueError("invalid stat set")
            if level.get("stat_level_row") is not None:
                _number(level["stat_level_row"])
                if type(level.get("multiplier_bp")) is not int:
                    raise ValueError("invalid damage multiplier")
        if len(self._levels) != expected:
            raise ValueError("extra damage levels")

        self._crit = damage["schema"] in ("catalog.typed_damage/3", "catalog.typed_damage/4")
        if damage["schema"] == "catalog.typed_damage/4" and (passives is not None or gear is not None) and (
                conversions is None or conversions[0].get("schema") != skill_conversions.SCHEMA3):
            # A /2 conversions snapshot has no rows for additional effects, so nodes and items would skip their conversions silently.
            raise ValueError("typed_damage/4 (additional effects) with passives and gear needs a skill conversions /3 snapshot")
        if damage["schema"] != "catalog.typed_damage/4" and conversions is not None and conversions[0].get("schema") == skill_conversions.SCHEMA3:
            raise ValueError("a skill conversions /3 snapshot goes with typed_damage/4")
        self._sets = self._crit or damage["schema"] == "catalog.typed_damage/2"
        self._typed = self._sets or damage["schema"] == "catalog.typed_damage/1"
        self._rule = ("typed-hit/3" if self._crit else "typed-hit/2" if self._sets
                      else "typed-hit/1" if self._typed else "primary-base-hit/1")
        if self._sets:
            self._parts = self._load_parts(damage.get("parts"))
        if self._crit:
            if damage.get("supports_catalog") not in ("v1", "v2", "v3", "v4"):
                raise ValueError("unknown support catalog")
            self._crits = self._load_crit(damage.get("crit"))
        self._v4 = False
        # typed-hit/8 exists when the snapshot carries v3 support entries; a snapshot without supports keeps its rule.
        self._v3 = self._crit and damage.get("supports_catalog") in ("v3", "v4") and bool(damage.get("supports"))
        self._v4_supports = damage.get("supports_catalog") == "v4"
        if passives is not None or gear is not None:
            # A snapshot that is not supplied contributes no modifiers.
            self._passives = passives_catalog.load(*passives, lexicon=lexicon) if passives is not None else {}
            self._gear = gear_catalog.load(*gear, lexicon=lexicon) if gear is not None else {}
            self._v4 = self._crit
            if self._v4:
                if conversions is None:
                    raise ValueError("nodes and items need a skill conversions snapshot")
                if conversions[0].get("schema") not in (skill_conversions.SCHEMA2, skill_conversions.SCHEMA3):
                    raise ValueError("typed-hit/4 is retired: a skill conversions /2 snapshot is required")
                self._conv = skill_conversions.load(*conversions)
                self._conv_mods = skill_conversions.details(conversions[0])
                self._area = skill_conversions.areas(conversions[0])
                # Without a gear snapshot the run is typed-hit/5 (passives only). A gear_mods/2 snapshot (rows from the
                # client stat lexicon) selects typed-hit/6: /5 plus weapon-class rows. gear_mods/1 is retired (gear.load).
                self._rule = "typed-hit/5"
                if getattr(self._gear, "derived", None) is not None:
                    if self._rule != "typed-hit/5":
                        raise ValueError("a gear_mods/2 snapshot needs a skill conversions /2 snapshot (typed-hit/6)")
                    self._rule = "typed-hit/6"
                    self._two_slots = _two_slots(damage["requirements"])
                self._weapon_rows = list(damage["weapons"])
        # A jewels snapshot (catalog.jewels/1, hash-pinned) lets a request hold jewels in allocated sockets (#247). It reads
        # its mods through the gear_mods/2 lexicon path, so it needs typed-hit/6, and must belong to the passives snapshot.
        self._jewels = None
        if jewels is not None:
            if self._rule != "typed-hit/6" or passives is None:
                raise ValueError("a jewels snapshot needs typed-hit/6 snapshots with passives")
            self._jewels = jewels_catalog.load(*jewels, lexicon=lexicon)
            jewels_catalog.check_pairing(self._jewels, self._passives, passives[0].get("sources"))
        # A keystones snapshot (catalog.keystones/1, hash-pinned) lets keystone flags from allocated nodes, worn items and jewels
        # reach the hit (#258). Without it a keystone row stays unapplied as before. A run whose hits applied a keystone flag
        # appends +9 to its rule (typed-hit/6+9, typed-hit/7+9, typed-hit/8+9).
        self._keystones = None
        if keystones is not None:
            if self._rule != "typed-hit/6" or passives is None:
                raise ValueError("a keystones snapshot needs typed-hit/6 snapshots with passives")
            self._keystones = keystones_catalog.load(*keystones)
            keystones_catalog.check_pairing(self._keystones, self._passives, passives[0].get("sources"))
        if self._v3:
            # Support catalog v3 (typed-hit/8): /6 plus supports read by the stat id grammar, their rows going through the
            # character model, so supplied conditions and counts apply to them too.
            if self._rule != "typed-hit/6":
                raise ValueError("support catalog v3 needs typed-hit/6 snapshots (typed-hit/8)")
            self._rule = "typed-hit/8"
        self._class = None
        if class_base is not None:
            if self._rule not in _V5:
                raise ValueError("class base needs typed-hit/5")
            self._class = class_catalog.load(*class_base)
        # Client constants (Character.ot, Monster.ot) as (snapshot, hash); a class base carries its own copy. The given ones may be a later
        # schema with more fields (/3 for the defence stats): every field the class base has must be equal, and the given ones are used.
        self._rules = client_constants.load(*constants) if constants is not None else None
        if self._class is not None:
            own = self._class.constants
            if self._rules is None:
                self._rules = own
            elif any(v is not None and v != getattr(self._rules, k) for k, v in vars(own).items()):
                raise ValueError("client constants differ from the class base constants")
        if self._typed and self._rules is None:
            raise ValueError("typed hits need client constants")
        if self._typed:
            self._supports = _index(damage.get("supports"), ("effect_id", "level"))
            if self._supports and not self._v3:
                raise ValueError("the v1 and v2 support catalogs are retired (hand-written stat table): recapture the damage "
                                 "snapshot with support catalog v3 (typed_v3.capture)")
            self._meta = _index(damage.get("offsets"), ("effect_id", "level"))
            if self._meta.keys() != self._levels.keys():
                raise ValueError("incomplete attack offsets")
            self._fixed = {(r["effect_id"], r["level"]) for r in timing["levels"] if r["attack_time_raw"]}
            for key, entry in self._meta.items():
                if (_number(entry.get("level_row")) != self._levels[key]["level_row"]
                        or type(entry.get("offset_ms")) is not int or type(entry.get("prohibited")) is not bool):
                    raise ValueError("invalid level metadata")
            self._mods = {}
            if not isinstance(damage.get("implicits"), list):
                raise ValueError("missing implicit catalog")
            for mod in damage["implicits"]:
                if not isinstance(mod, dict):
                    raise ValueError("malformed implicit mod")
                idx = _number(mod.get("mod_row"))
                if idx in self._mods:
                    raise ValueError("duplicate implicit mod")
                self._mods[idx] = deepcopy(mod)
            if set(self._mods) != {_number(i) for w in self._weapons.values() for i in w["implicit_rows"]}:
                raise ValueError("implicit sources mismatch")

    @property
    def keystone_index(self):
        """The loaded catalog.keystones index, or None when the engine has no keystones snapshot."""
        return self._keystones

    @property
    def jewel_index(self):
        """The loaded catalog.jewels index, or None when the engine has no jewels snapshot."""
        return self._jewels

    @property
    def defence_stats(self):
        """True when the engine reads the defence stat rows (`combat.defence_taken`, stat lexicon version 4)."""
        return self._defence_stats

    @property
    def round3(self):
        """True when the engine was built with the round 3 rules (`combat.round3`)."""
        return self._round3

    @property
    def rule(self):
        """The rule of the engine's snapshots (typed-hit/7 is chosen per run, by the request)."""
        return self._rule

    @property
    def inputs(self):
        """The loaded indexes a whole-build score reads next to the hit: (class index, passives, gear, constants,
        weapon rows). Any of the first three is None when the engine was built without it."""
        return (self._class, getattr(self, "_passives", None), getattr(self, "_gear", None), self._rules,
                list(getattr(self, "_weapon_rows", ())))

    def weapon_flags(self, weapon, attack):
        """typed-hit/6: the flag names of the worn weapon for an attack, an empty set for a spell. None before /6."""
        if self._rule not in _V6:
            return None
        if not attack or weapon is None:
            return frozenset()
        if weapon["class_id"] not in self._two_slots:
            raise ValueError(f"weapon class {weapon['class_id']} is in no skill requirement")
        return modifiers.weapon_flags(weapon["class_id"], self._two_slots[weapon["class_id"]])

    def _load_parts(self, rows):
        parts = _index(rows, ("effect_id", "level", "part"))
        expected = {(k[0], k[1], n) for k, lv in self._levels.items()
                    for n in range(2, _number(lv.get("additional_sets")) + 2)}
        if parts.keys() != expected:
            raise ValueError("incomplete stat set parts")
        for part in parts.values():
            if (_number(part["part"]) < 2 or _number(part.get("set_row")) < 0 or not isinstance(part.get("set_id"), str)
                    or not (part.get("label") is None or isinstance(part["label"], str))
                    or type(part.get("use_set_attack_multi")) is not bool
                    or not isinstance(part.get("ignored"), list)
                    or not all(isinstance(i, str) for i in part["ignored"])
                    or part.get("status") not in STATUSES):
                raise ValueError("invalid stat set part")
            if part["status"] == "ok":
                _number(part.get("stat_level_row"))
                if type(part.get("multiplier_bp")) is not int or not isinstance(part.get("spell"), dict):
                    raise ValueError("invalid stat set part")
        return parts

    def _load_crit(self, rows):
        crits = _index(rows, ("effect_id", "level", "part"))
        expected = {(k[0], k[1], n) for k, lv in self._levels.items()
                    for n in range(1, _number(lv.get("additional_sets")) + 2)}
        if crits.keys() != expected:
            raise ValueError("incomplete crit rows")
        for key, row in crits.items():
            # Later parts store signed offsets; resolved crit_raw must still be nonnegative.
            signed = ("attack_raw", "spell_raw") if key[2] > 1 else ("spell_raw",)
            for k in ("attack_raw", "spell_raw", "crit_raw"):
                v = row.get(k)
                if v is not None and (type(v) is not int or (v < 0 and k not in signed)):
                    raise ValueError("invalid crit row")
        return crits

    def _reward_attributes(self, req):
        """The attribute rows of the campaign rewards a request takes (none for rewards=None)."""
        taken, _ = class_catalog.reward_rows(self._class, req.rewards)
        return [r for r in taken if r["name"] in class_catalog.ATTRIBUTES]

    @staticmethod
    def _accuracy(req, mods, base):
        """The accuracy an attack is rolled with: `req.accuracy` when given, else `base` (class and attributes), with the modifiers and the
        distance factor. mods None: the bare number."""
        if mods is None:
            return req.accuracy if req.accuracy is not None else base
        final = mods.accuracy_exact(base) if req.accuracy is None else mods.accuracy(req.accuracy)
        return final if mods.accuracy_far == 1 else max(int(final * mods.accuracy_far + Fraction(1, 2)), 0)

    def _crit_input(self, req, attack, weapon, mods=None, weapon_crit=None, rows=(), inherent=frozenset()):
        """Hit and base crit chance for one request. Attacks need an accuracy, spells always hit.

        mods (typed-hit/5 and later): the character's bucketed rows. weapon_crit: the weapon's crit in percent
        after its local block.
        """
        evasion = req.enemy.evasion
        if attack and not req.always_hit and (req.skill, req.part) not in self.always_hits:
            if req.accuracy is None and req.character is None:
                raise ValueError("accuracy required")
            base = None if req.accuracy is not None else class_catalog.accuracy(
                self._class, *req.character, list(rows) + self._reward_attributes(req), inherent)
            hit = hit_chance(self._accuracy(req, mods, base), evasion)
        else:
            hit = 100
        row = self._crits[req.skill, req.level, req.part]
        own = row["crit_raw"]
        # crit_raw takes AttackCritChance when nonzero, else SpellCritChance (model choice).
        if row["attack_raw"] and row["spell_raw"] and row["attack_raw"] != row["spell_raw"]:
            raise ValueError("crit source ambiguous: attack and spell crit columns differ, the attack column is used")
        if attack:
            if own is None and weapon is None:
                raise ValueError("an attack without a weapon needs the critical hit chance of its stat set")
            raw = weapon["crit_raw"] if own is None else own
        else:
            raw = own or 0
        if mods is None:
            return CritInput(hit, Fraction(min(raw, 10000), 100), Fraction(100 + self._rules.player_crit_bonus, 100))
        base = weapon_crit if attack and own is None and weapon_crit is not None else Fraction(raw, 100)
        chance, multiplier, double = mods.crit_chance(base + req.crit_add), mods.multiplier(self._rules.player_crit_bonus), Fraction(0)
        if mods.crit_twice:
            chance, double = client_hits.twice(chance)
        if req.crit_reroll_less and mods.crit_reroll:
            # A failed attempt is one whose rolls (both, with two) are no critical hit: the share of double critical hits stays (#388).
            share = double / chance if chance else Fraction(0)
            chance, multiplier = ascendancy_module.inevitable(chance, multiplier, req.crit_reroll_less)
            double = chance * share
        return CritInput(hit, chance, multiplier, double, Fraction(mods.double_damage_pct))

    def base_crit_raw(self, skill, level, part=1):
        """The base critical chance of a stat set in hundredths of a percent, None when it has none of its own (a weapon attack)."""
        return self._crits[skill, level, part]["crit_raw"]

    def enable_charges(self, snapshot):
        """Opt-in charge-consuming skills (#298): the skill charges snapshot (validated by the caller). Used by `ClientScorer`."""
        self._timed.enable_charges(snapshot)

    def enable_deployables(self, snapshot):
        """Opt in to deployed skills (#333): `snapshot` is a validated catalog.deployables/3 and this engine was built from the
        promoted inputs (`catalog.deployables.captures`). The children of the snapshot's deployers resolve and time as their own
        effects, and the weapon requirement of each deployer (Crossbow, Trap, Any Martial Weapon) is read like a simple one."""
        names, classes, children = set(), set(), set()
        for d in snapshot["deployers"].values():
            req = self._reqs.get((d["effect"],))
            if req is not None and req["requirement_id"] is not None:
                names.add(req["requirement_id"])
                classes.update(c["class_id"] for c in req["allowed"])
            children.update(c["effect"] for c in d["children"] if not c["support"])
        missing = [c for c in children if (c, 1) not in self._levels]
        if missing:
            raise ValueError(f"the engine inputs lack deployed children: {sorted(missing)[:3]}")
        self.open_requirements = frozenset(names - _SIMPLE)
        self.open_weapon_classes = frozenset(classes & {"Crossbow", "Talisman", "TrapTool"})
        self._timed.deployed = frozenset(children)
        self.deployed_skills = frozenset(children)

    @contextmanager
    def deploying(self, skill, types, weapon=False):
        """While a totem uses this socketed skill it has the client types `types` (its own and those the totem adds), so supports and modifiers
        are judged by them. weapon: `enable_deployables` opens its weapon as for a child (#333). Alone the skill stays as it was."""
        opened, own = self.deployed_skills, self._tags.get(skill)
        self.deployed_skills = opened | {skill} if weapon else opened
        self._tags[skill] = frozenset(types)
        try:
            yield
        finally:
            self.deployed_skills = opened
            if own is None:
                del self._tags[skill]
            else:
                self._tags[skill] = own

    def required_classes(self, skill):
        """(requirement id, item class ids) of the weapon requirement of an effect, or None without one."""
        row = self._reqs.get((skill,))
        if row is None or row["requirement_id"] is None:
            return None
        return row["requirement_id"], frozenset(c["class_id"] for c in row["allowed"])

    def weapon_class(self, base):
        """The item class id of a weapon base, None when it is not one."""
        row = self._weapons.get((base,))
        return None if row is None else row["class_id"]

    def enable_mana(self):
        """Opt-in mana model (#280): Mind Over Matter's flags are read. Used by `ClientScorer(mana=True)`."""
        if self._keystones is not None:
            self._keystones = keystones_catalog.enable_mana(self._keystones)

    conversion = None  # #376 (opt-in): the `catalog.damage_conversion` Snapshot, set by `enable_conversion`

    def enable_conversion(self, snapshot):
        """Opt in to the client's two step damage conversion, gain as extra and penetration (#376, `combat.damage_matrix`)."""
        self.conversion = snapshot

    def conversion_stats(self, req):
        """[(source, stat, value)] of the request's build stats that `combat.damage_matrix` decides."""
        return damage_matrix.build_stats(self._passives, self._gear, self._weapon_rows, self._jewels, req, self._options(req))

    def _read_matrix(self, req, char, entries, conv_mods):
        """The `damage_matrix.Read` of a request. conv_mods: the skill's rows of the conversions snapshot, read when the damage conversion
        snapshot has no row of the skill (a skill of a deployed object). Takes the stats it decides out of `char`, so that no other consumer applies them."""
        tags = self._tags[req.skill]
        weapon = "Attack" in tags and not req.base_damage
        own = [(f"skill:{req.skill}", st, v) for st, v in self.conversion.skills.get((req.skill, req.level, req.part), ())]
        own += [(f"support:{e['effect_id']}", st, v) for e in entries for st, v in e["stats"]]
        hit = damage_matrix.Hit(tags, damage_matrix.weapon_skill([c["class_id"] for c in self._reqs[(req.skill,)]["allowed"]]) if weapon else "",
                                weapon, (req.hand or next(iter(char.local), "")) if weapon else "",
                                req.character[1] if req.character else None, req.conditions, req.counts)
        out = damage_matrix.read(self.conversion_stats(req), hit, own, client_build.is_new(self.conversion.sources))
        if (req.skill, req.level, req.part) not in self.conversion.skills:
            damage_matrix.by_name(out, conv_mods, conversion_vocab.SKILL)
        char.rows = [r for r in char.rows if (r["source"], r.get("stat")) not in out.consumed]
        char.refused, char.partial = damage_matrix.without(out.consumed, char.refused, char.partial)
        return out

    def _rule_with_keystones(self, rule, hits):
        """+9 (#258) when a keystone flag changed a hit: the hit's applied rows then hold a keystone FLAG row (rows no hit flag
        changes are listed as unapplied). The marker composes with the run's rule, so typed-hit/7 (conditions) survives."""
        if self._keystones is not None and any(
                kind == "FLAG" and name in self._keystones
                and set(self._keystones[name].flags) & (keystones_catalog.HIT_FLAGS | keystones_catalog.COST_FLAGS)
                for h in hits for _, name, kind, _ in (h.breakdown.applied if h.breakdown else ())):
            return rule + "+9"
        return rule

    def _cost_keystone(self, ks, applied, unapplied, pays):
        """(cost multiplier, applied rows, unapplied rows) of a hit (#276). Eldritch Battery doubles the Mana cost: its row counts
        for a hit whose skill level pays mana (and leaves the hit's unapplied list), else it stays unapplied as before."""
        if ks is None or "mana_cost_doubled" not in ks.flags or not pays:
            return 1, tuple(applied), tuple(unapplied)
        cost = keystones_catalog.COST_FLAGS
        return 2, tuple(applied) + tuple(ks.applied(cost)), tuple(
            u for u in unapplied if not (u[1] in self._keystones and u[4].startswith("keystone ")
                                         and set(self._keystones[u[1]].flags) & cost))

    @staticmethod
    def _keystone_conversion(ks, own, tags):
        """Conversion rows of the keystone flags (#258): Avatar of Fire converts 75% of every other type to fire, Blackflame
        Covenant converts all fire of a fire spell to chaos. The skill pass and the global pass of conversion are one table here,
        so a skill with a conversion of its own is refused: the two passes share a budget that this table does not split."""
        if ks is None:
            return []
        out = []
        if "damage_75_to_fire" in ks.flags:
            out += [(f"Skill{t.capitalize()}DamageConvertToFire", 75) for t in ("physical", "lightning", "cold", "chaos")]
        if "fire_spell_fire_to_chaos" in ks.flags and "Fire" in tags and "Spell" in tags:
            out.append(("SkillFireDamageConvertToChaos", 100))
        if out and own:
            raise ValueError("keystone damage conversion with a skill that converts damage itself is not modeled")
        if "damage_75_to_fire" in ks.flags and "fire_spell_fire_to_chaos" in ks.flags and "Spell" in tags:
            raise ValueError("Avatar of Fire with Blackflame Covenant is not modeled")
        return out

    def _resolve(self, req, weapon_id):
        if not isinstance(req, HitRequest) or not isinstance(req.skill, str) or not _number(req.level):
            raise ValueError("expected a positive primary skill level")
        row = self._levels.get((req.skill, req.level))
        if row is None or row.get("stat_level_row") is None:
            raise ValueError("unresolved primary stat level")
        if type(req.part) is not int or req.part < 1:
            raise ValueError("invalid stat set part")
        if req.accuracy is not None and (type(req.accuracy) is not int):
            raise ValueError("accuracy must be an int")
        if req.accuracy is not None and not self._crit:
            raise ValueError("accuracy requires a typed_damage/3 snapshot")
        if isinstance(req.enemy, Enemy) and req.enemy.evasion and not self._crit:
            raise ValueError("enemy evasion requires a typed_damage/3 snapshot")
        if not isinstance(req.nodes, tuple) or not isinstance(req.items, tuple):
            raise ValueError("nodes and items must be tuples")
        if req.character is not None:
            if self._class is None:
                raise ValueError("character requires typed-hit/5 with a class base snapshot")
            if req.accuracy is not None:
                raise ValueError("accuracy and character are exclusive")
            if (not isinstance(req.character, tuple) or len(req.character) != 2
                    or not isinstance(req.character[0], str)):
                raise ValueError("character must be (class name, level)")
            class_catalog.accuracy(self._class, *req.character)  # unknown class or level refuses here
            self._reward_attributes(req)  # unknown or conflicting reward ids refuse here
        elif req.rewards is not None:
            raise ValueError("rewards need a character")
        modifiers.check_inputs(req.conditions, req.counts)
        if (req.conditions or req.counts) and self._rule not in _V6:
            raise ValueError("conditions need typed-hit/6 snapshots (typed-hit/7)")
        if (req.nodes or req.items) and not self._v4:
            raise ValueError("nodes and items need passives or gear snapshots (typed-hit/5 or later)")
        if req.jewels and (not self._v4 or self._jewels is None):
            raise ValueError("jewels need typed-hit/6 snapshots and a jewels snapshot")
        if (req.choices or req.enemy_states) and not self._round3:
            raise ValueError("attribute choices and enemy states need an engine built with round3")
        char = block = mods = ks = r3 = matrix = source = wrong = None
        # #391 (opt-in); a deployed skill is timed and settled by its deployer
        opened, skipped_stats = None if req.skill in self.deployed_skills else self.open_skills, ()
        own_supports = ()
        cost_mult = 1
        conv_mods = []
        scope = None
        if self._v4:
            key = req.skill, req.level, req.part
            if self._rule in _V5:
                # The hit's Area flag comes from the stat set (is_area_damage), not the skill types.
                if key not in self._area:
                    raise ValueError("no area flag for this level or part")
                scope = (self._tags[req.skill] - {"Area"}) | ({"Area"} if self._area[key] else set())
            if key in self._conv:
                if self._rule not in _V5:
                    raise ValueError("skill damage conversion unmodeled")
                conv_mods, refused = self._conv_mods[key]
                if self.conversion is not None:
                    refused = conversion_vocab.settle(refused)
                if opened is not None:
                    refused, skipped_stats = opened.conversions(refused)
                if refused:
                    raise ValueError("skill damage conversion refused: "
                                     + "; ".join(f"{s} ({why})" for s, why in refused))
            char = modifiers.collect(self._passives, self._gear, self._weapon_rows, req.nodes, req.items,
                                      jewels=req.jewels, jewel_index=self._jewels, **self._options(req))
            if self._keystones is not None:
                ks = keystones_catalog.read(self._keystones, char.rows, self._defence_stats)
                char.rows = ks.rows
                char.partial = list(char.partial) + ks.partial
            if req.support_effects is not None:
                if not self._round3 or self._rule not in _V5:
                    raise ValueError("support effects need round3 and the typed-hit/8 snapshots")
                char.rows = list(char.rows) + [dict(r) for r in req.support_effects.rows]
                char.refused = list(char.refused) + list(req.support_effects.unread)
            inherent = frozenset()
            if self.conversion is not None:
                rest, own_supports = damage_matrix.split_supports(self.conversion.supports, self._supports, req.supports, self._tags[req.skill],
                                                                   self.conversion.families)
                if own_supports and self._meta[req.skill, req.level]["prohibited"]:
                    raise ValueError("active effect cannot be supported")
                req = replace(req, supports=rest)
                matrix = self._read_matrix(req, char, own_supports, conv_mods)
                conv_mods = []
            if self._round3:
                r3 = round3_module.take(char.rows, self._tags[req.skill], "Attack" in self._tags[req.skill], req.conditions,
                                        req.counts, req.choices, req.enemy_states)
                char.rows = r3.rest
                req = replace(req, enemy=r3.enemy(req.enemy, self._states_base, self.marks))
            if self.item_quality is not None:
                # Every worn item is checked: quality on jewellery, a quality above the item's maximum or a mod that stops quality
                # from scaling refuses the hit (the whole item).
                ids = {w[0] for w in self._weapons}
                quality_of = {it["slot"]: item_quality_catalog.limit(it, ids, self.item_quality, self._gear)[1] for it in req.items}
            source, wrong = self._hand_source(req, opened, char)
            if source is not None:
                req = replace(req, base_damage=source.base)
            if req.base_damage:
                block = None  # not based on the weapon: its local stats do not apply, any number of weapons may be worn
            elif req.hand is not None:
                # Opt-in (dual wield): the hit is one hand's. The other weapon's global rows still apply, its local stats do not.
                if req.hand not in char.local:
                    raise ValueError(f"hand {req.hand} wears no weapon")
                block = char.local[req.hand]
            elif len(char.local) > 1:
                raise ValueError("two weapons worn: ambiguous")
            else:
                block = next(iter(char.local.values()), None)
            if block is not None:
                if weapon_id is not None and weapon_id != block["base_id"]:
                    raise ValueError("weapon_id disagrees with the worn weapon")
                weapon_id = block["base_id"]
                if self.item_quality is not None:
                    q = quality_of[block["slot"]]
                    block = {**block, "quality": q} if q else block
        stat_row, multiplier, spell = row["stat_level_row"], row.get("multiplier_bp"), row["spell"]
        if not self._sets:
            if req.part != 1:
                raise ValueError("stat set parts require a typed_damage/2 snapshot")
            if _number(row.get("additional_sets")):
                raise ValueError("multiple stat sets require ownership rules")
        elif req.part > 1:
            part = self._parts.get((req.skill, req.level, req.part))
            if part is None:
                raise ValueError("unknown stat set part")
            if req.base_damage and source is None:
                if part["status"] not in ("ok", "no damage evidence"):
                    raise ValueError("stat set part: " + part["status"])
                stat_row, multiplier, spell = part.get("stat_level_row", stat_row), part.get("multiplier_bp", 10000) if _ranged(req.base_damage) else 10000, {}
            else:
                if opened is not None and "Attack" in self._tags[req.skill]:
                    part = open_module.later_set(part, multiplier)
                if part["status"] != "ok":
                    raise ValueError("stat set part: " + part["status"])
                if source is None and DAMAGE_STATS.intersection(part["ignored"]):
                    raise ValueError("stat set part ignores damage stats")
                stat_row, multiplier, spell = part["stat_level_row"], part["multiplier_bp"], part["spell"]
        if "Hit" not in self._tags[req.skill]:
            raise ValueError("no direct hit tag")
        attack = "Attack" in self._tags[req.skill]
        given = req.base_damage and source is None  # by the caller, in place of what the skill hits with
        if self.no_damage and not given:  # a base damage has its own source, not the stat set's weapon or spell damage
            no_damage.check(self.no_damage, req.skill, req.part)
        if opened is not None and not given:
            opened.check(req.skill, req.part)
            self._settle(opened, req)
        # #329: a triggered attack (opt-in by its trigger period) hits with the worn weapon; its requirement is its list of weapon classes,
        # and a skill without a requirement row takes any (model choice, docs/specs/triggered-skills.md).
        triggered = req.triggered_us is not None and released(req.skill, self._tags[req.skill])
        if given:
            # A triggered spell may carry its base damage too (a share of Life or Mana).
            if (not self._typed or not self._v4
                    or (not (attack and {"NonWeaponAttack", "ActiveBlock"} & self._tags[req.skill]) and (attack or not triggered))):
                raise ValueError("a base damage needs an Attack with the NonWeaponAttack or ActiveBlock type and typed-hit/5 or later")
        if req.base_damage:
            weapon_id = None
        restriction = self._reqs[(req.skill,)]
        name = restriction["requirement_id"]
        if weapon_id is not None and not isinstance(weapon_id, str):
            raise ValueError("invalid weapon ID")
        if wrong is not None:
            raise wrong
        by_hand = opened is not None and opened.by_hand(req.skill, restriction, self._tags[req.skill])
        weapon = self._weapons.get((weapon_id,))
        if weapon_id is not None and weapon is None:
            raise ValueError("unknown weapon base")
        if (attack or name is not None and not by_hand) and not req.base_damage:
            if (name not in _SIMPLE and not triggered and not by_hand
                    and not (req.skill in self.deployed_skills and name in self.open_requirements)
                    and not (opened is not None and opened.weapon(req.skill, name))) or weapon is None:
                raise ValueError("missing weapon or unsupported requirement")
            if not ((triggered or by_hand) and name is None) and not any((_number(choice["class_row"]), choice["class_id"]) ==
                       (_number(weapon["class_row"]), weapon["class_id"]) for choice in restriction["allowed"]):
                other = [self._weapons.get((i.get("base_id"),), {}).get("class_id") for i in req.items] if req.hand and opened is not None and opened.hands is not None else ()
                raise ValueError(weapon_needs.ONE_OF_PAIR if {c["class_id"] for c in restriction["allowed"]} & set(other) else "incompatible weapon class")
            if opened is not None:
                opened.check_pair(name, any(c["two_slots"] for c in restriction["allowed"] if c["class_id"] == weapon["class_id"]), req.hand)
        multiplier = _number(multiplier) if attack or not req.base_damage else 10000  # only the attack damage reads it (0x26c4b30)
        if req.base_damage:
            lo, hi, weapon_us = 0, 0, 0 if source is None else source.us
        elif attack:
            if (weapon["implicit_rows"] and not self._typed) or spell or (weapon["class_id"] in ("Crossbow", "Talisman", "TrapTool")
                                                                  and not (req.skill in self.deployed_skills and weapon["class_id"] in self.open_weapon_classes)
                                                                  and not by_hand and not (opened is not None and opened.weapon(req.skill, weapon["class_id"]))):
                raise ValueError("weapon or skill needs additional damage rules")
            lo, hi = _number(weapon["damage_min"]), _number(weapon["damage_max"])
            weapon_us = _number(weapon["speed_us"])
            if block is not None:
                weapon_us = modifiers.local_rate_us(weapon_us, block)
            if not weapon_us or not (hi if self.open_skills else lo) or lo > hi:  # a client base can start at 0 (0 to 133)
                raise ValueError("invalid base weapon")
        else:
            if multiplier != 10000:
                raise ValueError("unresolved spell multiplier")
            lo, hi = _spell_range(spell)
            weapon_us = 0
        details = before = None
        support_rows = []
        dm = None if req.distance is None or not (self._v3 or self.hit_rules) else Fraction(req.distance) * 10
        if dm is not None and (isinstance(req.distance, bool) or req.distance < 0 or dm.denominator != 1):
            raise ValueError("distance must be a nonnegative number of metres in tenths")
        cost_pct = req.cost_pct
        if self._v3:
            for key in req.supports:
                entry = self._supports.get(key)
                if entry is not None and is_v3(entry):
                    support_rows += v3_rows(key, entry, self.support_wording, None if dm is None else int(dm))
                    cost_pct = cost_pct * Fraction(entry.get("cost_pct", 100), 100)
            for entry in own_supports:
                support_rows += v3_rows((entry["effect_id"], entry["level"]), entry, self.support_wording, None if dm is None else int(dm))
                cost_pct = cost_pct * Fraction(entry["cost_pct"], 100)
        if req.buffs:
            if not self._v4:
                raise ValueError("buffs need typed-hit/5 snapshots")
            support_rows = list(support_rows) + list(req.buffs.rows)
            if req.buffs.enemy:
                req = replace(req, enemy=buffs_module.apply_enemy(req.enemy, req.buffs.enemy))
        if matrix is not None:
            req = replace(req, enemy=matrix.enemy(req.enemy))
        support_rows = support_rows + [dict(r) for r in req.extra_rows]
        effects = req.support_effects
        if effects is not None:
            cost_pct = cost_pct * Fraction(effects.cost_pct) / 100
        if self._typed:
            key = req.skill, req.level
            meta = self._meta[key]
            if meta["offset_ms"] and not given:
                if not attack or key in self._fixed or meta["offset_ms"] < 0:
                    raise ValueError("unresolved attack-time offset")
            if attack and not given:
                own = opened.base_time_us(req.skill, req.level) if opened is not None and not triggered else (0, 0)
                weapon_us = self.attack_base_us(req.skill, req.level, weapon_us, *own)
            if req.base_damage:
                raw = _base_damage(req.base_damage)
            else:
                bases, neutral = self.open_skills, req.neutral_weapon_stats | (client_hits.IMPLICIT if self.hit_rules else frozenset())
                raw = spell if not attack else weapon_ranges(weapon, self._mods, neutral) if bases is None else (
                    weapon_ranges(weapon, self._mods, neutral | bases.neutral, bases.display))
            mods = character = weapon_crit = lucky = None
            if self._v4:
                local = block is not None and attack
                if attack and not req.base_damage:
                    raw = modifiers.local_ranges(raw, block or modifiers.NO_LOCAL, self.open_skills is not None)
                if local:
                    weapon_crit = modifiers.local_crit(weapon["crit_raw"], block)
                # #388: the stats whose rule is a client function (`client_rules`)
                crit_bonus, client_rows = client_rules.crit_bonus(char, local, block["slot"] if local else None)
                if attack and not given and req.character is not None:
                    inherent, more_rows = client_rules.inherent(char, client_rules.ACCURACY_STATS)
                    client_rows += more_rows
                hit_fields = {}
                if self.hit_rules:
                    hand = (block["slot"] if local else "Weapon 1" if source is None else source.hand) if attack and not given else None
                    strength = (None if req.character is None or not client_hits.reads_strength(char) else class_catalog.attributes(
                        self._class, req.character[0], list(char.rows) + self._reward_attributes(req))["Str"])
                    hit_fields, more_rows = client_hits.read(char, hand, self.weapon_implicit_stats(weapon_id) if hand else (), strength,
                                                             req.conditions, None if dm is None else int(dm), bool(req.crit_reroll_less))
                    client_rows += more_rows
                if self.hit_kinds and scope is not None:
                    scope = hit_kind.tags(scope, self.set_stats(req.skill, req.part), None if weapon is None else weapon["class_id"])
                mods = modifiers.bucket(char.rows + support_rows, scope if scope is not None else self._tags[req.skill], attack,
                                        modifiers.local_accuracy_row(block) if local else (),
                                        tuple(char.local), self.weapon_flags(weapon, attack), req.conditions, req.counts,
                                        ks, self._v4_supports or effects is not None, effects is not None)
                mods.crit_bonus = crit_bonus
                for name, value in hit_fields.items():
                    setattr(mods, name, value)
                mods.applied += client_rows
                if r3 is not None:
                    mods.applied += r3.applied
                    mods.unapplied += r3.unapplied
                if matrix is not None:  # the skill's own stats that apply are no unit, as before
                    mods.applied += [a for a in matrix.applied if not a[0].startswith("skill:")]
                    mods.unapplied += matrix.unapplied
                    mods.enabled += matrix.enabled
                skipped = [] if local or block is None else [
                    (s, "local weapon block", "LOCAL", 0, "spell hit does not use the weapon")
                    for s in block["sources"]]
                cost_mult, applied, unapplied = self._cost_keystone(
                    ks, mods.applied, mods.unapplied + skipped, self._timed.pays_mana(req.skill, req.level))
                character = dict(
                    applied=applied, unapplied=tuple(unapplied),
                    refused=tuple(char.refused), partial=tuple(char.partial),
                    local=(("slot", block["slot"]), ("sources", tuple(block["sources"])),
                           ("ranges", tuple(sorted(raw.items()))), ("attack_time_us", weapon_us),
                           ("crit_pct", weapon_crit)) if local else ())
                if req.conditions or req.counts:
                    # typed-hit/7: the supplied conditions that enabled an applied row, and those rows.
                    character["enabled"] = tuple(mods.enabled)
                    character["conditions"] = tuple(sorted({c for e in mods.enabled for c in e[4]}))
                    character["counts"] = counted(mods.enabled, req.counts, req.character[1] if req.character else None)
                if self.open_skills is not None:
                    worn = [self._weapons[(b["base_id"],)] for b in char.local.values()]
                    read, unread = self.open_skills.base_rows(worn, self._mods, req.skill)
                    lucky = self.open_skills.lucky(worn, self._mods)
                    character["applied"] = tuple(character["applied"]) + tuple(read)
                    character["refused"] += tuple(unread) + tuple(("skill:" + req.skill, s, why) for s, why in skipped_stats)
            if mods is not None and mods.flat and (not req.base_damage or _ranged(req.base_damage)):
                # Flat added damage joins the base before the skill multiplier.
                raw = dict(raw)
                for kind, (x, y) in mods.flat.items():
                    lo, hi = raw.get(kind, (0, 0))
                    raw[kind] = (lo + x, hi + y)
                    if raw[kind][0] < 0 or raw[kind][0] > raw[kind][1]:
                        raise ValueError(f"invalid flat added {kind} damage")
            ranges = {name: (x * multiplier, y * multiplier) for name, (x, y) in raw.items()}
            low = sum(x for x, _ in ranges.values())
            high = sum(y for _, y in ranges.values())
            keystone_conv = ([] if matrix is not None else
                             self._keystone_conversion(ks, bool(conv_mods), self._tags[req.skill]))
            if keystone_conv:
                conv_mods = list(conv_mods) + keystone_conv
            if r3 is not None and r3.gain:
                conv_mods = list(conv_mods) + r3.gain
            if req.buffs and req.buffs.gain:
                conv_mods = list(conv_mods) + list(req.buffs.gain)
            if req.extra_gain and matrix is None:
                conv_mods = conversion.after_skill(conv_mods, req.extra_gain, bool(keystone_conv))
            if matrix is not None:
                damage_matrix.by_name(matrix, conv_mods)
                damage_matrix.by_name(matrix, req.extra_gain, damage_matrix.OTHER)  # the second step acts on what the skill's own leaves
                damage_matrix.keystones(matrix, ks, self._tags[req.skill])
                conv_mods = ()
            if conv_mods or matrix is not None and matrix.converts:
                # Conversion and gain-as act on the base by type, before INC and MORE.
                ranges = conversion.apply(ranges, conv_mods) if matrix is None else matrix.ranges(ranges)
                if ks is not None and "damage_75_to_fire" in ks.flags:
                    # Deal no non-fire damage: the unconverted rest of every other type is not dealt.
                    ranges = {t: r for t, r in ranges.items() if t == "fire"}
                    if not ranges:
                        raise ValueError("no fire damage after Avatar of Fire")
                character["conversion"] = tuple(conv_mods) if matrix is None else matrix.rows()
            if effects is not None and (effects.no_damage or effects.max_more):
                ranges = {t: r for t, r in ranges.items() if t not in effects.no_damage}
                if not ranges:
                    raise ValueError("a support leaves the skill no damage")
                for t, more in effects.max_more:
                    if t in ranges:
                        ranges[t] = (ranges[t][0], ranges[t][1] * Fraction(100 + more, 100))
            if req.only_types:
                ranges = {t: r if t in req.only_types else (0, 0) for t, r in ranges.items()}
            # A base damage hit always hits (client stat global_always_hit): the crit input is the spell one, which has no accuracy.
            crit = (self._crit_input(req, attack and (not req.base_damage or _ranged(req.base_damage)), _crit_of(weapon, source), mods, weapon_crit, char.rows if char else (),
                                     inherent if char else frozenset())
                    if self._crit else None)
            if req.character is not None:
                character["base"] = (("class", req.character[0]), ("level", req.character[1]),
                                     ("accuracy", class_catalog.accuracy(
                                         self._class, *req.character, list(char.rows) + self._reward_attributes(req), inherent)),
                                     ("incomplete", class_catalog.incomplete(char.refused, char.partial)))
                if attack:
                    character["accuracy"] = self._accuracy(req, mods, dict(character["base"])["accuracy"])
            details = resolve_hit(req, ranges, self._tags[req.skill], self._supports, meta,
                                  weapon["implicit_rows"] if attack and not req.base_damage else (), crit,
                                  increased=(tuple(mods.inc) if mods else ()) + tuple(req.extra_increased),
                                  more=(tuple(mods.more) if mods else ()) + tuple(req.extra_more), character=character, scope=scope,
                                  rules=self._rules,
                                  lucky=lucky, whole=client_hits.whole if self.hit_rules else None)
            before = int(sum(dict(details.before).values()))
            # typed-hit/3 judges positivity on the unscaled range, before supports, hit chance and crit.
            # Earlier rules keep their floored expected value so their results do not change.
            base = high > 0 if self._crit else before
            amount = int(sum(dict(details.after).values()))
        else:
            if req.supports != () or req.followups != () or req.enemy != Enemy():
                raise ValueError("typed hit requires extended client snapshot")
            low, high = lo * multiplier, hi * multiplier
            amount = (low + high) // 20000
        if not (base if self._typed else amount):
            raise ValueError("no positive modeled base hit")
        hit = BaseHit(req.skill, req.level, _number(stat_row), weapon_id, low, high, amount, details, req.part)
        action = Action(req.at_us, req.skill, req.target, amount, 0, delay_us=req.delay_us,
                        secondary=details.secondary if details else (), before_mitigation=before)
        speed = req.speed_pct
        if mods is not None and (mods.speed_inc or mods.speed_more):
            factor = mods.speed_factor_pct()
            if factor <= 0 or type(speed) is not int or speed <= 0 or effects is None and speed * factor % 100:
                raise ValueError("speed must stay a positive whole percent")
            speed = Fraction(speed * factor, 100)  # a support's multiplier may leave a part of a percent (#379)
            speed = speed.numerator if speed.denominator == 1 else speed
        shortest = extra = 0
        drain = speed if attack and opened is not None and repeats_module.cost_scales(opened.repeat(req.skill, req.part)) else 100
        if opened is not None and not triggered:
            shortest = opened.min_time_us(req.skill, req.level)
            if attack and not given:
                if (own := opened.own_speed_pct(req.skill, req.part, req.level, req.hand)) != 100:
                    speed = Fraction(speed * own, 100)
                extra = opened.reload_us(req.skill, req.level, weapon_id, Fraction(speed, 100), opened.base_bolts([weapon] if weapon else [], self._mods))
        timed = TimedRequest(action, req.level, "attack" if attack else "cast", weapon_us,
                             speed, req.recovery_pct, req.drain_during_action, cost_mult, req.charges, cost_pct, req.stored_add,
                             req.triggered_us, req.action_timing, effects.cooldown if effects is not None else (), shortest, extra,
                             req.lasts_ms, drain, req.part)
        return timed, hit

    @property
    def open_skills(self):
        """#391, opt-in: a combat.open_skills.Open. The timed replay uses the same one."""
        return self._timed.open_skills

    @open_skills.setter
    def open_skills(self, value):
        self._timed.open_skills = value

    def worn_hands(self, items, shield=None):
        """`weapon_needs.Hands` of the worn items (standard mode)."""
        return self.open_skills.hands.hands(items, {k[0]: w["class_id"] for k, w in self._weapons.items()}, shield)

    def _hand_source(self, req, opened, char):
        """(what the attack hits with in place of a worn weapon, why no hand can use it), both None when the weapon check of `_resolve` decides (#391,
        standard mode, `weapon_needs`). A triggered skill with a base damage of its own is held to its requirement row too, whichever rule reads the row."""
        if req.attacker is not None:
            return req.attacker, None
        restriction, tags = self._reqs.get((req.skill,)), self._tags[req.skill]
        if opened is None and self.open_skills is not None and self.open_skills.hands is not None and req.skill in weapon_needs.DEPLOYED:
            return None, ValueError("skill is not settled: " + weapon_needs.DEPLOYED[req.skill])
        triggered = req.triggered_us is not None and released(req.skill, tags)
        if restriction is None or opened is None or opened.hands is None or req.base_damage and not triggered:
            return None, None
        needs, allowed = opened.hands, frozenset(c["class_id"] for c in restriction["allowed"])
        judged = opened.by_hand(req.skill, restriction, tags) or bool(req.base_damage and allowed)
        worn = {i["slot"]: self.weapon_class(i.get("base_id")) for i in req.items if i.get("slot") in ("Weapon 1", "Weapon 2")}
        main = worn.get("Weapon 1") or weapon_needs.UNARMED
        misfit = bool(allowed) and not allowed & {main, *worn.values()}
        if not judged and not misfit:
            return None, None
        stats = self._stated(char)
        lifted = misfit and weapon_needs.lifted(stats, tags, allowed, main)
        if not judged:
            return None, ValueError(lifted) if lifted else None
        hands = self.worn_hands(req.items, req.shield)
        try:
            if req.base_damage:
                needs.hand(req.skill, req.part, tags, allowed, hands, req.hand)
                return None, None
            return needs.source(req.skill, req.level, req.part, tags, allowed, hands, self._class[req.character[0]] if req.character else None, req.hand, stats), None
        except ValueError as exc:
            if "incompatible" in str(exc) and lifted:
                exc = ValueError(lifted)
            elif triggered and not allowed and "incompatible" in str(exc):  # the check of 0x229c250 is followed for a use, not for a trigger
                exc = ValueError(f"whether a triggered attack without a weapon requirement can hit with {hands.main} in the main hand is not traced")
            return None, exc

    @staticmethod
    def _stated(char):
        """The stats the character's items and passives state, also those no rule reads."""
        return {r["stat"] for r in char.rows if r.get("stat")} | {r[1] for part in (char.left, char.refused, char.partial) for r in part}

    def _formless(self, req):
        """Whether the player uses a skill without a form with a Talisman, an attack or a spell (0x229c250, standard mode). One that a trigger or a meta
        gem sets off is not used."""
        opened, tags = None if req.skill in self.deployed_skills else self.open_skills, self._tags[req.skill]
        if (opened is None or opened.hands is None or req.base_damage or req.triggered_us is not None or TRIGGERS & tags or TRIGGERED_WORDS & frozenset(req.conditions)
                or not any(i.get("slot") == "Weapon 1" and self.weapon_class(i.get("base_id")) == "Talisman" for i in req.items)
                or opened.with_talisman(req.skill, req.part, tags)):
            return False
        char = modifiers.collect(self._passives, self._gear, self._weapon_rows, req.nodes, req.items, jewels=req.jewels, jewel_index=self._jewels, **self._options(req))
        return not opened.with_talisman(req.skill, req.part, tags, self._stated(char))

    def _settle(self, opened, req):
        """Refuse a skill whose use needs what the request does not declare, or whose hits or use time the client data leaves open (#391).
        A triggered use is judged only when the default refuses the skill: its trigger has the rules for when it happens."""
        new = self._opened_now(opened, req)
        if new or req.triggered_us is None:
            opened.settled(req.skill, req.level, req.part, self._tags[req.skill], req.charges, req.hand, new, req.triggered_us is not None)

    def unsettled(self, req):
        """What the open skills rules miss of a skill the default takes too (`Open.keep_default`), () for any other and without them. req: skill,
        level, part, charges, hand and triggered_us."""
        opened = None if req.skill in self.deployed_skills else self.open_skills
        if opened is None or req.triggered_us is not None or (req.skill,) not in self._reqs or self._opened_now(opened, req):
            return ()
        return tuple(opened.unsettled(req.skill, req.level, req.part, self._tags[req.skill], req.charges, req.hand, False))

    def _opened_now(self, opened, req):
        """Whether the default refuses the skill."""
        key = req.skill, req.level, req.part
        tags, conversions = self._tags[req.skill], self._conv_mods[key][1] if self._v4 and key in self._conv else ()
        if self.conversion is not None:
            conversions = conversion_vocab.settle(conversions)
        cost, group = self._timed.open_facts(req.skill, req.level) if req.triggered_us is None else (None, open_module.OWN_GROUP)
        needs = self._reqs[(req.skill,)]["requirement_id"]
        if req.triggered_us is not None and released(req.skill, tags):  # the default takes any weapon requirement of a triggered use, a herald included
            needs = None
        return bool(opened.reasons(req.skill, needs, cost, group, tags if req.triggered_us is None else (), conversions,
                                   req.triggered_us is None and opened.by_hand(req.skill, self._reqs[(req.skill,)], tags)))

    def weapon_implicit_stats(self, weapon_id):
        """[(stat id, value)] of the fixed-roll implicit stats of a weapon base (a stat whose range is one value); [] for an unknown
        base. The deployables model reads the trap tool's implicits (rearm, limit) from here."""
        weapon = self._weapons.get((weapon_id,))
        out = []
        for row in (weapon or {}).get("implicit_rows", ()):
            for x in self._mods.get(row, {}).get("stats", ()):
                if x["min"] == x["max"]:
                    out.append((x["stat_id"], x["min"]))
        return out

    def resolve(self, request, weapon_id=None):
        """(TimedRequest, BaseHit) of one hit request without running the timeline: the damage and the timing inputs the replay
        would schedule. Raises ValueError for what `run` would report as unsupported."""
        return self._resolve(self._releveled(request), weapon_id)

    def _options(self, req):
        """The request's class and ascendancy as `collect` keywords (empty unless the passives hold node options)."""
        return modifiers.options_of(self._passives, req.character[0] if req.character else None, req.ascendancy)

    def intimidated_pct(self, req):
        """Round 3: percent of the enemy's damage dealt that the request's Intimidated state removes, scaled by the Intimidate effect
        rows of its nodes and items (0 without the state or without round 3). The survival model applies it to the declared enemy hit."""
        if not (self._round3 and isinstance(req, HitRequest) and self._v4 and req.enemy_states and req.skill in self._tags):
            return Fraction(0)
        got = modifiers.collect(self._passives, self._gear, self._weapon_rows, req.nodes, req.items, jewels=req.jewels,
                                jewel_index=self._jewels, **self._options(req))
        rows = got.rows
        if self._keystones is not None:
            rows = keystones_catalog.read(self._keystones, rows, self._defence_stats).rows
        return round3_module.take(rows, self._tags[req.skill], "Attack" in self._tags[req.skill], req.conditions, req.counts,
                                  req.choices, req.enemy_states).intimidated_pct

    def modifier_rows(self, req):
        """(rows, skill level, left) of a request that `run` scored: the modifier rows its hit was bucketed from (nodes, items, jewels, supports,
        buffs and `extra_rows`), the level the skill has with the gem level rows, and the (source, stat, value) of the items' stats no row holds."""
        req = self._releveled(req)
        got = modifiers.collect(self._passives, self._gear, self._weapon_rows, req.nodes, req.items, jewels=req.jewels,
                                jewel_index=self._jewels, **self._options(req))
        rows = got.rows
        if self._keystones is not None:
            rows = keystones_catalog.read(self._keystones, rows).rows
        if self._round3:
            rows = round3_module.take(rows, self._tags[req.skill], "Attack" in self._tags[req.skill], req.conditions, req.counts,
                                      req.choices, req.enemy_states).rest
        distance = None if req.distance is None else int(Fraction(req.distance) * 10)
        rows = list(rows)
        for key in req.supports:
            if key in self._supports and is_v3(self._supports[key]):
                rows += v3_rows(key, self._supports[key], self.support_wording, distance)
        return rows + (list(req.buffs.rows) if req.buffs else []) + [dict(r) for r in req.extra_rows], req.level, got.left

    def _releveled(self, req):
        """Round 3: the request at the skill level plus the gem level rows that apply (`+1 to Level of all Melee Skills`). A request
        the level prepass cannot read is returned as it is: `_resolve` refuses it with its own reason."""
        if (not self._round3 or not isinstance(req, HitRequest) or req.level_final or not self._v4 or req.skill not in self._tags
                or not (req.nodes or req.items)):
            return req
        try:
            rows = modifiers.collect(self._passives, self._gear, self._weapon_rows, req.nodes, req.items, jewels=req.jewels,
                                     jewel_index=self._jewels, **self._options(req)).rows
            bonus = round3_module.take(rows, self._tags[req.skill], "Attack" in self._tags[req.skill], req.conditions,
                                       req.counts, req.choices, req.enemy_states).level
        except (ValueError, TypeError):
            return req
        return replace(req, level=req.level + bonus) if bonus else req

    def unweighted_hit(self, request):
        """Opt-in (Dreamer's Wrath): `(BaseHit, speed_pct)` of a `HitRequest` with `base_damage`, a hit that is not based on the
        weapon. The hit is resolved as `run` resolves it (modifiers, crit, enemy) at the request's level, which is final (round 3 gem
        level rows are not added again), but is not timed: the timed replay refuses a skill of the NonWeaponAttack type. speed_pct is
        the attack speed percent the request's modifiers give (100 with none)."""
        if not isinstance(request, HitRequest) or not request.base_damage:
            raise ValueError("an unweighted hit needs a HitRequest with base_damage")
        timed, hit = self._resolve(request, None)
        return hit, timed.speed_pct

    def attack_speed(self, request):
        """Opt-in (movement score): (the worn weapon's attack time in microseconds with its local attack speed, or None without a
        weapon; the attack speed percent of the request's modifiers) for an attack whose damage the hit model may refuse. Raises
        ValueError when the modifiers cannot be read. The weapon is the hand of the request, else the first one."""
        tags = self._tags.get(request.skill, ())
        if not self._v4 or "Attack" not in tags:
            raise ValueError("the attack speed of this skill is not read")
        modifiers.check_inputs(request.conditions, request.counts)
        char = modifiers.collect(self._passives, self._gear, self._weapon_rows, request.nodes, request.items, jewels=request.jewels,
                                 jewel_index=self._jewels, **self._options(request))
        ks = keystones_catalog.read(self._keystones, char.rows, self._defence_stats) if self._keystones is not None else None
        block = char.local.get(request.hand or min(char.local, default=None))
        weapon = self._weapons.get((block["base_id"],)) if block else None
        area = self._area.get((request.skill, request.level, request.part)) if self._rule in _V5 else None
        scope = tags if area is None else (tags - {"Area"}) | ({"Area"} if area else set())
        mods = modifiers.bucket(self.modifier_rows(request)[0], scope, True, (), tuple(char.local), self.weapon_flags(weapon, True), request.conditions,
                                request.counts, ks, self._v4_supports)
        return (modifiers.local_rate_us(_number(weapon["speed_us"]), block) if weapon else None), mods.speed_factor_pct()

    def attack_base_us(self, skill, level, weapon_us, override_us=0, added_us=0):
        """The base time of an attack before its speed (0x27110c0), for the hit and for the route (`evaluation.movement_score`): the weapon's or the
        one that replaces it, the additional attack time of the skill level, and what the stance and the distance add."""
        meta = self._meta.get((skill, level)) if self._typed else None
        if meta is None:
            raise ValueError(f"the additional attack time of {skill} at level {level} is not in the damage snapshot")
        return (override_us or weapon_us) + 1000 * meta["offset_ms"] + added_us

    def weapon_classes(self, skill):
        """The item classes the skill can be used with, in either hand; empty when it names none, None for a skill the snapshot lacks."""
        found = self._reqs.get((skill,))
        return None if found is None else frozenset(c["class_id"] for c in found["allowed"])

    def takes_supports(self, skill, level):
        """False for a skill no support can support (the client's CannotBeSupported)."""
        return not (self._typed and self._meta[skill, level]["prohibited"])

    def base_us(self, skill, level, kind, weapon_us=0):
        """See `TimedReplay.base_us`."""
        return self._timed.base_us(skill, level, kind, weapon_us)

    def use_time_us(self, skill, level, kind, weapon_us=0, speed_pct=100, recovery_pct=100):
        """(duration_us, cooldown_us, stored uses) of a use from the client timing row (`TimedReplay.use_time_us`)."""
        return self._timed.use_time_us(skill, level, kind, weapon_us, speed_pct, recovery_pct)

    def set_stats(self, skill, part):
        """The stat ids of a stat set, None for an effect the open skills snapshot lacks."""
        return self.open_skills.stats(skill, part) if self.open_skills is not None and skill in self.open_skills.skills else None

    def hit_tags(self, build):
        """The types of a build's skill, with Projectile and Melee as the hit of its stat set has them (`combat.hit_kind`) in the standard mode."""
        types = self.skill_tags(build.skill)
        if not self.hit_kinds:
            return types
        return hit_kind.tags(types, self.set_stats(build.skill, build.part), self.held(build).get("Weapon 1"))

    def held(self, build):
        """{slot: item class} of the weapons a build wears in its two hands."""
        worn = {i.get("slot"): self._weapons.get((i.get("base_id"),)) for i in build.items}
        return {slot: worn[slot]["class_id"] for slot in ("Weapon 1", "Weapon 2") if worn.get(slot) is not None}

    def skill_tags(self, skill):
        """The client skill types of an effect id (empty when unknown)."""
        return self._tags.get(skill, frozenset())

    def skill_levels(self, skill):
        """The levels the client has for an effect id, ascending (empty when unknown)."""
        return sorted(level for name, level in self._levels if name == skill)

    def has_support(self, effect_id, level):
        """Whether the support catalog of the hit holds this support (it refuses the others)."""
        return (effect_id, level) in self._supports or self.conversion is not None and (effect_id, level) in self.conversion.supports

    def check_supports(self, skill, supports):
        """Refuse (ValueError) what the hit refuses in the supports of a skill: one it does not know, one twice, one of other skill types."""
        rest, tags = tuple(tuple(key) for key in supports), self._tags[skill]
        if self.conversion is not None:
            rest, _ = damage_matrix.split_supports(self.conversion.supports, self._supports, rest, tags, self.conversion.families)
        scale_supports({}, tags, rest, self._supports)

    def support_stats(self, effect_id, level):
        """The stat ids the support catalog lists for a support: those the hit applies and those it leaves out. Empty when unknown."""
        entry = self._supports.get((effect_id, level)) or {}
        mods = [m["stat"] for m in entry.get("mods") or () if isinstance(m, dict) and "stat" in m]
        return tuple(sorted({*mods, *entry.get("neutral", ()), *entry.get("ignored", ())}))

    def run(self, actor, targets, requests, limit_us, *, weapon_id=None, max_events=DEFAULT_MAX_EVENTS):
        if not _number(max_events):
            raise ValueError("event budget must be positive")
        actions, hits = [], []
        requests = tuple(requests)
        # typed-hit/7 is /6 plus conditions: a request with a condition selects it, every other run keeps the engine's rule.
        rule = "typed-hit/7" if self._rule == "typed-hit/6" and any(
            isinstance(r, HitRequest) and (r.conditions or r.counts) for r in requests) else self._rule
        if self._round3:
            rule += round3_module.SUFFIX
        if self.item_quality is not None:
            rule += "+quality"
        if self.conversion is not None:
            rule += damage_matrix.SUFFIX
        planned = 0
        for i, request in enumerate(requests):
            if i >= max_events:
                raise EventLimitExceeded("request count exceeds event budget")
            if isinstance(request, HitRequest) and isinstance(request.followups, tuple):
                planned += len(request.followups)
                if planned + i >= max_events:
                    raise EventLimitExceeded("secondary plan exceeds event budget")
            try:
                action, hit = self._resolve(self._releveled(request), weapon_id)
            except ValueError as exc:
                return DamageReport("unsupported", (str(exc),), None, (), None, self._hash, rule)
            actions.append(action)
            hits.append(hit)
        if any(a.action.secondary for a in actions):
            targets = tuple(targets)
            known = {t.name for t in targets}
            if any(s.target not in known for a in actions for s in a.action.secondary):
                return DamageReport("unsupported", ("unknown secondary target",), None, (), None,
                                    self._hash, rule)
        timed = self._timed.run(actor, targets, actions, limit_us, max_events=max_events)
        rule = self._rule_with_keystones(rule, hits)
        if timed.result and any(self._formless(r) for r in requests):  # the last reason: a skill refused for another one keeps that
            return DamageReport("unsupported", (weapon_needs.FORMLESS,), None, (), timed, self._hash, rule)
        return DamageReport(timed.status, timed.gaps, timed.result,
                            tuple(hits) if timed.result else (), timed, self._hash, rule)
