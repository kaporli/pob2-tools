"""Recoup, conditional recovery, Energy Shield Recharge events, Guard, damage taken from Mana first and the wider flask stats of a build in the
survival timeline (#332, #352, #354). Opt-in: nothing calls it unless `ClientScorer(sustain=)` holds a `catalog.sustain/1` snapshot.

It adds terms to `combat.leech` (whose equations and report stay) and to `combat.flasks`, and runs one timeline with all of them. With none of
its stats and no leech on the build the timeline gives the answer of `leech.survives`.

Where each rule comes from (RVAs of the pinned executable; docs/specs/sustain.md has the list):
* Recoup: over the seconds of the glossary text, a share of the damage a Hit did. The executable adds the flat, per Tribute and per 5 Rage
  shares into one percent (0x27bc320), and scales the recovery per minute of a
  Life recoup by the Life recovery rate (0x26527b0), what goes to Energy Shield by the Energy Shield one (0x2657770).
* Energy Shield Recharge: rate increases add into one sum (0x2799050), and the recovery rate of the resource joins it (Energy Shield 0x2656f70,
  Life Recharge 0x26520b0); the delay is ((override, else base) + additions - "sooner") / (1 + the
  sum of "faster start" / 100) (0x27988c0, 0x2798b10), never with -100% or less.
* Regeneration: the increases of each condition add into one sum (Life 0x26508e0, Mana 0x2653330); "more" rows multiply (0x2650e80).
* Flask recovery: "while on Low Life" adds to the increases (0x27af1d0); Eternal Youth, Oasis and the "more" rows multiply (0x27af710).
* Damage taken from Mana first: the shares add into one percent (0x2780845).
* Overflow, Guard, Life Recharge, Zealot's Oath, Scarred Faith: the glossary texts.

Model choices (no client source settles them):
1. A conditional stat counts with the weight of its condition: 1 or 0 as declared in `score`, the uptime (times the count) in the averaged
   survival of `score_uptime`.
2. Recovery per event is an average rate (event rate x amount), as `combat.leech` treats recovery on kill. A net loss never kills: Life stops at 1.
3. Recoup counts the damage that left the pools, each hit starting its own even stream. "Prevented" is the hit's damage of the type before
   armour, reduction and resistance less what is taken; evaded and blocked hits prevent nothing here. Shares of a chance for faster Recoup
   use the mean speed. The recovery rate rule shown for Life and Energy Shield is applied to Mana too.
4. An event that starts Energy Shield Recharge comes at a rate r: the mean wait is (1 - e^(-r x delay)) / r.
5. Guard arrives once per use period, the first after one period. It takes damage of every type, chaos first, as the pools do.
6. Damage from Mana first is taken after Energy Shield, share by type, while Mana lasts; the skill's own Mana cost is not subtracted.
7. The executable cuts the ES recovery of Scarred Faith; the engine takes the enemy's Power as declared in the flask scenario (default 1).
8. Leech is removed when its pool is full. A hit on a full pool then meets no leech until one of the build's own hits lands, half an interval
   later on average. Vaal Pact, overflow, the excess that goes to Energy Shield and the stat that keeps the effects avoid it for Life.
9. A recovery over seconds "when you Block" runs once: a new block starts it again and does not add a second one. The chance that it runs is
   the chance that one of the hits of those seconds was blocked. No block chance is worked out here (`Defences.block`).
10. Life leeched per spell cast is one more instance of Life leech: over time the larger of it and the hits' leech recovers.
11. A vampiric boost changes the leech only; its more Physical Damage is not in the hit. The uses are exactly regular, so a timer boosts every
    n-th use, n = the timer x the use rate rounded up, of both hands together.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

from . import player_line
from ..catalog.sustain import (ALL_CORRUPTED, CHANNELLING, COMPLEMENT, FLASK_GLOBAL, FLASK_LOCAL, FULL, LOW, NONE_CORRUPTED, NOT_FULL, PER_4_STR, SOCKETS, STATIC, VOCAB,
                               is_flask_line)

NO_CHARMS = ("cannot_use_charms", "keystone_oasis")
SCHEMA = "sustain/1"
RESOURCES = ("life", "mana", "energy_shield")
LIFE_STATES = (LOW, FULL, NOT_FULL)
GUARD_S = 4.0  # "for 4 seconds" (the stat texts of the flask Guard lines)
READER = "recovery model (combat/sustain.py, opt-in ClientScorer(sustain=))"


@dataclass(frozen=True)
class Context:
    """What `score_uptime` passes to the averaged survival: weights ((wording, uptime or count), ...), kills per second, event rates."""

    weights: tuple = ()
    kill_rate: float = 0.0
    events: tuple = ()


@dataclass
class Terms:
    """The build's stats of `VOCAB`, weighted. `leech` holds additions to the inputs of `leech.read`."""

    leech: dict = field(default_factory=dict)
    regen_more: dict = field(default_factory=lambda: {r: 1.0 for r in RESOURCES})
    es_regen: float = 0.0  # Energy Shield per minute
    delay_override: float = 0.0
    recoup: list = field(default_factory=list)  # (basis, types, resource, percent)
    recoup_speed: float = 0.0
    recoup_chance: float = 0.0
    recoup_chance_speed: float = 0.0
    events: list = field(default_factory=list)  # (event, resource, unit, value)
    recharge_start: list = field(default_factory=list)  # (event, chance 0..1)
    mana_first: dict = field(default_factory=dict)  # {type: percent}
    missing_life: float = 0.0
    low_life_heal: float = 0.0
    leech_off: float = 0.0
    leech_cast: float = 0.0
    block_over: list = field(default_factory=list)  # (resource, seconds, percent of Armour)
    block_guard: float = 0.0
    flags: set = field(default_factory=set)
    read: list = field(default_factory=list)  # (stat, wording, weight)
    vampiric: list = field(default_factory=list)  # (stat, source, value)

    def add(self, key, resource, v):
        slot = self.leech.setdefault(key, {})
        slot[resource] = slot.get(resource, 0.0) + v


def weigher(conditions=(), counts=(), context=None, static=None):
    """f(wording, source) -> weight: the static counts of the build, then the context of `score_uptime`, else what the build declares."""
    held = {c.lower() for c in conditions}
    n = {k.lower(): v for k, v in dict(counts).items()}
    ctx = None if context is None else dict(context.weights)

    def weight(wording, source=""):
        if not wording:
            return 1.0
        if wording in STATIC:
            return float(static(wording, source)) if static is not None else 0.0
        if ctx is not None:
            return float(ctx.get(wording, 0.0))
        low = wording.lower()
        return float(n[low]) if low in n else 1.0 if low in held else 0.0
    return weight


