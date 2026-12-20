"""Game-wide coverage map of the client-data engine (#317).

Every unit the game puts in front of a character is classified by the engine's own readers (and its most complete
opt-ins) as modeled, partial or missing, with a reason and a mechanic family:

  skills      every player active skill (a gem's effect that is not a support) and each stat of its stat sets
  supports    every support gem (catalog v4 verdict) and each of its stats
  mods        every stat slot of the rollable (prefix, suffix, corrupted) and unique-generation mods of item, flask and jewel
              domains
  passives    every stat of every node of the character passive tree and the ascendancies, keystones read by the
              keystone rules
  families    the mechanic families of all the stat units above, from the stat id grammar and the English description text

A unit is one entity-stat occurrence. The headline of a category is modeled units over all units of the category (partial
counts as not modeled). The overall number is modeled over all units of skills, supports, mods and passives pooled. The
balanced number is the mean of the four category numbers. The families number is the mean of the coverage of each family.
The backlog groups every unit that is not modeled by its mechanic family: one work package per family, ranked by the number
of distinct stat ids it would unlock.

The collector reads the client with the engine's capture functions (one install, one tools directory) and can store the
reduced result as JSON (`--cache`), which `analyse` reads without the client. Snapshots are pinned by the Steam build and the
content hash of each captured snapshot; `--baseline` compares them and the overall number with a recorded run.

Usage: python scripts/coverage_map.py --install <game> --tools <reader tools> [--cache DIR] [--json out.json]
           [--md out.md] [--baseline recorded.json [--tolerance 0.0]]
       python scripts/coverage_map.py --cache DIR --json out.json     (no client: reads the cached collection)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pob2-optimizer"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

SCHEMA = "coverage_map/1"
CATEGORIES = ("skills", "supports", "mods", "passives")
STATUSES = ("modeled", "partial", "missing")
MODERN_DOMAINS = {"item": 1}
ROLLABLE_GENERATIONS = {1: "prefix", 2: "suffix", 5: "corrupted"}
UNIQUE_GENERATION = 3
SKILL_ARTIFACT = "skill"

# ---------------------------------------------------------------------------------------------------------------------
# Mechanic families: (family, work package text, regex over the stat id and the English description). First match wins.
# The package text says what engine work would turn the family's stats into modeled units.
# ---------------------------------------------------------------------------------------------------------------------


def _rx(*alts):
    return re.compile("|".join(alts), re.I)


FAMILIES = (
    ("granted skills and slots", "skills, passives and slots granted by items and nodes: grant, socketed, skill slot, charm slot",
     _rx(r"grants?_skill", r"granted_skill", r"display_grants", r"granted_passive", r"socketed_gems", r"supported_by_level", r"skill_slots", r"charm_slots", r"ring_slot",
         r"(^|_)mod_granted", r"gain_.*_skill", r"local_vivisection")),
    ("light, visuals and other utility", "stats with no effect on a hit or on survival: light, display, art, sound",
     _rx(r"light_radius", r"art_variation", r"play_.*sounds?", r"quality_display_", r"(^|_)display$", r"(^|_)visual", r"visual_", r"(^|_)art(_|$)", r"display", r"dummy", r"(^|_)sound", r"(^|_)ui_", r"(^|_)hidden",
         r"(^|_)cosmetic", r"(^|_)camera", r"(^|_)minimap")),
    ("map, atlas and league content", "content outside a character's build: maps, atlas, heist, expedition, ritual, gold",
     _rx(r"(^|_)map_", r"atlas", r"heist", r"expedition", r"ritual", r"tribute", r"reliquary", r"sanctum", r"breach",
         r"delirium", r"incursion", r"necropolis", r"azmeri", r"(^|_)gold", r"quantity of items", r"rarity of items",
         r"pack size", r"waystone", r"tablet", r"relic", r"(^|_)rogue", r"monster_(?!.*per_)", r"(^|_)unique_boss",
         r"area_(is|has)_", r"in this area", r"in your maps", r"mercenar", r"lineage_support", r"(^|_)fish")),
    ("flasks and charms", "flask and charm charges, effect, duration and use rules",
     _rx(r"flask", r"charm", r"(^|_)tincture", r"(^|_)utility_flask")),
    ("item properties", "item level, requirements, sockets, quality, corruption, swap and equip rules",
     _rx(r"item_quality", r"quality", r"socket", r"requirement", r"corrupt", r"unmodifiable", r"(^|_)mirrored",
         r"weapon_swap", r"swap", r"local_.*(range|rarity)", r"(^|_)level_requirement", r"imbued", r"sealed",
         r"inherent_", r"local_implicit", r"item_found", r"(^|_)grants_", r"has_x_mods")),
    ("minions and companions", "minion, companion, spectre and ally entities with their own damage, life and skills",
     _rx(r"minion", r"companion", r"spectre", r"(^|_)ally(_|$)", r"allies", r"shade", r"(^|_)command", r"puppet",
         r"skeleton", r"zombie", r"raise_", r"summon", r"familiar", r"(^|_)wolf", r"(^|_)bear(_|$)", r"wyvern",
         r"ancestral", r"spirit_of", r"persistent_minion", r"(^|_)pets?(_|$)", r"decoy", r"mirage", r"clones?(_|$)")),
    ("totems, ballistae and banners", "totem, ballista and banner entities placed in the world",
     _rx(r"totem", r"ballista", r"banner", r"(^|_)brand(_|$)", r"hazard", r"offering", r"(^|_)orbs?(_|$)")),
    ("traps and mines", "trap and mine placement, arming and detonation",
     _rx(r"(^|_)traps?(_|$)", r"(^|_)mines?(_|$)", r"detonat", r"throw_trap", r"blast_radius", r"explosive")),
    ("triggers and meta skills", "trigger conditions, energy, meta gems and invocation",
     _rx(r"trigger", r"invocation", r"(^|_)energy(?!_shield)(_|$)", r"meta_gem", r"cast_on_", r"on_hit_cast", r"cast_when",
         r"supported_by_", r"(^|_)skill_disabled", r"skill_unusable", r"spell_cast_on", r"(^|_)multicast")),
    ("curses, marks and warcries", "curse, mark and warcry application, limits, effect and duration",
     _rx(r"curse", r"(^|_)mark(s|ed)?(_|$)", r"warcry", r"warcries", r"(^|_)hex", r"(^|_)exert", r"(^|_)battlecry",
         r"(^|_)rally", r"(^|_)ancestral_cry", r"(^|_)shout")),
    ("auras, buffs and reservation", "aura, herald, buff and persistent effects with reservation and magnitude",
     _rx(r"aura", r"herald", r"reserv", r"(^|_)buff", r"spirit", r"presence", r"(^|_)link(s|ed)?(_|$)", r"magnitude of your",
         r"(^|_)effect_of_(auras|buffs)", r"archon", r"(^|_)stance", r"granted_.*_buff", r"companion")),
    ("ignite and burning", "ignite chance, magnitude, duration and ignite-based mechanics",
     _rx(r"ignit", r"burn", r"flammab", r"scorch", r"(^|_)immolat", r"(^|_)incinerat")),
    ("shock, freeze, chill and electrocute", "shock, freeze, chill, electrocute and the elemental ailment thresholds",
     _rx(r"shock", r"freez", r"frozen", r"chill", r"electrocut", r"brittle", r"sap(ped)?(_|$)", r"frost", r"elemental_ailment",
         r"ailment", r"hinder", r"slow", r"(^|_)cold_snap", r"nova_chill")),
    ("bleeding and poison", "bleed and poison application, magnitude, duration and stacking",
     _rx(r"bleed", r"poison", r"(^|_)impale", r"corrupted_blood", r"(^|_)envenom", r"(^|_)wither", r"(^|_)decay", r"(^|_)toxic")),
    ("stun, pin and crowd control", "stun, heavy stun, daze, pin, knockback, blind and thresholds",
     _rx(r"stun", r"(^|_)pin", r"daze", r"knockback", r"blind", r"(^|_)taunt", r"(^|_)root", r"immobil", r"(^|_)petrif",
         r"(^|_)thresh", r"crowd", r"(^|_)intimidat", r"(^|_)maim", r"(^|_)hinder", r"(^|_)ground_slam", r"(^|_)fear")),
    ("damage over time", "skill damage over time, damage taken over time and dot multipliers",
     _rx(r"over_time", r"damage over time", r"degen", r"(^|_)dot(_|$)", r"per_minute", r"damage_to_deal_per", r"(^|_)damaging_ailment",
         r"(^|_)ground_effect", r"(^|_)caustic", r"(^|_)burning_ground", r"chaos_damage_taken_per", r"(^|_)sustained")),
    ("charges and resource economy", "power, frenzy, endurance and other charges, rage, infusion, remnants, combo, glory",
     _rx(r"(?<![a-z])charges?", r"(^|_)rage(_|$)", r"infus", r"remnant", r"(^|_)combo", r"glory", r"(^|_)stages?(_|$)", r"(^|_)stack",
         r"(^|_)fervour", r"(^|_)tempest", r"(^|_)ruin", r"(^|_)vaal", r"(^|_)soul", r"(^|_)essence_drain", r"(^|_)blood_",
         r"(^|_)cadence", r"(^|_)momentum", r"(^|_)parry", r"(^|_)perfect_timing", r"(^|_)coating", r"(^|_)frenzy")),
    ("leech, regeneration and recovery", "life, mana and energy shield leech, regeneration, recoup, recharge and gain on kill",
     _rx(r"leech", r"regenerat", r"recoup", r"recover", r"recharge", r"on_kill", r"on kill", r"per_enemy_killed", r"gained_on",
         r"life_gain", r"mana_gain", r"life_on_", r"mana_on_", r"energy_shield_on", r"(^|_)lifegain", r"(^|_)restore",
         r"(^|_)manaburn", r"energy_shield_delay", r"(^|_)rejuv", r"on_hit_gain", r"on_block")),
    ("block, parry and active defence", "block, parry, deflection, dodge roll, ward and similar active defences",
     _rx(r"block", r"parry", r"deflect", r"dodge", r"(^|_)ward", r"runic ward", r"evade", r"(^|_)suppress", r"(^|_)roll(_|$)",
         r"(^|_)guard", r"(^|_)shield_(skill|bash)", r"bulwark")),
    ("armour break and enemy debuffs", "armour break, exposure, wither, intimidate, enemy resistance and defence reduction",
     _rx(r"armour_break", r"armour break", r"broken armour", r"sundered", r"exposure", r"intimidat", r"unnerv", r"(^|_)crush",
         r"(^|_)vulnerab", r"(^|_)enemy_.*(resist|defen)", r"reduce_enemy", r"enemies_.*(resist|armour|evasion)",
         r"physical_damage_taken", r"(^|_)hex")),
    ("penetration and conversion", "resistance penetration, damage conversion and gain as extra",
     _rx(r"penetrat", r"convert", r"gain.*as", r"as_extra", r"(^|_)added_as", r"taken_as", r"damage_gain", r"ignore.*resist",
         r"(^|_)override", r"treat_.*resist")),
    ("damage taken, reflect and thorns", "damage taken shaping, reflect, thorns, retaliation and damage prevention",
     _rx(r"thorns", r"reflect", r"retaliat", r"(^|_)damage_taken", r"damage taken", r"damage_reduction", r"(^|_)prevent",
         r"(^|_)physical_damage_reduction", r"(^|_)immun", r"cannot_be_", r"cannot_", r"(^|_)unaffected", r"maximum_.*resist",
         r"(^|_)recoup")),
    ("projectiles, chain and fork", "projectile count, speed, pierce, chain, fork and return",
     _rx(r"projectile", r"pierc", r"(^|_)chain", r"(^|_)fork", r"(^|_)ricochet", r"(^|_)return", r"(^|_)volley", r"(^|_)arrow",
         r"(^|_)bolt", r"(^|_)ammo", r"(^|_)crossbow", r"(^|_)reload", r"(^|_)grenade", r"(^|_)barrage")),
    ("area, range and geometry", "area of effect, radius, range, cone, wall and target geometry",
     _rx(r"area", r"radius", r"(^|_)range", r"(^|_)cone", r"(^|_)wall", r"(^|_)nova", r"(^|_)distance", r"(^|_)length",
         r"(^|_)width", r"(^|_)splash", r"(^|_)proliferat", r"(^|_)shapeshift", r"(^|_)targets?(_|$)")),
    ("movement and travel", "movement speed, leaps, dashes, blinks and travel skills",
     _rx(r"movement", r"(^|_)travel", r"(^|_)leap", r"(^|_)dash", r"(^|_)blink", r"(^|_)jump", r"(^|_)slide", r"(^|_)teleport",
         r"(^|_)knockback", r"(^|_)mounted", r"(^|_)sprint")),
    ("skill timing: cooldown, duration, speed, cost", "cooldown, duration, cast and attack timing, mana cost, charges used",
     _rx(r"cooldown", r"duration", r"(^|_)cost", r"efficiency", r"attack_speed", r"cast_speed", r"(^|_)speed", r"(^|_)time",
         r"(^|_)delay", r"(^|_)interval", r"(^|_)rate", r"(^|_)recovery", r"(^|_)channel", r"(^|_)instant", r"mana_cost",
         r"life_cost", r"(^|_)expire", r"(^|_)lifetime")),
    ("critical strikes", "critical chance, multiplier, strike rules and crit-based effects",
     _rx(r"critical", r"(^|_)crit(_|$)", r"(^|_)crits?", r"(^|_)never_crit", r"(^|_)lucky", r"(^|_)unlucky", r"(^|_)luck")),
    ("accuracy, hit chance and weapon rules", "accuracy, hit chance, weapon class conditions, dual wield, stances",
     _rx(r"accuracy", r"hit_chance", r"(^|_)hit(_|$)", r"dual_wield", r"(^|_)unarmed", r"(^|_)weapon", r"(^|_)staff",
         r"(^|_)quarterstaff", r"(^|_)spear", r"(^|_)mace", r"(^|_)bow(_|$)", r"(^|_)sceptre", r"(^|_)wand", r"(^|_)focus",
         r"(^|_)shield", r"(^|_)two_hand", r"(^|_)one_hand", r"(^|_)hands?(_|$)")),
    ("attributes and requirements", "strength, dexterity, intelligence, attribute scaling and stat requirements",
     _rx(r"(^|_)(str|dex|int)(_|$)", r"attribute", r"strength", r"dexterity", r"intelligence")),
    ("life, mana and energy shield pools", "maximum life, mana, energy shield, spirit, armour and evasion values",
     _rx(r"life", r"(^|_)mana", r"energy_shield", r"energy shield", r"armour", r"evasion", r"resist", r"(^|_)ward")),
    ("skill gem levels and support slots", "gem levels, quality, support gem slots and skill modification",
     _rx(r"gem_level", r"skill_level", r"level_of", r"support_gem", r"gem_quality", r"supported_by", r"(^|_)skill_gem",
         r"(^|_)socketed", r"(^|_)all_skills", r"to level of")),
    ("damage scaling and elemental rules", "damage modifiers with a scope or condition the engine's hit model does not read",
     _rx(r"damage", r"(^|_)hit(s)?(_|$)", r"(^|_)elemental", r"(^|_)physical", r"(^|_)lightning", r"(^|_)fire", r"(^|_)cold",
         r"(^|_)chaos", r"(^|_)attack", r"(^|_)spell", r"(^|_)melee", r"(^|_)strike")),
    ("conditions and enemy states", "per-state and per-recent-action conditions (recently, while, per nearby enemy)",
     _rx(r"recently", r"(^|_)while", r"(^|_)nearby", r"(^|_)per_", r"(^|_)enemies", r"(^|_)when_", r"(^|_)if_", r"(^|_)on_hit",
         r"(^|_)against", r"(^|_)low_life", r"(^|_)full_life")),
    ("skill-specific parameters", "per-skill tuning values: angles, segments, stages, counts, limits and flags of one skill",
     _rx(r"angle", r"segment", r"(^|_)stages?(_|$)", r"(^|_)steps?(_|$)", r"number_of", r"maximum_number", r"(^|_)max_", r"(^|_)maximum_",
         r"overshoot", r"rotation", r"skill_slots", r"statset", r"audio", r"actor_scale", r"(^|_)show_", r"(^|_)used_by",
         r"(^|_)limit", r"(^|_)base_", r"(^|_)is_", r"(^|_)has_", r"hash", r"(^|_)unique_", r"(^|_)local_")),
)
OTHER = ("other", "stats whose id and description match no family rule: read the id and add a rule")
FAMILY_PACKAGE = {name: text for name, text, _ in FAMILIES}
FAMILY_PACKAGE[OTHER[0]] = OTHER[1]

# Skill type markers (ActiveSkillType ids). A skill's delivery or effect that the engine has no entity or rule for.
DELIVERY = (
    ("minions and companions", {"Minion", "CreatesMinion", "CommandsMinions", "CreatesUndeadMinion", "CreatesSkeletonMinion",
                                "CreatesShades", "Companion", "MinionsCanExplode", "AffectedByMinionDuration"}),
    ("totems, ballistae and banners", {"SummonsTotem", "TotemsAreBallistae", "UsedByTotem", "TotemCastsAlone", "Banner",
                                       "Hazard"}),
    ("traps and mines", {"ThrowsTrap", "Detonator", "DetonatesAfterTime"}),
    ("triggers and meta skills", {"Meta", "Triggered", "InbuiltTrigger", "Invocation", "SkillGrantedBySupport",
                                  "ReadiedSkill", "EmpowersOtherSkill"}),
)
EFFECTS = (
    ("curses, marks and warcries", {"AppliesCurse", "Mark", "Warcry"}),
    ("auras, buffs and reservation", {"Aura", "Buff", "HasReservation", "ReservesManually", "Persistent", "Guard", "Link",
                                      "AffectsPresence", "OngoingSkill", "Orb"}),
    ("movement and travel", {"Movement", "Travel", "Blink", "Jumping"}),
    ("damage over time", {"DamageOverTime", "DegenOnlySpellDamage"}),
)

# ---------------------------------------------------------------------------------------------------------------------
# Engine readers: the stat ids each engine consumer claims. Imported from the engine, never copied.
# ---------------------------------------------------------------------------------------------------------------------


def skill_claims():
    """{stat id: reader} the engine reads from a skill's own stat sets."""
    from pob2opt.catalog import damage_levels, skill_charges, skill_conversions, skill_geometry
    out = {s: "skill damage levels" for s in damage_levels._STAT}
    out.update({s: "skill conversions" for s in skill_conversions.STAT_MAP})
    out[skill_conversions.AREA_STAT] = "skill conversions (area flag)"
    out.update({s: "skill geometry" for s in skill_geometry.STATS_4 + skill_geometry.FLAGS})
    out.update({s: "skill charges" for s in skill_charges.STATS})
    return out


