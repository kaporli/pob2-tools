"""Charge-consuming skills in the timed replay (#298): an explicit, opt-in charge assumption.

A skill with the `ConsumesCharges` type is refused by the timed replay unless the caller passes a `ChargeMethod`: the number of
charges assumed present on every use. The assumption is the caller's and is recorded in every binding and score. Everything else
is read from the client (`catalog.skill_charges`): the charge type the skill consumes, the additional strikes per charge
(`flicker_strike_additional_flickers_from_power_charges`, 2) and the attack speed bonus of those strikes
(`flicker_strike_repeat_attack_speed_+%_final`, 185 percent more). Generation, expiry and the maximum are not modelled: the count
is taken as stated and consumed whole on each use.

Model (one action per use): strikes = 1 + additional x charges. The first strike takes the action time the timed replay resolves;
each additional strike takes that time divided by (100 + more speed) / 100. The use deals strikes x the damage of one strike, all
to the cast target. The client text says the additional strikes go to nearby enemies: this single-target reading is a model choice.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..catalog import skill_charges

POWER_TYPE = "SkillConsumesPowerChargesOnUse"
MAX_CHARGES = 100  # engine guard: a sanity bound on the stated count, not a game value
SCOPE = ("not a p09-flicker-v2 result (the accepted charge method is limited to flicker_sustained_v1); "
         "a model-tier reading under a stated assumption")
MAXIMUM_NOTE = ("the count is above the client base maximum of the charge type: the build must raise the maximum (not checked)")
COUNT = "per Power Charge"  # the counted wording of a "per Power Charge" row (`counts` of a hit request)


@dataclass(frozen=True)
class ChargeMethod:
    """The charge assumption: `charges` charges present, and consumed, on every use. `method` is the caller's label of the
    accepted protocol it follows; it is recorded and not interpreted."""

    method: str
    charges: int

    def __post_init__(self):
        if not isinstance(self.method, str) or not self.method:
            raise ValueError("a charge method needs a nonempty method label")
        if type(self.charges) is not int or not 0 <= self.charges <= MAX_CHARGES:
            raise ValueError(f"charges must be an integer in 0..{MAX_CHARGES} (engine guard)")


@dataclass(frozen=True)
class ChargeUse:
    """What one use consumes and deals under a method, from the client constants."""

    method: str
    charge_type: str
    charges: int
    strikes: int
    additional_per_charge: int
    repeat_speed_pct: int
    client_base_maximum: int

    def duration_us(self, first_us):
        """Action time of the whole use: the first strike, then each additional strike at the bonus speed (ceiled)."""
        factor = 100 + self.repeat_speed_pct
        return -(-first_us * (factor + 100 * (self.strikes - 1)) // factor)

    def as_dict(self):
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


def plan(snapshot, skill, method):
    """The `ChargeUse` of `skill` under `method`. Raises ValueError with the reason when the skill is not modelled."""
    if not isinstance(method, ChargeMethod):
        raise ValueError("expected a ChargeMethod")
    if snapshot is None:
        raise ValueError("charge skills need a skill charges snapshot (enable_charges)")
    entry = snapshot["effects"].get(skill)
    if entry is None:
        raise ValueError(f"{skill}: not a charge-consuming skill in the charges snapshot")
    if POWER_TYPE not in entry["types"] or set(entry["types"]) - {POWER_TYPE, "RequiresCharges"}:
        raise ValueError(f"{skill}: charge type {entry['types']} is not modelled (only Power Charges)")
    const = entry["constants"]
    if skill_charges.FLICKERS not in const or skill_charges.REPEAT_SPEED not in const:
        raise ValueError(f"{skill}: the client states no strikes per charge for this skill; its charge rule is not modelled")
    extra, speed = const[skill_charges.FLICKERS], const[skill_charges.REPEAT_SPEED]
    if type(extra) is not int or extra < 0 or type(speed) is not int or speed <= -100:
        raise ValueError(f"{skill}: invalid charge constants")
    return ChargeUse(method.method, "Power", method.charges, 1 + extra * method.charges, extra, speed,
                     snapshot["character_maxima"]["max_power_charges"])
