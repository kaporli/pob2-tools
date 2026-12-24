"""Proof run of the buffs that hand on a stat, guard, or ramp (#351) on the client's data.

    python scripts/check_granted_buffs.py --install <PoE2 Steam dir> --tools <client tools> [--json FILE] [--sweep FILE]

Every stat `granted_buffs`, `guard_buffs` and `ramped_buffs` claim is changed in the snapshot, one at a time, on a build that uses the skill: the damage
per second, the hits a build takes, the second it dies or what is left of its pools has to move. Each skill is also scored beside the build without it. Fails
when a claimed stat moves nothing. Takes about three minutes.

--sweep runs the other half instead: every skill over its level and quality, and over duration, cooldown recovery, effect, Life, recovery, damage and speed,
against hits from a thirty-second of the reference enemy's (it never kills) to eight times it (it kills within two seconds). It lists every fall of
the damage up to the death, or of the time lived at the same damage, and fails on one without a reason. Takes about 25 minutes, most of it for the two
pairs of buffs; --only names the skills of a part.

Spec: docs/specs/granted-buffs.md. The result: docs/evidence/GRANTED-BUFFS/proof.json and sweep.json.
"""
import argparse
import copy
import json
import math
import sys
from dataclasses import fields, replace
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pob2-optimizer")]
from check_second_options import AXE, Bench  # noqa: E402

from pob2opt.combat import (block, buffs, dot_taken, elemental, flasks, granted_buffs as grant, guard_buffs as guard, held_buffs as hb, hit_taken,  # noqa: E402
                            incoming, ramped_buffs as ramp, stun, uptime)
from pob2opt.evaluation import client_score as cs, guard_buffs_score, modes, ramped_buffs_score  # noqa: E402

LIFE_FLASK = "Metadata/Items/Flasks/FourFlaskLife5"
POOLS = (("Life", 3000), ("EnergyShield", 2000), ("Armour", 6000), ("Evasion", 3000))
RAGE, LITTLE_RAGE = (("gain_x_rage_on_melee_hit", 5, "check"),), (("gain_x_rage_on_melee_hit", 1, "check"),)
JADE = (("check", guard.JADE_EVERY, 1000), ("check", guard.JADE_MAX, 5))
EVENTS = (("darkness_consumed", 10), ("impale_extracted", 1), ("corpse", 1))
MANY = (("darkness_consumed", 10), ("impale_extracted", 20), ("corpse", 20))
HARD = (("Life", 3000), ("EnergyShield", 2000), ("Armour", 90000))
WARD_REGEN = (("check", "base_ward_regeneration_per_minute", 60000),)
BARE = (("Life", 3000), ("EnergyShield", 2000), ("Evasion", 3000))
SIZES = (F(1, 32), F(1, 16), F(1, 8), F(1, 4), F(1, 2), F(1), F(4), F(8))  # of the reference enemy's hit


def rows(*pairs):
    return tuple(hb.row("check", "", name, "BASE", value) for name, value in pairs)


