"""One run per minion stat and minion kind the coverage map counts as scored (#330): the stat, added to the score of that kind, must change a number.

`combat.minion_reach` says which kinds a stat is scored for. For each pair this script scores a scenario of the kind with and without the stat, in the scenarios of `cases`
until one moves, and lists every pair where none does. A chosen monster is one of the kind's that has the effect the stat needs; a gem minion has a gem of that sort. The own
stats of a summon skill are changed in the skill itself. The spike of an offering and the Clerics are scored through the minions they help, with the stat on them alone.
What counts as a number: `NUMBERS`.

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

from pob2opt.catalog.minion_skills import USERS  # noqa: E402
from pob2opt.combat import enemy_presets, minion_mods as mm, minion_reach, minions, offerings  # noqa: E402
from pob2opt.combat.buffs import BuffSkill  # noqa: E402
from pob2opt.combat.deployables import Socketed  # noqa: E402
from pob2opt.evaluation import client_score as cs, cleric_score, minion_gem_score as mg, minion_score as ms, modes, offering_score  # noqa: E402

BUILD = cs.Build("Witch", 90, "FireballPlayer", 20, rewards=None)
WARRIORS = "SummonSkeletalWarriorsPlayer"
NUMBERS = ("dps", "dps_attacked", "damage_per_summon")  # and the player's time to death and the Spirit cost
VALUES = (1, 50, 5, -40, -9, -97, 20000)
RATES = ((F(1, 2), 1 / 0.7), (F(1, 10), 1 / 0.7), (F(1, 100), 5.0), (F(1, 40), 5.0), (F(5), 1 / 0.7), (F(1, 15), 2.0), (F(1, 6), 2.0), (F(1, 20), 3.0), (F(3, 100), 5.0), (F(1, 4), 2.0))  # (share of the preset hit, hits a second) of the enemy
GEMS = {"HydraPlayer": {"spell": "FireballPlayer"}, "DemonMagusPlayer": {"spell": "FireballPlayer"}, "DeadRingerPlayer": {"spell": "FireballPlayer"}}
# Rows both scores have, for a stat that scales something: resistances near the cap, regeneration, an ailment, an elemental gain, more life.
RICH = tuple(("context", st, v) for st, v in (("minion_elemental_resistance_%", 40), ("minion_chaos_resistance_%", 60), ("minion_life_regeneration_rate_per_minute_%", 300),
                                              ("minions_chance_to_poison_on_hit_%", 30), ("allies_in_presence_damage_%_to_gain_as_fire", 30), ("minion_maximum_life_+%", 40),
                                              ("totem_life_+%", 40), ("minion_evasion_rating_+%", 40)))
# A minion that is slow anyway, for a speed that only matters while the use time and not a cooldown is what holds the minion back.
SLOW = (("context", "minion_attack_and_cast_speed_+%", -98),)
# A minion that takes much more elemental damage than physical damage, and a spike whose physical damage is partly cold.
WEAK = (("context", "minion_elemental_resistance_%", -97),)
COLD = (("context", "support_crazed_minions_minion_non_skill_base_physical_damage_%_to_convert_to_cold_if_revived_recently", 50),)
STATES = mm.CONDITIONS - {mm.OFFERINGS}
COUNTED = {"active_minions": 2, "tribute": 100, "devotion": 100, "rage": 30, "recent_attack_crits": 5, "puppet_master": 10}


class Check:
    def __init__(self, scorer, reach, survey):
        self.sc, self.reach, self.survey, self.seen = scorer, reach, survey, {}
        dex = sorted((int(k) for k, n in scorer.passives.items() if isinstance(n, dict) and [s for s, _ in n.get("stats", ())] == ["base_dexterity"]))
        shares = {"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": F(2, 5)}
        preset = enemy_presets.natural(scorer.monsters, scorer.rules, 82)
        self.enemies = [cs.profile(preset, shares, m, crit_chance=5, hit_rate=r) for m, r in RATES]
        self.enemies += [cs.profile(preset, {"physical": 1}, m, crit_chance=5, hit_rate=r) for m, r in RATES[:4]]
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
        kw["counts"] = {"corpses_per_minute": 60, **kw.get("counts", {})}
        return ms.Scenario(skill, kw.pop("gem_level", 19), enemy_level=82, **kw)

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
        """The scenario in which the stat changes a number, None when none does."""
        two = "two_different_active_offerings" in stat
        states = STATES | ({mm.OFFERINGS} if two and kind not in offerings.READ else set())
        held = {"counts": {**({per[0]: COUNTED.get(per[0], 10)} if per and per[0] not in mm.BUILD_FACTS else {}),
                                                                                     **({"puppet_master": 10} if "puppet" in stat else {})}}
        crazed = [dict(kw, supports=("SupportCrazedMinionsTwoPlayer",)) for kw in self.cases(kind, sort)] if "elemental_damage_%_to_gain" in stat and kind not in offerings.READ else []
        converted = self.cases(kind, "elemental") if crazed and kind in USERS else []
        for kw in (*self.cases(kind, sort), *converted, *crazed):
            kw = {**kw, "counts": held["counts"], "conditions": states}
            for rich, enemy in (*itertools.product(((), RICH), range(len(self.enemies))), *([(SLOW, 0)] if sort in ("attack", "spell", "skill") else []), *itertools.product((WEAK, COLD), range(len(self.enemies)))):
                key = kind, repr(sorted(((k, sorted(v) if k == "conditions" else v) for k, v in kw.items()), key=str)), rich, enemy, two
                if key not in self.seen:
                    self.seen[key] = self.numbers(kind, kw, enemy, rich, two)
                base = self.seen[key]
                if len(base) < len(NUMBERS):
                    continue
                for value in VALUES:
                    got = self.numbers(kind, kw, enemy, (*rich, ("check", stat, value)), two)
                    if len(got) >= len(NUMBERS) and got != base:
                        return {"value": value, "enemy": enemy, "rich": bool(rich), **{k: str(v) for k, v in kw.items() if v and k in ("variety", "commands", "sockets")}}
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
                        return {"factor": str(f), "enemy": enemy, "rich": bool(rich)}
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
    check, out, still = Check(modes.standard(args.install.resolve(), args.tools.resolve()), reach, survey), {}, []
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
    print(sum(map(len, out.values())), "pairs of a stat and a kind,", len(still), "move nothing")
    print("\n".join(still))
    if args.json:
        rows = ",\n".join(f"{json.dumps(k)}: {json.dumps(v, sort_keys=True)}" for k, v in sorted(out.items()))  # a line per stat
        args.json.write_text(f'{{\n"numbers": {json.dumps(NUMBERS)},\n"stats": {{\n{rows}\n}}}}\n', encoding="utf-8", newline="\n")
    return 1 if still else 0


if __name__ == "__main__":
    raise SystemExit(main())
