"""What the player does in a fight, second by second (#351): the uses of buff skills inside the survival timeline (`combat.sustain.survives`).
Spec: docs/specs/granted-buffs.md.

One cast runs at a time, and nothing a use gives is there before its cast ends. A use is paid when its cast starts. The enemy's hits decide when a
Guard is gone, so the timeline of the hits and this line run together; `alone` runs the line without an enemy."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

NEVER = float("inf")
SAME_S = 1e-9  # two times this close are the same
RETRY_S = 0.5  # a use the pools cannot pay is tried again after this long


@dataclass(frozen=True)
class Use:
    """One buff the player uses again and again. Seconds; resources are "life", "mana" and "energy_shield".

    cast_s: the cast. first_s: no cast starts sooner. every_s: from one cast's start to the next at least. hold_s: the effect after the cast.
    rest_s: from the end of the effect to the next cast at least; 0: the next one does not wait for that end. times: uses in the fight at most. gathers_s: what the use spends gathers this long
    after the last Guard is gone (or the fight began), the cast included; None when it needs no such time. guard: (amount, seconds). flows:
    ((resource, per second, from, to), ...), seconds after the cast. takes, pays: ((resource, amount), ...) taken at the end of the cast, and paid at
    its start; the use waits while Life or Energy Shield cannot spare them. ends_at_one: the effect ends when Life reaches 1. ends_form: a skill that
    is no Spell, whose cast ends such an effect."""

    name: str
    cast_s: float = 0.0
    first_s: float = 0.0
    every_s: float = 0.0
    hold_s: float = 0.0
    rest_s: float = 0.0
    times: int = 10 ** 9
    gathers_s: float | None = None
    guard: tuple = ()
    flows: tuple = ()
    takes: tuple = ()
    pays: tuple = ()
    ends_at_one: bool = False
    ends_form: bool = False


@dataclass(frozen=True)
class Stacks:
    """Armour from the Energy Shield a hit removes (Barkskin): percent of it, a stack per hit for `seconds`, together at most `most` before the
    build's Armour factor `scale`."""

    percent: float
    seconds: float
    most: float
    scale: float = 1.0


class Line:
    """The state of the uses. done: [[index, cast start, cast end, effect end], ...]."""

    def __init__(self, uses):
        self.uses = tuple(uses)
        self.next = [u.first_s for u in self.uses]
        self.count = [0] * len(self.uses)
        self.cast = None  # (index, end)
        self.done, self.flows = [], []  # flows: [index, resource, per second, start, end]
        self.form = None  # the entry of `done` whose effect ends at 1 Life

    def _start(self, i, guard_end):
        u = self.uses[i]
        if self.count[i] >= u.times:
            return NEVER
        at = self.next[i]
        if u.gathers_s is not None:
            at = max(at, guard_end + max(u.gathers_s - u.cast_s, 0.0))
        return at

    def event(self, now, guard_end):
        """(time, kind, index) of what comes next, not before `now`: "end" of a cast, "start" of a use, "mark" where the Life a form takes changes."""
        out = [(NEVER, 3, "none", -1)]
        if self.cast is not None:
            out.append((self.cast[1], 0, "end", self.cast[0]))
        for i, u in enumerate(self.uses):
            if self.cast is None or not u.cast_s:
                out.append((max(self._start(i, guard_end), now), 1, "start", i))
        if self.form is not None:
            edges = [x for f in self.flows if f[0] == self.form[0] for x in f[3:5] if x > now + 1e-12]
            if edges:
                out.append((min(edges), 2, "mark", -1))
        at, _, kind, i = min(out)
        return at, kind, i

    def start(self, i, at, pools):
        """Begin the use, or put it off when `pools` cannot spare what it costs. Whether it began."""
        u = self.uses[i]
        need = {}
        for res, amount in (*u.pays, *u.takes):
            need[res] = need.get(res, 0.0) + amount
        if any(pools.get(res) is not None and pools[res] - amount < (1 if res == "life" else 0) for res, amount in need.items() if amount):
            self.next[i] = at + RETRY_S
            return False
        if u.ends_form and self.form is not None:
            self.cut(at)
        self.count[i] += 1
        self.next[i] = NEVER
        self.done.append([i, at, at + u.cast_s, at + u.cast_s + u.hold_s])
        if u.cast_s:
            self.cast = i, at + u.cast_s
        return True

    def end(self, i, at, share=1.0):
        """The effect of the use begins. share: the part of what it takes that was there, which scales what it gives."""
        u, entry = self.uses[i], next(d for d in reversed(self.done) if d[0] == i)
        if u.cast_s:
            self.cast = None
        self.flows = [f for f in self.flows if f[4] > at] + [[i, res, per_s * share, at + a, at + b] for res, per_s, a, b in u.flows if b > a and per_s * share]
        self.next[i] = max(entry[1] + u.every_s, entry[3] + u.rest_s if u.rest_s else 0.0)
        if u.ends_at_one and u.hold_s:
            self.form = entry
        return u

    def cut(self, at):
        """The form ends now: Life has reached 1, or the player uses a skill that is no Spell."""
        entry, i = self.form, self.form[0]
        entry[3], self.form = at, None
        self.flows = [f for f in self.flows if f[0] != i]
        self.next[i] = max(entry[1] + self.uses[i].every_s, at + self.uses[i].rest_s)

    def passed(self, at):
        if self.form is not None and self.form[3] <= at:
            self.form = None

    def given(self, resource, start, end):
        return sum(per_s * max(min(b, end) - max(a, start), 0.0) for _, res, per_s, a, b in self.flows if res == resource)


def ready_at(cast_s, plain_s):
    """When the first use of a buff can be ready: at once, and on each half second up to its plain cast time, so that a faster cast takes no
    plan away."""
    return [Fraction(0), *(at - cast_s for at in (Fraction(n, 2) for n in range(1, int(2 * plain_s) + 1)) if at > cast_s)]


def alone(uses, window_s):
    """`Line.done` of a fight in which nobody hits: a Guard lasts its time and every form its own."""
    line, now, guard_end = Line(uses), 0.0, 0.0
    while True:
        at, kind, i = line.event(now, guard_end)
        if at >= window_s:
            return line.done
        now = at
        line.passed(now)
        if kind == "start" and not (line.start(i, at, {}) and line.uses[i].cast_s) or kind == "end":
            u = line.end(i, at)
            if u.guard:
                guard_end = at + u.guard[1]
