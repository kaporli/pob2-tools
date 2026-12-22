"""Impale in the 1.0 rules: application by Hits, extraction by later Hits, Darkness from Impales (#314, opt-in, scoring side).

Nothing in the hit model, the timed model or the default scores changes. Values come from the client snapshot
`catalog.impale/1` (GameConstants, keyword popups, stat wording, skill stat sets); the model choices are listed here and in
docs/specs/impale.md. The client text this module follows:

* Impale is a Debuff inflicted by Hits. It stores 30% of the pre-mitigation Physical damage of the impaling Hit.
* Attack Hits against an Impaled target extract the Impale: its stored damage is added to the pre-mitigation damage of that
  Hit as unscalable damage. A Hit extracts a single Impale, the strongest first. Hits that can inflict Impale cannot extract.
* At most 20 Impales on a target (more with `number_of_additional_maximum_impale_stacks`).
* Spectral and Electrified Impales add Chaos and Lightning instead of Physical and explode for 60% and 40% of the stored
  damage within 1.5 metres of the target. Extracting from a Poisoned target erupts for 20% of the stored damage, Physical.
* Surpassing chances: 215% means twice, then a 15% chance of a third time.
* An Engulfed target grants the Impaler 1 Darkness per Impale inflicted, up to 50 times per second.

Model choices (numbered as in the spec):
1. Expected values. A stack carries a weight, the probability it exists (hit chance x impales per hit). Extraction removes weight
   from the strongest stacks first; with the same weights this is the expected stack count, not a distribution.
2. The client has no Impale chance stat. A Hit that can impale does, so the chance is the hit chance (and the crit chance for
   `inflict_impale_X_times_on_critical_hit`). A declared `chance_pct` below 100 is allowed for what the build does not hold.
3. Each stack stores the full share of its Hit (a Hit that impales five times stores five stacks of that value). Several
   `times` sources add.
4. Stored value = 30% x pre-mitigation Physical of the landed Hit x (1 + sum of increased) x product of (1 + more). The Hit's
   crit multiplier applies (pre-mitigation damage includes its modifiers), averaged over the landed hit's crit chance.
5. Extracted damage is not scaled by the extractor's modifiers or crit multiplier (unscalable). It is added to the Hit before
   mitigation: Physical goes through armour together with the Hit's own Physical (the marginal reduction), other types through
   resistance.
6. At the cap the weakest stack is dropped, new or stored. The client does not say.
7. Duration: the client has no base. `impale_lasts_X_ms_instead` is applied when a source has it; otherwise the scenario declares it.
   A stack expires that long after it is inflicted; None means until extracted.
8. Hits are regular (hit k of a source lands at k / rate); sources are processed in the order given at the same time.
9. `impale_magnitude_+%_per_impale_extracted_last_8_seconds_up_to_40%` (#388; executable function 0x27b9980, build 27491293) adds
   min(n x value, 40) to the increased magnitude, n the Impales extracted in the past 8 seconds. The term is the expectation of that
   minimum over the distribution of n: the numbers each Hit of those 8 seconds extracted, taken as independent, are convolved.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from fractions import Fraction

from .mitigation import for_hit, mitigate

SCHEMA = "combat.impale/1"
MAX_EVENTS = 200_000
US = 1_000_000
KINDS = {"physical": "physical", "spectral": "chaos", "electrified": "lightning"}

COUNT = "inflict_impale_X_times_on_hit"
COUNT_WEAPON = "local_hits_with_this_weapon_inflict_X_impales"
COUNT_CRIT = "inflict_impale_X_times_on_critical_hit"
COUNT_PLUS = "local_impaling_hits_impales_inflicted_+"
INC = "impale_magnitude_+%"
INC_NON_IMPALED = "impale_magnitude_+%_for_impales_inflicted_on_non_impaled_enemies"
INC_TWO_HANDED = "impale_inflicted_by_two_handed_weapons_magnitude_+%"
INC_TWO_HANDED_FRESH = "impale_magnitude_+%_for_impales_inflicted_by_two_handed_weapons_on_non_impaled_enemies"
INC_SPELL = "spell_impale_magnitude_+%"
INC_EXTRACTED = "impale_magnitude_+%_per_impale_extracted_last_8_seconds_up_to_40%"
EXTRACTED_CAP_PCT, EXTRACTED_WINDOW_S = 40, 8  # the function's constant and the window of its count
INC_PINNED = "pinned_enemies_have_impale_magnitude_on_self_+%"
MORE = ("active_skill_impale_magnitude_+%_final",)
STACKS = "number_of_additional_maximum_impale_stacks"
EXTRA_EXTRACT = ("extract_up_to_X_additional_impale_stacks_on_hit", "local_extract_up_to_X_additional_impale_stacks_on_hit")
SURPASSING = "surpassing_chance_%_to_extract_up_to_an_additional_impale_stack"
EXTRACT_ALL = "chance_to_extract_all_impale_stacks_instead_%"
FLAGS = {"cannot_impale", "cannot_extract_impale", "critical_hits_cannot_extract_impale", "spells_can_extract_impale",
         "virtual_skill_can_extract_impale", "impales_are_spectral", "impales_are_electrified", "local_impales_are_electrified",
         "cold_damage_can_impale", "base_cold_damage_can_impale"}
DURATION = "impale_lasts_X_ms_instead"
# Stats the model derives or does not need: the weapon-slot and "virtual" forms are totals of the stats above, the rest is art.
DERIVED = {"main_hand_hits_with_this_weapon_inflict_X_impales", "off_hand_hits_with_this_weapon_inflict_X_impales",
           "virtual_inflict_impale_X_times_on_hit", "virtual_inflict_impale_X_times_on_main_hand_hit",
           "virtual_inflict_impale_X_times_on_off_hand_hit", "virtual_inflict_impale_X_times_on_critical_hit",
           "virtual_impale_magnitude_+%", "virtual_impale_magnitude_+%_final", "combined_main_hand_impale_magnitude_+%",
           "combined_off_hand_impale_magnitude_+%", "main_hand_extract_up_to_X_additional_impale_stacks_on_hit",
           "off_hand_extract_up_to_X_additional_impale_stacks_on_hit", "main_hand_impales_are_electrified",
           "off_hand_impales_are_electrified", "impale_art_variation", "virtual_impale_art_variation",
           "impale_visuals_are_ice", "mtx_sanguine_bone_impale", "track_have_impaled_recently",
           "track_extracted_impale_past_8_seconds", "current_impaled_stacks", "impaled_debuff_unmodified_phys_damage_to_deal",
           "has_extracted_impale_past_8_seconds", "number_of_impales_extracted_in_past_8_seconds"}


def _frac(value):
    return Fraction(1 if value is None else value)


@dataclass(frozen=True)
class Rules:
    stored: Fraction
    max_stacks: int
    poison: Fraction
    spectral: Fraction
    electrified: Fraction
    radius_m: Fraction
    darkness_per_impale: int
    darkness_cap_per_s: Fraction  # GameConstants value is in hundredths per second (the snapshot checks it against the popup)
    electrocute_buildup_more_pct: Fraction = Fraction(0)  # ElectrifiedImpaleAOEMoreElectrocutionBuildup: captured, not modelled


def rules(snapshot):
    c = {k: Fraction(v["value"], v["divisor"]) for k, v in snapshot["constants"].items()}
    return Rules(c["ImpalePercentage"], int(c["ImpaleMaximumStacks"]), c["PoisonImpaleAoEDamagePercentage"],
                 c["SpectralImpaleAoEDamagePercentage"], c["ElectrifiedImpaleAoEDamagePercentage"], c["BaseImpaleAOERadius"] / 10,
                 int(c["DarknessPerInflictedImpaleOnEngulfedInDarknessEnemies"]),
                 c["MaximumDarknessPerSecondFromImpale"] / 100, c["ElectrifiedImpaleAOEMoreElectrocutionBuildup"])


@dataclass(frozen=True)
class Stats:
    """What a source's stat rows give. Percent values are Fractions in percent (50 = 50%)."""
    on_hit: int = 0
    on_crit: int = 0
    inc_pct: Fraction = Fraction(0)
    inc_fresh_pct: Fraction = Fraction(0)  # applies in proportion to the chance the target holds no Impale
    more_pct: tuple = ()
    extra_stacks: int = 0
    extra_extract: int = 0
    surpassing_pct: Fraction = Fraction(0)
    extract_all_pct: Fraction = Fraction(0)
    flags: frozenset = frozenset()
    duration_ms: int | None = None
    unmodelled: tuple = ()
    inc_per_extracted_pct: Fraction = Fraction(0)

    @property
    def can_impale(self):
        return "cannot_impale" not in self.flags and (self.on_hit > 0 or self.on_crit > 0)

    @property
    def kind(self):
        if "impales_are_electrified" in self.flags or "local_impales_are_electrified" in self.flags:
            return "electrified"
        return "spectral" if "impales_are_spectral" in self.flags else "physical"

    @property
    def cold_as_physical(self):
        return bool(self.flags & {"cold_damage_can_impale", "base_cold_damage_can_impale"})


