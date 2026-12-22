"""Life regeneration and Energy Shield recharge of a build (#286). Opt-in: nothing calls it unless asked;
`survival_run.Recovery.from_report` turns its report into the timeline's recovery.

Client data only. The Energy Shield recharge rate is the client constant `energy_shield_recharge_rate_per_minute_%`
(Character.ot, `Constants.es_recharge_per_minute_percent`) and its delay is GameConstants `BaseShieldRegenCooldownTimeMs`
(`Constants.es_recharge_delay_ms`); both need a `catalog.client_constants/2` snapshot. Character.ot has no inherent Life
regeneration stat, so base Life regeneration is 0 and only the modifiers below give any. The modifiers are the stat
lexicon's rows of the build and these client stat ids (read by id, the lexicon refuses their wording), with the client
text each reads:
* `base_life_regeneration_rate_per_minute`: "{0} Life Regeneration per second" (value per minute).
* `life_regeneration_rate_per_minute_%`: "Regenerate {0}% of maximum Life per second" (value per minute).
* `energy_shield_recharge_starts_X_ms_sooner`: "-{0} seconds to base Energy Shield Recharge delay".
* `energy_shield_delay_-%`: "{0}% faster start of Energy Shield Recharge".
* `no_life_regeneration`.
The client does not say how these combine; the choices below are the engine's.

Engine model choices:
* Life regeneration per second = (flat + maximum Life x percent / 100) x (1 + increases / 100) x more, rounded to 0.1.
  Increases: "increased Life Regeneration rate" and "increased Life Recovery rate" rows, summed. More: the LifeRegen and
  LifeRecoveryRate MORE rows. A row that holds only under a condition is taken when the condition is declared
  (`conditions`, `counts`) and left out, with its reason, otherwise.
* Energy Shield recharge per second = maximum Energy Shield x the client rate / 6000 x (1 + recharge rate increases / 100)
  x more x (1 + recovery rate increases / 100), rounded to 0.1. The two increases are separate factors.
* Recharge delay in seconds = (client delay - the "sooner" seconds) / (1 + faster start percent / 100), at least 0. The
  "sooner" amount is taken off the base first, the faster start then divides what is left.
* Not read (listed in `unread`): flat and percent Energy Shield regeneration, the recharge delay override, delay added per
  combo, recharge triggers (stun, block, kill), life that recharges like Energy Shield, life regeneration that can
  overcap, and degeneration.
"""
from __future__ import annotations

import math
from fractions import Fraction

from . import mana_model, modifiers

SCHEMA = "recovery/1"
LIFE_FLAT_STAT = "base_life_regeneration_rate_per_minute"
LIFE_PERCENT_STAT = "life_regeneration_rate_per_minute_%"
SOONER_STAT = "energy_shield_recharge_starts_X_ms_sooner"
FASTER_STAT = "energy_shield_delay_-%"
NO_LIFE_REGEN = "no_life_regeneration"
LIFE_INC = ("LifeRegen", "LifeRecoveryRate")
RECHARGE_INC = ("EnergyShieldRecharge",)
RECOVERY_INC = ("text:energy_shield_recovery_rate",)
UNREAD = frozenset({
    "base_energy_shield_regeneration_rate_per_minute", "base_energy_shield_regeneration_rate_per_minute_%",
    "energy_shield_regeneration_rate_per_minute_%_while_on_low_life", "energy_shield_recharge_delay_override_ms",
    "add_X_ms_to_energy_shield_recharge_delay_per_combo_spent", "energy_shield_recharge_start_when_stunned",
    "energy_shield_recharges_on_block_%", "energy_shield_recharges_on_kill_%", "base_life_recharges_like_energy_shield",
    "life_regeneration_can_overcap_life", "life_recovery_from_regeneration_is_not_applied"})


def _round1(x):
    return math.floor(x * 10 + 0.5) / 10


def _more(rows, names, conditions, counts):
    """(product of 1 + value / 100 over the matching MORE rows, rows left out for their conditions)."""
    out, left = 1.0, []
    for r in rows:
        if r["name"] in names and r["kind"] == "MORE" and not r["tags_required"] and not r["keywords_required"] \
                and not r.get("weapon_class") and not r.get("scale"):
            why, factor = modifiers.resolve(r, conditions, counts)
            if why:
                left.append((r["source"], r["name"], why))
            else:
                out *= 1 + modifiers.times(r["value"], factor) / 100
    return out, left


