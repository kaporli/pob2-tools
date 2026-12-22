"""Stats only supports carry, read into the inputs of the ailment, elemental ailment and stun models (#379, opt-in).

`apply(model, inputs, rows)` is called by the `read_stats` of each model with its raw rows. Only rows of a `support:` source count, and a
build without them leaves every input at its neutral value, so no earlier result changes. The roles come from the client's gem wording
(`catalog.support_effects.VOCAB`, channel "side"): "more" values multiply, each stat on its own; "cannot" stops the ailment or the stun.
"""
from __future__ import annotations

from fractions import Fraction

ALWAYS = "always"  # a feed that is read whatever the hit inflicts: a "cannot" is what decides it


def _more(target, names, value):
    for n in names:
        if n in target:
            target[n] *= max(Fraction(100) + Fraction(value), Fraction(0)) / 100


def neutral(inp, model):
    """The neutral values of what supports add to the inputs of a model."""
    names = {"ailments": ("ignite", "bleed", "poison"), "elemental": ("shock", "chill", "freeze", "electrocute")}.get(model, ())
    inp.cannot = set()
    inp.chance_more = {n: Fraction(1) for n in names}
    inp.effect_more = {n: Fraction(1) for n in names}
    inp.duration_more = {n: Fraction(1) for n in names}
    inp.chance_from = {}  # ailment -> the ailment whose base chance it takes
    inp.dot_more = Fraction(1)  # damage over time that is not an ailment
    if model == "stun":
        inp.buildup_more = inp.pin_more = inp.pin_duration_more = inp.threshold_more = Fraction(1)
        inp.pins = inp.pin_instead = inp.daze_on_crit = False


def side(model):
    """{stat id: (role, target)} of the stats of `model` that only supports carry. A stat the model's own
    vocabulary has is left to it, so that no stat is applied twice."""
    from ..catalog import ailments, elemental_ailments, stun
    from ..catalog.support_effects import VOCAB
    own = {"ailments": ailments, "elemental": elemental_ailments, "stun": stun}[model].VOCAB
    return {s: (a[1], a[2]) for s, (channel, a, _) in VOCAB.items() if channel == "side" and s not in own and (a[0] == model or a[0] == "both" and model != "stun")}


def apply(model, inp, rows):
    """Read the support rows of `model` into `inp` (consumed and feeds included). A row is (source, stat id, value)."""
    vocab = None
    for source, stat, value in rows:
        if not source.startswith("support:"):
            continue
        vocab = side(model) if vocab is None else vocab
        entry = vocab.get(stat)
        if entry is None:
            continue
        role, target = entry
        row = (source, stat, value)
        feeds = tuple(target) if isinstance(target, tuple) else ()
        if model == "stun":
            feeds = _stun(inp, role, value)
        elif role == "faster":
            for a in target:
                inp.faster[a] += value
        elif role == "chance_more":
            _more(inp.chance_more, target, value)
        elif role == "magnitude_more":
            _more(inp.effect_more, target, value)
        elif role == "magnitude_while":  # the caller scaled the value by the share of time the other ailment is on the target
            _more(inp.effect_more, target[:1], value)
            feeds = target[:1]
        elif role == "effect_more":
            _more(inp.effect_more, target, value)
        elif role == "duration_more":
            _more(inp.duration_more, target, value)
        elif role == "chance_from":
            inp.chance_from[target[0]] = target[1]
            feeds = (ALWAYS,)
        elif role == "dot_more":
            inp.dot_more *= max(Fraction(100) + Fraction(value), Fraction(0)) / 100
            feeds = ("dot",)
        elif role == "cannot":
            inp.cannot |= set(target)
            feeds = (ALWAYS,)
        else:
            raise ValueError(f"{stat}: unknown role {role!r}")
        inp.consumed.append(row)
        inp.feeds[row] = feeds


def _stun(inp, role, value):
    """Read one stun row; the parts of the model it feeds."""
    more = max(Fraction(100) + Fraction(value), Fraction(0)) / 100
    if role in ("buildup_more", "buildup_every"):  # buildup_every: the caller averaged the value over the uses
        inp.buildup_more *= more
        return ("heavy",)
    if role == "cannot_heavy":
        inp.cannot.add("heavy")
        return ("heavy",)
    if role == "pin_instead":
        inp.cannot.add("heavy")
        inp.pin_instead = True
        return ("heavy",)
    if role == "pins":
        inp.pins = True
        return ("pin",)
    if role == "pin_more":
        inp.pin_more *= more
        return ("pin",)
    if role == "pin_duration_more":
        inp.pin_duration_more *= more
        return ("pin",)
    if role == "cannot_pin":
        inp.cannot.add("pin")
        return ("pin",)
    if role == "cannot_daze":
        inp.cannot.add("daze")
        return ("heavy",)
    if role == "daze_on_crit":
        inp.daze_on_crit = True
        return ("daze",)
    if role == "threshold_more":
        inp.threshold_more *= more
        return ("taken",)
    raise ValueError(f"unknown stun role {role!r}")
