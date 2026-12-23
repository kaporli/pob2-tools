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
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import ailments, delivery, dot_rules, elemental_ailments, flasks, gem_levels, leech, skill_dot, skill_geometry, stun  # noqa: E402
from pob2opt.catalog import support_effects as catalog  # noqa: E402
from pob2opt.combat import delivery as dm, dot_rules as dr, elemental as em, enemy_presets, flasks as flask_items, geometry, stun as sm  # noqa: E402
from pob2opt.combat.gem_levels import POSITIONS  # noqa: E402
from pob2opt.combat import support_effects as se, support_families  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402
from pob2opt.evaluation.support_score import OWN_PROJECTILE, SPECTRAL, Scenario, _weapon, score_supported  # noqa: E402

OPT_IN = {"ailments": ailments, "skill_dot": skill_dot, "elemental": elemental_ailments, "stun": stun, "leech": leech, "flasks": flasks,
          "delivery": delivery, "dot_rules": dot_rules, "gems": gem_levels, "support_effects": catalog}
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
    """The outputs of a supported score a stat can move: damage, hits survived and time to death (died_at_s: in the timeline with the recovery).
    A changed report is not one of them."""
    survival = s.survival or {}
    timeline = (survival.get("recovery") or {}).get("timeline") or {}
    return {"dps": s.dps, "kill_dps": s.kill_dps, "total_dps": s.delivery.get("total_dps"),
            "hits_survived": survival.get("total_hits"), "time_to_death": survival.get("time_to_death"),
            "died_at_s": timeline.get("died_at_s")}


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


WEAKER = (4, 6, 7, 8, 9, 10, 11, 12, 13, 14)  # an enemy that needs seconds to kill, for what recovers the player


def enemy_of(sc, weaker=1):
    """The natural level 82 enemy with resistances (penetration has something to pass), its hit divided by `weaker`."""
    share = {"physical": F(1, weaker), "fire": F(1, weaker), "cold": F(1, weaker), "lightning": F(1, weaker), "chaos": F(2, 5 * weaker)}
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), share, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    return replace(enemy, enemy=replace(enemy.enemy, resistances=tuple((t, 30) for t in ("fire", "cold", "lightning", "chaos"))))


def moved(a, b):
    """The outputs of two fingerprints that differ by more than rounding."""
    return [k for k in a if (a[k] is None) != (b[k] is None) or a[k] is not None and abs(float(a[k]) - float(b[k])) > 1e-8 * abs(float(b[k]))]


def scenarios(sc, skill, recovers=False):
    """[(scenario, distance in metres, with companions, how much weaker the enemy hits)]. recovers: with the weaker enemies."""
    places = tuple(geometry.Place(f"t{i}", 30 + 12 * i, 0, 1000) for i in range(6))
    target = dm.Scenario(places=places)
    chances = tuple(("declared", s, v) for s, v in (("base_chance_to_poison_on_hit_%", 60), ("base_chance_to_inflict_bleeding_%", 30)))
    out = []
    daze = (("declared", "base_chance_to_daze_%", 25),)
    freeze = tuple(("declared", s, 1) for s in ("physical_damage_can_freeze", "chaos_damage_can_shock"))
    dots = tuple((skill, 20, p) for p in (2, 3) if (skill, 20, p) in sc.dot_rules["skills"])
    for level, rarity, more, distance in ((82, "normal", False, 3), (1, "unique", True, 9), (20, "normal", True, 1), (40, "rare", False, 6)):
        seconds = 30 if more else 2
        out.append((Scenario(enemy_level=level, rarity=rarity, move_speed=5, delivery=target, seconds=(("channelling", seconds), ("stationary", seconds)),
                             ailments=dr.Scenario(enemy_level=level, stats=chances if more else (), dot_skills=dots if more else (),
                                                  conditions=frozenset({"enemy on Full Life"}), counts={"Rage": 20}),
                             stun=sm.Scenario(enemy_level=level, rarity=rarity, pins=more, stats=daze if more else ()),
                             elemental=em.Scenario(enemy_level=level, rarity=rarity, stats=freeze if more else ())), distance, more, 1))
    if recovers:
        out += [(Scenario(enemy_level=1), 3, False, k) for k in WEAKER]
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


def with_companions(sc, tags, supports, most, weapon=None):
    snap, families = sc.support_effects, {k: g.get("family", ()) for k, g in sc.gems["gems"].items()}
    for eid in COMPANIONS:
        if len(supports) > most or len(supports) >= POSITIONS:
            break
        if support_families.conflicts(families, [s for s, _ in supports] + [eid]):
            continue
        try:
            se.eligible(snap, tags, supports + ((eid, 1),), weapon)
        except ValueError:
            continue
        supports = supports + ((eid, 1),)
    return supports


