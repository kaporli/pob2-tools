"""The score of a build that keeps a mark on its target (#368, opt-in). See `combat.marks` and docs/specs/curses-warcries.md.

`ClientScorer.score_mark(build, enemy, scenario)`: the mark's use time, duration and cooldown, when the main skill activates it, the rows that hold
against a marked enemy, and what the activation gives (the critical damage bonus of one crit, a gain-as buff, Critical Weakness). `score()` and every pinned
digest are unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..combat import elemental as elemental_module, marks as M, stun
from ..combat.ailments import HitInput
from ..domain.identity import content_hash
from .curse_warcry_score import _plain, _skill, average_survival, row, with_taken

NOT_MODELLED = (
    "the Frenzy Charges, Blood Explosion and Remnants an activated mark gives",
    "Heavy Stun and Pin as activations of Assassin's Mark; the immunity after a debuff is consumed",
    "Culling Strike, Armour Break, leech and ailment magnitude against marked enemies",
    "marks on several enemies (number_of_marks_allowed_per_type) and marks that spread",
)
RARITY_AT = ("normal", "magic", "rare", "unique")


@dataclass(frozen=True)
class MarkScore:
    """community: the `Score` of the build without the mark. rotation_dps: the average over one cycle of the mark, its use time included. used: whether dps is
    that one or, when the mark costs dps and is not forced, the community one. mark: use time, duration,
    cooldown, effect, the activation and the cycle. states: (share of the cycle, marked, buff on, dps while attacking). survival: with the enemy's
    crit chance and accuracy averaged over the marked time. consumed: (source, stat, value) the model read from the build."""

    community: object
    status: str = "scored"
    dps: Fraction | None = None
    mark: dict = field(default_factory=dict)
    states: tuple = ()
    survival: dict = field(default_factory=dict)
    consumed: tuple = ()
    skill_stats: tuple = ()
    not_modelled: tuple = ()
    reasons: tuple = ()
    rule: str = ""
    digest: str = ""
    rotation_dps: Fraction | None = None
    used: bool = False

    def as_dict(self):
        out = {k: _plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": "evaluation.mark_score/1", **out, "community_digest": self.community.digest}


def _fill(scorer, build, enemy, probe, raw, stats, effect):
    """(name, hits, hit rate): the ailment that activates the mark first, its whole hits and the landing hits per second."""
    if scorer.elemental is None or build.enemy_level is None:
        raise ValueError("a mark that activates on Freeze or Electrocute needs the elemental ailments snapshot (hashes={'elemental': ...}) and Build.enemy_level")
    ranges, crit_mult, crit_pct, hit_pct, rate = probe["ailment_hit"]
    hit = HitInput(tuple(ranges), Fraction(crit_mult), Fraction(crit_pct) / 100, Fraction(hit_pct, 100), Fraction(rate))
    rarity = build.rarity.lower()
    esc = elemental_module.Scenario(enemy_level=build.enemy_level, rarity=rarity)
    inp = elemental_module.read_stats(raw)
    if M.FREEZE_MORE in stats:
        inp.buildup_more["freeze"].append(M.scaled(stats[M.FREEZE_MORE], effect))
    if M.ELECTROCUTE_INC in stats:
        inp.buildup_inc["electrocute"] += M.scaled(stats[M.ELECTROCUTE_INC], effect)
    if M.IMMOBILISE_INC in stats:
        for name in inp.buildup_inc:
            inp.buildup_inc[name] += M.scaled(stats[M.IMMOBILISE_INC], effect)
    names = (("freeze",) if M.FREEZE_MORE in stats else ("electrocute",) if M.ELECTROCUTE_INC in stats else ("freeze", "electrocute"))
    found = []
    freeze, electrocute, _ = elemental_module.buildup(scorer.elemental, inp, hit, esc,
                                                      stun.hit_averages(hit.ranges, hit.crit_multiplier, enemy.enemy, scorer.rules))
    for name in names:
        got = freeze if name == "freeze" else electrocute
        if got["applies"] and got["buildup_per_hit_percent"] > 0:
            found.append((M.hits_to_activate(got["buildup_per_hit_percent"], got["primed_at_percent"][RARITY_AT.index(rarity)]), name))
    if not found:
        raise ValueError(f"the main skill builds up no {' or '.join(names)}: the mark never activates")
    hits, name = min(found)
    return name, hits, hit.hit * hit.rate


def score_mark(scorer, build, enemy, scenario):
    snap, rule = scorer.curse_warcry, scorer.rule + M.SUFFIX
    if snap is None:
        raise ValueError("score_mark needs the curse, mark and warcry snapshot (hashes={'curse_warcry': ...})")
    if not isinstance(scenario, M.Scenario):
        raise TypeError("scenario must be a combat.marks.Scenario")
    probe = {}
    community = scorer._score(build, enemy, probe)

    def refuse(*why):
        return MarkScore(community, "refused", reasons=tuple(why), rule=rule)

    if community.status != "scored":
        return refuse("community score refused", *community.reasons)
    if "pools" not in probe:
        return refuse("marks: a build with several hands is not modelled")
    if any(isinstance(s, tuple) and s and s[0] == "Marked" for s in build.enemy_states):
        return refuse("marks: the build already declares the Marked state")

    def scored(b, p=None):
        got = scorer._score(b, enemy, p)
        if got.status != "scored":
            raise ValueError("a state of the mark was not scored: " + "; ".join(got.reasons))
        return got

    try:
        effect_id, level = scenario.mark
        sk, lv = _skill(snap, effect_id, level, "Mark")
        stats = lv["stats"]
        if not (M.CRIT_BONUS in stats or M.WEAKNESS in stats or any(s in stats for s in M.GAIN)):
            raise ValueError(f"{effect_id}: the model has no rule for what activates this mark")
        raw = list(scorer._buff_raw(build)) + [tuple(r) for r in scenario.stats]
        own = {r[0] for r in raw}
        attributes = {"strength": int(probe["totals"]["Str"]), "intelligence": int(probe["totals"]["Int"])}
        counts = {**attributes, **(scenario.counts or {})}
        use, used = M.use_s(sk["cast_ms"], raw)
        ms, got = M.duration_ms(stats[M.DURATION_BASE], raw, (M.OWN_DURATION,), counts, sk["types"])
        used = used + got
        effect, got = M.total(raw, (M.EFFECT,))
        used += got
        cooldown, recovery, got = M.cooldown_us(lv["cooldown_ms"], lv["stored_uses"], raw)
        used += got
        cooldown = Fraction(cooldown, 10 ** 6)
        duration = Fraction(ms, 1000)
        most, got = M.total(raw, (M.TWICE,))
        used += got
        most = 2 if most else 1
        taken, got = M.total(raw, (M.TAKEN,))
        used += got
        if set(M.WORDS.values()) & set(build.conditions) or any("Enemies you Mark" in str(c) for c in build.conditions):
            raise ValueError(f"the build declares a condition on marked enemies ({sorted(M.WORDS.values())}, for Enemies you Mark): the model decides it from the mark")
        crit, got = M.total(raw, (M.CRIT_VS_MARKED,))
        more, got2 = M.total(raw, (M.DAMAGE_VS_MARKED,))
        used += got + got2
        marked_build = replace(build, extra_increased=tuple(build.extra_increased) + (((more, None),) if more else ()),
                               extra_rows=tuple(build.extra_rows) + ((row("mark", M.CRIT_VS_MARKED, "CritChance", "INC", crit),) if crit else ()))
        p_marked = {}
        lift = with_taken(scorer, enemy, taken)
        marked = lift(marked_build, p_marked)
        if marked.status != "scored":
            raise ValueError("the marked state was not scored: " + "; ".join(marked.reasons))
        info = {"effect": effect_id, "level": level, "use_s": use, "duration_s": duration, "cooldown_s": cooldown, "cooldown_recovery_pct": recovery,
                "mark_effect_pct": effect, "taken_pct": taken, "activations_before_consumed": most}
        read = [M.DURATION_BASE]
        bonus, buff, b_start, b_length = Fraction(0), None, Fraction(0), Fraction(0)
        if M.CRIT_BONUS in stats:
            _, _, crit_pct, hit_pct, rate = p_marked["ailment_hit"]
            q = Fraction(crit_pct) / 100 * Fraction(hit_pct, 100)
            if q <= 0:
                raise ValueError("the main skill cannot crit: the mark never activates")
            extra = M.scaled(stats[M.CRIT_BONUS], effect)
            strong = lift(replace(marked_build, extra_rows=tuple(marked_build.extra_rows) + (row("mark:" + effect_id, M.CRIT_BONUS, "CritMultiplier", "MORE", extra),)))
            if strong.status != "scored":
                raise ValueError("the activating crit was not scored: " + "; ".join(strong.reasons))
            bonus = (strong.damage - marked.damage) / (p_marked["strikes"] * q)
            acts, time = M.by_chance(q, Fraction(rate), duration, most)
            soonest = use + M.by_chance_or_wait(q, Fraction(rate), duration, cooldown - use, most)
            info.update(activated_by="a crit", chance_per_hit=q, crit_bonus_more_pct=extra, extra_damage_per_activation=bonus)
            read += [M.CRIT_BONUS]
        else:
            name, hits, landing = _fill(scorer, build, enemy, p_marked, raw, stats, effect)
            acts, time, first = M.by_hits(hits, landing, duration, most)
            soonest = max(cooldown, use + time)
            info.update(activated_by=name if acts else None, hits_to_activate=hits)
            read += [s for s in (M.FREEZE_MORE, M.ELECTROCUTE_INC, M.IMMOBILISE_INC) if s in stats]
            if acts:
                b_start = use + first
                if M.WEAKNESS in stats:
                    rules = snap["debuffs"]["CriticalWeakness"]
                    inc = stats.get(M.WEAKNESS_INC, 0) + (effect if stats.get(M.WEAKNESS_FLAG) else 0)
                    per = M.scaled(100 * rules["total_crit_percent"], inc)  # one stack in hundredths of a percent
                    points = Fraction(min(stats[M.WEAKNESS], rules["most"]) * per, 100)
                    b_length = Fraction(rules["seconds"])
                    info.update(critical_weakness_total_crit_pct=points)
                    read += [s for s in (M.WEAKNESS, M.WEAKNESS_INC, M.WEAKNESS_FLAG) if s in stats]
                    buff = lambda b, m: _more_crit(lift if m else scored, b, points)  # noqa: E731
                else:
                    gain = tuple((n, stats[s]) for s, n in M.GAIN.items() if s in stats)
                    b_ms, got = M.duration_ms(stats[M.BUFF_DURATION_BASE], raw, (M.OWN_DURATION, M.SECOND_DURATION), counts, sk["types"])
                    used += got
                    b_length = Fraction(b_ms, 1000)
                    info.update(buff_gain=[list(g) for g in gain])
                    read += [*(s for s in M.GAIN if s in stats), M.BUFF_DURATION_BASE]
                    buff = lambda b, m: (lift if m else scored)(replace(b, extra_gain=tuple(b.extra_gain) + gain)).dps  # noqa: E731
                b_length += (acts - 1) * first
        memo = {}

        def rate_of(is_marked, with_buff):
            key = (is_marked, with_buff)
            if key not in memo:
                memo[key] = buff(marked_build if is_marked else build, is_marked) if with_buff else (marked.dps if is_marked else community.dps)
            return memo[key]

        def over(cycle):
            """(dps, states) of a cycle of this length: the mark's use, the time marked, and the wait for the next use."""
            states, total = [], Fraction(0)
            for is_marked, a, b in ((True, use, use + time), (False, use + time, cycle)):
                on = M.overlap(b_start, b_length, cycle, a, b) if buff is not None else Fraction(0)
                for with_buff, seconds in ((False, b - a - on), (True, on)):
                    if seconds > 0:
                        states.append((seconds / cycle, is_marked, with_buff, rate_of(is_marked, with_buff)))
                        total += seconds * states[-1][3]
            return (total + acts * bonus) / cycle, states

        # Again as soon as it can be, or as the buff of the last activation ends: the better of the two (choice 2).
        cycle = max((soonest, *((b_length,) if b_length > soonest else ())), key=lambda c: (over(c)[0], -c))
        dps, states = over(cycle)
    except ValueError as exc:
        return refuse(str(exc))
    info.update(activations_per_cycle=acts, marked_s=time, cycle_s=cycle, marked_share=time / cycle, buff_s=b_length)
    rotation = dps
    worth = scenario.forced or rotation > community.dps  # a player does not do what costs dps (choice 6)
    if not worth:
        dps, states = community.dps, [(Fraction(1), False, False, community.dps)]
    share = time / cycle if worth else Fraction(0)
    ehit = probe["enemy_hit"]
    no_crit, got = M.total(raw, (M.NO_CRIT,))
    accuracy, got2 = M.total(raw, (M.ACCURACY,))
    used += got + got2
    hit = replace(ehit, crit_chance=0 if no_crit else ehit.crit_chance, accuracy=max(int(ehit.accuracy * Fraction(100 + accuracy, 100)), 0))
    survival = average_survival(scorer, enemy, ((share, probe["pools"], hit), (1 - share, probe["pools"], ehit)))
    out = MarkScore(community, "scored", dps, info, tuple(states), survival, tuple(sorted({r for r in used if r[0] in own}, key=str)),
                    tuple(sorted((effect_id, s) for s in read)), NOT_MODELLED, (), rule, rotation_dps=rotation, used=worth)
    return replace(out, digest=content_hash(out.as_dict()))


def _more_crit(score, build, points):
    """The dps with `points` percent added to the total crit chance: linear in the chance, between the build's own and a sure crit."""
    p0, p1 = {}, {}
    low = score(build, p0)
    high = score(replace(build, extra_rows=tuple(build.extra_rows) + (row("critical_weakness", "base", "CritChance", "BASE", 10 ** 4),)), p1)
    for s in (low, high):
        if s.status != "scored":
            raise ValueError("the Critical Weakness state was not scored: " + "; ".join(s.reasons))
    c0, c1 = Fraction(p0["ailment_hit"][2]), Fraction(p1["ailment_hit"][2])
    if c1 <= c0:
        return low.dps
    c = min(c0 + points * Fraction(p0["ailment_hit"][3], 100), c1)
    return low.dps + (high.dps - low.dps) * (c - c0) / (c1 - c0)
