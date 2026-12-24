"""What the monsters behind the minions do (#330): the damaging effects of every monster a minion can be, the length of the animations that time
them, the monster's own hit stats, and the rules of the minions that use the player's gems.

`catalog.minion_monsters` holds the life and defences of the same monsters. Sources, all read from the installed client:

* MonsterVarieties.GrantedEffects, AISFile; GrantedEffects, GrantedEffectsPerLevel and the stat sets of those effects. Only effects that deal damage are kept.
* Animation lengths. An effect with `action_attack_or_cast_time_uses_animation_length` lasts as long as its animation (0x1d7b0a0). GrantedEffects.Animation names it;
  the monster's .act file gives the sequences of that name, one of which plays; its .ao file, or the one that extends, names the skeleton's .amd file, which
  lists each sequence with its length in milliseconds. Several sequences count with their mean. An attack without an Animation plays `Melee`.
  A monster without an animation of that name plays the one the Animation table falls back to, and so on (0x2234d20: the lookup calls itself with the row at +0xa).
  A `view_name` of the .ao file is a stretch of another sequence (`view_of`, from `view_begin` to `view_end`).
* What sets off an effect the monster does not use itself (`catalog.minion_triggers`), with the timing of the action behind it.
* GrantedEffectsPerLevel.CooldownGroup: effects of one group share their cooldown (docs/specs/movement.md); 66 is no group.
* A monster's own hit stats: its Mods, Special_Mods and the Stats of its .ot file (`minion_monsters.ot_stats`), only `HIT`.
* The hidden support in the gem of a minion that uses socketed gems (`USERS`): the skill types it takes, excludes and adds, its weapon list and its stats.
* The regeneration a healing effect of a player's minion grants, per monster level (`HEALS`).
* FlatPhysicalDamageValues: the base damage of the Hollow Palm of Chayula's clone per gem level.
* BuffDefinitions.BuffLimit of the ravens in the flock of Spiralling Conspiracy (`FLOCK_BUFF`). No stat of the client raises it.
* DefaultMonsterStats.Damage per level: the damage column of a monster that is no player's minion (docs/specs/minion-score.md, choice 32).

Of an effect only what a reader can use is kept: the `TYPES` and the stats `READ` names. Stat ids are stored once, the rows hold their index.
"""
from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass, replace
from fractions import Fraction

from ..chayula.client import read_files
from ..domain.identity import content_hash
from . import minion_effects, minion_monsters, minion_triggers
from .minion_monsters import CHUNK, ROOT_ID
from .minion_stats import VARIETY_MARK, Effect

SCHEMA = "catalog.minion_skills/3"  # 3: triggers, cooldown groups, durations, lengths of fallback animations and views
ANIMATION = "action_attack_or_cast_time_uses_animation_length"
# The summon skill of each minion that uses the player's gems, and the hidden support that says which gems it takes.
USERS = {"HydraPlayer": "SupportHydraPlayer", "DemonMagusPlayer": "SupportDemonMagusPlayer", "DeadRingerPlayer": "SupportDeadRingerPlayer",
         "SpiritVesselPlayer": "SpiritVesselSupport", "ChayulaClonePlayer": "ChayulaCloneSupport",
         "SquireCompanionPlayer": "SquireCompanionSupport", "SummonMercenaryCompanionPlayer": "SummonMercenaryCompanionSupportPlayer"}
HEALS = re.compile(r"_grants_base_life_regeneration_rate_per_minute$")
# Own stats of a monster that change its hits, their speed or their ailments.
HIT = frozenset("""active_skill_attack_speed_+%_final active_skill_base_physical_damage_%_to_convert_to_cold active_skill_bleeding_effect_+%_final
    active_skill_hit_damage_freeze_multiplier_+%_final active_skill_hit_damage_stun_multiplier_+%_final active_skill_physical_damage_+%_final
    active_skill_poison_effect_+%_final all_damage_can_freeze all_damage_can_shock attack_speed_+% attacks_inflict_bleeding_on_hit
    base_chance_to_inflict_bleeding_% base_critical_hit_damage_bonus base_poison_duration_+% bleed_on_hit_with_attacks_% damage_+%
    disable_default_attacker_monster_stats global_poison_on_hit non_skill_base_all_damage_%_to_gain_as_chaos non_skill_base_all_damage_%_to_gain_as_cold
    non_skill_base_all_damage_%_to_gain_as_lightning non_skill_base_physical_damage_%_to_convert_to_lightning physical_damage_+% shock_effect_+%
    unarmed_base_attack_duration_ms unarmed_base_critical_strike_chance""".split())
