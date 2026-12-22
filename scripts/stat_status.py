"""Stats that are not modeling work (#377), from scripts/stat_status.json (built by stat_status_build.py).

  non_scoring  the client shows no effect on damage, defence, recovery, resources, speed, area or uptime
  server_side  a gameplay effect whose rule was searched in the descriptions, tables and executable and is not in the client

Neither counts as modeled. The `discovered` headline is modeled + non_scoring + server_side units over all units.
"""
from __future__ import annotations

import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / "stat_status.json"
# the downstream walk of each classified stat over the stat index, committed by scripts/stat_status_walk.py
CLOSURE = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "STAT-CLASSIFICATION" / "closure.json"
VERDICTS = ("display", "inventory", "loot", "art", "sound")
STATUSES = ("non_scoring", "server_side")
DISCOVERED = ("modeled",) + STATUSES
KINDS = ("description", "table", "executable")
READ = ("modeled", "modeled_declared", "partial", "conditional")  # a scoring path reads the stat in such a unit
OPEN = ("missing", "neutral", "ignored", "gate")


def _unique(pairs):
    keys = [k for k, _ in pairs]
    twice = sorted({k for k in keys if keys.count(k) > 1})
    if twice:
        raise ValueError(f"stat_status: duplicate JSON keys {twice[:5]}")
    return dict(pairs)


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_unique)


def _filled(x):
    """A non-blank string, or a non-empty list of them."""
    items = x if isinstance(x, list) else [x]
    return bool(items) and all(isinstance(i, str) and i.strip() for i in items)


def check(stats):
    """Problems of the classification entries, as strings."""
    bad = []
    for stat, e in stats.items():
        if not stat.strip():
            bad.append("blank stat id")
        if e.get("status") not in STATUSES:
            bad.append(f"{stat}: status {e.get('status')!r}")
        if not _filled(e.get("reason")):
            bad.append(f"{stat}: no reason")
        evidence = e.get("evidence") or []
        if not evidence or any(x.get("kind") not in KINDS or not _filled(x.get("ref")) for x in evidence):
            bad.append(f"{stat}: no evidence, or evidence without a kind and a reference")
        # a server-side claim is a claim of absence: what was searched and what came out, in the dump and the executable
        if e.get("status") == "server_side":
            searches = e.get("searches") or {}
            dump, exe = searches.get("dump") or {}, searches.get("executable") or {}
            if not all(map(_filled, (dump.get("terms"), dump.get("result"), exe.get("result"), exe.get("functions")))):
                bad.append(f"{stat}: server_side without the dump terms and result and the index result and functions read")
    return bad


def check_closure(data, closure):
    """Problems of the data file against the committed downstream walk. The walk only knows ids of the stat index."""
    bad = []
    stats, opened = data["stats"], data.get("open", {})
    for part, entries in (("stats", stats), ("open", opened)):
        walked = closure.get(part, {})
        if set(walked) != set(entries):
            bad.append(f"closure {part} differ: {sorted(set(walked) ^ set(entries))[:5]} (unknown id, or run stat_status_walk.py)")
        for stat, e in entries.items():
            if stat in walked and e.get("search", {}).get("index") != walked[stat]["index"]:
                bad.append(f"{stat}: index does not match the stat index")
    for stat, walk in closure.get("stats", {}).items():
        unread = [x for x in walk["derived"] + walk["readers"] if closure["verdicts"].get(x) not in VERDICTS]
        if unread:
            bad.append(f"{stat}: downstream without a verdict {unread[:3]}")
    both = sorted(set(stats) & set(opened))
    if both:
        bad.append(f"classified and kept open: {both[:5]}")
    return bad


def load(path=DATA, closure=CLOSURE):
    data = read(path)
    bad = check(data["stats"]) + (check_closure(data, read(closure)) if closure else [])
    if bad:
        raise ValueError("stat_status: " + "; ".join(bad[:10]))
    return data["stats"]


def apply(units, stats=None, claimed=(), closure=None):
    """Give the units of classified stats their status. Raises when a scoring path reads a classified stat, or when a
    classified stat feeds a stat that a scoring path reads or that is still open."""
    if stats is None:
        stats, closure = load(), read(CLOSURE)
    claimed = set(claimed)
    named = {u["stat"] for u in units}
    bad = sorted({u["stat"] for u in units if u["stat"] in stats and u["status"] in READ} | (set(stats) & claimed))
    if bad:
        raise ValueError("stat_status: a scoring path reads these, remove them from stat_status.json: " + ", ".join(bad))
    walked = (closure or {}).get("stats", {})
    feeds = [f"{s} -> {t}" for s in sorted(stats) for t in walked.get(s, {}).get("derived", []) + walked.get(s, {}).get("feeds", [])
             if t not in stats and (t in claimed or t in named)]
    if feeds:
        raise ValueError("stat_status: these feed a stat that is read or still open: " + ", ".join(feeds[:10]))
    for u in units:
        e = stats.get(u["stat"])
        if e and u["status"] in OPEN:
            u["status"], u["reader"], u["reason"] = e["status"], "", e["reason"]
    return units


def discovered(by_status, units):
    n = sum(by_status.get(s, 0) for s in DISCOVERED)
    return n, round(n / units, 6) if units else 0.0