class Proof:
    def __init__(self, scorer):
        self.sc, self.bench = scorer, Bench(scorer)
        self.mom = next(r.graph_id for r in scorer.replay.keystone_index.values() if "damage_from_mana_first" in r.flags)

    def foes(self, source=None, window=20.0):
        """The reference enemy with its hit in several sizes, so that a small gain decides when one of them kills."""
        hit = self.bench.enemy.hit
        if source:
            hit = incoming.SourcedHit(**{f.name: getattr(hit, f.name) for f in fields(hit)}, source=source)
        return [replace(self.bench.enemy, window_s=window, hit=replace(hit, damage=tuple((k, v * size) for k, v in hit.damage))) for size in SIZES]

    def build(self, kind, skills=(), level=20, items=(), pools=POOLS, **kw):
        b = self.bench.build(kind, buffs=tuple(buffs.BuffSkill(x, level) for x in skills), extra_defence_rows=rows(*pools), rewards="all", **kw)
        return replace(b, items=(*b.items, *items))

    # what a score says, as a list of numbers
    def told(self, got, dps=None):
        if getattr(got, "status", "scored") != "scored":
            raise ValueError(str(got.reasons))
        s = got.survival or {}
        line = (s.get("recovery") or {}).get("timeline") or {}
        cost = (s.get("mana") or {}).get("sustain_seconds")
        out = [got.dps if dps is None else dps, s.get("ehp"), s.get("total_hits"), line.get("died_at_s"), line.get("life_left"), line.get("energy_shield_left"), cost]
        return [None if x is None else round(float(x), 9) for x in out]

    def shift(self, b, score, enemy):
        """Seconds the clock of the build's recovery timeline is ahead of the counted time to death."""
        seen = {}
        self.sc._score(b, (self.crushers() if score.__name__ == "crushed" else self.foes())[enemy], seen)
        return getattr(seen["fight"], "shift", 0.0)

    def plain(self, b):
        return [self.told(self.sc.score(b, foe)) for foe in self.foes()]

    def held(self, b, **scenario):
        scenario = hb.Scenario(**{"events": EVENTS, **scenario})
        return [self.told(self.sc.score_held_buffs(b, foe, scenario)) for foe in self.foes()]

    def crushers(self):
        """Enemies with large Physical hits, and one with many small ones for a minute."""
        foe, out = self.foes()[-1], []
        for size, rate, window in ((4000, 1, 20.0), (8000, 1, 20.0), (16000, 1, 20.0), (400, 3, 60.0)):
            hit = replace(foe.hit, damage=(("physical", size),), hit_rate=rate)
            out.append(replace(foe, hit=hit, window_s=window))
        return out

    def crushed(self, b):
        return [self.told(self.sc.score_held_buffs(b, foe, hb.Scenario())) for foe in self.crushers()]

    def paced(self, b):
        """The dps the build's Mana pays for, with what the uses of its buffs cost, and the seconds lived with them."""
        out = []
        for foe in self.foes():
            got = self.sc.score_mana(b, foe)
            if got.status != "scored" or any("the cost of using" in x for x in got.not_modelled):
                raise ValueError(str((got.reasons, got.not_modelled)))
            uses = got.mana.get("buff_uses", {})
            died = got.community.survival["recovery"]["timeline"]["died_at_s"]
            lived = float(uses["lived_without_s" if "left_out" in uses else "lived_s"]) if uses else 20.0 if died is None else died
            out.append([float(got.dps), None, None, lived if lived < 20 else None, 0, 0, None])
        return out

    def rage(self, b):
        """With much Rage from hits, which fills the pool, and with little."""
        out = []
        for stats in (RAGE, LITTLE_RAGE):
            got = self.sc.score_uptime(b, self.foes()[0], uptime.Scenario(20, stats=stats))
            if got.weighted_dps is None:
                raise ValueError(str(got.reasons))
            out += [float(got.weighted_dps), got.rage.get("average")]
        return out

    def hits(self, b):
        return self.with_pools([self.told(self.sc.score_hit_taken(b, foe)) for foe in self.foes()])

    def blocked(self, b):
        return self.with_pools([self.told(self.sc.score_block(b, foe, block.Scenario(hit_kind="strike"))) for foe in self.foes("strike", 60.0)])

    @staticmethod
    def with_pools(lines):
        """The scores, then the effective pool of each on its own: the time of death moves in whole hits and hides a small change."""
        return [*lines, *(line[1] for line in lines)]

    def drained(self, b):
        """The Mana the build is short of per second, and the damage over time it takes."""
        got = self.sc.score_dot_taken(b, self.foes()[0], dot_taken.Scenario())
        if got.status != "scored":
            raise ValueError(str(got.reasons))
        return [json.dumps({k: got.as_dict()[k] for k in ("pools", "net")}, sort_keys=True), json.dumps(self.sc.score(b, self.foes()[0]).survival.get("mana"), sort_keys=True, default=str)]

    def elemental(self, b):
        got = self.sc.score_elemental(b, self.foes()[0], elemental.Scenario(enemy_level=82, rarity="rare"))
        if got.status != "scored":
            raise ValueError(str(got.reasons))
        return [float(got.dps), 1 - float(got.effects["enemy_output_factor"])]

    def stunned(self, b):
        got = self.sc.score_stun(b, self.foes()[0], stun.Scenario(enemy_level=82, rarity="normal"))
        if got.status != "scored":
            raise ValueError(str(got.reasons))
        return [float(got.dps), float(got.dealt["heavy_stun"]["downtime"])]

    def cases(self):
        """{skill: (build(skills), score(build))}, two scores for a skill whose stats go to different models."""
        shield = ({"slot": "Weapon 2", "base_id": self.bench.shield, "mods": []}, *self.bench.attributes("additional_strength"))
        vest = ({"slot": "Body Armour", "base_id": self.bench.best(lambda b: "/BodyArmours/" in b["id"] and not b["evasion"] and not b["energy_shield"], "armour"), "mods": []}, *self.bench.attributes("additional_strength"))
        ward = ({"slot": "Boots", "base_id": self.bench.best(lambda b: "/Boots/" in b["id"], "ward"), "mods": []}, *self.bench.attributes("additional_strength"))
        bare = lambda s: self.build("spell", s, pools=BARE)  # noqa: E731
        much = lambda b: self.held(b, events=MANY)  # noqa: E731
        spell, slam = (lambda s: self.build("spell", s)), (lambda s: self.build("slam", s))
        mana = lambda s: self.build("spell", s, nodes=(self.mom,))  # noqa: E731
        return {
            "WarmthPlayer": ((spell, self.plain), (mana, self.plain)),
            "TransiencePlayer": ((lambda s: self.build("spell", (*s, "BlessingOfLunarisPlayer")), self.held),),
            "AlchemistsBoonPlayer": ((lambda s: self.build("spell", s, flasks=(flasks.Item(LIFE_FLASK),)), self.plain),),
            "EternalRagePlayer": ((slam, self.rage),), "BerserkPlayer": ((slam, self.rage), (lambda s: self.build("slam", s, counts={"per Rage": 30}), self.drained)),
            "MagmaBarrierPlayer": ((lambda s: self.build("mace", s, items=shield), self.blocked),),
            "SirensScalesPlayer": ((bare, self.hits), (mana, self.drained)),
            "Demon Form and Encase in Jade": ((lambda s: self.build("spell", (*(s and ("DemonFormPlayer", "EncaseInJadePlayer")),), extra_stats=JADE), self.held),
                                              (lambda s: self.build("spell", (*(s and ("DemonFormPlayer", "EncaseInJadePlayer")),), extra_stats=JADE), self.paced)),
            "Demon Form and Self Sacrifice": ((lambda s: self.build("spell", (*(s and ("DemonFormPlayer", "SelfSacrificePlayer")),)), self.held),),
            "OverwhelmingPresencePlayer": ((lambda s: replace(self.build("spell", s), skill="FrostboltPlayer"), self.elemental), (spell, self.stunned)),
            "HeartOfIcePlayer": ((lambda s: replace(self.build("spell", s), skill="FrostboltPlayer"), self.elemental),),
            "SorceryWardPlayer": ((spell, self.plain),),
            "EncaseInJadePlayer": ((lambda s: self.build("spell", s, extra_stats=JADE), self.held),),
            "StoneWardPlayer": ((spell, self.held), (lambda s: self.build("spell", s, pools=HARD), self.crushed)), "CloakOfDarknessPlayer": ((spell, self.held),), "SelfSacrificePlayer": ((spell, self.held),),
            "BarkskinPlayer": ((lambda s: self.build("slam", s, items=vest, pools=BARE), self.held), (lambda s: self.build("slam", s, items=vest, pools=BARE), self.crushed)),
            "DemonFormPlayer": ((spell, self.held), (lambda s: self.build("spell", s, pools=(("Life", 200),)), self.held), (lambda s: self.build("spell", s, extra_stats=(("check", HASTE, 300),)), self.held)), "OakswornFlamePlayer": ((spell, self.held),), "JaggedEdgePlayer": ((slam, self.held), (slam, much)),
            "LeylinesPlayer": ((lambda s: self.build("slam", s, items=ward), self.held), (lambda s: self.build("slam", s, items=ward, extra_stats=WARD_REGEN), self.held)),
            "BastionOfLightPlayer": ((spell, lambda b: self.held(b, stationary=F(1, 5))),), "FeastOfFleshPlayer": ((spell, self.held), (mana, self.held), (lambda s: self.build("spell", s, extra_stats=(("check", "base_cast_speed_+%", 900),)), much))}

    def with_stat(self, effect, stat, change, run):
        """`run()` with one stat of a skill changed at every level."""
        kept, self.sc.held_buffs = self.sc.held_buffs, copy.deepcopy(self.sc.held_buffs)
        try:
            for owner in (effect, "StoneWardActivePlayer"):
                for row in self.sc.held_buffs["skills"][owner]["levels"].values():
                    if stat in row["stats"]:
                        row["stats"][stat] = change(row["stats"][stat])
            return run()
        finally:
            self.sc.held_buffs = kept


