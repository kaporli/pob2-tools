"""Run of the opt-in recovery model (#332, #352, #354) through `ClientScorer` on the real client snapshots.

    python scripts/check_sustain_score.py --install <PoE2 Steam dir> --tools <client tools> [--json FILE]

Scores a level 90 Witch (Arc) with a body armour, Life and Mana flasks and a charm. Then, for every stat `combat.sustain.claims()` counts as
modeled, it adds the first client item mod or passive node that carries the stat, declares the stat's condition, and scores again with the
stat's own rows left out (the control). `timeline`: the hits-to-die timeline or the survival itself differs; `uptime`: the
flask uptimes `score_uptime` weights its conditions with, or its averaged survival, differ; `report`: only a reported number does; `same`: nothing differs. The echo of the stats read is not compared. Stats that no item mod or node carries are listed, not judged.
Last it runs `score_uptime` with a few conditional stats and reports the uptimes and the averaged survival. Exits 1 when the base build or any stat
is refused, or a stat changes only the report or nothing.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import sustain as cat  # noqa: E402
from pob2opt.combat import enemy_presets, flasks, incoming, sustain, uptime  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

BODY = "Metadata/Items/Armours/BodyArmours/FourBodyInt1"
RING = "Metadata/Items/Rings/FourRing1"
UPTIME_STATS = ("life_regeneration_rate_+%_while_moving", "life_regeneration_rate_+%_while_stationary",
                "life_regeneration_rate_+%_if_used_life_flask_in_past_8_seconds", "recover_%_maximum_life_on_kill_if_used_life_flask_in_past_8_seconds")


def carriers(sc, stat):
    """((kind, id, [values]), ...) of the item mods and passive nodes that hold the stat, most plain first."""
    out = [("mod", m, [hi or lo for _, (lo, hi) in row["stats"]]) for m, row in sc.gear.items() if any(s == stat for s, _ in row["stats"])]
    out += [("node", g, None) for g, node in sc.passives.items() if any(s == stat for s, _ in node.get("stats", ()))]
    return sorted(out, key=lambda c: (c[0] != "mod", len(c[2] or ()), str(c[1])))


def outcome(sc):
    """(what decides the survival, the reported numbers without the echo of the stats read)."""
    plain = cs.ClientScorer._plain(sc.survival)
    recovery = plain.pop("recovery", {})

    def strip(x):
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items() if k not in ("read", "flags", "unread")}
        return [strip(v) for v in x] if isinstance(x, list) else x
    flask = strip(plain.pop("flasks", {}))
    text = lambda x: json.dumps(x, sort_keys=True, default=str)  # noqa: E731
    return text([plain, recovery.get("timeline")]), text([strip(recovery), flask])


def load(install, tools):
    """The scorer with the sustain, uptime, socketables and item property opt-ins on the live client snapshots."""
    from pob2opt.catalog import charge_sources, item_properties, socketables
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH,
              "sustain": content_hash(cat.capture(install, tools)), "uptime": content_hash(charge_sources.capture(install, tools)),
              "socketables": content_hash(socketables.capture(install, tools)), "item_properties": content_hash(item_properties.capture(install, tools))}
    return cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True)


# Rows every build of the check holds, so that a stat acting on another has something to act on (raw stats, not client values).
COMPANIONS = [("base_life_regeneration_rate_per_minute", 600), ("mana_regeneration_rate_+%", 50), ("life_regeneration_rate_+%", 50),
              ("base_life_leech_from_all_spell_damage_permyriad", 300), ("recover_%_maximum_life_on_kill", 1),  ("damage_taken_goes_to_life_over_4_seconds_%", 10), ("num_charm_slots", 3)]


def hits(sc, natural):
    """Enemy hits a stat is tried against: ones it outlives, with short and long pauses between them, and ones that reach Low Life or kill."""
    for scale, rate, window in ((20, 2.0, 9.1), (60, 1.0, 5.1), (45, 0.35, 14.0), (150, 0.4, 7.4), (100, 1.0, 12.0), (260, 0.15, 11.0), (320, 0.15, 11.0), (120, 0.15, 19.0), (30, 2.0, 25.0)):
        damage = tuple((t, scale * n // 10) for t, n in (("physical", 10), ("fire", 4), ("cold", 4), ("lightning", 4), ("chaos", 1)))
        yield cs.EnemyProfile(f"hit of {scale}", natural.enemy, incoming.Hit(damage, natural.stats.accuracy, 5, sc.rules.monster_crit_bonus, (), 0, rate), window)


def counts_check(sc, enemies):
    """{"changed", "same", "no_carrier"} of the stats of `combat.equipment_counts`: a build that carries the stat, scored with the counts the
    gear and gems fix and without them. Hit stats on Damage per second, the others on the survival or the
    build's totals (Intelligence shows in the maximum Mana)."""
    from pob2opt.combat import equipment_counts as ec
    colours = sc.gear.itemprops.gem_colours
    plain = cs.Build("Witch", 90, "ArcPlayer", 20, rewards=None, resistance_penalty=0, enemy_level=82)
    usable = {c: [] for c in ec.COLOURS}
    for effect in sorted(colours):  # supports the scorer takes on this skill (not one that stops crits), five of a colour
        c, probe = colours[effect], {}
        if len(usable.get(c, range(5))) < 5 and sc._score(cs.replace(plain, supports=((effect, 1),)), enemies[0], probe).status == "scored" and probe["crit_pct"]:
            usable[c].append((effect, 1))
    result, extend = {"changed": [], "same": [], "refused": [], "no_carrier": []}, ec.extend
    best = lambda st: sorted((c for c in carriers(sc, st) if c[0] == "mod" and len(c[2]) == 1), key=lambda c: c[2])  # noqa: E731
    resist, wise = best("base_resist_all_elements_%")[-3:], best("additional_intelligence")[-1]
    single = {e: next(c for c in carriers(sc, f"base_{e}_damage_resistance_%") if c[0] == "mod") for e in ec.RESIST_ITEM}
    for stat, (status, _, _) in ec.claims().items():
        if status == "partial":
            continue
        found = carriers(sc, stat)
        if not found:
            result["no_carrier"].append(stat)
            continue
        colour = next((c for c, words in ((1, ("red", "fire")), (2, ("green", "lightning")), (3, ("blue", "cold"))) if any(w in stat for w in words)), 1)
        kind, i, values = found[0]
        one = single[next((e for e in single if f"with_a_{e}_resistance" in stat), "lightning")]
        items = [{"slot": "Body Armour", "base_id": BODY, "mods": [{"mod_id": one[1], "values": one[2]}], "unique": True},
                 {"slot": "Ring 1", "base_id": RING, "mods": [{"mod_id": i, "values": values}] if kind == "mod" else []}]
        if stat.startswith("intelligence"):  # 2% of a bare character's Intelligence rounds to nothing
            items.append({"slot": "Ring 2", "base_id": RING, "mods": [{"mod_id": wise[1], "values": wise[2]}]})
        if stat.startswith(("maximum_", "additional_maximum_")):  # the maximum shows on capped resistances
            items += [{"slot": s, "base_id": RING, "mods": [{"mod_id": m, "values": v} for _, m, v in resist]}
                      for s in ("Ring 2", "Amulet", "Belt")]
        build = cs.replace(plain, supports=tuple(usable[colour]), items=tuple(items), nodes=() if kind == "mod" else (i,))
        try:
            held, bare = {}, {}
            on = sc._score(build, enemies[0], held)
            ec.extend = lambda b, g, conditions, counts: (conditions, counts)
            off = sc._score(build, enemies[0], bare)
        finally:
            ec.extend = extend
        if on.status != "scored":
            result["refused"].append([stat, i, list(on.reasons)[:2]])
            continue
        result["changed" if (on.dps, outcome(on), held["totals"]) != (off.dps, outcome(off), bare["totals"]) else "same"].append([stat, kind, i])
    return result


