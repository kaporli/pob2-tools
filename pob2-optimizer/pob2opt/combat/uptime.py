"""Condition uptime from the build's own sources (#309, opt-in, scoring side only).

A condition of a modifier row ("per Frenzy Charge", "while at maximum Power Charges", "if you've dealt a Critical Hit
Recently", "while on Full Life") is a yes or no input of the hit model. This module gives each one an uptime from what the
build has, and mixes the scores of the states by their probability. Nothing in the hit model changes.

Model choices (also in docs/specs/condition-uptime.md):
1. The score under uptime is the time average of the score over the states of the conditions (the expected value), not a
   modifier value times the uptime: a state is scored by the unchanged scorer with that state's conditions and counts.
2. Distinct conditions are independent, except the charge conditions of one type, which are all functions of one charge count.
3. Charges: gains are a Poisson stream (charges per second = events per second x chance x charges per gain). Two expiry
   readings, declared in the scenario: "independent" (each charge lasts the duration alone: count ~ Poisson(rate x duration),
   capped at the maximum, a floor at the cap because a gain at the cap refreshes the oldest; with an additional-charge chance
   the arrivals are treated as Poisson, which ignores their overdispersion) or "shared" (a gain refreshes the
   duration of all: count is geometric, P(k) = q^k (1 - q) below the cap, q = 1 - exp(-events x duration)). The client does
   not state it.
4. "Recently" is the client's four seconds (glossary text); "in the past N seconds" is N. Hits and crits of the skill are
   independent trials at the use rate (n = trials in the window, a regular replay, not a Poisson stream): P(at least once) =
   1 - (1 - p)^n, p the chance per trial (hit chance, or hit chance x crit chance). Kills and declared events have no trial
   structure and are Poisson: 1 - exp(-r x window). Several streams multiply their misses. "haven't" is the complement.
5. A condition with no source (no generator, no declared event, nothing in the scenario) has uptime 0. A declared value
   is used as stated and labelled "declared".
"""
from __future__ import annotations

import itertools
import math
import re
from dataclasses import dataclass, field

TYPES = ("power", "frenzy", "endurance")
MAX_STATES = 512
EXPIRY = ("independent", "shared")
SCHEMA = "combat.uptime/1"


@dataclass(frozen=True)
class Scenario:
    """The inputs the build's own data does not give. Each is declared and labelled as declared in the report.

    duration_s: the base charge duration in seconds; None reads the client's (15 s, a `catalog.charge_sources/2` snapshot). kill_rate: kills per second.
    events: declared events per second by name ("hit_taken", "block", "stun", "consume_power", ...).
    sources: extra generators ((charge type, trigger, chance percent, label), ...), e.g. from a support or a skill.
    declared: {condition wording: (uptime 0..1, label)}, replacing the computed uptime of that condition.
    charges: {charge type: count}, a fixed count replacing the generated one. hits_per_use: hits a use lands.
    enemy_hits: use the enemy profile's hit rate as the rate of "hit_taken" events and for the full life uptime."""

    duration_s: float = None
    kill_rate: float = 0.0
    events: dict = field(default_factory=dict)
    sources: tuple = ()
    declared: dict = field(default_factory=dict)
    charges: dict = field(default_factory=dict)
    expiry: str = "independent"
    hits_per_use: int = 1
    enemy_hits: bool = True

    def __post_init__(self):
        if self.duration_s is not None and (isinstance(self.duration_s, bool) or not isinstance(self.duration_s, (int, float))
                                            or not self.duration_s > 0):
            raise ValueError("duration_s must be a positive number of seconds")
        if self.expiry not in EXPIRY:
            raise ValueError(f"expiry must be one of {EXPIRY}")
        for name, v in (("kill_rate", self.kill_rate), *self.events.items()):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                raise ValueError(f"{name}: a rate is a nonnegative number per second")
        for w, entry in self.declared.items():
            u = entry[0] if isinstance(entry, tuple) and len(entry) == 2 and isinstance(entry[1], str) else None
            if isinstance(u, bool) or not isinstance(u, (int, float)) or not 0 <= u <= 1:
                raise ValueError(f"declared {w!r}: expected (uptime in 0..1, label)")
        for t, k in self.charges.items():
            if t not in TYPES or type(k) is not int or k < 0:
                raise ValueError("charges: {power|frenzy|endurance: nonnegative int}")
        for s in self.sources:
            if len(s) != 4 or s[0] not in TYPES or not isinstance(s[3], str) or not 0 <= s[2] <= 100:
                raise ValueError("sources: (charge type, trigger, chance percent, label)")
        if type(self.hits_per_use) is not int or self.hits_per_use < 0:
            raise ValueError("hits_per_use must be a nonnegative int")


