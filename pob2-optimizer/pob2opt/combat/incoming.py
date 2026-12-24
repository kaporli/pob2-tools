"""Incoming hit mitigation and survival: the player side of mitigation.py.

Pure arithmetic on explicit inputs. Floats and half-up rounding (floor(x + 0.5)) are used.
Omitted: suppression, dodge, avoidance, flat taken, armour from other sources, ward, aegis, guard, allies, life loss
prevention, recovery, regeneration.

Opt-in defence fields (docs/specs/defence-stats.md, #316): `Defences.taken` (damage taken multipliers), `taken_as`
(damage taken as another type), `reduction` (physical damage reduction), `block`, `block_effect`, `deflection`,
`deflect_effect`; `SourcedHit` declares what kind of hit it is (block and deflection apply only to the kinds the client names). Every field defaults to nothing, so a `Defences` built without
them gives the results this module gave before.
"""
from __future__ import annotations

import math
import dataclasses
from dataclasses import dataclass

from ..catalog.client_constants import Constants
from ..catalog.engine_constants import (ARMOUR_RATIO, CHAOS_ES_MULTIPLIER, HITS_MAX_DAMAGE, HITS_MAX_ITERATIONS, HITS_SPEEDUP,
                                        HITS_SPEEDUP_TRACKED, MAX_RESIST_CAP, RESIST_FLOOR)
from . import client_rules

TYPES = ("physical", "lightning", "cold", "fire", "chaos")  # the engine's type order
ELEMENTS = ("lightning", "cold", "fire", "chaos")  # the resisted types
# Hit kinds. The client says Block applies to Strikes and Projectiles (CharacterPanelBlockDesc; a Projectile is an attack or a spell) and
# that Deflection applies to Attacks and "does not apply to Spells" (CharacterPanelDeflectDesc). A Strike is a melee attack that is not a slam
# (KeywordPopups Strike); "other_attack" is an attack that is neither a Strike nor a Projectile.
HIT_SOURCES = ("strike", "projectile", "spell_projectile", "spell", "other_attack")
BLOCK_SOURCES = ("strike", "projectile")  # the block chances a build has; a spell projectile meets the projectile chance
BLOCKED = {"strike": "strike", "projectile": "projectile", "spell_projectile": "projectile"}
DEFLECTED = frozenset({"strike", "projectile", "other_attack"})
# Physical reduction cap (Character.ot) and evade cap (GameConstants) come from the client constants, `rules`.
# The constants below have no client source: see catalog.engine_constants.
MAX_RESIST = MAX_RESIST_CAP


def pob_round(x: float) -> int:
    """Round half up: floor(x + 0.5)."""
    return math.floor(x + 0.5)


def _num(value: object, name: str, lo: float = 0, hi: float = math.inf) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be an int or float")
    if not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f"{name} must be in [{lo}, {hi}]")
    return value


def _int(value: object, name: str, lo: int = 0) -> int:
    if type(value) is not int:
        raise TypeError(f"{name} must be an int")
    if value < lo:
        raise ValueError(f"{name} must be at least {lo}")
    return value


def _pairs(value: object, name: str, allowed: tuple[str, ...], lo: float, hi: float, integer: bool) -> None:
    if not isinstance(value, tuple):
        raise TypeError(f"{name} must be a tuple")
    seen: set[str] = set()
    for entry in value:
        if not (isinstance(entry, tuple) and len(entry) == 2):
            raise TypeError(f"{name} entry must be a (type, value) pair")
        kind, amount = entry
        if not isinstance(kind, str):
            raise TypeError(f"{name} type must be a str")
        if kind not in allowed:
            raise ValueError(f"unknown {name} type: {kind}")
        if kind in seen:
            raise ValueError(f"duplicate {name} type: {kind}")
        seen.add(kind)
        _int(amount, f"{name} value", int(lo)) if integer else _num(amount, f"{name} value", lo, hi)
        if integer and amount > hi:
            raise ValueError(f"{name} value must be in [{lo}, {hi}]")


