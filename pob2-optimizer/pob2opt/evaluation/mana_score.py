"""The dps a build can pay for (#316, opt-in): `ClientScorer.score_mana(build, enemy)`. Spec: docs/specs/mana-pace.md.

The community score uses the skill at its full rate for the whole fight. Here the rate is what the Mana pool, the recovery and the cost of a
use allow over the fight window (`combat.resource_pace`), so maximum Mana, Mana recovery and cost stats change the dps. A cost paid in Life
is paced by the Life pool the same way and is taken from the survival, once: a scorer with the mana and leech options takes it itself. `score()` and every pinned digest are unchanged.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..combat import granted_buffs, mana_model, modifiers, resource_pace as pace, skill_timing_mods as tm
from ..domain.identity import content_hash

SCHEMA = "evaluation.mana_score/1"
SUFFIX = "+mana-pace"
NOT_MODELLED = (
    "Mana the enemy's hits take (Mind Over Matter) and Mana spent on skills are scored apart: neither lowers the pool of the other",
    "Mana flasks, leech, recovery on hit and on kill count only with their opt-in snapshots (flasks, leech)",
    "costs that grow with maximum Mana, and Energy Shield, Rage or Ward costs, are not paced",
    "deployed skills are not paced (`score_deployed` reads no Mana)",
    "a support's own cost stats count only with the action stats snapshot (actions), beyond its cost multiplier",
)
POOL_NAMES = {"base_maximum_mana": ("Mana",), "maximum_mana_+%": ("Mana",),
              **{s: (s,) for s in (*pace.FREE_USE, *pace.NO_COST)}}


@dataclass(frozen=True)
class ManaScore:
    """community: the `Score` at the full use rate. share: the part of that rate the pools pay for over the window. dps, rate: community x
    share. mana, life: the pool, the cost and recovery per second at the full rate, the pool's own share and the seconds until it is empty.
    survival: with the Life the skill costs taken from the pool between the enemy's hits (the community's when it costs none)."""

    community: object
    status: str = "scored"
    dps: Fraction | None = None
    rate: Fraction | None = None
    share: Fraction | None = None
    mana: dict = field(default_factory=dict)
    life: dict = field(default_factory=dict)
    survival: dict | None = None
    consumed: tuple = ()
    moved: tuple = ()
    coverage: Fraction = Fraction(0)
    ranked: bool = False
    reasons: tuple = ()
    not_modelled: tuple = ()
    rule: str = ""
    digest: str = ""

    def as_dict(self):
        out = {f: _plain(getattr(self, f)) for f in self.__dataclass_fields__ if f != "community"}
        return {"schema": SCHEMA, **out, "community_digest": self.community.digest}


def _plain(x):
    if isinstance(x, Fraction):
        return str(x)
    if isinstance(x, float) and not math.isfinite(x):
        return str(x)
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (tuple, list)):
        return [_plain(i) for i in x]
    return x


def _sig(x):
    return x if x is None else float(f"{float(x):.12g}")


def _mana_gain(scorer, build, probe, paid, raw, attack):
    """(passive, gained) Mana per second: from the leech model's recovery when it ran, else regeneration and the gains of `mana_model`."""
    survival, rate = probe["survival"], probe["rate"]
    if "recovery" in survival:
        r = survival["recovery"]
        gained = float((r["leech"].get("mana") or {}).get("rate", 0.0)) + float(r["on_hit"]["mana"])
        return float(r["mana_per_s"]) - gained, gained
    got = modifiers.collect(scorer.passives, scorer.gear, scorer.weapons, tuple(build.nodes), tuple(build.items), scope="all",
                            jewels=tuple(build.jewels), jewel_index=scorer.replay.jewel_index,
                            **modifiers.options_of(scorer.passives, build.class_name, build.ascendancy))
    b, bound = probe["breakdown"], probe["bound"]
    out = mana_model.report(scorer.rules, probe["totals"]["Mana"], got.rows, raw, probe["flags"], paid=bound.amount,
                            cost={**paid, "mana_increase": 0, "mana_efficiency": 0}, drain_per_minute=bound.rate_per_minute or 0,
                            rate=rate * bound.strikes * scorer._hits(build), attack=attack, physical_per_use=dict(b.after).get("physical", Fraction(0)), hit_pct=b.hit_pct or 0,
                            conditions=build.conditions, counts=dict(build.counts))
    reg = mana_model.regeneration(scorer.rules, probe["totals"]["Mana"], got.rows, probe["flags"], build.conditions, dict(build.counts))
    # `regeneration` rounds to 0.1 for the report; the pace uses the rate itself
    regen = 0.0 if reg["no_regeneration"] else reg["base"] * max(1 + reg["increase"] / 100, 0) * reg["more"]
    flask = float(survival["flasks"]["mana_per_s"]) if "flasks" in survival else 0.0
    return regen + flask, float(out["leech"]) + float(out["on_hit"])


def _life_gain(survival):
    if "recovery" in survival:
        r = survival["recovery"]
        gained = float((r["leech"].get("life") or {}).get("rate", 0.0)) + float(r["on_hit"]["life"])
        return float(r["life_per_s"]) - gained, gained
    return (float(survival["flasks"]["life_per_s"]) if "flasks" in survival else 0.0), 0.0


