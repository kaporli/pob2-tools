"""Census of the skills and weapon bases the hit model refuses (#391), from the live client. Spec: docs/specs/open-skills.md.

    python scripts/refused_skills.py --install <game> --tools <reader tools> [--json docs/evidence/OPEN-SKILLS/census.json]

Every non-support effect of a gem row (the population of the coverage map) is scored with `ClientScorer.score` on a bare level 90
build and a bare enemy: at gem level 20, or its highest level below that, once per stat set and per weapon class it can use, with
the plainest base of the class. A skill for two weapons is scored with a pair of them (`Build.hands`), one that consumes Power Charges without
any (`Build.charges` with 0). Every weapon base is scored with one named attack of its class. Both run twice: `before` with the
default rules, `after` with the open skills snapshot. The reasons are the strings the code raises. The engine inputs hold the
additional effects of gems too (`links2`), which the default inputs do not: there they are refused as unknown.
The file holds client ids and reasons only.
"""
import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import coverage_map
import gem_reach_facts
from check_trigger_skills import HASHES
from pob2opt.catalog import (action_profiles, aura_effects, curse_warcry, deployables, minion_stats, open_skills as open_catalog, skill_buffs, skill_conversions,
                             skill_charges, skill_costs, skill_dot, skill_timing, typed_v3)
from pob2opt.chayula.client import read_files
from pob2opt.combat import buffs, incoming
from pob2opt.combat.charges import ChargeMethod, plan
from pob2opt.combat.mitigation import Enemy
from pob2opt.combat.open_skills import FRENZY, LATER_SETS, TWO_WEAPONS
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs

SCHEMA = "evidence.refused_skills/1"
CHARACTER, LEVEL, GEM_LEVEL = "Warrior", 90, 20
ENEMY = cs.EnemyProfile("bare", Enemy(), incoming.Hit((("physical", 100.0),), 100, hit_rate=1 / 0.7), 10.0)
# The attack each class of base is scored with. No skill can use a FishingRod.
ATTACKS = {"Spear": "MeleeSpearPlayer", "One Hand Sword": "Melee1HSwordPlayer", "Two Hand Sword": "Melee2HSwordPlayer",
           "One Hand Mace": "Melee1HMacePlayer", "Two Hand Mace": "Melee2HMacePlayer", "One Hand Axe": "Melee1HAxePlayer",
           "Two Hand Axe": "Melee2HAxePlayer", "Bow": "MeleeBowPlayer", "Crossbow": "MeleeCrossbowPlayer", "Dagger": "MeleeDaggerPlayer",
           "Claw": "MeleeClawPlayer", "Flail": "MeleeFlailPlayer", "Warstaff": "MeleeQuarterstaffPlayer", "Talisman": "BearMaulPlayer",
           "TrapTool": "ShrapnelTrapPlayer"}
# Families of the coverage map that another open branch works on.
OWNERS = {"minions and companions": "engine/minions2", "totems, ballistae and banners": "engine/deployables2",
          "traps and mines": "engine/deployables2", "triggers and meta skills": "engine/triggers3",
          "curses, marks and warcries": "engine/curses"}
BASE_OWNERS = {"TrapTool": "engine/deployables2", "Crossbow": "engine/deployables2"}  # read there for traps and ballistae only
RESOURCE_TYPES = {"Banner", "CanGainGlory", "ComboStacking"}
SET_REASONS = ("invalid damage stats", "ignores damage stats")
# What a skill without a hit of its own needs before it can score: the first type that matches.
NEEDS = (({"Banner"}, "banner: its buff, and the uptime its Glory gives (score_resources, #387)"),
         ({"Mark"}, "mark: its debuff on the enemy"), ({"AppliesCurse"}, "curse: its debuff on the enemy"),
         ({"Warcry"}, "warcry: what it empowers or grants"),
         ({"Minion", "CreatesMinion", "CommandsMinions", "Companion", "CreatesShades"}, "minion: the hit of the minion"),
         ({"SummonsTotem"}, "totem: the hit of the skill it deploys"), ({"ThrowsTrap"}, "trap: the hit of the trap"),
         ({"Meta", "Invocation"}, "meta gem: the hit of the skills it triggers"),
         ({"EmpowersOtherSkill"}, "empowerment: the skills it empowers and how often"),
         ({"Herald", "Aura", "HasReservation", "Persistent"}, "persistent buff: what it grants while reserved"),
         ({"DamageOverTime", "DegenOnlySpellDamage"}, "damage over time: its rate and uptime"),
         ({"Buff", "Guard", "Link", "Orb"}, "timed buff: what it grants and its uptime"),
         ({"GeneratesCharges", "GeneratesInfusion", "GeneratesRemnants"}, "resource: what it generates"),
         ({"Triggered", "InbuiltTrigger"}, "triggered part: the skill that triggers it"),
         ({"Movement", "Travel", "Jumping"}, "movement: no damage to score"))
