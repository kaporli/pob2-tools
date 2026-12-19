"""Turns pob_cond_hit_raw.json and pob_cond_def_raw.json into pob_cond_hits.json and pob_cond_def.json; adds status to condition_map.json.
Usage: python -I assemble_cond.py <conditions-excerpt dir>
A scenario is kept only when both runs verified (stable after a second recalculation, off again equals off, nodes allocated, item lines worn)
and the condition changes at least one hit or defence field."""
import json, re, sys
D = sys.argv[1].replace("\\", "/").rstrip("/") + "/"
inp = {s["name"]: s for s in json.load(open(D + "scenarios_cond_in.json"))["scenarios"]}
rh = {r["name"]: r for r in json.load(open(D + "pob_cond_hit_raw.json"))["results"]}
rd = {r["name"]: r for r in json.load(open(D + "pob_cond_def_raw.json"))["results"]}
cmap = json.load(open(D + "condition_map.json"))
CUR = re.compile(r"^(Physical|Fire|Cold|Lightning|Chaos)(HitAverage|CritAverage|MinBase|MaxBase|SummedMinBase|SummedMaxBase|Stored(Hit|Crit)(Min|Max|Avg))$")
EXTRA = {"TotalMin", "TotalMax", "AverageHit", "AverageDamage", "CritChance", "CritMultiplier", "CritEffect", "PreEffectiveCritChance",
         "PreEffectiveCritMultiplier", "HitChance", "AccuracyHitChance", "Accuracy", "Speed", "HitSpeed", "CastRate", "Time", "TotalDPS",
         "DpsMultiplier", "PhysicalEnemyDamageMult", "FireEnemyDamageMult", "ColdEnemyDamageMult", "LightningEnemyDamageMult", "ChaosEnemyDamageMult"}


def verify(s, r):
    if "error" in r:
        return r["error"]
    if not (r["off_stable"] and r["on_stable"] and r["off_again_equal"]):
        return "not stable after a second recalculation or not reversible"
    if r["nodes_counted"] != len(s["nodes"]) or r["char_level"] != s["level"] or r["class"] != s["class"]:
        return "verification failed (nodes, level or class)"
    have = " | ".join(" ".join(l.split()) for it in r["items_parsed"] for l in it["explicit"])
    lines = {" ".join(l.split()) for it in s["items"] for m in it["mods"] for l in m["lines"]}
    if not all(l in have for l in lines):
        return "item lines not worn: %s" % sorted(l for l in lines if l not in have)
    if sorted(i["slot"] for i in r["items_parsed"]) != sorted(i["slot"] for i in s["items"]):
        return "item slots differ"
    return None


def hitview(o, attack):
    src = o["out_mainhand"] if attack else o["out"]
    return {"hit": {k: v for k, v in src.items() if CUR.match(k) or k in EXTRA}, "hit_all": src, "global_out": o["out"] if attack else None}


def common(s):
    return {"name": s["name"], "class": s["class"], "level": s["level"], "skill": s["skill"], "requires": s["requires"],
            "pob_config_vars": s["pob_config_vars"], "config_on": s["config_on"], "condition_inverted": s["condition_inverted"],
            "condition_note": s["note"], "nodes": s["nodes"], "carriers": s["carriers"],
            "items": [{k: it[k] for k in ("slot", "base", "quality", "text", "mods")} for it in s["items"]], "config": s["config"]}


hits, defs, dropped = [], [], []
for name, s in inp.items():
    h, d = rh[name], rd[name]
    why = verify(s, h) or verify(s, d)
    ch_h = [c for c in h.get("changed", []) if c["field"].startswith(("/out/", "/out_mainhand/"))]
    ch_d = d.get("changed", [])
    if why is None and not ch_h and not ch_d:
        why = "the condition changes no hit or defence output"
    if why:
        dropped.append({"name": name, "requires": s["requires"], "pob_config_vars": s["pob_config_vars"], "reason": why})
        continue
    attack = h["kind"] == "attack"
    ch = lambda lst: [{"field": c["field"].lstrip("/"), "off": c.get("off"), "on": c.get("on")} for c in lst]
    x = common(s)
    x.update({"skill_level_requested": 1, "skill_level": h["gem_level_used"], "supports": [], "kind": h["kind"],
              "pob_off": hitview(h["off"], attack), "pob_on": hitview(h["on"], attack),
              "changed_fields": ch(ch_h), "condition_changes_hit": bool(ch_h), "recalc_verified_stable": True, "enemy_level": h["enemy_level"]})
    hits.append(x)
    y = common(s)
    y.update({"pob_def_off": d["off"]["out"], "pob_def_on": d["on"]["out"], "changed_fields": ch(ch_d), "condition_changes_def": bool(ch_d),
              "items_parsed": d["items_parsed"], "recalc_verified_stable": True})
    defs.append(y)
for r, e in cmap.items():
    kept = [n for n in e["scenarios"] if any(x["name"] == n for x in hits)]
    e["scenarios_kept"] = kept
    e["status"] = "verified" if kept else ("dropped" if e["scenarios"] else "mapped, no scenario")
notes = ["PoB 0.26.0 (2e216b1) headless via pob2-mcp, tree 1_0, one engine process per batch (hit, def). Runner derived from docs/evidence/P07/lexicon-2e216b1/scripts.",
         "Each scenario is built once (level 50, enemy None at level 50, quality 0, Rare items at 50% rolls with 'Implicits: 0', nodes allocated directly). The PoB config var(s) of the game `requires` string are set off, recalculated twice, set on, recalculated twice, set off again.",
         "recalc_verified_stable: the second recalculation equals the first in both states and 'off again' equals 'off'. changed_fields: output fields whose value differs between off and on.",
         "pob_off / pob_on (hits) follow the pob shape of pob_lex_hits.json (hit, hit_all, global_out); pob_def_off / pob_def_on follow pob_lex_def.json 'pob_def'.",
         "condition_inverted: the game wording is negative ('if you haven't been Stunned Recently'), the stat applies while the PoB config is off, so 'on' there removes the stat.",
         "Test tooling only: condition_map.json maps game wording to PoB config vars for the oracle; it is not an engine input."]
json.dump({"source": "PoB 0.26.0 (2e216b1) headless", "notes": notes, "scenarios": hits, "dropped": dropped}, open(D + "pob_cond_hits.json", "w"), indent=1)
json.dump({"source": "PoB 0.26.0 (2e216b1) headless", "notes": notes, "scenarios": defs, "dropped": dropped}, open(D + "pob_cond_def.json", "w"), indent=1)
json.dump(cmap, open(D + "condition_map.json", "w"), indent=1)
print(len(hits), "kept;", "hit changed", sum(x["condition_changes_hit"] for x in hits), "def changed", sum(x["condition_changes_def"] for x in defs), "dropped:", dropped)