def _survival(scorer, build, enemy, survival, spent_per_s, share):
    """The community's survival with what the skill pays taken out once. A scorer with recovery per use (the leech option) runs it again at the
    paced rate, whichever pool paces. Its timeline takes the Life and Energy Shield paid itself with the mana option (`combat.paid_pools`); for
    any other scorer the Life spent lowers `Build.extra_life_per_s`."""
    recovers = "recovery" in survival
    taken = 0.0 if recovers and scorer.mana else spent_per_s
    if recovers and share != 1:
        survival = scorer._score(build, enemy, {"pace": share}).survival
    if taken:
        less = replace(build, extra_life_per_s=build.extra_life_per_s - taken)
        survival = {**survival, "survives": survival["survives"] and scorer._score(less, enemy, {"pace": share}).survival["survives"]}
    pays = spent_per_s or {"life_sustain", "energy_shield_sustain"} & set(survival.get("recovery", ()))
    return {**survival, "life_spent_per_s": _sig(spent_per_s)} if pays else survival


def raw_rows(scorer, build):
    """[(source, stat id, value)] of the nodes, worn items, jewels and socketed cores (Bonded lines behind their gate)."""
    return list(scorer.raw_stats(build)) + list(modifiers.socketed_stats(
        scorer.passives, scorer.gear, scorer.weapons, tuple(build.nodes), tuple(build.items),
        **modifiers.options_of(scorer.passives, build.class_name, build.ascendancy)))


def skill_cost(scorer, build, bound, flags, declared=()):
    """(raw rows, `skill_timing_mods.read` of them, the cost): the one cost of the scored skill for its pace, its report and the survival. The
    rows are the build's, the cores', the skill's and supports' own (with the action stats snapshot) and the declared ones."""
    raw = raw_rows(scorer, build) + scorer._cost_rows(build, declared) + [tuple(r) for r in declared]
    tags = scorer.replay.skill_tags(build.skill)
    mods = tm.read(raw, tags, "Attack" in tags, flags)
    return raw, mods, amounts(bound, mods, raw)


def amounts(bound, mods, raw):
    """The whole units of one use and "drain", the costs per minute, of a bound skill; the Mana the build's buffs drain is in it."""
    drain = tm.drain(bound.rate_per_minute, mods)
    return {**tm.cost(bound.amount or 0, mods), "drain": {**drain, "mana": drain["mana"] + granted_buffs.mana_drain(raw)}, "mana_increase": mods["mana_increase"],
            "mana_efficiency": mods["mana_efficiency"] + mods["cost_efficiency"]}


def score_mana(scorer, build, enemy):
    rule = scorer.rule + SUFFIX
    probe = {}
    community = scorer._score(build, enemy, probe)

    def refused(*reasons):
        return ManaScore(community, "refused", reasons=reasons, rule=rule)
    if community.status != "scored":
        return refused("community score refused", *community.reasons)
    if build.hands:
        probe = {}
        scorer._score_one(build, enemy, probe, hand=build.hands[0])
        probe["survival"] = community.survival  # the recovery of the whole cycle, not of one hand
    bound, rate, flags = probe["bound"], float(community.rate), probe["flags"]
    probe["rate"] = community.rate
    tags = scorer.replay.skill_tags(build.skill)
    attack = "Attack" in tags
    raw, mods, paid = skill_cost(scorer, build, bound, flags)
    movement = bool({"Movement", "Travel"} & set(tags))
    free_cost = any(v and s in pace.NO_COST and (pace.NO_COST[s] is None or movement) for _, s, v in raw)
    if free_cost:
        mods["no_mana_cost"] = True
        paid = amounts(bound, mods, raw)  # no Mana cost, a coin's included
    drains = {k: v / 60 for k, v in paid["drain"].items()}
    passive, gained = _mana_gain(scorer, build, probe, paid, raw, attack)
    life_passive, life_gained = _life_gain(probe["survival"])
    free = pace.free_use(raw, spell="Spell" in tags, melee=attack and "Melee" in tags)
    totals = probe["totals"]
    mana = pace.Resource(float(totals["Mana"]), paid["mana"], drains["mana"], passive, gained)
    life = pace.Resource(float(max(totals["Life"] - 1, 0)), paid["life"], drains["life"], life_passive, life_gained)
    window = float(enemy.window_s)
    shares = {"mana": pace.share(mana, rate, window, bool(free)), "life": pace.share(life, rate, window)}
    got = Fraction(repr(_sig(min(shares.values()))))

    def shown(name, res):
        empty = pace.seconds_to_empty(res, rate)
        return {"pool": res.pool, "cost_per_use": res.per_use, "cost_per_s": _sig(res.per_use * rate + res.drain),
                "recovery_per_s": _sig(res.passive), "recovery_from_use_per_s": _sig(res.gained), "share": _sig(shares[name]),
                "seconds_to_empty": None if (free and name == "mana") else _sig(empty)}
    names = {**{s: tm.ROW_NAMES.get(s, ()) for s in tm.VOCAB}, **POOL_NAMES}
    pays_mana, pays_life = bool(bound.amount or paid["mana"] or bound.rate_per_minute and not free_cost), bool(paid["life"] or drains["life"])
    consumed = [t for t in mods["consumed"] if tm.VOCAB[t[1]] == "cost" and (pays_mana or pays_life)]
    if pays_mana or pays_life:
        consumed += [(src, s, v) for src, s, v in raw if s in free or (s in pace.NO_COST and free_cost)]
    cov, moved = scorer._count_consumed(community, consumed, names)
    out = ManaScore(community, "scored", community.dps * got, community.rate * got, got, shown("mana", mana), shown("life", life),
                    _survival(scorer, build, enemy, community.survival, (paid["life"] * rate + drains["life"]) * float(got), got), tuple(consumed), moved, cov, cov >= scorer.threshold,
                    (), NOT_MODELLED, rule)
    return replace(out, digest=content_hash(out.as_dict()))
