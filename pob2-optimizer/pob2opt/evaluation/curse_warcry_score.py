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

from ..combat import buffs as buffs_module, curses as curses_module, flasks as flasks_module, incoming, warcries as warcries_module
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
    not_modelled: what the client states and the model leaves out."""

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

    def as_dict(self):
        out = {k: _plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": "evaluation.curse_score/1", **out, "community_digest": self.community.digest}


@dataclass(frozen=True)
class WarcryScore:
    """community: the `Score` of the build without the warcry. dps: plain and empowered uses mixed by the rotation, less the warcry's use
    time. warcry: radius, Power counted, empowered uses and their parts, use time, cooldown, rotation, the timed effects and what a use recovers.
    states: (share of the cycle, empowered, effects on, dps while attacking). survival: with the enemy weakened by the warcry and the recovery.
    consumed: (source, stat, value) the model read from the build."""

    community: object
    status: str = "scored"
    dps: Fraction | None = None
    empowered_dps: Fraction | None = None
    warcry: dict = field(default_factory=dict)
    consumed: tuple = ()
    skill_stats: tuple = ()
    not_modelled: tuple = ()
    reasons: tuple = ()
    rule: str = ""
    digest: str = ""
    states: tuple = ()
    survival: dict = field(default_factory=dict)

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
    cast = {b.effect for b in build.buffs}
    hit_curses = {}
    for name, level, chance in by_hits:  # a curse the build also casts is the cast one (choice 5)
        if name not in cast:
            hit_curses.setdefault(name, (level, chance))
    build = replace(build, buffs=tuple(build.buffs) + tuple(buffs_module.BuffSkill(name, level) for name, (level, _) in hit_curses.items()))
    community = scorer._score(build, enemy, probe)

    def refuse(*why):
        return CurseScore(community, "refused", reasons=tuple(why), rule=rule)

    if community.status != "scored":
        return refuse("community score refused", *community.reasons)
    if "pools" not in probe:
        return refuse("curses: a build with several hands is not modelled")
    entries = {e["skill"]: e for e in (community.buffs or {}).get("skills", ())}
    cursed = [b for b in build.buffs if "AppliesCurse" in entries.get(b.effect, {}).get("types", ())]
    if not cursed:
        return refuse("curses: the build has no curse skill in Build.buffs")
    strange = sorted({st for _, st, _ in map(tuple, scenario.stats) if not curses_module.known(st)})
    if strange:
        return refuse(f"curses: declared stats the model does not read: {strange}")
    if any(st == curses_module.MAGNITUDE_FINAL and v for _, st, v in raw):
        return refuse(f"curses: {curses_module.MAGNITUDE_FINAL} is not read by the resistance part of the curse (combat.buffs)")
    if any("Enemies you Curse" in str(c) for c in build.conditions):
        return refuse("curses: the build declares a condition on enemies it curses; the model decides it from the curses that are up")
    names = {b.effect for b in cursed}  # also the curses the limit or the level cap leaves out: no state may apply them
    attributes = {long: int(probe["totals"][short]) for short, long in (("Str", "strength"), ("Int", "intelligence"))}
    tribute = {"tribute": dict(build.spirit_inputs)["tribute"]} if "tribute" in dict(build.spirit_inputs) else {}
    counts = {**attributes, **tribute, **(scenario.counts or {})}
    window = enemy.window_s
    built, consumed, skill_stats, left_out, unread = [], [], [], [], set()
    landing = probe["ailment_hit"][4] * Fraction(probe["ailment_hit"][3], 100)
    hit_up, seen = {}, {}
    try:
        for b in cursed:
            entry = entries[b.effect]
            if b.uptime is not None or b.rate is not None:
                raise ValueError(f"{b.effect}: the curse model derives the uptime; a declared uptime or rate is refused")
            if entry.get("applied") is False:
                left_out.append({"curse": b.effect, "why": entry.get("not_applied_because", "")})
                continue
            sk, lv = _skill(snap, b.effect, b.level, "AppliesCurse")
            stats = lv["stats"]
            sup_rows = []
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
            by_hit = b.effect in hit_curses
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
                left_out.append({"curse": b.effect, "why": f"the radius of {info['radius_units']} units does not reach {scenario.target}"})
                if aura:
                    continue
                c.duration_ms = 0  # it is still cast: its casting time counts, its effect does not
            if by_hit:
                hit_up[b.effect] = curses_module.on_hit_uptime(hit_curses[b.effect][1], landing, delay, c.duration_ms, window)
                consumed += [r for r in used_h if r[1] in curses_module.ON_HIT and curses_module.ON_HIT[r[1]][0] == b.effect]
            skill_stats += [(b.effect, s) for s in read + [x for x in (curses_module.DELAY_BASE, curses_module.DURATION_BASE)
                                                           if x in stats and not aura]]
            built.append((c, cast))
    except ValueError as exc:
        return refuse(str(exc))
    planned, casting = curses_module.plan([x for x in built if x[0].effect not in hit_up], window)
    states = curses_module.with_on_hit(curses_module.states(planned, window), sorted(hit_up.items()))
    by = {c.effect: c for c, _ in built}
    on_cursed = {s: curses_module.total(raw, (s,)) for s in (curses_module.CURSED_TAKEN, curses_module.CURSED_CHAOS, curses_module.CURSED_INTIMIDATED,
                                                              curses_module.PER_ENEMY_CURSE)}
    spell = "Spell" in scorer.replay.skill_tags(build.skill)
    gains = {s: curses_module.total(raw, (s,)) for s in curses_module.SPELL_GAIN} if spell else {}
    consumed += [r for _, got in (*on_cursed.values(), *gains.values()) for r in got]
    per_curse = on_cursed[curses_module.PER_ENEMY_CURSE][0]
    counts_now = {k: v for k, v in build.counts.items() if k != curses_module.PER_CURSE_WORDS}  # the model counts the curses that are up
    declared = {s[0] for s in build.enemy_states if isinstance(s, tuple) and s}
    total, rate_f, dmg_f, scored = Fraction(0), Fraction(0), Fraction(0), []
    for p, up in states:
        keep = tuple(x for x in build.buffs if x.effect not in names or x.effect in up)
        b2 = replace(build, buffs=keep, curses=tuple(x for x in build.curses if x not in names or x in up))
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
            fx = by[name].effects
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
        try:
            got = with_taken(scorer, replace(enemy, enemy=e2), taken)(b2)
        except ValueError as exc:
            return refuse(str(exc))
        if got.status != "scored":
            return refuse("a curse state was not scored: " + "; ".join(got.reasons))
        total += p * got.dps
        rate_f += p * (1 - slow)
        dmg_f += p * (1 - less)
        scored.append((p, up, got.dps))
    share = casting / Fraction(window).limit_denominator(10 ** 6)
    dps = total * (1 - share)
    ehit = probe["enemy_hit"]
    ehit2 = replace(ehit, hit_rate=ehit.hit_rate * float(rate_f),
                    reduced_pct=float(100 - (100 - Fraction(ehit.reduced_pct).limit_denominator(10 ** 9)) * dmg_f))
    s2 = incoming.survival(probe["pools"], ehit2, window, rules=scorer.rules)
    survival = {"hits": _sig(s2.hits), "total_hits": _sig(s2.total_hits), "time_to_death": _sig(s2.time_to_death),
                "survives": not s2.dies_before, "window_s": window, "enemy_hit_rate": _sig(ehit2.hit_rate),
                "enemy_reduced_pct": _sig(ehit2.reduced_pct)}
    report = tuple({"curse": c.effect, "level": c.level, "cast_ms": c.cast_ms, "cast_us": cast_, "delay_ms": c.delay_ms,
                    "duration_ms": c.duration_ms, "aura": c.aura, "scale": c.scale, "effects": c.effects, "landing_s": land,
                    "casts": n, "uptime": up, **seen[c.effect]} for (c, land, n, up, _), (_, cast_) in zip(planned, (x for x in built if x[0].effect not in hit_up)))
    report += tuple({"curse": n, "level": by[n].level, "on_hit_chance": hit_curses[n][1], "landing_hits_per_s": landing, "delay_ms": by[n].delay_ms,
                     "duration_ms": by[n].duration_ms, "scale": by[n].scale, "effects": by[n].effects, "uptime": u, **seen[n]} for n, u in sorted(hit_up.items()))
    out = CurseScore(community, "scored", dps, share, report + tuple({"curse": x["curse"], "left_out": x["why"]} for x in left_out),
                     tuple((p, list(up), d) for p, up, d in scored), survival, tuple(sorted(set(consumed), key=str)),
                     tuple(sorted(set(skill_stats))), tuple(sorted(unread, key=str)), CURSE_NOT_MODELLED, (), rule)
    return replace(out, digest=content_hash(out.as_dict()))


# ---------------------------------------------------------------------------------------------------------------- warcries

WARCRY_NOT_MODELLED = (
    "guard, rage, Dark Whispers sharing, explosions, aftershocks, echoes, armour break and freeze of a warcry",
    "leech, regeneration and flask recovery next to the Life and Mana a warcry recovers",
    "endurance charges a warcry consumes and the empowered uses they add (charges are owned by the charge model)",
    "Fortifying Cry's own empowered count (shielding_cry_an_additional_empowered_attack_per_X_mp)",
    "supports socketed in the warcry, unless their stats are declared in Scenario.stats",
    "warcries with infinite Power, and the minimum Power stats of one skill and of quality",
)


def _kind_ok(kind, popup_kind, tags):
    """A warcry empowers its kind ("Attack" or "Slam") of the popup's skill class ("Melee")."""
    need = {"Attack": {"Attack", popup_kind}, "Slam": {"Slam"}}.get(kind)
    if need is None:
        raise ValueError(f"the warcry empowers {kind!r}, a kind the model does not read")
    return need <= set(tags)


