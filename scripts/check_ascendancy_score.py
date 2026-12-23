"""Dev run of the opt-in ascendancy and keystone rules (#381) on the real client snapshots: does each stat change the score?

    python scripts/check_ascendancy_score.py --install <PoE2 Steam dir> --tools <client tools> [--json FILE]

Every node that holds a stat of `combat.ascendancy.VOCAB` is allocated on synthetic level 90 builds (an attack, a spell with a focus, a
Storm spell) in Normal armour with resistances near the cap, against a level 82 enemy and a weak, slow one that both hit with every damage
type. First one node at a time, then, for the stats still without effect, with every such node of its ascendancy, then on builds of Energy
Shield or Evasion only with low resistances. Then every item mod, jewel mod and augment line that holds one of them, on Ring 2, in a
jewel socket or in a socket of a worn piece. Each stat is hidden from the rules and the build scored again: the difference is what that
stat alone does. A stat is left alone after its first difference. One that no build changes is printed as DEAD: it must not be claimed as
modeled. The builds are made from the client tables, not from a character.
"""
import argparse
import json
import re
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import ascendancy_rules, socketables  # noqa: E402
from pob2opt.combat import ascendancy as A, enemy_presets  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

KEYS = ("dps", "ehp", "time_to_death")
PHYLACTERY_NODE = 17788
ETERNAL_NODE = 28431  # Life cannot change while there is Energy Shield


def mod_of(sc, stat):
    """The (mod id, values) with the highest roll of one stat among the client's item mods."""
    found = [(max(m["stats"][0][1]), key) for key, m in sc.gear.items() if len(m["stats"]) == 1 and m["stats"][0][0] == stat]
    if not found:
        raise ValueError("no mod with only " + stat)
    top, key = max(found)
    return {"mod_id": key, "values": [top]}


def base_of(sc, item_class, key):
    rows = [b for b in sc.armour.values() if b["item_class"] == item_class]
    return max(rows, key=lambda b: (min(b[k] for k in key), sum(b[k] for k in key), b["id"]))["id"]


def jewel_of(sc, index, keys=None):
    """A rare jewel with one of the affixes `keys` (default: increased Energy Shield, Armour or Evasion), in the Phylactery."""
    for base in sorted(index.bases):
        for key, m in sorted(index.items()):
            if key in keys if keys else [s for s, _ in m["stats"]] in (["maximum_energy_shield_+%"], ["evasion_rating_+%"], ["physical_damage_reduction_rating_+%"]):
                jewel = {"node": PHYLACTERY_NODE, "base_id": base, "rarity": "Rare", "mods": [{"mod_id": key, "values": [max(v) for _, v in m["stats"]]}]}
                from pob2opt.catalog import jewels
                try:
                    jewels.resolve((jewel,), index, sc.passives, (PHYLACTERY_NODE,))
                    return jewel
                except ValueError:
                    continue
    raise ValueError("no jewel affix")


def first(candidates, build, sc, enemy, extend):
    """The first candidate the scorer accepts: extend(build, candidate) is scored."""
    for c in candidates:
        got = extend(build, c)
        if sc.score(got, enemy).status == "scored":
            return got
    raise ValueError("no candidate is accepted")


