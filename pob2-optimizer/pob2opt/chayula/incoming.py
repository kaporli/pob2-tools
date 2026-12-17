"""Incoming hit accounting for one character: exact mitigation, capped regen, death."""
from fractions import Fraction

from . import scenarios


class Life:
    """Mutable life pool. Time only moves forward; death stops all accounting."""

    def __init__(self, maximum: int, mitigation: int, regen: int):
        if (any(type(x) is not int for x in (maximum, mitigation, regen))
                or maximum <= 0 or not 0 <= mitigation <= 100 or regen < 0):
            raise ValueError("invalid defenses")
        self.maximum = Fraction(maximum)
        self.mitigation = mitigation
        self.regen = regen
        self.hp = Fraction(maximum)
        self.minimum = Fraction(maximum)
        self.t = 0
        self.trace = []
        self.death = None
        self._due = {}

    @property
    def dead(self) -> bool:
        return self.death is not None

    def activate(self, sc: dict, seed: int, pack_id: str, t: int) -> None:
        """Schedule every entity of a pack; first hit is t plus the seeded pack phase."""
        if t < self.t:
            raise ValueError("cannot activate in the past")
        phase = None
        for ev in scenarios.event_inputs(sc, seed):
            if ev["id"] == f"{pack_id}.phase":
                phase = ev["t"]
        if phase is None:
            raise ValueError("unknown pack")
        for e in scenarios.entities(sc):
            if e["pack"] != pack_id:
                continue
            hit = e["hit"]
            if hit["interval_ms"] <= 0:
                raise ValueError("hit interval must be positive")
            self._due[e["id"]] = [t + phase, hit["interval_ms"], Fraction(hit["damage"])]

    def _regen_to(self, t: int) -> None:
        if t > self.t:
            gain = Fraction(self.regen * (t - self.t), 1000)
            self.hp = min(self.maximum, self.hp + gain)
            self.t = t

    def advance(self, end: int, alive: set) -> None:
        """Process hits up to and including end in (time, id) order."""
        if end < self.t:
            raise ValueError("cannot rewind")
        keep = Fraction(100 - self.mitigation, 100)
        while not self.dead:
            for eid in [k for k in self._due if k not in alive]:
                del self._due[eid]
            ready = [(v[0], k) for k, v in self._due.items() if v[0] <= end]
            if not ready:
                break
            when, eid = min(ready)
            slot = self._due[eid]
            slot[0] += slot[1]
            self._regen_to(max(when, self.t))
            dmg = slot[2] * keep
            self.hp -= dmg
            self.minimum = min(self.minimum, self.hp)
            died = self.hp <= 0
            self.trace.append({"t": self.t, "id": eid, "dmg": dmg, "hp": self.hp, "dead": died})
            if died:
                self.death = self.t
        if not self.dead:
            self._regen_to(end)
