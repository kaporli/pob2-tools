"""Real-client run of the opt-in enemy debuff score (#378): every stat the coverage map counts as modeled has to move the score.

    python scripts/check_debuffs_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot snapshot.json --json FILE

For each claimed stat the script takes a client mod or passive node that carries it, scores a build without and with it (`score_debuffs`,
round 3 on) and records both. The prerequisites of a stat (an Armour Break for an Armour Break duration) are declared
rows, the same in both runs. Each support the snapshot reads is scored on a skill it can support, and each skill that holds one of the stats
is scored once. A claim that moves nothing ends the run with exit code 1. The snapshot is written by
`python -m pob2opt.catalog.debuffs --out`. Takes about five minutes.
"""
import argparse
import json
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import debuffs as catalog  # noqa: E402
from pob2opt.combat import debuffs as model  # noqa: E402
from pob2opt.combat import enemy_presets, support_eligibility  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

MACE = "Metadata/Items/Weapons/OneHandWeapons/OneHandMaces/FourOneHandMace1"
SHIELD = "Metadata/Items/Armours/Shields/FourShieldStr1"
ATTACK, SPELL = "MeleeMacePlayer", "FireballPlayer"
RESISTANCES = tuple((t, 40) for t in ("chaos", "cold", "fire", "lightning"))
ADDED = [("declared", f"{s}_added_{t}_damage", v) for t in ("cold", "fire", "lightning", "chaos") for s, v in (("minimum", 40), ("maximum", 60))]
BREAK, EXPOSE = ("apply_X_armour_break_on_hit", 400), ("base_inflict_fire_exposure_on_hit_%_chance", 60)
# Rows a role needs before it can do anything.
NEEDS = (("break_pct_crushed", [("chance_to_crush_on_hit_%", 50)]), ("break_flat", []), ("break_pct", []), ("break", [BREAK]), ("sunder", [BREAK]),
         ("demolish", [BREAK]), ("exposure_on_break", [BREAK]), ("exposure_extra_cold", [("base_inflict_cold_exposure_on_hit_%_chance", 60)]),
         ("exposure_effect", [EXPOSE]), ("exposure_extra", [EXPOSE]), ("intimidate_effect", [("chance_to_intimidate_on_hit_%", 50)]),
         ("blind_effect", [("global_chance_to_blind_on_hit_%", 50)]), ("blind_duration", [("global_chance_to_blind_on_hit_%", 10)]))


def needs(stat):
    if stat in model.STATE_STATS:
        return [BREAK]
    role = catalog.VOCAB.get(stat, ("",))[0]
    return next((rows for prefix, rows in NEEDS if role.startswith(prefix)), [])


def carriers(sc, stat, limit=12):
    """[("mod", id) or ("node", graph id)] that hold the stat, the ones with the fewest stats first."""
    mods = [(len(e["stats"]), "mod", m) for m, e in sc.gear.items() if isinstance(e, dict) and any(k[0] == stat for k, _ in e.get("stats", ()))]
    nodes = [(len(n["stats"]), "node", g) for g, n in sc.passives.items() if isinstance(n, dict) and any(s == stat for s, _ in n.get("stats", ()))]
    return [c[1:] for c in sorted(mods, key=str)[:limit] + sorted(nodes, key=str)[:limit]]


def scorer(install, tools, snap, **kw):
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH, "debuffs": content_hash(snap)}
    del hashes["item_quality"]
    return cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True, **kw)


def rows_of(out):
    d = out.as_dict()
    return {k: d[k] for k in ("status", "reasons", "dps", "hit_dps", "survival", "debuffs", "states", "consumed", "skipped", "coverage", "digest")}


