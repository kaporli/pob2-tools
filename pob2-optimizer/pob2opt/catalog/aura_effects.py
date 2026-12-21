"""What auras, heralds and persistent buffs grant once reserved, read from the client (#351, opt-in).

The snapshot holds three things the buff layer (`catalog.skill_buffs`, `combat.buffs`) does not:

* `granted`: per buff skill, for a skill stat that sets what its buff grants (`base_skill_buff_<X>_to_apply`, `base_skill_aura_buff_<X>_to_apply`,
  `skill_buff_grants_<X>`, `<X>_to_grant`), the stat its own buff grants. The client has no table that names either link (searched:
  `BuffDefinitions` has no skill column and no table refers to its rows but `BuffTemplates` (monster auras) and its own `BuffVisual`;
  `GrantedEffects`, `GrantedEffectStatSets`, `GrantedEffectStatSetsPerLevel` and `ActiveSkills` have no buff column). Model choice, recorded in
  docs/specs/aura-effects.md: the skill's own buff row is the `BuffDefinitions` row whose `Name`, without a "[DNT] " prefix and an " Aura"
  suffix, is the skill's displayed name (Purity of Fire: "Purity of Fire Aura", `player_aura_fire_resist`); the granted stat is `base_<X>` or
  `<X>`, whichever that row lists in `Stats` or `GrantedStats` (none or both: no link). Discipline:
  `base_skill_buff_total_maximum_energy_shield_+_to_apply` grants `base_total_maximum_energy_shield_+` of `player_aura_energy_shield`.
* `presence`: the base radius of Presence from `KeywordPopups` Presence ("By default this has a 4 metre radius"), and the stats that
  change it (`presence_area_+%`, "increased Presence Area of Effect"; `unique_double_presence_radius`, "Presence Radius is doubled").
* `quality`: the reservation stats a gem's quality gives its skill (`GrantedEffectQualityStats`: `Stats` and `StatsValuesPermille`,
  permille per quality point; the `AltStats` need a Thaumaturgy stat and are not kept). Blasphemy, the banners, Archmage and others:
  `base_reservation_efficiency_+%` 500 (10% at 20 quality); Ghost Dance 1000.
* `popups`: the `KeywordPopups` text of BuffMagnitude, Aura and Presence (the words the model choices cite).

`combat.aura_effects` turns the buff layer's rows and these links into inputs of the defence, recovery and condition models.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from . import stat_text

SCHEMA = "catalog.aura_effects/2"
TABLES = (("Stats", ("Id",)),
          ("BuffDefinitions", ("Id", "Name", "Stats", "GrantedStats")),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets", "ActiveSkill")),
          ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "AdditionalStats")),
          ("ActiveSkills", ("Id", "DisplayedName")),
          ("GrantedEffectQualityStats", ("GrantedEffect", "Stats", "StatsValuesPermille")),
          ("KeywordPopups", ("Id", "Definition")))
POPUPS = ("BuffMagnitude", "Aura", "Presence")
PRESENCE_AREA = "presence_area_+%"
PRESENCE_DOUBLE = "unique_double_presence_radius"
# The client's naming of a skill stat that carries what its buff grants. The derived `skill_aura_buff_<X>_magnitude_to_apply` stats are the
# client's own result of the magnitude step (no skill or support holds them) and are not links.
_GRANT = (re.compile(r"^base_skill_(?:aura_)?buff_(?P<id>.+)_to_apply$"),
          re.compile(r"^skill_buff_grants_(?P<id>.+)$"),
          re.compile(r"^(?P<id>(?!.*_magnitude_).+)_to_grant$"))


def _refs(v, names):
    return [names[x] for x in v or () if isinstance(x, int) and 0 <= x < len(names)]


def own_name(name):
    """The skill name a buff definition's `Name` stands for: without a "[DNT] " prefix and an " Aura" suffix, case folded."""
    n = re.sub(r"^\[DNT[^\]]*\]\s*", "", name or "").strip()
    return re.sub(r"\s+Aura$", "", n).casefold()


