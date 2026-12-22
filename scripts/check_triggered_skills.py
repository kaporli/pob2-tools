"""Triggered skills of items, passives and supports against the live client and the saved oracle outputs (#329).

    python scripts/check_triggered_skills.py --install $game --tools $tools [--json docs/evidence/TRIGGERED/check.json]

Two parts. Parity: each oracle row is scored by `evaluation.triggered_score` on the same plain build and a bare enemy, and the trigger
rate, the damage of one trigger and the crit chance are compared. Sweep: every triggered skill with a rule is scored on the first of a
few plain sources that sets it off; a skill that scores is listed with its rate and dps, the rest with the reason. The sweep must give
exactly the skills in `combat.triggered.VERIFIED`. The oracle is a test input, never engine data.
"""
import argparse
import json
from dataclasses import replace
from pathlib import Path

from check_trigger_skills import HASHES
from pob2opt.catalog import ailments, delivery, elemental_ailments, skill_geometry, stun, triggered_effects as te
from pob2opt.combat import incoming, triggered as trd, uptime as up
from pob2opt.combat.mitigation import Enemy
from pob2opt.combat.support_eligibility import matches
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs, triggered_score as ts

W = "Metadata/Items/Weapons/"
STAFF, CLUB = W + "TwoHandWeapons/Staves/FourQuarterstaff1", W + "OneHandWeapons/OneHandMaces/FourOneHandMace1"
SWORD, BOW = W + "TwoHandWeapons/TwoHandSwords/FourTwoHandSword1", W + "TwoHandWeapons/Bows/FourBow1"
AMULET = {"slot": "Amulet", "base_id": "Metadata/Items/Amulets/FourAmulet1", "mods": [{"mod_id": "Strength9", "values": [35]},
          {"mod_id": "UniqueBaseChanceToPoison1", "values": [25]}, {"mod_id": "UniqueGlobalChanceToBleed1", "values": [50]}]}
# (class, source skill, weapon base), tried in this order.
SOURCES = (("Witch", "FireballPlayer", None), ("Witch", "SparkPlayer", None), ("Monk", "IceStrikePlayer", STAFF), ("Warrior", "SunderPlayer", CLUB),
           ("Warrior", "HaemorrhagePlayer", SWORD), ("Monk", "WaveOfFrostPlayer", STAFF),
           ("Monk", "GaleStrikePlayer", STAFF), ("Ranger", "LightningArrowPlayer", BOW), ("Witch", "FlameblastPlayer", None),
           ("Witch", "FirestormPlayer", None))
WEAPONS = {"hollow-resonance-ice-strike": STAFF, "elemental-expression-ice-strike": STAFF, "blood-nova-sunder": CLUB, "crater-sunder": CLUB,
           "brambleslam-sunder": CLUB}
# The supported skill of a support that does not support the source: the first one whose client types it takes.
OTHERS = ("DespairPlayer", "EntanglePlayer", "GasArrowPlayer", "ShadowstepPlayer", "CombatFrenzyPlayer", "LeapSlamPlayer",
          "InfernalCryPlayer", "EyeOfWinterPlayer", "CorpseCloudPlayer")


def enemy():
    return cs.EnemyProfile("bare", Enemy(), incoming.Hit((("physical", 50.0), ("lightning", 50.0)), 100, hit_rate=1 / 0.7), 10.0)


def source(cls, skill, weapon, level=20, extra=(), **kw):
    items = tuple(extra) + (({"slot": "Weapon 1", "base_id": weapon, "mods": [], "quality": 0},) if weapon else ())
    return cs.Build(cls, 90, skill, level, items=items, rewards=None, **kw)


def granting(snapshot, effect):
    """What the build has to carry for the trigger, as declared stats: the switch, the linked flag, and the trigger stats of the
    first granting modifier or passive that has one a rule reads."""
    out = [(stat, 1, "granting modifier") for stat in (trd.SWITCHES.get(effect), trd.LINKED.get(effect)) if stat]
    for g in snapshot["effects"][effect]["grants"]:
        read = [(s, v[1], "granting modifier") for s, v in g["stats"].items() if s in trd.RULES]
        if read:
            return tuple(out + read)
    return tuple(out)


def specs(scorer, snapshot, effect):
    """The `TriggeredSkill`s to try, one per support that grants the effect, at gem level 20 or the highest it has."""
    entry = snapshot["effects"][effect]
    level = 20 if 20 in entry["levels"] else max(entry["levels"])
    supports = [g["id"] for g in entry["grants"] if g["kind"] == "support"] or [None]
    for support in supports:
        spec = ts.TriggeredSkill(effect, level, by=(support, 1) if support else None)
        sup = snapshot["supports"].get(support)
        if sup and any(trd.RULES[s].other for s in trd.RULES if trd.stat_value((sup,), s, 1) is not None):
            tags = {n: set(scorer.replay.skill_tags(n)) for n in OTHERS}
            for n in OTHERS:
                if matches(sup["allowed"], tags[n]) and not (sup["excluded"] and matches(sup["excluded"], tags[n])):
                    yield replace(spec, on=n)
        else:
            yield spec


