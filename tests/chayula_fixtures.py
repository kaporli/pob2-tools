"""Synthetic offline fixtures for the Chayula contract. No private inputs."""

from __future__ import annotations

from typing import Any


def _v(boundary: str) -> str:
    return "chayula.%s/1" % boundary


def example(unresolved: bool = False) -> dict[str, Any]:
    """A fresh JSON-compatible run. ``unresolved`` leaves one entry unknown."""
    entries = [
        {"id": "helm_a", "slot": "helm", "name": "Synthetic Helm A"},
        {"id": "ring_a", "slot": "ring", "name": "Synthetic Ring A"},
    ]
    items = [{"slot": "helm", "entry_id": "helm_a"},
             {"slot": "ring", "entry_id": None if unresolved else "ring_a"}]
    deficits = [
        {"id": "def_res", "stat": "chaos_res", "unit": "pct",
         "required": 75, "actual": 75, "status": "met"},
        {"id": "def_mana", "stat": "mana", "unit": "flat",
         "required": 100, "actual": None if unresolved else 120,
         "status": "unknown" if unresolved else "met"},
    ]
    cid = "cand_partial" if unresolved else "cand_1"
    oid = "out_partial" if unresolved else "out_1"
    dps = None if unresolved else 1500.0
    return {
        "input": {
            "version": _v("input"), "id": "run_1", "build": "synthetic_build",
            "catalog_id": "cat_1", "release": "synthetic-0",
            "split": "development", "seed": 11,
            "objective": {"metric": "dps", "unit": "dps"},
            "limits": {"max_items": 2, "max_cost": 10.0,
                       "cost_unit": "exalted"},
        },
        "catalog": {"version": _v("catalog"), "id": "cat_1",
                    "release": "synthetic-0", "entries": entries},
        "candidate": {"version": _v("candidate"), "id": cid,
                      "input_id": "run_1", "catalog_id": "cat_1",
                      "resolved": not unresolved, "items": items},
        "deficits": {"version": _v("deficits"), "id": "def_1",
                     "input_id": "run_1", "candidate_id": cid,
                     "items": deficits},
        "timeline": {"version": _v("timeline"), "id": "tl_1",
                     "input_id": "run_1", "candidate_id": cid,
                     "unit": "ms",
                     "events": [
                         {"id": "ev_1", "t": 0, "duration": 500,
                          "kind": "cast", "ref": "helm_a"},
                         {"id": "ev_2", "t": 500, "duration": 0,
                          "kind": "detonate", "ref": None}]},
        "outcome": {"version": _v("outcome"), "id": oid, "input_id": "run_1",
                    "candidate_id": cid, "deficits_id": "def_1",
                    "timeline_id": "tl_1",
                    "status": "unresolved" if unresolved else "resolved",
                    "dps": dps, "unit": "dps"},
        "frontier": {"version": _v("frontier"), "id": "fr_1",
                     "input_id": "run_1",
                     "unit": "dps", "points": [] if unresolved else [
                         {"outcome_id": oid, "dps": dps, "cost": 4.0,
                          "cost_unit": "exalted"}],
                     "excluded": [oid] if unresolved else []},
        "report": {"version": _v("report"), "id": "rep_1",
                   "input_id": "run_1", "frontier_id": "fr_1",
                   "status": "unresolved" if unresolved else "resolved",
                   "best_outcome_id": None if unresolved else oid,
                   "best_dps": dps, "unit": "dps",
                   "unresolved": [oid] if unresolved else []},
    }