def gear_claims():
    from pob2opt.catalog import gear
    out = {s: "gear weapon local" for s in gear._LOCAL}
    out.update({s: "gear armour local" for s in gear._LOCAL_ARMOUR})
    return out


def family_of(stat, text=""):
    """(family, package text) of a stat id and its English description."""
    hay = stat + " | " + text
    for name, package, rx in FAMILIES:
        if rx.search(hay):
            return name, package
    return OTHER


def _english(entry):
    from pob2opt.catalog import stat_text
    if not entry or not entry.get("variants"):
        return ""
    shown = [v for v in entry["variants"] if "table_only" not in v["modes"]] or entry["variants"]
    return stat_text.clean(shown[0]["text"])


def classify_derived(stat, stats, texts, lex):
    """(status, reader, reason) of a stat the engine reads through the stat lexicon (mods and passive nodes)."""
    from pob2opt.catalog import client_stats
    result = client_stats.derive(stat, stats.get(stat), texts.get(stat), lex)
    if not result["templates"]:
        return "missing", "", result["reason"]
    rows = client_stats.rows(stat, 1, "coverage_map", result)
    free = [r for r in rows if "unapplied" not in r]
    if len(free) == len(rows):
        return "modeled", "stat lexicon" + (" (condition)" if result["requires"] else ""), ""
    why = sorted({r["unapplied"] for r in rows if "unapplied" in r})[0]
    return ("partial" if free else "missing"), "stat lexicon", why


