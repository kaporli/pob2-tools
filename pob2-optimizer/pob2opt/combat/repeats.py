"""The hits and the time of one use of a channelled skill and of a skill whose object hits again (#391, standard mode).

One rule for each kind of `catalog.repeats`, for one target. A row is `Open.repeats[skill]`. See docs/specs/open-skills.md, "Channels and repeated
hits". What the client does not state is an assumption and is named in `ASSUMES`; what the number leaves
out is named in `OPEN`, with the way it errs in `ERRS`.
"""
from __future__ import annotations

from fractions import Fraction

from ..catalog.open_skills import BOTH_WEAPONS
from ..catalog.repeats import FIELDS, LOOP, PASSES, RECAST, RELEASE, SHOWN, SKILLS

ASSUMES = {
    LOOP: "inferred: the player channels once for the whole window of the enemy profile and the target stays within reach",
    RELEASE: "inferred: the player releases as early as the client lets him, after the start animation when the client states no least time, every "
             "target of the release is hit once, and the end animation plays out",
    SHOWN: "inferred: every projectile of the barrage hits the target, and the next use cuts the end animation short, as in the time the client shows",
    RECAST: "inferred: an enemy is in range when the object appears, and the player uses the skill again at once",
    PASSES: "inferred: the object of each use passes over the target once",
}
OPEN = {
    LOOP: "the sand disks or blood waves of a Ready Stance, which deal their own damage, and what an elemental ground surface adds",
    RELEASE: "what a longer channel, its stages or a perfectly timed release add (one kind then has no cooldown)",
    SHOWN: "whether every projectile hits the target and whether the next use cuts the end animation short, which the number takes as met; the "
           "projectiles the build adds, what holding the channel longer adds, and the empowered barrage of a Power Charge",
    PASSES: "the hits of one object after its interval, while it stays on the target",
}

ERRS = {SHOWN: "unknown"}  # the way the count of hits errs with what `OPEN` names, where it is not "low": an assumption may be too good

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
    """The end animation of a channel: its share of the use time, a whole use without a share (0x1d7b0a0, 0x1d79bb0, 0x1c203c0). A channel whose
    animation names no end stops at once (0x1d79540, 0x1d797e0)."""
    if not row["ends"]:
        return Fraction(0)
    return Fraction(use_us) * (row["end_pct"] or 100) / 100 * (row["end_permyriad"] or 10000) / 10000


def least_ms(base_ms, use_ms, lock_pct, least, scales):
    """The client's minimum channel time in whole milliseconds, from the start of the use (0x27f8fc0): the least time plus a share, cut to a whole
    one, of the base use time, then over the speed when the skill says so. base_ms: the use time before every speed modifier, the gem's own too.
    use_ms: after them."""
    ms = least + int(Fraction(base_ms) * lock_pct / 100)
    return int(ms * Fraction(use_ms) / Fraction(base_ms) + Fraction(1, 2)) if scales and base_ms else ms


def release_us(row, base_us, use_us):
    """The earliest a channel is released (`least_ms`). Without a least time the client allows it at once (0x1c1d910); the start animation is taken
    to play out, which makes the use longer."""
    if not row["lock_pct"] and not row["least_ms"]:
        return Fraction(use_us) * (row["start_pct"] or 100) / 100
    return 1000 * least_ms(Fraction(base_us, 1000), Fraction(use_us, 1000), row["lock_pct"], row["least_ms"], row["lock_scales"])


def channel_us(row, base_us, use_us):
    """How long a use channels before its release, 0 for a kind without one. The cooldown starts at the release (0x1c20180) and the cost per second
    ends there (0x1c15530)."""
    return _up(release_us(row, base_us, use_us)) if row["kind"] == RELEASE else 0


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
        return 1, channel_us(row, base_us, use_us) + _up(end_us(row, use_us))
    if kind == RECAST:
        stands = min(1000 * row["lasts_ms"], row["limit"] * max(use_us, cooldown_us))
        return min(row["most_hits"], max(-(-stands // interval_us(row, speed_pct)), 1)), use_us
    return 1, use_us


def _up(us):
    return -(-us // 1)


def loops(row, use_us, window_us, dual=False):
    """(the part of the window in which the loop of a channel hits, the part in which it channels). Its start and end animations take time and hit
    nothing; the end is no channelling. One loop at least. dual: the use has two weapons, whose speed multiplier some ends ignore (0x1d79bb0)."""
    if row is None or row["kind"] != LOOP:
        return Fraction(1), Fraction(1)
    first = Fraction(use_us) * (row["start_pct"] or 100) / 100 if row["starts"] else Fraction(0)
    end = end_us(row, Fraction(use_us * dual_speed_pct(row), 100) if dual and row["end_ignores_dual"] else use_us)
    whole = max(window_us, use_us + first + end)
    return (whole - first - end) / whole, (whole - end) / whole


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
            rows[BOTH_WEAPONS] = why
            if skill in TWO_HANDS_ONLY:
                rows.update({s: "the skill takes no second weapon" for s in (BOTH_WEAPONS, *(FIELDS[LOOP][0][k] for k in ("dual_speed_pct", "end_ignores_dual")))})
        if "cost_scales" in FIELDS[kind][0]:
            rows[FIELDS[kind][0]["cost_scales"]] = COST
        out[skill] = {s: ("partial" if w else "modeled", READER, w) for s, w in sorted(rows.items())}
    return out
