"""Offline input manifest, sanitized CI twin and local XML reproduction (#147).

A manifest is built from a PoB XML export plus a facts file for state the XML
cannot hold. Missing facts stay null and are named by `unresolved`. Nothing
here derives a number from a null. Generation input carries no expected
answers. Hashes are checked against an explicit approval.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from ..domain.identity import canonical_json, content_hash, document_hash

VERSION = "chayula.inputs/1"
FACTS = "chayula.facts/1"
SIGNOFF = "chayula.signoff/1"
GENERATION = "chayula.generation/1"
CASES = ("A", "B")

ROOT = Path(__file__).resolve().parents[3]
DIR = ROOT / "benchmarks" / "chayula" / "inputs"
PROTOCOL = ROOT / "benchmarks" / "chayula" / "protocol.json"

FACT_KEYS = {"version", "patch", "regular_passives", "ascendancy_nodes", "quests",
             "gem_stock", "currency", "refund", "prices", "owned_options"}
OPTION_KEYS = {"id", "name", "lines", "spirit", "quantity", "optional", "cost"}
MANIFEST_KEYS = {"version", "id", "kind", "protocol", "patch", "source", "save",
                 "prices", "cases"}
SAVE_KEYS = {"class", "ascendancy", "level", "tree_version", "attributes",
             "regular_passives", "allocations", "ascendancy_allocations",
             "attribute_choices", "passive_sockets", "items", "gem_links", "quests", "gem_stock",
             "currency", "refund"}
_ID = re.compile(r"[a-z][a-z0-9_.-]{0,63}")
_PATCH = re.compile(r"[A-Za-z0-9._+-]{1,64}")
_HASH = re.compile(r"[0-9a-f]{64}")


class InputError(ValueError):
    """A rejected input. `code` names the failed check."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code


@dataclass(frozen=True)
class Unresolved:
    """A named missing fact. Never a value, never zero."""

    name: str


# ---------------------------------------------------------------- XML ===

def _num(text):
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def _flag(text):
    return {"true": True, "false": False}.get(text)


def _item_key(raw):
    key = f"item_{raw}"
    if not _ID.fullmatch(key):
        raise InputError("xml", f"bad item id {raw!r}")
    return key


def parse_xml(data: bytes) -> dict:
    """Project a PoB XML export to plain data. Absent parts become null."""
    if b"\x00" in data:
        raise InputError("xml", "expected UTF-8 XML")
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise InputError("xml", "DTD not allowed")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise InputError("xml", str(exc)) from exc
    build = root.find("Build")
    if build is None:
        raise InputError("xml", "no Build element")
    stats = {s.get("stat"): _num(s.get("value")) for s in build.findall("PlayerStat")}

    tree = root.find("Tree")
    specs = [] if tree is None else tree.findall("Spec")
    index = (_num(tree.get("activeSpec")) or 1) - 1 if tree is not None else 0
    spec = specs[index] if 0 <= index < len(specs) else None
    nodes = sockets = tree_version = None
    if spec is not None:
        tree_version = spec.get("treeVersion")
        nodes = [_num(x) for x in spec.get("nodes", "").split(",") if x.strip()]
        if None in nodes or len(set(nodes)) != len(nodes):
            raise InputError("xml", "bad or duplicate node id")
        nodes.sort()
        sockets = sorted(
            ({"node": _num(s.get("nodeId")),
              "item": "" if s.get("itemId") in (None, "0") else _item_key(s.get("itemId"))}
             for s in spec.findall("Sockets/Socket")),
            key=lambda s: (s["node"] is None, s["node"]))

    choices = {}
    if spec is not None:
        for override in spec.findall("Overrides/AttributeOverride"):
            for stat in ("str", "dex", "int"):
                for node in override.get(stat + "Nodes", "").split(","):
                    if not node.strip():
                        continue
                    key = str(_num(node))
                    if _num(node) is None or key in choices:
                        raise InputError("xml", "invalid or repeated attribute choice")
                    choices[key] = stat

    items = {}
    items_el = root.find("Items")
    if items_el is not None:
        sets = items_el.findall("ItemSet")
        active = next((s for s in sets if s.get("id") == items_el.get("activeItemSet")),
                      sets[0] if sets else None)
        slots = {} if active is None else {
            _item_key(s.get("itemId")): s.get("name") for s in active.findall("Slot")
            if s.get("itemId") not in (None, "0")}
        socketed = {s["item"] for s in sockets or []}
        for item in items_el.findall("Item"):
            key = _item_key(item.get("id"))
            if key in items:
                raise InputError("xml", "duplicate item id")
            lines = [x.strip() for x in (item.text or "").splitlines() if x.strip()]
            items[key] = {"slot": slots.get(key) or ("socket" if key in socketed else "unplaced"),
                          "lines": lines}

    links = []
    skills = root.find("Skills")
    if skills is not None:
        sets = skills.findall("SkillSet")
        box = next((s for s in sets if s.get("id") == skills.get("activeSkillSet")),
                   sets[0] if sets else skills)
        for skill in box.findall("Skill"):
            links.append({
                "slot": skill.get("slot") or "", "enabled": _flag(skill.get("enabled")),
                "source": skill.get("source") or "",
                "sets": {k: _flag(skill.get(k)) for k in ("set1", "set2", "set3")
                         if k in skill.attrib},
                "gems": [{"name": g.get("nameSpec") or g.get("skillId"),
                          "level": _num(g.get("level")), "quality": _num(g.get("quality")),
                          "enabled": _flag(g.get("enabled"))}
                         for g in skill.findall("Gem")]})
    return {
        "class": build.get("className"), "ascendancy": build.get("ascendClassName"),
        "level": _num(build.get("level")), "tree_version": tree_version,
        "attributes": {k: stats.get(k) for k in ("Str", "Dex", "Int")},
        "attribute_choices": choices, "allocations": nodes, "passive_sockets": sockets, "items": items,
        "gem_links": links,
    }


