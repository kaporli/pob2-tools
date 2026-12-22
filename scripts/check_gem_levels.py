"""Which gems and grants the scorer moves with a gem level, on the real client snapshots (#373).

    python scripts/check_gem_levels.py --install <PoE2 Steam dir> --tools <client tools> --json FILE

For every active and meta gem: the score of a level 90 character with the gem as the main skill (or as a buff skill beside a spell) at
gem level 19 and with +1, through `ClientScorer.score_gems`. A gem counts when the damage per second or the survival number changes.
Per level stat of the build and of a support: the gems its tags reach, and those of them that count. Per grant (node, base item, item
mod): whether a build that holds the source scores the granted skill at the level the client gives it, and whether that level moves
the score. Weapons are plain bases of a class the skill allows."""
import argparse
import json
import sys
from collections import Counter
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import aura_effects, deployables, gem_levels, skill_buffs, spirit_reservation  # noqa: E402
from pob2opt.combat import enemy_presets, gem_levels as gl  # noqa: E402
from pob2opt.combat.buffs import BuffSkill  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

CLASS, LEVEL, GEM = "Witch", 90, 19
HOSTS = ("FireballPlayer", "EssenceDrainPlayer", "ArcPlayer", "CometPlayer")  # one spell per damage type, beside a buff skill
AMULET = "Metadata/Items/Amulets/FourAmulet1"


def scorer(install, tools):
    """A scorer with the deployables, buffs, spirit, aura effects and gem levels snapshots, pinned to the live client."""
    snaps = {**{k: v for k, v in deployables.captures(install, tools, "v4").items()}, "buffs": skill_buffs.capture(install, tools),
             "spirit": spirit_reservation.capture(install, tools), "auras": aura_effects.capture(install, tools)}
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


def try_gem(sc, enemy, effect):
    """(how the gem is scored, "") or ("", the last refusal)."""
    why = ""
    for items in weapons(sc, effect):
        a, b = (sc.score_gems(cs.Build(CLASS, LEVEL, effect, n, items=items, rewards=None, derive_weapon_neutrals=True), enemy)
                for n in (GEM, GEM + 1))
        if a.status == b.status == "scored":
            if number(a) != number(b):
                return ("deployed skill" if effect in sc.deployables["deployers"] else "main skill"), ""
            why = "main skill: the level changes no score number"
        else:
            why = next(iter((a.reasons or ()) + (b.reasons or ())), why)
    for host in HOSTS:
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


def main(argv=None, sc=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    sc = sc or scorer(args.install.resolve(), args.tools.resolve())
    enemy, snap = enemy_of(sc), sc.gems
    how, why = {}, {}
    for effect, gem in sorted(snap["gems"].items()):
        if gem["type"] != "support":
            how[effect], why[effect] = try_gem(sc, enemy, effect)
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
    rec = {"pins": {k: dict(sc.pins)[k] for k in ("gems",)}, "gems": how, "why": {k: v for k, v in why.items() if not how[k]},
           "stats": {k: {**v, "by": dict(sorted(v["by"].items()))} for k, v in sorted(stats.items())},
           "supports": {k: sorted(v["level_stats"]) for k, v in sorted(snap["gems"].items()) if v.get("only_level_stats")},
           "quality": dict(sorted(quality.items())), "grants": dict(sorted(grants.items()))}
    print(Counter(how.values()))
    for st, row in rec["stats"].items():
        print(f"{row['scored']:4d} of {row['gems']:4d}  {st}  {row['by']}")
    print("grants", Counter((k.partition("/")[0], x[1]) for k, v in grants.items() for x in v))
    if args.json:
        args.json.write_text(json.dumps(rec, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