# The rest, from the stats of the skill.
NOTHING, UPTIME, SPIRIT = "nothing: no damage, buff or resource in its stats", "timed buff: what it grants and its uptime", "minion: the hit of the minion"
NAMED = {"AnimusExchangePlayer": "resource: life spent, ward gained", "ManaDrainPlayer": "resource: mana leeched per second",
         "MeditatePlayer": "resource: energy shield recharge while it channels", "RunicReprievePlayer": "resource: ward while it channels",
         "CovenantOfBeidatPlayer": UPTIME, "CovenantOfKtashPlayer": UPTIME, "SigilOfPowerPlayer": UPTIME, "SacredGroundPlayer": UPTIME,
         "StaffConsecratePlayer": UPTIME, "WolfHowlPlayer": UPTIME, "PrimalAvatarPlayer": UPTIME, "ReflectionPlayer": SPIRIT,
         "WitherPlayer": "withered: its stacks on the enemy and their uptime", "RingOfBladesPlayer": "projectile: the hit of a blade and the blades per second",
         "DetonatePlayer": "detonation: the hit of what it detonates", "InevitableAgonyPlayer": "debuff: the damage it records and repeats",
         "IzarosPrototypePulsePlayer": "hazards: the hit of the hazards it triggers",
         "HeraldOfChayulaActivePlayer": "persistent buff: what it grants while reserved",
         "TimeFreezePlayer": NOTHING, "TimeSnapPlayer": NOTHING, "DodgeRollPlayer": NOTHING, "DoLiterallyNothingPlayer": NOTHING, "UnusablePlayer": NOTHING,
         "ReadiedStancePlayer": NOTHING, "InternecineDrawCyclePlayer": NOTHING,
         **{f"SummonBloodbound{k}Player": SPIRIT for k in ("Cleric", "Fodder", "Tank")}}


def plain_bases(replay):
    """{weapon class: base id}: the base with the fewest implicit stats that has damage."""
    best = {}
    for (base,), w in replay._weapons.items():
        if w["damage_min"]:
            key = sum(len(replay._mods[r]["stats"]) for r in w["implicit_rows"]), base
            best[w["class_id"]] = min(best.get(w["class_id"], key), key)
    return {c: k[1] for c, k in sorted(best.items())}


def item(base):
    return ({"slot": "Weapon 1", "base_id": base, "mods": [], "quality": 0},) if base else ()


def build(skill, level, part=1, base=None, charges=None, pair=False):
    """The bare build a skill is scored with. pair: with the base in both hands."""
    items = item(base)
    if pair:
        items += tuple({**i, "slot": "Weapon 2"} for i in items)
    return cs.Build(CHARACTER, LEVEL, skill, level, items=items, part=part, rewards=None, hands=("Weapon 1", "Weapon 2") if pair else (),
                    charges=None if charges is None else ChargeMethod("census", charges))


def run(scorer, *args, **given):
    return scorer.score(build(*args, **given), ENEMY)


def power_skill(replay, skill):
    """Whether the default takes the skill with a count of Power Charges (`combat.charges`)."""
    try:
        return FRENZY not in replay.skill_tags(skill) and plan(replay._timed._charges, skill, ChargeMethod("census", 0)) is not None
    except ValueError:
        return False


def declared(row, part):
    """(charges, pair) a census row was scored with, for its open score."""
    return row.get("frenzy_charges", {}).get(str(part), row.get("power_charges")), bool(row.get("two_weapons"))


def reason_of(s):
    """"scored" or the reasons, as the scorer gives them."""
    return "scored" if s.status == "scored" else "; ".join(s.reasons)


def group_of(reason):
    """The reason without ids: the key the groups are counted by. Of two weapons the first one's reason counts."""
    reason = re.sub(r"^hand [^:]+: (hit: .*?); hand .*$", r"\1", reason)
    reason = re.sub(r"^hit: ", "", reason)
    reason = re.sub(r"^mod\[\d+\]: ", "weapon base: ", reason)
    reason = re.sub(r"((?:unmodeled hit modifier|unknown) stat) .*", r"\1", reason)
    reason = re.sub(r"^stat set \d+ (deals no (?:hit )?damage).*", r"the stat set \1", reason)
    reason = re.sub(r"^(skill is not settled): .*", r"\1", reason)
    return re.sub(r"(skill damage conversion refused).*", r"\1", reason)