# Level stats that are a damage of their own; every other level stat that is the same at each level is read like a constant.
OWN_DAMAGE = re.compile(r"_damage_to_deal_per_minute$|_damage_taken_per_minute$|_added_|^secondary_")
TYPES = ("Attack", "Channel", "Spell")
# What the hit, ailment, stun and timing readers can use of an effect's own stats. The rest (projectiles, areas, movement, art, targeting) is left out.
READ = re.compile(r"damage|crit|speed|ailment|poison|bleed|ignit|shock|chill|freez|electroc|stun|commandable|animation|cast_time|attack_time|bombs_allowed|detonation|hit|expended")
LAST = re.compile(r"Suicide|OnDeath|DeathExplo|Volatile\w*Explo|PaleCrawlerExplode|ExplodingPigExplode|IceGoblinDeath|SkitterMineDetonate|PirateChestExplode")  # names of effects a chosen monster uses as it dies
FLOCK_BUFF = "tangmazu_raven"
PER_MINUTE = re.compile(r"base_(physical|fire|cold|lightning|chaos)_damage_(?:to_deal|taken)_per_minute$")
DURATION, LONGER, NO_GROUP, FALLBACK = "base_skill_effect_duration", "skill_effect_duration_+%", 66, "Mainhand_AnimationKey"
VARIETY = ("Id", "GrantedEffects", "AISFile", "ACTFiles", "AOFiles", "BaseMonsterTypeIndex", "NotSpectre", "AttackSpeed", "Mods", "Special_Mods")
TABLES = (
    ("Stats", ("Id",)), ("GameConstants", ("Id", "Value", "Divisor")), ("MonsterVarieties", VARIETY), ("Animation", ("Id", FALLBACK)), minion_triggers.TABLE,
    ("GrantedEffects", ("Id", "IsSupport", "StatSet", "CastTime", "ActiveSkill", "MinionType", "Animation", "AllowedActiveSkillTypes", "ExcludedActiveSkillTypes",
                        "AddedActiveSkillTypes", "SupportWeaponRestrictions", "SkillID")),
    ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats", "ConstantStatsValues", *minion_effects.SET_COLUMNS)),
    ("GrantedEffectStatSetsPerLevel", (*minion_effects.LEVEL_COLUMNS, "AdditionalStats", "AdditionalStatsValues", "BaseMultiplier")),
    ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "Cooldown", "StoredUses", "AttackSpeedMultiplier", "CooldownGroup")),
    ("ActiveSkills", ("Id", "ActiveSkillTypes", "DisplayedName")), ("ActiveSkillType", ("Id",)), ("EffectivenessCostConstants", ("Id", "Multiplier")),
    ("FlatPhysicalDamageValues", ("ScalingType", "GemLevel", "MinPhys", "MaxPhys")),
    ("WieldableClasses", ("ItemClass",)), ("ItemClasses", ("Id",)),
    ("BuffDefinitions", ("Id", "BuffLimit")), ("DefaultMonsterStats", ("DisplayLevel", "Damage")), ("Characters", ("Name", "DeadRinger")), ("TotemDefenderVarieties", ("Monster",)), ("MinionType", ("Id",)),
    ("Mods", next(c for n, c in minion_monsters.TABLES if n == "Mods")), *minion_monsters.ART_TABLES,
)


# Animations ----------------------------------------------------------------------------------------------------------------------------------