def _recover(rows, name, conditions, counts):
    """(sum of value x scale x count over the RECOVER rows of `name`, rows left out). "per second" is the row's unit, not a condition."""
    total, left = Fraction(0), []
    for r in rows:
        if r["name"] == name and r["kind"] == "RECOVER" and r.get("scale") and not r["tags_required"]:
            req = tuple(c for c in r["requires"] if c != "per second")
            why, factor = modifiers.resolve({**r, "requires": req}, conditions, counts)
            if why:
                left.append((r["source"], r["name"], why))
            else:
                total += Fraction(r["value"]) * Fraction(r["scale"]) * factor
    return total, left


def _stat(raw, stat):
    return sum(Fraction(v) for _, st, v in raw if st == stat)


def life_regeneration(life, rows, raw, conditions=frozenset(), counts=None):
    """{"per_second", "base", "increase", "more", "no_regeneration", "left_out"} for a maximum Life of `life`."""
    counts = {} if counts is None else counts
    flat = _stat(raw, LIFE_FLAT_STAT) / 60
    percent = _stat(raw, LIFE_PERCENT_STAT) / 60
    f2, left1 = _recover(rows, "LifeRegenFlat", conditions, counts)
    p2, left2 = _recover(rows, "LifeRegenPercent", conditions, counts)
    base = float(flat + f2) + life * float(percent + p2) / 100
    inc, left3 = mana_model._sum(rows, LIFE_INC, "INC", conditions, counts)
    more, left4 = _more(rows, LIFE_INC, conditions, counts)
    gone = _stat(raw, NO_LIFE_REGEN) != 0
    return {"per_second": 0.0 if gone else _round1(base * (1 + inc / 100) * more), "base": base, "increase": inc,
            "more": more, "no_regeneration": gone, "left_out": left1 + left2 + left3 + left4}


def energy_shield_recharge(constants, energy_shield, rows, raw, conditions=frozenset(), counts=None):
    """{"per_second", "delay_s", "base_per_second", "increase", "recovery_increase", "more", "sooner_s", "faster_percent",
    "left_out"} for a maximum Energy Shield of `energy_shield`."""
    counts = {} if counts is None else counts
    if constants.es_recharge_per_minute_percent is None or constants.es_recharge_delay_ms is None:
        raise ValueError("the client constants have no Energy Shield recharge rate and delay (catalog.client_constants/2)")
    inc, left1 = mana_model._sum(rows, RECHARGE_INC, "INC", conditions, counts)
    rec, left2 = mana_model._sum(rows, RECOVERY_INC, "INC", conditions, counts)
    more, left3 = _more(rows, RECHARGE_INC, conditions, counts)
    base = energy_shield * constants.es_recharge_per_minute_percent / 6000
    sooner = float(_stat(raw, SOONER_STAT)) / 1000
    faster = float(_stat(raw, FASTER_STAT))
    delay = max(constants.es_recharge_delay_ms / 1000 - sooner, 0) / max(1 + faster / 100, 0.01)
    return {"per_second": _round1(base * (1 + (inc + rec) / 100) * more), "delay_s": delay,
            "base_per_second": base, "increase": inc, "recovery_increase": rec, "more": more, "sooner_s": sooner,
            "faster_percent": faster, "left_out": left1 + left2 + left3}


def report(constants, life, energy_shield, rows, raw, conditions=frozenset(), counts=None):
    """The recovery of one build: Life regeneration and Energy Shield recharge, and the stat ids it does not read."""
    life_r = life_regeneration(life, rows, raw, conditions, counts)
    es_r = energy_shield_recharge(constants, energy_shield, rows, raw, conditions, counts)
    return {"schema": SCHEMA, "life_regeneration": life_r["per_second"], "energy_shield_recharge": es_r["per_second"],
            "energy_shield_recharge_delay_s": es_r["delay_s"], "life": life_r, "energy_shield": es_r,
            "unread": sorted({(s, st) for s, st, _ in raw if st in UNREAD}),
            "left_out": life_r["left_out"] + es_r["left_out"]}
