"""How many uses of a skill one use of a warcry or another empowering skill Empowers, in whole uses (#329, #368).

Shared by `combat.warcries` and `combat.empower`. Each Empowered attack takes one off the count unless a roll under
`chance_for_exerted_attacks_to_not_reduce_count_%` keeps it (executable, 0x1dd7980 and 0x1c17f00: rolled per attack, always kept at 100). The
uses until the count is spent are therefore a distribution, and what depends on them (a limit, a cooldown they are weighed against) is averaged over it.

Model choice: a count holds at most the whole uses the fight window has room for. It is what bounds a count that is never spent (100%), and it applies at
every chance, so that a higher chance never gives less. The client states no time limit of its own for the uses a warcry Empowers.
"""
from __future__ import annotations

import math
from fractions import Fraction

_UNIT = 10 ** 12


def room(window_s, busy_s, each_s):
    """The whole uses of `each_s` seconds that fit in the window after `busy_s` seconds, at least one."""
    left = Fraction(window_s).limit_denominator(10 ** 6) - Fraction(busy_s)
    return max(int(left / Fraction(each_s)), 1)


def attacks(counts, keep, most):
    """((uses, probability), ...) one use Empowers. counts: ((uses the count holds, probability), ...). keep: percent chance that a use does
    not count. most: the whole uses it can last for."""
    out = {}
    keep = min(max(keep, 0), 100)
    for count, chance in counts:
        if type(count) is not int or count < 0:
            raise ValueError("a count of Empowered uses must be a whole number, zero or more")
        if not chance:
            continue
        if not count or not keep or count >= most:
            out[min(count, most)] = out.get(min(count, most), 0) + chance
            continue
        if keep == 100:
            out[most] = out.get(most, 0) + chance
            continue
        stay, rest = keep / 100, _UNIT  # the last count is spent at use n: a negative binomial
        for n in range(count, most):
            p = round(_UNIT * math.exp(math.lgamma(n) - math.lgamma(count) - math.lgamma(n - count + 1) + count * math.log(1 - stay)
                                       + (n - count) * math.log(stay)))
            p = min(p, rest)
            rest -= p
            out[n] = out.get(n, 0) + chance * Fraction(p, _UNIT)
            if not rest or (not p and n * (1 - stay) > count):
                break
        out[most if rest > _UNIT // 10 ** 6 else n] = out.get(most if rest > _UNIT // 10 ** 6 else n, 0) + chance * Fraction(rest, _UNIT)
    return tuple(sorted((n, p) for n, p in out.items() if p))


def mean(uses, f=lambda n: n):
    """The mean of `f` over a distribution of `attacks`."""
    return sum((p * f(n) for n, p in uses), Fraction(0))