def sequences(act, name):
    """The sequences an .act file plays for an animation name, outside a stance when it names them there."""
    text = act.replace("\r", "").replace("\0", "")
    plain = re.sub(r"^\s*stance\s+\S+\s*\{.*?^\s*\}", "", text, flags=re.M | re.S)
    for part in (plain, text):
        m = re.search(rf'^[ \t]*{re.escape(name)}[ \t]*=[ \t]*"([^"]*)"[^\n]*((?:\n[ \t]*then[ \t]*"[^"]*"[^\n]*)*)', part, re.M)
        if m:
            return [s.strip().lower() for x in [m[1], *re.findall(r'then[ \t]*"([^"]*)"', m[2])] for s in x.split(",") if s.strip()]
    return []


def named(act, name, fallback):
    """The sequences of an animation or of the first one it falls back to that the .act file has. fallback: {animation: the next one or None}."""
    seen = set()
    while name is not None and name not in seen:
        found = sequences(act, name)
        if found:
            return found
        seen.add(name)
        name = fallback.get(name)
    return []


def views(ao, path, seen=()):
    """{view: (sequence, begin or None, end or None)} of an .ao file and those it extends."""
    text, out = ao(path), {}
    if text is None or path in seen:
        return out
    for up in re.findall(r'^\s*extends\s+"([^"]+)"', text, re.M):
        if up != "nothing":
            out.update(views(ao, up.lower().removesuffix(".ao") + ".ao", seen + (path,)))
    of = name = None
    for key, value in re.findall(r'^\s*view_(of|name|begin|end)\s*=\s*"?([^"\s]+)"?', text, re.M):
        if key == "of":
            of, name = value.lower(), None
        elif key == "name":
            name = value.lower()
            out[name] = (of, None, None)
        elif name:
            out[name] = (of, float(value), out[name][2]) if key == "begin" else (of, out[name][1], float(value))
    return out


def length(sequence, table, seen):
    """Milliseconds of a sequence or of a view of one, None when the files give none. table: `lengths`; seen: `views`."""
    if sequence in table or sequence not in seen:
        return table.get(sequence)
    of, begin, end = seen[sequence]
    whole = table.get(of)
    return None if whole is None and end is None else (whole if end is None else end) - (begin or 0)


def lengths(raw):
    """{sequence: milliseconds} of an .amd file (text, with or without a byte order mark)."""
    text = raw.decode("utf-16" if raw[:2] == b"\xff\xfe" else "utf-16-le" if raw[1:2] == b"\0" else "utf-8", "replace").replace("\r", "")
    return {n.lower(): float(ms) for n, ms in re.findall(r'^"([^"]+)"\n\t\w+\n\t([0-9.]+)\n', text, re.M)}


def skeleton(ao, path, seen=()):
    """The .amd path of an .ao file or of the one it extends."""
    text = ao(path)
    if text is None or path in seen:
        return None
    m = re.search(r'metadata\s*=\s*"([^"]+\.amd)"', text)
    if m:
        return m[1].lower()
    for up in re.findall(r'^\s*extends\s+"([^"]+)"', text, re.M):
        found = None if up == "nothing" else skeleton(ao, up.lower().removesuffix(".ao") + ".ao", seen + (path,))
        if found:
            return found
    return None


# The snapshot --------------------------------------------------------------------------------------------------------------------------------