# -------------------------------------------------------------- facts ===

def _typed(value, kind):
    return value is None or type(value) is kind  # exact, so bool is never an int


def _ints(value):
    return isinstance(value, list) and all(type(x) is int for x in value)


def _facts(facts) -> dict:
    """Allowlist the declared facts. Unknown keys or free text are rejected."""
    if not isinstance(facts, dict):
        raise InputError("schema", "facts must be an object")
    if set(facts) - FACT_KEYS:
        raise InputError("schema", "unknown fact keys: " + ", ".join(sorted(set(facts) - FACT_KEYS)))
    if facts and facts.get("version") != FACTS:
        raise InputError("schema", "facts version incompatible")
    for key, kind in (("quests", bool), ("gem_stock", int), ("currency", int), ("prices", int)):
        value = facts.get(key)
        if value is not None and not (isinstance(value, dict) and all(
                isinstance(k, str) and _typed(v, kind)
                and (v is None or kind is bool or v >= 0) for k, v in value.items())):
            raise InputError("schema", f"{key} must map names to {kind.__name__} or null")
    refund = facts.get("refund")
    if refund is not None and not (
            isinstance(refund, dict) and set(refund) == {"passive_points_refunded", "order"}
            and _typed(refund["passive_points_refunded"], int)
            and (refund["order"] is None or _ints(refund["order"]))):
        raise InputError("schema", "refund shape")
    nodes = facts.get("ascendancy_nodes")
    patch = facts.get("patch")
    if (not _typed(facts.get("regular_passives"), int) or (nodes is not None and not _ints(nodes))
            or (patch is not None and not (isinstance(patch, str) and _PATCH.fullmatch(patch)))):
        raise InputError("schema", "regular_passives, ascendancy_nodes or patch")
    return facts


