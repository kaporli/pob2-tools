"""CH-00 synthetic checks. No simulator, local save or network required."""

import json
import subprocess
import sys

import pytest

from pob2opt.chayula.contracts import BOUNDARIES, development, digest, validate
from pob2opt.chayula.fixtures import example
from pob2opt.domain.codec import to_jsonable
from pob2opt.domain.identity import canonical_json, content_hash


@pytest.mark.parametrize("partial, expected", [
    (False, "bc26c7934d9f1aa0bd8eb8e59b086688403f04cfe61bd986e3c1253b75b75841"),
    (True, "aef3af4d822246c155461b52ca2acecf2162b5d0a4022e6a9cbfadd9161f6e91"),
])
def test_transport(partial, expected):
    data = example(partial)
    decoded = validate(json.loads(canonical_json(data)))
    assert to_jsonable(decoded) == data
    assert digest(dict(reversed(list(data.items())))) == content_hash(data) == expected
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


def test_isolated_consumer(tmp_path):
    # A trusted stand-in for #163. A Python audit hook catches accidental
    # filesystem reads even by absolute path. It is not a hostile-code sandbox.
    secret = tmp_path / "withheld"
    secret.write_text("hidden-canary", encoding="utf-8")
    work = tmp_path / "empty"
    work.mkdir()
    probe = """
import json, sys
def deny(event, args):
    if event == 'open':
        raise PermissionError
sys.addaudithook(deny)
packet = json.load(sys.stdin)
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
        [sys.executable, "-I", "-S", "-c", probe, str(secret)],
        input=canonical_json(to_jsonable(packet)), capture_output=True,
        cwd=work, env={}, check=True, timeout=10,
    )
    assert json.loads(proc.stdout) == {k: data[k] for k in ("input", "catalog")}


def test_frozen_settings(repo_root):
    protocol = json.loads((repo_root / "benchmarks/chayula/protocol.json").read_bytes())
    assert content_hash(protocol) == "872b10ea5476b964ac42d9203e8cbaa21fc8b0abacabcecc175de95aa283ca79"
    for seed in protocol["splits"]["development"]["seeds"]:
        data = example()
        data["input"]["seed"] = seed
        validate(data)
