"""Dev run of the opt-in elemental ailment score (#344) on the real client snapshots.

    python scripts/check_elemental_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot elemental.json --json FILE

The snapshot is written by `python -m pob2opt.catalog.elemental_ailments --out`. Scores a Witch with the passive nodes that carry
shock, chill and freeze stats against a level 82 enemy: the plain hit score, the elemental score of a lightning skill (shock),
of a cold skill (chill, freeze; also against a Rare enemy) and of a lightning skill with the declared stats that allow electrocute and
an Electrified Impale explosion, and what the enemy's hits inflict on the player. Then the second Shock and Chill of the client's notables, the two
skills whose hits consume a Freeze or Shock for damage, without and with one that another skill supplies, and socketed cores. Writes the rows with coverage before and after the stats are counted read, and the survival effect.
"""
import argparse
import json
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import elemental_ailments as cat, socketables  # noqa: E402
from pob2opt.combat import elemental as em  # noqa: E402
from pob2opt.combat import enemy_presets  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

WANT = ("shock_effect_+%", "shock_chance_+%", "chill_effect_+%", "hit_damage_freeze_multiplier_+%", "freeze_duration_+%",
        "ailment_chance_+%", "shock_duration_+%", "chill_duration_+%", "non_damaging_ailment_effect_+%", "ailment_effect_+%",
        "base_debuff_slow_magnitude_+%", "ailment_threshold_+%", "add_%_maximum_energy_shield_to_ailment_threshold", "freeze_threshold_+%",
        "base_slow_potency_+%", "shocked_effect_on_self_+%", "chill_effectiveness_on_self_+%")
CASES = (("lightning_shock", "ArcPlayer", ()),
         ("cold_chill_freeze", "FrostboltPlayer", ()),
         ("cold_chill_freeze_rare", "FrostboltPlayer", ()),
         ("lightning_electrocute", "ArcPlayer", (("declared", "all_damage_can_electrocute", 1), ("declared", "electrocuted_enemy_damage_taken_+%", 10),
                                                  ("declared", "hit_damage_electrocute_multiplier_+%", 50))))
SECOND_SHOCK, SECOND_CHILL = 2857, 61985   # graph ids of the notables with a second Shock and a second Chill
SOCKETED = "base_elemental_status_ailment_duration_+%"


def with_core(sc, stat):
    """(armour item with a core that carries `stat`, nodes that open Bonded stats, "socketed" or "bonded"), the first by id, or None."""
    soc = sc.gear.socketables
    for core in sorted(soc.cores):
        for base, cls in sorted(soc.bases.items()):
            if cls not in ("Helmet", "Body Armour", "Gloves", "Boots") or soc.max_sockets(base) < 1:
                continue
            for row in soc.rows_for(core, cls):
                for key in ("stats", "bonded"):
                    if any(s == stat for s, _ in row[key]):
                        gate = tuple(sorted(soc.gate_nodes))[:1] if key == "bonded" else ()
                        return {"slot": cls, "base_id": base, "mods": (), "soul_cores": (core,)}, gate, key
    return None


def more_cases(sc, nodes):
    """(name, build, scenario) of the rules only some builds have."""
    def of(skill, own=(), items=(), cls="Witch", asc=None):
        return cs.Build(cls, 90, skill, 20, nodes=tuple(sorted({*nodes, *own})), items=items, rewards=None, ascendancy=asc)

    def on(level=82, **kw):
        return em.Scenario(enemy_level=level, **kw)
    staff = next(w["base_id"] for w in sc.weapons if w["class_id"] == "Warstaff")
    slam = replace(of("GlacialCascadePlayer", items=({"slot": "Weapon 1", "base_id": staff, "mods": ()},)), part=2)   # the part that consumes
    out = [("second_shock", of("ArcPlayer", (SECOND_SHOCK,), cls="Sorceress", asc="Sorceress1"), on()),
           ("second_chill", of("FrostboltPlayer", (SECOND_CHILL,), cls="Sorceress", asc="Sorceress1"), on(20)),   # a level the hit can chill
           ("consume_shock_own", of("LightningConduitPlayer"), on()),
           ("consume_shock_supplied", of("LightningConduitPlayer"), on(supplied=(("shock", 1, 40),))),
           ("consume_freeze_own", slam, on()), ("consume_freeze_supplied", slam, on(supplied=(("freeze", F(1, 5)),)))]
    got = with_core(sc, SOCKETED)
    if got:
        item, gate, key = got
        out += [("core_none", of("ArcPlayer", gate, ({**item, "soul_cores": ()},)), on()), (f"core_{key}", of("ArcPlayer", gate, (item,)), on())]
    return out