def _effects(t, stats, wanted):
    """({id: effect row}, the spells, the damage over time, the raw rows) of the damaging effects among the GrantedEffects rows."""
    kinds, per, first = [r["Id"] for r in t["ActiveSkillType"]], {}, {}
    for r in t["GrantedEffectStatSetsPerLevel"]:
        per.setdefault(r["StatSet"], []).append(r)
    for r in t["GrantedEffectsPerLevel"]:
        if r["GrantedEffect"] in wanted and (r["GrantedEffect"] not in first or r["Level"] < first[r["GrantedEffect"]]["Level"]):
            first[r["GrantedEffect"]] = r
    ticks = _over_time(t, stats, wanted, per)
    spells = minion_effects.capture({**t, "SkillGems": [], "GemEffects": []}, stats, wanted, [])["spells"]
    out = {}
    for e in sorted(wanted):
        g = t["GrantedEffects"][e]
        s, timing = t["GrantedEffectStatSets"][g["StatSet"]], first.get(e)
        implicit = [stats[i] for i in s["ImplicitStats"]]
        types = sorted(kinds[x] for x in t["ActiveSkills"][g["ActiveSkill"]]["ActiveSkillTypes"]) if g["ActiveSkill"] is not None else []
        rows = [{stats[i]: v for i, v in zip(r["FloatStats"] + r["AdditionalStats"], r["FloatStatsValues"] + r["AdditionalStatsValues"])}
                for r in sorted(per.get(g["StatSet"], ()), key=lambda r: r["GemLevel"])]
        base = {r["BaseMultiplier"] for r in per.get(g["StatSet"], ())}
        if len(base) > 1:
            raise ValueError(f"{g['Id']}: its damage percent depends on the level")
        same = {k: v for k, v in rows[0].items() if minion_effects.spell_part(k) is None and not OWN_DAMAGE.search(k) and all(r.get(k) == v for r in rows)} if rows else {}
        left = sorted({k for r in rows for k in r} - set(same))
        # a row with both types is a spell first (0x1d96b50 asks so for its time): without base spell damage it deals none
        if timing is None or "base_deal_no_damage" in implicit or not ("Attack" in types and "Spell" not in types or g["Id"] in spells or any("_damage" in k for k in left)):
            continue
        out[g["Id"]] = {"types": types, "implicit": implicit, "constants": sorted([*map(list, zip([stats[i] for i in s["ConstantStats"]], s["ConstantStatsValues"])),
                                                                                   *([k, int(v)] for k, v in same.items())]),
                        "base_multiplier": next(iter(base), None), "level_stats": left, "animation": None if g["Animation"] is None else t["Animation"][g["Animation"]]["Id"],
                        "used": g["Animation"] is not None or bool(timing["Cooldown"] and g["Id"] not in spells and g["Id"] not in ticks) or
                        "Spell" not in types and t["ActiveSkills"][g["ActiveSkill"]]["Id"] not in minion_triggers.BLOCKS,
                        "timing": [g["CastTime"], timing["Cooldown"], timing["StoredUses"], timing["AttackSpeedMultiplier"], timing["CooldownGroup"]]}
        own = dict(zip([stats[i] for i in s["ConstantStats"]], s["ConstantStatsValues"]))
        if g["Id"] in ticks and DURATION in own:
            ticks[g["Id"]]["duration_ms"] = own[DURATION] * (100 + own.get(LONGER, 0)) // 100
    return out, {k: v for k, v in spells.items() if k in out}, {k: v for k, v in ticks.items() if k in out}, minion_triggers.Rows(t, stats, first)


def _set_off(t, raw, ids, found, order):
    """{"actions": [[id, types, time, speed, timing]], "monsters": [[monster, [[effect, action, link]]]]} of the ties, by index. time: 0 the
    monster's attack time, 1 the cast time of the row, 2 the length of the animation; speed: the action's own multiplier of its speed."""
    actions = sorted({ids[a] for _, _, a, _ in found})
    by, monsters = {ids[a]: a for _, _, a, _ in found}, {}
    for tail, part, action, link in found:
        monsters.setdefault(tail, []).append([order.index(ids[part]), actions.index(ids[action]), minion_triggers.LINKS.index(link)])
    rows = []
    for name in actions:
        _, _, constants, types = raw.of(by[name])
        timing, time = raw.timing[by[name]], raw.time(by[name])
        rows.append([name, "".join(x[0] for x in TYPES if x in types), 0 if time == "attack" else 1 + (time[0] == "animation"),
                     constants.get(f"active_skill_{'cast' if 'Spell' in types else 'attack'}_speed_+%_final", 0),
                     [t["GrantedEffects"][by[name]]["CastTime"], timing["Cooldown"], timing["StoredUses"], timing["AttackSpeedMultiplier"], timing["CooldownGroup"]]])
    return {"actions": rows, "monsters": [[k, v] for k, v in monsters.items()]}