def main_reason(parts):
    """"scored" when a stat set scores with a weapon, else the most common group of the primary set (ties: by name)."""
    if any("scored" in p for p in parts.values()):
        return "scored"
    count = Counter()
    for reason, classes in parts["1"].items():
        count[group_of(reason)] += len(classes) or 1
    return min(count, key=lambda g: (-count[g], g))


def grants(install, tools):
    """{effect id: (what grants it, "primary" or "additional")} of the gem effects."""
    _, _, _, raw = read_files(install, tools, (), (
        ("GrantedEffects", ("Id", "IsSupport")), ("GemEffects", ("GrantedEffect", "AdditionalGrantedEffects")), ("SkillGems", ("GemEffects",)),
        ("ModGrantedSkills", ("Skill",)), ("PassiveSkills", ("GrantedSkill", "Ascendancy"))))
    t = raw["tables"]
    by_gem = {r["Skill"]: "item" for r in t["ModGrantedSkills"]}
    for r in t["PassiveSkills"]:
        if r["GrantedSkill"] is not None and by_gem.get(r["GrantedSkill"]) != "ascendancy":
            by_gem[r["GrantedSkill"]] = "passive" if r["Ascendancy"] is None else "ascendancy"
    out = {}
    for role in ("primary", "additional"):
        for gem, row in enumerate(t["SkillGems"]):
            for v in row["GemEffects"] or ():
                variant = t["GemEffects"][v]
                for e in [variant["GrantedEffect"]] if role == "primary" else variant["AdditionalGrantedEffects"] or ():
                    if e is not None and not t["GrantedEffects"][e]["IsSupport"]:
                        out.setdefault(t["GrantedEffects"][e]["Id"], (by_gem.get(gem, "gem"), role))
    return out


def out_of_reach(install, tools, granted):
    """{effect id: why a player cannot get it} by the rule of `gem_reach_facts` (#373)."""
    facts = gem_reach_facts.read(install, tools, {e for e, (by, _) in granted.items() if by != "gem"}, dict.fromkeys(granted, GEM_LEVEL))
    return {e: f["out"] for e, f in facts.items() if f["out"]}


def owner_of(tags, stats, parts):
    family, _ = coverage_map.skill_family(tags, stats)
    if tags & RESOURCE_TYPES:
        return "engine/resources"
    if family in OWNERS:
        return OWNERS[family]
    if "Projectile" in tags and any(any(s in r for s in SET_REASONS) for p in parts.values() for r in p):
        return "engine/delivery2"
    return ""


def layers(scorer, snaps):
    """{effect id: opt-in entries of main that take the skill}. Only `Build.buffs` is run; the others are the skills of their snapshot."""
    out = defaultdict(list)

    def level(sets):  # the highest level every stat set of the skill has
        return max((lv for lv in range(1, GEM_LEVEL + 1) if all(not s["levels"] or str(lv) in s["levels"] for s in sets)), default=1)

    for eid, skill in sorted(snaps["buffs"]["skills"].items()):
        try:
            got = scorer.score(cs.Build(CHARACTER, LEVEL, "Melee1HMacePlayer", GEM_LEVEL, items=item(plain_bases(scorer.replay)["One Hand Mace"]),
                                        rewards=None, buffs=(buffs.BuffSkill(eid, level(skill["sets"])),), enemy_level=LEVEL), ENEMY)
        except (ValueError, KeyError) as exc:
            out[eid].append(f"Build.buffs: refused: {exc}")
            continue
        if got.status != "scored":
            out[eid].append("Build.buffs: refused: " + "; ".join(got.reasons))
            continue
        rep, aura = got.buffs, got.auras or {}
        rows = len(rep["rows"]) + len(rep["gain"]) + len(rep["enemy_resistance_points"])
        more = sum(len(v) for k, v in aura.items() if k in ("defence_rows", "recovery") and isinstance(v, (list, tuple)))
        unread = sorted({x["stat"] for x in rep["skills"][0]["statements"] if not x["read"] and "row" not in x})
        out[eid].append(f"Build.buffs: {rows + more} rows, not read: {', '.join(unread) or 'none'}")
    for eid in snaps["deployables"]["deployers"]:
        out[eid].append("score_deployed: in its snapshot, not run")
    for s in snaps["minions"]["skills"]:
        out[s["id"]].append("combat.minions: in its snapshot, not run")
    for eid in {r["effect_id"] for r in snaps["skill_dot"]["rows"]}:
        out[eid].append("score_ailments dot_skills: in its snapshot, not run")
    for eid, s in snaps["curse_warcry"]["skills"].items():
        if "AppliesCurse" in s["types"]:
            out[eid].append("score_curses: in its snapshot, not run")
        if s.get("empowers"):
            out[eid].append("score_warcry: in its snapshot, not run")
    out["EclipsePlayer"].append("score_eclipse: made for it, not run")
    return out


