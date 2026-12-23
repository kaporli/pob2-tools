"""Dreamer's Wrath score of a build (#338, opt-in). See docs/specs/dreamers-wrath.md.

`ClientScorer.score_dreamers_wrath(build, enemy, scenario)` scores a rotation of the build's main attack and Dreamer's Wrath. The
main attack inflicts Decay (the Herald of Chayula's level stat, the Decay layer of `score_ailments`), Dreamer's Wrath makes the
Herald explode on the Decayed target, and the explosion deals the client's chaos damage per Decay consumed as a hit. The level of the
Herald is the granted level (`combat.granted`, #323); the explosion and the use time are the additional effect's rows (links2). The
community score, `score()` and every pinned digest are unchanged; the result carries the rule id `<rule>+dreamers-wrath`.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..catalog import ailments as ailments_catalog, dreamers_wrath as dw_catalog
from ..combat import ailments as ailments_module, dreamers_wrath as dwm, granted
from ..combat.damage_replay import HitRequest
from ..domain.identity import content_hash

SCHEMA = "evaluation.dreamers_wrath_score/1"
SUFFIX = "+dreamers-wrath"


@dataclass(frozen=True)
class DreamersWrathScore:
    """community: the `Score` of the main attack alone (unchanged). herald: the granted level of the Herald and how it was resolved.
    decay: what the Decay layer gives the rotation (per attack, per second, the immunity, the Decay consumed). explosion: the hit of
    one Decay (base damage, modifiers, crit, damage after the enemy). use: the use times and the period. damage_per_use: the expected
    damage of one explosion. explosion_dps and total_dps: per second over the whole rotation (the main attack is used for
    `attack_share` of it). coverage: the community coverage with the rows the explosion hit applied and the Decay stats counted as read."""

    community: object
    status: str = "scored"
    reasons: tuple = ()
    rule: str = ""
    herald: dict | None = None
    decay: dict | None = None
    explosion: dict | None = None
    use: dict | None = None
    consumed: Fraction | None = None
    damage_per_use: Fraction | None = None
    explosion_dps: Fraction | None = None
    main_dps: Fraction | None = None
    total_dps: Fraction | None = None
    coverage: Fraction = Fraction(0)
    coverage_before: Fraction = Fraction(0)
    moved: tuple = ()
    claimed: tuple = ()
    not_modelled: tuple = ()
    digest: str = ""

    def as_dict(self):
        def plain(x):
            if isinstance(x, Fraction) or (isinstance(x, float) and x != x or x in (float("inf"), float("-inf"))):
                return str(x)
            if isinstance(x, dict):
                return {k: plain(v) for k, v in x.items()}
            if isinstance(x, (tuple, list, set)):
                return [plain(i) for i in x]
            return x
        out = {k: plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": SCHEMA, **out, "community_digest": self.community.digest}


NOT_MODELLED = (
    "Proliferation: the explosion and Dreamer's Wrath cause further explosions on other Decayed targets hit (`snap_maximum_proliferation_depth` "
    "1, `herald_of_chayula_active_maximum_proliferation_depth` 20, radius `active_skill_base_area_of_effect_radius` 20 tenths of a metre): one target.",
    "The explosion on a Killing Blow (the Herald's own trigger): it needs a kill rate; the rotation is Dreamer's Wrath on a living target.",
    "Decay with no consumer has no lifetime or cap in the client (none is stated); a rotation that does not pop keeps its stock.",
    "The moment of the explosion inside the use of Dreamer's Wrath and of Decay inside the use of an attack are model choices (end of the use).",
    "Attack speed of Dreamer's Wrath is read in the Herald's skill types (the effect has no Hit type): a speed row tagged Area, Hit or Herald would differ.",
)


def _refused(community, rule, reasons):
    return DreamersWrathScore(community, "refused", tuple(reasons), rule, digest="")


def _stats(part):
    """The stat ids a stat set holds (constants, implicit, ignored, level floats of its first level)."""
    return set(part["constants"]) | set(part["implicit"]) | set(part["ignored"])


def _coverage(scorer, community, explosion, decay_consumed):
    """(coverage, moved): the community coverage with the Decay stats the layer read counted as applied (as `score_ailments` does)
    and the rows the explosion hit applied moved from unapplied to applied. Only stats this path consumes move."""
    from .client_score import _unread
    unread = _unread(community.refused, community.partial)
    applied = {tuple(a[:4]) for a in community.applied}
    unapplied = {tuple(u[:4]) for u in community.unapplied}
    moved = []
    for source, stat, value in decay_consumed:
        if (source, stat) in unread:
            unread.discard((source, stat))
            applied.add((source, stat, "", value))
            moved.append((source, stat, value, "unread Decay stat"))
            continue
        names = ailments_module.ROW_NAMES.get(stat, ())
        found = sorted(u for u in unapplied if u[0] == source and u[1] in names and u[3] == value)
        if found:
            unapplied.discard(found[0])
            applied.add(found[0])
            moved.append((source, stat, value, "unapplied row " + found[0][1]))
    for row in explosion.applied:
        key = tuple(row[:4])
        if key in unapplied:
            unapplied.discard(key)
            applied.add(key)
            moved.append((key[0], key[1], key[3], "row applied by the explosion hit"))
    units = len(applied) + len(unapplied) + len(unread)
    return (Fraction(len(applied), units) if units else Fraction(1)), tuple(moved)


def _per_decay(explode, one, consumed, whole):
    """(damage after the enemy, ranges) of an explosion that consumes `consumed` Decay, per Decay. one: the hit of one Decay. whole: damage is
    in whole numbers (#388, `client_hits.whole`). The rounding is that of the whole hit, not of one Decay; an average of Decay that is not
    whole is read between the hits of the two whole numbers around it."""
    if not whole or not consumed:
        return sum(dict(one.after).values(), Fraction(0)), one.ranges
    consumed, low = Fraction(consumed), int(consumed)
    share = consumed - low
    hits = [(w, explode(n)) for w, n in ((1 - share, low), (share, low + 1)) if w and n]
    ranges = {}
    for w, b in hits:
        for t, lo, hi in b.ranges:
            a = ranges.get(t, (0, 0))
            ranges[t] = (a[0] + w * lo / consumed, a[1] + w * hi / consumed)
    return (sum(w * sum(dict(b.after).values(), Fraction(0)) for w, b in hits) / consumed, tuple((t, *r) for t, r in sorted(ranges.items())))


def score_dreamers_wrath(scorer, build, enemy, scenario):
    rule = scorer.rule + SUFFIX
    snap, granted_snap = scorer.dreamers_wrath, scorer.granted
    if snap is None or granted_snap is None:
        raise ValueError("score_dreamers_wrath needs the Dreamer's Wrath and granted skills snapshots "
                         "(dreamers_wrath=, granted= in from_client hashes)")
    if scorer.ailments is None or scorer.skill_dot is None:
        raise ValueError("score_dreamers_wrath needs the ailments and skill_dot snapshots (the Decay layer)")
    dwm.check(scenario)
    herald_id, herald = dw_catalog.effect(snap, "primary")
    active_id, active = dw_catalog.effect(snap, "additional")
    # The level of the Herald is the granted level; Dreamer's Wrath carries the gem's level.
    node = scenario.source.split("/", 1)[1] if scenario.source.startswith("node/") else None
    if node is not None and node.isdigit() and int(node) not in build.nodes:
        community = scorer._score(build, enemy)
        return _refused(community, rule, [f"the build does not allocate {scenario.source}, which grants the Herald of Chayula"])
    try:
        made = granted.for_build(granted_snap, scorer, build, scenario.source, source_level=scenario.source_level,
                                 supports=scenario.supports, item_gate=scenario.item_gate)
    except ValueError as exc:
        return _refused(scorer._score(build, enemy), rule, ["granted level: " + str(exc)])
    primary = next((g for g in made if g.effect_id == herald_id and g.role == "primary"), None)
    extra = next((g for g in made if g.effect_id == active_id and g.role == "additional"), None)
    if primary is None or extra is None:
        return _refused(scorer._score(build, enemy), rule, [f"{scenario.source} does not grant {herald_id} with {active_id}"])
    level = primary.level
    part1 = dw_catalog.stat_set(snap, "primary", 1)[1]
    part2 = dw_catalog.stat_set(snap, "primary", 2)[1]
    dw_set = dw_catalog.stat_set(snap, "additional", 1)[1]
    # What the path relies on, checked against the client rows.
    for part, name in ((part2, "global_always_hit"), (part2, "cannot_inflict_decay"), (part1, "base_deal_no_damage"), (dw_set, "base_deal_no_damage")):
        if name not in _stats(part):
            return _refused(scorer._score(build, enemy), rule, [f"the client stat set {part['set_id']} no longer holds {name}"])
    per_decay = part2["constants"].get("skill_deal_X_chaos_damage_per_decay_consumed")
    if type(per_decay) is not int or per_decay <= 0:
        return _refused(scorer._score(build, enemy), rule, ["the explosion has no chaos damage per Decay consumed in the client"])
    ails_scenario = ailments_module.Scenario(enemy_level=scenario.enemy_level, stats=tuple(scenario.stats),
                                             conditions=frozenset(scenario.conditions),
                                             dot_skills=((herald_id, level, 1),) + tuple(scenario.dot_skills))
    ails = scorer.score_ailments(build, enemy, ails_scenario)
    community = ails.community
    if ails.status != "scored" or ails.decay is None:
        return _refused(community, rule, list(ails.reasons) or ["the Decay layer found no Decay source"])
    # Decay per main use: per-hit sources are per second at the hit rate; divide by the use rate.
    rate = community.rate
    per_use = sum((g["per_second"] for g in ails.decay["gains"] if "per_hit" in g), Fraction(0)) / rate
    per_second = sum((g["per_second"] for g in ails.decay["gains"] if "per_hit" not in g), Fraction(0))
    immune_s = snap["rules"]["immune_seconds"]
    # The explosion: a hit of the Herald's types with the base damage of the Decay consumed, at the Herald's level.
    counts = dict(build.counts)
    applied_buffs = scorer._resolve_buffs(build) if build.buffs else None
    request = HitRequest(0, herald_id, level, "target", enemy=enemy.enemy, part=2, character=(build.class_name, build.level),
                         nodes=tuple(build.nodes), items=tuple(build.items), conditions=build.conditions, counts=counts,
                         rewards=build.rewards, jewels=tuple(build.jewels), choices=tuple(build.choices),
                         enemy_states=tuple(build.enemy_states), ascendancy=build.ascendancy, distance=build.distance,
                         buffs=applied_buffs, base_damage=(("chaos", per_decay),))
    try:
        hit, speed = scorer.replay.unweighted_hit(request)
        use_us = scorer.replay.use_time_us(active_id, level, "attack", 0, speed, 100)[0]
    except ValueError as exc:
        return _refused(community, rule, ["explosion: " + str(exc)])
    attack_s = 1 / rate
    use_s = Fraction(use_us, 10 ** 6)
    cyc = dwm.cycle(attacks=scenario.attacks_per_use, attack_s=attack_s, use_s=use_s, decay_per_attack=per_use,
                    decay_per_second=per_second, immune_s=immune_s)
    b = hit.breakdown
    per_decay_damage, ranges = _per_decay(lambda n: scorer.replay.unweighted_hit(replace(request, base_damage=(("chaos", per_decay * n),)))[0].breakdown,
                                          b, cyc["consumed"], getattr(scorer.replay, "hit_rules", False))
    damage = cyc["consumed"] * per_decay_damage
    explosion_dps = damage / cyc["period_s"]
    main_dps = community.dps * cyc["attack_share"]
    decay_consumed = [c for c in ails.consumed if ailments_catalog.VOCAB.get(c[1], ("",))[0].startswith("decay")]
    cov, moved = _coverage(scorer, community, b, decay_consumed)
    indicator = part1["levels"][str(level)]["floats"].get("skill_show_decay_indicator_when_enemies_have_X_decay")
    out = DreamersWrathScore(
        community, "scored", (), rule,
        herald={"effect": herald_id, "additional": active_id, "source": scenario.source, "level": level, "base_level": primary.base_level,
                "bonus": primary.bonus, "limited_by": primary.limited_by, "bonus_rows": [list(r) for r in primary.bonus_rows],
                "skipped_rows": [list(r) for r in primary.skipped_rows]},
        decay={"per_attack": per_use, "per_second": per_second, "immune_seconds": immune_s, "attacks_per_use": scenario.attacks_per_use,
               "attacks_counted": cyc["attacks_counted"], "attacks_in_immunity": cyc["attacks_in_immunity"],
               "consumed": cyc["consumed"], "accrual_seconds": cyc["accrual_s"], "multiplier": ails.decay["multiplier"],
               "indicator": indicator, "gains": ails.decay["gains"]},
        explosion={"chaos_per_decay": per_decay, "damage_per_decay_after_enemy": per_decay_damage,
                   "ranges_per_decay": [[t, lo, hi] for t, lo, hi in ranges], "crit_pct": b.crit_pct, "base_crit_pct": b.base_crit_pct,
                   "crit_multiplier": b.crit_multiplier, "hit_pct": b.hit_pct, "speed_pct": speed,
                   "modifiers": [list(m) for m in b.applied], "unapplied": [list(m) for m in b.unapplied]},
        use={"attack_seconds": attack_s, "wrath_seconds": use_s, "period_seconds": cyc["period_s"], "attack_share": cyc["attack_share"],
             "attack_rate": rate},
        consumed=cyc["consumed"], damage_per_use=damage, explosion_dps=explosion_dps, main_dps=main_dps,
        total_dps=main_dps + explosion_dps, coverage=cov, coverage_before=community.coverage, moved=moved,
        claimed=tuple((e, s, r) for e, d in sorted(dwm.CLAIMS.items()) for s, r in sorted(d.items())), not_modelled=NOT_MODELLED)
    return replace(out, digest=content_hash(out.as_dict()))
