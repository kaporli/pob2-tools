"""Versioned, single-candidate synthetic transport for CH-00."""

from dataclasses import dataclass, fields
import re

from ..domain.codec import CodecError, from_jsonable, to_jsonable
from ..domain.identity import content_hash


@dataclass
class Objective:
    metric: str
    unit: str


@dataclass
class Limits:
    max_items: int
    max_cost: int | float
    cost_unit: str


@dataclass
class Record:
    version: str
    id: str


@dataclass
class Input(Record):
    build: str
    release: str
    catalog_id: str
    split: str
    seed: int
    objective: Objective
    limits: Limits


@dataclass
class Entry:
    id: str
    slot: str
    name: str


@dataclass
class Catalog(Record):
    release: str
    entries: list[Entry]


@dataclass
class Development:
    input: Input
    catalog: Catalog


@dataclass
class Item:
    slot: str
    entry_id: str | None


@dataclass
class Candidate(Record):
    input_id: str
    catalog_id: str
    resolved: bool
    items: list[Item]


@dataclass
class Deficit:
    id: str
    stat: str
    unit: str
    required: int | float
    actual: int | float | None
    status: str


@dataclass
class Deficits(Record):
    input_id: str
    candidate_id: str
    items: list[Deficit]


@dataclass
class Event:
    id: str
    t: int
    duration: int
    kind: str
    ref: str | None


@dataclass
class Timeline(Record):
    input_id: str
    candidate_id: str
    unit: str
    events: list[Event]


@dataclass
class Outcome(Record):
    input_id: str
    candidate_id: str
    deficits_id: str
    timeline_id: str
    status: str
    dps: int | float | None
    unit: str


@dataclass
class Point:
    outcome_id: str
    dps: int | float
    cost: int | float
    cost_unit: str


@dataclass
class Frontier(Record):
    input_id: str
    unit: str
    points: list[Point]
    excluded: list[str]


@dataclass
class Report(Record):
    input_id: str
    frontier_id: str
    status: str
    best_outcome_id: str | None
    best_dps: int | float | None
    unit: str
    unresolved: list[str]


@dataclass
class Run(Development):
    candidate: Candidate
    deficits: Deficits
    timeline: Timeline
    outcome: Outcome
    frontier: Frontier
    report: Report


BOUNDARIES = tuple(field.name for field in fields(Run))


def _decode(cls, data):
    try:
        record = from_jsonable(cls, data)
    except CodecError as exc:
        raise ValueError(str(exc)) from exc
    for field in fields(cls):
        if getattr(record, field.name).version != f"chayula.{field.name}/1":
            raise ValueError(f"{field.name}.version incompatible")
    return record


def _unique(values, path):
    if len(set(values)) != len(values):
        raise ValueError(f"duplicate {path}")


def _inputs(data: dict) -> Development:
    """Decode only the allowlisted generator input, without loading results."""
    dev = _decode(Development, data)
    i, cat = dev.input, dev.catalog
    if i.split != "development" or i.seed not in (11, 23, 47):
        raise ValueError("outside development split")
    if i.catalog_id != cat.id or i.release != cat.release:
        raise ValueError("catalog or release mismatch")
    if i.objective != Objective("dps", "dps") or i.limits.cost_unit != "exalted":
        raise ValueError("objective or budget unit mismatch")
    if min(i.limits.max_items, i.limits.max_cost) < 0:
        raise ValueError("negative limit")
    _unique([e.id for e in cat.entries], "catalog entry")
    ids = [i.id, i.build, cat.id, cat.release]
    for e in cat.entries:
        ids.extend([e.id, e.slot])
        if not e.name.strip():
            raise ValueError("empty entry name")
    _ids(ids)
    return dev