def read_stats(rows, *, spell=False, two_handed=False, pinned=False):
    """Stats of [(source, stat id, value)] rows. Contexts: spell, two_handed and pinned switch the conditional magnitude stats."""
    t = {}
    flags, more, unmodelled = set(), [], set()
    for _, stat, value in rows:
        if stat in FLAGS:
            if value is None or value:
                flags.add(stat)
        elif stat in MORE:
            more.append(_frac(value))
        elif stat in DERIVED or "impale" not in stat.lower():
            continue
        elif stat in (COUNT, COUNT_WEAPON, COUNT_CRIT, COUNT_PLUS, INC, INC_NON_IMPALED, INC_TWO_HANDED, INC_TWO_HANDED_FRESH,
                      INC_SPELL, INC_PINNED, INC_EXTRACTED, STACKS, SURPASSING, EXTRACT_ALL, DURATION) or stat in EXTRA_EXTRACT:
            t[stat] = t.get(stat, 0) + _frac(value)
        else:
            unmodelled.add(stat)
    on_hit = int(t.get(COUNT, 0) + t.get(COUNT_WEAPON, 0))
    plus = int(t.get(COUNT_PLUS, 0)) if on_hit else 0
    inc = t.get(INC, 0) + (t.get(INC_SPELL, 0) if spell else 0) + (t.get(INC_TWO_HANDED, 0) if two_handed else 0) \
        + (t.get(INC_PINNED, 0) if pinned else 0)
    fresh = t.get(INC_NON_IMPALED, 0) + (t.get(INC_TWO_HANDED_FRESH, 0) if two_handed else 0)
    return Stats(on_hit + plus, int(t.get(COUNT_CRIT, 0)), Fraction(inc), Fraction(fresh), tuple(more),
                 int(t.get(STACKS, 0)), int(sum(t.get(s, 0) for s in EXTRA_EXTRACT)), Fraction(t.get(SURPASSING, 0)),
                 min(Fraction(100), Fraction(t.get(EXTRACT_ALL, 0))), frozenset(flags),
                 int(t[DURATION]) if DURATION in t else None, tuple(sorted(unmodelled)), Fraction(t.get(INC_EXTRACTED, 0)))


