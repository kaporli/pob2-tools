"""The score of a build with curses on the player (#368, opt-in). See `combat.self_curses` and docs/specs/curses-warcries.md.

`ClientScorer.score_cursed(build, enemy, scenario)`: the curses the scenario declares on the player, and the build's own curses when they are reflected to it. They
lower its resistances and armour, the damage it deals and its action speed; "increased Damage per Curse on you" counts them. `score()` and every pinned digest are
unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..catalog.engine_constants import RESIST_FLOOR
from ..combat import buffs as buffs_module, curses as curses_module, self_curses as S
from ..domain.identity import content_hash
from .curse_warcry_score import _plain, _skill, average_survival, row

NOT_MODELLED = (
    "Temporal Chains on the player: other effects on it expire slower",
    "stats of monster curses other than resistance, armour, damage dealt, action speed, physical damage taken and accuracy (reported per curse as unread)",
    "You are Cursed with Despair (you_are_cursed_with_despair): the client states no level; declare the curse",
    "block, movement speed and echoing strikes that depend on curses on the player",
)


@dataclass(frozen=True)
class CursedScore:
    """community: the `Score` of the build without curses on it. dps and survival: the averages over the states. curses: per curse its uptime and effects.
    states: (probability, curses up, dps). consumed: (source, stat, value) the model read from the build."""

    community: object
    status: str = "scored"
    dps: Fraction | None = None
    curses: tuple = ()
    states: tuple = ()
    survival: dict = field(default_factory=dict)
    on_self: dict = field(default_factory=dict)
    consumed: tuple = ()
    skill_stats: tuple = ()
    unread: tuple = ()
    not_modelled: tuple = ()
    reasons: tuple = ()
    rule: str = ""
    digest: str = ""

    def as_dict(self):
        out = {k: _plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": "evaluation.cursed_score/1", **out, "community_digest": self.community.digest}


def _reflected(scorer, build, raw, entries, snap, counts):
    """[(effect, level, seconds between applications, stats, duration, scale, "reflected")] of the build's own curses that come back to it, and the rows read."""
    out, used = [], [r for r in raw if r[1] == S.REFLECTED and r[2]]
    for b in build.buffs:
        entry = entries.get(b.effect, {})
        if "AppliesCurse" not in entry.get("types", ()) or entry.get("applied") is False:
            continue
        sup = []
        for sid, level in b.supports:
            sets = scorer.buffs["supports"][sid]["sets"]
            sup += [(f"support:{sid}", st, v) for st, v in buffs_module._levels(sets, level, sid).items()]
            sup += [(f"support:{sid}", st, 1) for x in sets for st in x.get("implicit", ())]
        if not used and not any(st == S.REFLECTED and v for _, st, v in sup):
            continue
        sk, lv = _skill(snap, b.effect, b.level, "AppliesCurse")
        aura = any(st == curses_module.AURA and v for _, st, v in sup)
        ms, got = curses_module.duration_ms(lv["stats"].get(curses_module.DURATION_BASE, 0), list(raw) + sup, aura, sk["types"], counts)
        used = used + [r for r in got if r not in used]
        scale = Fraction(max(100 + entry["curse_effect"]["increased"], 0), 100)
        for m in entry["curse_effect"]["more"]:
            scale *= Fraction(max(100 + m, 0), 100)
        coil, got = curses_module.total(raw, (curses_module.MAGNITUDE_FINAL,))
        scale *= Fraction(max(100 + coil, 0), 100)
        used = used + [r for r in got if r not in used]
        every = None if aura or not ms else Fraction(ms, 1000)
        out.append((b.effect, b.level, every, lv["stats"], ms, scale, "reflected"))
    return out, used


