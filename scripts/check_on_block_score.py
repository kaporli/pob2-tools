"""Dev run of `ClientScorer.score_on_block` and of the block stats with a second effect (#372) on the real client snapshots.

    python scripts/check_on_block_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot docs/evidence/BLOCK-372/block-snapshot.json \
        [--json FILE]

A Warrior with a one hand mace and a Buckler, a Tower shield or none, against the natural level 82 monster hitting every 0.7 s. Each stat comes from a
client mod put on the shield (or the weapon), or is declared where no mod fits; each run is compared with the same build without it and fails when the number
it should raise does not rise. Prints the own hit of Parry and of Raise Shield at gem level 15.
"""
import argparse
import json
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import armour_bases, charge_sources, condition_keywords, damage_conversion  # noqa: E402
from pob2opt.catalog import stun as stun_catalog  # noqa: E402
from pob2opt.combat import block, enemy_presets, on_block, uptime  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

SKILL = "Melee1HMacePlayer"
HALF = 40  # additional_block_%
# stat: (what rises, declared (stat, value) or None for a client mod, extra scenario)
CASES = {
    "minimum_added_fire_damage_if_blocked_recently": ("dps", None, {}),
    "attack_speed_+%_if_have_blocked_recently": ("dps", None, {}),
    "main_hand_attacks_with_this_weapon_minimum_added_physical_damage_per_1%_block_chance": ("dps", None, {"slot": "Weapon 1"}),
    "critical_chance_luck_against_parry_debuffed_enemies": ("dps", 1, {"active_every": 3}),
    "parry_successfully_parrying_projectile_gives_damage_+%_to_your_next_melee_attack": ("dps", 40, {"active_every": 3, "hit_kind": "projectile"}),
    "X_armour_if_you_have_blocked_recently": ("hits", None, {}),
    "block_chance_+X%_per_100_base_armour_on_armours": ("hits", None, {"block": 5}),   # under the maximum with the shield
    # last: it turns on the damage conversion model, which is the one that reads penetration
    "fire_penetration_%_if_you_have_blocked_recently": ("dps", None, {"with": "minimum_added_fire_damage_if_blocked_recently", "resist": 50, "conversion": True}),
}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--snapshot", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    snap = json.loads(args.snapshot.read_text(encoding="utf-8"))
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH, "block": content_hash(snap),
              "conditions": content_hash(condition_keywords.capture(install, tools)), "stun": content_hash(stun_catalog.capture(install, tools)),
              "uptime": content_hash(charge_sources.capture(install, tools))}
    del hashes["item_quality"]
    sc = cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    rows = {r["id"]: r for r in armour_bases.capture(install, tools)["bases"]}

    def base(kind):
        return max((b for b, k in snap["offhand"].items() if k == kind and b in rows), key=lambda b: (rows[b]["armour"] + rows[b]["evasion"], b))
    shields = {k: base(k) for k in ("Buckler", "Targe", "TowerShield")}

    def build(kind, mods=(), weapon=None, held=()):
        return cs.Build("Warrior", 90, SKILL, 20, rewards=None, items=(
            {"slot": "Weapon 1", "base_id": weapon or mace, "mods": tuple(held)}, {"slot": "Weapon 2", "base_id": shields[kind], "mods": tuple(mods)}))
    mace = next(w["base_id"] for w in sc.weapons if w["class_id"] == "One Hand Mace" and sc.score(build("Targe", weapon=w["base_id"]), enemy).status == "scored")

    def mod_of(stat):
        """The client mod with the fewest stats that has it, at its highest values."""
        found = sorted((len(m["stats"]), k) for k, m in sc.gear.items() if isinstance(m, dict) and any(st == stat for st, _ in m.get("stats", ())))
        return None if not found else {"mod_id": found[0][1], "values": tuple(v[1] for _, v in sc.gear[found[0][1]]["stats"])}
    bad, out = [], {}

    def run(mods, stats, extra, slot="Weapon 2", chance=HALF, foe=enemy):
        scenario = block.Scenario(**{"hit_kind": "strike", "active_every": 0, **extra}, stats=(("declared", "additional_block_%", chance), *stats))
        return sc.score_on_block(build("Targe", *((mods, None) if slot == "Weapon 2" else ((), None, mods))), foe, scenario, uptime.Scenario())
    for stat, (what, value, extra) in CASES.items():
        extra = dict(extra)
        if extra.pop("conversion", False):
            snapshot = damage_conversion.capture(install, tools, False)
            sc.replay.enable_conversion(damage_conversion.load(snapshot, content_hash(snapshot)))
        beside = (mod_of(extra.pop("with")),) if "with" in extra else ()
        foe = replace(enemy, enemy=replace(enemy.enemy, resistances=(("fire", extra.pop("resist", 0)),)))
        where = extra.pop("slot", "Weapon 2"), extra.pop("block", HALF), foe
        mod = mod_of(stat) if value is None else None
        if value is None and mod is None:
            bad.append(f"{stat}: no client mod")
            continue
        stats = () if value is None else (("declared", stat, value),)
        plain, got = run(beside, (), extra, *where), run((*beside, *((mod,) if mod else ())), stats, extra, *where)
        if got.status != "scored" or plain.status != "scored":
            bad.append(f"{stat}: {plain.reasons} {got.reasons}")
            continue
        number = (lambda r: float(r.dps)) if what == "dps" else (lambda r: float(r.survival["total_hits"]))
        read = stat in {st for _, st, _ in (*got.consumed, *got.block.consumed)}
        out[stat] = {"mod": mod and mod["mod_id"], "before": number(plain), "after": number(got), "consumed": read, "digest": got.digest}
        print(stat, what, number(plain), "->", number(got), "consumed", read, mod and mod["mod_id"])
        if not number(got) > number(plain) or not read:
            bad.append(f"{stat}: no rise, or not consumed")
    for kind, every in (("Buckler", None), ("Targe", 3), ("TowerShield", 3)):
        got = sc.score_block(build(kind), enemy, block.Scenario(hit_kind="strike", active_every=every, active_level=15))
        out["own hit " + kind] = {"active": got.active, "dps": str(got.dps), "base": rows[shields[kind]]["armour"] + rows[shields[kind]]["evasion"]}
        print(kind, got.status, got.reasons, got.active, "dps", float(got.dps_without or 0), "->", float(got.dps or 0))
        if got.status != "scored" or not (got.active or {}).get("own_damage"):
            bad.append(f"own hit with {kind}: {got.reasons} {(got.active or {}).get('own_note')}")
    implicit = sorted({st for w in sc.weapons for st, _ in sc.replay.weapon_implicit_stats(w["base_id"]) if "parry" in st})
    out["parry stats of weapon bases"] = implicit
    print("weapon bases with", implicit)
    if args.json:
        args.json.write_text(json.dumps({"pins": dict(sc.pins), "rows": out, "bad": bad}, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print("bad:", *bad, sep="\n  ")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
