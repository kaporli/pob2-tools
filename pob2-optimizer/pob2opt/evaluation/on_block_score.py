"""Score a build with what its blocks and parries set off (#372, opt-in). See docs/specs/block.md.

`ClientScorer.score_on_block` calls this. `score_block` counts the blocks and parries, `score_uptime` weighs the charges and conditions they
give, `combat.on_block` holds the rest. The dps is the uptime weighted dps times what `score_block` makes of the community one, so a stat is
read by one of the two only.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, fields, replace
from fractions import Fraction

from ..combat import block, elemental, on_block, uptime
from ..domain.identity import content_hash

NOT_MODELLED = (
    "the charges and conditions a block gives do not change the block chance back (one pass)",
    "blocks come as a random stream in the condition uptimes: a regular attacker gives slightly more uptime",
    "the uses the active block takes away still count in the charges gained on hit",
    "Chill, Intimidate, Enfeeble, Critical Weakness, poison, Corrupted Blood, ground and reflected damage on block: not modelled",
    "a Shock on block is not combined with the Shock of the build's own hits (score_elemental)",
)


@dataclass(frozen=True)
class OnBlockScore:
    """block: the `BlockScore`. uptime: the `UptimeScore`. dps: with both and `effects`. survival: `block.survival`, with the Armour of blocks."""
    block: object
    status: str  # "scored" or "refused"
    dps: Fraction | None = None
    survival: dict | None = None
    rates: dict = field(default_factory=dict)  # events per second
    effects: dict = field(default_factory=dict)
    uptime: object = None
    consumed: tuple = ()
    skipped: tuple = ()
    not_modelled: tuple = ()
    reasons: tuple = ()
    rule: str = on_block.RULE
    digest: str = ""

    def as_dict(self):
        out = {f.name: getattr(self, f.name) for f in fields(self) if f.name not in ("block", "uptime", "digest")}
        out["dps"] = None if self.dps is None else str(self.dps)
        out["survival"] = None if self.survival is None else {k: str(v) if isinstance(v, float) and not math.isfinite(v) else v
                                                              for k, v in self.survival.items()}
        return {"schema": "evaluation.on_block_score/1", **out, "block_digest": self.block.digest,
                "uptime": None if self.uptime is None else self.uptime.as_dict()}


def _mixed(a, b, share):
    """Survival when `share` of the hits meet the player of `b`: the damage per hit is a mean, so the counts are a harmonic one."""
    out = dict(a)
    for k in ("hits", "total_hits", "ehp", "time_to_death"):
        x, y = a.get(k), b.get(k)
        if x is None or y is None or x <= 0 or y <= 0:
            continue
        rest = (1 - share) / x + share / y
        out[k] = math.inf if rest == 0 else 1 / rest
    if out.get("time_to_death") is not None and "window_s" in out and "recovery" not in out:
        out["survives"] = out["time_to_death"] > out["window_s"]  # a recovery timeline answers for the player without the Armour: a floor
    return out


def score_on_block(scorer, build, enemy, scenario=None, uptime_scenario=None):
    scenario, asked = scenario or block.Scenario(), uptime_scenario or uptime.Scenario()
    got = scorer.score_block(build, enemy, scenario)

    def refused(*reasons, up=None):
        return OnBlockScore(got, "refused", uptime=up, reasons=tuple(reasons), rule=scorer.rule + "+" + on_block.RULE)
    if got.status != "scored":
        return refused(*got.reasons)
    twice = sorted({"block", "active_block", "parry"} & set(asked.events))
    if twice:
        return refused("on block: score_block counts these events, do not declare them: " + ", ".join(twice))
    raw = scorer.raw_stats(build) + [tuple(r) for r in scenario.stats] + [(label, st, v) for st, v, label in asked.stats]
    hits = float(enemy.hit.hit_rate)
    share = float(got.defence["active_share"])
    parry = got.parried is not None and bool(got.active.get("every"))
    chance = min(1.0, float(got.defence["blocks_per_s"]) / hits) if hits else 0.0  # per enemy hit, one that is evaded included
    rates = {"block": chance * hits, "active_block": share * hits, "parry": share * hits if parry else 0.0}

    skill_tags, kind = scorer.replay.skill_tags(build.skill), got.defence["hit_kind"]
    attack, use_s = "Attack" in skill_tags, 1 / float(got.community.rate)
    skill = [build.skill, build.part]
    once = skill in scorer.block["skills"]["consume_parried_on_hit"]
    parried = on_block.parried_share(got.active, float(got.parried["duration_s"]), use_s, once) if parry else 0.0
    if got.parried is not None and asked.parried_uptime is not None:
        return refused("on block: score_block gives the time the enemy is Parried, do not declare it")
    frenzy = on_block.total(raw, on_block.FRENZY)
    sources = asked.sources + ((("frenzy", "block", max(0, min(100, frenzy)), on_block.FRENZY),) if frenzy > 0 else ())
    sc = replace(asked, events={**asked.events, **rates}, sources=sources, stats=asked.stats + tuple((st, v, src) for src, st, v in scenario.stats),
                 parried_uptime=parried if got.parried is not None else asked.parried_uptime)
    try:
        up = scorer.score_uptime(build, enemy, sc)
    except ValueError as exc:
        return refused("uptime: " + str(exc))
    if up.weighted_dps is None:
        return refused(*up.reasons, up=up)

    effects, consumed, skipped = {"parried_share": parried}, [], []
    factor = 1.0

    def used(stat, why=None):
        for r in raw:
            if r[1] == stat:
                (skipped.append((*r, why)) if why else consumed.append(tuple(r)))
    for stat, event in on_block.EVENT_STATS.items():
        unread = stat == on_block.PENETRATION and getattr(scorer.replay, "conversion", None) is None
        used(stat, "needs the damage conversion snapshot" if unread else None if rates[event] else f"no {event}")
    used(on_block.FRENZY, None if rates["block"] else "no block")

    for stat, (needs, tag) in on_block.NEXT.items():
        value = on_block.total(raw, stat)
        if not value:
            continue
        if not parry or kind != needs or not attack or tag not in skill_tags:
            used(stat, "needs a Parry of the other kind of hit and an attack of its kind")
            continue
        row = {"source": stat, "stat": stat, "name": "Damage", "kind": "INC", "value": value, "damage_types": None, "tags_required": ("Attack",),
               "keywords_required": (), "requires": ()}
        more = scorer._score(replace(build, extra_rows=tuple(build.extra_rows) + (row,)), enemy)
        if more.status != "scored":
            return refused(*more.reasons, up=up)
        gain = on_block.next_attack(got.active, use_s, float(more.dps / got.community.dps) if got.community.dps else 1.0)
        effects[stat] = gain
        factor *= gain
        used(stat)

    luck = on_block.total(raw, on_block.CRIT_LUCK)
    if luck:
        if parried:
            weight = value = 0.0
            for hand in build.hands or (None,):
                probe = {}
                one = scorer._score_one(build, enemy, probe, hand=hand)
                _, mult, crit, _, _ = probe["ailment_hit"]
                weight += float(one.damage)
                value += float(one.damage) * on_block.crit_luck(float(crit) / 100, float(mult), luck, parried)
            effects["critical_luck"] = value / weight if weight else 1.0
            factor *= effects["critical_luck"]
            used(on_block.CRIT_LUCK)
        else:
            used(on_block.CRIT_LUCK, "no Parried enemy")

    shock = min(100, on_block.total(raw, on_block.SHOCK))
    if shock > 0:
        snap = getattr(scorer, "elemental", None)
        if snap is None or not rates["block"]:
            used(on_block.SHOCK, "no block" if snap else "needs the elemental snapshot (the magnitude of a Shock)")
        else:
            inp = elemental.read_stats(raw)
            size = float(snap["constants"]["BaseShockMagnitude"]) * max(0.0, 1 + float(inp.effect_inc["shock"]) / 100)
            size = min(size, float(elemental.SHOCK_MAXIMUM + inp.max_add["shock"]))
            time = on_block.window(hits, chance * shock / 100, on_block.SHOCK_S)
            effects["shock"] = {"uptime": time, "magnitude_pct": size}
            factor *= 1 + time * size / 100
            used(on_block.SHOCK)

    survival = dict(got.survival)
    armour = on_block.total(raw, on_block.ARMOUR)
    if armour:
        recent = on_block.window(hits, chance, on_block.RECENTLY_S)
        if recent:
            row = {"source": on_block.ARMOUR, "stat": on_block.ARMOUR, "name": "Armour", "kind": "BASE", "value": armour, "damage_types": None,
                   "tags_required": (), "keywords_required": (), "requires": ()}
            held = scorer.score_block(replace(build, extra_defence_rows=tuple(build.extra_defence_rows) + (row,)), enemy, scenario)
            if held.status != "scored":
                return refused(*held.reasons, up=up)
            survival = _mixed(got.survival, held.survival, recent)
            effects["armour"] = {"uptime": recent, "added": armour}
            used(on_block.ARMOUR)
        else:
            used(on_block.ARMOUR, "no block")

    base = float(got.community.dps)
    dps = up.weighted_dps * (float(got.dps) / base if base else 1.0) * factor
    out = OnBlockScore(got, "scored", Fraction(dps).limit_denominator(10 ** 9), survival, rates, effects, up, tuple(consumed), tuple(skipped),
                       NOT_MODELLED, (), scorer.rule + "+" + on_block.RULE)
    return replace(out, digest=content_hash(out.as_dict()))
