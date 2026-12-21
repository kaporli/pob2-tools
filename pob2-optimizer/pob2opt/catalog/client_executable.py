"""Constants read from the installed client executable by static analysis (#339). Not data files: the numbers are in code.

File `PathOfExileSteam.exe` (the 85 MB game binary; `PathOfExile_x64Steam.exe` is a 496 KB launcher), Steam build 27491293, image
base 0x140000000. Each entry gives the address (RVA) of the instruction that holds the value and what the code does with it.
The analysis is read only and is described in docs/specs/client-executable.md. Only the values and addresses are kept here.
"""
from __future__ import annotations

BUILD = 27491293
IMAGE = "PathOfExileSteam.exe"

# name: (value, RVA of the instruction or constant, what the code does)
VALUES = {
    # 0x2b94cd0: armour reduction = A / (A + RATIO * D), then min(maximum reduction, extra reduction + that)
    "armour_ratio": (10, 0x2b94cfb, "armour reduction = armour / (armour + 10 * hit damage)"),
    # 0x271f8f0: resistance = min(maximum, max(uncapped, FLOOR)). Same shape for the four elements.
    "resistance_floor": (-200, 0x271fa78, "resistance = min(maximum, max(uncapped, -200))"),
    # 0x271e470: maximum fire resistance = min(sum, CAP) unless an override stat applies.
    "maximum_resistance_cap": (90, 0x271e59c, "maximum resistance = min(base and additions, 90)"),
    # 0x2b94f10: deflect fraction = clamp(SCALE * (1 - A / (A + RATING_SCALE * B)), 0, CAP) with A the accuracy and B the
    # deflection rating. 0 when B is 0.
    "deflect_rating_scale": (0.12, 0x2b94f5b, "weight of the deflection rating against the accuracy (32 bit float)"),
    "deflect_scale": (1.5, 0x2b94f6f, "deflect fraction = 1.5 * (1 - accuracy / (accuracy + 0.12 * rating))"),
    "deflect_cap": (0.95, 0x2b94f32, "highest deflect fraction (32 bit float 0x3f733333)"),
}


def value(name):
    return VALUES[name][0]
