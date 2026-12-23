"""Character modifiers of the typed hit (typed-hit/5 and later): collect rows, bucket them, apply the local block."""
from __future__ import annotations

import contextlib
import contextvars
import math
import re
from dataclasses import dataclass, field
from fractions import Fraction

from ..catalog import gear, passives
from ..catalog.item_quality import PER_QUALITY_PCT

TYPES = ("physical", "fire", "cold", "lightning", "chaos")
# INC and MORE of a type sum over "Damage" plus <Type>Damage for every name of the type; ElementalDamage covers fire,
# cold and lightning.
INC_NAMES = {
    "physical": ("Damage", "PhysicalDamage"),
    "lightning": ("Damage", "LightningDamage", "ElementalDamage"),
    "cold": ("Damage", "ColdDamage", "ElementalDamage"),
    "fire": ("Damage", "FireDamage", "ElementalDamage"),
    "chaos": ("Damage", "ChaosDamage"),
}
_DAMAGE_NAMES = frozenset(n for names in INC_NAMES.values() for n in names)
# Flat added damage is read as <Type>Min and <Type>Max BASE (PhysicalMin, PhysicalMax, ...) and joins the base before the base multiplier.
_FLAT = {f"{t.capitalize()}{end}": (t, i) for t in TYPES for i, end in enumerate(("Min", "Max"))}
_ATTRIBUTES = frozenset({"Str", "Dex", "Int"})
_KINDS = {"CritChance": ("INC", "BASE"), "CritMultiplier": ("BASE", "INC", "MORE"),
          "Accuracy": ("BASE", "INC"), "Speed": ("INC",)}


# typed-hit/6 weapon classes. An attack has the flags of its weapon: the class flag, Weapon1H or Weapon2H, WeaponMelee or
# WeaponRanged. A spell carries none. A mod needs every flag it names. Client weapon class -> (class flag, melee).
# Quarterstaves are the client's Warstaff class (flag Staff). One or two hands comes from the client (`two_slots` of
# the skill requirement). The class names and the melee flag are engine vocabulary: no client source.
WEAPON_CLASS_FLAGS = {
    "Bow": ("Bow", False), "Crossbow": ("Crossbow", False), "Claw": ("Claw", True), "Dagger": ("Dagger", True),
    "Spear": ("Spear", True), "Flail": ("Flail", True), "Warstaff": ("Staff", True), "Staff": ("Staff", True),
    "Wand": ("Wand", False), "One Hand Axe": ("Axe", True), "Two Hand Axe": ("Axe", True),
    "One Hand Mace": ("Mace", True), "Two Hand Mace": ("Mace", True), "One Hand Sword": ("Sword", True),
    "Two Hand Sword": ("Sword", True), "Talisman": ("Talisman", True),
    "TrapTool": ("Trap", False),  # #333: a thrown two-handed ranged weapon (the client keyword text); read only when `open_weapon_classes` names it
}


def weapon_flags(class_id, two_handed):
    """The weapon flag names of an attack with a weapon of this client class."""
    if class_id not in WEAPON_CLASS_FLAGS:
        raise ValueError(f"weapon class {class_id!r} has no weapon flags")
    flag, melee = WEAPON_CLASS_FLAGS[class_id]
    return frozenset({flag, "Weapon2H" if two_handed else "Weapon1H", "WeaponMelee" if melee else "WeaponRanged"})


