"""Private, read-only snapshot diagnostics. No account or network access."""
import base64
from dataclasses import asdict
from hashlib import sha256
import json
from math import isclose, isfinite
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

from .client import graph
from .hit_order import all_orders
from .inputs import parse_xml
from .live_groups import groups, disable_gem, _active_skills
from .live_pool import owned_pool
from .live_proxy import compare
from .live_refs import coverage
from .live_sockets import sockets
from .live_tree import swaps


def prepare(xml, raw):
    save = parse_xml(xml)
    root = ET.fromstring(xml)
    pool = owned_pool(root)
    gear = sockets(root, pool["pool"])
    tables = raw["tables"]
    refs = coverage(root, tables)
    if pool["errors"] or gear["errors"] or gear["unresolved"] or not pool["pool"]:
        raise ValueError("unresolved items or sockets")
    if any(not v["total"] or v["total"] != v["matched"] for v in refs.values()):
        raise ValueError("incomplete reference coverage")
    starts, active, edges = graph(base64.b64decode(raw["psg"], validate=True))
    alloc = set(save["allocations"])
    nodes = {}
    for row in tables["PassiveSkills"]:
        n = row["PassiveSkillGraphId"]
        if n in active:
            if n in nodes:
                raise ValueError("ambiguous graph ID")
            nodes[n] = row
    if not alloc <= nodes.keys() or len(starts & alloc) != 1:
        raise ValueError("invalid active graph")
    for item in pool["pool"]:
        if item["slot"].startswith("Jewel:"):
            if not nodes[int(item["slot"][6:])]["IsJewelSocket"]:
                raise ValueError("invalid jewel socket")
    roots = (starts & alloc) | {n for n in alloc if nodes[n]["IsAscendancyStartingNode"]}
    allowed = {n for n, r in nodes.items() if n not in starts and not r["IsJewelSocket"]
               and not r["IsKeystone"] and not r["IsAscendancyStartingNode"]
               and r["GrantedSkill"] is None and r["Ascendancy"] is None
               and str(n) not in save["attribute_choices"] and r["Stats"]
               and r["Name"] != "Attribute"}
    pairs = swaps(alloc, roots, edges, allowed, allowed)
    audit = dict(references=refs, groups=groups(root), equipment=pool["pool"], sockets=gear,
                 excluded_items=len(root.findall("Items/Item")) - len(pool["pool"]))
    return audit, pairs, nodes


def exchange(xml, pair):
    if pair is None:
        return xml
    root = ET.fromstring(xml)
    tree = root.find("Tree")
    spec = tree.findall("Spec")[int(tree.get("activeSpec", "1")) - 1]
    ids = list(map(int, spec.get("nodes").split(",")))
    old, new = pair
    if new in ids or old not in ids:
        raise ValueError("stale exchange")
    ids[ids.index(old)] = new
    spec.set("nodes", ",".join(map(str, ids)))
    return ET.tostring(root)


OUTPUT = """
local o=build.calcsTab.mainOutput
local t={}
local b=build.calcsTab.calcsEnv.player.breakdown.SpiritReserved
for _,r in ipairs(b and b.reservations or {}) do
    table.insert(t,{r.skillName,r.total})
end
return {reservations=t,life=o.Life,spirit=o.SpiritUnreserved,dps=o.TotalDPS,
        hit=o.AverageDamage, rate=o.Speed,cost=o.ManaCost,regen=o.ManaRegen,
        mana=o.Mana,speed=o.MovementSpeedMod,accuracy=o.HitChance,
        fire=o.FireResist,cold=o.ColdResist,lightning=o.LightningResist,
        chaos=o.ChaosResist,es=o.EnergyShield,evasion=o.Evasion,
        requirements=o.Str>=o.ReqStr and o.Int>=o.ReqInt and o.Dex>=o.ReqDex}
"""
FIXED = ("level", "classId", "ascendClassId", "pointsUsed", "ascendancyPointsUsed",
         "secondaryAscendancyPointsUsed", "weaponSet1PointsUsed", "weaponSet2PointsUsed",
         "ascendancyNodes", "treeVersion")


def replay(session, xml, equipment, budget=None):
    save = parse_xml(xml)
    root = ET.fromstring(xml)
    session.load_exact_build(xml.decode("utf-8-sig"))
    state = session.legality_state()
    fixed = {k: state[k] for k in FIXED}
    ids = set(state["allocatedNodes"]) | set(state["ascendancyNodes"])
    if (ids != set(save["allocations"]) or state["treeVersion"] != save["tree_version"]
            or state["level"] != save["level"] or state["unreadableNodeKeys"]
            or (budget is not None and fixed != budget)):
        raise ValueError("native tree or spend mismatch")
    expected = {p["slot"].replace("Jewel:", "Jewel "): int(p["id"]) for p in equipment}
    if expected != {k: v["itemId"] for k, v in state["items"].items()}:
        raise ValueError("native slot mismatch")
    if any(v["requirements"]["level"] > state["level"] for v in state["items"].values()):
        raise ValueError("unmet native item level")
    actual = [(g["index"], g.get("source") or "", g["enabled"],
               [(x["skillId"], x["enabled"]) for x in g["gems"]])
              for g in state["socketGroups"]]
    wanted = [(i, s.get("source", ""), s.get("enabled", "true") == "true",
               [(g.get("skillId"), g.get("enabled", "true") == "true")
                for g in s.findall("Gem")])
              for i, s in enumerate(_active_skills(root), 1)]
    if actual != wanted or state["mainSocketGroup"] != int(root.find("Build").get("mainSocketGroup")):
        raise ValueError("native skill mismatch")
    result = session.engine.eval_lua(OUTPUT)
    result["accepted"] = result["requirements"] and result["spirit"] >= 0
    return result, fixed


