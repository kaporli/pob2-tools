"""Curse and warcry scores of a build (#368, opt-in). See docs/specs/curses-warcries.md.

`ClientScorer.score_curses(build, enemy, scenario)`: the curses of `Build.buffs` (client type AppliesCurse) with their duration, activation
delay, casting time and uptime over the fight window (`combat.curses`), and the enemy effects `combat.buffs` leaves unread (all elemental
resistances, Total Armour, damage dealt, action speed). The dps is the time average over the states of the curses, less the share of the
window spent casting them; the survival is run again with the enemy's hit rate and damage scaled by the curses.

`ClientScorer.score_warcry(build, enemy, scenario)`: a warcry the build uses (`combat.warcries`): the Power of the declared enemies in its
radius, the empowered uses of one warcry, the warcry's use time and cooldown, and the rotation; the empowered uses are scored with
`empowered_attack_damage_+%` and the warcry's own gain-as.

`score()` and every pinned digest are unchanged: both are separate methods and read nothing in the default path.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction
from itertools import product
from math import prod

from ..combat import buffs as buffs_module, curses as curses_module, empowered_uses, incoming, warcries as warcries_module
from ..domain.identity import content_hash


def _plain(x):
    if isinstance(x, Fraction) or (isinstance(x, float) and (x != x or x in (float("inf"), float("-inf")))):
        return str(x)
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (tuple, list, set)):
        return [_plain(i) for i in x]
    return x


def _sig(x):
    return float(f"{float(x):.12g}")


@dataclass(frozen=True)
class CurseScore:
    """community: the `Score` of the build as declared (every curse on, the #320 method). dps: the time average over the curse states, less
    the casting share. curses: per curse its cast, delay, duration, landing, casts, uptime and enemy effects. states: (probability, curses
    up). survival: the hit count and time to death with the enemy's hit rate and damage scaled by the curses. consumed: (source, stat, value)
    the model read from the build. unread: (curse, source, stat, value, why) the client's delay and duration rules read and this score does not.
    rotation_dps: with every curse cast as often as keeps it up; without_dps: with none cast. dps takes the best count of each curse (choice 8). not_modelled: what the client states and the model leaves out."""

    community: object
    status: str = "scored"
    dps: Fraction | None = None
    casting_share: Fraction | None = None
    curses: tuple = ()
    states: tuple = ()
    survival: dict = field(default_factory=dict)
    consumed: tuple = ()
    skill_stats: tuple = ()
    unread: tuple = ()
    not_modelled: tuple = ()
    reasons: tuple = ()
    rule: str = ""
    digest: str = ""
    rotation_dps: Fraction | None = None
    without_dps: Fraction | None = None

    def as_dict(self):
        out = {k: _plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": "evaluation.curse_score/1", **out, "community_digest": self.community.digest}


@dataclass(frozen=True)
class WarcryScore:
    """community: the `Score` of the build without the warcry. dps: plain and empowered uses mixed by the rotation, less the warcry's use
    time. warcry: radius, Power counted, empowered uses and their parts, use time, cooldown, rotation. empowered: the `Score` of an empowered
    use. consumed: (source, stat, value) the model read from the build. rotation_dps: the score with the warcry used; used: whether dps is that
    one, or the build is better off without the warcry (always True when `Scenario.forced`)."""

    community: object
    status: str = "scored"
    dps: Fraction | None = None
    empowered_dps: Fraction | None = None
    rotation_dps: Fraction | None = None
    used: bool | None = None
    warcry: dict = field(default_factory=dict)
    consumed: tuple = ()
    skill_stats: tuple = ()
    not_modelled: tuple = ()
    reasons: tuple = ()
    rule: str = ""
    digest: str = ""

    def as_dict(self):
        out = {k: _plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": "evaluation.warcry_score/1", **out, "community_digest": self.community.digest}


def row(source, stat, name, kind, value):
    """A modifier row for `Build.extra_rows`, in the shape of `client_stats.rows`, with no condition."""
    return {"source": source, "stat": stat, "name": name, "kind": kind, "value": value, "damage_types": None, "tags_required": (),
            "keywords_required": (), "requires": ()}


def with_taken(scorer, enemy, pct):
    """score(build, probe=None) -> `Score` against a target that takes `pct` percent increased damage. With declared enemy states the percent joins
    their sum (the additive bucket of Intimidated); without one it multiplies the damage, which is the same number."""
    def score(build, probe=None):
        if pct and build.enemy_states:
            if any(isinstance(s, tuple) and s and s[0] == "Marked" for s in build.enemy_states):
                raise ValueError("the build declares the Marked state: the increased damage taken of this model cannot join it")
            return scorer._score(replace(build, enemy_states=tuple(build.enemy_states) + (("Marked", pct),)), enemy, probe)
        got = scorer._score(build, enemy, probe)
        if got.status != "scored" or not pct:
            return got
        x = Fraction(100 + pct, 100)
        return replace(got, dps=got.dps * x, damage=got.damage * x, average_hit=None if got.average_hit is None else got.average_hit * x)
    return score


def average_survival(scorer, enemy, states):
    """The hits to die against the time average of the damage: each state (share, pools, hit) takes its share of the hits, so the reciprocals average."""
    per_hit, rate = 0.0, 0.0
    for share, pools, hit in states:
        if share <= 0:
            continue
        s = incoming.survival(pools, hit, enemy.window_s, rules=scorer.rules)
        weight = float(share) * hit.hit_rate
        rate += weight
        per_hit += weight / s.total_hits if s.total_hits else float("inf")
    hits = rate / per_hit if per_hit else float("inf")
    ttd = hits / rate if rate else float("inf")
    return {"total_hits": _sig(hits), "time_to_death": _sig(ttd), "survives": not ttd < enemy.window_s, "window_s": enemy.window_s, "enemy_hit_rate": _sig(rate)}


def weaker(hit, less_pct):
    """The enemy hit with `less_pct` percent less damage of every type, multiplied onto what it already deals less."""
    kept = (100 - Fraction(hit.reduced_pct).limit_denominator(10 ** 9)) * (1 - Fraction(less_pct) / 100)
    return replace(hit, reduced_pct=float(100 - kept))


def _skill(snap, effect, level, kind):
    sk = snap["skills"].get(effect)
    if sk is None or kind not in sk["types"]:
        raise ValueError(f"{effect}: not a {kind} skill in the client snapshot")
    lv = sk["levels"].get(str(level))
    if lv is None:
        raise ValueError(f"{effect} has no level {level}")
    return sk, lv


# ---------------------------------------------------------------------------------------------------------------- curses

CURSE_NOT_MODELLED = (
    "the other enemies a curse reaches: the score is of one target",
    "Temporal Chains: other effects on the target expire slower (base_temporal_chains_other_buff_time_passed_+%_to_apply)",
    "curses on the player: ClientScorer.score_cursed",
    "a target that leaves a curse zone, the toads of Doedre's Undoing, Hexblast's explosions, curses that spread or are transferred on kill",
    "Dark Whispers, Pacify at the end of a curse, effect in the last half of a curse, curses on block",
    "Hex Master: the keystone is refused by the keystone rules, so its doubled delay is never reached",
)


def score_curses(scorer, build, enemy, scenario=None):
    snap, rule = scorer.curse_warcry, scorer.rule + curses_module.SUFFIX
    if snap is None:
        raise ValueError("score_curses needs the curse and warcry snapshot (hashes={'curse_warcry': ...})")
    if scorer.buffs is None:
        raise ValueError("score_curses needs the skill buffs snapshot (hashes={'buffs': ...}): the curse effects are read there")
    scenario = scenario or curses_module.Scenario()
    probe = {}
    raw = list(scorer._buff_raw(build)) + [tuple(r) for r in scenario.stats]
    by_hits, used_h = curses_module.on_hit(raw, scenario.on_hit)
    own_buffs = {b.effect for b in build.buffs}
    by_hits = [x for x in by_hits if x[0] not in own_buffs]  # a curse the build also casts is the cast one (choice 5)
    hit_curses = curses_module.combined(by_hits)
    build = replace(build, curses=tuple(x for x in build.curses if x not in hit_curses))
    community = scorer._score(build, enemy, probe)

    def refuse(*why):
        return CurseScore(community, "refused", reasons=tuple(why), rule=rule)

    if community.status != "scored":
        return refuse("community score refused", *community.reasons)
    if "pools" not in probe:
        return refuse("curses: a build with several hands is not modelled")
    entries = {e["skill"]: e for e in (community.buffs or {}).get("skills", ())}
    cursed = [(b, entries[b.effect], False) for b in build.buffs if "AppliesCurse" in entries.get(b.effect, {}).get("types", ())]
    others = tuple(b for b in build.buffs if b.effect not in {x.effect for x, *_ in cursed})
    for name, (_, levels) in hit_curses.items():  # each alone: the limit between curses that land at different times is not the one of `combat.buffs`
        for level in levels:
            b = buffs_module.BuffSkill(name, level)
            alone = scorer._score(replace(build, buffs=(*others, b), curses=()), enemy)
            entry = {e["skill"]: e for e in (alone.buffs or {}).get("skills", ())}.get(name)
            if alone.status != "scored" or entry is None or "AppliesCurse" not in entry.get("types", ()):
                return refuse(f"curses: {name} on hit was not scored", *alone.reasons)
            cursed.append((b, entry, True))
    capped = {(b.effect, b.level) for b, entry, by_hit in cursed if by_hit and entry.get("applied") is False}  # the enemy is above the level cap of that source
    hit_curses = curses_module.combined([x for x in by_hits if (x[0], x[1]) not in capped])
    if not cursed:
        return refuse("curses: the build has no curse skill in Build.buffs")
    strange = sorted({st for _, st, _ in map(tuple, scenario.stats) if not curses_module.known(st)})
    if strange:
        return refuse(f"curses: declared stats the model does not read: {strange}")
    if any(st == curses_module.MAGNITUDE_FINAL and v for _, st, v in raw):
        return refuse(f"curses: {curses_module.MAGNITUDE_FINAL} is not read by the resistance part of the curse (combat.buffs)")
    if any("Enemies you Curse" in str(c) for c in build.conditions):
        return refuse("curses: the build declares a condition on enemies it curses; the model decides it from the curses that are up")
    names = {b.effect for b, *_ in cursed}  # also the curses the limit or the level cap leaves out: no state may apply them
    exempt = {b.effect for b, e, _ in cursed if e.get("ignores_curse_limit")}
    attributes = {long: int(probe["totals"][short]) for short, long in (("Str", "strength"), ("Int", "intelligence"))}
    tribute = {"tribute": dict(build.spirit_inputs)["tribute"]} if "tribute" in dict(build.spirit_inputs) else {}
    counts = {**attributes, **tribute, **(scenario.counts or {})}
    window = enemy.window_s
    built, consumed, skill_stats, left_out, unread = [], [], [], [], set()
    landing = probe["ailment_hit"][4] * Fraction(probe["ailment_hit"][3], 100)
    hit_parts, seen = {}, {}  # curse on hit -> {level: Curse}
    try:
        for b, entry, by_hit in cursed:
            if b.uptime is not None or b.rate is not None:
                raise ValueError(f"{b.effect}: the curse model derives the uptime; a declared uptime or rate is refused")
            if entry.get("applied") is False:
                left_out.append({"curse": b.effect, "why": entry.get("not_applied_because", "")})
                continue
            sk, lv = _skill(snap, b.effect, b.level, "AppliesCurse")
            stats = lv["stats"]
            sup_rows = []
            if len({sid for sid, _ in b.supports}) != len(b.supports):
                raise ValueError(f"{b.effect}: a support is listed twice")
            for sid, slevel in b.supports:
                s = scorer.buffs["supports"].get(sid)
                if s is None:
                    raise ValueError(f"{sid}: not a support of buff skills in the client snapshot")
                sup_rows += [(f"support:{sid}", st, v) for st, v in buffs_module._levels(s["sets"], slevel, sid).items()]
                sup_rows += [(f"support:{sid}", st, 1) for x in s["sets"] for st in x.get("implicit", ())]  # flags of the stat set
            rows = raw + sup_rows
            zone = any(st == curses_module.ZONE and v for _, st, v in sup_rows)
            aura = any(st == curses_module.AURA and v for _, st, v in sup_rows)
            delay, used_d = (curses_module.delay_ms(stats[curses_module.DELAY_BASE], rows, scenario.on_low_mana, counts)
                             if curses_module.DELAY_BASE in stats and not aura else (0, []))
            if curses_module.DURATION_BASE not in stats and not aura:
                raise ValueError(f"{b.effect}: the client states no duration for this curse")
            dur, used_t = curses_module.duration_ms(stats.get(curses_module.DURATION_BASE, 0), rows, aura, sk["types"], counts,
                                                      scenario.power_charge)
            unread |= {(b.effect, *r) for r in curses_module.unread(rows, sk["types"], counts, scenario.power_charge, scenario.on_low_mana)}
            scale = Fraction(entry["curse_effect"]["scale"])
            effects, read = curses_module.enemy_effects(stats, scale, build.rarity, snap["slow"])
            speed, used_c = curses_module.total(raw, curses_module.CAST_SPEED)
            cast = curses_module.cast_us(sk["cast_ms"], speed + scenario.cast_speed) if not aura else 0
            c = curses_module.Curse(b.effect, b.level, sk["cast_ms"], delay, dur, aura, scale, effects)
            c.consumed = [r for r in used_d + used_t + ([] if aura or by_hit else used_c) if r[0] in {x[0] for x in raw}]
            info = {"zone": zone}
            if scenario.layout is not None:
                units, used_a = curses_module.radius(stats, rows)
                if units is None:
                    raise ValueError(f"{b.effect}: the client states no radius for this curse")
                info.update(radius_units=units, reached=curses_module.reached(scenario.layout, scenario.centre, units))
                c.consumed += [r for r in used_a if r[0] in {x[0] for x in raw}]
                read = read + [curses_module.RADIUS]
            seen[b.effect] = info
            consumed += c.consumed
            if scenario.target is not None and scenario.target not in info["reached"]:
                info["not_reached"] = scenario.target
                if aura:
                    left_out.append({"curse": b.effect, "why": f"the radius of {info['radius_units']} units does not reach {scenario.target}"})
                    continue
                c.duration_ms = 0  # it is still cast: its casting time counts, its effect does not
            if by_hit:
                hit_parts.setdefault(b.effect, {})[b.level] = c
                consumed += [r for r in used_h if r[1] in curses_module.ON_HIT and curses_module.ON_HIT[r[1]][0] == b.effect]
            else:
                built.append((c, cast))
            skill_stats += [(b.effect, s) for s in read + [x for x in (curses_module.DELAY_BASE, curses_module.DURATION_BASE)
                                                           if x in stats and not aura]]
    except ValueError as exc:
        return refuse(str(exc))
    by = {(c.effect, None): c for c, _ in built} | {(n, level): c for n, parts in hit_parts.items() for level, c in parts.items()}
    # One curse on hit of several levels: the longest delay and the shortest duration of them (combat.curses, choice 5).
    by_hit_list = [(replace(next(iter(parts.values())), delay_ms=max(c.delay_ms for c in parts.values()), duration_ms=min(c.duration_ms for c in parts.values())),
                    hit_curses[n][0]) for n, parts in sorted(hit_parts.items())]
    limit = max((e["curse_limit"] for _, e, _ in cursed if "curse_limit" in e), default=scorer.buffs["curse_limit"])
    counted = [c for c, _ in (*built, *by_hit_list) if c.effect not in exempt]
    crowded = bool(by_hit_list) and len(counted) > limit
    slots = limit - sum(c.aura for c in counted)
    on_cursed = {s: curses_module.total(raw, (s,)) for s in (curses_module.CURSED_TAKEN, curses_module.CURSED_CHAOS, curses_module.CURSED_INTIMIDATED,
                                                              curses_module.PER_ENEMY_CURSE)}
    spell = "Spell" in scorer.replay.skill_tags(build.skill)
    gains = {s: curses_module.total(raw, (s,)) for s in curses_module.SPELL_GAIN} if spell else {}
    consumed += [r for _, got in (*on_cursed.values(), *gains.values()) for r in got]
    per_curse = on_cursed[curses_module.PER_ENEMY_CURSE][0]
    counts_now = {k: v for k, v in build.counts.items() if k != curses_module.PER_CURSE_WORDS}  # the model counts the curses that are up
    declared = {s[0] for s in build.enemy_states if isinstance(s, tuple) and s}
    memo, whole = {}, Fraction(window).limit_denominator(10 ** 6)

    def state(up):
        """(dps, the share of the enemy's hits, of its damage) with these curses up, over the levels of the curses on hit."""
        if frozenset(up) not in memo:
            hits = [n for n in up if n in hit_parts]
            out = (Fraction(0),) * 3
            for levels in product(*(hit_curses[n][1].items() for n in hits)):
                share = prod((s for _, s in levels), start=Fraction(1))
                out = tuple(x + share * y for x, y in zip(out, one_state(up, {n: level for n, (level, _) in zip(hits, levels)})))
            memo[frozenset(up)] = out
        return memo[frozenset(up)]

    def one_state(up, levels):
        keep = tuple(x for x in build.buffs if x.effect not in names or x.effect in up) + tuple(buffs_module.BuffSkill(n, lv) for n, lv in levels.items())
        b2 = replace(build, buffs=keep, curses=())  # what is up together is within the limit
        e2, slow, less = enemy.enemy, Fraction(0), Fraction(0)
        points, taken = {}, 0
        if up:
            taken = on_cursed[curses_module.CURSED_TAKEN][0]
            chaos = on_cursed[curses_module.CURSED_CHAOS][0]
            if chaos:
                points["chaos"] = Fraction(-chaos)
            if on_cursed[curses_module.CURSED_INTIMIDATED][0] and "Intimidated" not in declared:
                taken += snap["debuffs"]["Intimidate"]["taken_percent"]
                less = Fraction(snap["debuffs"]["Intimidate"]["dealt_less_percent"], 100)
            b2 = replace(b2, extra_gain=tuple(b2.extra_gain) + tuple((curses_module.SPELL_GAIN[s], v * len(up)) for s, (v, _) in gains.items() if v))
        b2 = replace(b2, counts=counts_now, extra_increased=tuple(b2.extra_increased) + (((per_curse * len(up), None),) if per_curse and up else ()))
        for name in up:
            fx = by[name, levels.get(name)].effects
            if "elemental_resistance" in fx:
                for t in curses_module.ELEMENTS:
                    points[t] = points.get(t, Fraction(0)) + fx["elemental_resistance"]
            if "armour" in fx:
                e2 = replace(e2, armour=max(0, e2.armour - int(fx["armour"])))
            keep_rate = 1 - fx.get("action_speed", Fraction(0)) / 100
            slow = 1 - (1 - slow) * keep_rate
            less = 1 - (1 - less) * (1 - fx.get("damage_dealt", Fraction(0)) / 100)
        if points:
            e2 = buffs_module.apply_enemy(e2, tuple(sorted(points.items())))
        got = with_taken(scorer, replace(enemy, enemy=e2), taken)(b2)
        if got.status != "scored":
            raise ValueError("a curse state was not scored: " + "; ".join(got.reasons))
        return got.dps, 1 - slow, 1 - less

    alone_up = {} if crowded else {c.effect: curses_module.on_hit_uptime(chance, landing, c.delay_ms, c.duration_ms, window) for c, chance in by_hit_list}

    def planned_with(most):
        planned, casting = curses_module.plan(built, window, most)
        if crowded:
            return planned, casting, curses_module.landed_last_states(planned, by_hit_list, landing, slots, window, exempt)
        return planned, casting, curses_module.with_on_hit(curses_module.states(planned, window), sorted(alone_up.items()))

    def dps_with(most):
        _, casting, states = planned_with(most)
        return sum((p * state(up)[0] for p, up in states), Fraction(0)) * (1 - casting / whole)

    unknown = [] if scenario.forced is True else sorted(set(scenario.forced) - names)
    if unknown:
        return refuse(f"curses: forced curses the build does not have: {unknown}")
    try:
        most = {} if scenario.forced is True else curses_module.best_casts(built, window, dps_with, scenario.forced)
        planned, casting, states = planned_with(most)
        dps, uncursed, rotation = dps_with(most), state(())[0], dps_with({})
        scored = [(p, up, state(up)[0]) for p, up in states]
        rate_f, dmg_f = (sum((p * state(up)[i] for p, up in states), Fraction(0)) for i in (1, 2))
    except ValueError as exc:
        return refuse(str(exc))
    share = casting / whole
    uptime = {n: sum((p for p, up in states if n in up), Fraction(0)) for n in seen}
    for c, _, n, *_ in planned:
        seen[c.effect]["used"] = c.aura or n > 0
    ehit = probe["enemy_hit"]
    ehit2 = replace(ehit, hit_rate=ehit.hit_rate * float(rate_f),
                    reduced_pct=float(100 - (100 - Fraction(ehit.reduced_pct).limit_denominator(10 ** 9)) * dmg_f))
    s2 = incoming.survival(probe["pools"], ehit2, window, rules=scorer.rules)
    survival = {"hits": _sig(s2.hits), "total_hits": _sig(s2.total_hits), "time_to_death": _sig(s2.time_to_death),
                "survives": not s2.dies_before, "window_s": window, "enemy_hit_rate": _sig(ehit2.hit_rate),
                "enemy_reduced_pct": _sig(ehit2.reduced_pct)}
    report = tuple({"curse": c.effect, "level": c.level, "cast_ms": c.cast_ms, "cast_us": cast_, "delay_ms": c.delay_ms,
                    "duration_ms": c.duration_ms, "aura": c.aura, "scale": c.scale, "effects": c.effects, "landing_s": land,
                    "casts": n, "uptime": uptime[c.effect], **seen[c.effect]} for (c, land, n, *_), (_, cast_) in zip(planned, built))
    report += tuple({"curse": c.effect, "level": level, "level_share": hit_curses[c.effect][1][level], "on_hit_chance": chance, "landing_hits_per_s": landing,
                     "delay_ms": c.delay_ms, "duration_ms": c.duration_ms, "scale": part.scale, "effects": part.effects, "uptime": uptime[c.effect], **seen[c.effect]}
                    for c, chance in by_hit_list for level, part in hit_parts[c.effect].items())
    out = CurseScore(community, "scored", dps, share, report + tuple({"curse": x["curse"], "left_out": x["why"]} for x in left_out),
                     tuple((p, list(up), d) for p, up, d in scored), survival, tuple(sorted(set(consumed), key=str)),
                     tuple(sorted(set(skill_stats))), tuple(sorted(unread, key=str)), CURSE_NOT_MODELLED, (), rule, rotation_dps=rotation, without_dps=uncursed)
    return replace(out, digest=content_hash(out.as_dict()))


# ---------------------------------------------------------------------------------------------------------------- warcries

WARCRY_NOT_MODELLED = (
    "the warcry's buffs and debuffs other than its empowered gain-as (Intimidate, guard, rage, Dark Whispers sharing, explosions)",
    "endurance charges a warcry consumes and the empowered uses they add (charges are owned by the charge model)",
    "Fortifying Cry's own empowered count (shielding_cry_an_additional_empowered_attack_per_X_mp)",
    "supports socketed in the warcry, unless their stats are declared in Scenario.stats",
    "warcries with infinite Power, and the minimum Power stats of one skill and of quality",
)


def _kind_ok(kind, popup_kind, tags, any_attack=False):
    """A warcry empowers its kind ("Attack" or "Slam") of the popup's skill class ("Melee"), or any Attack when its own text says so."""
    need = {"Attack": {"Attack"} if any_attack else {"Attack", popup_kind}, "Slam": {"Slam"}}.get(kind)
    if need is None:
        raise ValueError(f"the warcry empowers {kind!r}, a kind the model does not read")
    return need <= set(tags)


def score_warcry(scorer, build, enemy, scenario):
    snap, rule = scorer.curse_warcry, scorer.rule + warcries_module.SUFFIX
    if snap is None:
        raise ValueError("score_warcry needs the curse and warcry snapshot (hashes={'curse_warcry': ...})")
    if not isinstance(scenario, warcries_module.Scenario):
        raise TypeError("scenario must be a combat.warcries.Scenario")
    community = scorer._score(build, enemy)

    def refuse(*why):
        return WarcryScore(community, "refused", reasons=tuple(why), rule=rule)

    if community.status != "scored":
        return refuse("community score refused", *community.reasons)
    try:
        effect, level, quality = (tuple(scenario.warcry) + (0,))[:3]
        sk, lv = _skill(snap, effect, level, "Warcry")
        stats = warcries_module.with_quality(lv["stats"], sk.get("quality", {}), quality)
        if warcries_module.EMPOWERED_WORDS in build.conditions:
            raise ValueError(f"the build declares {warcries_module.EMPOWERED_WORDS!r}: the model decides which uses are Empowered")
        if build.skill in snap["cannot_be_empowered"]:
            raise ValueError(f"{build.skill} cannot be empowered by warcries (client stat)")
        tags = scorer.replay.skill_tags(build.skill)
        if sk.get("empowers") is None:
            raise ValueError(f"{effect}: the client states no empowered count of Power for this warcry")
        if not _kind_ok(sk["empowers"], snap["warcry"]["empowers"], tags, sk.get("any_attack", False)):
            raise ValueError(f"{effect} empowers {'' if sk.get('any_attack') else snap['warcry']['empowers'] + ' '}{sk['empowers']} skills; {build.skill} is not one")
        if stats.get(warcries_module.AFTERSHOCKS) and not scenario.heavy_stunned:
            raise ValueError(f"{effect} empowers only when an enemy in range is Heavy Stunned: declare it (Scenario.heavy_stunned)")
        raw = [tuple(r) for r in (*scorer.raw_stats(build), *scenario.stats)]  # jewels too
        if any(st == warcries_module.UNUSABLE and v for _, st, v in raw):
            raise ValueError("the build cannot use warcries (client stat cannot_use_warcries)")
        r_units, used_r = warcries_module.radius(stats, raw)
        p100, counted = warcries_module.power_hundred(scenario.layout, scenario.rarities, scenario.origin, r_units, snap["power"])
        p100s, used_p = warcries_module.scaled_power(p100, raw)
        counts, parts, used_e = warcries_module.empowered(stats, raw, p100s)
        use, speed, used_s = warcries_module.use_us(sk["cast_ms"], raw)
        cd, recovery, used_c = warcries_module.cooldown_us(lv["cooldown_ms"], lv["stored_uses"], raw)
        use_s = Fraction(use, 10 ** 6)
        uses = empowered_uses.attacks(counts, parts.get("kept_chance", 0), empowered_uses.room(enemy.window_s, use_s, 1 / Fraction(community.rate)))
        rot = warcries_module.rotation(use_s, Fraction(cd, 10 ** 6), uses, community.rate)
    except ValueError as exc:
        return refuse(str(exc))
    inc, used_i = warcries_module._sum(raw, warcries_module.EMPOWERED_INC)
    gain = tuple((name, stats[s]) for s, name in warcries_module.GAIN.items() if stats.get(s))
    emp_build = replace(build, extra_increased=tuple(build.extra_increased) + (((inc, None),) if inc else ()),
                        extra_gain=tuple(build.extra_gain) + gain)
    emp = scorer._score(emp_build, enemy) if (inc or gain) else community
    if emp.status != "scored":
        return refuse("the empowered use was not scored: " + "; ".join(emp.reasons))
    empowered_dps = emp.dps * (1 + warcries_module.aftershocks(stats, snap.get("aftershock_final", {}).get(build.skill, 0)))
    share = rot["empowered_share"]
    rotation_dps = (community.dps * (1 - share) + empowered_dps * share) * (1 - rot["warcry_time_share"])
    worth = scenario.forced or rotation_dps > community.dps
    used = used_r + used_p + used_e + used_s + used_c + (used_i if (inc and share) else [])
    own = {x[0] for x in raw}
    consumed = tuple(sorted({r for r in used if r[0] in own}, key=str))
    skill_stats = tuple(sorted((effect, s) for s in warcries_module.SKILL_READ if s in stats))
    info = {"effect": effect, "level": level, "empowers": sk["empowers"], "radius_units": r_units, "places_counted": list(counted),
            "power_hundred": p100, "power_hundred_scaled": p100s, "quality": quality, "empowered_uses": rot["empowered_uses"], "empowered_parts": parts,
            "use_us": use, "warcry_speed_pct": speed, "cooldown_us": cd, "cooldown_recovery_pct": recovery, "rotation": rot,
            "empowered_increased": inc, "empowered_gain": [list(g) for g in gain]}
    out = WarcryScore(community, "scored", rotation_dps if worth else community.dps, empowered_dps, rotation_dps, worth, info, consumed,
                      skill_stats, WARCRY_NOT_MODELLED, (), rule)
    return replace(out, digest=content_hash(out.as_dict()))