@dataclass(frozen=True)
class Source:
    """A stream of Hits. rate: Hits per second (swings). physical: average pre-mitigation Physical of one landed Hit before
    its crit multiplier. hit_pct: hit chance. crit_pct: chance that a landed Hit is critical. chance_pct: declared Impale chance."""
    name: str
    rate: Fraction
    hit_pct: Fraction
    physical: Fraction
    stats: Stats = Stats()
    crit_pct: Fraction = Fraction(0)
    crit_multiplier: Fraction = Fraction(1)
    attack: bool = True
    spell: bool = False
    chance_pct: Fraction = Fraction(100)
    hit_physical: Fraction | None = None  # the Hit's own Physical for armour (defaults to `physical`)

    def __post_init__(self):
        for n in ("rate", "hit_pct", "physical", "crit_pct", "crit_multiplier", "chance_pct"):
            v = getattr(self, n)
            if type(v) not in (int, Fraction) or v < 0:
                raise ValueError(f"{n} must be a nonnegative int or Fraction")
        if not self.name or self.hit_pct > 100 or self.crit_pct > 100 or self.chance_pct > 100:
            raise ValueError("invalid source")

    @property
    def lands(self):
        return Fraction(self.hit_pct) / 100

    @property
    def crit(self):
        return Fraction(self.crit_pct) / 100

    @property
    def extracts(self):
        s = self.stats
        if "cannot_extract_impale" in s.flags or s.can_impale or self.rate == 0:
            return False
        return self.attack or (self.spell and "spells_can_extract_impale" in s.flags) \
            or "virtual_skill_can_extract_impale" in s.flags

    def impales_per_swing(self):
        """Expected Impales per swing: hit chance x chance x (times on Hit + crit chance x times on Critical Hit)."""
        s = self.stats
        if "cannot_impale" in s.flags:
            return Fraction(0)
        return self.lands * Fraction(self.chance_pct) / 100 * (s.on_hit + self.crit * s.on_crit)

    def extract_count(self):
        """Impales a landing extracting Hit takes: 1, the additional ones, and the surpassing chance as its expected value."""
        s = self.stats
        return 1 + s.extra_extract + s.surpassing_pct / 100


