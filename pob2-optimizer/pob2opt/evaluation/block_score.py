"""Score a build with block, deflection, evasion caps, Runic Ward and Parry against a declared kind of enemy hit (#372, opt-in).

`ClientScorer.score_block` calls this. The community score gives the pools, the enemy hit and the dps; `combat.block` gives what the hit
meets; `combat.incoming.survival` counts the hits again. A block or deflection the pools already hold (`defence_stats=True`) is replaced, not
added to. See docs/specs/block.md.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, fields, replace
from fractions import Fraction

from ..combat import block, client_rules, crowd_control, elemental_taken, incoming, stun, sustain, typed_hit, window
from ..domain.identity import content_hash

NOT_MODELLED = (
    "the own hit of Parry and Raise Shield: scored with a declared gem level only, without flat added damage; its Stun and area are not",
    "charges, conditions and debuffs blocks set off: score_on_block",
    "block recovery: the client holds no reader of virtual_block_recovery_+% (docs/evidence/BLOCK-372)",
    "the dps a Light Stun or a Freeze costs: score_stun, score_elemental",
    "attack speed on the Parry action: not read",
    "hits, total_hits, ehp and time_to_death count no recovery over time; survives does, with the recovery options of the scorer",
    "leech from the damage a Parry adds: not in the recovery",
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


def implicit_rows(scorer, build, raw):
    """The fixed implicit stats of the worn weapon bases this model reads and the item does not list itself."""
    from ..catalog.block import GRANTS
    out = []
    for it in build.items:
        if it.get("slot") in ("Weapon 1", "Weapon 2") and isinstance(it.get("base_id"), str):
            source = f"item:{it['slot']}:"
            listed = {st for src, st, _ in raw if src.startswith(source)}
            out += [(source + "implicit", st, v) for st, v in scorer.replay.weapon_implicit_stats(it["base_id"])
                    if (st in block.VOCAB or st in GRANTS) and st not in listed]
    return out


def staff_skill(scorer, build):
    """The skill is one that only a Quarterstaff can use."""
    return scorer.replay.weapon_classes(build.skill) == {"Warstaff"}


def own_hit(scorer, build, enemy, action, level, items, raw):
    """Damage of the active block's own hit on the enemy. A shield's hit is its added physical damage for each 5 of the shield's own rating,
    times the gem level's multiplier; the least and the most are resolved apart and averaged. Flat added Attack damage is not added. A
    weapon's Parry is that weapon's hit. It always hits. What the build's own skill has (supports, charges, gem options) does not join."""
    shield = action["effect"] == "ShieldBlockPlayer"
    extra = [] if shield else [r for r in raw if r[1] == block.PARRY_DAMAGE]
    cold = 0 if shield else sum(v for _, st, v in raw if st == block.PARRY_COLD)
    rows = tuple({"source": src, "stat": st, "name": "Damage", "kind": "INC", "value": v, "damage_types": None, "tags_required": ("Attack",),
                  "keywords_required": (), "requires": ()} for src, st, v in extra)
    one = replace(build, skill=action["effect"], skill_level=level, part=1, supports=(), charges=None, support_effects=None, speed_pct=100,
                  extra_increased=(), extra_more=(), extra_rows=rows, only_types=(), always_hit=True, base_damage=(), triggered_us=None,
                  extra_gain=(("SkillPhysicalDamageConvertToCold", min(100, cold)),) if cold > 0 else ())
    applied = scorer._resolve_buffs(build) if build.buffs and scorer.buffs is not None else None
    if "shield_damage" in action:
        rating, least, most = action["shield_damage"]
        worn = items.get("Weapon 2", {})
        chunks = int(worn.get("Armour", 0) + (worn.get("Evasion", 0) if rating == "armour_evasion" else 0)) // 5
        if chunks <= 0:
            return 0.0
        hits = [scorer.replay.unweighted_hit(scorer._request(replace(one, base_damage=(("physical", n * chunks),)), enemy, dict(build.counts), None,
                                                             applied))[0] for n in (least, most)]
    else:
        hand = "Weapon 2" if action["effect"] in ("ParrySwordPlayer", "ParryDaggerPlayer") else "Weapon 1"
        hits = [scorer.replay.resolve(scorer._request(one, enemy, dict(build.counts), hand, applied))[1]]
    return sum(float(sum(dict(h.breakdown.after).values())) for h in hits) / len(hits)


