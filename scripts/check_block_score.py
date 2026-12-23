"""Dev run of the opt-in block score (#372) on the real client snapshots: a Warrior with a one hand mace, a shield and passive nodes that carry
block, deflection and Parry stats (found by stat id).

    python scripts/check_block_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot docs/evidence/BLOCK-372/block-snapshot.json \
        [--json FILE]

Against the natural level 82 monster hitting every 0.7 s: each hit kind, Parry left to the model and turned off, and a Tower shield raised on
every fourth hit. Takes about three minutes (the scorer build).
"""
import argparse
import json
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import armour_bases, condition_keywords  # noqa: E402
from pob2opt.catalog import stun as stun_catalog  # noqa: E402
from pob2opt.combat import block, enemy_presets  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

PICK = ("block_chance_+%", "additional_maximum_block_%", "additional_block_%", "recover_X_life_on_block", "base_block_%_damage_taken",
        "base_deflection_rating_%_of_evasion_rating", "base_damage_%_deflected", "deflection_rating_+%", "parried_magnitude_+%",
        "parry_skill_effect_duration_+%", "parry_stun_threshold_+%_during_parry", "maximum_ward_+%", "keystone_glancing_blows")
SKILL = "Melee1HMacePlayer"


def nodes(sc):
    """{stat: node}: the node with the lowest graph id and at most two stats for each stat of PICK."""
    found = {}
    for g in sorted(sc.passives, key=lambda k: int(k) if str(k).isdigit() else 0):
        n = sc.passives[g]
        if isinstance(n, dict) and 0 < len(n.get("stats") or ()) <= 2:
            for st, _ in n["stats"]:
                if st in PICK:
                    found.setdefault(st, int(g))
    return found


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
              "conditions": content_hash(condition_keywords.capture(install, tools)), "stun": content_hash(stun_catalog.capture(install, tools))}
    del hashes["item_quality"]
    sc = cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    found = nodes(sc)
    maces = [w["base_id"] for w in sc.weapons if w["class_id"] == "One Hand Mace"]
    rows = {r["id"]: r for r in armour_bases.capture(install, tools)["bases"]}
    shield = {c: sorted(b for b, k in snap["offhand"].items() if k == c and b in rows)[0] for c in ("Buckler", "TowerShield")}

    mod = min(k for k, m in sc.gear.items() if [st for st, _ in m["stats"]] == ["local_additional_block_chance_%"] and m["stats"][0][1][0] > 0)
    local = ({"mod_id": mod, "values": (sc.gear[mod]["stats"][0][1][1],)},)

    def build(kind, skill, picked, mods=(), weapon=None, more=()):
        items = ({"slot": "Weapon 1", "base_id": weapon or chosen, "mods": ()}, {"slot": "Weapon 2", "base_id": shield[kind], "mods": mods}, *more)
        return cs.Build("Warrior", 90, skill, 20, nodes=picked, items=items, rewards=None)
    # Every spear is refused: its implicit names Spear Throw and has no stat (catalog.implicits.DISPLAY_ONLY knows only the trap tools').
    skill, tried = SKILL, {w: sc.score(build("Buckler", SKILL, (), weapon=w), enemy) for w in maces}
    chosen = next((w for w, got in tried.items() if got.status == "scored"), None)
    if chosen is None:
        print("no mace scores:", sorted({str(got.reasons) for got in tried.values()}))
        return 1
    sure = next((e for e, part in snap["skills"]["global_always_hit"] if part == 1 and "Attack" in sc.replay.skill_tags(e)
                 and sc.score(build("Buckler", e, ()), enemy).status == "scored"), None)
    picked = tuple(sorted(set(found.values())))
    S = block.Scenario
    cases = {"buckler_no_nodes": ("Buckler", (), S(hit_kind="strike")), "buckler_never_parry": ("Buckler", picked, S(hit_kind="strike", active_every=0)),
             "buckler_strike": ("Buckler", picked, S(hit_kind="strike")), "buckler_projectile": ("Buckler", picked, S(hit_kind="projectile")),
             "buckler_spell": ("Buckler", picked, S(hit_kind="spell")), "tower_strike": ("TowerShield", picked, S(hit_kind="strike")),
             "tower_raised": ("TowerShield", picked, S(hit_kind="strike", active_every=4))}
    runs = [(name, build(kind, skill, nodes_), scenario) for name, (kind, nodes_, scenario) in cases.items()]
    runs.append(("buckler_local_block", build("Buckler", skill, (), local), S(hit_kind="strike", active_every=0)))
    # The body armour with the most evasion and the boots with the most Ward that score: deflection and Runic Ward have a pool.
    worn = []
    for slot, key in (("Body Armour", "evasion"), ("Boots", "ward")):
        for r in sorted((r for r in rows.values() if r["item_class"] == slot and r[key]), key=lambda r: (-r[key], r["id"])):
            piece = {"slot": slot, "base_id": r["id"], "mods": ()}
            if sc.score(build("Buckler", skill, picked, more=(piece,)), enemy).status == "scored":
                worn.append(piece)
                break
    for name, kind in (("evasion_ward_strike", "strike"), ("evasion_ward_projectile", "projectile")):
        runs.append((name, build("Buckler", skill, picked, more=tuple(worn)), S(hit_kind=kind)))
    if sure:
        runs.append(("always_hits", build("Buckler", sure, ()), S(hit_kind="strike", active_every=0)))
    out = {}
    for name, b, scenario in runs:
        got = sc.score_block(b, enemy, scenario)
        out[name] = {k: v for k, v in got.as_dict().items() if k not in ("not_modelled", "skipped")}
        out[name]["skill"], out[name]["hit_pct"] = b.skill, got.community.hit_pct
        out[name]["digest"], out[name]["coverage_before"] = got.digest, str(got.community.coverage)
        read = {st for _, st, _ in got.consumed}
        out[name]["picked_not_consumed"] = sorted(st for st, n in found.items() if n in b.nodes and st not in read)
        out[name]["community_total_hits"] = got.community.survival["total_hits"] if got.community.survival else None
        print(name, got.status, got.reasons, "dps", float(got.dps_without or 0), "->", float(got.dps or 0), "hits", out[name]["community_total_hits"], "->",
              (got.survival or {}).get("total_hits"), "coverage", float(got.community.coverage), "->", float(got.coverage), got.active,
              "not consumed", out[name]["picked_not_consumed"], "moved", len(got.moved), "hit", got.community.hit_pct)
    if args.json:
        args.json.write_text(json.dumps({"skill": skill, "nodes": found, "items": {"weapon": chosen, "worn": [w["base_id"] for w in worn], **shield}, "pins": dict(sc.pins), "rows": out},
                                        indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