def convolve(dists, cap):
    """P(sum = k), k in 0..cap, of independent counts given as [P(0), P(1), ...]; the last entry holds cap or more."""
    out = [1] + [0] * cap
    for d in dists:
        new = [0] * (cap + 1)
        for k, a in enumerate(out):
            if a:
                for j, b in enumerate(d):
                    if b:
                        new[min(cap, k + j)] += a * b
        out = new
    return out


def extracted_term(per, extracted):
    """E[min(n x per, 40)] in percent. extracted: a number n, or the per-Hit distributions of the Impales extracted in the window."""
    top = Fraction(EXTRACTED_CAP_PCT)
    if not per:
        return Fraction(0)
    if not isinstance(extracted, (list, tuple)):
        return min(per * extracted, top)
    cap = math.ceil(top / per)
    return sum((Fraction(p) * min(per * k, top) for k, p in enumerate(convolve(extracted, cap)) if p), Fraction(0))


def magnitude(rules, source, none_held=Fraction(1), extracted=Fraction(0)):
    """Stored damage of one Impale: stored share x Physical of the landed Hit (crit-averaged) x (1 + increased) x more.
    none_held: probability the target holds no Impale, the share of the "non-impaled enemies" increase that applies.
    extracted: Impales extracted in the past 8 seconds, as in `extracted_term`."""
    s = source.stats
    hit = source.physical * (1 + source.crit * (source.crit_multiplier - 1))
    fresh = s.inc_fresh_pct * none_held
    per = extracted_term(s.inc_per_extracted_pct, extracted)
    out = rules.stored * hit * (1 + (s.inc_pct + fresh + per) / 100)
    for m in s.more_pct:
        out *= 1 + m / 100
    return out


@dataclass
class Stack:
    value: Fraction
    weight: Fraction
    kind: str
    expires_us: int | None


def components(stacks):
    """[(stack, probability)] of every possible Impale, strongest first: a stack of weight w is floor(w) certain Impales and one
    that exists with the fractional part. Impales are treated as independent (the bias is in the spec)."""
    out = []
    for x in sorted(stacks, key=lambda s: s.value, reverse=True):
        whole = x.weight.numerator // x.weight.denominator
        out += [(x, Fraction(1))] * whole
        if x.weight - whole:
            out.append((x, x.weight - whole))
    return out


def none_held(stacks):
    """Probability that the target holds no Impale: the product of (1 - p) over the possible Impales."""
    out = Fraction(1)
    for _, p in components(stacks):
        out *= 1 - p
    return out