def sig(x, digits=12):
    return float(f"{x:.{digits}g}")


def poisson_pmf(mean, k):
    if mean <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-mean + k * math.log(mean) - math.lgamma(k + 1))


def distribution(events_per_s, charges_per_event, duration, maximum, expiry):
    """P(count = k) for k in 0..maximum under the model choice `expiry`."""
    if maximum <= 0:
        return [1.0]
    if events_per_s <= 0 or charges_per_event <= 0:
        return [1.0] + [0.0] * maximum
    if expiry == "independent":
        mean = events_per_s * charges_per_event * duration
        p = [poisson_pmf(mean, k) for k in range(maximum)]
        return p + [max(0.0, 1.0 - sum(p))]
    q = -math.expm1(-events_per_s * duration)
    p = [q ** k * (1 - q) for k in range(maximum)]
    return p + [q ** maximum]


def window_uptime(rate, seconds):
    """P(at least one event of a Poisson stream of `rate` per second in the last `seconds`)."""
    return -math.expm1(-rate * seconds) if rate > 0 else 0.0


NONE = (0.0, "no source", None, None)


def log_miss(rate, scale=1.0):
    """ln P(no event in one second) of a stream `(events per s, basis, trials per s, p)`, its chance scaled by `scale`.
    A stream with trials is regular with independent trials; one without is Poisson."""
    events, _, trials, p = rate
    if trials is None:
        return -events * scale
    q = p * scale
    if trials <= 0 or q <= 0:
        return 0.0
    return float("-inf") if q >= 1 else trials * math.log1p(-q)


def trial_uptime(logmiss, seconds):
    """P(at least one event in `seconds`) from `log_miss` values summed over the streams."""
    return -math.expm1(logmiss * seconds) if logmiss < 0 else 0.0


# Wordings of conditions the model reads. Matching is on the game's condition string, case-insensitive.
_TYPE = r"(power|frenzy|endurance)"
COUNT = re.compile(r"^per " + _TYPE + r" charges?$", re.I)
AT_MAX = re.compile(r"\bat (?:maximum|max) " + _TYPE + r" charges?\b|\bhave maximum " + _TYPE + r" charges?\b", re.I)
HAVE = re.compile(r"\b(?:while|if|when) you have (?:at least )?(?:an?|one|\d+) " + _TYPE + r" charges?\b", re.I)
HERALD = re.compile(r"\bwhile affected by (?:a |an )?herald\b", re.I)
FULL_LIFE = re.compile(r"\bwhile on full life\b|\bwhile at full life\b", re.I)
RECENT = re.compile(r"\bif you(?:'ve not| have not| haven't|'ve| have)\s+(.+?)\s+(recently|in the past (\w+|\d+) seconds?)$",
                    re.I)
_NUM = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "eight": 8, "ten": 10}
# event phrase -> event name. gain and consume carry the charge type.
EVENTS = ((re.compile(r"^dealt a critical (?:hit|strike)$", re.I), "crit"),
          (re.compile(r"^(?:hit an enemy|dealt a hit|hit)$", re.I), "hit"),
          (re.compile(r"^killed(?: an enemy)?$", re.I), "kill"),
          (re.compile(r"^been hit$|^taken a hit$|^taken damage$", re.I), "hit_taken"),
          (re.compile(r"^blocked$", re.I), "block"),
          (re.compile(r"^used a skill$", re.I), "use"),
          (re.compile(r"^consumed an? " + _TYPE + r" charge$", re.I), "consume"),
          (re.compile(r"^gained an? " + _TYPE + r" charge$", re.I), "gain"))