@dataclass(frozen=True)
class Defences:
    """Life and energy shield pools, armour, evasion and resistances after caps (unlisted resistances are 0).

    `life` is the recoverable life (unreserved, at least 1). Physical resistance does not exist here.
    """

    life: int
    energy_shield: int = 0
    armour: int = 0
    evasion: int = 0
    resistances: tuple[tuple[str, int], ...] = ()
    # Percent of the armour that also reduces fire, cold and lightning damage (round 3: "of Armour also applies to Elemental Damage").
    armour_elemental: int = 0
    # Mind Over Matter (engine model choice, client text "All Damage is taken from Mana before Life"): `mana` is the pool and
    # `mana_share` the percent of the damage left after energy shield that mana takes first (0 or 100). Default: no mana path.
    mana: int = 0
    mana_share: int = 0
    def __post_init__(self) -> None:
        _int(self.life, "life", 1)
        _int(self.mana, "mana")
        if _int(self.mana_share, "mana_share") not in (0, 100):
            raise ValueError("mana_share must be 0 or 100")
        if _int(self.armour_elemental, "armour_elemental") > 100:
            raise ValueError("armour_elemental must be at most 100")
        _int(self.energy_shield, "energy_shield")
        _int(self.armour, "armour")
        _int(self.evasion, "evasion")
        _pairs(self.resistances, "resistance", ELEMENTS, RESIST_FLOOR, MAX_RESIST, True)


@dataclass(frozen=True)
class Hit:
    """One enemy hit: raw damage per type, accuracy, crit and penetration.

    `crit_bonus` is the enemy crit damage (percent extra; the client's Monster.ot base_critical_hit_damage_bonus). `penetration` is elemental
    penetration, `overwhelm` is physical damage reduction overwhelm, both percent points. `hit_rate` (hits per
    second) is only needed by survival(); a default enemy speed is 700 ms, i.e. 1 / 0.7.
    """

    damage: tuple[tuple[str, float], ...]
    accuracy: int
    crit_chance: float = 0
    crit_bonus: float = 0
    penetration: tuple[tuple[str, int], ...] = ()
    overwhelm: float = 0
    hit_rate: float | None = None
    # Percent of every damage type the enemy deals less (round 3, Intimidated). The hit's `damage` stays the declared one: it is the
    # unit `Survival.ehp` counts in.
    reduced_pct: float = 0

    def __post_init__(self) -> None:
        _pairs(self.damage, "damage", TYPES, 0, math.inf, False)
        _int(self.accuracy, "accuracy")
        _num(self.crit_chance, "crit_chance", 0, 100)
        _num(self.crit_bonus, "crit_bonus")
        _pairs(self.penetration, "penetration", ELEMENTS, 0, 100, True)
        _num(self.overwhelm, "overwhelm", 0, 100)
        _num(self.reduced_pct, "reduced_pct", 0, 100)
        if self.hit_rate is not None:
            if _num(self.hit_rate, "hit_rate") <= 0:
                raise ValueError("hit_rate must be positive")


