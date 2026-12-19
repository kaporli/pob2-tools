"""Periodic effects for the encounter replay: synthetic tick streams, created lazily.

Groups are scoped to
a target and keyed by explicit effect_id, else by skill. Explicit and implicit
keys never collide. stack runs independent streams, overwrite replaces the
stream, refresh resets the remaining tick count of the active stream.
"""
from __future__ import annotations

from .events import PERIODIC

MODES = ("stack", "refresh", "overwrite")


class UnsupportedEffect(ValueError):
    """The requested combination has no replay rule."""


class _Stream:
    __slots__ = ("skill", "target", "damage", "interval", "left", "effect_id", "key", "live")

    def __init__(self, a, key, effect_id):
        self.skill, self.target = a.skill, a.target
        self.damage, self.interval = a.tick_damage, a.interval_us
        self.left, self.effect_id = a.ticks, effect_id
        self.key, self.live = key, True


class PeriodicEffects:
    def __init__(self, loop):
        self.loop = loop
        self._rules = {}   # group key -> (mode, interval_us or None)
        self._active = {}  # group key -> live stream (refresh and overwrite only)

    @staticmethod
    def _key(a, effect_id):
        return (a.target, True, effect_id) if effect_id else (a.target, False, a.skill)

    def validate(self, a):
        """Check one action and record its group rule. Raises ValueError."""
        effect_id, mode = a.effect_id, a.effect_mode
        if not isinstance(effect_id, str):
            raise UnsupportedEffect("invalid effect_id: %r" % (effect_id,))
        if type(mode) is not str or mode not in MODES:
            raise UnsupportedEffect("invalid effect_mode: %r" % (mode,))
        if a.ticks <= 0:
            if effect_id or mode != "stack":
                raise UnsupportedEffect("effect_id and effect_mode need ticks > 0")
            return
        rule = (mode, a.interval_us if mode == "refresh" else None)
        if self._rules.setdefault(self._key(a, effect_id), rule) != rule:
            raise UnsupportedEffect("inconsistent effect mode or interval for %r on %r"
                             % (effect_id or a.skill, a.target))

    def apply(self, a):
        """Start, refresh or replace a stream. Call at impact time on a live target."""
        effect_id, mode = a.effect_id, a.effect_mode
        key = self._key(a, effect_id)
        old = self._active.get(key)
        if mode == "refresh" and old is not None:
            old.left = a.ticks  # keeps old owner, damage and next tick
            return
        stream = _Stream(a, key, effect_id)
        if mode != "stack":
            if old is not None:
                old.live = False  # its queued tick becomes a suppressed event
            self._active[key] = stream
        self.loop.schedule(self.loop.now_us + a.interval_us, PERIODIC, "tick", stream)

    def tick(self, stream, hit):
        """Handle one tick event. hit(now, kind, skill, target, damage, effect_id) -> alive."""
        if not stream.live:
            return
        now = self.loop.now_us
        alive = hit(now, "tick", stream.skill, stream.target, stream.damage, stream.effect_id)
        stream.left -= 1
        if alive and stream.left > 0:
            self.loop.schedule(now + stream.interval, PERIODIC, "tick", stream)
            return
        stream.live = False
        if self._active.get(stream.key) is stream:
            del self._active[stream.key]
