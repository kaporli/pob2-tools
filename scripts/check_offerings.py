"""Dev run of the offerings of the minion score and of the held buffs that grow (#351, opt-in) on the real client snapshots. The scores take about 15 s, loading the client more.

    python scripts/check_offerings.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/OFFERINGS/real-score.json

A Witch (level 90, Fireball) with Skeletal Warriors or Snipers and Pain, Soul and Bone Offering, whose Skeletons are the scored ones or those of
another skill, with and without enemy hits on the spikes; Sigil of Power, Rite of Restoration and Virtuous Barrier (a Mercenary with the passive
that holds the Motes) against the natural level 82 monster. Fails when a case is refused, an offering lowers a score, a helpful stat lowers one
(`SWEEPS`) or a claimed stat moves nothing (each is changed in the snapshot).
"""
import argparse
import copy
import json
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pob2-optimizer")]
import p09_reference_run as ref  # noqa: E402
from check_minion_score import EVIDENCE  # noqa: E402

from pob2opt.catalog import ailments, elemental_ailments, held_buffs as held_catalog, skill_buffs, stun  # noqa: E402
from pob2opt.combat import enemy_presets, gathered_buffs as gb, held_buffs as hb, offerings as of  # noqa: E402
from pob2opt.combat.buffs import BuffSkill  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs, minion_score as ms  # noqa: E402

BARRIER_NODE = 11641  # the ascendancy passive with the most Motes of each type
OTHER = {of.SPEED: 2, of.DAMAGE: 2, of.SPELL: 2, of.GUARD: -90, of.AFTER: -90, of.THRESHOLD: 100, of.LINGER: 700, of.DURATION: 1500}  # for the claims
STEPS = (0, 10, 25, 50, 100, 200)
SWEEPS = ("offering_spells_effect_+%", "offering_duration_+%", "offering_life_+%", "minion_maximum_life_+%", "minion_resummon_speed_+%",
          "minion_damage_+%", "minion_attack_speed_+%")
GROWN = ("skill_effect_duration_+%", "base_cast_speed_+%", "base_cooldown_speed_+%", "buff_effect_on_self_+%")


def scorer_of(*where):
    saved = lambda name: content_hash(json.loads((EVIDENCE / name / "snapshot.json").read_text(encoding="utf-8")))  # noqa: E731
    live = {"ailments": ailments, "elemental": elemental_ailments, "stun": stun, "buffs": skill_buffs, "held_buffs": held_catalog}
    hashes = {**ref.HASHES, **ref.V4_HASHES, "minions": saved("MINIONS"), "minion_model": saved("MINION-SCORE"), "minion_monsters": saved("MINION-MONSTERS"),
              "minion_skills": saved("MINION-SKILLS"),
              **{k: content_hash(m.capture(*where)) for k, m in live.items()}}
    hashes.pop("item_quality", None)
    return cs.from_client(*where, hashes, supports="v4", passives="v4", round3=True)


def changed(data, effect, stat, value):
    """The minion data with one stat of one skill changed, wherever the skill holds it."""
    s = data.skill(effect)
    own = lambda rows: tuple((k, value if k == stat else v) for k, v in rows)  # noqa: E731
    return replace(data, skills={**data.skills, effect: replace(s, constants=own(s.constants), level_stats=tuple((lv, own(row)) for lv, row in s.level_stats))})


