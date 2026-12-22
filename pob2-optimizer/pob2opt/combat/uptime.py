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
   duration of all: count is geometric, P(k) = q^k (1 - q) below the cap, q = 1 - exp(-events x duration)). The client states
   the second: KeywordPopups `Charges`, "refreshing whenever you gain another charge of the same type"; "shared" is the default
   since #363 (before it, "independent").
4. "Recently" is the client's four seconds (glossary text); "in the past N seconds" is N. Hits and crits of the skill are
   independent trials at the use rate (n = trials in the window, a regular replay, not a Poisson stream): P(at least once) =
   1 - (1 - p)^n, p the chance per trial (hit chance, or hit chance x crit chance). Kills and declared events have no trial
   structure and are Poisson: 1 - exp(-r x window). Several streams multiply their misses. "haven't" is the complement.
5. A condition with no source (no generator, no declared event, nothing in the scenario) has uptime 0. A declared value
   is used as stated and labelled "declared".
6. (#363, a `catalog.charge_sources/4` snapshot) A random-type generator ("a Power, Frenzy, or Endurance Charge") gives each type a
   third of its chance (the client states no split: an engine choice). "Cannot gain <type> Charges" leaves the type at 0. A support's
   "cannot generate <type> Charges" drops the generators of the type whose trigger is an event of the skill (hit, crit, kill and
   the like). Rage is a count of its own (`combat.rage`, `classify_rage`): "for Every N Rage" counts the Rage per-Rage effects use,
   divided by N.
"""
from __future__ import annotations

import itertools
import math
import re
from dataclasses import dataclass, field
from typing import NamedTuple

TYPES = ("power", "frenzy", "endurance")
MAX_STATES = 512
EXPIRY = ("independent", "shared")
SCHEMA = "combat.uptime/1"


@dataclass(frozen=True)
class Scenario:
    """The inputs the build's own data does not give. Each is declared and labelled as declared in the report.

    duration_s: the base charge duration in seconds; None reads the client's (15 s, a `catalog.charge_sources/3` snapshot). kill_rate: kills per second.
    events: declared events per second by name ("hit_taken", "block", "stun", "consume_power", ...).
    sources: extra generators ((charge type, trigger, chance percent, label), ...), e.g. from a support or a skill.
    declared: {condition wording: (uptime 0..1, label)}, replacing the computed uptime of that condition.
    charges: {charge type: count}, a fixed count replacing the generated one. hits_per_use: hits a use lands.
    enemy_hits: use the enemy profile's hit rate as the rate of "hit_taken" events and for the full life uptime.
    stats: raw stats the build has that its nodes, items and supports do not give ((stat id, value, label), ...).
    parried_uptime: the share of hits that land on a Parried enemy, where a stat makes hits consume Parried; None assumes 1
    and the report says so.
    supports: effect ids of supports the build has that the hit model does not read (its damage catalog refuses them): their
    charge stats are read from the client all the same.

    #343 (conditions beyond charges; every one a scenario choice, reported as declared): moving_share: the share of time spent moving
    (the route; "while moving" is this, "while stationary" the rest); enemy_distances: metres from you of each enemy (the layout; for
    "while Surrounded", "per Enemy within 2 metres"); enemy_types: monster categories of the enemy ("Undead", "Demon");
    pins: the skill's hits build up Pin (declared: the client states which skills pin in their own stat sets, which are not read);
    derive_kills: kill_rate = the build's dps / the life of a monster of `Build.enemy_level` (needs the monsters snapshot), one
    pass over the unconditioned dps; kill_basis: where kill_rate came from (set by the scorer).

    #357: counts: {name: (n, label)} declared counts of states the build does not give ("rage", "combo", "leap", "ammo_types", "curses",
    "poison_on_you"); the states with no source (stealth, empowerment, ground, enemy debuffs) are declared in `declared`."""

    duration_s: float = None
    kill_rate: float = 0.0
    events: dict = field(default_factory=dict)
    sources: tuple = ()
    declared: dict = field(default_factory=dict)
    charges: dict = field(default_factory=dict)
    expiry: str = "shared"  # #363: the client's reading (KeywordPopups `Charges`: a gain refreshes the type's charges)
    hits_per_use: int = 1
    enemy_hits: bool = True
    stats: tuple = ()
    parried_uptime: float | None = None
    supports: tuple = ()
    moving_share: float | None = None
    enemy_distances: tuple = ()
    enemy_types: tuple = ()
    derive_kills: bool = False
    pins: bool = False
    kill_basis: str = "declared kill rate"
    counts: dict = field(default_factory=dict)

    def __post_init__(self):
        for st in self.stats:
            if len(st) != 3 or not isinstance(st[0], str) or type(st[1]) is not int or not isinstance(st[2], str):
                raise ValueError("stats: (stat id, int value, label)")
        if not all(isinstance(x, str) for x in self.supports):
            raise ValueError("supports: effect ids")
        if self.parried_uptime is not None and (isinstance(self.parried_uptime, bool) or not 0 <= self.parried_uptime <= 1):
            raise ValueError("parried_uptime must be in 0..1")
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
        if self.moving_share is not None and (isinstance(self.moving_share, bool) or not 0 <= self.moving_share <= 1):
            raise ValueError("moving_share must be in 0..1")
        if not all(isinstance(d, (int, float)) and not isinstance(d, bool) and d >= 0 for d in self.enemy_distances):
            raise ValueError("enemy_distances: metres, nonnegative numbers")
        if not all(isinstance(t, str) for t in self.enemy_types):
            raise ValueError("enemy_types: monster category names")
        for name, entry in self.counts.items():
            n = entry[0] if isinstance(entry, tuple) and len(entry) == 2 and isinstance(entry[1], str) else None
            if type(n) is not int or n < 0:
                raise ValueError(f"counts {name!r}: expected (nonnegative int, label)")
        if self.derive_kills and self.kill_rate:
            raise ValueError("derive_kills and kill_rate are two sources of the kill rate: give one")


def sig(x, digits=12):
    return float(f"{x:.{digits}g}")


def poisson_pmf(mean, k):
    if mean <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-mean + k * math.log(mean) - math.lgamma(k + 1))


def distribution(events_per_s, more, duration, maximum, expiry):
    """P(count = k) for k in 0..maximum under the model choice `expiry`.

    more: the chance (0..1) a gain event adds one more charge, applied per event. "independent": the number of events a charge
    lifetime back is Poisson(events x duration) and each is one charge or two, so the count is compound Poisson (Panjer recursion),
    capped at the maximum. "shared": the events held are geometric and each adds its extra charge by chance."""
    if maximum <= 0:
        return [1.0]
    if events_per_s <= 0:
        return [1.0] + [0.0] * maximum
    f2 = min(1.0, max(0.0, more))
    if expiry == "independent":
        lam = events_per_s * duration
        g = [math.exp(-lam)]
        for k in range(1, maximum):
            g.append(lam / k * ((1 - f2) * g[k - 1] + (2 * f2 * g[k - 2] if k >= 2 else 0.0)))
        return g + [max(0.0, 1.0 - sum(g))]
    q = -math.expm1(-events_per_s * duration)
    out = [0.0] * (maximum + 1)
    for j in range(maximum):
        pj = q ** j * (1 - q)
        for b, y in enumerate(_binomial(j, f2)):
            out[min(maximum, j + b)] += pj * y
    out[maximum] += q ** maximum
    return out


def window_uptime(rate, seconds):
    """P(at least one event of a Poisson stream of `rate` per second in the last `seconds`)."""
    return -math.expm1(-rate * seconds) if rate > 0 else 0.0


class Stream(NamedTuple):
    """An event stream: events per second, where the rate comes from, and its structure. kind "trial": `trials` per second, each
    with chance `p` (hits, crits, uses); "periodic": one event per period, a regular stream (trials = events per second, p = 1);
    "poisson": no structure (kills, enemy hits, declared rates); "none": no source."""

    events: float
    basis: str
    trials: float | None
    p: float | None
    kind: str


NONE = Stream(0.0, "no source", None, None, "none")


def stream_miss(stream, seconds, scale=1.0):
    """P(no event in `seconds`) of a stream whose chance per event is scaled by `scale`. n = trials in the window; whole trials
    are independent, the fraction of one counts as that fraction of a trial (a random phase)."""
    if stream.kind == "none":
        return 1.0
    if stream.kind == "poisson":
        return math.exp(-stream.events * scale * seconds)
    q = min(1.0, stream.p * scale)
    n = stream.trials * seconds
    whole = math.floor(n + 1e-12)
    frac = n - whole if n - whole > 1e-12 else 0.0
    return (1.0 - q) ** whole * (1.0 - frac * q)


def streams_uptime(pairs, seconds):
    """P(at least one event in `seconds`) over independent streams: pairs of (stream, chance scale)."""
    miss = 1.0
    for stream, scale, *_ in pairs:
        miss *= stream_miss(stream, seconds, scale)
    return 1.0 - miss


# Wordings of conditions the model reads. Matching is on the game's condition string, case-insensitive.
_TYPE = r"(power|frenzy|endurance)"
COUNT = re.compile(r"^per " + _TYPE + r" charges?$", re.I)
AT_MAX = re.compile(r"\bat (?:maximum|max) " + _TYPE + r" charges?\b|\bhave maximum " + _TYPE + r" charges?\b", re.I)
HAVE = re.compile(r"\b(?:while|if|when) you have (?:at least )?(?:an?|one|\d+) " + _TYPE + r" charges?\b", re.I)
NO_CHARGE = re.compile(r"\bwhile you have no " + _TYPE + r" charges?\b", re.I)
HERALD = re.compile(r"\bwhile affected by (?:a |an )?herald\b", re.I)
FULL_LIFE = re.compile(r"\bwhile on full life\b|\bwhile at full life\b|^(?:when )?on full life$", re.I)
# Flask and charm effect (#332): "during any Flask Effect", "during any Mana Flask Effect", "while you have an active Charm".
FLASK_EFFECT = re.compile(r"^during any (?:(life|mana) )?flask effect$|^while you have an active (charm)$", re.I)
# Rage (#363): a counted wording ("for Every 10 Rage") and the maximum ("while at maximum Rage", "while not at maximum Rage").
RAGE_COUNT = re.compile(r"^(?:per|for every|for each) (?:(\d+) )?rage$", re.I)
RAGE_MAX = re.compile(r"^while (?:you are )?(not )?at maximum rage$", re.I)
# Triggers that are events of the scored skill: a support's "cannot generate" stat removes their charges.
SKILL_TRIGGERS = ("hit", "crit", "melee_crit", "bow_crit", "kill", "kill_shocked", "stun", "armour_break", "consume_parried")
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
          (re.compile(r"^used a flask$", re.I), "use_flask"),
          (re.compile(r"^used a life flask$", re.I), "use_life_flask"),
          (re.compile(r"^used a mana flask$", re.I), "use_mana_flask"),
          (re.compile(r"^consumed an? " + _TYPE + r" charge$", re.I), "consume"),
          (re.compile(r"^gained an? " + _TYPE + r" charge$", re.I), "gain"))


def classify_rage(wording):
    """("count", "rage", N), ("max", "rage") or ("below_max", "rage") for a Rage wording, else None (#363). `ClientScorer.score_uptime`
    reads it before `classify` when the snapshot has the Rage rules; without them the wording stays the declared count of #357."""
    m = RAGE_COUNT.match(wording.strip())
    if m:
        return ("count", "rage", int(m.group(1) or 1))
    m = RAGE_MAX.match(wording.strip())
    if m:
        return ("below_max" if m.group(1) else "max", "rage")
    return None


def classify(wording, recently_s):
    """A tuple describing the condition, or None when the model does not read it.

    ("count", type), ("max", type), ("have", type), ("none", type), ("herald",), ("full_life",), ("flask_effect", "any|life|mana|charm"),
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
    m = NO_CHARGE.search(wording)
    if m:
        return ("none", m.group(1).lower())
    if HERALD.search(wording):
        return ("herald",)
    if FULL_LIFE.search(wording):
        return ("full_life",)
    m = FLASK_EFFECT.match(wording.strip())
    if m:
        return ("flask_effect", (m.group(1) or m.group(2) or "any").lower())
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
        from . import conditions
        event = conditions.event_name(phrase)
        if event:
            return ("recent", event, None, window, negated)
        return None
    from . import conditions
    return conditions.classify(wording)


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
    streams: list = field(default_factory=list)  # (Stream, chance scale, charges per event) of each generator

    def gain_uptime(self, seconds):
        return streams_uptime(self.streams, seconds)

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


def trigger_rates(score_rate, hit_pct, crit_pct, melee, scenario, enemy_hit_rate, bow=False, enabled=(), per_hit=None, facts=None):
    """{trigger: Stream}: what each generator trigger occurs at, from the replay or declared.

    score_rate: uses per second. per_hit: hits per second when the skill's own rate is not the hit stream (a skill whose use
    makes several strikes); None: use rate x hits per use. enabled: triggers some stat of the build enables (consume_parried)."""
    trials = score_rate * scenario.hits_per_use if per_hit is None else per_hit
    hit_p = hit_pct / 100
    crit_p = hit_p * crit_pct / 100
    hit = Stream(trials * hit_p, "use rate x hits per use x hit chance, timed replay", trials, hit_p, "trial")
    crit = Stream(trials * crit_p, "hit rate x crit chance", trials, crit_p, "trial")

    def none(why):
        return Stream(0.0, "no source: " + why, None, None, "none")
    rates = {"hit": hit, "crit": crit,
             "melee_crit": crit._replace(basis="hit rate x crit chance, Melee skill only") if melee else none("not a Melee skill"),
             "bow_crit": crit._replace(basis="hit rate x crit chance, Bow only") if bow else none("not a Bow attack"),
             "kill": Stream(float(scenario.kill_rate), scenario.kill_basis, None, None, "poisson") if scenario.kill_rate else NONE,
             "use": Stream(score_rate, "use rate, timed replay", score_rate, 1.0, "trial")}
    if "consume_parried" in enabled:
        share = 1.0 if scenario.parried_uptime is None else scenario.parried_uptime
        label = "assumed default: Engage keeps the target Parried" if scenario.parried_uptime is None else "declared"
        rates["consume_parried"] = Stream(hit.events * share, f"hits count as consuming Parried x Parried uptime {share} ({label})",
                                          trials, hit_p * share, "trial")
    for name in ("hit_taken", "block", "stun", "armour_break", "enemy_block", "kill_shocked", "corpse", "consume_parried"):
        if name in rates:
            continue
        if name in scenario.events:
            rates[name] = Stream(float(scenario.events[name]), "declared", None, None, "poisson")
        elif name == "hit_taken" and scenario.enemy_hits and enemy_hit_rate:
            rates[name] = Stream(float(enemy_hit_rate), "enemy hit rate, evasion not applied (an upper bound)", None, None,
                                 "poisson")
        else:
            rates[name] = NONE
    for name, v in scenario.events.items():
        rates.setdefault(name, Stream(float(v), "declared", None, None, "poisson"))
    if facts is not None:  # #343: the recent events of the skill's types, of the enemy states and of the declared player actions
        from . import conditions
        rates.update(conditions.event_streams(facts, rates, scenario))
    return rates


def enabled_triggers(stats, snapshot):
    """The triggers some stat of the build enables. A main hand only stat (Greentusk: "while in your Main Hand") counts on the
    Weapon 1 slot only."""
    return {e["trigger"] for src, st, _ in stats for e in [snapshot["enablers"].get(st)]
            if e and (not e.get("main_hand_only") or src.startswith("item:Weapon 1:"))}


def skip_consume(stats, snapshot, charge):
    """(fraction of charges kept on use, cannot consume, parts): the chance not to consume `charge` and the flag that none are."""
    parts, cannot = [], False
    for source, stat, value in stats:
        sk = snapshot["skip_consume"].get(stat)
        if sk and sk["charge"] in (charge, "all"):
            parts.append((source, stat, value))
        elif stat in snapshot["cannot_consume"]:
            cannot = True
    keep = min(100, sum(v for _, _, v in parts)) / 100
    return (1.0 if cannot else keep), cannot, parts


def base_duration(snapshot, scenario):
    """(seconds, label): the scenario's declared duration, else the client's (a `/3` charge sources snapshot)."""
    if scenario.duration_s is not None:
        return scenario.duration_s, "base (declared)"
    client = snapshot.get("base_duration")
    if not client:
        raise ValueError("duration_s is not declared and the charge sources snapshot has no client base duration")
    return client["seconds"], "base (client)"


def charge_state(charge, stats, snapshot, rates, scenario):
    """The `ChargeState` of one type from the build's raw stats [(source, stat id, value)] and the trigger rates."""
    gens, more, pairs = [], 0, []
    maximum_parts, duration_inc = [("Character.ot base", snapshot["character_maxima"][charge])], []
    cannot = [(src, st) for src, st, v in stats if v and snapshot.get("cannot_gain", {}).get(st, {}).get("charge") == charge]
    blocked = any(v and snapshot.get("no_generate", {}).get(st, {}).get("charge") == charge for _, st, v in stats)
    for source, stat, value in stats:
        g = snapshot["generators"].get(stat)
        per = snapshot["periodic"].get(stat)
        rnd = snapshot.get("random", {}).get(stat)
        if g and blocked and g["trigger"] in SKILL_TRIGGERS:
            g = None  # the supported skill cannot generate this type
        if rnd and not (blocked and rnd["trigger"] in SKILL_TRIGGERS):
            # One charge of a random type per kill: the kill stream is Poisson, so the three per-type streams are independent Poisson
            # streams of a third each (splitting), not three chances on one kill.
            chance = (100 if rnd["kind"] == "always" else value) / len(TYPES)
            r = rates.get(rnd["trigger"], NONE)
            gens.append((source, stat, rnd["trigger"], chance, r.events * chance / 100, r.basis + "; random type, a third each"))
            pairs.append((r, chance / 100, 1))
        elif g and g["charge"] == charge:
            chance = 100 if g["kind"] in ("always", "count") else value
            r = rates.get(g["trigger"], NONE)
            count = value if g["kind"] == "count" else 1
            gens.append((source, stat, g["trigger"], chance, r.events * chance / 100 * count, r.basis))
            pairs.append((r, chance / 100, count))
        elif per and per["charge"] == charge and value > 0:
            r = Stream(1000.0 / value, f"one charge every {value} ms, regular", 1000.0 / value, 1.0, "periodic")
            gens.append((source, stat, "periodic", 100, r.events, r.basis))
            pairs.append((r, 1.0, 1))
        elif snapshot["more"].get(stat, {}).get("charge") in (charge, "all"):
            more += value
        elif stat == f"max_{charge}_charges":
            maximum_parts.append((source, value))
        elif charge in snapshot["duration"].get(stat, {}).get("charges", ()):
            duration_inc.append((source, value))
    for chg, trig, chance, label in scenario.sources:
        if chg == charge:
            r = rates.get(trig, NONE)
            gens.append(("declared", label, trig, chance, r.events * chance / 100, "declared source; " + r.basis))
            pairs.append((r, chance / 100, 1))
    if cannot:  # #363: no charge of the type is gained: no generator, no gain stream (the "gained recently" and consume paths read them)
        gens, pairs, more = [], [], 0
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
    elif cannot:
        dist = [1.0] + [0.0] * max(0, maximum)
        basis = "cannot gain: " + ", ".join(f"{st} ({src})" for src, st in cannot)
    else:
        dist = distribution(events, more / 100, duration, maximum, scenario.expiry)
        basis = "sources" if events > 0 else "no source"
    return ChargeState(charge, maximum, duration, gens, more, events * per_gain, dist, basis,
                       [list(p) for p in maximum_parts],
                       [[base_label, base]] + [list(p) for p in duration_inc], pairs)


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


