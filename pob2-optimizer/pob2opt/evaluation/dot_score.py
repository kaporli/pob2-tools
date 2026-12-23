"""Score of a build with its ailments, Withered, Decay and damage over time from the full stat vocabulary (#315, opt-in).

`ClientScorer.score_dot(build, enemy, scenario)`: the community score of the hit plus what `combat.dot_rules` makes of the ailment and
damage over time stats of the nodes, items, jewels, the skill's own stat set and its supports. The community score, `score()`
and every pinned digest are unchanged; the result carries the rule id `<rule>+dot-rules`.

Two things differ from the community score of the same build. A support that only changes ailments and damage over time (the hit
catalog refuses it: it has no hit stat) is taken out of the hit and read here. The damage over time on the scored part of
the main skill counts without being listed; that of its other parts is listed as `dot_skills` and gets the skill's supports. The conditional
damage rows of the hit reach the damage over time through `combat.dot_damage`, with the conditions and counts the hit was scored with.
See docs/specs/dot-rules.md.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from ..catalog import dot_rules as cat, gear, no_damage
from ..catalog.hit_supports import _matches
from ..combat import dot_damage, dot_rules as rules, modifiers, support_families
from ..combat.ailments import ROW_NAMES as AILMENT_ROW_NAMES, HitInput
from ..domain.identity import content_hash
from .standing_buffs_score import withering

SCHEMA = "evaluation.dot_score/1"
SUFFIX = "+dot-rules"
NOT_MODELLED = (
    "Damage over time of a skill is taken to hold on the target all the time (no cast rate, duration, ground or spread).",
    "Ailments spread, consumed, refreshed or reapplied, and ailments on the player, are not modelled.",
    "Damage modifiers of the build that reach damage over time in the client but are not read are in `unread`, with the reason.",
)
NO_HIT = "the skill does not hit"
EXTRA = ("extra_increased", "extra_more")  # Build fields: percents without a stat
# Names the hit model's lexicon gives stats read here: a row of the community score with the name, source and value is the same unit.
_NAMES = {
    **AILMENT_ROW_NAMES,
    "base_damaging_ailment_effect_+%": ("AilmentMagnitude", "text:magnitude_of_damaging_ailments_you_inflict"),
    "critical_hit_bleeding_effect_+%": ("BleedMagnitude",), "critical_hit_ignite_effect_+%": ("IgniteMagnitude",),
    "critical_hit_poison_effect_+%": ("PoisonMagnitude",), "one_handed_attack_ailment_chance_+%": ("AilmentChance",),
    "projectile_ailment_chance_+%": ("AilmentChance",), "base_chance_to_poison_on_hit_%": ("PoisonChance",),
    "damaging_ailments_deal_damage_+%_faster": ("AilmentDamageSpeed",), "withered_magnitude_+%": ("WitheredEffect",),
}
ROW_NAMES = {s: (*_NAMES.get(s, ()), s) for s in cat.VOCAB}  # a flag, such as a keystone, is listed under its own id


@dataclass(frozen=True)
class DotScore:
    """community: the `Score` of the hit (without the supports in `supports`, which only this model reads). dps: hit, ailments, skill
    damage over time and Decay. consumed and skipped: the stat rows that changed a number, and the others with the reason."""

    community: object
    status: str = "scored"
    reasons: tuple = ()
    rule: str = ""
    dps: Fraction | None = None
    hit_dps: Fraction | None = None
    ailment_dps: Fraction | None = None
    dot_dps: Fraction | None = None
    decay_dps: Fraction | None = None
    ailments: dict | None = None
    withered: dict | None = None
    dots: tuple = ()
    decay: dict | None = None
    supports: tuple = ()
    consumed: tuple = ()
    skipped: tuple = ()
    unread: tuple = ()  # the rows of `skipped` that may change this score in the client: not modelled, or a condition nobody declared
    coverage: Fraction = Fraction(0)
    coverage_before: Fraction = Fraction(0)
    not_modelled: tuple = ()
    digest: str = ""

    def as_dict(self):
        def plain(x):
            if isinstance(x, Fraction):
                return str(x)
            if isinstance(x, dict):
                return {str(k): plain(v) for k, v in x.items()}
            if isinstance(x, (tuple, list, set, frozenset)):
                return [plain(i) for i in x]
            return x
        out = {k: plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": SCHEMA, **out, "community_digest": self.community.digest}


def _facts(scorer, build, probe, scenario, skill, hand="Weapon 1"):
    totals, request = probe["totals"], probe.get("request")
    conditions, held = (build.conditions, build.counts) if request is None else (request.conditions, request.counts)
    classes = {w["base_id"]: w["class_id"] for w in scorer.weapons}
    weapons = tuple((i["slot"], classes[i["base_id"]]) for i in build.items
                    if i.get("slot") in gear.WEAPON_SLOTS and i.get("base_id") in classes)
    shield = False
    for item in build.items:
        if item.get("slot") == "Weapon 2" and item.get("base_id") not in classes and scorer.armour:
            from ..catalog import armour_bases
            row = armour_bases.find(scorer.armour, item.get("base_id"))
            shield = bool(row) and row["item_class"] in armour_bases.SLOT_CLASSES["Weapon 2"] and row["item_class"] != "Focus"
    counts = {name[4:]: n for name, n in dict(held).items() if name.startswith("per ")}
    counts.update({"Tribute": n for name, n in build.spirit_inputs if name == "tribute"})
    counts.update(scenario.counts)
    return rules.Facts(scorer.replay.skill_tags(skill), weapons, hand, shield, {k: totals[k] for k in ("Str", "Dex", "Int") if k in totals},
                       totals.get("Life", 0), build.rarity, counts, frozenset(conditions) | frozenset(scenario.conditions))


def _hit(probe, share):
    """The `HitInput` of one hand's strikes, which take `share` of the time."""
    ranges, crit_mult, crit_pct, hit_pct, rate = probe["ailment_hit"]
    # A skill without a hit has no ranges: its uses are not hits, so nothing "on hit" happens.
    return HitInput(tuple(ranges), Fraction(crit_mult), Fraction(crit_pct) / 100, Fraction(hit_pct, 100) if ranges else Fraction(0), Fraction(rate) * share)


