"""The offerings of a build in the minion score (#351, #330): `minion_score.score_minions` with Pain, Soul or Bone Offering in `Build.buffs`.

The rules and the buffs are those of `combat.offerings`. Each offering is used once a period; the period of each is searched, never
included, once for the most dps and once for the most dps while the enemy attacks the minions. A use takes the player's time and an
impaled Skeleton out of the fight. The score is the average over the states of the buffs (which are up), with the shares taken as
independent, and `minion_score._score` gives the dps of each state. It is run at both ends of what the uses can take (none of the player's
time and no minion, and the most), and what lies between is read on the line between them: the best rates are a maximum over limits that are
linear in both, so that line is never above the real dps.
"""
from __future__ import annotations

import itertools
from dataclasses import replace
from fractions import Fraction

from ..combat import minion_mods, minion_own, minions, offerings
from ..combat.offerings import BONE, PAIN, SOUL
from . import minion_score as ms

NAMES = {PAIN: "Pain Offering", SOUL: "Soul Offering", BONE: "Bone Offering"}
TWO = "minion_damage_+%_while_you_have_at_least_two_different_active_offerings"


def _shield(scorer, seen, facts, popups, b):
    """The defences of a minion with the first and with the second final of Bone Offering's buff b. seen: what its plain defences came from."""
    mine = seen["mine"]
    return [ms.pools(seen["data"], seen["variety"], seen["level"], replace(mine, lists={**mine.lists, "taken_final": [*mine.lists.get("taken_final", ()), b[st]]}),
                     scorer.rules, popups, facts=facts, resist=seen.get("resist"), tankier=seen.get("tankier", 0), rarity=seen["rarity"])
            for st in (offerings.GUARD, offerings.AFTER)]


def spike(scorer, b, rows, facts, scenario, data, model, enemy, away, notes, blast=None, resist=None):
    """(the `offerings.Spike` of the `BuffSkill` b, rows read, rows skipped, its report). blast: a list that gets (modifiers, hit) of the explosion of Bone Offering,
    alone and with another offering up. resist: the player's capped resistances."""
    blast = [] if blast is None else blast
    if (b.stacks, b.uptime, b.rate, b.collect) != (None,) * 4:
        raise ValueError(f"{b.effect}: its uses come from the score, so no stacks, uptime, rate or collect")
    skill, supports = data.skill(b.effect), tuple(s for s, _ in b.supports)
    level, m, stats = ms.modifiers_of(data, model, skill, rows, supports, facts, scenario, b.level)
    notes += [f"{b.effect}: {s}: no stat of it is read" for s in supports if s not in model["supports"]]
    values = offerings.buff(b.effect, stats, m.get("offering_effect"))
    ms_, used, skipped = ms.skill_duration(stats[offerings.DURATION], ms._with_supports(model, rows, supports), skill.types, facts,
                                           scenario.counts, m.get("duration_inc"))
    stands, report, enemy, enemy_hit = Fraction(ms_, 1000), {}, enemy.enemy, enemy.hit
    if scenario.offerings_hit:
        variety = data.variety_of(b.effect)
        minion_level = ms._level(data, None, stats, level)
        enemy_hit = minion_own.on_minion(m, enemy_hit)
        pool = ms.pools(data, variety, minion_level, m, scorer.rules, model["popups"], facts=facts, resist=resist, rarity=minions.rarity(skill))
        died, _ = ms.lasts(pool, m, enemy_hit, scorer.rules, facts)
        if b.effect == BONE and died is not None:  # its description: the spike shields itself. One shield, for as long as it stands
            guarded, after = _shield(scorer, {"data": data, "variety": variety, "level": minion_level, "mine": m, "resist": resist, "rarity": minions.rarity(skill)}, facts,
                                     model["popups"], values)
            regen, recovery, burn = ms.recovery_rates(pool, m, facts)
            died = offerings.shield_death(pool, guarded, after, enemy_hit, scorer.rules, ms.LONG_S, (float(regen * recovery), float(burn)),
                                          float(m.get("recoup") * recovery), values, 2 * ms.LONG_S, 2 * ms.LONG_S)
        if died is not None:
            safe = model["popups"]["Recently"]["seconds"] if m.get("offering_safe") else 0
            stands = min(stands, Fraction(died).limit_denominator(10 ** 6) + safe)
        report = {"spike_life": pool.life, "spike_dies_after_s": died}
    if b.effect == BONE:
        two = ms.modifiers_of(data, model, skill, rows, supports, facts, scenario, b.level, scenario.conditions | {minion_mods.OFFERINGS})[1]
        blast[:] = [(mods, ms.attack(data, model, data.variety_of(b.effect), ms._level(data, None, stats, level), mods, enemy, scorer.rules, skill=skill, facts=facts,
                                     popups=model["popups"], effect=offerings.EXPLOSION, triggered=True)) for mods in (m, two)]
        report["explosion"] = blast[0][1]["per_hit"]
    out = offerings.Spike(b.effect, values, stands, Fraction(ms._effect_rows(model, b.effect)["cast_ms"], 1000), away)
    return out, list(m.consumed) + used, list(m.skipped) + skipped, {"gem_level": level, "buff": values, "stands_s": stands, "use_s": out.use_s, **report}


