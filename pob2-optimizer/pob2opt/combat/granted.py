"""Level and base values of granted and triggered skills (#313, opt-in).

A skill a node, an item or a gem grants has no gem of its own to level, so its level comes from the source and the character:

1. ceiling: a node or base item grants the natural maximum of its gem (the rows of `ItemExperiencePerLevel`, 20 for most); an item modifier grants the level the item states
   (`source_level`, an input: the client tables hold none, see `catalog.granted_skills`);
2. the highest gem level at or below the ceiling whose player level requirement (`ItemExperiencePerLevel`) the character meets;
3. plus the level stats that name the skill: `chaos_skill_gem_level_+` and the other `GLOBAL_LEVEL` stats of the build's nodes
   and items, and the level stats of the supports linked to the skill. The result must be a level the client has.

A skill granted next to another (`role` "additional": the Herald's explosion skill) takes the level the primary skill resolved
to before the bonuses and then its own bonuses by its own skill types.

The hit and timed models read the result as the skill's level: `scored_build` makes a `Build` for the granted skill (so the
whole-build score, hit and timed rows all run at that level) and `hit_request` / `timed_request` make the replay requests.
Base values per level come from `catalog.granted_skills.base_values`. Nothing here changes the default scoring.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from ..catalog import granted_skills as gs


@dataclass(frozen=True)
class GrantedSkill:
    effect_id: str
    source: str
    role: str  # "primary" or "additional"
    level: int  # the level the models run at (base_level + bonus)
    base_level: int  # from the source and the character
    bonus: int  # level stats applied
    ceiling: int | None  # the source's stated level; None when the source states none
    limited_by: str  # "character" (a level up to the source's needs more player level), "ceiling" (the source's ceiling: natural maximum or stated level)
    required_level: int | None  # player level the base level needs
    bonus_rows: tuple = ()  # (origin, stat id, value) of each bonus

    def as_dict(self):
        return {**self.__dict__, "bonus_rows": [list(r) for r in self.bonus_rows]}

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
        return replace(build, skill=self.effect_id, skill_level=self.level,
                       supports=tuple(supports) if supports is not None else ())


def _matches(types, wanted):
    return not wanted or any(t in types for t in wanted)


def bonus_rows(snapshot, effect_id, stats=(), supports=()):
    """[(origin, stat id, value)] of the level stats that apply to an effect: `stats` are (origin, stat id, value) of the build's
    nodes and items (`combat.mana_model.raw_stats`); `supports` are (support effect id, support level) linked to the skill. A
    stat outside `GLOBAL_LEVEL` is ignored; a support with no level stat adds nothing."""
    entry = snapshot["effects"][effect_id]
    types = set(entry["types"])
    out = []
    for origin, stat, value in stats:
        wanted = snapshot["global_level_stats"].get(stat)
        if wanted is not None and _matches(types, wanted):
            if type(value) is not int:
                raise ValueError(f"{origin}: level stat value must be an int")
            out.append((origin, stat, value))
    for support, level in supports:
        s = snapshot["effects"].get(support)
        if s is None or not s["support"]:
            raise ValueError(f"unknown support {support!r}")
        part = s["parts"][0]
        row = part["levels"].get(str(level))
        if row is None:
            raise ValueError(f"{support}: no gem level {level}")
        for stat, value in {**part["constants"], **row["additional"]}.items():
            wanted = snapshot["support_level_stats"].get(stat)
            if wanted is not None and _matches(types, wanted):
                out.append((f"support:{support}", stat, value))
    return tuple(out)


def _base_level(snapshot, effect_id, character_level, ceiling):
    entry = snapshot["effects"][effect_id]
    levels = [lv for lv in entry["levels"] if ceiling is None or lv <= ceiling]
    if not levels:
        raise ValueError(f"{effect_id}: the client has no level at or below {ceiling}")
    allowed = [lv for lv in levels if (gs.required(snapshot, effect_id, lv) or 0) <= character_level]
    if not allowed:
        raise ValueError(f"{effect_id}: character level {character_level} meets no gem level requirement "
                         f"(lowest needs {gs.required(snapshot, effect_id, levels[0])})")
    level = max(allowed)
    why = "character" if level < max(levels) else "ceiling"
    return level, why


def resolve(snapshot, source, character_level, *, source_level=None, stats=(), supports=()):
    """Every skill a source grants, with its level. source: "node/<graph id>", "mod/<mod id>" or "base/<base item id>".
    source_level: the level an item states; required for "mod/" sources, refused for the others.
    Refused: an unknown source, a mod grant without a stated level, a character below every level requirement, a final level
    the client lacks."""
    if type(character_level) is not int or character_level < 1:
        raise ValueError("character_level must be a positive int")
    grants = gs.grants_of(snapshot, source)
    if not grants:
        raise ValueError(f"{source}: grants no skill in the client")
    out = []
    for grant in grants:
        if grant["kind"] in ("mod", "display_mod"):
            if source_level is None:
                raise ValueError(f"{source}: the client states no level for an item grant; pass source_level")
            if type(source_level) is not int or source_level < 1:
                raise ValueError("source_level must be a positive int")
            ceiling = source_level
        else:
            if source_level is not None:
                raise ValueError(f"{source}: a {grant['kind']} grant has no stated level")
            ceiling = None
        base = {}
        for item in grant["effects"]:
            eid = item["effect_id"]
            if item["role"] == "primary":
                base[eid] = _base_level(snapshot, eid, character_level, ceiling if ceiling is not None else
                                        gs.natural_max(snapshot, eid))
        # An additional effect follows the primary effect of its gem, so a gem row with several primaries is refused.
        primaries = [x["effect_id"] for x in grant["effects"] if x["role"] == "primary"]
        if len(primaries) != 1 and any(x["role"] == "additional" for x in grant["effects"]):
            raise ValueError(f"{source}: several primary effects, additional effect level unknown")
        for item in grant["effects"]:
            eid, role = item["effect_id"], item["role"]
            level, why = base[primaries[0]] if role == "additional" else base[eid]
            if eid not in snapshot["effects"] or level not in snapshot["effects"][eid]["levels"]:
                raise ValueError(f"{eid}: no gem level {level}")
            rows = bonus_rows(snapshot, eid, stats, supports)
            bonus = sum(v for _, _, v in rows)
            final = level + bonus
            if final not in snapshot["effects"][eid]["levels"]:
                raise ValueError(f"{eid}: level {final} is not in the client")
            out.append(GrantedSkill(eid, source, role, final, level, bonus, ceiling, why,
                                    gs.required(snapshot, eid, level), rows))
    return tuple(out)


def level_of(snapshot, effect_id, source, character_level, **kw):
    """The `GrantedSkill` of one effect a source grants (see `resolve`)."""
    found = [g for g in resolve(snapshot, source, character_level, **kw) if g.effect_id == effect_id]
    if not found:
        raise ValueError(f"{source}: does not grant {effect_id}")
    return found[0]


def for_build(snapshot, scorer, build, source, *, source_level=None, supports=()):
    """`resolve` with the level stats read off the build's own nodes and items through the scorer's tables, at the build's level."""
    from .mana_model import raw_stats
    stats = raw_stats(scorer.passives, scorer.gear, tuple(build.nodes), tuple(build.items), character=build.class_name,
                      ascendancy=build.ascendancy)
    return resolve(snapshot, source, build.level, source_level=source_level, stats=stats, supports=supports)
