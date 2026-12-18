import math

GAINS = ("gain", "leech")


def _num(value, name, low=0.0):
    if isinstance(value, bool):
        raise ValueError("numeric input required")
    try:
        x = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number")
    if not math.isfinite(x) or x < low:
        raise ValueError(f"invalid {name}: {value!r}")
    return x


def _clean_events(events):
    out = []
    for ev in events:
        try:
            ms, kind, amount = ev
        except (TypeError, ValueError):
            raise ValueError(f"bad event: {ev!r}")
        if kind not in (*GAINS, "fire", "cold", "lightning", "chaos", "physical"):
            raise ValueError(f"bad event kind: {kind!r}")
        out.append((_num(ms, "event time"), kind, _num(amount, "event amount")))
    # Stable sort: at equal times, incoming damage comes before gains.
    out.sort(key=lambda e: (e[0], e[1] in GAINS))
    return out


def replay(life, shield, resists, regen, recharge, delay_ms, events, leech_ms=1000):
    """Replay events against life and energy shield.

    regen and recharge are per second. Returns death_ms (None if survived),
    life_end, shield_end and life_min.
    """
    max_life = _num(life, "life")
    if max_life <= 0:
        raise ValueError("life must be positive")
    max_es = _num(shield, "shield")
    regen_ms = _num(regen, "regen") / 1000.0
    recharge_ms = _num(recharge, "recharge") / 1000.0
    delay = _num(delay_ms, "delay_ms")
    leech_len = _num(leech_ms, "leech_ms")
    res = {}
    for k, v in (resists or {}).items():
        res[k] = min(_num(v, "resist", -math.inf), 100.0)
    evs = _clean_events(events)

    cur_life, cur_es = max_life, max_es
    life_min = cur_life
    leeches = []  # [end_ms, rate_per_ms]
    recharge_at = -math.inf  # time recharge (re)starts
    t = evs[0][0] if evs else 0.0

    def advance(to):
        nonlocal t, cur_life, cur_es, leeches
        while t < to:
            leeches = [l for l in leeches if l[0] > t]
            stops = [to] + [l[0] for l in leeches if l[0] < to]
            if t < recharge_at < to:
                stops.append(recharge_at)
            nxt = min(stops)
            dt = nxt - t
            rate = regen_ms + sum(l[1] for l in leeches)
            cur_life = min(max_life, cur_life + rate * dt)
            if cur_life >= max_life:
                leeches.clear()
            if t >= recharge_at:
                cur_es = min(max_es, cur_es + recharge_ms * dt)
            t = nxt

    for ms, kind, amount in evs:
        advance(ms)
        t = ms
        if kind == "gain":
            cur_life = min(max_life, cur_life + amount)
            if cur_life >= max_life:
                leeches.clear()
        elif kind == "leech":
            if leech_len <= 0:
                cur_life = min(max_life, cur_life + amount)
            elif amount > 0 and cur_life < max_life:
                leeches.append([ms + leech_len, amount / leech_len])
        else:
            dmg = amount * (1.0 - res.get(kind, 0.0) / 100.0)
            if dmg > 0:
                recharge_at = ms + delay
                absorbed = min(cur_es, dmg)
                cur_es -= absorbed
                cur_life -= dmg - absorbed
                life_min = min(life_min, cur_life)
                if cur_life <= 0:
                    return {
                        "death_ms": ms,
                        "life_end": 0.0,
                        "shield_end": cur_es,
                        "life_min": min(life_min, 0.0),
                    }

    return {
        "death_ms": None,
        "life_end": cur_life,
        "shield_end": cur_es,
        "life_min": life_min,
    }
