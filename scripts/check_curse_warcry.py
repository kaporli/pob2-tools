"""Run of the opt-in curse and warcry scores (#368) on the real client snapshots, with one sensitivity row per claimed stat.

    python scripts/check_curse_warcry.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/curses-warcries/real-score.json

Curses: a Witch with Fireball level 20 and each curse gem level 20. Warcries: a Monk with a mace and each warcry level 20 against four rare enemies in range.
Marks: the mace hit and Ice Nova. Curses on the player: two map curses, monster curses and a reflected one. Every mod, passive, support and skill stat the
coverage map claims for these models as modeled must change the result: from a passive node of the client that carries the stat and from a worn client mod
that carries it, when there is one, else as a declared row. A claimed stat that changes nothing fails the script. Takes a few minutes.
"""
import argparse
import copy
import json
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coverage_map  # noqa: E402
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import curse_warcry, elemental_ailments, skill_buffs  # noqa: E402
from pob2opt.combat import buffs, curses, enemy_presets, geometry, marks, self_curses, warcries  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs, curse_warcry_score  # noqa: E402

CURSES = ("FlammabilityPlayer", "ElementalWeaknessPlayer", "VulnerabilityPlayer", "EnfeeblePlayer", "TemporalChainsPlayer", "DespairPlayer")
WARCRIES = ("InfernalCryPlayer", "WhispersOfTheDamnedPlayer", "IntimidatePlayer", "FerociousRoarMetaPlayer", "WolfArcticHowlPlayer", "SeismicCryPlayer",
            "AncestralCryPlayer", "FortifyingCryPlayer")
REFUSED = ("AncestralCryPlayer", "FortifyingCryPlayer")  # no `warcry_empowers_per_X_monster_power`
MARKS = ("SnipersMarkPlayer", "FreezingMarkPlayer", "VoltaicMarkPlayer", "AssassinsMarkPlayer", "BloodhoundsMarkPlayer")
VALUE = {"number_of_additional_curses_allowed": 1, "warcry_empowers_next_x_melee_attacks": 1, "curse_delay_+%": -50, "base_curse_delay_+%": -50,
         "curse_on_hit_level_flammability": 10, curses.CURSED_CHAOS: -20, self_curses.DURATION: -50, marks.ACCURACY: -50}
FLAGS = ("curses_never_expire", "unique_no_curse_delay", "warcries_have_minimum_10_power", "warcries_bypass_cooldown", marks.NO_CRIT, self_curses.UNAFFECTED,
         self_curses.IMMUNE, self_curses.ADDITIONAL, self_curses.REFLECTED, curses.CURSED_INTIMIDATED)
LATER = (curses.CURSED_TAKEN, curses.CURSED_CHAOS, curses.CURSED_INTIMIDATED, curses.PER_ENEMY_CURSE, *curses.SPELL_GAIN, *curses.ON_HIT)


def node_of(sc, stat):
    """The passive node (lowest graph id) with the fewest stats that carries `stat`, or None."""
    found = [(len(n["stats"]), int(g)) for g, n in sc.passives.items()
             if str(g).isdigit() and isinstance(n, dict) and "stats" in n and any(s == stat for s, _ in n["stats"])]
    return min(found)[1] if found else None


