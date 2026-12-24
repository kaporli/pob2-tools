"""Triggered skills of items, passives and supports against the live client and the saved oracle outputs (#329).

    python scripts/check_triggered_skills.py --install $game --tools $tools [--json docs/evidence/TRIGGERED/check.json]

Two parts. Parity: each oracle row is scored by `evaluation.triggered_score` on the same plain build and a bare enemy, and the trigger
rate, the damage of one trigger and the crit chance are compared. Sweep: every triggered skill with a rule is scored on the first of a
few plain sources that sets it off; a skill that scores is listed with its rate and dps, the rest with the reason. The sweep must give
exactly the skills in `combat.triggered_claims.VERIFIED`. The oracle is a test input, never engine data.
"""
import argparse
import json
from dataclasses import replace
from pathlib import Path

from check_trigger_skills import HASHES
from pob2opt.catalog import (action_profiles, ailments, delivery, elemental_ailments, skill_conversions, skill_costs, skill_geometry,
                             skill_timing, stun, triggered_effects as te, event_effects as ee, granted_effects as ge, typed_v3)
from pob2opt.combat import delivery as delivery_model, event_rules as ev, geometry, granted_rules as gr, incoming, triggered as trd, triggered_claims as claims_module, uptime as up
from pob2opt.combat.mitigation import Enemy
from pob2opt.combat.support_eligibility import matches
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs, modes, triggered_score as ts

W = "Metadata/Items/Weapons/"
STAFF, CLUB = W + "TwoHandWeapons/Staves/FourQuarterstaff1", W + "OneHandWeapons/OneHandMaces/FourOneHandMace1"
BETTER_CLUB = CLUB[:-1] + "4"
SWORD, BOW = W + "TwoHandWeapons/TwoHandSwords/FourTwoHandSword1", W + "TwoHandWeapons/Bows/FourBow1"
DAGGER, TALISMAN = W + "OneHandWeapons/Daggers/EtherealBlade1", W + "TwoHandWeapons/Talismans/Talisman1"
SPIRIT = ("GemcrustSkullUsed", "SpiritDraught1Used", "SpiritDraught2Used")  # the campaign rewards that give the Spirit of a herald
EVENT_ORACLE = Path("docs/evidence/TRIGGERED/event-oracle.json")
EVASION = 2000  # of the sweep's enemy, so that a skill that always hits shows
AMULET = {"slot": "Amulet", "base_id": "Metadata/Items/Amulets/FourAmulet1", "mods": [{"mod_id": "Strength9", "values": [35]}, {"mod_id": "IncreasedPhysicalDamageReductionRating10", "values": [330]},
          {"mod_id": "AddedFireDamage9", "values": [27, 40]}, {"mod_id": "UniqueBaseChanceToPoison1", "values": [25]}, {"mod_id": "UniqueGlobalChanceToBleed1", "values": [50]}]}
# (class, source skill, weapon base), tried in this order.
SOURCES = (("Witch", "FireballPlayer", None), ("Witch", "SparkPlayer", None), ("Monk", "IceStrikePlayer", STAFF), ("Warrior", "SunderPlayer", CLUB),
           ("Warrior", "HaemorrhagePlayer", SWORD), ("Monk", "WaveOfFrostPlayer", STAFF),
           ("Monk", "GaleStrikePlayer", STAFF), ("Ranger", "LightningArrowPlayer", BOW), ("Witch", "FlameblastPlayer", None),
           ("Witch", "FirestormPlayer", None),
           # the skills that release another one
           ("Witch", "ArohonguiBloodMoonPlayer", None), ("Witch", "ShardOfWinterPlayer", None), ("Warrior", "EarthrendPlayer", SWORD), ("Warrior", "RainOfSteelPlayer", SWORD),
           ("Monk", "ShatteringPalmPlayer", STAFF), ("Ranger", "ShadowAssaultPlayer", DAGGER), ("Witch", "CometPlayer", None),
           ("Druid", "BearMaulPlayer", TALISMAN), ("Druid", "WolfShredPlayer", TALISMAN), ("Ranger", "EscapeShotPlayer", BOW))
WEAPONS = {"hollow-resonance-ice-strike": STAFF, "elemental-expression-ice-strike": STAFF, "blood-nova-sunder": CLUB, "crater-sunder": CLUB,
           "brambleslam-sunder": CLUB}
