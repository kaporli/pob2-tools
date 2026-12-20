"""Builds for the model-tier workloads (#132): invented software fixtures, not game data and not scored builds."""
import json
from pathlib import Path

from client_constants_fixture import RULES
from pob2opt.combat import geometry, incoming
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import workloads

ROOT = Path(__file__).resolve().parents[1]
MONSTERS = ROOT / "docs" / "evidence" / "P09-MODEL" / "monster_stats.json"
NOVA = geometry.SkillGeometry("Nova", 1, 100, 1, 0, 0)
DEFENCES = incoming.Defences(9000, 2000, 6000, 3000, (("fire", 75), ("cold", 75), ("lightning", 75), ("chaos", 0)))
STRONG = workloads.BuildInputs(DEFENCES, NOVA, "area", 300_000, 15_000)
WEAK = workloads.BuildInputs(incoming.Defences(500), NOVA, "area", 300_000, 400)


def monsters():
    snap = json.loads(MONSTERS.read_text(encoding="utf-8"))
    return snap, content_hash(snap)


def strong_results():
    """What the evidence files hold: the baseline result and the sensitivity rows of STRONG on each workload."""
    pair = monsters()
    out = {}
    for wl in workloads.WORKLOADS:
        out[wl.id] = {"result": workloads.run(wl, STRONG, pair, RULES),
                      "sensitivity": workloads.sensitivity(wl, STRONG, pair, RULES)}
    return {"build": "tests/workload_fixtures.py STRONG (invented software fixture)", "set_version": workloads.SET_VERSION,
            "workloads": out}
