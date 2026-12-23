"""Dev-only PoB 0.26.0 check of the buffs of #351: Pain and Soul Offering, Sigil of Power at each Stage. PoB is a check only; the engine reads
the client. The buff in PoB has to equal the same increase written as a custom modifier, with the numbers the engine reads from the client.

  python scripts/check_offerings_pob.py --pob2-mcp ~/PycharmProjects/pob2-mcp --pob-root <PoB checkout>

PoB runs headless (`pob2mcp.engine.Pob2Engine`, never the MCP server). It has no Bone Offering or Rite of Restoration buff, no use times and
holds every Mote of Virtuous Barrier, so those are not compared.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pob2-optimizer")]

import check_minions_pob as base  # noqa: E402

from pob2opt.catalog import minion_stats  # noqa: E402
from pob2opt.combat import offerings  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402

SIGIL_MORE = 14  # circle_of_power_spell_damage_+%_final_per_stage at level 20 (the client's row; check_offerings.py reads it live)


def buffs(effect, level):
    raw = json.loads((ROOT / "docs/evidence/MINIONS/snapshot.json").read_text(encoding="utf-8"))
    skill = minion_stats.load(raw, content_hash(raw)).skill(effect)
    return offerings.buff(effect, {**dict(skill.constants), **dict(dict(skill.level_stats)[level])}, 0)


def cases():
    """[(name, variant with the buff, variant with the modifier)]"""
    one = {"class": "Witch", "level": 90, "skill_level": 10}
    for skill in ("Skeletal Warrior", "Skeletal Sniper", "Skeletal Frost Mage", "Raise Zombie"):
        for level in (1, 20):
            b = buffs(offerings.PAIN, level)
            mods = f"Minions deal {b[offerings.DAMAGE]}% increased Damage\nMinions have {b[offerings.SPEED]}% increased Attack and Cast Speed"
            yield f"{skill}, Pain Offering {level}", {**one, "skill": skill, "others": [["Pain Offering", level]]}, {**one, "skill": skill, "mods": mods}
    ball = {**one, "skill": "Fireball", "player": True}
    for level in (1, 20):
        yield f"Fireball, Soul Offering {level}", {**ball, "others": [["Soul Offering", level]]}, {
            **ball, "mods": f"{buffs(offerings.SOUL, level)[offerings.SPELL]}% increased Spell Damage"}
    for stage in range(1, 5):
        yield f"Fireball, Sigil of Power {stage}", {**ball, "others": [["Sigil of Power", 20]], "config": {"sigilOfPowerStages": stage}}, {
            **ball, "mods": f"{stage * SIGIL_MORE}% more Spell Damage"}


def numbers(row):
    out = row.get("own") or row["minion"]
    hand = out.get("MainHand") or {}
    return [out.get("Speed"), hand.get("AverageHit", out.get("AverageHit"))]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pob2-mcp", required=True)
    ap.add_argument("--pob-root", required=True)
    args = ap.parse_args()
    found = list(cases())
    variants = [{**v, "name": f"{name}{side}"} for name, a, b in found for side, v in (("", a), (" mod", b), (" off", {k: x for k, x in a.items() if k != "others"}))]
    rows, wrong = {r["name"]: r for r in base.run_pob(variants, args.pob2_mcp, args.pob_root)}, 0
    for name, *_ in found:
        trio = [rows[name + side] for side in ("", " mod", " off")]
        bad = [r["error"] for r in trio if "error" in r]
        with_it, mod, off = ([None] * 2, [None] * 2, [None] * 2) if bad else map(numbers, trio)
        ok = not bad and with_it[1] is not None and with_it != off and all(abs(a - b) <= 1e-9 * abs(b) for a, b in zip(with_it, mod))
        wrong += not ok
        print("ok " if ok else "OFF", name, "PoB buff", with_it, "as a modifier", mod, "without", off, *bad)
    print(f"{len(found) - wrong} of {len(found)} agree")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