@dataclass(frozen=True)
class MitigatedDefences(Defences):
    """`Defences` with the opt-in defence stats (#316). A separate class so the fields, and every hash, of a plain `Defences` stay as they
    were; every function of this module takes either."""

    # Opt-in defence stats (#316). Multiplier of the damage taken per (target) type, (1 + increased) x more, at least 0.
    taken: tuple[tuple[str, float], ...] = ()
    # Damage taken as: ((source type, ((target type, percent), ...)), ...). The source keeps what is left (at least 0).
    taken_as: tuple[tuple[str, tuple[tuple[str, float], ...]], ...] = ()
    # Percent of physical damage reduction from modifiers, added to the armour reduction under the same cap.
    reduction: float = 0
    # Block chance in percent per hit source: ((source, chance), ...) with sources BLOCK_SOURCES. `block_effect` is the percent a block prevents.
    block: tuple[tuple[str, float], ...] = ()
    block_effect: float = 100
    # Deflection rating and the percent of damage a deflected hit prevents.
    deflection: float = 0
    deflect_effect: float = 0
    # Life, Mana and Energy Shield gained on every block (a flat amount per block).
    block_gain: tuple[float, float, float] = (0, 0, 0)
    # Recoup or gain on block is tracked: the hits-to-die search batches 4 hits at a time instead of 8.
    tracked: bool = False
    # #388 (`client_rules.rolls`): the evade cap that replaces the client's default, and the extra evade and deflect rolls (1 lucky, -1 unlucky).
    evade_cap: int | None = None
    evade_rolls: int = 0
    deflect_rolls: int = 0
    # #388 (`client_pools.bypass`): percent of the damage of a type that goes past Energy Shield.
    bypass: tuple[tuple[str, float], ...] = ()
    # #381 (`combat.ascendancy`): armour counts `armour_factor` times; ratings added to the armour against physical damage, and against
    # elemental damage; percent of the armour that also reduces chaos damage; a lower physical reduction cap; `order` (an
    # `ascendancy.PoolOrder`) says which pool a hit takes from. Only `survival` reads `order`: a timeline runs on the real pools.
    armour_factor: float = 1
    physical_rating: float = 0
    elemental_rating: float = 0
    armour_chaos: float = 0
    physical_cap: float = 100
    order: object = None

    def __post_init__(self) -> None:
        Defences.__post_init__(self)
        _pairs(self.taken, "taken", TYPES, 0, math.inf, False)
        _pairs(self.block, "block", BLOCK_SOURCES, 0, 100, False)
        _pairs(self.bypass, "bypass", TYPES, 0, 100, False)
        if not isinstance(self.taken_as, tuple):
            raise TypeError("taken_as must be a tuple")
        for entry in self.taken_as:
            if not (isinstance(entry, tuple) and len(entry) == 2 and entry[0] in TYPES):
                raise ValueError("taken_as entry must be a (type, parts) pair")
            _pairs(entry[1], "taken_as target", TYPES, 0, math.inf, False)
        _num(self.reduction, "reduction", 0, 100)
        _num(self.block_effect, "block_effect", 0, 100)
        _num(self.deflection, "deflection")
        _num(self.deflect_effect, "deflect_effect", 0, 100)
        if not (isinstance(self.block_gain, tuple) and len(self.block_gain) == 3):
            raise TypeError("block_gain must be a (life, mana, energy shield) tuple")
        for gain in self.block_gain:
            _num(gain, "block_gain", 0)
        if self.evade_cap is not None and _int(self.evade_cap, "evade_cap") > 100:
            raise ValueError("evade_cap must be at most 100")
        if any(type(n) is not int or n not in (-1, 0, 1) for n in (self.evade_rolls, self.deflect_rolls)):
            raise ValueError("evade_rolls and deflect_rolls must be -1, 0 or 1")
        for name in ("armour_factor", "physical_rating", "elemental_rating", "armour_chaos"):
            _num(getattr(self, name), name)
        _num(self.physical_cap, "physical_cap", 0, 100)


@dataclass(frozen=True)
class SourcedHit(Hit):
    """`Hit` with declared properties: `source` (one of HIT_SOURCES, or "" when undeclared) and `blockable` (False for the boss skills the
    client says cannot be blocked, KeywordPopups Block). Block applies to the strike, projectile and spell projectile sources that are
    blockable, deflection to the strike, projectile and other attack sources. A plain `Hit` and an undeclared source get neither: the
    client says where they apply and nothing is assumed."""

    source: str = ""
    blockable: bool = True

    def __post_init__(self) -> None:
        Hit.__post_init__(self)
        if self.source != "" and self.source not in HIT_SOURCES:
            raise ValueError(f"unknown hit source: {self.source}")
        if type(self.blockable) is not bool:
            raise ValueError("blockable must be a bool")


def sourced(hit: Hit, source: str, blockable: bool = True) -> SourcedHit:
    """`hit` with its declared kind (HIT_SOURCES) and whether it can be blocked."""
    return SourcedHit(**{f.name: getattr(hit, f.name) for f in dataclasses.fields(Hit)}, source=source, blockable=blockable)


def mitigated(defences: Defences, **fields) -> Defences:
    """`defences` with opt-in fields: the same object when there are none, else a `MitigatedDefences` with its values."""
    if not fields:
        return defences
    base = {f.name: getattr(defences, f.name) for f in dataclasses.fields(Defences)}
    return MitigatedDefences(**base, **fields)