def score_one(scorer, snapshot, effect, rarity="unique"):
    """(first scored `TriggeredResult` with a dps, its source skill, reasons of the sources that gave none)."""
    base = ts.TriggeredScenario(rarity, 80, moving_share=1, assume_granted=True, pins=True, events=up.Scenario(
        kill_rate=1, events={n: 1 for n in trd.DECLARED if n not in ("kill", "ms_moving")}, stats=granting(snapshot, effect)))
    reasons = []
    tries = [(spec, sc, part) for sc in (base, replace(base, state_uptime={s: 1 for s in trd.STATES})) for spec in specs(scorer, snapshot, effect)
             for part in (None, 2)]  # 2: a skill whose first stat set has no damage; the states: another skill of the build keeps them up
    for spec, sc, part in tries:
        for cls, skill, weapon in SOURCES:
            try:
                out = ts.score_triggered(scorer, snapshot, source(cls, skill, weapon, extra=(AMULET,)), (replace(spec, part=part),), enemy(), sc)
                why = "; ".join(out.reasons) or "never triggered"
            except (ValueError, KeyError, IndexError) as exc:
                out, why = None, f"{type(exc).__name__}: {exc}"
            if out is not None and out.status == "scored" and out.triggered_dps:
                return out.skills[0], skill, reasons
            reasons.append(f"{skill}: {why}")
    return None, None, reasons


def sweep(scorer, snapshot):
    rows = {}
    for effect, entry in sorted(snapshot["effects"].items()):
        if effect in trd.REFUSED or "Hit" not in entry["types"]:
            rows[effect] = {"status": "refused", "reason": trd.REFUSED.get(effect, trd.NO_HIT)}
            continue
        r, skill, reasons = score_one(scorer, snapshot, effect)
        if r is None:
            rows[effect] = {"status": "refused", "reason": " | ".join(dict.fromkeys(reasons))}
            continue
        rows[effect] = {"status": "scored", "source": skill, "stat": r.trigger["stat"], "event": r.trigger["event"], "part": r.parts[0][0],
                        "declared": r.declared, "rate": round(float(r.rate), 6), "hits": round(float(r.hits), 6),
                        "damage": round(float(r.damage), 4), "dps": round(float(r.dps), 4)}
    return rows


# What an oracle row does not state, and why; the other values of the row are still compared.
NOT_COMPARED = {
    "elemental-expression-ice-strike": (("damage",), "the oracle scores the first stat set, which holds no element; the engine weighs the "
                                                      "three elemental sets by the attributes"),
    "elemental-storm-spark": (("damage",), "the oracle gives no damage for the skill"),
    "crater-sunder": (("rate", "damage", "source_rate"), "the oracle finds no triggering skill, and the engine refuses it: Sunder does not leap"),
}
TOL = 0.002  # relative


# The oracle rounds both ends of a hit's range to whole numbers: on a starting weapon that moves the average by up to half a point, times
# the critical hit factor.
HALF = 0.55


def close(a, b, tol=TOL):
    return a is not None and b is not None and abs(a - b) <= tol * max(abs(b), 1e-12)


def parity(scorer, snapshot, oracle):
    rows, bad = [], []
    for r in oracle["rows"]:
        effect, got = r["triggered"], r["out"].get("triggered", {})
        support = support_of_row(snapshot, effect, r["supports"])
        level = got.get("info", {}).get("level") or 20
        src = replace(source(r["class"], r["source"][0], WEAPONS.get(r["id"]), r["source"][1]), nodes=tuple(r["nodes"]))
        # Supports the hit model reads that are not the granting one stay out: these rows only have the granting support.
        sc = ts.TriggeredScenario("unique", 80, assume_granted=True, events=up.Scenario(stats=granting(snapshot, effect)))
        out = ts.score_triggered(scorer, snapshot, src, (ts.TriggeredSkill(effect, level, by=(support, 1) if support else None),), enemy(), sc)
        row = {"id": r["id"], "effect": effect, "level": level}
        rows.append(row)
        skipped, why = NOT_COMPARED.get(r["id"], ((), ""))
        if why:
            row["not_compared"] = {"values": list(skipped), "reason": why}
        if out.status != "scored":
            row.update(status="refused", reasons=list(out.reasons))
            if len(skipped) == 3:
                continue
            bad.append(f"{r['id']}: {out.reasons}")
            continue
        t = out.skills[0]
        engine = {"rate": float(t.rate), "damage": float(t.damage), "source_rate": float(out.community.rate)}
        theirs = {"rate": got.get("SkillTriggerRate"), "damage": got.get("AverageDamage"), "source_rate": r["out"]["source"].get("Speed")}
        slack = HALF
        if trd.stat_value(snapshot["effects"][effect]["parts"], "support_blood_nova_%_of_current_life_consumed", level):
            # Both take 25% of the Life of their own build: the oracle's build also has the campaign rewards.
            probe, slack = {}, 0.003  # each takes a whole number of Life
            scorer._score(src, enemy(), probe)
            engine["damage"] /= probe["totals"]["Life"]
            theirs["damage"] /= got["Life"]
        checks = {k: close(engine[k], theirs[k]) or (k == "damage" and abs(engine[k] - theirs[k]) <= slack) for k in engine if k not in skipped}
        status = "ok" if all(checks.values()) else "mismatch"
        row.update(status=status, checks=checks, engine=engine, oracle=theirs, hits=float(t.hits))
        if status != "ok":
            bad.append(f"{r['id']}: {status} {engine} {theirs}")
    return rows, bad


def support_of_row(snapshot, effect, supports):
    return next((g["id"] for g in snapshot["effects"][effect]["grants"] if g["kind"] == "support" and g["id"] in supports), None)
