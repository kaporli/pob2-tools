"""Scripted continuous clock for chayula traces (#160).

Time is integer ms, lengths are metres. ``run`` executes script steps on a
carried ``ClockState`` and returns ``(new_state, trace)``. The input state is
never mutated, so a failed step leaves it intact. Splitting a run at
``until_ms`` and resuming with the same script gives the same final state and
the same ordered trace as one uninterrupted run.

A travel step (walk, dash) stays in ``state.active`` until it completes. That
is the traversal lock: no other step starts while it is in flight.
Trace entries are dicts with ``t`` (emission time, non-decreasing) and ``ev``.
Movement is reported once, in the interval emitted when the step completes.
Intervals of different activities may overlap; ``elapsed`` is the single clock.
"""
from __future__ import annotations

import copy
import math
from fractions import Fraction

from . import scenarios
from dataclasses import dataclass, field

DEFAULT_SPEED = 10.0  # m/s when start.speed and the step give none
TRAVEL = ("walk", "dash")
EPS = 1e-9


class ClockError(ValueError):
    """Invalid script step."""


@dataclass
class ClockState:
    t: int = 0
    pos: tuple = (0.0, 0.0)
    speed: float = DEFAULT_SPEED
    res: dict = field(default_factory=dict)        # life, mana, ...
    charges: dict = field(default_factory=dict)
    flasks: dict = field(default_factory=dict)     # id -> charges left
    cooldowns: dict = field(default_factory=dict)  # id -> absolute ready ms
    enemies: dict = field(default_factory=dict)    # id -> {pack, pos, life}
    packs: list = field(default_factory=list)      # packs already set up
    pending: list = field(default_factory=list)    # [t, seq, target] scripted kills
    active: dict | None = None
    cursor: int = 0
    resume_script: list | None = None
    seq: int = 0
    regen: dict = field(default_factory=dict)
    caps: dict = field(default_factory=dict)
    effects: dict = field(default_factory=dict)


def new_state(scn: dict) -> ClockState:
    s = scn["start"]
    skip = ("pos", "speed", "charges", "flasks")
    res = {k: v for k, v in s.items()
           if k not in skip and isinstance(v, (int, float)) and not isinstance(v, bool)}
    rates = {k: Fraction(str(v)) for k, v in s.get("regen", {}).items()}
    if any(v < 0 or k not in res for k, v in rates.items()):
        raise ClockError("invalid resource regeneration")
    return ClockState(regen=rates, caps=dict(res), pos=tuple(float(c) for c in s["pos"]),
                      speed=float(s.get("speed", DEFAULT_SPEED)), res=res,
                      charges=dict(s.get("charges", {})), flasks=dict(s.get("flasks", {})))


def _dist(a, b) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _length(path) -> float:
    return sum(_dist(a, b) for a, b in zip(path, path[1:]))


def _along(path, d: float) -> tuple:
    for a, b in zip(path, path[1:]):
        seg = _dist(a, b)
        if seg > 0 and d <= seg:
            f = d / seg
            return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
        d -= seg
    return tuple(path[-1])


def _ms(value):
    if type(value) is not int or value < 0:
        raise ClockError("expected nonnegative integer milliseconds")
    return value


def _req(p: dict, key: str):
    if key not in p:
        raise ClockError("%s needs %r" % (p.get("op"), key))
    return p[key]


def _advance(st: ClockState, to: int, trace: list) -> None:
    if to < st.t:
        raise ClockError("cannot move the clock back from %d to %d" % (st.t, to))
    for key, rate in st.regen.items():
        st.res[key] = min(st.caps[key], st.res[key] + rate * (to - st.t) / 1000)
    st.effects = {k: end for k, end in st.effects.items() if end > to}
    st.pending.sort()
    while st.pending and st.pending[0][0] <= to:
        t, _, target = st.pending.pop(0)
        if target in st.enemies:
            del st.enemies[target]
            trace.append({"t": t, "ev": "kill", "target": target})
    st.t = to


def _complete(st: ClockState, trace: list) -> None:
    a = st.active
    _advance(st, a["t1"], trace)
    st.active = None
    if a["op"] in TRAVEL:
        st.pos = tuple(a["path"][-1])
    elif a["op"] == "attack":
        e = st.enemies.get(a["target"])
        if e is None:
            trace.append({"t": st.t, "ev": "target_gone", "target": a["target"]})
        else:
            e["life"] -= a["damage"]
            if e["life"] <= 0:
                del st.enemies[a["target"]]
                trace.append({"t": st.t, "ev": "kill", "target": a["target"]})
            else:
                trace.append({"t": st.t, "ev": "hit", "target": a["target"], "life": e["life"]})
    item = {"t": st.t, "ev": "interval", "act": a["op"], "t0": a["t0"], "t1": a["t1"]}
    if a["op"] in TRAVEL:
        item["m"] = a["dist"]
    trace.append(item)


