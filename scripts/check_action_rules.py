"""Dev run of the opt-in action rules (#345, #353, #361) on the real client snapshots.

    python scripts/check_action_rules.py --install <PoE2 Steam dir> --tools <client tools> --json FILE

Scores level 20 skills of a level 90 character without items against a level 82 enemy three ways, each beside the first model of the same method:
delivery (`projectile_flight`), timing (`action_timing`) and stun (`crowd_control`); the first model is what the method runs without the action stats. Per kind of skill the stats name
("kinds"): how many of its skills the community score takes with some weapon, and how many more ("open") with the open skills snapshot (#391). A refused skill is recorded with its reason. "left_out" lists
what a count must not hold (`combat.skill_kinds.left_out`): it is in no kind. The snapshots of the current client are captured first and pinned to their own hashes.
"""
import argparse
import json
import sys
from collections import Counter
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402
import refused_skills  # noqa: E402

from pob2opt.catalog import action_stats, delivery as delivery_catalog, open_skills as open_catalog, skill_durations, skill_geometry, stun as stun_catalog  # noqa: E402
from pob2opt.combat import action_timing, crowd_control, delivery, enemy_presets, geometry, projectile_flight, skill_kinds  # noqa: E402
from pob2opt.combat import charges, open_skills, skill_timing_mods, stun  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

D = "declared"
CONTROL = ((D, "hit_damage_immobilisation_multiplier_+%", 30), (D, "base_physical_damage_can_pin", 1), (D, "hit_damage_pin_multiplier_+%", 50),
           (D, "stun_threshold_+%_when_not_stunned_recently", 30))
TIMING = ((D, "base_cooldown_speed_+%", 20), (D, "skill_effect_duration_+%", 25), (D, "warcry_cooldown_speed_+%", 15),
          (D, "grenade_skill_cooldown_speed_+%", 10), (D, "mark_skill_duration_+%", 30))
FLIGHT = ((D, "projectile_chance_to_fork_%", 100), (D, "base_chance_to_pierce_%", 50))
SKILLS = ("BoneshatterPlayer", "ArcPlayer", "FrostBombPlayer", "SparkPlayer", "LightningArrowPlayer", "ExplosiveGrenadePlayer", "GasGrenadePlayer",
          "FlashGrenadePlayer", "SeismicCryPlayer", "InfernalCryPlayer", "SnipersMarkPlayer", "FreezingMarkPlayer", "IncineratePlayer",
          "FlameblastPlayer")
CAPTURES = {"actions": action_stats.capture, "stun": stun_catalog.capture, "delivery": delivery_catalog.capture, "durations": skill_durations.capture,
            "skill_geometry": lambda install, tools: skill_geometry.capture(install, tools, 4)}


KINDS = tuple(sorted({k for table in (action_timing.RECOVERY, action_timing.ADDED, action_timing.DURATION, action_timing.MODIFIER_MS, crowd_control.KIND)
                      for k in table.values() if k}))


def given(sc, skill):
    """(the charge method, whether it takes two weapons) a skill is scored with: no Power Charge, and a pair of one base."""
    power = refused_skills.power_skill(sc.replay, skill)
    return charges.ChargeMethod("none", 0) if power else None, open_skills.TWO_WEAPONS in sc.replay.skill_tags(skill)


def build_of(skill, base, method=None, pair=False):
    hands = () if base is None else ("Weapon 1", "Weapon 2") if pair else ("Weapon 1",)
    return cs.Build("Warrior", 90, skill, 20, items=tuple({"slot": h, "base_id": base, "mods": []} for h in hands), rewards=None, charges=method,
                    hands=hands if pair else ())


def opens(sc, enemy, weapons, skill):
    """Whether the open skills snapshot makes the community score take the skill with some weapon, with the Frenzy Charges it needs."""
    need, pair = given(sc, skill)
    if open_skills.FRENZY in sc.replay.skill_tags(skill):
        need = charges.ChargeMethod("needed", sc.open_skills.value(skill, "active_skill_requires_X_frenzy_charges", 20))
    for base in (None, *weapons):
        try:
            if sc.score(build_of(skill, base, need, pair), enemy).status == "scored":
                return True
        except (KeyError, ValueError):
            return False
    return False