def _over_time(t, stats, wanted, per):
    """{effect id: {"effectiveness", "rows"}} of the damage a minute the effects state, in the shape of `minion_effects.capture`'s spells. The value
    is divided by the multiplier of its base (0.06 for a value per minute): 1.6 of the raven flock resolves to 746 at level 1, as the client's own column holds."""
    out = {}
    for e in sorted(wanted):
        g, rows = t["GrantedEffects"][e], []
        for r in sorted(per.get(g["StatSet"], ()), key=lambda r: (r["ActorLevel"], r["GemLevel"])):
            found = {}
            for i, stat in enumerate(r["FloatStats"]):
                m = PER_MINUTE.match(stats[stat])
                if m:
                    per_base = t["EffectivenessCostConstants"][r["InterpolationBases"][i]]["Multiplier"]
                    if r["StatInterpolations"][i] != minion_effects.EXPONENTIAL or not per_base:
                        raise ValueError(f"{g['Id']}: damage over time that does not scale by the damage effectiveness")
                    found[m[1]] = str(Fraction(minion_effects._number(r["FloatStatsValues"][i])) / Fraction(minion_effects._number(per_base)))
            if found:
                rows.append({"level": int(r["ActorLevel"]), "damage": found})
        if rows:
            out[g["Id"]] = {"effectiveness": [minion_effects._number(t["GrantedEffectStatSets"][g["StatSet"]][c]) for c in minion_effects.SET_COLUMNS], "rows": rows}
    return out


def _heals(t, stats):
    """{effect id: [[monster level, life a minute], ...]} of the effects that give another minion regeneration."""
    sets = {}
    for r in t["GrantedEffectStatSetsPerLevel"]:
        for i, v in zip(r["AdditionalStats"], r["AdditionalStatsValues"]):
            if HEALS.search(stats[i]):
                sets.setdefault(r["StatSet"], []).append([int(r["ActorLevel"]), int(v)])
    return {g["Id"]: sorted(sets[g["StatSet"]]) for g in t["GrantedEffects"] if g["StatSet"] in sets}


def _users(t, stats):
    kinds, by_id = [r["Id"] for r in t["ActiveSkillType"]], {r["Id"]: r for r in t["GrantedEffects"]}
    per = {}
    for r in t["GrantedEffectStatSetsPerLevel"]:
        per.setdefault(r["StatSet"], []).append(r)
    out = {}
    for skill, support in USERS.items():
        g = by_id[support]
        s = t["GrantedEffectStatSets"][g["StatSet"]]
        levels = {str(r["GemLevel"]): {stats[i]: v for i, v in zip(r["FloatStats"] + r["AdditionalStats"], r["FloatStatsValues"] + r["AdditionalStatsValues"])}
                  for r in per.get(g["StatSet"], ())}
        weapons = [t["ItemClasses"][t["WieldableClasses"][w]["ItemClass"]]["Id"] for w in g["SupportWeaponRestrictions"]]
        out[skill] = {"support": support, "weapons": weapons, **{k: [kinds[x] for x in g[c]] for k, c in (("allowed", "AllowedActiveSkillTypes"), ("excluded", "ExcludedActiveSkillTypes"),
                                                                                    ("added", "AddedActiveSkillTypes"))},
                      "constants": {stats[i]: v for i, v in zip(s["ConstantStats"], s["ConstantStatsValues"])}, "levels": levels}
    return out


def _own(t, stats, files, base, row):
    """The `HIT` stats of a monster's own."""
    own = minion_monsters.ot_stats(files, minion_monsters._object(row, files)) or {}
    own = {k: v for k, v in own.items() if base.get(k) != v}
    for m in [m for c in minion_monsters.MOD_COLUMNS for m in row[c]]:
        for stat, value in minion_monsters._mod_stats(t["Mods"][m], stats):
            own[stat] = own[stat] + value if isinstance(own.get(stat), int) and isinstance(value, int) else value
    return [[k, v] for k, v in sorted(own.items()) if k in HIT]