def _bookkeep(scn: dict, st: ClockState, step: dict, trace: list) -> None:
    pid = _req(step, "pack")
    pack = next((q for q in scn.get("packs", []) if q["id"] == pid), None)
    if pack is None:
        raise ClockError("unknown pack %r" % pid)
    if step["op"] == "setup":
        if pid in st.packs:
            raise ClockError("pack %r is already set up" % pid)
        st.packs.append(pid)
        trigger = pack.get("trigger", {"type": "start"})
        kind = trigger["type"]
        if kind == "time" and st.t < trigger["at_ms"]:
            raise ClockError("pack is not ready")
        if kind == "proximity" and _dist(st.pos, pack["pos"]) > trigger["radius"]:
            raise ClockError("outside pack trigger")
        if kind == "kill" and (trigger["ref"] not in st.packs or
                any(e["pack"] == trigger["ref"] for e in st.enemies.values())):
            raise ClockError("previous pack alive")
        for i, off in enumerate(pack["offsets"]):
            stats = pack.get("leader") if i == 0 and pack.get("leader") else pack["members"]
            st.enemies["%s.%d" % (pid, i)] = {
                "pack": pid, "life": stats["life"],
                "pos": (pack["pos"][0] + off[0], pack["pos"][1] + off[1])}
        trace.append({"t": st.t, "ev": "setup", "pack": pid})
    else:
        if pid not in st.packs:
            raise ClockError("pack not set up")
        alive = sorted(k for k, e in st.enemies.items() if e["pack"] == pid)
        trace.append({"t": st.t, "ev": "cleanup", "pack": pid, "alive": alive})


def _start_t(st: ClockState, step: dict) -> int:
    return _ms(step.get("at", st.t))


def _start(scn: dict, st: ClockState, step: dict, trace: list) -> None:
    op = step.get("op")
    if st.res.get("life", 1) <= 0:
        raise ClockError("dead character")
    if op in ("setup", "cleanup"):
        _advance(st, _start_t(st, step), trace)
        _bookkeep(scn, st, step, trace)
        if "ms" in step:
            st.active = {"op": op, "t0": st.t, "t1": st.t + _ms(step["ms"])}
        return
    cfg = scn.get("actions", {})
    if op not in cfg:
        raise ClockError("action %r is not declared by the scenario" % op)
    p = {**step, **cfg[op]}
    at = _start_t(st, step)
    if at < st.t:
        raise ClockError("step at %d is before the clock at %d" % (at, st.t))
    _advance(st, at, trace)
    path, dist, ms = [st.pos], 0.0, _ms(p.get("ms", 0))
    if op in TRAVEL:
        pts = p["path"] if "path" in p else [_req(p, "to")]
        path += [tuple(float(c) for c in q) for q in pts]
        if len(path) < 2 or any(len(q) != 2 or not all(map(math.isfinite, q)) for q in path):
            raise ClockError("invalid travel path")
        dist = _length(path)
        if op == "dash":
            if len(path) != 2:
                raise ClockError("dash takes one target")
            if dist > _req(p, "range") + EPS:
                raise ClockError("dash of %.3f m exceeds range %s" % (dist, p["range"]))
            ms = _ms(_req(p, "ms"))
        else:
            speed = float(p.get("speed", st.speed))
            if not math.isfinite(speed) or speed <= 0:
                raise ClockError("invalid speed")
            if len(path) == 2 and speed.is_integer() and all(
                    v.is_integer() for point in path for v in point):
                ms = scenarios.travel_ms(tuple(map(int, path[0])), tuple(map(int, path[1])),
                                         int(speed))
            else:
                ms = math.ceil(dist * 1000 / speed)
        for ob in scn.get("obstacles", []):
            if op in ob.get("blocks", []) and any(
                    scenarios.blocked({"obstacles": [ob]}, tuple(map(Fraction, a)),
                                      tuple(map(Fraction, b)), op) for a, b in zip(path, path[1:])):
                trace.append({"t": st.t, "ev": "blocked", "op": op, "obstacle": ob["id"]})
                if op == "dash" and "walk" in cfg:
                    _start(scn, st, {"op": "walk", "to": path[-1]}, trace)
                    return
                raise ClockError("path blocked")
    elif op == "attack":
        if not math.isfinite(p.get("damage", 0)) or p.get("damage", 0) < 0:
            raise ClockError("invalid damage")
        e = st.enemies.get(_req(p, "target"))
        if e is None:
            raise ClockError("target %r is not alive" % p["target"])
        if "range" in p and _dist(st.pos, e["pos"]) > p["range"] + EPS:
            raise ClockError("target %r is out of range" % p["target"])
    elif op == "flask":
        if st.flasks.get(_req(p, "id"), 0) < 1:
            raise ClockError("flask %r is empty" % p["id"])
    for key, store in (("cost", st.res), ("charge_cost", st.charges)):
        for name, need in p.get(key, {}).items():
            if not math.isfinite(need) or need < 0 or store.get(name, 0) < need:
                raise ClockError("not enough %s: need %s, have %s" % (name, need, store.get(name, 0)))
    cd = p.get("cooldown")
    if cd and st.cooldowns.get(cd["id"], 0) > st.t:
        raise ClockError("%s is on cooldown until %d" % (cd["id"], st.cooldowns[cd["id"]]))
    for key, store in (("cost", st.res), ("charge_cost", st.charges)):
        for name, need in p.get(key, {}).items():
            store[name] = store.get(name, 0) - need
    if st.res.get("life", 1) <= 0:
        raise ClockError("cannot pay lethal cost")
    if cd:
        st.cooldowns[cd["id"]] = st.t + _ms(cd["ms"])
    for kill in p.get("kills", []):
        if kill["target"] not in st.enemies:
            raise ClockError("kill target %r is not alive" % kill["target"])
        st.seq += 1
        st.pending.append([st.t + _ms(kill["after_ms"]), st.seq, kill["target"]])
    if op == "flask":
        st.flasks[p["id"]] -= 1
        if p.get("effect_ms"):
            st.effects[p["id"]] = st.t + _ms(p["effect_ms"])
        if "heal" in p:
            cap = scn["start"].get("life", st.res.get("life", 0))
            st.res["life"] = min(cap, st.res.get("life", 0) + p["heal"])
        trace.append({"t": st.t, "ev": "interval", "act": "flask", "id": p["id"],
                      "t0": st.t, "t1": st.t + int(p.get("effect_ms", 0))})
        return
    st.active = {"op": op, "t0": st.t, "t1": st.t + ms, "path": path, "dist": dist,
                 "target": p.get("target"), "damage": p.get("damage", 0)}