def terms(raw, weight):
    """`Terms` of the raw stats ((source, stat id, value), ...). A weight of 0 leaves the stat out (it is still listed in `read`)."""
    t = Terms()
    for source, stat, value in raw:
        spec = VOCAB.get(stat)
        if spec is None:
            continue
        role, args, wording = spec
        w = weight(wording, source)
        t.read.append((stat, wording, w))
        v = float(value) * w
        if not v:
            continue
        if role == "recoup":
            basis, types, resources = args
            t.recoup += [(basis, types, r, v) for r in resources]
        elif role == "recoup_speed":
            t.recoup_speed += v
        elif role == "recoup_chance":
            t.recoup_chance += v
        elif role == "recoup_chance_speed":
            t.recoup_chance_speed += v
        elif role in ("regen_inc", "recovery_inc"):
            for r in args:
                t.add(role, r, v)
        elif role == "leech_inc":
            for r in args:
                t.add("amount_inc", r, v)
        elif role in ("regen_flat", "regen_percent"):
            if args == ("energy_shield",):
                t.es_regen += v
            else:
                t.add(role, args[0], v)
        elif role == "regen_more":
            pct = v if len(args) == 1 else args[1] * w  # a flag stat carries its own percent
            t.regen_more[args[0]] *= max(1 + pct / 100, 0.0)
        elif role in ("recharge_inc", "delay_faster"):
            t.leech[role] = t.leech.get(role, 0.0) + v
        elif role == "delay_override":
            t.delay_override = v
        elif role == "leech_off":
            t.leech_off = max(t.leech_off, min(w, 1.0))
        elif role == "leech_no_crit":
            t.leech.setdefault("no_crit", set()).update(args)
        elif role == "leech_chaos":
            t.leech["chaos"] = True
        elif role == "leech_when":
            t.leech.setdefault("when", {})
            t.leech["when"][stat] = (args, t.leech["when"].get(stat, (args, 0.0))[1] + v)
        elif role == "vampiric":
            t.vampiric.append((stat, source, float(value)))
        elif role == "leech_cast":
            t.leech_cast += v
        elif role == "block_over":
            t.block_over.append((*args, v))
        elif role == "block_guard":
            t.block_guard += v
        elif role == "event":
            t.events.append((*args, v))
        elif role == "recharge_start":
            t.recharge_start.append((args[0], (args[1] * w if len(args) > 1 else v if args[0] != "mana_2000" else 100 * w) / 100))
        elif role == "mana_first":
            for typ in args:
                t.mana_first[typ] = t.mana_first.get(typ, 0.0) + v
        elif role == "missing_life":
            t.missing_life += v
        elif role == "low_life_heal":
            t.low_life_heal += v
        elif role == "flag":
            t.flags.add(args[0])
        else:
            raise ValueError(f"{stat}: no reader for the role {role}")
    return t


def vampiric_share(rows, strike, uses_per_s):
    """The share of a skill's uses that are vampirically boosted (client function 0x1d7e490): only a Strike skill is; every use with the plain
    stat, else one use once the milliseconds of the stat have passed since the last one. The client marks the use, so all its hits are
    boosted. A timer is a buff on the character (0x1d77e30): `uses_per_s` counts the uses of both hands. **Model choices**: a weapon's stat
    counts for both hands, and of several timers the largest share, a floor (the client keeps one timer per stat)."""
    share = 0.0
    for stat, _, value in rows if strike else ():
        if "once_every" not in stat:
            return 1.0
        share = max(share, 1 / max(math.ceil(value / 1000 * uses_per_s - 1e-9), 1))
    return share


def adjust(t, vampiric=0.0, vampiric_permyriad=0):
    """A function for `leech.report(adjust=)`: the conditional terms join the sums of the leech model. vampiric: the share of the hits that
    are vampiric strikes, each leeching `vampiric_permyriad` of its physical damage as Life."""
    from fractions import Fraction

    def apply(inp):
        for key in ("regen_inc", "recovery_inc", "amount_inc", "regen_flat", "regen_percent"):
            for r, v in t.leech.get(key, {}).items():
                inp[key][r] += Fraction(v)
        if "life_regen_inc_to_mana" in t.flags:
            inp["regen_inc"]["mana"] += inp["regen_inc"]["life"]
        if "mana_regen_inc_to_recharge" in t.flags:
            inp["recharge_inc"] += inp["regen_inc"]["mana"]
        for key in ("recharge_inc", "delay_faster"):
            inp[key] += Fraction(t.leech.get(key, 0.0))
        if t.leech.get("no_crit"):
            inp["no_crit"] = set(t.leech["no_crit"])
        if t.leech.get("chaos"):
            inp["leech_chaos"] = True
        for stat, (also, v) in t.leech.get("when", {}).items():
            types = ("physical", *(k for k in also if k in inp["also"]["life"]))
            inp["extra"][stat] = (types, Fraction(v).limit_denominator(10 ** 6))
        if vampiric:
            key = ("life", "attack", "global")
            inp["pm"][key] = inp["pm"].get(key, Fraction(0)) + Fraction(vampiric * vampiric_permyriad).limit_denominator(10 ** 6)
        t.inputs = inp
    return apply


# --- flasks and charms ---------------------------------------------------------------------------------------------------------

_SUM_STAT = {"life_recovery_inc": "flask_life_to_recover_+%", "mana_recovery_inc": "flask_mana_to_recover_+%",
             "recovery_inc": "flask_life_and_mana_to_recover_+%", "charm_effect_inc": "charm_effect_+%"}


def _mana_regen_increase(raw, t):
    from ..catalog.leech import VOCAB as LEECH
    base = sum(float(v) for _, s, v in raw if LEECH.get(s, ("",))[0] == "regen_inc" and "mana" in LEECH[s][1])
    return base + t.leech.get("regen_inc", {}).get("mana", 0.0)


