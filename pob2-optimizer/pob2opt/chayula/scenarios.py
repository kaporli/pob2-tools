"""Synthetic Chayula scenarios, sealing and verification (#158).

Integers only: metres, m/s, milliseconds, hp, percent. Scenario files hold
inputs, never scores, weights, builds or expected results.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
import sys
from fractions import Fraction
from math import isqrt
from pathlib import Path

from ..domain.identity import canonical_json, content_hash

VERSION = "chayula.scenario/1"
MANIFEST_VERSION = "chayula.scenario-manifest/1"
DEV_SEEDS = (11, 23, 47)
SEALED_COUNT = 10
ROOT = Path(__file__).resolve().parents[3]
HOME = ROOT / "benchmarks" / "chayula" / "scenarios"
MANIFEST = HOME / "manifest.json"
DEV_DIR = HOME / "development"
PROTOCOL = ROOT / "benchmarks" / "chayula" / "protocol.json"

RES = ["physical", "fire", "cold", "lightning", "chaos"]
UNITS = {"length": "m", "speed": "m/s", "time": "ms", "life": "hp",
         "damage": "hp", "res": RES, "res_unit": "pct"}
OUTCOMES = ("death", "overtime", "stall", "incomplete_kill", "success")
PARTS = ("route", "stationary_boss", "moving_boss")

_ID = re.compile(r"[a-z][a-z0-9_.-]{0,63}")
_TOP = ("version", "id", "kind", "split", "units", "seeds", "start", "actions",
        "packs", "obstacles", "finish", "required", "completion", "timeout_ms",
        "stall_ms", "jitter_ms")
_PACK = ("id", "kind", "pos", "offsets", "members", "leader", "trigger", "move")
_PACK_KINDS = ("dense", "scattered", "magic", "rare_adds", "rare_solo",
               "straggler", "boss")
_TRIGGER = {"start": (), "proximity": ("radius",), "time": ("at_ms",),
            "kill": ("ref",)}
_FORBIDDEN = ("weight", "score", "build", "reference", "winner", "expected",
              "answer")


# ------------------------------------------------------------------ loading

def _no_float(text):
    raise ValueError("scenario numbers must be integers")


def parse(raw: bytes):
    return json.loads(raw, parse_float=_no_float, parse_constant=_no_float)


def load(path) -> dict:
    return validate(parse(Path(path).read_bytes()))


def _num(x, what, lo=0, hi=None):
    if type(x) is not int or x < lo or (hi is not None and x > hi):
        raise ValueError(f"bad {what}")


def _fields(d, keys, what):
    if not isinstance(d, dict) or set(d) != set(keys):
        raise ValueError(f"{what} fields")


def _list(x, what):
    if not isinstance(x, list):
        raise ValueError(f"bad {what}")
    return x


def _id(x, what="id"):
    if not isinstance(x, str) or not _ID.fullmatch(x):
        raise ValueError(f"bad {what}")


def _ints(x, n, what, lo, hi):
    if not isinstance(x, list) or len(x) != n:
        raise ValueError(f"bad {what}")
    for c in x:
        _num(c, what, lo, hi)


def _pos(p, what):
    _ints(p, 2, what, -10**6, 10**6)


def _stats(s, what):
    _fields(s, ("life", "res", "hit"), what)
    _num(s["life"], f"{what} life", 1)
    _ints(s["res"], 5, f"{what} res", -100, 90)
    h = s["hit"]
    _fields(h, ("damage", "interval_ms", "type"), f"{what} hit")
    _num(h["damage"], f"{what} damage")
    _num(h["interval_ms"], f"{what} interval", 1)
    if h["type"] not in RES:
        raise ValueError(f"bad {what} damage type")


def _scan_keys(v, path="$"):
    """Reject score, weight, build, reference or answer keys anywhere."""
    if isinstance(v, dict):
        for k, x in v.items():
            if any(w in str(k).lower() for w in _FORBIDDEN):
                raise ValueError(f"forbidden key {path}.{k}")
            _scan_keys(x, f"{path}.{k}")
    elif isinstance(v, list):
        for i, x in enumerate(v):
            _scan_keys(x, f"{path}[{i}]")


def validate(sc: dict) -> dict:
    _scan_keys(sc)
    _fields(sc, _TOP, "scenario")
    if sc["version"] != VERSION or sc["units"] != UNITS:
        raise ValueError("version or units")
    _id(sc["id"])
    kind = sc["kind"]
    if kind not in ("route", "stationary_boss", "moving_boss", "trace"):
        raise ValueError("bad kind")
    boss = kind.endswith("_boss")
    seeds = _list(sc["seeds"], "seeds")
    for s in seeds:
        _num(s, "seed", 1)
    if sc["split"] == "development":
        ok = seeds == list(DEV_SEEDS)
    else:
        ok = sc["split"] == "sealed" and len(seeds) == 1 and seeds[0] not in DEV_SEEDS
    if not ok:
        raise ValueError("seeds do not match split")

    st = sc["start"]
    _fields(st, ("pos", "life", "mana", "state"), "start")
    _pos(st["pos"], "start")
    _num(st["life"], "start life", 1)
    _num(st["mana"], "start mana")
    if st["state"] != "idle":
        raise ValueError("bad start state")
    acts = sc["actions"]
    if not isinstance(acts, dict) or "walk" not in acts or not set(acts) <= {"walk", "attack", "dash"}:
        raise ValueError("bad actions")
    if any(acts.get(k, {}) != {} for k in ("walk", "attack")):
        raise ValueError("bad actions")
    if "dash" in acts:
        _fields(acts["dash"], ("range", "ms"), "dash")
        _num(acts["dash"]["range"], "dash range", 1)
        _num(acts["dash"]["ms"], "dash ms", 1)

    ids = []
    for p in _list(sc["packs"], "packs"):
        _fields(p, _PACK, "pack")
        _id(p["id"], "pack id")
        ids.append(p["id"])
        pk, offs = p["kind"], _list(p["offsets"], "offsets")
        if pk not in _PACK_KINDS or not offs:
            raise ValueError(f"{p['id']} kind or offsets")
        _pos(p["pos"], "pack pos")
        for o in offs:
            _pos(o, "offset")
        lead = pk in ("rare_adds", "rare_solo", "boss")
        if (p["leader"] is not None) != lead:
            raise ValueError(f"{p['id']} leader")
        if lead and (len(offs) == 1) != (pk != "rare_adds"):
            raise ValueError(f"{p['id']} offsets")
        if (p["members"] is None) != (lead and len(offs) == 1):
            raise ValueError(f"{p['id']} members")
        for s in (p["leader"], p["members"]):
            if s is not None:
                _stats(s, p["id"])
        t = p["trigger"]
        if not isinstance(t, dict) or t.get("type") not in _TRIGGER:
            raise ValueError(f"{p['id']} trigger")
        _fields(t, ("type",) + _TRIGGER[t["type"]], "trigger")
        if t["type"] == "proximity":
            _num(t["radius"], "radius", 1)
        if t["type"] == "time":
            _num(t["at_ms"], "at_ms")
        if t["type"] == "kill" and t["ref"] not in ids[:-1]:
            raise ValueError(f"{p['id']} trigger ref")
        m = p["move"]
        if m is not None:
            prev = -1
            for w in _list(m, "move"):
                _fields(w, ("t", "pos"), "waypoint")
                _num(w["t"], "waypoint t")
                _pos(w["pos"], "waypoint")
                if w["t"] <= prev:
                    raise ValueError("waypoint order")
                prev = w["t"]
            if len(m) < 2 or m[0]["t"] != 0 or m[0]["pos"] != p["pos"]:
                raise ValueError("waypoint start")
    oids = []
    for o in _list(sc["obstacles"], "obstacles"):
        _fields(o, ("id", "rect", "blocks"), "obstacle")
        _id(o["id"], "obstacle id")
        oids.append(o["id"])
        r = o["rect"]
        _ints(r, 4, "rect", -10**6, 10**6)
        b = o["blocks"]
        if r[0] >= r[2] or r[1] >= r[3] or not isinstance(b, list) or not b \
                or not set(b) <= {"walk", "dash"}:
            raise ValueError("bad obstacle")
    if len(set(ids)) != len(ids) or len(set(oids)) != len(oids):
        raise ValueError("duplicate id")

    fin = sc["finish"]
    if (fin is None) != boss:
        raise ValueError("finish")
    if fin is not None:
        _fields(fin, ("pos", "radius"), "finish")
        _pos(fin["pos"], "finish")
        _num(fin["radius"], "finish radius")
    if sc["completion"] != ("kill_or_survive" if boss else "clear_route"):
        raise ValueError("completion")
    req = _list(sc["required"], "required")
    if len(set(req)) != len(req) or not set(req) <= set(ids):
        raise ValueError("required")
    _num(sc["timeout_ms"], "timeout", 1)
    _num(sc["stall_ms"], "stall", 1)
    _num(sc["jitter_ms"], "jitter")
    packs = sc["packs"]
    if kind == "route" and (
            len(packs) != 10 or set(req) != set(ids)
            or not {"dense", "scattered", "magic", "rare_adds"} <= {p["kind"] for p in packs}):
        raise ValueError("route composition")
    if boss:
        bosses = [p for p in packs if p["kind"] == "boss"]
        if len(packs) != 1 or len(bosses) != 1 or req != [bosses[0]["id"]] \
                or (bosses[0]["move"] is not None) != (kind == "moving_boss"):
            raise ValueError("boss composition")
    return sc


# ----------------------------------------------------- inputs and geometry

def entities(sc: dict) -> list:
    """Flat enemies. Offset 0 of a pack with a leader is the leader."""
    out = []
    for p in sc["packs"]:
        for i, (dx, dy) in enumerate(p["offsets"]):
            lead = p["leader"] is not None and i == 0
            s = p["leader"] if lead else p["members"]
            rarity = (p["kind"] if p["kind"] == "boss" else "rare") if lead else (
                "magic" if p["kind"] == "magic" else "normal")
            out.append({"id": f"{p['id']}.{i}", "pack": p["id"],
                        "pos": [p["pos"][0] + dx, p["pos"][1] + dy],
                        "rarity": rarity, "life": s["life"], "res": s["res"],
                        "hit": s["hit"]})
    return out


def position_at(pack: dict, t: int):
    """Scripted position after the trigger, exact, linear between waypoints."""
    m = pack["move"] or [{"t": 0, "pos": pack["pos"]}]
    for a, b in zip(m, m[1:]):
        if t <= b["t"]:
            f = Fraction(max(t, 0) - a["t"], b["t"] - a["t"])
            return tuple(p + (q - p) * f for p, q in zip(a["pos"], b["pos"]))
    return tuple(Fraction(c) for c in m[-1]["pos"])


def _rand(seed: int, label: str, n: int) -> int:
    """Stable integer in [0, n) from a seed and label."""
    digest = hashlib.sha256(f"{seed}/{label}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % n


def event_inputs(sc: dict, seed: int) -> list:
    """Seeded, player independent events: hit phases and timed spawns."""
    if seed not in sc["seeds"]:
        raise ValueError("seed not declared by scenario")
    ev = []
    for p in sc["packs"]:
        hit = (p["members"] or p["leader"])["hit"]
        ev.append({"id": f"{p['id']}.phase", "t": _rand(seed, f"{p['id']}.phase", hit["interval_ms"]),
                   "duration": 0, "kind": "hit_phase", "ref": None})
        if p["trigger"]["type"] == "time":
            ev.append({"id": f"{p['id']}.spawn",
                       "t": p["trigger"]["at_ms"] + _rand(seed, f"{p['id']}.spawn", sc["jitter_ms"] + 1),
                       "duration": 0, "kind": "spawn", "ref": None})
    return sorted(ev, key=lambda e: (e["t"], e["id"]))


def points(sc: dict) -> set:
    pts = {tuple(sc["start"]["pos"])}
    if sc["finish"]:
        pts.add(tuple(sc["finish"]["pos"]))
    for o in sc["obstacles"]:
        x1, y1, x2, y2 = o["rect"]
        pts.update((x, y) for x in (x1, x2) for y in (y1, y2))
    pts |= {tuple(e["pos"]) for e in entities(sc)}
    for p in sc["packs"]:
        pts |= {tuple(w["pos"]) for w in p["move"] or ()}
    return pts


def geometry(sc: dict) -> str:
    """Compare locations relative to spawn so translations cannot fake a split."""
    x, y = sc["start"]["pos"]

    def relative(pos):
        return [pos[0] - x, pos[1] - y]

    finish = sc["finish"]
    return content_hash({
        "finish": None if not finish else [relative(finish["pos"]), finish["radius"]],
        "obstacles": [[relative(o["rect"]), relative(o["rect"][2:]), sorted(o["blocks"])]
                      for o in sc["obstacles"]],
        "packs": [[p["kind"], relative(p["pos"]), p["offsets"],
                   [[w["t"], relative(w["pos"])] for w in p["move"] or ()]]
                  for p in sc["packs"]]})


# ------------------------------------------------------- hand-check helpers

def _mm(a, b) -> int:
    squared = ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) * 10**6
    return 1 + isqrt(squared - 1) if squared else 0


def travel_ms(a, b, speed: int) -> int:
    """Straight walk, rounded up. mm divided by m/s is ms."""
    _num(speed, "speed", 1)
    return -(-_mm(a, b) // speed)


def _hits(a, b, rect) -> bool:
    t0, t1 = Fraction(0), Fraction(1)
    for i in (0, 1):
        d, lo, hi = b[i] - a[i], rect[i], rect[i + 2]
        if d == 0:
            if not lo <= a[i] <= hi:
                return False
            continue
        u, v = sorted((Fraction(lo - a[i], d), Fraction(hi - a[i], d)))
        t0, t1 = max(t0, u), min(t1, v)
        if t0 > t1:
            return False
    return True


def blocked(sc: dict, a, b, action: str) -> bool:
    return any(action in o["blocks"] and _hits(a, b, o["rect"]) for o in sc["obstacles"])


def leg(sc: dict, a, b, speed: int, dash: bool = False):
    """One move: a dash when asked, permitted, in range and clear, else a walk."""
    d = sc["actions"].get("dash")
    if dash and d and _mm(a, b) <= d["range"] * 1000 and not blocked(sc, a, b, "dash"):
        return "dash", d["ms"]
    if blocked(sc, a, b, "walk"):
        raise ValueError("path blocked")
    return "walk", travel_ms(a, b, speed)


def hand_trace(sc: dict, speed: int, dps: int) -> list:
    """Walk to each required pack in order, kill it alone, then walk to the finish."""
    packs = {p["id"]: p for p in sc["packs"]}
    stops = [(i, packs[i]["pos"]) for i in sc["required"]]
    if sc["finish"]:
        stops.append(("finish", sc["finish"]["pos"]))
    pos, t, ev = sc["start"]["pos"], 0, []

    def add(kind, sid, ms):
        nonlocal t
        ev.append({"id": f"{kind}_{sid}", "t": t, "duration": ms, "kind": kind, "ref": None})
        t += ms

    for sid, at in stops:
        mode, ms = leg(sc, pos, at, speed)
        add(mode, sid, ms)
        pos = at
        if sid != "finish":
            life = sum(e["life"] for e in entities(sc) if e["pack"] == sid)
            add("kill", sid, -(-life * 1000 // dps))
    return ev


def classify(sc: dict, run: dict) -> str:
    """Outcome of a finished run. First matching rule wins.

    run: life_min, elapsed_ms, max_idle_ms (longest span without a kill or
    progress), killed (pack ids), finished (finish line reached).
    """
    if run["life_min"] <= 0:
        return "death"
    if run["elapsed_ms"] > sc["timeout_ms"]:
        return "overtime"
    if run["max_idle_ms"] >= sc["stall_ms"]:
        return "stall"
    done = set(sc["required"]) <= set(run["killed"])
    if sc["completion"] == "clear_route":
        return "success" if done and run["finished"] else "incomplete_kill"
    return "success" if done or run["elapsed_ms"] >= sc["timeout_ms"] else "incomplete_kill"


# ------------------------------------------------------------ sealed variants

# kind: members, spread, life, damage, interval, type, leader life, leader damage
_SHAPE = {
    "dense": (6, 2, 400, 30, 1500, "physical", 0, 0),
    "scattered": (4, 8, 500, 40, 2000, "lightning", 0, 0),
    "magic": (3, 3, 1500, 60, 1800, "cold", 0, 0),
    "rare_adds": (5, 4, 400, 40, 1500, "physical", 6000, 90),
    "rare_solo": (1, 0, 0, 0, 0, "chaos", 8000, 80),
}
_ORDER = ("dense", "scattered", "magic", "rare_adds", "rare_solo",
          "dense", "scattered", "magic", "rare_adds", "dense")


def _stat(life, dmg, interval, typ, res):
    return {"life": life, "res": res, "hit": {"damage": dmg, "interval_ms": interval, "type": typ}}


def _scenario(kind, tag, seed, start, packs, obstacles, finish, required):
    boss = kind.endswith("_boss")
    return {
        "version": VERSION, "id": f"{kind}_{tag}", "kind": kind, "split": "sealed",
        "units": UNITS, "seeds": [seed],
        "start": {"pos": start, "life": 2000 if boss else 1500, "mana": 200, "state": "idle"},
        "actions": {"walk": {}, "attack": {}, "dash": {"range": 15, "ms": 300}},
        "packs": packs, "obstacles": obstacles, "finish": finish, "required": required,
        "completion": "kill_or_survive" if boss else "clear_route",
        "timeout_ms": 60000 if boss else 240000, "stall_ms": 15000 if boss else 30000,
        "jitter_ms": 500}


def _route(seed, k, tag):
    def r(label, n):
        return _rand(seed, f"route/{k}/{label}", n)
    packs = []
    order = list(_ORDER)
    for j in range(len(order) - 1, 0, -1):
        idx = r(f"shuffle{j}", j + 1)
        order[j], order[idx] = order[idx], order[j]
    for i, kind in enumerate(order):
        pid = f"p{i + 1:02d}"
        n, spread, life, dmg, interval, typ, lead_life, lead_dmg = _SHAPE[kind]
        offs = [[0, 0]] + [[r(f"{pid}.x{j}", 2 * spread + 1) - spread,
                            r(f"{pid}.y{j}", 2 * spread + 1) - spread] for j in range(1, n)]
        res = [r(f"{pid}.res{j}", 31) for j in range(5)]
        solo = kind == "rare_solo"
        trigger = {"type": "proximity", "radius": 20}
        if i == 5:
            trigger = {"type": "kill", "ref": "p05"}
        if i == 8:
            trigger = {"type": "time", "at_ms": 40000 + r(f"{pid}.at", 5000)}
        packs.append({
            "id": pid, "kind": kind,
            "pos": [40 * (i + 1) + r(f"{pid}.px", 9) - 4, r(f"{pid}.py", 13) - 6],
            "offsets": offs,
            "members": None if solo else _stat(life + r(f"{pid}.life", 101), dmg, interval, typ, res),
            "leader": _stat(lead_life + r(f"{pid}.ll", 1001), lead_dmg, 2200, typ, res) if lead_life else None,
            "trigger": trigger, "move": None})
    wx, lx = 100 + r("wall", 200), 180 + r("ledge", 60)
    obstacles = [{"id": "wall", "rect": [wx, 20, wx + 20, 30 + r("wallh", 11)], "blocks": ["walk", "dash"]},
                 {"id": "ledge", "rect": [lx, -10, lx + 2, 10], "blocks": ["dash"]}]
    return _scenario("route", tag, seed, [-1 - r("sx", 4), -1 - r("sy", 4)], packs, obstacles,
                     {"pos": [440 + r("fx", 10), r("fy", 5) - 2], "radius": 5},
                     [p["id"] for p in packs])


def _boss(seed, k, tag, moving):
    kind = "moving_boss" if moving else "stationary_boss"

    def r(label, n):
        return _rand(seed, f"{kind}/{k}/{label}", n)
    pos = [r("x", 21) - 10, 15 + r("y", 11)]
    move = None
    if moving:
        wps = [pos] + [[r(f"w{j}x", 61) - 30, r(f"w{j}y", 41) - 20] for j in (1, 2, 3)]
        move = [{"t": 20000 * j, "pos": w} for j, w in enumerate(wps)]
    boss = {"id": "b1", "kind": "boss", "pos": pos, "offsets": [[0, 0]], "members": None,
            "leader": _stat(50000 + r("life", 20001), 120, 2000, "physical",
                            [20 + r(f"res{j}", 11) for j in range(5)]),
            "trigger": {"type": "start"}, "move": move}
    pillar = {"id": "pillar", "rect": [pos[0] + 8, pos[1] - 12, pos[0] + 12, pos[1] - 8],
              "blocks": ["walk", "dash"]}
    return _scenario(kind, tag, seed, [-1 - r("sx", 4), -1 - r("sy", 4)], [boss], [pillar], None, ["b1"])


def sealed_bundle(seed: int, tag: str, avoid: set, used=frozenset()) -> dict:
    """Route and both bosses from one private seed, sharing no point with `avoid`."""
    for k in range(64):
        bundle = {"route": _route(seed, k, tag), "stationary_boss": _boss(seed, k, tag, False),
                  "moving_boss": _boss(seed, k, tag, True)}
        if (not any(points(validate(sc)) & avoid for sc in bundle.values())
                and not any(geometry(sc) in used for sc in bundle.values())):
            return bundle
    raise RuntimeError("no disjoint layout found")


def _commit(nonce: str, label: str, value) -> str:
    return hashlib.sha256(f"{nonce}|{label}|".encode() + canonical_json(value)).hexdigest()


# ------------------------------------------------------------------ manifest

def _skeleton() -> dict:
    return {"version": MANIFEST_VERSION, "protocol_id": "chayula-compare-v1",
            "protocol_hash": None, "development": {}, "sealed": None}


def _read(path) -> dict:
    return json.loads(Path(path).read_bytes())


def _write(path, data) -> None:
    Path(path).write_bytes((json.dumps(data, indent=2, sort_keys=True) + "\n").encode())


def _dev(dev_dir) -> dict:
    out = {}
    for path in sorted(Path(dev_dir).glob("*.json")):
        sc = load(path)
        if sc["id"] != path.stem or sc["split"] != "development":
            raise ValueError(f"{path.name}: id or split")
        out[sc["id"]] = sc
    return out


def _dev_rows(dev: dict) -> dict:
    return {i: {"hash": content_hash(sc), "geometry": geometry(sc)} for i, sc in dev.items()}


def _protocol_hash() -> str:
    return content_hash(json.loads(PROTOCOL.read_bytes()))


def freeze(manifest=MANIFEST, dev_dir=DEV_DIR) -> None:
    """Record development hashes once. Later changes need a new protocol ID."""
    m = _read(manifest)
    if m["development"]:
        raise ValueError("development already frozen")
    dev = _dev(dev_dir)
    if not dev:
        raise ValueError("no development scenarios")
    m["protocol_hash"] = _protocol_hash()
    m["development"] = _dev_rows(dev)
    _write(manifest, m)


def seal(out, manifest=MANIFEST, dev_dir=DEV_DIR) -> None:
    """Draw ten private variants into `out` and add salted commitments to the manifest."""
    out = Path(out).resolve()
    if out == ROOT or ROOT in out.parents:
        raise ValueError("private output must be outside the checkout")
    if out.exists() and any(out.iterdir()):
        raise ValueError("private output directory is not empty")
    m = _read(manifest)
    if not m["development"]:
        raise ValueError("freeze development first")
    if m["sealed"] is not None:
        raise ValueError("sealed commitments already published")
    verify(manifest, dev_dir)
    avoid = set().union(*(points(sc) for sc in _dev(dev_dir).values()))
    seeds = []
    while len(seeds) < SEALED_COUNT:
        s = secrets.randbelow(2**31 - 1) + 1
        if s not in DEV_SEEDS and s not in seeds:
            seeds.append(s)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    used = {geometry(sc) for sc in _dev(dev_dir).values()}
    for i, s in enumerate(seeds, 1):
        tag, nonce = f"s{i:02d}", secrets.token_hex(32)
        bundle = sealed_bundle(s, tag, avoid, used)
        used.update(geometry(sc) for sc in bundle.values())
        (out / f"variant_{i:02d}.json").write_bytes(
            canonical_json({"tag": tag, "seed": s, "nonce": nonce, "bundle": bundle}))
        rows.append({"id": tag, **{k: _commit(nonce, k, v) for k, v in {**bundle, "seed": s}.items()}})
    list_nonce = secrets.token_hex(32)
    (out / "seeds.json").write_bytes(canonical_json({"nonce": list_nonce, "seeds": sorted(seeds)}))
    m["sealed"] = {"count": SEALED_COUNT, "seeds": _commit(list_nonce, "seeds", sorted(seeds)),
                   "variants": rows}
    _write(manifest, m)


def verify(manifest=MANIFEST, dev_dir=DEV_DIR, private=None) -> None:
    """Check the manifest against fixtures. With `private`, check sealed data too."""
    m = _read(manifest)
    if m.get("version") != MANIFEST_VERSION or not m["development"]:
        raise ValueError("manifest missing or not frozen")
    dev = _dev(dev_dir)
    if m["protocol_id"] != _skeleton()["protocol_id"]:
        raise ValueError("protocol id differs")
    if m["protocol_hash"] != _protocol_hash():
        raise ValueError("protocol hash differs")
    if m["development"] != _dev_rows(dev):
        raise ValueError("development hashes differ")
    s = m["sealed"]
    if s is not None:
        hexes = [s["seeds"]]
        if s["count"] != SEALED_COUNT or len(s["variants"]) != SEALED_COUNT:
            raise ValueError("sealed variant count")
        if [row["id"] for row in s["variants"]] != [
                f"s{i:02d}" for i in range(1, SEALED_COUNT + 1)]:
            raise ValueError("sealed variant ids")
        for row in s["variants"]:
            if set(row) != {"id", "seed", *PARTS}:
                raise ValueError("sealed row fields")
            hexes += [row[k] for k in ("seed", *PARTS)]
        if any(not re.fullmatch(r"[0-9a-f]{64}", h) for h in hexes) or len(set(hexes)) != len(hexes):
            raise ValueError("sealed commitments malformed or repeated")
    if private is not None:
        if s is None:
            raise ValueError("no sealed commitments published")
        _verify_private(s, dev, Path(private))


def _verify_private(s, dev, out) -> None:
    files = sorted(out.glob("variant_*.json"))
    if len(files) != SEALED_COUNT:
        raise ValueError("private variant count")
    vs = [parse(f.read_bytes()) for f in files]
    seeds = [v["seed"] for v in vs]
    for x in seeds:
        _num(x, "seed", 1)
    if len(set(seeds)) != SEALED_COUNT or set(seeds) & set(DEV_SEEDS):
        raise ValueError("seed ids repeated or in the development set")
    lst = parse((out / "seeds.json").read_bytes())
    if lst["seeds"] != sorted(seeds):
        raise ValueError("seed list differs from variants")
    dev_geo = {geometry(sc) for sc in dev.values()}
    dev_pts = set().union(*(points(sc) for sc in dev.values()))
    sealed_geo = []
    for v in vs:
        if set(v["bundle"]) != set(PARTS):
            raise ValueError("bundle parts")
        for key in PARTS:
            sc = validate(v["bundle"][key])
            if sc["kind"] != key or sc["split"] != "sealed" or sc["seeds"] != [v["seed"]]:
                raise ValueError(f"{key} is not sealed for its seed")
            g = geometry(sc)
            if g in dev_geo or points(sc) & dev_pts:
                raise ValueError("geometry overlap with development")
            sealed_geo.append(g)
    if len(set(sealed_geo)) != len(sealed_geo):
        raise ValueError("sealed geometry repeated")
    for v, row in zip(vs, s["variants"]):
        parts = {**v["bundle"], "seed": v["seed"]}
        if v["tag"] != row["id"] or any(row[k] != _commit(v["nonce"], k, x) for k, x in parts.items()):
            raise ValueError("commitment mismatch")
    if s["seeds"] != _commit(lst["nonce"], "seeds", lst["seeds"]):
        raise ValueError("commitment mismatch")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pob2opt.chayula.scenarios", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("freeze", help="record development hashes in the manifest (once)")
    sub.add_parser("verify", help="check fixtures and manifest").add_argument(
        "--private", help="directory from seal: also check sealed data")
    sub.add_parser("seal", help="draw ten private variants and publish commitments").add_argument(
        "--out", required=True, help="empty directory outside the checkout")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "freeze":
            freeze()
        elif a.cmd == "seal":
            seal(a.out)
        else:
            verify(private=a.private)
    except (ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print("ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