def immune(defences: Defences, kinds: tuple[str, ...]) -> Defences:
    """`defences` that take nothing of the damage types `kinds` (#388). The enemy hit keeps its size, so `Survival.ehp` counts the part the
    build is immune to: an immunity never lowers it."""
    held = {f.name: getattr(defences, f.name) for f in dataclasses.fields(defences)}
    held["taken"] = tuple((*((k, v) for k, v in held.get("taken", ()) if k not in kinds), *((k, 0) for k in kinds)))
    return MitigatedDefences(**held)


def _opt(obj, name, default):
    return getattr(obj, name, default)


@dataclass(frozen=True)
class Incoming:
    """Result of one hit: `taken` per type if it lands, `expected` after the evade chance."""

    evade_chance: float
    crit_effect: float
    physical_reduction: float
    taken: dict[str, float]
    expected: float
    # Percent of a landing hit's damage that gets through block and deflection (100 without them), and the two chances.
    damage_chance: float = 100
    block_chance: float = 0
    deflect_chance: int = 0


def monster_hit_chance(evasion: int, accuracy: int) -> int:
    """Percent chance an enemy hit lands, 5 to 100."""
    raw = (1 - (0.95 * evasion) / (evasion + 4 * accuracy)) * 100 if evasion + 4 * accuracy else 100
    return max(min(pob_round(raw), 100), 5)


def evade_chance(evasion: int, accuracy: int, *, rules: Constants, cap: int | None = None, rolls: int = 0) -> float:
    """100 - hit chance, 0 to the evade cap. It applies to melee, projectile and spell alike. cap replaces the client's default.
    With an extra roll (`client_rules.evade`) the chance is not rounded: the sheet would show a lucky 99.75% as 100%."""
    top = rules.evade_cap if cap is None else cap
    if rolls:
        return client_rules.evade(evasion, accuracy, top, rolls)
    return max(0, min(top, 100 - monster_hit_chance(evasion, accuracy)))


def armour_reduction(armour: int, raw: float) -> int:
    """Percent of a physical hit of `raw` absorbed by `armour`, rounded, before the cap."""
    if armour == 0 and raw == 0:
        return 0
    return pob_round(armour / (armour + raw * ARMOUR_RATIO) * 100)


def _resist_multiplier(resist: int, pen: int) -> float:
    """Penetration only lowers positive resistance, never below 0."""
    return 1 - (max(resist - pen, 0) if resist > 0 else resist) / 100


def deflect_chance(rating: float, accuracy: int, rolls: int = 0) -> int:
    """Percent chance a hit is deflected, truncated as the client does (`client_rules.deflect`)."""
    return client_rules.deflect(rating, accuracy, rolls)


def block_chance_of(defences: Defences, hit: Hit) -> float:
    """Block chance the hit meets: the chance of its source when the client lets that source be blocked, else 0."""
    source = BLOCKED.get(_opt(hit, "source", ""))
    if source is None or not _opt(hit, "blockable", True):
        return 0
    return dict(_opt(defences, "block", ())).get(source, 0)


def converted(defences: Defences, raw: dict[str, float]) -> dict[str, float]:
    """The hit's damage per type after damage taken as: every source type keeps what is not shifted (at least 0)."""
    taken_as = _opt(defences, "taken_as", ())
    if not taken_as:
        return raw
    shift = dict(taken_as)
    out = {kind: 0.0 for kind in TYPES}
    for kind in TYPES:
        amount = raw.get(kind, 0)
        parts = dict(shift.get(kind, ()))
        out[kind] += amount * max(1 - sum(parts.values()) / 100, 0)
        for target, percent in parts.items():
            out[target] += amount * percent / 100
    return out


