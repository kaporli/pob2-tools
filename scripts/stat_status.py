"""Stats that are not modeling work (#377), from scripts/stat_status.json (built by stat_status_build.py).

  non_scoring  the client shows no effect on damage, defence, recovery, resources, speed, area or uptime
  server_side  a gameplay effect whose rule was searched in the descriptions, tables and executable and is not in the client

Neither counts as modeled. The `discovered` headline is modeled + non_scoring + server_side units over all units.
"""
from __future__ import annotations

import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / "stat_status.json"
STATUSES = ("non_scoring", "server_side")
DISCOVERED = ("modeled",) + STATUSES
KINDS = ("description", "table", "executable")
READ = ("modeled", "modeled_declared", "partial", "conditional")  # a scoring path reads the stat in such a unit
OPEN = ("missing", "neutral", "ignored", "gate")


def check(stats):
    """Problems of the classification entries, as strings."""
    bad = []
    for stat, e in stats.items():
        if e.get("status") not in STATUSES:
            bad.append(f"{stat}: status {e.get('status')!r}")
        if not str(e.get("reason", "")).strip():
            bad.append(f"{stat}: no reason")
        evidence = e.get("evidence") or []
        if not evidence or any(x.get("kind") not in KINDS or not x.get("ref") for x in evidence):
            bad.append(f"{stat}: no evidence, or evidence without a kind and a reference")
        # a server-side claim is a claim of absence: all three places must be recorded as searched
        if e.get("status") == "server_side" and set(e.get("searched") or ()) != set(KINDS):
            bad.append(f"{stat}: server_side without the description, table and executable searches")
    return bad


def load(path=DATA):
    stats = json.loads(Path(path).read_text(encoding="utf-8"))["stats"]
    bad = check(stats)
    if bad:
        raise ValueError("stat_status: " + "; ".join(bad[:10]))
    return stats


def apply(units, stats=None, claimed=()):
    """Give the units of classified stats their status. Raises when a scoring path reads a classified stat."""
    stats = load() if stats is None else stats
    read = sorted({u["stat"] for u in units if u["stat"] in stats and u["status"] in READ} | (set(stats) & set(claimed)))
    if read:
        raise ValueError("stat_status: a scoring path reads these, remove them from stat_status.json: " + ", ".join(read))
    for u in units:
        e = stats.get(u["stat"])
        if e and u["status"] in OPEN:
            u["status"], u["reader"], u["reason"] = e["status"], "", e["reason"]
    return units


def discovered(by_status, units):
    n = sum(by_status.get(s, 0) for s in DISCOVERED)
    return n, round(n / units, 6) if units else 0.0
