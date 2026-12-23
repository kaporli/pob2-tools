"""Which gems and grants the scorer moves with a gem level, on the real client snapshots (#373).

    python scripts/check_gem_levels.py --install <PoE2 Steam dir> --tools <client tools> --json FILE

For every active and meta gem: the score of a level 90 character with the gem as the main skill (or as a buff skill beside a spell) at
gem level 19 and with +1, through `ClientScorer.score_gems`. A gem counts when the damage per second or the survival number changes.
Per level stat of the build and of a support: the gems its tags reach, and those of them that count. Per grant (node, base item, item
mod): whether a build that holds the source scores the granted skill at the level the client gives it, and whether that level moves
the score. Weapons are plain bases of a class the skill allows.
A gem that only counts with the open skills snapshot (#391) is an "open skill": a second opt-in, tried when nothing else counts.
Gems a player cannot get are left out (`left_out`, rule in `gem_reach_facts.py`).
Per stat a real mod or node carries: a build with that source against the same build without it (`sources`).
Per level support: a gem it fits, with the support and without it, beside the other supports its count stats need (`support_sources`)."""
import argparse
import json
import sys
from collections import Counter
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gem_reach_facts  # noqa: E402
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import aura_effects, deployables, gem_levels, open_skills as open_catalog, skill_buffs, socketables, spirit_reservation  # noqa: E402
from pob2opt.combat import enemy_presets, gem_levels as gl  # noqa: E402
from pob2opt.combat.buffs import BuffSkill  # noqa: E402
from pob2opt.combat.open_skills import Open  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

CLASS, LEVEL, GEM = "Witch", 90, 19
HOSTS = ("FireballPlayer", "EssenceDrainPlayer", "ArcPlayer", "CometPlayer")  # one spell per damage type, beside a buff skill
AMULET, RING = "Metadata/Items/Amulets/FourAmulet1", "Metadata/Items/Rings/FourRing1"


def scorer(install, tools):
    """A scorer with the deployables, buffs, spirit, aura effects and gem levels snapshots, pinned to the live client."""
    snaps = {**{k: v for k, v in deployables.captures(install, tools, "v4").items()}, "buffs": skill_buffs.capture(install, tools),
             "spirit": spirit_reservation.capture(install, tools), "auras": aura_effects.capture(install, tools),
             "socketables": socketables.capture(install, tools)}
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH,
              **{k: content_hash(v) for k, v in snaps.items()}, "gems": gem_levels.PINNED_HASH}
    del hashes["item_quality"]
    return cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True, deployables=True)


def enemy_of(sc):
    return cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                         "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)


def weapons(sc, effect):
    """Item tuples to try for a skill: none, then one plain weapon per class the skill allows."""
    row = sc.replay._reqs.get((effect,)) or {"allowed": ()}
    wanted = [c["class_id"] for c in row["allowed"]]
    out, seen = [()], set()
    for w in sorted(sc.replay._weapons.values(), key=lambda w: (len(w["implicit_rows"]), -(w["damage_max"] or 0), w["base_id"])):
        if w["class_id"] in wanted and w["class_id"] not in seen and w["damage_min"]:
            seen.add(w["class_id"])
            out.append(({"slot": "Weapon 1", "base_id": w["base_id"], "mods": ()},))
    return out


def number(out):
    """What the levels can move: the damage per second and the survival numbers."""
    s = out.survival or {}
    return out.dps, tuple(s.get(k) for k in ("ehp", "total_hits", "life", "energy_shield", "armour", "evasion", "resistances"))


def try_open(sc, enemy, effect, fact, opened):
    """`try_gem` as a main skill with the open skills snapshot, which is taken off again."""
    sc.open_skills = sc.replay.open_skills = opened
    try:
        how, _ = try_gem(sc, enemy, effect, fact, hosts=())
    finally:
        sc.open_skills = sc.replay.open_skills = None
    return "open skill" if how == "main skill" else ""