def claimed():
    """[(skill, stat)] the three modules claim as read."""
    return [(e.replace("Active", ""), s) for m in (grant, guard, ramp) for e, own in m.skill_claims().items() for s in own]


PLUS = (0, 5, 10, 20, 40, 80, 160)
LEVELS = (1, 5, 10, 15, 20, 25, 30, 40)
QUALITIES = (0, 5, 10, 15, 20)
QUALITY_AT = {"EternalRagePlayer": {"level": 10}}  # from level 20 on it regenerates as much Rage as is lost, and the pool stays full
NO_QUALITY = ("CloakOfDarknessPlayer", "HeartOfIcePlayer")  # the first has none, the Chill effect of the second is not modelled
MORE_TIME, HASTE, ON_SELF, AURA = "skill_effect_duration_+%", "base_cooldown_speed_+%", "buff_effect_on_self_+%", "aura_effect_+%"
CAST, REGEN = "base_cast_speed_+%", "base_life_regeneration_rate_per_minute"
STATS = {MORE_TIME: 1, HASTE: 1, ON_SELF: 1, AURA: 1, CAST: 1, "attack_speed_+%": 1, REGEN: 200}  # raised for every skill, times the number
ROWS = {"Life": ("extra_defence_rows", "Life", "BASE", 10), "Damage": ("extra_rows", "Damage", "INC", 1)}
OWN = {"SorceryWardPlayer": {guard.AEGIS_STRENGTH: 1}, "EncaseInJadePlayer": {guard.JADE_MAX: 0.1}, "MagmaBarrierPlayer": {"additional_block_%": 0.1},
       "LeylinesPlayer": {"base_ward_regeneration_per_minute": 300, "base_maximum_ward": 10}}