def apply_hit(stacks, source, rules, t_us, duration_s, cap=None, extracted=Fraction(0)):
    """Add the Impales of one swing of `source` at t_us. Returns the expected number inflicted (before the cap).
    cap: the target's maximum (default: the base maximum plus this source's extra stacks). extracted: as in `magnitude`."""
    n = source.impales_per_swing()
    if not n:
        return Fraction(0)
    if source.stats.duration_ms is not None:
        duration_s = Fraction(source.stats.duration_ms, 1000)
    expires = None if duration_s is None else t_us + int(round(Fraction(duration_s) * US))
    stacks.append(Stack(magnitude(rules, source, none_held(stacks), extracted), n, source.stats.kind, expires))
    cap = rules.max_stacks + source.stats.extra_stacks if cap is None else cap
    over = sum((x.weight for x in stacks), Fraction(0)) - cap
    if over > 0:
        for x in sorted(stacks, key=lambda s: s.value):
            cut = min(x.weight, over)
            x.weight -= cut
            over -= cut
            if over <= 0:
                break
        stacks[:] = [x for x in stacks if x.weight > 0]
    return n


@dataclass(frozen=True)
class Extraction:
    removed: Fraction  # expected Impales removed by one swing
    stored: dict  # pre-mitigation damage by type added to the Hit, per swing (hit chance included)
    explosion: dict  # explosion and eruption damage by type, per swing (hit chance included)
    counts: tuple = ()  # P(the swing extracts k Impales), k = 0, 1, ... (floats unless certain); only when asked for


def extract_counts(comps, land, p_all, base, frac):
    """P(a swing extracts k Impales): it lands and extracts with `land`; it takes all present with `p_all`, else at most `base` or, with
    chance `frac`, base + 1 of them."""
    present = convolve([(1 - p, p) if p in (0, 1) else (float(1 - p), float(p)) for _, p in comps], len(comps))
    plain = lambda x: x if x in (0, 1) else float(x)  # noqa: E731
    land, p_all, frac = plain(land), plain(p_all), plain(frac)
    out = [0] * (len(present))
    for n, p in enumerate(present):
        out[n] += land * p_all * p
        out[min(n, base)] += land * (1 - p_all) * (1 - frac) * p
        out[min(n, base + 1)] += land * (1 - p_all) * frac * p
    out[0] += 1 - land
    return tuple(out)


def extract_hit(stacks, source, rules, poisoned=False, counted=False):
    """One swing of an extracting `source` against `stacks`: removes Impales, strongest first, and updates the weights.
    The number taken is min(N, budget) with N the number of Impales present (Poisson binomial over the possible Impales), so
    partial stacks give E[min(N, budget)], not min(E[N], budget). The surpassing chance makes the budget one larger with its
    fractional probability. counted: also give the distribution of the number extracted."""
    h = source.lands
    if not source.extracts or not stacks or h == 0:
        return Extraction(Fraction(0), {}, {})
    land = h * ((1 - source.crit) if "critical_hits_cannot_extract_impale" in source.stats.flags else 1)
    p = source.stats.extract_all_pct / 100
    s = source.stats
    whole, frac = divmod(s.surpassing_pct, 100)
    base = 1 + s.extra_extract + int(whole)
    frac = frac / 100
    dist = [Fraction(1)] + [Fraction(0)] * base  # P(k of the stronger Impales present), k = 0..base
    share = {"physical": Fraction(0), "spectral": rules.spectral, "electrified": rules.electrified}
    stored, boom, removed = {}, {}, Fraction(0)
    left = {}
    comps = components(stacks)
    counts = extract_counts(comps, land, p, base, frac) if counted else ()
    for x, prob in comps:
        q = (1 - frac) * sum(dist[:base]) + frac * sum(dist)
        gone = prob * land * (p + (1 - p) * q)
        removed += gone
        damage = x.value * gone
        out = KINDS[x.kind]
        stored[out] = stored.get(out, Fraction(0)) + damage
        if share[x.kind]:
            boom[out] = boom.get(out, Fraction(0)) + damage * share[x.kind]
        if poisoned:
            boom["physical"] = boom.get("physical", Fraction(0)) + damage * rules.poison
        left[id(x)] = left.get(id(x), Fraction(0)) + prob - gone
        dist = [dist[k] * (1 - prob) + (dist[k - 1] * prob if k else 0) for k in range(base + 1)]
    for x in stacks:
        x.weight = left[id(x)]
    stacks[:] = [x for x in stacks if x.weight > 0]
    return Extraction(removed, stored, boom, counts)