def census(install, tools):
    snaps = {"cost": skill_costs.capture2(install, tools), "timing": skill_timing.capture2(install, tools),
             "profile": action_profiles.capture2(install, tools), "damage": typed_v3.capture(install, tools, "v3", links2=True),
             "conversions": skill_conversions.capture(install, tools, links2=True), "buffs": skill_buffs.capture(install, tools),
             "auras": aura_effects.capture(install, tools), "charges": skill_charges.capture(install, tools),
             "open_skills": open_catalog.capture(install, tools)}
    pins = {**HASHES, **{k: content_hash(v) for k, v in snaps.items()}}
    scorer = cs.from_client(install, tools, pins, links2=True)
    replay, opened = scorer.replay, scorer.open_skills
    snaps.update(deployables=deployables.capture(install, tools), minions=minion_stats.capture(install, tools),
                 skill_dot=skill_dot.capture(install, tools), curse_warcry=curse_warcry.capture(install, tools))
    bases, granted = plain_bases(replay), grants(install, tools)
    levels = defaultdict(list)
    for eid, level in replay._levels:
        levels[eid].append(level)

    def switch(on):
        scorer.open_skills = replay.open_skills = opened if on else None

    unused = out_of_reach(install, tools, granted)
    skills = {}
    for eid, tags in sorted(replay._tags.items()):
        level = max([lv for lv in levels[eid] if lv <= GEM_LEVEL] or [min(levels[eid], default=1)])
        req = replay._reqs[(eid,)]
        usable = [c["class_id"] for c in req["allowed"] if c["class_id"] in bases]
        sets = 1 + ((replay._levels.get((eid, level)) or {}).get("additional_sets") or 0)
        row = {"level": level, "granted_by": granted[eid][0], "role": granted[eid][1], "requirement": req["requirement_id"]}
        if eid in unused:
            row["out"] = unused[eid]
        if power_skill(replay, eid):
            row["power_charges"] = 0
        if TWO_WEAPONS in tags:
            row["two_weapons"] = True
        need = opened.value(eid, "active_skill_requires_X_frenzy_charges", level) if FRENZY in tags else None
        for when in ("before", "after"):
            switch(when == "after")
            parts = {}
            for part in range(1, sets + 1):
                charges = None if need is None or when == "before" else max(need, LATER_SETS.get((eid, part), 0))
                if charges is not None:
                    row.setdefault("frenzy_charges", {})[str(part)] = charges
                got = defaultdict(list)
                for c in usable or [None]:
                    got[reason_of(run(scorer, eid, level, part, bases.get(c), charges if charges is not None else row.get("power_charges"),
                                      pair=TWO_WEAPONS in tags))].append(c)
                parts[str(part)] = {r: [c for c in cl if c] for r, cl in sorted(got.items())}
            row[when] = parts
        stats = {s for st in opened.skills.get(eid, ()) for s in st[1]}
        row["unread"] = {p: opened.gaps(eid, int(p))["unread"] for p, r in row["after"].items() if "scored" in r}
        own = opened.values.get(eid, {})
        if own:
            row["use"] = {s: [int(p) for p in sorted(own) if s in own[p]] for s in sorted({s for part in own.values() for s in part})}
        if opened.steps(eid):
            row["steps"] = list(opened.steps(eid))
        if opened.loads(eid):
            row["loads"] = opened.loads(eid)
        always = [str(n) for n, st in enumerate(opened.skills.get(eid, ()), 1) if "global_always_hit" in st[1]]
        if always:
            row["always_hit"] = always
        row["owner"] = "" if main_reason(row["after"]) == "scored" else owner_of(tags, stats, row["after"])
        if row["before"] == row["after"]:
            row["after"] = "as before"
        if not tags & {"Hit"}:
            row["needs"] = NAMED.get(eid) or next((why for types, why in NEEDS if tags & types), "not settled")
        skills[eid] = row
    switch(True)
    for eid, names in layers(scorer, snaps).items():
        if eid in skills:
            skills[eid]["layers"] = names
    weapons = {}
    for (base,), w in sorted(replay._weapons.items()):
        attack = ATTACKS.get(w["class_id"])
        row = {"class": w["class_id"], "attack": attack, "before": "no skill can use the class", "after": "no skill can use the class"}
        for when in ("before", "after") if attack else ():
            switch(when == "after")
            s = run(scorer, attack, skills[attack]["level"], base=base)
            row[when] = reason_of(s)
            if s.status == "scored":
                row["ranked_" + when] = s.ranked
        if row["after"] == "scored":
            row.update( unread={r[1]: r[2] for r in s.refused if r[0].startswith("base:")})
        elif w["class_id"] in BASE_OWNERS:
            row["owner"] = BASE_OWNERS[w["class_id"]]
        weapons[base] = row
    return {"schema": SCHEMA, "pins": pins, "skills": skills, "bases": weapons}