def light_stun(scorer, build, raw, totals, damage, hit_rate, evade_pct, melee):
    """f(extra percent of Stun Threshold) -> the `stun.taken` result of the enemy's hits, by the path `score_stun` takes for this scorer."""
    snap = scorer.stun
    if scorer.actions is None:
        def first(extra=0):
            inp = stun.read_stats(snap, raw)
            inp.threshold_inc += Fraction(extra)
            return stun.taken(snap, inp, totals["Life"], totals["EnergyShield"], damage, hit_rate, evade_pct, melee)
        return first
    tags = scorer.replay.skill_tags(build.skill)
    rows = raw + scorer._action_rows(build, raw)
    got = crowd_control.read(rows, tags, "Attack" in tags, crowd_control.Scenario())
    inp = stun.read_stats(snap, [r for r in rows if r[1] not in crowd_control.THRESHOLD])
    pools = {"life": totals["Life"], "energy_shield": totals["EnergyShield"]}
    return lambda extra=0: crowd_control.suffered(snap, got, inp, 0, pools, totals, damage, hit_rate, evade_pct, melee,
                                                  Fraction(scorer.actions["rules"]["recently_s"]), Fraction(extra))[1]


def moving(scorer, build, raw, totals):
    """Percent of the movement speed a dodge roll takes: the stats without a condition, and the worn armour (`combat.movement`)."""
    from ..combat import movement
    from . import movement_score as ms
    rows = raw + ms.socketed_rows(scorer, build)
    return float(movement.total_percent(movement.collect(rows), {}, totals, sum(v for _, _, v in ms.armour_permyriad(scorer, build)))[0])


def _again(build, probe):
    """The rerun of the recovery timeline of a scored build (`sustain.steady`, `sustain_score.Run.again`), None when nothing recovers. The hands
    share one recovery."""
    return (probe["hands"][0][1] if build.hands else probe).get("recovery")