def classify_skill_stat(stat, claims):
    reader = claims.get(stat)
    if reader:
        return "modeled", reader, ""
    from pob2opt.catalog import skill_conversions
    if re.search(skill_conversions._PATTERN, stat) and skill_conversions.refusal(stat):
        return "missing", "", "skill conversion: " + skill_conversions.refusal(stat)
    return "missing", "", "no engine reader for this skill stat"


def skill_family(types, stats):
    """(delivery or effect family or '', 'hit' | 'other') of a skill from its types and stat ids."""
    ts = set(types)
    for name, markers in DELIVERY:
        if ts & markers:
            return name, "delivery"
    spell_hit = any(s.startswith("spell_") and s.endswith("_damage") and "_base_" in s for s in stats)
    if "Hit" in ts or spell_hit:
        return "", "hit"
    for name, markers in EFFECTS:
        if ts & markers:
            return name, "effect"
    return "skill timing: cooldown, duration, speed, cost", "effect"


def analyse(data, lex_version=2):
    """The coverage of a collection (see `collect`): {"units": [...], "entities": {...}} before aggregation."""
    from pob2opt.catalog import client_stats
    lex = client_stats.lexicon(lex_version)
    stats, texts = data["stats"], {k: v["entry"] for k, v in data["stats"].items()}
    rows = {k: v["row"] for k, v in data["stats"].items()}
    words = {k: _english(v) for k, v in texts.items()}
    claims_skill, claims_gear = skill_claims(), gear_claims()
    keystone = data["keystones"]
    units, entities = [], []
    memo = {}

    def derived(stat):
        if stat not in memo:
            k = keystone.get(stat)
            if k:  # a keystone granted by a node, an item or a jewel arrives as a FLAG row read by the keystone rules
                memo[stat] = (({"modeled": "modeled", "partial": "partial"}.get(k["status"], "missing")),
                              "keystone rules" if k["status"] != "refused" else "", k["reason"])
            else:
                memo[stat] = classify_derived(stat, rows, texts, lex)
        return memo[stat]

    def unit(category, entity, group, stat, status, reader, reason, text=None):
        fam, _ = family_of(stat, words.get(stat, "") if text is None else text)
        units.append({"category": category, "entity": entity, "group": group, "stat": stat, "status": status,
                      "reader": reader, "reason": reason, "family": fam})

    # skills
    for s in data["skills"]:
        fam, kind = skill_family(s["types"], s["stats"])
        per = []
        for stat in s["stats"]:
            if kind == "hit":
                st, rd, why = classify_skill_stat(stat, claims_skill)
            else:
                st, rd, why = "missing", "", f"{fam}: the engine has no {'delivery' if kind == 'delivery' else 'effect'} model"
            per.append(st)
            u_text = words.get(stat, "")
            ufam = fam if kind != "hit" else family_of(stat, u_text)[0]
            units.append({"category": "skills", "entity": s["id"], "group": kind if kind != "hit" else "hit", "stat": stat,
                          "status": st, "reader": rd, "reason": why, "family": ufam})
        if kind == "hit":
            status = "modeled" if per and all(p == "modeled" for p in per) else (
                "partial" if "modeled" in per else "missing")
            reason = "" if status == "modeled" else next((u["reason"] for u in units[-len(per):] if u["status"] != "modeled"),
                                                         "no damage stat the engine reads")
            if not per:
                status, reason = "missing", "no stats"
        else:
            status, reason = "missing", f"{fam}: no engine model"
        entities.append({"category": "skills", "entity": s["id"], "name": s["name"], "status": status, "reason": reason,
                         "family": fam or "hit"})

    # supports
    for s in data["supports"]:
        per = []
        for stat, (kind, why) in s["stats"].items():
            ok = kind in ("modeled", "neutral", "ignored", "gate", "ramp")
            st = "modeled" if ok else "missing"
            per.append(st)
            units.append({"category": "supports", "entity": s["id"], "group": "support", "stat": stat, "status": st,
                          "reader": "support catalog v4" if ok else "", "reason": "" if ok else (why or kind),
                          "family": family_of(stat, words.get(stat, ""))[0]})
        if s["modeled"]:
            status, reason = "modeled", ""
        else:
            status = "partial" if "modeled" in per else "missing"
            reason = (s["reasons"] or ["no stat the engine reads"])[0]
        entities.append({"category": "supports", "entity": s["id"], "name": s["name"], "status": status, "reason": reason,
                         "family": ""})

    # mods
    for m in data["mods"]:
        group = f"{m['domain']} {m['kind']}"
        per = []
        for stat in m["stats"]:
            if stat in claims_gear:
                st, rd, why = "modeled", claims_gear[stat], ""
            else:
                st, rd, why = derived(stat)
            per.append(st)
            unit("mods", m["id"], group, stat, st, rd, why)
        if m["granted"]:
            per.append("missing")
            units.append({"category": "mods", "entity": m["id"], "group": group, "stat": "<grants a skill>", "status": "missing",
                          "reader": "", "reason": "mod grants a skill: gear refuses it", "family": "auras, buffs and reservation"})

    # passives
    for n in data["nodes"]:
        group = n["kind"]
        for stat in n["stats"]:
            if n["kind"] == "keystone" and stat in keystone:
                k = keystone[stat]
                st = {"modeled": "modeled", "partial": "partial"}.get(k["status"], "missing")
                units.append({"category": "passives", "entity": n["id"], "group": group, "stat": stat, "status": st,
                              "reader": "keystone rules" if st != "missing" else "", "reason": k["reason"],
                              "family": family_of(stat, k["reason"] + " " + words.get(stat, ""))[0]})
                continue
            st, rd, why = derived(stat)
            unit("passives", n["id"], group, stat, st, rd, why)
        if n["granted_skill"]:
            units.append({"category": "passives", "entity": n["id"], "group": group, "stat": "<grants a skill>",
                          "status": "missing", "reader": "", "reason": "node grants a skill",
                          "family": "auras, buffs and reservation"})
    return {"units": units, "entities": entities}


