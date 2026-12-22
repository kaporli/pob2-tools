"""Why each `modeled` unit of the coverage map could fail the strict counting rule. Read-only: changes no claim.

    python scripts/audit_modeled.py --collection <coverage_map cache>/collection.json --reach <GEM-LEVELS/reach.json> [--json FILE]

reach.json is the per-gem verdict of `check_gem_levels.py` (#404): which gems and granted skills the scorer scores.

Flags of a unit (independent):
  E  a skill unit on a refused skill, read by the default path: fails under any reading
  A  the stat is of one skill kind by its meaning and part of that kind is refused
  C  read only by an opt-in model or score, or only with a condition
  B  a general stat (mods, passives, supports, items): read for the accepted skills while other skills are refused
  D  none of the above
Stat kinds come from the stat lexicon's row tags, weapons and condition words and from reach.json (level stats); only a stat
without lexicon rows is sorted by its id (marked `id`). One group per unit for tables: E, then A, C, B, D.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import coverage_map as cm
from pob2opt.catalog import client_stats

# kind: the skill types that make a skill one of that kind
KINDS = {
    "projectile": ("Projectile",), "area": ("Area",), "melee": ("Melee",), "minion": ("Minion", "CreatesMinion"),
    "companion": ("Companion", "CreatesCompanion"), "meta": ("Meta",), "triggered": ("Triggered", "InbuiltTrigger"),
    "plant": ("Plant",), "channelling": ("Channel",), "curse": ("AppliesCurse",), "mark": ("Mark",), "herald": ("Herald",),
    "warcry": ("Warcry",), "movement": ("Movement", "Travel"), "fragment": ("Fragment",), "invocation": ("Invocation",),
    "shapeshift": ("Shapeshift",), "totem": ("SummonsTotem",), "ballista": ("TotemsAreBallistae",), "banner": ("Banner",),
    "trap": ("ThrowsTrap",), "grenade": ("Grenade",), "aura": ("Aura",), "strike": ("Strike",), "slam": ("Slam",),
    "bow": ("Bow",), "spear": ("Spear",), "crossbow": ("CrossbowSkill", "CrossbowAmmoSkill"),
    "lightning": ("Lightning",), "cold": ("Cold",), "fire": ("Fire",), "chaos": ("Chaos",), "physical": ("Physical",),
}
# weapon classes without a skill type of their own: every refused attack is counted (approximation)
OTHER_WEAPONS = ("WeaponMelee", "Weapon1H", "Weapon2H", "Dagger", "Staff", "Sword", "Flail", "Axe", "Mace", "Claw", "Wand", "Unarmed")
KINDS.update({"attacks with a weapon class": ("Attack",)})
TAG_KINDS = {"Projectile": "projectile", "Melee": "melee", "Area": "area", "Minion": "minion"}
# condition words that name a skill kind (not a state of the player or the enemy)
WORDS = (
    (r"^for minions", "minion"), (r"for companions", "companion"), (r"for meta skills", "meta"), (r"for triggered", "triggered"),
    (r"with plant skills", "plant"), (r"for channelling", "channelling"), (r"for curse skills", "curse"),
    (r"for herald skills", "herald"), (r"with warcries", "warcry"), (r"with movement skills", "movement"),
    (r"for fragment skills", "fragment"), (r"for invocated", "invocation"), (r"with bow skills", "bow"),
    (r"with unarmed attacks", "attacks with a weapon class"), (r"with lightning skills", "lightning"),
    (r"with cold skills", "cold"), (r"with fire skills", "fire"), (r"with chaos skills", "chaos"),
    (r"with physical skills", "physical"), (r"with elemental skills", "lightning cold fire"), (r"with totem", "totem"),
    (r"with traps?\b", "trap"), (r"with grenades?", "grenade"), (r"with mark", "mark"), (r"with strikes", "strike"),
    (r"with slam", "slam"),
)
ID_WORDS = (  # only for stats without lexicon rows
    ("totem", r"totem"), ("ballista", r"ballista"), ("banner", r"banner"), ("trap", r"(^|_)traps?(_|$)"),
    ("minion", r"minion"), ("companion", r"companion"), ("warcry", r"warcry"), ("curse", r"curse"), ("mark", r"(^|_)mark(_|$|s_)"),
    ("herald", r"herald"), ("aura", r"(^|_)aura"), ("projectile", r"projectile|pierce|(^|_)chain|(^|_)fork"),
    ("area", r"area_of_effect|_radius"), ("melee", r"melee"), ("strike", r"(?<!critical)(^|_)strike(_|$|s_)"), ("slam", r"(^|_)slam"),
    ("grenade", r"grenade"), ("spear", r"spear"), ("bow", r"(^|_)bow(_|$)"), ("crossbow", r"crossbow"),
    ("channelling", r"channel"), ("meta", r"(^|_)meta_|invocation"), ("triggered", r"trigger"), ("shapeshift", r"shapeshift"),
)
DEFENCE = ("combat/defences.py", "gear armour local")
OPT_IN = re.compile(r"opt-in|skill geometry|skill charges|dreamers_wrath|keystone")
CONDITION = "conditions by the uptime model"


def verdicts(reach, skills):
    """{effect: reason it is refused, or "" when scored}. Gems a player cannot get and effects without a verdict are absent."""
    scored = lambda how, why: bool(how) or "level changes no" in why
    out = {}
    for effect, how in reach["gems"].items():
        why = reach["why"].get(effect, "")
        out[effect] = "" if scored(how, why) else why or "not scored"
    for rows in reach["grants"].values():
        for effect, how, why in rows:
            if scored(how, why):
                out[effect] = ""
            else:
                out.setdefault(effect, why or "not scored")
    return {e: w for e, w in out.items() if e in skills and e not in reach["left_out"]}


def kind_refusals(skills, refused):
    """{kind: (refused effects of the kind, all judged effects of the kind)}."""
    out = {}
    for kind, types in KINDS.items():
        members = sorted(e for e, s in skills.items() if set(types) & set(s["types"]) and e in refused)
        out[kind] = ([e for e in members if refused[e]], members)
    return out


def stat_kinds(stat, derived):
    """({kind}, how they were found)."""
    templates = derived["templates"] or []
    found = set()
    for t in templates:
        found |= {TAG_KINDS[x] for x in t["tags"] if x in TAG_KINDS}
        for w in t["weapons"]:
            key = w.lower()
            found.add(key if key in KINDS else "attacks with a weapon class")
    for text in derived["requires"]:
        for pattern, kinds in WORDS:
            if re.search(pattern, text.lower()):
                found |= set(kinds.split()) if kinds in ("lightning cold fire",) else {kinds}
    if templates or derived["requires"]:
        return found, "lexicon"
    return {kind for kind, pattern in ID_WORDS if re.search(pattern, stat)}, "id"


def audit(collection, reach):
    result = cm.analyse(collection)
    units = [u for u in result["units"] if u["status"] == "modeled"]
    lex = client_stats.lexicon(2)
    rows = {k: v["row"] for k, v in collection["stats"].items()}
    texts = {k: v.get("base", v["entry"]) for k, v in collection["stats"].items()}
    skills = {s["id"]: s for s in collection["skills"]}
    refused = verdicts(reach, skills)
    kinds = kind_refusals(skills, refused)
    memo = {}
    for u in units:
        stat = u["stat"]
        if stat not in memo:
            found, how = stat_kinds(stat, client_stats.derive(stat, rows.get(stat), texts.get(stat), lex))
            level = reach["stats"].get(stat)
            missing = {k: kinds[k] for k in found if kinds[k][0]}
            why = [f"{k}: {len(r)} of {len(m)} refused, e.g. {r[0]} ({refused[r[0]]})" for k, (r, m) in sorted(missing.items())]
            if level:
                how, why = "reach", ([f"level: {level['scored']} of {level['gems']} gems scored"] if level["scored"] < level["gems"] else [])
            memo[stat] = (sorted(found), how, why)
        found, how, why = memo[stat]
        own = u["category"] == "skills"
        opt = bool(OPT_IN.search(u["reader"]))
        flags = set()
        if own and refused.get(u["entity"]) and not opt:
            flags.add("E")
        if not own and why:
            flags.add("A")
        if opt or CONDITION in u["reader"]:
            flags.add("C")
        if not own and not found and any(refused.values()):
            flags.add("B")
        u.update(flags=flags, kinds=found, how=how, why=why, group=next((g for g in "EACB" if g in flags), "D"),
                 judged=not own or u["entity"] in refused)
    return result, units, refused


def share(n, total):
    return f"{n} ({100 * n / total:.2f}%)"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--collection", type=Path, required=True)
    ap.add_argument("--reach", type=Path, required=True)
    ap.add_argument("--json", type=Path, help="write every judged unit here")
    args = ap.parse_args(argv)
    load = lambda p: json.loads(p.read_text(encoding="utf-8"))
    result, units, refused = audit(load(args.collection), load(args.reach))
    total, modeled = len(result["units"]), len(units)
    print("units", total, "modeled", share(modeled, total))
    print("skills judged", len(refused), "refused", sum(bool(w) for w in refused.values()))
    print("flag counts (overlapping):", dict(Counter(f for u in units for f in u["flags"])))
    print("group (one per unit):", dict(Counter(u["group"] for u in units)))
    print("skill units without a verdict (left in D or C):", sum(not u["judged"] for u in units))
    for drop in ("E", "A", "AC", "ABC", "EA", "EAC", "EABC"):
        n = sum(not u["flags"] & set(drop) for u in units)
        print(f"modeled if {'+'.join(drop)} were partial:", share(n, total))
    narrow = lambda u: CONDITION in u["reader"] and not OPT_IN.search(u["reader"].split(" (conditions")[0])
    print("C split: condition-gated", sum(map(narrow, units)), "; opt-in model or score", sum("C" in u["flags"] and not narrow(u) for u in units))
    print("A without C (rests on the gem probe alone):", sum("A" in u["flags"] and "C" not in u["flags"] for u in units))
    for name, gone in (("E+A+condition-gated", lambda u: u["flags"] & {"E", "A"} or narrow(u)),
                       ("E+A+C+offence B", lambda u: u["flags"] & {"E", "A", "C"} or "B" in u["flags"] and not u["reader"].startswith(DEFENCE))):
        print(f"modeled if {name} were partial:", share(sum(not gone(u) for u in units), total))
    print("D units by category:", dict(Counter(u["category"] for u in units if u["group"] == "D")),
          "; without a refusal verdict:", sum(not u["judged"] for u in units if u["group"] == "D"))
    out = {e for e, why in refused.items() if why}
    open_ = {u["entity"] for u in result["units"] if u["category"] == "skills" and u["status"] != "modeled"}
    print("refused skills:", len(out), "with at least one open unit of their own:", len(out & open_))
    print("skills scored:", share(len(refused) - len(out), len(refused)))
    bad = {u["stat"] for u in units if u["group"] == "E"}
    print("accepted-skill units whose stat also sits on a refused skill:",
          sum(u["category"] == "skills" and u["group"] != "E" and u["stat"] in bad for u in units))
    print("B defence / other:", dict(Counter("defence" if u["reader"].startswith(DEFENCE) else "offence or other"
                                            for u in units if u["group"] == "B")))
    print("A stats sorted by:", dict(Counter(u["how"] for u in units if u["group"] == "A")))
    print("A by kind (units, overlapping):", Counter(k for u in units if u["group"] == "A" for k in u["kinds"]).most_common())
    print("\ngroup x category:", sorted(Counter((u["group"], u["category"]) for u in units).items()))
    families = Counter((u["family"] or "none", u["group"]) for u in units)
    print("\nfamily | E A C B D")
    for family in sorted({f for f, _ in families}, key=lambda f: -sum(families[f, g] for g in "EACBD")):
        print(family, "|", " ".join(str(families[family, g]) for g in "EACBD"))
    for group in "EACBD":
        print(f"\n## {group}")
        pool = sorted((u for u in units if u["group"] == group), key=lambda u: (u["stat"], str(u["entity"])))
        seen, picked = set(), []
        for u in pool[:: max(1, len(pool) // 60)]:
            key = (u["reader"], u["category"])
            if u["stat"] not in seen and (len(picked) < 6 or key not in seen):
                seen |= {u["stat"], key}
                picked.append(u)
        for u in picked[:10]:
            print(f"  {u['stat']} | {u['category']} {u['entity']} | {u['reader']} | "
                  f"{refused.get(u['entity'], '') if group == 'E' else '; '.join(u['why'])[:150]}")
    if args.json:
        args.json.write_text(json.dumps([{**{k: u[k] for k in ("category", "entity", "stat", "family", "reader", "group", "why")},
                                          "flags": "".join(sorted(u["flags"]))} for u in units], default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