def support(session):
    capture = session.parse_support()
    result = {}
    for key in ("nodes", "items"):
        rows = capture[key]
        gaps = sorted((r.get("id") or r["item_id"], line["line"])
                      for r in rows for line in r["lines"]
                      if not line["parsed"] or line.get("extra"))
        result[key] = dict(lines=sum(len(r["lines"]) for r in rows), unresolved=gaps)
    result["custom"] = any(b["enabled"] and b["text"].strip() for b in capture["custom_mods"])
    return result


def direct(row):
    """Exclude outputs that a single mean hit per action cannot represent."""
    return (all(isfinite(row.get(k, 0)) and row.get(k, 0) > 0
                for k in ("rate", "hit", "speed", "life", "dps"))
            and isclose(row["rate"] * row["hit"], row["dps"], rel_tol=1e-6))


def measure(row):
    args = [row[k] for k in ("hit", "rate", "mana", "cost", "regen", "speed", "life")]
    return {str(m): compare(*args, mitigation=m) for m in (0, 100)}


def screen(session, xml, raw, selectors):
    audit, pairs, nodes = prepare(xml, raw)
    gear = audit["equipment"]
    source, budget = replay(session, xml, gear)
    audit["source_support"] = support(session)
    if budget["weaponSet1PointsUsed"] or budget["weaponSet2PointsUsed"]:
        raise ValueError("weapon-specific allocations unsupported")
    report = dict(audit=audit, source=source, budget=budget, variants=[])
    for selector in selectors:
        data = disable_gem(xml, *selector)
        variant = dict(disabled=selector, rows=[], encounters=[])
        report["variants"].append(variant)
        for i, pair in enumerate([None] + pairs):
            if i and i % 36 == 0:
                session.engine.eval_lua('collectgarbage("collect");return 1')
            row, _ = replay(session, exchange(data, pair), gear, budget)
            row["pair"] = pair
            variant["rows"].append(row)
        base = variant["rows"][0]
        if not base["accepted"] or not direct(base):
            variant["skipped"] = "infeasible or unsupported main attack"
            continue
        # Keep notables and tracked defenses. Never infer value for unmodelled mechanics.
        floors = ("life", "es", "evasion", "fire", "cold", "lightning", "chaos", "speed",
                  "accuracy", "mana", "regen")
        shortlist = [r for r in variant["rows"][1:] if r["accepted"]
                     and direct(r) and not nodes[r["pair"][0]]["IsNotable"]
                     and all(r[k] >= base[k] for k in floors) and r["cost"] <= base["cost"]]
        selected = [base]
        for metric in ("dps", "life", "es", "evasion", "chaos"):
            best = max([base] + shortlist, key=lambda r: (r[metric], r["dps"]))
            if best not in selected and best[metric] > base[metric] + 1e-6:
                selected.append(best)
        for row in selected:
            variant["encounters"].append(dict(pair=row["pair"], outcomes=measure(row)))
    # Unit amounts, hypothetical two-contact action. Kept separate from native damage.
    report["synthetic_unit_order_sensitivity"] = [asdict(t) for t in all_orders((2,), lethal=2, amount=1)]
    return report


def run(source, client, runtime, selectors, destination):
    """Supply trusted local files and an explicit, clean PoB checkout."""
    from pob2opt.evaluation.worker import PobSession

    destination = Path(destination).resolve()
    xml, data = Path(source).read_bytes(), Path(client).read_bytes()
    runtime = Path(runtime).resolve()

    def git(*args):
        return subprocess.check_output(["git", "-C", str(runtime), *args], text=True).strip()

    if git("status", "--porcelain"):
        raise ValueError("use a clean runtime checkout")
    revision = git("rev-parse", "HEAD")
    session = PobSession({"pob_root": str(runtime)})
    try:
        report = screen(session, xml, json.loads(data), selectors)
    finally:
        session.close()
    report.update(runtime=revision, source_sha256=sha256(xml).hexdigest(),
                  client_sha256=sha256(data).hexdigest(), diagnostic_only=True)
    with destination.open("x", encoding="utf-8") as f:
        json.dump(report, f, sort_keys=True, default=str)