def score_block(scorer, build, enemy, scenario=None):
    scenario = scenario or block.Scenario()
    snap, kw, stun_snap = scorer.block, scorer.conditions, scorer.stun
    if snap is None or stun_snap is None or not kw or kw.get("block_max_base") is None or "shield_block" not in kw:
        raise ValueError("score_block needs the block, conditions (/3) and stun snapshots (hashes 'block', 'conditions', 'stun')")
    rule = scorer.rule + "+" + block.RULE
    seen = {}
    community = scorer._score(build, enemy, seen)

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
    raw += implicit_rows(scorer, build, raw)
    classes = {w["base_id"]: w["class_id"] for w in scorer.weapons}
    try:
        state = block.worn(snap, build.items, classes, raw, scenario.active_skill)
    except ValueError as exc:
        return refused("block: " + str(exc))
    totals, rate = probe["totals"], float(community.rate)
    own = probe["items"]
    item_armour = sum(v["Armour"] for v in own.values())
    crit, hit_pct, uses = probe["ailment_hit"][2:]
    crits = 1 - (1 - float(crit) * float(hit_pct) / 10 ** 4) ** (block.RECENTLY_S * float(uses))  # share of the time with a critical hit recently
    sprinting = "sprinting" in scenario.conditions
    ward_pool = block.ward_state(raw, build.items, scorer.armour, totals["Life"], kw, scorer._ward_cost(build), rate, level=build.level,
                                 item_defences=own, crit_recently=crits, sprinting=sprinting)
    shield_base = kw["shield_block"].get(state["off_hand_base"])

    # Damage the block chance itself gives: the score again with it, whatever kind of hit the enemy deals.
    fed_used, fed_rows = set(), [tuple(r) for r in raw if r[1] in block.DAMAGE_STATS]
    if fed_rows:
        held = block.read(raw, state, scenario, energy_shield=totals["EnergyShield"], ward_maximum=ward_pool["maximum"] if ward_pool else 0,
                          item_armour=item_armour)
        chance = block.block_chance(held, state, "strike", shield_base, kw["block_max_base"])["chance"]
        main = attack and "Weapon 1" in (build.hands or ("Weapon 1",))
        added, fed_used = block.damage_of_block(raw, chance, main, main and staff_skill(scorer, build))
        rows = tuple({"source": "block chance", "stat": st, "name": name, "kind": "BASE", "value": v, "damage_types": None, "tags_required": ("Attack",),
                      "keywords_required": (), "requires": ()} for st, name, v in (("added minimum", "PhysicalMin", added["min"]),
                                                                                    ("added maximum", "PhysicalMax", added["max"])) if v)
        fed = 0.0
        for hand in build.hands or (None,):
            more = rows if hand in (None, "Weapon 1") else ()   # the added damage is the main hand's
            one = scorer._score_one(replace(build, extra_rows=tuple(build.extra_rows) + more), enemy, hand=hand)
            if one.status != "scored":
                return refused("damage per block chance", *one.reasons)
            fed += float(one.damage)
        base_dps *= fed / total if total else 1.0
    fed_skipped = [(*r, "no block chance, or not a hit of the main hand or a Quarterstaff skill") for r in fed_rows if r[1] not in fed_used]

    landing = incoming.taken_per_hit(pools, hit, rules=scorer.rules)
    ot, con = stun_snap["ot"]["character"], stun_snap["constants"]
    stunning = light_stun(scorer, build, raw, totals, landing.taken, hit.hit_rate, landing.evade_chance, kind == "strike")
    light = stunning()

    def threshold(extra):
        return stunning(extra)["threshold"]
    # A blocked hit still Stuns, and a Stunned or Frozen player cannot block (KeywordPopups Block).
    lands = 1 - float(landing.evade_chance) / 100
    stunned = block.hits_while_stunned(lands * float(light["chance_per_hit"]), float(light["duration_s"]), float(hit.hit_rate))
    frozen = scenario.frozen_share
    if frozen is None and scorer.elemental is not None:
        ice = elemental_taken.from_enemy(scorer.elemental, raw, community.survival, probe, hit.hit_rate, 1, scorer.rules)[0]
        frozen = float(ice["frozen_share"]) if ice else 0.0
    off_share = 1 - (1 - stunned) * (1 - (frozen or 0.0))
    player = {"scale": con["HeavyStunDamageScalePlayer"], "modifier": con["HeavyStunThresholdModifierPlayer"],
              "modifier_s": con["HeavyStunModifierDurationPlayer"], "duration_s": Fraction(ot["base_heavy_stun_duration_ms"], 1000),
              "decay_per_s": ot["poise_decay_%_per_second"], "weighted": float(light["weighted_damage"])}
    own_damage, own_note = None, None
    if state["action"] and scenario.active_level is not None and kind == "strike":  # a Projectile's owner is out of reach
        try:
            own_damage = own_hit(scorer, build, enemy, snap["actions"][state["action"]], scenario.active_level, own, raw)
        except ValueError as exc:
            own_note = "its own hit is not scored: " + str(exc)
    counts = {"strength": int(totals["Str"]), "intelligence": int(totals["Int"]), **{f"{c}_charges": n for c, n in scenario.charges}}
    counts.update({k: n for k, n in build.spirit_inputs if k == "tribute"})
    luck = int(client_rules.STEALTH_BROKEN in build.conditions and any(s == client_rules.EVADE_LUCKY_STEALTH and v for _, s, v in raw))

    def natural(cap, rolls):
        return incoming.evade_chance(pools.evasion, hit.accuracy, rules=scorer.rules, cap=cap, rolls=rolls)
    try:
        got = block.evaluate(
            snap, raw, state, scenario, kind=kind, shield_base=shield_base, base_max=kw["block_max_base"],
            life=totals["Life"], energy_shield=totals["EnergyShield"], armour=pools.armour, evasion=pools.evasion,
            natural_evade=natural, evade_luck=luck, accuracy=hit.accuracy, crit_chance=hit.crit_chance, crit_bonus=hit.crit_bonus,
            hits_per_s=float(hit.hit_rate), ward_pool=ward_pool, player_stun=player, threshold=threshold, attack=attack,
            sure=1.0 if always else sure, use_s=1 / rate, once=skill in snap["skills"]["consume_parried_on_hit"],
            counts=counts, item_armour=item_armour, own_s=own_damage / base_dps if own_damage and base_dps else 0.0, off_share=off_share)
    except ValueError as exc:
        return refused("block: " + str(exc))

    roll, pace = None, got["pace"]
    if scenario.roll_every:
        if scorer.movement is None:
            return refused("block: a dodge roll needs the movement snapshot")
        try:
            roll = block.dodge(raw, kind, scenario.roll_every, float(hit.hit_rate), scorer.movement["dodge_roll"], moving(scorer, build, raw, totals))
            if roll["share"] + got["active_share"] > 1 + 1e-9:
                raise ValueError("more dodge rolls and active blocks than enemy hits")
        except ValueError as exc:
            return refused("block: " + str(exc))
        met = 1 - roll["share"] * (1 - roll["kept"])
        got["factors"] = {t: f * met for t, f in got["factors"].items()}
        if not roll["kept"]:                                  # an avoided hit is not blocked either
            got["blocks_per_landing"] *= met
            got["blocks_per_s"] *= met
        got["multiplier"] *= roll["multiplier"]
        pace *= roll["multiplier"]
        got["consumed"] = list(got["consumed"]) + [tuple(r) for r in raw if r[1] in roll["used"]]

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
    extra = block.ward_as_life(ward_pool, sum(per.taken.values()), float(hit.hit_rate) * got["lands"], blocks)
    if extra == math.inf:
        survival = {"hits": math.inf, "total_hits": math.inf, "ehp": math.inf, "time_to_death": math.inf, "survives": True}
    else:
        s = incoming.survival(replace(pools2, life=pools.life + int(extra)), hit2, enemy.window_s, rules=rules)
        survival = {"hits": _sig(s.hits), "total_hits": _sig(s.total_hits), "ehp": _sig(s.ehp), "time_to_death": _sig(s.time_to_death),
                    "survives": not s.dies_before}
        again = _again(build, seen)
        if again is not None:                                 # the build's own recovery timeline, with what the hits meet here
            slow = Fraction(str(round(pace, 9)))
            if slow != 1:                                     # the skill's uses the active blocks and rolls leave, for what it leeches and pays
                paced = {"pace": slow}
                scorer._score(build, enemy, paced)
                again = _again(build, paced) or again
            chance = got["deflect"]["effective"] / 100 * (1 - got["active"].get("downtime", 0.0)) if got["deflect"] else 0.0
            met = sustain.Met(blocks, got["blocked_share"], (chance, got["deflect"]["prevented"] / 100 if got["deflect"] else 0.0), pools, hit,
                              got["blocks_per_s"], float(int(extra)))
            fight = window.aligned(pools2, hit2, rules, enemy.window_s, s.time_to_death, met.reserve)
            tl, recovery = again(pools2, hit2, rules, fight, met)
            lasts = survival["survives"] and probe.get("ascendancy") is not None and not probe["spends"]
            survival["survives"] = tl["survives"] or lasts    # as the community score: a timeline does not know delayed damage
            survival["recovery"] = _tidy(scorer._plain({"pace": float(slow), "timeline": tl, **recovery}))
    survival["window_s"] = enemy.window_s
    consumed = list(got["consumed"]) + [r for r in fed_rows if r[1] in fed_used]
    if ward_pool:
        idle = {"recover_X_ward_on_block": not blocks, "base_ward_cost_efficiency_+%": not ward_pool["cost_per_use"],
                "ward_regeneration_rate_+%_if_have_crit_recently": not crits, "ward_regeneration_rate_+%_while_sprinting": not sprinting}
        consumed += [tuple(r) for r in raw if r[1] in block.WARD_STATS and not idle.get(r[1])]
    elif any(r[1] == block.WARD_OFF for r in raw):
        consumed += [tuple(r) for r in raw if r[1] == block.WARD_OFF]
    if own_damage is not None:
        got["active"]["own_damage"] = own_damage
        if got["active"].get("every") and got["parried"] is not None:
            consumed += [tuple(r) for r in raw if r[1] in (block.PARRY_DAMAGE, block.PARRY_COLD)]
    if own_note:
        got["active"]["own_note"] = own_note
    cov, moved = scorer._coverage_with_ailments(community, consumed, block.ROW_NAMES)
    defence = {"hit_kind": kind, "blockable": scenario.blockable, "block": got["block"], "deflect": got["deflect"], "evade": got["evade"],
               "passive_block": got["passive_block"], "hits_while_stunned": stunned, "frozen_share": frozen,
               "dodge_roll": None if roll is None else {k: v for k, v in roll.items() if k != "used"},
               "active_share": got["active_share"], "blocks_per_landing": blocks,
               "blocks_per_s": got["blocks_per_s"], "blocked_share": got["blocked_share"],
               "damage_kept": got["factors"], "gain_per_block": {"life": per_block[0], "mana": per_block[1], "energy_shield": per_block[2]},
               "always_hits": always}
    ward_report = None if not ward_pool else {"maximum": ward_pool["maximum"], "regen_per_s": ward_pool["regen_per_s"],
                                              "as_life": extra, "not_read": tuple(ward_pool["not_read"])}
    out = BlockScore(community, "scored", stun.tidy(Fraction(base_dps * got["multiplier"])), community.dps, survival, _tidy(defence),
                     _tidy(got["active"]), _tidy(got["parried"]) if got["parried"] else None, _tidy(ward_report) if ward_report else None,
                     tuple(consumed), tuple(got["skipped"]) + tuple(fed_skipped), moved, cov, cov >= scorer.threshold, NOT_MODELLED, (), rule)
    return replace(out, digest=content_hash(out.as_dict()))