def evaluate_condition(wording, info, charges, rates, scenario, enemy_hit_rate, window_s, recently_s=4, facts=None):
    """`Condition` of a classified wording. charges: {type: ChargeState}. facts: `combat.conditions.Facts` for the derived wordings."""
    kind = info[0]
    declared = {k.lower(): v for k, v in scenario.declared.items()}  # the game's wording and a stat id's words differ in case
    if wording.lower() in declared:
        u, label = declared[wording.lower()]
        return Condition(wording, kind, float(u), "declared", {"label": label})
    if kind == "derived":
        from . import conditions
        if facts is None:
            return Condition(wording, kind, 0.0, "no source", {"family": info[1], "note": "no build facts (score_uptime gives them)"})
        u, basis, detail = conditions.derive(info, facts, rates, scenario, window_s)
        return Condition(wording, kind, u, basis, {"family": info[1], **detail})
    if kind in ("count", "max", "have", "none", "below_max"):
        st = charges[info[1]]
        u = None if kind == "count" else (st.at_max if kind == "max" else st.at_least_one if kind == "have"
                                          else 1.0 - st.at_max if kind == "below_max" else st.dist[0])
        detail = {"charge": info[1], "average_charges": sig(st.average), "maximum": st.maximum}
        if info[1] == "rage" and kind == "count":
            detail["per"] = info[2]
        return Condition(wording, kind, u, st.basis, detail)
    if kind == "herald":
        return Condition(wording, kind, 0.0, "no source",
                         {"note": "a Herald is a separate reserved skill the build does not list: declare it"})
    if kind == "flask_effect":
        # The uptime comes from the flask model (`combat.flasks`, declared through `Scenario.declared`); without it no flask is worn.
        return Condition(wording, kind, 0.0, "no source", {"scope": info[1],
                         "note": "no flask or charm model declared: pass combat.flasks.declared_conditions"})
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
        u = charges[charge].gain_uptime(window)
    else:
        stream = rates.get(name, NONE)
        r, basis = stream.events, stream.basis
        u = streams_uptime([(stream, 1.0)], window)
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
        return info[0] == "count" or (info[0] in ("max", "have", "none", "below_max") and cond.basis != "declared")

    fixed_counts = {w: c.detail["count"] for w, (info, c) in conditions.items() if info[0] == "derived" and c.uptime is None}
    used = sorted({info[1] for info, c in conditions.values() if charged(info, c)})
    flips = sorted(w for w, (info, c) in conditions.items() if not charged(info, c) and w not in fixed_counts)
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
        held, counts = set(base_conditions) | set(fixed), dict(fixed_counts)
        for w, (info, c) in conditions.items():
            if not charged(info, c):
                continue
            if info[0] == "count" and info[1] == "rage":  # the Rage per-Rage effects use, per N (#363)
                counts[w] = charges["rage"].effective(ks["rage"]) // info[2]
            elif info[0] == "count":
                counts[w] = ks[info[1]]
            elif info[0] == "max" and ks[info[1]] == charges[info[1]].maximum > 0:
                held.add(w)
            elif info[0] == "have" and ks[info[1]] >= 1:
                held.add(w)
            elif info[0] == "none" and ks[info[1]] == 0:
                held.add(w)
            elif info[0] == "below_max" and ks[info[1]] < charges[info[1]].maximum:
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


