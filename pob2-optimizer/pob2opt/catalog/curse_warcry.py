"""Curse, mark and warcry skills read from the client (#368).

A curse skill is a granted effect whose active skill has the client type AppliesCurse, a mark one with the type Mark, a warcry one with the type Warcry
(`GrantedEffects`, `ActiveSkills`, `ActiveSkillType`). The snapshot keeps, per skill, its types, its cast time (`GrantedEffects.CastTime`,
milliseconds), and per gem level its stats (every stat set, `GrantedEffectStatSets`, `GrantedEffectStatSetsPerLevel`), its cooldown and
stored uses (`GrantedEffectsPerLevel`). For a warcry it keeps the kind of skill the warcry empowers, parsed from the English text of
`warcry_empowers_per_X_monster_power` in the skill's own description file ("Empowers one [Attack] per ...", "one [Slam]"). It keeps the
skills that carry `cannot_be_empowered_by_warcries`, a warcry's quality stats (thousandths of the value per quality percent), whether its text
empowers any Attack, and the final aftershock damage of the skills that state one, and parses these keyword texts (`KeywordPopups`): Warcry (what a
warcry empowers), Power (monster Power by rarity), Slow (less slow effect by rarity and the floor of a slowed monster's speed), Intimidate (damage taken and dealt),
CriticalWeakness (crit chance per stack, stacks, seconds) and Curse (how many curses one target can have).

`combat.curses`, `combat.marks`, `combat.self_curses` and `combat.warcries` read it. The arithmetic of curse duration, curse activation delay, warcry speed and the empowered
count is in the executable; those rules are written there with their addresses.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from . import client_stats, skill_buffs, stat_text

SCHEMA = "catalog.curse_warcry/4"  # 3: mark skills and the texts of `DEBUFFS`; 4: quality and `any_attack` of a warcry, `aftershock_final` (#329)
KINDS = ("AppliesCurse", "Mark", "Warcry")
POPUPS = ("Warcry", "Power", "Slow", "Intimidate", "CriticalWeakness", "Curse")
# Keyword text -> ((pattern, names of its numbers), ...). A text that no longer says this refuses the snapshot.
DEBUFFS = {"Intimidate": ((r"inflicts (\d+)% increased damage taken and (\d+)% reduced damage dealt", ("taken_percent", "dealt_less_percent")),),
           "CriticalWeakness": ((r"to have \+(\d+)% to .*?Chance, and can stack up to (\d+) times", ("total_crit_percent", "most")),
                                (r"each stack lasts for (\d+) seconds", ("seconds",)))}
RARITIES = ("normal", "magic", "rare", "unique")
AFTERSHOCK = "active_skill_aftershock_damage_+%_final"
EMPOWER_STAT = "warcry_empowers_per_X_monster_power"
NO_EMPOWER = "cannot_be_empowered_by_warcries"
TABLES = (("Stats", ("Id",)),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets", "ActiveSkill", "CastTime")),
          ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "Cooldown", "StoredUses")),
          ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats", "ConstantStatsValues")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "AdditionalStats", "AdditionalStatsValues", "FloatStats",
                                              "FloatStatsValues")),
          ("GrantedEffectQualityStats", ("GrantedEffect", "Stats", "StatsValuesPermille")),
          ("ActiveSkills", ("Id", "DisplayedName", "ActiveSkillTypes", "StatDescription", "Description")),
          ("ActiveSkillType", ("Id",)),
          ("KeywordPopups", ("Id", "Definition")))
GENERIC = "Data/StatDescriptions/skill_stat_descriptions.csd"


def _names(refs, names):
    return [names[r] for r in refs or () if isinstance(r, int) and 0 <= r < len(names)]


def _plain(text):
    return re.sub(r"\s+", " ", stat_text.clean(text).replace("\r", " ")).strip()


def power(popups):
    """{rarity: monster Power} from the Power keyword text ("Normal: 1 Magic: 2 Rare: 5 ... Unique monsters always have 20 Power")."""
    text = _plain(popups["Power"])
    m = re.search(r"Normal: (\d+) Magic: (\d+) Rare: (\d+) Unique monsters always have (\d+) Power", text)
    if not m:
        raise ValueError("the Power popup is not the recorded wording")
    return dict(zip(RARITIES, (int(x) for x in m.groups())))


def warcry_rule(popups):
    """What a warcry empowers by the Warcry keyword text: "count enemy Power within their area and Empower your subsequent Melee Attacks"."""
    text = _plain(popups["Warcry"])
    m = re.search(r"count enemy Power within their area and Empower your subsequent (\w+) Attacks", text)
    if not m:
        raise ValueError("the Warcry popup is not the recorded wording")
    return {"counts": "Power", "empowers": m[1]}


def slow(popups):
    """Less slow effect by rarity and the floor of a slowed monster's speed, from the Slow keyword text."""
    text = _plain(popups["Slow"])
    out = {}
    for r in RARITIES[1:]:
        m = re.search(rf"(\d+)% less Slow effect on {r.capitalize()} monsters", text)
        if not m:
            raise ValueError("the Slow popup is not the recorded wording")
        out[f"less_{r}_percent"] = int(m[1])
    m = re.search(r"cannot be slowed below (\d+)% of their base speed", text)
    if not m or "multiplicative" not in text:
        raise ValueError("the Slow popup is not the recorded wording")
    out["floor_percent_of_base_speed"] = int(m[1])
    return out


