"""Dev run of the opt-in minion score (#330) on the real client snapshots: a Witch whose nodes carry minion, companion and presence stats.

    python scripts/check_minion_score.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/MINION-SCORE/real-score.json

Zombies, skeletal snipers with their command (at its best rate and forced), a wolf pack, a djinn with shades, a spectre without a variety,
and the kinds that cast, follow commands or have attacks with a cooldown, with and without the nodes, against the natural level 82 monster. Only the minions whose monster is a choice
(spectre, tamed beast, bound undead, ancestral spirits) declare one; the Squire wears a declared piece of armour. The default score of the same builds is written
beside them, what a change of each stat the last model steps claim does to the dps or the survival (`moves`: every one must), and the player's dps with the companion state declared in the build, in the scenario and in both (`once`: all equal)."""
import argparse
import json
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pob2-optimizer")]
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import ailments, elemental_ailments, stun  # noqa: E402
from pob2opt.combat import enemy_presets, minion_mods as mm  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs, minion_score as ms  # noqa: E402

EVIDENCE = ROOT / "docs" / "evidence"
PICK = ("minion_damage_+%", "minion_maximum_life_+%", "minion_resummon_speed_+%", "companion_damage_+%", "minion_elemental_resistance_%",
        "minion_command_skill_cooldown_speed_+%", "allies_in_presence_damage_+%", "damage_+%_while_in_presence_of_companion")
NEAR = mm.PLAYER_WORDS["damage_+%_while_in_presence_of_companion"]


DJINN = tuple(f"CommandFireDjinn{x}" for x in ("LivingBombPlayer", "FireRunesPlayer", "MeteorPlayer", "MassFusillade"))
MORE = {"storm_mages": ("SummonSkeletalStormMagesPlayer", dict(count=4, commands=("CommandSkeletalStormMagePlayer",))),
        "frost_mages": ("SummonSkeletalFrostMagesPlayer", dict(count=4)), "brutes": ("SummonSkeletalBrutesPlayer", dict(count=3)),
        "fire_djinn": ("SummonFireDjinnPlayer", dict(commands=DJINN)), "sand_djinn": ("SummonSandDjinnPlayer", {}),
        "water_djinn": ("SummonWaterDjinnPlayer", dict(commands=("CommandWaterDjinnGroundBurstPlayer",))),
        "raven": ("SummonMistRavenPlayer", dict(commands=("CommandMistRavenPlayer",))),
        "wolf_leader": ("SummonAzmerianWolfPlayer", dict(commands=("CommandPackleaderPlayer",))), "supporting_fire": ("SupportingFirePlayer", {}),
        "ravenous_swarm": ("RavenousSwarmPlayer", {}), "azmerian_swarm": ("AzmerianSwarmPlayer", {}), "manifestation": ("VerisiumManifestationPlayer", {}),
        "ghoul": ("SummonSpectrePlayer", dict(variety="Metadata/Monsters/Ghouls/Ghoul")),
        "beast": ("SummonBeastPlayer", dict(variety="Metadata/Monsters/GoreCharger/GoreCharger",
                                            kept_mods=("PlayerMonsterExtraEnergyShield1", "PlayerMonsterChaosResistance1"))),
        "bound_undead": ("SoulCrystalPlayer", dict(variety="Metadata/Monsters/Hags/CreepyHag", kept_mods=("PlayerMonsterExtraArmour1",))),
        "spirits": ("AncestralSpiritsPlayer", dict(variety="Metadata/Monsters/LeagueAncestral/AncestralTurtleTotemSpirit")),
        "dead_ringer": ("DeadRingerPlayer", {}), "squire": ("SquireCompanionPlayer", dict(equipment=(("base_physical_damage_reduction_rating", 1000),)))}