def after(row):
    return row["before"] if row["after"] == "as before" else row["after"]


def blocked_by(skills):
    """[[reason, skills it blocks before, skills it blocks after], ...] over all stat sets and weapons, most first. A skill counts for each of its reasons, and only
    while no stat set of it scores."""
    out = {}
    for n, get in enumerate((lambda r: r["before"], after)):
        for row in skills.values():
            parts = get(row)
            if any("scored" in p for p in parts.values()):
                continue
            for g in {group_of(r) for p in parts.values() for r in p}:
                out.setdefault(g, [0, 0])[n] += 1
    return [[g, *v] for g, v in sorted(out.items(), key=lambda x: (-x[1][0], x[0]))]


def summary(data):
    """Counts per group, before and after, with the owners and the weapon requirements of the refused skills. A skill no player can get
    ("out") is in no count."""
    skills, bases, out = {e: r for e, r in data["skills"].items() if "out" not in r}, data["bases"], {}
    for when, get in (("before", lambda r: r["before"]), ("after", after)):
        groups = defaultdict(list)
        for eid, row in skills.items():
            groups[main_reason(get(row))].append(eid)
        weapon = Counter(group_of(r[when]) for r in bases.values())
        out[when] = {"skills_scored": len(groups.pop("scored", ())), "bases_scored": weapon.pop("scored", 0),
                     "bases_ranked": sum(r.get("ranked_" + when, False) for r in bases.values()),
                     "stat_sets_scored": sum("scored" in p for r in skills.values() for p in get(r).values()),
                     "skills": {g: {"count": len(v), "owners": dict(sorted(Counter(skills[e]["owner"] or "open" for e in v).items())),
                                    **({"requirements": dict(Counter(str(skills[e]["requirement"]) for e in v).most_common())}
                                       if g == "missing weapon or unsupported requirement" else {})}
                                for g, v in sorted(groups.items(), key=lambda x: (-len(x[1]), x[0]))},
                     "bases": dict(sorted(weapon.items(), key=lambda x: (-x[1], x[0]))),
                     "bases_by_class": {c: [sum(r[when] == "scored" for r in bases.values() if r["class"] == c),
                                            sum(r["class"] == c for r in bases.values())] for c in sorted({r["class"] for r in bases.values()})}}
    out["total_skills"], out["total_bases"] = len(skills), len(bases)
    out["left_out"] = {"skills": len(data["skills"]) - len(skills), "scored": sorted(
        e for e, r in data["skills"].items() if "out" in r and any("scored" in p for p in after(r).values()))}
    out["refused_only_when_opened"] = [e for e, r in skills.items() if main_reason(r["before"]) == "scored" and main_reason(after(r)) != "scored"]
    out["newly_scored"] = [e for e, r in skills.items() if main_reason(r["before"]) != "scored" and main_reason(after(r)) == "scored"]
    out["bases_no_longer_ranked"] = [b for b, r in bases.items() if r.get("ranked_before") and not r.get("ranked_after")]
    hits = [(r, p) for r in data["skills"].values() for p in r.get("always_hit", ())]
    out["always_hit"] = {"parts": len(hits), "default": sum("scored" in r["before"].get(p, ()) for r, p in hits),
                         "open": sum("scored" in after(r).get(p, ()) for r, p in hits)}
    out["blocked_by"] = blocked_by(skills)
    out["needs"] = dict(Counter(r["needs"] for r in skills.values() if "needs" in r).most_common())
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    data = census(args.install.resolve(), args.tools.resolve())
    data = {**{k: data[k] for k in ("schema", "pins")}, "summary": summary(data), "skills": data["skills"], "bases": data["bases"]}
    print(json.dumps(data["summary"], indent=1))
    if args.json:
        lines = [f'"{k}": ' + json.dumps(data[k], indent=1) for k in ("schema", "pins", "summary")]
        lines += [f'"{k}": {{\n' + ",\n".join(f"{json.dumps(i)}: {json.dumps(r)}" for i, r in data[k].items()) + "\n}" for k in ("skills", "bases")]
        args.json.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
