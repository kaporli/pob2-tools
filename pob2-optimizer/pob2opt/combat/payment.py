"""Mana payment and linear recovery in exact integer units."""
U = 60_000_000


def _int(name, v, lo=None, hi=None):
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"{name} must be an integer")
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise ValueError(f"{name} out of range: {v}")
    return v


class Balance:
    """Exact mana accounting in units of 1/60,000,000 mana.

    Regen: regen_per_s * 60 units per microsecond.
    Drain: rate_per_minute units per microsecond.
    """

    def __init__(self, actor):
        mana = _int("mana", actor.mana, 0)
        top = actor.mana_max
        top = mana if top is None else _int("mana_max", top, 0)
        reserved = _int("mana_reserved", actor.mana_reserved, 0)
        rem = _int("mana_remainder", actor.mana_remainder, 0, 999999)
        sub = _int("mana_subunit", actor.mana_subunit, 0, 59)
        self._regen = _int("mana_regen_per_s", actor.mana_regen_per_s, 0)
        if actor.mana_max is None and (reserved or self._regen or rem or sub):
            raise ValueError("mana_max required for recovery or reservation")
        if reserved > top:
            raise ValueError("mana_reserved exceeds mana_max")
        self._cap = (top - reserved) * U
        self._pool = mana * U + rem * 60 + sub
        if self._pool > self._cap:
            raise ValueError("starting mana exceeds unreserved pool")
        self._t = 0
        self._end = None
        self._rate = 0
        self.drained_units = 0

    def _set(self, value):
        self._pool = max(0, min(self._cap, value))

    def advance(self, now_us):
        now = _int("now_us", now_us, self._t)
        if self._end is not None and self._t < self._end:
            stop = min(now, self._end)
            dt = stop - self._t
            self._set(self._pool + (self._regen * 60 - self._rate) * dt)
            self.drained_units += self._rate * dt
            self._t = stop
        if self._end is not None and self._t >= self._end:
            self._end = None
            self._rate = 0
        self._set(self._pool + self._regen * 60 * (now - self._t))
        self._t = now

    def try_start(self, now_us, cost, rate_per_minute, duration_us):
        self.advance(now_us)
        cost = _int("cost", cost, 0)
        rate = _int("rate_per_minute", rate_per_minute, 0)
        duration = _int("duration_us", duration_us, 1)
        if self._end is not None:
            raise ValueError("overlapping drain schedules")
        left = self._pool - cost * U
        if left < 0:
            return False
        net = self._regen * 60 - rate
        if net < 0 and left + net * duration < 0:
            return False
        self._pool = left
        if rate:
            self._end = self._t + duration
            self._rate = rate
        return True

    def parts(self):
        whole, sub_units = divmod(self._pool, U)
        remainder, subunit = divmod(sub_units, 60)
        return (whole, remainder, subunit)
