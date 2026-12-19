"""Coverage round 3 (opt-in): rows the stat lexicon reads and no consumer used before.

Selected by `DamageReplay(..., round3=True)` and `defences(..., round3=True)`; the default engine is unchanged. Every rule here
reads the client's own wording of the stat (`catalog/fixtures/stat_lexicon_r3.json` and the stat text of the snapshots):

* gain as extra (`Attacks Gain {0}% of Damage as Extra Lightning Damage`): the row joins the skill's gain table, if the hit is an attack;
* skill level (`{0:+d} to Level of all Melee Skills`): the skill is replayed at its level plus the sum, if the skill has the Melee tag;
* attribute choice (`+5 to any Attribute`): the caller names the attribute of each such node; without a choice the row stays unapplied;
* maximum resistances (`Your Maximum Resistances are {0}%`): the maximum of each resistance is that value;
* penetration (`Damage Penetrates {0}% Fire Resistance`, the elemental and per-type stats): the hit's enemy resists less (`PenEnemy`);
  a negative value (`Your Hits treat Fire Resistance as {0}% higher`) raises it; positive resistance is never taken below 0, or below
  the floor a `Penetrate Elemental Resistances down to a minimum of -50%` row gives;
* armour also applies to elemental damage (`{0:+d}% of Armour also applies to Elemental Damage`): the survival model reduces
  fire, cold and lightning damage by armour as it does physical damage, with that share of the armour.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

from . import conversion, modifiers
from .mitigation import Enemy

SUFFIX = "+r3"
ATTRIBUTES = ("Str", "Dex", "Int")
PENETRATION = {"FirePenetration": ("fire",), "ColdPenetration": ("cold",), "LightningPenetration": ("lightning",),
               "ChaosPenetration": ("chaos",), "ElementalPenetration": ("fire", "cold", "lightning")}
FLOOR = "PenetrationFloorElemental"
GAIN = conversion.NAMES - {n for n in conversion.NAMES if n.startswith("Skill")}
RESIST_MAX = frozenset({"FireResistMax", "ColdResistMax", "LightningResistMax", "ChaosResistMax"})
NEEDS_CHOICE = "attribute choice required"
NEEDS_STATE = "enemy state required"
SUNDERED = "SunderedArmourEffect"  # `{0}% increased effect of Fully Broken Armour`
FULLY_BROKEN = "Fully Broken Armour"


def choices_dict(choices):
    """{passive graph id: attribute} from the pairs a request holds. Raises ValueError for anything else."""
    if not isinstance(choices, tuple) or not all(isinstance(c, tuple) and len(c) == 2 for c in choices):
        raise ValueError("choices must be a tuple of (graph id, attribute) pairs")
    out = dict(choices)
    if len(out) != len(choices) or not all(type(g) is int and a in ATTRIBUTES for g, a in out.items()):
        raise ValueError(f"choices must name each node once with one of {ATTRIBUTES}")
    return out


def choose(rows, choices):
    """(rows, unchosen): AnyAttribute rows of nodes with a choice become a row of the chosen attribute; the others are returned apart."""
    chosen = choices_dict(choices)
    out, unchosen = [], []
    for r in rows:
        if r["name"] != "AnyAttribute" or r["kind"] != "BASE":
            out.append(r)
        elif r["source"].startswith("passive:") and int(r["source"][8:]) in chosen:
            out.append({**{k: v for k, v in r.items() if k != "unapplied"}, "name": chosen[int(r["source"][8:])]})
        else:
            unchosen.append(r)
    return out, unchosen


@dataclass(frozen=True)
class PenEnemy(Enemy):
    """An enemy whose resistances the hit penetrates: `penetration` is ((damage type, percent), ...), `elemental_floor` the lowest
    resistance penetration takes fire, cold and lightning to (0, or the override row's value)."""

    penetration: tuple = ()
    elemental_floor: int = 0
    physical_taken_pct: Fraction = Fraction(0)  # increased physical damage taken (the Fully Broken Armour state)


@dataclass
class Taken:
    rest: list
    applied: list = field(default_factory=list)    # (source, name, kind, value)
    unapplied: list = field(default_factory=list)  # (source, name, kind, value, reason)
    gain: list = field(default_factory=list)       # (mod name, value) for conversion.tables
    level: int = 0
    pen: dict = field(default_factory=dict)
    elemental_floor: int = 0
    sundered_inc: int = 0
    sundered: bool = False

    def enemy(self, enemy, sundered_base=None):
        """The enemy with this hit's penetration and enemy state, or the enemy itself when none applies. sundered_base: the client's
        increased physical damage taken of fully broken armour (percent), scaled by the effect rows."""
        if not self.pen and not self.sundered:
            return enemy
        if not isinstance(enemy, Enemy):
            raise ValueError("penetration and enemy states need an Enemy")
        taken = Fraction(0)
        if self.sundered:
            if sundered_base is None:
                raise ValueError("the Fully Broken Armour state needs an enemy states snapshot")
            taken = Fraction(sundered_base) * (100 + self.sundered_inc) / 100
        return PenEnemy(enemy.armour, enemy.resistances, enemy.evasion, tuple(sorted(self.pen.items())), self.elemental_floor, taken)


def _key(r, value):
    return (r["source"], r["name"], r["kind"], value)


def take(rows, tags, attack, conditions=frozenset(), counts=None, choices=(), states=()):
    """Split the hit rows: gain-as and skill-level rows are decided here, the rest go on to `modifiers.bucket`.

    tags: the skill's tags. A row applies when its scope words are met by the skill, every `requires` entry holds and it names no weapon
    class. Rows of attribute choices are expanded first (`choose`); an unchosen one is listed unapplied."""
    counts = counts or {}
    states = check_states(states)
    flags, keywords = modifiers.context(tags, attack)
    rows, unchosen = choose(rows, choices)
    out = Taken([])
    out.unapplied += [(r["source"], r["name"], r["kind"], r["value"], NEEDS_CHOICE) for r in unchosen]
    for r in rows:
        mine = ((r["name"] in GAIN and r["kind"] == "EXTRA") or (r["name"] == "SkillLevel" and r["kind"] == "BASE")
                or (r["name"] in PENETRATION and r["kind"] == "PENETRATE") or (r["name"] == FLOOR and r["kind"] == "OVERRIDE")
                or (r["name"] == SUNDERED and r["kind"] == "INC")) and r.get("unapplied", "").startswith("no consumer")
        if not mine:
            out.rest.append(r)
            continue
        why, factor = modifiers.resolve(r, conditions, counts)
        why = why or modifiers._scope(r, flags, keywords) or (
            "weapon class: needs " + "+".join(r["weapon_class"]) if r.get("weapon_class") else "")
        if r["name"] == SUNDERED and not why and FULLY_BROKEN not in states:
            why = NEEDS_STATE
        value = r["value"] * factor
        if not why and type(value) is not int:
            raise ValueError(f"{r['source']}: modifier value must be an int")
        if why:
            out.unapplied.append((r["source"], r["name"], r["kind"], r["value"], why))
        elif r["name"] == "SkillLevel":
            out.level += value
            out.applied.append(_key(r, r["value"]))
        elif r["name"] == SUNDERED:
            out.sundered_inc += value
            out.applied.append(_key(r, r["value"]))
        elif r["name"] == FLOOR:
            out.elemental_floor = min(out.elemental_floor, value)
            out.applied.append(_key(r, r["value"]))
        elif r["name"] in PENETRATION:
            for t in PENETRATION[r["name"]]:
                out.pen[t] = out.pen.get(t, 0) + value
            out.applied.append(_key(r, r["value"]))
        else:
            out.gain.append((r["name"], value))
            out.applied.append(_key(r, r["value"]))
    out.sundered = FULLY_BROKEN in states
    return out


def check_states(states):
    """The enemy states a request names: a frozenset of known state names."""
    states = frozenset(states)
    if not states <= {FULLY_BROKEN}:
        raise ValueError(f"unknown enemy state {sorted(states - {FULLY_BROKEN})}; the engine models {FULLY_BROKEN!r}")
    return states


@dataclass
class DefenceRows:
    rest: list
    applied: list = field(default_factory=list)
    ignored: list = field(default_factory=list)    # (source, name, reason)
    max_resist: dict = field(default_factory=dict)  # "FireResistMax" -> overriding maximum
    armour_elemental: int = 0


def defence_rows(rows, conditions=frozenset(), counts=None, choices=()):
    """Split the defence rows: attribute choices, maximum resistance overrides and armour-applies rows are decided here.

    Several different overrides of one maximum, or an override under a condition nobody supplied, are not guessed: the
    first raises ValueError, the second leaves the row ignored."""
    counts = counts or {}
    rows, unchosen = choose(rows, choices)
    out = DefenceRows([])
    out.ignored += [(r["source"], r["name"], NEEDS_CHOICE) for r in unchosen]
    for r in rows:
        override = r["name"] in RESIST_MAX and r["kind"] == "OVERRIDE"
        armour = r["name"] == "ArmourAppliesToElemental" and r["kind"] == "PERCENT"
        if not (override or armour):
            out.rest.append(r)
            continue
        why, factor = modifiers.resolve(r, conditions, counts)
        if why or r["tags_required"] or r["keywords_required"] or r.get("weapon_class"):
            out.ignored.append((r["source"], r["name"], "conditional row"))
            continue
        value = r["value"] * factor
        out.applied.append(_key(r, r["value"]))
        if override:
            if out.max_resist.get(r["name"], value) != value:
                raise ValueError(f"{r['source']}: different maximum resistance overrides are not modeled")
            out.max_resist[r["name"]] = value
        else:
            out.armour_elemental += value
    out.armour_elemental = min(out.armour_elemental, 100)
    return out
