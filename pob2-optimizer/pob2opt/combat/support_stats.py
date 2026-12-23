"""Stats only supports carry, read into the inputs of the stun model (#379, opt-in).

`apply(inputs, rows)` is called by `combat.stun.read_stats` with its raw rows. Only rows of a `support:` source count, and a build
without them leaves every input at its neutral value, so no earlier result changes. The roles come from the client's gem wording
(`catalog.support_effects.VOCAB`, channel "side"): "more" values multiply, each stat on its own; "cannot" stops the Stun or the Pin. The
ailment stats of supports belong to `catalog.dot_rules` and `catalog.elemental_ailments`.
"""
from __future__ import annotations

from fractions import Fraction


def neutral(inp):
    """The neutral values of what supports add to the inputs of the stun model."""
    inp.cannot_fill = inp.daze_on_crit = False
    inp.buildup_more = inp.threshold_more = Fraction(1)


def side():
    """{stat id: role} of the stats read here. The final multipliers, flags and Culling Strikes `combat.crowd_control` reads (role
    "control") and the stats of the stun vocabulary are left to them, so that none is applied twice."""
    from ..catalog import stun
    from ..catalog.support_effects import VOCAB
    return {s: a[1] for s, (channel, a, _) in VOCAB.items() if channel == "side" and a[1] != "control" and s not in stun.VOCAB}


def apply(inp, rows):
    """Read the support rows into `inp` (consumed and feeds included). A row is (source, stat id, value)."""
    roles = None
    for row in rows:
        source, stat, value = row
        if source.startswith("support:"):
            roles = side() if roles is None else roles
            if stat in roles:
                inp.consumed.append(row)
                inp.feeds[row] = _stun(inp, roles[stat], value)


def _stun(inp, role, value):
    """Read one stun row; the parts of the model it feeds."""
    more = max(Fraction(100) + Fraction(value), Fraction(0)) / 100
    if role == "buildup_every":  # the caller averaged the value over the uses
        inp.buildup_more *= more
        return ("heavy",)
    if role == "cannot_heavy":
        inp.cannot_fill = True
        return ("heavy",)
    if role == "daze_on_crit":
        inp.daze_on_crit = True
        return ("daze",)
    if role == "threshold_more":
        inp.threshold_more *= more
        return ("taken",)
    raise ValueError(f"unknown stun role {role!r}")