def classify(wording, recently_s):
    """A tuple describing the condition, or None when the model does not read it.

    ("count", type), ("max", type), ("have", type), ("herald",), ("full_life",),
    ("recent", event, type or None, window seconds, negated)."""
    m = COUNT.match(wording)
    if m:
        return ("count", m.group(1).lower())
    m = AT_MAX.search(wording)
    if m:
        return ("max", (m.group(1) or m.group(2)).lower())
    m = HAVE.search(wording)
    if m:
        return ("have", m.group(1).lower())
    if HERALD.search(wording):
        return ("herald",)
    if FULL_LIFE.search(wording):
        return ("full_life",)
    m = RECENT.search(wording)
    if m:
        negated = bool(re.search(r"haven't|have not|'ve not", wording, re.I))
        window = recently_s
        if m.group(2).lower() != "recently":
            token = m.group(3).lower()
            window = int(token) if token.isdigit() else _NUM.get(token)
            if window is None:
                return None
        phrase = m.group(1).strip()
        for pattern, event in EVENTS:
            hit = pattern.match(phrase)
            if hit:
                charge = hit.group(1).lower() if hit.groups() else None
                return ("recent", event, charge, window, negated)
    return None


@dataclass
class ChargeState:
    charge: str
    maximum: int
    duration_s: float
    events: list  # (source, stat or label, trigger, chance percent, events per second, rate basis)
    more_pct: int
    charges_per_s: float
    dist: list
    basis: str  # "sources", "declared" or "no source"
    maximum_parts: list
    duration_parts: list
    log_miss: float = 0.0  # ln P(no gain event in one second), from the trial and Poisson streams of the generators

    @property
    def average(self):
        return sum(k * p for k, p in enumerate(self.dist))

    @property
    def at_max(self):
        return self.dist[-1] if self.maximum > 0 else 0.0

    @property
    def at_least_one(self):
        return 1.0 - self.dist[0]

    def as_dict(self):
        return {"charge": self.charge, "maximum": self.maximum, "maximum_parts": self.maximum_parts,
                "duration_s": sig(self.duration_s), "duration_parts": self.duration_parts, "basis": self.basis,
                "generators": [{"source": s, "stat": st, "trigger": tr, "chance_pct": c, "events_per_s": sig(r),
                                "rate_basis": b} for s, st, tr, c, r, b in self.events],
                "additional_charge_chance_pct": self.more_pct, "charges_per_s": sig(self.charges_per_s),
                "distribution": [sig(p) for p in self.dist], "average": sig(self.average),
                "at_least_one": sig(self.at_least_one), "at_maximum": sig(self.at_max)}


def trigger_rates(score_rate, hit_pct, crit_pct, melee, scenario, enemy_hit_rate):
    """{trigger: (events per second, basis, trials per second, chance per trial)}: what each trigger occurs at, from the replay or
    declared. Hits and crits are trials (one per hit of a use); the others are Poisson (trials None)."""
    trials = score_rate * scenario.hits_per_use
    hit_p = hit_pct / 100
    crit_p = hit_p * crit_pct / 100
    rates = {"hit": (trials * hit_p, "use rate x hits per use x hit chance, timed replay", trials, hit_p),
             "crit": (trials * crit_p, "hit rate x crit chance", trials, crit_p),
             "melee_crit": ((trials * crit_p, "hit rate x crit chance, Melee skill only", trials, crit_p) if melee
                            else (0.0, "no source: not a Melee skill", None, None)),
             "kill": ((float(scenario.kill_rate), "declared kill rate", None, None) if scenario.kill_rate else NONE),
             "use": (score_rate, "use rate, timed replay", score_rate, 1.0)}
    for name in ("hit_taken", "block", "stun"):
        if name in scenario.events:
            rates[name] = (float(scenario.events[name]), "declared", None, None)
        elif name == "hit_taken" and scenario.enemy_hits and enemy_hit_rate:
            rates[name] = (float(enemy_hit_rate), "enemy hit rate, evasion not applied (an upper bound)", None, None)
        else:
            rates[name] = NONE
    for name, v in scenario.events.items():
        rates.setdefault(name, (float(v), "declared", None, None))
    return rates