def builds(sc, snap, enemy):
    from dataclasses import replace
    soc = sc.gear.socketables

    def worn(body=("evasion", "energy_shield"), rest=("armour", "evasion")):
        items = [{"slot": s, "base_id": base_of(sc, s, rest), "mods": []} for s in ("Helmet", "Gloves", "Boots")]
        items.append({"slot": "Body Armour", "base_id": base_of(sc, "Body Armour", body), "mods": []})
        items[0]["mods"] = [mod_of(sc, "base_maximum_mana"), mod_of(sc, "base_cold_damage_resistance_%")]
        items[1]["mods"] = [mod_of(sc, "base_maximum_life"), mod_of(sc, "base_lightning_damage_resistance_%")]
        items[2]["mods"] = [mod_of(sc, "base_fire_damage_resistance_%"), mod_of(sc, "base_maximum_fire_damage_resistance_%")]
        ring = next(b for b in sorted(b for b, c in soc.bases.items() if c == "Ring"))
        items += [{"slot": f"Ring {n}", "base_id": ring, "mods": [mod_of(sc, s) for s in stats]} for n, stats in (
            (1, ("base_fire_damage_resistance_%", "base_chaos_damage_resistance_%")), (2, ("base_maximum_life", "base_cold_damage_resistance_%")))]
        return items

    def cores(build, core):
        return replace(build, items=tuple({**it, "soul_cores": [core]} if it["slot"] == "Helmet" else it for it in build.items))
    counts = {"Red Support Gem Socketed": 9, "Green Support Gem Socketed": 9, "Blue Support Gem Socketed": 9, A.HITS_TO_KILL: 4}
    common = dict(level=90, rewards="all", enemy_level=82, distance=8, counts=counts, resistance_penalty=0, conditions=frozenset({"while on Low Life"}))
    plain = {**common, "conditions": frozenset()}
    focus = {"slot": "Weapon 2", "base_id": base_of(sc, "Focus", ("energy_shield",)), "mods": [mod_of(sc, "base_maximum_mana")]}
    spell = cs.Build("Witch", skill="ArcPlayer", skill_level=20, items=tuple(worn() + [focus]), **plain)
    storm = cs.Build("Druid", skill="ThunderstormPlayer", skill_level=20, items=tuple(worn(("armour", "evasion"))), **common)
    maces = [w["base_id"] for w in sorted(sc.weapons, key=lambda w: -w["damage_max"]) if w["class_id"] == "One Hand Mace"]
    attack = cs.Build("Warrior", skill="MeleeMaceMacePlayer", skill_level=20, items=tuple(worn(("armour", "energy_shield"))), **common)
    accuracy = mod_of(sc, "local_accuracy_rating")
    attack = first(maces, attack, sc, enemy, lambda b, m: replace(b, items=b.items + ({"slot": "Weapon 1", "base_id": m, "mods": [accuracy]},)))
    out = {"attack": attack, "spell": spell, "storm": storm}
    idols = set(snap["idols"])
    for name, b in out.items():
        b = first([c for c in sorted(soc.cores) if c not in idols], b, sc, enemy, cores)
        for colour in A.COLOURS:
            b = first([k for k in sorted(sc.replay._supports) if snap["support_colours"].get(k[0]) == colour], b, sc, enemy,
                      lambda x, k: replace(x, supports=x.supports + (k,)))
        out[name] = b
    fire = mod_of(sc, "base_fire_damage_resistance_%")  # kept on the Boots only, so that fire resistance is below its maximum

    def bare(items):
        return [{**it, "mods": [m for m in it["mods"] if m != fire]} if it["slot"].startswith("Ring") else it for it in items]
    one = {name: replace(spell, items=tuple({**it, "soul_cores": [first_core(sc, soc, idols, spell, enemy, cores)]} if it["slot"] == "Helmet" else it
                                            for it in bare(worn((name,), (name,)))), resistance_penalty=-60, counts={}) for name in ("energy_shield", "evasion")}
    return out, one


def more_builds(sc, made, single):
    """Builds for the mods that need another weapon, a high chance to evade, or Life that Energy Shield protects."""
    from dataclasses import replace
    maul = next(w["base_id"] for w in sorted(sc.weapons, key=lambda w: -w["damage_max"]) if w["class_id"] == "Two Hand Mace")
    evasion = [mod_of(sc, "base_evasion_rating"), mod_of(sc, "evasion_rating_+%")]
    return {"maul": swap(made["attack"], "Weapon 1", {"base_id": maul}),
            "evader": swap(single["evasion"], "Ring 1", {"mods": evasion}),
            "eternal": replace(single["energy_shield"], nodes=(ETERNAL_NODE,))}


def swap(build, slot, change):
    from dataclasses import replace
    return replace(build, items=tuple({**it, **change} if it["slot"] == slot else it for it in build.items))


def first_core(sc, soc, idols, build, enemy, cores):
    got = first([c for c in sorted(soc.cores) if c not in idols], build, sc, enemy, cores)
    return next(it["soul_cores"][0] for it in got.items if it.get("soul_cores"))