def _convolve_capped(a, b, cap):
    out = [0.0] * (cap + 1)
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            out[min(cap, i + j)] += x * y
    return out


def _binomial(n, p):
    p = min(1.0, max(0.0, p))
    return [math.comb(n, k) * p ** k * (1 - p) ** (n - k) for k in range(n + 1)]


def _capped_pmf(mean, cap):
    pmf = [poisson_pmf(mean, g) for g in range(cap)]
    return pmf + [max(0.0, 1.0 - sum(pmf))]


def events_pmf(pairs, strikes, cycle_s, cap):
    """P(charges generated = g) for g in 0..cap during one use of a consuming skill, before the additional-charge chance.

    pairs: (stream, chance scale, charges per event) of the generators. A trial stream is one trial per strike (binomial), a
    periodic one whole periods plus the fraction of one, the others Poisson in the use time `cycle_s`. Independent generators."""
    out = [1.0] + [0.0] * cap
    for stream, scale, count in pairs:
        if stream.kind == "none":
            continue
        if stream.kind == "trial":
            ev = _binomial(int(round(strikes)), stream.p * scale)
        elif stream.kind == "periodic":
            n = stream.events * cycle_s
            whole = math.floor(n + 1e-12)
            frac = max(0.0, n - whole)
            ev = [0.0] * whole + [1.0 - frac, frac]
        else:
            ev = _capped_pmf(stream.events * scale * cycle_s, cap)
        gen = [0.0] * (cap + 1)
        for e, x in enumerate(ev):
            gen[min(cap, e * count)] += x
        out = _convolve_capped(out, gen, cap)
    return out