def _cases(facts, protocol) -> dict:
    given = {}
    for option in facts.get("owned_options") or []:
        if not isinstance(option, dict) or set(option) - OPTION_KEYS:
            raise InputError("schema", "owned option keys")
        name = option.get("name")
        if not isinstance(name, str) or name in given:
            raise InputError("protocol", "invalid or duplicate owned option")
        given[name] = option
    cases, used = {}, set()
    for case in CASES:
        parent = protocol["parents"][case]
        options = []
        for want in parent["owned_options"]:
            name = want["item"]
            option = {"id": re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_"), "name": name,
                      "lines": None, "spirit": want["spirit"], "quantity": 1,
                      "optional": True, "cost": want["cost"]}
            if name in given:
                used.add(name)
                declared = given[name]
                for key in ("spirit", "quantity", "optional", "cost"):
                    if key in declared and declared[key] != option[key]:
                        raise InputError("protocol", f"{name} {key} differs from protocol")
                lines = declared.get("lines")
                if not (_ID.fullmatch(declared.get("id", "")) and isinstance(lines, list)
                        and all(isinstance(x, str) for x in lines)):
                    raise InputError("schema", f"{name} needs an id and text lines")
                option.update(id=declared["id"], lines=lines)
            options.append(option)
        cases[case] = {"spend_cap_exalted": parent["spend_cap_exalted"], "options": options}
    if set(given) - used:
        raise InputError("protocol", "owned option not in protocol: " + ", ".join(sorted(set(given) - used)))
    return cases


def build_manifest(xml: bytes, facts: dict | None, protocol: dict, *,
                   id: str, kind: str = "private") -> dict:
    """The versioned manifest. The same bytes in give the same manifest out."""
    if not _ID.fullmatch(id):
        raise InputError("schema", "invalid manifest id")
    facts = _facts(facts or {})
    x = parse_xml(xml)
    if any("Enfolding Dawn" in item["lines"] for item in x["items"].values()):
        raise InputError("protocol", "owned option already in original save")
    nodes = facts.get("ascendancy_nodes")
    save = {
        "class": x["class"], "ascendancy": x["ascendancy"], "level": x["level"],
        "tree_version": x["tree_version"], "attributes": x["attributes"],
        "regular_passives": facts.get("regular_passives"),
        "attribute_choices": x["attribute_choices"], "allocations": x["allocations"],
        "ascendancy_allocations": None if nodes is None else sorted(nodes),
        "passive_sockets": x["passive_sockets"], "items": x["items"],
        "gem_links": x["gem_links"], "quests": facts.get("quests"),
        "gem_stock": facts.get("gem_stock"), "currency": facts.get("currency"),
        "refund": facts.get("refund"),
    }
    return {
        "version": VERSION, "id": id, "kind": kind,
        "protocol": {"id": protocol["protocol_id"], "hash": content_hash(protocol)},
        "patch": facts.get("patch"), "source": {"xml_sha256": document_hash(xml)},
        "save": save, "prices": facts.get("prices") or {},
        "cases": _cases(facts, protocol),
    }


# ------------------------------------------------------------ queries ===

def manifest_digest(manifest: dict) -> str:
    return content_hash(manifest)


def _walk(value, path, out):
    if value is None:
        out.append(path)
    elif isinstance(value, dict):
        for key, item in value.items():
            _walk(item, f"{path}.{key}", out)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            _walk(item, f"{path}.{i}", out)


def unresolved(manifest: dict, case: str) -> list[str]:
    """Named missing facts that affect `case`."""
    out: list[str] = []
    _walk(manifest["patch"], "patch", out)
    _walk(manifest["save"], "save", out)
    _walk(manifest["cases"][case]["options"], f"cases.{case}.options", out)
    return sorted(out)


def options(manifest: dict, case: str) -> list[dict]:
    return manifest["cases"][case]["options"]


def cost_of(manifest: dict, gem: str):
    """Exalted cost of a gem: 0 if owned, its listed price, or the named gap."""
    stock = (manifest["save"]["gem_stock"] or {}).get(gem)
    if stock is None:
        return Unresolved(f"save.gem_stock.{gem}")
    if stock > 0:
        return 0
    price = manifest["prices"].get(f"gem.{gem}")
    return Unresolved(f"prices.gem.{gem}") if price is None else price


def quest_reward(manifest: dict, quest: str):
    value = (manifest["save"]["quests"] or {}).get(quest)
    return Unresolved(f"save.quests.{quest}") if value is None else value


def generation(manifest: dict, case: str) -> bytes:
    """Canonical generator input. It holds no expected result or panel."""
    if case not in CASES:
        raise InputError("schema", f"unknown case {case!r}")
    chosen = manifest["cases"][case]
    return canonical_json({
        "version": GENERATION, "manifest": manifest_digest(manifest), "case": case,
        "patch": manifest["patch"], "protocol": manifest["protocol"],
        "save": manifest["save"], "prices": manifest["prices"],
        "spend_cap_exalted": chosen["spend_cap_exalted"], "options": chosen["options"],
        "unresolved": unresolved(manifest, case),
    })