def _lines(scorer, rows, request, facts, skill, main, raw):
    """`dot_damage.Lines` of one skill, and the wordings its rows ask for (recorded for `score_uptime`)."""
    flags = frozenset()
    if "Attack" in facts.types:
        flags = frozenset(modifiers.WEAPON_CLASS_FLAGS[c][0] for s, c in facts.weapons if s == facts.hand and c in modifiers.WEAPON_CLASS_FLAGS)
    if not main:
        rows = [r for r in rows if not r["source"].startswith("support:")]
    modifiers.note_requires(dot_damage.asked(rows, cat.VOCAB, facts.types))
    lines = dot_damage.read(rows, cat.VOCAB, facts.types, flags, request.conditions, request.counts, main)
    seen = {(x.source, x.stat) for x in lines.held} | {x[:2] for x in lines.skipped}
    extra = [("build", stat, x[0], "a modifier another model added to the hit: not read here") for stat in EXTRA for x in getattr(request, stat)]
    own = [(f"skill:{skill}", stat, 0, "the skill's own stat, not read: " + why) for stat, why in dot_damage.OWN_UNREAD.get(skill, ())]
    return dot_damage.Lines(lines.held, (*lines.skipped, *dot_damage.raw_unread(raw, seen), *own, *(extra if main else ())))


def _twice(build, scenario):
    """Refusals for a support that would count twice: listed twice, or listed and given as rows of `Scenario.stats` too."""
    ids = [k[0] for k in build.supports]
    given = {r[0] for r in scenario.stats}
    return [f"support {i}: listed twice" for i in support_families.repeated(ids)] + [
        f"support {i}: in the build and in Scenario.stats" for i in sorted(set(ids)) if f"support:{i}" in given]


def _split(scorer, snap, build):
    """(supports the hit keeps, supports only this model reads, [(source, stat, value)], refusals)."""
    tags = scorer.replay.skill_tags(build.skill)
    keep, own, rows, bad = [], [], [], []
    for key in build.supports:
        record = snap["supports"].get(key[0])
        stats = (record or {"levels": {}})["levels"].get(str(key[1]))
        if scorer.replay.has_support(*key) or stats is None:
            keep.append(key)  # the hit model applies it, or refuses it in its own words
        else:
            route, why = rules.support_route(record)
            if route == "split" and not _matches(record["allowed"], record["excluded"], tags, key[0]):
                route, why = "refused", f"cannot support {build.skill}"
            if route != "split":
                bad.append(f"support {key[0]}: {why}")
                continue
            own.append(key)
        rows += [(f"support:{key[0]}", stat, value) for stat, value in sorted((stats or {}).items())]
    return tuple(keep), tuple(own), rows, bad


