"""Score a character export with the client scorer, before and after the #311 importer and engine options. Development tool.

Builds the scorer once (about two minutes), imports the character (`scripts/chayula_import.py`) and scores each attack skill the
engine has a hit rule for:

  before   Weapon 1 and the armour slots only, no jewels, no supports, no dual wield, no derived Low Life
  after    both weapons (alternating strikes), jewels, supports the catalog holds, Low Life derived from the worn mod
  eclipse  the after build weighted by its Eclipse uptime for the declared Darkness inputs (`--declared`)

The enemy is the P09 model's first workload enemy. Results go to --out as JSON and stay outside the repository.

Usage (PYTHONPATH="pob2-optimizer;scripts"): python scripts/chayula_run.py CHARACTER.json --out RUN.json \
           [--declared '{"shroud_on_cooldown": true, "chaos_hits_per_s": 2}']
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer"), str(ROOT / "scripts")]

import chayula_import as ci  # noqa: E402
import p09_reference_run as rr  # noqa: E402
from pob2opt.catalog import darkness as darkness_catalog  # noqa: E402
from pob2opt.combat import darkness as dk  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs, eclipse_score as es, workloads  # noqa: E402

SKILLS = {"Dagger Stab": "MeleeDaggerDaggerPlayer", "Ethereal Knives": "EtherealKnivesPlayer", "Whirling Blades": "WhirlingBladesPlayer"}
# Scenario choices (none is a game value): Shroud on cooldown, chaos hits and Engulf explosions per second, Ambushing attacks per
# second outside Eclipse. Impales per second is the hook for the Impale model (#314) and is left out.
DECLARED = {"shroud_on_cooldown": True, "chaos_hits_per_s": 2.0, "engulfed_explosions_per_s": 1.0, "ambush_attacks_per_s": 0.2}


def make_scorer(install, tools, darkness_hash):
    hashes = {**rr.HASHES, **rr.V4_HASHES, "charges": rr.CHARGES_HASH, "mages_legacy": rr.MAGES_LEGACY_HASH, "darkness": darkness_hash}
    return cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True)


def row(score):
    if score.status != "scored":
        return {"status": score.status, "reasons": list(score.reasons)}
    return {"status": "scored", "dps": float(score.dps), "rate": float(score.rate), "average_hit": float(score.average_hit),
            "hit_pct": score.hit_pct, "coverage": float(score.coverage), "units": [len(score.applied), len(score.unapplied),
                                                                                  len(score.refused)],
            "ehp": score.survival["ehp"], "life": score.survival["life"], "energy_shield": score.survival["energy_shield"],
            "armour": score.survival["armour"], "evasion": score.survival["evasion"], "rule": score.rule}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("character", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--declared", default=json.dumps(DECLARED))
    ap.add_argument("--tools", type=Path, default=Path(os.environ.get("LOCALAPPDATA", "")) / "pob2-chayula-audit" / "client-v1")
    ap.add_argument("--install", type=Path, default=ci.INSTALL)
    args = ap.parse_args(argv)
    char = json.loads(args.character.read_text(encoding="utf-8"))
    digest = content_hash(darkness_catalog.capture(args.install, args.tools))
    scorer = make_scorer(args.install, args.tools, digest)
    names = ci.Names(args.install, args.tools)
    data = workloads.load_data(*(rr._pair(rr.MODEL / f) for f in ("monster_stats.json", "monster_varieties.json")))
    enemy = workloads.enemy_profile(workloads.WORKLOADS[0], data, scorer.rules)
    after = ci.import_character(char, scorer, names)
    before = ci.import_character(char, scorer, names, off_hand=False, jewels=False)
    common = dict(class_name=after["class_name"], level=after["level"], ascendancy=after["ascendancy"], choices=after["choices"],
                  nodes=after["nodes"])
    groups = {g["skill"]: g for g in after["groups"]}
    declared = dk.Declared(**json.loads(args.declared))
    out = {"darkness_snapshot": digest, "declared": json.loads(args.declared), "skills": {}}
    for name, effect in SKILLS.items():
        g = groups[name]
        kw = dict(skill=effect, skill_level=g["level"], supports=tuple(g["supports"]))
        b_before = cs.Build(items=tuple(before["items"]), **common, **kw)
        b_after = cs.Build(items=tuple(after["items"]), jewels=after["jewels"], hands=after["hands"],
                           derive_weapon_neutrals=True, derive_low_life=True, **common, **kw)
        entry = {"effect": effect, "level": g["level"], "supports_applied": [list(s) for s in g["supports"]],
                 "supports_refused": g["refused"], "before": row(scorer.score(b_before, enemy)), "after": row(scorer.score(b_after, enemy))}
        if name == "Dagger Stab":
            entry["no_low_life"] = row(scorer.score(cs.Build(**{**b_after.__dict__, "derive_low_life": False}), enemy))
            result = scorer.score_eclipse(b_after, enemy, es.EclipseScenario(17, declared, extra_stats=after["extra_stats"]))
            entry["eclipse"] = result.as_dict()
            sweep = {}
            for g_per_s in (5, 10, 20, 40, 50):
                d = dk.Declared(**{**json.loads(args.declared), "impales_per_s": g_per_s, "shroud_on_cooldown": False,
                                   "chaos_hits_per_s": 0.0, "engulfed_explosions_per_s": 0.0})
                sweep[str(g_per_s)] = scorer.score_eclipse(b_after, enemy, es.EclipseScenario(17, d, extra_stats=after["extra_stats"])).as_dict()["eclipse"]["uptime"]
            entry["uptime_by_impales_hook_per_s"] = sweep
        out["skills"][name] = entry
    out["import"] = {"items": after["item_listing"], "jewels": after["jewel_listing"], "groups": after["groups"]}
    args.out.write_text(json.dumps(out, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8", newline="\n")
    for name, e in out["skills"].items():
        print(name, {k: (e[k].get("dps"), e[k].get("coverage")) for k in ("before", "after")})


if __name__ == "__main__":
    main()
