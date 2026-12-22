"""Damage conversion, gain as extra damage and resistance penetration of a hit, as the client computes them (#376, opt-in).

`catalog.damage_conversion.VOCAB` says what each stat adds to. `read` sorts the stats of a build and its skill for one hit, `Read.convert`
turns the hit's base ranges into the ranges after conversion and gain, `Read.enemy` gives the enemy whose resistances the hit meets.

Conversion and gain (docs/specs/damage-conversion.md, RVAs there; KeywordPopups `Conversion` and `Gain`): two steps. The skill's own
percents act on the base damage, then the percents of every other source act on the result. In each step:
* the percents of one source type are added per target type, a target below 0 counts as 0;
* above 100 in total every target is scaled by 100 / total and rounded (half away from zero, in 32-bit floats): three 40s give 33, 33, 33;
* the type keeps 100 less the unscaled total (at least 0), so nothing is kept at 100 or more;
* gain as extra is added on top and takes nothing away.
The two steps are one product of 5x5 tables. Damage modifiers then apply by the final type only.

Penetration is a sum per type. A hit that is "Resisted by X%" uses X. Otherwise ignored resistances count as 0, then penetration takes a
positive resistance down to 0, or to -50 for the elements with the stat that says so.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field, fields, replace
from fractions import Fraction

from ..catalog import damage_conversion as vocab
from . import conversion, mitigation, modifiers
from .round3 import PenEnemy

TYPES, SKILL, OTHER = conversion.ORDER, vocab.SKILL, vocab.OTHER
SUFFIX = "+conv"
LEVEL = "per Level"
_ALWAYS = {"no_pen": True, "instead_cold": True}


def _f32(x):
    return struct.unpack("f", struct.pack("f", x))[0]


def scaled(amounts):
    """({target: percent}, percent the source keeps) of the summed conversion percents of one source type in one step."""
    amounts = {t: max(v, 0) for t, v in amounts.items()}
    total = sum(amounts.values())
    if total > 100:
        scale = _f32(100 / _f32(total))
        amounts = {t: int(_f32(_f32(_f32(v) * scale) + 0.5)) for t, v in amounts.items()}
    return amounts, 100 - min(total, 100)


def step(convert, gain, instead_cold=False):
    """{source: {target: percent}} of one step: `convert` and `gain` are {(source, target): summed percent}."""
    out = {}
    for s in TYPES:
        conv, kept = scaled({t: convert.get((s, t), 0) for t in TYPES if t != s})
        extra = {t: gain.get((s, t), 0) for t in TYPES}
        if instead_cold:
            extra = {t: sum(extra.values()) if t == "cold" else 0 for t in TYPES}
        out[s] = {t: conv.get(t, 0) + extra[t] + (kept if t == s else 0) for t in TYPES}
    return out


def total(first, second):
    """{source: {target: percent}} of both steps: what the first leaves in each type goes through the second. Never below 0."""
    return {s: {t: max(sum(Fraction(first[s][m]) * second[m][t] for m in TYPES) / 100, Fraction(0)) for t in TYPES} for s in TYPES}


@dataclass(frozen=True)
class MatrixEnemy(PenEnemy):
    """An enemy as this model's hit meets it. ignore: types whose resistance counts as 0; ignore_positive: only when above 0; the `crit_`
    twins hold for the critical part of the hit. resisted_as: ((type, percent), ...) in place of the enemy's value. invert: ((type, percent
    chance), ...) that the hit treats the resistance as inverted."""

    ignore: frozenset = frozenset()
    ignore_positive: frozenset = frozenset()
    crit_ignore: frozenset = frozenset()
    crit_ignore_positive: frozenset = frozenset()
    resisted_as: tuple = ()
    invert: tuple = ()

    def of_hit(self, crit):
        """This enemy for the critical or the other part of the expected hit."""
        if not crit or not (self.crit_ignore or self.crit_ignore_positive):
            return self
        return replace(self, ignore=self.ignore | self.crit_ignore, ignore_positive=self.ignore_positive | self.crit_ignore_positive)

    def met(self, res, kind, rules):
        """The resistance the hit meets, `res` being the enemy's after exposure and its cap."""
        fixed = dict(self.resisted_as).get(kind)
        if fixed is not None:
            return fixed
        if kind in self.ignore:
            return 0
        chance = Fraction(min(max(dict(self.invert).get(kind, 0), 0), 100), 100)
        out = Fraction(0)
        for share, value in ((1 - chance, res), (chance, min(-res, rules.monster_max_resist))):
            if share:
                if kind in self.ignore_positive:
                    value = min(value, 0)
                out += share * mitigation.penetrated(value, kind, self, rules)
        return out


