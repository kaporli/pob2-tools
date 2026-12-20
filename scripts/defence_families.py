"""Family table of the defensive stats of the client (#316): which stat ids the passive tree and the rollable mods carry, and which are read.

Reads the client passive and mod snapshots (stat lexicon version 5) and sorts every stat that looks defensive into a family. Per family:
the stat ids, how many passive nodes and mods carry them, and what the engine does with them: read by the defence totals
(`combat.defences`), read by the survival model (`combat.defence_taken`, opt-in), refused with the reason of `defence_taken.REFUSED`,
or "row, no consumer" / "refused by the lexicon" (the reason the stat text gives).

Usage: python scripts/defence_families.py --install $game --tools $tools [--out families.md]
"""
import argparse
import collections
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pob2-optimizer"))
from pob2opt.catalog import class_base, gear, passives  # noqa: E402
from pob2opt.catalog.passives import DEFENCE_NAMES  # noqa: E402
from pob2opt.combat import defence_taken as dt  # noqa: E402
from pob2opt.combat import recovery_model as rm  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402

# (family, pattern over the stat id), first match wins.
FAMILIES = (
    ("damage taken as another type", r"taken_as|_taken_%_as_|taken_as_random|non_fire_damage_is_taken"),
    ("recoup", r"recoup|goes_to_(life|mana)|damage_taken_goes|prevented_recouped"),
    ("damage taken modifiers", r"damage_taken|damage_reduction|physical_damage_taken|taken_\+"),
    ("block chance and effect", r"(^|_)block|blocked"),
    ("deflection", r"deflect"),
    ("on block, on hit, on kill recovery", r"on_block|when_you_block|gained_on|_on_kill|on_kill|per_enemy_killed|on_hit|when_hit|gain_x_(life|mana)|recover_|_recovered"),
    ("stun and ailment threshold", r"stun_threshold|ailment_threshold|freeze_threshold|(^|_)threshold"),
    ("ailment and stun avoidance", r"avoid|cannot_be_(stunned|frozen|chilled|shocked|ignited|poisoned)|immun|stun_recovery|self_.*duration|on_self|on_you|_you_"),
    ("leech", r"leech"),
    ("regeneration, recharge, recovery rate", r"regen|recharge|recovery_rate|life_recovery|flask|charm"),
    ("maximum resistances and resistances", r"resist"),
    ("pools and conversion", r"maximum_(life|mana|energy_shield)|base_maximum|(^|_)(life|mana|energy_shield|armour|evasion)(_|$)|spirit|ward"),
)
FAMILY_RES = [(n, re.compile(p, re.I)) for n, p in FAMILIES]
LOOKS_DEFENSIVE = re.compile("|".join(p for _, p in FAMILIES), re.I)


def classify(stat):
    for name, rx in FAMILY_RES:
        if rx.search(stat):
            return name
    return None


def outcome(derived, stat):
    """(label, detail) of a stat: the consumer that reads it or why none does."""
    templates = derived.get("templates")
    if not templates:
        return "refused by the lexicon", derived.get("reason") or ""
    names = sorted({t["name"] for t in templates})
    if any(n in DEFENCE_NAMES or n in class_base.ATTRIBUTES for n in names):
        return "read by the defence totals", ",".join(names)
    if stat in (rm.LIFE_FLAT_STAT, rm.LIFE_PERCENT_STAT, rm.SOONER_STAT, rm.FASTER_STAT) or any(
            n in rm.LIFE_INC + rm.RECHARGE_INC + rm.RECOVERY_INC for n in names):
        return "read by the recovery model", ",".join(names)
    probe = {"name": names[0], "requires": derived.get("requires") or (), "kind": templates[0]["kind"]}
    if dt._family(probe) is not None:
        return "read by the survival model (opt-in)", ",".join(names)
    why = next((dt.refusal(n) for n in names if dt.refusal(n)), None)
    if why:
        return "refused with a reason", why
    return "row, no defence or survival consumer", ",".join(names)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    ps = passives.capture(args.install.resolve(), args.tools.resolve())
    gs = gear.capture(args.install.resolve(), args.tools.resolve())
    pi = passives.load(ps, content_hash(ps), lexicon=5)
    gi = gear.load(gs, content_hash(gs), lexicon=5)
    nodes, mods = collections.Counter(), collections.Counter()
    for n in ps["nodes"]:
        for s, _ in n["stats"]:
            nodes[s] += 1
    for m in gs["mods"]:
        for s, _ in m.get("stats") or []:
            mods[s] += 1
    table = collections.defaultdict(lambda: collections.defaultdict(list))
    for stat in sorted(set(nodes) | set(mods)):
        fam = classify(stat)
        if fam is None:
            continue
        derived = pi.derived.get(stat) or gi.derived.get(stat)
        label, detail = outcome(derived, stat)
        table[fam][(label, detail)].append(stat)
    lines = ["# Defensive stat families (client build, stat lexicon 5)", "",
             "Passive nodes and mods that carry each stat id; a stat counts once per node or mod (a stat on both counts in both columns).", "",
             "## Summary", "", "| family | outcome | stats | nodes | mods |", "|---|---|---:|---:|---:|"]
    for fam, _ in FAMILIES:
        by_label = collections.defaultdict(list)
        for (label, _), stats in table.get(fam, {}).items():
            by_label[label] += stats
        for label, stats in sorted(by_label.items()):
            lines.append(f"| {fam} | {label} | {len(stats)} | {sum(nodes[s] for s in stats)} | {sum(mods[s] for s in stats)} |")
    lines.append("")
    for fam, _ in FAMILIES:
        groups = table.get(fam)
        if not groups:
            continue
        lines += [f"## {fam}", "", "The 8 largest groups of each outcome; the rest are counted in one row.", "",
                  "| outcome | detail | stats | nodes | mods | examples |", "|---|---|---:|---:|---:|---|"]
        by_label = collections.defaultdict(list)
        for key, stats in groups.items():
            by_label[key[0]].append((key, stats))
        for label in sorted(by_label):
            ordered = sorted(by_label[label], key=lambda kv: -sum(nodes[s] + mods[s] for s in kv[1]))
            for (lab, detail), stats in ordered[:8]:
                ex = ", ".join(sorted(stats, key=lambda s: -(nodes[s] + mods[s]))[:3])
                lines.append(f"| {lab} | {detail[:70]} | {len(stats)} | {sum(nodes[s] for s in stats)} | {sum(mods[s] for s in stats)} | {ex[:110]} |")
            rest = [s for _, stats in ordered[8:] for s in stats]
            if rest:
                lines.append(f"| {label} | (other groups) | {len(rest)} | {sum(nodes[s] for s in rest)} | {sum(mods[s] for s in rest)} | |")
        lines.append("")
    text = "\n".join(lines) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8", newline="\n")
    else:
        print(text)


if __name__ == "__main__":
    main()