def granted_links(t, stat_ids):
    """{granted effect: {skill stat: {"granted": stat, "buff": buff definition id}}} of every active granted effect whose stat sets hold a
    stat of the naming and whose own buff row (by name) lists `base_<X>` or `<X>`. `stat_ids` is the `Stats` column in row order."""
    by_name = {}
    for b in t["BuffDefinitions"]:
        if b.get("Name"):
            by_name.setdefault(own_name(b["Name"]), []).append(b)
    sets, per = t["GrantedEffectStatSets"], {}
    for r in t["GrantedEffectStatSetsPerLevel"]:
        per.setdefault(r["StatSet"], set()).update(_refs(r["AdditionalStats"], stat_ids))
    active = t["ActiveSkills"]
    out = {}
    for e in t["GrantedEffects"]:
        ref = e["ActiveSkill"]
        if e["IsSupport"] or not isinstance(ref, int) or not 0 <= ref < len(active):
            continue
        buffs = by_name.get(own_name(active[ref]["DisplayedName"]), [])
        if not buffs:
            continue
        stats = set()
        for sref in [e["StatSet"]] + list(e["AdditionalStatSets"] or ()):
            if isinstance(sref, int) and 0 <= sref < len(sets):
                stats.update(_refs(sets[sref]["ImplicitStats"], stat_ids) + _refs(sets[sref]["ConstantStats"], stat_ids))
                stats.update(per.get(sref, ()))
        got = {}
        for st in sorted(stats):
            m = next((rx.match(st) for rx in _GRANT if rx.match(st)), None)
            if not m:
                continue
            for b in buffs:
                listed = set(_refs(b.get("Stats"), stat_ids)) | set(_refs(b.get("GrantedStats"), stat_ids))
                hits = [c for c in ("base_" + m["id"], m["id"]) if c in listed and c != st]
                if len(hits) == 1:
                    got[st] = {"granted": hits[0], "buff": b["Id"]}
                    break
        if got:
            out[e["Id"]] = got
    return dict(sorted(out.items()))


QUALITY_STATS = ("base_reservation_efficiency_+%", "base_spirit_reservation_efficiency_+%", "reservation_efficiency_+%",
                 "spirit_reservation_efficiency_+%")


def quality_table(t, stat_ids):
    """{granted effect: [(stat, permille per quality point)]} of the reservation stats of `GrantedEffectQualityStats`."""
    effects = [r["Id"] for r in t["GrantedEffects"]]
    out = {}
    for r in t["GrantedEffectQualityStats"]:
        ref = r["GrantedEffect"]
        if not isinstance(ref, int) or not 0 <= ref < len(effects):
            continue
        got = [[stat_ids[s], v] for s, v in zip(r["Stats"] or (), r["StatsValuesPermille"] or ())
               if isinstance(s, int) and 0 <= s < len(stat_ids) and stat_ids[s] in QUALITY_STATS and v]
        if got:
            out[effects[ref]] = got
    return dict(sorted(out.items()))


def presence_metres(popups):
    text = stat_text.clean(popups["Presence"]).replace("\r", " ")
    m = re.search(r"has a (\d+) metre radius", text)
    if not m:
        raise ValueError("the Presence popup is not the recorded wording")
    return int(m[1])


def build(t):
    """The snapshot body from decoded tables (pure; `capture` reads them)."""
    stats = [r["Id"] for r in t["Stats"]]
    for s in (PRESENCE_AREA, PRESENCE_DOUBLE):
        if s not in set(stats):
            raise ValueError(f"stat missing from the client: {s}")
    popups = {r["Id"]: r["Definition"] for r in t["KeywordPopups"] if r["Id"] in POPUPS}
    if set(popups) != set(POPUPS):
        raise ValueError(f"keyword popups missing from the client: {sorted(set(POPUPS) - set(popups))}")
    links = granted_links(t, stats)
    if not links:
        raise ValueError("no buff stat links in the client tables")
    return {"schema": SCHEMA, "granted": links, "quality": quality_table(t, stats),
            "presence": {"metres": presence_metres(popups), "area_stat": PRESENCE_AREA, "double_stat": PRESENCE_DOUBLE,
                         "source": "KeywordPopups.Presence"},
            "popups": {k: popups[k] for k in POPUPS}}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (), TABLES)
    body = build(raw["tables"])
    body["sources"] = {"steam_build": build_id, "tools": versions, "schema_sha256": digest, "files": raw["files"],
                       "bundles": raw["bundles"]}
    return body


def load(snapshot, digest):
    """The snapshot itself; a changed or hand-edited one is refused."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("granted"), dict) or not isinstance(snapshot.get("presence"), dict)):
        raise ValueError("invalid or stale aura effects snapshot")
    return snapshot
