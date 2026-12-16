"""CH-00 synthetic checks. No simulator, local save or network required."""

import json
import os
import subprocess
import sys

import pytest

from pob2opt.chayula.contracts import BOUNDARIES, development, digest, validate
from chayula_fixtures import example
from pob2opt.domain.codec import to_jsonable
from pob2opt.domain.identity import canonical_json, content_hash


@pytest.mark.parametrize("partial, expected", [
    (False, "de9aa3867deaad8402ae5f015e02e14b469d3a717d1225dd81f2c17a0c8f9529"),
    (True, "f5f0eb1ef222a0ed7d544825809cb8c0c694eefad8747e58058ffd882dcb0cf5"),
])
def test_transport(partial, expected):
    data = example(partial)
    decoded = validate(json.loads(canonical_json(data)))
    assert to_jsonable(decoded) == data
    assert digest(dict(reversed(list(data.items())))) == expected
    assert decoded.report.best_dps == (None if partial else 1500)


@pytest.mark.parametrize("boundary", BOUNDARIES)
def test_version_and_required_fields(boundary):
    for key in example()[boundary]:
        data = example()
        del data[boundary][key]
        with pytest.raises(ValueError):
            validate(data)
    data = example()
    data[boundary]["version"] = f"chayula.{boundary}/0"
    with pytest.raises(ValueError, match="version"):
        validate(data)


@pytest.mark.parametrize("partial,path,value", [
    (True, "deficits.items.1.actual", 0),
    (True, "outcome.dps", 0),
    (True, "report.best_dps", 0),
    (True, "frontier.points", example()["frontier"]["points"]),
    (False, "candidate.items.0.entry_id", "ring_a"),
    (False, "catalog.release", "other"),
    (False, "timeline.candidate_id", "cand_partial"),
    (False, "timeline.events.1.t", -1),
    (False, "timeline.events.0.duration", True),
    (False, "outcome.timeline_id", "other"),
    (False, "outcome.dps", float("nan")),
    (False, "frontier.points.0.cost", 10.001),
    (False, "frontier.points.0.cost_unit", "gold"),
    (False, "deficits.items.0.unit", None),
    (False, "report.best_outcome_id", "other"),
])
def test_invalid(partial, path, value):
    data = example(partial)
    *parents, key = path.split(".")
    node = data
    for part in parents:
        node = node[int(part)] if part.isdigit() else node[part]
    node[key] = value
    with pytest.raises(ValueError):
        digest(data)


def test_known_shortfall_cannot_win():
    data = example()
    data["deficits"]["items"][0].update(actual=-1000, status="short")
    with pytest.raises(ValueError, match="resolution"):
        validate(data)


def test_development_only():
    data = example()
    with pytest.raises(ValueError):
        development(data)
    allowed = {k: data[k] for k in ("input", "catalog")}
    for bad in ({"split": "sealed"}, {"seed": 12}, {"expected": "answer"}):
        with pytest.raises(ValueError):
            development(dict(allowed, input={**data["input"], **bad}))
    allowed["catalog"]["entries"][0]["winner"] = True
    with pytest.raises(ValueError):
        development(allowed)


def test_equal_numeric_identity():
    data = example()
    data["input"]["limits"]["max_cost"] = 10
    data["report"]["best_dps"] = data["outcome"]["dps"] = 1500
    data["frontier"]["points"][0]["dps"] = 1500
    assert digest(data) == digest(example())


def test_disguised_answers():
    for key in ("name", "id"):
        allowed = {k: example()[k] for k in ("input", "catalog")}
        allowed["catalog"]["entries"][0][key] = "answer"
        with pytest.raises(ValueError, match="unapproved"):
            development(allowed)


def test_isolated_consumer(tmp_path, repo_root):
    # A trusted stand-in for #163. A Python audit hook catches accidental
    # filesystem reads even by absolute path. It is not a hostile-code sandbox.
    secret = tmp_path / "withheld"
    secret.write_text("hidden-canary", encoding="utf-8")
    work = tmp_path / "empty"
    work.mkdir()
    probe = """
import json, sys
sys.path.insert(0, sys.argv[2])
from pob2opt.chayula.contracts import development
from pob2opt.domain.codec import to_jsonable
if "chayula_fixtures" in sys.modules:
    raise RuntimeError("loaded results")
def deny(event, args):
    if event in ('open', 'os.listdir', 'os.scandir'):
        raise PermissionError
sys.addaudithook(deny)
packet = to_jsonable(development(json.load(sys.stdin)))
try:
    open(sys.argv[1])
except PermissionError:
    print(json.dumps(packet))
else:
    raise RuntimeError('read withheld file')
"""
    data = example()
    packet = development({k: data[k] for k in ("input", "catalog")})
    proc = subprocess.run(
        [sys.executable, "-I", "-c", probe, str(secret), str(repo_root / "pob2-optimizer")],
        input=canonical_json(to_jsonable(packet)), capture_output=True,
        cwd=work, env={"SystemRoot": os.environ.get("SystemRoot", "")}, timeout=10,
    )
    assert proc.returncode == 0, proc.stderr.decode()
    assert json.loads(proc.stdout) == {k: data[k] for k in ("input", "catalog")}


def test_frozen_settings(repo_root):
    protocol = json.loads((repo_root / "benchmarks/chayula/protocol.json").read_bytes())
    assert content_hash(protocol) == "060ee8a1069bc0c8d3751b3c8cc7e84fdfc1bce315b8e1299949f8fd26278a51"
    for seed in protocol["splits"]["development"]["seeds"]:
        data = example()
        data["input"]["seed"] = seed
        validate(data)
        dev = development({k: data[k] for k in ("input", "catalog")})
        assert dev.input.limits.cost_unit == protocol["units"]["cost"]
        assert dev.input.objective.unit == protocol["units"]["dps"]
        assert data["timeline"]["unit"] == protocol["units"]["timeline"]