def offering_rows(sc, enemy):
    out, wrong = {}, []

    def run(names=(), stats=(), skill="SummonSkeletalWarriorsPlayer", count=10, nodes=(), **kw):
        build = cs.Build("Witch", 90, "FireballPlayer", 20, rewards=None, nodes=nodes, buffs=tuple(BuffSkill(n, 20) for n in names))
        return sc.score_minions(build, enemy, ms.Scenario(skill, 19, count=count, enemy_level=82, stats=tuple(("sweep", k, v) for k, v in stats), **kw))

    sets = {"pain": (of.PAIN,), "soul": (of.SOUL,), "bone": (of.BONE,), "all": tuple(of.READ)}
    for skill in ("SummonSkeletalWarriorsPlayer", "SummonSkeletalSnipersPlayer"):
        plain = run(skill=skill)
        for label, kw in {"own": {}, "own, few": {"count": 3}, "other": {"other_skeletons": True}, "other, hit": {"other_skeletons": True, "offerings_hit": True}}.items():
            plain = run(skill=skill, count=kw.get("count", 10))
            for name, names in sets.items():
                got = run(names, skill=skill, **kw)
                key = f"{skill}, {label}, {name}"
                if got.status != "scored":
                    out[key] = {"status": got.status, "reasons": list(got.reasons)}
                    wrong.append(key)
                    continue
                row = got.as_dict()
                out[key] = {k: row[k] for k in ("status", "dps", "player_dps", "minion_dps", "dps_attacked", "offerings")} | {"digest": got.digest}
                if float(got.dps) < float(plain.dps) * (1 - 1e-6) or float(got.dps_attacked) < float(plain.dps_attacked) * (1 - 1e-6):
                    wrong.append(key + " lowers the score")
    for stat in SWEEPS:
        for own in (True, False):
            got = [run(sets["all"], ((stat, n),), other_skeletons=own, offerings_hit=True) for n in STEPS]
            values = [[float(g.dps), float(g.dps_attacked)] for g in got]
            out[f"sweep {stat}, {'other' if own else 'own'} skeletons"] = values
            if any(b[i] < a[i] * (1 - 1e-6) for a, b in zip(values, values[1:]) for i in (0, 1)):
                wrong.append(f"sweep {stat}")
    moved, kept = {}, sc.minions
    for effect, stats in of.skill_claims().items():
        forced = dict(other_skeletons=True, force_offerings=True)  # whatever the player's own damage is worth beside it
        if effect == of.BONE:  # minions worth more than a new explosion, so that what comes after the shield counts
            forced = dict(force_offerings=True, skill="SummonSkeletalReaversPlayer", stats=(("minion_attack_speed_+%", 300), ("minion_maximum_life_+%", 200)))
        plain = run((effect,), **forced)
        for stat in [s for s, c in stats.items() if c[0] == "modeled"]:
            try:
                sc.minions = changed(kept, effect, stat, OTHER[stat])
                got = run((effect,), **forced)
            finally:
                sc.minions = kept
            pair = [[float(x.dps), float(x.dps_attacked)] for x in (plain, got)]
            moved[f"{effect} {stat}"] = pair
            if pair[0] == pair[1]:
                wrong.append(f"claim {effect} {stat}")
    out["claims"] = moved
    return out, wrong


