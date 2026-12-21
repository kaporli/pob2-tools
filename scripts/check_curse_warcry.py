"""Run of the opt-in curse and warcry scores (#368) on the real client snapshots, with one sensitivity row per claimed stat.

    python scripts/check_curse_warcry.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/curses-warcries/real-score.json

Curses: a Witch with Fireball level 20 and each curse gem level 20. Warcries: a Monk
with a mace and each warcry level 20 against four rare enemies in range. Every mod, passive and support stat the coverage map claims as modeled
must change the result: from a passive node of the client that carries the stat when there is one, else as a declared row. A claimed stat that
changes nothing fails the script. Takes about three minutes.
"""
import argparse
import json
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import curse_warcry, skill_buffs  # noqa: E402
from pob2opt.combat import buffs, curses, enemy_presets, geometry, warcries  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

CURSES = ("FlammabilityPlayer", "ElementalWeaknessPlayer", "VulnerabilityPlayer", "EnfeeblePlayer", "TemporalChainsPlayer", "DespairPlayer")
WARCRIES = ("InfernalCryPlayer", "WhispersOfTheDamnedPlayer", "IntimidatePlayer", "FerociousRoarMetaPlayer", "WolfArcticHowlPlayer", "SeismicCryPlayer",
            "AncestralCryPlayer", "FortifyingCryPlayer")
VALUE = {"number_of_additional_curses_allowed": 1, "warcry_empowers_next_x_melee_attacks": 1, "curse_delay_+%": -50, "base_curse_delay_+%": -50}
FLAGS = ("curses_never_expire", "unique_no_curse_delay", "warcries_have_minimum_10_power", "warcries_bypass_cooldown")


