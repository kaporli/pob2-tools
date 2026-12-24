"""The stats that an older scorer read only with a second option, measured in the standard mode (`evaluation/modes.py`, #388) on the client.

    python scripts/check_second_options.py --install <PoE2 Steam dir> --tools <client tools> [--json docs/evidence/STANDARD-MODE/units.json]

A stat counts when a score moves with it by more than one part in 10000 (`STEP`): the same build is scored with its carrier and with the carrier without that stat
(a skill's own stat: with another value in a copy of the snapshot). A score is the dps, the EHP, the time to death or the moment of death in the recovery timeline, never a report field.
A stat that every build has a use for (`EVERY`: the amount of Mana) has to move it on every plain build of the bench. The bench stops when a build it measures with is refused.
The skills that detonate after a delay are measured by `check_fused_skills.measure`, with the scorer of the mode; a sweep there that lowers a score stops it too.

The record: `stats` and `skills` are the stats that move a score, `no_move` those tried that do not. `gap`, `part`, `refused` and `out`: the skills without a clean number, and `radii`: the second and
third area radii (`scripts/skill_numbers.py`). `digest` is the hash of the rest, so an edit by hand is seen. `scripts/standard_units.py` reads it for the coverage map. It holds client ids only.

Spec: docs/specs/standard-mode.md.
"""
import argparse
import copy
import json
import math
import warnings
from collections import defaultdict
from dataclasses import fields, replace
from pathlib import Path

import check_fused_skills as fused
import check_moving_skills as moving
import check_scorer_options as options
import check_standard_mode as standard
import refused_skills as census
import skill_numbers
from pob2opt.combat import block, buffs, client_hits, incoming, marks, uptime
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs, modes

SCHEMA = "evidence.second_options/2"
STEP = 1e-4  # the least relative change of a score that counts: rounding inside a score stays far below it
WEAPONS = "Metadata/Items/Weapons/"
AXE = WEAPONS + "TwoHandWeapons/TwoHandAxes/FourTwoHandAxe1"
COST = "base_skill_cost_life_instead_of_mana_%"
MAXIMUM_MANA = ("base_maximum_mana", "maximum_mana_+%", "oracle_maximum_mana_+%_final", "vivisection_maximum_mana_+%_final", "ascendancy_beidats_gaze_mana_+_per_X_maximum_life",
                "gain_no_inherent_bonus_from_intelligence")
ALSO = ("FreezingWordPlayer",)  # skills of the coverage map that the census leaves out
EVERY = frozenset(MAXIMUM_MANA)  # these have to move the score on every build of their case


def differs(a, b):
    """Whether two scores (numbers, None for no number, or nested rows of them) differ by more than STEP of the larger."""
    if isinstance(a, (tuple, list)) and isinstance(b, (tuple, list)):
        return len(a) != len(b) or any(differs(x, y) for x, y in zip(a, b))
    if a is None or b is None or isinstance(a, (str, bool, tuple, list)) or isinstance(b, (str, bool, tuple, list)):
        return a != b
    a, b = float(a), float(b)
    return math.isfinite(a) != math.isfinite(b) or math.isfinite(a) and abs(a - b) > STEP * max(abs(a), abs(b))


def refuse(what, reasons):
    raise SystemExit(f"the bench measures nothing with a refused build: {what}: " + "; ".join(map(str, reasons)))


def dies(survival):
    """The moment of death in the recovery timeline, infinite for a build that survives the fight."""
    at = ((survival.get("recovery") or {}).get("timeline") or {}).get("died_at_s")
    return math.inf if at is None else at