def build(t, files, texts, binary):
    """The snapshot body. files: `minion_monsters.read_ot`; texts, binary: readers of a list of paths, each giving {path: text or bytes, None when absent}."""
    stats, rows = [r["Id"] for r in t["Stats"]], t["MonsterVarieties"]
    chosen = minion_monsters.wanted(t)
    effects, spells, ticks, raw = _effects(t, stats, {e for i in chosen for e in rows[i]["GrantedEffects"]})
    ids = [r["Id"] for r in t["GrantedEffects"]]
    base, owns, monsters, timed, set_off = minion_monsters.ot_stats(files, minion_monsters.BASE), {}, [], {}, []
    damaging = {e for e, k in enumerate(ids) if k in effects}
    fallback = {r["Id"]: None if r[FALLBACK] is None else t["Animation"][r[FALLBACK]]["Id"] for r in t["Animation"]}
    for i in chosen:
        r = rows[i]
        found = [ids[e] for e in r["GrantedEffects"] if ids[e] in effects]
        own = _own(t, stats, files, base, r)
        owns.setdefault(content_hash(own), (len(owns), own))
        tail = r["Id"].removeprefix(ROOT_ID)
        no_ai = int(("/" + (r["AISFile"] or "")).lower().endswith(minion_effects.NO_AI))
        monsters.append([tail, found, owns[content_hash(own)][0], no_ai])
        for e in found:
            if ANIMATION in effects[e]["implicit"] and effects[e]["animation"] if e in spells or e in ticks else not r["AttackSpeed"]:
                timed.setdefault(i, []).append((tail, e, effects[e]["animation"] or "Melee"))
        if VARIETY_MARK in r["Id"]:
            continue
        for part, action, link in minion_triggers.ties(raw, r["GrantedEffects"], damaging, {e for e in r["GrantedEffects"] if LAST.search(ids[e])}):
            g = t["GrantedEffects"][action]
            set_off.append((tail, part, action, link))
            if ANIMATION in raw.of(action)[1] and g["Animation"] is not None and (tail, ids[action]) not in {x[:2] for x in timed.get(i, ())}:
                timed.setdefault(i, []).append((tail, ids[action], t["Animation"][g["Animation"]]["Id"]))
    acts = texts({rows[i]["ACTFiles"][0].lower() for i in timed})
    aos, todo = {}, {rows[i]["AOFiles"][0].lower() for i in timed}
    while todo:
        aos.update(texts(todo))
        todo = {u.lower().removesuffix(".ao") + ".ao" for x in todo if aos[x] for u in re.findall(r'^\s*extends\s+"([^"]+)"', aos[x], re.M)
                if u != "nothing"} - set(aos)
    rigs = {i: skeleton(aos.get, rows[i]["AOFiles"][0].lower()) for i in timed}
    table = {k: lengths(v) for k, v in binary({x for x in rigs.values() if x}).items() if v is not None}
    animations = []
    for i, wanted in sorted(timed.items()):
        for tail, e, name in wanted:
            seen = views(aos.get, rows[i]["AOFiles"][0].lower())
            found = [length(s, table.get(rigs[i], {}), seen) for s in named(acts[rows[i]["ACTFiles"][0].lower()] or "", name, fallback)]
            animations.append([tail, e, None if not found or None in found else round(sum(found) / len(found))])
    names = sorted({k for e in effects.values() for k in (*e["implicit"], *(c for c, _ in e["constants"]), *e["level_stats"]) if READ.search(k)})
    order, listed = {k: i for i, k in enumerate(names)}, {k: i for i, k in enumerate(sorted(effects))}
    rows_ = {k: ["".join(x[0] for x in TYPES if x in e["types"]), [order[x] for x in e["implicit"] if x in order], [[order[a], b] for a, b in e["constants"] if a in order],
                 e["base_multiplier"], [order.get(x, x) for x in e["level_stats"]], int(e["used"]), e["timing"]] for k, e in effects.items()}
    limit = next(r["BuffLimit"] for r in t["BuffDefinitions"] if r["Id"] == FLOCK_BUFF)
    return {"schema": SCHEMA, "stats": names, "effects": rows_, "spells": spells, "over_time": ticks, "own": [own for _, own in owns.values()],
            "monsters": [[tail, [listed[e] for e in found], own, no_ai] for tail, found, own, no_ai in monsters], "animations": animations, "flock_limit": limit,
            "set_off": _set_off(t, raw, ids, set_off, sorted(effects)),
            "monster_damage": [str(round(Fraction(r["Damage"]), 4)) for r in t["DefaultMonsterStats"]], "heals": _heals(t, stats), "users": _users(t, stats), "hollow_palm": [[r["GemLevel"], r["MinPhys"], r["MaxPhys"]] for r in t["FlatPhysicalDamageValues"]]}