def flask_report(index, items, scenario, raw, weight, rules, context=None, empty_slots=0):
    """`flasks.report` of the loadout with the stats of `FLASK_GLOBAL` (from `raw`) and `FLASK_LOCAL` (from the items). `rep["sustain"]` holds what
    the timeline adds: Energy Shield per second, percent recoveries, Guard, recoup shares, recharge starts and charge gains per use."""

    from . import flasks
    events = {**dict(scenario.events), **(dict(context.events) if context is not None else {})}
    t = terms(raw, weight)
    sums, more, instant, charges = [], {"life": 1.0, "mana": 1.0}, {"life": 0.0, "mana": 0.0}, {}
    used_more, gained_more, transfers, another = 1.0, {}, [], 0.0
    also, guard, reduction, flags, read = [], {}, 0.0, set(), []
    for source, stat, value in raw:
        spec = FLASK_GLOBAL.get(stat)
        if spec is None:
            continue
        role, arg, wording = spec
        w = weight(wording, source)
        read.append((stat, wording, w))
        v = float(value) * w
        if not v:
            continue
        if role == "sum":
            sums.append(("sustain", _SUM_STAT[arg], v))
        elif role == "per_empty_slot":
            sums.append(("sustain", _SUM_STAT[arg], v * empty_slots))
        elif role in ("more", "less"):
            m = max(1 + (v if role == "more" else -v) / 100, 0.0)
            if arg == "used":
                used_more *= m
            elif arg == "charm_gained":
                gained_more["charm"] = gained_more.get("charm", 1.0) * m
            else:
                more[arg] *= m
        elif role in ("instant", "instant_all"):
            for k in arg:
                instant[k] += v if role == "instant" else 100 * w
        elif role == "charge":
            event, kinds, per = arg
            for k in kinds:
                charges[k] = charges.get(k, 0.0) + events.get(event, 0.0) * v / per
        elif role == "transfer":
            transfers.append((*arg, v / 100))
        elif role == "another_charm":
            another += v / 100
        elif role == "also_both":
            also += [("life", "mana", 1.0, False), ("mana", "life", 1.0, False)]
        elif role in ("also", "also_all", "also_gradual"):
            also.append((*arg, v / 100 if role == "also" else 1.0, role == "also_gradual"))
        elif role == "guard":
            guard[arg] = guard.get(arg, 0.0) + v / 100
        elif role == "reduction":
            reduction += v
        else:
            flags.add(arg)
    if "life_recharge_instead" in t.flags:  # Eternal Youth
        more["life"] *= 1 - rules["eternal_youth_less_flask_percent"] / 100
    if "oasis" in flags:
        more = {k: m * (1 + rules["oasis_more_flask_percent"] / 100) for k, m in more.items()}
    if "no_life" in flags:
        more["life"] = 0.0
    if "mana_regen_inc_to_flask" in flags:
        sums.append(("sustain", _SUM_STAT["mana_recovery_inc"], _mana_regen_increase(raw, t)))
    scenario = replace(scenario, stats=tuple(scenario.stats) + tuple(sums))
    local = {i: [(s, *FLASK_LOCAL[s], float(v)) for s, v in it.stats if s in FLASK_LOCAL and v] for i, it in enumerate(items)}
    roles = {i: {r for _, r, _, _ in rows} for i, rows in local.items()}
    ext = {"more": more, "instant": instant, "used_more": used_more, "gained_more": gained_more, "charges_per_s": dict(charges)}
    first = {r["slot"]: r for r in flasks.report(index, items, scenario, ext)["flasks"]}
    uses, effect = {}, {}
    for i, r in first.items():
        if r["kind"] == "charm" and flags & {"no_charms", "oasis"}:
            uses[i] = (0.0, "charms cannot be used")
        elif "always" in roles[i] and r["recovery_time_s"]:  # constant effect: one recovery per recovery time, no charges
            uses[i], effect[i] = (1 / r["recovery_time_s"], "constant effect"), 1.0
    ext.update(uses=uses, effect=effect)
    base = rep = None
    for _ in range(50):  # charges granted by the uses of another kind: a fixed point
        rep = flasks.report(index, items, scenario, ext)
        rows = {r["slot"]: r for r in rep["flasks"]}
        charms = [i for i, r in rows.items() if r["kind"] == "charm"]
        own = {i: r["uses_per_s"] - ext.get("extra_uses", {}).get(i, 0.0) for i, r in rows.items()}
        spent = {}
        for i, r in rows.items():
            spent[r["kind"]] = spent.get(r["kind"], 0.0) + own[i] * r["charges_used"] * (1 - r["free_chance_percent"] / 100)
        gain = dict(charges)
        for src, dst, share in transfers:
            n = sum(1 for r in rows.values() if r["kind"] == dst)
            if n:
                gain[dst] = gain.get(dst, 0.0) + share * spent.get(src, 0.0) / n
        extra = {j: another * sum(own[i] for i in charms if i != j) / (len(charms) - 1) for j in charms} if another and len(charms) > 1 else {}
        state = (gain, extra)
        if base is not None and all(abs(gain.get(k, 0) - base[0].get(k, 0)) < 1e-12 for k in set(gain) | set(base[0])) and all(
                abs(extra.get(k, 0) - base[1].get(k, 0)) < 1e-12 for k in set(extra) | set(base[1])):
            break
        base = state
        ext["charges_per_s"], ext["extra_uses"] = gain, extra
        if not transfers and not extra:
            break
    rows = {r["slot"]: r for r in rep["flasks"]}
    out = {"energy_shield_per_s": 0.0, "percent": [], "guard": [], "recoup": [], "recharge_start_per_s": 0.0, "charges": [],
           "life_flask_per_s": 0.0, "flags": sorted(flags & {"flask_overflow"}), "read": sorted(set(read))}
    rates = rep["rates"]
    for i in uses:  # a constant flask is never used
        if i in effect and i in rows:
            for k in ("flask", rows[i]["kind"]):
                rates["uses_per_s"][k] -= rows[i]["uses_per_s"]
    amount = {k: max([r["amount"] for r in rows.values() if r["kind"] == k], default=0.0) for k in ("life", "mana")}

    def give(resource, per_s):
        if resource == "energy_shield":
            out["energy_shield_per_s"] += per_s
        else:
            rates[f"{resource}_per_s"] += per_s
            if resource == "life":
                out["life_flask_per_s"] += per_s
    for i, r in rows.items():
        u, kind = r["uses_per_s"], r["kind"]
        if kind != "charm":
            if "no_mana" in roles[i] and kind == "mana":
                rates["mana_per_s"] -= r["amount"] * u
                rates["mana_instant_per_s"] -= r["amount"] * u * r["instant_share"]
            if kind == "life":
                out["life_flask_per_s"] += r["amount"] * u
            for src, dst, share, gradual in also:
                if src == kind:
                    give(dst, r["amount"] * u * share * (1 - r["instant_share"] if gradual else 1))
            if guard.get(kind) and u and i not in effect:
                out["guard"].append((u, r["amount"] * guard[kind], GUARD_S))
        for _, role, arg, v in local[i]:
            if role == "guard" and u:
                out["guard"].append((u, v, r["duration_s"]))
            elif role == "copy":
                give(arg[1], u * v / 100 * amount[arg[0]])
            elif role == "recharge_start":
                out["recharge_start_per_s"] += u
            elif role == "double_armour":
                r["during"]["ArmourPercent"] = r["during"].get("ArmourPercent", 0) + 100
            elif role == "recoup" and not (kind == "charm" and flags & {"no_charms", "oasis"}):
                basis, types, resources = arg
                out["recoup"] += [(basis, types, res, v, "charm" if kind == "charm" else "flask", r["effect_uptime"]) for res in resources]
            elif role == "removes" and kind == arg[0]:
                give(arg[1], -u * v / 100 * r["amount"])
            elif role == "percent":
                out["percent"].append((arg[0], u * v * arg[1]))
            elif role == "also_es" and kind == "life":
                give("energy_shield", u * r["amount"])
            elif role == "charge":
                out["charges"].append((arg, i, int(v) or 1, u))
    if flags & {"no_charms", "oasis"}:  # a worn charm that cannot be used gives no effect
        for r in rows.values():
            if r["kind"] == "charm":
                r.update(unusable=True, buff=[], during={})
    if reduction:
        host = next((r for r in rows.values() if r["kind"] != "charm"), None)
        if host is not None:
            host["during"]["PhysicalDamageReduction"] = host["during"].get("PhysicalDamageReduction", 0) + reduction
    rep["sustain"] = out
    return rep