class Bench:
    def __init__(self, scorer):
        self.sc, self.enemy = scorer, replace(options.profile(scorer), level=82)
        self.blockable = replace(self.enemy, hit=incoming.SourcedHit(**{f.name: getattr(self.enemy.hit, f.name) for f in fields(self.enemy.hit)}, source="strike"))
        # a hundredth of the damage, so that what is paid and gained between the hits counts
        self.weak = replace(self.enemy, hit=replace(self.enemy.hit, damage=tuple((k, v / 100) for k, v in self.enemy.hit.damage)), window_s=60.0)
        self.maces = next(w["base_id"] for w in scorer.weapons if w["class_id"] == "One Hand Mace")
        self.shield = self.best(lambda b: scorer.block["offhand"].get(b["id"]) == "TowerShield", "armour")
        self.vest = self.best(lambda b: "/BodyArmours/" in b["id"], "evasion")

    def best(self, kind, value):
        """The worn base of a kind with the most armour or evasion."""
        return max((b for b in self.sc.armour.values() if kind(b)), key=lambda b: (b[value], b["id"]))["id"]

    # builds
    def attributes(self, stat):
        """Two rings and an amulet with the highest value of an attribute, for what a base asks for."""
        value, mod = max((m["stats"][0][1][1], k) for k, m in self.sc.gear.items() if not m["granted"] and [s for s, _ in m["stats"]] == [stat])
        return tuple({"slot": slot, "base_id": base, "mods": [{"mod_id": mod, "values": [value]}]} for slot, base in (("Ring 2", "Iron Ring"), ("Amulet", "Crimson Amulet"), ("Belt", "Rawhide Belt")))

    def build(self, kind, **kw):
        cls, skill, level, weapon = {"spell": ("Witch", "FireballPlayer", 20, "Withered Wand"), "slam": ("Warrior", "GuillotineDropPlayer", 10, AXE),
                                     "mace": ("Warrior", "Melee1HMacePlayer", 20, self.maces)}[kind]
        items = [{"slot": "Weapon 1", "base_id": weapon, "mods": []}] if kind != "shield" else []
        return cs.Build(cls, 90, skill, level, items=tuple(items), **{"rewards": None, "enemy_level": 82, "rarity": "Rare", "distance": 1.5, **kw})

    def nodes(self, stat):
        return [g for _, g in sorted((len(n["stats"]), int(g)) for g, n in self.sc.passives.items() if str(g).isdigit() and any(s == stat for s, _ in n.get("stats", ())))]

    def mods(self, stat):
        return [k for _, k in sorted((len(m["stats"]), k) for k, m in self.sc.gear.items() if not m["granted"] and any(s == stat and hi for s, (_, hi) in m["stats"]))]

    # scores
    def plain(self, build, enemy=None):
        r = self.sc.score(build, enemy or self.enemy)
        return None if r.status != "scored" else (r.dps, r.survival["ehp"], r.survival["time_to_death"], dies(r.survival))

    def blocked(self, build):
        """`score_block` against the hit in several sizes over a minute, so that what a block gives back decides when the character dies."""
        out = []
        for size in (1, 4, 10, 16, 25):
            hit = replace(self.blockable.hit, damage=tuple((k, v / size) for k, v in self.blockable.hit.damage))
            r = self.sc.score_block(build, replace(self.blockable, hit=hit, window_s=60.0), block.Scenario(hit_kind="strike"))
            if r.status != "scored":
                return None
            out.append((r.dps, r.survival["ehp"], r.survival["time_to_death"], dies(r.survival)))
        return out

    def hit_blocked(self, build):
        return self.plain(build, self.blockable)

    def long_fight(self, build):
        return self.plain(build, self.weak)

    def derived(self, build):
        r = self.sc.score_uptime(build, self.enemy, uptime.Scenario(derive_kills=True))
        return None if r.weighted_dps is None else (r.weighted_dps,)

    def carried(self, stat, build, score, slot="Ring 1", base="Iron Ring", most=6):
        """The first carrier with which the score moves, as (kind, id), or None. Stops when the build, or every carrier on it, is refused."""
        if score(build) is None:
            refuse(stat, self.sc.score(build, self.enemy).reasons or [score.__name__])
        measured = 0
        for source, kind, ids in ((self.sc.passives, "node", self.nodes(stat)), (self.sc.gear, "mod", self.mods(stat))):
            for c in ids[:most]:
                key = c if c in source else str(c)
                kept, got = source[key], []
                for hidden in (False, True):
                    stats = [s for s in kept["stats"] if not hidden or s[0] != stat]
                    if kind == "node":
                        b = replace(build, nodes=tuple(dict.fromkeys((*build.nodes, c))))
                    else:
                        mod = [{"mod_id": c, "values": [hi or lo for _, (lo, hi) in stats]}] if stats else []
                        old = next((i for i in build.items if i["slot"] == slot), {"slot": slot, "base_id": base, "mods": []})
                        b = replace(build, items=(*(i for i in build.items if i["slot"] != slot), {**old, "mods": [*old["mods"], *mod]}))
                    try:
                        source[key] = {**kept, "stats": stats}
                        got.append(score(b))
                    except (KeyError, ValueError):
                        got.append(None)
                    finally:
                        source[key] = kept
                measured += None not in got
                if None not in got and differs(*got):
                    return [kind, str(c)]
        if not measured:
            refuse(stat, ["no carrier gives a scored build"])
        return None

    def moved(self, stat, tries):
        """The carrier of the first case that moves; of a stat in EVERY only when all of them move."""
        got = [self.carried(stat, build, score) for build, score in tries] if stat in EVERY else (self.carried(stat, build, score) for build, score in tries)
        return next((c for c in got if c), None) if stat not in EVERY or all(got) else None


