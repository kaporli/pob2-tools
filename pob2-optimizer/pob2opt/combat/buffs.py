"""Buffs and persistent effects of skills as hit inputs (#320, opt-in; scoring side only).

`resolve` reads the skills a build keeps up (`BuffSkill`) against a `catalog.skill_buffs` snapshot and returns what changes the hit:
rows for the character (the buff's stats worded by the client, read by the same grammar as passives and supports), gain-as rows, and
resistance points taken off the enemy. `states` gives the uptime of each buff from `combat.uptime`. The hit model is unchanged:
`HitRequest.buffs` carries the result and `DamageReplay` adds it to the rows it already has.

Model choices (also in docs/specs/skill-buffs.md):
1. A buff statement is a stat of the skill or of a support on it whose client text starts with a buff phrase ("Aura grants ...",
   "Curse inflicts ...", "Deal ...") or ends with "while a Supported Skill is active". The phrase says who gets it; the ending is the
   uptime of the buff skill, not a condition of the hit. Any other stat of the skill is listed as unread.
2. A support applies to a buff skill when the client's allowed and excluded skill types of the support admit the skill's types.
3. Magnitude: an aura or banner statement is scaled by (100 + aura effect increases) / 100, a curse by the curse effect increases, the
   Blasphemy support's final effect and the client's less curse effect by enemy rarity. A scaled row is a whole percent (rounded half up).
   Resistance taken off an enemy is a whole point (rounded half up).
4. Flames of Chayula: the client says each Purple Flame gives a percent of damage as extra Chaos, scaled by the effect of Remnants,
   for a number of seconds, up to a number of flames. The caller declares the flames held (the client maximum when not declared), or
   a pickup rate from which the count is a capped Poisson count over the buff duration. The percent of one flame is a whole percent
   (rounded down); the effect of Remnants is the skill's own level stat, the supports', and the build's.
5. A persistent skill is on while it is active (uptime 1). A timed buff (a banner) is on for its client duration after each use:
   uptime = 1 - exp(-uses per second x duration), uses per second declared. Several buffs are independent.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, replace
from fractions import Fraction

from ..catalog import client_stats, skill_buffs, stat_text
from ..catalog.hit_supports import _matches
from . import uptime as up
from .modifiers import rnd

SCHEMA = "combat.buffs/1"
SUFFIX = "+buffs"
RESISTS = {"FireResist": "fire", "ColdResist": "cold", "LightningResist": "lightning", "ChaosResist": "chaos"}
DURATION = "base_skill_effect_duration"
TAIL_NOTE = "uptime of the buff skill"
RARITIES = ("Normal",) + skill_buffs.RARITIES


@dataclass(frozen=True)
class BuffSkill:
    """A buff or persistent skill the build keeps up.

    effect, level: the client granted effect id and gem level. supports: ((support effect id, level), ...) socketed in it.
    stacks: held stacks of a stacking buff (Flames of Chayula), declared; at most the client maximum. collect: the share (0..1) of the
    client's supply of purple Flames the player collects; the stacks are then a count from `combat.uptime`; more than 1 is refused
    (the client's spawn interval is the ceiling). With neither, all of the supply is collected. uptime: a declared share of time on
    (0..1), None for always on. rate: uses per second of a timed buff (banner); the uptime then comes from `combat.uptime`. At most one
    of stacks, collect, uptime, rate."""

    effect: str
    level: int
    supports: tuple = ()
    stacks: int | None = None
    uptime: float | None = None
    rate: float | None = None
    collect: float | None = None
    expiry: str = "independent"
    quality: int = 0  # of the gem; only the skills of `combat.held_buffs.QUALITY_READ` have it read, for the others it is refused

    def __post_init__(self):
        if not isinstance(self.effect, str) or type(self.level) is not int or self.level < 1:
            raise ValueError("a buff skill needs an effect id and a level of at least 1")
        if not isinstance(self.supports, tuple) or not all(isinstance(s, tuple) and len(s) == 2 and isinstance(s[0], str)
                                                           and type(s[1]) is int and s[1] >= 1 for s in self.supports):
            raise ValueError("supports: ((effect id, level), ...)")
        if sum(x is not None for x in (self.stacks, self.uptime, self.rate, self.collect)) > 1:
            raise ValueError("declare at most one of stacks, collect, uptime and rate")
        if self.stacks is not None and (type(self.stacks) is not int or self.stacks < 0):
            raise ValueError("stacks must be a nonnegative int")
        if self.collect is not None and (isinstance(self.collect, bool) or not isinstance(self.collect, (int, float))
                                          or not 0 <= self.collect <= 1):
            raise ValueError("collect is a share of the client's flame supply, 0..1: more is above the client ceiling")
        if type(self.quality) is not int or self.quality < 0:
            raise ValueError("quality must be a whole number of at least 0")
        for name in ("uptime", "rate"):
            v = getattr(self, name)
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0):
                raise ValueError(f"{name} must be a nonnegative number")
        if self.uptime is not None and self.uptime > 1:
            raise ValueError("uptime must be in 0..1")
        if self.expiry not in up.EXPIRY:
            raise ValueError(f"expiry must be one of {up.EXPIRY}")


@dataclass(frozen=True)
class Applied:
    """What the buffs change in one hit. rows: character rows (the shape of `client_stats.rows`, source `buff:<skill>[:<support>]`);
    gain: ((conversion row name, whole percent), ...); enemy: ((resistance type, points taken off), ...); report: what was read, what
    was not, and why."""

    rows: tuple = ()
    gain: tuple = ()
    enemy: tuple = ()
    report: tuple = ()

    def __bool__(self):
        return bool(self.rows or self.gain or self.enemy)


def _levels(sets, level, what):
    """{stat: value} of every stat set of a skill or support at `level` (constants first)."""
    out = {}
    for s in sets:
        out.update(s["constants"])
        row = s["levels"].get(str(level))
        if row is None and s["levels"]:
            raise ValueError(f"{what} has no level {level}")
        out.update(row or {})
    return out


def _normal(entry, lex):
    """(entry without the buff phrase, target, tail?) of a stat text that is a buff statement, else None."""
    shown = [v for v in entry["variants"] if "table_only" not in v["modes"]]
    if not shown:
        return None
    target, tail = None, False
    out = copy.deepcopy(entry)
    out["variants"] = [v for v in out["variants"] if "table_only" not in v["modes"]]
    for v in out["variants"]:
        text = stat_text.clean(v["text"])
        for phrase, who in lex["prefixes"].items():
            if text.lower().startswith(phrase + " "):
                text, target = text[len(phrase) + 1:], who
        for end in lex["active_tails"]:
            if text.lower().endswith(" " + end):
                text, tail = text[:-len(end) - 1].rstrip(), True
        v["text"] = text
    if target is None and not tail:
        return None
    return out, target or "self", tail


def _text(snap, path, stat):
    for p in (path, *client_stats.SUPPORT_FILES.values(), *skill_buffs.GENERIC):
        entry = snap["text"].get(p, {}).get(stat)
        if entry:
            return entry
    return None


def _rows(snap, lex, source, path, stats, scale, notes, self_scale=None):
    """(character rows, enemy points {type: Fraction}) of the buff statements in `stats`; `scale` multiplies a magnitude. self_scale: the
    factor of the rows on the character when it differs (the effect of buffs on you, #351 opt-in), else `scale`."""
    own = scale if self_scale is None else self_scale
    rows, enemy = [], {}
    for stat, value in stats.items():
        entry = _text(snap, path, stat)
        if entry is None:
            continue
        got = _normal(entry, lex)
        if got is None:
            continue
        entry2, target, tail = got
        meta = snap["stats"].get(stat)
        res = client_stats.derive(stat, meta, entry2, client_stats.lexicon(1)) if meta else None
        if not res or not res["templates"]:
            notes.append({"source": source, "stat": stat, "value": value, "read": False,
                          "why": (res or {}).get("reason") or "stat not in the snapshot"})
            continue
        for row in client_stats.rows(stat, value, source, res):
            if target == "enemy":
                if row["name"] in RESISTS and row["kind"] == "BASE" and not row["requires"]:
                    points = rnd(-Fraction(row["value"]) * scale)
                    enemy[RESISTS[row["name"]]] = enemy.get(RESISTS[row["name"]], Fraction(0)) + points
                    notes.append({"source": source, "stat": stat, "value": value, "read": True, "target": "enemy",
                                  "row": row["name"], "kind": row["kind"], "applied": int(points)})
                else:
                    notes.append({"source": source, "stat": stat, "value": value, "read": False,
                                  "why": f"enemy effect {row['name']} {row['kind']} is not modelled"})
                continue
            if row["kind"] in ("INC", "MORE", "BASE") and own != 1:
                row["value"] = int(rnd(Fraction(row["value"]) * own))
            if tail:
                row["uptime_source"] = TAIL_NOTE
            notes.append({"source": source, "stat": stat, "value": value, "read": "unapplied" not in row, "target": "self",
                          "row": row["name"], "kind": row["kind"], "applied": row["value"], "requires": list(row["requires"]),
                          **({"why": row["unapplied"]} if "unapplied" in row else {})})
            rows.append(row)
    return rows, enemy


def _unread(skill, stats, snap, source, notes, handled=()):
    """Stats of the skill no statement read, for the report (with their client text when it has one). handled: read by a rule of their own."""
    for stat in stats:
        if stat in handled or any(n.get("stat") == stat and n.get("source") == source for n in notes):
            continue
        notes.append({"source": source, "stat": stat, "value": stats[stat], "read": False,
                      "why": "not a buff statement (no buff phrase in its client text)" if _text(snap, skill["csd"], stat)
                      else "no client text"})


def parameters(raw, stats_by_source, names):
    """Sum of the named stats over the skill's own stats, its supports' and the build's raw stats."""
    total = 0
    for name in names:
        total += sum(s.get(name, 0) for s in stats_by_source) + sum(v for _, st, v in raw if st == name)
    return total


def flame_supply(snap, b, own, everyone, raw):
    """The Flames of Chayula supply of one skill from the client, or None when the skill has none.

    Per second: 1000 / the spawn interval of the level, times (1 + the additional remnant chance), times the purple share. The share is 1
    when a stat makes every flame purple, 0 when one makes them all blue or red; otherwise the client names three colours and gives no
    split (searched: the skill and support stat sets, all stat descriptions, KeywordPopups, ClientStrings, Character.ot), so the engine
    takes an equal third (model choice). A pickup that duplicates its result adds one more stack with that chance. 'Effect and Duration
    on You is Doubled' doubles both. mean_stacks_ceiling: stacks held on average when every purple flame is collected (supply x
    duration x (1 + duplicate chance))."""
    f = snap.get("flames")
    lex = skill_buffs.lexicon()["flames"]
    if not f or f["stat"] not in own:
        return None
    spawn = own.get(lex["spawn_rate"])
    if not spawn:
        raise ValueError(f"{b.effect}: the client states no flame spawn interval at level {b.level}")
    additional = parameters(raw, everyone, lex["additional"])
    duplicate = min(max(parameters(raw, everyone, lex["duplicate"]), 0), 100)
    only = {c: parameters(raw, everyone, [stat]) for c, stat in lex["only"].items()}
    if only["Purple"] > 0:
        share, basis = Fraction(1), "every flame is purple (client stat)"
    elif only["Blue"] > 0 or only["Red"] > 0:
        share, basis = Fraction(0), "every flame is blue or red (client stat)"
    else:
        share, basis = Fraction(1, len(f["colours"])), "equal split of the client's three colours (model choice: the client gives no split)"
    doubled = parameters(raw, everyone, [lex["doubled"]]) > 0
    supply = Fraction(1000, spawn) * (100 + additional) / 100
    duration = f["duration_s"] * (2 if doubled else 1)
    rate = supply * share
    return {"supply_per_s": float(supply), "purple_share": float(share), "purple_share_basis": basis, "purple_per_s": float(rate),
            "spawn_interval_ms": spawn, "additional_remnant_chance": additional, "duplicate_chance": duplicate, "doubled": doubled,
            "duration_s": duration, "mean_stacks_ceiling": float(rate * duration * (100 + duplicate) / 100), "rate": rate,
            "duplicate": Fraction(duplicate, 100)}


def resolve(snap, buffs, raw=(), rarity="Normal", enemy_level=None, curses=(), effect_on_self=None):
    """The `Applied` of buff skills `buffs` against snapshot `snap`.

    raw: [(source, stat id, value)] the build has (`mana_model.raw_stats`): they size remnant and curse effect and the curse limit.
    rarity: the enemy's rarity ("Normal", "Magic", "Rare", "Unique"), which the client says lessens curses. enemy_level: the enemy's
    level, against a curse's level cap. curses: the effect ids of the curses to apply when the build has more than the limit allows
    (else the strongest by resistance taken off). effect_on_self: (factor, increase) of "increased effect of Buffs on you" (#351, opt-in
    `combat.aura_effects`): it multiplies the rows a buff skill that is not a curse gives the character; None leaves them as they were."""
    lex = skill_buffs.lexicon()
    if rarity not in RARITIES:
        raise ValueError(f"rarity must be one of {RARITIES}")
    if enemy_level is not None and (type(enemy_level) is not int or enemy_level < 1):
        raise ValueError("enemy_level must be a positive int")
    rows, enemy, gain, report = [], {}, [], []
    cursed = []  # (buff, report entry, resistance points, exempt from the limit, stat sources)
    seen = set()
    for b in buffs:
        if not isinstance(b, BuffSkill):
            raise TypeError("buffs must be BuffSkill values")
        skill = snap["skills"].get(b.effect)
        if skill is None:
            raise ValueError(f"{b.effect}: not a buff skill in the client snapshot")
        if b.effect in seen:
            raise ValueError(f"{b.effect}: listed twice")
        seen.add(b.effect)
        own = _levels(skill["sets"], b.level, b.effect)
        sup = []
        for sid, slevel in b.supports:
            s = snap["supports"].get(sid)
            if s is None:
                raise ValueError(f"{sid}: not a support of buff skills in the client snapshot")
            if not _matches(s["allowed"], s["excluded"], set(skill["types"]), sid):
                raise ValueError(f"{sid} does not support {b.effect}: the client's skill types do not admit it")
            sup.append((sid, _levels(s["sets"], slevel, sid)))
        kinds = set(skill["types"])
        everyone = [own] + [st for _, st in sup]
        entry = {"skill": b.effect, "level": b.level, "types": skill["types"], "supports": [s for s, _ in sup],
                 "buff_definitions": [d["id"] for d in skill["buffs"]], "statements": []}
        scale = Fraction(1)
        if "AppliesCurse" in kinds:
            inc = parameters(raw, everyone, lex["effect_stats"]["inc"]["AppliesCurse"])
            more_stats = [st.get(n, 0) for st in everyone for n in lex["effect_stats"]["more"]["AppliesCurse"]]
            scale = Fraction(max(100 + inc, 0), 100)
            for m in more_stats:
                scale *= Fraction(max(100 + m, 0), 100)
            if rarity != "Normal":
                scale *= Fraction(100 - snap["curse_rarity"][rarity], 100)
            entry["curse_effect"] = {"increased": inc, "more": more_stats, "rarity": rarity,
                                     "less_for_rarity": snap["curse_rarity"].get(rarity, 0), "scale": str(scale)}
        elif kinds & {"Aura", "Banner"}:
            names = lex["effect_stats"]["inc"]["Banner" if "Banner" in kinds else "Aura"] + lex["effect_stats"]["inc_by_skill"].get(b.effect, [])
            inc = parameters(raw, everyone, names)
            scale = Fraction(max(100 + inc, 0), 100)
            entry["aura_effect"] = {"increased": inc, "scale": str(scale)}
        mine = None
        if effect_on_self is not None and "AppliesCurse" not in kinds:
            mine = scale * effect_on_self[0]
            entry["effect_on_self"] = {"increased": effect_on_self[1], "scale": str(effect_on_self[0])}
        got, hit = _rows(snap, lex, f"buff:{b.effect}", skill["csd"], own, scale, entry["statements"], mine)
        flames = flame_supply(snap, b, own, everyone, raw)
        _unread(skill, own, snap, f"buff:{b.effect}", entry["statements"],
                (snap["flames"]["stat"], lex["flames"]["spawn_rate"], *lex["flames"]["effect"]) if flames else ())
        rows += got
        for sid, st in sup:
            more_rows, more_hit = _rows(snap, lex, f"buff:{b.effect}:{sid}", skill["csd"], st, Fraction(1), entry["statements"],
                                        None if mine is None else effect_on_self[0])
            rows += more_rows
            for k, v in more_hit.items():
                hit[k] = hit.get(k, Fraction(0)) + v
        if "AppliesCurse" in kinds:
            cap = own.get(lex["curse"]["level_cap"], 0)
            entry["level_cap"] = {"cap": cap, "enemy_level": enemy_level,
                                  "meaning": "0 is no cap (the client lists 0 from gem level 18; the stat has no text)"}
            if cap > 0 and enemy_level is None:
                raise ValueError(f"{b.effect} does not apply to enemies above level {cap}: declare enemy_level")
            if cap > 0 and enemy_level > cap:
                entry["applied"] = False
                entry["not_applied_because"] = f"enemy level {enemy_level} is above the curse's level cap {cap}"
                hit = {}
            # The client keeps the flag as an implicit stat of the support's stat set (#368); a worn mod gives it to every curse.
            flags = {n for x in (skill, *(snap["supports"][sid] for sid, _ in b.supports)) for s in x["sets"] for n in s.get("implicit", ())}
            exempt = (any(st.get(n, 0) for st in everyone for n in lex["curse"]["ignore"]) or bool(flags & set(lex["curse"]["ignore"]))
                      or any(v for _, n, v in raw if n in lex["curse"]["ignore"]))
            entry["ignores_curse_limit"] = exempt
            cursed.append((b, entry, hit, exempt, everyone))
        else:
            for k, v in hit.items():
                enemy[k] = enemy.get(k, Fraction(0)) + v
        if flames:
            f = snap["flames"]
            effect = parameters(raw, everyone, lex["flames"]["effect"])
            per = max(f["per_flame"] * (100 + effect) // 100, 0) * (2 if flames["doubled"] else 1)
            ceiling = int(Fraction(flames["mean_stacks_ceiling"]).limit_denominator(10 ** 6))
            if b.collect is not None:
                held = min(f["maximum"], int(Fraction(flames["mean_stacks_ceiling"]).limit_denominator(10 ** 6) * Fraction(b.collect).limit_denominator(10 ** 6)))
                basis = "client supply ceiling x declared share collected (floor of the mean)"
            elif b.stacks is not None:
                if b.stacks > f["maximum"]:
                    raise ValueError(f"{b.effect}: at most {f['maximum']} stacks")
                held, basis = b.stacks, "declared"
            else:
                held, basis = min(f["maximum"], ceiling), "client supply ceiling, all collected (floor of the mean)"
            gain.append(("DamageGainAsChaos", per * held))
            entry["flames"] = {**{k: v for k, v in flames.items() if k not in ("rate", "duplicate")}, "per_flame_percent": per,
                               "remnant_effect_increased": effect, "stacks": held, "maximum": f["maximum"],
                               "gain_as_chaos_percent": per * held, "stacks_basis": basis}
        report.append(entry)
    # Curse limit: the client's base limit plus the additional curses the build allows; the declared curses or the strongest.
    limited = [c for c in cursed if not c[3] and c[1].get("applied", True)]
    allowed = snap["curse_limit"] + parameters(raw, [x for c in cursed for x in c[4]], lex["curse"]["additional"])
    if curses:
        if len(set(curses)) != len(curses) or not set(curses) <= {c[0].effect for c in limited}:
            raise ValueError("curses: name each curse of the build once")
        if len(curses) > allowed:
            raise ValueError(f"curses: at most {allowed} apply")
        keep = set(curses)
    else:
        keep = {c[0].effect for c in sorted(limited, key=lambda c: -sum(c[2].values(), Fraction(0)))[:allowed]}
    for b, entry, hit, exempt, _ in cursed:
        entry["curse_limit"] = allowed
        if entry.get("applied", True) and not exempt and b.effect not in keep:
            entry["applied"] = False
            entry["not_applied_because"] = f"curse limit {allowed}: " + ("not among the declared curses" if curses else "not the strongest")
        if entry.get("applied", True):
            for k, v in hit.items():
                enemy[k] = enemy.get(k, Fraction(0)) + v
    return Applied(tuple(rows), tuple(gain), tuple(sorted(enemy.items())), tuple(report))


def duration_s(snap, buff):
    """Seconds a timed buff lasts per use: the skill's own `base_skill_effect_duration` at its level (client, milliseconds)."""
    skill = snap["skills"].get(buff.effect)
    if skill is None:
        raise ValueError(f"{buff.effect}: not a buff skill in the client snapshot")
    ms = _levels(skill["sets"], buff.level, buff.effect).get(DURATION)
    if ms is None:
        raise ValueError(f"{buff.effect}: the client states no duration for this skill")
    return ms / 1000


@dataclass(frozen=True)
class State:
    probability: float
    buffs: tuple  # BuffSkill values held in this state (always on, no stacks pending)
    label: str


def states(snap, buffs, raw=()):
    """[State]: the joint states of the buffs with their probabilities, from `combat.uptime`. A buff with no uptime, rate or
    declared share is on. Flame stacks: a capped Poisson count of purple pickups over the Flames' duration (`up.distribution`; the
    supply ceiling x the declared collected share; the duplicate chance adds a stack). At most `up.MAX_STATES` states."""
    out = [(1.0, [], [])]
    for b in buffs:
        skill = snap["skills"].get(b.effect)
        if skill is None:
            raise ValueError(f"{b.effect}: not a buff skill in the client snapshot")
        own = _levels(skill["sets"], b.level, b.effect)
        supports = [_levels(snap["supports"][sid]["sets"], lv, sid) for sid, lv in b.supports if sid in snap["supports"]]
        supply = flame_supply(snap, b, own, [own] + supports, raw)
        if b.collect is not None and supply is not None:
            pmf = up.distribution(float(supply["rate"]) * b.collect, float(supply["duplicate"]), float(supply["duration_s"]),
                                  snap["flames"]["maximum"], b.expiry)
            options = [(p, replace(b, stacks=k, collect=None), f"{b.effect} {k} stacks") for k, p in enumerate(pmf) if p > 0]
        elif b.rate is not None:
            u = up.window_uptime(b.rate, duration_s(snap, b))
            options = [(u, replace(b, rate=None), f"{b.effect} on"), (1 - u, None, f"{b.effect} off")]
        elif b.uptime is not None:
            options = [(b.uptime, replace(b, uptime=None), f"{b.effect} on"), (1 - b.uptime, None, f"{b.effect} off")]
        else:
            options = [(1.0, b, f"{b.effect} on")]
        out = [(p * q, held + ([x] if x is not None else []), names + [label])
               for p, held, names in out for q, x, label in options if q > 0]
        if len(out) > up.MAX_STATES:
            raise ValueError(f"{len(out)} buff states: declare some uptimes")
    return [State(p, tuple(held), ", ".join(names)) for p, held, names in out]


def apply_enemy(enemy, points):
    """The enemy with resistance points taken off before penetration and the cap (the way Exposure does)."""
    if not points:
        return enemy
    from .round3 import PenEnemy
    merged = dict(getattr(enemy, "exposure", ()))
    for kind, p in points:
        merged[kind] = merged.get(kind, 0) + p
    if isinstance(enemy, PenEnemy):
        return replace(enemy, exposure=tuple(sorted(merged.items())))
    return PenEnemy(enemy.armour, enemy.resistances, enemy.evasion, exposure=tuple(sorted(merged.items())))