def _canonical(value):
    """Use one representation for integral JSON numbers including signed zero."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, list):
        return [_canonical(x) for x in value]
    if isinstance(value, dict):
        return {k: _canonical(v) for k, v in value.items()}
    return value


# Approved synthetic source content. Only the validated development seed varies.
# Real input manifests require a separately reviewed version under #147/#158.
_SOURCE = '7f2021c75e9efa5a8f05372cefa02a6c6f75dce6f31c002c64c2a5e8851e1dfe'


def development(data: dict) -> Development:
    dev = _inputs(data)
    source = to_jsonable(dev)
    del source["input"]["seed"]
    if content_hash(_canonical(source)) != _SOURCE:
        raise ValueError("unapproved development content")
    return dev


def _ids(values):
    if any(not re.fullmatch(r"[a-z][a-z0-9_.-]{0,63}", v) for v in values):
        raise ValueError("invalid identifier")


def validate(data: dict) -> Run:
    """Decode and check a complete synthetic handoff before hashing or use."""
    run = _decode(Run, data)
    _inputs({"input": data["input"], "catalog": data["catalog"]})
    i, c, d = run.input, run.candidate, run.deficits
    t, o, f, r = run.timeline, run.outcome, run.frontier, run.report
    downstream = (c, d, t, o, f, r)
    _ids([x.id for x in downstream])
    if any(x.input_id != i.id for x in downstream) or c.catalog_id != i.catalog_id:
        raise ValueError("incompatible input or catalog")
    if any(x.candidate_id != c.id for x in (d, t, o)):
        raise ValueError("incompatible candidate")
    if (o.deficits_id, o.timeline_id, r.frontier_id) != (d.id, t.id, f.id):
        raise ValueError("broken result reference")

    entries = {e.id: e.slot for e in run.catalog.entries}
    _unique([x.slot for x in c.items], "slot")
    _ids([x.slot for x in c.items])
    if len(c.items) > i.limits.max_items:
        raise ValueError("too many items")
    equipped = {x.entry_id for x in c.items if x.entry_id is not None}
    if any(entries.get(x.entry_id) != x.slot for x in c.items if x.entry_id is not None):
        raise ValueError("incompatible slot or entry")
    if c.resolved != all(x.entry_id is not None for x in c.items):
        raise ValueError("candidate resolution mismatch")

    _unique([x.id for x in d.items], "deficit")
    for x in d.items:
        _ids([x.id, x.stat])
        if x.unit not in ("pct", "flat") or x.required < 0:
            raise ValueError("invalid requirement or unit")
        expected = "unknown" if x.actual is None else (
            "met" if x.actual >= x.required else "short")
        if x.status != expected:
            raise ValueError("deficit status contradicts actual")
    if not c.resolved and not any(x.status == "unknown" for x in d.items):
        raise ValueError("missing unknown deficit")

    _unique([e.id for e in t.events], "event")
    if t.unit != "ms" or any(x.unit != "dps" for x in (o, f, r)):
        raise ValueError("timeline or score unit mismatch")
    previous = 0
    for e in t.events:
        _ids([e.id, e.kind])
        if e.t < previous or e.duration < 0 or (e.ref is not None and e.ref not in equipped):
            raise ValueError("invalid event time or reference")
        previous = e.t

    blocked = any(x.status != "met" for x in d.items)
    status = "unresolved" if blocked else "resolved"
    if o.status != status or r.status != status or (o.dps is None) != blocked:
        raise ValueError("resolution or score mismatch")
    excluded = [o.id] if blocked else []
    if f.excluded != excluded or r.unresolved != excluded or r.best_dps != o.dps:
        raise ValueError("excluded outcomes or report score mismatch")
    if r.best_outcome_id != (None if blocked else o.id):
        raise ValueError("wrong report selection")
    if blocked:
        if f.points:
            raise ValueError("blocked outcome in frontier")
    else:
        if len(f.points) != 1 or o.dps < 0:
            raise ValueError("expected one scored outcome")
        point = f.points[0]
        if point != Point(o.id, o.dps, point.cost, i.limits.cost_unit):
            raise ValueError("frontier score or unit mismatch")
        if not 0 <= point.cost <= i.limits.max_cost:
            raise ValueError("cost outside budget")
    return run


def digest(data: dict) -> str:
    return content_hash(_canonical(to_jsonable(validate(data))))