def stationary(rows):
    """The stationary distribution of a Markov chain given as a list of rows, by solving pi (P - I) = 0, sum pi = 1 exactly (the
    float rows as fractions, Gaussian elimination), so a nearly absorbing chain is solved, not iterated. Raises ValueError when
    the distribution is not unique (several closed classes)."""
    from fractions import Fraction
    n = len(rows)
    r = [[Fraction(x) for x in row] for row in rows]
    a = [[r[i][j] - (1 if i == j else 0) for i in range(n)] + [Fraction(0)] for j in range(n)]
    a[-1] = [Fraction(1)] * n + [Fraction(1)]  # replace one balance equation by the normalisation
    for c in range(n):
        piv = next((q for q in range(c, n) if a[q][c] != 0), None)
        if piv is None:
            raise ValueError("the charge chain has no unique stationary distribution")
        a[c], a[piv] = a[piv], a[c]
        inv = 1 / a[c][c]
        a[c] = [x * inv for x in a[c]]
        for q in range(n):
            if q != c and a[q][c] != 0:
                f = a[q][c]
                a[q] = [x - f * y for x, y in zip(a[q], a[c])]
    pi = [a[i][n] for i in range(n)]
    if min(pi) < 0:
        raise ValueError("the charge chain did not solve (negative probability)")
    return [float(x) for x in pi]