def _shielded(scorer, seen, s, facts, popups, recoup):
    """period -> the share of the minions alive while the enemy attacks them, with Bone Offering used every period."""
    mine, rules = seen["mine"], scorer.rules
    guarded, after = _shield(scorer, seen, facts, popups, s.buff)
    regen, recovery, burn = ms.recovery_rates(seen["pool"], mine, facts)
    return lambda period: offerings.shield_death(seen["pool"], guarded, after, seen["hit"], rules, ms.LONG_S, (float(regen * recovery), float(burn)),
                                                 float(recoup * recovery), s.buff, float(period), float(s.stands_s))


def score(scorer, build, enemy, scenario, data, model, rule):
    """The `MinionScore` of a build whose `buffs` hold offerings."""
    used = [b for b in build.buffs if b.effect in offerings.READ]
    if len({b.effect for b in used}) < len(used):
        raise ValueError("an offering is in Build.buffs twice")
    if minion_mods.OFFERINGS in scenario.conditions:
        raise ValueError(f"the scenario declares {minion_mods.OFFERINGS!r}, and the offerings of the build decide when that is so")
    build = replace(build, buffs=tuple(b for b in build.buffs if b.effect not in offerings.READ))
    rule += "+offerings"
    base_seen = ms.Held()
    base = ms._score(scorer, build, enemy, scenario, data, model, rule, base_seen)
    rows = list(scorer.raw_stats(build)) + [tuple(r) for r in scenario.stats]
    redirect = sorted({st for _, st, v in rows if st in offerings.REDIRECT and v})
    if redirect:
        raise ValueError(f"{', '.join(redirect)}: who gets the buffs of the offerings then is not modeled")
    _, facts = ms._facts(scorer, build)
    skill, notes, count = data.skill(scenario.skill), list(base.notes), base.count
    away = None
    if not scenario.other_skeletons:
        away = base.revive_s if "CreatesSkeletonMinion" in skill.types and count else None
        if away is None:
            return replace(base, notes=(*notes, "the offerings are not used: they impale a Skeleton, and the minions of this score are no reviving "
                                        "Skeletons (Scenario.other_skeletons: the build has those of another skill)"))
    blast = []
    spikes, consumed, skipped, reports = {}, set(base.consumed), set(base.skipped), {}
    for b in used:
        s, got, left, reports[b.effect] = spike(scorer, b, rows, facts, scenario, data, model, enemy, away, notes, blast, base_seen.seen.get("resist"))
        spikes[b.effect] = s
        consumed |= {tuple(c) for c in got}
        skipped |= {tuple(c) for c in left}
    names = list(spikes)
    choices = {n: [(p, *spikes[n].at(p)) for p in spikes[n].periods()] for n in names}
    if scenario.force_offerings:
        choices = {n: [(p, *s.at(p)) for p in s.periods() if p is not None and p <= s.full()] if s.stands_s > 0 else choices[n] for n, s in spikes.items()}
    top_busy = min(sum((max(c[2] for c in choices[n]) for n in names), Fraction(0)), Fraction(1))
    top_away = min(sum((max(c[3] for c in choices[n]) for n in names), Fraction(0)), Fraction(count))
    two = any(st == TWO and v for _, st, v in rows)

    def held(up):
        out = ms.Held(conditions=frozenset({minion_mods.OFFERINGS}) if two and len(up) > 1 else frozenset())
        if PAIN in up:
            b = spikes[PAIN].buff
            out.sums = {"damage_inc": b[offerings.DAMAGE], "attack_speed_inc": b[offerings.SPEED], "cast_speed_inc": b[offerings.SPEED]}
        if SOUL in up:
            out.spell_inc = spikes[SOUL].buff[offerings.SPELL]
        return out

    cache, ailing = {}, {}  # ailing: the most dps of each ailment of the minions in any state

    def corners(up):
        """{(busy end, away end): (minion dps, the player's part of the dps, the player's own dps)} of a state."""
        h = held(up)
        key = (tuple(sorted(h.sums.items())), h.spell_inc, h.conditions)
        if key not in cache:
            cache[key] = {}
            for i, j in itertools.product((0, 1) if top_busy else (0,), (0, 1) if top_away else (0,)):
                h = held(up)
                h.free, h.minions = 1 - top_busy * i, count - top_away * j
                r = ms._score(scorer, build, enemy, scenario, data, model, rule, h)
                minion = r.minion_dps or Fraction(0)
                for k, v in (r.ailments or {}).items():
                    ailing[k] = max(ailing.get(k, 0.0), float(v))
                cache[key][i, j] = float(minion), float(r.dps - minion), float(r.player_dps or 0)
        return cache[key]

    states = [frozenset(c) for k in range(len(names) + 1) for c in itertools.combinations(names, k)]
    if base.dps is None:
        return replace(base, notes=(*notes, "the offerings are not used: neither the minions nor the player have a scored dps"))
    table = {up: corners(up) for up in states}
    # the seconds a minion lasts without a shield, and with one of each period; what the buffed hits do to the enemy's rate is left out
    seen, extra = base_seen.seen, base_seen.seen.get("extra", 0.0)
    death = {None: seen.get("died")}
    if BONE in names and death[None] is not None:
        dies = _shielded(scorer, seen, spikes[BONE], facts, model["popups"], Fraction(seen["mine"].get("recoup")))
        death.update({c[0]: dies(c[0]) for c in choices[BONE] if c[0] is not None})
    blasts = {}  # period -> dps of the explosions while the enemy hits the minions, alone and with another offering up

    def blast_dps(mods, hit, rate):
        """The hits, and of each ailment what it deals above that of the minions' own hits: the strongest on the target counts."""
        ail = ms._on_enemy(scorer, enemy, scenario, mods, hit, Fraction(rate).limit_denominator(10 ** 6))[0]
        return float(hit["per_hit"]) * rate + sum(max(float(v) - ailing.get(k, 0.0), 0.0) for k, v in ail.items())

    if BONE in names and seen.get("hit") is not None and count:
        guarded = _shield(scorer, seen, facts, model["popups"], spikes[BONE].buff)[0]
        for c in choices[BONE]:
            if c[0] is not None and spikes[BONE].stands_s > 0:
                rate = offerings.explosions_per_s(seen["pool"], guarded, seen["hit"], scorer.rules, spikes[BONE].buff, c[0], float(spikes[BONE].stands_s))
                if rate:
                    blasts[c[0]] = [blast_dps(mods, hit, rate) for mods, hit in blast]
    lifetime = None if base.duration_s is None else float(base.duration_s)

    kept = {}

    def alive(period, gone):
        """The share of the minions alive while attacked; those away are not there to share the deaths."""
        key = period if period in death else None, max(int(count - gone), 1)
        if key not in kept:
            kept[key] = ms.uptime(key[1], death[key[0]], None if base.revive_s is None else float(base.revive_s), extra, lifetime)
        return kept[key]

    def total(pick, attacked):
        """(the average, minion dps, player dps) of one period for each offering, None when the uses take more than there is."""
        busy, gone = sum(c[2] for c in pick), sum(c[3] for c in pick)
        if busy > 1 or gone > count:
            return None
        x, y = float(busy / top_busy) if top_busy else 0.0, float(gone / top_away) if top_away else 0.0
        up = dict(zip(names, (float(c[1]) for c in pick)))
        share = alive(next((c[0] for n, c in zip(names, pick) if n == BONE), None), gone) if attacked else 1.0
        out = [0.0, 0.0, 0.0]
        if attacked and blasts:
            alone, both = blasts.get(next(c[0] for n, c in zip(names, pick) if n == BONE), (0.0, 0.0))
            others = 1.0
            for n in names:
                others *= 1 - up[n] if n != BONE else 1.0
            out[0] = (alone * others + both * (1 - others)) * share
        for state in states:
            weight = 1.0
            for n in names:
                weight *= up[n] if n in state else 1 - up[n]
            if not weight:
                continue
            for (i, j), (minion, rest, player) in table[state].items():
                w = weight * (x if i else 1 - x) * (y if j else 1 - y)
                out[0] += w * (minion * share + rest)
                out[1] += w * minion
                out[2] += w * player
        return out

    def best(attacked):
        found = None
        for pick in itertools.product(*(choices[n] for n in names)):
            got = total(pick, attacked)
            if got is not None and (found is None or got[0] > found[0][0] * (1 + 1e-12)):
                found = got, pick
        if found is None:
            raise ValueError("force_offerings: the uses take more of the player's time or more Skeletons than there are")
        return found

    plain, hit = best(False), best(True)

    def uses(pick):
        return {n: {"uses_per_s": Fraction(0) if c[0] is None else 1 / c[0], "uptime": c[1], "player_share": c[2], "skeletons_away": c[3]} for n, c in zip(names, pick)}

    unused = [NAMES[n] for n, a, b in zip(names, plain[1], hit[1]) if a[0] is None and b[0] is None]
    notes += [f"{n} is not used: it adds no dps, attacked or not" for n in unused]
    if hit[1] and BONE in names and hit[1][names.index(BONE)][0] is not None:
        notes.append("Bone Offering absorbs only a hit above its share of the minion's maximum life, so more minion life can lower dps_attacked")
    notes.append("minion, factors, ailments, effects, command and damage_per_summon are those without the buffs of the offerings")
    exact = lambda x: Fraction(x).limit_denominator(10 ** 9)  # noqa: E731
    report = {"skills": reports, "dps": uses(plain[1]), "dps_attacked": uses(hit[1]), "dps_without": base.dps, "dps_attacked_without": base.dps_attacked}
    kept_rows = {tuple(c[:3]) for c in consumed}
    return replace(base, dps=exact(plain[0][0]), minion_dps=None if base.minion_dps is None else exact(plain[0][1]),
                   player_dps=None if base.player_dps is None else exact(plain[0][2]),
                   dps_attacked=None if base.dps_attacked is None else exact(hit[0][0]), consumed=tuple(sorted(consumed, key=str)),
                   skipped=tuple(sorted((x for x in skipped if tuple(x[:3]) not in kept_rows), key=str)), notes=tuple(notes), offerings=report)

TWO = "minion_damage_+%_while_you_have_at_least_two_different_active_offerings"