def rank(effect, line):
    """How good a told score is: the damage dealt up to the death or the end of the fight, then the time of death. A plain list of numbers ranks as it is."""
    if not isinstance(line, list):
        return (line,)
    end = 99 if line[3] is None else line[3]
    return (round(line[0] * min(end, 20 if effect in hb.SKILL_READ or " and " in effect else 99), 6), end, line[4] + (line[5] or 0))


def variants(effect, b):
    """{what is raised: [(how much, the build)]}."""
    def buff(**kw):
        return replace(b, buffs=tuple(replace(x, **kw) if x.effect == effect or " and " in effect else x for x in b.buffs))
    out = {"level": [(n, buff(level=n)) for n in LEVELS], "quality": [(n, buff(quality=n, **QUALITY_AT.get(effect, {}))) for n in QUALITIES]}
    for stat, unit in {**STATS, **OWN.get(effect, {})}.items():
        out[stat] = [(int(n * unit), replace(b, extra_stats=(*b.extra_stats, ("check", stat, int(n * unit))))) for n in PLUS]
    for name, (field, row, kind, unit) in ROWS.items():
        out[name] = [(n * unit, replace(b, **{field: (*getattr(b, field), hb.row("check", "", row, kind, n * unit))}) if n else b) for n in PLUS]
    return out


COSTS = {"LeylinesPlayer": "skill_leylines_ward_degeneration_per_minute", "DemonFormPlayer": "demon_form_life_loss_per_minute_per_stack"}

