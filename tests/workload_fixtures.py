"""Builds for the model-tier workloads (#132): invented software fixtures, not game data and not scored builds."""
import json
from pathlib import Path

from client_constants_fixture import RULES
from pob2opt.combat import geometry, incoming
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import workloads

ROOT = Path(__file__).resolve().parents[1]
MONSTERS = ROOT / "docs" / "evidence" / "P09-MODEL" / "monster_stats.json"
VARIETIES = ROOT / "docs" / "evidence" / "P09-MODEL" / "monster_varieties.json"
NOVA = geometry.SkillGeometry("Nova", 1, 100, 1, 0, 0)
DEFENCES = incoming.Defences(9000, 2000, 6000, 3000, (("fire", 75), ("cold", 75), ("lightning", 75), ("chaos", 0)))
STRONG = workloads.BuildInputs(DEFENCES, NOVA, "area", 300_000, 15_000)
MID = workloads.BuildInputs(DEFENCES, NOVA, "area", 300_000, 1_800)  # a boss takes long enough for the assumptions to matter
WEAK = workloads.BuildInputs(incoming.Defences(500), NOVA, "area", 300_000, 5000)


def _pair(path):
    snap = json.loads(path.read_text(encoding="utf-8"))
    return snap, content_hash(snap)


def monsters():
    return _pair(MONSTERS)


def varieties():
    return _pair(VARIETIES)


def client_data():
    return workloads.load_data(monsters(), varieties())


def for_workload(wl):
    """STRONG on a clear, MID on a boss."""
    return STRONG if wl.kind == "clear" else MID


def strong_results():
    """What the evidence files hold: the baseline result and the sensitivity rows of the fixture build on each workload."""
    data = client_data()
    out = {}
    for wl in workloads.WORKLOADS:
        build = for_workload(wl)
        out[wl.id] = {"result": workloads.run(wl, build, data, RULES), "sensitivity": workloads.sensitivity(wl, build, data, RULES)}
    return {"build": "tests/workload_fixtures.py STRONG on clears, MID on bosses (invented software fixtures)", "set_version": workloads.SET_VERSION,
            "workloads": out}