def taken_per_hit(defences: Defences, hit: Hit, *, rules: Constants) -> Incoming:
    """Damage reaching the pools from one hit."""
    if not isinstance(defences, Defences):
        raise TypeError("defences must be a Defences")
    if not isinstance(hit, Hit):
        raise TypeError("hit must be a Hit")
    evade = evade_chance(defences.evasion, hit.accuracy, rules=rules, cap=_opt(defences, "evade_cap", None),
                         rolls=_opt(defences, "evade_rolls", 0))
    # Armour ratings against physical, elemental and chaos damage (the opt-in rules of #381 add to them).
    armour = defences.armour * _opt(defences, "armour_factor", 1)
    ratings = {"physical": armour + _opt(defences, "physical_rating", 0), "chaos": armour * _opt(defences, "armour_chaos", 0) / 100}
    physical_cap = min(rules.player_physical_cap, _opt(defences, "physical_cap", 100))
    elemental = armour * defences.armour_elemental / 100 + _opt(defences, "elemental_rating", 0)
    crit = max(min(hit.crit_chance * (1 - evade / 100), 100), 0)
    crit_effect = 1 + crit / 100 * (hit.crit_bonus / 100)
    resist = dict(defences.resistances)
    pen = dict(hit.penetration)
    raw = converted(defences, dict(hit.damage))
    multiplier = dict(_opt(defences, "taken", ()))
    taken: dict[str, float] = {}
    physical_reduction = 0.0
    for kind in TYPES:
        damage = raw.get(kind, 0) * crit_effect * (1 - hit.reduced_pct / 100)
        if kind == "physical":
            reduct = 0
            if ratings[kind] > 0:
                reduct = min(physical_cap, armour_reduction(ratings[kind], damage))
            if _opt(defences, "reduction", 0):
                reduct = min(physical_cap, reduct + defences.reduction)
            mult = 1 - max(min(physical_cap, reduct - hit.overwhelm), 0) / 100
            physical_reduction = 100 - mult * 100
            taken[kind] = max(damage * mult, 0)
        else:
            after = max(damage * _resist_multiplier(resist.get(kind, 0), pen.get(kind, 0)), 0)
            rating = ratings.get(kind, elemental)
            if rating > 0:
                # Armour reduces the elemental hit as it reduces a physical one (the hit before resistance, with its share of the
                # armour and the physical cap); resistance then applies to what is left.
                reduct = min(rules.player_physical_cap, armour_reduction(rating, damage))
                after = max(damage * (1 - reduct / 100) * _resist_multiplier(resist.get(kind, 0), pen.get(kind, 0)), 0)
            taken[kind] = after
        if kind in multiplier:
            taken[kind] *= multiplier[kind]
    block = block_chance_of(defences, hit)
    deflect = 0
    if _opt(hit, "source", "") in DEFLECTED:
        deflect = deflect_chance(_opt(defences, "deflection", 0), hit.accuracy, _opt(defences, "deflect_rolls", 0))
    damage_chance = (1 - block * _opt(defences, "block_effect", 100) / 10000) * (1 - deflect * _opt(defences, "deflect_effect", 0) / 10000) * 100
    expected = sum(taken.values()) * (1 - evade / 100) * damage_chance / 100
    return Incoming(evade, crit_effect, physical_reduction, taken, expected, damage_chance, block, deflect)


