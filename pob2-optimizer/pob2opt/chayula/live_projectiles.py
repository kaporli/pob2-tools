"""live_projectiles.py: conditional projectile sensitivity cases. Stdlib only.

Assumptions (all conditional, no game values):
 A1. One volley fires `projectiles` projectiles. The entire volley doubles
     with probability double_pct/100, on a single proc.
 A2. No-overlap case: each projectile makes a distinct primary contact, so
     distinct primary contacts = min(projectiles fired, eligible_targets).
 A3. Single-target overlap upper case: every projectile hits the same target,
     so hits on that one target = projectiles fired. Independent of chains.
 A4. Chain (only if chain_from_bleeding): assumes ALL primary targets already bleed. Each
     landed projectile gives at most one extra distinct destination, never a
     repeat of a primary contact or earlier chain, bounded by eligible_targets.
     Reported on top of the no-overlap case only.
 A5. Expectations are exact Fractions, per volley.
"""
from fractions import Fraction

ASSUMPTIONS = (
    "double_pct is a per-volley chance to double the projectile count",
    "no_overlap: distinct primary contacts = min(fired, eligible_targets)",
    "single_target_overlap_upper: all fired projectiles hit one target",
    "chain: all primary targets assumed to be bleeding; one distinct extra per landed projectile",
    "chain total bounded by eligible_targets, no repeats; independent of overlap case",
)
MAX_PROJECTILES = 1000


def _int(name, v, lo):
    if isinstance(v, bool) or not isinstance(v, int):
        raise TypeError(f"{name} must be an int")
    if v < lo:
        raise ValueError(f"{name} must be >= {lo}")
    return v


def _pct(v):
    if isinstance(v, bool) or not isinstance(v, (int, float, Fraction)):
        raise TypeError("double_pct must be int, float or Fraction")
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            raise ValueError("double_pct must be finite")
        v = Fraction(str(v))
    v = Fraction(v)
    if not 0 <= v <= 100:
        raise ValueError("double_pct must be within 0..100")
    return v


def projectile_cases(projectiles, double_pct, eligible_targets, chain_from_bleeding=False):
    n = _int("projectiles", projectiles, 1)
    t = _int("eligible_targets", eligible_targets, 1)
    if n > MAX_PROJECTILES:
        raise ValueError(f"projectiles must be <= {MAX_PROJECTILES}")
    if not isinstance(chain_from_bleeding, bool):
        raise TypeError("chain_from_bleeding must be a bool")
    p = _pct(double_pct) / 100
    q = 1 - p
    fired = contacts = chains = Fraction(0)
    for k, w in ((0, q), (n, p)):
        primary = min(n + k, t)
        fired += w * (n + k)
        contacts += w * primary
        chains += w * min(primary, t - primary)
    cases = {
        "assumptions": ASSUMPTIONS,
        "expected_procs_per_volley": p,
        "expected_projectiles_fired": fired,
        "single_target_overlap_upper": {"expected_hits_on_one_target": fired},
        "no_overlap": {"expected_distinct_primary_contacts": contacts},
    }
    if chain_from_bleeding:
        cases["chain_from_bleeding"] = {
            "condition": "all primary targets are already bleeding",
            "expected_extra_chain_destinations": chains,
            "expected_total_distinct_targets": contacts + chains,
        }
    return cases