# --- the timeline --------------------------------------------------------------------------------------------------------------


@dataclass
class Plan:
    """The recovery of the timeline. Rates per second; `over` and `spill`: the parts of `life` that may overflow the maximum, and that go to
    Energy Shield when Life is full."""

    life: float = 0.0
    mana: float = 0.0
    energy_shield: float = 0.0
    over: float = 0.0
    spill: float = 0.0
    recharge: float = 0.0
    delay_s: float = 0.0
    life_recharge: float = 0.0
    recoup: tuple = ()  # (basis, types, resource, fraction)
    recoup_s: dict = field(default_factory=dict)  # {resource: seconds}
    mana_first: dict = field(default_factory=dict)  # {type: share 0..1}
    mana_max: float = 0.0
    guard: tuple = ()  # (uses per second, amount, seconds)
    guard_max: float = float("inf")
    overflow: float = 1.5
    es_max: float | None = None
    missing_life: float = 0.0
    low_life_heal: float = 0.0
    low_life: float = 0.35
    recharge_holds_s: float = 0.0
    leech_gap: tuple = ()  # (resource, leech per second, seconds without it after a hit on a full pool)
    block_over: tuple = ()  # (resource, seconds, recovery per second while it runs)
    block_guard: float = 0.0  # Guard as a fraction of the blocked damage
    uses: tuple = ()  # `player_line.Use`: what the player does in the fight
    stacks: object = None  # `player_line.Stacks`: Armour from the Energy Shield hits remove
    aegis: tuple = (0.0, 0.0, ())  # (damage of hits a barrier takes before every pool, seconds without a hit on it until it is whole again, its types)


@dataclass(frozen=True)
class Met:
    """What the hits meet when the pools hold block and deflection as damage taken (`evaluation.block_score`). blocks: blocks per landing hit,
    active ones included; blocked_share: {type: share of a blocked hit that is prevented}; deflect: (chance, share prevented), 0..1; pools, hit:
    those before block and deflection; blocks_per_s: the rate of the block events; reserve: a pool behind Life that takes only what would be
    fatal and that nothing here refills (Runic Ward)."""

    blocks: float
    blocked_share: dict
    deflect: tuple
    pools: object
    hit: object
    blocks_per_s: float = 0.0
    reserve: float = 0.0


def steady(life=0.0, mana=0.0, energy_shield=0.0, recharge=0.0, delay_s=0.0):
    """The rerun of a timeline that has rates only: f(pools, hit, rules, window, met) -> (timeline, report)."""
    p = Plan(life=float(life), mana=float(mana), energy_shield=float(energy_shield), recharge=float(recharge), delay_s=float(delay_s))
    return lambda pools, hit, rules, window_s, met: (survives(pools, hit, rules, window_s, p, met), {})


def _active(hits, secs, chance, start, end):
    """Seconds between start and end in which at least one of the hits less than `secs` ago was blocked, as an expected value."""
    marks = sorted({start, end, *(h + secs for h in hits if start < h + secs < end)})
    return sum((b - a) * (1 - (1 - chance) ** sum(1 for h in hits if a < h + secs - 1e-12 and h <= a + 1e-12)) for a, b in zip(marks, marks[1:]))


def _take(life, es, mana, guard, damage, shares, bypass=()):
    """One hit on the pools: Guard, Energy Shield, the Mana share, Life, chaos first (as `incoming._reduce`, `bypass` too). Returns the pools and
    {type: damage that left Energy Shield, Mana and Life} and the damage no pool could take."""
    from . import incoming
    reached, overkill, past = {}, 0.0, dict(bypass)
    for kind in reversed(incoming.TYPES):
        rest = damage.get(kind)
        if not rest:
            continue
        if guard > 0:
            used = min(rest, guard)
            guard -= used
            rest -= used
        mult = incoming.CHAOS_ES_MULTIPLIER if kind == "chaos" else 1
        start = rest
        if es > 0:
            used = min(rest * (1 - past[kind] / 100) if kind in past else rest, es / mult)
            es -= used * mult
            rest -= used
        share = shares.get(kind, 0.0)
        if share and mana > 0:
            used = min(rest * share, mana)
            mana -= used
            rest -= used
        if life > 0:
            used = min(rest, life - 1)
            life -= used
            rest -= used
            if rest > 0:
                used = min(rest, life)
                life -= used
                rest -= used
        reached[kind] = start - rest
        overkill += rest
    return life, es, mana, guard, reached, overkill


def prevented(pools, hit, inc):
    """{type: damage of the hit removed by armour, reduction and resistance}, before block and deflection."""
    from . import incoming
    raw = incoming.converted(pools, dict(hit.damage))
    mult = dict(incoming._opt(pools, "taken", ()))
    out = {}
    for k, v in raw.items():
        full = v * inc.crit_effect * (1 - hit.reduced_pct / 100)
        m = mult.get(k, 1)
        out[k] = max(full - inc.taken.get(k, 0) / m, 0) if m else 0  # an immunity (#388) is none of the three
    return out


