"""Base rates for simple attacks and spells, with integer microsecond ceilings."""
from collections.abc import Mapping
from fractions import Fraction

_FIELDS = (
    "cast_us", "attack_time_raw", "attack_speed_multiplier_raw", "cooldown_us",
    "stored_uses", "cooldown_paused_while_active", "cooldown_group_raw",
    "cooldown_bypass_raw",
)
_SIGNED = {"attack_speed_multiplier_raw"}
_TICK_US = 33000


def _ceil_div(n: int, d: int) -> int:
    return -(-n // d)


def _int(name: str, v, signed: bool = False) -> int:
    if type(v) is not int:
        raise ValueError(f"{name} must be int")
    if v < 0 and not signed:
        raise ValueError(f"{name} must not be negative")
    return v


def resolve(row, kind, weapon_us=0, speed_pct=100, recovery_pct=100):
    if not isinstance(row, Mapping):
        raise ValueError("row must be a mapping")
    for f in _FIELDS:
        if f not in row:
            raise ValueError(f"missing field {f}")
    if not isinstance(kind, str) or kind not in ("cast", "attack"):
        raise ValueError("unknown kind")

    paused = row["cooldown_paused_while_active"]
    if paused is not False:
        raise ValueError("cooldown_paused_while_active must be False")
    v = {f: row[f] for f in _FIELDS if f != "cooldown_paused_while_active"}
    for f, x in v.items():
        _int(f, x, f in _SIGNED)
    _int("weapon_us", weapon_us)
    scale = 1  # a speed of two factors can hold a part of a percent
    if type(speed_pct) is Fraction:
        speed_pct, scale = speed_pct.numerator, speed_pct.denominator
    _int("speed_pct", speed_pct)
    _int("recovery_pct", recovery_pct)
    if v["cooldown_group_raw"] != 66 or v["cooldown_bypass_raw"] != 5:
        raise ValueError("unsupported cooldown profile")
    if speed_pct <= 0 or recovery_pct <= 0:
        raise ValueError("rates must be positive")

    if kind == "cast":
        if weapon_us != 0:
            raise ValueError("weapon_us not allowed for cast")
        if v["attack_time_raw"] != 0 or v["attack_speed_multiplier_raw"] != 0:
            raise ValueError("attack fields not allowed for cast")
        base = v["cast_us"]
        num, den = base * 100 * scale, speed_pct
    else:
        raw = v["attack_time_raw"]
        base = raw * 1000 if raw > 0 else weapon_us
        mult = 100 + v["attack_speed_multiplier_raw"]
        if mult <= 0:
            raise ValueError("attack rate must be positive")
        num, den = base * 100 * 100 * scale, mult * speed_pct
    if base <= 0:
        raise ValueError("base time must be positive")
    duration = _ceil_div(num, den)
    if duration <= 0:
        raise ValueError("duration must be positive")

    cd, stored = v["cooldown_us"], v["stored_uses"]
    if cd > 0:
        if stored <= 0:
            raise ValueError("stored_uses must be positive with a cooldown")
        if stored == 1:
            cooldown = _ceil_div(cd * 100, recovery_pct * _TICK_US) * _TICK_US
        else:
            cooldown = _ceil_div(cd * 100, recovery_pct)
        uses = stored
    else:
        if stored != 0:
            raise ValueError("stored_uses must be 0 without a cooldown")
        cooldown, uses = 0, 1
    return duration, cooldown, uses
