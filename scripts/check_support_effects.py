"""Ablation of the support stats `ClientScorer.score_supported` claims (#379), on the real client snapshots.

    python scripts/check_support_effects.py --install <PoE2 Steam dir> --tools <client tools> --json FILE [--scorer CACHE] [--only REGEX]

For every support the plan does not refuse and every stat of it that `combat.support_effects.claim` names, a skill the client type
expressions allow and a scenario are searched where the score with the support differs from the score with that one stat left out of the
snapshot. `changed` lists the outputs that moved, `change` what was done to the stat (VALUE). Conditions of the hit
rows are declared (`conditions` in the result). --scorer keeps the built scorer in a local file, never in the
repository: the first run only writes it, the next runs take about a minute for a part of the supports (--only).
"""
import argparse
import copy
import copyreg
import functools
import json
import pickle
import re
import sys
import types
from collections import Counter
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import ailments, delivery, elemental_ailments, flasks, leech, skill_dot, skill_geometry, stun  # noqa: E402
from pob2opt.catalog import support_effects as catalog  # noqa: E402
from pob2opt.combat import ailments as am, delivery as dm, elemental as em, enemy_presets, flasks as flask_items, geometry, stun as sm  # noqa: E402
from pob2opt.combat import support_effects as se  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402
from pob2opt.evaluation.support_score import Scenario  # noqa: E402

OPT_IN = {"ailments": ailments, "skill_dot": skill_dot, "elemental": elemental_ailments, "stun": stun, "leech": leech, "flasks": flasks,
          "delivery": delivery, "support_effects": catalog}
CLASSES = (None, "Bow", "Warstaff", "Two Hand Mace", "One Hand Mace", "Spear", "Crossbow", "Flail", "Wand", "Sceptre", "Staff", "Claw", "Dagger",
           "One Hand Sword", "Two Hand Sword", "One Hand Axe", "Two Hand Axe")


def build_scorer(install, tools):
    """The scorer with every opt-in model a support stat can reach."""
    pins = {}
    for name, module in OPT_IN.items():
        module.capture = functools.lru_cache(maxsize=1)(module.capture)
        pins[name] = content_hash(module.capture(install, tools))
    geo = skill_geometry.capture = functools.lru_cache(maxsize=2)(skill_geometry.capture)
    pins["skill_geometry"] = content_hash(geo(install, tools, 4))
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH, **pins}
    del hashes["item_quality"]
    return cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True, mana=True)


def _proxy(d):
    return types.MappingProxyType(d)


copyreg.pickle(types.MappingProxyType, lambda m: (_proxy, (dict(m),)))


def fingerprint(s):
    """The outputs of a supported score a stat can move. The enemy output factor counts only through the survival."""
    survival = {k: v for k, v in (s.survival or {}).items() if k != "enemy_hit_rate"}
    return {"dps": s.dps, "kill_dps": s.kill_dps, "total_dps": s.delivery.get("total_dps"),
            "survival": json.dumps(survival, sort_keys=True, default=str)}


def panel(sc, enemy):
    """[(skill, items)] of the active skills the scorer scores at level 20, with the first weapon class that works."""
    bases = {}
    for key, w in sc.replay._weapons.items():
        bases.setdefault(w["class_id"], key[0])
    out = []
    for skill in sorted(sc.replay._tags):
        tags = sc.replay.skill_tags(skill)
        if not {"Attack", "Damage", "Spell"} & set(tags) or skill.startswith("Support"):
            continue
        for cls in (c for c in CLASSES if c is None or c in bases):
            items = () if cls is None else ({"slot": "Weapon 1", "base_id": bases[cls], "mods": []},)
            try:
                s = sc.score(cs.Build("Witch", 90, skill, 20, items=items, rewards=None, enemy_level=82), enemy)
            except (ValueError, KeyError, TypeError):
                break
            if s.status == "scored" and s.dps:
                out.append((skill, items))
                break
            if s.reasons and "weapon" not in " ".join(s.reasons).lower():
                break
    return out


# Supports that give what another support works on: damage of each element, an Aftershock chance, Electrocute, Exposure.
COMPANIONS = ("SupportAddedColdDamagePlayer", "SupportAddedLightningDamagePlayer", "SupportAddedFireDamagePlayer", "SupportAftershockChancePlayer",
              "SupportElectrocutePlayer", "SupportFireExposurePlayer")


FLASK = "Metadata/Items/Flasks/FourFlaskLife5"