def survives(pools, hit, rules, window_s, plan, met=None):
    """The hits-to-die timeline of `leech.survives` with a `Plan`: same hits, same pools, same recharge rule. met: a `Met`, for pools that
    hold the block and deflection as damage taken. Returns {"survives", "died_at_s", "life_left", "energy_shield_left", "mana_left",
    "recouped"}."""
    from . import incoming, window as win
    fight = win.of(window_s)
    window_s = fight.end
    block, (dc, de), reserve = 0.0, (0.0, 0.0), 0.0 if met is None else float(met.reserve)
    inc = incoming.taken_per_hit(pools, hit, rules=rules)

    def landing(armour=0):
        """{type: damage} a landing hit does, blocks and has prevented, with `armour` more than the pools hold."""
        nonlocal block, dc, de
        own = replace(pools, armour=pools.armour + armour) if armour else pools
        inc = incoming.taken_per_hit(own, hit, rules=rules)
        taken = {k: v * inc.damage_chance / 100 for k, v in inc.taken.items()}
        taken = {k: v for k, v in taken.items() if v > 0}
        block = inc.block_chance / 100
        dc, de = inc.deflect_chance / 100, incoming._opt(pools, "deflect_effect", 0) / 100
        blocked = {k: v * block * incoming._opt(pools, "block_effect", 100) / 100 for k, v in inc.taken.items()}
        source = (own, hit, inc)
        if met is not None:
            unblocked = replace(met.pools, armour=met.pools.armour + armour) if armour else met.pools
            source = (unblocked, met.hit, incoming.taken_per_hit(unblocked, met.hit, rules=rules))
            blocked = {k: v * met.blocks * met.blocked_share.get(k, 0.0) for k, v in source[2].taken.items()}
            block, (dc, de) = min(met.blocks, 1.0), met.deflect
        stopped = prevented(*source) if any(b == "prevented" for b, *_ in plan.recoup) else {}
        return taken, blocked, {k: v * (1 - block) for k, v in stopped.items()}  # a blocked hit prevents nothing
    gain = tuple(g * (inc.block_chance / 100) for g in incoming._opt(pools, "block_gain", (0, 0, 0)))
    taken, blocked, stopped = landing()
    deflected = dc * (1 - de) / (1 - dc * de) if dc * de < 1 else 0.0
    dt = 1 / (hit.hit_rate * (1 - inc.evade_chance / 100))
    top, es_top = float(pools.life), float(pools.energy_shield)
    if plan.es_max is not None:
        es_top = min(es_top, plan.es_max)
    shares = {k: 1.0 for k in incoming.TYPES} if pools.mana_share else {k: min(max(v, 0.0), 1.0) for k, v in plan.mana_first.items()}
    mana_top = float(pools.mana) if pools.mana_share else plan.mana_max
    life, es, mana = top, es_top, mana_top if any(shares.values()) else 0.0
    if not any(shares.values()):
        mana_top = 0.0
    streams, recouped = [], {r: 0.0 for r in RESOURCES}
    guard, guard_end = 0.0, 0.0
    aegis, aegis_hit = plan.aegis[0], 0.0
    pulses = [[1 / u, 1 / u, min(a, plan.guard_max), d] for u, a, d in plan.guard if u > 0 and a > 0]  # next time, period, amount, seconds
    line = player_line.Line(plan.uses) if plan.uses else None
    grown = []  # [until, Armour] of `plan.stacks`
    heal_ready = 0.0
    quiet = {r: 0.0 for r in RESOURCES}  # no leech of the resource before this time: it was full, a new hit has to land first
    recent, memory = [], max((s for _, s, _ in plan.block_over), default=0.0)

    def buff(now, new, seconds):
        nonlocal guard, guard_end
        if now >= guard_end:
            guard = 0.0
        old, left = guard, max(guard_end - now, 0.0)
        if new >= old:
            guard, guard_end = new, now + seconds
        else:  # the larger buff stays, refreshed in proportion to the discarded one, not beyond its own duration
            guard_end = now + min(left + seconds * new / old, seconds)

    t = last = last_life = 0.0
    short = None  # the Life a loss without a floor would have left

    def recover(life, es, mana, start, end):
        """The three pools at `end` and what the streams gave."""
        nonlocal short
        step = end - start
        got = {r: 0.0 for r in RESOURCES}
        for res, per_s, a, b in streams:
            got[res] += per_s * max(min(b, end) - max(a, start), 0.0)
        given = dict(got)
        if line is not None:
            for res in RESOURCES:
                got[res] += line.given(res, start, end)
        for res, per_s, _ in plan.leech_gap:
            got[res] -= per_s * max(min(end, quiet[res]) - start, 0.0)
        for res, secs, per_s in plan.block_over:
            got[res] += per_s * _active(recent, secs, block, start, end)
        plain = (plan.life - plan.over) * step + got["life"]
        if plan.life_recharge:
            plain += plan.life_recharge * max(end - max(start, last_life + plan.delay_s), 0.0)
        reach = life + plain
        filled = max(life, min(top, reach)) if plain >= 0 else max(reach, min(life, 1.0))
        spare = max(reach - filled, 0.0)
        short = reach if plain < 0 else None
        life = filled
        if plan.over:
            life = max(life, min(plan.overflow * top, life + plan.over * step))
        es_gain = plan.energy_shield * step + got["energy_shield"] + min(spare, plan.spill * step)
        if plan.recharge:
            es_gain += plan.recharge * max(end - max(start, last + plan.delay_s), 0.0)
        es = max(min(es_top, es + es_gain), 0.0)
        if mana_top:
            mana = min(mana_top, max(mana + plan.mana * step + got["mana"], 0.0))
        return (life, es, mana), given

    def advance(life, es, mana, start, end):
        """`recover` from start to end with what the player does on the way."""
        nonlocal last, last_life
        if line is None:
            return recover(life, es, mana, start, end)
        out = {r: 0.0 for r in RESOURCES}
        while True:
            at, kind, i = line.event(start, guard_end)
            stop = min(at, end)
            if stop > start or line.form is not None and life <= 1:
                pools_then, given = recover(life, es, mana, start, stop)
                if line.form is not None and (life <= 1 or short is not None and short <= 1):  # 1 Life ends the form
                    cut = start if life <= 1 else start + (stop - start) * min((life - 1) / (life - short), 1.0)
                    pools_then, given = recover(life, es, mana, start, cut)
                    line.cut(cut)
                    stop, kind = cut, "cut"
                life, es, mana = pools_then
                for r in RESOURCES:
                    out[r] += given[r]
                start = stop
                line.passed(start)
                if kind == "cut":
                    continue
            if at > end + player_line.SAME_S or kind == "none":  # what is ready as a hit lands is ready for it
                return (life, es, mana), out
            if kind == "mark":
                continue
            u = line.uses[i]
            if kind == "start":
                if not line.start(i, at, {"life": life, "energy_shield": es, "mana": mana if mana_top else None}):
                    continue
                parts = u.pays
            if kind == "end" or not u.cast_s:
                line.end(i, at, min((max(life - 1, 0.0) / n for res, n in u.takes if res == "life" and n > life - 1), default=1.0))
                parts = u.takes if kind == "end" else (*u.pays, *u.takes)
                if u.guard:
                    buff(at, min(u.guard[0], plan.guard_max), u.guard[1])
            for res, amount in parts:
                if res == "life":
                    life, last_life = max(life - amount, min(life, 1.0)), at
                elif res == "energy_shield":
                    es, last = max(es - amount, 0.0), at
                elif mana_top:
                    mana = max(mana - amount, 0.0)

    for _ in range(200_000):
        start = t
        t += dt
        # the hit meets the recovery up to its landing; the pools reported are those at the end of the window
        if line is None:
            ended, given = recover(life, es, mana, start, min(t, window_s))
            life, es, mana = ended if t <= window_s else recover(life, es, mana, start, t)[0]
        else:
            ended, given = advance(life, es, mana, start, min(t, window_s))
            life, es, mana = ended if t <= window_s else advance(*ended, window_s, t)[0]
        for r in RESOURCES:
            recouped[r] += given[r]
        streams = [s for s in streams if s[3] > t]
        for p in pulses:
            while p[0] <= t:
                buff(p[0], p[2], p[3])
                p[0] += p[1]
        if guard_end <= t:
            guard = 0.0
        if plan.missing_life and life < top:
            life += (top - life) * min(plan.missing_life, 1.0)
        mana_before = mana
        before = (life, es)
        if grown:
            grown = [g for g in grown if g[0] > t]
            taken, blocked, stopped = landing(int(min(sum(g[1] for g in grown), plan.stacks.most) * plan.stacks.scale))
        met_by = taken
        if plan.aegis[0]:
            if aegis < plan.aegis[0] and t - aegis_hit >= plan.aegis[1]:
                aegis = plan.aegis[0]
            met_by = dict(taken)
            for kind in plan.aegis[2]:
                used = min(met_by.get(kind, 0.0), aegis)
                if used > 0:
                    aegis, aegis_hit, met_by[kind] = aegis - used, t, met_by[kind] - used
        total, es, mana, guard, reached, overkill = _take(life + reserve, es, mana, guard, met_by, shares, incoming._opt(pools, "bypass", ()))
        life, reserve = (max(total - reserve, 0.0), min(reserve, total)) if reserve else (total, 0.0)
        if guard <= 0 and line is not None:
            guard_end = min(guard_end, t)
        if plan.stacks is not None and before[1] > es:
            grown.append([t + plan.stacks.seconds, (before[1] - es) * plan.stacks.percent / 100])
        if total <= 0 and fight.dies(win.death(t, dt, overkill, taken)):
            return _end(False, fight.shown(t), 0.0, es, mana, recouped, line)
        if total <= 0 or t >= window_s:
            return _end(True, None, *ended, recouped, line)
        if (life, es) != before:
            ready = last + plan.delay_s
            if not (plan.recharge_holds_s and ready <= t <= ready + plan.recharge_holds_s):
                last = t
        if life != before[0]:
            last_life = t
        for basis, types, res, share in plan.recoup:
            source = stopped if basis == "prevented" else blocked if basis == "blocked" else reached
            total = sum(source.get(k, 0.0) for k in types) * share * (deflected if basis == "deflected" else 1.0)
            if total > 0:
                streams.append((res, total / plan.recoup_s[res], t, t + plan.recoup_s[res]))
        if plan.low_life_heal and life <= plan.low_life * top and t >= heal_ready:
            streams.append(("life", plan.low_life_heal * top / 10, t, t + 10))
            heal_ready = t + 30
        for res, _, gap in plan.leech_gap:
            was, now, full = {"life": (before[0], life, top), "energy_shield": (before[1], es, es_top), "mana": (mana_before, mana, mana_top)}[res]
            if was >= full > now:
                quiet[res] = t + gap
        if plan.block_guard and block:
            buff(t, min(plan.block_guard * sum(blocked.values()), plan.guard_max), GUARD_S)
        if memory:
            recent = [h for h in recent if h > t - memory] + [t]
        if any(gain):
            life = max(life, min(top, life + gain[0]))
            es = min(es_top, es + gain[2])
            if mana_top:
                mana = min(mana_top, mana + gain[1])
    return _end(True, None, life, es, mana, recouped, line)