def reason(proof, effect, what, case, enemy, step, before, after):
    """Why a score that fell may fall, or None. A cost that rises with the level and a clock that moves are proven by a second run."""
    make, score = case
    if len(before) > 1 and before[1] < 99 and after[1] == 99:
        return "the build now lives, and a use that kills a build that lives without it is not made"
    if score.__name__ == "paced" and after[0] >= rank(effect, score(replace(dict(variants(effect, make((effect,)))[what])[step[1]], buffs=()))[enemy])[0]:
        return "score_mana takes the uses that serve best at the full rate, and the Mana pays for less of them; never less damage than without the buffs"
    skill = "DemonFormPlayer" if effect.startswith("Demon Form and") else effect
    if what == "level" and skill in COSTS:
        stat, by_level = COSTS[skill], dict(variants(effect, make((effect,)))[what])
        low = proof.sc.held_buffs["skills"][skill]["levels"][str(step[0])]["stats"][stat]
        got = proof.with_stat(skill, stat, lambda v: low, lambda: rank(effect, score(by_level[step[1]])[enemy]))
        return f"the client raises {stat} with the level; at the value of the lower level nothing falls" if got[:2] >= before[:2] else None
    if len(before) > 1 and after[1] < before[1]:
        early = [proof.shift(dict(variants(effect, make((effect,)))[what])[x], score, enemy) for x in step]
        per_s = [x[0] / min(x[1], 20) for x in (before, after)]
        if early[1] - early[0] >= before[1] - after[1] - 1e-6 and per_s[1] >= per_s[0] * (1 - 1e-9):
            return "the recovery timeline counts whole hits, and its clock moves against the counted time to death; it did before these buffs"
    if " and " in effect:
        by_step = dict(variants(effect, make((effect,)))[what])
        low, high = (rank(effect, line) for line in finer(lambda: [score(by_step[x])[enemy] for x in step]))
        if high[:2] >= low[:2] and high[:2] >= before[:2]:
            return "the start of a use is chosen from few moments; with every half second up to three nothing falls"
    return None


def finer(run):
    """`run()` with more moments to begin the first use at."""
    kept = guard_buffs_score.ready_at
    more = lambda cast_s, plain_s: [F(0), *(at - cast_s for at in (F(n, 2) for n in range(1, 7)) if at > cast_s)]  # noqa: E731
    guard_buffs_score.ready_at = ramped_buffs_score.ready_at = more
    try:
        return run()
    finally:
        guard_buffs_score.ready_at = ramped_buffs_score.ready_at = kept


def swept(proof, effects=()):
    """({skill: {what: [case, ranks at the least, ranks at the most]}}, [falls: {skill, what, case, enemy, step, before, after, reason}])."""
    out, falls = {}, []
    for effect, pairs in proof.cases().items():
        if effects and effect not in effects:
            continue
        for n, (make, score) in enumerate(pairs):
            if score.__name__ == "drained":  # it shows what a drain costs, which no order ranks
                continue
            for what, steps in variants(effect, make((effect,))).items():
                if " and " in effect:  # a pair takes ten times as long
                    steps = [*steps[:-1:2], steps[-1]]
                seen = [(x, [rank(effect, line) for line in score(b)]) for x, b in steps]
                out.setdefault(effect, {}).setdefault(what, []).append([n, seen[0][1], seen[-1][1]])
                for (x, a), (y, b) in zip(seen, seen[1:]):
                    falls += [{"skill": effect, "raised": what, "case": n, "enemy": k, "step": [x, y], "before": p, "after": q,
                               "reason": reason(proof, effect, what, pairs[n], k, (x, y), p, q)} for k, (p, q) in enumerate(zip(a, b)) if q[:2] < p[:2]]
    return out, falls


def half(value):
    """Half of a stat, towards 0; a flag is taken away."""
    return math.trunc(value / 2) if abs(value) >= 2 else 0