def mitigated(extraction, source, enemy, constants):
    """(extracted damage after mitigation, explosion damage after mitigation), both per swing. enemy None: pre-mitigation."""
    if enemy is None:
        return sum(extraction.stored.values(), Fraction(0)), sum(extraction.explosion.values(), Fraction(0))
    h = source.lands
    hit_phys = source.physical if source.hit_physical is None else source.hit_physical
    e = for_hit(enemy, False)
    got = Fraction(0)
    if h:
        for kind, amount in extraction.stored.items():
            per_hit = amount / h
            if kind == "physical":
                got += h * (mitigate({"physical": hit_phys + per_hit}, e, constants)["physical"]
                            - mitigate({"physical": hit_phys}, e, constants)["physical"])
            else:
                got += h * mitigate({kind: per_hit}, e, constants)[kind]
    boom = Fraction(0)
    for kind, amount in extraction.explosion.items():
        boom += mitigate({kind: amount}, e, constants)[kind] if h else Fraction(0)
    return got, boom


@dataclass(frozen=True)
class Scenario:
    """Inputs the client does not give. duration_s: Impale duration (None: until extracted). window_s: length simulated.
    others: enemies within the explosion radius of the target. target_poisoned: Poison eruption on extraction.
    engulfed: the target is Engulfed in Darkness (Darkness per Impale inflicted)."""
    window_s: int = 60
    duration_s: float | None = None
    others: int = 0
    target_poisoned: bool = False
    engulfed: bool = False
    sources: tuple = ()

    def __post_init__(self):
        if type(self.window_s) is not int or self.window_s <= 0:
            raise ValueError("window_s must be a positive whole number of seconds")
        if self.duration_s is not None and (isinstance(self.duration_s, bool) or not self.duration_s > 0):
            raise ValueError("duration_s must be positive or None")
        if type(self.others) is not int or self.others < 0:
            raise ValueError("others must be a nonnegative integer")
        if not all(isinstance(s, Source) for s in self.sources):
            raise ValueError("sources must be Source objects")


@dataclass(frozen=True)
class Result:
    window_s: int
    inflicted: Fraction
    extracted_stored: dict
    explosion: dict
    extra_damage: Fraction  # extraction + explosion on the target, after mitigation, whole window
    extra_dps: Fraction
    steady_dps: Fraction  # last half of the window
    others_dps: Fraction  # per other enemy in the radius
    stacks_mean: Fraction
    stacks_max: Fraction
    removed: Fraction
    per_source: dict
    darkness_bins: tuple
    unmodelled: tuple

    def as_dict(self):
        def plain(x):
            if isinstance(x, Fraction):
                return str(x)
            if isinstance(x, dict):
                return {k: plain(v) for k, v in sorted(x.items())}
            if isinstance(x, (tuple, list)):
                return [plain(i) for i in x]
            return x
        return {"schema": SCHEMA, **{k: plain(getattr(self, k)) for k in self.__dataclass_fields__}}