# ---------------------------------------------------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------------------------------------------------


def _share(n, d):
    return round(n / d, 6) if d else 0.0


def aggregate(result):
    """The headline numbers, the entity counts, the family table and the ranked backlog of an `analyse` result."""
    units, entities = result["units"], result["entities"]
    cat = {}
    for c in CATEGORIES:
        us = [u for u in units if u["category"] == c]
        count = Counter(u["status"] for u in us)
        groups = {}
        for g in sorted({u["group"] for u in us}):
            gs = [u for u in us if u["group"] == g]
            gc = Counter(u["status"] for u in gs)
            groups[g] = {"units": len(gs), "modeled": gc["modeled"], "partial": gc["partial"], "missing": gc["missing"],
                         "coverage": _share(gc["modeled"], len(gs))}
        ents = [e for e in entities if e["category"] == c]
        ec = Counter(e["status"] for e in ents)
        cat[c] = {"units": len(us), "modeled": count["modeled"], "partial": count["partial"], "missing": count["missing"],
                  "coverage": _share(count["modeled"], len(us)), "groups": groups,
                  "distinct_stats": len({u["stat"] for u in us})}
        if ents:
            cat[c]["entities"] = {"total": len(ents), "modeled": ec["modeled"], "partial": ec["partial"], "missing": ec["missing"],
                                  "coverage": _share(ec["modeled"], len(ents))}
    total = sum(c["units"] for c in cat.values())
    done = sum(c["modeled"] for c in cat.values())
    fams = defaultdict(lambda: Counter())
    stat_state = defaultdict(set)
    for u in units:
        fams[u["family"]][u["status"]] += 1
        fams[u["family"]]["units"] += 1
        stat_state[(u["family"], u["stat"])].add(u["status"])
    family_rows = {}
    for f, c in sorted(fams.items()):
        family_rows[f] = {"units": c["units"], "modeled": c["modeled"], "partial": c["partial"], "missing": c["missing"],
                          "coverage": _share(c["modeled"], c["units"])}
    family_mean = (sum(r["coverage"] for r in family_rows.values()) / len(family_rows)) if family_rows else 0.0
    overall = {"units": total, "modeled": done, "coverage": _share(done, total),
               "balanced": round(sum(c["coverage"] for c in cat.values()) / len(cat), 6),
               "families_mean": round(family_mean, 6)}
    return {"overall": overall, "categories": cat, "families": family_rows, "backlog": backlog(units)}