def rnd(x, places=0):
    """Round half up: floor(x * 10^places + 0.5) / 10^places, exact."""
    scale = 10 ** places
    n = Fraction(x) * scale
    return Fraction((2 * n.numerator + n.denominator) // (2 * n.denominator), scale)


def context(tags, attack):
    """Mod flags and keyword flags of an active skill from its types.

    A direct hit resolves both tags_required and keywords_required against these sets.
    """
    flags = {"Hit"} if "Hit" in tags else set()
    if attack:
        flags.add("Attack")
    else:
        flags.add("Cast")
        if "Spell" in tags:
            flags.add("Spell")
    if "Melee" in tags:
        flags.add("Melee")
    elif "Projectile" in tags:
        flags.add("Projectile")
    if "Area" in tags:
        flags.add("Area")
    return flags, {k for k in ("Hit", "Attack", "Spell") if k in tags}


def options_of(passive_index, character, ascendancy=None):
    """`collect` keywords for a build's class and ascendancy: passed on only when the passive index holds node options
    (catalog.passives/3), otherwise empty, so a /2 index reads every node as it always did."""
    if getattr(passive_index, "overrides", None) is None:
        return {}
    return {"character": character, "ascendancy": ascendancy}


@dataclass
class Collected:
    rows: list
    local: dict
    refused: list = field(default_factory=list)
    partial: list = field(default_factory=list)
    inactive: list = field(default_factory=list)  # socketed Bonded lines not applied (and cores without a snapshot)
    left: list = field(default_factory=list)  # (source, stat, value) of the refused stats of items and jewels


def _bonded(passive_index, gear_index, nodes, character, ascendancy):
    """Whether an allocated node applies the Bonded lines of socketed cores."""
    soc = getattr(gear_index, "socketables", None)
    return soc is not None and any(
        soc.gate["stat"] == st for g in nodes for st, _ in passive_index[passives.resolve_node(passive_index, g, character, ascendancy)]["stats"])


def socketed_stats(passive_index, gear_index, weapons, nodes, items, character=None, ascendancy=None):
    """[(source, stat, value)] of the cores socketed in worn items, scaled and with the Bonded lines that apply, also of the stats the
    lexicon refuses. Nothing without a `catalog.socketables` snapshot."""
    if getattr(gear_index, "socketables", None) is None or not any(item.get("soul_cores") for item in items):
        return []
    return gear.item_modifiers(list(items), gear_index, weapons, bonded=_bonded(passive_index, gear_index, nodes, character, ascendancy))["socketed"]


def collect(passive_index, gear_index, weapons, nodes, items, scope="hit", jewels=(), jewel_index=None,
            character=None, ascendancy=None, tree=""):
    """Rows from allocated nodes and worn items, local blocks and everything refused.

    jewels: jewels in allocated sockets (catalog.jewels.resolve), read with jewel_index. Their rows, refusals and partial
    lists join the items'; without jewels nothing changes.

    character, ascendancy: the build's class name and ascendancy id. Switchable nodes then read the option of that class
    (catalog.passives.resolve_node; the index needs the node options, schema /3). Without them nothing is switched.

    tree (opt-in): "on-tree" or "connected" refuses allocated nodes off the passive tree (schema /4 index; see
    catalog.passives.node_modifiers). The default checks nothing.

    scope applies to gear only: "all" reads a local armour stat as the item's own row. Passive rows
    are the client lexicon's in either scope; `bucket` and `defences` decide which of them apply.
    """
    if type(nodes) is not tuple or type(items) is not tuple:
        raise ValueError("nodes and items must be tuples")
    node_out = passives.node_modifiers(passive_index, nodes, character, ascendancy, tree)
    item_out = gear.item_modifiers(list(items), gear_index, weapons, scope, bonded=_bonded(passive_index, gear_index, nodes, character, ascendancy))
    if jewels:
        if jewel_index is None:
            raise ValueError("jewels need a catalog.jewels snapshot")
        from ..catalog import jewels as jewel_catalog
        extra = jewel_catalog.jewel_modifiers(jewels, jewel_index, passive_index, nodes, weapons, scope)
        item_out = {"rows": item_out["rows"] + extra["rows"], "local": item_out["local"],
                    "refusals": item_out["refusals"] + extra["refusals"],
                    "partial": {**item_out["partial"], **extra["partial"]}, "inactive": item_out["inactive"]}
    refused = [(r["source"], r["stat"], r["reason"]) for r in node_out["refusals"] + item_out["refusals"]]
    return Collected(node_out["rows"] + item_out["rows"], item_out["local"], refused,
                     [(s, tuple(v)) for s, v in item_out["partial"].items()], item_out["inactive"],
                     [(r["source"], r["stat"], r["value"]) for r in item_out["refusals"]
                      if "value" in r and "fractional" not in r["reason"]])


@dataclass
class Bucket:
    inc: list = field(default_factory=list)        # (value, types) damage INC
    more: list = field(default_factory=list)       # (value, types) damage MORE
    flat: dict = field(default_factory=dict)       # type -> [min, max]
    crit_base: int = 0
    crit_inc: int = 0
    crit_more: list = field(default_factory=list)  # #379: MORE CritChance values of the supports (opt-in)
    mult_base: int = 0
    mult_inc: int = 0
    mult_more: list = field(default_factory=list)
    acc_base: int = 0
    acc_inc: int = 0
    speed_inc: int = 0
    speed_more: list = field(default_factory=list)  # catalog v4: MORE Speed values of the supports
    acc_more: list = field(default_factory=list)   # keystone flags (#258): MORE accuracy values
    never_crit: bool = False                       # keystone flag: the hit cannot crit
    crit_bonus: int | None = None                  # client_rules: the critical damage bonus is this percent, whatever the modifiers say
    crit_reroll: bool = True                       # client_hits: the critical chance may be rolled again
    crit_twice: bool = False                       # client_hits: the hit rolls its critical chance twice
    double_damage_pct: int = 0                     # client_hits: the chance to deal double damage
    accuracy_far: object = 1                       # client_hits: the factor on the accuracy at the declared distance
    applied: list = field(default_factory=list)    # (source, name, kind, value)
    unapplied: list = field(default_factory=list)  # (source, name, kind, value, reason)
    enabled: list = field(default_factory=list)    # typed-hit/7: (source, name, kind, value, requires) applied by a condition

    def accuracy(self, base):
        """floor(base * (1 + inc / 100)); hit_chance maps negatives to 5."""
        x = (base + self.acc_base) * (100 + self.acc_inc) // 100
        for v in self.acc_more:
            x = x * (100 + v) // 100
        return x

    def accuracy_exact(self, base):
        """In doubles: max(0, floor(base * (1 + inc / 100) * more)), more = 1 here. Used with a character."""
        more = 1.0
        for v in self.acc_more:
            more *= 1 + v / 100
        return max(math.floor((base + self.acc_base) * (1 + self.acc_inc / 100) * more), 0)

    def crit_chance(self, base):
        """round(base * (1 + inc / 100), 2), then the 100 cap. base in percent."""
        if self.never_crit:
            return Fraction(0)
        x = (Fraction(base) + self.crit_base) * (100 + self.crit_inc) / 100
        for v in self.crit_more:
            x *= Fraction(100 + v, 100)
        x = rnd(x, 2)
        return min(max(x, Fraction(0)), Fraction(100))

    def multiplier(self, bonus):
        """extra = (100 + BASE) / 100 * (1 + INC / 100) * product of MORE, then round(extra, 2) (no enemy modifiers)
        and 1 + max(0, extra). A set `crit_bonus` replaces it all (`client_rules.crit_bonus`)."""
        if self.crit_bonus is not None:
            return 1 + Fraction(self.crit_bonus, 100)
        extra = Fraction(bonus + self.mult_base, 100) * Fraction(100 + self.mult_inc, 100)
        for v in self.mult_more:
            extra *= Fraction(100 + v, 100)
        return 1 + max(rnd(extra, 2), Fraction(0))

    def speed_factor_pct(self):
        """speed = 1 / (time / round((1 + inc / 100) * more, 2)), as a whole percent (more = product of the MORE Speed rows)."""
        if not self.speed_more:
            return 100 + self.speed_inc
        f = Fraction(100 + self.speed_inc, 100)
        for v in self.speed_more:
            f *= Fraction(100 + v, 100)
        return int(rnd(f, 2) * 100)


def _scope(row, flags, keywords):
    need = [t for t in row["tags_required"] if t not in flags] + [k for k in row["keywords_required"]
                                                                if k not in keywords]
    return "scope: needs " + "+".join(need) if need else ""


# On a weapon, these global mods get a MainHandAttack or OffHandAttack condition (no tags, keyword none or Attack):
# Accuracy and CritMultiplier with no flags. Other on-hit mods (impale, life and mana on hit, leech, poison and bleed
# chance) are not modeled rows.
_WEAPON_CONDITION = frozenset({"Accuracy", "CritMultiplier"})


def _flat_consumed(row, flags):
    """typed-hit/6 (flags is not None): the hit reads the flat added names the lexicon lists without a consumer."""
    return flags is not None and row["name"] in _FLAT and row["unapplied"] == f"no consumer for {row['name']}"


def _class_skip(row, flags):
    """Reason a row's weapon class keeps it out of the hit, or "" (no class, or the worn weapon has it)."""
    need = row.get("weapon_class")
    if not need or (flags is not None and set(need) <= flags):
        return ""
    reason = "weapon class: needs " + "+".join(need)
    if flags is None:
        return reason
    return reason + (", worn " + "+".join(sorted(flags)) if flags else ", a spell hit has no weapon flags")


# typed-hit/7: a `requires` entry that counts something ("per Frenzy Charge", "for each of your empty Charm slots") gives its
# value per unit. It applies as value x count when the caller supplies the count for that wording.
COUNTED = re.compile(r"\b(per|for each|for every)\b", re.I)
# Wordings whose stat the client multiplies by the whole total before it divides by N (#372; exe 0x26b0100, 0x265ff70). Their count is the
# total itself, not the number of whole steps.
MULTIPLY_FIRST = re.compile(r"^per (2)% Chance to Block(?: Attack Damage)?$", re.I)


class Share(int):
    """The factor total / n of a MULTIPLY_FIRST row: value * Share(total, n) is value x total / n, truncated once.
    Only for an int value: with a Fraction or a float it is the number of whole steps."""

    def __new__(cls, total, n):
        out = super().__new__(cls, total // n)
        out.total, out.n = total, n
        return out

    def __rmul__(self, value):
        if type(value) is not int:
            return NotImplemented
        whole = abs(value) * self.total // self.n
        return whole if value >= 0 else -whole


CAP = re.compile(r"\bup to (?:a maximum of )?(\d+)%", re.I)


def is_counted(entry):
    return COUNTED.search(entry) is not None


def check_inputs(conditions, counts):
    """Raise ValueError unless conditions is a frozenset of strings and counts a dict of string -> int >= 0."""
    if not isinstance(conditions, frozenset) or not all(type(c) is str for c in conditions):
        raise ValueError("conditions must be a frozenset of strings")
    if (not isinstance(counts, dict) or not all(type(k) is str and type(v) is int and v >= 0 for k, v in counts.items())):
        raise ValueError("counts must be a dict of string to a nonnegative int")


def resolve(row, conditions, counts):
    """(reason, factor): why the row's `requires` keep it out ("" when none), and the factor on its value.

    Plain entries must be in `conditions` (verbatim). One counted entry needs its count in `counts`: the factor is the
    count (a `Share` of it for a MULTIPLY_FIRST wording). A row with several counted entries is not modeled (their combination is not known)."""
    req = row.get("requires") or ()
    plain = [c for c in req if not is_counted(c)]
    counted = [c for c in req if is_counted(c)]
    if any(c not in conditions for c in plain):
        return "requires " + ", ".join(req), 1
    if len(counted) > 1:
        return "several counts not modeled: " + ", ".join(counted), 1
    if counted:
        if counted[0] not in counts:
            return "count required", 1
        n = counts[counted[0]]
        cap, value = CAP.search(counted[0]), row.get("value")
        if cap and type(value) is int and value > 0:  # "per Combo consumed, up to 40%": the row's total stops at the cap
            top = Fraction(int(cap.group(1)), value)
            if n > top:
                n = top.numerator if top.denominator == 1 else top
        first = MULTIPLY_FIRST.match(counted[0])  # such a wording has no cap
        return "", Share(n, int(first.group(1))) if first else n
    return "", 1


def times(value, factor):
    """The row's value times the factor of `resolve`: an int whenever it is whole (a capped factor can be a fraction)."""
    out = value * factor
    return out.numerator if isinstance(out, Fraction) and out.denominator == 1 else out


_RECORD = contextvars.ContextVar("requires_record", default=None)


@contextlib.contextmanager
def record_requires():
    """Collect the `requires` wordings of every row `bucket` sees (applied or not) while the block runs. Changes no result."""
    seen = set()
    token = _RECORD.set(seen)
    try:
        yield seen
    finally:
        _RECORD.reset(token)


def note_requires(words):
    """Add wordings to the open `record_requires` block, if any: the rows another model reads ask for them."""
    if _RECORD.get() is not None:
        _RECORD.get().update(words)


def conditions_hold(row, conditions, counts=None):
    """typed-hit/7: the row's `requires` are met by the supplied conditions and counts."""
    return resolve(row, conditions, counts or {})[0] == ""


def bucket(rows, tags, attack, extra=(), weapon_slots=(), weapon_flags=None, conditions=frozenset(), counts=None,
           keystones=None, support_more=False, support_crit=False):
    """Sort rows into the hit model's buckets. Every row ends up applied or unapplied with a reason.

    weapon_slots: worn weapon slots. Their converted global rows apply to attacks only.
    weapon_flags (typed-hit/6): the flag names of the worn weapon (`weapon_flags()`), an empty set for a spell. A row
    with a weapon class applies when the weapon has every class it names. None (typed-hit/5, no gear snapshot): they stay unapplied.
    conditions (typed-hit/7): the game's condition strings that hold. A row applies when every `requires` entry is in the
    set; any other row with `requires` stays unapplied. counts: {counted wording: n}; a counted row applies with its value
    times n, and stays unapplied as "count required" without it.
    keystones (#258): `catalog.keystones.Effects` of the build. Its accuracy and crit flags set the bucket's fields and its rows
    are applied; None changes nothing.
    support_crit (#379): the supports' MORE CritChance rows multiply the crit chance; False keeps them listed unapplied. The
    quality of a gem (source "gem quality", rows of the opt-in `score_gems` only) always does.
    """
    counts = counts or {}
    flags, keywords = context(tags, attack)
    b = Bucket()
    for row in list(rows) + list(extra):
        src, name, kind, value = row["source"], row["name"], row["kind"], row["value"]
        # Rows with a requirement nobody supplies (a condition, a weapon class), a unit the hit does not convert, a name no
        # consumer reads, or a kind the hit lacks.
        why_req, factor = resolve(row, conditions, counts)
        if _RECORD.get() is not None and row.get("requires"):
            # Only a row that would apply with its conditions met asks for them: the others (wrong kind, class, unit or skill scope)
            # are tried again without `requires`, recording off, and counted only when that applies.
            token = _RECORD.set(None)
            try:
                probe = bucket([{**row, "requires": ()}], tags, attack, (), weapon_slots, weapon_flags, frozenset(), None, None,
                               support_more, support_crit)
            finally:
                _RECORD.reset(token)
            if probe.applied:
                _RECORD.get().update(row["requires"])
        skip = (why_req if why_req
                else row["unapplied"] if row.get("unapplied") and not _flat_consumed(row, weapon_flags)
                else _class_skip(row, weapon_flags) or (
                    "value scale " + row["scale"] + " not converted" if row.get("scale")
                    else "kind not used by the hit" if kind not in ("INC", "MORE", "BASE") else ""))
        if skip:
            b.unapplied.append((src, name, kind, value, skip))
            continue
        if type(value) is not int:
            raise ValueError(f"{src}: modifier value must be an int")
        value = times(value, factor)
        miss = _scope(row, flags, keywords)
        if (not miss and not attack and name in _WEAPON_CONDITION and not row["tags_required"]
                and set(row["keywords_required"]) <= {"Attack"}
                and any(src.startswith(f"item:{s}:") for s in weapon_slots)):
            miss = "weapon condition: needs an attack with this weapon"
        why = miss
        if name in _ATTRIBUTES:
            why = why or "attribute: no effect on the hit"
        elif name in _DAMAGE_NAMES:
            if kind not in ("INC", "MORE"):
                raise ValueError(f"{src}: unsupported {name} {kind}")
            types = tuple(t for t in TYPES if name in INC_NAMES[t])
            if row["damage_types"] is not None and tuple(row["damage_types"]) != types and name != "Damage":
                raise ValueError(f"{src}: {name} types disagree with the row vocabulary")
            if not why:
                (b.inc if kind == "INC" else b.more).append((value, types if name != "Damage" else None))
        elif name in _FLAT:
            if kind != "BASE":
                b.unapplied.append((src, name, kind, value, f"{kind} {name} not modeled"))
                continue
            if not why:
                t, end = _FLAT[name]
                b.flat.setdefault(t, [0, 0])[end] += value
        elif name in ("Speed", "Accuracy") and kind == "MORE" and (support_more and src.startswith("support:")
                                                                   or src.startswith("deployed:") or src == "gem quality"):
            # Catalog v4: the supports' MORE Speed and MORE Accuracy rows (other sources keep the listed-not-guessed refusal below).
            # "deployed:" rows are the ones the deployables model (#333) gives the skill a totem uses.
            # "gem quality" rows are the gem's own quality stats (#373).
            if name == "Accuracy" and not attack:
                why = why or "spell hits cannot miss"
            if not why:
                (b.speed_more if name == "Speed" else b.acc_more).append(value)
        elif name == "CritChance" and kind == "MORE" and (support_crit and src.startswith("support:") or src == "gem quality"):
            if not why:
                b.crit_more.append(value)
        elif name in _KINDS:
            if kind not in _KINDS[name]:
                # e.g. "more Attack Speed" from the game text: listed, not guessed.
                b.unapplied.append((src, name, kind, value, f"{kind} {name} not modeled"))
                continue
            if name == "Accuracy" and not attack:
                why = why or "spell hits cannot miss"
            if not why:
                if name == "CritChance":
                    b.crit_inc, b.crit_base = (b.crit_inc + value, b.crit_base) if kind == "INC" \
                        else (b.crit_inc, b.crit_base + value)
                elif name == "CritMultiplier":
                    if kind == "MORE":
                        b.mult_more.append(value)
                    elif kind == "INC":
                        b.mult_inc += value
                    else:
                        b.mult_base += value
                elif name == "Accuracy":
                    if kind == "INC":
                        b.acc_inc += value
                    else:
                        b.acc_base += value
                else:
                    b.speed_inc += value
        else:
            why = why or "modifier name not used by the hit"
        if why:
            b.unapplied.append((src, name, kind, value, why))
        else:
            b.applied.append((src, name, kind, value))
            if row.get("requires"):
                b.enabled.append((src, name, kind, value, tuple(row["requires"])))
    if keystones is not None:
        _keystones(b, keystones, attack, tags)
    return b


def _keystones(b, effects, attack, tags):
    """Keystone flags of the hit (#258). A flag is applied only when it changes this hit:
    accuracy doubled (a MORE of 100, once however many sources grant it) needs an attack, never crit always counts,
    the 75% fire conversion always counts, the fire to chaos conversion needs a Fire spell. A keystone row none of its
    hit flags changes stays visible in `unapplied` with the reason (defences only, or no effect on this hit)."""
    from ..catalog import keystones
    effective = set()
    if "accuracy_doubled" in effects.flags and attack:
        b.acc_more.append(100)
        effective.add("accuracy_doubled")
    if "never_crit" in effects.flags:
        b.never_crit = True
        effective.add("never_crit")
    if "damage_75_to_fire" in effects.flags:
        effective.add("damage_75_to_fire")
    if "fire_spell_fire_to_chaos" in effects.flags and "Fire" in tags and "Spell" in tags:
        effective.add("fire_spell_fire_to_chaos")
    b.applied += effects.applied(frozenset(effective))
    for r, rule in effects.keystone_rows:
        if not set(rule.flags) & effective:
            why = ("defences only" if not set(rule.flags) & keystones.HIT_FLAGS
                   else "no effect on this hit")
            b.unapplied.append((r["source"], r["name"], r["kind"], r["value"], f"keystone {rule.name}: {why}"))


def local_ranges(ranges, block, zero_min=False):
    """Weapon ranges after the local block. ranges: post-implicit {type: (min, max)}.

    Physical is the base after any implicit conversion, so a converted weapon's remaining physical
    takes the local physical increase and the converted element does not. A type is kept only when
    both ends are positive. A block may carry "quality" (opt-in, `DamageReplay.item_quality`): a multiplier on the physical range
    after the local increase (engine model choice, see docs/specs/client-score.md). zero_min (#391, opt-in): a type that starts at 0
    is kept (a client base deals 0 to 133 Lightning).
    """
    out = {}
    for t in TYPES:
        lo, hi = ranges.get(t, (0, 0))
        alo, ahi = block["added"].get(t, (0, 0))
        lo, hi = lo + alo, hi + ahi
        if t == "physical":
            f = Fraction(100 + block["physical_increase"], 100) * Fraction(100 + block.get("quality", 0) * PER_QUALITY_PCT, 100)
            lo, hi = int(rnd(lo * f)), int(rnd(hi * f))
        if hi > 0 and (lo > 0 or zero_min and lo == 0):
            out[t] = (lo, hi)
    return out


# A weapon without a local block keeps a type only when both ends are positive. Ends are integers and the local increases are zero, so no rounding changes.
NO_LOCAL = {"added": {}, "physical_increase": 0}


def local_rate_us(speed_us, block):
    """Base attack time in microseconds after local attack speed.

    rate = round(round(1000 / time_ms, 2) * (1 + inc / 100), 2). A zero increase keeps the exact time.
    """
    inc = block["attack_speed_increase"]
    if not inc:
        return speed_us
    rate = rnd(rnd(Fraction(10**6, speed_us), 2) * Fraction(100 + inc, 100), 2)
    if rate <= 0:
        raise ValueError("local attack rate must be positive")
    return int(rnd(Fraction(10**6) / rate))


def local_crit(crit_raw, block):
    """Weapon crit chance in percent after the local block."""
    return rnd((Fraction(crit_raw, 100) + Fraction(block["crit_bp"], 100))
               * Fraction(100 + block["crit_increase"], 100), 2)


def local_accuracy_row(block):
    """Local accuracy stays a BASE accuracy row for this weapon's attacks."""
    if not block["accuracy"]:
        return []
    return [{"source": "+".join(block["sources"]), "stat": "local_accuracy_rating", "name": "Accuracy",
             "kind": "BASE", "value": block["accuracy"], "damage_types": None,
             "tags_required": ("Attack",), "keywords_required": ()}]
