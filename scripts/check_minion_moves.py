"""One run per minion stat and minion kind the coverage map counts as scored (#330): the stat, added to the score of that kind, must change a number.

`combat.minion_reach` says which kinds a stat is scored for. For each pair this script scores a scenario of the kind with and without the stat, in the scenarios of `cases`
until one moves, and lists every pair where none does. A chosen monster is one of the kind's that has the effect the stat needs; a gem minion has a gem of that sort. The own
stats of a summon skill are changed in the skill itself. The spike of an offering and the Clerics are scored through the minions they help, with the stat on them alone.
What counts as a number: `NUMBERS`.

`ways` adds a monster for each way a chosen monster comes to its damage (an effect an action sets off, damage over time, once a life, a declared rate, ...) and the stats
that must move that one.

`Reach.held` names the pairs no value a build can have changes, and the coverage map does not count them. They are run too: a value that moves one makes the script fail.

The value a stat gets is one a build can have (`stated`): the smallest and the largest a single modifier, passive, soul core or skill gem of the client states for it, and three times the
largest for several of them; `PLAIN` for a stat only the game's own data names. A pair no such value moves is tried with negative and huge values too: then it is listed under
`only_beyond` with the reason of its group (`WHY`), the coverage map must not claim it, and the script fails.

    python scripts/check_minion_moves.py --install GAME --tools TOOLS --json docs/evidence/MINION-SKILLS/moves.json
"""
import argparse
import itertools
import json
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pob2-optimizer")]
import coverage_map  # noqa: E402

from pob2opt.catalog.minion_skills import NO_GROUP, USERS  # noqa: E402
from pob2opt.catalog.minion_triggers import LINKS  # noqa: E402
from pob2opt.combat import enemy_presets, minion_effects as me, minion_kinds, minion_mods as mm, minion_reach, minions, offerings  # noqa: E402
from pob2opt.combat.buffs import BuffSkill  # noqa: E402
from pob2opt.combat.deployables import Socketed  # noqa: E402
from pob2opt.evaluation import client_score as cs, cleric_score, minion_gem_score as mg, minion_score as ms, modes, offering_score  # noqa: E402

BUILD = cs.Build("Witch", 90, "FireballPlayer", 20, rewards=None)
WARRIORS, SPECTRES = "SummonSkeletalWarriorsPlayer", "SummonSpectrePlayer"
NUMBERS = ("dps", "dps_attacked", "damage_per_summon")  # and the player's time to death and the Spirit cost
PLAIN, SEVERAL = (1, 5, 50), 3  # values of a stat no source of the client states, and how many of the largest a build adds up
BEYOND = (-9, -40, -97, 20000)  # values no build has: they show that a pair is read and that something holds it at what a build can have
WHY = (("max", "the minion is not at the maximum, so a higher one changes nothing"), ("resist", "the resistance is over the maximum"), ("regen", "the regeneration is far below a hit"),
       ("duration", "the minions last as long as they are needed"), ("speed", "a cooldown and not the use time holds the minion back"), ("", "a cap or a threshold holds the number"))
PLAYER_DOMAINS = {1, 10, 11, 29, 30}  # items, crafted, jewels, reforged, conquerors (scripts/coverage_map.py counts the same)
RATES = ((F(1, 2), 1 / 0.7), (F(1, 10), 1 / 0.7), (F(1, 100), 5.0), (F(1, 40), 5.0), (F(5), 1 / 0.7), (F(1, 15), 2.0), (F(1, 6), 2.0), (F(1, 20), 3.0), (F(3, 100), 5.0), (F(1, 4), 2.0))  # (share of the preset hit, hits a second) of the enemy
GEMS = {"HydraPlayer": {"spell": "FireballPlayer"}, "DemonMagusPlayer": {"spell": "FireballPlayer"}, "DeadRingerPlayer": {"spell": "FireballPlayer"}}
# Rows both scores have, for a stat that scales something: resistances near the cap, regeneration, an ailment, an elemental gain, more life.
RICH = tuple(("context", st, v) for st, v in (("minion_elemental_resistance_%", 40), ("minion_chaos_resistance_%", 60), ("minion_life_regeneration_rate_per_minute_%", 300),
                                              ("minions_chance_to_poison_on_hit_%", 30), ("allies_in_presence_damage_%_to_gain_as_fire", 30), ("minion_maximum_life_+%", 40),
                                              ("totem_life_+%", 40), ("minion_evasion_rating_+%", 40)))