def try_gem(sc, enemy, effect, fact, hosts=HOSTS):
    """(how the gem is scored, "") or ("", the last refusal). Only the stat sets that deal damage are scored. "flat": the score holds and
    the client's rows of the gem are the same at every level, so no level can change it."""
    cap = sc.gems["gems"][effect]["cap"]
    parts = [1] if effect in sc.deployables["deployers"] else fact["parts"]  # a totem's own set deals none, the deployed skill does
    low, why = max(1, min(GEM, cap - 1)), "" if parts else "no stat set deals damage"
    for part in parts:
        for items in weapons(sc, effect):
            a, b = (sc.score_gems(cs.Build(CLASS, LEVEL, effect, n, part=part, items=items, rewards=None, derive_weapon_neutrals=True), enemy)
                    for n in (low, min(low + 1, cap)))
            if a.status == b.status == "scored":
                if number(a) != number(b):
                    return ("deployed skill" if effect in sc.deployables["deployers"] else "main skill"), ""
                if fact["flat"]:
                    return "flat", fact["flat"]
                why = "main skill: the level changes no score number"
            elif not why or part == parts[0]:
                why = next(iter((a.reasons or ()) + (b.reasons or ())), why)
    for host in hosts:
        try:
            a, b = (sc.score_gems(cs.Build(CLASS, LEVEL, host, GEM, rewards="all", enemy_level=82,
                                           buffs=(BuffSkill(effect, n),)), enemy) for n in (GEM, GEM + 1))
        except ValueError:
            continue
        if a.status == b.status == "scored" and number(a) != number(b):
            return "buff skill", ""
    return "", why


def slot_of(sc, base_id):
    """The slot a base item is worn in, from its item class."""
    cls = (sc.armour.values() if sc.armour else ())
    found = next((r["item_class"] for r in cls if r["id"] == base_id), None)
    return "Weapon 2" if found in ("Shield", "Focus", "Buckler") else found if found else "Weapon 1"


def try_grant(sc, enemy, grant, effect, how):
    """("modeled" | "deployed" | "declared", "") when a build with the source scores the skill and its level counts, else ("", why). "declared": the
    client states no level for the mod, the caller does (`Inputs.granted_level`)."""
    source, (kind, _, name) = grant["source"], grant["source"].partition("/")
    why = ""
    for items in weapons(sc, effect):
        nodes, found = (), {}
        if kind == "node":
            nodes = (int(name),)
        elif kind == "base":
            slot = slot_of(sc, name)
            items = tuple(i for i in items if i["slot"] != slot) + ({"slot": slot, "base_id": name, "mods": ()},)
        else:
            mod = {"mod_id": name, "values": [hi for _, (_, hi) in sc.gear[name]["stats"]]} if name in sc.gear else None
            if mod is None:
                return "", "the mod is not in the gear snapshot"
            items = tuple(items) + ({"slot": "Amulet", "base_id": AMULET, "mods": (mod,)},)
        declared = kind == "mod" and not grant.get("level")
        got = []
        for step in (0, 1):  # the source's level, then another one: a lower character (its own level rule) or a declared level more
            inputs = gl.Inputs(granted=source, granted_level=GEM + step if declared else None)
            level = LEVEL if not step or kind == "mod" else 60
            try:
                got.append(sc.score_gems(cs.Build(CLASS, level, effect, 1, nodes=nodes, items=items, rewards=None,
                                                  derive_weapon_neutrals=True), enemy, inputs))
            except (KeyError, ValueError) as exc:
                return "", f"{type(exc).__name__}: {exc}"
        a, b = got
        if a.status == "scored" and (kind == "mod" and not declared or b.status == "scored" and (
                a.gems["main"]["stated"] != b.gems["main"]["stated"])):
            return ("deployed" if how == "deployed skill" else "declared" if declared else "modeled"), ""
        why = next(iter(a.reasons + b.reasons), why)
    return "", why


def carriers(sc, stat):
    """(name, item or None, nodes) of what carries a stat: item mods on an amulet, passive nodes, then runes and soul cores in a base
    that takes them (with the node that opens Bonded lines when the stat is one). A core only weapons take has a "core" and the
    "classes" instead of an item."""
    for name, e in sorted(sc.gear.items()):
        if any(s == stat for s, _ in e["stats"]):
            yield f"mod/{name}", {"slot": "Amulet", "base_id": AMULET, "mods": ({"mod_id": name, "values": [hi for _, (_, hi) in e["stats"]]},)}, ()
    for graph, n in sorted(sc.passives.items()):
        if any(s == stat for s, _ in n.get("stats") or ()):
            yield f"node/{graph}", None, (graph,)
    soc, seen = sc.gear.socketables, set()
    for base, cls in sorted(soc.bases.items()):
        slot = {"Shield": "Weapon 2", "Buckler": "Weapon 2", "Focus": "Weapon 2"}.get(cls, cls)
        if slot not in ("Helmet", "Body Armour", "Gloves", "Boots", "Weapon 2") or soc.max_sockets(base) < 1 or slot in seen:
            continue
        seen.add(slot)
        for core in sorted(soc.cores):
            for row in soc.rows_for(core, cls):
                for key in ("stats", "bonded"):
                    if any(s == stat for s, _ in row[key]):
                        yield f"core/{core}", {"slot": slot, "base_id": base, "mods": (), "soul_cores": (core,)}, (
                            tuple(sorted(soc.gate_nodes))[:1] if key == "bonded" else ())
    for core in sorted(soc.cores):
        for key in ("stats", "bonded"):
            classes = {c for c in {w["class_id"] for w in sc.replay._weapons.values()} if any(
                s == stat for row in soc.rows_for(core, c) for s, _ in row[key])}
            if classes:
                yield f"core/{core}", {"core": core, "classes": classes}, tuple(sorted(soc.gate_nodes))[:1] if key == "bonded" else ()