def score_cursed(scorer, build, enemy, scenario):
    snap, rule = scorer.curse_warcry, scorer.rule + S.SUFFIX
    if snap is None:
        raise ValueError("score_cursed needs the curse and warcry snapshot (hashes={'curse_warcry': ...})")
    if not isinstance(scenario, S.Scenario):
        raise TypeError("scenario must be a combat.self_curses.Scenario")
    probe = {}
    community = scorer._score(build, enemy, probe)

    def refuse(*why):
        return CursedScore(community, "refused", reasons=tuple(why), rule=rule)

    if community.status != "scored":
        return refuse("community score refused", *community.reasons)
    if "pools" not in probe:
        return refuse("curses on the player: a build with several hands is not modelled")
    raw = list(scorer._buff_raw(build)) + [tuple(r) for r in scenario.stats]
    own, flags = {r[0] for r in raw}, {st for _, st, v in raw if v}
    counts = {"strength": int(probe["totals"]["Str"]), "intelligence": int(probe["totals"]["Int"]), **(scenario.counts or {})}
    entries = {e["skill"]: e for e in (community.buffs or {}).get("skills", ())}
    try:
        found, used = _reflected(scorer, build, raw, entries, snap, counts)
        for effect, level, every in scenario.curses:
            sk, lv = _skill(snap, effect, level, "AppliesCurse")
            found.append((effect, level, every, lv["stats"], lv["stats"].get(curses_module.DURATION_BASE, 0), Fraction(1), "declared"))
        if not found:
            raise ValueError("curses on the player: none is declared and the build reflects none to itself")
        if len({f[0] for f in found}) != len(found):
            raise ValueError("curses on the player: a curse is listed twice")
        effect_pct, got = curses_module.total(raw, (S.EFFECT,))
        used = used + got
        longer, got, left = S.duration_on_self(raw, scenario.counts)
        used += got
        more, got = curses_module.total(raw, (S.ADDITIONAL,))
        used += got
        limit = snap["curse_limit"] + more
        # Curses without an interval are put back all the time, so they keep their slots; of too many the last declared stay. The timed ones share what is left.
        always = [f for f in found if f[2] is None]
        dropped = always[:max(len(always) - limit, 0)]
        found = [f for f in found if f not in dropped]
        slots = max(limit - len(always) + len(dropped), 0)
        if not slots:
            dropped, found = dropped + [f for f in found if f[2] is not None], [f for f in found if f[2] is None]
        if S.IMMUNE in flags:
            used += [r for r in raw if r[1] == S.IMMUNE and r[2]]
            dropped, found = dropped + found, []
        unaffected = S.UNAFFECTED in flags
        if unaffected:
            used += [r for r in raw if r[1] == S.UNAFFECTED and r[2]]
        curses, skill_stats = [], []
        for effect, level, every, stats, ms, scale, origin in found:
            fx, read = S.effects({} if unaffected else stats, effect_pct, scale)
            u = S.uptime(ms, longer, every)
            skill_stats += [(effect, s) for s in read]
            curses.append({"curse": effect, "level": level, "origin": origin, "uptime": u, "effects": fx,
                           "unread": sorted(s for s in stats if s not in S.READ and s != curses_module.DURATION_BASE)})
        timed = [i for i, f in enumerate(found) if f[2] is not None]
        if len(timed) > slots:
            held = tuple(i for i, f in enumerate(found) if f[2] is None)
            states = [(p, tuple(sorted((*held, *(timed[i] for i in up)))))
                      for p, up in S.limited_states([(curses[i]["uptime"] * every, every) for i in timed
                                                     for every in (Fraction(found[i][2]).limit_denominator(10 ** 6),)], slots)]
            for i in timed:
                curses[i]["uptime"] = sum((p for p, up in states if i in up), Fraction(0))
        else:
            states = S.states([c["uptime"] for c in curses])
    except ValueError as exc:
        return refuse(str(exc))
    per_curse, got2 = curses_module.total(raw, (S.PER_CURSE,))
    worse, got = curses_module.total(raw, (S.TAKEN_FINAL,))
    used += got + got2
    alone = replace(build, counts={k: v for k, v in build.counts.items() if k != S.WORDS})  # the model counts the curses itself
    total, scored, lives, by_count = Fraction(0), [], [], {}
    for p, up in states:
        accuracy = sum(curses[i]["effects"]["accuracy"] for i in up)
        if per_curse or accuracy or S.WORDS in build.counts:
            key = (len(up), accuracy)
            if key not in by_count:
                inc = ((per_curse * len(up), None),) if per_curse and up else ()
                worst = (row("curse", S.ACCURACY, "Accuracy", "INC", accuracy),) if accuracy else ()
                by_count[key] = scorer._score(replace(alone, extra_increased=tuple(build.extra_increased) + inc, extra_rows=tuple(build.extra_rows) + worst), enemy)
            here = by_count[key]
            if here.status != "scored":
                return refuse("a state of the curses was not scored: " + "; ".join(here.reasons))
        else:
            here = community
        loss, armour, dps = {}, 0, here.dps
        for i in up:
            fx = curses[i]["effects"]
            for t, x in fx["resist"].items():
                loss[t] = loss.get(t, 0) + x
            armour += fx["armour"]
            dps *= Fraction(100 - fx["dealt"], 100) * Fraction(100 - fx["speed"], 100)
        pools = replace(probe["pools"], armour=max(0, probe["pools"].armour - armour), resistances=_lowered(probe, loss))
        hit = probe["enemy_hit"]
        physical = sum(curses[i]["effects"]["physical"] for i in up)
        if physical:
            hit = replace(hit, damage=tuple((k, v * (100 + physical) / 100 if k == "physical" else v) for k, v in hit.damage))
        if up and worse:
            hit = replace(hit, damage=tuple((k, v * (100 + worse) / 100) for k, v in hit.damage))
        total += p * dps
        scored.append((p, [curses[i]["curse"] for i in up], dps))
        lives.append((p, pools, hit))
    survival = average_survival(scorer, enemy, lives)
    out = CursedScore(community, "scored", total, tuple(curses) + tuple({"curse": f[0], "left_out": "immune" if S.IMMUNE in flags else f"curse limit {limit}"}
                                                                          for f in dropped),
                      tuple(scored), survival, {"effect_pct": effect_pct, "duration_pct": longer, "limit": limit, "unaffected": unaffected},
                      tuple(sorted({r for r in used if r[0] in own}, key=str)), tuple(sorted(set(skill_stats))),
                      tuple((*r, "needs the count 'devotion' (Scenario.counts)") for r in left), NOT_MODELLED, (), rule)
    return replace(out, digest=content_hash(out.as_dict()))


def _lowered(probe, loss):
    """The pools' resistances with `loss` points taken off the uncapped total: what is above the maximum goes first."""
    now = dict(probe["pools"].resistances)
    over = {name.lower(): r["overcap"] for name, r in probe["resistances"].items()}
    for t, x in loss.items():
        now[t] = max(now.get(t, 0) - max(0, x - over.get(t, 0)), RESIST_FLOOR)
    return tuple((t, v) for t, v in now.items() if v)
