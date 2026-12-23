"""The buildup share of a hit as the client stores it: one byte per bar (#344).

Client rules (executable, build 27491293): a hit record holds four bytes (Heavy Stun, Freeze, Electrocute, Pin), read by 0x221a610
through the decoder 0x2208ce0. A byte is a small float: 3 bits of exponent and 5 bits of fraction. The share is the buildup a hit does over
the target's poise threshold, before the bar's scale and the stored modifiers. Consequences:
* neighbouring shares differ by 1/32 of their power of two (1.6 to 3.1 percent of the value);
* the smallest share is 1/2048, a smaller one is 0 and builds nothing;
* the largest share is 31/16: no single hit builds more, whatever it deals. The byte above it (0xff) means "applies the state outright".

The server writes the byte. The client holds no encoder (searched: the decoder's neighbours and callers, the constants of the format), so how a
share is rounded is an engine model choice: to the nearest step ("nearest"). "down" and "up" give the bracket, "exact" skips the byte. A share
above the largest is cut to it; that it does not become 0xff is a model choice too.
"""
from __future__ import annotations

from bisect import bisect_right
from fractions import Fraction

LEVELS = tuple([Fraction(m, 2048) for m in range(32)]
               + [Fraction(2) ** (e - 7) * Fraction(32 + m, 32) for e in range(1, 8) for m in range(32)][:-1])
LARGEST = LEVELS[-1]
MODES = ("nearest", "down", "up", "exact")
_EDGES = {"nearest": tuple((a + b) / 2 for a, b in zip(LEVELS, LEVELS[1:])), "down": LEVELS[1:], "up": LEVELS[:-1]}


def stored(share, mode="nearest"):
    """The share the client reads for a hit whose real share is `share`."""
    if mode not in MODES:
        raise ValueError("share rounding must be one of " + ", ".join(MODES))
    if mode == "exact":
        return share
    edges = _EDGES[mode]
    i = bisect_right(edges, share)
    if mode == "up" and i and edges[i - 1] == share:   # a share that is a level stays
        i -= 1
    return LEVELS[i]


def average(low, high, mode="nearest"):
    """The average stored share of hits whose real share is spread evenly over low..high."""
    if mode == "exact":
        return (low + high) / 2
    if high <= low:
        return stored(low, mode)
    stored(low, mode)   # checks the mode
    edges = _EDGES[mode]
    total, at = Fraction(0), low
    for i in range(bisect_right(edges, low), len(LEVELS)):
        end = min(high, edges[i]) if i < len(edges) else high
        if end > at:
            total, at = total + LEVELS[i] * (end - at), end
        if at >= high:
            break
    return total / (high - low)
