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
* crit-only penetration (`Critical Hits Penetrate {0}% of Enemy Elemental Resistances while affected by Zealotry`) and its non-crit twin:
  the penetration applies to the crit (or non-crit) part of the expected hit only; "while affected by X" is a condition the caller supplies;
* armour also applies to elemental damage (`{0:+d}% of Armour also applies to Elemental Damage`): the survival model reduces
  fire, cold and lightning damage by armour as it does physical damage, with that share of the armour.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

from ..catalog import client_values, client_values_pinned
from . import conversion, modifiers
from .mitigation import Enemy

SUFFIX = "+r3"
ATTRIBUTES = ("Str", "Dex", "Int")
PENETRATION = {"FirePenetration": ("fire",), "ColdPenetration": ("cold",), "LightningPenetration": ("lightning",),
               "ChaosPenetration": ("chaos",), "ElementalPenetration": ("fire", "cold", "lightning")}
FLOOR = "PenetrationFloorElemental"
# Penetration of one kind of hit (`Critical Hits Penetrate {0}% of Enemy Elemental Resistances`, `Non-Critical Hits Penetrate ...`):
# row name -> (damage types, whether the crit hit gets it). The engine splits the expected hit into its crit and non-crit parts.
HIT_PENETRATION = {"CritElementalPenetration": (("fire", "cold", "lightning"), True),
                   "NonCritElementalPenetration": (("fire", "cold", "lightning"), False)}
GAIN = conversion.NAMES - {n for n in conversion.NAMES if n.startswith("Skill")}
RESIST_MAX = frozenset({"FireResistMax", "ColdResistMax", "LightningResistMax", "ChaosResistMax"})
NEEDS_CHOICE = "attribute choice required"
NEEDS_STATE = "enemy state required"
# Withered: the client gives 5% increased Damage Over Time taken per stack (KeywordPopups `Withered`). Applying the per-stack
# percent as increased chaos damage taken by hits is an engine MODEL CHOICE, not a client rule; applying it to damage over time is
# blocked on #315 (ailments and DoT).
WITHERED_MODEL = "model choice: Withered per stack applied as chaos damage taken from hits; the client says Damage Over Time (#315)"
WITHERED_FIRE = "not modeled: fire_damage_taken_+%_from_hits per Withered stack (engine model choice: chaos only)"
SUNDERED = "SunderedArmourEffect"  # `{0}% increased effect of Fully Broken Armour`
FULLY_BROKEN = "Fully Broken Armour"
WITHERED_CLIENT_PER_STACK = client_values.load(client_values_pinned.SNAPSHOT, client_values_pinned.DIGEST)["values"]["withered"]["per_stack_pct"]
EXPOSURE, INTIMIDATED, WITHERED, MARKED = "Exposure", "Intimidated", "Withered", "Marked"
# Effect stats of the enemy states: row name -> the state they scale. `{0}% increased Exposure Effect`, `{0}% increased effect of
# Intimidate`, `{0}% increased Withered Magnitude`.
STATE_EFFECTS = {SUNDERED: FULLY_BROKEN, "ExposureEffect": EXPOSURE, "IntimidateEffect": INTIMIDATED, "WitheredEffect": WITHERED}
EXPOSED = ("fire", "cold", "lightning")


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
    # Penetration of the crit part and of the non-crit part of the expected hit only, on top of `penetration`: ((damage type, percent), ...).
    crit_penetration: tuple = ()
    plain_penetration: tuple = ()
    physical_taken_pct: Fraction = Fraction(0)  # increased physical damage taken (the Fully Broken Armour state)
    # Enemy states (round 3). exposure: ((type, points), ...) subtracted from the resistance before penetration; taken_pct: increased
    # damage taken of every type (Intimidated); chaos_taken_pct: increased chaos damage taken (Withered stacks).
    exposure: tuple = ()
    taken_pct: Fraction = Fraction(0)
    chaos_taken_pct: Fraction = Fraction(0)


