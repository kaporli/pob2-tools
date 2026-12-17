"""Diagnostic hit-order traces for one owner and one target.

Synthetic only. Not evidence of server order. No recursion, no rule promotion.
"""
from dataclasses import dataclass, replace
from fractions import Fraction

from . import rules

MAX_CONTACTS = 256
POLICIES = ("per_use", "per_hit")


@dataclass(frozen=True)
class Trace:
    policy: str
    include_lethal: bool
    order: str
    applications: tuple[int, ...]
    stored: Fraction  # at consumption, possibly after the transfer read
    explosion: Fraction
    received: Fraction
    synthetic: bool = True
    transfer_before_application: bool = False


def _int(x, where):
    if isinstance(x, bool) or not isinstance(x, int):
        raise ValueError(f"{where}: int required")
    return x


def _amount(x, where):
    try:
        q = rules._q(x, where)
    except OverflowError as exc:
        raise ValueError(f"{where}: not a rational") from exc
    if q < 0:
        raise ValueError(f"{where}: must be >= 0")
    return q


def traces(uses, *, lethal, amount, initial=0, transfer="1/5", survivors=1):
    """Return 8 Traces: policy x lethal inclusion x transfer order.

    uses: tuple of positive contact counts, one entry per action.
    lethal: one-based flattened contact index; later contacts are ignored.
    per_use applies on the first contact of each action, per_hit on all.
    Keep distinct scenarios even when their observations coincide.
    Each application adds `amount` to `initial`; explosion equals stored.
    """
    if not isinstance(uses, tuple) or not uses:
        raise ValueError("uses: non-empty tuple required")
    if len(uses) > MAX_CONTACTS:
        raise ValueError("too many actions")
    for i, u in enumerate(uses):
        if _int(u, f"uses[{i}]") < 1:
            raise ValueError(f"uses[{i}]: must be positive")
    total = sum(uses)
    if total > MAX_CONTACTS:
        raise ValueError(f"uses: total contacts exceed {MAX_CONTACTS}")
    if not 1 <= _int(lethal, "lethal") <= total:
        raise ValueError(f"lethal: must be within 1..{total}")
    amt = _amount(amount, "amount")
    base = _amount(initial, "initial")

    firsts, n = [], 1
    for u in uses:
        firsts.append(n)
        n += u
    hits = {"per_use": tuple(firsts), "per_hit": tuple(range(1, total + 1))}

    out = []
    for policy in POLICIES:
        for include in (True, False):
            apps = tuple(h for h in hits[policy]
                         if h < lethal or (include and h == lethal))
            stored = base + amt * len(apps)
            alts = rules.consumption_alternatives(stored, transfer, survivors)
            for order in rules.ORDERS:
                out.append(Trace(policy, include, order, apps, stored, stored,
                                 alts[order]["per_survivor"], True))
    return tuple(out)


def all_orders(uses, *, lethal, amount, initial=0, transfer="1/5", survivors=1):
    """Also allow transfer to read before the lethal hit adds its amount.

    No application after consumption. The two interleaved scenarios can
    coincide with existing observations when the lethal hit adds nothing.
    """
    base = traces(uses, lethal=lethal, amount=amount, initial=initial,
                  transfer=transfer, survivors=survivors)
    before = {t.policy: t.received for t in base
              if not t.include_lethal and t.order == "transfer_then_consume"}
    split = tuple(replace(t, received=before[t.policy], transfer_before_application=True)
                  for t in base if t.include_lethal and t.order == "transfer_then_consume")
    return base + split