def consume_chain(maximum, keep, duration_s, per_use, more_pct):
    """Stationary distribution of the charges present at the start of a use of a skill that consumes them.

    keep: the chance a use does not remove the charges (all or nothing: the client text is "Skills have X% chance to not remove
    Charges but still count as consuming them"; the use still gets their effect). per_use(k): (generator pairs, strikes, seconds
    per use) when k charges are present. A use that removes them empties the count, then the generators add charges over the
    use, each gain event adding one more with chance more_pct. Ageing: a kept charge survives a use of T seconds with chance
    max(0, 1 - T / duration); a generated one with chance min(1, duration / T). The count is capped at the maximum.
    Solved directly (`stationary`). Returns the distribution over 0..maximum."""
    m = maximum
    rows = []
    for k in range(m + 1):
        pairs, strikes, t = per_use(k)
        survive = _binomial(k, max(0.0, 1.0 - t / duration_s)) + [0.0] * (m - k)
        kept = [keep * x for x in survive]
        kept[0] += 1.0 - keep
        ev = events_pmf(pairs, strikes, t, m)
        gain = [0.0] * (m + 1)
        for e, x in enumerate(ev):  # e events: e charges plus one more for each event with chance more_pct
            for extra, y in enumerate(_binomial(e, more_pct / 100)):
                gain[min(m, e + extra)] += x * y
        thin = min(1.0, duration_s / t) if t > 0 else 1.0
        aged = [0.0] * (m + 1)
        for g, x in enumerate(gain):
            for r, y in enumerate(_binomial(g, thin)):
                aged[r] += x * y
        rows.append(_convolve_capped(kept, aged, m))
    return stationary(rows)