def run(scn: dict, state: ClockState, script: list, until_ms: int | None = None):
    """Run ``script`` from ``state.cursor``; stop before work that starts after
    ``until_ms``. A step in flight is kept in ``state.active`` and resumes on
    the next call. The cursor resets to 0 once the script is exhausted."""
    if until_ms is not None and _ms(until_ms) < state.t:
        raise ClockError("cannot rewind")
    if state.resume_script is not None and state.resume_script != script:
        raise ClockError("resume requires the same script")
    st, trace, done = copy.deepcopy(state), [], False
    while True:
        a = st.active
        if a:
            if until_ms is not None and a["t1"] > until_ms:
                break
            _complete(st, trace)
            continue
        if st.cursor >= len(script):
            st.cursor, done = 0, True
            break
        step = script[st.cursor]
        if until_ms is not None and _start_t(st, step) > until_ms:
            break
        st.cursor += 1
        _start(scn, st, step, trace)
    if not done and until_ms is not None:
        if until_ms > st.t:
            _advance(st, until_ms, trace)
        a = st.active
        if a and a["op"] in TRAVEL and a["t1"] > a["t0"]:
            f = min(max((st.t - a["t0"]) / (a["t1"] - a["t0"]), 0.0), 1.0)
            st.pos = _along(a["path"], a["dist"] * f)
    st.resume_script = None if done else copy.deepcopy(script)
    return st, trace


def finish(scn: dict, st: ClockState) -> dict:
    """Success needs: nothing in flight, every required pack set up and dead,
    the finish area reached and the timeout kept."""
    required = scn.get("required", [])
    left = sorted(st.enemies)
    unset = [q for q in required if q not in st.packs]
    fin = scn.get("finish")
    if st.res.get("life", 1) <= 0:
        reason = "death"
    elif st.active or st.cursor or st.resume_script is not None:
        reason = "unfinished"
    elif left or unset:
        reason = "survivors"
    elif fin and _dist(st.pos, fin["pos"]) > fin.get("radius", 0) + EPS:
        reason = "off_finish"
    elif st.t > scn.get("timeout_ms", math.inf):
        reason = "timeout"
    else:
        reason = None
    return {"ok": reason is None, "reason": reason, "elapsed": st.t,
            "survivors": left, "unset": unset}
