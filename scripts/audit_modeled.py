"""Why each `modeled` unit of the coverage map could fail the strict counting rule. Read-only: changes no claim.

    python scripts/audit_modeled.py --collection <coverage_map cache>/collection.json --reach <GEM-LEVELS/reach.json> [--json FILE]

reach.json is the per-gem verdict of `scripts/check_gem_levels.py` on branch engine/gems2 (#404): which gems and granted skills
the scorer scores with a gem level probe. It does not run `score_curses`, `score_trigger` or the Spirit model.

One group per unit, first that applies:
  N  no ClientScorer path reads the stat (the minion model, apart from the summon count Spirit uses)
  E  a skill unit on a refused skill, read by the hit or by a score that starts from it: fails under any reading
  A  the stat is of one skill kind and part of that kind is refused (READERS on the hit path only)
  W  as A, but only for a weapon class: skills are not joined to weapon classes here, so approximate
  S  strict C: only with a condition, or only reported
  U  a kind stat read by its own family model, whose accepted skills this script does not check
  V  a skill unit without a refusal verdict
  B  a general stat: read for the accepted skills while other skills are refused
  D  none of the above (a skill unit on a scored skill)
O (flag, not a group) marks every unit behind one opt-in; BRIEF counts one opt-in as modeled, so it is only the wide reading.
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
WEAPON = "attacks with a weapon class"
KINDS[WEAPON] = ("Attack",)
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
    ("minion", r"minion"), ("companion", r"companion"), ("warcry", r"warcry"), ("curse", r"curse(?!d)"), ("mark", r"(^|_)mark(_|$|s_)"),
    ("herald", r"herald"), ("aura", r"(^|_)aura"), ("projectile", r"projectile|pierce|(^|_)chain(?!_reaction)|(^|_)fork"),
    ("area", r"area_of_effect|(?<!_in)_radius"), ("melee", r"melee"), ("strike", r"(?<!critical)(^|_)strike(_|$|s_)"), ("slam", r"(^|_)slam"),
    ("grenade", r"grenade"), ("spear", r"spear"), ("bow", r"(^|_)bow(_|$)"), ("crossbow", r"crossbow"),
    ("channelling", r"channel"), ("meta", r"(^|_)meta_|invocation"), ("triggered", r"trigger"), ("shapeshift", r"shapeshift"),
)
DEFENCE = ("combat/defences.py", "gear armour local")
OPT_IN = re.compile(r"opt-in|skill geometry|skill charges|dreamers_wrath")
# the stats of `combat.minions.summon` that `combat.spirit` uses for the count of a reserving minion skill
SUMMON_COUNT = ("skill_desired_amount_override", "skill_desired_initial_amount")
NO_PATH = "combat/minions.py"
REPORT_ONLY = ("Spirit and reservation model",)  # report and legality; the life pool only with auras= as well
SECOND = ("aura effects",)  # applied only with auras= and buffs= together
OWN_MODEL = ("curse model", "energy trigger model", "combat/deployables.py", "combat.dreamers_wrath", "Spirit and reservation model")
CONDITION = "conditions by the uptime model"


def verdicts(reach, skills):
    """{effect: reason it is refused, or "" when scored}. Gems a player cannot get and effects without a verdict are absent."""
    # a charge method is a declared input, not a refusal
    scored = lambda how, why: bool(how) or "level changes no" in why or "charge method" in why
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


# kinds that are about more than hits: a skill without a damage set still belongs to them
NOT_ABOUT_HITS = ("curse", "warcry", "herald", "aura", "banner", "mark", "meta", "triggered", "invocation", "movement")


def counts(kind, skill, why):
    """A refusal that says a skill without a Hit type deals no damage is no gap for a damage stat."""
    no_damage = why == "no stat set deals damage"
    return bool(why) and (not no_damage or "Hit" in skill["types"] or kind in NOT_ABOUT_HITS)


def kind_refusals(skills, refused):
    """{kind: (refused effects of the kind, all judged effects of the kind)}."""
    out = {}
    for kind, types in KINDS.items():
        members = sorted(e for e, s in skills.items() if set(types) & set(s["types"]) and e in refused)
        out[kind] = ([e for e in members if counts(kind, skills[e], refused[e])], members)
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
        own, reader = u["category"] == "skills", u["reader"]
        summon = stat in SUMMON_COUNT
        flags = set()
        if reader.startswith(NO_PATH) and not summon:
            flags.add("N")
        if own and refused.get(u["entity"]) and not reader.startswith(OWN_MODEL) and not summon:
            flags.add("E")
        family = reader.startswith(OWN_MODEL) and not reader.startswith(REPORT_ONLY)
        if family and (not own or refused.get(u["entity"])):
            flags.add("U")  # its own model decides which skills it scores
        if not own and why and not family and not reader.startswith(REPORT_ONLY):
            if how != "reach" and all(w.startswith(WEAPON + ":") for w in why):
                flags.add("W")
            else:
                flags.add("A")
        if CONDITION in reader or reader == "skill charges" or reader.startswith(REPORT_ONLY + SECOND) or summon:
            flags.add("S")
        if OPT_IN.search(reader):
            flags.add("O")
        if own and u["entity"] not in refused:
            flags.add("V")
        if not own and not found and not family and any(refused.values()):
            flags.add("B")
        u.update(flags=flags, kinds=found, how=how, why=why, group=next((g for g in GROUPS if g in flags), "D"))
    return result, units, refused


GROUPS = "NEAWSUVB"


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
    out = {e for e, why in refused.items() if why}
    open_ = {u["entity"] for u in result["units"] if u["category"] == "skills" and u["status"] != "modeled"}
    print("skills judged", len(refused), "scored", len(refused) - len(out), "refused", len(out),
          "; refused with an open unit of their own:", len(out & open_))
    print("group (one per unit):", {g: sum(u["group"] == g for u in units) for g in GROUPS + "D"})
    narrow = lambda u: u["flags"] & set("NEAS")
    readings = {
        "certain (N+E)": lambda u: u["flags"] & set("NE"),
        "A (with N+E)": lambda u: u["flags"] & set("NEA"),
        "A+C (strict C)": narrow,
        "A+C strict, W too": lambda u: narrow(u) or "W" in u["flags"],
        "A+C wide (any opt-in), with U and W": lambda u: u["flags"] & set("NEASOUW"),
        "A+B+C (strict C)": lambda u: narrow(u) or u["flags"] & set("BWUV"),
        "A+C strict+B, offence B only": lambda u: narrow(u) or "W" in u["flags"] or "B" in u["flags"] and not u["reader"].startswith(DEFENCE),
    }
    for name, gone in readings.items():
        print(f"modeled if {name}:", share(sum(not gone(u) for u in units), total))
    bad = {u["stat"] for u in units if u["group"] == "E"}
    print("D units whose stat also sits on a refused skill:", sum(u["group"] == "D" and u["stat"] in bad for u in units))
    print("B defence / other:", dict(Counter("defence" if u["reader"].startswith(DEFENCE) else "offence or other"
                                            for u in units if u["group"] == "B")))
    print("A and W stats sorted by:", dict(Counter(u["how"] for u in units if u["group"] in "AW")))
    print("A by kind (units, overlapping):", Counter(k for u in units if u["group"] == "A" for k in u["kinds"]).most_common())
    print("\ngroup x category:", sorted(Counter((u["group"], u["category"]) for u in units).items()))
    print("\ngroup x reader:")
    for (g, r), n in sorted(Counter((u["group"], u["reader"][:60]) for u in units if u["group"] in "NSU").items()):
        print(" ", g, n, r)
    cols = GROUPS + "D"
    families = Counter((u["family"] or "none", u["group"]) for u in units)
    print("\nfamily | " + " ".join(cols))
    for family in sorted({f for f, _ in families}, key=lambda f: -sum(families[f, g] for g in cols)):
        print(family, "|", " ".join(str(families[family, g]) for g in cols))
    if args.json:
        args.json.write_text(json.dumps([{**{k: u[k] for k in ("category", "entity", "stat", "family", "reader", "group", "why")},
                                          "flags": "".join(sorted(u["flags"]))} for u in units], default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