@dataclass
class Read:
    """The stats of one hit. convert, gain: {stage: {(source, target): percent}}. applied, unapplied: as `modifiers.Bucket`."""

    convert: dict = field(default_factory=lambda: {SKILL: {}, OTHER: {}})
    gain: dict = field(default_factory=lambda: {SKILL: {}, OTHER: {}})
    pen: dict = field(default_factory=dict)
    crit_pen: dict = field(default_factory=dict)
    plain_pen: dict = field(default_factory=dict)
    floor: int = 0
    ignore: dict = field(default_factory=dict)      # role -> set of types
    resisted_as: dict = field(default_factory=dict)
    invert: dict = field(default_factory=dict)
    flags: set = field(default_factory=set)
    consumed: set = field(default_factory=set)      # (source, stat) of the build's stats this model decides
    applied: list = field(default_factory=list)
    unapplied: list = field(default_factory=list)
    enabled: list = field(default_factory=list)

    def add(self, role, stage, sources, dests, value):
        table = (self.convert if role == "convert" else self.gain)[stage]
        for s in sources:
            for d in dests:
                table[s, d] = table.get((s, d), 0) + value

    def _take(self, leaf, value):
        if leaf.role in ("convert", "gain"):
            self.add(leaf.role, leaf.stage, leaf.sources, leaf.dests, value)
        elif leaf.role == "gain_random":  # model choice: every element as likely
            self.add("gain", leaf.stage, leaf.sources, leaf.dests, Fraction(value, len(leaf.dests)))
        elif leaf.role in ("pen", "crit_pen", "plain_pen", "invert"):
            table = getattr(self, leaf.role)
            for t in leaf.dests:
                table[t] = table.get(t, 0) + value
        elif leaf.role == "floor":
            self.floor = min(self.floor, value)
        elif leaf.role == "resisted_as":
            for t in leaf.dests:
                if self.resisted_as.get(t, value) != value:
                    raise ValueError(f"different values for Hits are Resisted by {t} resistance")
                self.resisted_as[t] = value
        elif leaf.role in _ALWAYS:
            self.flags.add(leaf.role)
        else:
            self.ignore.setdefault(leaf.role, set()).update(leaf.dests)

    @property
    def converts(self):
        return any(t for stages in (self.convert, self.gain) for t in stages.values())

    def table(self):
        """The two steps as one {source: {target: percent}}."""
        cold = "instead_cold" in self.flags
        return total(*(step(self.convert[stage], self.gain[stage], cold) for stage in (SKILL, OTHER)))

    def ranges(self, base):
        """{type: (min, max)} after conversion and gain, from the base ranges. Types without damage are dropped."""
        cells = self.table()
        out = {t: tuple(sum((Fraction(base.get(s, (0, 0))[end]) * cells[s][t] / 100 for s in TYPES), Fraction(0)) for end in (0, 1))
               for t in TYPES}
        return {t: r for t, r in out.items() if r[0] or r[1]}

    def rows(self):
        """((name, percent), ...) for the hit's report."""
        return tuple(sorted((f"{stage}:{s}:{role}:{d}", v if type(v) is int else str(v)) for role in ("convert", "gain")
                            for stage, cells in getattr(self, role).items() for (s, d), v in cells.items() if v))

    def enemy(self, enemy):
        """The enemy this hit meets, or the enemy itself when no stat changes its resistances."""
        pens = (self.pen, self.crit_pen, self.plain_pen)
        if not (any(pens) or self.ignore or self.resisted_as or self.invert or self.floor):
            return enemy
        if not isinstance(enemy, mitigation.Enemy):
            raise ValueError("penetration needs an Enemy")
        known = {f.name for f in fields(MatrixEnemy)}
        extra = [f.name for f in fields(enemy) if f.name not in known and getattr(enemy, f.name) != f.default]
        if extra:  # another model's enemy: dropping its state would score without it
            raise ValueError("conversion and penetration model: the enemy's " + ", ".join(extra) + " is not combined with it")
        old = {f.name: getattr(enemy, f.name) for f in fields(enemy) if f.name in known}
        none = set(vocab.ELEMENTS) if "no_pen" in self.flags else set()

        def merged(name, new):
            out = dict(old.get(name, ()))
            for t, v in new.items():
                out[t] = out.get(t, 0) + v
            return tuple(sorted((t, v) for t, v in out.items() if t not in none))

        def types(role):
            return frozenset(self.ignore.get(role, set()) - none)

        old.update(penetration=merged("penetration", self.pen), crit_penetration=merged("crit_penetration", self.crit_pen),
                   plain_penetration=merged("plain_penetration", self.plain_pen), elemental_floor=min(old.get("elemental_floor", 0), self.floor),
                   ignore=types("ignore"), ignore_positive=types("ignore_positive"), crit_ignore=types("crit_ignore"),
                   crit_ignore_positive=types("crit_ignore_positive"), resisted_as=tuple(sorted(self.resisted_as.items())),
                   invert=tuple(sorted(self.invert.items())))
        return MatrixEnemy(**old)