def _socketed(rows, left):
    """[(source, stat, value)] of the runes and cores in the items (the `socketables` pin), scaled by the item's effect: as the hit model's rows hold
    them, and those it has no row for (left)."""
    out = {(s, stat): v for s, stat, v in left if ":socket" in s}
    for row in rows:
        if ":socket" in row["source"] and type(row["value"]) is int:
            out.setdefault((row["source"], row["stat"]), row["value"])
    return [(*k, v) for k, v in out.items()]


def _is_unread(stat, why):
    """Whether a row left out may still change the damage over time in the client: not when it is for hits, for something else, or does not hold."""
    if why.startswith(("condition not declared", "count not declared", "the skill's own stat")):
        return True
    if why in (dot_damage.ENEMY, dot_damage.TOTEM, dot_damage.THORNS, dot_damage.MINION, dot_damage.COMPANION) or why.startswith(("only for", "needs", "the count is 0", dot_damage.OTHER_TERM)):
        return False
    return stat in dot_damage.TERM or stat in dot_damage.GATED or stat in EXTRA


def _coverage(scorer, community, consumed, split_rows, unread):
    """Coverage of the community score with the consumed stats counted as applied, plus the stats of the split supports as units. A damage row the
    hit applied and the damage over time does not read counts as not covered, and so does a stat of the skill itself that is not read."""
    before, _ = scorer._coverage_with_ailments(community, [c for c in consumed if (c[0], c[1]) not in {(r[0], r[1]) for r in split_rows}], ROW_NAMES)
    own = [u for u in unread if u[0].startswith("skill:")]
    left = {(u[0], u[2]) for u in unread}
    lost = {tuple(a[:4]) for a in community.applied if a[1] in modifiers._DAMAGE_NAMES and (a[0], a[3]) in left}
    if not (split_rows or own or lost):
        return before
    from .client_score import _unread
    units = len({tuple(a[:4]) for a in community.applied} | {tuple(u[:4]) for u in community.unapplied}) + len(
        _unread(community.refused, community.partial))
    done = {(c[0], c[1]) for c in consumed}
    read = sum((s, st) in done for s, st, _ in split_rows)
    return Fraction(before * units - len(lost) + read, units + len(split_rows) + len(own))