def without(sc, eid, stat, change="left out"):
    """(support effects, damage over time rules): the snapshots with one stat of one support changed (see VALUE)."""
    snap = dict(sc.support_effects)
    sup = snap["supports"] = dict(snap["supports"])
    info = sup[eid] = copy.deepcopy(sup[eid])
    for lv in info["levels"].values():
        lv["stats"] = [[s, v if s != stat else VALUE[change](v)] for s, v in lv["stats"]
                       if change != "left out" or s != stat]
    dots = sc.dot_rules
    if stat in dots["supports"].get(eid, {}).get("levels", {}).get("1", {}):  # `score_dot` reads a support of the hit catalog from its own snapshot
        own = copy.deepcopy(dots["supports"][eid])
        for lv in own["levels"].values():
            if change == "left out":
                lv.pop(stat, None)
            elif stat in lv:
                lv[stat] = VALUE[change](lv[stat])
        dots = {**dots, "supports": {**dots["supports"], eid: own}}
    return snap, dots


def score_with(sc, snaps, build, enemy, scn):
    """`score_supported` with other snapshots of `without`."""
    kept = sc.support_effects, sc.dot_rules
    sc.support_effects, sc.dot_rules = snaps
    try:
        return sc.score_supported(build, enemy, scn)
    finally:
        sc.support_effects, sc.dot_rules = kept


def conditions(sc, eid, level, tags, weapon=None):
    try:
        p = se.plan(sc.support_effects, tags, ((eid, level),), sc.replay._supports, 30, {"channelling": 2, "stationary": 2}, weapon=weapon)
    except ValueError:
        return frozenset()
    return frozenset(w for r in p.hit.rows for w in r["requires"] if not (p.spectral and w in (SPECTRAL, OWN_PROJECTILE)))


def weapon_of(sc, items):
    """The item class of the weapon in `items`."""
    return _weapon(sc, SimpleNamespace(items=items))


def claimed(sc, eid):
    info = sc.support_effects["supports"][eid]
    level = next(iter(info["levels"]))
    stats = [s for s, _ in info["levels"][level]["stats"]]
    why = se.refusal(info["added"], stats)
    hit = {m["stat"] for m in sc.replay._supports.get((eid, int(level)), {}).get("mods", ())}  # the hit support catalog applies these
    return int(level), why, {s: se.claim(eid, s, why, stats) for s in stats if s not in hit and se.claim(eid, s, why, stats)}


def recovers(todo):
    """Whether a claimed stat heals the player."""
    return any(catalog.VOCAB.get(s, ("", ()))[1][:1] in (("leech",), ("stat",)) or re.search("recover|regeneration|leech", s) for s in todo)


def run(sc, enemies, skills, eid, tries):
    """{stat: result} for the claimed stats of one support."""
    level, why, todo = claimed(sc, eid)
    if not todo:
        return {}
    # a gem level for "exactly one (two) other supports" needs that many
    most = min([n for s, n in (("_if_one_other_support", 1), ("_if_two_other_supports", 2)) if any(t.endswith(s) for t in todo)], default=99)
    found, refused, full_snap = {}, Counter(), sc.support_effects
    persistent = all(catalog.VOCAB.get(s, ("model",))[0] == "global" for s in todo)
    tested = 0
    for skill, items in preferred(sc, skills, " ".join([eid, *todo])):
        tags = sc.replay.skill_tags(skill)
        if not persistent:
            try:
                se.eligible(full_snap, tags, ((eid, level),), weapon_of(sc, items))
            except ValueError as exc:
                refused[str(exc)] += 1
                continue
        cond = conditions(sc, eid, level, tags, weapon_of(sc, items))
        alone = cs.Build("Witch", 90, skill, 20, items=items, rewards=None, conditions=cond | {"while on Full Energy Shield",
                         "while on Low Life"} if persistent else cond, supports=() if persistent else ((eid, level),),
                         flasks=(flask_items.Item(FLASK),) if persistent else (),
                         flask_scenario=flask_items.Scenario(kill_rate=1.0) if persistent else None)
        tested += 1
        for i, (scn, distance, more, weaker) in enumerate(scenarios(sc, skill, recovers(todo))):
            build, enemy = replace(alone, distance=distance), enemies[weaker]
            if more and not persistent:
                build = replace(build, supports=with_companions(sc, tags, build.supports, most, weapon_of(sc, items)))
            if persistent:
                scn = replace(scn, persistent=((eid, level),))
            full = sc.score_supported(build, enemy, scn)
            if full.status != "scored":
                refused["; ".join(full.reasons)[:160]] += 1
                break
            base = fingerprint(full)
            for stat in [s for s in todo if s not in found]:
                for change in ("left out", "no limit" if LIMIT.search(stat) else "zero", "halved", "doubled"):
                    got = score_with(sc, without(sc, eid, stat, change), build, enemy, scn)
                    if got.status == "scored" and moved(fingerprint(got), base):
                        break
                if got.status != "scored":
                    refused[f"without {stat}: " + "; ".join(got.reasons)[:120]] += 1
                    continue
                changed = moved(fingerprint(got), base)
                if changed:
                    found[stat] = {"skill": skill, "scenario": i, "changed": changed, "change": change, "conditions": sorted(cond),
                                   "partners": [s for s, _ in build.supports if s != eid] + (["declared chances"] if more else []),
                                   "dps": [float(got.dps), float(full.dps)], "read": any(r[:2] == (f"support:{eid}", stat) for r in full.consumed)}
            if len(found) == len(todo):
                break
        if len(found) == len(todo) or tested >= tries:
            break
    return {s: {"claim": todo[s][0], **found.get(s, {"skill": None, "tested": tested, "refused": refused.most_common(2)})} for s in todo}