def _end(ok, at, life, es, mana, recouped, line=None):
    return {"survives": ok, "died_at_s": at, "life_left": life, "energy_shield_left": es, "mana_left": mana, "recouped": recouped,
            **({} if line is None else {"done": [list(x) for x in line.done]})}


def leech_cast(rep, inp, target, percent, maximum_life, casts_per_s, recovery):
    """Recovery per second a leech of `percent` of maximum Life per spell cast adds to the hits' leech in `rep`. The amount is whole
    (0x271cd00, 0x271ced0), takes the increases of leech amount and no monster resistance, and runs as one instance: of the two streams over time
    the larger recovers, the instant shares add."""
    from . import leech as model
    rules = rep["rules"]
    amount = math.floor(maximum_life * percent / 100 * max(1 + float(model.amount_increase(rules, inp, target)) / 100, 0.0) + 0.5)
    instant = min(max(float(inp["instant"]["life"]) / 100, 0.0), 1.0)
    seconds = model.duration_s(rules, inp, target)
    over = amount * (1 - instant) / seconds * min(seconds * casts_per_s, 1.0) * recovery
    return max(over - rep["leech"].get(target, {}).get("over_time_rate", 0.0), 0.0) + amount * instant * casts_per_s


def plan(t, rep, rates, maxima, armour, rules, regen, event_rates, flask=None, active=True, flags=frozenset(), power=1.0):
    """The `Plan` of a build: t (`Terms`, after `leech.report(adjust=)`), rep (that report), rates ({life, mana, energy_shield} per second with
    the flasks), maxima ({life, mana, energy_shield}), regen (the leech snapshot's constants), event_rates {event: per second}, flask
    (`flask_report()["sustain"]`), active (`Build.flask_active`, None: each effect at its own uptime). Returns (Plan, report)."""
    from . import flasks
    inp = t.inputs
    pact = inp["vaal_pact"]
    rec = {r: max(1 + float(inp["recovery_inc"][r]) / 100, 0.0) for r in RESOURCES}
    if "mana_recovery_halved" in flags:
        rec["mana"] *= 0.5
    out = {r: float(rates[r]) for r in RESOURCES}
    # regeneration rows this model changes: "more", none inherent, moved to Energy Shield
    life_regen = rep["regeneration"]["life"]["per_second"]
    mana_regen = rep["regeneration"]["mana"]["per_second"]
    new_life = life_regen * t.regen_more["life"]
    new_mana = mana_regen
    if "no_inherent_mana" in t.flags:
        m = rep["regeneration"]["mana"]
        inherent = maxima["mana"] * regen["mana_per_minute_percent"] / 6000
        new_mana = max(mana_regen - (inherent * (1 + m["increase"] / 100) * m["more"] if mana_regen else 0.0), 0.0)
    new_mana *= t.regen_more["mana"]
    es_regen = t.es_regen / 60 * rec["energy_shield"]
    if "regen_to_es" in t.flags:
        es_regen += new_life
        new_life = 0.0
    out["life"] += new_life - life_regen
    out["mana"] += new_mana - mana_regen
    leech = {r: rep["leech"].get(r, {}).get("rate", 0.0) for r in RESOURCES}
    if t.leech_off:
        for r in RESOURCES:
            out[r] -= leech[r] * t.leech_off
            leech[r] *= 1 - t.leech_off
    if t.leech_cast and event_rates.get("cast"):
        target = inp["convert"].get("life", "life")
        gained = 0.0 if target in inp["cannot"] else leech_cast(rep, inp, target, t.leech_cast, maxima["life"], event_rates["cast"], rec[target])
        gained *= 1 - t.leech_off
        out[target] += gained
        leech[target] += gained
    if "mana_leech_also_es" in t.flags:
        out["energy_shield"] += leech["mana"]
    # recovery per event
    kill = {r: rep["on_kill"][r] for r in RESOURCES}
    twice = 2.0 if "kill_twice" in t.flags else 1.0
    for r in RESOURCES:
        out[r] += kill[r] * (twice - 1)
    per_event = {r: 0.0 for r in RESOURCES}
    for event, res, unit, v in t.events:
        amount = {"flat": v, "percent": maxima[res] * v / 100, "-percent": -maxima[res] * v / 100, "tenth": maxima[res] * 0.1 * v / 100}[unit]
        if res == "life" and pact and amount > 0:
            continue
        per_event[res] += amount * event_rates.get(event, 0.0) * (twice if event in ("kill", "crit_kill") else 1.0)
    f = flask or {"energy_shield_per_s": 0.0, "percent": (), "guard": (), "recoup": (), "recharge_start_per_s": 0.0, "life_flask_per_s": 0.0,
                  "flags": ()}
    for res, pct_per_s in f["percent"]:
        per_event[res] += maxima[res] * pct_per_s / 100
    for r in RESOURCES:
        out[r] += per_event[r]
    out["energy_shield"] += f["energy_shield_per_s"]
    # recharge
    g = rep["regeneration"]["energy_shield"]
    faster = float(inp["delay_faster"])
    base_delay = (t.delay_override or regen["es_recharge_delay_ms"]) / 1000
    delay = float("inf") if faster <= -100 else max(base_delay - g["sooner_s"], 0) / (1 + faster / 100)
    chances = {}
    for e, p in t.recharge_start:
        chances[e] = min(chances.get(e, 0.0) + p, 1.0)  # one event starts the recharge once
    starts = sum(event_rates.get(e, 0.0) * p for e, p in chances.items()) + f["recharge_start_per_s"]
    if starts > 0:
        delay = (1 - math.exp(-starts * delay)) / starts if delay < float("inf") else 1 / starts
    recharge = g["per_second"] if maxima["energy_shield"] else 0.0
    life_recharge = 0.0
    if t.flags & {"life_recharge", "life_recharge_instead"} and not pact:
        life_recharge = maxima["life"] * rules["life_recharge_percent_per_s"] / 100 * max(1 + float(inp["recharge_inc"] + inp["recovery_inc"]["life"]) / 100, 0)
    if t.flags & {"life_recharge_instead", "zealots_oath", "scarred_faith"}:
        recharge = 0.0
    if delay == float("inf"):
        delay, recharge, life_recharge = 0.0, 0.0, 0.0
    # recoup
    rows = [(b, ty, r, v / 100) for b, ty, r, v in t.recoup]
    for basis, types, res, v, kind, uptime in f["recoup"]:
        rows.append((basis, types, res, v / 100 * (uptime if active is None else flasks._share(active, kind))))
    if "recoup_also_es" in t.flags:
        rows += [(b, ty, "energy_shield", v) for b, ty, r, v in rows if r == "life"]
    if "scarred_faith" in t.flags:
        rows.append(("prevented", ("physical",), "energy_shield", rules["scarred_faith_percent_per_power"] / 100 * power))
        es_regen = 0.0
    out["energy_shield"] += es_regen
    rows = [(b, ty, r, v * rec[r]) for b, ty, r, v in rows if v and not (r == "life" and pact)]
    chance = min(t.recoup_chance, 100) / 100 * t.recoup_chance_speed
    seconds = {r: rules["recoup_s"] / max(1 + (t.recoup_speed + (chance if r != "energy_shield" else 0.0)) / 100, 0.01) for r in RESOURCES}
    over = ((leech["life"] if "leech_overflow" in t.flags else 0.0) + (new_life if "regen_overflow" in t.flags else 0.0)
            + (f["life_flask_per_s"] if "flask_overflow" in f["flags"] else 0.0))
    spill = ((new_life if "zealots_oath" in t.flags and "regen_overflow" not in t.flags else 0.0)
             + (leech["life"] if "leech_excess_es" in t.flags and "leech_overflow" not in t.flags else 0.0))
    # Leech of a resource is removed when its pool fills (glossary): after a hit on a full pool it is back once one of the build's hits lands,
    # half an interval later on average. Life leech that overflows, spills to Energy Shield or is kept by a stat is not removed.
    stays = pact or t.flags & {"leech_stays", "leech_overflow", "leech_excess_es"}
    every = 1 / rep["hit_rate"] if rep["hit_rate"] > 0 else 0.0
    gap = tuple((r, leech[r], every / 2) for r in RESOURCES if leech[r] > 0 and every and not (r == "life" and stays))
    over_block = tuple((r, float(secs), armour * v / 100 / secs * rec[r]) for r, secs, v in t.block_over if not (r == "life" and pact))
    p = Plan(leech_gap=gap, block_over=over_block, block_guard=t.block_guard / 100, life=out["life"], mana=out["mana"], energy_shield=out["energy_shield"], over=over, spill=spill, recharge=recharge, delay_s=delay,
             life_recharge=life_recharge, recoup=tuple(rows), recoup_s=seconds,
             mana_first={k: v / 100 for k, v in t.mana_first.items()}, mana_max=float(maxima["mana"]), guard=tuple(f["guard"]),
             guard_max=rules["guard_max_life_percent"] / 100 * maxima["life"], overflow=rules["overflow"],
             es_max=float(armour) if "scarred_faith" in t.flags else None, missing_life=t.missing_life / 100, low_life_heal=t.low_life_heal / 100,
             low_life=rules["low_life_percent"] / 100, recharge_holds_s=float(rules["recently_s"]) if "recharge_holds" in t.flags else 0.0)
    report = {"schema": SCHEMA, "recoup": [{"basis": b, "types": list(ty), "resource": r, "percent": v * 100} for b, ty, r, v in rows],
              "recoup_seconds": seconds, "per_event": per_event, "life_regeneration_per_s": new_life, "mana_regeneration_per_s": new_mana,
              "energy_shield_regeneration_per_s": es_regen, "life_recharge_per_s": life_recharge, "recharge_starts_per_s": starts,
              "overflow_per_s": over, "excess_to_energy_shield_per_s": spill, "mana_first_percent": dict(t.mana_first),
              "leech_removed_when_full": [list(x) for x in gap], "on_block": [list(x) for x in over_block],
              "guard": [list(x) for x in p.guard], "flags": sorted(t.flags),
              "read": [list(x) for x in sorted(set(t.read))]}
    return p, report


