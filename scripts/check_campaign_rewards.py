"""Audit catalog.campaign_rewards/1 against PoB 0.26.0 (2e216b1). Needs the game install; see docs/specs/campaign-rewards.md.

1. The nine rewards PoB turns on by default (pob_oracle.POB_DEFAULT_REWARDS) are client rewards, permanent, campaign,
   and in the client preset.
2. --pob-rewards (campaign_rewards.json, runs/campaign-excerpt/campaign_rewards.lua): naked Witch and Warrior with every
   PoB quest option on, off, and each off alone. The engine runs the same rewards by client id and its Life, Mana,
   Spirit, attributes and elemental resistance totals (penalty -60) must equal PoB's.
3. Prints the client preset rewards PoB does not apply (a finding, not a failure).
Any mismatch in 1 or 2 fails the run.
"""
import argparse
import json
from pathlib import Path

from pob_oracle import POB_DEFAULT_OPTIONS, POB_DEFAULT_REWARDS
from pob2opt.catalog import campaign_rewards, class_base
from pob2opt.combat.defences import defences
from pob2opt.domain.identity import content_hash

FIELDS = ("Life", "Mana", "Spirit", "Str", "Dex", "Int")
RESISTS = ("Fire", "Cold", "Lightning", "Chaos")


def default_failures(rewards):
    out = []
    for rid in POB_DEFAULT_REWARDS:
        r = rewards.get(rid)
        if r is None:
            out.append(f"{rid}: not a client reward")
        elif (r["kind"], r["phase"]) != ("permanent", "campaign") or rid not in rewards.preset:
            out.append(f"{rid}: {r['kind']} {r['phase']}, not a permanent campaign reward in the preset")
    return out


def parity_failures(index, rows):
    out = []
    for r in rows:
        off = {POB_DEFAULT_REWARDS[POB_DEFAULT_OPTIONS.index(v)] for v in r["off"]}
        taken = [i for i in POB_DEFAULT_REWARDS if i not in off]
        mine = defences(index, r["class"], r["level"], (), (), {}, {}, rewards=taken)
        flat = {k: mine[k] for k in ("Life", "Mana", "Spirit")} | mine["attributes"]
        flat |= {f"{n}ResistTotal": mine["resistances"][n]["total"] for n in RESISTS}
        want = {k: r[k] for k in FIELDS} | {f"{n}ResistTotal": r[f"{n}ResistTotal"] for n in RESISTS}
        out += [f"{r['class']} {r['level']} off={sorted(off) or '-'} {k}: PoB {want[k]} engine {flat[k]}"
                for k in want if want[k] != flat[k]]
        if "Life" in flat and class_base.character(index, r["class"], r["level"], rewards=taken)["Life"] != r["Life"]:
            out.append(f"{r['class']} {r['level']} class_base Life differs from PoB")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--class-base-hash", required=True)
    ap.add_argument("--pob-rewards", type=Path, required=True)
    args = ap.parse_args(argv)
    snapshot = class_base.capture(args.install.resolve(), args.tools.resolve())
    if content_hash(snapshot) != args.class_base_hash:
        raise SystemExit("stale class base snapshot: " + content_hash(snapshot))
    index = class_base.load(snapshot, args.class_base_hash)
    rows = json.loads(args.pob_rewards.read_text(encoding="utf-8"))["rows"]
    failures = default_failures(index.rewards) + parity_failures(index, rows)
    print(snapshot["sources"]["steam_build"], len(index.rewards), "rewards,", len(index.rewards.preset), "in the preset,",
          len(rows), "PoB rows")
    for rid in sorted(index.rewards.preset - set(POB_DEFAULT_REWARDS)):
        print("client preset, not applied by PoB:", rid, index.rewards[rid]["stats"])
    if failures:
        raise SystemExit("campaign rewards audit failed:\n" + "\n".join(failures))
    print("ok")


if __name__ == "__main__":
    main()
