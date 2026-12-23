"""What the coverage map may count for the gem level model (#373): read from the recorded client run of `scripts/check_gem_levels.py`
(docs/evidence/GEM-LEVELS/reach.json), which scores every gem, every grant and a real source of every stat. A record of another gem levels snapshot is refused."""
from __future__ import annotations

import json
from pathlib import Path

from ..catalog.gem_levels import PINNED_HASH
from ..combat import gem_levels as gl

RECORD = Path(__file__).resolve().parents[3] / "docs" / "evidence" / "GEM-LEVELS" / "reach.json"
READER = "gem level model (opt-in, score_gems)"
MINION = {"minion_skill_gem_level_+", "supported_minion_skill_gem_level_+"}
CORRUPTED = {gl.CORRUPTED, gl.CORRUPTED_SPELL}
SECOND = {"deployed skill": "deployables", "buff skill": "buffs, spirit and auras"}


def load(path=RECORD):
    rec = json.loads(Path(path).read_text(encoding="utf-8"))
    if rec.get("pins", {}).get("gems") != PINNED_HASH:
        raise ValueError(f"{path}: recorded for another gem levels snapshot; rerun scripts/check_gem_levels.py")
    return rec


def _level(stat, row):
    """A level stat is modeled when a level moves the score of every gem it reaches (n of m in the record), else partial. A "flat" gem is
    scored and has the same client rows at every level, so it counts as covered; gems a player cannot get are not in the record."""
    main, (n, m) = row["by"].get("main skill", 0) + row["by"].get("flat", 0), (row["scored"], row["gems"])
    if stat in MINION:
        return "partial", f"this model scores {main} of the {row['gems']} gems it reaches, as a main skill, and no minion"
    if main == m:
        return ("modeled_declared" if stat in CORRUPTED else "modeled"), ""
    if main:
        return "partial", f"scored for {n} of {m} gems"
    if n:
        need = " and ".join(sorted({SECOND[k] for k in row["by"]}))
        return "partial", f"scored for {n} of {m} gems, only with a second opt-in ({need} snapshots)"
    return "partial", f"scored for 0 of {m} gems: the level is resolved, but no score reads it"


def stat_claims(rec):
    """{stat id: (status, reader, reason)} of the build's stats (mods and passive nodes)."""
    out = {s: _level(s, row) for s, row in rec["stats"].items() if not s.startswith("supported_") and row["gems"]}
    if gl.JEWEL_LEVEL in out:
        out[gl.JEWEL_SKILL] = out[gl.JEWEL_LEVEL] = "partial", (
            "the pair is resolved, but only unique jewels carry it and the jewel reader refuses unique jewels")
    read = sum(r["scored"] for r in rec["quality"].values() if r["read"])
    total = sum(r["gems"] for r in rec["quality"].values())
    kinds = sum(1 for r in rec["quality"].values() if r["read"] and r["scored"])
    out[gl.QUALITY] = out[gl.ALT_QUALITY] = "partial", (
        f"the quality is resolved; the score reads {kinds} of {len(rec['quality'])} quality stats, on {read} of the {total} gem and stat pairs")
    out[gl.LINEAGE] = out[gl.SLOTS] = "partial", "a limit: it decides whether the build is accepted, it is not a number in the score"
    out.update({s: ("modeled", "") for s in (*gl.COLOUR_STATS, *gl.CONNECTED_STATS)})
    out["maximum_mana_+%_if_10_blue_supports_socketed"] = "partial", "Mana is scored only in an opt-in model"
    for s, (st, _) in out.items():
        source, _, verdict = rec["sources"].get(s, ("", "", "no real source was scored"))
        if st in ("modeled", "modeled_declared") and verdict != "moves":
            out[s] = "partial", f"no real source of it moves the score ({source + ': ' if source else ''}{verdict})"
    return {s: (st, READER, why) for s, (st, why) in out.items()}


def support_claims(rec):
    """{support effect id: {stat id: (status, reader, reason)}} of the supports that only carry level and quality stats."""
    out = {}
    for support, stats in rec["supports"].items():
        gem, verdict = rec["support_sources"].get(support, ("", "the support was not scored"))
        for s in stats:
            st, why = ("partial", "see " + gl.QUALITY) if s == gl.SUPPORT_QUALITY else _level(s, rec["stats"][s])
            if st == "modeled" and verdict != "moves":
                st, why = "partial", f"the support does not move the score ({gem + ': ' if gem else ''}{verdict})"
            out.setdefault(support, {})[s] = st, READER, why
    return out


def grant_claims(rec):
    """{source ("node/<graph id>", "mod/<mod id>", "base/<base item id>"): (status, reader, reason)} of what grants a skill."""
    out = {}
    for source, rows in rec["grants"].items():
        got = {r[1] for r in rows}
        why = next((f"{r[0]}: {r[2]}" for r in rows if not r[1]), "")
        if got == {"modeled"}:
            out[source] = "modeled", READER, ""
        elif got == {"declared"}:
            out[source] = "modeled_declared", READER, ""
        elif got == {""}:
            out[source] = "missing", "", why
        else:
            out[source] = "partial", READER, why or "scored only with a second opt-in (deployables snapshot)"
    return out
