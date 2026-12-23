"""The level and quality a skill gem runs at, and which supports a build may socket (#373, rule `gem-levels/1`, opt-in).

The rules are the client's own code, read in the executable of Steam build 27491293 (addresses in docs/specs/gem-levels.md):

* build bonus of an active or meta gem: the sum of `all_skill_gem_level_+`, the gem's own stat (`despair_gem_level_+`), the pair a
  unique jewel carries when it names the gem, `elemental_skill_gem_level_+` once for a fire, cold or lightning gem, the level stat of
  each of its tags, and for a spell the spell level stat of each of its tags. A corrupted gem adds `corrupted_skill_gem_level_+`, a
  corrupted spell also `corrupted_spell_skill_gem_level_+`. A support gem gets none of them;
* support bonus: `supported_active_skill_gem_level_+` always, the stat of a tag when the gem has the tag, and the three "no / one / two
  other supports" stats when exactly one / two / three different supports (meta gems not counted) modify the skill;
* level = gem level + support bonus, kept within 1 and the cap, plus the build bonus, kept within 1 and the cap. The cap is the last
  level the client has. A level is clamped, never refused;
* an effect that copies its parent's level runs at the parent's final level, at most its own scale (40);
* quality = the gem's own + `all_skill_gem_quality_+` + the supports' `supported_active_skill_gem_quality_%`. Each quality stat is worth
  trunc(permille x quality / 1000). The alternate quality stats need `ascendancy_gemling_enable_thaumaturgy_quality_stats`;
* "at least 5 / 10 <colour> Support Gems Socketed" counts the coloured supports of every skill of the build. A support is Connected to
  a skill when it is socketed in it (client text, `ConnectedGem`);
* a lineage support may be socketed 1 + `lineage_support_gem_limit_+` times over all skills, and a gem has six support positions.

Tags are the client's `GemTags`, not the skill types. What the build record does not hold is declared (`Inputs`): gem quality, which
gems are corrupted, the source of a granted skill and the supports of skills the record does not list."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import support_families
from .support_eligibility import matches

RULE = "gem-levels/1"
ALL, ELEMENTAL = "all_skill_gem_level_+", "elemental_skill_gem_level_+"
CORRUPTED, CORRUPTED_SPELL = "corrupted_skill_gem_level_+", "corrupted_spell_skill_gem_level_+"
JEWEL_SKILL, JEWEL_LEVEL = "unique_jewel_specific_skill_level_+_skill", "unique_jewel_specific_skill_level_+_level"
QUALITY, SUPPORT_QUALITY = "all_skill_gem_quality_+", "supported_active_skill_gem_quality_%"
ALT_QUALITY = "ascendancy_gemling_enable_thaumaturgy_quality_stats"
LINEAGE = "lineage_support_gem_limit_+"
SLOTS, BASE_SLOTS, MORE_SLOTS = "num_additional_skill_slots", 9, 3  # skill gem slots: 9, and up to 3 more
SUPPORT_LEVEL = "supported_active_skill_gem_level_+"
BY_COUNT = {SUPPORT_LEVEL + "_if_no_other_supports": 1, SUPPORT_LEVEL + "_if_one_other_support": 2,
            SUPPORT_LEVEL + "_if_two_other_supports": 3}  # stat: the number of supports on the skill, itself included
COLOURS = ("Red", "Green", "Blue")
# {stat: (condition word the stat lexicon gives its row, supports needed of each colour)}; the numbers are in the executable too
COLOUR_STATS = {
    **{f"maximum_{e}_resistance_+%_if_at_least_5_{c.lower()}_supports_socketed":
       (f"if you have at least 5 {c} Support Gems Socketed", {c: 5}) for e, c in (("fire", "Red"), ("lightning", "Green"), ("cold", "Blue"))},
    "additional_maximum_all_elemental_resistances_%_if_at_least_5_red_green_blue_supports_socketed":
        ("if you have at least 5 Red, Green and Blue Support Gems Socketed", {c: 5 for c in COLOURS}),
    "maximum_life_+%_if_10_red_supports_socketed": ("if you have at least 10 Red Support Gems Socketed", {"Red": 10}),
    "maximum_mana_+%_if_10_blue_supports_socketed": ("if you have at least 10 Blue Support Gems Socketed", {"Blue": 10}),
}
# {stat: (counted word, colour)}: per support gem connected to the skill that is used
CONNECTED_STATS = {f"skills_gain_{what}_+%_per_sockted_or_adjacent_{c.lower()}_support_gem": (f"per Connected {c} Support Gem", c)
                   for what, c in (("damage", "Red"), ("skill_speed", "Green"), ("critical_strike_chance", "Blue"))}
POSITIONS = 6  # support positions of a gem
ELEMENTS = frozenset({"fire", "cold", "lightning"})

# Quality stats the score reads: the hit model's rows (name, kind, tags the skill needs), and cooldown recovery.
QUALITY_ROWS = {
    "attack_speed_+%": ("Speed", "INC", ("Attack",)), "base_cast_speed_+%": ("Speed", "INC", ("Cast",)),
    "skill_speed_+%": ("Speed", "INC", ()), "active_skill_cast_speed_+%_final": ("Speed", "MORE", ("Cast",)),
    "active_skill_attack_speed_+%_final": ("Speed", "MORE", ("Attack",)), "active_skill_damage_+%_final": ("Damage", "MORE", ()),
}
RECOVERY = "base_cooldown_speed_+%"


@dataclass(frozen=True)
class Inputs:
    """What the build record does not hold. quality: ((effect id, percent), ...) of the gems themselves; corrupted: effect ids of
    corrupted gems; granted: the source of the main skill when a node or an item grants it ("node/<graph id>", "base/<base item
    id>", "mod/<mod id>"); granted_level: the level an item states (needed for a mod the client gives no level); other_supports:
    (("Red" | "Green" | "Blue", count), ...) support gems socketed in skills the build record does not list; inside: ((effect id, effect id
    of the meta gem it sits in), ...); granted_effects: ((source, effect id), ...) the skill a worn item grants when its base lists
    several (the client does not say which one an item has)."""

    quality: tuple = ()
    corrupted: frozenset = frozenset()
    granted: str | None = None
    granted_level: int | None = None
    other_supports: tuple = ()
    inside: tuple = ()
    granted_effects: tuple = ()

    def __post_init__(self):
        for name in ("inside", "granted_effects"):
            pairs = getattr(self, name)
            if any(len(p) != 2 for p in pairs) or len({p[0] for p in pairs}) != len(pairs):
                raise ValueError(f"{name} must be pairs, each first id once")
        for pair in self.quality:
            if len(pair) != 2 or type(pair[1]) is not int or pair[1] < 0:
                raise ValueError("quality must be (effect id, whole percent of at least 0) pairs")
        if any(len(p) != 2 or p[0] not in COLOURS or type(p[1]) is not int or p[1] < 0 for p in self.other_supports):
            raise ValueError("other_supports must be (Red, Green or Blue, count) pairs")
        if self.granted_level is not None and (type(self.granted_level) is not int or self.granted_level < 1):
            raise ValueError("granted_level must be a positive int")


@dataclass(frozen=True)
class Level:
    """The level and quality one gem runs at. rows: (source, stat id, value) of every stat read; kind says where each went."""

    effect: str
    stated: int
    level: int
    from_supports: int
    from_build: int
    cap: int
    quality: int = 0
    rows: tuple = ()
    quality_rows: tuple = ()
    quality_stats: tuple = ()  # (stat id, value) at this quality
    copies: dict = field(default_factory=dict)  # support effect id: level, of the supports that copy this gem's level

    def as_dict(self):
        return {k: ([list(r) for r in v] if isinstance(v, tuple) else dict(v) if isinstance(v, dict) else v)
                for k, v in self.__dict__.items()}


def _gem(snapshot, effect):
    gem = snapshot["gems"].get(effect)
    if gem is None:
        raise ValueError(f"{effect}: no gem in the client")
    return gem


def level_stats(snapshot):
    """Every stat id of the build that can raise a gem's level."""
    out = {ALL, ELEMENTAL, CORRUPTED, CORRUPTED_SPELL, JEWEL_SKILL, JEWEL_LEVEL}
    for tag in snapshot["tags"].values():
        out |= {tag[k] for k in ("all", "spell") if k in tag}
    return out | {g["own_stat"] for g in snapshot["gems"].values() if g["own_stat"]}


def reaching(snapshot, effect, corrupted=False):
    """The build's level stats that reach a gem, a stat as often as it counts. The jewel pair is not in the list (see `build_rows`)."""
    gem = _gem(snapshot, effect)
    if gem["type"] == "support":
        return []
    tags = gem["tags"]
    out = ([gem["own_stat"]] if gem["own_stat"] else []) + [ALL]
    if ELEMENTS & set(tags):
        out.append(ELEMENTAL)
    if corrupted:
        out.append(CORRUPTED)
    if "spell" in tags:
        out += [snapshot["tags"][t]["spell"] for t in tags if "spell" in snapshot["tags"][t]]
        if corrupted:
            out.append(CORRUPTED_SPELL)
    return out + [snapshot["tags"][t]["all"] for t in tags if "all" in snapshot["tags"][t]]


def build_rows(snapshot, effect, raw, corrupted=False):
    """[(source, stat id, value, times)] of the build's level stats that reach a gem. raw: (source, stat id, value) of nodes, items and
    jewels. The jewel pair counts when its first stat is a number that names the gem; both stats are listed, the naming one 0 times."""
    counts = {}
    for stat in reaching(snapshot, effect, corrupted):
        counts[stat] = counts.get(stat, 0) + 1
    out = [(src, st, v, counts[st]) for src, st, v in raw if st in counts]
    if _gem(snapshot, effect)["type"] != "support":
        named = {src: v for src, st, v in raw if st == JEWEL_SKILL}
        for src, st, v in raw:
            if st == JEWEL_LEVEL and effect in snapshot["jewel_skills"].get(str(named.get(src)), ()):
                out += [(src, JEWEL_SKILL, named[src], 0), (src, st, v, 1)]
    return out


def _own(snapshot, support, level):
    """{stat id: value} of the level and quality stats of a support gem."""
    out = {}
    for stat, by in snapshot["gems"].get(support, {}).get("level_stats", {}).items():
        v = by.get(str(level), by.get("*"))
        if v is None:
            raise ValueError(f"{support}: no level {level}")
        out[stat] = v
    return out


def support_stats(snapshot, support, level):
    """[(stat id, value)] of a support's level and quality stats."""
    return sorted(_own(snapshot, support, level).items())


def support_rows(snapshot, effect, supports):
    """[(source, stat id, value)] of the level stats of the supports on a gem that reach it. supports: ((effect id, level), ...)."""
    gem = _gem(snapshot, effect)
    twice = support_families.repeated(s for s, _ in supports)
    if twice:
        raise ValueError(f"{effect}: {', '.join(twice)} is listed twice, a skill takes each support once")
    if gem["type"] == "support":
        return []
    tagged = {snapshot["tags"][t]["supported"] for t in gem["tags"] if "supported" in snapshot["tags"][t]}
    count = len({s for s, _ in supports if snapshot["gems"].get(s, {}).get("type") != "meta"})
    out = []
    for s, lv in supports:
        for stat, v in sorted(_own(snapshot, s, lv).items()):
            if stat == SUPPORT_LEVEL or stat in tagged or BY_COUNT.get(stat) == count:
                out.append((f"support:{s}", stat, v))
    return out


def misfits(snapshot, supports, types):
    """The level supports the client does not let support a gem. types: the skill types of each effect of the gem; a support fits an
    effect when its excluded list does not match and its allowed one does, and one effect is enough. Without types nothing is judged.
    The other supports are judged by the hit model."""
    types, out = [t for t in types if t], []
    for s, _ in supports if types else ():
        gem = snapshot["gems"].get(s, {})
        if not any((not gem.get("excluded") or not matches(gem["excluded"], t)) and (not gem.get("allowed") or matches(gem["allowed"], t))
                   for t in types):
            out.append(s)
    return out


def _clamp(v, cap):
    return max(1, min(cap, v))


def trunc(permille, quality):
    """permille x quality / 1000, toward zero."""
    n = permille * quality
    return n // 1000 if n >= 0 else -(-n // 1000)


def copied(snapshot, support, parent):
    """The level a support or triggered effect runs at when it copies its parent gem's level, else None."""
    scale = snapshot["copies"].get(support)
    return None if scale is None else min(scale, parent)


def resolve(snapshot, effect, level, raw=(), supports=(), *, corrupted=False, quality=0, part=1):
    """The `Level` of a gem: its stated level with the build's and supports' bonuses, its quality and what the quality gives to the
    stat set `part`. raw: (source, stat id, value) of the build's nodes, items and jewels."""
    gem = _gem(snapshot, effect)
    if type(level) is not int or level < 1:
        raise ValueError(f"{effect}: a gem level is a positive int")
    cap = gem["cap"]
    sup, own = support_rows(snapshot, effect, supports), build_rows(snapshot, effect, raw, corrupted)
    base = _clamp(level + sum(v for _, _, v in sup), cap)
    bonus = sum(v * n for _, _, v, n in own)
    final = _clamp(base + bonus, cap)
    q_rows = [] if gem["type"] == "support" else [(s, st, v) for s, st, v in raw if st == QUALITY] + [
        (f"support:{s}", SUPPORT_QUALITY, v) for s, lv in supports
        for v in [_own(snapshot, s, lv).get(SUPPORT_QUALITY)] if v is not None]
    q = max(0, quality + sum(v for _, _, v in q_rows))
    mine, stats = gem.get("quality"), []
    if mine and q:
        kinds = [("stats", "sets")] + ([("alt", "alt_sets")] if any(st == ALT_QUALITY and v for _, st, v in raw) else [])
        for stat_key, set_key in kinds:
            if not mine[set_key] or part - 1 in mine[set_key]:
                stats += [(st, trunc(p, q)) for st, p in mine[stat_key] if trunc(p, q)]
    return Level(effect, level, final, base - level, final - base, cap, q, tuple(sup) + tuple((s, st, v) for s, st, v, _ in own),
                 tuple(q_rows), tuple(stats), {s: copied(snapshot, s, final) for s, _ in supports if copied(snapshot, s, final) is not None})


def granted_level(snapshot, effect, character_level):
    """The gem level the client gives a gem that has no level of its own: the highest level up to the natural maximum whose player level
    requirement the character meets. A character below the gem's own requirement gets the level for that requirement. Only for the
    grant of a node or a base item: a gem the build holds has a stated level."""
    gem = _gem(snapshot, effect)
    row = snapshot["requirements"][gem["exp_type"]]
    reached = max(character_level, gem["min_level_req"])
    return max([int(k) for k, need in row.items() if need <= reached], default=1)


def colours(snapshot, supports, other=()):
    """{colour: number of support gems} of a list of supports, plus the declared ones."""
    out = dict.fromkeys(COLOURS, 0)
    for s, _ in supports:
        c = snapshot["gems"].get(s, {}).get("colour", "").capitalize()
        if c in out:
            out[c] += 1
    for c, n in other:
        out[c] += n
    return out


def colour_words(snapshot, skills, main, other=()):
    """(condition words that hold, {counted word: n}) for the coloured supports of the build's skills and of its main skill."""
    total = colours(snapshot, [s for _, supports in skills for s in supports], other)
    own = colours(snapshot, main)
    return (frozenset(w for w, need in COLOUR_STATS.values() if all(total[c] >= n for c, n in need.items())),
            {w: own[c] for w, c in CONNECTED_STATS.values()})


def slots(snapshot, gems, raw, inside=()):
    """What stops the build from holding these skill gems (effect ids of gems no item or node grants): a list of reasons. A meta gem takes
    a slot like a skill gem. inside: the skills declared to sit in a meta gem (`Inputs.inside`); they take no slot of their own."""
    limit = BASE_SLOTS + min(MORE_SLOTS, max(0, sum(v for _, st, v in raw if st == SLOTS)))
    n = sum(snapshot["gems"].get(g, {}).get("type") in ("active", "meta") for g in set(gems) - set(inside))
    return [f"{n} skill gems, the build has {limit} skill slots (declare the skills inside a meta gem)"] if n > limit else []


def misplaced(snapshot, skills, inside):
    """What is wrong with the declared places of skills inside meta gems: a list of reasons. A socketed skill takes one of the meta gem's
    six positions, and some meta gems take fewer skills."""
    held, out = dict(skills), []
    for effect, meta in inside:
        if effect not in held or meta not in held:
            out.append(f"{effect if effect not in held else meta} is not in the build")
        elif snapshot["gems"].get(meta, {}).get("type") != "meta" or snapshot["gems"].get(effect, {}).get("type") != "active":
            out.append(f"{effect} cannot sit in {meta}")
    for meta in sorted({m for _, m in inside if m in held}):
        skills_in = sum(m == meta for _, m in inside)
        most = snapshot["gems"].get(meta, {}).get("inside")
        if most is not None and skills_in > most:
            out.append(f"{meta}: {skills_in} skills, it takes {most}")
        n = len(held[meta]) + skills_in
        if n > POSITIONS:
            out.append(f"{meta}: {n} supports and skills, a gem has {POSITIONS} support positions")
    return out


def socketing(snapshot, skills, raw, character_level):
    """What stops the build from socketing its supports: a list of reasons (empty when nothing does). skills: [(effect id, supports)]
    of every skill the build holds. Rules: six support positions, no two supports of one family in a skill (support_families), copies
    of a lineage support over all skills within 1 + `lineage_support_gem_limit_+`, one copy of a support the client marks as single,
    and runeforged supports within the limit of the character level. The client counts the lineage ones too, but does not test the limit when
    one is socketed: socketed last, it is never refused, so it is left out here."""
    extra = max(0, sum(v for _, st, v in raw if st == LINEAGE))
    out, copies, runeforged = [], {}, 0
    families = {s: g.get("family", ()) for s, g in snapshot["gems"].items()}
    for effect, supports in skills:
        names = [s for s, _ in supports]
        out += [f"{effect}: {a} is listed twice" if family is None else f"{effect}: {a} and {b} are both of the support family {family}"
                for a, b, family in support_families.conflicts(families, names)]
        if len(names) > POSITIONS:
            out.append(f"{effect}: {len(names)} supports, a gem has {POSITIONS} support positions")
        for s in sorted(set(names)):
            gem = snapshot["gems"].get(s, {})
            if gem.get("lineage") or gem.get("single"):
                copies[s] = copies.get(s, 0) + names.count(s)
            elif gem.get("runeforged"):
                runeforged += names.count(s)
    for s, n in sorted(copies.items()):
        lineage = snapshot["gems"][s].get("lineage")
        limit = 1 + extra if lineage else 1
        if n > limit:
            out.append(f"{s}: {n} copies of a {'lineage' if lineage else 'single-copy'} support, the limit is {limit}")
    if runeforged:
        limit = max((n for lv, n in snapshot["runeforged_limits"] if lv <= character_level), default=1)
        if runeforged > limit:
            out.append(f"{runeforged} runeforged supports, the limit at level {character_level} is {limit}")
    return out