def run(sc, out=None):
    import dataclasses
    natural = enemy_presets.natural(sc.monsters, sc.rules, 82)
    enemies = list(hits(sc, natural))
    counted = counts_check(sc, enemies)
    print("equipment counts", {k: len(v) for k, v in counted.items()}, counted["same"], counted["refused"], counted["no_carrier"])
    plain = sc.raw_stats
    sc.raw_stats = lambda build: plain(build) + [("check", s, v) for s, v in COMPANIONS]
    sc.leech_scenario = dataclasses.replace(sc.leech_scenario, kill_rate=0.5)
    base_of = lambda kind, name="": next(b["id"] for b in sc.flasks.bases.values() if b["kind"] == kind and name in b["name"])  # noqa: E731
    worn = tuple(flasks.from_mods(sc.flasks, b, ()) for b in (base_of("life"), base_of("mana"), base_of("charm", "Ruby"), base_of("charm", "Sapphire")))
    worn = worn[:2] + tuple(dataclasses.replace(w, stats=w.stats + (("charm_recover_X_life_when_used", 40),)) for w in worn[2:])
    scenario = flasks.Scenario(kill_rate=2.0, events=tuple((t, 2.0) for t in sorted(set(flasks.TRIGGERS.values()))) + (("corpse", 0.2),))
    es = max((c for c in carriers(sc, "base_maximum_energy_shield") if c[0] == "mod" and len(c[2]) == 1), key=lambda c: c[2])
    best = lambda stat: max((c for c in carriers(sc, stat) if c[0] == "mod" and len(c[2]) == 1), key=lambda c: c[2])  # noqa: E731
    armour, fire = best("base_physical_damage_reduction_rating"), best("base_fire_damage_resistance_%")
    core = next(k for k, c in sc.gear.socketables.cores.items() if c["name"] == "Iron Rune")

    def averaged(extra, wording, drop):
        got = score(extra, wording, drop, method="uptime")
        return got.flasks["uptime"], {k: got.sustain["average_survival"]["recovery"][k] for k in ("life_per_s", "timeline")}

    def score(extra, wording, drop=None, enemy=enemies[0], method="score"):
        corrupted = wording == cat.ALL_CORRUPTED
        items = [{"slot": "Body Armour", "base_id": BODY, "mods": [{"mod_id": m, "values": v} for _, m, v in (es, armour)], "soul_cores": [core] * (wording == cat.SOCKETS), "corrupted": corrupted},
                 {"slot": "Ring 1", "base_id": RING, "mods": [{"mod_id": fire[1], "values": fire[2]}], "corrupted": corrupted}]
        nodes = []
        for kind, i, values in extra:
            if kind == "mod":
                items[0 if wording == cat.SOCKETS else 1]["mods"].append({"mod_id": i, "values": values})
            else:
                nodes.append(i)
        named = {wording} - {""} - set(cat.STATIC)
        build = cs.Build("Witch", 90, "ArcPlayer", 20, rewards=None, nodes=tuple(nodes), items=tuple(items), conditions=frozenset(named),
                         counts={w: 3 for w in named if w.lower().startswith(("per ", "for each ", "for every "))}, flasks=worn, flask_scenario=scenario,
                         enemy_level=82,
                         resistance_penalty=0, flask_active=0.5)
        saved = {id(t): dict(t) for t in (cat.VOCAB, cat.FLASK_GLOBAL)}
        try:
            for t in (cat.VOCAB, cat.FLASK_GLOBAL):
                t.pop(drop, None)
            return sc.score(build, enemy) if method == "score" else sc.score_uptime(build, enemy, uptime.Scenario(
                kill_rate=2.0, duration_s=30, declared={w: (0.5, "check") for w in named if w.startswith("while at maximum")}))
        finally:
            for t in (cat.VOCAB, cat.FLASK_GLOBAL):
                t.clear()
                t.update(saved[id(t)])

    base = score((), "")
    print("base", base.status, base.reasons, base.rule)
    result = {"timeline": [], "uptime": [], "report": [], "same": [], "refused": [], "no_carrier": []}
    for stat, (status, _, _) in sorted(sustain.claims().items()):
        if status == "partial" or stat not in {**cat.VOCAB, **cat.FLASK_GLOBAL}:
            continue
        wording = {**cat.VOCAB, **cat.FLASK_GLOBAL}[stat][2]
        found = carriers(sc, stat)
        if not found:
            result["no_carrier"].append(stat)
            continue
        seen = "same"
        for enemy in enemies:
            on, off = score(found[:1], wording, enemy=enemy), score(found[:1], wording, drop=stat, enemy=enemy)
            if on.status != "scored":
                result["refused"].append([stat, found[0][1], list(on.reasons)[:2]])
                seen = None
                break
            (t1, r1), (t2, r2) = outcome(on), outcome(off)
            seen = "timeline" if t1 != t2 else "report" if r1 != r2 and seen == "same" else seen
            if seen == "timeline":
                break
        if seen in ("report", "same"):  # an effect time or an event `score_uptime` derives
            on, off = (averaged(found[:1], wording, drop=d) for d in (None, stat))
            seen = "uptime" if on != off else seen
        if seen:
            result[seen].append([stat, found[0][0], found[0][1]])
    print({k: len(v) for k, v in result.items()})
    for k in ("uptime", "report", "same", "refused", "no_carrier"):
        print(k, *result[k], sep="\n  ")
    items = [{"slot": "Body Armour", "base_id": BODY, "mods": []}]
    nodes = [c[0][1] for c in (carriers(sc, s) for s in UPTIME_STATS) if c and c[0][0] == "node"]
    b = cs.Build("Witch", 90, "ArcPlayer", 20, rewards=None, nodes=tuple(nodes), items=tuple(items), flasks=worn, enemy_level=82)
    up = sc.score_uptime(b, enemies[0], uptime.Scenario(kill_rate=1.0, moving_share=0.5, duration_s=30))
    result["equipment_counts"] = counted
    result["average"] = {"nodes": nodes, "reasons": list(up.reasons), "weights": (up.sustain or {}).get("weights"),
                        "life_per_s": (((up.sustain or {}).get("average_survival") or {}).get("recovery") or {}).get("life_per_s")}
    print("average", result["average"])
    if out:
        out.write_text(json.dumps({"pins": dict(sc.pins), "rule": base.rule, **result}, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 1 if counted["same"] or counted["refused"] or result["same"] or result["report"] or result["refused"] or base.status != "scored" or up.reasons else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    return run(load(args.install.resolve(), args.tools.resolve()), args.json)


if __name__ == "__main__":
    sys.exit(main())
