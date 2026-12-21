"""Dev run of the opt-in aura effects (#351) on the real client snapshots.

    python scripts/check_aura_score.py --install <PoE2 Steam dir> --tools <client tools> --json FILE

Scores a Witch (level 90, Arc) against a level 82 enemy that hits with every damage type, once with the buff layer only (`+buffs`, the
rows reach the hit) and once with the aura effects (`+auras`, the rows also reach the defences and recovery): no buff, Purity of Fire,
Purity of Ice and Lightning, Purity of Fire on half the time, Discipline (Total Maximum Energy Shield), Warmth (Life regeneration, read by the leech model), each again
with a passive node of "Aura Skills have X% increased Magnitudes" and of "increased effect of Buffs on you", and the Presence radius of a
node with "increased Presence Area of Effect". Prints and records every row. The presence condition itself is a unit test
(tests/unit/test_aura_effects.py): no passive node of the client holds a presence condition, only a unique mod.
"""
import argparse
import json
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import aura_effects as aura_catalog, condition_keywords, leech as leech_catalog, skill_buffs, spirit_reservation  # noqa: E402
from pob2opt.combat import buffs, enemy_presets  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

WANT = ("aura_effect_+%", "buff_effect_on_self_+%", "presence_area_+%")
AURAS = {"purity_of_fire": ("PurityOfFirePlayer",), "purities": ("PurityOfFirePlayer", "PurityOfIcePlayer", "PurityOfLightningPlayer"),
         "discipline": ("DisciplinePlayer",), "warmth": ("WarmthPlayer",)}


def pick_nodes(sc):
    out = {}
    for g, n in sorted(sc.passives.items(), key=lambda kv: str(kv[0])):
        if not isinstance(n, dict) or "stats" not in n:
            continue
        for stat, value in n["stats"]:
            if stat in WANT and value > 0 and len(n["stats"]) == 1 and len(out.setdefault(stat, [])) < 1:
                out[stat].append((g, value))
    return out


def summary(o):
    if o.status != "scored":
        return {"status": o.status, "reasons": list(o.reasons)}
    d = o.as_dict()
    s = d["survival"]
    return {"status": o.status, "dps": d["dps"], "rule": d["rule"], "resistances": s["resistances"], "energy_shield": s["energy_shield"],
            "life": s["life"], "ehp": s["ehp"], "recovery": {k: v for k, v in (s.get("recovery") or {}).items() if k.endswith("_per_s")},
            "auras": d.get("auras")}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    snaps = {"buffs": skill_buffs.capture(install, tools), "spirit": spirit_reservation.capture(install, tools),
             "leech": leech_catalog.capture(install, tools), "conditions": condition_keywords.capture(install, tools),
             "auras": aura_catalog.capture(install, tools)}
    base = {**ref.HASHES, **ref.V4_HASHES, **{k: content_hash(v) for k, v in snaps.items()}}
    del base["item_quality"]
    scorers = {"buffs": cs.from_client(install, tools, {k: v for k, v in base.items() if k != "auras"}, supports="v4", passives="v4", round3=True),
               "auras": cs.from_client(install, tools, base, supports="v4", passives="v4", round3=True)}
    enemy = cs.profile(enemy_presets.natural(scorers["auras"].monsters, scorers["auras"].rules, 82),
                       {"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    node = {s: e[0] for s, e in pick_nodes(scorers["auras"]).items() if e}

    def build(skills=(), nodes=(), **kw):
        return cs.Build("Witch", 90, "ArcPlayer", 20, rewards="all", nodes=tuple(nodes), enemy_level=82,
                        buffs=tuple(buffs.BuffSkill(x, 20) for x in skills), **kw)
    cases = [("none", build())] + [(k, build(v)) for k, v in AURAS.items()]
    cases.append(("purity_of_fire_half_uptime", cs.Build("Witch", 90, "ArcPlayer", 20, rewards="all", enemy_level=82,
                                                         buffs=(buffs.BuffSkill("PurityOfFirePlayer", 20, uptime=0.5),))))
    for stat, key in (("aura_effect_+%", "aura_magnitude_node"), ("buff_effect_on_self_+%", "effect_on_self_node")):
        if stat in node:
            cases += [(f"purities_{key}", build(AURAS["purities"], (int(node[stat][0]),))),
                      (f"discipline_{key}", build(AURAS["discipline"], (int(node[stat][0]),)))]
    if "presence_area_+%" in node:
        cases.append(("presence_area_node", build(nodes=(int(node["presence_area_+%"][0]),))))
    rows = {"nodes": {s: [str(g), v] for s, (g, v) in node.items()}, "snapshots": {k: content_hash(v) for k, v in snaps.items()}}
    for name, b in cases:
        rows[name] = {k: summary(sc.score(b, enemy)) for k, sc in scorers.items()}
        a = rows[name]["auras"]
        print(name, a["status"], a.get("resistances"), a.get("energy_shield"), a.get("ehp"), "| buffs only:", rows[name]["buffs"].get("ehp"),
              (a.get("auras") or {}).get("presence", {}).get("metres"))
    if args.json:
        args.json.write_text(json.dumps({"build": {"class": "Witch", "level": 90, "skill": "ArcPlayer", "enemy_level": 82},
                                         "rules": {k: sc.rule for k, sc in scorers.items()}, "rows": rows}, indent=1, sort_keys=True,
                                        default=str) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