@dataclass(frozen=True)
class Hit:
    """What the gates of the stats ask about the hit. tags: the skill's types. weapon_skill: the weapon kind every weapon class of the skill's
    requirement belongs to ("Mace", "Sword"), or "". weapon: the hit is an attack with a weapon; slot: the slot it is worn in ("" when it is
    not worn). level: the character's."""

    tags: frozenset
    weapon_skill: str = ""
    weapon: bool = False
    slot: str = ""
    level: int | None = None
    conditions: frozenset = frozenset()
    counts: dict = field(default_factory=dict)


def _scope(leaf, hit, source):
    """Why the hit's kind keeps the stat out, or ""."""
    miss = [t for t in leaf.tags if t not in hit.tags]
    if miss:
        return "scope: needs " + "+".join(miss)
    if leaf.weapon_skill and hit.weapon_skill not in leaf.weapon_skill:
        return "scope: needs a " + " or ".join(leaf.weapon_skill) + " skill"
    if leaf.weapon and not hit.weapon:
        return "weapon condition: needs an attack with a weapon"
    if leaf.hand and not (hit.slot and source.startswith(f"item:{hit.slot}:")):
        return "weapon condition: needs an attack with this weapon"
    return ""


def read(stats, hit, own=()):
    """The `Read` of a hit. stats: [(source, stat, value)] of the build, own: the same of the skill and its supports. Stats that are not in
    the vocabulary are left alone."""
    out = Read()
    counts = dict(hit.counts)
    if hit.level is not None:
        counts.setdefault(LEVEL, hit.level)
    record = modifiers._RECORD.get()
    for mine, rows in ((True, stats), (False, own)):
        for source, stat, value in rows:
            leaves = vocab.VOCAB.get(stat)
            if leaves is None:
                continue
            if type(value) is not int:
                raise ValueError(f"{source}: {stat} must be an int")
            if mine:
                out.consumed.add((source, stat))
            reasons, done, taken = [], False, set()
            for leaf in leaves:
                cell = (leaf.role, leaf.stage, leaf.sources, leaf.dests)
                if cell in taken:  # "Werewolf and Ice Fragment Skills": the client asks for one or the other
                    continue
                key = (source, stat, leaf.role.upper(), value)
                why = _scope(leaf, hit, source)
                if not why and record is not None:
                    record.update(w for w in leaf.requires if w != LEVEL)
                if not why:
                    why, factor = modifiers.resolve({"requires": leaf.requires}, hit.conditions, counts)
                if why:
                    reasons.append(why)
                    continue
                if value:
                    amount = (value if leaf.amount is None else leaf.amount) * (min(factor, 1) if leaf.once else factor)
                    out._take(leaf, amount if leaf.cap is None else min(amount, leaf.cap))
                taken.add(cell)
                done = True
                if leaf.requires:
                    out.enabled.append(key + (leaf.requires,))
            if done:
                out.applied.append(key)
            else:
                out.unapplied.append(key + (reasons[0],))
    return out