def scored(sc, enemy, weapons, skill):
    """(build, score) of a skill with the first weapon the community score takes (no weapon first), else (None, the first refusal)."""
    first = None
    for base in (None, *weapons):
        build = build_of(skill, base, *given(sc, skill))
        try:
            out = sc.score(build, enemy)
        except (KeyError, ValueError) as exc:
            return None, f"{type(exc).__name__}: {exc}"
        if out.status == "scored":
            return build, out
        first = first or "; ".join(out.reasons)
        if "weapon" not in "; ".join(out.reasons):
            break
    return None, first


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    own = {k: content_hash(capture(install, tools)) for k, capture in CAPTURES.items()}
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH, **own}
    del hashes["item_quality"]
    sc = cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    pack = (geometry.Place("a", 0, 0, 1), geometry.Place("b", 20, 0, 1), geometry.Place("c", 40, 0, 1))
    rows = {}
    by_class = {}
    for w in sc.weapons:
        by_class.setdefault(w["class_id"], w["base_id"])
    weapons = tuple(by_class.values())
    kinds, got, opened = {}, {}, {}
    snap = open_catalog.capture(install, tools)
    extra = open_skills.Open(open_catalog.load(snap, content_hash(snap)))
    left = skill_kinds.left_out(extra, refused_skills.out_of_reach(install, tools, refused_skills.grants(install, tools)))
    gone = {*left["unused"], *left["ammunition"]}
    for kind in KINDS:
        ids = sorted(k for k in sc.replay._tags if k.endswith("Player") and k not in gone and skill_kinds.holds(kind, sc.replay.skill_tags(k), "Attack" in sc.replay.skill_tags(k)))
        for k in ids:
            if k not in got:
                got[k] = scored(sc, enemy, weapons, k)
        takes = [k for k in ids if got[k][0] is not None]
        sc.open_skills = sc.replay.open_skills = extra
        for k in ids:
            if got[k][0] is None and k not in opened:
                opened[k] = opens(sc, enemy, weapons, k)
        sc.open_skills = sc.replay.open_skills = None
        kinds[kind] = {"skills": len(ids), "scored": takes, "open": [k for k in ids if opened.get(k)], "refusals": dict(Counter(got[k][1] for k in ids if got[k][0] is None).most_common(3))}
        print(kind, len(ids), "skills,", len(takes), "scored,", len(kinds[kind]["open"]), "more opened")
    for skill in SKILLS:
        build, plain = scored(sc, enemy, weapons, skill)
        if build is None:
            rows[skill] = {"status": "refused", "reasons": [plain]}
            print(skill, "refused", plain[:120])
            continue
        row = {"status": plain.status, "dps": str(plain.dps), "weapon": build.items[0]["base_id"] if build.items else None}
        pairs = {
            "delivery": (sc.score_delivery, delivery.Scenario(pack, stats=FLIGHT), projectile_flight.Scenario(pack, stats=FLIGHT)),
            "timing": (sc.score_timing, skill_timing_mods.Scenario(TIMING), action_timing.Scenario(TIMING)),
            "control": (sc.score_stun, stun.Scenario(enemy_level=82, stats=CONTROL), crowd_control.Scenario(enemy_level=82, stats=CONTROL))}
        for name, (method, first, new) in pairs.items():
            actions, sc.actions = sc.actions, None
            a = method(build, enemy, first)
            sc.actions = actions
            b = method(build, enemy, new)
            row[name] = {"status": b.status, "reasons": list(b.reasons), "first_dps": str(a.dps), "dps": str(b.dps), "rule": b.rule, "digest": b.digest,
                         "total_dps": str(getattr(b, "total_dps", None)), "consumed": sorted({c[1] for c in b.consumed}), "coverage": str(b.coverage)}
        rows[skill] = row
        print(skill, plain.status,
              *(f"{n}: {row[n]['status']} {float(F(row[n]['first_dps'] or 0)) if row[n]['first_dps'] != 'None' else None} -> "
                f"{float(F(row[n]['dps'])) if row[n]['dps'] != 'None' else row[n]['reasons'][:1]}" for n in pairs if n in row))
    if args.json:
        out = {"build": {"class": "Warrior", "level": 90, "skill_level": 20, "enemy_level": 82}, "pins": dict(sc.pins), "kinds": kinds, "left_out": left, "rows": rows}
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