# Resistances over the maximum, as four of the largest rolls give: there the maximum counts.
CAPPED = tuple(("context", st, 100) for st in ("minion_elemental_resistance_%", "minion_chaos_resistance_%"))
# A higher maximum, for a minion whose own resistance is at the plain one.
RAISED = (("context", "minion_maximum_all_elemental_resistances_%", 15),)
# With values beyond only: a minion that is slow anyway, for a speed that only matters while the use time and not a cooldown is what holds the minion back.
SLOW = (("context", "minion_attack_and_cast_speed_+%", -98),)
# With values beyond only: a minion that takes much more elemental damage than physical damage.
WEAK = (("context", "minion_elemental_resistance_%", -97),)
# A spike whose physical damage is partly cold.
COLD = (("context", "support_crazed_minions_minion_non_skill_base_physical_damage_%_to_convert_to_cold_if_revived_recently", 50),)
CONTEXTS = {(): "", RICH: "rich", CAPPED: "capped", RAISED: "raised", (*RICH, *RAISED): "rich and raised", SLOW: "slow", WEAK: "weak", COLD: "cold"}
STATES = mm.CONDITIONS - {mm.OFFERINGS}
COUNTED = {"active_minions": 2, "tribute": 100, "devotion": 100, "rage": 30, "recent_attack_crits": 5, "puppet_master": 10}


def stated(install, tools):
    """{stat: (smallest, largest)} a single modifier of a player's item or jewel, a passive, a soul core or a skill gem of the client states."""
    from pob2opt.chayula.client import read_files
    n = range(1, 9)
    t = read_files(install, tools, (), (
        ("Stats", ("Id",)), ("Mods", ("Domain", *(f"Stat{i}" for i in n), *(f"Stat{i}Value" for i in n))), ("PassiveSkills", ("Stats", *(f"Stat{i}Value" for i in range(1, 5)))),
        ("SoulCoreStats", ("Stats", "StatsValues", "BondedStats", "BondedStatsValues")), ("GrantedEffectStatSets", ("ConstantStats", "ConstantStatsValues")),
        ("GrantedEffectStatSetsPerLevel", ("AdditionalStats", "AdditionalStatsValues"))))[3]["tables"]
    found = {}

    def add(rows, values):
        for row, v in zip(rows or (), values or ()):
            if row is not None and v is not None:
                found.setdefault(t["Stats"][row]["Id"], set()).update(v if isinstance(v, list) else (v,))
    for m in t["Mods"]:
        if m["Domain"] in PLAYER_DOMAINS:
            add([m[f"Stat{i}"] for i in n], [m[f"Stat{i}Value"] for i in n])
    for p in t["PassiveSkills"]:
        add(p["Stats"], [p[f"Stat{i}Value"] for i in range(1, 5)])
    for x in t["SoulCoreStats"]:
        add(x["Stats"], x["StatsValues"])
        add(x["BondedStats"], x["BondedStatsValues"])
    for x in t["GrantedEffectStatSets"]:
        add(x["ConstantStats"], x["ConstantStatsValues"])
    for x in t["GrantedEffectStatSetsPerLevel"]:
        add(x["AdditionalStats"], x["AdditionalStatsValues"])
    return {k: (min(v), max(v)) for k, v in found.items()}


def values(ranges, stat):
    """The values a build can have of a stat, the usual one first."""
    if stat not in ranges or ranges[stat] == (0, 0):
        return PLAIN
    low, high = ranges[stat]
    return tuple(dict.fromkeys(x for x in (high, SEVERAL * high, low) if x))


