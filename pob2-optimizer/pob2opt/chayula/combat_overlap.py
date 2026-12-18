"""2D ray versus circle overlap counts. Geometry sensitivity only."""
import math


def _num(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a real number, got {value!r}")
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return float(value)


def _validate(count, spread_deg, targets, phase):
    if isinstance(count, bool) or not isinstance(count, int):
        raise TypeError(f"count must be an int, got {count!r}")
    if count < 0:
        raise ValueError("count must be >= 0")
    spread = _num(spread_deg, "spread_deg")
    if not 0.0 <= spread <= 360.0:
        raise ValueError("spread_deg must be within [0, 360]")
    phase = _num(phase, "phase")
    if not 0.0 <= phase < 1.0:
        raise ValueError("phase must be within [0, 1)")
    try:
        items = list(targets)
    except TypeError:
        raise TypeError("targets must be an iterable of (x, y, radius)")
    circles = []
    for i, t in enumerate(items):
        try:
            x, y, r = t
        except (TypeError, ValueError):
            raise ValueError(f"target {i} must be an (x, y, radius) triple")
        x, y, r = _num(x, f"target {i} x"), _num(y, f"target {i} y"), _num(r, f"target {i} radius")
        if r <= 0.0:
            raise ValueError(f"target {i} radius must be > 0")
        circles.append((x, y, r))
    return spread, phase, circles


def _hit_distance(dx, dy, circle):
    """Distance along the unit ray to the circle, or None if it misses.

    An origin inside the circle counts as a hit at distance 0.
    """
    cx, cy, r = circle
    b = dx * cx + dy * cy
    disc = b * b - (cx * cx + cy * cy - r * r)
    if disc < 0.0:
        return None
    root = math.sqrt(disc)
    if b + root < 0.0:
        return None
    return max(b - root, 0.0)


def contacts(count, spread_deg, targets, phase=0.5):
    """Count rays whose nearest hit is each target.

    The actor sits at the origin facing +x. `count` rays fill a fan of
    `spread_deg` degrees centered on +x. Ray i points at
    -spread/2 + (i + phase) * spread / count, so phase 0.5 gives midpoint
    directions and 360 degrees gives an even full-circle proxy with no
    duplicated end ray. Each ray scores only its nearest target; equal
    distances go to the lowest index.

    targets: iterable of (x, y, radius). Returns a tuple of int hit counts,
    one per target.
    """
    spread, phase, circles = _validate(count, spread_deg, targets, phase)
    hits = [0] * len(circles)
    step = spread / count if count else 0.0
    for i in range(count):
        angle = math.radians(-spread / 2.0 + (i + phase) * step)
        dx, dy = math.cos(angle), math.sin(angle)
        best, best_idx = None, -1
        for idx, circle in enumerate(circles):
            d = _hit_distance(dx, dy, circle)
            if d is not None and (best is None or d < best):
                best, best_idx = d, idx
        if best_idx >= 0:
            hits[best_idx] += 1
    return tuple(hits)
