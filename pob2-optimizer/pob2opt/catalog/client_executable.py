"""Constants read from the installed client executable by static analysis (#339). Not data files: the numbers are in code.

File `PathOfExileSteam.exe` (the 85 MB game binary; `PathOfExile_x64Steam.exe` is a 496 KB launcher), Steam build 27491293, image
base 0x140000000. Each entry gives the RVA of the instruction that uses the value, the RVA of the constant when it is a data constant, and what the code
does with it. All addresses are RVAs from the image base, not file offsets.
The analysis is read only and is described in docs/specs/client-executable.md. Only the values and addresses are kept here.
"""
from __future__ import annotations

BUILD = 27491293
IMAGE = "PathOfExileSteam.exe"

# name: (value, RVA of the instruction that uses it, RVA of the constant itself or None for an immediate operand, what the code does)
VALUES = {
    # 0x2b94cd0: armour reduction = min(maximum / 100, extra / 100 + A / (A + RATIO * D)) - penalty / 100, with A the absolute armour,
    # D the hit damage, extra the stat additional_physical_damage_reduction_%_against_hits and penalty (r9) the enemy physical
    # reduction penalty of the outgoing hit callers (0 in the character sheet estimates).
    "armour_ratio": (10, 0x2b94cfb, 0x3bd61c8, "armour reduction = armour / (armour + 10 * hit damage), mulss with 10.0f"),
    # 0x271f8f0: resistance = min(maximum, max(uncapped, FLOOR)). Same shape for the four elements.
    "resistance_floor": (-200, 0x271fa78, None, "resistance = min(maximum, max(uncapped, -200)), mov ecx, 0xffffff38"),
    # 0x271e470: maximum fire resistance = min(sum, CAP) unless an override stat applies.
    "maximum_resistance_cap": (90, 0x271e59c, None, "maximum resistance = min(base and additions, 90), mov ecx, 0x5a"),
    # 0x2b94f10: deflect fraction = clamp(SCALE * (1 - A / (A + RATING_SCALE * B)), 0, CAP) with A the accuracy and B the
    # deflection rating. 0 when B is 0.
    "deflect_rating_scale": (0.12, 0x2b94f53, 0x3bd57b4, "weight of the deflection rating against the accuracy (32 bit float)"),
    "deflect_scale": (1.5, 0x2b94f67, 0x3bd5da8, "deflect fraction = 1.5 * (1 - accuracy / (accuracy + 0.12 * rating))"),
    "deflect_cap": (0.95, 0x2b94f32, None, "highest deflect fraction, mov dword ptr [rsp+0x38], 0x3f733333 (32 bit float)"),
}


def value(name):
    return VALUES[name][0]