# The supported skill of a support that does not support the source: the first one whose client types it takes.
OTHERS = ("DespairPlayer", "EntanglePlayer", "GasArrowPlayer", "ShadowstepPlayer", "CombatFrenzyPlayer", "LeapSlamPlayer",
          "InfernalCryPlayer", "EyeOfWinterPlayer", "CorpseCloudPlayer", "AncestralWarriorTotemPlayer", "FrostWallPlayer", "GlacialBoltPlayer")
# What the build does not state, as the sweep declares it.
AMOUNTS = {"corpse_life": 50000, "totem_life": 3000, "plague": 5000, "armour_broken": 2000, "bleed_left": 4000, "blood_loss": 6000,
           "overkill": 15000, "enemy_energy_shield": 20000, "venom": 5000, "briarpatch_stored": 200, "rage": 25, "warcry_power": 60}
SCARCE = {"charge_spent": 0.1, "reload": 0.1, "crystal_life_lost": 50}  # fewer Surges than uses of the source, so that each of them counts


def enemy(evasion=0):
    return cs.EnemyProfile("bare", Enemy(evasion=evasion), incoming.Hit((("physical", 50.0), ("lightning", 50.0)), 100, hit_rate=1 / 0.7), 10.0)


def source(cls, skill, weapon, level=20, extra=(), **kw):
    items = tuple(extra) + (({"slot": "Weapon 1", "base_id": weapon, "mods": [], "quality": 0},) if weapon else ())
    return cs.Build(cls, 90, skill, level, items=items, rewards=tuple("passive:QuestFlagRewardPassive" + r for r in SPIRIT), **kw)


def granting(snapshot, effect):
    """What the build has to carry for the trigger, as declared stats: the switch, the linked flag, and the trigger stats of the
    first granting modifier or passive that has one a rule reads."""
    out = [(stat, 1, "granting modifier") for stat in (trd.SWITCHES.get(effect), trd.LINKED.get(effect)) if stat]
    out += [(stat, 1, "granting modifier") for stat in ev.SURGE_SETS.get(effect, ())]
    for g in snapshot["effects"][effect]["grants"]:
        read = [(s, v[1], "granting modifier") for s, v in g["stats"].items() if s in trd.RULES]
        if read:
            return tuple(out + read)
    return tuple(out)


def specs(scorer, snapshot, effect):
    """The `TriggeredSkill`s to try, one per support that grants the effect, at gem level 20 or the highest it has. The engine gives the level of a
    support, of a skill that has the level of its support, and of a skill of the source's gem."""
    entry = snapshot["effects"][effect]
    level = 20 if 20 in entry["levels"] else max(entry["levels"])
    supports = [g["id"] for g in entry["grants"] if g["kind"] == "support"] or [None]
    for support in supports:
        spec = ts.TriggeredSkill(effect, level if not support or effect in scorer.gems["copies"] else None, by=(support, None) if support else None)
        sup = snapshot["supports"].get(support)
        if sup and (effect in gr.RULES and gr.RULES[effect].other or any(trd.RULES[s].other for s in trd.RULES if trd.stat_value((sup,), s, 1) is not None)):
            tags = {n: set(scorer.replay.skill_tags(n)) for n in OTHERS}
            for n in OTHERS:
                if matches(sup["allowed"], tags[n]) and not (sup["excluded"] and matches(sup["excluded"], tags[n])):
                    yield replace(spec, on=n)
        else:
            yield spec


def score_one(scorer, snapshot, effect, rarity="unique"):
    """((first scored `TriggeredResult` with a dps, the source, the spec, the scenario) or None, reasons of the sources that gave none)."""
    base = ts.TriggeredScenario(rarity, 80, moving_share=1, assume_granted=True, pins=True, events=up.Scenario(
        kill_rate=1, events={**{n: 1 for n in trd.DECLARED if n not in ("kill", "ms_moving")}, **SCARCE}, stats=granting(snapshot, effect)),
        amounts=AMOUNTS)
    reasons = []
    tries = [(spec, sc, part) for sc in (replace(base, state_uptime={"detonated": 1, "overkilled": 1}), replace(base, state_uptime={s: 1 for s in trd.STATES})) for spec in specs(scorer, snapshot, effect)
             for part in (None, 2)]  # 2: a skill whose first stat set has no damage; the states: another skill of the build keeps them up
    for spec, sc, part in tries:
        for cls, skill, weapon in SOURCES:
            try:
                src = source(cls, skill, weapon, extra=(AMULET,))
                out = ts.score_triggered(scorer, snapshot, src, (replace(spec, part=part),), enemy(EVASION), sc)
                why = "; ".join(out.reasons) or "never triggered"
            except (ValueError, KeyError, IndexError) as exc:
                out, why = None, f"{type(exc).__name__}: {exc}"
            if out is not None and out.status == "scored" and out.triggered_dps:
                return (out.skills[0], src, replace(spec, part=part), sc), reasons
            reasons.append(f"{skill}: {why}")
    return None, reasons