def mod_of(sc, stat):
    """The first client mod the gear index accepts that carries `stat` with a value other than 0, as a worn mod, or None."""
    for mod_id in sorted(sc.gear):
        entry = sc.gear[mod_id]
        if entry["granted"] or not any(s == stat and hi for s, (_, hi) in entry["stats"]):
            continue
        return {"mod_id": mod_id, "values": [hi for _, (_, hi) in entry["stats"]]}
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    snap, snap_b = curse_warcry.capture(install, tools), skill_buffs.capture(install, tools)
    hashes = {**ref.HASHES, **ref.V4_HASHES, "buffs": content_hash(snap_b), "curse_warcry": content_hash(snap),
              "elemental": content_hash(elemental_ailments.capture(install, tools))}
    del hashes["item_quality"]
    sc = cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    enemy = cs.EnemyProfile(enemy.name, enemy.enemy, enemy.hit, 30.0)  # a window of several curse durations
    out = {"pins": dict(sc.pins), "snapshot": content_hash(snap), "curses": {}, "warcries": {}, "marks": {}, "on_player": {}, "sensitivity": {}}
    failed = []

    bases = {}
    for k, w in sc.replay._weapons.items():
        bases.setdefault(w["class_id"], k[0])

    def armed(mod=None):
        return ({"slot": "Weapon 1", "base_id": bases["One Hand Mace"], "mods": [mod] if mod else []},)

    def caster(effects, nodes=(), supports=(), items=()):
        return cs.Build("Witch", 90, "FireballPlayer", 20, nodes=nodes, items=items, rewards=None, enemy_level=82,
                        buffs=tuple(buffs.BuffSkill(e, 20, supports) for e in effects))

    for eff in CURSES:
        got = sc.score_curses(caster((eff,)), enemy)
        d, forced = got.as_dict(), sc.score_curses(caster((eff,)), enemy, curses.Scenario(forced=True)).as_dict()
        out["curses"][eff] = {"status": got.status, "reasons": d["reasons"], "without": str(sc.score(caster(()), enemy).dps), "always_up": str(got.community.dps),
                              "dps": d["dps"], "curse": d["curses"], "survival": d["survival"], "digest": d["digest"],
                              "forced": {k: forced[k] for k in ("dps", "curses", "survival", "digest")}}
        print(eff, got.status, *got.reasons, "used" if got.curses[0]["used"] else "not used", float(got.without_dps), float(got.rotation_dps), float(got.dps),
              "forced time to death", forced["survival"]["time_to_death"], "from", got.survival["time_to_death"])
        if got.dps < max(got.without_dps, got.rotation_dps):
            failed.append(f"{eff}: the choice is not the best")

    def fighter(nodes=(), curse=(), items=armed()):
        return cs.Build("Monk", 90, "Melee1HMacePlayer", 20, items=items, nodes=nodes, rewards=None, enemy_level=82,
                        buffs=tuple(buffs.BuffSkill(e, 20) for e in curse))

    hit = sc.score_curses(fighter(curse=("VulnerabilityPlayer",)), enemy)  # Total Armour needs a physical hit
    out["curses"]["VulnerabilityPlayer on a mace hit"] = {"status": hit.status, "without": str(sc.score(fighter(), enemy).dps), "dps": hit.as_dict()["dps"],
                                                          "curse": hit.as_dict()["curses"], "digest": hit.digest}
    print("Vulnerability, mace", hit.status, *hit.reasons, float(sc.score(fighter(), enemy).dps), float(hit.dps or 0))
    if hit.status != "scored" or not hit.curses[0]["effects"].get("armour") or hit.dps <= sc.score(fighter(), enemy).dps:
        failed.append("Vulnerability on a mace hit")

    layout = geometry.Layout(tuple(geometry.Place(f"e{i}", 5 * i + 5, 0, 1) for i in range(4)))
    rare = {f"e{i}": "rare" for i in range(4)}

    def cry(eff="InfernalCryPlayer", nodes=(), stats=(), rarities=rare, mod=None, quality=0, forced=True, where=layout):
        """Forced: a number changes the rotation also when the warcry is not worth its use. Seismic Cry empowers a Slam."""
        where = where if rarities else None  # no rarities: no enemy in range
        build = fighter(nodes, items=armed(mod))
        return sc.score_warcry(replace(build, skill="SunderPlayer") if eff == "SeismicCryPlayer" else build, enemy,
                               warcries.Scenario((eff, 20, quality), where, rarities, stats=stats, heavy_stunned=True, forced=forced))

    for eff in WARCRIES:
        got = cry(eff)
        d = got.as_dict()
        out["warcries"][eff] = {"status": got.status, "reasons": d["reasons"], "plain": str(got.community.dps), "empowered": d["empowered_dps"],
                                "dps": d["dps"], "worth_a_use": cry(eff, forced=False).used, "quality_20": str(cry(eff, quality=20).dps), "warcry": d["warcry"], "digest": d["digest"]}
        print(eff, got.status, *got.reasons, float(got.community.dps), float(got.empowered_dps or 0), float(got.dps or 0))
        if (got.status != "scored") != (eff in REFUSED):
            failed.append(eff)
        if got.status != "scored":
            continue
        own, lone = snap["skills"][eff]["levels"]["20"]["stats"], geometry.Layout((geometry.Place("e0", 45, 0, 1),))
        cases = ({}, {"rarities": {e: "unique" for e in rare}}, {"rarities": {"e0": "normal"}}, {"rarities": {"e0": "unique"}, "where": lone})
        for stat, (_, why) in warcries.skill_claims(snap["skills"][eff]["types"], own)[1].items():
            if why not in warcries.DECLARED_REASONS:
                continue
            moved = []
            for new in (0, own[stat] // 2, own[stat] * 2, own[stat] + 30):  # each number of the skill changed in a copy of the snapshot
                other = copy.deepcopy(snap)
                other["skills"][eff]["levels"]["20"]["stats"][stat] = new
                plain_dps = [cry(eff, **c).dps for c in cases]
                sc.curse_warcry = other
                try:
                    moved.append(sum(a != b for a, b in zip(plain_dps, [cry(eff, **c).dps for c in cases])))
                finally:
                    sc.curse_warcry = snap
            out["warcries"][eff].setdefault("claimed_numbers", {})[stat] = moved
            if not any(moved):
                failed.append(f"{eff} {stat}")

    # What the snapshot adds for #329: the final aftershock damage of slams, quality, and the two warcries whose text empowers any Attack.
    if not snap["aftershock_final"] or [e for e in WARCRIES if snap["skills"][e]["any_attack"]] != ["WhispersOfTheDamnedPlayer", "FerociousRoarMetaPlayer"]:
        failed.append(f"aftershock_final or any_attack: {snap['aftershock_final']}")
    if not any(w.get("quality_20") not in (None, w["dps"]) for w in out["warcries"].values()):
        failed.append("no warcry gains from quality")
    bow = cs.Build("Ranger", 90, "LightningArrowPlayer", 20, rewards=None, enemy_level=82, items=({"slot": "Weapon 1", "base_id": bases["Bow"], "mods": []},))
    for eff, want in (("WhispersOfTheDamnedPlayer", "scored"), ("InfernalCryPlayer", "refused")):
        got = sc.score_warcry(bow, enemy, warcries.Scenario((eff, 20), layout, rare, forced=True))
        out["warcries"][f"{eff} on a bow attack"] = {"status": got.status, "reasons": list(got.reasons), "plain": str(got.community.dps), "dps": str(got.dps)}
        if got.status != want or got.community.status != "scored":
            failed.append(f"{eff} on a bow attack")

    def key(o):
        d = o.as_dict()
        extra = [[c.get(k) for k in ("curse", "aura", "delay_ms", "duration_ms", "scale", "casts", "uptime", "left_out")] for c in d.get("curses", ())]
        life = d.get("survival", {})
        return [d["status"], d["dps"], life.get("time_to_death"), extra, *([life["died_at_s"], life["life_left"]] if "life_left" in life else [])]

    two = ("FlammabilityPlayer", "ElementalWeaknessPlayer")
    def worn(stat, score):
        """The result with a client mod that carries the stat worn, against the same item without it."""
        mod = mod_of(sc, stat)
        if mod is None:
            return
        before, after = score(None), score(mod)
        out["sensitivity"][f"{stat} [worn {mod['mod_id']}]"] = {"values": mod["values"], "reasons": list(after.reasons), "before": key(before), "after": key(after),
                                                              "consumed": [list(c) for c in after.consumed if c[1] == stat]}

    for stat in sorted({*curses.claims(), "base_curse_delay_+%"} - set(LATER)):
        effects = two if stat in ("number_of_additional_curses_allowed", "curse_ignores_curse_limit") else two[:1]
        node, row = node_of(sc, stat), (("declared", stat, VALUE.get(stat, 1 if stat in FLAGS else 50)),)
        foe = cs.EnemyProfile(enemy.name, enemy.enemy, enemy.hit, 25.0) if stat == "base_curse_duration_+%" else enemy
        worn(stat, lambda mod, e=effects, f=foe: sc.score_curses(caster(e, items=armed(mod)), f))
        if node is None and stat == "curse_ignores_curse_limit":
            continue  # read by the curse limit of the buffs from the worn mod, not from a declared row
        # A duration changes the number of casts in steps: a window of 25 s has a step in reach of one node.
        before = sc.score_curses(caster(effects), foe)
        after = sc.score_curses(caster(effects, (node,)), foe) if node else sc.score_curses(caster(effects), foe, curses.Scenario(stats=row))
        out["sensitivity"][stat] = {"node": node, "declared": None if node else row[0][2], "before": key(before), "after": key(after)}
    for stat in sorted(set(warcries.claims(())[1]) - {"warcry_skill_area_of_effect_+%"}):
        node, row = node_of(sc, stat), (("declared", stat, VALUE.get(stat, 1 if stat in FLAGS else 50)),)
        # 28 Power is one step below three empowered attacks; the minimum Power is seen with no enemy in range.
        weak = ({} if stat == "warcries_have_minimum_10_power" else
                {"e0": "unique", "e1": "rare", "e2": "magic"} if stat == "warcry_monster_power_+%" else rare)
        worn(stat, lambda mod, w=weak: cry(rarities=w, mod=mod))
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
    # A bare caster never fills the bar of a level 82 monster: 50 times the damage stands for its gear (100 for the 4 seconds of Assassin's Mark).
    ice = cs.Build("Witch", 90, "IceNovaPlayer", 20, rewards=None, enemy_level=82, extra_more=((4900, None),))

    # The enemy's accuracy needs a player with evasion.
    light = tuple({"slot": slot, "base_id": max((b for b in sc.armour.values() if b["item_class"] == kind), key=lambda b: (b["evasion"], b["id"]))["id"], "mods": []}
                  for slot, kind in (("Body Armour", "Body Armour"), ("Helmet", "Helmet"), ("Gloves", "Gloves"), ("Boots", "Boots")))

    # Sniper's Mark pays for its use only with a high critical damage bonus: the rows of its stats stand on a mace hit with 600 more of it.
    crit = (curse_warcry_score.row("gear", "critical damage bonus", "CritMultiplier", "BASE", 600),)

    def mark(eff="SnipersMarkPlayer", stats=(), nodes=(), mod=None, base=None, rows=crit):
        b = replace(fighter(), rewards=None, extra_rows=rows) if base is None else base
        b = replace(b, nodes=tuple(nodes), items=(*armed(mod), *light) if base is None else b.items)
        return sc.score_mark(b, enemy, marks.Scenario((eff, 20), stats))

    shock = (("declared", "base_lightning_damage_can_electrocute", 1),)  # by itself lightning damage builds up no electrocute
    for eff in MARKS:
        got = (mark(eff, shock, base=replace(ice, skill="SparkPlayer")) if eff == "VoltaicMarkPlayer" else mark(eff, base={"SnipersMarkPlayer": None, "AssassinsMarkPlayer": replace(ice, extra_more=((9900, None),))}.get(eff, ice)))
        d = got.as_dict()
        out["marks"][eff] = {"status": got.status, "reasons": d["reasons"], "without": str(got.community.dps), "dps": d["dps"], "rotation_dps": d["rotation_dps"],
                             "used": got.used, "mark": d["mark"], "digest": d["digest"]}
        print(eff, got.status, *got.reasons, "used" if got.used else "not used", float(got.community.dps), float(got.rotation_dps or 0), float(got.dps or 0), *(f"{k} {float(got.mark.get(k) or 0):.3f}" for k in
              ("activations_per_cycle", "marked_s", "cycle_s", "buff_s")))
    bare = mark(rows=())
    out["marks"]["SnipersMarkPlayer, no added critical damage bonus"] = {"without": str(bare.community.dps), "rotation_dps": str(bare.rotation_dps),
                                                                         "dps": str(bare.dps), "used": bare.used, "digest": bare.digest}
    print("SnipersMarkPlayer, no added critical damage bonus", "used" if bare.used else "not used", float(bare.community.dps), float(bare.rotation_dps), float(bare.dps))
    failed += [f"{e}: not used" for e in MARKS[:4] if not out["marks"][e]["used"]]
    failed += [f"{e}: not activated" for e in MARKS[:4] if not F(out["marks"][e]["mark"].get("activations_per_cycle", 0)) > 0]
    for eff, stat in (("SnipersMarkPlayer", marks.CRIT_BONUS), ("SnipersMarkPlayer", marks.DURATION_BASE)):
        lv = sc.curse_warcry["skills"][eff]["levels"]["20"]["stats"]
        before, keep = mark(eff), lv[stat]
        lv[stat] = keep // 2
        out["sensitivity"][f"{stat} [{eff}]"] = {"before": key(before), "after": key(mark(eff))}
        lv[stat] = keep

    def cursed(stats=(), nodes=(), mod=None, own=()):
        told = () if own else (("MapModEnfeeble", 1, 30), ("MapModTemporalChains", 1, 30))
        told = tuple((e, max(int(x) for x in sc.curse_warcry["skills"][e]["levels"]), every) for e, _, every in told)
        return sc.score_cursed(caster(own, tuple(nodes), items=armed(mod)), enemy, self_curses.Scenario(told, stats))

    def monster(eff):
        lv = max(int(x) for x in sc.curse_warcry["skills"][eff]["levels"])
        return sc.score_cursed(caster((), items=armed()), enemy, self_curses.Scenario(((eff, lv, None),)))

    for name, got in (("MapModEnfeeble, MapModTemporalChains", cursed()),
                      ("ArchnemesisVulnerability", monster("ArchnemesisVulnerability")), ("ArchnemesisEnfeeble", monster("ArchnemesisEnfeeble")),
                      ("EnfeeblePlayer reflected", cursed(stats=(("declared", self_curses.REFLECTED, 1),), own=("EnfeeblePlayer",)))):
        d = got.as_dict()
        out["on_player"][name] = {"status": got.status, "reasons": d["reasons"], "without": str(got.community.dps), "dps": d["dps"], "curses": d["curses"],
                                  "survival": d["survival"], "digest": d["digest"]}
        print("on the player:", name, got.status, *got.reasons, float(got.community.dps), float(got.dps or 0))

    def on_target(stats=(), nodes=(), mod=None, own=("FlammabilityPlayer",)):
        return sc.score_curses(caster(own, tuple(nodes), items=armed(mod)), enemy, curses.Scenario(stats=stats))

    MORE = [(s, mark) for s in marks.claims(())[1]] + [(s, cursed) for s in self_curses.scenario_claims()]
    MORE += [(self_curses.REFLECTED, lambda **k: cursed(own=("EnfeeblePlayer",), **k))]
    MORE += [(s, on_target) for s in (curses.CURSED_TAKEN, curses.CURSED_INTIMIDATED, curses.PER_ENEMY_CURSE, *curses.SPELL_GAIN)]
    MORE += [(s, lambda **k: on_target(own=(), **k)) for s in curses.ON_HIT]
    chaos = ("declared", next(iter(curses.SPELL_GAIN)), 30)  # the chaos resistance needs chaos damage in the hit
    MORE += [(curses.CURSED_CHAOS, lambda stats=(), **k: on_target(stats=(chaos, *stats), **k))]
    for stat, score in MORE:
        node, value = node_of(sc, stat), VALUE.get(stat, 1 if stat in FLAGS else 50)
        worn(stat, lambda mod, f=score: f(mod=mod))
        before = score()
        after = score(nodes=(node,)) if node else score(stats=(("declared", stat, value),))
        out["sensitivity"][f"{stat} [{'node' if node else 'declared'}]"] = {"node": node, "declared": None if node else value, "before": key(before),
                                                                        "after": key(after), "reasons": list(after.reasons)}
    got = coverage_map.curse_warcry_claims(())
    claimed = set().union(*(set(got[i]) for i in (0, 2, 4)), marks.claims(())[1])  # the stats of every mark too, whatever number of marks is scored
    failed += [f"{s}: claimed and not tried" for s in sorted(claimed - {k.split(" [")[0] for k in out["sensitivity"]})]
    for stat, r in out["sensitivity"].items():
        same = "refused" in r or r["before"][1:3] + r["before"][4:] == r["after"][1:3] + r["after"][4:] or r["after"][0] != "scored"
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
