"""The hits and the time of one use of a channelled skill and of a skill whose object hits again (#391, standard mode).

One rule for each kind of `catalog.repeats`, for one target. A row is `Open.repeats[skill]`. See docs/specs/open-skills.md, "Channels and repeated
hits". What the client does not state is an assumption and is named in `ASSUMES`; what the number leaves out is named in `OPEN` and only adds damage.
"""
from __future__ import annotations

from fractions import Fraction

from ..catalog.open_skills import BOTH_WEAPONS
from ..catalog.repeats import FIELDS, LOOP, PASSES, RECAST, RELEASE, SHOWN, SKILLS

ASSUMES = {
    LOOP: "inferred: the player channels once for the whole window of the enemy profile and the target stays within reach",
    RELEASE: "inferred: the player releases as early as the client lets him, every target of the release is hit once, and the end animation plays out",
    SHOWN: "inferred: every projectile of the barrage hits the target, and the next use cuts the end animation short, as in the time the client shows",
    RECAST: "inferred: an enemy is in range when the object appears, and the player uses the skill again at once",
    PASSES: "inferred: the object of each use passes over the target once",
}
OPEN = {
    RELEASE: "what a longer channel, its stages or a perfectly timed release add",
    SHOWN: "the projectiles the build adds, what holding the channel longer adds, and the empowered barrage of a Power Charge",
    PASSES: "the hits of one object after its interval, while it stays on the target",
}

LEFT = {PASSES: frozenset(FIELDS[PASSES][0].values())}  # kept in the snapshot, but no score changes with them


def both_weapons(row, flagged):
    """Whether each hit is one of each of two worn weapons. flagged: the client's flag for it on the skill."""
    return row is not None and row["kind"] == LOOP and flagged


def dual_speed_pct(row):
    """The final attack speed multiplier with two weapons, as a percent."""
    return 100 + row["dual_speed_pct"] if row is not None and row["kind"] == LOOP else 100


def by_totem(row):
    """Whether one hit for each use also holds for a totem: a new object fires at once, whoever casts it (0x1cd5b20)."""
    return row is not None and row["kind"] == RECAST


def cost_scales(row):
    """Whether the attack speed of the build, not the skill's own, scales the cost per second (0x27d1bc0)."""
    return bool(row and row.get("cost_scales"))


def interval_us(row, speed_pct):
    """The time between two hits of a recast object: the cast speed shortens it, cut to a whole millisecond (0x27c0f80)."""
    return 1000 * max(int(Fraction(row["interval_ms"] * 100) / Fraction(speed_pct)), 1)


def end_us(row, use_us):
    """The end animation of a channel: its share of the use time, a whole use without one (0x1d7b0a0, 0x1d79bb0, 0x1c203c0)."""
    return Fraction(use_us) * (row["end_pct"] or 100) / 100 * (row["end_permyriad"] or 10000) / 10000


def release_us(row, base_us, use_us):
    """The earliest a channel can be released: the client's minimum channel time (0x27f8fc0), the least time plus a share of the base use time, over
    the speed when the skill says so. Without either the start animation plays out."""
    if not row["lock_pct"] and not row["least_ms"]:
        return Fraction(use_us) * (row["start_pct"] or 100) / 100
    least = 1000 * row["least_ms"] + Fraction(base_us) * row["lock_pct"] / 100
    return least * use_us / base_us if row["lock_scales"] and base_us else least


def use(row, base_us, use_us, cooldown_us, speed_pct):
    """(hits of one use on one target, microseconds of the use). base_us: the use time before speed. use_us: after it.

    An object that is cast again fires at once and then after each interval (0x1cd5b20), until it has fired its hits, its time is over, or a use over
    the limit ends it. A later cast is never better than an early one, whose first hit comes at once."""
    kind = row["kind"]
    if kind == LOOP:
        return row["contacts"], use_us
    if kind == SHOWN:
        return row["hits"], _up(Fraction(use_us) * (100 + row["shown_pct"]) / 100)
    if kind == RELEASE:
        return 1, _up(release_us(row, base_us, use_us) + end_us(row, use_us))
    if kind == RECAST:
        stands = min(1000 * row["lasts_ms"], row["limit"] * max(use_us, cooldown_us))
        return min(row["most_hits"], max(-(-stands // interval_us(row, speed_pct)), 1)), use_us
    return 1, use_us


def _up(us):
    return -(-us // 1)


def share(row, use_us, window_us, dual=False):
    """The part of the loops a channel gets in the window: its start and end animations take time and hit nothing. One loop at least. dual: the use has
    two weapons, whose speed multiplier some ends ignore (0x1d79bb0)."""
    if row is None or row["kind"] != LOOP:
        return Fraction(1)
    first = Fraction(use_us) * (row["start_pct"] or 100) / 100 if row["starts"] else Fraction(0)
    idle = first + end_us(row, Fraction(use_us * dual_speed_pct(row), 100) if dual and row["end_ignores_dual"] else use_us)
    if window_us - idle >= use_us:
        return (window_us - idle) / window_us
    return Fraction(use_us) / (use_us + idle)


# --- what the coverage map may claim -------------------------------------------------------------------------------------------------

READER = "combat/repeats.py (standard mode)"
COST = "the cost per second follows it: read by the reports and `score_mana`, not by the score"
SAME = {RECAST: "read, but the first hit of each use decides the score while a use is shorter than the interval", PASSES: OPEN[PASSES]}
TWO_HANDS_ONLY = frozenset({"ArcticCyclonePlayer"})  # its weapon is a two-handed sword


def claims():
    """{effect id: {stat: (status, reader, reason)}} of the skills' own stats these rules read. A stat is modeled where the count of hits is settled
    and the score changes with it (docs/specs/open-skills.md); with something named in `OPEN` it is partial."""
    out = {}
    for skill, kind in SKILLS.items():
        why = SAME.get(kind) or OPEN.get(kind, "")
        rows = {stat: why for stat in FIELDS[kind][0].values()}
        if kind == LOOP:
            rows[BOTH_WEAPONS] = ""
            if skill in TWO_HANDS_ONLY:
                rows.update({s: "the skill takes no second weapon" for s in (BOTH_WEAPONS, *(FIELDS[LOOP][0][k] for k in ("dual_speed_pct", "end_ignores_dual")))})
        if "cost_scales" in FIELDS[kind][0]:
            rows[FIELDS[kind][0]["cost_scales"]] = COST
        out[skill] = {s: ("partial" if w else "modeled", READER, w) for s, w in sorted(rows.items())}
    return out