def base_duration(snapshot, scenario):
    """(seconds, label): the scenario's declared duration, else the client's (a `/2` charge sources snapshot)."""
    if scenario.duration_s is not None:
        return scenario.duration_s, "base (declared)"
    client = snapshot.get("base_duration")
    if not client:
        raise ValueError("duration_s is not declared and the charge sources snapshot has no client base duration")
    return client["seconds"], "base (client)"


def charge_state(charge, stats, snapshot, rates, scenario):
    """The `ChargeState` of one type from the build's raw stats [(source, stat id, value)] and the trigger rates."""
    gens, more, lmiss = [], 0, 0.0
    maximum_parts, duration_inc = [("Character.ot base", snapshot["character_maxima"][charge])], []
    for source, stat, value in stats:
        g = snapshot["generators"].get(stat)
        if g and g["charge"] == charge:
            chance = 100 if g["kind"] == "always" else value
            r = rates.get(g["trigger"], NONE)
            gens.append((source, stat, g["trigger"], chance, r[0] * chance / 100, r[1]))
            lmiss += log_miss(r, chance / 100)
        elif snapshot["more"].get(stat, {}).get("charge") == charge:
            more += value
        elif stat == f"max_{charge}_charges":
            maximum_parts.append((source, value))
        elif charge in snapshot["duration"].get(stat, {}).get("charges", ()):
            duration_inc.append((source, value))
    for chg, trig, chance, label in scenario.sources:
        if chg == charge:
            r = rates.get(trig, NONE)
            gens.append(("declared", label, trig, chance, r[0] * chance / 100, "declared source; " + r[1]))
            lmiss += log_miss(r, chance / 100)
    maximum = sum(v for _, v in maximum_parts)
    inc = sum(v for _, v in duration_inc)
    base, base_label = base_duration(snapshot, scenario)
    duration = base * (100 + inc) / 100
    events = sum(g[4] for g in gens)
    per_gain = 1 + more / 100
    if charge in scenario.charges:
        k = scenario.charges[charge]
        maximum = max(maximum, k)
        dist = [0.0] * (maximum + 1)
        dist[k] = 1.0
        basis = "declared"
    else:
        dist = distribution(events, per_gain, duration, maximum, scenario.expiry)
        basis = "sources" if events > 0 else "no source"
    return ChargeState(charge, maximum, duration, gens, more, events * per_gain, dist, basis,
                       [list(p) for p in maximum_parts],
                       [[base_label, base]] + [list(p) for p in duration_inc], lmiss)


@dataclass
class Condition:
    wording: str
    kind: str
    uptime: float | None  # booleans and recent events; None for counts
    basis: str
    detail: dict

    def as_dict(self):
        out = {"condition": self.wording, "kind": self.kind, "basis": self.basis, **self.detail}
        if self.uptime is not None:
            out["uptime"] = sig(self.uptime)
        return out


