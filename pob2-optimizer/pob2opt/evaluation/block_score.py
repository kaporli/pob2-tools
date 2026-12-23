"""Score a build with block, deflection, evasion caps, Runic Ward and Parry against a declared kind of enemy hit (#372, opt-in).

`ClientScorer.score_block` calls this. The community score gives the pools, the enemy hit and the dps; `combat.block` gives what the hit
meets; `combat.incoming.survival` counts the hits again. A block or deflection the pools already hold (`defence_stats=True`) is replaced, not
added to. See docs/specs/block.md.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, fields, replace
from fractions import Fraction

from ..combat import block, client_rules, incoming, stun, typed_hit
from ..domain.identity import content_hash

NOT_MODELLED = (
    "Parry's and Raise Shield's own damage, and dashes: not scored",
    "Guard, and gains on block of charges, buffs, ailments and curses: not modelled",
    "block recovery: the client holds no reader of virtual_block_recovery_+% (docs/evidence/BLOCK-372)",
    "blocks lost while Light Stunned or Frozen: not modelled (score_stun reports the Light Stun)",
    "increased block per Armour on worn items, and attack speed on the Parry action: not read",
    "flask, leech and recovery timelines of the community score: the hits are counted without them",
)


@dataclass(frozen=True)
class BlockScore:
    """community: the score this one starts from. dps: with the Parried debuff, the time the active block takes and the time the player is
    Heavy Stunned. survival: the hit count with what `defence` lists (`community.survival` is the same without)."""
    community: object
    status: str  # "scored" or "refused"
    dps: Fraction | None = None
    dps_without: Fraction | None = None
    survival: dict | None = None
    defence: dict | None = None
    active: dict | None = None
    parried: dict | None = None
    ward: dict | None = None
    consumed: tuple = ()
    skipped: tuple = ()
    moved: tuple = ()
    coverage: Fraction = Fraction(0)
    ranked: bool = False
    not_modelled: tuple = ()
    reasons: tuple = ()
    rule: str = block.RULE
    digest: str = ""

    def as_dict(self):
        def plain(x):
            if isinstance(x, Fraction):
                return str(x)
            if isinstance(x, float):
                return x if math.isfinite(x) else str(x)
            if isinstance(x, dict):
                return {k: plain(v) for k, v in x.items()}
            if isinstance(x, (tuple, list)):
                return [plain(i) for i in x]
            return x
        out = {f.name: plain(getattr(self, f.name)) for f in fields(self) if f.name not in ("community", "digest")}
        return {"schema": "evaluation.block_score/1", **out, "community_digest": self.community.digest}


def certain(probe, enemy, rules):
    """Damage of a hit that cannot be evaded over the damage of one that can, from the scored hit's own ranges and crit (its second accuracy
    check included)."""
    ranges, multiplier, crit_pct, hit_pct, _ = probe["ailment_hit"]
    if hit_pct >= 100 or not hit_pct:
        return 1.0
    before = {k: (Fraction(lo) + Fraction(hi)) / 2 for k, lo, hi in ranges}
    base = Fraction(crit_pct) * 100 / hit_pct
    sums = [sum(typed_hit.expected(before, enemy.enemy, typed_hit.CritInput(h, base, Fraction(multiplier)), rules)[1].values())
            for h in (100, hit_pct)]
    return float(sums[0] / sums[1]) if sums[1] else 1.0


def _sig(x):
    return x if isinstance(x, (int, str)) or x is None or not math.isfinite(x) else float(f"{x:.12g}")


def _tidy(x):
    if isinstance(x, dict):
        return {k: _tidy(v) for k, v in x.items()}
    return _sig(x) if isinstance(x, float) else x


def score_block(scorer, build, enemy, scenario=None):
    scenario = scenario or block.Scenario()
    snap, kw, stun_snap = scorer.block, scorer.conditions, scorer.stun
    if snap is None or stun_snap is None or not kw or kw.get("block_max_base") is None or "shield_block" not in kw:
        raise ValueError("score_block needs the block, conditions (/3) and stun snapshots (hashes 'block', 'conditions', 'stun')")
    rule = scorer.rule + "+" + block.RULE
    community = scorer._score(build, enemy)

    def refused(*reasons):
        return BlockScore(community, "refused", reasons=reasons, rule=rule)
    if community.status != "scored":
        return refused("community score refused", *community.reasons)
    if "+low-life" in community.rule:  # the conditions `_score` derived hold for the hands scored here too
        from .client_score import LOW_LIFE_WORDS
        build = replace(build, conditions=frozenset(build.conditions) | LOW_LIFE_WORDS)
    # The hands share the defences; the certain hit is the mean of the hands, weighted by their damage.
    probes = []
    for hand in build.hands or (None,):
        probe = {}
        one = scorer._score_one(build, enemy, probe, hand=hand)
        probes.append((probe, float(one.damage)))
    probe = probes[0][0]
    pools, hit = probe["pools"], probe["enemy_hit"]
    if hit.hit_rate is None:
        return refused("block: the enemy hit has no hit rate")
    kind = scenario.hit_kind or getattr(hit, "source", "")
    if not kind:
        return refused("block: declare the kind of the enemy hit (Scenario.hit_kind, or a SourcedHit in the enemy profile)")
    if getattr(hit, "blockable", True) is False:
        scenario = replace(scenario, blockable=False)

    skill = [build.skill, build.part]
    tags = scorer.replay.skill_tags(build.skill)
    attack = "Attack" in tags
    total = sum(d for _, d in probes)
    sure = sum(certain(p, enemy, scorer.rules) * d for p, d in probes) / total if total else 1.0
    always = skill in snap["skills"]["global_always_hit"]
    base_dps = float(community.dps) * (sure if always else 1.0)
    raw = scorer.raw_stats(build) + [tuple(r) for r in scenario.stats]
    sided = {src for src, s, _ in raw if s == client_rules.DOUBLE_ARMOUR and scorer.ascendancy is None}  # one side of a passive is not scored alone (`client_rules.rolls`)
    raw = [r for r in raw if r[1] != client_rules.EVADE_50 or r[0] not in sided]
    classes = {w["base_id"]: w["class_id"] for w in scorer.weapons}
    state = block.worn(snap, build.items, classes)
    totals, rate = probe["totals"], float(community.rate)
    ward_pool = block.ward_state(raw, build.items, scorer.armour, totals["Life"], kw, scorer._ward_cost(build), rate)

    landing = incoming.taken_per_hit(pools, hit, rules=scorer.rules)
    inp = stun.read_stats(stun_snap, raw)
    ot, con = stun_snap["ot"]["character"], stun_snap["constants"]

    def threshold(extra):
        more = stun.read_stats(stun_snap, raw)
        more.threshold_inc += Fraction(extra)
        return stun.taken(stun_snap, more, totals["Life"], totals["EnergyShield"], landing.taken, hit.hit_rate, 0, kind == "strike")["threshold"]
    weighted = stun.taken(stun_snap, inp, totals["Life"], totals["EnergyShield"], landing.taken, hit.hit_rate, 0, kind == "strike")["weighted_damage"]
    player = {"scale": con["HeavyStunDamageScalePlayer"], "modifier": con["HeavyStunThresholdModifierPlayer"],
              "modifier_s": con["HeavyStunModifierDurationPlayer"], "duration_s": Fraction(ot["base_heavy_stun_duration_ms"], 1000),
              "decay_per_s": ot["poise_decay_%_per_second"], "weighted": float(weighted)}
    counts = {"strength": int(totals["Str"]), "intelligence": int(totals["Int"]), **{f"{c}_charges": n for c, n in scenario.charges}}
    counts.update({k: n for k, n in build.spirit_inputs if k == "tribute"})
    luck = int(client_rules.STEALTH_BROKEN in build.conditions and any(s == client_rules.EVADE_LUCKY_STEALTH and v for _, s, v in raw))

    def natural(cap, rolls):
        return incoming.evade_chance(pools.evasion, hit.accuracy, rules=scorer.rules, cap=cap, rolls=rolls)
    try:
        got = block.evaluate(
            snap, raw, state, scenario, kind=kind, shield_base=kw["shield_block"].get(state["off_hand_base"]), base_max=kw["block_max_base"],
            life=totals["Life"], energy_shield=totals["EnergyShield"], armour=pools.armour, evasion=pools.evasion,
            natural_evade=natural, evade_luck=luck, accuracy=hit.accuracy, crit_chance=hit.crit_chance, crit_bonus=hit.crit_bonus,
            hits_per_s=float(hit.hit_rate), ward_pool=ward_pool, player_stun=player, threshold=threshold, attack=attack,
            sure=1.0 if always else sure, use_s=1 / rate, once=skill in snap["skills"]["consume_parried_on_hit"],
            counts=counts)
    except ValueError as exc:
        return refused("block: " + str(exc))

    # What the hit meets becomes damage taken multipliers; the block itself only carries the gains on block.
    taken = dict(getattr(pools, "taken", ()))
    merged = {t: taken.get(t, 1.0) * f for t, f in got["factors"].items()}
    gains, blocks = got["gains"], got["blocks_per_landing"]
    per_block = (gains["life"], gains["mana"] + pools.mana * gains["mana_pct"] / 100, gains["energy_shield"])
    share = min(blocks, 1.0)
    scale = blocks / share if share else 0.0
    known = {f.name: getattr(pools, f.name) for f in fields(incoming.MitigatedDefences) if hasattr(pools, f.name)}
    known.update(taken=tuple(merged.items()), block=(("strike", 100 * share),), block_effect=0, deflection=0, deflect_effect=0,
                 block_gain=tuple(max(g, 0.0) * scale for g in per_block))
    # The chance to evade is already decided: it enters as the cap. A lucky one can pass the client's cap, so it enters as one extra roll.
    cap, passes = got["evade"], got["evade"] > natural(None, 0)
    if passes:
        cap = 100 * (1 - math.sqrt(1 - cap / 100))
    known.update(evade_cap=None, evade_rolls=int(passes), deflect_rolls=0)
    pools2 = incoming.MitigatedDefences(**known)
    hit2 = incoming.sourced(hit, "strike")
    rules = replace(scorer.rules, evade_cap=cap)
    per = incoming.taken_per_hit(pools2, hit2, rules=rules)
    extra = block.ward_as_life(ward_pool, sum(per.taken.values()), float(hit.hit_rate) * got["lands"])
    if extra == math.inf:
        survival = {"hits": math.inf, "total_hits": math.inf, "ehp": math.inf, "time_to_death": math.inf, "survives": True}
    else:
        s = incoming.survival(replace(pools2, life=pools.life + int(extra)), hit2, enemy.window_s, rules=rules)
        survival = {"hits": _sig(s.hits), "total_hits": _sig(s.total_hits), "ehp": _sig(s.ehp), "time_to_death": _sig(s.time_to_death),
                    "survives": not s.dies_before}
    survival["window_s"] = enemy.window_s
    consumed = list(got["consumed"])
    if ward_pool:
        consumed += [tuple(r) for r in raw if r[1] in block.WARD_STATS]
    elif any(r[1] == block.WARD_OFF for r in raw):
        consumed += [tuple(r) for r in raw if r[1] == block.WARD_OFF]
    cov, moved = scorer._coverage_with_ailments(community, consumed, block.ROW_NAMES)
    defence = {"hit_kind": kind, "blockable": scenario.blockable, "block": got["block"], "deflect": got["deflect"], "evade": got["evade"],
               "passive_block": got["passive_block"], "active_share": got["active_share"], "blocks_per_landing": blocks,
               "blocks_per_s": got["blocks_per_s"], "blocked_share": got["blocked_share"],
               "damage_kept": got["factors"], "gain_per_block": {"life": per_block[0], "mana": per_block[1], "energy_shield": per_block[2]},
               "always_hits": always}
    ward_report = None if not ward_pool else {"maximum": ward_pool["maximum"], "regen_per_s": ward_pool["regen_per_s"],
                                              "as_life": extra, "not_read": tuple(ward_pool["not_read"])}
    out = BlockScore(community, "scored", stun.tidy(Fraction(base_dps * got["multiplier"])), community.dps, survival, _tidy(defence),
                     _tidy(got["active"]), _tidy(got["parried"]) if got["parried"] else None, _tidy(ward_report) if ward_report else None,
                     tuple(consumed), tuple(got["skipped"]), moved, cov, cov >= scorer.threshold, NOT_MODELLED, (), rule)
    return replace(out, digest=content_hash(out.as_dict()))
