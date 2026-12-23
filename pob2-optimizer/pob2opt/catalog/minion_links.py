"""Which monster variety a player summon skill creates, as far as the client files say (#356, #330).

The server spawns the minion and the client receives its stats, but the client names the minion of most summon skills in its art tables.
The rules, in the order they are tried:

* `variety_hash`: the stat `spectre_monster_variety_hash` of a skill is the `MonsterVarieties.HASH16` of its variety. The executable
  looks it up that way (16 bit value, table `Data/Balance/MonsterVarieties.dat`, function 0x21b11a0). 5 skills.
* `display_type`: the stat `display_minion_monster_type` is the key of `DisplayMinionMonsterType`. Only value 31 has a row (Summon
  Ancestral Warrior). The executable (function 0x276d310) uses it to show the minion's life on the skill panel and returns 0 for a value
  with no row, so values 1, 2, 8 and 20 are display groups, not varieties.
* `character_class`: a minion type named like a `Characters` column (`DeadRinger`, `Clone`, `MirageWarrior`) takes the variety in that
  column for the player's class. The class is declared.
* `spectre_override`: a spectre of a declared monster is the `SpectreOverrides.Spectre` of that monster when it has a row, else the
  monster itself. The monster is declared.
* `art_variation`: `SkillArtVariations` holds the art of a skill's minions as rows of `MonsterVarietiesArtVariations`, and the first
  variety of the base row is the minion without a cosmetic (`minion_stats.linked_varieties`). The executable finds the row by the skill's
  `skill_art_variation` (0 without a cosmetic; functions 0x1c0f5a0, 0x1c22e50, 0x22fb020, 0x21c7a60). Skills whose displayed name is
  marked `[DNT]` are left out: their art row is a placeholder.

Every other skill (any monster, or no art row) is unresolved and its variety stays declared. Tables read but not wired, with the reason, are in `NOT_WIRED`.
Snapshot `catalog.minion_links/2`. See docs/specs/minions.md.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..chayula.client import read_files
from ..domain.identity import content_hash
from .minion_stats import ART_TABLES, CLASS_TYPES, MINION_TYPES, linked_varieties

SCHEMA = "catalog.minion_links/2"
CHARACTER_COLUMNS = tuple(sorted(CLASS_TYPES))
SUMMON_TYPES = frozenset({"CreatesMinion", "Companion", "CreatesShades"})
TABLES = (
    ("Stats", ("Id",)),
    ("MinionType", ("Id",)),
    ("ActiveSkillType", ("Id",)),
    ("ActiveSkills", ("Id", "ActiveSkillTypes", "SkillTotemId", "DisplayedName")),
    *ART_TABLES,
    ("SkillGems", ("GemEffects",)),
    ("GemEffects", ("Id", "GrantedEffect")),
    ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets", "ActiveSkill", "MinionType")),
    ("GrantedEffectStatSets", ("Id", "ConstantStats", "ConstantStatsValues")),
    ("MonsterVarieties", ("Id", "HASH16")),
    ("DisplayMinionMonsterType", ("Id", "MonsterVarietiesKey")),
    ("MercenaryCompanionVarieties", ("Id", "MonsterVariety")),
    ("SkillTotemVariations", ("SkillTotemsKey", "TotemSkinId", "MonsterVarietiesKey")),
    ("SpectreOverrides", ("Monster", "Spectre")),
    ("Characters", ("Id", "Name") + CHARACTER_COLUMNS),
)
# Client tables that name a variety near the summon skills and are not a skill to variety rule, with what each holds.
NOT_WIRED = {
    "MercenaryCompanionVarieties": "one row (Squire) to SummonedMercenaryCompanionClone, keyed by a number (45829) that matches no skill, "
                                   "variety or hash; the variety is not the Squire's player summoned one",
    "SkillTotemVariations": "totem skills (SkillTotemId of 11 active skills) to totem varieties by skin; none is a minion skill",
    "SummonedSpecificMonsters": "read by the executable with the stat alternate_minion (monster skills); 183 rows keyed by an unrelated Id",
    "MinionGemLevelScaling": "gem level to minion level only; no variety, no level dependent set",
    "GrantedEffects.MinionType": "the limit group of the minion; no MonsterVarieties column names it",
}


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    t = raw["tables"]
    stats = [r["Id"] for r in t["Stats"]]
    mtypes = [r["Id"] for r in t["MinionType"]]
    kinds = [r["Id"] for r in t["ActiveSkillType"]]
    varieties = t["MonsterVarieties"]
    vid = lambda i: None if i is None else varieties[i]["Id"]  # noqa: E731
    by_hash = {}
    for r in varieties:
        by_hash.setdefault(r["HASH16"], []).append(r["Id"])

    gems = {t["GemEffects"][e]["GrantedEffect"] for r in t["SkillGems"] for e in r["GemEffects"]}
    skills, linked = [], linked_varieties(t)
    for k, g in enumerate(t["GrantedEffects"]):
        if g["IsSupport"] or g["ActiveSkill"] is None:
            continue
        active = t["ActiveSkills"][g["ActiveSkill"]]
        types = sorted(kinds[x] for x in active["ActiveSkillTypes"])
        if not set(types) & MINION_TYPES:
            continue
        constants = {}
        for ref in [g["StatSet"]] + list(g["AdditionalStatSets"] or []):
            s = t["GrantedEffectStatSets"][ref]
            constants.update({stats[i]: v for i, v in zip(s["ConstantStats"], s["ConstantStatsValues"])})
        h = constants.get("spectre_monster_variety_hash")
        skills.append({"id": g["Id"], "minion_type": None if g["MinionType"] is None else mtypes[g["MinionType"]],
                       "summon": k in gems and bool(set(types) & SUMMON_TYPES),
                       "display_type": constants.get("display_minion_monster_type"),
                       "variety_hash": h, "hash_varieties": by_hash.get(h, []) if h is not None else [],
                       "totem_id": active["SkillTotemId"], "art_variety": vid(linked.get(k))})
    classes = {col: {r["Name"]: vid(r[col]) for r in t["Characters"]} for col in CHARACTER_COLUMNS}
    totems = {}
    for r in t["SkillTotemVariations"]:
        if r["MonsterVarietiesKey"] is not None:
            totems.setdefault(str(r["SkillTotemsKey"]), []).append([r["TotemSkinId"], vid(r["MonsterVarietiesKey"])])
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest, "files": raw["files"], "bundles": raw["bundles"]},
            "skills": skills,
            "display_types": [[r["Id"], vid(r["MonsterVarietiesKey"])] for r in t["DisplayMinionMonsterType"]],
            "classes": classes,
            "spectre_overrides": [[vid(r["Monster"]), vid(r["Spectre"])] for r in t["SpectreOverrides"]],
            "mercenary": [[r["Id"], vid(r["MonsterVariety"])] for r in t["MercenaryCompanionVarieties"]],
            "totems": totems, "not_wired": NOT_WIRED}


@dataclass(frozen=True)
class Link:
    variety: str
    rule: str  # declared, variety_hash, display_type, character_class, spectre_override or art_variation


@dataclass(frozen=True)
class SkillLink:
    id: str
    minion_type: str | None
    summon: bool  # the primary effect of a skill gem, with CreatesMinion, Companion or CreatesShades: the player summon skills
    display_type: int | None
    variety_hash: int | None
    hash_varieties: tuple
    art_variety: str | None


@dataclass(frozen=True)
class Links:
    skills: dict
    display_types: dict
    classes: dict  # column -> {class name: variety id}
    spectre_overrides: dict  # monster id -> spectre variety id (rows with a spectre)

    def skill(self, id):
        s = self.skills.get(id)
        if s is None:
            raise ValueError(f"unknown minion skill {id!r}")
        return s

    def rule_of(self, skill_id):
        """The rule that can resolve a skill, or None when the client has none for it (the variety is declared)."""
        s = self.skill(skill_id)
        if s.variety_hash is not None:
            return "variety_hash"
        if s.display_type in self.display_types:
            return "display_type"
        if s.minion_type in self.classes:
            return "character_class"
        if s.minion_type in ("SpectreMinion", "DominatedSpectre"):
            return "spectre_override"
        return "art_variation" if s.art_variety is not None else None

    def resolve(self, skill_id, *, declared=None, character_class=None, monster=None):
        """The variety a skill creates. `declared` is the override and wins. Raises ValueError when the client holds no rule and nothing
        is declared, or the rule needs a class or monster that was not given."""
        s = self.skill(skill_id)
        if declared is not None:
            return Link(declared, "declared")
        rule = self.rule_of(skill_id)
        if rule == "variety_hash":
            if len(s.hash_varieties) != 1:
                raise ValueError(f"{skill_id}: hash {s.variety_hash} matches {len(s.hash_varieties)} varieties")
            return Link(s.hash_varieties[0], rule)
        if rule == "display_type":
            return Link(self.display_types[s.display_type], rule)
        if rule == "character_class":
            if character_class is None:
                raise ValueError(f"{skill_id}: the variety depends on the character class, declare it")
            v = self.classes[s.minion_type].get(character_class)
            if v is None:
                raise ValueError(f"{skill_id}: no {s.minion_type} variety for class {character_class!r}")
            return Link(v, rule)
        if rule == "spectre_override":
            if monster is None:
                raise ValueError(f"{skill_id}: a spectre is the declared monster, declare it")
            return Link(self.spectre_overrides.get(monster, monster), rule)
        if rule == "art_variation":
            return Link(s.art_variety, rule)
        raise ValueError(f"{skill_id}: the client has no skill to variety link, declare the variety")

    def unresolved(self):
        """Player summon skills with no client rule."""
        return sorted(i for i, s in self.skills.items() if s.summon and self.rule_of(i) is None)


def load(snapshot, digest):
    if not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest:
        raise ValueError("invalid or stale minion links snapshot")
    skills = {s["id"]: SkillLink(s["id"], s["minion_type"], bool(s["summon"]), s["display_type"], s["variety_hash"],
                                 tuple(s["hash_varieties"]), s["art_variety"]) for s in snapshot["skills"]}
    return Links(skills, {k: v for k, v in snapshot["display_types"]},
                 {c: {n: v for n, v in m.items() if v is not None} for c, m in snapshot["classes"].items()},
                 {m: s for m, s in snapshot["spectre_overrides"] if s is not None})


if __name__ == "__main__":
    import argparse
    import json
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