def _under_warcry(scorer, enemy, probe, held, use_s, cycle):
    """The survival with the enemy weakened while a debuff of the warcry holds, and the Life and Mana each use recovers as a rate over the cycle."""
    states, average = [], Fraction(0)
    for a, b, on in warcries_module.spans(held["timed"], use_s, cycle):
        hit, less = probe["enemy_hit"], Fraction(0)
        for i in on:
            e = held["timed"][i]
            less = 1 - (1 - less) * (1 - Fraction(e.get("dealt_less", 0), 100))
            hit = replace(hit, accuracy=int(hit.accuracy * Fraction(100 - e.get("accuracy_less", 0), 100)))
        states.append(((b - a) / cycle, probe["pools"], weaker(hit, 100 * less)))
        average += (b - a) / cycle * less
    out = average_survival(scorer, enemy, states)
    if held["recover"]:
        rates = {k: int(Fraction(probe["totals"][k] * v, 100)) / cycle for k, v in held["recover"].items()}
        line = flasks_module.survives(probe["pools"], weaker(probe["enemy_hit"], 100 * average), scorer.rules, enemy.window_s,
                                      float(rates.get("Life", 0)), float(rates.get("Mana", 0)))
        out.update(recovered_per_s=rates, survives=line["survives"], died_at_s=None if line["died_at_s"] is None else _sig(line["died_at_s"]),
                   life_left=_sig(line["life_left"]))
    return out