class Check:
    def __init__(self, scorer, reach, survey, ranges):
        self.sc, self.reach, self.survey, self.ranges, self.seen = scorer, reach, survey, ranges, {}
        dex = sorted((int(k) for k, n in scorer.passives.items() if isinstance(n, dict) and [s for s, _ in n.get("stats", ())] == ["base_dexterity"]))
        shares = {"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": F(2, 5)}
        preset = enemy_presets.natural(scorer.monsters, scorer.rules, 82)
        self.enemies = [cs.profile(preset, shares, m, crit_chance=5, hit_rate=r) for m, r in RATES]
        self.enemies += [cs.profile(preset, only, m, crit_chance=5, hit_rate=r) for only in ({"physical": 1}, {"fire": 1, "cold": 1, "lightning": 1}, {"chaos": 1}) for m, r in RATES[:5]]
        on_tree = [n for n in dex if scorer.score(replace(BUILD, nodes=(n,)), self.enemies[0]).status == "scored"]
        self.build = replace(BUILD, nodes=tuple(on_tree[:15]))  # some dexterity, for the stats that count it

    def gem(self, summon, sort):
        """A gem of the sort the minion scores: the first of the survey that is not refused."""
        refused = self.survey["gems"][summon]["refused"]
        scored = [k for k, x in self.survey["gems"][summon]["kinds"].items() if x["scored"]]
        wants, typed = sort if sort in scored else scored[0], {"physical": {"Physical"}, "poison": {"Physical", "Chaos"}, "elemental": {"Fire", "Cold", "Lightning"}}.get(sort, set())
        if wants in GEMS.get(summon, ()) and not typed:
            return GEMS[summon][wants], ()
        for gem in sorted(json.loads((ROOT / "docs/evidence/GEM-LEVELS/reach.json").read_text(encoding="utf-8"))["gems"]):
            types, needs = self.sc.replay._tags.get(gem), self.sc.replay.required_classes(gem)
            if not types or gem in refused or ("Attack" in types) != (wants == "attack") or typed and not typed & set(types) or mg.refused(self.sc.minion_skills, summon, gem, types, needs and needs[1]):
                continue
            for base in self.bases() if summon in mg.WORN else [None]:
                worn = ({"slot": "Weapon 1", "base_id": base, "mods": []},) if base else ()
                if self.score(self.scenario(summon, sockets=(Socketed(gem, 19),), worn=worn)).minion_dps:
                    return gem, worn
        if not typed:
            raise ValueError(f"{summon}: no scored gem")
        return self.gem(summon, wants)  # none with that type: the scenarios add such damage

    def bases(self):
        from deployables_socketed_survey import weapon_bases
        return [b for b in weapon_bases(self.sc.replay) if b]

    @staticmethod
    def scenario(skill, **kw):
        kw.setdefault("conditions", STATES)
        kw.setdefault("enemy_level", 82)
        kw["counts"] = {"corpses_per_minute": 60, "ravens": 20, minion_kinds.USES: 60, **kw.get("counts", {})}
        return ms.Scenario(skill, kw.pop("gem_level", 19), **kw)

    def score(self, scenario, enemy=0, build=None):
        return self.sc.score_minions(build or self.build, self.enemies[enemy], scenario)

    def cases(self, kind, sort):
        """Scenarios of the kind, those that can show an effect of `sort` first."""
        key = kind, sort
        if key not in self.seen:
            skill, commands = self.reach.data.skill(kind), self.reach._commands(self.reach.data.skill(kind))
            if kind in USERS:
                gem, worn = self.gem(kind, sort)
                out = [dict(sockets=(Socketed(gem, 19),), worn=worn)]
                cost = skill.reservation  # Hydra reserves Spirit at a high level only
                if any(cost) and not any(cost[18:19]):
                    out.append(dict(out[0], gem_level=next(n for n, x in enumerate(cost, 1) if x)))
            elif self.reach.monsters.choices(skill):
                has = [v for v in self.reach.possible(skill) if sort in self.reach._monster(v, skill)[1]]
                out = [dict(variety=v) for v in (has[0], has[len(has) // 2], has[-1])]
            else:
                out = [{}, *(dict(commands=(c,)) for c in commands), *(dict(commands=(c,), force_command=True) for c in commands)]
                if len(commands) > 1:
                    out += [dict(commands=tuple(commands)), dict(commands=tuple(commands), force_command=True)]
                if minion_kinds.FLOCK in minion_reach._stats(skill):  # kills bring ravens faster than the command's cooldown
                    out += [dict(x, counts={minion_kinds.POWER: 600}) for x in out if x.get("force_command")]
            self.seen[key] = out
        return self.seen[key]

    def numbers(self, kind, kw, enemy, stats=(), two=False):
        """The numbers of a kind with rows of its own; those of the spike and of the Clerics through Skeletal Warriors."""
        if kind in offerings.READ:
            real, build = offering_score.spike, replace(self.build, skill="ArcPlayer", buffs=tuple(BuffSkill(k, 19) for k in dict.fromkeys((kind, *((offerings.PAIN,) if two else ())))))
            offering_score.spike = lambda sc, b, rows, *a: real(sc, b, [*rows, *stats] if b.effect == kind else rows, *a)
            try:
                s = self.score(self.scenario(WARRIORS, force_offerings=True, other_skeletons=True, offerings_hit=True, **{k: v for k, v in kw.items() if k not in ("commands", "conditions")}), enemy, build)
            finally:
                offering_score.spike = real
        elif kind == cleric_score.CLERICS:
            s = self.score(self.scenario(WARRIORS, clerics=self.scenario(kind, stats=stats, **kw)), enemy)
            s = replace(s, spirit=self.score(self.scenario(kind, stats=stats, **kw), enemy).spirit) if s.status == "scored" else s
        else:
            s = self.score(self.scenario(kind, stats=stats, **kw), enemy)
        if s.status != "scored":
            return s.reasons
        return tuple(getattr(s, n) for n in NUMBERS) + (s.player["time_to_death"],) + ((s.spirit,) if kind not in offerings.READ else ())

    def moves(self, kind, sort, stat, per=None):
        """The scenario in which a value a build can have changes a number; else that of a value beyond, marked `beyond` with the reason; None when none does."""
        got = self._moves(kind, sort, stat, per, values(self.ranges, stat), 3)
        if got is None and minion_reach._survival(self.reach._field(stat)[0]):
            got = self.threshold(kind, stat, values(self.ranges, stat))
        got = got or self._moves(kind, sort, stat, per, values(self.ranges, stat))
        if got is None:
            got = self._moves(kind, sort, stat, per, BEYOND)
            if got is not None:
                got["beyond"] = next(why for word, why in WHY if word in stat)
        return got

    def threshold(self, kind, stat, tried):
        """A minion that does not come back is worth all or nothing: what its survival stats move is the enemy it can stand for good. The largest share of the preset hit under which its
        dps while attacked is still whole, searched with and without the stat; an enemy between the two shows the difference."""
        if kind in offerings.READ or kind == cleric_score.CLERICS:
            return None
        preset, kw = enemy_presets.natural(self.sc.monsters, self.sc.rules, 82), self.cases(kind, "damage")[0]

        def whole(m, stats):
            s = self.sc.score_minions(self.build, cs.profile(preset, shares, F(m).limit_denominator(10 ** 9), crit_chance=5, hit_rate=5.0), self.scenario(kind, stats=stats, **kw))
            return s.status == "scored" and s.dps_attacked == s.dps

        def most(stats):
            low, high = 1e-6, 10.0
            if not whole(low, stats) or whole(high, stats):
                return None
            while high > low * 1.0005:
                mid = (low * high) ** 0.5
                low, high = (mid, high) if whole(mid, stats) else (low, mid)
            return low
        for shares in ({"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": F(2, 5)}, {"fire": 1, "cold": 1, "lightning": 1}, {"chaos": 1}, {"physical": 1}):
            for rich in (RICH, (*RICH, *CAPPED), (), (*RICH, *RAISED)):
                plain = most(rich)
                for value in tried if plain else ():
                    other = most((*rich, ("check", stat, value)))
                    if other and abs(other / plain - 1) > 0.002:
                        return {"value": value, "stands": [round(plain, 6), round(other, 6)], "with": CONTEXTS.get(rich, "rich and capped"), **{k: str(v) for k, v in kw.items() if v and k == "variety"}}
        return None

    def _moves(self, kind, sort, stat, per, tried, enemies=None):
        two = "two_different_active_offerings" in stat
        states = STATES | ({mm.OFFERINGS} if two and kind not in offerings.READ else set())
        held = {"counts": {**({per[0]: COUNTED.get(per[0], 10)} if per and per[0] not in mm.BUILD_FACTS else {}),
                                                                                     **({"puppet_master": 10} if "puppet" in stat else {})}}
        enemies = range(len(self.enemies))[:enemies]
        crazed = [dict(kw, supports=("SupportCrazedMinionsTwoPlayer",)) for kw in self.cases(kind, sort)] if "elemental_damage_%_to_gain" in stat and kind not in offerings.READ else []
        converted = self.cases(kind, "elemental") if crazed and kind in USERS else []
        weaker = [dict(kw, enemy_level=20) for kw in self.cases(kind, sort)] if enemies == range(len(self.enemies)) else []  # one a small hit stuns or freezes
        for kw in (*self.cases(kind, sort), *converted, *crazed, *weaker):
            kw = {**kw, "counts": {**kw.get("counts", {}), **held["counts"]}, "conditions": states}
            for rich, enemy in itertools.product(((), RICH, CAPPED, COLD, RAISED, *((WEAK, SLOW) if tried == BEYOND else ())), enemies):
                key = kind, repr(sorted(((k, sorted(v) if k == "conditions" else v) for k, v in kw.items()), key=str)), rich, enemy, two
                if key not in self.seen:
                    self.seen[key] = self.numbers(kind, kw, enemy, rich, two)
                base = self.seen[key]
                if len(base) < len(NUMBERS):
                    continue
                for value in tried:
                    got = self.numbers(kind, kw, enemy, (*rich, ("check", stat, value)), two)
                    if len(got) >= len(NUMBERS) and got != base:
                        return {"value": value, "enemy": enemy, "with": CONTEXTS[rich], **{k: str(v) for k, v in kw.items() if v and k in ("variety", "commands", "sockets", "enemy_level")}}
        return None

    def own(self, kind, stat):
        """The same for a stat the summon skill itself has."""
        kept, skill = self.sc.minions, self.sc.minions.skill(kind)
        for kw in self.cases(kind, "damage" if kind not in offerings.READ and kind != cleric_score.CLERICS else "spell"):
            for rich, enemy in itertools.product(((), RICH), range(len(self.enemies))):
                base = self.numbers(kind, kw, enemy, rich)
                for f in (F(3, 2), F(1, 2), F(1, 4), F(2), F(0)):
                    def change(rows):
                        return tuple((k, max(int(v * f), int(v) + 1 if f > 1 else 0) if k == stat else v) for k, v in rows if f or k != stat)
                    new = replace(skill, constants=change(skill.constants), level_stats=tuple((n, change(r)) for n, r in skill.level_stats),
                                  implicit=tuple(x for x in skill.implicit if x != stat))
                    self.sc.minions = replace(kept, skills={**kept.skills, kind: new})
                    try:
                        got = self.numbers(kind, kw, enemy, rich)
                    except KeyError:  # factor 0 took away a stat the skill needs
                        if f:
                            raise
                        continue
                    finally:
                        self.sc.minions = kept
                    if len(got) >= len(NUMBERS) and got != base:
                        return {"factor": str(f), "enemy": enemy, "with": CONTEXTS[rich]}
        return None


def pairs(reach):
    """[(stat, kind, what the stat needs, count)] of every stat the reach reads and every kind it says is scored."""
    limits = {x for limit, _ in reach.data.minion_types.values() if limit for x in (limit, "base_" + limit)}
    for stat in sorted({*mm.READS, *mm.PASSED, *minions.FIELDS, *limits}):
        found, read = reach.of(stat), mm.READS.get(stat)
        if not found or not found[1]:
            continue
        field = reach._field(stat)[0]
        sort = "damage" if minion_reach._survival(field) or field in minion_reach.SPIRIT else reach._sort(field, stat)
        for kind in found[0]:
            yield stat, kind, sort if kind != cleric_score.CLERICS else "spell", read and read.per


def ways(reach, uses):
    """[(name, monster, stat, sort)]: the first monster of `SPECTRES` that comes to its damage in each way, and the stats that must move it. uses(monster): the
    effects besides the default that the score uses, as a shared cooldown only shows where one of its effects is worth its time."""
    data, model, found = reach.data, reach.model, {}
    for v in reach.monsters.choices(data.skill(SPECTRES)):
        used = me.uses(data, model, v)
        own = [e for e in (used.default, *used.own) if e]
        only = own[0] if len(own) == 1 else None  # what the monster does alone, so that every stat of it shows
        by, cooldown = only and me.tie(model, only, v), only and me.times(model, only, v)["cooldown_ms"]
        speed = () if not only or cooldown else ("minion_attack_and_cast_speed_+%",)
        rate = speed or (("minion_cooldown_recovery_+%",) if cooldown else ())
        group = {e: me.times(model, e, v).get("group", NO_GROUP) for e in used.own}
        shared = {e for e, g in group.items() if g != NO_GROUP and list(group.values()).count(g) > 1}
        for name, has, stats in (
                *((f"set off: {link}", by and by.link == link, rate) for link in LINKS), ("damage over time", only and me.lasting(data, model, only), rate),
                ("a drain", used.auras and not own, ()), ("once a life", used.last, ("minion_resummon_speed_+%",)), ("a declared rate", used.asked, ()),
                ("cooldowns of one group", "cooldowns of one group" not in found and shared and shared & uses(v), ("minion_cooldown_recovery_+%",)),
                ("no attack time", only and not me.is_cast(data, model, only) and not data.variety(v).attack_speed, rate)):
            if has and name not in found:
                found[name] = v, ("minion_damage_+%", *(() if dict(reach.monsters.own[v]).get("base_cannot_be_damaged") else ("minion_maximum_life_+%",)), *stats)
    return [(name, v, stat, "damage") for name, (v, stats) in found.items() for stat in stats]


def held(reach):
    """[(stat, kind, sort, count, why)] of the pairs the reach says no value a build can have changes."""
    for stat in sorted({*mm.READS, *mm.PASSED, *minions.FIELDS}):
        for kind, why in (reach.held_kinds(stat) or {}).items():
            read = mm.READS.get(stat)
            yield stat, kind, reach._sort(reach._field(stat)[0], stat), read and read.per, why


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--part", default="0/1", help="k/n: every n-th pair, from the k-th")
    ap.add_argument("--stat", action="append")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    k, n = map(int, args.part.split("/"))
    reach, survey = coverage_map.minion_reach(), json.loads((ROOT / "docs/evidence/MINION-SKILLS/survey.json").read_text(encoding="utf-8"))
    where = args.install.resolve(), args.tools.resolve()
    check, out, still, beyond = Check(modes.standard(*where), reach, survey, stated(*where)), {}, [], []
    todo = [("mod", *p) for p in pairs(reach)]
    skill_stats = {**coverage_map.minion_claims()[0], **coverage_map.minion_score_claims()[2]}
    for skill in reach.kinds:
        for stat in sorted(minion_reach._stats(skill) & set(skill_stats)):
            row = skill_stats[stat] if isinstance(skill_stats[stat], tuple) else ("modeled", "", "")
            if reach.skill_status(skill.id, stat, row[0])[0] in ("modeled", "modeled_declared"):
                todo.append(("own", stat, skill.id, None, None))
    for what, stat, kind, sort, per in todo[k::n]:
        if args.stat and stat not in args.stat:
            continue
        got = check.own(kind, stat) if what == "own" else check.moves(kind, sort, stat, per)
        out.setdefault(f"{what} {stat}", {})[kind] = got
        if got is None:
            still.append(f"{what} {stat} {kind}")
        elif "beyond" in got:
            beyond.append(f"{what} {stat} {kind}: {got['beyond']}")
    each, usual = {}, dict(check.seen)
    uses = lambda v: {o["effect"] for o in check.score(check.scenario(SPECTRES, variety=v)).minion.get("own_effects", ())}  # noqa: E731
    for name, v, stat, sort in ways(reach, uses)[k::n]:
        if args.stat and stat not in args.stat:
            continue
        check.seen = {**usual, (SPECTRES, sort): [dict(variety=v)]}
        got = check.moves(SPECTRES, sort, stat)
        each.setdefault(f"{name}: {v.removeprefix('Metadata/Monsters/')}", {})[stat] = got
        if got is None or "beyond" in got:
            still.append(f"{name} {v} {stat}")
    check.seen = usual
    print(sum(map(len, each.values())), "pairs of a stat and a way a monster comes to its damage")
    why_held, wrong = {}, []
    for stat, kind, sort, per, why in list(held(reach))[k::n]:
        if args.stat and stat not in args.stat:
            continue
        got = check._moves(kind, sort, stat, per, values(check.ranges, stat))
        why_held.setdefault(why, []).append(f"{stat} {kind}")
        if got:
            wrong.append(f"{stat} {kind}: {got}")
    print(sum(map(len, why_held.values())), "pairs no value a build can have moves, of which", len(wrong), "move after all")
    print("\n".join(wrong))
    print(sum(map(len, out.values())), "pairs of a stat and a kind,", len(still), "move nothing")
    print("\n".join(still))
    print(len(beyond), "move only at a value no build has")
    print("\n".join(beyond))
    if args.json:
        rows = ",\n".join(f"{json.dumps(k)}: {json.dumps(v, sort_keys=True)}" for k, v in sorted(out.items()))  # a line per stat
        args.json.write_text(f'{{\n"numbers": {json.dumps(NUMBERS)},\n"held": {json.dumps(why_held, indent=1, sort_keys=True)},\n"ways": {json.dumps(each, indent=1, sort_keys=True)},\n"stats": {{\n{rows}\n}}}}\n', encoding="utf-8", newline="\n")
    return 1 if still or beyond or wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