SLOTS = ("Ring 2", "Helmet", "Gloves", "Boots", "Body Armour", "Weapon 1", "Weapon 2")


def holders(sc, stats):
    """(label, stat, build -> build or None) for every item mod, jewel mod and augment line that holds one of the stats."""
    from dataclasses import replace
    soc, gate = sc.gear.socketables, tuple(sorted(sc.gear.socketables.gate_nodes))[:1]

    def ring(mod):
        return lambda b: swap(b, "Ring 2", {"mods": [*next(it for it in b.items if it["slot"] == "Ring 2")["mods"], mod]})
    for key, m in sorted(sc.gear.items()):
        for stat in {s for s, _ in m["stats"]} & stats:
            mod = {"mod_id": key, "values": [max(v) for _, v in m["stats"]]}
            yield f"item mod {key}", stat, ring(mod)
    for key, m in sorted(sc.replay.jewel_index.items()):
        for stat in {s for s, _ in m["stats"]} & stats:
            try:
                jewel = jewel_of(sc, sc.replay.jewel_index, [key])
            except ValueError:
                yield f"jewel mod {key}", stat, None
                continue
            yield f"jewel mod {key}", stat, lambda b, j=jewel: replace(b, nodes=(*b.nodes, PHYLACTERY_NODE), jewels=(j,))
    for core, c in sorted(soc.cores.items()):
        for part, nodes in (("stats", ()), ("bonded", gate)):
            for stat in {s for r in c["rows"] for s, _ in r[part]} & stats:
                def extend(b, core=core, stat=stat, part=part, nodes=nodes):
                    for it in b.items:
                        cls = soc.bases.get(it["base_id"])
                        if cls and it["slot"] in SLOTS and any(s == stat for r in soc.rows_for(core, cls) for s, _ in r[part]):
                            return replace(swap(b, it["slot"], {"soul_cores": [core]}), nodes=(*b.nodes, *nodes))
                    return None
                yield f"augment {part} {core}", stat, extend


def bonded_gate(sc, build, enemy):
    """The numbers of a build with a Bonded line in its Body Armour, without and with the node of `ascendancy.GATE`."""
    from dataclasses import replace
    soc = sc.gear.socketables
    for core, c in sorted(soc.cores.items()):
        if not any(s in ("base_maximum_life", "maximum_life_+%", "maximum_energy_shield_+%") for r in c["rows"] for s, _ in r["bonded"]):
            continue
        b = replace(swap(build, "Body Armour", {"soul_cores": [core]}), resistance_penalty=-60)
        try:
            got = [sc.score(replace(b, nodes=n), enemy) for n in ((), tuple(sorted(soc.gate_nodes))[:1])]
        except ValueError:
            continue
        if all(numbers(o) for o in got) and differs(*got):
            return {"augment": core, "without": numbers(got[0]), "with": numbers(got[1]), "unread_with": sorted({u[1] for u in got[1].refused})}
    raise ValueError("no Bonded line changes the build")


def numbers(o):
    if o.status != "scored":
        return None
    s = o.survival
    return {"dps": round(float(o.dps), 6), "ehp": s["ehp"], "time_to_death": s["time_to_death"], "coverage": round(float(o.coverage), 6)}


def differs(a, b):
    a, b = numbers(a), numbers(b)
    return bool(a and b) and any(a[k] != b[k] for k in KEYS)