# (case, stat, value given by the scenario) and (case, stat, value the skill itself gets instead of its own)
MOVES = (("frost_mages", "minion_cast_speed_+%", 25), ("frost_mages", "skeleton_cast_speed_+%", 25), ("frost_mages", "allies_in_presence_cast_speed_+%", 25),
         ("frost_mages", "you_and_allies_in_presence_cast_speed_+%", 25), ("frost_mages", "minion_attack_and_cast_speed_+%", 25),
         ("brutes", "skeleton_attack_speed_+%", 25), ("brutes", "minion_cooldown_recovery_+%", 50), ("storm_mages", "minion_command_skill_cooldown_speed_+%", 50),
         ("fire_djinn", "minion_damage_+%", 50), ("ghoul", "spectre_maximum_life_+%", 25), ("ghoul", "base_spectre_maximum_life_+%", 25),
         ("spirits", "totem_life_+%", 25), ("spirits", "support_totem_life_+%_final", 25), ("squire", "minion_maximum_life_+%", 25),
         *((c, "minion_maximum_life_+%", 25) for c in ("ghoul", "beast", "bound_undead", "spirits", "dead_ringer")))
OWN = (("raven", "skill_desired_amount_override", 2), ("fire_djinn", "skill_desired_amount_override", 2), ("azmerian_swarm", "skill_desired_amount_override", 2),
       ("azmerian_swarm", "base_skill_effect_duration", 90000), ("azmerian_swarm", "active_skill_minion_1%_attack_speed_+%_per_X_player_dexterity", 1),
       ("supporting_fire", "minion_1%_damage_+%_per_X_player_strength", 5))
OFFSET = tuple((c, k) for c, k in (("fire_djinn", DJINN[1]), ("fire_djinn", DJINN[2]), ("fire_djinn", DJINN[3]),
                                   ("sand_djinn", "CommandSandDjinnExplosiveTeleportPlayer"), ("water_djinn", "CommandWaterDjinnGroundBurstPlayer")))


def _with(sc, skill, stat, value):
    """The scorer's minion data with one constant of one skill changed."""
    s = sc.minions.skill(skill)
    return replace(sc.minions, skills={**sc.minions.skills, skill: replace(s, constants=tuple({**dict(s.constants), stat: value}.items()))})


def moves(sc, build, enemy, cases):
    """{case and stat: [status, dps, damage per summon, life and damage taken without, with]}; a claimed stat that moves nothing ends the run."""
    def number(o):
        s = (o.minion or {}).get("survival") or {}
        return o.status, str(o.minion_dps), str(o.damage_per_summon), str(s.get("life")), str(s.get("taken_per_hit"))

    base = {name: number(sc.score_minions(build, enemy, s)) for name, s in cases.items()}
    out = {}
    for name, stat, value in MOVES:
        out[f"{name} {stat}"] = [base[name], number(sc.score_minions(build, enemy, replace(cases[name], stats=(("check", stat, value),))))]
    kept = sc.minions
    for name, stat, value in OWN:
        sc.minions = _with(sc, cases[name].skill, stat, value)
        out[f"{name} own {stat}"] = [base[name], number(sc.score_minions(build, enemy, cases[name]))]
        sc.minions = kept
    for name, command in OFFSET:  # without the index the command uses the first effect
        one = replace(cases[name], commands=(command,))
        with_index = number(sc.score_minions(build, enemy, one))
        sc.minions = _with(sc, command, "command_minion_skill_index_offset", 0)
        out[f"{command} command_minion_skill_index_offset"] = [number(sc.score_minions(build, enemy, one)), with_index]
        sc.minions = kept
    still = [k for k, (a, b) in out.items() if a == b or b[0] != "scored"]
    if still:
        raise SystemExit(f"claimed, but nothing moves: {still}")
    return out