# --- coverage ------------------------------------------------------------------------------------------------------------------

MANA_ONLY = "read; Mana reaches the survival only while damage is taken from Mana first"
KILLS = "needs a declared kill rate (Scenario.kill_rate) or derive_kills"
MANA_MODEL = "the condition is derived only with the opt-in mana model (ClientScorer(mana=True))"
_CASE = {"blocked": "read; needs a hit that can be blocked: a source in the enemy profile, or score_block with this model on (a second opt-in)",
         "vampiric": "the Life leech of a boosted strike is read, its more Physical Damage is not in the hit",
         "deflected": "read; only a hit that declares its source can be deflected, the profile hit is plain",
         "uptime": "changes only the uptimes of score_uptime", "charges": "read only by score_uptime with a charge model",
         "flask_mana": "read; Mana charges reach the score only through Mana"}


def _status(wording):
    """("modeled" | "modeled_declared" | None) of a wording: None when no path evaluates it."""
    from . import conditions
    from . import uptime
    if wording in LIFE_STATES:  # one weight for the whole timeline, which does not evaluate the condition from its own Life
        return "modeled_declared"
    if not wording or wording in STATIC or wording in COMPLEMENT:
        return "modeled"
    info = uptime.classify(wording, 4)
    if info is None:
        return None
    return "modeled_declared" if conditions.scenario_only(info) else "modeled"


