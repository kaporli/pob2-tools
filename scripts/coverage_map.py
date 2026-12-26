"""Game-wide coverage map of the client-data engine (#317).

Every unit the game puts in front of a character is classified by the engine's own readers (and its most complete
opt-ins) with a status, a reason and a mechanic family. Only `modeled` counts toward coverage. The other statuses are
partial (scored only in an opt-in model, or a mix), conditional (needs a condition nothing evaluates), neutral, ignored and
gate (support stats the catalog sets apart), missing, and non_scoring and server_side (stat_status.py, #377). The second
headline, discovered, is modeled, non_scoring and server_side units over all units.

  skills      every non-support effect of a gem row (gems, and skills granted by items, passives and ascendancies) and each
              stat of its stat sets
  supports    every support gem (catalog v4 verdict) and each of its stats
  mods        every stat slot of rollable (prefix, suffix, corrupted), unique and base implicit mods of the item, flask, jewel,
              crafted, reforged and conqueror domains, and of every rune and soul core
  passives    every stat of every node of the character passive tree and the ascendancies, keystones read by the keystone rules
  families    the mechanic families of all the stat units above, from the stat id grammar and the English description text

A unit is one entity-stat occurrence. The headline of a category is modeled units over all units of the category. The overall
number is modeled over all units of the four categories pooled. The balanced number is the mean of the four category
numbers. The families number is the mean of the coverage of each family. The backlog groups every unit that is not modeled by
its mechanic family, ranked by the number of distinct stat ids it would unlock.

The collector reads the client with the engine's capture functions and can store the reduced result as JSON (`--cache`), which
`analyse` reads without the client. Snapshots are pinned by the Steam build, the schema digest and the content hash of each
captured snapshot. `--baseline` reads the pins from the live client when --install is given (the cache is then only checked
against it), fails when a pin differs or any category falls, and rejects a malformed record. `--check-record` is the offline
check: it needs no client and verifies that a recorded report is well formed and adds up.

Usage: python scripts/coverage_map.py --install <game> --tools <reader tools> [--cache DIR] [--json out.json]
           [--md out.md] [--baseline recorded.json [--tolerance 0.0]]
       python scripts/coverage_map.py --cache DIR --json out.json     (no client: reads the cached collection)
       python scripts/coverage_map.py --check-record recorded.json    (no client, no cache)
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

import standard_units  # noqa: E402
import stat_status  # noqa: E402

SCHEMA = "coverage_map/1"
CATEGORIES = ("skills", "supports", "mods", "passives")
STATUSES = ("modeled", "modeled_declared", "partial", "conditional", "neutral", "ignored", "gate", "missing") + stat_status.STATUSES
ROLLABLE_GENERATIONS = {1: "prefix", 2: "suffix", 5: "corrupted"}
UNIQUE_GENERATION = 3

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
     _rx(r"item_quality", r"quality", r"socket", r"requirement", r"corrupt(?!ed[ _]blood|ing)", r"unmodifiable", r"(^|_)mirrored",
         r"weapon_swap", r"swap", r"local_.*(range|rarity)", r"(^|_)level_requirement", r"imbued", r"sealed",
         r"inherent_", r"local_implicit", r"item_found", r"(^|(?<!armour)_)grants_", r"has_x_mods")),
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
     _rx(r"leech", r"regenerat", r"recoup", r"(?<!cooldown )(?<!cooldown_)recover", r"recharge", r"on_kill", r"on kill", r"per_enemy_killed", r"gained_on",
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
                                  "EmpowersOtherSkill"}),
)
WARCRY_FAMILY = "curses, marks and warcries"
# `ReadiedSkill` is not a delivery: a Readied skill is used by hand like any other and only has stronger effects from Ready Stance
# (ActiveSkills ready_stance). Its hit is scored as a hit; the "while Readied" stats stay unread.
# A skill with one of these types is a standing effect (herald, aura, persistent buff, curse, mark, warcry) even when it
# also carries `Hit` for the damage its effect deals: the engine models the hit of a cast skill, not a standing effect.
STANDING = (
    ("curses, marks and warcries", {"AppliesCurse", "Mark", "Warcry"}),
    ("projectiles, chain and fork", {"ReservesManually"}),  # crossbow ammunition: loaded, fired by the crossbow's shot (#391, #353)
    ("auras, buffs and reservation", {"Herald", "Aura", "HasReservation", "Persistent", "OngoingSkill"}),
)
EFFECTS = (
    ("auras, buffs and reservation", {"Buff", "Guard", "Link", "AffectsPresence", "Orb"}),
    ("movement and travel", {"Movement", "Travel", "Blink", "Jumping"}),
    ("damage over time", {"DamageOverTime", "DegenOnlySpellDamage"}),
)

# Row names the stat lexicon produces that a scoring path reads, with the module that reads them. A row whose name is not here
# is not counted as modeled even when `client_stats` has a consumer for it. tests/unit/test_coverage_map.py checks that each
# module exists and mentions the name (or its stem for the resistance names, which the module composes).
SCORED = {
    **{n: "combat/modifiers.py (hit model)" for n in (
        "Damage", "PhysicalDamage", "FireDamage", "ColdDamage", "LightningDamage", "ChaosDamage", "ElementalDamage",
        "Accuracy", "CritChance", "CritMultiplier", "Speed")},
    **{n: "combat/modifiers.py, combat/defences.py (attributes feed accuracy and pools)" for n in ("Str", "Dex", "Int")},
    **{n: "combat/defences.py (survival)" for n in (
        "Life", "EnergyShield", "Armour", "Evasion", "ArmourAndEvasion", "ElementalResist", "ElementalResistMax",
        "FireResist", "ColdResist", "LightningResist", "ChaosResist",
        "FireResistMax", "ColdResistMax", "LightningResistMax", "ChaosResistMax")},
    # #402: flat added damage. The lexicon marks these rows `no consumer`, the hit reads them (scripts/check_flat_added_score.py)
    **{t + end: "combat/modifiers.py (hit model)" for t in ("Physical", "Fire", "Cold", "Lightning", "Chaos") for end in ("Min", "Max")},
}
TRIGGER_READER = "energy trigger model (opt-in, score_trigger)"
OPT_IN = {"Mana": "combat/mana_model.py (opt-in mana model; the default scorer does not pay mana)"}
UNSCORED = {"Spirit": "the Spirit pool is computed by combat/defences.py; only the opt-in spirit model (combat/spirit.py) reads it"}
RECENTLY_S = 4  # the uptime model's "recently" window (ClientStrings, see docs/specs/condition-uptime.md)

SUPPORT_BUCKETS = ("neutral", "ignored", "gate")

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


MOVING_SKILLS = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "OPEN-SKILLS" / "moving.json"  # scripts/check_moving_skills.py
OPEN_SKILLS = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "OPEN-SKILLS" / "census.json"  # scripts/refused_skills.py
HIT_KIND = OPEN_SKILLS.parents[1] / "HIT-KIND" / "proof.json"  # the stats that tell a projectile, a melee hit and an arrow, by skill (#361)
FUSED_SKILLS = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "FUSED-SKILLS" / "moving.json"  # scripts/check_fused_skills.py
SKILL_KINDS = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "action-rules" / "real-score.json"
MINION_SNAPSHOT = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "MINIONS" / "snapshot.json"
MINION_FAMILY = "minions and companions"


def minion_claims():
    """({skill stat: reader}, {parent mod stat: reader}) the opt-in minion model (`combat.minions`) applies. The skill stats come from
    the committed minion snapshot (the limit stat of each minion type, the conversions of each minion skill)."""
    from pob2opt.catalog import minion_stats
    from pob2opt.combat import minions
    from pob2opt.domain.identity import content_hash
    snap = json.loads(MINION_SNAPSHOT.read_text(encoding="utf-8"))
    data = minion_stats.load(snap, content_hash(snap))
    return minions.skill_claims(data), minions.claims(data)


def minion_reach():
    """The status of a minion stat by the minion kinds it reaches (`combat.minion_reach`), from the committed minion snapshots."""
    from pob2opt.catalog import minion_model, minion_monsters, minion_skills, minion_stats
    from pob2opt.combat.minion_reach import Reach
    from pob2opt.domain.identity import content_hash
    snap = json.loads(MINION_SNAPSHOT.read_text(encoding="utf-8"))
    links = json.loads((MINION_SNAPSHOT.parent / "links.json").read_text(encoding="utf-8"))
    model = json.loads((MINION_SNAPSHOT.parents[1] / "MINION-SCORE/snapshot.json").read_text(encoding="utf-8"))
    monsters = json.loads((MINION_SNAPSHOT.parents[1] / "MINION-MONSTERS/snapshot.json").read_text(encoding="utf-8"))
    left_out = json.loads((MINION_SNAPSHOT.parents[1] / "GEM-LEVELS/reach.json").read_text(encoding="utf-8"))["left_out"]
    skills = json.loads((MINION_SNAPSHOT.parents[1] / "MINION-SKILLS/snapshot.json").read_text(encoding="utf-8"))
    survey = json.loads((MINION_SNAPSHOT.parents[1] / "MINION-SKILLS/survey.json").read_text(encoding="utf-8"))
    return Reach(minion_stats.load(snap, content_hash(snap)), [s["id"] for s in links["skills"] if s["summon"]],
                 minion_model.load(model, content_hash(model)), minion_monsters.load(monsters, content_hash(monsters)), left_out,
                 minion_skills.load(skills, content_hash(skills)), survey)


def minion_score_claims():
    """({mod stat: (status, reader, reason)}, {support stat: ...}, {skill stat: ...}) of the opt-in minion score (`combat.minion_mods`)."""
    from pob2opt.combat import minion_mods
    return tuple({k: (st, minion_mods.READER if st != "missing" else "", why) for k, (st, why) in c.items()} for c in minion_mods.claims())


def offering_claims():
    """{effect id: {skill stat: (status, reader, reason)}} of the offerings in the opt-in minion score (`combat.offerings`, #351)."""
    from pob2opt.combat import offerings
    return offerings.skill_claims()


def wrath_claims():
    """{effect id: {skill stat: reader}} the opt-in Dreamer's Wrath score (`evaluation.dreamers_wrath_score`) reads: only stats a
    ClientScorer path consumes. The display stats (the Decay indicator), the proliferation and the radius stay unread."""
    from pob2opt.combat import dreamers_wrath
    return dreamers_wrath.CLAIMS


def resource_claims():
    """(modeled, partial, skill, unreached) of the opt-in resources score (`combat.resources`, `ClientScorer.score_resources`, #375).
    modeled: {mod, passive or support stat id: reader}; partial: {stat id: (reader, reason)}; skill: {effect id: {skill stat: (status,
    reader, reason)}}; unreached: supports the score has no place for. A stat that reaches a number only through a declared rate, or for one kind of skill, is partial."""
    from pob2opt.combat import resources
    return resources.claims(), resources.partial_claims(), resources.skill_claims(), resources.UNREACHED_SUPPORTS


SOCKETED = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "DEPLOYABLES" / "socketed.json"  # scripts/deployables_socketed_survey.py


def deployed_claims(info, skills=(), steam_build=None):
    """What the opt-in deployables model reads (`combat.deployables.claims`, docs/specs/deployables.md). `info` is the collection's
    `deployables` (None: no claims); the kind of each deployer comes from the types and stats of its row in `skills`, and the
    counts of the socketed skills from the recorded survey of the same client build."""
    from pob2opt.catalog.deployables import kind_of
    from pob2opt.combat import deployables
    rows = {s["id"]: kind_of(s["types"], s["stats"]) for s in skills}
    survey = json.loads(SOCKETED.read_text(encoding="utf-8"))
    inside = {d: t["kinds"] for d, t in survey["totems"].items() if t["kinds"]} if survey["steam_build"] == steam_build else None
    return deployables.claims(info and {**info, "inside": inside, "kinds": {d: rows[d] for d in info["deployers"]}})


def banner_claims():
    """What the opt-in banner model reads (`combat.banners.claims`, `score_banner`, docs/specs/deployables.md)."""
    from pob2opt.combat import banners
    return banners.claims()


def gear_claims():
    from pob2opt.catalog import gear
    out = {s: "gear weapon local" for s in gear._LOCAL}
    out.update({s: "gear armour local" for s in gear._LOCAL_ARMOUR})
    return out


def trigger_claims():
    """{stat id: reader} of the mod and passive stats the opt-in energy trigger model (`combat.triggers`, `score_trigger`, #329)
    consumes from the build: the Energy modifiers and the triggered spells' stats the hit model applies under the trigger wordings."""
    from pob2opt.combat import triggers
    return triggers.claims()


def flask_claims():
    """(modeled, modeled global, partial, partial global): the stats the opt-in flask model reads and `ClientScorer(flasks=)` consumes
    (#332), each {stat id: reader} (partial: {stat id: (reader, reason)}). The model reads a flask's own stats only from the flask, and
    the global ones from items, passives and jewels."""
    from pob2opt.combat import flasks
    return flasks.claims(True), flasks.claims(False), flasks.partial_claims(True), flasks.partial_claims(False)


def open_skill_claims(skills=()):
    """{effect id: {stat: (status, reader, reason)}} of the skills' own stats the opt-in of #391 reads for the time, the base damage and the needs of a use, from the
    recorded census. skills: the collection's."""
    from pob2opt.combat import hit_kind, open_skills, repeats, weapon_needs
    out = open_skills.claims(json.loads(OPEN_SKILLS.read_text(encoding="utf-8"))["skills"])
    brought = weapon_needs.claims({s["id"]: s["stats"] for s in skills})  # attacks that bring their own weapon stats
    kinds = hit_kind.claims(json.loads(HIT_KIND.read_text(encoding="utf-8"))["proof"])
    for skill, rows in (*repeats.claims().items(), *brought.items(), *kinds.items()):  # channels and repeating skills; projectile, melee, arrows (#361)
        out[skill] = {**out.get(skill, {}), **rows}
    return out


def fused_claims(skills):
    """(the recorded row of each skill on a fuse that scores, {effect id: why the hit refuses it}, {mod stat id: claim}, {support stat id: claim}) of
    `combat.blasts` (#333)."""
    from pob2opt.combat import blasts
    records = json.loads(FUSED_SKILLS.read_text(encoding="utf-8"))["skills"]
    census = json.loads(OPEN_SKILLS.read_text(encoding="utf-8"))["skills"]
    refused = {i: blasts.refusal(row) for i, row in census.items() if not blasts.scored(row)}
    mods, supports = blasts.claims(records, [(s["id"], s["types"], s["stats"]) for s in skills if "out" not in census.get(s["id"], ())])
    return records, refused, mods, supports


def skill_kind_counts(skills=()):
    """{kind of skill: (skills the community score takes, skills)} recorded on the live client by `check_action_rules.py`. skills: the
    collection's, which add "Attack": the player attacks, and those the record lists as scored under any kind."""
    from pob2opt.combat import skill_kinds
    evidence = json.loads(SKILL_KINDS.read_text(encoding="utf-8"))
    out = skill_kinds.counts(evidence)
    left = {i for why in ("unused", "ammunition", "no_damage") for i in evidence["left_out"][why]}  # they deal no damage to leech
    attacks = [s["id"] for s in skills if s["id"].endswith("Player") and "Attack" in s["types"] and s["id"] not in left]
    if attacks:
        taken = {i for k in evidence["kinds"].values() for i in (*k["scored"], *k.get("open", ()))}
        out["Attack"] = (sum(i in taken for i in attacks), len(attacks))
    return out


def stun_claims():
    """(modeled, declared, partial): the mod and passive stats `ClientScorer.score_stun` consumes (#345), {stat id: reader} and, for the states
    and choices of the player a scenario declares and for the stats that name a kind of skill, {stat id: (reader, reason)}."""
    from pob2opt.combat import crowd_control, stun
    crowd = crowd_control.claims(skill_kind_counts())
    if set(stun.partial_claims()) - set(crowd):
        raise ValueError("a stat the first stun model reads in part has no claim")
    of = {status: {s: (reader, why) for s, (st, reader, why) in crowd.items() if st == status} for status in ("modeled", "modeled_declared", "partial")}
    modeled = {**{s: r for s, r in stun.claims().items() if s not in crowd_control.KIND}, **{s: r for s, (r, _) in of["modeled"].items()}}
    return modeled, of["modeled_declared"], of["partial"]


def elemental_claims():
    """({stat id: reader}, {stat id: (reader, reason)}, {skill stat id: reader}, {stat id: (reader, reason)} for the stats whose condition the
    scenario declares: `modeled_declared`) of the opt-in elemental ailment model
    (`combat.elemental`, `combat.elemental_taken`, `ClientScorer.score_elemental`, #344)."""
    from pob2opt.combat import elemental
    return elemental.claims(), elemental.partial_claims(), elemental.skill_claims(), elemental.declared_claims()


ANY_ATTRIBUTE = "display_passive_attribute_text"  # "+5 to any Attribute": the attribute is the player's declared choice


def ailment_claims():
    """{stat id: reader} of the stats that add a damage type to an ailment, read by the opt-in ailment score (`score_ailments`).
    The other stats of `catalog.ailments.VOCAB` are left to #315."""
    from pob2opt.catalog import ailments
    return {s: "ailment model (opt-in, score_ailments)" for s, (role, _, _) in ailments.VOCAB.items() if role == "can"}


def timing_claims():
    """({modeled mod stat id: reader}, {partial mod stat id: (reader, reason)}, {skill stat id: (reader, reason)}, {declared mod stat id: (reader,
    reason)}) of the opt-in timing score (`combat.action_timing`, `combat.skill_timing_mods`, `ClientScorer.score_timing`, #353). Cooldown recovery
    and added cooldown uses change the rate and the dps: modeled (a skill stat without a reason too). The skill effect duration and the cost stats fill report fields (the cost also feeds the opt-in mana sustain check) and change
    no score number: partial. The stats that need a skill type the scorer cannot score or a state nothing evaluates are not claimed."""
    from pob2opt.combat import action_timing, paid_pools, skill_timing_mods as tm
    reader = "timing model (opt-in, score_timing)"
    why = "reported by the timing score, no score number uses it"
    more, more_skill = action_timing.claims(skill_kind_counts())  # the client's functions (#353)
    modeled = {s: reader for s, k in tm.VOCAB.items() if k in tm.SCORED_KINDS and more.get(s, ("modeled",))[0] == "modeled"}
    partial = {s: (reader, why) for s, k in tm.VOCAB.items() if k in tm.REPORTED_KINDS}
    partial.update(paid_pools.claims())
    modeled.update({s: rd for s, (status, rd, _) in more.items() if status == "modeled" and s not in modeled})
    partial = {**{s: (rd, r) for s, (status, rd, r) in more.items() if status == "partial" and s not in modeled}, **partial}
    declared = {s: (rd, r) for s, (status, rd, r) in more.items() if status == "modeled_declared"}
    return modeled, partial, {**more_skill, **{s: (reader, why) for s in tm.DURATION_STATS}}, declared


NO_DAMAGE_SET = re.compile(r"hit: stat set \d+ deals no (hit )?damage")


def scored_skills():
    """(the effect ids of the skills the hit model scores in every part, those of them that need the open skills snapshot, those no player can get), from the committed census of refused skills
    (#391); (None, (), ()) without one. A part counts as scored by default or with the open skills snapshot, with at least one kind of weapon. A stat
    set the client marks as dealing no damage is no part to score."""
    if not OPEN_SKILLS.is_file():
        return None, frozenset(), frozenset()
    skills = json.loads(OPEN_SKILLS.read_text(encoding="utf-8"))["skills"]
    out, second = set(), set()
    for i, s in skills.items():
        a, b = s["before"], s["after"] if isinstance(s["after"], dict) else s["before"]
        hits = [p for p in a if not all(NO_DAMAGE_SET.match(r) for r in b[p])]
        if hits and all("scored" in a[p] or "scored" in b[p] for p in hits):
            out.add(i)
            if not all("scored" in a[p] for p in hits):
                second.add(i)
    return out, frozenset(second), frozenset(i for i, s in skills.items() if "out" in s)


def movement_claims(skills=()):
    """({mod stat id: (status, reader, reason)}, {skill stat id: (reader, reason)}, {support stat id: (reader, reason)}, {stat id of a
    travel skill, which may deal no damage: (reader, reason)}, {effect id of a leap: {stat id: (reader, reason)}}, {effect id: {stat id: (status, reader,
    reason)}} of a skill's own stats that change its route) of the opt-in movement score (`combat.movement`, `score_movement`, #370). skills:
    the skills of the collection."""
    from pob2opt.combat import movement
    scored, opened, unused = scored_skills()
    moving = movement.moving_skills([(s["id"], s["stats"]) for s in skills if s["id"] not in unused], scored, opened)
    recorded = json.loads(MOVING_SKILLS.read_text(encoding="utf-8"))["moves"]
    census = json.loads(OPEN_SKILLS.read_text(encoding="utf-8"))["skills"]
    default = {i for i, s in census.items() if any("scored" in p for p in s["before"].values())}  # `check_moving_skills.py` tries this first
    return (movement.claims(moving), movement.skill_claims(), movement.support_claims(), movement.travel_claims(), movement.leap_claims(),
            movement.own_claims(recorded, frozenset(recorded) - default))


def spirit_claims():
    """{stat id: reader} the opt-in Spirit and reservation model (`combat.spirit`, `ClientScorer(spirit=)`, #351) consumes: the Spirit pool,
    reservation, efficiency and the reservation stats of skills. The terms the model names unread (`combat.spirit.pool`) are not claimed."""
    from pob2opt.catalog import spirit_reservation
    return spirit_reservation.claims()


def aura_mod_claims():
    """({stat id: reader}, {stat id: (reader, reason)}) of the mod and passive stats the opt-in aura effects (`combat.aura_effects`,
    ClientScorer auras=, #351) consume: the magnitude of aura rows and the effect of buffs on you (modeled); the Presence radius
    (partial: some readers of the Presence do not follow it)."""
    from pob2opt.combat import aura_effects
    return aura_effects.claims(), aura_effects.partial_claims()


def held_buff_claims():
    """({effect id: {skill stat: (status, reader, reason)}}, {stat: reader}, {stat: (reader, reason)}, {support id: {stat: (reader, reason)}})
    of the opt-in held buffs (`combat.held_buffs`, `ClientScorer.score_held_buffs`, #351)."""
    from pob2opt.combat import held_buffs
    return held_buffs.skill_claims(), held_buffs.claims(), held_buffs.partial_claims(), held_buffs.support_claims()


def archon_claims(data):
    """({stat: (reader, reason)} modeled_declared, {stat: (reader, reason)} partial) of the stats of every Archon kind, from the gain stats
    the mods, passives, skills and supports of the collection hold."""
    from pob2opt.combat import held_buffs
    return held_buffs.declared_claims({s for group in ("mods", "nodes", "skills", "supports") for e in data[group] for s in e["stats"]})


def aura_skill_claims(routes):
    """{effect id: {skill stat: (status, reader, reason)}} of the buff skills: a statement read into a row with a scoring path (the hit, or
    the defences through the opt-in aura effects) or granting Total Energy Shield is modeled; a granted recovery stat is partial (it needs
    the leech model too). `routes` is the collection's "auras"."""
    from pob2opt.combat import aura_effects
    out = {}
    for eff, stats in (routes or {}).items():
        got = {}
        for stat, route in stats.items():
            if route == "granted:recovery":
                got[stat] = ("partial", f"{aura_effects.READER}: {route}", aura_effects.RECOVERY_PARTIAL)
            elif route.startswith("granted:"):
                got[stat] = ("modeled", f"{aura_effects.READER}: {route}", "")
            elif route in SCORED:
                got[stat] = ("modeled", f"{aura_effects.READER}: buff row {route} ({SCORED[route]})", "")
        if got:
            out[eff] = got
    return out


def aura_collect(install, tools):
    """The buff skills' statement routes (`combat.aura_effects.skill_routes`) from the live client."""
    from pob2opt.catalog import aura_effects as aura_catalog, leech, skill_buffs
    from pob2opt.combat import aura_effects
    return aura_effects.skill_routes(skill_buffs.capture(install, tools), aura_catalog.capture(install, tools), tuple(leech.VOCAB))


def jewel_claims(data, status):
    """{(mod id, stat): (status, reader, reason)} of the opt-in unique jewel model (`combat.unique_jewels`). status: a stat on a passive."""
    from pob2opt.combat import unique_jewels
    if not data.get("jewels"):
        return {}
    return unique_jewels.claims(data["jewels"], data["mods"], {s for n in data["nodes"] for s in n["stats"]}, status)


def support_effect_claims(refusals, supports, kinds=None, skills=()):
    """(reader, {effect id: {stat: (status, reason)}}) of the supports' stats the opt-in support effects (`combat.support_effects`,
    `ClientScorer.score_supported`, #379) consume. `refusals` is the collection's "support_effects": {effect id: why the plan refuses a build
    with the support, or ""}; a refused support claims nothing. kinds: `skill_kinds.counts` of the stats that name a kind of skill. The
    skills that score only with the open skills snapshot are counted apart: they are named in the reason and never make a stat modeled."""
    from pob2opt.combat import support_effects
    refusals = refusals or {}
    if kinds and skills:
        evidence = json.loads(SKILL_KINDS.read_text(encoding="utf-8"))
        recorded, left = evidence["kinds"], {*evidence["left_out"]["unused"], *evidence["left_out"]["ammunition"]}
        scored, opened = ({k for v in recorded.values() for k in v.get(by, ())} for by in ("scored", "open"))
        skills = [s for s in skills if s["id"] not in left]
        kinds = {**{k: (*v[:2], len(recorded.get(k, {}).get("open", ()))) for k, v in kinds.items()},
                 **support_effects.supported_kinds({s["id"]: s["types"] for s in skills if s["id"].endswith("Player")}, scored, opened)}
    got = {s["id"]: {x: support_effects.claim(s["id"], x, refusals[s["id"]], s["stats"], kinds) for x in s["stats"]} for s in supports if s["id"] in refusals}
    return support_effects.READER, {k: {x: c for x, c in v.items() if c} for k, v in got.items()}


def support_collect(install, tools):
    """{effect id: why the support effects plan refuses a build with the support, or ""} from the live client."""
    from pob2opt.catalog import support_effects as support_catalog
    from pob2opt.combat import support_effects
    return support_effects.refusals(support_catalog.capture(install, tools))


def itemprop_claims(stats):
    """{stat id: (status, reader, reason)} the opt-in item properties (`catalog.item_properties`, #352) consume. `stats` is the
    collection's {stat: {"row", "entry"}}. A stat is modeled when a scorer path reads it (rows applied by a consumer, a local weapon
    stat, the requirement check, the quality limit, the effect of socketed items); the others carry the reason."""
    from pob2opt.catalog import item_properties
    return item_properties.claims({s: {"row": v["row"], "entry": v["entry"]} for s, v in stats.items()})


# Stat ids the item properties regex matches through their text (socketed skills, corrupted blood, body armour, corrupting cry) that belong to
# other packages: they fall through to the next family.
NOT_ITEM_PROPERTIES = re.compile(r"^(generic_ongoing_trigger|body_armour_grants|stone_skin_grants|warcry_triggers_corrupting)|corrupted_blood", re.I)


# Units the Shock and Freeze words match only through the word "ailment": (rule on the id or text, family that owns them). Damaging Ailments
# are Ignite, Bleeding and Poison, and "non-Ailment Damage over Time" is that of skills (#315). An Aftershock, a shockwave and a Frost Wall
# are areas and objects (#361).
SHOCK_FAMILY = "shock, freeze, chill and electrocute"
NOT_SHOCK = ((re.compile(r"aftershock|shockwave|frost_wall", re.I), "area, range and geometry"),
             (re.compile(r"^withered_", re.I), "bleeding and poison"),
             (re.compile(r"(?<!non[-_ ])damaging[ _]ailment|damage[ _]over[ _]time", re.I), "damage over time"))


def leech_claims(skills=()):
    """{stat id: reader} the opt-in leech, regeneration and recovery model (`combat.leech`, `ClientScorer(leech=)`, #354) consumes from
    the nodes and worn items: (modeled, partial) as {stat id: reader} and {stat id: (reader, reason)}. A stat of attacks or
    spells is partial while the score refuses some of them (skills: the collection's), and so is one that needs a declared input. Skill and support stats of the same ids and the Vaal Pact keystone are not claimed."""
    from pob2opt.combat import leech
    kinds = skill_kind_counts(skills) if skills else None
    return leech.claims(kinds), leech.partial_claims(kinds)


def defence3_claims(skills=()):
    """{stat id: (status, reader, reason)} of the mod and passive stats two opt-in scores read (#316): `score_mana` (the Mana pool, recovery and cost
    set the use rate) and `score_hit_taken` (damage taken by state and kind of hit, Thorns). modeled_declared: needs a declared condition.
    skills: the collection's."""
    from pob2opt.combat import hit_taken, resource_pace, thorns
    evidence = json.loads(SKILL_KINDS.read_text(encoding="utf-8"))
    scored, opened = (set().union(*(k[by] for k in evidence["kinds"].values())) for by in ("scored", "open"))
    left = {i for why in ("unused", "ammunition", "no_cost") for i in evidence["left_out"][why]}
    pace = resource_pace.claims({s["id"]: s["types"] for s in skills if s["id"].endswith("Player")}, scored, opened, left)
    return {**pace, **hit_taken.claims(), **thorns.claims()}


def ascendancy_claims():
    """{stat id: (status, reader, reason)} of the opt-in ascendancy and keystone rules (`combat.ascendancy`, `ClientScorer.ascendancy`, #381).
    They only raise a stat no other model reads as a number: see `analyse`."""
    from pob2opt.combat import ascendancy
    return {**{s: ("partial", *v) for s, v in ascendancy.partial_claims().items()},
            **{s: ("modeled", r, "") for s, r in ascendancy.claims().items()},
            **{s: ("modeled_declared", *v) for s, v in ascendancy.declared_claims().items()}}


def block_claims():
    """({stat: (status, reader, reason)}, partial skill stats): the stats `ClientScorer.score_block` and `score_on_block` read (#372, opt-in):
    block, deflection, evasion caps, Runic Ward, Parry, dodge rolls, and what blocks set off. A claim replaces only a lower status."""
    from pob2opt.combat import block, on_block
    return {**block.claims(), **on_block.claims()}, block.skill_claims()


def sustain_claims(skills=()):
    """({stat id: (status, reader, reason)} of the rest of the build, the same of a flask's or charm's own lines): the opt-in recovery model
    (`combat.sustain`, #332, #354) and the counts a build's gear and gems fix (`combat.equipment_counts`, #352)."""
    from pob2opt.combat import equipment_counts, sustain
    return {**sustain.claims(kinds=skill_kind_counts(skills) if skills else None), **equipment_counts.claims()}, sustain.claims(own=True)


def conversion_claims():
    """{stat: (status, reader, reason)} of the opt-in conversion and penetration model and of damage taken as another type (#376)."""
    from pob2opt.catalog import damage_conversion
    return damage_conversion.claims(evaluated_condition, declared_condition, needs_mana_model)


def charge_claims():
    """The charge and Rage stats the opt-in uptime score consumes (`combat.charge_economy`, `ClientScorer.score_uptime`, #363):
    (modeled, partial) as {stat id: reader} and {stat id: (reader, reason)}. Skill stats of the same ids are not claimed (the uptime
    score reads nodes, worn mods, soul cores and the supports' stat sets)."""
    from pob2opt.combat import charge_economy
    return charge_economy.claims(), charge_economy.partial_claims()


def rage_wording(wording):
    """True when the uptime model reads the wording as a Rage count or the Rage maximum (#363)."""
    from pob2opt.combat import uptime
    return uptime.classify_rage(wording) is not None


SURVIVAL = "combat/defences.py (survival)"
RESOURCE_SUPPORT = "read only as a support declared in the scenario: the hit model refuses a build with it"
DECLARED_SUPPORT = "read only as a declared support (Scenario.supports): the hit model reads none of the support's stats"


def delivery_claims():
    """(modeled, partial, skill, support): the stats the opt-in delivery model (`combat.delivery`, `ClientScorer.score_delivery`, #361)
    consumes. modeled: {stat id: reader}; partial, skill and support: {stat id: (reader, reason)}. A stat read only in a case (a skill
    kind, the Projectile type, a skill that can chain, an area or a contact use, a support that can support the skill) is partial."""
    from pob2opt.combat import action_timing, crowd_control, delivery, projectile_flight
    flight = projectile_flight.skill_claims()
    kinds = skill_kind_counts()
    control, timing = crowd_control.skill_claims(kinds), action_timing.claims(kinds)[1]
    skill = {**control, **flight, **{x: (delivery.READER, delivery.SKILL_ONLY) for x in delivery.SKILL_STATS}}
    support = {**control, **timing, **flight, **{x: (delivery.READER, delivery.SUPPORT_ONLY) for x in delivery.SUPPORT_STATS}}
    return delivery.claims(), {**projectile_flight.partial_claims(), **delivery.partial_claims()}, skill, support


RANK = {"partial": 1, "modeled_declared": 2, "modeled": 3}  # a claim of `ascendancy_claims` replaces only a lower status


def gem_claims():
    """({stat id: (status, reader, reason)}, {support: {stat id: ...}}, {grant source: ...}) of the opt-in gem level model
    (`combat.gem_levels`, `ClientScorer.score_gems`, #373), from its recorded client run (`evaluation.gem_claims`)."""
    from pob2opt.evaluation import gem_claims as gc
    rec = gc.load()
    return gc.stat_claims(rec), gc.support_claims(rec), gc.grant_claims(rec)


def client_rule_claims():
    """{stat id: (status, reader, reason)} of the rules read from the client's functions (`combat.client_rules`, #388) and of the Rage
    stats that need a declared input (`combat.rage.DECLARED`)."""
    from pob2opt.combat import client_hits, client_rules, rage
    return {**client_rules.claims(), **client_hits.claims(), **{s: ("modeled_declared", rage.READER + "; " + why, "") for s, why in rage.DECLARED.items()}}


def curse_warcry_claims(skills):
    """(modeled, partial, support modeled, support partial, by scenario input) stat claims of the opt-in curse, mark and warcry models (`combat.curses`, `combat.marks`,
    `combat.self_curses`, `combat.warcries`; `ClientScorer.score_curses`, `score_mark`, `score_cursed`, `score_warcry`, #368). A stat is modeled when the model
    applies it to everything its own text names; one read for only a part of it, or only when declared, is partial with the reason; one that acts on curses the
    enemy keeps on the player is modeled, with that scenario input as the reason. skills: the skills of the collection, for the stats that act on every mark or warcry."""
    from pob2opt.combat import curses, marks, self_curses, warcries
    (cm, cp), (km, kp), (wm, wp) = curses.support_claims(), marks.support_claims(), warcries.support_claims()
    (every_mark, some_marks), (every_cry, some_cries) = marks.claims(skills), warcries.claims(skills)
    return ({**curses.claims(), **every_mark, **self_curses.claims(), **every_cry},
            {**curses.partial_claims(), **some_marks, **self_curses.partial_claims(), **some_cries}, {**cm, **km, **wm},
            {**cp, **kp, **self_curses.support_claims()[1], **wp}, self_curses.scenario_claims())


def curse_warcry_skill_claims(types, stats):
    """(modeled, partial) claims of one curse, mark or warcry skill's own stats (#368)."""
    from pob2opt.combat import curses, marks, warcries
    (cm, cp), (km, kp), (wm, wp) = (m.skill_claims(types, stats) for m in (curses, marks, warcries))
    cm, cp = {**cm, **km}, {**cp, **kp}
    return {**cm, **wm}, {**cp, **wp}


# Stat ids the words of "penetration and conversion" match by accident (`gain ... as` also matches "again", "increased" and "phasing"; `override`
# is any override): the family that owns them instead, whatever their status. First match wins; the comment names the owner issue. Units moved: #376.
CONVERSION = "penetration and conversion"
REFILED = tuple((re.compile(rx), family) for rx, family in (
    (r"cost_(base_)?life_(instead|equal)|_cost_%_of_mana_cost$", "skill timing: cooldown, duration, speed, cost"),  # #353
    (r"turn_duration|animation_duration|queue_time|base_attack_time|_delay_ms_|seal_gain|_duration_per_timerot",
     "skill timing: cooldown, duration, speed, cost"),  # #353, seals #379
    (r"^support_blazing_crits_base_duration_ms$", "skill timing: cooldown, duration, speed, cost"),  # #379
    (r"_taken_as_random_element$|thorns_damage$|_to_attacker_while_channelling$", "damage taken, reflect and thorns"),  # #316
    (r"^(maximum_life|mana|evasion_rating)_%_to_(convert|gain)|^converts?_.*(armour|energy_shield)|energy_shield_cannot_be_converted|"
     r"energy_shield_override|^armour_|^gain_armour|life_to_gain_as_es|^override_maximum_damage_resistance",
     "life, mana and energy shield pools"),  # #316
    (r"^(total_)?projectile_|^number_of_projectiles|^barrage_", "projectiles, chain and fork"),  # #361
    (r"area_of_effect", "area, range and geometry"),  # #361
    (r"accuracy_falloff$", "accuracy, hit chance and weapon rules"),  # #381
    (r"crit_chance|critical_(strike|damage)_(?!.*(penetrat|resist))", "critical strikes"),  # #402
    (r"^(damage_against_|damage_[+]%_against_|gain_spell_damage_|witchhunter_)|^attack_is_(not_)?melee_", "damage scaling and elemental rules"),  # #402
    (r"darkness_consumed_as_rage|owl_feather|grant_x_(volatility|rage)$", "charges and resource economy"),  # #363, #375
    (r"^gain_phasing|^gain_arcane_surge|stealth|grant_you_onslaught", "conditions and enemy states"),  # #343
    (r"^exploit_debuff_", "armour break and enemy debuffs"),  # #378
    (r"^experience_gain|animation_name", "light, visuals and other utility"),  # no combat number (#377)
    (r"random_movement_velocity", "movement and travel"),  # #370
    (r"weapon_set$", "item properties"),  # #352
))


# Stat ids the display words of the light family match (`display`, `dummy`, `visual`, `light_radius`) that state a combat rule in their text or feed one
# in the executable: the family that owns them, whatever their status. First match wins. What stays has no combat number or no known rule (#377).
LIGHT_FAMILY = "light, visuals and other utility"
NOT_LIGHT = tuple((re.compile(rx), family) for rx, family in (
    (r"^display_passive_attribute_text$|travellers_wisdom", "attributes and requirements"),
    (r"^dummy_display_dart_traps$", "traps and mines"),
    (r"^local_display_(aura_(?!allies_have_increased_item_rarity)|nearby_|socketed_(non_)?curse_)|^disable_blessing_skills", "auras, buffs and reservation"),
    (r"^local_display_socketed_spells_|^lightning_burst_display$", "projectiles, chain and fork"),
    (r"number_of_totems_in_formation$", "totems, ballistae and banners"),
    (r"^local_display_socketed_warcry_", "curses, marks and warcries"),
    (r"^(local_)?display_(trigger|cast_|abberaths)|^local_display_(attack_with|fire_burst|manifest|molten_burst|raise_spider|"
     r"summon_raging|use_level)", "triggers and meta skills"),
    (r"^local_display_gain_power_charge|charge_generator_buff_display$", "charges and resource economy"),
    (r"summon_harbinger|petrification_statue$|illusory_warp_level$|jewel_slot$|character_start_point$|oracle_only_passives_display$|"
     r"^dummy_display_weaponmaster_", "granted skills and slots"),
    (r"^local_weapon_implicit_hidden_%", "penetration and conversion"),
    (r"^local_weapon_implicit_hidden_added|facebreaker", "damage scaling and elemental rules"),
    (r"^local_hidden_no_energy_shield$", "life, mana and energy shield pools"),
    (r"cooldown|^display_attack_time_|^cyclone_blood_wave_scale", "skill timing: cooldown, duration, speed, cost"),
    (r"^display_charge_speed_is_move_speed$", "movement and travel"),
    (r"^dodge_roll_", "block, parry and active defence"),
    (r"dual_wielding$|^display_thrown_weapon_", "accuracy, hit chance and weapon rules"),
    (r"^display_causes_shockwave|^light_radius_.*_apply_to_area", "area, range and geometry"),
    (r"^display_fake_attack_hit_ignite$|light_radius_.*_ignite", "ignite and burning"),
    (r"^display_fake_attack_hit_(gas_)?poison$", "bleeding and poison"),
    (r"^display_skill_deals_thorns|elemental_damage_taken|^base_physical_damage_reduction_rating_no_display$", "damage taken, reflect and thorns"),
    (r"number_of_blade_pillars", "skill-specific parameters"),
))


def family_of(stat, text=""):
    """(family, package text) of a stat id and its English description."""
    hay = stat + " | " + text
    for name, _, rx in FAMILIES:
        if name == "item properties" and NOT_ITEM_PROPERTIES.search(stat):
            continue
        if rx.search(hay):
            if name == SHOCK_FAMILY:
                name = next((owner for moved, owner in NOT_SHOCK if moved.search(hay)), name)
            elif name == CONVERSION:
                name = next((owner for moved, owner in REFILED if moved.search(stat)), name)
            elif name == LIGHT_FAMILY:
                name = next((owner for moved, owner in NOT_LIGHT if moved.search(stat)), name)
            return name, FAMILY_PACKAGE[name]
    return OTHER


def _english(entry):
    from pob2opt.catalog import stat_text
    if not entry or not entry.get("variants"):
        return ""
    shown = [v for v in entry["variants"] if "table_only" not in v["modes"]] or entry["variants"]
    return stat_text.clean(shown[0]["text"])


def declared_condition(wording):
    """True when the condition depends on scenario inputs only (space, movement, enemy kind, declared player events): modeled, but by a
    declared input, not by a source in the build. Such a row is `modeled_declared` and does not count in the coverage number."""
    from pob2opt.combat import conditions, uptime
    if uptime.classify_rage(wording) is not None:  # #363: the Rage count comes from the build's Rage sources (combat.rage)
        return False
    return conditions.scenario_only(uptime.classify(wording, RECENTLY_S))


def needs_mana_model(wording):
    """True when the uptime model derives the condition only from the opt-in mana model (it has no source without `mana=True`)."""
    return opt_in_model(wording) == "mana"


OPT_IN_MODELS = {"mana": "the opt-in mana model (ClientScorer(mana=True))", "flasks": "the opt-in flask model (ClientScorer(flasks=), Build.flasks)"}


def opt_in_model(wording):
    """The opt-in model ("mana", "flasks") the uptime model derives the condition from, else "" (#357: the flask model joins the mana model)."""
    from pob2opt.combat import condition_states, uptime
    info = uptime.classify(wording, RECENTLY_S)
    return condition_states.opt_in_model(info) if info is not None and info[0] == "derived" else ""


def evaluated_condition(wording):
    """True when the uptime model (`combat.uptime.classify`, opt-in `score_uptime`) evaluates the condition from the build.
    Enemy states (frozen, withered, exposure and so on) are inputs the caller declares, so they are not evaluated."""
    from pob2opt.combat import uptime
    return uptime.classify_rage(wording) is not None or uptime.classify(wording, RECENTLY_S) is not None


def classify_derived(stat, stats, texts, lex):
    """(status, reader, reason) of a stat the engine reads through the stat lexicon (mods and passive nodes).

    modeled: every row has a consumer, the row name is traced to a scoring path (SCORED) and each condition of the row is
    evaluated by the uptime model. conditional: a scored row that needs a condition nothing evaluates. partial: a row that is
    only scored in an opt-in model, or a mix of the other statuses. missing: no template, no consumer, or no scoring path."""
    from pob2opt.catalog import client_stats
    from pob2opt.combat import modifiers
    result = client_stats.derive(stat, stats.get(stat), texts.get(stat), lex)
    if not result["templates"]:
        return "missing", "", result["reason"]
    verdicts = []
    for r in client_stats.rows(stat, 1, "coverage_map", result):
        name = r["name"]
        if "unapplied" in r and not modifiers._flat_consumed(r, frozenset()):
            verdicts.append(("missing", "", r["unapplied"]))
        elif name in UNSCORED:
            verdicts.append(("missing", "", f"no scoring path for {name}: {UNSCORED[name]}"))
        elif name in OPT_IN:
            verdicts.append(("partial", OPT_IN[name], f"{name} is scored only in an opt-in model"))
        elif name not in SCORED:
            verdicts.append(("missing", "", f"{name} has a consumer but no traced scoring path"))
        else:
            open_ = [w for w in r.get("requires", ()) if not evaluated_condition(w)]
            if open_:
                verdicts.append(("conditional", SCORED[name], "needs a condition nothing evaluates: " + "; ".join(open_)))
            elif any(opt_in_model(w) for w in r.get("requires", ())):
                need = [w for w in r["requires"] if opt_in_model(w)]
                verdicts.append(("partial", SCORED[name] + " (conditions by the uptime model, opt-in)",
                                 "a condition is derived only with " + " and ".join(sorted({OPT_IN_MODELS[opt_in_model(w)] for w in need}))
                                 + ": " + "; ".join(need)))
            else:
                cond = " (conditions by the uptime model, opt-in)" if r.get("requires") else ""
                rage_words = [w for w in r.get("requires", ()) if rage_wording(w)]
                if rage_words and SCORED[name] == SURVIVAL:
                    # #363: the uptime score weights the dps over the Rage count; the survival keeps the declared count
                    verdicts.append(("partial", SCORED[name], "a Rage condition weights only the dps: " + "; ".join(rage_words)))
                elif any(declared_condition(w) for w in r.get("requires", ())):
                    verdicts.append(("modeled_declared", SCORED[name] + cond + "; scenario input declared", ""))
                else:
                    verdicts.append(("modeled", SCORED[name] + cond, ""))
    kinds = {v[0] for v in verdicts}
    if kinds <= {"modeled", "modeled_declared"}:
        return next((v for v in verdicts if v[0] == "modeled_declared"), verdicts[0])
    if len(kinds) == 1:
        return verdicts[0]
    first = next(v for v in verdicts if v[0] not in ("modeled", "modeled_declared"))
    return "partial", next((v[1] for v in verdicts if v[1]), ""), first[2]


def debuff_claims(kept):
    """({stat id: (status, reader, reason)} of mods and passives, {(skill, stat): ...}, {(support, stat): ...}) of the opt-in enemy debuffs
    (`combat.debuffs`, `ClientScorer.score_debuffs`, #378). `kept` is the collection's "debuffs"."""
    from pob2opt.combat import debuffs
    own = {s: ("modeled", r, "") for s, r in {**debuffs.claims(), **debuffs.round3_claims()}.items()}
    own.update({s: ("modeled_declared", r + "; scenario input declared", "") for s, r in debuffs.declared_claims().items()})
    own.update({s: ("partial", *v) for s, v in debuffs.partial_claims().items()})
    return own, debuffs.skill_claims(kept), debuffs.support_claims(kept)


def debuff_collect(install, tools):
    """The skill and support stats of the enemy debuffs (`catalog.debuffs`) from the live client."""
    from pob2opt.catalog import debuffs as catalog
    from pob2opt.combat import debuffs
    return debuffs.held(catalog.capture(install, tools))


def classify_skill_stat(stat, claims):
    reader = claims.get(stat)
    if reader:
        return "modeled", reader, ""
    from pob2opt.catalog import skill_conversions
    if re.search(skill_conversions._PATTERN, stat) and skill_conversions.refusal(stat):
        return "missing", "", "skill conversion: " + skill_conversions.refusal(stat)
    return "missing", "", "no engine reader for this skill stat"


def skill_family(types, stats):
    """(family, kind) of a skill from its types and stat ids. kind: 'delivery' or 'effect' (no engine model) or 'hit'."""
    ts = set(types)
    if "Warcry" in ts and "Meta" not in ts:
        return WARCRY_FAMILY, "effect"  # a warcry empowers other skills (EmpowersOtherSkill) but is used by hand: not a trigger (#368)
    for name, markers in DELIVERY:
        if ts & markers:
            return name, "delivery"
    for name, markers in STANDING:
        if ts & markers:
            return name, "effect"
    spell_hit = any(s.startswith("spell_") and s.endswith("_damage") and "_base_" in s for s in stats)
    if "Hit" in ts or spell_hit:
        return "", "hit"
    for name, markers in EFFECTS:
        if ts & markers:
            return name, "effect"
    return "skill timing: cooldown, duration, speed, cost", "effect"


# Conditional wordings that name another entity or a skill kind, not a state with an uptime (#343): the unit belongs to the family
# of that entity. A unit whose open wordings are all of one kind takes that family; any other conditional unit stays a condition.
SCOPE_FAMILIES = (
    ("minions and companions", _rx(r"minion", r"companion", r"allies", r"(^|\W)ally(\W|$)", r"shades?(\W|$)", r"golem", r"spectre", r"zombie",
                                  r"(^|\W)stags?(\W|$)", r"beast", r"sentinel", r"nearby allies")),
    ("totems, ballistae and banners", _rx(r"totem", r"banner", r"offering", r"hazard", r"sand disk", r"ice crystal", r"storm", r"fissure",
                                         r"^for affected targets$")),
    ("traps and mines", _rx(r"(^|\W)traps?(\W|$)", r"detonat")),
    ("auras, buffs and reservation", _rx(r"herald", r"archon", r"presence", r"aura")),
    ("curses, marks and warcries", _rx(r"curse", r"(^|\W)mark(ed)?(\W|$)", r"warcr")),
    ("item properties", _rx(r"equipped (helmet|boots|gloves|body armour|shield|item)", r"body armour", r"corrupted item", r"unique item",
                           r"magic item", r"socketed", r"support gems?")),
    ("triggers and meta skills", _rx(r"triggered", r"invocat", r"command", r"ready stance", r"readied")),
    ("damage taken, reflect and thorns", _rx(r"hits against you", r"^on you$", r"^on them$")),
    ("projectiles, chain and fork", _rx(r"^for arrows$")),
)
OPEN_PREFIX = "needs a condition nothing evaluates: "


def scope_family(reason):
    """The family of the entity the open wordings of a conditional reason name, or "" when any of them is a state."""
    if not reason.startswith(OPEN_PREFIX):
        return ""
    families = set()
    for w in reason[len(OPEN_PREFIX):].split("; "):
        hit = next((name for name, rx in SCOPE_FAMILIES if rx.search(w)), None)
        if hit is None:
            return ""
        families.add(hit)
    return families.pop() if len(families) == 1 else ""


def _derived_unit_family(stat, words, status, reason):
    if status == "conditional":
        return scope_family(reason) or "conditions and enemy states"
    return family_of(stat, words.get(stat, ""))[0]


def analyse(data, lex_version=2):
    """The units and entities of a collection (see `collect`), before aggregation."""
    from pob2opt.catalog import client_stats
    lex = client_stats.lexicon(lex_version)
    texts = {k: v["entry"] for k, v in data["stats"].items()}
    base_texts = {k: v.get("base", v["entry"]) for k, v in data["stats"].items()}  # what mods and passive nodes are read with
    rows = {k: v["row"] for k, v in data["stats"].items()}
    words = {k: _english(v) for k, v in texts.items()}
    claims_skill, claims_gear = skill_claims(), gear_claims()
    claims_elemental, claims_elemental_partial, claims_elemental_skill, claims_elemental_declared = elemental_claims()
    claims_ailment = ailment_claims()
    claims_itemprops = itemprop_claims(data["stats"])
    claims_leech, claims_leech_partial = leech_claims(data["skills"])
    claims_sustain, claims_sustain_own = sustain_claims(data["skills"])
    claims_charge, claims_charge_partial = charge_claims()
    claims_defence3 = defence3_claims(data["skills"])
    claims_spirit = spirit_claims()
    claims_aura_skill = aura_skill_claims(data.get("auras"))
    claims_delivery, claims_delivery_partial, claims_delivery_skill, claims_delivery_support = delivery_claims()
    claims_block, claims_block_skill = block_claims()
    claims_open = open_skill_claims(data["skills"])
    from pob2opt.combat import block, on_block
    block_readers = (block.READER, on_block.READER)
    claims_skill = {**claims_spirit, **claims_elemental_skill, **claims_skill}
    claims_aura_mod, claims_aura_partial = aura_mod_claims()
    claims_spirit = {**claims_spirit, **claims_aura_mod}  # mods and passives: the aura effects' magnitude and effect on self
    claims_timing_mod, claims_timing_partial, claims_timing_skill, claims_timing_declared = timing_claims()
    claims_movement, movement_skill, movement_support, movement_travel, movement_leap, movement_own = movement_claims(data["skills"])
    claims_timing_skill = {**movement_skill, **claims_timing_skill}  # stats of hit skills that are read only in a case: partial
    claims_delivery_support = {**movement_support, **claims_delivery_support}
    claims_cw, claims_cw_partial, claims_cw_support, claims_cw_support_partial, claims_cw_input = curse_warcry_claims(data["skills"])
    dep = deployed_claims(data.get("deployables"), data["skills"], data["pins"]["steam_build"])
    claims_banner_mod, claims_banner_skill = banner_claims()
    dep["mod_stats"].update(claims_banner_mod)
    flask_own, flask_global, flask_part_own, flask_part_global = flask_claims()
    claims_minion_skill, claims_minion_mod = minion_claims()
    minion_mod, minion_support, minion_skill = minion_score_claims()
    reach = minion_reach()

    def minion_row(got, stat, st, rd, why):  # got: `reach.status` or, for a skill's own stat, `reach.skill_status`
        st, why = got(stat, st, why)
        return st, rd, why

    stun_modeled, stun_declared, stun_partial = stun_claims()
    claims_wrath = wrath_claims()
    claims_offering = offering_claims()
    held_skill, held_mod, held_partial, held_support = held_buff_claims()
    held_declared, more = archon_claims(data)
    held_partial = {**held_partial, **more}
    claims_trigger = trigger_claims()
    support_reader, claims_support = support_effect_claims(data.get("support_effects"), data["supports"], skill_kind_counts(), data["skills"])
    from pob2opt.combat import ascendancy as ascendancy_rules
    claims_ascendancy = ascendancy_claims()
    from pob2opt.combat import empower_claims, triggered_claims
    edone = data.get("empowering") or {"skills": {}}  # the opt-in empowering skill model (score_empowered)
    tdone = data.get("triggered") or {"skills": {}, "supports": {}, "mods": {}}  # the opt-in triggered skill model (score_triggered)
    claims_gem, claims_gem_support, claims_grant = gem_claims()
    from pob2opt.combat import dot_taken  # #392, opt-in (`ClientScorer.score_dot_taken`): damage over time taken by the player
    claims_dot_taken, claims_dot_taken_skill = dot_taken.claims(), dot_taken.skill_claims()
    claims_conversion = conversion_claims()
    from pob2opt.combat import dot_rules  # #315, opt-in (`ClientScorer.score_dot`): ailments and damage over time
    claims_dot, claims_dot_support = dot_rules.claims(), dot_rules.claims("supports")
    dot_skill, dot_support = ((data.get("dot_rules") or {}).get(k, {}) for k in ("skills", "supports"))
    claims_resource, claims_resource_partial, claims_resource_skill, resources_unreached = resource_claims()
    claims_debuff, claims_debuff_skill, claims_debuff_support = debuff_claims(data.get("debuffs"))
    fused, fuse_refused, fuse_mods, fuse_supports = fused_claims(data["skills"])
    claims_client = {**client_rule_claims(), **fuse_mods}
    claims_delivery_support = {**claims_delivery_support, **fuse_supports}
    keystone = data["keystones"]
    units, entities = [], []
    memo = {}

    def without_defence3(stat):
        """`derived` as if `score_mana` and `score_hit_taken` did not claim the stat."""
        kept, held = memo.pop(stat, None), claims_defence3.pop(stat)
        got = derived(stat)
        del memo[stat]
        claims_defence3[stat] = held
        if kept is not None:
            memo[stat] = kept
        return got

    def derived(stat):
        if stat not in memo:
            k = keystone.get(stat)
            if stat in claims_client:
                memo[stat] = claims_client[stat]
            elif stat in claims_minion_mod:
                memo[stat] = minion_row(reach.status, stat, "modeled", claims_minion_mod[stat], "")
            elif stat in claims_sustain:
                memo[stat] = claims_sustain[stat]
            elif stat in claims_ailment:
                memo[stat] = ("modeled", claims_ailment[stat], "")
            elif stat in held_mod:
                memo[stat] = ("modeled", held_mod[stat], "")
            elif stat in held_partial:
                memo[stat] = ("partial", *held_partial[stat])
            elif stat in held_declared:
                memo[stat] = ("modeled_declared", *held_declared[stat])
            elif stat in claims_elemental:
                memo[stat] = ("modeled", claims_elemental[stat], "")
            elif stat in claims_elemental_partial:
                memo[stat] = ("partial", *claims_elemental_partial[stat])
            elif stat in claims_elemental_declared:
                memo[stat] = ("modeled_declared", *claims_elemental_declared[stat])
            elif stat in claims_trigger:
                memo[stat] = ("modeled", claims_trigger[stat], "")
            elif stat in tdone["mods"]:
                got, why = tdone["mods"][stat]
                memo[stat] = (got, triggered_claims.READER if got != "missing" else "", why)
            elif stat in claims_gem:
                memo[stat] = claims_gem[stat]
            elif stat in claims_resource:
                memo[stat] = ("modeled", claims_resource[stat], "")
            elif stat in claims_resource_partial:
                memo[stat] = ("partial", *claims_resource_partial[stat])
            elif stat in claims_movement:
                memo[stat] = claims_movement[stat]
            elif stat in claims_cw:
                memo[stat] = ("modeled", claims_cw[stat], "")
            elif stat in claims_cw_partial:
                memo[stat] = ("partial", *claims_cw_partial[stat])
            elif stat in claims_cw_input:
                memo[stat] = ("modeled", *claims_cw_input[stat])
            elif stat in claims_defence3:
                memo[stat] = claims_defence3[stat]
            elif stat in claims_timing_mod:
                memo[stat] = ("modeled", claims_timing_mod[stat], "")
            elif stat in claims_timing_declared:
                memo[stat] = ("modeled_declared", *claims_timing_declared[stat])
            elif stat in claims_timing_partial:
                memo[stat] = ("partial", *claims_timing_partial[stat])
            elif stat in claims_spirit:
                memo[stat] = ("modeled", claims_spirit[stat], "")
            elif stat in claims_aura_partial:
                memo[stat] = ("partial", *claims_aura_partial[stat])
            elif stat in claims_leech:
                memo[stat] = ("modeled", claims_leech[stat], "")
            elif stat in claims_leech_partial:
                memo[stat] = ("partial", *claims_leech_partial[stat])
            elif stat in claims_charge:
                memo[stat] = ("modeled", claims_charge[stat], "")
            elif stat in claims_charge_partial:
                memo[stat] = ("partial", *claims_charge_partial[stat])
            elif stat in claims_delivery:
                memo[stat] = ("modeled", claims_delivery[stat], "")
            elif stat in claims_delivery_partial:
                memo[stat] = ("partial", *claims_delivery_partial[stat])
            elif stat in claims_debuff:
                memo[stat] = claims_debuff[stat]
            elif stat in claims_conversion:
                memo[stat] = claims_conversion[stat]
            elif stat in claims_itemprops and claims_itemprops[stat][0] == "modeled":
                memo[stat] = claims_itemprops[stat]
            elif stat in dep["mod_stats"]:
                memo[stat] = dep["mod_stats"][stat]
            elif k:  # a keystone granted by a node, an item or a jewel arrives as a FLAG row read by the keystone rules
                memo[stat] = (({"modeled": "modeled", "partial": "partial"}.get(k["status"], "missing")),
                              "keystone rules" if k["status"] != "refused" else "", k["reason"])
            else:
                memo[stat] = classify_derived(stat, rows, base_texts, lex)
            for claims in (claims_block, claims_ascendancy):
                if RANK.get(claims.get(stat, ("",))[0], 0) > RANK.get(memo[stat][0], 0):
                    memo[stat] = claims[stat]
            if stat in minion_mod and (memo[stat][0] == "missing" or memo[stat][0] == "conditional" and minion_mod[stat][0] != "missing"):
                # only what no other model reads
                memo[stat] = minion_row(reach.status, stat, *minion_mod[stat])
        return memo[stat]

    def unit(category, entity, group, stat, status, reader, reason):
        units.append({"category": category, "entity": entity, "group": group, "stat": stat, "status": status,
                      "reader": reader, "reason": reason, "family": _derived_unit_family(stat, words, status, reason)})

    # skills
    from pob2opt.combat import blasts, triggers, warcries
    trig = data.get("triggers") or {"skills": [], "supports": [], "stats": []}
    # Only a stat `score_trigger` consumes as a number for every build counts as modeled (as for the other opt-in models). A stat whose
    # number is not settled for every build (a declared kill rate, Energy Capacitor outside Invocations) is partial with
    # its reason, and so are the numbers of a gem whose every event is such; the flags that only recognise the rule stay missing.
    trig_numbers, trig_partial = set(trig.get("numbers", ())), dict(trig.get("partial", {}))
    not_settled = lambda why: "modeled_declared" if why in triggers.DECLARED_REASONS else "partial"  # noqa: E731
    trig_flags, trig_partial_gems = set(trig.get("flags", ())), dict(trig.get("partial_gems", {}))
    by_hand = scored_skills()[0] or ()
    for s in data["skills"]:
        fam, kind = skill_family(s["types"], s["stats"])
        if s["id"] in trig["skills"]:
            kind = "trigger"  # a meta gem the energy trigger model plans (combat.triggers): its stats are read there or not
        elif s["id"] in dep["children"]:
            kind = "hit"  # the opt-in deployables model scores the skill a totem or a trap uses
        elif s["id"] in tdone["skills"] and (kind != "hit" or tdone["skills"][s["id"]].get("granted")):
            kind = "triggered"  # scored by the opt-in triggered skill model; "granted": also one the client does not type as Triggered
        elif kind == "delivery" and fam == "triggers and meta skills" and s["id"] in by_hand:
            kind = "hit"  # used by hand and scored as any hit; what it also triggers is another skill
        elif s["id"] in fused:
            fam, kind = "", "hit"  # a delayed blast or a Detonator is a hit like any other (#333)
        per, first = [], len(units)
        cw_modeled, cw_partial = curse_warcry_skill_claims(s["types"], s["stats"])
        for stat in s["stats"]:
            if stat in held_skill.get(s["id"], {}):
                st, rd, why = held_skill[s["id"]][stat]
                ufam = fam
            elif kind == "trigger":
                if stat in trig_partial:
                    st, rd, why = not_settled(trig_partial[stat]), TRIGGER_READER, trig_partial[stat]
                elif stat in trig_numbers and s["id"] in trig_partial_gems:
                    st, rd, why = not_settled(trig_partial_gems[s["id"]]), TRIGGER_READER, trig_partial_gems[s["id"]]
                elif stat in trig_numbers:
                    st, rd, why = "modeled", TRIGGER_READER, ""
                elif stat in trig_flags:
                    st, rd, why = "missing", "", "rule flag: the energy trigger model recognises the rule by it and consumes no number"
                else:
                    st, rd, why = "missing", "", "not read by the energy trigger model"
                ufam = fam
            elif kind == "triggered":
                st, rd, why = triggered_claims.skill_stat(tdone["skills"][s["id"]], stat, claims_skill, claims_delivery_skill)
                ufam = fam
            elif stat in edone["skills"].get(s["id"], {}):
                st, rd, why = edone["skills"][s["id"]][stat][0], empower_claims.READER, edone["skills"][s["id"]][stat][1]
                ufam = fam
            elif stat in tdone.get("owners", {}).get(s["id"], {}) and stat not in claims_skill:  # the skill that releases a scored one
                (st, why), rd, ufam = tdone["owners"][s["id"]][stat], triggered_claims.READER, fam or family_of(stat, words.get(stat, ""))[0]  # a gem that hits has no family
            elif s["id"] in dep["deployers"] and stat in dep["stats"]:
                st, rd, why = dep["stats"][stat]
                ufam = fam
            elif stat in movement_leap.get(s["id"], {}) and stat not in claims_skill:
                st, (rd, why) = "partial", movement_leap[s["id"]][stat]
                ufam = family_of(stat, words.get(stat, ""))[0]
            elif kind == "hit" and stat in movement_own.get(s["id"], {}) and stat not in claims_skill:
                st, rd, why = movement_own[s["id"]][stat]
                ufam = family_of(stat, words.get(stat, ""))[0]
            elif kind == "hit" and stat in claims_elemental_partial and stat not in claims_skill:
                st, (rd, why) = "partial", claims_elemental_partial[stat]
                ufam = family_of(stat, words.get(stat, ""))[0]
            elif kind == "hit" and stat in claims_elemental_declared and stat not in claims_skill:
                st, (rd, why) = "modeled_declared", claims_elemental_declared[stat]
                ufam = family_of(stat, words.get(stat, ""))[0]
            elif kind == "hit" and stat in claims_timing_skill and stat not in claims_skill:
                rd, why = claims_timing_skill[stat]
                st = "partial" if why else "modeled"
                ufam = family_of(stat, words.get(stat, ""))[0]
            elif kind == "hit" and stat in claims_delivery_skill and stat not in claims_skill:
                rd, why = claims_delivery_skill[stat]
                st = "partial" if why else "modeled"
                ufam = family_of(stat, words.get(stat, ""))[0]
            elif kind == "hit" and stat in claims_block_skill and stat not in claims_skill:
                st, (rd, why) = "partial", claims_block_skill[stat]
                ufam = family_of(stat, words.get(stat, ""))[0]
            elif kind == "hit" and (s["id"], stat) in claims_debuff_skill and stat not in claims_skill:
                st, rd, why = claims_debuff_skill[s["id"], stat]
                ufam = family_of(stat, words.get(stat, ""))[0]
            elif kind == "hit" and stat in claims_conversion and stat not in claims_skill:
                st, rd, why = claims_conversion[stat]
                ufam = family_of(stat, words.get(stat, ""))[0]
            elif kind == "hit":
                st, rd, why = classify_skill_stat(stat, claims_skill)
                ufam = family_of(stat, words.get(stat, ""))[0]
            elif kind == "effect" and stat in cw_modeled:
                st, rd, why = "modeled", cw_modeled[stat], ""
                ufam = fam
            elif kind == "effect" and stat in cw_partial:
                rd, why = cw_partial[stat]
                st, ufam = "modeled_declared" if why in warcries.DECLARED_REASONS else "partial", fam
            elif stat in claims_aura_skill.get(s["id"], {}):
                st, rd, why = claims_aura_skill[s["id"]][stat]
                ufam = fam
            elif stat in claims_banner_skill.get(s["id"], {}):
                st, rd, why = "modeled", claims_banner_skill[s["id"]][stat], ""
                ufam = fam
            elif stat in claims_offering.get(s["id"], {}):
                st, rd, why = claims_offering[s["id"]][stat]
                ufam = fam
            elif stat in claims_wrath.get(s["id"], {}):
                st, rd, why = "modeled", claims_wrath[s["id"]][stat], ""
                ufam = fam
            elif stat in movement_travel:
                st, (rd, why) = "partial", movement_travel[stat]
                ufam = fam
            elif kind == "delivery" and fam == MINION_FAMILY:
                if stat in claims_minion_skill or stat in minion_skill:
                    row = ("modeled", claims_minion_skill[stat], "") if stat in claims_minion_skill else minion_skill[stat]
                    st, rd, why = minion_row(lambda *a, skill=s["id"]: reach.skill_status(skill, *a), stat, *row)
                else:
                    st, rd, why = "missing", "", f"{fam}: the minion model does not read this stat"
                ufam = fam
            elif fam == WARCRY_FAMILY and set(s["types"]) & {"AppliesCurse", "Mark", "Warcry"}:
                st, rd, why = "missing", "", f"{fam}: not read by the opt-in curse, mark and warcry models"
                ufam = fam
            else:
                st, rd, why = "missing", "", f"{fam}: the engine has no {'delivery' if kind == 'delivery' else 'effect'} model"
                ufam = fam
            st, rd, why = dot_taken.better((st, rd, why), claims_dot_taken_skill.get(stat))
            on_first, whole = dot_skill.get(s["id"], ((), ()))
            if kind in ("hit", "effect") and stat in whole:
                st, rd, why = dot_rules.better((st, rd, why), dot_rules.skill_claims(s["types"], kind == "hit", on_first).get(stat))
            if st == "missing" and stat in claims_resource_skill.get(s["id"], {}):
                st, rd, why = claims_resource_skill[s["id"]][stat]
            if st == "missing" and stat in claims_open.get(s["id"], {}):
                st, rd, why = claims_open[s["id"]][stat]
            if s["id"] in fused:
                st, rd, why = blasts.gate(fused[s["id"]], stat, st, rd, why)
            elif kind == "delivery" and fam == blasts.FAMILY and st == "missing" and s["id"] in fuse_refused:
                why = fuse_refused[s["id"]]
            per.append(st)
            units.append({"category": "skills", "entity": s["id"], "group": f"{s.get('source', 'gem')} {kind}", "stat": stat,
                          "status": st, "reader": rd, "reason": why, "family": ufam})
        if s["id"] in dep["deployers"]:
            status = "modeled" if per and all(p == "modeled" for p in per) else ("partial" if "modeled" in per else "missing")
            reason = "" if status == "modeled" else "stats that only recognise the skill, and movement and defence stats, are not consumed as numbers"
        elif kind in ("hit", "trigger", "triggered"):
            status = "modeled" if per and all(p == "modeled" for p in per) else (
                "partial" if {"modeled", "partial", "modeled_declared"} & set(per) else "missing")
            reason = "" if status == "modeled" else next((u["reason"] for u in units[first:] if u["status"] != "modeled"),
                                                         "no damage stat the engine reads")
            if not per:
                status, reason = "missing", "no stats"
        elif fam == MINION_FAMILY and kind == "delivery" and "modeled" in per:
            status, reason = "partial", f"{fam}: some stats are read by the minion model"
        elif kind == "effect" and (cw_modeled or cw_partial):
            status, reason = "partial", f"{fam}: some stats are read by the opt-in curse and warcry models"
        elif s["id"] in held_skill and kind not in ("hit", "trigger"):
            status, reason = "partial", f"{fam}: some stats are read by the opt-in held buffs"
        elif s["id"] in claims_aura_skill and ("modeled" in per or "partial" in per):
            status, reason = "partial", f"{fam}: some stats are read by the opt-in aura effects"
        elif s["id"] in edone["skills"] and {"modeled", "modeled_declared"} & set(per):
            status, reason = "partial", f"{fam}: some stats are read by the opt-in empowering skill model"
        elif s["id"] in claims_banner_skill and "modeled" in per:
            status, reason = "partial", f"{fam}: some stats are read by the opt-in banner model"
        elif s["id"] in claims_wrath and "modeled" in per:
            status, reason = "partial", f"{fam}: some stats are read by the opt-in Dreamer's Wrath score"
        elif "modeled" in per or "partial" in per:
            status, reason = "partial", f"{fam}: some stats are read by the opt-in resources score"
        else:
            status, reason = "missing", f"{fam}: no engine model"
        entities.append({"category": "skills", "entity": s["id"], "name": s["name"], "status": status, "reason": reason,
                         "family": fam or "hit", "source": s.get("source", "gem")})

    # supports: only a stat the support catalog applies counts as modeled. Neutral, ignored and gate stats are their own
    # buckets and are not modeled: none is claimed provably irrelevant to every scored outcome.
    for s in data["supports"]:
        per, declared = [], False
        refused = next((why for mark, why in dep["refused_supports"].items() if mark in s["stats"]), "")
        own_claims = claims_support.get(s["id"], {})
        in_build = s["modeled"] or any(kind == "modeled" for kind, _ in s["stats"].values())
        for stat, (kind, why) in s["stats"].items():
            st = kind if kind in SUPPORT_BUCKETS else "modeled" if kind == "modeled" else "missing"
            claimed = s["id"] in trig["supports"] and (stat in trig_numbers or stat in trig_partial)
            claimed = claimed and st == "missing"  # a stat the support catalog already models keeps its status
            trig_why = trig_partial.get(stat) or trig_partial_gems.get(s["id"], "")
            if claimed:
                # consumed as a number by the opt-in trigger model (score_trigger), as the other opt-in models are; partial with its
                # reason when the number is not settled for every build
                st = not_settled(trig_why) if trig_why else "modeled"
            trigd = tdone["supports"].get(s["id"], {}).get(stat) if st in ("missing", "ignored") else None
            if trigd and (trigd[0] != "missing" or st == "missing"):  # the trigger stat of a support, read by the opt-in triggered skill model
                st, claimed, trig_why = trigd[0], True, trigd[1]
            converted = (s["id"] in data.get("conversion_supports", ()) and stat in claims_conversion and st == "missing"
                         and (s["id"], stat) not in claims_debuff_support)
            if converted:  # #376: a support only these stats kept out of the support catalog
                st, _, trig_why = claims_conversion[stat]
            deployed = stat in dep["support_stats"] and st == "missing"
            charged = st == "missing" and not deployed and (stat in claims_charge or stat in claims_charge_partial)
            delivered = stat in claims_delivery_support and st == "missing" and not charged and not deployed
            if deployed:
                st = "partial" if refused else dep["support_stats"][stat][0]
                declared |= st == "modeled_declared"
            elif charged:  # #363: a charge or Rage stat of the support's stat set, read by the opt-in uptime score
                # Only a support the hit model reads is in `Build.supports`; any other reaches the uptime score only as a declared
                # `Scenario.supports` entry, which is not checked against the build: partial.
                st = "modeled" if stat in claims_charge and in_build else "partial"
            elif delivered:
                # a stat without a reason is read for every skill, but only from a support the hit model reads (the others are not in `Build.supports`)
                st = "modeled" if in_build and not claims_delivery_support[stat][1] else "partial"
            paid = st == "missing" and s["id"] not in resources_unreached and (stat in claims_resource or stat in claims_resource_partial)
            if paid:  # read by the opt-in resources score from the support's own stat set. Only a support the scorer takes in a
                # build counts as modeled; any other has to be declared in the scenario.
                st = "modeled" if stat in claims_resource and s["modeled"] else "partial"
            debuffed = claims_debuff_support.get((s["id"], stat)) if st == "missing" else None
            if debuffed:
                st = debuffed[0]
            cursed = stat in claims_cw_support or stat in claims_cw_support_partial
            if cursed and st == "missing":
                st = "modeled" if stat in claims_cw_support else "partial"
            else:
                cursed = False
            own = own_claims.get(stat) if st != "modeled" and not claimed else None
            own = own if st != "partial" or delivered or own and own[0] == "modeled" else None
            if own:  # read by the opt-in support effects (`score_supported`, #379)
                st, own_why = own
            dot = None
            if s["modeled"] or dot_support.get(s["id"]) == "split":  # the support is scored, by the hit catalog or by the rules themselves
                dot = claims_dot_support.get(stat)
                if dot and dot_rules.RANK[dot[0]] <= dot_rules.RANK.get(st, 0):
                    dot = None
                st = dot[0] if dot else st
            by_minions = minion_support.get(stat) if st == "missing" else None  # the opt-in minion score reads the supports of a minion skill
            if by_minions:
                st = by_minions[0]
            levels = claims_gem_support.get(s["id"], {}).get(stat) if st == "missing" else None  # the opt-in gem levels (#373)
            if levels:
                st = levels[0]
            held = held_support.get(s["id"], {}).get(stat) if st == "missing" else None
            if held:
                st = "partial"
            per.append(st)
            reader = (held[0] if held else dot[1] if dot else support_reader if own else by_minions[1] if by_minions else levels[1] if levels else dep["support_stats"][stat][1] if deployed
                      else debuffed[1] if debuffed
                      else (claims_cw_support.get(stat) or claims_cw_support_partial[stat][0]) if cursed
                      else (claims_charge.get(stat) or claims_charge_partial[stat][0]) if charged
                      else claims_delivery_support[stat][0] if delivered
                      else claims_resource.get(stat) or claims_resource_partial[stat][0] if paid
                      else claims_conversion[stat][1] if converted
                      else triggered_claims.READER if trigd else TRIGGER_READER if claimed else "support catalog v4")
            units.append({"category": "supports", "entity": s["id"], "group": "support", "stat": stat, "status": st,
                          "reader": reader if converted or st in dot_rules.RANK else "",
                          "reason": held[1] if held else dot[2] if dot else own_why if own else (trig_why if converted else dep["support_stats"][stat][2] if deployed else "") if st == "modeled" else by_minions[2] if by_minions else levels[2] if levels else (f"{st}: counted apart, not applied" if st in SUPPORT_BUCKETS
                                                                else (refused or dep["support_stats"][stat][2]) if deployed
                                                                else claims_cw_support_partial[stat][1] if cursed
                                                                else (claims_charge_partial[stat][1] if stat in claims_charge_partial
                                                                      else DECLARED_SUPPORT) if charged
                                                                else (claims_delivery_support[stat][1] or DECLARED_SUPPORT) if delivered
                                                                else (claims_resource_partial[stat][1] if stat in claims_resource_partial
                                                                      else RESOURCE_SUPPORT) if paid
                                                                else debuffed[2] if debuffed
                                                                else trig_why if claimed or converted else (why or kind)),
                          "family": family_of(stat, words.get(stat, ""))[0]})
        if (s["modeled"] or per and own_claims or dot_support.get(s["id"]) == "split") and all(p == "modeled" for p in per):
            status, reason = "modeled", ""
        else:
            status = "partial" if declared or "modeled" in per or "partial" in per else "missing"
            extra = sorted({p for p in per if p in SUPPORT_BUCKETS})
            reason = (s["reasons"] or ([f"stats counted apart: {', '.join(extra)}"] if extra else ["no stat the engine reads"]))[0]
        entities.append({"category": "supports", "entity": s["id"], "name": s["name"], "status": status, "reason": reason,
                         "family": ""})

    def on_passive(stat):
        return (("modeled", flask_global[stat], "") if stat in flask_global else ("partial", *flask_part_global[stat]) if stat in flask_part_global
                else ("modeled", stun_modeled[stat], "") if stat in stun_modeled else ("partial", *stun_partial[stat]) if stat in stun_partial
                else without_defence3(stat) if stat in claims_defence3 else derived(stat))  # the jewel audit does not run those two scores
    claims_jewel = jewel_claims(data, on_passive)  # #380

    # mods
    for m in data["mods"]:
        group = f"{m['domain']} {m['kind']}"
        for stat in m["stats"]:
            if (m["id"], stat) in claims_jewel:
                st, rd, why = claims_jewel[m["id"], stat]
            elif stat in claims_gear:
                st, rd, why = "modeled", claims_gear[stat], ""
            elif stat in (flask_own if m["domain"] == "flask" else flask_global):
                st, rd, why = "modeled", (flask_own if m["domain"] == "flask" else flask_global)[stat], ""
            elif stat in (flask_part_own if m["domain"] == "flask" else flask_part_global):
                rd, why = (flask_part_own if m["domain"] == "flask" else flask_part_global)[stat]
                st = "partial"
            elif stat in claims_sustain_own and m["domain"] in ("flask", "item"):
                st, rd, why = claims_sustain_own[stat]
            elif stat in stun_modeled:
                st, rd, why = "modeled", stun_modeled[stat], ""
            elif stat in stun_declared:
                (rd, why), st = stun_declared[stat], "modeled_declared"
            elif stat in stun_partial:
                (rd, why), st = stun_partial[stat], "partial"
            else:
                refused = m["domain"] == "jewel" and (m["kind"] == "unique" or "Radius" in m["id"])  # not claimed by the jewel model above
                st, rd, why = without_defence3(stat) if refused and stat in claims_defence3 else derived(stat)
                if st in ("modeled", "modeled_declared") and rd in block_readers:
                    if m["kind"] in ("socketed", "bonded"):
                        st, why = "partial", "score_block reads nodes, item mods and jewels; the stats of socketed augments only as declared rows"
                    elif m["id"].startswith("SpearImplicit"):
                        st, why = "partial", "the scorer refuses the skills of a spear"
            st, rd, why = ascendancy_rules.unit_claim(st, rd, why, m["id"])
            if m["domain"] in ("item", "jewel", "rune", "soulcore", "idol"):  # what `score_dot` reads: worn items, jewels, and sockets (no flask)
                st, rd, why = dot_rules.better((st, rd, why), claims_dot.get(stat))
            if m["domain"] in ("item", "jewel"):  # the mods `ClientScorer.raw_stats` reads (no flask, rune or soul core)
                st, rd, why = dot_taken.better((st, rd, why), claims_dot_taken.get(stat))
            unit("mods", m["id"], group, stat, st, rd, why)
        if m["granted"]:
            st, rd, why = claims_grant.get("mod/" + m["id"], ("missing", "", "mod grants a skill: no gem in the client snapshot"))
            units.append({"category": "mods", "entity": m["id"], "group": group, "stat": "<grants a skill>", "status": st,
                          "reader": rd, "reason": why, "family": "granted skills and slots"})

    # passives
    for n in data["nodes"]:
        group = n["kind"]
        for stat in n["stats"]:
            if n["kind"] == "keystone" and stat in keystone and stat not in claims_sustain:
                k = keystone[stat]
                st = {"modeled": "modeled", "partial": "partial"}.get(k["status"], "missing")
                own = claims_block.get(stat, ("",))  # a keystone the keystone rules refuse and `score_block` reads (#372)
                got = own if RANK.get(own[0], 0) > RANK.get(st, 0) else (st, "keystone rules" if st != "missing" else "", k["reason"])
                st, rd, why = dot_rules.better(got, claims_dot.get(stat))
                st, rd, why = dot_taken.better((st, rd, why), claims_dot_taken.get(stat))
                if RANK.get(claims_ascendancy.get(stat, ("",))[0], 0) > RANK.get(st, 0):
                    st, rd, why = claims_ascendancy[stat]
                units.append({"category": "passives", "entity": n["id"], "group": group, "stat": stat, "status": st,
                              "reader": rd, "reason": why,
                              "family": family_of(stat, k["reason"] + " " + words.get(stat, ""))[0]})
                continue
            if stat == ANY_ATTRIBUTE:  # round3.choose reads passive sources only
                st, rd, why = "modeled_declared", "combat/round3.choose (round3; Build.choices names the attribute)", ""
            elif stat in flask_global:
                st, rd, why = "modeled", flask_global[stat], ""
            elif stat in flask_part_global:
                (rd, why), st = flask_part_global[stat], "partial"
            elif stat in stun_modeled:
                st, rd, why = "modeled", stun_modeled[stat], ""
            elif stat in stun_declared:
                (rd, why), st = stun_declared[stat], "modeled_declared"
            elif stat in stun_partial:
                (rd, why), st = stun_partial[stat], "partial"
            else:
                st, rd, why = derived(stat)
            st, rd, why = ascendancy_rules.unit_claim(st, rd, why, stats=n["stats"])
            st, rd, why = dot_taken.better((st, rd, why), claims_dot_taken.get(stat))
            st, rd, why = dot_rules.better((st, rd, why), claims_dot.get(stat))
            unit("passives", n["id"], group, stat, st, rd, why)
        if n["granted_skill"]:
            st, rd, why = claims_grant.get(f"node/{n['graph_id']}", ("missing", "", "node grants a skill: no gem in the client snapshot"))
            units.append({"category": "passives", "entity": n["id"], "group": group, "stat": "<grants a skill>", "status": st,
                          "reader": rd, "reason": why, "family": "granted skills and slots"})
    claimed = [claims_client, claims_defence3,
               claims_skill, claims_gear, claims_leech_partial, claims_leech, claims_delivery, claims_delivery_partial,
               claims_delivery_skill, claims_delivery_support, claims_timing_mod, claims_timing_partial, claims_timing_skill,
               claims_elemental, claims_elemental_partial, claims_elemental_declared, claims_trigger, claims_minion_skill, claims_minion_mod, claims_timing_declared, stun_modeled, stun_declared, stun_partial, flask_own,
               flask_global, flask_part_own, flask_part_global, dep["stats"], dep["mod_stats"], dep["support_stats"],
               claims_ailment, claims_cw, claims_cw_partial, claims_cw_support, claims_cw_support_partial, claims_spirit, claims_aura_mod, claims_aura_partial, claims_charge, claims_charge_partial,
               claims_gem, *claims_gem_support.values(),
               claims_block, claims_block_skill, *claims_open.values(),
               *claims_aura_skill.values(), *held_skill.values(), held_mod, held_partial, held_declared, *held_support.values(),
               {s for t in (claims_itemprops, claims_sustain, claims_sustain_own) for s, v in t.items() if v[0] in stat_status.READ},
               *claims_wrath.values(), claims_dot_taken, claims_dot_taken_skill]
    standard_units.apply(units)
    stat_status.apply(units, claimed=set().union(*claimed))
    return {"units": units, "entities": entities}


# ---------------------------------------------------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------------------------------------------------


def _share(n, d):
    return round(n / d, 6) if d else 0.0


def _counts(us):
    c = Counter(u["status"] for u in us)
    return {s: c[s] for s in STATUSES}


def aggregate(result):
    """The headline numbers, the entity counts, the family table and the ranked backlog of an `analyse` result."""
    units, entities = result["units"], result["entities"]
    cat = {}
    for c in CATEGORIES:
        us = [u for u in units if u["category"] == c]
        by = _counts(us)
        groups = {}
        for g in sorted({u["group"] for u in us}):
            gs = [u for u in us if u["group"] == g]
            gb = _counts(gs)
            groups[g] = {"units": len(gs), "by_status": gb, "modeled": gb["modeled"], "coverage": _share(gb["modeled"], len(gs))}
        ents = [e for e in entities if e["category"] == c]
        n, share = stat_status.discovered(by, len(us))
        cat[c] = {"units": len(us), "by_status": by, "modeled": by["modeled"], "coverage": _share(by["modeled"], len(us)),
                  "discovered_units": n, "discovered": share, "groups": groups, "distinct_stats": len({u["stat"] for u in us})}
        if ents:
            ec = Counter(e["status"] for e in ents)
            cat[c]["entities"] = {"total": len(ents), "modeled": ec["modeled"], "partial": ec["partial"], "missing": ec["missing"],
                                  "coverage": _share(ec["modeled"], len(ents))}
    total = sum(c["units"] for c in cat.values())
    done = sum(c["modeled"] for c in cat.values())
    by_all = {s: sum(c["by_status"][s] for c in cat.values()) for s in STATUSES}
    fams = defaultdict(Counter)
    for u in units:
        fams[u["family"]][u["status"]] += 1
        fams[u["family"]]["units"] += 1
    family_rows = {f: {"units": c["units"], "modeled": c["modeled"], "coverage": _share(c["modeled"], c["units"]),
                       "discovered_units": stat_status.discovered(c, c["units"])[0],
                       "discovered": stat_status.discovered(c, c["units"])[1]} for f, c in sorted(fams.items())}
    family_mean = (sum(r["coverage"] for r in family_rows.values()) / len(family_rows)) if family_rows else 0.0
    overall = {"units": total, "modeled": done, "by_status": by_all, "coverage": _share(done, total),
               "balanced": round(sum(c["coverage"] for c in cat.values()) / len(cat), 6),
               "families_mean": round(family_mean, 6)}
    overall["discovered_units"], overall["discovered"] = stat_status.discovered(by_all, total)
    return {"overall": overall, "categories": cat, "families": family_rows, "backlog": backlog(units)}


def backlog(units, minimum=1):
    """Work packages: one per mechanic family, ranked by the distinct stat ids it unlocks, then by units. Every status
    but modeled, non_scoring and server_side counts as work (partial, conditional, neutral, ignored, gate, missing)."""
    by = defaultdict(list)
    for u in units:
        if u["status"] not in stat_status.DISCOVERED:
            by[u["family"]].append(u)
    out = []
    for fam, us in by.items():
        stats = sorted({u["stat"] for u in us})
        reasons = Counter(re.sub(r"\d+", "N", u["reason"]) or "no reason" for u in us)
        out.append({"package": fam, "work": FAMILY_PACKAGE.get(fam, ""), "unlocks_stats": len(stats), "unlocks_units": len(us),
                    "by_category": dict(Counter(u["category"] for u in us)),
                    "by_status": dict(Counter(u["status"] for u in us)),
                    "top_reasons": [[r, n] for r, n in reasons.most_common(3)], "examples": stats[:5]})
    out.sort(key=lambda p: (-p["unlocks_stats"], -p["unlocks_units"], p["package"]))
    for i, p in enumerate(out, 1):
        p["rank"] = i
    return [p for p in out if p["unlocks_units"] >= minimum]


# ---------------------------------------------------------------------------------------------------------------------
# Collection from the client
# ---------------------------------------------------------------------------------------------------------------------

SNAPSHOT_NAMES = ("client_stats", "support_text", "passives", "keystones", "triggers")


def snapshots(install, tools):
    """Capture the four engine snapshots from the live client: ({name: snapshot}, pins)."""
    from pob2opt.catalog import client_stats, keystones, passives, trigger_skills
    from pob2opt.domain.identity import content_hash
    snap = client_stats.capture(install, tools)
    got = {"client_stats": snap, "support_text": client_stats.capture_support(install, tools),
           "passives": passives.capture(install, tools, tree=True), "keystones": keystones.capture(install, tools),
           "triggers": trigger_skills.capture(install, tools)}
    pins = {"steam_build": snap["steam_build"], "schema_sha256": snap["schema_sha256"],
            "snapshots": {k: content_hash(v) for k, v in got.items()}}
    return got, pins


def live_pins(install, tools):
    """The pins of the live client (the build, the schema digest and the hash of each snapshot), read now."""
    return snapshots(install, tools)[1]


def collect(install, tools):
    """Read the client with the engine's captures and reduce everything `analyse` needs. Returns a JSON-able dict."""
    from pob2opt.catalog import client_stats, gear, hit_supports as hs, keystones, passives, unique_jewels as unique_catalog
    from pob2opt.catalog import empowering, event_effects, granted_effects, triggered_effects
    from pob2opt.catalog.passive_tree import UNUSED_PREFIX
    from pob2opt.combat import dot_rules, empower_claims, triggered_claims, triggers
    from pob2opt.chayula.client import read_files, read_tables
    import supports_ceiling as sc

    got, pins = snapshots(install, tools)
    inputs = read_tables(install, tools, typed3=True)
    build, raw = inputs[0], inputs[-1]
    if build != pins["steam_build"]:
        raise ValueError("the client changed during collection")
    T = raw["tables"]
    stat_ids = [s["Id"] for s in T["Stats"]]
    client_sup = client_stats.load_support(got["client_stats"], got["support_text"])
    client = client_stats.load(got["client_stats"])
    psnap, ksnap = got["passives"], got["keystones"]
    from pob2opt.domain.identity import content_hash
    pindex = passives.load(psnap, content_hash(psnap), lexicon=2)
    kindex = keystones.enable_mana(keystones.load(ksnap, content_hash(ksnap)))

    _, _, _, files = read_files(install, tools, (), (
        ("Mods", ("Id", "Domain", "GenerationType") + tuple(f"Stat{n}" for n in range(1, 9))),
        ("BaseItemTypes", ("Id", "ItemClass", "ModDomain", "Implicit_Mods")), ("ItemClasses", ("Id",)),
        ("ModGrantedSkills", ("Mod", "Skill")), ("ActiveSkills", ("Id", "DisplayedName")),
        ("SoulCoreStats", ("SoulCore", "Stats", "BondedStats")), ("SoulCores", ("BaseItemType", "Type")),
        ("SoulCoreTypes", ("Id",))))
    ft = files["tables"]
    classes = [c["Id"] for c in ft["ItemClasses"]]
    class_domains = defaultdict(set)
    for b in ft["BaseItemTypes"]:
        class_domains[classes[b["ItemClass"]]].add(b["ModDomain"])

    # skills: every non-support effect of a gem row; the source says what grants it, unused that the client marks its name as unused
    effects = T["GrantedEffects"]
    gem_effect = {}  # granted effect row -> the first skill gem row that lists it (None: no gem row lists it)
    for gi, g in enumerate(T["SkillGems"]):
        for e in g["GemEffects"] or []:
            row = T["GemEffects"][e]["GrantedEffect"]
            if row is not None:
                gem_effect.setdefault(row, gi)
    for g in T["GemEffects"]:
        if g["GrantedEffect"] is not None:
            gem_effect.setdefault(g["GrantedEffect"], None)
    grant_sources = {}  # skill gem row -> what grants it, precedence ascendancy, passive, item
    for m in ft["ModGrantedSkills"]:
        grant_sources.setdefault(m["Skill"], "item")
    member = set(pindex.tree.member)
    for r in T["PassiveSkills"]:
        if r["GrantedSkill"] is not None:
            src = "ascendancy" if r["PassiveSkillGraphId"] in member else "passive"
            if grant_sources.get(r["GrantedSkill"]) != "ascendancy":
                grant_sources[r["GrantedSkill"]] = src

    def source_of(gem_row):
        """gem, or what grants the skill. Some granted skills are also obtainable as gems: the grant is named."""
        return grant_sources.get(gem_row, "gem")

    skill_rows = sorted(k for k in gem_effect if not effects[k]["IsSupport"])
    types = [t["Id"] for t in T["ActiveSkillType"]]
    sets = T["GrantedEffectStatSets"]
    per_set = defaultdict(set)
    for r in T["GrantedEffectStatSetsPerLevel"]:
        per_set[r["StatSet"]] |= {stat_ids[i] for i in (r["FloatStats"] or []) + (r["AdditionalStats"] or [])}
    gem_name = {g["GrantedEffect"]: g["Id"] for g in T["GemEffects"] if g["GrantedEffect"] is not None}
    skills = []
    for k in skill_rows:
        e = effects[k]
        ids = set()
        for ref in [e["StatSet"]] + list(e["AdditionalStatSets"] or []):
            row = sets[ref]
            ids |= {stat_ids[i] for i in (row["ConstantStats"] or []) + (row["ImplicitStats"] or [])} | per_set[ref]
        active = T["ActiveSkills"][e["ActiveSkill"]]
        skills.append({"id": e["Id"], "name": gem_name.get(k, e["Id"]), "source": source_of(gem_effect[k]),
                       "types": sorted(types[t] for t in active["ActiveSkillTypes"]), "stats": sorted(ids),
                       **({"unused": True} if (ft["ActiveSkills"][e["ActiveSkill"]]["DisplayedName"] or "").startswith(UNUSED_PREFIX) else {})})
    from pob2opt.catalog import deployables as dep
    dsnap = dep.capture(install, tools)
    deployed = {"deployers": sorted(dsnap["deployers"]), "children": dep.children_of(dsnap),
                "scored": {k: dep.scored_child(v) for k, v in sorted(dsnap["deployers"].items())},
                "unused": sorted(k for k, v in dsnap["deployers"].items() if v["unused"])}
    survey = hs.survey_v3(T, client_sup, "v4")
    from pob2opt.catalog import damage_conversion
    conversion_supports = damage_conversion.admitted(survey, client_sup)
    supports = []
    for eid, v in sorted(survey.items()):
        stats, structural = sc.classify_support(eid, v, client_sup, "v4")
        supports.append({"id": eid, "name": eid, "modeled": bool(v["modeled"]), "reasons": list(v["reasons"]) + structural,
                         "stats": {s: [k, why] for s, (k, why) in stats.items()}})

    # mods: item, flask, jewel, crafted, reforged and conqueror domains. Base implicits are counted once as their own kind.
    domains = {"item": {gear.ITEM_DOMAIN}, "flask": set().union(*(class_domains[c] for c in ("LifeFlask", "ManaFlask", "UtilityFlask"))),
               "jewel": set(class_domains["Jewel"]), "crafted": {10}, "reforged": {29}, "conqueror": {30}}
    domain_name = {d: n for n, ds in domains.items() for d in ds}
    implicit = {m for b in ft["BaseItemTypes"] for m in (b["Implicit_Mods"] or [])}
    grants = {m["Mod"] for m in ft["ModGrantedSkills"]}
    mods, excluded = [], Counter()
    for mi, m in enumerate(ft["Mods"]):
        gen = m["GenerationType"]
        if m["Domain"] not in domain_name:
            excluded[m["Domain"]] += 1
            continue
        kind = "implicit" if mi in implicit else ROLLABLE_GENERATIONS.get(gen)
        if kind is None and gen == UNIQUE_GENERATION:
            kind = "unique"
        if kind is None:
            continue
        ids = [stat_ids[m[f"Stat{n}"]] for n in range(1, 9) if m[f"Stat{n}"] is not None]
        mods.append({"id": m["Id"], "domain": domain_name[m["Domain"]], "kind": kind, "stats": ids, "granted": mi in grants})
    core_type = [t["Id"].lower() for t in ft["SoulCoreTypes"]]
    for n, r in enumerate(ft["SoulCoreStats"]):
        t = core_type[ft["SoulCores"][r["SoulCore"]]["Type"]]
        for kind, refs in (("socketed", r["Stats"]), ("bonded", r["BondedStats"])):
            if refs:
                mods.append({"id": f"soulcore:{n}:{kind}", "domain": t, "kind": kind, "stats": [stat_ids[i] for i in refs],
                             "granted": False})

    # passives
    rows = {r["PassiveSkillGraphId"]: r for r in T["PassiveSkills"]}
    nodes = []
    for g in sorted(pindex.tree.nodes):
        n, r = pindex[g], rows[g]
        kind = ("ascendancy " if g in pindex.tree.member else "") + (
            "keystone" if r["IsKeystone"] else "notable" if r["IsNotable"] else "socket" if r["IsJewelSocket"] else "small")
        nodes.append({"graph_id": g, "id": n["id"], "kind": kind, "stats": [s for s, _ in n["stats"]],
                      "granted_skill": r["GrantedSkill"] is not None})
    ks = {stat: {"status": r.status, "reason": r.reason} for stat, r in kindex.items()}

    wanted = {s for sk in skills for s in sk["stats"]} | {s for m in mods for s in m["stats"]} | {
        s for n in nodes for s in n["stats"]} | {s for sp in supports for s in sp["stats"]}
    # "entry": the gem file's wording first (supports, skills); "base": the stat's own wording, which the item and passive readers use.
    text_stats = {s: {"row": client["stats"].get(s), "entry": client_sup["text"].get(s), "base": client["text"].get(s)} for s in wanted}
    return {"schema": SCHEMA, "pins": pins, "excluded_mod_domains": {str(k): v for k, v in sorted(excluded.items())},
            "triggers": triggers.modeled(got["triggers"]), "conversion_supports": conversion_supports, "stats": text_stats, "skills": skills, "supports": supports, "mods": mods,
            "nodes": nodes, "keystones": ks, "deployables": deployed, "auras": aura_collect(install, tools),
            "triggered": triggered_claims.modeled(granted_effects.joined(event_effects.joined(
                triggered_effects.capture(install, tools), event_effects.capture(install, tools)), granted_effects.capture(install, tools))),
            "empowering": empower_claims.modeled(empowering.capture(install, tools)),
            "dot_rules": dot_rules.collect(inputs),
            "debuffs": debuff_collect(install, tools), "support_effects": support_collect(install, tools),
            "jewels": unique_catalog.claim_tables(install, tools)}


def pinned(data):
    return {"steam_build": data["pins"]["steam_build"], "schema_sha256": data["pins"].get("schema_sha256", ""),
            "snapshots": data["pins"]["snapshots"]}


def compare_pins(now, recorded, label="run"):
    """Differences between two pins dicts, as strings (empty when equal). `recorded` is the reference."""
    out = []
    for key in ("steam_build", "schema_sha256"):
        if now.get(key) != recorded.get(key):
            out.append(f"{label}: {key} {now.get(key)} (recorded {recorded.get(key)})")
    for name, h in sorted(recorded.get("snapshots", {}).items()):
        if now.get("snapshots", {}).get(name) != h:
            out.append(f"{label}: snapshot {name} hash differs")
    for name in sorted(set(now.get("snapshots", {})) - set(recorded.get("snapshots", {}))):
        out.append(f"{label}: snapshot {name} is not in the record")
    return out


# ---------------------------------------------------------------------------------------------------------------------
# The recorded run: validation and the guard
# ---------------------------------------------------------------------------------------------------------------------

HEX64 = re.compile(r"^[0-9a-f]{64}$")


def validate_record(rec):
    """Problems of a recorded report (structure and arithmetic), as strings. Needs no client."""
    bad = []
    try:
        if rec.get("schema") != SCHEMA:
            bad.append(f"schema is {rec.get('schema')!r}, expected {SCHEMA!r}")
        pins = rec["pins"]
        if not pins.get("steam_build"):
            bad.append("pins.steam_build missing")
        if not HEX64.match(str(pins.get("schema_sha256", ""))):
            bad.append("pins.schema_sha256 is not a SHA-256")
        for name in SNAPSHOT_NAMES:
            if not HEX64.match(str(pins.get("snapshots", {}).get(name, ""))):
                bad.append(f"pins.snapshots.{name} is not a SHA-256")
        cats = rec["categories"]
        if set(cats) != set(CATEGORIES):
            bad.append(f"categories are {sorted(cats)}")
        units = modeled = 0
        for c in CATEGORIES:
            v = cats[c]
            by = v["by_status"]
            if sum(by.values()) != v["units"] or by["modeled"] != v["modeled"]:
                bad.append(f"{c}: status counts do not add up")
            if abs(v["coverage"] - _share(v["modeled"], v["units"])) > 1e-5:
                bad.append(f"{c}: coverage is not modeled over units")
            if sum(g["units"] for g in v["groups"].values()) != v["units"]:
                bad.append(f"{c}: group units do not add up")
            # a record from before #377 has no discovered numbers; merge regenerates it
            if "discovered_units" in v and (v["discovered_units"], v["discovered"]) != stat_status.discovered(by, v["units"]):
                bad.append(f"{c}: discovered does not add up")
            units, modeled = units + v["units"], modeled + v["modeled"]
        o = rec["overall"]
        if "discovered_units" in o and (o["discovered_units"] != sum(cats[c]["discovered_units"] for c in CATEGORIES)
                                        or abs(o["discovered"] - _share(o["discovered_units"], units)) > 1e-5):
            bad.append("overall discovered does not equal the categories pooled")
        if o["units"] != units or o["modeled"] != modeled or abs(o["coverage"] - _share(modeled, units)) > 1e-5:
            bad.append("overall does not equal the categories pooled")
        if abs(o["balanced"] - sum(cats[c]["coverage"] for c in CATEGORIES) / len(CATEGORIES)) > 1e-5:
            bad.append("balanced is not the mean of the categories")
    except (KeyError, TypeError, AttributeError, ZeroDivisionError) as e:
        bad.append(f"record is malformed: {type(e).__name__} {e}")
    return bad


def guard(report, recorded, tolerance=0.0):
    """Problems of a new report against a recorded one: any category or the pooled number falling by more than the tolerance."""
    bad = []
    pairs = [("overall", report["overall"]["coverage"], recorded["overall"]["coverage"])]
    pairs += [(c, report["categories"][c]["coverage"], recorded["categories"][c]["coverage"]) for c in CATEGORIES]
    for name, now, then in pairs:
        if now < then - tolerance:
            bad.append(f"{name} coverage fell: {pct(now)} < {pct(then)}")
    return bad


# ---------------------------------------------------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------------------------------------------------


def pct(x):
    return f"{100 * x:.2f}%"


def render(report, top=15):
    o, cat = report["overall"], report["categories"]
    lines = [f"overall coverage {pct(o['coverage'])} ({o['modeled']} of {o['units']} units), balanced {pct(o['balanced'])}, "
             f"families mean {pct(o['families_mean'])}",
             f"discovered {pct(o['discovered'])} ({o['discovered_units']} of {o['units']} units)"]
    for c in CATEGORIES:
        v = cat[c]
        e = v.get("entities")
        ent = f"; {e['modeled']}/{e['partial']}/{e['missing']} entities modeled/partial/missing of {e['total']}" if e else ""
        by = ", ".join(f"{n} {s}" for s, n in v["by_status"].items() if n)
        lines.append(f"  {c}: {pct(v['coverage'])} ({by}; {v['units']} units){ent}")
    lines.append(f"top {top} work packages by stats unlocked")
    for p in report["backlog"][:top]:
        lines.append(f"  {p['rank']:>2}. {p['package']}: {p['unlocks_stats']} stats, {p['unlocks_units']} units")
    return "\n".join(lines)


def markdown(report, pins, top=40):
    o, cat = report["overall"], report["categories"]
    out = ["# Coverage map", "", f"Steam build {pins['steam_build']}, schema `{pins.get('schema_sha256', '')}`. Snapshots:"]
    out += [f"- `{k}` `{v}`" for k, v in sorted(pins["snapshots"].items())]
    out += ["", "## Headline", "", "| Category | Coverage | " + " | ".join(STATUSES) + " | Units |",
            "|---|---|" + "---|" * len(STATUSES) + "---|"]
    out.append(f"| overall (pooled) | {pct(o['coverage'])} | " + " | ".join(str(o["by_status"][s]) for s in STATUSES)
               + f" | {o['units']} |")
    for c in CATEGORIES:
        v = cat[c]
        out.append(f"| {c} | {pct(v['coverage'])} | " + " | ".join(str(v["by_status"][s]) for s in STATUSES) + f" | {v['units']} |")
    out.append(f"| balanced (mean of the four) | {pct(o['balanced'])} |" + " |" * (len(STATUSES) + 1))
    out.append(f"| mechanic families (mean) | {pct(o['families_mean'])} |" + " |" * (len(STATUSES) + 1))
    out += ["", f"Discovered (modeled, non_scoring or server_side): {pct(o['discovered'])}, {o['discovered_units']} of "
            f"{o['units']} units. " + ", ".join(f"{c} {pct(cat[c]['discovered'])}" for c in CATEGORIES) + "."]
    out += ["", "## Entities", "", "| Category | Modeled | Partial | Missing | Total |", "|---|---|---|---|---|"]
    for c in ("skills", "supports"):
        e = cat[c]["entities"]
        out.append(f"| {c} | {e['modeled']} | {e['partial']} | {e['missing']} | {e['total']} |")
    out += ["", "## Groups", "", "| Category | Group | Coverage | Units |", "|---|---|---|---|"]
    for c in CATEGORIES:
        for g, v in cat[c]["groups"].items():
            out.append(f"| {c} | {g} | {pct(v['coverage'])} | {v['units']} |")
    out += ["", "## Mechanic families", "", "| Family | Coverage | Modeled | Units | Discovered |", "|---|---|---|---|---|"]
    for f, v in sorted(report["families"].items(), key=lambda kv: -kv[1]["units"]):
        out.append(f"| {f} | {pct(v['coverage'])} | {v['modeled']} | {v['units']} | {pct(v['discovered'])} |")
    out += ["", f"## Backlog (top {top} work packages by distinct stats unlocked)", "",
            "| Rank | Work package | Stats | Units | Skills / supports / mods / passives | Most common reason |",
            "|---|---|---|---|---|---|"]
    for p in report["backlog"][:top]:
        bc = p["by_category"]
        split = " / ".join(str(bc.get(c, 0)) for c in CATEGORIES)
        why = p["top_reasons"][0][0] if p["top_reasons"] else ""
        out.append(f"| {p['rank']} | {p['package']} | {p['unlocks_stats']} | {p['unlocks_units']} | {split} | {why} |")
    return "\n".join(out) + "\n"


def _load_record(path):
    """(record, problems): the recorded report, or why it cannot be used."""
    try:
        rec = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return None, [f"cannot read the record {path}: {e}"]
    problems = validate_record(rec)
    return (None if problems else rec), problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path)
    ap.add_argument("--tools", type=Path)
    ap.add_argument("--cache", type=Path, help="directory holding collection.json: read when present, else written")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--md", type=Path)
    ap.add_argument("--baseline", type=Path, help="a recorded --json output: pins must match and no category may fall")
    ap.add_argument("--check-record", type=Path, help="offline: check that a recorded report is well formed and adds up")
    ap.add_argument("--tolerance", type=float, default=0.0, help="allowed fall of a coverage number (fraction)")
    ap.add_argument("--top", type=int, default=15)
    args = ap.parse_args(argv)
    if args.check_record:
        _, problems = _load_record(args.check_record)
        for p in problems:
            print("FAIL: " + p, file=sys.stderr)
        if not problems:
            print(f"record ok: {args.check_record}")
        return 1 if problems else 0
    record = None
    if args.baseline:
        record, problems = _load_record(args.baseline)
        if problems:
            for p in problems:
                print("FAIL: baseline " + p, file=sys.stderr)
            return 2
    cache = args.cache / "collection.json" if args.cache else None
    live = None
    if cache and cache.is_file():
        data = json.loads(cache.read_text(encoding="utf-8"))
    else:
        if not (args.install and args.tools):
            ap.error("--install and --tools are required when there is no cached collection")
        data = collect(args.install.resolve(), args.tools.resolve())
        live = data["pins"]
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
    if record is None:
        return 0
    problems = guard(report, record, args.tolerance)
    if live is None and args.install and args.tools:
        live = live_pins(args.install.resolve(), args.tools.resolve())
    if live is not None:
        problems += compare_pins(live, record["pins"], "live client")
        problems += compare_pins(pinned(data), live, "collection") if cache else []
    else:
        print("note: no client given, so the pins checked are the collection's own, not the live client's", file=sys.stderr)
        problems += compare_pins(pinned(data), record["pins"], "collection")
    for p in problems:
        print("FAIL: " + p, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