def backlog(units, minimum=1):
    """Work packages: one per mechanic family, ranked by the distinct stat ids it unlocks (stat ids with no modeled unit in the
    family's non-modeled units), then by units. Each package lists the reasons of its units, most common first."""
    by = defaultdict(list)
    for u in units:
        if u["status"] != "modeled":
            by[u["family"]].append(u)
    out = []
    for fam, us in by.items():
        stats = sorted({u["stat"] for u in us})
        reasons = Counter(re.sub(r"\d+", "N", u["reason"]) or "no reason" for u in us)
        per_cat = Counter(u["category"] for u in us)
        out.append({"package": fam, "work": FAMILY_PACKAGE.get(fam, ""), "unlocks_stats": len(stats), "unlocks_units": len(us),
                    "by_category": dict(per_cat), "top_reasons": [[r, n] for r, n in reasons.most_common(3)],
                    "examples": stats[:5]})
    out.sort(key=lambda p: (-p["unlocks_stats"], -p["unlocks_units"], p["package"]))
    for i, p in enumerate(out, 1):
        p["rank"] = i
    return [p for p in out if p["unlocks_units"] >= minimum]


# ---------------------------------------------------------------------------------------------------------------------
# Collection from the client
# ---------------------------------------------------------------------------------------------------------------------