def pick_nodes(sc):
    """Up to two passive nodes per wanted stat (lowest graph id first): the client's own nodes carry the values."""
    out = {}
    for g, n in sorted(sc.passives.items(), key=lambda kv: str(kv[0])):
        if not isinstance(n, dict) or "stats" not in n:
            continue
        for stat, value in n["stats"]:
            if stat in WANT and len(out.setdefault(stat, [])) < 2:
                out[stat].append((g, value))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--snapshot", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    snap = json.loads(args.snapshot.read_text(encoding="utf-8"))
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH,
              "elemental": cat.content_hash(snap), "socketables": cat.content_hash(socketables.capture(args.install.resolve(), args.tools.resolve()))}
    del hashes["item_quality"]
    sc = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes, supports="v4", passives="v4", round3=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    picked = pick_nodes(sc)
    nodes = tuple(sorted({int(g) for v in picked.values() for g, _ in v}))
    rows = {"nodes": {s: [[str(g), v] for g, v in e] for s, e in picked.items()}}
    cases = [(name, cs.Build("Witch", 90, skill, 20, nodes=nodes, rewards=None), em.Scenario(
        enemy_level=82, stats=declared, rarity="rare" if name.endswith("rare") else "normal",
        impale_explosions=(("declared stored Impale damage", 2000, F(1, 2)),) if "electrocute" in name else ())) for name, skill, declared in CASES]
    for name, build, scenario in cases + more_cases(sc, nodes):
        plain = sc.score(build, enemy)
        if plain.status != "scored":
            rows[name] = {"status": plain.status, "reasons": list(plain.reasons)}
            print(name, plain.status, plain.reasons)
            continue
        out = sc.score_elemental(build, enemy, scenario)
        d = out.as_dict()
        rows[name] = {"status": out.status, "reasons": d["reasons"], "hit_dps": d["hit_dps"], "dps": d["dps"],
                      "coverage_before": str(plain.coverage), "coverage": d["coverage"], "moved": d["moved"],
                      "consumed": d["consumed"], "skipped": d["skipped"], "not_modelled": d["not_modelled"],
                      "effects": d["effects"], "survival": d["survival"], "community_survival": plain.survival,
                      "ailments": {k: {x: v for x, v in e.items() if x in (
                          "applies", "chance_per_hit", "magnitude_percent", "duration_s", "uptime", "buildup_per_hit_percent", "events_per_s", "source_average",
                          "time_to_fill_s", "downtime", "damage_taken_multiplier", "action_speed_factor", "stacking", "maximum_percent",
                          "consumed_by_hits", "consuming_hits", "reason")}
                                   for k, e in d["ailments"].items()},
                      "taken": d["taken"], "digest": d["digest"], "rule": d["rule"]}
        print(name, out.status, out.reasons, float(plain.dps), "->", float(out.dps or 0), "coverage", float(plain.coverage), "->",
              float(out.coverage), {k: v for k, v in d["effects"].items() if k != "downtime_basis"},
              "player", {k: out.taken[k] if k in ("damage_taken_multiplier", "player_output_factor") else out.taken[k]["applies"]
                         for k in ("shock", "chill", "freeze", "damage_taken_multiplier", "player_output_factor")} if out.taken else None)
    if args.json:
        args.json.write_text(json.dumps({"build": {"class": "Witch", "level": 90, "nodes": list(nodes), "enemy_level": 82},
                                          "pins": dict(sc.pins), "rows": rows}, indent=1, sort_keys=True) + "\n",
                             encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