def simulate(sources, rules, scenario, enemy=None, constants=None):
    """Replay the Hits of `sources` over the window against one target. enemy and constants (client Constants) mitigate the
    extracted and explosion damage; without an enemy the values are pre-mitigation."""
    sources = tuple(sources) + tuple(scenario.sources)
    if enemy is not None and constants is None:
        raise ValueError("mitigation needs the client constants")
    events = []
    horizon = scenario.window_s * US
    for i, s in enumerate(sources):
        if s.rate == 0:
            continue
        k, step = 0, Fraction(US) / s.rate
        while True:
            t = int(k * step)
            if t >= horizon:
                break
            events.append((t, i))
            k += 1
            if len(events) > MAX_EVENTS:
                raise ValueError(f"more than {MAX_EVENTS} hits in the window")
    events.sort()
    stacks, inflicted, removed = [], Fraction(0), Fraction(0)
    # The target's maximum is the largest over the sources that apply Impale, not the one that applied last.
    cap = rules.max_stacks + max([s.stats.extra_stacks for s in sources if s.stats.can_impale], default=0)
    stored, boom = {}, {}
    total = steady = others = Fraction(0)
    held_sum, held_max, per_source = Fraction(0), Fraction(0), {}
    bins = {}
    recent = []  # (time, distribution of the Impales extracted) within the window of `INC_EXTRACTED`
    counted = any(s.stats.inc_per_extracted_pct for s in sources)
    for t, i in events:
        s = sources[i]
        stacks[:] = [x for x in stacks if x.expires_us is None or x.expires_us > t]
        ex = extract_hit(stacks, s, rules, scenario.target_poisoned, counted)
        if ex.removed:
            got, bang = mitigated(ex, s, enemy, constants)
            total += got + bang
            if t >= horizon // 2:
                steady += got + bang
            others += bang
            removed += ex.removed
            if counted:
                recent.append((t, ex.counts))
            for k, v in ex.stored.items():
                stored[k] = stored.get(k, Fraction(0)) + v
            for k, v in ex.explosion.items():
                boom[k] = boom.get(k, Fraction(0)) + v
            row = per_source.setdefault(s.name, {"extracted": Fraction(0), "inflicted": Fraction(0), "after_mitigation": Fraction(0)})
            row["extracted"] += ex.removed
            row["after_mitigation"] += got + bang
        recent = [x for x in recent if x[0] > t - EXTRACTED_WINDOW_S * US]
        n = apply_hit(stacks, s, rules, t, scenario.duration_s, cap, [x[1] for x in recent])
        if n:
            inflicted += n
            per_source.setdefault(s.name, {"extracted": Fraction(0), "inflicted": Fraction(0), "after_mitigation": Fraction(0)})["inflicted"] += n
            bins[t // US] = bins.get(t // US, Fraction(0)) + n
        w = sum((x.weight for x in stacks), Fraction(0))
        held_sum += w
        held_max = max(held_max, w)
    window = Fraction(scenario.window_s)
    unmodelled = {u for s in sources for u in s.stats.unmodelled}
    if "lightning" in stored and any(s.stats.kind == "electrified" for s in sources):
        unmodelled.add(f"electrocute build-up of the explosion (+{rules.electrocute_buildup_more_pct}% more, captured)")
    unmodelled = tuple(sorted(unmodelled))
    return Result(scenario.window_s, inflicted, stored, boom, total, total / window, steady / (window / 2),
                  others / window if scenario.others else Fraction(0), held_sum / len(events) if events else Fraction(0), held_max,
                  removed, per_source, darkness_bins(bins, scenario, rules) if scenario.engulfed else (), unmodelled)


def darkness_bins(bins, scenario, rules):
    """Impales inflicted on an Engulfed target per second, whole numbers (cumulative rounding), at most the GameConstants cap
    per second. Darkness is `rules.darkness_per_impale` per Impale."""
    out, cum, given = [], Fraction(0), 0
    for sec in range(scenario.window_s):
        cum += bins.get(sec, Fraction(0))
        whole = int(cum + Fraction(1, 2))
        n = whole - given
        given = whole
        out.append(int(min(Fraction(n), rules.darkness_cap_per_s)))
    return tuple(out)


def darkness_gained(result, rules):
    """Darkness the Impaler gains over the window from the counted Impales."""
    return sum(result.darkness_bins) * rules.darkness_per_impale


def eclipse_cap(rules):
    """The Darkness-per-second cap as a whole number for `combat.eclipse.EclipseParams.impale_cap_per_s`."""
    if rules.darkness_cap_per_s.denominator != 1:
        raise ValueError("the client cap per second is not a whole number")
    return int(rules.darkness_cap_per_s)


def eclipse_events(result):
    """combat.eclipse trace events (kind engulfed_impales, one per second with Impales) for the Darkness model."""
    from .eclipse import IMPALE, TraceEvent
    return tuple(TraceEvent(sec * US, IMPALE, n) for sec, n in enumerate(result.darkness_bins) if n)