def max_hit(defences: Defences, kind: str, penetration: int = 0, overwhelm: float = 0, *, rules: Constants) -> int:
    """Largest raw hit of one type that does not kill, no conversion.

    Pool is life plus energy shield (halved for chaos), plus mana when damage is taken from mana first. Armour makes physical a quadratic, solved exactly.
    The damage taken multiplier of the type divides the pool and the physical reduction of modifiers joins the armour reduction. Damage taken as
    another type, and block and deflection (a single hit is not averaged over them), are not part of a maximum hit: taken as raises ValueError.
    """
    if not isinstance(defences, Defences):
        raise TypeError("defences must be a Defences")
    if kind not in TYPES:
        raise ValueError(f"unknown damage type: {kind}")
    if defences.armour_elemental and kind in ("lightning", "cold", "fire"):
        raise ValueError("armour that applies to elemental damage is not modeled in max_hit")
    if any(_opt(defences, n, d) != d for n, d in (("armour_factor", 1), ("physical_rating", 0), ("elemental_rating", 0), ("armour_chaos", 0),
                                                  ("physical_cap", 100), ("order", None))):
        raise ValueError("the ascendancy rules are not modeled in max_hit")
    if _opt(defences, "taken_as", ()):
        raise ValueError("damage taken as another type is not modeled in max_hit")
    if _opt(defences, "bypass", ()):
        raise ValueError("damage that bypasses energy shield is not modeled in max_hit")
    if _int(penetration, "penetration") > 100:
        raise ValueError("penetration must be at most 100")
    if kind == "physical" and penetration:
        raise ValueError("physical has no penetration")
    _num(overwhelm, "overwhelm", 0, 100)
    pool = (defences.life + (defences.mana if defences.mana_share else 0)
            + defences.energy_shield / (CHAOS_ES_MULTIPLIER if kind == "chaos" else 1))
    resist = 0 if kind == "physical" else dict(defences.resistances).get(kind, 0)
    res_mult = _resist_multiplier(resist, 0 if kind == "physical" else penetration)
    taken = dict(_opt(defences, "taken", ())).get(kind, 1)
    if taken == 0:
        return math.inf  # the type deals no damage
    pool = pool / taken
    flat = _opt(defences, "reduction", 0) if kind == "physical" else 0
    if kind != "physical" or (defences.armour == 0 and not flat):
        return pob_round(pool / res_mult)
    armour = defences.armour
    target = pool / res_mult
    if armour == 0:
        return pob_round(target / (1 - max(min(rules.player_physical_cap, flat - overwhelm), 0) / 100))
    one_minus = 1 - flat / 100 + overwhelm / 100
    a = ARMOUR_RATIO * one_minus
    b = armour * one_minus - armour - target * ARMOUR_RATIO
    c = -target * armour
    raw = (math.sqrt(max(b * b - 4 * a * c, 0)) - b) / (2 * a)
    cap = target / (1 - (rules.player_physical_cap - overwhelm) / 100)
    return pob_round(math.floor(max(min(raw, cap), target)))


def _reduce(life: float, es: float, damage: dict[str, float], mana: list | None = None,
            bypass: tuple = ()) -> tuple[float, float, float]:
    """Reduce life and energy shield by the damage: chaos first, energy shield then life.
    mana: [pool] of a build whose damage is taken from mana before life; the pool is spent in place, after energy shield.
    bypass: `MitigatedDefences.bypass`, the percent of a type that energy shield does not take."""
    overkill = 0.0
    past = dict(bypass)
    for kind in reversed(TYPES):
        rest = damage.get(kind)
        if not rest:
            continue
        mult = CHAOS_ES_MULTIPLIER if kind == "chaos" else 1
        if es > 0:
            used = min(rest * (1 - past[kind] / 100) if kind in past else rest, es / mult)
            es -= used * mult
            rest -= used
        if mana is not None and mana[0] > 0:
            used = min(rest, mana[0])
            mana[0] -= used
            rest -= used
        if life > 0:
            used = min(rest, life - 1)
            life -= used
            rest -= used
            if rest > 0:
                used = min(rest, life)
                life -= used
                rest -= used
        overkill += rest
    return life, es, overkill