def grown_rows(sc, enemy):
    out, wrong = {}, []
    arc = lambda names=(), **kw: cs.Build("Witch", 90, "ArcPlayer", 20, rewards="all", enemy_level=82, rarity="Unique",  # noqa: E731
                                          buffs=tuple(BuffSkill(n, 20) for n in names), **kw)

    def run(build, stats=(), foe=enemy, **kw):
        return sc.score_held_buffs(build, foe, hb.Scenario(stats=tuple(("sweep", k, v) for k, v in stats), **kw))

    def row(got):
        return {"status": got.status, "reasons": list(got.reasons)} if got.status != "scored" else {
            "dps": float(got.dps), "ehp": got.survival["ehp"], "survives": got.survival["survives"], "buffs": got.as_dict()["buffs"], "digest": got.digest}

    base = run(arc())
    out["arc"] = row(base)
    short = replace(enemy, window_s=base.survival["time_to_death"] * 0.9)
    thick = tuple(hb.row("check", "", n, "BASE", v) for n, v in (("EnergyShield", 3000), ("Evasion", 20000), ("Life", 3000), ("Armour", 10000)))
    merc = cs.Build("Mercenary", 90, "ArcPlayer", 20, rewards="all", enemy_level=82, rarity="Unique", nodes=(BARRIER_NODE,))
    cases = {"arc sigil": (arc((gb.SIGIL,)), enemy), "arc rite": (arc((gb.RITE,)), enemy), "arc rite, short fight": (arc((gb.RITE,)), short),
             "arc barrier without the passive": (arc((gb.BARRIER,)), enemy), "gemling": (merc, enemy),
             "gemling barrier": (replace(merc, buffs=(BuffSkill(gb.BARRIER, 20),)), enemy)}
    nadir = lambda e: replace(arc(), buffs=(BuffSkill(e, 20, (("SupportNadirPlayer", 1),)),))  # noqa: E731
    cases.update({"arc sigil, Nadir": (nadir(gb.SIGIL), enemy), "arc rite, Nadir": (nadir(gb.RITE), enemy), "arc sigil and rite": (arc(gb.PLACED), enemy)})
    got = {k: run(b, foe=foe) for k, (b, foe) in cases.items()}
    got["gemling barrier, more gems"] = run(cases["gemling barrier"][0], skill_gems=("SigilOfPowerPlayer", "SacredGroundPlayer", "ArchmagePlayer", "ShieldWallPlayer"))
    out.update({k: row(g) for k, g in got.items()})
    wrong += [k for k, g in got.items() if g.status != "scored"]
    stages = lambda k: next(b["maximum_stages"] for b in got[k].buffs if b["buff"] in gb.PLACED)  # noqa: E731
    wrong += [k for k in ("arc sigil, Nadir", "arc rite, Nadir") if stages(k) != 3]
    wrong += [] if got["arc sigil and rite"].dps == got["arc sigil"].dps and got["arc sigil and rite"].survival == got["arc sigil"].survival else ["both Sigils at once"]
    bad = sc.score_held_buffs(replace(arc(), buffs=(BuffSkill(gb.SIGIL, 20, (("NoSuchSupport", 1),)),)), enemy)
    wrong += [] if bad.status == "refused" else ["an unknown support is taken"]
    wrong += [] if got["gemling barrier, more gems"].survival["ehp"] >= got["gemling barrier"].survival["ehp"] else ["more gems lower the Barrier"]
    wrong += [] if got["gemling barrier"].survival["ehp"] > got["gemling"].survival["ehp"] else ["the barrier gives nothing"]
    for stat in GROWN:
        values = [float(run(arc((gb.SIGIL,)), ((stat, n),) if n else ()).dps) for n in STEPS]
        out[f"sweep {stat}: sigil"] = values
        if any(b < a - 1e-9 for a, b in zip(values, values[1:])):
            wrong.append(f"sweep {stat}: sigil")
    # not a failure: the client counts the Mana spent, as a share of the maximum
    out["client rule, base_mana_cost_-%: sigil"] = [float(run(arc((gb.SIGIL,)), (("base_mana_cost_-%", n),) if n else ()).dps) for n in STEPS]
    out["client rule, increased maximum Mana: sigil"] = [
        float(run(arc((gb.SIGIL,), extra_defence_rows=(hb.row("sweep", "", "Mana", "INC", n),))).dps) for n in STEPS]
    moved, kept = {}, sc.held_buffs
    foes = [cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1}, F(n, 8), crit_chance=0, hit_rate=1, window_s=30) for n in range(1, 65)]

    def read(effect, snap):
        """The dps, the armour and the least enemy hit that kills: never the buff's own report."""
        sc.held_buffs, low, high = snap, 0, len(foes)
        build, more = arc((effect,), extra_defence_rows=thick), ((gb.MOTES, 6),) if effect == gb.BARRIER else ()
        try:
            while low < high:
                mid = (low + high) // 2
                low, high = (mid + 1, high) if run(build, more, foes[mid]).survival["survives"] else (low, mid)
            last = run(build, more, foes[min(low, len(foes) - 1)])
        finally:
            sc.held_buffs = kept
        return [float(last.dps), last.survival["armour"], last.survival["evasion"], last.survival["ehp"], low]

    for effect, stats in gb.SKILL_READ.items():
        plain = read(effect, kept)
        for stat in stats:
            snap = copy.deepcopy(kept)
            own = snap["skills"][effect]["levels"]["20"]["stats"]
            own[stat] = own[stat] * 5 if stat.endswith("_ms") and effect != gb.SIGIL or "per_upgrade" in stat else own[stat] * 20 if "regeneration" in stat else max(own[stat] // 3, 0)
            pair = [plain, read(effect, snap)]
            moved[f"{effect} {stat}"] = pair
            if pair[0] == pair[1]:
                wrong.append(f"claim {effect} {stat}")
    out["claims"] = moved
    return out, wrong


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    sc = scorer_of(args.install.resolve(), args.tools.resolve())
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": F(2, 5)},
                       F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    rows, wrong = {}, []
    for part in (offering_rows, grown_rows):
        got, bad = part(sc, enemy)
        rows[part.__name__], wrong = got, wrong + bad
    for part, got in rows.items():
        for name, r in got.items():
            print(name, {k: v for k, v in r.items() if k in ("status", "reasons", "dps", "dps_attacked", "ehp", "survives")} if name != "claims" and isinstance(r, dict) else r)
    print("wrong:", wrong)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({"schema": "check_offerings/1", "pins": dict(sc.pins), "rows": rows}, indent=1, sort_keys=True, default=str) + "\n",
                             encoding="utf-8", newline="\n")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