def _needs_mana_model(wording):
    from . import condition_states, uptime
    info = uptime.classify(wording, 4) if wording else None
    return info is not None and info[0] == "derived" and condition_states.needs_mana_model(info)


def _case(stat, spec):
    """The reason a stat is read only in a case, or ""."""
    role, args = spec[0], spec[1]
    if role in ("event", "recharge_start") and args[0] in ("kill", "crit_kill", "corpse_3s") or args == ("kill_twice",):
        return KILLS
    if role == "recoup":
        return _CASE[args[0]] if args[0] in ("deflected", "blocked") else MANA_ONLY if args[2] == ("mana",) else ""
    if role in ("regen_inc", "regen_more", "regen_flat", "regen_percent", "recovery_inc", "leech_inc") and args[0] == "mana":
        return MANA_ONLY
    if role in ("block_over", "block_guard") or role in ("event", "recharge_start") and args[0] == "block":
        return _CASE["blocked"]
    if role == "vampiric":
        return _CASE["vampiric"]
    if role == "event":
        return MANA_ONLY if args[1] == "mana" else ""
    if role == "flag" and args[0] in ("life_regen_inc_to_mana", "no_inherent_mana"):
        return MANA_ONLY
    return ""


def _kind(spec):
    """The kind of skill a stat of VOCAB names (`skill_kinds`), None: every skill. The client has Mana leech, and leech of other damage types,
    for attacks only."""
    role, args, wording = spec
    if role in ("leech_when", "leech_chaos") or args == ("mana_leech_also_es",):
        return "Attack"
    return "spell" if role == "leech_cast" or role == "event" and args[0] == "cast" else "Channel" if wording == CHANNELLING else None


_MANA_FLASK = {"additive_modifiers_to_mana_regeneration_also_apply_to_mana_flask_recovery_amount", "the_eternal_spark_flask_mana_to_recover_+%_final",
               "mana_flask_recovery_is_instant_while_on_low_mana", "gain_X_mana_flask_charges_on_using_corpse", "life_recovery_from_flasks_also_recovers_mana_%"}
_MANA_LOCAL = {"unique_local_flask_recovers_no_mana", "charm_recover_mana_equal_to_x%_of_life_flask_recovery_amount",
               "local_flask_removes_%_of_life_recovery_from_mana_on_use", "local_unique_flask_recover_all_mana_on_use"}
_UPTIME_ONLY = {"recharge_flasks_on_crit", "gain_flask_charge_on_crit_chance_%_while_at_maximum_frenzy_charges", "life_flask_recovery_is_instant",
                "life_flask_recovery_is_instant_while_on_low_life"}
_CORPSE = {"gain_X_life_flask_charges_on_using_corpse"}


def claims(own=False, kinds=None):
    """{stat id: (status, reader, reason)} for the coverage map. kinds: `skill_kinds.counts` with "Attack". own=True: the lines of a flask or charm (`FLASK_LOCAL`, and the
    `combat.flasks` lines on item-domain mods), else the stats of the rest of the build."""
    from . import flasks, skill_kinds
    out = {}
    if own:
        for s, reader in flasks.claims(True).items():
            if s not in flasks.GLOBAL and is_flask_line(s):
                out[s] = ("modeled", reader, "")
        for s, (reader, why) in flasks.partial_claims(True).items():
            if s not in flasks.GLOBAL and is_flask_line(s):
                out[s] = ("partial", reader, why)
        for s, (role, _) in FLASK_LOCAL.items():
            why = MANA_ONLY if s in _MANA_LOCAL else _CASE["charges"] if role == "charge" else ""
            out[s] = ("partial" if why else "modeled", READER, why)
        return out
    for table, case in ((VOCAB, _case), (FLASK_GLOBAL, lambda s, spec: _CASE["uptime"] if s in _UPTIME_ONLY else flasks.INSTANT_SHARE if spec[0] == "instant" else MANA_ONLY if s in _MANA_FLASK else "")):
        for s, spec in table.items():
            status = _status(spec[2])
            if status is None:
                continue
            why = case(s, spec) or (MANA_MODEL if _needs_mana_model(spec[2]) else "")
            got = skill_kinds.claim(_kind(spec) if table is VOCAB else None, kinds, "partial" if why else "modeled_declared" if s in _CORPSE else status, why)
            if got:
                out[s] = (got[0], READER, got[1])
    # `combat.leech` needs a declared kill rate; the averaged survival also takes the derived one.
    from ..catalog.leech import VOCAB as LEECH
    for s, spec in LEECH.items():
        if spec[0] in ("kill", "kill_pct", "kill_level"):
            out[s] = ("partial", READER, KILLS)
    return out
