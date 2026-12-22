"""Dev run of the opt-in conversion and penetration model (#376) on the live client.

    python scripts/check_damage_conversion_score.py --install <PoE2 Steam dir> --tools <client tools> --json FILE

Scores a Witch (level 90, Arc 20: lightning damage) against a level 82 enemy with 40% elemental and 10% chaos resistance: bare, with one passive node for each kind of stat the model reads (the
first node of the tree whose stats are all of that kind), and with each admitted support that fits the skill. A stat with a condition
is scored with and without the condition declared (a count is declared as 1). Then a Ranger (level 90, Lightning Arrow and Ice Shot 20)
with a bow, bare and with weapon mods of the bow, among them a Soul Core. Last the cases with the enemy debuffs (`score_debuffs`, #378)
also on, two supports of one category, and an ignored negative resistance. Prints and records the dps and its share of the bare one.
"""
import argparse
import json
import re
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pob2-optimizer"))
from pob2opt.catalog import damage_conversion as dc, debuffs as debuff_catalog, socketables  # noqa: E402
from pob2opt.combat import debuffs, enemy_presets, modifiers  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

README = Path(__file__).resolve().parents[1] / "docs/evidence/P07/score-2e216b1/README.md"
SKILL = ("ArcPlayer", 20)
RESISTANCES = (("fire", 40), ("cold", 40), ("lightning", 40), ("chaos", 10))


def pins():
    found = {k.replace("-", "_"): v for k, v in re.findall(r"--([a-z-]+)-hash ([0-9a-f]{64})", README.read_text(encoding="utf-8"))}
    return {k: found[k] for k in cs.PIN_KEYS}


def nodes_by_kind(passives):
    """{(role, conditions): (graph id, stats)}: the first node, by id, that holds vocabulary stats of one kind only."""
    out = {}
    for g, node in sorted(((g, n) for g, n in passives.items() if isinstance(n, dict) and n.get("stats")), key=lambda kv: int(kv[0])):
        stats = [tuple(s[:2]) for s in node["stats"]]
        leaves = [leaf for s, _ in stats for leaf in dc.VOCAB.get(s, ())]
        if leaves and all(s in dc.VOCAB for s, _ in stats) and not any(x.tags or x.weapon or x.hand or x.weapon_skill for x in leaves):
            words = tuple(sorted({w for x in leaves for w in x.requires}))
            out.setdefault((leaves[0].role, leaves[0].dests, words), (int(g), stats))
    return out


def declared(words):
    """The build fields that declare the wordings: counts at 1, the others as conditions."""
    return {"conditions": frozenset(w for w in words if not modifiers.is_counted(w)), "counts": {w: 1 for w in words if modifiers.is_counted(w)}}


def row(score):
    d = score.as_dict()
    return {"status": d["status"], "dps": d.get("dps"), "rule": d.get("rule"), "reasons": list(d.get("reasons") or ())[:3]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    snapshot = dc.capture(install, tools)
    hashes = {**pins(), "damage_conversion": content_hash(snapshot), "debuffs": content_hash(debuff_catalog.capture(install, tools)),
              "socketables": content_hash(socketables.capture(install, tools))}
    rows = run(cs.from_client(install, tools, hashes), [(r["effect_id"], 1) for r in snapshot["supports"]])
    out = {"damage_conversion": hashes["damage_conversion"], "skills": len(snapshot["skills"]),
           "supports": sorted({r["effect_id"] for r in snapshot["supports"]}), "rows": rows}
    if args.json:
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8", newline="\n")
    return 0


def run(sc, supports):
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82, RESISTANCES), {"fire": 1}, F(1, 2), crit_chance=5, hit_rate=1)

    def score(**kw):
        return row(sc.score(cs.Build("Witch", 90, *SKILL, enemy_level=82, **kw), enemy))
    rows = {"bare": score()}
    bare = F(rows["bare"]["dps"])
    for (role, dests, requires), (g, stats) in sorted(nodes_by_kind(sc.passives).items(), key=str):
        name = f"node {g}: {stats}"
        rows[name] = score(nodes=(g,))
        if requires:
            rows[name + f" with {requires}"] = score(nodes=(g,), **declared(requires))
    for key in supports:
        rows[f"support {key[0]}"] = score(supports=(key,))
    share(rows, bare)
    rows.update(run_bow(sc, enemy))
    rows.update(run_both(sc))
    return rows