def main(argv=None):
    from dataclasses import replace
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    snap = ascendancy_rules.capture(install, tools)
    hashes = {**ref.HASHES, **ref.V4_HASHES, "ascendancy": content_hash(snap), "socketables": content_hash(socketables.capture(install, tools))}
    sc = cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True)
    shares = {"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": F(2, 5)}
    enemies = {"strong": cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), shares, F(1, 2), crit_chance=5, hit_rate=1 / 0.7),
               "weak": cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 40), shares, F(1, 2), crit_chance=5, hit_rate=0.3, window_s=60.0)}
    made, single = builds(sc, snap, enemies["strong"])
    jewel = jewel_of(sc, sc.replay.jewel_index)
    known, rows, alive, sources = A._KNOWN, {}, {}, {}
    # Small Passives with increased maximum Life, for the rule on their effect
    small = tuple(g for g in snap["small_passives"] if g in sc.passives and [s for s, _ in sc.passives[g]["stats"]] == ["maximum_life_+%"])[:3]
    nodes = {g: n for g, n in sorted(sc.passives.items(), key=lambda kv: str(kv[0])) if any(s in known for s, _ in n["stats"])}
    groups = {}
    for g, n in nodes.items():
        m = re.match(r"Ascendancy([A-Za-z]+\d)", str(n.get("id", "")))
        if m:
            groups.setdefault(m.group(1), []).append(g)

    def score(build, enemy, hidden=frozenset()):
        A._KNOWN = known - hidden
        try:
            return sc.score(build, enemy)
        finally:
            A._KNOWN = known

    def ablate(label, graphs, wanted, used=made):
        for bname, b in used.items():
            b = replace(b, nodes=small + tuple(graphs), jewels=(jewel,) if PHYLACTERY_NODE in graphs else ())
            for ename, enemy in enemies.items():
                wanted = [s for s in wanted if s not in alive]
                if not wanted:
                    return
                on = score(b, enemy)
                entry = {"off": numbers(score(b, enemy, known)), "on": numbers(on)}
                if entry["on"] is None:
                    entry["reasons"] = list(on.reasons)
                else:
                    for stat in wanted:
                        without = numbers(score(b, enemy, frozenset({stat})))
                        delta = {k: [without[k], entry["on"][k]] for k in KEYS if without and without[k] != entry["on"][k]}
                        if delta:
                            entry.setdefault("without_stat", {})[stat] = delta
                            alive.setdefault(stat, f"{label} {bname} {ename}")
                if "without_stat" in entry or "reasons" in entry:
                    rows.setdefault(label, {})[f"{bname} {ename}"] = entry
    for g, n in nodes.items():
        ablate(f"node {g}", (g,), [s for s, _ in n["stats"] if s in known])
    for name, graphs in groups.items():
        left = [s for g in graphs for s, _ in nodes[g]["stats"] if s in known and s not in alive]
        if left:
            ablate(f"group {name}", graphs, left)
    for g, n in nodes.items():
        left = [s for s, _ in n["stats"] if s in known and s not in alive]
        if left:
            ablate(f"node {g}", (g,), left, single)
    claimed = {*A.claims(), *A.declared_claims()}
    # small hits, for the small share that bypasses Energy Shield: the pool is counted in whole hits
    enemies["small"] = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 5), shares, F(1, 2), crit_chance=5, hit_rate=1, window_s=60.0)
    every = {**made, **single, **more_builds(sc, made, single)}
    unclaimed = set()  # labels of the mods whose stat is only partial
    for label, stat, extend in holders(sc, known):
        if stat not in claimed:
            unclaimed.add(f"{label} {stat}")
        if extend is None:
            sources[f"{label} {stat}"] = "refused: no jewel the scorer accepts can hold it"
            continue
        sources[f"{label} {stat}"] = None
        for bname, b in every.items():
            b = extend(b)
            hit = next((e for e, enemy in enemies.items() if b is not None and differs(score(b, enemy, frozenset({stat})), score(b, enemy))), None)
            if hit:
                sources[f"{label} {stat}"] = f"{bname} {hit}"
                break
    bonded = bonded_gate(sc, made["spell"], enemies["strong"])
    print("bonded gate:", bonded)
    dead = sorted(s for s in known if s not in alive)
    for s in sorted(known):
        print(("DEAD " if s in dead else "ok   ") + s, alive.get(s, ""))
    for label, got in sorted(sources.items()):
        print("ok   " if got else "DEAD ", label, got or "")
    bad = [s for s in dead if s in claimed] + [label for label, got in sources.items() if not got and label not in unclaimed]
    if args.json:
        args.json.write_text(json.dumps({"schema": "ascendancy-score-audit/1", "rule": sc.rule, "snapshot": content_hash(snap), "alive": alive, "dead": dead,
                                         "claimed_without_effect": bad, "mods": sources, "bonded_gate": bonded, "scores": rows}, indent=1, sort_keys=True, default=str) + "\n",
                             encoding="utf-8", newline="\n")
    print("claimed without effect:", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
