"""Level and base values of granted and triggered skills (#313, opt-in).

A skill a node, an item or a gem grants has no gem of its own to level, so its level comes from the source and the character:

1. ceiling: a node or base item grants the natural maximum of its gem (the rows of `ItemExperiencePerLevel`, 20 for most); an
   item modifier grants the level its modifier states (the client value, `source_level` overrides it, see
   `catalog.granted_skills`);
2. base level: the highest gem level at or below the ceiling whose player level requirement (`ItemExperiencePerLevel`) the character
   meets. This clamp has no client text behind it. It is confirmed by the test oracle only (docs/specs/granted-skill-level.md), and for item grants it is off unless
   `item_gate=True` (the stated level then stands);
3. plus the level stats that name the skill (or its gem). Every level-modifier stat id of the build is classified from the client
   (`catalog.granted_skills.classify_level_stats`): `global` stats by the skill types and attribute requirement their text names,
   `per_gem` stats by `SkillGems.GlobalSkillLevelStat`. A stat the client does not let us classify, or that depends on other
   supports, refuses the build; `local_*` stats modify sockets of the item and are listed as skipped, not applied. The level
   stats of the supports linked to the skill come last; a support the client's type lists do not allow on the skill refuses.
   The result must be a level the client has.

A skill granted next to another (`role` "additional": the Herald's explosion skill) has no level of its own: the level belongs to
the gem, so it takes the level of the primary skill, level stats and supports included. The client writes the same convention for
skills that follow their gem ("Effect scaled with the Level of the Gem this is Socketed into",
`ItemDisplaySkillGemLevelIsCopyingGemLevelFromParent`); a stat such as `herald_skill_gem_level_+` is worded for gems ("all Herald
Skill Gems"), so it reaches the explosion skill although that skill does not have the Herald type. Supports are checked against the
primary skill's types (they are socketed to the gem's primary skill); the explosion skill is not checked again.

The hit and timed models read the result as the skill's level: `scored_build` makes a `Build` for the granted skill (so the
whole-build score, hit and timed rows all run at that level) and `hit_request` / `timed_request` make the replay requests.
Base values per level come from `catalog.granted_skills.base_values`. Nothing here changes the default scoring.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from ..catalog import granted_skills as gs
from .support_eligibility import matches


@dataclass(frozen=True)
class GrantedSkill:
    effect_id: str
    source: str
    role: str  # "primary" or "additional"
    level: int  # the level the models run at (base_level + bonus)
    base_level: int  # from the source and the character
    bonus: int  # level stats applied
    ceiling: int | None  # the source's ceiling: natural maximum, or the stated level of an item
    limited_by: str  # "character" (a level up to the ceiling needs more player level), "ceiling", or "stated" (ungated item level)
    required_level: int | None  # player level the base level needs
    bonus_rows: tuple = ()  # (origin, stat id, value) of each bonus
    skipped_rows: tuple = ()  # (origin, stat id, why) of level stats listed and not applied

    def as_dict(self):
        return {**self.__dict__, "bonus_rows": [list(r) for r in self.bonus_rows],
                "skipped_rows": [list(r) for r in self.skipped_rows]}

    def base_values(self, snapshot, part=1):
        return gs.base_values(snapshot, self.effect_id, self.level, part)

    def hit_request(self, **kw):
        """`HitRequest` of the skill at its level (target "target", at 0); `kw` are the other HitRequest fields."""
        from .damage_replay import HitRequest
        return HitRequest(kw.pop("at_us", 0), self.effect_id, self.level, kw.pop("target", "target"), **kw)

    def timed_request(self, action, kind, **kw):
        """`TimedRequest` of the skill at its level."""
        from .timed_replay import TimedRequest
        return TimedRequest(action, self.level, kind, **kw)

    def scored_build(self, build, supports=None):
        """`build` with this skill as the main skill at its level (and the supports given, default none: the build's supports
        belong to its own main skill)."""
        return replace(build, skill=self.effect_id, skill_level=self.level, level_granted=True,
                       supports=tuple(supports) if supports is not None else ())


def _applies(snapshot, stat, effect_id):
    """True / False, or raises: does the level stat apply to the effect (a classified global or per-gem stat)."""
    stats = snapshot["level_stats"]
    entry = snapshot["effects"][effect_id]
    if stat in stats["global"]:
        g = stats["global"][stat]
        return all(t in entry["types"] for t in g["types"]) and (g["requires"] is None or g["requires"] in entry["requires"])
    return effect_id in stats["per_gem"][stat]["effects"]


def level_bonus(snapshot, effect_id, stats=()):
    """((origin, stat id, value) applied, (origin, stat id, why) skipped) of the build's level stats for an effect. `stats` are
    (origin, stat id, value) of the build's nodes and items (`combat.mana_model.raw_stats`). A stat id that reads as a level modifier
    and is unclassified, or depends on other supports, refuses. Other stat ids are not level modifiers and are not looked at."""
    classes = snapshot["level_stats"]
    applied, skipped = [], []
    for origin, stat, value in stats:
        if not gs.LEVEL_STAT.search(stat):
            continue
        if stat in classes["global"] or stat in classes["per_gem"]:
            if type(value) is not int:
                raise ValueError(f"{origin}: level stat value must be an int")
            if _applies(snapshot, stat, effect_id):
                applied.append((origin, stat, value))
        elif stat in classes["socketed"]:
            skipped.append((origin, stat, "modifies the gems socketed in its item"))
        elif stat in classes["support"] or stat in classes["conditional"]:
            raise ValueError(f"{origin}: {stat} is a support stat, not a build modifier")
        elif stat in classes["unclassified"]:
            raise ValueError(f"{origin}: level stat {stat} cannot be classified from the client "
                             f"({classes['unclassified'][stat]['reason']})")
        else:
            raise ValueError(f"{origin}: level stat {stat} is not in the snapshot")
    return tuple(applied), tuple(skipped)


def support_bonus(snapshot, effect_id, supports=()):
    """[(origin, stat id, value)] the supports linked to a skill add to its level. A support adds its level stat only when the
    client's type lists allow it on the skill: its excluded list must not match the skill's types and its allowed list must; a
    support that does not fit refuses. A support level stat that depends on the other supports refuses."""
    types = set(snapshot["effects"][effect_id]["types"])
    classes = snapshot["level_stats"]
    applied = []
    for support, level in supports:
        s = snapshot["effects"].get(support)
        if s is None or not s["support"]:
            raise ValueError(f"unknown support {support!r}")
        part = s["parts"][0]
        row = part["levels"].get(str(level))
        if row is None:
            raise ValueError(f"{support}: no gem level {level}")
        if (s["excluded"] and matches(s["excluded"], types)) or (s["allowed"] and not matches(s["allowed"], types)):
            raise ValueError(f"{support} cannot support {effect_id} (the client's allowed and excluded types)")
        for stat, value in {**part["constants"], **row["additional"]}.items():
            if stat in classes["conditional"]:
                raise ValueError(f"{support}: {stat} depends on the other supports, which is not modelled")
            if stat in classes["support"]:
                applied.append((f"support:{support}", stat, value))
    return tuple(applied)


def _base_level(snapshot, effect_id, character_level, ceiling, gate):
    entry = snapshot["effects"][effect_id]
    levels = [lv for lv in entry["levels"] if lv <= ceiling]
    if not levels:
        raise ValueError(f"{effect_id}: the client has no level at or below {ceiling}")
    if not gate:
        if ceiling not in entry["levels"]:
            raise ValueError(f"{effect_id}: no gem level {ceiling}")
        return ceiling, "stated"
    allowed = [lv for lv in levels if (gs.required(snapshot, effect_id, lv) or 0) <= character_level]
    if not allowed:
        raise ValueError(f"{effect_id}: character level {character_level} meets no gem level requirement "
                         f"(lowest needs {gs.required(snapshot, effect_id, levels[0])})")
    level = max(allowed)
    return level, "character" if level < max(levels) else "ceiling"


def resolve(snapshot, source, character_level, *, source_level=None, stats=(), supports=(), item_gate=False):
    """Every skill a source grants, with its level. source: "node/<graph id>", "mod/<mod id>" or "base/<base item id>".
    source_level: overrides the level a "mod/" grant states in the client (the mod's value); needed only when the client states none;
    refused for the others. item_gate: also limit the stated
    level of an item grant by the character's level (the clamp the test oracle shows; no client text states it).
    Refused: an unknown source, a mod grant with no level in the client and no source_level, a character below every level requirement, a level stat that
    cannot be classified, a support that does not fit the skill, a final level the client lacks."""
    if type(character_level) is not int or character_level < 1:
        raise ValueError("character_level must be a positive int")
    grants = gs.grants_of(snapshot, source)
    if not grants:
        raise ValueError(f"{source}: grants no skill in the client")
    out = []
    for grant in grants:
        item = grant["kind"] in ("mod", "display_mod")
        if item:
            if source_level is not None and (type(source_level) is not int or source_level < 1):
                raise ValueError("source_level must be a positive int")
            stated = source_level if source_level is not None else grant.get("level")
            if stated is None:
                raise ValueError(f"{source}: the client states no level for this grant; pass source_level")
        elif source_level is not None:
            raise ValueError(f"{source}: a {grant['kind']} grant has no stated level")
        primaries = [x["effect_id"] for x in grant["effects"] if x["role"] == "primary"]
        if len(primaries) != 1 and any(x["role"] == "additional" for x in grant["effects"]):
            raise ValueError(f"{source}: several primary effects, additional effect level unknown")
        base = {}
        for x in grant["effects"]:
            if x["role"] == "primary":
                eid = x["effect_id"]
                base[eid] = _base_level(snapshot, eid, character_level, stated if item else gs.natural_max(snapshot, eid),
                                        item_gate or not item)
        made = {}
        for x in grant["effects"]:
            eid, role = x["effect_id"], x["role"]
            if role == "additional":
                continue
            level, why = base[eid]
            if level not in snapshot["effects"][eid]["levels"]:
                raise ValueError(f"{eid}: no gem level {level}")
            rows, skipped = level_bonus(snapshot, eid, stats)
            sup = support_bonus(snapshot, eid, supports)
            rows += sup
            final = level + sum(v for _, _, v in rows)
            if final not in snapshot["effects"][eid]["levels"]:
                raise ValueError(f"{eid}: level {final} is not in the client")
            ceiling = stated if item else gs.natural_max(snapshot, eid)
            made[eid] = GrantedSkill(eid, source, role, final, level, final - level, ceiling, why,
                                     gs.required(snapshot, eid, level), rows, skipped)
        for x in grant["effects"]:
            eid = x["effect_id"]
            if x["role"] == "additional":
                # The level belongs to the gem: the effect it carries takes the primary effect's level, bonuses included.
                parent = made[primaries[0]]
                if parent.level not in snapshot["effects"][eid]["levels"]:
                    raise ValueError(f"{eid}: no gem level {parent.level}")
                out.append(replace(parent, effect_id=eid, role="additional",
                                   required_level=gs.required(snapshot, eid, parent.base_level)))
            else:
                out.append(made[eid])
    return tuple(out)


def level_of(snapshot, effect_id, source, character_level, **kw):
    """The `GrantedSkill` of one effect a source grants (see `resolve`)."""
    found = [g for g in resolve(snapshot, source, character_level, **kw) if g.effect_id == effect_id]
    if not found:
        raise ValueError(f"{source}: does not grant {effect_id}")
    return found[0]


def for_build(snapshot, scorer, build, source, *, source_level=None, supports=(), item_gate=False):
    """`resolve` with the level stats read off the build's own nodes and items through the scorer's tables, at the build's level."""
    from .mana_model import raw_stats
    stats = raw_stats(scorer.passives, scorer.gear, tuple(build.nodes), tuple(build.items), character=build.class_name,
                      ascendancy=build.ascendancy)
    return resolve(snapshot, source, build.level, source_level=source_level, stats=stats, supports=supports,
                   item_gate=item_gate)