def w_base(sc, base):
    return any(w["base_id"] == base and w["damage_min"] for w in sc.replay._weapons.values())


def armed(sc, items, item):
    """(items without, items with the source), or None when no weapon of the tuple takes the core."""
    if not item or "core" not in item:
        return items, items + ((item,) if item else ())
    soc = sc.gear.socketables
    if not items:
        base = min((b for b, c in soc.bases.items() if c in item["classes"] and w_base(sc, b) and soc.max_sockets(b)), default=None)
        items = ({"slot": "Weapon 1", "base_id": base, "mods": ()},) if base else ()
    for i, w in enumerate(items):
        if soc.bases.get(w["base_id"]) in item["classes"] and soc.max_sockets(w["base_id"]):
            return items, (*items[:i], {**w, "soul_cores": (item["core"],)}, *items[i + 1:])
    return None


def capped(sc):
    """A ring with a real mod per element that takes its resistance above the maximum, so that a higher maximum shows."""
    mods = []
    for kind in ("fire", "cold", "lightning"):
        found = [(e["stats"][0][1][1], n) for n, e in sc.gear.items() if len(e["stats"]) == 1 and e["stats"][0][0] == f"base_{kind}_damage_resistance_%"]
        value, name = max(found)
        mods.append({"mod_id": name, "values": [value]})
    return {"slot": "Ring 1", "base_id": RING, "mods": tuple(mods)}


def try_source(sc, enemy, stat, how):
    """[source, gem, verdict] of the first real source of the stat that moves the score, or why the last one did not. The build is
    scored with and without the source; for a coloured support threshold, with the source and with or without the declared supports
    (resistances above their maximum, `capped`)."""
    snap, out = sc.gems, ["", "", "no item mod, node or socketable carries it"]
    ring = (capped(sc),) if stat in gl.COLOUR_STATS else ()
    colour, need = gl.COLOUR_STATS.get(stat), gl.CONNECTED_STATS.get(stat)
    if colour or need:
        gems = ["FireballPlayer"]
    else:
        gems = [e for e in how if how[e] == "main skill" and stat in gl.reaching(snap, e, True)][:3]
    found, supports = list(carriers(sc, stat))[:6], [()]
    if found and not gems:
        return [found[0][0], "", "no gem it reaches is scored as a main skill"]
    if need:
        supports = [((s, n),) for s, n in sorted(sc.replay._supports) if n == 1 and snap["gems"].get(s, {}).get("colour") == need[1].lower()]
    for name, item, nodes in found:
        for gem in gems:
            for both in filter(None, (armed(sc, items, item) for items in weapons(sc, gem))):
                for sup in supports:
                    base = cs.Build(CLASS, LEVEL, gem, GEM, items=both[0] + ring, rewards=None, supports=sup, derive_weapon_neutrals=True,
                                    resistance_penalty=0)
                    held = replace(base, nodes=nodes, items=both[1] + ring)
                    few = gl.Inputs(corrupted=frozenset({gem}))
                    many = replace(few, other_supports=tuple(colour[1].items())) if colour else few
                    try:
                        a, b = sc.score_gems(held if colour else base, enemy, few), sc.score_gems(held, enemy, many)
                    except (KeyError, ValueError) as exc:
                        out = [name, gem, f"{type(exc).__name__}: {exc}"]
                        continue
                    if a.status == b.status == "scored" and number(a) != number(b) and any(c[1] == stat for c in b.consumed):
                        return [name, gem, "moves"]
                    out = [name, gem, next(iter(a.reasons + b.reasons), "no score number moves")]
    return out