def sweep(scorer, snapshot):
    rows, found = {}, {}
    for effect, entry in sorted(snapshot["effects"].items()):
        if effect in trd.REFUSED or "Hit" not in entry["types"]:
            rows[effect] = {"status": "refused", "reason": trd.REFUSED.get(effect, trd.NO_HIT)}
            continue
        got, reasons = score_one(scorer, snapshot, effect)
        if got is None:
            rows[effect] = {"status": "refused", "reason": " | ".join(dict.fromkeys(reasons))}
            continue
        r, src, _, _ = found[effect] = got
        rows[effect] = {"status": "scored", "source": src.skill, "stat": r.trigger["stat"], "event": r.trigger["event"], "part": r.parts[0][0],
                        "declared": r.declared, "rate": round(float(r.rate), 6), "hits": round(float(r.hits), 6),
                        "damage": round(float(r.damage), 4), "dps": round(float(r.dps), 4)}
    return rows, found


def _with(parts, stat, change):
    """Copies of the stat sets with the value of a stat changed: `change(value)`, None removes it."""
    out = []
    for p in parts:
        p = {**p, "constants": dict(p["constants"]), "implicit": list(p["implicit"]), "levels": dict(p["levels"])}
        if stat in p["constants"] or stat in p["implicit"]:
            new = change(p["constants"].pop(stat, 1))
            p["implicit"] = [s for s in p["implicit"] if s != stat]
            if new is not None:
                p["constants"][stat] = new
        elif stat in p["levels"]:
            rows = {k: change(v) for k, v in p["levels"].pop(stat).items() if v is not None}
            if None not in rows.values():
                p["levels"][stat] = rows
        out.append(p)
    return out