def scenarios(sc, skill):
    """[(scenario, distance in metres, with companions)]"""
    places = tuple(geometry.Place(f"t{i}", 30 + 12 * i, 0, 1000) for i in range(6))
    target = dm.Scenario(places=places)
    chances = tuple(("declared", s, v) for s, v in (("base_chance_to_poison_on_hit_%", 60), ("base_chance_to_inflict_bleeding_%", 30)))
    out = []
    daze = (("declared", "base_chance_to_daze_%", 25),)
    freeze = tuple(("declared", s, 1) for s in ("physical_damage_can_freeze", "chaos_damage_can_shock"))
    dots = tuple((skill, 20, p) for p in (1, 2, 3) if (skill, 20, p) in sc.skill_dot)
    for level, rarity, more, distance in ((82, "normal", False, 3), (1, "unique", True, 9), (20, "normal", True, 1), (40, "rare", False, 6)):
        seconds = 30 if more else 1
        out.append((Scenario(enemy_level=level, rarity=rarity, delivery=target, seconds=(("channelling", seconds), ("stationary", seconds)),
                             ailments=am.Scenario(enemy_level=level, stats=chances if more else (), dot_skills=dots if more else ()),
                             stun=sm.Scenario(enemy_level=level, rarity=rarity, pins=more, stats=daze if more else ()),
                             elemental=em.Scenario(enemy_level=level, rarity=rarity, stats=freeze if more else ())), distance, more))
    return out