def collect(install, tools):
    """Read the client with the engine's captures and reduce everything `analyse` needs. Returns a JSON-able dict."""
    from pob2opt.catalog import client_stats, gear, hit_supports as hs, keystones, passives
    from pob2opt.chayula.client import read_files, read_tables
    from pob2opt.domain.identity import content_hash
    import supports_ceiling as sc

    build, _, schema_digest, raw = read_tables(install, tools, typed3=True)
    T = raw["tables"]
    pins = {"steam_build": build, "schema_sha256": schema_digest, "snapshots": {}}
    stat_ids = [s["Id"] for s in T["Stats"]]
    snap = client_stats.capture(install, tools)
    pins["snapshots"]["client_stats"] = content_hash(snap)
    sup_snap = client_stats.capture_support(install, tools)
    pins["snapshots"]["support_text"] = content_hash(sup_snap)
    client = client_stats.load(snap)
    client_sup = client_stats.load_support(snap, sup_snap)

    # skills and supports
    effects = T["GrantedEffects"]
    gem_effects = {g["GrantedEffect"] for g in T["GemEffects"] if g["GrantedEffect"] is not None}
    skill_rows = sorted(k for k in gem_effects if not effects[k]["IsSupport"])
    types = [t["Id"] for t in T["ActiveSkillType"]]
    sets = T["GrantedEffectStatSets"]
    per_set = defaultdict(set)
    for r in T["GrantedEffectStatSetsPerLevel"]:
        per_set[r["StatSet"]] |= {stat_ids[i] for i in (r["FloatStats"] or []) + (r["AdditionalStats"] or [])}
    skills = []
    for k in skill_rows:
        e = effects[k]
        ids = set()
        for ref in [e["StatSet"]] + list(e["AdditionalStatSets"] or []):
            row = sets[ref]
            ids |= {stat_ids[i] for i in (row["ConstantStats"] or []) + (row["ImplicitStats"] or [])} | per_set[ref]
        active = T["ActiveSkills"][e["ActiveSkill"]]
        name = next((g["Id"] for g in T["GemEffects"] if g["GrantedEffect"] == k), e["Id"])
        skills.append({"id": e["Id"], "name": name, "types": sorted(types[t] for t in active["ActiveSkillTypes"]),
                       "stats": sorted(ids)})
    survey = hs.survey_v3(T, client_sup, "v4")
    supports = []
    for eid, v in sorted(survey.items()):
        stats, structural = sc.classify_support(eid, v, client_sup, "v4")
        supports.append({"id": eid, "name": eid, "modeled": bool(v["modeled"]), "reasons": list(v["reasons"]) + structural,
                         "stats": {s: [k, why] for s, (k, why) in stats.items()}})

    # mods
    _, _, _, files = read_files(install, tools, (), (
        ("Mods", ("Id", "Domain", "GenerationType", "GrantedEffectsPerLevel") + tuple(f"Stat{n}" for n in range(1, 9))),
        ("BaseItemTypes", ("Id", "ItemClass", "ModDomain")), ("ItemClasses", ("Id",))))
    ft = files["tables"]
    classes = [c["Id"] for c in ft["ItemClasses"]]
    class_domains = defaultdict(set)
    for b in ft["BaseItemTypes"]:
        class_domains[classes[b["ItemClass"]]].add(b["ModDomain"])
    domains = {"item": {gear.ITEM_DOMAIN}, "flask": set().union(*(class_domains[c] for c in ("LifeFlask", "ManaFlask", "UtilityFlask"))),
               "jewel": set(class_domains["Jewel"])}
    domain_name = {d: n for n, ds in domains.items() for d in ds}
    mods, excluded = [], Counter()
    for m in ft["Mods"]:
        gen = m["GenerationType"]
        if m["Domain"] not in domain_name:
            excluded[m["Domain"]] += 1
            continue
        kind = ROLLABLE_GENERATIONS.get(gen)
        if kind is None and gen == UNIQUE_GENERATION:
            kind = "unique"
        if kind is None:
            continue
        ids = [stat_ids[m[f"Stat{n}"]] for n in range(1, 9) if m[f"Stat{n}"] is not None]
        mods.append({"id": m["Id"], "domain": domain_name[m["Domain"]], "kind": kind, "stats": ids,
                     "granted": bool(m["GrantedEffectsPerLevel"])})

    # passives
    psnap = passives.capture(install, tools, tree=True)
    pdigest = content_hash(psnap)
    pins["snapshots"]["passives"] = pdigest
    pindex = passives.load(psnap, pdigest, lexicon=2)
    ksnap = keystones.capture(install, tools)
    kdigest = content_hash(ksnap)
    pins["snapshots"]["keystones"] = kdigest
    kindex = keystones.enable_mana(keystones.load(ksnap, kdigest))
    rows = {r["PassiveSkillGraphId"]: r for r in T["PassiveSkills"]}
    on_tree = pindex.tree.nodes
    nodes = []
    for g in sorted(on_tree):
        n, r = pindex[g], rows[g]
        kind = ("ascendancy " if g in pindex.tree.member else "") + (
            "keystone" if r["IsKeystone"] else "notable" if r["IsNotable"] else "socket" if r["IsJewelSocket"] else "small")
        nodes.append({"graph_id": g, "id": n["id"], "kind": kind, "stats": [s for s, _ in n["stats"]],
                      "granted_skill": r["GrantedSkill"] is not None})
    ks = {stat: {"status": r.status, "reason": r.reason} for stat, r in kindex.items()}

    wanted = {s for sk in skills for s in sk["stats"]} | {s for m in mods for s in m["stats"]} | {
        s for n in nodes for s in n["stats"]} | {s for sp in supports for s in sp["stats"]}
    text_stats = {s: {"row": client["stats"].get(s), "entry": client_sup["text"].get(s)} for s in wanted}
    return {"schema": SCHEMA, "pins": pins, "excluded_mod_domains": {str(k): v for k, v in sorted(excluded.items())},
            "stats": text_stats, "skills": skills, "supports": supports, "mods": mods, "nodes": nodes, "keystones": ks}