CHANGES = (("half", lambda v: v // 2), ("double", lambda v: v * 2), ("twentyfold", lambda v: v * 20), ("one", lambda v: 1))


def sensitivity(scorer, plain, snapshot, claims, found):
    """{"effect stat": what each change of the number does to the dps} for every number the claims module names, and the claims
    whose number moves nothing. That a skill always hits, the standard mode reads by itself: `plain` shows it. Events are tried at the sweep's rate and at 50 a second (a limit has to be within reach)."""
    rows, bad = {}, []

    def dps(snap, got, stats=None, busy=False, on=scorer):
        _, src, spec, sc = got
        events = sc.events
        if stats is not None:
            events = replace(events, stats=stats)
        if busy:
            events, sc = replace(events, kill_rate=50, events={n: 50 for n in events.events}), replace(sc, amounts={**sc.amounts, "projectiles": 5})
        out = ts.score_triggered(on, snap, src, (spec,), enemy(EVASION), replace(sc, events=events))
        return out.triggered_dps if out.status == "scored" else None

    def tried(key, got, change_of, on=scorer):
        moved = {}
        for busy in (False, True):
            base = dps(snapshot, got, busy=busy, on=on)
            for name, change in CHANGES:
                try:
                    new = change_of(change, busy)
                except ValueError:
                    new = None
                if new != base:
                    moved.setdefault(name, "not triggered" if not new else round(float(new / base), 4))
        rows[key] = moved
        if not any(isinstance(x, float) for x in moved.values()) and "not triggered" not in (moved.get("half"), moved.get("double")):  # half of a flag is 0, twice a threshold may be too much
            bad.append(f"{key}: no change of the number moves the dps")

    for effect, claim in claims["skills"].items():
        entry = snapshot["effects"][effect]
        for stat in claim["stats"]:
            on = plain if stat == trd.ALWAYS_HIT else scorer
            tried(f"{effect} {stat}", found[effect], lambda change, busy, e=effect, x=entry, s=stat, o=on: dps(
                {**snapshot, "effects": {**snapshot["effects"], e: {**x, "parts": _with(x["parts"], s, change)}}}, found[e], busy=busy, on=o), on)
    for owner, stats in claims["owners"].items():
        for stat in stats:
            effect = next(e for e in found if ge.OWNERS.get(e) == owner)
            tried(f"{owner} {stat}", found[effect], lambda change, busy, o=owner, s=stat, e=effect: dps({**snapshot, "owners": {
                **snapshot["owners"], o: {**snapshot["owners"][o], "parts": _with(snapshot["owners"][o]["parts"], s, change)}}}, found[e], busy=busy))
    for support, stats in claims["supports"].items():
        effect = next(e for e in found if any(g["kind"] == "support" and g["id"] == support for g in snapshot["effects"][e]["grants"]))
        result, src, spec, sc = found[effect]
        got = (result, src, replace(spec, by=(support, None)), sc)  # two tiers of a support can grant the same skill
        for stat in (s for s, (status, _) in stats.items() if status != "missing"):  # a flag has no number to change
            tried(f"{support} {stat}", got, lambda change, busy, k=support, s=stat, g=got: dps(
                {**snapshot, "supports": {**snapshot["supports"], k: _with([snapshot["supports"][k]], s, change)[0]}}, g, busy=busy))
    for stat in (s for s, (status, _) in claims["mods"].items() if status != "missing"):
        effect = next(e for e, got in found.items() if any(r[0] == stat for r in got[3].events.stats))
        rows_ = found[effect][3].events.stats
        tried(f"{effect} (modifier) {stat}", found[effect], lambda change, busy, e=effect, s=stat, old=rows_: dps(
            snapshot, found[e], tuple(x for x in ((n, change(v) if n == s else v, w) for n, v, w in old) if x[1] is not None), busy))
    return rows, bad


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
        out = ts.score_triggered(scorer, snapshot, src, (ts.TriggeredSkill(effect, level if effect in scorer.gems["copies"] or not support else None, by=(support, None) if support else None),), enemy(), sc)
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


EVENT_SOURCES = {"staff": ("IceStrikePlayer", STAFF), "club": ("SunderPlayer", CLUB), "bow": ("LightningArrowPlayer", BOW)}


# Hits come at an even pace and wait for a cooldown (triggered-skills.md, choices 1 and 2): a source a little faster can just miss it.
STEPPED = ("TriggeredHaemocrystalsPlayer",)


def helpful(scorer, snapshot, found):
    """[skill: change] of what should help and lowers the dps of a skill of `event_rules`: more kills, charges and other events, larger
    amounts, a longer state, more duration, recovery, attack speed and damage, quality."""
    bad = []
    stats = {"recovery": "base_cooldown_speed_+%", "duration": "skill_effect_duration_+%", "kept Surges": ev.KEEP_SURGE, "faster Ignite": "faster_burn_%"}
    for effect in sorted(set(ev.PARTS) | {e for e in found if e in gr.RULES or snapshot["effects"][e].get("primary") or any(
            s in trd.stat_keys(snapshot["effects"][e]) for s in (*ev.RULES, *ev.SCALED, *ev.UNSCALED))}):
        _, src, spec, sc = found[effect]

        def dps(factor=1, extra=(), quality=0, amounts=1, states=1, speed=100, more=0, projectiles=None):
            events = replace(sc.events, kill_rate=sc.events.kill_rate * factor, events={n: v * factor for n, v in sc.events.events.items()},
                             stats=sc.events.stats)
            out = ts.score_triggered(scorer, snapshot, replace(
                src, extra_stats=(*src.extra_stats, *extra), speed_pct=speed, extra_more=((more, None),) if more else ()), (replace(spec, quality=quality),), enemy(EVASION), replace(
                sc, events=events, amounts={n: v * amounts for n, v in sc.amounts.items()} | (
                    {"projectiles": projectiles} if projectiles else {}),
                state_uptime={n: v * states for n, v in sc.state_uptime.items()}))
            return out.triggered_dps if out.status == "scored" else None
        if effect in ev.SURGE_SETS:  # more projectiles than Surges lower the dps: the one that lands may carry none (0x1d07710)
            limit = trd.stat_value(snapshot["effects"][effect]["parts"], ev.ONE_PROJECTILE, spec.level)
            row = [dps(100000, projectiles=n) * n / min(n, limit or n) for n in (1, 2, 5)]
            bad += [f"{effect}: the projectiles without a Surge do not explain {row}"] if len(set(row)) > 1 else []
        base = dps()
        steps = {"events": [dps(f) for f in (0.5, 1, 2, 20)], "amounts": [dps(amounts=a) for a in (0.5, 1, 2)], "states": [dps(states=a) for a in (0.5, 1)],
                 "quality": [base, dps(quality=20)], "speed": [base, *(dps(speed=x) for x in (() if effect in STEPPED else (110, 150, 300)))], "damage": [base, dps(more=20), dps(more=100)], **{n: [base, *(dps(extra=(("sweep", s, v),)) for v in (10, 40, 90))] for n, s in stats.items()
                    if n != "faster Ignite" or ev.IGNITES in trd.stat_keys(snapshot["effects"][effect])}}  # an enemy that burns faster is Ignited for less time
        bad += [f"{effect}: more {n} gives {[x if x is None else round(float(x), 3) for x in row]}" for n, row in steps.items()
                if None in row or any(b < a * (1 - 1e-9) for a, b in zip(map(float, row), map(float, row[1:])))]
    return bad


def loadouts(scorer, snapshot):
    """What is wrong with the skills on another weapon, on two weapons and with a totem as the source. A `Build` holds one weapon set, so a
    weapon swap is two builds: the skills that use the weapon follow it, a Spell does not."""
    sc = ts.TriggeredScenario("rare", 80, assume_granted=True, state_uptime={s: 1 for s in trd.STATES}, amounts=AMOUNTS, events=up.Scenario(kill_rate=1))
    names = ("HeraldOfIcePlayer", "ByrnabasTornadoColdPlayer")

    def run(skill, weapons, **kw):
        src = replace(source("Warrior", skill, None), items=tuple({"slot": f"Weapon {n}", "base_id": w, "mods": [], "quality": 0} for n, w in enumerate(weapons, 1)), **kw)
        return ts.score_triggered(scorer, snapshot, src, tuple(ts.TriggeredSkill(n, 20) for n in names), enemy(), sc)
    weak, strong = run("SunderPlayer", (CLUB,)), run("SunderPlayer", (BETTER_CLUB,))
    pair, totem = run("SunderPlayer", (CLUB, CLUB), hands=("Weapon 1", "Weapon 2")), run("AncestralWarriorTotemPlayer", (CLUB,))
    bad = []
    if not weak.status == strong.status == "scored" or not (strong.skills[0].damage > weak.skills[0].damage and strong.skills[1].damage == weak.skills[1].damage):
        bad.append(f"another weapon: {weak.reasons} {strong.reasons} {[(float(a.damage), float(b.damage)) for a, b in zip(weak.skills, strong.skills)]}")
    if pair.community.status != "scored" or not pair.reasons[0].startswith("not covered yet"):
        bad.append(f"two weapons: {pair.community.status} {pair.reasons}")
    if not totem.reasons[0].startswith("not covered yet"):
        bad.append(f"totem: {totem.reasons}")
    return bad


def released_hit(scorer, snapshot, effect, part, armed):
    """(damage of one hit of a skill another skill releases, reasons), on the first source with or without a weapon that releases it."""
    reasons = []
    for spec in specs(scorer, snapshot, effect):
        for cls, skill, weapon in SOURCES:
            if armed != bool(weapon) and effect not in ANY_SOURCE:
                continue
            sc = ts.TriggeredScenario("unique", 80, assume_granted=True, state_uptime={s: 1 for s in trd.STATES}, amounts=AMOUNTS, events=up.Scenario(kill_rate=1, events={n: 1 for n in trd.DECLARED if n not in ("kill", "ms_moving")}))
            out = ts.score_triggered(scorer, snapshot, source(cls, skill, weapon), (replace(spec, part=part),), enemy(), sc)
            if out.status == "scored" and out.triggered_dps:
                return float(out.skills[0].damage), []
            reasons += out.reasons
    return None, list(dict.fromkeys(reasons))


ANY_SOURCE = ("HarbingerOfMadnessPlayer",)  # its source has a weapon, its damage has none


def event_parity(scorer, snapshot, oracle):
    """The damage of one explosion of the heralds, Surges and storms against scripts/event_oracle.py. The oracle has neither the rate nor
    the amounts, so those are declared here: the amounts as none."""
    rows, bad = [], []
    for r in oracle["rows"]:
        effect = r["skill"]
        if effect in claims_module.NO_LAYOUT:
            rows.append({"id": r["id"], "effect": effect, "status": "not compared", "reason": "the oracle gives no damage without an amount"})
            continue
        if len(r["id"]) > len(effect) and r["id"].startswith(effect):
            got, reasons = released_hit(scorer, snapshot, effect, r["part"], bool(r["weapon"]))
            ok = got is not None and (close(got, r["out"]["AverageDamage"]) or r["weapon"] and abs(got - r["out"]["AverageDamage"]) <= HALF)
            rows.append({"id": r["id"], "effect": effect, "status": "ok" if ok else "mismatch", "engine": got, "oracle": r["out"]["AverageDamage"], "reasons": reasons})
            if not ok:
                bad.append(f"{r['id']}: {got} against {r['out']['AverageDamage']} {reasons}")
            continue
        skill, weapon = EVENT_SOURCES.get(r["id"].rsplit("-", 1)[-1], ("FireballPlayer", None))
        sc = ts.TriggeredScenario("rare", 80, assume_granted=True, state_uptime={s: 1 for s in trd.STATES}, amounts={**{n: 0 for n in ev.AMOUNTS}, "projectiles": 1},
                                  events=up.Scenario(kill_rate=1, events={n: 1 for n in ("trap", "charge_spent", "reload")}, stats=granting(snapshot, effect)))
        out = ts.score_triggered(scorer, snapshot, source(r["class"], skill, weapon), (ts.TriggeredSkill(effect, 20),), enemy(), sc)
        got, theirs = float(out.skills[0].damage) if out.status == "scored" else None, r["out"]["AverageDamage"]
        ok = got is not None and (close(got, theirs) or abs(got - theirs) <= HALF)
        rows.append({"id": r["id"], "effect": effect, "status": "ok" if ok else "mismatch", "engine": got, "oracle": theirs, "reasons": list(out.reasons)})
        if not ok:
            bad.append(f"{r['id']}: {got} against {theirs} {out.reasons}")
    return rows, bad


def support_of_row(snapshot, effect, supports):
    return next((g["id"] for g in snapshot["effects"][effect]["grants"] if g["kind"] == "support" and g["id"] in supports), None)


def layout(scorer, snapshot, found):
    """The geometry claims: every scored skill outside `NO_GEOMETRY` is delivered to a declared layout of two targets."""
    bad = []
    places = (geometry.Place("a", 0, 0, 1), geometry.Place("b", 5, 0, 1))
    for effect, (_, src, spec, sc) in found.items():
        if effect in claims_module.NO_LAYOUT:
            continue
        out = ts.score_triggered(scorer, snapshot, src, (spec,), enemy(EVASION), replace(sc, delivery=delivery_model.Scenario(places)))
        if (out.status == "scored") != (effect not in claims_module.NO_GEOMETRY):
            bad.append(f"{effect}: delivery {out.status} {out.reasons}")
        elif out.status == "scored" and out.skills[0].all_targets_dps < out.triggered_dps:
            bad.append(f"{effect}: the layout loses the primary target")
    return bad


def _scaled(node, stat, factor):
    """A copy of nested tables with every value of `stat` multiplied."""
    if not hasattr(node, "items"):
        return node
    return {k: ({n: int(x * factor) for n, x in v.items()} if hasattr(v, "items") else int(v * factor)) if k == stat else _scaled(v, stat, factor)
            for k, v in node.items()}


def undelivered(scorer, snapshot, found, claims):
    """The geometry numbers of the claimed skills that no hit of three layouts depends on, against `NOT_DELIVERED`."""
    layouts = [delivery_model.Scenario(tuple(geometry.Place(f"t{n}", x, y, 1) for n, (x, y) in enumerate(at))) for at in (
        [(x, 0) for x in (0, 5, 12, 18, 24, 30, 45, 60, 90)], [(30, 0), (34, 0), (30, 6), (39, 3), (44, -8), (18, 12), (50, 20)],
        [(10, y) for y in (0, 3, 8, 15, -5, -12, 25)])]
    whole, bad = scorer.skill_geometry, []

    def hits(effect):
        _, src, spec, sc = found[effect]
        out = [ts.score_triggered(scorer, snapshot, src, (spec,), enemy(EVASION), replace(sc, delivery=at)) for at in layouts]
        return [o.skills[0].all_targets_dps if o.status == "scored" else o.reasons for o in out]
    for effect in sorted(e for e in found if claims["skills"][e]["geometry"]):
        keys = set().union(*(claims_module._keys(p) for p in snapshot["effects"][effect]["parts"]))
        base, dead = hits(effect), []
        for stat in sorted(keys & set(skill_geometry.STATS_4)):
            moved = False
            for factor in (0, 0.5, 2, 4):
                tables = {k: {**whole[k], effect: _scaled(whole[k][effect], stat, factor)} for k in ("effects", "parts") if effect in whole[k]}
                try:
                    scorer.skill_geometry = {**whole, **tables}
                    moved = moved or hits(effect) != base
                finally:
                    scorer.skill_geometry = whole
            dead += [] if moved else [stat]
        if set(dead) != set(claims_module.NOT_DELIVERED.get(effect, ())):
            bad.append(f"{effect}: no hit depends on {dead}, the claims say {claims_module.NOT_DELIVERED.get(effect, ())}")
    return bad


def live_scorer(install, tools):
    """The scorer of both checks, with the snapshots its models read."""
    extra = {"elemental": elemental_ailments.capture(install, tools), "ailments": ailments.capture(install, tools),
             "stun": stun.capture(install, tools), "delivery": delivery.capture(install, tools),
             "skill_geometry": skill_geometry.capture(install, tools, 4), "cost": skill_costs.capture2(install, tools),
             "timing": skill_timing.capture2(install, tools), "profile": action_profiles.capture2(install, tools),
             "damage": typed_v3.capture(install, tools, "v3", links2=True), "conversions": skill_conversions.capture(install, tools, links2=True)}
    return cs.from_client(install, tools, {**HASHES, **{k: content_hash(v) for k, v in extra.items()}}, links2=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--oracle", type=Path, default=Path("docs/evidence/TRIGGERED/pob-oracle.json"))
    ap.add_argument("--json", type=Path)
    ap.add_argument("--empowering-json", type=Path, help="also run scripts/check_empowering.py on this scorer and write its rows here")
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    scorer = live_scorer(install, tools)
    if args.empowering_json:
        import check_empowering
        from pob2opt.catalog import empowering
        if check_empowering.report(scorer, empowering.capture(install, tools), args.empowering_json):
            raise SystemExit("empowering check failed")
    standard = modes.standard(install, tools, tree="")
    scorer.gems = standard.gems  # for the levels
    report(standard, scorer, standard.triggered, json.loads(args.oracle.read_text(encoding="utf-8")), args.json)


def report(scorer, plain, snapshot, oracle, path=None):
    """plain: the scorer of `live_scorer`, without the rules of the standard mode the oracle does not have."""
    rows, bad = parity(plain, snapshot, oracle)
    events, more = event_parity(plain, snapshot, json.loads(EVENT_ORACLE.read_text(encoding="utf-8")))
    bad += more
    swept, found = sweep(scorer, snapshot)
    scored = {e for e, r in swept.items() if r["status"] == "scored"}
    if scored != claims_module.VERIFIED:
        bad.append(f"VERIFIED differs from the sweep: {sorted(scored ^ claims_module.VERIFIED)}")
    claims = claims_module.modeled(snapshot)
    moved, dead = sensitivity(scorer, plain, snapshot, claims, found)
    bad += dead + layout(scorer, snapshot, found) + helpful(scorer, snapshot, found) + loadouts(plain, snapshot) + undelivered(scorer, snapshot, found, claims)
    print(f"{len(rows)} oracle rows, {sum(r['status'] == 'ok' for r in rows)} ok; {len(events)} of one explosion, {sum(r['status'] == 'ok' for r in events)} ok; {len(scored)} of {len(swept)} triggered skills scored; "
          f"{len(moved)} claimed numbers, {len(dead)} that move nothing")
    for line in bad:
        print("FAIL", line)
    if path:
        text = json.dumps({"snapshot": content_hash(snapshot), "parity": rows, "event_parity": events, "sweep": swept, "claimed_numbers": moved}, indent=1, sort_keys=True)
        path.write_text(text + chr(10), encoding="utf-8", newline=chr(10))
    if bad:
        raise SystemExit("triggered skill check failed")


if __name__ == "__main__":
    main()