def score_warcry(scorer, build, enemy, scenario):
    snap, rule = scorer.curse_warcry, scorer.rule + warcries_module.SUFFIX
    if snap is None:
        raise ValueError("score_warcry needs the curse and warcry snapshot (hashes={'curse_warcry': ...})")
    if not isinstance(scenario, warcries_module.Scenario):
        raise TypeError("scenario must be a combat.warcries.Scenario")
    probe = {}
    community = scorer._score(build, enemy, probe)

    def refuse(*why):
        return WarcryScore(community, "refused", reasons=tuple(why), rule=rule)

    if community.status != "scored":
        return refuse("community score refused", *community.reasons)
    try:
        effect, level = scenario.warcry
        sk, lv = _skill(snap, effect, level, "Warcry")
        stats = lv["stats"]
        raw = list(scorer._buff_raw(build)) + [tuple(r) for r in scenario.stats]
        if any(st == warcries_module.UNUSABLE and v for _, st, v in raw):
            raise ValueError("the build cannot use warcries (client stat cannot_use_warcries)")
        not_empowered = None
        if build.skill in snap["cannot_be_empowered"]:
            not_empowered = f"{build.skill} cannot be empowered by warcries (client stat)"
        elif sk.get("empowers") is None:
            not_empowered = f"{effect}: the client states no empowered count of Power for this warcry"
        elif not _kind_ok(sk["empowers"], snap["warcry"]["empowers"], scorer.replay.skill_tags(build.skill)):
            not_empowered = f"{effect} empowers {snap['warcry']['empowers']} {sk['empowers']} skills; {build.skill} is not one"
        if warcries_module.WORDS in build.counts:
            raise ValueError(f"the build declares the count {warcries_module.WORDS!r}: the warcry model counts it itself")
        held, used_b = warcries_module.effects(stats, raw, snap["debuffs"], scenario.rage, sk["types"], scenario.counts)
        if not_empowered and not any(held.values()):
            raise ValueError(not_empowered + ", and the warcry gives the build nothing else the model reads")
        r_units, used_r = warcries_module.radius(stats, raw)
        p100, counted = warcries_module.power_hundred(scenario.layout, scenario.rarities, scenario.origin, r_units, snap["power"])
        p100s, used_p = warcries_module.scaled_power(p100, raw)
        count, parts, used_e = warcries_module.empowered(stats, raw, p100s)
        if not_empowered:
            count, parts, used_e = Fraction(0), {"none": not_empowered}, []
        use, speed, used_s = warcries_module.use_us(sk["cast_ms"], raw)
        cd, recovery, used_c = warcries_module.cooldown_us(lv["cooldown_ms"], lv["stored_uses"], raw)
        # With nothing empowered and nothing recovered, a use before the last effect is over gains nothing: it waits for it (choice 5).
        wait = max((e["seconds"] for e in held["timed"]), default=0) if not count and not held["recover"] else 0
        rot = warcries_module.rotation(Fraction(use, 10 ** 6), max(Fraction(cd, 10 ** 6), Fraction(wait)), count, community.rate)
    except ValueError as exc:
        return refuse(str(exc))
    inc, used_i = warcries_module._sum(raw, warcries_module.EMPOWERED_INC)
    gain = tuple((name, stats[s]) for s, name in warcries_module.GAIN.items() if stats.get(s))
    share, memo, states = rot["empowered_share"], {}, []
    use_s, cycle = Fraction(use, 10 ** 6), rot["cycle_s"]

    def scored(empowered, on):
        """The `Score` of a use with these effects of the warcry on: (empowered or not, the timed effects)."""
        key = (empowered, tuple(on))
        if key not in memo:
            fx = [held["timed"][i] for i in on]
            more = (inc if empowered else 0) + sum(e.get("increased", 0) for e in fx)
            b = replace(build, extra_increased=tuple(build.extra_increased) + (((more, None),) if more else ()),
                        extra_gain=tuple(build.extra_gain) + (gain if empowered else ()) + tuple(g for e in fx for g in e.get("gain", ())))
            foe = enemy
            for e in fx:
                if e.get("evasion_less"):
                    foe = replace(foe, enemy=replace(foe.enemy, evasion=int(foe.enemy.evasion * Fraction(100 - e["evasion_less"], 100))))
            intimidated = any(isinstance(s, tuple) and s and s[0] == "Intimidated" for s in build.enemy_states)
            taken = 0 if intimidated else sum(e.get("taken", 0) for e in fx)
            got = community if b == build and foe is enemy and not taken else with_taken(scorer, foe, taken)(b)
            if got.status != "scored":
                raise ValueError("a state of the warcry was not scored: " + "; ".join(got.reasons))
            memo[key] = got
        return memo[key]

    try:
        spent = min(use_s + Fraction(count) / community.rate, cycle)
        total = Fraction(0)
        for a, b, on in warcries_module.spans(held["timed"], use_s, cycle, (spent,)):
            if a < use_s:
                continue  # the warcry is being used
            got = scored(a < spent, on)
            total += (b - a) * got.dps
            states.append(((b - a) / cycle, a < spent, [held["timed"][i]["name"] for i in on], got.dps))
        dps = total / cycle
        emp = community if not_empowered else scored(True, ())
    except ValueError as exc:
        return refuse(str(exc))
    survival = _under_warcry(scorer, enemy, probe, held, use_s, cycle) if "pools" in probe else {}
    used = used_r + used_p + used_e + used_s + used_c + used_b + (used_i if (inc and share) else [])
    own = {x[0] for x in raw}
    consumed = tuple(sorted({r for r in used if r[0] in own}, key=str))
    skill_stats = tuple(sorted((effect, s) for s in (*warcries_module.SKILL_READ, *held["read"]) if s in stats))
    info = {"effect": effect, "level": level, "empowers": sk["empowers"], "radius_units": r_units, "places_counted": list(counted),
            "power_hundred": p100, "power_hundred_scaled": p100s, "empowered_uses": count, "empowered_parts": parts,
            "use_us": use, "warcry_speed_pct": speed, "cooldown_us": cd, "cooldown_recovery_pct": recovery, "rotation": rot,
            "empowered_increased": inc, "empowered_gain": [list(g) for g in gain], "effects": held["timed"], "recover": held["recover"]}
    out = WarcryScore(community, "scored", dps, emp.dps, info, consumed, skill_stats, WARCRY_NOT_MODELLED, (), rule, states=tuple(states),
                      survival=survival)
    return replace(out, digest=content_hash(out.as_dict()))
