"""Dev run of the Life and Energy Shield costs of a skill on the real client snapshots (#353, docs/specs/skill-timing.md).

    python scripts/check_paid_pools.py --install <PoE2 Steam dir> --tools <client tools> --json FILE

Level 20 Arc of a level 90 Witch without items against a level 82 enemy whose hits deal a hundredth of their damage (the full ones kill in 3 hits
whatever the skill costs), with the mana and the leech options on: without a cost stat, with
each passive that has one, and with each support that has one. A refused score is recorded with its reason."""
import argparse
import json
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import action_stats, leech  # noqa: E402
from pob2opt.combat import enemy_presets, skill_timing_mods as tm  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

COSTS = {*tm.CONVERT, *tm.GAIN_LIFE, *tm.GAIN_ES, tm.BASE_LIFE}  # stats that make a skill pay Life or Energy Shield


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    own = {"actions": content_hash(action_stats.capture(install, tools)), "leech": content_hash(leech.capture(install, tools))}
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH, **own}
    del hashes["item_quality"]
    sc = cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True, mana=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    enemy = replace(enemy, hit=replace(enemy.hit, damage=tuple((k, v / 100) for k, v in enemy.hit.damage)))
    cases = [("plain", (), ())]
    cases += [(f"node {g}", (int(g),), ()) for g, n in sorted(sc.passives.items()) if isinstance(n, dict)
              and any(s in COSTS for s, _ in n.get("stats", ()))]
    cases += [(k, (), ((k, 1),)) for k, e in sorted(sc.actions["effects"].items()) if k.startswith("Support")
              and any(s in p["constants"] or any(s in lv for lv in p["levels"].values()) for p in e["parts"].values() for s in action_stats.COST)]
    rows = {}
    for name, nodes, supports in cases:
        try:
            out = sc.score(cs.Build("Witch", 90, "ArcPlayer", 20, nodes=nodes, supports=supports, enemy_level=82, rewards=None), enemy)
        except (KeyError, ValueError) as exc:
            rows[name] = {"status": "error", "reasons": [f"{type(exc).__name__}: {exc}"[:200]]}
            print(name, rows[name])
            continue
        if out.status != "scored":
            rows[name] = {"status": out.status, "reasons": list(out.reasons)}
            print(name, rows[name])
            continue
        m, r = out.survival["mana"], out.survival["recovery"]
        build = cs.Build("Witch", 90, "ArcPlayer", 20, nodes=nodes, supports=supports)
        rows[name] = {"status": out.status, "stats": sorted([s, v] for _, s, v in sc.raw_stats(build) + sc._cost_rows(build) if s in {*COSTS, *action_stats.COST}),
                      "mana": m["cost_per_use"], "life": m["life_cost_per_use"], "energy_shield": m["energy_shield_cost_per_use"],
                      "life_cost_per_s": m["life_cost_per_second"], "energy_shield_cost_per_s": m["energy_shield_cost_per_second"],
                      "life_gain_per_s": r["life_per_s"], "life_sustain": r.get("life_sustain"), "energy_shield_sustain": r.get("energy_shield_sustain"),
                      "survives": out.survival["survives"], "timeline": r["timeline"]}
        print(name, {k: v for k, v in rows[name].items() if k not in ("life_sustain", "energy_shield_sustain")})
    if args.json:
        args.json.write_text(json.dumps({"pins": dict(sc.pins), "rows": rows}, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