def capture(install, tools):
    steam, versions, digest, raw = read_files(install, tools, (), TABLES)
    t, seen = raw["tables"], {}

    def read(paths, prefix=""):
        """Files in calls whose command line stays below the Windows limit."""
        todo, out = sorted(paths), {}
        while todo:
            chunk, size = [], 0
            while todo and size + len(todo[0]) + len(prefix) < CHUNK:
                size += len(todo[0]) + len(prefix) + 1
                chunk.append(todo.pop(0))
            got = read_files(install, tools, [prefix + p for p in chunk])
            if got[0] != steam:
                raise ValueError("Steam installation changed during extraction")
            seen.update({p: got[3]["files"].get(p) for p in chunk})
            found = got[3]["binary"] if prefix else got[3]["contents"]
            out.update({p: found.get(p) for p in chunk})
        return out

    if len({r["ScalingType"] for r in t["FlatPhysicalDamageValues"]}) != 1:
        raise ValueError("FlatPhysicalDamageValues holds more than the Hollow Palm's values")
    rows = [t["MonsterVarieties"][i] for i in minion_monsters.wanted(t)]
    files = minion_monsters.read_ot(read, [minion_monsters.BASE, *(r["BaseMonsterTypeIndex"].lower() + ".ot" for r in rows)])
    files = {**minion_monsters.read_ot(read, [p for p in (minion_monsters._object(r, files) for r in rows) if p not in files]), **files}
    body = build(t, files, read, lambda paths: {k: None if v is None else base64.b64decode(v) for k, v in read(paths, "bin:").items()})
    return {**body, "sources": {"steam_build": steam, "tools": versions, "schema_sha256": digest, "files": raw["files"], "bundles": raw["bundles"],
                                "object_files": [len(seen), content_hash(seen)]}}


@dataclass(frozen=True)
class SetOff:
    """What sets an effect off: the monster's action and how the client ties the two (`minion_triggers.LINKS`). spell: whether cast speed or attack speed
    changes its use time. timed: whether that is `ms` (None: an animation the files give no length for) or the monster's attack time. speed: the action's own
    multiplier of its speed, in percent; timing: its timing row."""

    action: str
    link: str
    spell: bool
    timed: bool
    ms: int | None
    speed: int
    timing: dict


@dataclass(frozen=True)
class Skills:
    effects: dict  # id -> `minion_stats.Effect`
    timing: dict  # id -> the timing row as `catalog.minion_model` has it
    spells: dict
    over_time: dict
    parts: frozenset  # effects without an animation: another one sets them off
    monsters: dict  # monster id -> its damaging effects in the client's order
    own: dict  # monster id -> ((stat, value), ...) of its own hits
    no_ai: tuple
    animations: dict  # (monster id, effect id) -> milliseconds, None when the client's files give none
    heals: dict  # healing effect -> ((monster level, life a minute), ...)
    users: dict
    hollow_palm: tuple
    flock_limit: int  # the most ravens a flock holds
    monster_damage: tuple  # the damage column of a monster that is no player's minion, from level 1
    set_off: dict  # (monster id, effect id) -> `SetOff`

    def extend(self, data, model):
        """(data, model) with the effects of the chosen monsters. What the two hold already wins; a player summoned variety keeps its effect
        list. `Variety.mods` are then the monster's `HIT` stats, its .ot file's included."""
        varieties = {k: replace(v, effects=v.effects or self.monsters[k], mods=self.own[k]) if k in self.monsters else v for k, v in data.varieties.items()}
        old = model["effects"]
        spells = {**self.spells, **old["spells"]}
        found = {**old, "spells": spells, "no_ai": sorted({*old["no_ai"], *self.no_ai}), "parts": self.parts - set(data.effects), "chosen": frozenset(self.effects) - set(data.effects), "animations": self.animations, "over_time": self.over_time, "set_off": self.set_off,
                 "summoned": frozenset(k for k, v in data.varieties.items() if v.effects)}
        return replace(data, varieties=varieties, effects={**self.effects, **data.effects}), {**model, "timing": {**self.timing, **model["timing"]}, "effects": found}