# A number another stat needs cannot be left out: a limit is then lifted, any other number set to zero, and both halved and doubled.
VALUE = {"left out": None, "zero": lambda v: 0, "no limit": lambda v: 1000 * v, "halved": lambda v: v // 2 or 2 * v, "doubled": lambda v: 2 * v}
LIMIT = re.compile(r"cap$|_max$|maximum|max_count")
HINTS = (("Fire", r"fire|ignite|burn|flame"), ("Cold", r"cold|freez|chill|frost|ice"), ("Lightning", r"lightning|shock|electroc|conduct"),
         ("Chaos", r"chaos|poison|wither|decay"), ("Physical", r"physical|bleed|cuts"), ("Slam", r"slam|aftershock"), ("DamageOverTime", r"damage_over_time|decay|affliction"), ("Channel", r"channel"))


def preferred(sc, skills, text):
    """The skills with the types the support names first; the order is kept otherwise."""
    want = {t for t, rx in HINTS if re.search(rx, text, re.I)}
    return sorted(skills, key=lambda s: -len(want & set(sc.replay.skill_tags(s[0]))))


def with_companions(snap, tags, supports, most):
    for eid in COMPANIONS:
        if len(supports) > most:
            break
        try:
            se.eligible(snap, tags, supports + ((eid, 1),))
        except ValueError:
            continue
        supports = supports + ((eid, 1),)
    return supports


def without(sc, eid, stat, change="left out"):
    """The support effects snapshot with one stat of one support changed (see VALUE)."""
    snap = dict(sc.support_effects)
    sup = snap["supports"] = dict(snap["supports"])
    info = sup[eid] = copy.deepcopy(sup[eid])
    for lv in info["levels"].values():
        lv["stats"] = [[s, v if s != stat else VALUE[change](v)] for s, v in lv["stats"]
                       if change != "left out" or s != stat]
    return snap


def conditions(sc, eid, level, tags):
    try:
        p = se.plan(sc.support_effects, tags, ((eid, level),), sc.replay._supports, 30, {"channelling": 1, "stationary": 1})
    except ValueError:
        return frozenset()
    return frozenset(w for r in p.hit.rows for w in r["requires"])


def claimed(sc, eid):
    info = sc.support_effects["supports"][eid]
    level = next(iter(info["levels"]))
    stats = [s for s, _ in info["levels"][level]["stats"]]
    why = se.refusal(info["added"], stats, info["weapons"])
    return int(level), why, {s: se.claim(eid, s, why, stats) for s in stats if se.claim(eid, s, why, stats)}


def run(sc, enemy, skills, eid, tries):
    """{stat: result} for the claimed stats of one support."""
    level, why, todo = claimed(sc, eid)
    if not todo:
        return {}
    # a gem level for "exactly one (two) other supports" needs that many
    most = min([n for s, n in (("_if_one_other_support", 1), ("_if_two_other_supports", 2)) if any(t.endswith(s) for t in todo)], default=99)
    found, refused, full_snap = {}, Counter(), sc.support_effects
    persistent = all(catalog.VOCAB[s][0] == "global" for s in todo)
    tested = 0
    for skill, items in preferred(sc, skills, " ".join([eid, *todo])):
        tags = sc.replay.skill_tags(skill)
        if not persistent:
            try:
                se.eligible(full_snap, tags, ((eid, level),))
            except ValueError as exc:
                refused[str(exc)] += 1
                continue
        cond = conditions(sc, eid, level, tags)
        alone = cs.Build("Witch", 90, skill, 20, items=items, rewards=None, conditions=cond | {"while on Full Energy Shield",
                         "while on Low Life"} if persistent else cond, supports=() if persistent else ((eid, level),),
                         flasks=(flask_items.Item(FLASK),) if persistent else (),
                         flask_scenario=flask_items.Scenario(kill_rate=1.0) if persistent else None)
        tested += 1
        for i, (scn, distance, more) in enumerate(scenarios(sc, skill)):
            build = replace(alone, distance=distance)
            if more and not persistent:
                build = replace(build, supports=with_companions(full_snap, tags, build.supports, most))
            if persistent:
                scn = replace(scn, persistent=((eid, level),))
            full = sc.score_supported(build, enemy, scn)
            if full.status != "scored":
                refused["; ".join(full.reasons)[:160]] += 1
                break
            base = fingerprint(full)
            for stat in [s for s in todo if s not in found]:
                for change in ("left out", "no limit" if LIMIT.search(stat) else "zero", "halved", "doubled"):
                    sc.support_effects = without(sc, eid, stat, change)
                    try:
                        got = sc.score_supported(build, enemy, scn)
                    finally:
                        sc.support_effects = full_snap
                    if got.status == "scored" and fingerprint(got) != base:
                        break
                if got.status != "scored":
                    refused[f"without {stat}: " + "; ".join(got.reasons)[:120]] += 1
                    continue
                moved = [k for k, v in fingerprint(got).items() if v != base[k]]
                if moved:
                    found[stat] = {"skill": skill, "scenario": i, "changed": moved, "change": change, "conditions": sorted(cond),
                                   "dps": [float(got.dps), float(full.dps)], "read": any(r[:2] == (f"support:{eid}", stat) for r in full.consumed)}
            if len(found) == len(todo):
                break
        if len(found) == len(todo) or tested >= tries:
            break
    return {s: {"claim": todo[s][0], **found.get(s, {"skill": None, "tested": tested, "refused": refused.most_common(2)})} for s in todo}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--scorer", type=Path)
    ap.add_argument("--only", default="")
    ap.add_argument("--tries", type=int, default=12)
    args = ap.parse_args(argv)
    if args.scorer and args.scorer.exists():
        sc = pickle.loads(args.scorer.read_bytes())
    else:
        sc = build_scorer(args.install.resolve(), args.tools.resolve())
        if args.scorer:
            try:
                args.scorer.write_bytes(pickle.dumps(sc))
                return 0
            except (TypeError, AttributeError, pickle.PicklingError) as exc:
                print("scorer not cached:", exc)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": F(2, 5)},
                       F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    # resistances and armour, so that penetration has something to pass
    enemy = replace(enemy, enemy=replace(enemy.enemy, resistances=tuple((t, 30) for t in ("fire", "cold", "lightning", "chaos"))))
    skills = panel(sc, enemy)
    # skills that share fewest types first, so few tries cover many kinds
    order, seen = [], Counter()
    rest = list(skills)
    while rest:
        best = min(rest, key=lambda s: (sum(seen[t] for t in sc.replay.skill_tags(s[0])) / max(len(sc.replay.skill_tags(s[0])), 1), s[0]))
        rest.remove(best)
        order.append(best)
        seen.update(sc.replay.skill_tags(best[0]))
    rows, refusals = {}, Counter()
    for eid in sorted(sc.support_effects["supports"]):
        if not re.search(args.only, eid):
            continue
        why = claimed(sc, eid)[1]
        if why:
            refusals[why] += 1
            continue
        got = run(sc, enemy, order, eid, args.tries)
        if got:
            rows[eid] = got
    flat = [(e, s, r) for e, v in rows.items() for s, r in v.items()]
    print(f"{len(skills)} skills, {len(flat)} claimed (support, stat) pairs, {sum(bool(r['skill']) for _, _, r in flat)} change a score; "
          f"{sum(refusals.values())} supports refused")
    for e, s, r in flat:
        if not r["skill"]:
            print("  no change:", e, s, r["claim"], r["tested"], r["refused"])
        elif not r["read"] and catalog.VOCAB[s][0] not in ("row", "fixed", "distance"):  # the hit counts its rows itself
            print("  not reported read:", e, s, r["changed"])
    if args.json:
        args.json.write_text(json.dumps({"pins": dict(sc.pins), "skills": len(skills), "refused": dict(sorted(refusals.items())), "rows": rows},
                                        indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