def cases(b):
    """{stat of a mod or a passive: [(build, score), ...]}, tried in turn."""
    pays = tuple(b.nodes(COST)[:3])
    blood = tuple(b.nodes("keystone_blood_magic")[:1])
    spell, slam, mace = b.build("spell"), b.build("slam"), b.build("mace")
    shield = replace(mace, items=(*mace.items, {"slot": "Weapon 2", "base_id": b.shield, "mods": []}, *b.attributes("additional_strength")), nodes=tuple(b.nodes("additional_block_%")[:8]))
    charged = b.mods("base_maximum_energy_shield")[-1]
    warded = replace(shield, items=tuple({**i, "mods": [*i["mods"], {"mod_id": charged, "values": [hi or lo for _, (lo, hi) in b.sc.gear[charged]["stats"]]}]} if i["slot"] == "Amulet" else i
                                         for i in shield.items))
    evader = cs.Build("Ranger", 90, "FireballPlayer", 20, items=({"slot": "Body Armour", "base_id": b.vest, "mods": []}, *b.attributes("additional_dexterity")), rewards=None,
                      enemy_level=82, rarity="Rare", distance=1.5, nodes=tuple(dict.fromkeys(b.nodes("evasion_rating_+%")[:12] + b.nodes("base_deflection_rating_%_of_evasion_rating")[:8])))
    out = {s: [(spell, b.plain), (slam, b.plain), (mace, b.plain)] for s in MAXIMUM_MANA}
    out |= {s: [(slam, b.derived), (mace, b.derived)] for s in ("attack_damage_+%_while_not_on_low_mana", "attack_speed_+%_while_not_on_low_mana",
                                                                "attack_speed_+%_while_on_full_mana", "skill_speed_+%_while_on_full_mana")}
    out |= {s: [(spell, b.derived)] for s in ("cast_speed_+%_while_on_full_mana", "spell_damage_+%_per_200_mana_spent_recently")}
    out |= {s: [(b.build("spell", nodes=n), b.derived) for n in (pays, blood)] for s in (
        "spell_damage_+%_with_spells_that_cost_life", "spells_gain_%_physical_damage_if_they_cost_life", "non_skill_all_damage_%_to_gain_as_chaos_per_3_life_cost")}
    out |= {s: [(spell, b.long_fight), (b.build("spell", nodes=pays), b.long_fight)] for s in (COST, "base_skill_gain_life_cost_%_of_mana_cost")}
    out["base_damage_taken_+%"] = [(spell, b.plain)]
    out["keystone_glancing_blows"] = [(evader, b.plain)]
    out |= {s: [(shield, b.blocked), (warded, b.blocked)] for s in (
        "regenerate_%_armour_as_life_over_1_second_on_block", "gain_guard_equal_to_%_of_damage_blocked_on_block", "energy_shield_recharges_on_block_%",
        "energy_shield_%_to_lose_on_block", "damage_blocked_%_recouped_as_mana", "recover_energy_shield_equal_to_%_of_armour_rating_over_4_seconds_on_block")}
    return out