def redact(manifest: dict, nonce: str = "") -> dict:
    """Counts, hashes and unknown markers only. Add a nonce for low-entropy parts."""
    def h(value):
        return content_hash({"nonce": nonce, "value": value})

    s = manifest["save"]
    return {
        "version": "chayula.inputs.redacted/1", "id": manifest["id"], "kind": manifest["kind"],
        "manifest": manifest_digest(manifest), "patch": manifest["patch"],
        "protocol": manifest["protocol"], "level": s["level"], "class": s["class"],
        "ascendancy": s["ascendancy"], "regular_passives": s["regular_passives"],
        "counts": {"allocations": None if s["allocations"] is None else len(s["allocations"]),
                   "items": len(s["items"]), "gem_links": len(s["gem_links"]),
                   "passive_sockets": len(s["passive_sockets"] or [])},
        "hashes": {"allocations": h(s["allocations"]), "gem_links": h(s["gem_links"]),
                   "passive_sockets": h(s["passive_sockets"]),
                   "items": {k: h(v) for k, v in s["items"].items()}},
        "cases": {c: {"spend_cap_exalted": manifest["cases"][c]["spend_cap_exalted"],
                      "options": [{k: o[k] for k in ("id", "name", "spirit", "quantity", "optional", "cost")}
                                  for o in options(manifest, c)]} for c in CASES},
        "unresolved": {c: unresolved(manifest, c) for c in CASES},
    }


# ----------------------------------------------------------- integrity ===

def _item_hashes(manifest: dict) -> dict:
    out = {k: content_hash(v) for k, v in manifest["save"]["items"].items()}
    for case in CASES:
        for o in options(manifest, case):
            out["option." + o["id"]] = content_hash({"name": o["name"], "lines": o["lines"]})
    return out


def make_signoff(manifest: dict) -> dict:
    """The hashes a reviewer approves. Writing these is the sign-off step."""
    return {"version": SIGNOFF, "patch": manifest["patch"], "manifest": manifest_digest(manifest),
            "items": _item_hashes(manifest),
            "generation": {c: document_hash(generation(manifest, c)) for c in CASES}}


def approve(manifest: dict, approved) -> str:
    """Require an explicit approval hash equal to the manifest hash."""
    if not isinstance(approved, str) or not _HASH.fullmatch(approved):
        raise InputError("approval", "approval hash missing or malformed")
    actual = manifest_digest(manifest)
    if approved != actual:
        raise InputError("approval", f"approved {approved[:12]} but manifest is {actual[:12]}")
    return actual


def verify(manifest: dict, signoff: dict, protocol: dict) -> None:
    """Reject wrong level, patch, protocol, rolls or any altered content."""
    if (set(manifest) != MANIFEST_KEYS or manifest["version"] != VERSION
            or set(manifest["save"]) != SAVE_KEYS or set(manifest["cases"]) != set(CASES)):
        raise InputError("schema", "manifest shape or version")
    if signoff.get("version") != SIGNOFF:
        raise InputError("unsealed", "signoff missing or incompatible")
    parents = protocol["parents"]
    if any(manifest["save"]["level"] != parents[c]["level"] for c in CASES):
        raise InputError("level", f"level {manifest['save']['level']} is not the protocol level")
    if manifest["patch"] is None or manifest["patch"] != signoff.get("patch"):
        raise InputError("patch", "patch differs from the signed-off patch")
    if manifest["protocol"] != {"id": protocol["protocol_id"], "hash": content_hash(protocol)}:
        raise InputError("protocol", "protocol id or hash differs")
    if (manifest["save"]["class"], manifest["save"]["ascendancy"]) != (
            "Monk", "Acolyte of Chayula"):
        raise InputError("protocol", "wrong character class or ascendancy")
    regular = manifest["save"]["regular_passives"]
    if regular is not None and regular != parents["A"]["regular_passives"]:
        raise InputError("protocol", "regular passive count differs")
    for case in CASES:
        want = [(o["item"], o["spirit"], o["cost"]) for o in parents[case]["owned_options"]]
        have = [(o["name"], o["spirit"], o["cost"]) for o in options(manifest, case)]
        chosen = manifest["cases"][case]
        if (want != have or chosen["spend_cap_exalted"] != parents[case]["spend_cap_exalted"]
                or any(o["quantity"] != 1 or o["optional"] is not True for o in options(manifest, case))):
            raise InputError("protocol", f"case {case} cap or owned options differ")
    got, signed = _item_hashes(manifest), signoff.get("items")
    if not isinstance(signed, dict) or got != signed:
        bad = sorted(k for k in set(got) | set(signed or {}) if got.get(k) != (signed or {}).get(k))
        raise InputError("item_hash", "roll changed without a signed-off hash: " + ", ".join(bad))
    approve(manifest, signoff.get("manifest"))
    for case in CASES:
        if document_hash(generation(manifest, case)) != (signoff.get("generation") or {}).get(case):
            raise InputError("generation", f"case {case} generator input differs")