def notables(proof):
    """{passive stat: what the skill's score says without and with it} of the notables that change one of these skills."""
    out = {}
    for effect, stat, first, then in (("SorceryWardPlayer", guard.AEGIS_EVERY, 0, 1), ("DemonFormPlayer", ramp.FLAMES_MAX, 10, 5), ("DemonFormPlayer", ramp.FLAMES_FREE, 0, 1)):
        make, score = proof.cases()[effect][0]
        b = make((effect,))
        one, two = (score(replace(b, extra_stats=(*b.extra_stats, ("check", stat, x)))) for x in (first, then))
        moved = [(x, y) for x, y in zip(one, two) if x != y]
        out[stat] = {"values": [first, then], "score": moved[0] if moved else None}
    return out


def run(proof):
    out, wrong, cases = {}, [], {}
    for effect, pairs in proof.cases().items():
        try:
            for make, score in pairs:
                score(make((effect,)))
            cases[effect] = pairs
        except ValueError as exc:
            wrong.append(f"{effect}: {exc}")
    for effect, stat in claimed():
        name, moved = f"{effect} {stat}", None
        if effect not in cases:
            wrong.append(f"{name}: no case")
            continue
        for make, score in cases[effect]:
            build = make((effect,))
            before = score(build)
            after = proof.with_stat(effect, stat, half, lambda: score(build))
            if before != after:
                k = next(i for i, (a, b) in enumerate(zip(before, after)) if a != b)
                moved = {"score": score.__name__ if score.__name__ != "<lambda>" else "held", "before": before[k], "halved": after[k]}
                break
        out[name] = moved
        wrong += [] if moved else [name]
    return out, wrong


def compared(proof):
    """{skill: {score: [without, with]}} of each skill beside the same build without it."""
    out, wrong = {}, []
    for effect, pairs in proof.cases().items():
        if " and " in effect:  # a pair, for the sweep
            continue
        try:
            out[effect] = [[score(make(())), score(make((effect,)))] for make, score in pairs]
        except ValueError as exc:
            wrong.append(f"{effect}: {exc}")
    return out, wrong


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--sweep", type=Path)
    ap.add_argument("--only", nargs="*", default=(), help="skills of --sweep")
    args = ap.parse_args(argv)
    scorer = modes.standard(args.install.resolve(), args.tools.resolve())
    proof = Proof(scorer)
    if args.sweep:
        steps, falls = swept(proof, args.only)
        for x in falls:
            print(x)
        silent = [k for k, got in steps.items() if k not in NO_QUALITY and all(a == b for _, a, b in got["quality"])]
        idle = {k: [w for w, cases in got.items() if all(a == b for _, a, b in cases)] for k, got in steps.items()}
        print("falls", len(falls), "without a reason", sum(1 for x in falls if not x["reason"]))
        args.sweep.write_text("{" + f'"held_buffs": "{modes.HASHES["held_buffs"]}",\n"changes no score": {json.dumps(idle)},\n"falls": [\n'
                              + ",\n".join(json.dumps(x) for x in falls) + "\n]}\n", encoding="utf-8", newline="\n")
        print("quality changes nothing:", silent)
        return 1 if silent or any(not x["reason"] for x in falls) else 0
    claims, wrong = run(proof)
    for name, got in claims.items():
        print(name, got)
    beside, refused = compared(proof)
    wrong += refused
    for name, got in beside.items():
        print(name, "changes nothing" if all(a == b for a, b in got) else "")
        wrong += [name] if all(a == b for a, b in got) else []
    passive = notables(proof)
    print("notables", passive)
    wrong += [stat for stat, got in passive.items() if got["score"] is None]
    print("wrong:", *wrong, sep="\n")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        body = {"rule": scorer.rule, "held_buffs": modes.HASHES["held_buffs"], "claims": claims, "notables": passive, "beside": beside}
        lines = [f'"{k}": ' + (json.dumps(v) if isinstance(v, str) else "{\n" + ",\n".join(f" {json.dumps(n)}: {json.dumps(x)}" for n, x in v.items()) + "\n}") for k, v in body.items()]
        args.json.write_text("{" + ",\n".join(lines) + "}\n", encoding="utf-8", newline="\n")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