@dataclass
class Taken:
    rest: list
    applied: list = field(default_factory=list)    # (source, name, kind, value)
    unapplied: list = field(default_factory=list)  # (source, name, kind, value, reason)
    gain: list = field(default_factory=list)       # (mod name, value) for conversion.tables
    level: int = 0
    pen: dict = field(default_factory=dict)
    crit_pen: dict = field(default_factory=dict)
    plain_pen: dict = field(default_factory=dict)
    elemental_floor: int = 0
    states: dict = field(default_factory=dict)   # check_states() of the request
    effect: dict = field(default_factory=dict)   # state name -> sum of its effect rows (percent)
    counts: dict = field(default_factory=dict)   # the request's counted wordings

    @property
    def sundered(self):
        return FULLY_BROKEN in self.states

    def scale(self, name):
        """The factor the state's effect rows put on its magnitude: (100 + sum) / 100; a reduced effect cannot go below nothing."""
        return Fraction(max(100 + self.effect.get(name, 0), 0), 100)

    @property
    def intimidated_pct(self):
        """Percent of the enemy's damage dealt that Intimidated removes (0 without the state). Engine model choice: the client buff
        (`BuffDefinitions` `intimidated`) lists `damage_+%` next to `base_damage_taken_+%` without values; the caller's one magnitude is
        used for both, scaled by the Intimidate effect rows, at most 100."""
        if INTIMIDATED not in self.states:
            return Fraction(0)
        return min(Fraction(self.states[INTIMIDATED]) * self.scale(INTIMIDATED), Fraction(100))

    def marked_pct(self, marks=None):
        """Percent increased damage taken of the Marked state: the caller's percent, or min(per enemy x count, cap) of the named mark
        effect (`catalog.mark_effects`; the count is `counts[wording]`, the client wording of the mark). 0 without the state."""
        if MARKED not in self.states:
            return Fraction(0)
        value = self.states[MARKED]
        if type(value) is int:
            return Fraction(value)
        if marks is None:
            raise ValueError("a Marked state named by a skill needs a mark effects snapshot")
        if value not in marks:
            raise ValueError(f"unknown mark effect {value!r}")
        entry = marks[value]
        if entry["wording"] not in self.counts:
            raise ValueError(f"the Marked state of {value} needs counts[{entry['wording']!r}]")
        return Fraction(min(entry["per_enemy"] * self.counts[entry["wording"]], entry["cap"]))

    def enemy(self, enemy, base=None, marks=None):
        """The enemy with this hit's penetration and enemy states, or the enemy itself when none applies. base: the enemy states
        snapshot (`catalog.enemy_states.load`): the client's increased physical damage taken of fully broken armour and the most
        Withered stacks. Each state's magnitude is the caller's, scaled by the state's effect rows: x (100 + sum) / 100."""
        if not (self.pen or self.crit_pen or self.plain_pen or self.states):
            return enemy
        if not isinstance(enemy, Enemy):
            raise ValueError("penetration and enemy states need an Enemy")
        scale = self.scale
        out = {"physical_taken_pct": Fraction(0), "exposure": (), "taken_pct": Fraction(0), "chaos_taken_pct": Fraction(0)}
        if FULLY_BROKEN in self.states:
            if base is None:
                raise ValueError("the Fully Broken Armour state needs an enemy states snapshot")
            out["physical_taken_pct"] = Fraction(base["fully_broken_armour_physical_taken_pct"]) * scale(FULLY_BROKEN)
        if EXPOSURE in self.states:
            out["exposure"] = tuple((t, p * scale(EXPOSURE)) for t, p in self.states[EXPOSURE])
        if INTIMIDATED in self.states:
            out["taken_pct"] = Fraction(self.states[INTIMIDATED]) * scale(INTIMIDATED)
        if MARKED in self.states:
            # Same additive bucket as Intimidated: both are increased damage taken.
            out["taken_pct"] += self.marked_pct(marks)
        if WITHERED in self.states:
            stacks, per = self.states[WITHERED]
            if base is None:
                raise ValueError("the Withered state needs an enemy states snapshot (its most stacks)")
            if stacks > base["withered_max_stacks"]:
                raise ValueError(f"Withered has at most {base['withered_max_stacks']} stacks")
            out["chaos_taken_pct"] = Fraction(stacks * per) * scale(WITHERED)  # WITHERED_MODEL
        met = PenEnemy(enemy.armour, enemy.resistances, enemy.evasion, tuple(sorted(self.pen.items())), self.elemental_floor,
                       tuple(sorted(self.crit_pen.items())), tuple(sorted(self.plain_pen.items())), **out)
        return enemy.with_hit(met) if hasattr(enemy, "with_hit") else met  # #378: an enemy with debuffs keeps them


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
                or (r["name"] in PENETRATION and r["kind"] == "PENETRATE")
                or (r["name"] in HIT_PENETRATION and r["kind"] == "PENETRATE") or (r["name"] == FLOOR and r["kind"] == "OVERRIDE")
                or (r["name"] in STATE_EFFECTS and r["kind"] == "INC")) and r.get("unapplied", "").startswith("no consumer")
        if not mine:
            out.rest.append(r)
            continue
        why, factor = modifiers.resolve(r, conditions, counts)
        why = why or modifiers._scope(r, flags, keywords) or (
            "weapon class: needs " + "+".join(r["weapon_class"]) if r.get("weapon_class") else "")
        if r["name"] in STATE_EFFECTS and not why and STATE_EFFECTS[r["name"]] not in states:
            why = NEEDS_STATE
        value = modifiers.times(r["value"], factor)
        if not why and type(value) is not int:
            raise ValueError(f"{r['source']}: modifier value must be an int")
        if why:
            out.unapplied.append((r["source"], r["name"], r["kind"], r["value"], why))
        elif r["name"] == "SkillLevel":
            out.level += value
            out.applied.append(_key(r, r["value"]))
        elif r["name"] in STATE_EFFECTS:
            out.effect[STATE_EFFECTS[r["name"]]] = out.effect.get(STATE_EFFECTS[r["name"]], 0) + value
            out.applied.append(_key(r, r["value"]))
        elif r["name"] == FLOOR:
            out.elemental_floor = min(out.elemental_floor, value)
            out.applied.append(_key(r, r["value"]))
        elif r["name"] in HIT_PENETRATION:
            types, crit = HIT_PENETRATION[r["name"]]
            target = out.crit_pen if crit else out.plain_pen
            for t in types:
                target[t] = target.get(t, 0) + value
            out.applied.append(_key(r, r["value"]))
        elif r["name"] in PENETRATION:
            for t in PENETRATION[r["name"]]:
                out.pen[t] = out.pen.get(t, 0) + value
            out.applied.append(_key(r, r["value"]))
        else:
            out.gain.append((r["name"], value))
            out.applied.append(_key(r, r["value"]))
    out.states = states
    out.counts = dict(counts)
    if WITHERED in states:
        stacks, per = states[WITHERED]
        # The client buff lists fire damage taken from hits per stack next to chaos (`fire_damage_taken_+%_from_hits`); the engine
        # models chaos only, so the fire line is reported, not applied.
        out.unapplied.append(("enemy_state:Withered", "FireDamageTakenFromHits", "INC", stacks * per, WITHERED_FIRE))
    return out


