"""Dev run of the opt-in Spirit and reservation score (#351) on the real client snapshots.

    python scripts/check_spirit_score.py --install <PoE2 Steam dir> --tools <client tools> --json FILE

Scores a Witch (level 90, campaign Spirit 100) with Arc against a level 82 enemy: no reservation (the report is absent), one Herald, the
aura skills of the buff layer kept up, a build that reserves more than it has (refused), the same build with Spirit from passive nodes and
reservation efficiency from nodes (legal), and the efficiency kinds. Then runs every buff skill of the client through the buff layer
(`combat.buffs.resolve`) at its highest level and counts the statements it reads and those it lists as unread with the reason, and joins
each skill with what it reserves in the Spirit snapshot.
"""
import argparse
import json
import re
import sys
from collections import Counter
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import skill_buffs, spirit_reservation  # noqa: E402
from pob2opt.combat import buffs, enemy_presets, spirit  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

WANT = ("base_spirit", "spirit_+%", "base_spirit_reservation_efficiency_+%", "reservation_efficiency_+%_of_herald_skills",
        "reservation_efficiency_+%_of_companion_skills", "reservation_efficiency_+%")


def pick_nodes(sc):
    """Up to two passive nodes per wanted stat, lowest graph id first (the client's own nodes carry the values)."""
    out = {}
    for g, n in sorted(sc.passives.items(), key=lambda kv: str(kv[0])):
        if not isinstance(n, dict) or "stats" not in n:
            continue
        for stat, value in n["stats"]:
            if stat in WANT and len(out.setdefault(stat, [])) < 2:
                out[stat].append((g, value))
    return out


def summary(o):
    if o.status != "scored":
        return {"status": o.status, "reasons": list(o.reasons)}
    d = o.as_dict()
    return {"status": o.status, "dps": d["dps"], "coverage": d["coverage"], "rule": d["rule"], "spirit": d.get("spirit")}


def audit(snap, sr):
    """Every buff skill through the buff layer at its highest level: statements read, unread (by reason), rows, and its reservation."""
    out, reasons = [], Counter()
    for eff, sk in sorted(snap["skills"].items()):
        levels = [int(x) for st in sk["sets"] for x in st["levels"]]
        lv = max(levels) if levels else 1
        try:
            got = buffs.resolve(snap, (buffs.BuffSkill(eff, lv),), [], "Normal", None, ())
        except ValueError as exc:
            out.append({"effect": eff, "types": sk["types"], "refused": str(exc)})
            continue
        st = got.report[0]["statements"]
        why = Counter(re.sub(r"for \w+$", "for <stat>", s["why"]) for s in st if not s["read"] and s.get("why"))
        reasons.update(why)
        row = sr["effects"].get(eff)
        res = None
        if row is not None and not row["support"] and row["levels"]:
            res = row["levels"].get(str(lv), [None])[0]
        out.append({"effect": eff, "name": sk["name"], "types": sk["types"], "level": lv, "statements": len(st),
                    "read": sum(bool(s["read"]) for s in st), "rows": len(got.rows), "unread": sorted(why.items()),
                    "reserves_spirit": res})
    return out, dict(reasons.most_common())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    snap_b, snap_s = skill_buffs.capture(install, tools), spirit_reservation.capture(install, tools)
    hashes = {**ref.HASHES, **ref.V4_HASHES, "buffs": content_hash(snap_b), "spirit": content_hash(snap_s)}
    del hashes["item_quality"]
    sc = cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    picked = pick_nodes(sc)
    node = {s: int(e[0][0]) for s, e in picked.items() if e}

    def build(**kw):
        return cs.Build("Witch", 90, "ArcPlayer", 20, rewards="all", **kw)

    def heralds(n):
        return tuple(spirit.Reserve(x, 20) for x in ("HeraldOfIcePlayer", "HeraldOfThunderPlayer", "HeraldOfAshPlayer", "WitheringPresencePlayer")[:n])
    rows = {"nodes": {s: [[str(g), v] for g, v in e] for s, e in picked.items()}}
    cases = [("none", build()), ("one_herald", build(reservations=heralds(1))), ("four_reservations_refused", build(reservations=heralds(4))),
             ("buff_layer_auras", build(buffs=(buffs.BuffSkill("WitheringPresencePlayer", 20), buffs.BuffSkill("HeraldOfIcePlayer", 20),
                                              buffs.BuffSkill("WarBannerPlayer", 14)))),
             ("dialla_support", build(reservations=(spirit.Reserve("WitheringPresencePlayer", 20, (("SupportDiallasDesirePlayer", 1),)),)))]
    from pob2opt.catalog import minion_stats
    msnap = json.loads((Path(__file__).resolve().parents[1] / "docs" / "evidence" / "MINIONS" / "snapshot.json").read_text(encoding="utf-8"))
    sc.minions = minion_stats.load(msnap, content_hash(msnap))
    cases += [("skeletal_warriors_minion_model", build(reservations=(spirit.Reserve("SummonSkeletalWarriorsPlayer", 1),))),
              ("skeletal_warriors_5_minions", build(reservations=(spirit.Reserve("SummonSkeletalWarriorsPlayer", 1, minions=5),)))]
    for stat, key in (("base_spirit", "spirit_node"), ("reservation_efficiency_+%_of_herald_skills", "herald_efficiency_node")):
        if stat in node:
            cases.append((f"four_reservations_with_{key}", build(nodes=(node[stat],), reservations=heralds(4))))
    for name, b in cases:
        rows[name] = summary(sc.score(b, enemy))
        s = rows[name].get("spirit") or {}
        print(name, rows[name]["status"], rows[name].get("reasons", ""), (s.get("pool"), s.get("reserved")) if s else "")
    skills, reasons = audit(snap_b, snap_s)
    auras = [x for x in skills if "Aura" in x["types"]]
    rows["audit"] = {"skills": len(skills), "aura_skills": len(auras), "statements": sum(x.get("statements", 0) for x in skills),
                     "read": sum(x.get("read", 0) for x in skills), "unread_reasons": reasons,
                     "reserving_buff_skills": sum(x.get("reserves_spirit") is not None and x["reserves_spirit"] > 0 for x in skills),
                     "aura_skills_detail": auras}
    print("audit", {k: v for k, v in rows["audit"].items() if k != "aura_skills_detail"})
    if args.json:
        args.json.write_text(json.dumps({"build": {"class": "Witch", "level": 90, "skill": "ArcPlayer", "enemy_level": 82},
                                         "pins": dict(sc.pins), "rule": sc.rule, "rows": rows}, indent=1, sort_keys=True) + "\n",
                             encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
