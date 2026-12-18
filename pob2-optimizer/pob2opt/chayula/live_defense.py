from dataclasses import dataclass
from fractions import Fraction


def _frac(x, name):
    if isinstance(x, bool) or not isinstance(x, (int, Fraction)):
        raise TypeError(f"{name} must be int or Fraction, got {type(x).__name__}")
    return Fraction(x)


def _int(x, name):
    if isinstance(x, bool) or not isinstance(x, int):
        raise TypeError(f"{name} must be int, got {type(x).__name__}")
    return x


@dataclass(frozen=True)
class Defense:
    """shield: energy shield pool. resistance: percent, may be negative, max 100.
    regen: life per second. avoid: percent of hits avoided, 0..100."""
    shield: int
    resistance: int
    regen: Fraction
    avoid: int = 0

    def __post_init__(self):
        if _int(self.shield, "shield") < 0:
            raise ValueError("shield must be nonnegative")
        if _int(self.resistance, "resistance") > 100:
            raise ValueError("resistance must be at most 100")
        if not isinstance(self.regen, Fraction) or self.regen < 0:
            raise ValueError("regen must be a nonnegative Fraction")
        if not 0 <= _int(self.avoid, "avoid") <= 100:
            raise ValueError("avoid must be in 0..100")


def replay(trace, life, defense, phase=0, *, gains=()):
    """Replay recorded zero-mitigation events (dicts t in ms, id, raw Fraction).

    Events are ordered by t, ties keep trace order. Life regenerates between
    hits up to the starting life. Shield absorbs first and never recharges.
    Evasion is a deterministic accumulator: acc starts at phase, gains avoid
    per hit, and a hit is avoided when acc reaches 100 (then acc -= 100).
    """
    if not isinstance(defense, Defense):
        raise TypeError("defense must be a Defense")
    max_life = _frac(life, "life")
    if max_life <= 0:
        raise ValueError("life must be positive")
    if not 0 <= _int(phase, "phase") <= 99:
        raise ValueError("phase must be in 0..99")
    events = []
    for i, ev in enumerate(trace):
        if not isinstance(ev, dict) or not {"t", "id", "raw"} <= ev.keys():
            raise ValueError(f"event {i} must be a dict with t, id, raw")
        t = _int(ev["t"], f"event {i} t")
        raw = _frac(ev["raw"], f"event {i} raw")
        if t < 0 or raw < 0:
            raise ValueError(f"event {i} needs t >= 0 and raw >= 0")
        events.append((t, raw))
    for t, amount in gains:
        if _int(t, "gain time") < 0 or _frac(amount, "gain") < 0:
            raise ValueError("invalid life gain")
        if amount:
            events.append((t, -amount))
    # Stable sort. Incoming damage resolves before recovery at identical times.
    events.sort(key=lambda e: e[0])

    mult = Fraction(100 - defense.resistance, 100)
    cur, shield, acc = max_life, defense.shield, phase
    life_min, avoided, hits, death_ms = max_life, 0, 0, None
    last_t = events[0][0] if events else 0
    for t, raw in events:
        cur = min(max_life, cur + defense.regen * Fraction(t - last_t, 1000))
        last_t = t
        if raw < 0:
            cur = min(max_life, cur - raw)
            continue
        hits += 1
        acc += defense.avoid
        if acc >= 100:
            acc -= 100
            avoided += 1
            continue
        dmg = raw * mult
        absorbed = min(shield, dmg)
        shield -= absorbed
        cur -= dmg - absorbed
        life_min = min(life_min, cur)
        if cur <= 0:
            death_ms = t
            break
    return {"life_min": life_min, "life_end": cur, "shield_end": shield,
            "avoided": avoided, "death_ms": death_ms, "hits": hits}


def exposure(row, avoid, regen, phases=(0, 25, 50, 75), *, on_attack=0, on_kill=0):
    """Reprice a fixed attack schedule under one incoming element at a time."""
    from .live_proxy import compare

    args = [row[k] for k in ("hit", "rate", "mana", "cost", "regen", "speed", "life")]
    runs = compare(*args, mitigation=100, capture_hits=True)["runs"]
    results = []
    for run in runs:
        trace = run.pop("incoming")
        gains = [(t, on_attack) for t in run["attack_times"]]
        gains.extend((t, on_kill) for t in run["kill_times"])
        for element in ("fire", "cold", "lightning"):
            d = Defense(row["es"], row[element], Fraction(str(regen)), avoid)
            for phase in phases:
                outcome = replay(trace, row["life"], d, phase, gains=gains)
                results.append(dict(scenario=run["scenario"], seed=run["seed"],
                                    order=run["order"], element=element, phase=phase,
                                    window_ms=run["elapsed_ms"], trace_status=run["status"],
                                    **outcome))
    return results
