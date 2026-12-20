"""Protocol bundle `p09-flicker-v2` (#132 items 3 and 4, #89 items 2 to 4).

Writes `benchmarks/p09-flicker-v2/suite.json` and checks it. v2 supersedes `p09-flicker-v1` without touching it: the v1 files stay as
history and their hashes are recorded here. The four encounter workloads of v1 (named by the owner's Q11 answers and recordings) are
replaced by the four client-derived model workloads of `benchmarks/p09-model-v1/` (tier G3M). The D07 benchmark `flicker_sustained_v1`
(windows [0,120) and [0,5), method `pob-community-v2`) is carried over unchanged and its definition hash does not move.

Usage (repository root, PYTHONPATH=pob2-optimizer;scripts):
    python scripts/p09_protocol_v2.py --write     rewrite suite.json
    python scripts/p09_protocol_v2.py --verify    load suite.json and check every hash and required field offline
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer"), str(ROOT / "tests")]

from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import workloads  # noqa: E402

SUITE_ID = "p09-flicker-v2"
V1_ID = "p09-flicker-v1"
V1 = ROOT / "benchmarks" / V1_ID
V2 = ROOT / "benchmarks" / SUITE_ID
SUITE = V2 / "suite.json"
PROTOCOL = V2 / "protocol.md"
WORKLOAD_SET = ROOT / "benchmarks" / "p09-model-v1" / "workloads.json"
EVIDENCE = ROOT / "docs" / "evidence" / "P09-MODEL"
STRONG_RESULTS = EVIDENCE / "strong-results.json"
DPS = "flicker_sustained_v1"
TIER = "G3M"
LABEL = workloads.LABEL
#: v1 encounter scenario (by shape) to the v2 workload that replaces it.
REPLACES = {"p09-model-clear-dense": "p09-flk-clear-dense", "p09-model-clear-spread": "p09-flk-clear-spread",
            "p09-model-boss-open": "p09-flk-boss-short", "p09-model-boss-phased": "p09-flk-boss-sustained"}
#: Evidence directories whose files may carry a v1 protocol or scenario hash.
DEPENDENT_DIRS = ("docs/evidence/P06", "docs/evidence/P07-T01", "docs/evidence/P09-T01.2")
REQUIRED_WORKLOAD_KEYS = ("id", "kind", "workload_hash", "replaces_v1_scenario", "tier", "validation", "gameplay_validated", "label",
                          "initial_state", "target_conditions", "thresholds", "timeout_rule", "completion_event", "assumption_keys",
                          "evidence", "reference")
NOT_A_CLAIM = ("MODEL PROTOCOL, NOT A MEASUREMENT. The four workloads are tier G3M: client-derived values and stated assumptions, "
               "a proxy time that is not an actual map completion time. Nothing here is independently gameplay-validated (tier G3); "
               "G3 needs Observation records from an independent source. The reference slots below are software fixtures or "
               "diagnostics, not an approved reference build and result.")


class ProtocolError(ValueError):
    pass


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sha256_lf(path):
    """SHA-256 of the bytes with CRLF read as LF, for files git may check out with CRLF on Windows."""
    crlf, lf = bytes([13, 10]), bytes([10])
    return hashlib.sha256(Path(path).read_bytes().replace(crlf, lf)).hexdigest()


def file_ref(path):
    path = Path(path)
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": sha256_of(path), "bytes": path.stat().st_size}


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------ resolved workload values (client captures)

def _data():
    snaps = []
    for name in ("monster_stats.json", "monster_varieties.json"):
        snap = _load(EVIDENCE / name)
        snaps.append((snap, content_hash(snap)))
    return workloads.load_data(*snaps)


def _resolved(wl, data):
    """The exact initial state of one workload: what the client rows and the stated assumptions resolve to."""
    hp = workloads.life(wl, data)
    layout = workloads._layout(wl, hp)
    p = wl.value
    places = [{"name": pl.name, "x": pl.x, "y": pl.y, "life": pl.hp, "targetable": "always" if pl.windows is None else [list(w) for w in pl.windows]}
              for pl in layout.places]
    return {
        "clock_us": 0,
        "player": "at the route start with full life, energy shield and mana of the scored build, no recovery debt, no buffs, "
                  "no charges; the build supplies its own pools (build-agnostic workload)",
        "route": {"stops": p("route_stops"), "leg_units": p("route_leg_units"), "speed_units_per_s": p("route_speed_units_per_s")},
        "targets_per_stop": places,
        "target_life_each": hp,
        "monster_level": p("monster_level"),
        "variety": p("variety"),
        "attack_interval_us": workloads.interval_us(wl, data),
        "resistances_percent": workloads.resistances(wl, data),
        "attack_shares_percent": p("attack_shares_pct"),
        "hit_phase": "hit times are aligned to the route clock; the first hit of a source lands within one interval of the stop being reached",
    }


def _thresholds(wl):
    p = wl.value
    return {"survives_to_last_kill": True, "min_life_percent_of_maximum": p("threshold_min_life_pct"),
            "timeout_s": p("threshold_timeout_s"), "hit_horizon_s": p("hit_horizon_s"),
            "mana": "opt-in mana_sustain: the mana pool pays every use; refused for a Mind Over Matter build",
            "source": "docs/specs/workloads.md, Thresholds"}


def _fixture_reference():
    """The invented software-fixture builds and their results on each workload (docs/evidence/P09-MODEL/strong-results.json)."""
    import workload_fixtures as fx
    strong = _load(STRONG_RESULTS)
    builds = {"clear": fx.STRONG, "boss": fx.MID}
    out = {}
    for wid, entry in strong["workloads"].items():
        wl = workloads.BY_ID[wid]
        out[wid] = {"status": "invented_software_fixture_not_a_reference",
                    "build_label": "tests/workload_fixtures.py " + ("STRONG" if wl.kind == "clear" else "MID"),
                    "build_hash": content_hash(dataclasses.asdict(builds[wl.kind])),
                    "result_hash": content_hash(entry["result"]),
                    "results_file": file_ref(STRONG_RESULTS)}
    return out


# ------------------------------------------------------------------------------ the D07 benchmark, carried unchanged

def _v1_scenario(sid):
    for s in _load(V1 / "scenarios.json")["scenarios"]:
        if s["scenario_id"] == sid:
            return s
    raise ProtocolError("v1 has no scenario " + sid)


def _benchmark():
    scn = _v1_scenario(DPS)
    f = scn["fields"]
    evaluation_path = ROOT / "docs/evidence/P07-T01/seed-evaluation.json"
    evaluation = _load(evaluation_path)
    ev = _load(ROOT / REFERENCE_EVIDENCE)
    sets = {k: ev["attempts"][k] for k in ("set_a", "set_b")}
    return {
        "scenario_id": DPS,
        "carried_from": V1_ID,
        "definition_hash": content_hash(scn),
        "windows_s": {"sustained": f["window_s"]["value"], "burst": f["burst_window_s"]["value"]},
        "method": {"primary": f["benchmark_method"]["value"]["primary"], "community_method_id": f["community_method"]["value"]["method_id"],
                   "decision": f["community_method"]["value"]["decision"]},
        "scope_rule": "The charge and Charged Staff method applies to this benchmark only. It is not extended to the model workloads or to "
                      "any other condition; a condition that needs it needs its own reviewed decision.",
        "initial_state": {"resources": f["initial_state.resources"]["value"], "configuration": f["initial_state.configuration"]["value"],
                          "configuration_file": "docs/evidence/P09-T01.1/seed/export-as-imported.xml",
                          "allowed_preparation": f["allowed_preparation"]["value"], "target": "one non-dying enemy, targetable for the whole window"},
        "timeout_rule": "fixed window of 120 s; no kill or completion event",
        "reference": {
            "status": "candidate_owner_approval_pending",
            "label": "candidate reference, owner approval pending; unranked, coverage below the threshold (reference_attempt)",
            "candidate_result": {"evidence": REFERENCE_EVIDENCE, "build_hash": ev["attempts"]["set_a"]["build_hash"],
                                 "charge_method": ev["attempts"]["set_a"]["charge_method"],
                                 "assumption_sets": {k: {"result_hash": v["benchmark_flicker_sustained_v1"]["result_hash"],
                                                         "score_digest": v["benchmark_flicker_sustained_v1"]["score_digest"],
                                                         "sustained_dps": v["benchmark_flicker_sustained_v1"]["sustained_dps"],
                                                         "burst_dps": v["benchmark_flicker_sustained_v1"]["burst_dps"],
                                                         "coverage": v["benchmark_flicker_sustained_v1"]["coverage"],
                                                         "ranked": v["benchmark_flicker_sustained_v1"]["ranked"],
                                                         "declared": v["declared"]} for k, v in sets.items()},
                                 "choice": "set A (no declared conditions) and set B (declared conditions, each with its basis in the evidence) "
                                           "are both recorded as candidates; neither is chosen",
                                 "ranked": False},
            "policy": "benchmarks/p09-flicker-v1/references.json reference_policy: legal and complete, one approved build and result per scenario",
            "candidate_build": {"configuration_sha256": sha256_of(ROOT / "docs/evidence/P09-T01.1/seed/export-as-imported.xml"),
                      "path": "docs/evidence/P09-T01.1/seed/export-as-imported.xml"},
            "diagnostic_result": {"status": "not_eligible_diagnostic", "file": file_ref(evaluation_path),
                                  "evaluation_id": evaluation["evaluation_id"], "method": evaluation["method"],
                                  "why_not_a_reference": "the evaluation is blocked: the objective fields are null and 22 blocking gaps remain "
                                                         "(docs/evidence/P07-T01/README.md)"},
            "gap_id": "gap-p09-t011-reference-result"},
        "gameplay_validated": False,
    }


# ------------------------------------------------------------------------------ the seed as a model-tier reference

SEED = ROOT / "docs" / "evidence" / "P09-T01.1" / "seed"


def _seed_facts():
    """What the seed export is made of, read from its own files (offline)."""
    items = _load(SEED / "items-raw.json")
    nodes = _load(SEED / "passive-nodes.json")
    return {"items": len(items), "unique_items": sum("Rarity: UNIQUE" in v for v in items.values()),
            "items_with_client_mod_ids": sum("Metadata/" in v for v in items.values()),
            "allocated_passives": len(nodes), "chaos_inoculation_allocated": any(n.get("name") == "Chaos Inoculation" for n in nodes)}


REFERENCE_EVIDENCE = "docs/evidence/P09-REF/reference.json"


def _reference_attempt():
    """#89 item 3: the seed mapped to a Build (scripts/p09_seed_import.py) and scored with Flicker Strike under the accepted charge
    method, then run through flicker_sustained_v1 (scripts/p09_flicker_benchmark.py, scripts/p09_reference_run.py). Read from the
    evidence file, so the record and the file cannot differ."""
    ev = _load(ROOT / REFERENCE_EVIDENCE)
    items = [i for i in ev["items"] if "mod_lines" in i]
    other = [i for i in ev["items"] if "mod_lines" not in i]
    diag = ev["attempts_carried_over"]["diagnostic_basic_attack"]
    sets = {k: ev["attempts"][k] for k in ("set_a", "set_b")}
    ref = sets["set_a"]
    dwl = {}
    for k, v in diag["results"].items():
        dwl[k] = {"coverage": v["score"]["coverage"], "ranked": v["score"]["ranked"], "pass": v["workload"]["pass"],
                  "reasons": v["workload"]["reasons"]}
    sc = next(iter(diag["results"].values()))["score"]
    per_set = {}
    for k, att in sets.items():
        b_ = att["benchmark_flicker_sustained_v1"]
        per_set[k] = {
            "declared": att["declared"], "rule": att["rule"], "coverage": b_["coverage"], "ranked": b_["ranked"], "reasons": b_["reasons"],
            "benchmark_flicker_sustained_v1": {x: b_[x] for x in ("status", "sustained_dps", "burst_dps", "sustained_damage", "burst_damage",
                                                                  "uses_in_sustained", "uses_in_burst", "use_period_us", "result_hash",
                                                                  "model", "score_digest")},
            "workloads": {w: {"coverage": r["score"]["coverage"], "ranked": r["score"]["ranked"], "pass": r["workload"]["pass"],
                              "reasons": r["workload"]["reasons"], "result_hash": content_hash(r["workload"])}
                          for w, r in att["results"].items()}}
    return {
        "requested": "score the seed build through pob2opt.evaluation.client_score with Flicker Strike under the accepted charge method and "
                     "run flicker_sustained_v1 (candidate model-tier reference, G3M, model_estimate)",
        "status": "candidate_reference_coverage_below_threshold",
        "recorded_as_reference": None,
        "label": "candidate reference, owner approval pending (two assumption sets, neither chosen; unranked: coverage "
                 + str(sets["set_a"]["benchmark_flicker_sustained_v1"]["coverage"])[:6] + " and " + str(sets["set_b"]["benchmark_flicker_sustained_v1"]["coverage"])[:6]
                 + " are below the threshold " + str(next(iter(ref["results"].values()))["score"]["threshold"]) + ")",
        "evidence": {"path": REFERENCE_EVIDENCE, "sha256_lf": sha256_lf(ROOT / REFERENCE_EVIDENCE)},
        "tools": ["scripts/p09_seed_import.py", "scripts/p09_reference_run.py", "scripts/p09_flicker_benchmark.py"],
        "seed_facts": _seed_facts(),
        "build_hash": ref["build_hash"],
        "assumption_sets": per_set,
        "set_b_assumptions": ev["set_b_assumptions"],
        "refusals": {"tree_connected": ev["checks"]["tree_connected"]["status"], "tree_on_tree": ev["checks"]["tree_on-tree"]["status"],
                     "off_tree_nodes": ev["checks"]["tree_clean"]["off_tree_removed"], "item_quality": ev["checks"]["quality"]["reasons"],
                     "run_without": "the tree check and item quality (items at quality 0)"},
        "mapping": {
            "passives": {"seed": ev["passives"]["seed"], "mapped": ev["passives"]["mapped"],
                         "same_id": ev["passives"]["same_id_same_node"], "same_id_same_name_values_differ":
                             len(ev["passives"]["same_id_same_name_values_differ"]), "stand_in_node_of_the_same_name_and_lines":
                             len(ev["passives"]["stand_in"]), "unmapped": len(ev["passives"]["unmapped"]),
                         "attribute_choice_nodes": ev["passives"]["attribute_choice_nodes"]},
            "supports": {"seed": ev["gems"]["supports_seed"], "in_catalog": ev["gems"]["supports_mapped"]},
            "worn_item_mod_lines": {"lines": sum(i["mod_lines"] for i in items), "mapped": sum(i["mapped"] for i in items)},
            "not_scored_items": [i["item"] for i in other],
            "scorer_dropped_mods": ref["mods_dropped_after_scorer_refusal"],
            "stated": "every unmapped node, gem and line is listed with its reason in the evidence file",
        },
        "main_skill": {"skill": ref["skill"], "charge_method": ref["charge_method"]},
        "model_tier_workload_diagnostics": {
            "label": "model-tier diagnostics under the charge assumption, contact mode; NOT p09-flicker-v2 results (the method is "
                     "limited to flicker_sustained_v1)", "per_set": {k: v["workloads"] for k, v in per_set.items()}},
        "diagnostic_not_a_reference": {
            "what": "the same build with its basic attack (" + diag["skill"][0] + "), no supports, scored on each workload",
            "coverage": sc["coverage"], "threshold": sc["threshold"], "ranked": sc["ranked"],
            "survival": {k: sc["survival"][k] for k in ("life", "energy_shield", "armour", "ehp")},
            "per_workload": dwl,
            "reading": "Chaos Inoculation leaves life 1, so the life floor and the energy shield pool decide the run; the workloads "
                       "have no energy shield threshold (gap-p09-t011-survival-threshold). Wrong skill, coverage below the threshold."},
        "gap_id": "gap-p09-t011-reference-result",
        "gap_stays_open_for": "owner approval of the candidate, and the coverage shortfall (unranked); a ranked result needs more of the seed mapped",
    }


# ------------------------------------------------------------------------------ gaps after v1

#: (gap, model-tier disposition, assumption keys that carry it, note). Records of v1 are unchanged; this is the v2 reading of them.
MODEL_GAPS = (
    ("gap-p09-t011-encounter-selection", "addressed_by_model", ("variety",),
     "client MonsterVarieties rows are pinned by index and id; no map or boss name is used"),
    ("gap-p09-t011-enemy-health", "addressed_by_model", ("monster_level", "variety", "rarity_life_pct"),
     "level life x variety LifeMultiplier x the stated rarity percent; the rarity percent is an assumption"),
    ("gap-p09-t011-enemy-defenses", "partly_addressed", ("resistance_tier", "variety"),
     "type resistance rows at a stated tier column; armour and evasion of the monster are not applied (units not stated)"),
    ("gap-p09-t011-encounter-density", "addressed_by_model", ("layout_count", "layout_spacing_units"), "geometry presets, stated counts and spacing"),
    ("gap-p09-t011-spatial-unit", "addressed_by_model", ("layout_spacing_units", "route_leg_units"),
     "ten units are one metre (client area radius unit, docs/specs/scenario-geometry.md)"),
    ("gap-p09-t011-movement-model", "partly_addressed", ("route_stops", "route_leg_units", "route_speed_units_per_s"),
     "a stated route; speed has no client unit and is an assumption with alternatives"),
    ("gap-p09-t011-incoming-damage", "addressed_by_model",
     ("attack_multiplier_pct", "attack_shares_pct", "attack_time_scale_pct", "slam_interval_us", "slam_multiplier_pct", "slam_shares_pct"),
     "level damage x variety DamageMultiplier x a stated percent and split, on the variety attack interval; every hit lands"),
    ("gap-p09-t011-boss-windows", "addressed_by_model", ("targetable_windows_s",), "stated windows relative to the boss arrival"),
    ("gap-p09-t011-duration-limit", "addressed_by_model", ("threshold_timeout_s", "hit_horizon_s"), "stated timeout and hit horizon"),
    ("gap-p09-t011-success-fraction", "not_applicable_to_model",  (),
     "the model is deterministic: one run passes or fails; the minimum fraction of trials stays open for tier G3"),
    ("gap-p09-t011-survival-threshold", "partly_addressed", ("threshold_min_life_pct",),
     "a life floor is stated; an energy shield fraction threshold (the seed runs Chaos Inoculation) is not defined and stays open"),
    ("gap-p09-t011-initial-resources", "addressed_by_model", (),
     "full pools of the scored build at clock 0, no charges and no buffs (initial_state of each workload)"),
)
#: Carried unchanged: none of these is a recording or a Q11 name. They block only the scope that needs the mechanic or the input.
CARRIED_OPEN = (
    ("gap-p09-t011-reference-result", "scored reference build and result for the benchmark and the workloads"),
    ("gap-p09-t011-attribution-rules", "damage ownership for the benchmark objective"),
    ("gap-p09-t011-charge-cycle-rules", "charge generation and consumption outside method pob-community-v2"),
    ("gap-p09-t011-charged-staff-shared-charges", "Charged Staff charge accounting outside method pob-community-v2"),
    ("gap-p09-t011-flicker-strike-timing", "Flicker Strike duration at charge counts"),
    ("gap-p09-t011-hit-and-run-movement", "Hit and Run activation by the teleport"),
    ("gap-p09-t011-config-conditions", "condition inputs the build must sustain"),
    ("gap-p09-t011-patch-profile", "patch compatibility; the slot-accepted-base-categories cause of this gap is no longer raised after #22 "
                                   "(docs/evidence/P02-T03.1/README.md, Open gaps), the engine data release predating 0.5.5e remains"),
    ("gap-p09-t011-variant-exports", "variant exports for the scope proposal"),
)


def _gaps():
    v1 = _load(V1 / "suite.json")
    out = []
    for gid, disposition, keys, note in MODEL_GAPS:
        out.append({"gap_id": gid, "v1_status": "open", "model_tier": disposition, "assumption_keys": list(keys), "note": note,
                    "tier_g3": "open: needs independent Observation records", "blocks": "tier G3 only"})
    for gid, scope in CARRIED_OPEN:
        out.append({"gap_id": gid, "v1_status": "open", "model_tier": "carried_open", "assumption_keys": [], "note": scope,
                    "tier_g3": "open", "blocks": "any comparable score that depends on the named mechanic or input"})
    for gid in v1["resolved_gaps"]:
        out.append({"gap_id": gid, "v1_status": "resolved", "model_tier": "carried_resolved", "assumption_keys": [], "note": "",
                    "tier_g3": "n/a", "blocks": "nothing"})
    listed = {g["gap_id"] for g in out}
    if listed != set(v1["open_gaps"]) | set(v1["resolved_gaps"]):
        raise ProtocolError("the v2 gap table does not cover exactly the v1 gaps")
    return out


# ------------------------------------------------------------------------------ dependents of v1

def _git_files():
    out = subprocess.run(["git", "ls-files", "--"] + list(DEPENDENT_DIRS), cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [ROOT / line for line in out.splitlines() if line.endswith(".json")]


def _needles():
    v1 = _load(V1 / "suite.json")
    needles = {v1["suite_hash"]: "v1 suite_hash"}
    for s in v1["scenarios"]:
        needles[s["definition_hash"]] = "v1 definition_hash of " + s["scenario_id"]
        needles['"%s"' % s["scenario_id"]] = "v1 scenario id " + s["scenario_id"]
    needles['"%s"' % V1_ID] = "suite id " + V1_ID
    return needles


def _invalidated():
    needles = _needles()
    out = []
    for path in _git_files():
        text = path.read_text(encoding="utf-8", errors="replace")
        hits = sorted({why for needle, why in needles.items() if needle in text})
        if not hits:
            continue
        try:
            doc = json.loads(text)
            eid = doc.get("evaluation_id") if isinstance(doc, dict) else None
        except ValueError:
            eid = None
        out.append({"path": path.relative_to(ROOT).as_posix(), "sha256_lf": sha256_lf(path), "evaluation_id": eid, "binds": hits,
                    "status_under_v2": "stale: computed under " + V1_ID + "; kept unchanged as history, not a v2 result"})
    return out


# ------------------------------------------------------------------------------ build and verify

def build():
    data = _data()
    wset = workloads.workload_set()
    refs = _fixture_reference()
    items = []
    for wl in workloads.WORKLOADS:
        completion = ("every pack target is dead" if wl.kind == "clear" else "the boss is dead")
        items.append({
            "id": wl.id, "kind": wl.kind, "workload_hash": wl.hash, "replaces_v1_scenario": REPLACES[wl.id],
            "tier": TIER, "validation": "model_estimate", "gameplay_validated": False, "label": LABEL,
            "initial_state": _resolved(wl, data),
            "target_conditions": {"completion": completion, "alive_at_last_kill": True,
                                  "untargetable_time": "counts toward the proxy time until the boss is targetable again" if wl.kind == "boss" else "none"},
            "thresholds": _thresholds(wl),
            "timeout_rule": "the proxy time is at most threshold_timeout_s and the clear ends within hit_horizon_s; a longer clear fails "
                            "(a failed evaluation, not an operational error)",
            "completion_event": "start at route clock 0; the last declared target dies (docs/specs/workloads.md)",
            "assumption_keys": sorted(wl.assumptions),
            "evidence": ["docs/specs/workloads.md", "benchmarks/p09-model-v1/workloads.json", "docs/evidence/P09-MODEL/monster_stats.json",
                         "docs/evidence/P09-MODEL/monster_varieties.json"],
            "reference": refs[wl.id],
        })
    v1 = _load(V1 / "suite.json")
    body = {
        "suite_id": SUITE_ID, "protocol_version": 2, "task": "P09-MODEL", "kind": "model_protocol", "tier": TIER,
        "gameplay_validated": False, "status": "proposed, not accepted", "not_a_claim": NOT_A_CLAIM,
        "protocol": PROTOCOL.relative_to(ROOT).as_posix(), "protocol_sha256": sha256_of(PROTOCOL),
        "hashing": "File entries: SHA-256 of the raw bytes. workload_hash and definition_hash: identity.content_hash of the definition. "
                   "suite_hash: content_hash of this file without the suite_hash key.",
        "supersedes": {
            "suite_id": V1_ID, "suite_hash": v1["suite_hash"],
            "files": {name: file_ref(V1 / name) for name in ("protocol.md", "scenarios.json", "references.json", "suite.json")},
            "rule": "The v1 files are history and stay byte for byte as they were. A result bound to the v1 suite hash is not a v2 result.",
            "replaced": "the four encounter scenarios (named by owner answer Q11 and owner recordings) and their recording prerequisites",
            "kept": [DPS + " (definition hash unchanged)", "the 120 s sustained and first 5 s burst windows",
                     "method pob-community-v2 for the benchmark"]},
        "no_recording_prerequisite": "No owner recording, clip, encounter name or Observation is needed to load, run or accept this protocol at tier G3M.",
        "benchmark": _benchmark(),
        "reference_attempt": _reference_attempt(),
        "workload_set": {"file": file_ref(WORKLOAD_SET), "version": wset["version"], "set_hash": wset["set_hash"],
                         "monster_stats_sha256": wset["monster_stats_sha256"], "monster_varieties_sha256": wset["monster_varieties_sha256"]},
        "workloads": items,
        "gaps": _gaps(),
        "invalidates": {"rule": "An evaluation or evidence file bound to the v1 suite or scenario hashes is stale under v2 (validation stale, "
                                "no tier). The files are not edited.", "files": _invalidated()},
        "usable_for": ["tier G3M model evaluation of a scored build on four client-derived workloads",
                       "the D07 benchmark under pob-community-v2, as before"],
        "not_usable_for": ["any statement about actual map completion time", "tier G3 or any gameplay_validated label",
                           "a PoB parity claim as validation", "extending the community charge method to other conditions"],
    }
    body["suite_hash"] = content_hash(body)
    return body


def write():
    SUITE.write_text(json.dumps(build(), indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def verify(path=SUITE):
    """Load a v2 suite and check it offline. Returns the loaded suite; raises ProtocolError on the first problem."""
    suite = _load(path)

    def need(cond, msg):
        if not cond:
            raise ProtocolError(msg)

    body = {k: v for k, v in suite.items() if k != "suite_hash"}
    need(suite.get("suite_hash") == content_hash(body), "suite_hash does not match the content")
    need(suite["suite_id"] == SUITE_ID and suite["tier"] == TIER and suite["gameplay_validated"] is False, "tier or id")
    for name, ref in suite["supersedes"]["files"].items():
        need(sha256_of(ROOT / ref["path"]) == ref["sha256"], "v1 file changed: " + name)
    need(suite["supersedes"]["suite_hash"] == _load(V1 / "suite.json")["suite_hash"], "v1 suite hash")
    ws = suite["workload_set"]
    need(sha256_of(ROOT / ws["file"]["path"]) == ws["file"]["sha256"], "workload set file changed")
    current = workloads.workload_set()
    need(ws["set_hash"] == current["set_hash"], "workload set hash differs from the code definitions")
    need([w["id"] for w in suite["workloads"]] == [w.id for w in workloads.WORKLOADS], "workload ids")
    for entry in suite["workloads"]:
        for key in REQUIRED_WORKLOAD_KEYS:
            need(entry.get(key) not in (None, "", [], {}), f"{entry.get('id')}: required field {key} is missing or empty")
        need(entry["workload_hash"] == workloads.BY_ID[entry["id"]].hash, entry["id"] + ": hash differs from the definition")
        need(entry["tier"] == TIER and entry["gameplay_validated"] is False and entry["validation"] == "model_estimate", "tier")
        need(entry["label"] == LABEL, "label")
        for ref in entry["evidence"]:
            need((ROOT / ref).exists(), "missing evidence " + ref)
        ref = entry["reference"]
        need(ref["status"] == "invented_software_fixture_not_a_reference", "reference status")
        need(sha256_of(ROOT / ref["results_file"]["path"]) == ref["results_file"]["sha256"], "results file changed")
    b = suite["benchmark"]
    scn = _v1_scenario(DPS)
    need(b["definition_hash"] == content_hash(scn), "benchmark definition differs from v1")
    f = scn["fields"]
    need(b["windows_s"] == {"sustained": f["window_s"]["value"], "burst": f["burst_window_s"]["value"]}, "benchmark windows")
    need(b["windows_s"] == {"sustained": [0.0, 120.0], "burst": [0.0, 5.0]}, "windows are [0,120) and [0,5)")
    need(b["method"]["primary"] == "pob-community-v2", "benchmark method")
    need(b["reference"]["status"] == "candidate_owner_approval_pending" and b["gameplay_validated"] is False, "benchmark reference")
    need(sha256_of(ROOT / b["reference"]["diagnostic_result"]["file"]["path"]) == b["reference"]["diagnostic_result"]["file"]["sha256"],
         "diagnostic result file changed")
    need(sha256_of(ROOT / b["reference"]["candidate_build"]["path"]) == b["reference"]["candidate_build"]["configuration_sha256"],
         "candidate build file changed")
    keys = {k for w in workloads.WORKLOADS for k in w.assumptions}
    for g in suite["gaps"]:
        for k in g["assumption_keys"]:
            need(k in keys, f"{g['gap_id']}: unknown assumption key {k}")
    ra = suite["reference_attempt"]
    need(ra["status"] == "candidate_reference_coverage_below_threshold" and ra["recorded_as_reference"] is None, "reference attempt")
    need(ra["seed_facts"] == _seed_facts(), "seed facts differ from the seed files")
    need(ra == _reference_attempt(), "reference attempt differs from " + REFERENCE_EVIDENCE)
    need(suite["invalidates"]["files"] == _invalidated(), "the dependent evaluation list is stale")
    need(sha256_of(PROTOCOL) == suite["protocol_sha256"], "protocol.md changed")
    return suite


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args(argv)
    if args.write:
        write()
    if args.verify or not args.write:
        suite = verify()
        print("ok", suite["suite_id"], suite["suite_hash"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