def debuffs(popups):
    """{keyword: {name: number}} of the texts in `DEBUFFS`."""
    out = {}
    for key, parts in DEBUFFS.items():
        text, got = _plain(popups[key]), {}
        for pattern, names in parts:
            m = re.search(pattern, text)
            if not m:
                raise ValueError(f"the {key} popup is not the recorded wording")
            got.update(zip(names, (int(x) for x in m.groups())))
        out[key] = got
    return out


def empowered_kind(entry):
    """The kind of skill a warcry empowers from the text of `warcry_empowers_per_X_monster_power` ("Empowers one [Attack] per ...")."""
    for v in entry["variants"]:
        if "table_only" in v["modes"]:
            continue
        m = re.search(r"Empowers one (\w+) per", stat_text.clean(v["text"]))
        if m:
            return m[1]
    raise ValueError("the empower text of the warcry is not the recorded wording")


def any_attack(description):
    """Whether the skill's own text says it empowers "subsequent Attacks" and not "subsequent Melee Attacks" (Whispers of the Damned)."""
    return bool(re.search(r"Empower\w* subsequent Attacks", _plain(description or "")))


def build(t, texts, popups):
    """The snapshot body from decoded tables `t`, {description file: {stat id: parsed entry}} and {popup id: definition}."""
    stats = [r["Id"] for r in t["Stats"]]
    types = [r["Id"] for r in t["ActiveSkillType"]]
    sets, by_set = t["GrantedEffectStatSets"], {}
    for r in t["GrantedEffectStatSetsPerLevel"]:
        by_set.setdefault(r["StatSet"], {})[r["GemLevel"]] = r
    per_level = {}
    for r in t["GrantedEffectsPerLevel"]:
        per_level.setdefault(r["GrantedEffect"], {})[r["Level"]] = r

    def merged(effect):
        """{level: {stat: value}} of every stat set of an effect, constants first."""
        refs = [r for r in [effect["StatSet"]] + list(effect["AdditionalStatSets"] or ()) if isinstance(r, int) and 0 <= r < len(sets)]
        const, levels = {}, {}
        for ref in refs:
            row = sets[ref]
            const.update({stats[s]: 1 for s in row["ImplicitStats"] or () if isinstance(s, int) and 0 <= s < len(stats)})
            const.update({stats[s]: v for s, v in zip(row["ConstantStats"], row["ConstantStatsValues"])})
            for lv, p in by_set.get(ref, {}).items():
                got = levels.setdefault(lv, {})
                got.update({stats[s]: v for s, v in zip(p["AdditionalStats"], p["AdditionalStatsValues"])})
                got.update({stats[s]: v for s, v in zip(p["FloatStats"], p["FloatStatsValues"])})
        return const, levels

    skills, blocked, aftershock = {}, [], {}
    quality = {r["GrantedEffect"]: {stats[s]: v for s, v in zip(r["Stats"], r["StatsValuesPermille"])} for r in t["GrantedEffectQualityStats"]}
    for i, effect in enumerate(t["GrantedEffects"]):
        ref = effect["ActiveSkill"]
        if effect["IsSupport"] or type(ref) is not int or not 0 <= ref < len(t["ActiveSkills"]):
            continue
        const, levels = merged(effect)
        if NO_EMPOWER in const or any(NO_EMPOWER in lv for lv in levels.values()):
            blocked.append(effect["Id"])
        if const.get(AFTERSHOCK):
            aftershock[effect["Id"]] = const[AFTERSHOCK]
        active = t["ActiveSkills"][ref]
        kinds = _names(active["ActiveSkillTypes"], types)
        if not set(kinds) & set(KINDS):
            continue
        lvls = {}
        for lv in sorted(set(levels) | set(per_level.get(i, {}))):
            row = per_level.get(i, {}).get(lv)
            lvls[str(lv)] = {"stats": {**const, **levels.get(lv, {})},
                             "cooldown_ms": row["Cooldown"] if row else 0, "stored_uses": row["StoredUses"] if row else 0}
        entry = {"name": active["DisplayedName"] or effect["Id"], "types": kinds, "cast_ms": effect["CastTime"],
                 "csd": active["StatDescription"], "levels": lvls}
        if "Warcry" in kinds:
            text = texts.get(active["StatDescription"], {}).get(EMPOWER_STAT) or texts.get(GENERIC, {}).get(EMPOWER_STAT)
            has = any(EMPOWER_STAT in v["stats"] for v in lvls.values())
            entry["empowers"] = empowered_kind(text) if has and text else None
            entry["any_attack"] = any_attack(active["Description"])
            entry["quality"] = quality.get(i, {})
        skills[effect["Id"]] = entry
    return {"schema": SCHEMA, "skills": dict(sorted(skills.items())), "cannot_be_empowered": sorted(blocked), "aftershock_final": dict(sorted(aftershock.items())),
            "warcry": warcry_rule(popups), "power": power(popups), "slow": slow(popups), "debuffs": debuffs(popups),
            "curse_limit": skill_buffs.curse_limit(popups),
            "popups": {k: popups[k] for k in POPUPS}}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (), TABLES)
    t = raw["tables"]
    types = [r["Id"] for r in t["ActiveSkillType"]]
    own = set()
    for effect in t["GrantedEffects"]:
        ref = effect["ActiveSkill"]
        if not effect["IsSupport"] and type(ref) is int and 0 <= ref < len(t["ActiveSkills"]):
            row = t["ActiveSkills"][ref]
            if "Warcry" in _names(row["ActiveSkillTypes"], types) and row["StatDescription"]:
                own.add(row["StatDescription"])
    paths = sorted(own | {GENERIC})
    build_id, versions, digest, raw2 = read_files(install, tools, paths, ())
    popups = {r["Id"]: r["Definition"] for r in t["KeywordPopups"] if r["Id"] in POPUPS}
    texts = {}
    for path in paths:
        content = raw2["contents"].get(path)
        if content is None:
            raise ValueError(f"{path} not found in the client")
        parsed = stat_text.parse_csd(client_stats.english(content))
        texts[path] = {s: e for s, e in parsed.items() if e is not None and s == EMPOWER_STAT}
    body = build(t, texts, popups)
    body["sources"] = {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                       "files": {**raw["files"], **raw2["files"]}, "bundles": {**raw["bundles"], **raw2["bundles"]}}
    return body


def load(snapshot, digest):
    """The snapshot itself; a changed or hand-edited one is refused."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("skills"), dict) or not snapshot["skills"]):
        raise ValueError("invalid or stale curse, mark and warcry snapshot")
    return snapshot