def pinned(data):
    return {"steam_build": data["pins"]["steam_build"], "snapshots": data["pins"]["snapshots"]}


def compare_pins(now, recorded):
    """Differences between the pins of this run and a recorded run, as strings (empty when equal)."""
    out = []
    if now["steam_build"] != recorded["steam_build"]:
        out.append(f"steam build {now['steam_build']} (recorded {recorded['steam_build']})")
    for name, h in sorted(recorded["snapshots"].items()):
        if now["snapshots"].get(name) != h:
            out.append(f"snapshot {name} hash differs")
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------------------------------------------------


def pct(x):
    return f"{100 * x:.2f}%"


def render(report, top=15):
    o, cat = report["overall"], report["categories"]
    lines = [f"overall coverage {pct(o['coverage'])} ({o['modeled']} of {o['units']} units), balanced {pct(o['balanced'])}, "
             f"families mean {pct(o['families_mean'])}"]
    for c in CATEGORIES:
        v = cat[c]
        e = v.get("entities")
        ent = f"; {e['modeled']}/{e['partial']}/{e['missing']} entities modeled/partial/missing of {e['total']}" if e else ""
        lines.append(f"  {c}: {pct(v['coverage'])} ({v['modeled']}/{v['partial']}/{v['missing']} of {v['units']} units){ent}")
    lines.append(f"top {top} work packages by stats unlocked")
    for p in report["backlog"][:top]:
        lines.append(f"  {p['rank']:>2}. {p['package']}: {p['unlocks_stats']} stats, {p['unlocks_units']} units")
    return "\n".join(lines)


