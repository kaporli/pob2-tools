import math
from fractions import Fraction


def _num(value, label, positive=False):
    """Parse a number exactly via its string form."""
    if isinstance(value, bool):
        raise TypeError(f"{label} must be a number")
    try:
        result = Fraction(str(value).strip())
    except (ValueError, ZeroDivisionError):
        raise ValueError(f"{label} is not a valid number: {value!r}") from None
    if result < 0 or (positive and result == 0):
        raise ValueError(f"{label} must be {'positive' if positive else 'non-negative'}")
    return result


def _ceil(fraction):
    return math.ceil(fraction)


def schedule(skills, cycle, mana, regen, duration_ms):
    """Simulate a repeating skill cycle under a mana limit.

    skills: name -> {"rate": uses/sec, "cost": mana}. Numbers may be str.
    cycle: non-empty tuple of skill names, repeated until duration_ms.
    mana: maximum mana, also the starting mana. regen: mana per second.

    Cost is paid when a use starts. Regen applies while the skill is locked
    (1/rate seconds, rounded up to whole ms) and while waiting for mana
    (wait rounded up to whole ms). Mana is capped at the maximum.
    A use that would end after duration_ms is not started (no partial hits).
    If a cost can never be paid (above max mana, or no regen to wait on),
    the schedule stops with blocked=True.

    wait_ms includes the idle tail, mana_wait_ms counts only resource waits.
    Returns {"events": [(end_ms, name), ...], "wait_ms": int,
             "mana_end": Fraction, "blocked": bool}.
    """
    if not isinstance(skills, dict) or not skills:
        raise ValueError("skills must be a non-empty dict")
    if not isinstance(cycle, tuple) or not cycle:
        raise ValueError("cycle must be a non-empty tuple")
    if isinstance(duration_ms, bool) or not isinstance(duration_ms, int) or duration_ms < 0:
        raise ValueError("duration_ms must be a non-negative int")
    max_mana = _num(mana, "mana")
    regen = _num(regen, "regen")

    parsed = {}
    for name, spec in skills.items():
        if not isinstance(spec, dict) or "rate" not in spec or "cost" not in spec:
            raise ValueError(f"skill {name!r} needs 'rate' and 'cost'")
        rate = _num(spec["rate"], f"{name} rate", positive=True)
        cost = _num(spec["cost"], f"{name} cost")
        parsed[name] = (cost, _ceil(1000 / rate))
    for name in cycle:
        if name not in parsed:
            raise ValueError(f"cycle uses unknown skill {name!r}")

    events = []
    now = 0
    waited = 0
    current = max_mana
    idle_tail = 0
    blocked = False
    index = 0
    while now < duration_ms:
        name = cycle[index % len(cycle)]
        cost, lock = parsed[name]
        wait = 0
        if current < cost:
            if cost > max_mana or regen == 0:
                waited += duration_ms - now
                blocked = True
                break
            wait = _ceil((cost - current) / regen * 1000)
        if now + wait + lock > duration_ms:
            idle_tail = max(0, duration_ms - now - wait)
            waited += min(wait, duration_ms - now)
            break
        after_wait = min(max_mana, current + regen * wait / 1000)
        current = min(max_mana, after_wait - cost + regen * lock / 1000)
        now += wait + lock
        waited += wait
        events.append((now, name))
        index += 1

    current = min(max_mana, current + regen * (duration_ms - now) / 1000)
    return {"events": events, "wait_ms": waited + idle_tail, "mana_wait_ms": waited, "mana_end": current, "blocked": blocked}
