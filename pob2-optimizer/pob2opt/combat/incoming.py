"""Incoming hit mitigation and survival: the player side of mitigation.py (PoB 2e216b1, CalcDefence.lua).

Pure arithmetic on explicit inputs. Floats and PoB's rounding (floor(x + 0.5)) are used where PoB uses them.
Omitted: block, suppression, deflect, dodge, avoidance, damage taken as/more/less, flat taken, armour from other
sources, ward, aegis, guard, allies, life loss prevention, recoup, recovery, regeneration.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..catalog.client_constants import Constants

TYPES = ("physical", "lightning", "cold", "fire", "chaos")  # PoB dmgTypeList order
ELEMENTS = ("lightning", "cold", "fire", "chaos")  # the resisted types
ARMOUR_RATIO = 10  # PoB Data.lua 270, no client source found
# Physical reduction cap (Character.ot) and evade cap (GameConstants) come from the client constants, `rules`.
MAX_RESIST = 90  # Data.lua MaxResistCap
RESIST_FLOOR = -200  # Data.lua ResistFloor
HITS_SPEEDUP = 8  # Data.lua 312 ehpCalcSpeedUp
HITS_MAX_DAMAGE = 100000000  # Data.lua 314 ehpCalcMaxDamage
HITS_MAX_ITERATIONS = 50  # Data.lua 316 ehpCalcMaxIterationsToCalc
CHAOS_ES_MULTIPLIER = 2  # CalcDefence 591: ES takes double chaos damage


def pob_round(x: float) -> int:
    """Common.lua 732: floor(x + 0.5)."""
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

    `life` is PoB LifeRecoverable (LifeUnreserved, at least 1). Physical resistance does not exist here.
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
    """One enemy hit: raw damage per type, accuracy, crit and penetration, as PoB's enemy config reads them.

    `crit_bonus` is PoB enemyCritDamage (percent extra; the client's Monster.ot base_critical_hit_damage_bonus). `penetration` is elemental
    penetration, `overwhelm` is physical damage reduction overwhelm, both percent points. `hit_rate` (hits per
    second) is only needed by survival(); PoB's default enemy speed is 700 ms, i.e. 1 / 0.7.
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
class Incoming:
    """Result of one hit: `taken` per type if it lands, `expected` after the evade chance."""

    evade_chance: int
    crit_effect: float
    physical_reduction: float
    taken: dict[str, float]
    expected: float


def monster_hit_chance(evasion: int, accuracy: int) -> int:
    """CalcDefence 41: percent chance an enemy hit lands, 5 to 100."""
    raw = (1 - (0.95 * evasion) / (evasion + 4 * accuracy)) * 100 if evasion + 4 * accuracy else 100
    return max(min(pob_round(raw), 100), 5)


def evade_chance(evasion: int, accuracy: int, *, rules: Constants) -> int:
    """CalcDefence 1511-1515, 1523: 100 - hit chance, 0 to 95. PoB applies it to melee, projectile and spell alike."""
    return max(0, min(rules.evade_cap, 100 - monster_hit_chance(evasion, accuracy)))


def armour_reduction(armour: int, raw: float) -> int:
    """CalcDefence 57-69: percent of a physical hit of `raw` absorbed by `armour`, rounded, before the cap."""
    if armour == 0 and raw == 0:
        return 0
    return pob_round(armour / (armour + raw * ARMOUR_RATIO) * 100)


def _resist_multiplier(resist: int, pen: int) -> float:
    """CalcDefence 2549: penetration only lowers positive resistance, never below 0."""
    return 1 - (max(resist - pen, 0) if resist > 0 else resist) / 100


def taken_per_hit(defences: Defences, hit: Hit, *, rules: Constants, landed: bool = False) -> Incoming:
    """Damage reaching the pools from one hit (CalcDefence 2250-2256, 2509-2562, 2590).

    landed: the crit chance is not reduced by the evade chance, so `taken` is the damage of a hit that lands (the caller
    applies the evade chance once). Default False: unchanged."""
    if not isinstance(defences, Defences):
        raise TypeError("defences must be a Defences")
    if not isinstance(hit, Hit):
        raise TypeError("hit must be a Hit")
    evade = evade_chance(defences.evasion, hit.accuracy, rules=rules)
    crit = max(min(hit.crit_chance * (1 - (0 if landed else evade) / 100), 100), 0)
    crit_effect = 1 + crit / 100 * (hit.crit_bonus / 100)
    resist = dict(defences.resistances)
    pen = dict(hit.penetration)
    raw = dict(hit.damage)
    taken: dict[str, float] = {}
    physical_reduction = 0.0
    for kind in TYPES:
        damage = raw.get(kind, 0) * crit_effect * (1 - hit.reduced_pct / 100)
        if kind == "physical":
            reduct = 0
            if defences.armour > 0:
                reduct = min(rules.player_physical_cap, armour_reduction(defences.armour, damage))
            mult = 1 - max(min(rules.player_physical_cap, reduct - hit.overwhelm), 0) / 100
            physical_reduction = 100 - mult * 100
            taken[kind] = max(damage * mult, 0)
        else:
            after = max(damage * _resist_multiplier(resist.get(kind, 0), pen.get(kind, 0)), 0)
            if defences.armour_elemental and defences.armour > 0 and kind != "chaos":
                # Armour reduces the elemental hit as it reduces a physical one (the hit before resistance, with its share of the
                # armour and the physical cap); resistance then applies to what is left.
                reduct = min(rules.player_physical_cap,
                             armour_reduction(defences.armour * defences.armour_elemental / 100, damage))
                after = max(damage * (1 - reduct / 100) * _resist_multiplier(resist.get(kind, 0), pen.get(kind, 0)), 0)
            taken[kind] = after
    expected = sum(taken.values()) * (1 - evade / 100)
    return Incoming(evade, crit_effect, physical_reduction, taken, expected)


def max_hit(defences: Defences, kind: str, penetration: int = 0, overwhelm: float = 0, *, rules: Constants) -> int:
    """Largest raw hit of one type that does not kill (CalcDefence 3693-3745, 3793), no conversion.

    Pool is life plus energy shield (halved for chaos), plus mana when damage is taken from mana first. Armour makes physical a quadratic, solved as PoB does.
    """
    if not isinstance(defences, Defences):
        raise TypeError("defences must be a Defences")
    if kind not in TYPES:
        raise ValueError(f"unknown damage type: {kind}")
    if defences.armour_elemental and kind in ("lightning", "cold", "fire"):
        raise ValueError("armour that applies to elemental damage is not modeled in max_hit")
    if _int(penetration, "penetration") > 100:
        raise ValueError("penetration must be at most 100")
    if kind == "physical" and penetration:
        raise ValueError("physical has no penetration")
    _num(overwhelm, "overwhelm", 0, 100)
    pool = (defences.life + (defences.mana if defences.mana_share else 0)
            + defences.energy_shield / (CHAOS_ES_MULTIPLIER if kind == "chaos" else 1))
    resist = 0 if kind == "physical" else dict(defences.resistances).get(kind, 0)
    res_mult = _resist_multiplier(resist, 0 if kind == "physical" else penetration)
    if kind != "physical" or defences.armour == 0:
        return pob_round(pool / res_mult)
    armour = defences.armour
    one_minus = 1 + overwhelm / 100
    target = pool / res_mult
    a = ARMOUR_RATIO * one_minus
    b = armour * one_minus - armour - target * ARMOUR_RATIO
    c = -target * armour
    raw = (math.sqrt(max(b * b - 4 * a * c, 0)) - b) / (2 * a)
    cap = target / (1 - (rules.player_physical_cap - overwhelm) / 100)
    return pob_round(math.floor(max(min(raw, cap), target)))


def _reduce(life: float, es: float, damage: dict[str, float], mana: list | None = None) -> tuple[float, float, float]:
    """calcs.reducePoolsByDamage 472-700 for life and energy shield: chaos first, energy shield then life.
    mana: [pool] of a build whose damage is taken from mana before life; the pool is spent in place, after energy shield."""
    overkill = 0.0
    for kind in reversed(TYPES):
        rest = damage.get(kind)
        if not rest:
            continue
        mult = CHAOS_ES_MULTIPLIER if kind == "chaos" else 1
        if es > 0:
            used = min(rest, es / mult)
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


def _hits_to_die(life0: float, es0: float, dmg: dict[str, float], cycles: int, counter: list[int], mana0: float = 0) -> float:
    """numberOfHitsToDie, CalcDefence 2021-2190: repeat hits, batching 8x recursively to stay within 50 iterations."""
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
        life, es, overkill = _reduce(life, es, {k: v * mult for k, v in dmg.items() if v > 0}, mana)
        if life > 0 and total >= HITS_MAX_DAMAGE:
            return math.inf
        mult = 1.0
        if not ran and life > 0 and counter[0] < HITS_MAX_ITERATIONS:
            batch = _hits_to_die(life0, es0, {k: v * HITS_SPEEDUP for k, v in dmg.items()}, cycles * HITS_SPEEDUP, counter, mana0)
            mult = max((batch - 1) * HITS_SPEEDUP - 1, 1)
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


def survival(defences: Defences, hit: Hit, duration: float, *, rules: Constants) -> Survival:
    """PoB's deterministic hits-to-die against a repeating hit (CalcDefence 3222, 3359-3396, 3403).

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
    incoming = taken_per_hit(defences, hit, rules=rules)
    hits = _hits_to_die(defences.life, defences.energy_shield, incoming.taken, 1, [0],
                        defences.mana if defences.mana_share else 0)
    total_hits = hits / (1 - incoming.evade_chance / 100)
    ehp = total_hits * sum(v for _, v in hit.damage) if hits != math.inf else math.inf
    time_to_death = total_hits / hit.hit_rate
    return Survival(hits, total_hits, ehp, time_to_death, time_to_death < duration)