SWEEP = (("left out", None), ("half", lambda v: v / 2), ("as it is", lambda v: v), ("double", lambda v: 2 * v), ("four times", lambda v: 4 * v))


def sweep(sc, enemies, skills, eid, rows):
    """[(stat, output, values)] of the stats of one support for which the score goes up and down again (or the reverse) as the stat grows."""
    out, items = [], dict(skills)
    level = claimed(sc, eid)[0]
    for stat, r in rows.items():
        if not r["skill"] or catalog.VOCAB.get(stat, ("model",))[0] == "global":
            continue
        tags = sc.replay.skill_tags(r["skill"])
        scn, distance, more, weaker = scenarios(sc, r["skill"], recovers(rows))[r["scenario"]]
        got = {"dps": [], "time_to_death": []}
        for name, change in SWEEP:
            VALUE["sweep"] = lambda v, f=change: int(f(v))
            supports = with_companions(sc, tags, ((eid, level),), 99, weapon_of(sc, items[r["skill"]])) if more else ((eid, level),)
            b = cs.Build("Witch", 90, r["skill"], 20, items=items[r["skill"]], rewards=None, distance=distance, conditions=frozenset(r["conditions"]),
                         supports=supports)
            s = score_with(sc, without(sc, eid, stat, "left out" if change is None else "sweep"), b, enemies[weaker], scn)
            if s.status == "scored":
                got["dps"].append(float(s.dps))
                got["time_to_death"].append(s.survival["time_to_death"] or 1e9)
        for k, v in got.items():
            steps = [b - a for a, b in zip(v, v[1:]) if abs(b - a) > 1e-9 * max(abs(a), abs(b))]
            if any(x > 0 for x in steps) and any(x < 0 for x in steps):
                out.append((stat, k, v))
            elif steps and steps[0] < 0:
                out.append((stat, k + " falls", v))
    return out


# what a build may have of its own: (hit rows (name, kind), stats), at each of the values
OWN = {"cooldown": ((), ("base_cooldown_speed_+%",), (-30, 50, 120, 288)), "speed": ((("Speed", "INC"),), (), (-20, 13, 50, 120)),
       "damage": ((("Damage", "INC"),), (), (40, 300)), "crit": ((("CritChance", "INC"), ("CritMultiplier", "INC")), (), (60, 400)),
       "ailments": ((), ("base_chance_to_poison_on_hit_%", "base_chance_to_inflict_bleeding_%"), (20, 100)),
       "elemental": ((), ("shock_chance_+%", "shock_effect_+%"), (30, 150))}
FLAGS = re.compile(r"^(never_|cannot_|active_skill_never|deal_no_|base_deal_no|global_cannot_crit$)")


