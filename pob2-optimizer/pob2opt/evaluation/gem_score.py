"""Score a build with its gems at the level and quality the client gives them (#373, opt-in). Rule `gem-levels/1`.

`ClientScorer.score_gems` resolves the main skill, the buff skills and the persistent skills of a build with `combat.gem_levels`, then
scores the resolved build with the ordinary models: `resolve` returns that build, so every other `score_*` method can take it too. The
resolved level is final (`Build.level_final`): the round 3 level rows are not added to it a second time. Supports whose only stats are
level and quality stats leave the hit request once they are read. Nothing here changes the default scoring. See docs/specs/gem-levels.md."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..catalog import gear
from ..combat import gem_levels as gl
from ..domain.identity import content_hash

SOURCE = "gem quality"


@dataclass(frozen=True)
class GemScore:
    status: str  # "scored" or "refused"
    reasons: tuple
    community: object = None  # the score of the build at its stated gem levels, without the level supports
    scored: object = None  # the score of the resolved build (a `Score`, or a `DeployedScore` for a totem, ballista or trap skill)
    dps: Fraction | None = None
    rate: Fraction | None = None
    survival: dict | None = None
    gems: dict = field(default_factory=dict)  # {"main" | "buff:<effect>" | "reservation:<effect>": Level.as_dict()}
    consumed: tuple = ()  # (source, stat id, value) that moved the level or quality of a gem the score reads
    skipped: tuple = ()  # (source, stat id, value, why)
    moved: tuple = ()
    coverage: Fraction = Fraction(0)
    ranked: bool = False
    rule: str = gl.RULE
    digest: str = ""

    def as_dict(self):
        def plain(x):
            if isinstance(x, Fraction):
                return str(x)
            if isinstance(x, dict):
                return {k: plain(v) for k, v in x.items()}
            if isinstance(x, (tuple, list)):
                return [plain(i) for i in x]
            return x
        out = {k: plain(getattr(self, k)) for k in self.__dataclass_fields__ if k not in ("community", "scored")}
        return {"schema": "evaluation.gem_score/1", **out, "community_digest": getattr(self.community, "digest", ""),
                "scored_digest": getattr(self.scored, "digest", "")}


def _finish(out):
    return replace(out, digest=content_hash(replace(out, digest="").as_dict()))


def _strip(snapshot, supports):
    """The supports without those that only carry level and quality stats (read by this model; the hit model has no rows for them)."""
    return tuple(s for s in supports if not snapshot["gems"].get(s[0], {}).get("only_level_stats"))


def carrier(snapshot, effect):
    """The gem an effect belongs to: itself, or the one gem that carries it (a Herald's explosion)."""
    if effect in snapshot["gems"]:
        return effect
    found = [g for g, v in snapshot["gems"].items() if effect in v["carries"]]
    if len(found) != 1:
        raise ValueError(f"{effect}: no gem in the client" if not found else f"{effect}: carried by several gems")
    return found[0]


def _worn(build):
    """The sources of granted skills the build holds, named as the granted skills snapshot does."""
    return ({f"node/{n}" for n in build.nodes} | {f"base/{i['base_id']}" for i in build.items}
            | {f"mod/{m['mod_id']}" for i in build.items for m in i["mods"]})


def _free(scorer, build, inputs):
    """The effects the worn items and allocated nodes grant: they take no slot. A source that lists several skills grants the one the
    caller names (`Inputs.granted_effects`, or `Inputs.granted` for the main skill); nothing is free while it is not named."""
    worn, named, groups = _worn(build), dict(inputs.granted_effects), {}
    for g in (getattr(scorer, "granted", None) or {"grants": ()})["grants"]:
        if g["source"] in worn:
            for e in g["effects"]:
                if e["role"] == "primary":
                    group = groups.setdefault(g["source"], {}).setdefault(e["effect_id"], {e["effect_id"]})
                else:
                    group.add(e["effect_id"])
    if inputs.granted in groups:
        main = next((p for p, group in groups[inputs.granted].items() if build.skill in group), None)
        if main is not None and named.setdefault(inputs.granted, main) != main:
            raise ValueError(f"{inputs.granted} grants one skill: {main} and {named[inputs.granted]} are named")
    for source, effect in named.items():
        if effect not in groups.get(source, ()):
            raise ValueError(f"{source} is not in the build" if source not in worn else f"{source} does not grant {effect}")
    free = set()
    for source, group in groups.items():
        if len(group) == 1 or source in named:
            free |= group[named[source]] if source in named else next(iter(group.values()))
    return free


def _granted(scorer, build, inputs, snapshot, gem):
    """The level of the main skill from what grants it (needs the granted skills snapshot)."""
    granted = getattr(scorer, "granted", None)
    if granted is None:
        raise ValueError("a granted main skill needs the granted skills snapshot")
    source = inputs.granted
    kind = source.partition("/")[0]
    found = [g for g in granted["grants"] if g["source"] == source]
    if not any(build.skill == e["effect_id"] for g in found for e in g["effects"]):
        raise ValueError(f"{source} does not grant {build.skill}")
    if source not in _worn(build):
        raise ValueError(f"{source} is not in the build")
    if kind != "mod":
        if inputs.granted_level is not None:
            raise ValueError(f"{source}: a {kind} grant has no stated level")
        return gl.granted_level(snapshot, gem, build.level)
    level = inputs.granted_level if inputs.granted_level is not None else next((g["level"] for g in found if g.get("level")), None)
    if level is None:
        raise ValueError(f"{source}: the client states no level for this grant; declare granted_level")
    return level


def quality_rows(level):
    """(rows for the hit model, cooldown recovery percent, [(stat, value) left unread]) of a gem's quality stats."""
    rows, recovery, unread = [], 0, []
    for stat, value in level.quality_stats:
        if stat in gl.QUALITY_ROWS:
            name, kind, tags = gl.QUALITY_ROWS[stat]
            rows.append({"source": SOURCE, "stat": stat, "name": name, "kind": kind, "value": value, "damage_types": None,
                         "tags_required": tags, "keywords_required": (), "requires": ()})
        elif stat == gl.RECOVERY:
            recovery += value
        else:
            unread.append((stat, value))
    return tuple(rows), recovery, unread


def socket_stats(scorer, build):
    """[(source, stat id, value)] of the runes and soul cores socketed in the worn items, as `catalog.gear` gives them (item class, Bonded
    gate, effect scaling). Empty without the socketables snapshot: `ClientScorer.raw_stats` does not list them."""
    index = getattr(scorer, "gear", None)
    soc = getattr(index, "socketables", None)
    if soc is None or not any(i.get("soul_cores") for i in build.items):
        return []
    bonded = any(st == soc.gate["stat"] for src, st, _ in scorer.raw_stats(build) if src.startswith("passive:"))
    found = gear.item_modifiers(list(build.items), index, scorer.replay._weapon_rows, bonded=bonded)
    rows = [r for r in found["rows"]] + [r for r in found["refusals"] if not r["reason"].startswith("effect ")]  # a fractional effect
    return list(dict.fromkeys((r["source"], r["stat"], r["value"]) for r in rows if ":socket" in r["source"]))


def resolve(scorer, build, inputs=None):
    """(resolved build, {name: `Level`}, consumed, skipped) of a build. Raises ValueError for a gem the client does not have, a grant the
    build does not hold and supports the client does not let it socket."""
    snap = getattr(scorer, "gems", None)
    if snap is None:
        raise ValueError("the scorer has no gem levels snapshot (hashes={'gems': ...}, catalog.gem_levels)")
    if build.level_final or build.level_granted:
        raise ValueError("the skill level already holds the level stats of the build; give the gem's own level (or `Inputs.granted`)")
    inputs = inputs if inputs is not None else gl.Inputs()
    raw, quality = list(scorer.raw_stats(build)) + socket_stats(scorer, build), dict(inputs.quality)
    gem = carrier(snap, build.skill)
    skills, listed = [(gem, build.supports)], {gem, build.skill}  # one entry per skill: a buff or a reservation may name the main skill again
    for effect, supports in [(b.effect, b.supports) for b in build.buffs] + [(r.effect, r.supports) for r in build.reservations]:
        if effect not in listed:
            listed.add(effect)
            skills.append((effect, supports))
    held, inside = {effect for effect, _ in skills} - _free(scorer, build, inputs), {effect for effect, _ in inputs.inside}
    problems = gl.socketing(snap, skills, raw, build.level) + gl.misplaced(snap, skills, inputs.inside) + gl.slots(snap, held, raw, inside)
    problems += [f"{s} cannot support {effect}" for effect, supports in skills
                 for s in gl.misfits(snap, supports, [set(scorer.replay.skill_tags(e)) for e in
                                                (effect, *snap["gems"].get(effect, {}).get("carries", ()))])]
    if problems:
        raise ValueError("; ".join(problems))

    def level_of(effect, level, supports, part=1):
        return gl.resolve(snap, effect, level, raw, supports, corrupted=effect in inputs.corrupted, quality=quality.get(effect, 0), part=part)

    def leveled(supports, lv):
        return tuple((s, lv.copies.get(s, n)) for s, n in supports)

    stated = _granted(scorer, build, inputs, snap, gem) if inputs.granted else build.skill_level
    levels = {"main": level_of(gem, stated, build.supports, build.part)}
    main = levels["main"]
    rows, recovery, unread = quality_rows(main)
    buffs, reserves = [], []
    for b in build.buffs:
        lv = levels[f"buff:{b.effect}"] = level_of(b.effect, b.level, b.supports)
        buffs.append(replace(b, level=lv.level, supports=_strip(snap, leveled(b.supports, lv))))
    for r in build.reservations:
        lv = levels[f"reservation:{r.effect}"] = level_of(r.effect, r.level, r.supports)
        reserves.append(replace(r, level=lv.level, supports=leveled(r.supports, lv)))
    words, counts = gl.colour_words(snap, skills, build.supports, inputs.other_supports)
    out = replace(build, conditions=frozenset(build.conditions) | words, counts={**counts, **dict(build.counts)}, skill_level=main.level, supports=_strip(snap, leveled(build.supports, main)), buffs=tuple(buffs),
                  reservations=tuple(reserves), extra_rows=tuple(build.extra_rows) + rows, recovery_pct=build.recovery_pct + recovery,
                  level_final=True)
    read = {row[:3] for lv in levels.values() for row in lv.rows}
    if rows or recovery:
        read |= set(main.quality_rows) | {r for r in raw if r[1] == gl.ALT_QUALITY and r[2] and any(
            st in {q[0] for q in snap["gems"][gem].get("quality", {}).get("alt", ())} for st, _ in main.quality_stats)}
    read |= {r for r in raw if r[1] in gl.COLOUR_STATS and gl.COLOUR_STATS[r[1]][0] in words
             or r[1] in gl.CONNECTED_STATS and out.counts[gl.CONNECTED_STATS[r[1]][0]]}
    copies = {}
    for _, supports in skills:
        for s, _ in supports:
            if snap["gems"].get(s, {}).get("lineage"):
                copies[s] = copies.get(s, 0) + 1
    if any(n > 1 for n in copies.values()):
        read |= {r for r in raw if r[1] == gl.LINEAGE}
    if gl.slots(snap, held, [], inside):
        read |= {r for r in raw if r[1] == gl.SLOTS}
    mine = gl.level_stats(snap) | {gl.QUALITY, gl.ALT_QUALITY, gl.LINEAGE, gl.SLOTS, *gl.COLOUR_STATS, *gl.CONNECTED_STATS}
    given = [r for r in raw if r[1] in mine] + [(f"support:{s}", st, v) for _, supports in skills for s, n in supports
                                                for st, v in gl.support_stats(snap, s, n)]
    why_quality = "no quality stat of the gem is read by the score" + (": " + ", ".join(st for st, _ in unread) if unread else "")
    skipped = [(*r, why_quality if r[1] in (gl.QUALITY, gl.ALT_QUALITY, gl.SUPPORT_QUALITY)
                else "no lineage support is socketed twice" if r[1] == gl.LINEAGE
                else "the build does not need the extra skill slots" if r[1] == gl.SLOTS
                else "the condition on the other supports does not hold" if r[1] in gl.BY_COUNT
                else "too few support gems of the colour" if r[1] in gl.COLOUR_STATS or r[1] in gl.CONNECTED_STATS
                else "reaches no gem of the build") for r in given if tuple(r) not in read]
    return out, levels, tuple(r for r in dict.fromkeys(tuple(g) for g in given) if r in read), tuple(dict.fromkeys(skipped))


def score_gems(scorer, build, enemy, inputs=None, scenario=None):
    """The `GemScore` of a build. `scenario` is the deployables scenario of a totem, ballista or trap skill."""
    snap = getattr(scorer, "gems", None)
    if snap is None:
        return _finish(GemScore("refused", ("gems: the scorer has no gem levels snapshot (hashes={'gems': ...}, catalog.gem_levels)",)))
    deployed = build.skill in (getattr(scorer, "deployables", None) or {}).get("deployers", {})
    rule = scorer.rule + "+" + gl.RULE

    def run(b):
        return scorer.score_deployed(b, enemy, scenario) if deployed else scorer._score(b, enemy)

    community = run(replace(build, supports=_strip(snap, build.supports),
                            buffs=tuple(replace(b, supports=_strip(snap, b.supports)) for b in build.buffs)))
    try:
        resolved, levels, consumed, skipped = resolve(scorer, build, inputs)
    except ValueError as exc:
        return _finish(GemScore("refused", ("gems: " + str(exc),), community, rule=rule))
    shown = {k: v.as_dict() for k, v in levels.items()}
    if build.hands and build.recovery_pct != resolved.recovery_pct:
        return _finish(GemScore("refused", ("gems: quality cooldown recovery with dual wield is not read",), community, rule=rule))
    scored = run(resolved)
    if scored.status != "scored":
        return _finish(GemScore("refused", tuple("gems: " + r for r in scored.reasons), community, scored, gems=shown, rule=rule))
    if deployed:
        cov, moved = scored.coverage, ()
    else:
        cov, moved = scorer._count_consumed(scored, consumed, {s: ("SkillLevel",) for s in gl.level_stats(snap)})
    return _finish(GemScore("scored", (), community, scored, scored.dps, scored.rate, getattr(scored, "survival", None), shown, consumed,
                            skipped, moved, cov, cov >= scorer.threshold, rule))