def try_support(sc, enemy, support, how):
    """[gem, verdict] of the first gem whose score a level support moves. A stat for one or two other supports gets that many beside it."""
    snap, out = sc.gems, ["", "no gem of the main skill model takes it"]
    stats = set(snap["gems"][support]["level_stats"])
    others = [s for s, v in sorted(snap["gems"].items()) if v.get("only_level_stats") and s != support and not set(v["level_stats"]) & set(gl.BY_COUNT)]
    need = max([gl.BY_COUNT[s] for s in stats & set(gl.BY_COUNT)], default=1) - 1
    for gem in (e for e in how if how[e] == "main skill"):
        types = [set(sc.replay.skill_tags(e)) for e in (gem, *snap["gems"][gem]["carries"])]
        beside = [(s, 1) for s in others if not gl.misfits(snap, [(s, 1)], types)][:need]
        if gl.misfits(snap, [(support, 1)], types) or len(beside) < need:
            continue
        for items in weapons(sc, gem):
            a, b = (sc.score_gems(cs.Build(CLASS, LEVEL, gem, GEM, items=items, rewards=None, supports=tuple(sup), derive_weapon_neutrals=True), enemy)
                    for sup in (beside, [*beside, (support, 1)]))
            read = {c[1] for c in b.consumed if c[0] == f"support:{support}"}
            if a.status == b.status == "scored" and number(a) != number(b) and read:
                return [gem, "moves"]
            out = [gem, next(iter(a.reasons + b.reasons), "no score number moves")]
    return out


def main(argv=None, sc=None, facts=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    opened = None
    if sc is None:
        sc = scorer(args.install.resolve(), args.tools.resolve())
        snapshot = open_catalog.capture(args.install.resolve(), args.tools.resolve())
        opened = Open(open_catalog.load(snapshot, content_hash(snapshot)))
    enemy, snap = enemy_of(sc), sc.gems
    caps = {e: g["cap"] for e, g in snap["gems"].items() if g["type"] != "support"}
    if facts is None:
        granted = {e["effect_id"] for g in sc.granted["grants"] for e in g["effects"]}
        facts = gem_reach_facts.read(args.install.resolve(), args.tools.resolve(), granted, caps)
    how, why, left_out = {}, {}, {e: facts[e]["out"] for e in sorted(caps) if facts[e]["out"]}
    for effect in sorted(set(caps) - set(left_out)):
        how[effect], why[effect] = try_gem(sc, enemy, effect, facts[effect])
        if not how[effect] and opened is not None:
            how[effect] = try_open(sc, enemy, effect, facts[effect], opened)
            why[effect] = "" if how[effect] else why[effect]
    stats = {}
    for effect in how:
        gem = snap["gems"][effect]
        reach = set(gl.reaching(snap, effect, corrupted=True)) | {snap["tags"][t]["supported"] for t in gem["tags"]
                                                                  if "supported" in snap["tags"][t]} | {gl.SUPPORT_LEVEL, *gl.BY_COUNT}
        reach |= {gl.JEWEL_LEVEL} if any(effect in v for v in snap["jewel_skills"].values()) else set()
        for st in reach:
            row = stats.setdefault(st, {"gems": 0, "scored": 0, "by": Counter()})
            row["gems"] += 1
            if how[effect]:
                row["scored"] += 1
                row["by"][how[effect]] += 1
    quality = {}
    for effect, h in how.items():
        for st, _ in snap["gems"][effect].get("quality", {}).get("stats", ()):
            row = quality.setdefault(st, {"gems": 0, "scored": 0, "read": st in gl.QUALITY_ROWS or st == gl.RECOVERY})
            row["gems"] += 1
            row["scored"] += h in ("main skill", "deployed skill")
    grants = {}
    for g in sc.granted["grants"]:
        for e in g["effects"]:
            effect = e["effect_id"]
            if e["role"] == "primary":
                got = try_grant(sc, enemy, g, effect, how[effect]) if how.get(effect) in ("main skill", "deployed skill") else ("", why.get(effect) or "no gem")
                grants.setdefault(g["source"], []).append([effect, *got])
    wanted = sorted((gl.level_stats(snap) - {gl.JEWEL_SKILL}) | set(gl.COLOUR_STATS) | set(gl.CONNECTED_STATS))
    sources = {st: try_source(sc, enemy, st, how) for st in wanted}
    rec = {"pins": {k: dict(sc.pins)[k] for k in ("gems",)}, "gems": how, "left_out": left_out,
           "why": {k: v for k, v in why.items() if v},
           "stats": {k: {**v, "by": dict(sorted(v["by"].items()))} for k, v in sorted(stats.items())},
           "supports": {k: sorted(v["level_stats"]) for k, v in sorted(snap["gems"].items()) if v.get("only_level_stats")},
           "sources": sources, "support_sources": {s: try_support(sc, enemy, s, how) for s, v in sorted(snap["gems"].items()) if v.get("only_level_stats")},
           "quality": dict(sorted(quality.items())), "grants": dict(sorted(grants.items()))}
    print(Counter(how.values()), "left out", len(left_out))
    for st, row in rec["stats"].items():
        print(f"{row['scored']:4d} of {row['gems']:4d}  {st}  {row['by']}")
    for st, row in sources.items():
        print(st, *row)
    print("grants", Counter((k.partition("/")[0], x[1]) for k, v in grants.items() for x in v))
    if args.json:
        args.json.write_text(json.dumps(rec, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