def markdown(report, pins, top=40):
    o, cat = report["overall"], report["categories"]
    out = ["# Coverage map", "", f"Steam build {pins['steam_build']}. Snapshots:"]
    out += [f"- `{k}` `{v}`" for k, v in sorted(pins["snapshots"].items())]
    out += ["", "## Headline", "", "| Category | Coverage | Modeled | Partial | Missing | Units |", "|---|---|---|---|---|---|"]
    out.append(f"| overall (pooled) | {pct(o['coverage'])} | {o['modeled']} | | | {o['units']} |")
    for c in CATEGORIES:
        v = cat[c]
        out.append(f"| {c} | {pct(v['coverage'])} | {v['modeled']} | {v['partial']} | {v['missing']} | {v['units']} |")
    out.append(f"| balanced (mean of the four) | {pct(o['balanced'])} | | | | |")
    out.append(f"| mechanic families (mean) | {pct(o['families_mean'])} | | | | |")
    out += ["", "## Entities", "", "| Category | Modeled | Partial | Missing | Total |", "|---|---|---|---|---|"]
    for c in ("skills", "supports"):
        e = cat[c]["entities"]
        out.append(f"| {c} | {e['modeled']} | {e['partial']} | {e['missing']} | {e['total']} |")
    out += ["", "## Groups", "", "| Category | Group | Coverage | Units |", "|---|---|---|---|"]
    for c in CATEGORIES:
        for g, v in cat[c]["groups"].items():
            out.append(f"| {c} | {g} | {pct(v['coverage'])} | {v['units']} |")
    out += ["", "## Mechanic families", "", "| Family | Coverage | Modeled | Units |", "|---|---|---|---|"]
    for f, v in sorted(report["families"].items(), key=lambda kv: -kv[1]["units"]):
        out.append(f"| {f} | {pct(v['coverage'])} | {v['modeled']} | {v['units']} |")
    out += ["", f"## Backlog (top {top} work packages by distinct stats unlocked)", "",
            "| Rank | Work package | Stats | Units | Skills / supports / mods / passives | Most common reason |",
            "|---|---|---|---|---|---|"]
    for p in report["backlog"][:top]:
        bc = p["by_category"]
        split = " / ".join(str(bc.get(c, 0)) for c in CATEGORIES)
        why = p["top_reasons"][0][0] if p["top_reasons"] else ""
        out.append(f"| {p['rank']} | {p['package']} | {p['unlocks_stats']} | {p['unlocks_units']} | {split} | {why} |")
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path)
    ap.add_argument("--tools", type=Path)
    ap.add_argument("--cache", type=Path, help="directory holding collection.json: read when present, else written")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--md", type=Path)
    ap.add_argument("--baseline", type=Path, help="a recorded --json output: the pins must match and the overall number must not fall")
    ap.add_argument("--tolerance", type=float, default=0.0, help="allowed fall of the overall number (fraction)")
    ap.add_argument("--top", type=int, default=15)
    args = ap.parse_args(argv)
    cache = args.cache / "collection.json" if args.cache else None
    if cache and cache.is_file():
        data = json.loads(cache.read_text(encoding="utf-8"))
    else:
        if not (args.install and args.tools):
            ap.error("--install and --tools are required when there is no cached collection")
        data = collect(args.install.resolve(), args.tools.resolve())
        if cache:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(data), encoding="utf-8", newline="\n")
    report = aggregate(analyse(data))
    report = {"schema": SCHEMA, "pins": pinned(data), "excluded_mod_domains": data["excluded_mod_domains"], **report}
    print(render(report, args.top))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    if args.md:
        args.md.write_text(markdown(report, report["pins"]), encoding="utf-8", newline="\n")
    if args.baseline:
        recorded = json.loads(args.baseline.read_text(encoding="utf-8"))
        problems = compare_pins(report["pins"], recorded["pins"])
        if report["overall"]["coverage"] < recorded["overall"]["coverage"] - args.tolerance:
            problems.append(f"overall coverage fell: {pct(report['overall']['coverage'])} < {pct(recorded['overall']['coverage'])}")
        for p in problems:
            print("FAIL: " + p, file=sys.stderr)
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