def weapon_skill(classes):
    """"Mace" or "Sword" when every weapon class a skill may be used with (ItemClasses ids) is of that kind, else ""."""
    kinds = {next((k for k in ("Mace", "Sword") if c.endswith(k)), "") for c in classes}
    return kinds.pop() if len(kinds) == 1 else ""


def build_stats(passives, gear, jewels, req, options, rows=()):
    """[(source, stat, value)] of the vocabulary stats of the request's nodes, items and jewels. rows: the collected modifier rows, which
    also hold the stats of socketed runes and soul cores."""
    from .mana_model import raw_stats
    out = raw_stats(passives, gear, req.nodes, req.items, **options)
    for jewel in req.jewels:
        for mod in jewel["mods"]:
            out += [(f"jewel:{jewel['node']}:{mod['mod_id']}", stat, value)
                    for (stat, _), value in zip(jewels[mod["mod_id"]]["stats"], mod["values"])]
    out = [r for r in out if r[1] in vocab.VOCAB]
    seen = {r[:2] for r in out}
    return out + sorted({(r["source"], r["stat"], r["value"]) for r in rows if r.get("stat") in vocab.VOCAB
                         and (r["source"], r["stat"]) not in seen})


def split_supports(admitted, index, selected, tags):
    """(supports the catalog reads, [entry] of the ones this model admits). index: the engine's support catalog, which wins."""
    from ..catalog import hit_supports
    rest, own, seen = [], [], set()
    for key in selected:
        if key in index or key not in admitted:
            rest.append(key)
            continue
        entry = admitted[key]
        if key[0] in seen:
            raise ValueError(f"duplicate selected {key}")
        seen.add(key[0])
        if not hit_supports._matches(entry["allowed"], entry["excluded"], tags, str(key)):
            raise ValueError(f"{key[0]} does not support this skill")
        own.append(entry)
    for key in rest:
        added = set(index[key].get("added", ())) if key in index else set()
        if any(added & (set(e["allowed"]) | set(e["excluded"])) for e in own):
            raise ValueError(f"{key[0]} adds a skill type that another selected support filters on")
    return tuple(rest), own


def by_name(read_, rows, stage=None):
    """Add rows of the conversion names of `combat.conversion` ([(name, percent)]): keystone flags and buffs. stage None: a name that
    starts with "Skill" is the skill's own step, any other the second."""
    for name, value in rows:
        if name not in conversion.NAMES:
            raise ValueError(f"unmodeled conversion row {name!r}")
        role = "convert" if "DamageConvertTo" in name else "gain"
        src, dst = name.split("DamageConvertTo" if role == "convert" else "DamageGainAs")
        own = src.startswith("Skill")
        src = (src[5:] if own else src).lower()
        read_.add(role, stage or (SKILL if own else OTHER), (src,) if src else TYPES, (dst.lower(),), value)


def keystones(read_, effects, tags):
    """The keystone flags of the hit as conversion percents of the second step: 75% of every other type to fire (Avatar of Fire), all fire
    of a cast fire spell to chaos (Blackflame Covenant)."""
    if effects is None:
        return
    if "damage_75_to_fire" in effects.flags:
        read_.add("convert", OTHER, tuple(t for t in TYPES if t != "fire"), ("fire",), 75)
    if "fire_spell_fire_to_chaos" in effects.flags and "Fire" in tags and "Spell" in tags:
        read_.add("convert", OTHER, ("fire",), ("chaos",), 100)


def without(consumed, refused, partial):
    """(refused, partial) lists of a consumer without the stats this model decides."""
    left = []
    for source, stats in partial:
        keep = tuple(s for s in stats if (source, s) not in consumed)
        if keep:
            left.append((source, keep))
    out = []
    for source, stats, *why in refused:  # one stat id, or several joined by commas
        keep = [s for s in stats.split(",") if (source, s) not in consumed]
        if keep:
            out.append((source, ",".join(keep), *why))
    return out, left