def _hits_to_die(life0: float, es0: float, dmg: dict[str, float], cycles: int, counter: list[int], mana0: float = 0,
                 speedup: int = HITS_SPEEDUP, gain: tuple[float, float, float] | None = None,
                 track: dict[str, float] | None = None, bypass: tuple = ()) -> float:
    """Hits to die: repeat hits, batching 8x recursively to stay within 50 iterations.

    gain: (life, mana, energy shield) a hit gives back on average (from block), capped at the starting pools; a batch of n hits gives n times.
    track: per type, the damage that reached the pools in this call (not in the batched search): what recoup is counted on.
    """
    if sum(dmg.values()) == 0:
        return math.inf
    life, es = life0, es0
    mana = [mana0] if mana0 else None
    num = 0.0
    mult = 1.0
    ran = False
    total = 0.0
    overkill = 0.0
    while life > 0 and counter[0] < HITS_MAX_ITERATIONS:
        counter[0] += 1
        total = sum(dmg.values())
        if gain is not None and (mult > 1 or cycles > 1):
            batch_n = mult * cycles
            life = min(life + gain[0] * (batch_n - 1), batch_n * life0)
            es = min(es + gain[2] * (batch_n - 1), batch_n * es0)
            if mana is not None:
                mana[0] = min(mana[0] + gain[1] * (batch_n - 1), batch_n * mana0)
        if track is not None:
            for k, v in dmg.items():
                if v > 0:
                    track[k] = track.get(k, 0.0) + v * mult
        life, es, overkill = _reduce(life, es, {k: v * mult for k, v in dmg.items() if v > 0}, mana, bypass)
        if life > 0 and total >= HITS_MAX_DAMAGE:
            return math.inf
        if gain is not None and life > 0:
            life = min(life + gain[0], life0)
            es = min(es + gain[2], es0)
            if mana is not None:
                mana[0] = min(mana[0] + gain[1], mana0)
        mult = 1.0
        if not ran and life > 0 and counter[0] < HITS_MAX_ITERATIONS:
            batch = _hits_to_die(life0, es0, {k: v * speedup for k, v in dmg.items()}, cycles * speedup, counter, mana0, speedup, gain, None, bypass)
            mult = max((batch - 1) * speedup - 1, 1)
            if mult == math.inf:
                return math.inf
            ran = True
        num += mult
    if life == 0 and cycles == 1:
        num -= overkill / total
    if life >= 0 and sum(v * num for v in dmg.values()) >= HITS_MAX_DAMAGE:
        return math.inf
    if num != num:
        return 0.0
    return max(num, 0.0)


@dataclass(frozen=True)
class Survival:
    """`hits` is the mitigated hit count before evasion (NumberOfMitigatedDamagingHits), `total_hits` includes it
    (TotalNumberOfHits), `ehp` is TotalEHP. `time_to_death` is total_hits / hit_rate (EHPSurvivalTime), inf if never."""

    hits: float
    total_hits: float
    ehp: float
    time_to_death: float
    dies_before: bool
    # Damage per type that reached the pools while counting the hits (recoup is a share of it); empty unless `Defences.tracked`.
    recoupable: tuple[tuple[str, float], ...] = ()


def survival(defences: Defences, hit: Hit, duration: float, *, rules: Constants) -> Survival:
    """Deterministic hits-to-die against a repeating hit.

    dies_before is time_to_death < duration. Evasion enters as the chance a hit does not land.
    """
    if not isinstance(defences, Defences):
        raise TypeError("defences must be a Defences")
    if not isinstance(hit, Hit):
        raise TypeError("hit must be a Hit")
    if hit.hit_rate is None:
        raise ValueError("hit_rate is required for survival")
    if _num(duration, "duration") <= 0:
        raise ValueError("duration must be positive")
    if _opt(defences, "order", None) is not None:  # #381, opt-in: the order in which the pools pay
        return defences.order.survival(dataclasses.replace(defences, order=None), hit, duration, rules)
    incoming = taken_per_hit(defences, hit, rules=rules)
    # Block and deflection are an expected share of the damage of every hit (the hit still counts as landing).
    through = {k: v * incoming.damage_chance / 100 for k, v in incoming.taken.items()}
    block = incoming.block_chance / 100
    block_gain = _opt(defences, "block_gain", (0, 0, 0))
    gain = tuple(g * block for g in block_gain) if any(block_gain) and block else None
    tracked = _opt(defences, "tracked", False)
    track = {} if tracked else None
    hits = _hits_to_die(defences.life, defences.energy_shield, through, 1, [0],
                        defences.mana if defences.mana_share else 0,
                        HITS_SPEEDUP_TRACKED if (tracked or gain) else HITS_SPEEDUP, gain, track, _opt(defences, "bypass", ()))
    total_hits = hits / (1 - incoming.evade_chance / 100)
    ehp = total_hits * sum(v for _, v in hit.damage) if hits != math.inf else math.inf
    time_to_death = total_hits / hit.hit_rate
    return Survival(hits, total_hits, ehp, time_to_death, time_to_death < duration,
                    tuple((k, track[k]) for k in TYPES if k in track) if track else ())
