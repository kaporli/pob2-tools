"""Defence stats the survival model reads (opt-in, #316): damage taken, damage taken as, physical reduction, block, deflection and recoup.

`split` takes the defence rows of a build (stat lexicon version 4, `catalog.client_stats`) and returns the rows it does not read, what
it applied, what it left out and why, and a `Mitigation` with the sums. `fields` turns a `Mitigation` and the character's pools into the
keyword arguments of `incoming.Defences`. Nothing here runs unless the caller asks for it, so the default engine is unchanged.
Model choices and the stats still refused: docs/specs/defence-stats.md.

Rules, each from the client wording of the stat:

* Damage taken: `{0}% increased/reduced Damage Taken` and `{0}% more/less` are summed per type (increased) and multiplied (more), the
  multiplier of a type is max((1 + increased / 100) x more, 0), applied after resistance and armour.
* Damage taken as: `{0}% of Physical Damage from Hits taken as Fire Damage` moves that share of a source type to the target type before
  resistance; what is left stays (at least 0); shares are not capped at 100 in total.
* Block: the chance is round(sum of BASE x (1 + increased / 100) x more), at most the maximum (client base plus modifiers, or the override,
  no clamp: the client has none; the reference-match flag applies BLOCK_CHANCE_CAP). A shield base's block chance is not in the armour bases snapshot, so it counts 0. A block prevents
  `block_effect` percent of the hit.
* Deflection: rating = (flat + Evasion x share + Armour x share) x (1 + increased / 100) x more, one pool (the client says "increased
  Deflection Rating" and that Energy Shield recharge modifiers can also apply to it); a deflected hit prevents the client base plus
  modifiers (0 to 100) percent. It applies to attacks, not spells. The chance has no client source (catalog.engine_constants).
* Block applies to Strikes and Projectiles that can be blocked (`incoming.SourcedHit`).
* Recoup: the share of the damage taken that is recovered over the seconds the client gives (KeywordPopups `Recoup`, 8; client constants
  /3), per resource and per damage type.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from ..catalog.engine_constants import BLOCK_CHANCE_CAP
from . import modifiers

TYPES = ("physical", "lightning", "cold", "fire", "chaos")
ELEMENTS = ("fire", "cold", "lightning")
RESOURCES = ("Life", "Mana", "EnergyShield")
ON_BLOCK = ("when you Block",)

_TAKEN_TEXT = re.compile(r"^text:(fire|cold|lightning|chaos|elemental)_damage_taken$")
_AS_TEXT = re.compile(r"^text:percent:(physical|fire|cold|lightning|chaos|elemental)_damage(?:_from_hits)?_taken_as_"
                      r"(physical|fire|cold|lightning|chaos)_damage$")
_RECOUP_TEXT = re.compile(r"^text:percent:(?:(physical|fire|cold|lightning|chaos|elemental)_)?damage_taken_recouped_as_"
                          r"(life|mana|energy_shield)$")
_RESOURCE = {"life": "Life", "mana": "Mana", "energy_shield": "EnergyShield"}
BLOCK_NAMES = ("BlockChance", "BlockChanceMax", "BlockProjectileChance", "BlockEffect")
DEFLECT_NAMES = ("DeflectionFromEvasion", "DeflectionFromArmour", "DeflectEffect", "text:deflection_rating")
GAIN_NAMES = ("LifeOnBlock", "ManaOnBlock", "EnergyShieldOnBlock")
RECOUP_NAMES = ("LifeRecoup", "ManaRecoup", "DamageTakenRecoupedAsLifeManaEnergyShield")

# Stats the engine names and does not read, with the reason (the family table of docs/specs/defence-stats.md).
REFUSED = {
    "BlockAttackChance": "attack-only block: the reference has no separate attack block",
    "RecoupSpeed": "recoup speed: the client gives no duration to scale",
    "StunThreshold": "no stun model in survival",
    "StunThresholdFromEnergyShield": "no stun model in survival",
    "AilmentThresholdFromEnergyShield": "no ailment model in survival",
    "ElementalAilmentThreshold": "no ailment model in survival",
    "FreezeThreshold": "no ailment model in survival",
    "AvoidElementalAilmentChance": "no ailment model in survival",
    "AvoidChillChance": "no ailment model in survival",
    "AvoidFreezeChance": "no ailment model in survival",
    "AvoidIgniteChance": "no ailment model in survival",
    "AvoidShockChance": "no ailment model in survival",
    "AvoidStunChance": "no stun model in survival",
    "LifeRecoverPercent": "recovery on kill or hit: survival has no kill or hit model",
    "ManaRecoverPercent": "recovery on kill or hit: survival has no kill or hit model",
    "EnergyShieldRecoverPercent": "recovery on kill or hit: survival has no kill or hit model",
    "LifeLeechAmount": "leech needs the player's damage dealt: not part of survival",
    "ManaLeechAmount": "leech needs the player's damage dealt: not part of survival",
}


@dataclass
class Mitigation:
    """Sums of the rows read. Increased and more are per damage type (5 types) as the rows name them."""

    taken_inc: dict = field(default_factory=dict)
    taken_more: dict = field(default_factory=dict)
    shift: dict = field(default_factory=dict)  # source -> {target: percent}
    reduction: float = 0
    block_base: float = 0
    block_inc: float = 0
    block_more: float = 1.0
    block_max: float = 0
    block_override: float | None = None
    block_projectile: float = 0
    block_taken: float = 0  # percent of a blocked hit that is still taken
    block_taken_seen: bool = False
    deflect_evasion: float = 0
    deflect_armour: float = 0
    deflect_inc: float = 0
    deflect_more: float = 1.0
    deflect_effect: float = 0
    deflect_flat: float = 0  # `additional_deflection_rating`: +N to Deflection Rating
    gain: dict = field(default_factory=lambda: {r: 0 for r in RESOURCES})
    recoup: dict = field(default_factory=dict)  # (type or "", resource) -> percent


@dataclass
class Read:
    rest: list
    applied: list = field(default_factory=list)
    ignored: list = field(default_factory=list)  # (source, name, reason)
    mitigation: Mitigation = field(default_factory=Mitigation)

    @property
    def used(self):
        """True when any row was read."""
        return bool(self.applied)


def _kind_error(r):
    return (r["source"], r["name"], f"{r['name']} {r['kind']} not read")


def _taken_types(name):
    m = _TAKEN_TEXT.match(name)
    if name == "DamageTaken":
        return TYPES
    if name == "PhysicalDamageTaken":
        return ("physical",)
    if m:
        return ELEMENTS if m.group(1) == "elemental" else (m.group(1),)
    return None


def _family(r):
    """The family of a row, or None when this module does not read its name."""
    name = r["name"]
    if _taken_types(name) is not None:
        return "taken"
    if name == "PhysicalDamageReductionAdditional":
        return "reduction"
    if name in BLOCK_NAMES:
        return "block"
    if name in DEFLECT_NAMES:
        return "deflect"
    if _AS_TEXT.match(name):
        return "as"
    if name in GAIN_NAMES or (name == "LifeRecoverFlat" and tuple(r.get("requires") or ()) == ON_BLOCK):
        return "gain"
    if name in RECOUP_NAMES or _RECOUP_TEXT.match(name):
        return "recoup"
    return None


def refusal(name):
    """Why an engine row name is not read, or None."""
    return REFUSED.get(name)


def split(rows, conditions=frozenset(), counts=None):
    """Read the defence stat rows of `rows`. Rows of other names go to `rest` unchanged. A row of these families that cannot count (a tag,
    a weapon class, a condition nobody supplied, an unread kind) is listed in `ignored` with the reason."""
    counts = counts or {}
    out = Read([])
    m = out.mitigation
    for r in rows:
        fam = _family(r)
        if fam is None:
            out.rest.append(r)
            continue
        on_block = fam == "gain"
        # "when you Block" names the event a gain belongs to; it is not a condition the caller supplies.
        probe = {**r, "requires": [c for c in r.get("requires") or () if not (on_block and c in ON_BLOCK)]}
        why, factor = modifiers.resolve(probe, conditions, counts)
        if r["tags_required"] or r["keywords_required"] or r.get("weapon_class") or why:
            out.ignored.append((r["source"], r["name"], "conditional row" if not why else why))
            continue
        v = modifiers.times(r["value"], factor)
        kind = r["kind"]
        name = r["name"]
        ok = True
        if fam == "taken":
            types = _taken_types(name)
            if kind == "INC":
                for t in types:
                    m.taken_inc[t] = m.taken_inc.get(t, 0) + v
            elif kind == "MORE":
                for t in types:
                    m.taken_more[t] = m.taken_more.get(t, 1.0) * (1 + v / 100)
            else:
                ok = False
        elif fam == "reduction":
            ok = kind == "BASE"
            if ok:
                m.reduction += v
        elif fam == "block":
            if name == "BlockChance" and kind == "BASE":
                m.block_base += v
            elif name == "BlockChance" and kind == "INC":
                m.block_inc += v
            elif name == "BlockChance" and kind == "MORE":
                m.block_more *= 1 + v / 100
            elif name == "BlockChanceMax" and kind == "BASE":
                m.block_max += v
            elif name == "BlockChanceMax" and kind == "OVERRIDE":
                if m.block_override is not None and m.block_override != v:
                    raise ValueError(f"{r['source']}: different maximum block overrides are not modeled")
                m.block_override = v
            elif name == "BlockProjectileChance" and kind == "BASE":
                m.block_projectile += v
            elif name == "BlockEffect" and kind == "BASE":
                m.block_taken += v
                m.block_taken_seen = True
            else:
                ok = False
        elif fam == "deflect":
            if name == "DeflectionFromEvasion" and kind == "GAIN_FROM":
                m.deflect_evasion += v
            elif name == "DeflectionFromArmour" and kind == "GAIN_FROM":
                m.deflect_armour += v
            elif name == "DeflectEffect" and kind == "BASE":
                m.deflect_effect += v
            elif name == "text:deflection_rating" and kind == "BASE":
                m.deflect_flat += v
            elif name == "text:deflection_rating" and kind == "INC":
                m.deflect_inc += v
            elif name == "text:deflection_rating" and kind == "MORE":
                m.deflect_more *= 1 + v / 100
            else:
                ok = False
        elif fam == "as":
            src, dst = _AS_TEXT.match(name).groups()
            if kind != "PERCENT":
                ok = False
            else:
                for s in (ELEMENTS if src == "elemental" else (src,)):
                    m.shift.setdefault(s, {})
                    m.shift[s][dst] = m.shift[s].get(dst, 0) + v
        elif fam == "gain":
            pool = {"LifeOnBlock": "Life", "LifeRecoverFlat": "Life", "ManaOnBlock": "Mana", "EnergyShieldOnBlock": "EnergyShield"}[name]
            if kind not in ("BASE", "RECOVER"):
                ok = False
            else:
                m.gain[pool] += v
        else:  # recoup
            if kind not in ("BASE", "PERCENT"):
                ok = False
            elif name == "DamageTakenRecoupedAsLifeManaEnergyShield":
                for res in RESOURCES:
                    m.recoup[("", res)] = m.recoup.get(("", res), 0) + v
            elif name in ("LifeRecoup", "ManaRecoup"):
                m.recoup[("", name[:-6])] = m.recoup.get(("", name[:-6]), 0) + v
            else:
                typ, res = _RECOUP_TEXT.match(name).groups()
                key = (typ or "", _RESOURCE[res])
                m.recoup[key] = m.recoup.get(key, 0) + v
        if ok:
            out.applied.append((r["source"], r["stat"], name, kind, v))
        else:
            out.ignored.append(_kind_error(r))
    return out


def _rnd(x):
    return math.floor(x + 0.5)


def block_chances(m, base_max, reference_cap=False):
    """({source: percent} of the block sources, the maximum used). base_max: the client base maximum block (Character.ot).
    The client clamps the maximum nowhere (executable and data, #339): it is the override, or base plus modifiers. reference_cap
    clamps it to BLOCK_CHANCE_CAP, only to match a reference result that does."""
    top = m.block_override if m.block_override is not None else base_max + m.block_max
    if reference_cap:
        top = min(top, BLOCK_CHANCE_CAP)
    mod = max(1 + m.block_inc / 100, 0) * max(m.block_more, 0)
    plain = min(_rnd(m.block_base * mod), top)
    projectile = min(_rnd((m.block_base + m.block_projectile) * mod), top)  # one pool, rounded once (0x263bb20, #388)
    return {"strike": plain, "projectile": projectile}, top


def taken_multipliers(m):
    """{type: multiplier} of the damage taken rows, only for types a row names."""
    out = {}
    for t in TYPES:
        if t in m.taken_inc or t in m.taken_more:
            out[t] = max((1 + m.taken_inc.get(t, 0) / 100) * m.taken_more.get(t, 1.0), 0)
    return out


def fields(m, armour, evasion, rules, reference_block_cap=False):
    """Keyword arguments of `incoming.Defences` for a Mitigation. rules: client constants (/3 snapshot) for the base maximum block and the base
    deflect effect; a snapshot without them refuses the block and deflection rows that need them (ValueError).
    reference_block_cap: see `block_chances`."""
    out = {}
    taken = taken_multipliers(m)
    if taken:
        out["taken"] = tuple((t, taken[t]) for t in TYPES if t in taken)
    if m.shift:
        out["taken_as"] = tuple((s, tuple(sorted(m.shift[s].items()))) for s in TYPES if s in m.shift)
    if m.reduction:
        out["reduction"] = min(max(m.reduction, 0), 100)
    uses_block = m.block_base or m.block_projectile or m.block_taken_seen or any(m.gain.values())
    if uses_block:
        if rules.block_max_base is None:
            raise ValueError("block needs a client constants /3 snapshot")
        chances, _ = block_chances(m, rules.block_max_base, reference_block_cap)
        out["block"] = tuple(chances.items())
        if m.block_taken_seen:
            out["block_effect"] = 100 - m.block_taken
    if m.deflect_evasion or m.deflect_armour or m.deflect_flat:
        if rules.deflect_effect_base is None:
            raise ValueError("deflection needs a client constants /3 snapshot")
        # One pool: increased and more deflection rating scale the flat rating and what is gained from evasion and armour alike (the client
        # text; the reference results scale only the gained part, see docs/specs/defence-stats.md).
        gained = m.deflect_flat + evasion * m.deflect_evasion / 100 + armour * m.deflect_armour / 100
        out["deflection"] = gained * (1 + m.deflect_inc / 100) * m.deflect_more
        out["deflect_effect"] = min(max(rules.deflect_effect_base + m.deflect_effect, 0), 100)
    if any(m.gain.values()):
        out["block_gain"] = (m.gain["Life"], m.gain["Mana"], m.gain["EnergyShield"])
    if any(m.gain.values()) or m.recoup:
        out["tracked"] = True
    return out


def recoup_report(m, result, seconds, rate_mod=None):
    """{resource: {"percent", "total", "per_s_max", "per_s_avg"}} for the resources with a recoup row.

    result: an `incoming.survival` result of a `Defences` with `tracked` set (its `recoupable` is the damage that reached the pools while the
    hits were counted). seconds: the recoup time the client gives (`Constants.recoup_seconds`). percent: the recoup share times the recovery rate of the resource (`rate_mod`, default 1). total: that share of the
    recoupable damage (a type's own share on that type's damage). per_s_max: total over `seconds`; per_s_avg: total over the survival time
    plus `seconds`. Recoup is reported, it is not part of the hit count. A build that never dies has no damage to recoup: {}.
    """
    if not math.isfinite(result.hits):
        return {}
    damage = dict(result.recoupable)
    rate_mod = rate_mod or {}
    out = {}
    for res in RESOURCES:
        entries = {t: v for (t, r), v in m.recoup.items() if r == res}
        if not entries:
            continue
        mod = rate_mod.get(res, 1.0)
        total = (entries.get("", 0) * mod / 100 * sum(damage.values())
                 + sum(v * mod / 100 * damage.get(t, 0) for t, v in entries.items() if t in TYPES)
                 + sum(v * mod / 100 * sum(damage.get(e, 0) for e in ELEMENTS) for t, v in entries.items() if t == "elemental"))
        out[res] = {"percent": entries.get("", 0) * mod, "total": total, "per_s_max": total / seconds,
                    "per_s_avg": total / (result.time_to_death + seconds)}
    return out