COSTED, BREAKER = ("SupportFirePenetrationPlayerTwo", 1), ("declared", "apply_X_armour_break_on_hit", 300)


def run_both(sc):
    """Fireball 20 of a Witch: penetration with a costed support of the debuff score and Armour Break; support categories; a negative
    resistance that is ignored."""
    def score(resistance, stats=False, supports=(), debuffed=True):
        foe = enemy_presets.natural(sc.monsters, sc.rules, 82, (("fire", resistance),))
        enemy = cs.profile(foe, {"fire": 1}, F(1, 2), crit_chance=5, hit_rate=1)
        build = cs.Build("Witch", 90, "FireballPlayer", 20, enemy_level=82, supports=supports, nodes=pen if stats else ())
        return row(sc.score_debuffs(build, enemy, debuffs.Scenario("rare", (BREAKER,))) if debuffed else sc.score(build, enemy))
    kinds = nodes_by_kind(sc.passives)
    pen = tuple(g for (role, dests, words), (g, _) in sorted(kinds.items(), key=str) if role == "pen" and "fire" in dests and not words)[:1]
    rows = {"Fireball bare": score(40, debuffed=False), "Fireball, Armour Break": score(40),
            f"Fireball, Armour Break, node {pen} of penetration": score(40, stats=True),
            "Fireball, Armour Break, Fire Penetration II": score(40, supports=(COSTED,)),
            f"Fireball, Armour Break, Fire Penetration II, node {pen}": score(40, stats=True, supports=(COSTED,)),
            "Fireball at -30%": score(-30, debuffed=False), "Fireball at -30%, Fire Penetration II": score(-30, supports=(COSTED,), debuffed=False),
            "Brutality I and II": score(40, supports=(("SupportBrutalityPlayer", 1), ("SupportBrutalityPlayerTwo", 1)), debuffed=False),
            "three Breach supports": score(40, supports=tuple((s, 1) for s in (
                "SupportEshsRadiancePlayer", "SupportTulsStillnessPlayer", "SupportXophsPyrePlayer")), debuffed=False)}
    share(rows, F(rows["Fireball bare"]["dps"]))
    return rows


def share(rows, bare):
    for name, r in rows.items():
        r["of_bare"] = round(float(F(r["dps"]) / bare), 4) if r["dps"] is not None else None
        print(name[:170], "|", r["status"], r["of_bare"], r["reasons"][:1])


BOW = "Metadata/Items/Weapons/TwoHandWeapons/Bows/FourBowVerisium8"  # has a chaos damage implicit
CORE = "Metadata/Items/SoulCores/SoulCoreElemental"
SHOCKED, IGNITED = ("against Shocked Enemies",), ("against Ignited Enemies",)
BOW_CASES = (("30% elemental penetration", "LocalElementalPenetrationUnique__1", 30, None, ()),
             ("physical gained as each element", "LocalPhysicalDamageAddedAsEachElementUnique__1", 100, None, ()),
             ("infinite lightning penetration", "UniqueLocalHitsInfinitePenLightningRes1", 1, None, ()),
             ("infinite lightning penetration, Shocked", "UniqueLocalHitsInfinitePenLightningRes1", 1, None, SHOCKED),
             ("Soul Core of 25% elemental penetration", CORE, 0, None, ()),
             ("Immolate", None, 0, "SupportImmolatePlayer", ()), ("Immolate, Ignited", None, 0, "SupportImmolatePlayer", IGNITED))


def run_bow(sc, enemy):
    out = {}
    for skill in ("LightningArrowPlayer", "IceShotPlayer"):
        def score(mod=None, value=0, support=None, words=()):
            bow = {"slot": "Weapon 1", "base_id": BOW, "mods": [{"mod_id": mod, "values": [value]}] if mod and mod != CORE else [],
                   **({"soul_cores": [CORE]} if mod == CORE else {})}
            return row(sc.score(cs.Build("Ranger", 90, skill, 20, enemy_level=82, items=(bow,), supports=((support, 1),) if support else (),
                                         **declared(words)), enemy))
        rows = {f"{skill} bare": score()}
        rows.update({f"{skill} {name}": score(*case) for name, *case in BOW_CASES})
        share(rows, F(rows[f"{skill} bare"]["dps"]))
        out.update(rows)
    return out


if __name__ == "__main__":
    sys.exit(main())