def nodes(sc):
    """For each picked stat the first passive node (by graph id) with at most two stats that carries it."""
    found = {}
    for g in sorted(sc.passives, key=lambda k: int(k) if str(k).isdigit() else 0):
        n = sc.passives[g]
        if isinstance(n, dict) and "stats" in n and len(n["stats"]) <= 2:
            for st, _ in n["stats"]:
                if st in PICK:
                    found.setdefault(st, int(g))
    return tuple(sorted(set(found.values())))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    where = args.install.resolve(), args.tools.resolve()
    saved = lambda name: content_hash(json.loads((EVIDENCE / name / "snapshot.json").read_text(encoding="utf-8")))  # noqa: E731
    hashes = {**ref.HASHES, **ref.V4_HASHES, "minions": saved("MINIONS"), "minion_model": saved("MINION-SCORE"),
              "minion_monsters": saved("MINION-MONSTERS"),
              **{k: content_hash(m.capture(*where)) for k, m in (("ailments", ailments), ("elemental", elemental_ailments), ("stun", stun))}}
    hashes.pop("item_quality", None)
    sc = cs.from_client(*where, hashes, supports="v4", passives="v4", round3=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    held = {"enemy_level": 82, "conditions": frozenset({mm.PRESENCE, mm.COMPANION_NEAR})}
    snipers = dict(count=6, supports=("SupportBiddingPlayer",), command="GasShotSkeletonSniperMinion", command_skill="CommandSkeletalSniperPlayer")
    wolf = ms.Scenario("WolfPackPlayer", 19, count=1, supports=("SupportLoyaltyPlayer",), **held)
    cases = {"zombies": ms.Scenario("RaiseZombiePlayer", 19, **held),
             "snipers": ms.Scenario("SummonSkeletalSnipersPlayer", 19, **snipers, **held),
             "snipers_forced": ms.Scenario("SummonSkeletalSnipersPlayer", 19, force_command=True, **snipers, **held),
             "wolf": wolf,
             "shades": ms.Scenario("SummonWaterDjinnPlayer", 19, shades=("CreateShadePlayer", 19, ()), **held),
             "spectre": ms.Scenario("SummonSpectrePlayer", 19, **held),
             **{k: ms.Scenario(skill, 19, **kw, **held) for k, (skill, kw) in MORE.items()}}
    rows, picked = {}, nodes(sc)
    for label, allocated in (("bare", ()), ("nodes", picked)):
        build = cs.Build("Witch", 90, "FireballPlayer", 20, nodes=allocated, rewards=None)
        default = sc.score(build, enemy)
        rows[label] = {"default": {"dps": str(default.dps), "digest": default.digest}}
        for name, scenario in cases.items():
            out = sc.score_minions(build, enemy, scenario)
            row = {**out.as_dict(), "digest": out.digest}
            if name in MORE:  # the numbers only: the lists of read stats are those of the first cases
                row = {k: row[k] for k in ("status", "count", "dps", "player_dps", "minion_dps", "dps_attacked", "minion", "command", "digest")}
            rows[label][name] = row
            print(label, name, out.status, out.reasons, *(None if x is None else round(float(x), 1) for x in
                                                         (out.player_dps, out.minion_dps, out.dps_attacked, out.revive_s)), len(out.consumed))
    rows["moves"] = moves(sc, cs.Build("Witch", 90, "FireballPlayer", 20, rewards=None), enemy, cases)
    print(len(rows["moves"]), "claimed stats move a number")
    alone = replace(wolf, conditions=frozenset({mm.PRESENCE}))
    build = cs.Build("Witch", 90, "FireballPlayer", 20, nodes=picked, rewards=None)
    near = replace(build, conditions=frozenset({NEAR}))
    rows["once"] = {k: str(sc.score_minions(b, enemy, s).player_dps) for k, b, s in
                    (("none", build, alone), ("build", near, alone), ("scenario", build, wolf), ("both", near, wolf))}
    print(rows["once"])
    if len({rows["once"][k] for k in ("build", "scenario", "both")}) != 1 or rows["once"]["none"] == rows["once"]["both"]:
        raise SystemExit("the companion state is not counted once")
    if args.json:
        args.json.write_text(json.dumps({"schema": "check_minion_score/1", "nodes": picked, "pins": dict(sc.pins), "rows": rows}, indent=1,
                                        sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