def node_of(sc, stat):
    """The passive node (lowest graph id) with the fewest stats that carries `stat`, or None."""
    found = [(len(n["stats"]), int(g)) for g, n in sc.passives.items()
             if str(g).isdigit() and isinstance(n, dict) and "stats" in n and any(s == stat for s, _ in n["stats"])]
    return min(found)[1] if found else None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    snap, snap_b = curse_warcry.capture(install, tools), skill_buffs.capture(install, tools)
    hashes = {**ref.HASHES, **ref.V4_HASHES, "buffs": content_hash(snap_b), "curse_warcry": content_hash(snap)}
    del hashes["item_quality"]
    sc = cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    enemy = cs.EnemyProfile(enemy.name, enemy.enemy, enemy.hit, 30.0)  # a window of several curse durations
    out = {"pins": dict(sc.pins), "snapshot": content_hash(snap), "curses": {}, "warcries": {}, "sensitivity": {}}
    failed = []

    def caster(effects, nodes=(), supports=()):
        return cs.Build("Witch", 90, "FireballPlayer", 20, nodes=nodes, rewards=None, enemy_level=82,
                        buffs=tuple(buffs.BuffSkill(e, 20, supports) for e in effects))

    for eff in CURSES:
        got = sc.score_curses(caster((eff,)), enemy)
        d = got.as_dict()
        out["curses"][eff] = {"status": got.status, "reasons": d["reasons"], "without": str(sc.score(caster(()), enemy).dps), "always_up": str(got.community.dps),
                              "dps": d["dps"], "curse": d["curses"], "survival": d["survival"], "digest": d["digest"]}
        print(eff, got.status, *got.reasons, float(got.dps or 0), got.survival.get("time_to_death"))

    bases = {}
    for k, w in sc.replay._weapons.items():
        bases.setdefault(w["class_id"], k[0])
    items = ({"slot": "Weapon 1", "base_id": bases["One Hand Mace"], "mods": []},)

    def fighter(nodes=(), curse=()):
        return cs.Build("Monk", 90, "Melee1HMacePlayer", 20, items=items, nodes=nodes, rewards=None, enemy_level=82,
                        buffs=tuple(buffs.BuffSkill(e, 20) for e in curse))

    hit = sc.score_curses(fighter(curse=("VulnerabilityPlayer",)), enemy)  # Total Armour needs a physical hit
    out["curses"]["VulnerabilityPlayer on a mace hit"] = {"status": hit.status, "without": str(sc.score(fighter(), enemy).dps), "dps": hit.as_dict()["dps"],
                                                          "curse": hit.as_dict()["curses"], "digest": hit.digest}
    print("Vulnerability, mace", hit.status, *hit.reasons, float(sc.score(fighter(), enemy).dps), float(hit.dps or 0))

    layout = geometry.Layout(tuple(geometry.Place(f"e{i}", 5 * i + 5, 0, 1) for i in range(4)))
    rare = {f"e{i}": "rare" for i in range(4)}

    def cry(eff="InfernalCryPlayer", nodes=(), stats=(), rarities=rare):
        where = layout if rarities else None  # no rarities: no enemy in range
        return sc.score_warcry(fighter(nodes), enemy, warcries.Scenario((eff, 20), where, rarities, stats=stats))

    for eff in WARCRIES:
        got = cry(eff)
        d = got.as_dict()
        out["warcries"][eff] = {"status": got.status, "reasons": d["reasons"], "plain": str(got.community.dps), "empowered": d["empowered_dps"],
                                "dps": d["dps"], "warcry": d["warcry"], "digest": d["digest"]}
        print(eff, got.status, *got.reasons, float(got.community.dps), float(got.empowered_dps or 0), float(got.dps or 0))

    def key(o):
        d = o.as_dict()
        extra = [[c.get(k) for k in ("curse", "aura", "delay_ms", "duration_ms", "scale", "casts", "uptime", "left_out")] for c in d.get("curses", ())]
        return [d["status"], d["dps"], d.get("survival", {}).get("time_to_death"), extra]

    two = ("FlammabilityPlayer", "ElementalWeaknessPlayer")
    for stat in sorted(set(curses.claims()) - {"curse_ignores_curse_limit"}):  # read from worn mods, checked in the unit tests and below
        effects = two if stat == "number_of_additional_curses_allowed" else two[:1]
        node, row = node_of(sc, stat), (("declared", stat, VALUE.get(stat, 1 if stat in FLAGS else 50)),)
        # A duration changes the number of casts in steps: a window of 25 s has a step in reach of one node.
        foe = cs.EnemyProfile(enemy.name, enemy.enemy, enemy.hit, 25.0) if stat == "base_curse_duration_+%" else enemy
        before = sc.score_curses(caster(effects), foe)
        after = sc.score_curses(caster(effects, (node,)), foe) if node else sc.score_curses(caster(effects), foe, curses.Scenario(stats=row))
        out["sensitivity"][stat] = {"node": node, "declared": None if node else row[0][2], "before": key(before), "after": key(after)}
    for stat in sorted(warcries.claims()):
        node, row = node_of(sc, stat), (("declared", stat, VALUE.get(stat, 1 if stat in FLAGS else 50)),)
        # 28 Power is one step below three empowered attacks; the minimum Power is seen with no enemy in range.
        weak = ({} if stat == "warcries_have_minimum_10_power" else
                {"e0": "unique", "e1": "rare", "e2": "magic"} if stat == "warcry_monster_power_+%" else rare)
        before = cry(rarities=weak)
        after = cry(rarities=weak, nodes=(node,)) if node else cry(rarities=weak, stats=row)
        out["sensitivity"][stat] = {"node": node, "declared": None if node else row[0][2], "before": key(before), "after": key(after)}
    plain = sc.score_curses(caster(two[:1]), enemy)
    for sid, s in sorted(snap_b["supports"].items()):
        carried = sorted({st for x in s["sets"] for lv in x["levels"].values() for st in lv} | {st for x in s["sets"] for st in (*x["constants"], *x["implicit"])})
        for stat in sorted(set(carried) & set(curses.support_claims()[0])):
            lv = max(int(x) for y in s["sets"] for x in y["levels"]) if any(y["levels"] for y in s["sets"]) else 1
            effects = two if stat == "curse_ignores_curse_limit" else two[:1]
            before = plain if len(effects) == 1 else sc.score_curses(caster(effects), enemy)
            try:
                after = sc.score_curses(caster(effects, supports=((sid, lv),)), enemy)
            except ValueError as exc:
                out["sensitivity"][f"{stat} [{sid}]"] = {"refused": str(exc)}
                continue
            out["sensitivity"][f"{stat} [{sid}]"] = {"before": key(before), "after": key(after), "reasons": list(after.reasons)}
    for stat, r in out["sensitivity"].items():
        same = "refused" in r or r["before"][1:3] == r["after"][1:3] or r["after"][0] != "scored"
        same = same or stat.startswith(curses.AURA) and not all(c[1] for c in r["after"][3])
        print("SAME" if same else "ok  ", stat, r)
        if same:
            failed.append(stat)
    if args.json:
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8", newline="\n")
    if failed:
        raise SystemExit(f"claimed stats that change nothing: {failed}")


if __name__ == "__main__":
    main()