def _count(x, what):
    if type(x) is not int or x < 0:
        raise ValueError(f"{what} must be a nonnegative int")
    return x


def check_states(states):
    """{state name: magnitude} of the enemy states a request names. Forms:
    "Fully Broken Armour" (its base effect is the client's); ("Exposure", ((type, points), ...)) with types fire, cold, lightning:
    resistance points taken off; ("Intimidated", percent): increased damage taken; ("Withered", stacks, percent per stack): increased
    chaos damage taken per stack (("Withered", stacks) takes the client's per stack, 5: KeywordPopups `Withered`, which applies to Damage Over Time; the chaos-hit
    application is a model choice, `WITHERED_MODEL`); ("Marked", percent) or ("Marked", effect id): increased damage taken of a marked enemy, the percent
    the caller's or read from the named mark skill's client stats (`catalog.mark_effects`, with the count of nearby enemies in `counts`),
    added to Intimidated's. The caller gives the three magnitudes: the client holds them on the skill that applies the state
    (for example `all_exposure_on_hit_magnitude` for exposure), not on the state."""
    if not isinstance(states, (tuple, list, frozenset)):
        raise ValueError("enemy states must be a tuple")
    out = {}
    for s in states:
        name = s if isinstance(s, str) else s[0] if isinstance(s, tuple) and s else None
        if name in out or name not in (FULLY_BROKEN, EXPOSURE, INTIMIDATED, WITHERED, MARKED):
            raise ValueError(f"unknown or repeated enemy state {s!r}; the engine models {FULLY_BROKEN!r}, Exposure, Intimidated, Withered, Marked")
        if name == FULLY_BROKEN:
            if s != FULLY_BROKEN:
                raise ValueError("Fully Broken Armour takes no magnitude")
            out[name] = True
        elif name == EXPOSURE:
            if len(s) != 2 or not isinstance(s[1], tuple) or not s[1]:
                raise ValueError("Exposure needs ((type, points), ...)")
            pairs = {}
            for t, p in s[1]:
                if t not in EXPOSED or t in pairs:
                    raise ValueError(f"Exposure types are {EXPOSED}, each once")
                pairs[t] = _count(p, "exposure points")
            out[name] = tuple(sorted(pairs.items()))
        elif name == MARKED:
            if len(s) != 2 or not (type(s[1]) is str and s[1] or type(s[1]) is int and s[1] >= 0):
                raise ValueError("Marked needs a percent or a mark effect id")
            out[name] = s[1]
        elif name == INTIMIDATED:
            if len(s) != 2:
                raise ValueError("Intimidated needs a percent")
            out[name] = _count(s[1], "intimidated percent")
        else:
            if len(s) not in (2, 3):
                raise ValueError("Withered needs (stacks) or (stacks, percent per stack)")
            per = WITHERED_CLIENT_PER_STACK if len(s) == 2 else _count(s[2], "withered percent per stack")
            out[name] = (_count(s[1], "withered stacks"), per)
    return out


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
        value = modifiers.times(r["value"], factor)
        out.applied.append(_key(r, r["value"]))
        if override:
            if out.max_resist.get(r["name"], value) != value:
                raise ValueError(f"{r['source']}: different maximum resistance overrides are not modeled")
            out.max_resist[r["name"]] = value
        else:
            out.armour_elemental += value
    out.armour_elemental = min(out.armour_elemental, 100)
    return out