# ------------------------------------------------------------ files, CLI ===

def _read_json(path):
    return json.loads(Path(path).read_bytes())


def _write_json(path, value):
    text = json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    Path(path).write_bytes(text.encode("utf-8"))


def load_twin(directory=DIR, protocol: dict | None = None) -> dict:
    d = Path(directory)
    return build_manifest((d / "twin.xml").read_bytes(), _read_json(d / "twin-facts.json"),
                          protocol or _read_json(PROTOCOL), id="ci_twin", kind="synthetic_twin")


def seal(directory=DIR) -> dict:
    """Write signoff.json and the redacted twin. Review the diff before commit."""
    d, manifest = Path(directory), load_twin(directory)
    signoff = make_signoff(manifest)
    _write_json(d / "signoff.json", signoff)
    _write_json(d / "twin.redacted.json", redact(manifest))
    return signoff


def _reproduce(args) -> dict:
    out = Path(args.out).resolve()
    if out.is_relative_to(ROOT):
        raise InputError("output", "write private manifests outside the checkout")
    protocol = _read_json(args.protocol)
    manifest = build_manifest(Path(args.xml).read_bytes(), _read_json(args.facts) if args.facts else {},
                              protocol, id=args.id, kind=args.kind)
    if any(out.glob("generation_*.json")):
        raise InputError("output", "use a fresh directory for a new generation")
    if args.approve:
        approve(manifest, args.approve)
        verify(manifest, make_signoff(manifest), protocol)
    out.mkdir(parents=True, exist_ok=True)
    _write_json(out / "manifest.json", manifest)
    _write_json(out / "redacted.json", redact(manifest, args.nonce))
    summary = {"manifest": manifest_digest(manifest), "generation": False,
               "unresolved": {c: len(unresolved(manifest, c)) for c in CASES}}
    if args.approve:
        for case in CASES:
            (out / f"generation_{case}.json").write_bytes(generation(manifest, case))
        summary["generation"] = True
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pob2opt.chayula.inputs")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("seal", "verify"):
        sub.add_parser(name).add_argument("--dir", default=str(DIR))
    rep = sub.add_parser("reproduce", help="build a manifest from a local PoB XML")
    rep.add_argument("--xml", required=True)
    rep.add_argument("--facts")
    rep.add_argument("--protocol", default=str(PROTOCOL))
    rep.add_argument("--id", default="local")
    rep.add_argument("--kind", default="private")
    rep.add_argument("--out", required=True)
    rep.add_argument("--nonce", default="")
    rep.add_argument("--approve", help="manifest hash to approve before generation files are written")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "seal":
            result = {"manifest": seal(args.dir)["manifest"]}
        elif args.cmd == "verify":
            d = Path(args.dir)
            protocol = _read_json(PROTOCOL)
            manifest = load_twin(d, protocol)
            verify(manifest, _read_json(d / "signoff.json"), protocol)
            result = {"verified": manifest_digest(manifest)}
        else:
            result = _reproduce(args)
    except (InputError, OSError, ValueError, KeyError) as exc:
        print(exc, file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