def load(snapshot, digest):
    if not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest:
        raise ValueError("invalid or stale minion skills snapshot")
    full = lambda tail: tail if tail.startswith("Metadata/") else ROOT_ID + tail  # noqa: E731
    plain = lambda own: tuple((k, tuple(v) if isinstance(v, list) else v) for k, v in own)  # noqa: E731
    effects, timing, names, ids = {}, {}, snapshot["stats"], sorted(snapshot["effects"])
    name = lambda x: names[x] if isinstance(x, int) else x  # noqa: E731
    row = lambda cast, cooldown, uses, speed, group: {"cast_ms": cast, "cooldown_ms": cooldown, "stored_uses": uses, "attack_speed_multiplier": speed, "group": group}  # noqa: E731
    for k, (types, implicit, constants, base, level_stats, _, times) in snapshot["effects"].items():
        effects[k] = Effect(k, tuple(x for x in TYPES if x[0] in types), 0, tuple(map(name, implicit)), tuple((name(a), b) for a, b in constants), base, tuple(map(name, level_stats)))
        timing[k] = row(*times)
    lasts, set_off = {(full(m), e): ms for m, e, ms in snapshot["animations"]}, {}
    for m, found in snapshot["set_off"]["monsters"]:
        for part, a, link in found:
            action, types, time, speed, times = snapshot["set_off"]["actions"][a]
            times = row(*times)
            ms = {0: 0, 1: times["cast_ms"], 2: lasts.get((full(m), action))}[time]
            set_off[full(m), ids[part]] = SetOff(action, minion_triggers.LINKS[link], "S" in types, bool(time), ms, speed, times)
    return Skills(effects, timing, snapshot["spells"], snapshot["over_time"], frozenset(k for k, e in snapshot["effects"].items() if not e[5]),
                  {full(m): tuple(ids[x] for x in e) for m, e, _, _ in snapshot["monsters"]}, {full(m): plain(snapshot["own"][o]) for m, _, o, _ in snapshot["monsters"]},
                  tuple(full(m) for m, _, _, n in snapshot["monsters"] if n), lasts,
                  {k: tuple(tuple(r) for r in v) for k, v in snapshot["heals"].items()}, snapshot["users"],
                  tuple(tuple(r) for r in snapshot["hollow_palm"]), snapshot["flock_limit"], tuple(Fraction(x) for x in snapshot["monster_damage"]), set_off)


def over_time(model, effect, level):
    """{type: damage a minute} of an effect at `level`, before modifiers."""
    e = model["effects"]["over_time"][effect]
    row = max((r for r in e["rows"] if r["level"] <= level), key=lambda r: r["level"], default=e["rows"][0])
    constants, rates = [Fraction(model["effects"]["constants"][k]) for k in minion_effects.CONSTANTS], [Fraction(x) for x in e["effectiveness"]]
    return {t: minion_effects.scaled(Fraction(v), rates, constants, level) for t, v in row["damage"].items()}


def animation_ms(model, variety, effect):
    """The length of the animation of a monster's effect in milliseconds, None without one."""
    return model["effects"].get("animations", {}).get((variety, effect))


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snapshot, separators=(",", ":"), sort_keys=True), encoding="utf-8", newline="\n")
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