def evaluate_condition(wording, info, charges, rates, scenario, enemy_hit_rate, window_s, recently_s=4):
    """`Condition` of a classified wording. charges: {type: ChargeState}."""
    kind = info[0]
    declared = {k.lower(): v for k, v in scenario.declared.items()}  # the game's wording and a stat id's words differ in case
    if wording.lower() in declared:
        u, label = declared[wording.lower()]
        return Condition(wording, kind, float(u), "declared", {"label": label})
    if kind in ("count", "max", "have"):
        st = charges[info[1]]
        u = None if kind == "count" else (st.at_max if kind == "max" else st.at_least_one)
        detail = {"charge": info[1], "average_charges": sig(st.average), "maximum": st.maximum}
        return Condition(wording, kind, u, st.basis, detail)
    if kind == "herald":
        return Condition(wording, kind, 0.0, "no source",
                         {"note": "a Herald is a separate reserved skill the build does not list: declare it"})
    if kind == "full_life":
        rate = enemy_hit_rate if scenario.enemy_hits else None
        if not rate:
            return Condition(wording, kind, 1.0, "sources", {"note": "no enemy hits: life stays full"})
        u = min(1.0, (1.0 / rate) / window_s)
        note = (f"floor: full until the first enemy hit ({sig(1 / rate)} s of a {window_s} s window), "
                "no recovery between hits")
        return Condition(wording, kind, u, "sources", {"note": note})
    _, event, charge, window, negated = info
    name = f"{event}_{charge}" if charge else event
    if event == "gain":
        r, basis = charges[charge].charges_per_s, "generated charges per second (trial streams as trials)"
        u = trial_uptime(charges[charge].log_miss, window)
    else:
        stream = rates.get(name, NONE)
        r, basis = stream[0], stream[1]
        u = trial_uptime(log_miss(stream), window)
    if negated:
        u = 1.0 - u
    return Condition(wording, kind, u, "sources" if r > 0 else "no source",
                     {"event": name, "window_s": window, "events_per_s": sig(r), "rate_basis": basis,
                      "negated": negated, **({"window_source": "client glossary text"} if window == recently_s else {})})


def weighted(evaluate, conditions, charges, base_conditions):
    """Expected value of `evaluate(conditions frozenset, counts dict)` over the joint state of the conditions.

    conditions: {wording: (info, Condition)}. A charge type that a condition reads is one variable (its count).
    base_conditions: wordings that hold in every state. Raises ValueError when the states exceed MAX_STATES.
    Returns (value, number of distinct states evaluated)."""
    def charged(info, cond):  # a declared "at maximum" or "have" uptime is a plain yes or no condition
        return info[0] == "count" or (info[0] in ("max", "have") and cond.basis != "declared")

    used = sorted({info[1] for info, c in conditions.values() if charged(info, c)})
    flips = sorted(w for w, (info, c) in conditions.items() if not charged(info, c))
    axes = [[(t, k, p) for k, p in enumerate(charges[t].dist) if p > 0] for t in used]
    fixed = [w for w in flips if conditions[w][1].uptime >= 1]
    free = [w for w in flips if 0 < conditions[w][1].uptime < 1]
    n_states = math.prod(len(a) for a in axes) * 2 ** len(free)
    if n_states > MAX_STATES:
        raise ValueError(f"{n_states} condition states exceed {MAX_STATES}: declare some conditions")
    total, cache = 0.0, {}
    for combo in itertools.product(*axes):
        p_charge = math.prod(p for _, _, p in combo)
        ks = {t: k for t, k, _ in combo}
        held, counts = set(base_conditions) | set(fixed), {}
        for w, (info, c) in conditions.items():
            if not charged(info, c):
                continue
            if info[0] == "count":
                counts[w] = ks[info[1]]
            elif info[0] == "max" and ks[info[1]] == charges[info[1]].maximum > 0:
                held.add(w)
            elif info[0] == "have" and ks[info[1]] >= 1:
                held.add(w)
        for bits in itertools.product((0, 1), repeat=len(free)):
            p, on = p_charge, set(held)
            for w, b in zip(free, bits):
                u = conditions[w][1].uptime
                p *= u if b else 1 - u
                if b:
                    on.add(w)
            if p <= 0:
                continue
            key = (frozenset(on), tuple(sorted(counts.items())))
            if key not in cache:
                cache[key] = float(evaluate(frozenset(on), dict(counts)))
            total += p * cache[key]
    return total, len(cache)