def drawbacks(sc, enemy, skills, only, tries=3):
    """(scores compared, [(support, stat, own stat, value, dps without the support, with it)] where a support with nothing but one drawback deals more)."""
    n, bad = 0, []
    for eid, info in sorted(sc.support_effects["supports"].items()):
        if not re.search(only, eid) or claimed(sc, eid)[1]:
            continue
        level = next(iter(info["levels"]))
        for stat, value in info["levels"][level]["stats"]:
            if not (value < 0 and (stat in catalog.VOCAB or stat in sc.support_effects["rows"].get(eid, {})) or FLAGS.search(stat)):
                continue
            snap = {**sc.support_effects, "supports": {**sc.support_effects["supports"], eid: {**info, "levels": {level: {"stats": [[stat, value]], "cost_pct": 100}}}}}
            replay_supports, scored = sc.replay._supports, 0
            wanted = preferred(sc, skills, f"{eid} {stat}")
            first = [s for s in wanted if sc.replay._timed._timing.get((s[0], 20), {}).get("cooldown_us")][:1]  # recovery needs a cooldown
            for skill, items in first + [s for s in wanted if s not in first]:
                try:
                    se.eligible(snap, sc.replay.skill_tags(skill), ((eid, int(level)),), weapon_of(sc, items))
                except ValueError:
                    continue
                for own, (rows, stats, values) in OWN.items():
                    for v in (0, *values) if own == "cooldown" else values:
                        b = cs.Build("Witch", 90, skill, 20, items=items, rewards=None, distance=1, conditions=conditions(sc, eid, int(level), sc.replay.skill_tags(skill), weapon_of(sc, items)),
                                     extra_rows=tuple(se._hit_row("own", s, s, k, v) for s, k in rows), extra_stats=tuple(("own", s, v) for s in stats))
                        kept = sc.support_effects, sc.replay._supports
                        sc.support_effects, sc.replay._supports = snap, {k: x for k, x in replay_supports.items() if k[0] != eid}
                        try:
                            got = [score_supported(sc, replace(b, supports=s), enemy, Scenario(enemy_level=82), assume=False) for s in ((), ((eid, int(level)),))]
                        finally:
                            sc.support_effects, sc.replay._supports = kept
                        if all(g.status == "scored" for g in got):
                            n, scored = n + 1, scored + 1
                            if got[1].dps > got[0].dps * (1 + F(1, 10 ** 8)):
                                bad.append((eid, stat, skill, own, v, float(got[0].dps), float(got[1].dps)))
                if scored >= tries * 20:  # three skills
                    break
    return n, bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--scorer", type=Path)
    ap.add_argument("--only", default="")
    ap.add_argument("--tries", type=int, default=12)
    ap.add_argument("--sweep", action="store_true", help="also grow each stat and list the scores that fall")
    ap.add_argument("--drawbacks", action="store_true", help="only check that no drawback alone raises the dps, over own stats of the build")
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
    enemies = {k: enemy_of(sc, k) for k in (1, *WEAKER)}
    skills = panel(sc, enemies[1])
    # skills that share fewest types first, so few tries cover many kinds
    order, seen = [], Counter()
    rest = list(skills)
    while rest:
        best = min(rest, key=lambda s: (sum(seen[t] for t in sc.replay.skill_tags(s[0])) / max(len(sc.replay.skill_tags(s[0])), 1), s[0]))
        rest.remove(best)
        order.append(best)
        seen.update(sc.replay.skill_tags(best[0]))
    if args.drawbacks:
        n, bad = drawbacks(sc, enemies[1], order, args.only)
        print(f"{n} scores with one drawback and one own stat; above the score without the support: {len(bad)}")
        print(*bad, sep="\n")
        return bool(bad)
    rows, refusals = {}, Counter()
    for eid in sorted(sc.support_effects["supports"]):
        if not re.search(args.only, eid):
            continue
        why = claimed(sc, eid)[1]
        if why:
            refusals[why] += 1
            continue
        got = run(sc, enemies, order, eid, args.tries)
        if got:
            rows[eid] = got
            if args.sweep:
                for stat, key, values in sweep(sc, enemies, skills, eid, got):
                    print("  sweep:", eid, stat, key, [round(v, 4) for v in values])
    flat = [(e, s, r) for e, v in rows.items() for s, r in v.items()]
    print(f"{len(skills)} skills, {len(flat)} claimed (support, stat) pairs, {sum(bool(r['skill']) for _, _, r in flat)} change a score; "
          f"{sum(refusals.values())} supports refused")
    for e, s, r in flat:
        if not r["skill"]:
            print("  no change:", e, s, r["claim"], r["tested"], r["refused"])
        elif not r["read"] and catalog.VOCAB.get(s, ("model",))[0] not in ("row", "fixed", "distance", "seconds"):  # the hit counts its rows itself
            print("  not reported read:", e, s, r["changed"])
    if args.json:
        args.json.write_text(json.dumps({"pins": dict(sc.pins), "skills": len(skills), "refused": dict(sorted(refusals.items())), "rows": rows},
                                        indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