def run(sc, enemy):
    top = lambda m: [hi for _, (lo, hi) in sc.gear[m]["stats"]]  # noqa: E731
    snap = sc.debuffs

    def build(skill, mods=(), nodes=(), supports=(), level=20):
        weapon = {"slot": "Weapon 1", "base_id": MACE, "mods": [{"mod_id": m, "values": top(m)} for m in mods]}
        return cs.Build("Warrior", 90, skill, level, items=(weapon, {"slot": "Weapon 2", "base_id": SHIELD, "mods": []}), nodes=tuple(nodes),
                        supports=tuple(supports), rewards=None)

    def pair(stat, one, two, rows):
        s = model.Scenario("rare", tuple(("declared", *r) for r in rows), frozenset(model.CONDITIONS))
        a, b = sc.score_debuffs(one, enemy, s), sc.score_debuffs(two, enemy, s)
        if a.status != "scored" or b.status != "scored":
            return {"status": "refused", "reasons": list(a.reasons or b.reasons)}
        ttd = [x.survival["time_to_death"] if x.survival else None for x in (a, b)]
        used = any(c[1] == stat for c in b.consumed)
        return {"status": "scored", "dps": [str(a.dps), str(b.dps)], "time_to_death": ttd, "consumed": used,
                "moved": a.dps != b.dps or ttd[0] != ttd[1], "digest": b.digest}

    out = {"stats": {}, "supports": {}, "skills": {}}
    for stat in {**model.claims(), **model.declared_claims()}:
        best = {"status": "no carrier"}
        for kind, cid in carriers(sc, stat):
            for skill in (ATTACK, SPELL):
                with_ = build(skill, mods=[cid]) if kind == "mod" else build(skill, nodes=[int(cid)])
                try:
                    got = {"carrier": f"{kind} {cid}", "skill": skill, **pair(stat, build(skill), with_, needs(stat))}
                except (ValueError, KeyError) as exc:
                    got = {"carrier": f"{kind} {cid}", "skill": skill, "status": "error", "reasons": [str(exc)]}
                if best["status"] == "no carrier" or got.get("moved"):
                    best = got
                if got.get("moved"):
                    break
            if best.get("moved"):
                break
        out["stats"][stat] = best
    for sid, entry in snap["supports"].items():
        skill = next((k for k in (ATTACK, SPELL, "AncestralCryPlayer") if not entry["allowed"]
                      or support_eligibility.matches(entry["allowed"], set(sc.replay.skill_tags(k)))), None)
        if skill is None:
            out["supports"][sid] = {"status": "no skill"}
            continue
        try:
            out["supports"][sid] = {"skill": skill, **pair("", build(skill), build(skill, supports=[(sid, 1)]), [BREAK, EXPOSE, ("global_chance_to_blind_on_hit_%", 50)])}
        except (ValueError, KeyError) as exc:
            out["supports"][sid] = {"skill": skill, "status": "error", "reasons": [str(exc)]}
    for effect in sorted({r["effect_id"] for r in snap["skills"]}):
        got = sc.score_debuffs(build(effect), enemy, model.Scenario("rare"))
        out["skills"][effect] = rows_of(got)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--snapshot", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    snap = json.loads(args.snapshot.read_text(encoding="utf-8"))
    sc = scorer(args.install.resolve(), args.tools.resolve(), snap)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    enemy = replace(enemy, enemy=replace(enemy.enemy, resistances=RESISTANCES))
    out = run(sc, enemy)
    still = [k for k, v in out["stats"].items() if not v.get("moved")]
    for stat, v in out["stats"].items():
        print("moved" if v.get("moved") else "STILL", stat, v.get("carrier", ""), v.get("skill", ""), v["status"], *v.get("reasons", ()))
    for sid, v in out["supports"].items():
        print("support", sid, v.get("skill", ""), v["status"], v.get("moved"), *v.get("reasons", ()))
    for effect, v in out["skills"].items():
        print("skill", effect, v["status"], [c[1] for c in v["consumed"]], *v["reasons"][:1])
    print(len(out["stats"]) - len(still), "of", len(out["stats"]), "claimed stats move the score")
    if args.json:
        args.json.write_text(json.dumps({"build": {"class": "Warrior", "level": 90, "skills": [ATTACK, SPELL], "enemy_level": 82, "rarity": "rare",
                                                   "resistances": dict(RESISTANCES)}, "pins": dict(sc.pins), **out},
                                        indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 1 if still else 0


if __name__ == "__main__":
    sys.exit(main())