def score_dot(scorer, build, enemy, scenario):
    snap, ails = scorer.dot_rules, scorer.ailments
    if snap is None or ails is None:
        raise ValueError("score_dot needs the damage over time rules and the ailments snapshots (hashes['dot_rules'], hashes['ailments'])")
    if not isinstance(scenario, rules.Scenario):
        raise TypeError("expected a combat.dot_rules.Scenario")
    rule = scorer.rule + SUFFIX
    twice = _twice(build, scenario)
    keep, own, support_rows, bad = _split(scorer, snap, build)
    bad = twice + bad
    probe = {}
    community = scorer._score(replace(build, supports=keep), enemy, probe)
    reasons = tuple(bad)
    if community.status != "scored":
        reasons = ("community score refused",) + tuple(community.reasons) + reasons
    if reasons:
        return DotScore(community, "refused", reasons, rule)
    # Strikes that alternate between the hands (`Build.hands`): each hand hits with its own numbers, for its share of the time.
    sides = probe.get("hands") or [("Weapon 1", probe, Fraction(1))]
    hits = [_hit(p, share) for _, p, share in sides]
    ranges, probe = hits[0].ranges, sides[0][1]
    common = scorer.raw_stats(build) + [tuple(r) for r in scenario.stats]
    request = probe["request"]
    hit_rows, level, left = scorer.replay.modifier_rows(request)
    common += _socketed(hit_rows, left)
    main = (build.skill, level, build.part)
    if main not in snap["skills"] and (build.skill, build.skill_level, build.part) in snap["skills"]:
        return DotScore(community, "refused", (f"no damage over time stats for {build.skill} at its level with the gem levels, {level}",), rule)
    others = [(tuple(k) + (1,))[:3] for k in scenario.dot_skills]
    if len(set(others)) != len(others) or main in others:
        return DotScore(community, "refused", ("dot_skills: a skill is listed twice, or is the scored part of the main skill (which counts on its own)",), rule)
    missing = [k for k in others if k not in snap["skills"]]
    if missing:
        return DotScore(community, "refused", tuple(f"no damage over time stats for {k[0]} level {k[1]} part {k[2]}" for k in missing), rule)
    # The client's no damage flag stops damage over time too (0x2705030); a set that only gives Decay to other hits deals none of its own.
    flags = scorer.replay.no_damage or {}
    dead = [k for k in [main, *others] if any(snap["skills"].get(k, {}).get(s) for s in (*cat.SKILL_DOT, cat.DECAY_DAMAGE))
            and no_damage.flagged(flags, k[0], k[2])]
    if dead:
        return DotScore(community, "refused", tuple(f"{k[0]} stat set {k[2]} deals no damage ({no_damage.FLAG})" for k in dead), rule)
    skills, hands = [], []
    for key in [main, *others]:
        stats = snap["skills"].get(key, {})
        if any(k[:2] == key[:2] for k, *_ in skills):  # another part of the skill counts already, with what the parts share
            stats = rules.own_part(stats, snap["skills"].get((*key[:2], 1), {}))
        rows = common + [(f"skill:{key[0]}", s, v) for s, v in sorted(stats.items())] + (support_rows if key[0] == build.skill else [])
        read = []
        for slot, side, _ in sides if key == main else sides[:1]:
            facts = _facts(scorer, build, side, scenario, key[0], slot)
            inp = rules.read(rows, facts)
            modifiers.note_requires(rules.asked(rows, facts))
            if any(stats.get(s) for s in (*cat.SKILL_DOT, cat.DECAY_DAMAGE)):  # the damage rows change nothing else here
                side_rows = hit_rows if side is probe else scorer.replay.modifier_rows(side["request"])[0]
                inp.lines = _lines(scorer, side_rows, side["request"], facts, key[0], key[0] == build.skill, common)
                inp.skipped += inp.lines.skipped
            read.append(inp)
        if key == main:
            hands = list(zip(read, hits))
        skills.append((key, stats, read[0], key == main))
    inp = skills[0][2]
    rate = sum((h.rate for h in hits), Fraction(0))
    hit = replace(hits[0], hit=sum((h.hit * h.rate for h in hits), Fraction(0)) / rate if rate else hits[0].hit, rate=rate)
    r = ails["rules"]
    try:
        aura, aura_read = withering(scorer, build, common)
        wither, wither_rows = rules.withered(ails, r, hands, scenario, aura)
        if aura:
            wither["aura"] = {"stacks": aura, "read": aura_read}
        taken = sum((Fraction(v) for _, v in scenario.dot_taken), Fraction(0)) + wither["percent"]
        res = {n: rules.ailment(n, snap["rules"], ails, hands, scenario, enemy.enemy, scorer.rules, taken) for n in rules.AILMENTS}
        dots = [d for key, stats, i, _ in skills for d in rules.skill_dot(key, stats, i, enemy.enemy, scorer.rules, taken)]
        for other, _ in hands[1:]:
            key, stats = skills[0][:2]
            again = rules.skill_dot(key, stats, other, enemy.enemy, scorer.rules, taken)
            if [d["dps"] for d in again] != [d["dps"] for d in dots[:len(again)]]:
                return DotScore(community, "refused", ("the skill's own damage over time differs between the hands",), rule)
        dec = rules.decay(skills, hit, enemy.enemy, scorer.rules, taken)
    except ValueError as exc:
        return DotScore(community, "refused", (str(exc),), rule)
    ailment_dps = sum((o["dps"] for o in res.values()), Fraction(0))
    dot_dps, decay_dps = sum((d["dps"] for d in dots), Fraction(0)), dec["dps"] if dec else Fraction(0)
    if ailment_dps + dot_dps + decay_dps > 0:
        inp.used.update(wither_rows)
    every = [i for _, _, i, _ in skills] + [i for i, _ in hands[1:]]
    consumed = sorted({(x.source, x.stat, x.value) for i in every for x in i.used})
    done = set(consumed)
    skipped = {}
    for i in every:
        for source, stat, value, why in [*i.skipped, *((x.source, x.stat, x.value, "changed no number here" if ranges else NO_HIT) for x in i.rows),
                                         *((x.source, x.stat, x.value, dot_damage.OTHER_TERM + x.term) for x in i.lines.held)]:
            if (source, stat, value) not in done:
                skipped.setdefault((source, stat, value), why)
    unread = tuple((*k, w) for k, w in sorted(skipped.items()) if _is_unread(k[1], w))
    split_rows = [x for x in support_rows if x[0][8:] in {k[0] for k in own}]
    out = DotScore(community, "scored", (), rule, community.dps + ailment_dps + dot_dps + decay_dps, community.dps, ailment_dps, dot_dps,
                   decay_dps, res, wither, tuple(dots), dec, own, tuple(consumed), tuple((*k, w) for k, w in sorted(skipped.items())), unread,
                   _coverage(scorer, community, consumed, split_rows, unread), community.coverage, NOT_MODELLED)
    return replace(out, digest=content_hash(out.as_dict()))