def changed(snapshot, effect, stat):
    """Copies of the snapshot with other values of the skill's own stat."""
    for change in (lambda v: 0, lambda v: v // 2, lambda v: v * 2, lambda v: v + 30):
        other, seen = copy.copy(snapshot), []
        key = "skills" if "skills" in snapshot else "effects"

        def walk(x):
            if isinstance(x, dict):
                if type(x.get(stat)) is int:
                    x[stat] = change(x[stat])
                    seen.append(stat)
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        other[key] = {**snapshot[key], effect: copy.deepcopy(snapshot[key][effect])}
        walk(other[key][effect])
        if seen:
            yield other


def moves(scorer, attribute, effect, stat, score):
    kept = getattr(scorer, attribute)
    before = score()
    if before is None:
        refuse(f"{effect} {stat}", ["no number"])
    measured = 0
    try:
        for other in changed(kept, effect, stat):
            setattr(scorer, attribute, other)
            after = score()
            measured += after is not None
            if after is not None and differs(before, after):
                return True
    finally:
        setattr(scorer, attribute, kept)
    if not measured:
        refuse(f"{effect} {stat}", ["no other value gives a number"])
    return False


MARK_STATS = {
    "AssassinsMarkPlayer": ("apply_X_critical_weakness_when_your_marks_activate", "base_skill_effect_duration", "critical_weakness_effect_+%",
                            "modifiers_to_mark_effect_also_apply_to_critical_weakness", "skill_buff_grants_enemy_immobilisation_buildup_+%"),
    "FreezingMarkPlayer": ("base_secondary_skill_effect_duration", "base_skill_effect_duration", "freezing_mark_damage_buff_damage_%_to_gain_as_cold",
                           "freezing_mark_hit_damage_freeze_multiplier_+%_final"),
    "VoltaicMarkPlayer": ("base_secondary_skill_effect_duration", "base_skill_effect_duration", "thaumaturgist_mark_damage_buff_damage_%_to_gain_as_lightning",
                          "thaumaturgist_mark_hit_damage_electrocute_multiplier_+%")}
HELD_STATS = {
    "ShockAndAwePlayer": ("active_skill_hundred_times_generates_glory_per_shock", "active_skill_requires_X_glory", "base_skill_effect_duration",
                          "skill_buff_maximum_added_attack_lightning_damage_to_grant", "skill_buff_minimum_added_attack_lightning_damage_to_grant"),
    "UnboundAvatarPlayer": ("ailment_bearer_elemental_damage_+%_final", "ailment_bearer_required_stacks_to_use", "base_skill_effect_duration"),
    "ScavengedPlatingPlayer": ("base_skill_effect_duration", "scavenged_plating_armour_+%_final_per_stack", "scavenged_plating_maximum_stacks_display")}


def always_hits(sc, enemy, found):
    """[(skill, stat, moved)] of the clean stat sets that make no accuracy roll in the mode, with and without the roll. enemy: one with evasion."""
    out, kept = {}, sc.replay.always_hits
    for skill, part in sorted(kept):
        s = found.get(skill, {}).get(str(part))
        if s is None or s[0] != skill_numbers.CLEAN:
            continue
        got = []
        for sure in (kept, frozenset()):
            sc.replay.always_hits = sure
            try:
                r = sc.score(replace(s[2], enemy_level=82), enemy)
            finally:
                sc.replay.always_hits = kept
            got.append(r.dps if r.status == "scored" else None)
        if None in got:
            refuse(f"{skill} {client_hits.ALWAYS_HIT}", r.reasons)
        out[skill] = out.get(skill, False) or differs(*got)
    return [(skill, client_hits.ALWAYS_HIT, moved) for skill, moved in out.items()]


def own_stats(b, found):
    """[(skill, stat, moved)] of the skills' own stats. found: `skill_numbers.states`."""
    sc, out = b.sc, always_hits(b.sc, b.enemy, found)
    # 50 (100) times the damage stands for the gear that fills the bar of a level 82 monster, as in `check_curse_warcry.py`
    caster = cs.Build("Witch", 90, "IceNovaPlayer", 20, rewards=None, enemy_level=82, extra_more=((4900, None),))
    window = replace(b.enemy, window_s=30.0)
    for mark, stats in MARK_STATS.items():
        build = {"VoltaicMarkPlayer": replace(caster, skill="SparkPlayer"), "AssassinsMarkPlayer": replace(caster, extra_more=((9900, None),))}.get(mark, caster)
        rows = (("declared", "base_lightning_damage_can_electrocute", 1),) if mark == "VoltaicMarkPlayer" else ()

        def score():
            r = sc.score_mark(build, window, marks.Scenario((mark, 20), rows))
            return None if r.status != "scored" else (r.dps, r.survival and r.survival["time_to_death"])
        out += [(mark, s, moves(sc, "curse_warcry", mark, s, score)) for s in stats]
    staff = next(w["base_id"] for w in sc.weapons if w["class_id"] == "Warstaff")
    for held, stats in HELD_STATS.items():
        for skill, items in (("TempestFlurryPlayer", ({"slot": "Weapon 1", "base_id": staff, "mods": []},)), ("ArcPlayer", ())):
            build = cs.Build("Monk", 90, skill, 20, items=items, rewards="all", enemy_level=82, rarity="Unique", extra_more=((900, None),),
                             buffs=(buffs.BuffSkill(held, 20),))

            def score():
                r = sc.score_held_buffs(build, window, None)
                return None if r.status != "scored" else (r.dps, r.survival["ehp"], r.survival["armour"])
            found = [(held, s, moves(sc, "held_buffs", held, s, score)) for s in stats]
            if any(m for _, _, m in found):
                break
        out += found
    opened, skills = sc.open_skills, json.loads(moving.CENSUS.read_text(encoding="utf-8"))["skills"]
    bow = census.plain_bases(sc.replay).get("Crossbow")
    for shot, ammo in sorted(opened.ammo.items()):
        for stat in ("base_number_of_crossbow_bolts", "active_skill_reload_speed_+%_final"):
            if shot not in skills or not opened.value(ammo, stat, skills[shot]["level"]):
                continue
            kept, got = opened.values, []
            for more in (0, 1):
                parts = copy.deepcopy(kept[ammo])
                parts["1"][stat]["base"] += more
                opened.values = {**kept, ammo: parts}
                r = census.run(sc, shot, skills[shot]["level"], 1, bow, None)
                got.append(r.dps if r.status == "scored" else None)
            opened.values = kept
            if None not in got:
                out.append((ammo, stat, differs(*got)))
            elif skill_numbers.BENCH.search("; ".join(r.reasons)):
                refuse(f"{ammo} {stat}", r.reasons)  # else the engine refuses the shot: nothing is measured, and `refused` has it
    record = json.loads((moving.CENSUS.parent / "moving.json").read_text(encoding="utf-8"))["moves"]
    snap, bases = sc.movement, census.plain_bases(sc.replay)
    for skill in sorted(set(record) & {i for i, s in skills.items() if not any("scored" in p for p in s["before"].values())}):
        row = skills[skill]
        part, classes = next((p, r["scored"]) for p, r in census.after(row).items() if "scored" in r)
        charges, pair = census.declared(row, part)
        build = census.build(skill, row["level"], int(part), bases.get(classes[0]) if classes else None, charges, pair)
        before = moving.route(sc, build)
        if not isinstance(before, list):
            refuse(skill, [before])
        for stat in record[skill]:
            sc.movement = {**snap, "effects": {**snap["effects"], skill: copy.deepcopy(snap["effects"][skill])}}
            for held in moving.values(sc.movement["effects"][skill], stat):
                held[stat] = moving.other(stat, held[stat])
            after = moving.route(sc, build)
            out.append((skill, stat, isinstance(after, list) and differs(before, after)))
        sc.movement = snap
    found, lower = fused.measure(sc, skills)  # the skills that detonate after a delay, over a row of targets too
    if lower:
        raise SystemExit(f"a sweep lowers a score in the mode: {lower}")
    for skill, row in found.items():
        if row["opened"]:
            out += [(skill, s, s in row["hit"] + row["delivery"]) for s in dict.fromkeys((*row["tried_hit"], *row["tried_delivery"]))]
    return out


def numbers(sc, rows, found, census_ids):
    """The parts of the record on skills without a clean number. `refused` is grouped by the reason; `also`: the ids tried outside the census; `out`: the skills no player can get."""
    open_, refused = skill_numbers.open_stats(sc, found, rows), defaultdict(list)
    for skill, x in open_.items():
        if x["state"] == skill_numbers.REFUSED:
            refused["; ".join(x["why"])].append(skill)
    return {"also": sorted(set(found) - census_ids), "gap": {s: x["why"] for s, x in open_.items() if x["state"] == skill_numbers.GAP}, "refused": dict(sorted(refused.items())),
            "part": {s: {"why": x["why"], "stats": x["stats"]} for s, x in open_.items() if x["state"] == "part"},
            "out": sorted(s for s, r in rows.items() if "out" in r), "dots": skill_numbers.dots(sc, rows),
            "radii": skill_numbers.radii(sc, rows, found, fused.area_nodes(sc), differs)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    warnings.filterwarnings("ignore")
    b = Bench(modes.standard(args.install.resolve(), args.tools.resolve(), tree=""))
    rows = json.loads(standard.CENSUS.read_text(encoding="utf-8"))["skills"]
    census_ids, rows = set(rows), {**rows, **{s: {"level": 20, "before": {"1": {}}} for s in ALSO}}
    states = skill_numbers.states(b.sc, rows)
    stats, still = {}, []
    for stat, tries in cases(b).items():
        found = b.moved(stat, tries)
        if found:
            stats[stat] = found
        else:
            still.append(stat)
    own = defaultdict(list)
    for skill, stat, moved in own_stats(b, states):
        if moved:
            own[skill].append(stat)
        else:
            still.append(f"{skill}: {stat}")
    print(len(stats), "stats and", sum(map(len, own.values())), "own stats of", len(own), "skills move a score. No move:", *still, sep="\n  ")
    out = {"schema": SCHEMA, "mode": modes.MODE, "pins": content_hash(modes.HASHES), "options": content_hash(modes.OPTIONS), "stats": dict(sorted(stats.items())),
           "skills": {k: sorted(v) for k, v in sorted(own.items())}, "no_move": sorted(still), **numbers(b.sc, rows, states, census_ids)}
    if args.json:
        args.json.write_text(json.dumps({**out, "digest": content_hash(out)}, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
