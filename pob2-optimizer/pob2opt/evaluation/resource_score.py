"""The score of a build with one resource modelled: Glory, Combo, Infusions or Darkness (#375, opt-in). See docs/specs/resources.md.

`ClientScorer.score_resources(build, enemy, scenario)` takes a `combat.resources.Scenario`. The build's skill is the main skill.
* glory: the main skill's events fill the Glory of the spender; dps = the time average of both skills (or of the main skill with and
  without the spender's buff).
* combo: the main skill's Strikes build the Combo, the spender uses it; dps = one rotation over its time, at the best Combo count.
* infusion: the scenario's sources give Infusions, the main skill consumes them; dps = the average over infused and plain uses, with
  the "consumed Recently" and "collected in the past 8 seconds" rows weighted by their uptime.
* darkness: Ambushing uses expend the Darkness gained since the last one.
`combat.resources` holds the rules, the hit model scores every state with its conditions, counts and multipliers.
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..catalog import resources as catalog
from ..catalog.hit_supports import _matches
from ..combat import curses, resources as res, uptime
from ..domain.identity import content_hash

SUFFIX = "+resources"
RECENTLY_S = 4  # the client's glossary value, as in `combat.uptime`
NO_COOLDOWN = 10 ** 6  # percent recovery at which a cooldown no longer limits the use time


@dataclass(frozen=True)
class ResourceScore:
    """community: the `Score` of the main skill alone, with the resource left out. dps: with the resource. report: the resource's rates,
    counts and uptimes. consumed: (source, stat, value) the model read. unread: stats of the resource supports and skills it does not."""

    community: object
    resource: str
    status: str = "scored"
    dps: float | None = None
    report: dict = field(default_factory=dict)
    consumed: tuple = ()
    unread: tuple = ()
    moved: tuple = ()
    coverage: Fraction = Fraction(0)
    ranked: bool = False
    not_modelled: tuple = ()
    reasons: tuple = ()
    rule: str = ""
    digest: str = ""

    def as_dict(self):
        out = {k: _plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": "evaluation.resource_score/1", **out, "community_digest": self.community.digest}


def _sig(x):
    return float(f"{float(x):.12g}")


def _plain(x):
    if isinstance(x, (Fraction, float)):
        return _sig(x)
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, (tuple, list)):
        return [_plain(v) for v in x]
    return x


class _Refuse(ValueError):
    pass


class _Run:
    """One call: the rows of the build and its skills, what was read, and the hit scores."""

    def __init__(self, scorer, build, enemy, scenario):
        self.scorer, self.enemy, self.scenario = scorer, enemy, scenario
        self.snap = scorer.resources
        self.used, self.unread, self.durations = [], [], []
        self.counts = {}  # attributes and declared tribute, for the terms per count
        self.tags = scorer.replay.skill_tags(build.skill)
        self.raw = list(scorer.raw_stats(build)) + [tuple(r) for r in scenario.stats]
        for skill, level in scenario.persistent:
            if skill not in self.snap["skills"]:
                raise _Refuse(f"{skill}: the resources snapshot holds no such skill")
            self.raw += self.skill_rows(skill, level)
        worn = tuple(s for s in build.supports if s[0] in self.snap["supports"] and s not in scenario.supports)
        self.main_rows, hit = self._supports(self.tags, (*scenario.supports, *worn), build.supports)
        self.build = replace(build, supports=tuple(build.supports) + hit)

    # -- rows

    def _supports(self, tags, supports, worn=()):
        """(resource rows, supports the hit model takes) of the supports of one skill, each checked against the skill's types."""
        rows, hit = [], []
        for eid, level in supports:
            if (eid, level) in self.scorer.replay._supports and (eid, level) not in worn:
                hit.append((eid, level))
            entry = self.snap["supports"].get(eid)
            if entry is None:
                if (eid, level) in hit:
                    continue
                raise _Refuse(f"{eid} level {level}: neither the hit model nor the resources snapshot reads this support")
            if not _matches(entry["allowed"], entry["excluded"], set(tags), eid):
                raise _Refuse(f"{eid} does not support this skill: the client's skill types do not admit it")
            for stat, value in sorted(catalog.at_level(entry, level).items()):
                if stat in res.VOCAB or stat in curses.DURATION_READ:
                    rows.append((f"support:{eid}", stat, value))
                    if stat not in res.VOCAB and (eid, level) not in hit and (eid, level) not in worn:
                        self.durations.append(rows[-1])  # read where the skill's duration counts, else named as unread
                elif (eid, level) not in hit and (eid, level) not in worn:
                    self.unread.append((f"support:{eid}", stat, value))
        return rows, tuple(hit)

    def skill_rows(self, skill, level):
        entry = self.snap["skills"].get(skill)
        if entry is None:
            return []
        return [(f"skill:{skill}", k, v) for k, v in sorted(catalog.at_level(entry, level).items())
                if k in res.VOCAB or k in curses.DURATION_READ]

    def total(self, stat, *rows):
        """The sum of one stat over the rows; each row counts as read."""
        found = [r for part in (rows or (self.raw,)) for r in part if r[1] == stat and r[2]]
        self.used += found
        return sum(r[2] for r in found)

    def values(self, stat, *rows):
        found = [r for part in (rows or (self.raw,)) for r in part if r[1] == stat and r[2]]
        self.used += found
        return [r[2] for r in found]

    # -- scores

    def score(self, build, probe=None):
        flagged = self.snap["no_damage"].get(build.skill)  # to go when the hit model refuses such a set itself (#391)
        if flagged and build.part in flagged["none"]:
            others = [n for n in range(1, flagged["sets"] + 1) if n not in flagged["none"]]
            raise _Refuse(f"{build.skill}: stat set {build.part} deals no damage" + (f", name one that does: {others}" if others else ""))
        out = self.scorer._score(build, self.enemy, probe)
        if out.status != "scored":
            raise _Refuse(f"{build.skill} part {build.part}: " + "; ".join(out.reasons))
        return out

    def duration(self, rule, base_ms, rows, types):
        """Milliseconds by a duration rule of `combat.resources`, from the build's rows and the skill's own."""
        ms, used = rule(base_ms, (*self.raw, *rows), types, self.counts)
        self.used += used
        return ms

    def spender(self):
        """(rows, `Build` with the spender as its skill) of the scenario's spender."""
        use = self.scenario.spender
        entry = self.snap["skills"].get(use.skill)
        tags = self.scorer.replay._tags.get(use.skill) or (entry and frozenset(entry["types"]))
        if tags is None:
            raise _Refuse(f"{use.skill}: not a skill the client snapshots hold")
        rows, hit = self._supports(tags, use.supports)
        self.sets = res.USE_SETS.get(use.skill, {1: "use"})
        if use.part is not None:
            self.sets = {use.part: self.sets.get(use.part, "use")}
        built = replace(self.build, skill=use.skill, skill_level=use.level, supports=hit, part=min(self.sets), charges=None,
                        level_final=False)  # the declared level is the gem's own
        return self.skill_rows(use.skill, use.level) + rows, built, frozenset(tags)

    def use_damage(self, build, rows, tags, every_s=None):
        """(damage of one use, report rows): every stat set the use triggers, times its hits."""
        entry = self.snap["skills"].get(build.skill)
        stats = catalog.at_level(entry, build.skill_level) if entry else {}
        lasts = Fraction(self.duration(res.effect_duration_ms, stats.get("base_skill_effect_duration", 0), rows, tags), 1000)
        total, report = Fraction(0), []
        for part, how in self.sets.items():
            hits = res.set_hits(how, lasts, stats, every_s, self.scenario.events.get("bell_hit", 0))
            one = self.score(replace(build, part=part)).damage if hits else None
            total += hits * one if hits else 0
            report.append({"part": part, "hits": hits, "damage_per_hit": one, "how": how})
        return total, report

    def use_time(self, build, score):
        """Seconds of one use without its cooldown."""
        return 1 / self.score(replace(build, recovery_pct=NO_COOLDOWN)).rate if score.rate else None

    # -- event rates

    def event(self, name, main, probe):
        """(seconds between events or None, chance per use or None, basis) of an event of the main skill. A chance is a trial per use."""
        declared = self.scenario.events
        if name in declared:
            return (Fraction(1) / Fraction(declared[name]) if declared[name] else None), None, "declared"
        rate, hit = Fraction(main.rate), Fraction(main.hit_pct or 0, 100)
        types = _hit_types(probe)
        if name == "attack_hit":
            return 1 / rate, hit if "Attack" in self.tags else 0, "the main skill's hits that land"
        if name in ("chaos_hit", "elemental_hit"):
            ok = "chaos" in types if name == "chaos_hit" else types & set(res.TYPES)
            return 1 / rate, hit if ok else 0, "the main skill's hits that land"
        if name == "hit_taken" and self.enemy.hit.hit_rate:
            return 1 / Fraction(self.enemy.hit.hit_rate).limit_denominator(10 ** 6), None, "the enemy's hit rate, evasion not applied"
        level = self.scenario.enemy_level
        scorer = self.scorer
        if name == "ignite" and scorer.ailments is not None and level:
            from ..combat import ailments
            got = scorer.score_ailments(self.build, self.enemy, ailments.Scenario(enemy_level=level))
            if got.status == "scored":
                return 1 / rate, hit * min(Fraction(1), Fraction(got.ailments.get("ignite", {}).get("chance_per_hit", 0))), "the ailment model"
        if name in ("shock", "freeze") and scorer.elemental is not None and level:
            from ..combat import elemental
            got = scorer.score_elemental(self.build, self.enemy, elemental.Scenario(enemy_level=level, rarity=self.scenario.rarity.lower()))
            if got.status == "scored":
                out = got.ailments.get(name, {})
                if name == "shock":
                    return 1 / rate, hit * Fraction(out.get("chance_per_hit", 0)), "the elemental ailment model"
                return (Fraction(out["cycle_s"]) if out.get("applies") else None), None, "the elemental ailment model"
        if name == "heavy_stun" and scorer.stun is not None and level:
            from ..combat import stun
            got = scorer.score_stun(self.build, self.enemy, stun.Scenario(enemy_level=level, rarity=self.scenario.rarity.lower()))
            if got.status == "scored":
                heavy = got.dealt["heavy_stun"]
                down = Fraction(heavy["downtime"])
                return (Fraction(heavy["duration_s"]) / down if down else None), None, "the stun model"
        return None, None, "no source: declare it in the scenario's events"


def _hit_types(probe):
    """The damage types the main skill's hit deals (`ailment_hit` holds its (type, low, high) ranges)."""
    return {t for t, _, high in probe["ailment_hit"][0] if high > 0}


def _words(scorer, stat):
    """The condition wordings the client stat lexicon gives a stat, from the gear, passive and jewel indexes."""
    out = set()
    for index in (scorer.gear, scorer.passives, scorer.replay.jewel_index):
        out.update((getattr(index, "derived", None) or {}).get(stat, {}).get("requires") or ())
    return tuple(sorted(out))


# ---------------------------------------------------------------- Glory

def _glory_incomes(run, rows, banner, main, probe, generation):
    rules, scenario = run.snap["rules"], run.scenario
    gate = Fraction(rules["glory"]["interval_s"])
    unique = Fraction(100 + (run.total(res.UNIQUE_FINAL, rows) if scenario.rarity == "Unique" else 0), 100)
    power = rules["power"][scenario.rarity]
    incomes, notes = [], []

    def add(stat, event, hundredths, per_monster):
        every, p, basis = run.event(event, main, probe)
        if p is not None:
            every = res.gated_interval(every, p, gate if per_monster else 0)
        elif every is not None and per_monster:
            every = every * max(1, math.ceil(gate / every))
        if every is None:
            notes.append(f"{stat}: {event} has {basis if 'no source' in basis else 'no event (' + basis + ')'}")
            return
        amount = res.glory_gain(hundredths * (unique if per_monster else 1), generation) * (scenario.monsters if per_monster else 1)
        clock = "main" if "main skill" in basis or "model" in basis else "wall"
        incomes.append(res.Income(stat, amount, every, clock, f"{event}: {basis}"))
    both = (rows, run.raw)
    for stat, event in res.POWER_EVENTS.items():
        if x := run.total(stat, rows):
            add(stat, event, Fraction(x * power), True)
    for stat, event in res.HUNDREDTH_EVENTS.items():
        if x := run.total(stat, rows):
            add(stat, event, Fraction(x), True)
    for stat, event in res.FLAT_EVENTS.items():
        if x := run.total(stat, *both):
            add(stat, event, Fraction(x * 100), False)
    for stat, event in res.AMOUNT_EVENTS.items():
        if x := run.total(stat, rows):
            per_s = Fraction(scenario.events.get(event, 0)).limit_denominator(10 ** 6)
            if per_s:
                incomes.append(res.Income(stat, res.glory_gain(x * per_s, generation), Fraction(1), "wall", f"{event}: declared per second"))
            else:
                notes.append(f"{stat}: declare events[{event!r}], the amount per second")
    for stat, x, every in ((res.PER_2S[0], run.total(res.PER_2S[0]), 2), (res.PER_2S_PRESENCE, 0, 2), (res.PER_S_FLASK, 0, 1), (res.PER_S_BANNER, 0, 1)):
        if stat == res.PER_2S_PRESENCE and scenario.rares_in_presence:
            x = run.total(stat) * scenario.rares_in_presence
        elif stat == res.PER_S_BANNER and banner:
            x = run.total(stat)
        elif stat == res.PER_S_FLASK and scenario.events.get("use_life_flask"):
            # on while a Life Flask was used Recently: the mean of the uptime
            share = uptime.window_uptime(float(scenario.events["use_life_flask"]), RECENTLY_S)
            x = run.total(stat) * Fraction(share).limit_denominator(10 ** 6)
        if x:
            incomes.append(res.Income(stat, res.glory_gain(x * 100, generation), Fraction(every), "wall", "regular"))
    return incomes, notes


def _generation(run, banner):
    """Increased Glory generation, percent (0x2823a60)."""
    out = run.total(res.GENERATION[0])
    if banner:
        out += run.total(res.GENERATION_BANNER)
    if any(i.get("slot") == "Body Armour" for i in run.build.items):
        out += run.total(res.GENERATION_BODY)
    if run.counts.get("tribute", 0) >= res.TRIBUTE:
        out += run.total(res.GENERATION_TRIBUTE)
    return out


def _glory_economy(run, main, probe, rows, tags, use_s, every_s, active):
    """The Glory of the spender: what it costs, what gives it and how often the skill can be used. The rates are per second."""
    banner, rules = "Banner" in tags, run.snap["rules"]["glory"]
    base = run.total(res.REQUIRED_GLORY, rows)
    if not base:
        raise _Refuse(f"{run.scenario.spender.skill} needs no Glory")
    required = res.glory_required(base, run.total(res.DIFFICULTY, rows), run.values(res.REQUIRED_FINAL, rows))
    maximum = required * (2 if run.total(res.DOUBLE_GLORY) else 1)
    generation = _generation(run, banner)
    incomes, notes = _glory_incomes(run, rows, banner, main, probe, generation)
    keep, retain = (Fraction(min(100, run.total(s)), 100) for s in (res.KEEP_GLORY, res.RETAIN_GLORY))
    refund = Fraction(run.total(res.EXPIRY_GLORY) * required, 100) if banner else Fraction(0)
    out = (res.glory_uses(required, incomes, use_s, idle_after_s=rules["idle_after_s"], idle_loss_per_s=rules["idle_loss_per_s"],
                          maximum=maximum, keep=keep, retain=retain, active_s=active,
                          gain_while_active=bool(run.total(res.WHILE_ACTIVE, rows)), every_s=every_s, expiry_refund=refund)
           if required else {"uses_per_s": 1 / float(max(use_s, every_s)), "glory_per_s": 0.0})
    return {"required": required, "maximum": maximum, "generation_pct": generation, "keep_chance": keep, "retain_chance": retain,
            "expiry_refund": refund, "sources": [{"stat": i.name, "glory": i.amount, "every_s": i.every_s, "basis": i.basis} for i in incomes],
            "no_income": notes, "use_s": use_s, "active_s": active, "every_s": every_s, "glory_per_s": out["glory_per_s"],
            "available_per_s": Fraction(out["uses_per_s"]).limit_denominator(10 ** 9)}


def _active(run, rows, tags, notes):
    """Seconds one use of the spender lasts."""
    from ..combat import skill_timing_mods as tm
    use = run.scenario.spender
    entry = run.snap["skills"].get(use.skill)
    if entry is None:  # a skill that needs Glory only through its support
        notes.append(f"{use.skill}: its duration is not in the snapshot, Glory is taken as gained while it is active")
        return Fraction(0)
    lasts = catalog.at_level(entry, use.level).get("base_skill_effect_duration", 0)
    return Fraction(tm.duration_ms(run.duration(res.effect_duration_ms, lasts, rows, tags), 0), 1000) if lasts else Fraction(0)


def _use_seconds(run):
    """Seconds one use of a spender the hit model does not score takes: declared, else the client's use time."""
    use, entry = run.scenario.spender, run.snap["skills"].get(run.scenario.spender.skill)
    if use.use_s is not None:
        return Fraction(use.use_s).limit_denominator(10 ** 6)
    if entry is None or not entry["use_ms"]:
        raise _Refuse(f"{use.skill}: the resources snapshot has no use time for it: declare use_s")
    return Fraction(entry["use_ms"], 1000)


def _wait(run, use_s, active):
    """Least seconds between two uses of a buff or a banner: its cooldown, and it is used again once it has ended."""
    use, entry = run.scenario.spender, run.snap["skills"].get(run.scenario.spender.skill)
    return max(Fraction(entry["cooldown_ms"].get(str(use.level), 0) if entry else 0, 1000), use_s + active)


def _glory(run, main, probe):
    rows, spend, tags = run.spender()
    use = run.scenario.spender
    if "Banner" in tags and "Attack" not in tags:  # Mounted Charge is a Banner that hits
        raise _Refuse(f"{use.skill}: what a banner does is not scored here; `glory_rate` gives how often it can be placed")
    if not run.total(res.REQUIRED_GLORY, rows):
        raise _Refuse(f"{use.skill} needs no Glory")
    notes = []
    active = _active(run, rows, tags, notes)
    buff = run.scorer.buffs is not None and use.skill in run.scorer.buffs["skills"]
    if buff:
        from ..combat.buffs import BuffSkill
        on = run.score(replace(run.build, buffs=tuple(run.build.buffs) + (BuffSkill(use.skill, use.level),)))
        use_s = _use_seconds(run)
        every = _wait(run, use_s, active)
    else:
        more = tuple((v, None) for s in (*res.SUPPORT_MORE, res.COMBO_MORE) for v in run.values(s, rows))
        spend = replace(spend, extra_more=tuple(spend.extra_more) + more)
        on = run.score(spend)
        use_s, every = run.use_time(spend, on), 1 / on.rate
        damage, hits = run.use_damage(spend, rows, tags)
    report = _glory_economy(run, main, probe, rows, tags, use_s, every, active)
    report["no_income"] += notes
    most, required = report["available_per_s"], report["required"]
    breaks = []
    # while Glory was consumed in the past 6 seconds
    per = run.total(res.ATTACK_PER_GLORY)
    attack = Fraction(0)
    if per and "Attack" in run.tags and most:
        pct = min(res.ATTACK_PER_GLORY_CAP, per * required)
        attack = run.score(replace(run.build, extra_increased=tuple(run.build.extra_increased) + ((pct, None),))).dps - main.dps
        breaks.append(Fraction(1, res.ATTACK_PER_GLORY_S))
        report["attack_damage_from_glory"] = {"percent": pct}
    pen = run.total(res.PEN_PER_GLORY)
    words = _words(run.scorer, res.PEN_PER_GLORY) if pen else ()
    if any(w in run.build.counts for w in words):
        raise _Refuse("the build declares a count of Glory skills used: the model gives it")
    gains = [Fraction(0)]  # dps with n uses in the past 6 seconds, less the main skill's
    if pen and most:
        gains += [run.score(replace(run.build, counts={**dict(run.build.counts), **dict.fromkeys(words, n)})).dps - main.dps
                  for n in range(1, math.ceil(most * 6) + 1)]
        breaks += [Fraction(n, 6) for n in range(1, len(gains))]
        report["penetration"] = {"per_skill_pct": pen}
    if buff and active:
        breaks.append(1 / active)

    def dps(f):
        n = f * 6
        low = min(math.floor(n), len(gains) - 1)
        high = min(low + 1, len(gains) - 1)
        rest = main.dps + min(Fraction(1), f * res.ATTACK_PER_GLORY_S) * attack + gains[low] + (n - low) * (gains[high] - gains[low])
        if buff:
            return (1 - f * use_s) * (rest + min(Fraction(1), f * active) * (on.dps - main.dps))
        return (1 - f * use_s) * rest + f * damage
    f, best = (most, dps(most)) if run.scenario.always_spend else res.best_rate(dps, most, breaks)
    report.update(uses_per_s=f, main_dps=main.dps)
    if most and f < most:
        report["not_all_used"] = "more uses would cost more damage than they give" if f else "no use gives more damage than it costs"
    if "attack_damage_from_glory" in report:
        report["attack_damage_from_glory"]["uptime"] = min(Fraction(1), f * res.ATTACK_PER_GLORY_S)
    if "penetration" in report:
        report["penetration"]["mean_uses_in_6_s"] = f * 6
    if buff:
        report.update(mode="buff", buff_uptime=min(Fraction(1), f * active), buffed_dps=on.dps)
        if on.dps == main.dps:
            report["effect_not_scored"] = f"{use.skill}: the hit model reads nothing it does for this build"
    else:
        report.update(mode="hit", damage_per_use=damage, spender_dps=f * damage, hits=hits)
    return best, report


def glory_rate(scorer, build, enemy, scenario, active_s=None):
    """How often the Glory of a skill allows its use, without any claim on what the skill does: a banner's placement, for the model that
    scores the banner. `build` holds the state its main skill attacks in (with or without the banner's buff). active_s: how long a use lasts
    when the caller knows better than the general skill effect duration (a banner's own duration stats).

    A dict: required, maximum, generation_pct, keep_chance, retain_chance, expiry_refund, sources (stat, glory, every_s, basis), no_income,
    use_s, active_s, every_s, glory_per_s (while the main skill is used) and uses_per_s (used again as soon as it has ended and can be
    paid), consumed ((source, stat, value) rows). Raises ValueError when it cannot be told."""
    if scorer.resources is None:
        raise ValueError("glory_rate needs the resources snapshot (hashes['resources'], catalog.resources)")
    res.check(scenario)
    if scenario.resource != "glory":
        raise ValueError("glory_rate: a Glory scenario")
    run, main, probe = _start(scorer, build, enemy, scenario)
    rows, _, tags = run.spender()
    notes = []
    active = _active(run, rows, tags, notes) if active_s is None else Fraction(active_s).limit_denominator(10 ** 6)
    use_s = _use_seconds(run)
    out = _glory_economy(run, main, probe, rows, tags, use_s, _wait(run, use_s, active), active)
    out["no_income"] += notes
    out["uses_per_s"] = out.pop("available_per_s")
    return {**_plain(out), "consumed": tuple(sorted(set(run.used)))}


# ---------------------------------------------------------------- Combo

def _combo(run, main, probe):
    scenario = run.scenario
    rows, spend, tags = run.spender()
    needed = sum(run.total(s, rows) for s in res.REQUIRED_COMBO)
    cap = run.total(res.MAX_COMBO, rows)
    if not needed and not cap:
        raise _Refuse(f"{scenario.spender.skill} uses no Combo: neither the skill nor its supports ask for it")
    needed = int(Fraction(needed) * res._pct(run.total(res.DIFFICULTY, rows)))
    strike, attack = "Strike" in run.tags, "Attack" in run.tags
    if not strike and not (attack and run.total(res.COMBO_ANY_HIT)):
        raise _Refuse(f"{run.build.skill} builds no Combo: it is not a Strike")
    if scenario.other_weapon_set and not run.total(res.COMBO_SHARE):
        raise _Refuse("the spender is bound to the other weapon set: its Combo is lost when the weapons are swapped")
    own = run.skill_rows(run.build.skill, run.build.skill_level) + run.main_rows
    if any(r[1] in res.REQUIRED_COMBO for r in own):
        raise _Refuse(f"{run.build.skill} needs Combo itself: it does not build any")
    gain = res.combo_gain(run.total(res.COMBO_CHANCE, run.raw, own), run.total(res.COMBO_EXTRA))
    delay = Fraction(run.duration(res.combo_delay_ms, run.snap["game"]["BaseComboStacksDecayDelayMs"], rows, tags), 1000)
    counts = dict(spend.counts)
    words = [w for stat in (res.COMBO_INC, res.COMBO_INC_CAPPED) if run.total(stat) for w in _words(run.scorer, stat) if "Combo" in w]
    if any(w in counts for w in words):
        raise _Refuse("the build declares a Combo count: the model gives it")
    more = [(v, None) for v in run.values(res.COMBO_MORE, rows)]
    per_stack = run.values(res.COMBO_MORE_PER, rows)
    p, use_g = Fraction(main.hit_pct or 0, 100), 1 / main.rate
    if needed:
        if scenario.stacks not in (None, needed):
            raise _Refuse(f"{spend.skill} needs and expends {needed} Combo")
        choices = [needed]
    else:
        choices = [min(cap, scenario.stacks)] if scenario.stacks else list(range(1, cap + 1))
    best = None
    timing = None
    for n in choices:
        built = replace(spend, counts={**counts, **dict.fromkeys(words, n)},
                        extra_more=tuple(spend.extra_more) + tuple(more) + tuple((v * n, None) for v in per_stack))
        got = run.score(built)
        timing = timing or (run.use_time(built, got), 1 / got.rate)  # the Combo changes no speed
        use_s, interval = timing
        uses = res.combo_uses(n, p, gain, use_g, delay)
        if uses is None:
            continue
        cycle = max(uses * use_g + use_s, interval)
        build_uses = (cycle - use_s) / use_g
        damage, hits = run.use_damage(built, rows, tags, cycle)
        dps = (build_uses * main.damage + damage) / cycle
        if best is None or dps > best[0]:
            best = (dps, {"stacks": n, "uses_to_build": uses, "uses_between": build_uses, "cycle_s": cycle, "use_s": use_s,
                          "spender_damage": damage, "hits": hits, "spender_uses_per_s": 1 / cycle, "main_dps": main.dps,
                          "gain": {str(k): v for k, v in gain.items()}, "lost_after_s": delay, "count_words": words})
    if best is None:
        raise _Refuse(f"no use of {run.build.skill} keeps the Combo: a use takes {float(use_g):.3g} s, the Combo is lost after {float(delay):.3g} s")
    if best[0] < main.dps and not scenario.always_spend:
        best[1].update(stacks=0, uses_between=None, cycle_s=None, spender_uses_per_s=0, not_used="no use gives more damage than it costs",
                       best_rotation_dps=best[0])
        return main.dps, best[1]
    return best


# ---------------------------------------------------------------- Infusions

def _infusion_supply(run, main, probe):
    """({type: generator pairs}, report rows): the Infusions picked up, per type and as Verisium ones."""
    scenario, snap = run.scenario, run.snap
    pairs = {t: [] for t in (*res.TYPES, "verisium")}
    report = []
    add = run.total(res.MORE_REMNANTS)
    remnant = (2 if run.total(res.REAPPEAR_REMNANT) else 1) * res._pct(run.total(res.DUPLICATE_REMNANT))
    remnant *= Fraction(scenario.pickup).limit_denominator(10 ** 6)
    same, other = Fraction(run.total(res.SAME_INFUSION), 100), Fraction(run.total(res.OTHER_INFUSION), 100)

    def give(kind, stream, mean, count, name):
        """`mean` pickups of `count` Infusions per event; an elemental pickup can give more of its type and one of another."""
        if kind == "verisium":
            pairs[kind].extend(res._pairs(stream, mean, count))
        else:
            pairs[kind].extend(res._pairs(stream, mean * (1 + same), count))
            if other:
                for t in res.TYPES:
                    if t != kind:
                        pairs[t].extend(res._pairs(stream, mean * other / 2, count))
        report.append({"source": name, "infusion": kind, "events_per_s": stream.events, "pickups_per_event": mean, "count": count,
                       "basis": stream.basis})
    for s in scenario.sources:
        entry = snap["skills"].get(s.skill)
        if entry is None or catalog.GENERATES not in entry["types"]:
            raise _Refuse(f"{s.skill}: the client does not list it as a skill that generates Infusions")
        rows = run.skill_rows(s.skill, s.level)
        supports, _ = run._supports(entry["types"], s.supports)
        through = (remnant * res._pct(add + run.total(res.MORE_REMNANTS, supports) if supports else add)
                   if "GeneratesRemnants" in entry["types"] else Fraction(1))
        spawn = [(stat, *v) for stat, v in res.SIPHON.items() if any(r[1] == stat for r in rows)]
        if spawn:  # a persistent skill: a chance per ailment inflicted
            for stat, event, kind in spawn:
                every, p, basis = run.event(event, main, probe)
                chance = Fraction(run.total(stat, rows), 100)
                if every is None or p == 0:
                    report.append({"source": s.skill, "infusion": kind, "events_per_s": 0.0, "basis": f"{event}: {basis}"})
                    continue
                rate = float(1 / every)
                stream = (uptime.Stream(rate * float(p), basis, rate, float(p), "trial") if p is not None and rate == float(main.rate)
                          else uptime.Stream(rate * float(1 if p is None else p), basis, None, None, "poisson"))
                give(kind, stream, chance * through, 1, s.skill)
            continue
        if s.infusion not in pairs:
            raise _Refuse(f"{s.skill}: infusion is one of fire, cold, lightning, verisium")
        limit = entry["cooldown_ms"].get(str(s.level)) or catalog.at_level(entry, s.level).get("base_skill_effect_duration")
        if s.uses_per_s is None and not limit:
            raise _Refuse(f"{s.skill}: the client states no cooldown or duration: declare its uses per second")
        rate = 1000.0 / limit if s.uses_per_s is None else min(float(s.uses_per_s), 1000.0 / limit if limit else float("inf"))
        if rate <= 0:
            raise _Refuse(f"{s.skill}: uses per second must be positive")
        basis = "declared uses" if s.uses_per_s is not None else "used as often as the client's cooldown or duration allows"
        count = run.total(res.VERISIUM_GRANT, rows) or 1
        give(s.infusion, uptime.Stream(rate, basis, rate, 1.0, "periodic"), through, count, s.skill)
    every = run.total(res.VERISIUM_EVERY)
    if every:
        give("verisium", uptime.Stream(1.0 / every, "one every period", 1.0 / every, 1.0, "periodic"), Fraction(1), 1, res.VERISIUM_EVERY)
    if scenario.events.get("use_mana_flask") and (chance := run.total(res.MANA_FLASK_INFUSION)):
        stream = uptime.Stream(float(scenario.events["use_mana_flask"]), "declared Mana Flask uses", None, None, "poisson")
        for t in res.TYPES:
            give(t, stream, Fraction(chance, 300), 1, res.MANA_FLASK_INFUSION)
    return pairs, report


def _infusion(run, main, probe):
    scenario, game = run.scenario, run.snap["game"]
    build = run.build
    own = run.skill_rows(build.skill, build.skill_level)
    pairs, supply = _infusion_supply(run, main, probe)
    if not any(pairs.values()):
        raise _Refuse("no Infusion source: name one in the scenario's sources")
    raise_all = run.total(res.MAX_INFUSION_ALL)
    maxima = {t: res.infusion_maximum(game["BaseMaximumInfusionCount"], run.total(res.MAX_INFUSION[t]), raise_all) for t in res.TYPES}
    maxima["verisium"] = max(maxima.values())
    duration = Fraction(res.half_away(game["BaseInfusionDurationMs"] * res._pct(run.total(res.INFUSION_DURATION))), 1000)
    archon = Fraction(run.total(res.KEEP_INFUSION_ARCHON)) * Fraction(scenario.lost_archon_uptime).limit_denominator(10 ** 6)
    keep = min(1.0, float(run.total(res.KEEP_INFUSION) + archon) / 100)
    blocked = bool(run.total(res.CANNOT_CONSUME_ANY, run.raw, run.main_rows))
    types = [t for t in res.TYPES if (run.total(res.CONSUMES[t], own) or t in run.snap["infused"].get(build.skill, {})) and not blocked
             and not run.total(res.CANNOT_CONSUME[t], run.raw, run.main_rows)]
    rate, use_s = float(main.rate), 1 / float(main.rate)
    chain = res.infusion_chain({t: maxima[t] for t in types}, maxima["verisium"], pairs, pairs["verisium"], use_s, duration, keep)
    # The uptimes of the conditions: consumed Recently (a trial per use), collected in the past 8 seconds, held now
    states = []  # (label, uptime, changes to the build)
    share = max(0.0, 1 - chain["uses"].get((), 0.0))
    if run.total(res.SPELL_CONSUMED):
        up = uptime.streams_uptime([(uptime.Stream(rate * share, "uses that consume", rate, share, "trial"), 1.0)], RECENTLY_S)
        states.append(("consumed Recently", up, {"conditions": _words(run.scorer, res.SPELL_CONSUMED)}))
    for stat, t in res.COLLECTED.items():
        if run.total(stat):
            states.append((f"collected {t}", uptime.streams_uptime(pairs[t], 8), {"conditions": _words(run.scorer, stat)}))
    for stat, (t, damage) in res.HELD_MORE.items():
        for v in run.values(stat, run.main_rows):
            if (t in types) if t else types:
                raise _Refuse(f"{stat}: the skill consumes the Infusions this support asks it to hold")
            held = [p for k, ps in pairs.items() if t is None or k == t for p in ps]
            states.append((f"holds {t or 'any'} Infusion", uptime.streams_uptime(held, float(duration)), {"more": (v, damage)}))
    if any(w in build.conditions for _, _, change in states for w in change.get("conditions", ())):
        raise _Refuse("the build declares an Infusion condition: the model gives its uptime")
    live = [s for s in states if s[1] > 0]

    # the infused use: the skill's own more damage, or the stat set the Infusion adds or swaps in
    infused = {}
    own_values = {s: run.total(s, own) for s in res.MORE_INFUSED}
    for t in types:
        more = [own_values[s] for s, k in res.MORE_INFUSED.items() if k == t and own_values[s]]
        part = run.snap["infused"].get(build.skill, {}).get(t)
        if more or part:
            infused[t] = (more, part)
    finds = {}  # {types that change the use: share of the uses}
    for served, p in chain["uses"].items():
        on = tuple(t for t in infused if t in served)
        finds[on] = finds.get(on, 0.0) + p

    def use(b, on):
        """(damage, seconds) of one use of build `b` with the Infusions of types `on` consumed."""
        more = tuple((v, None) for t in on for v in infused[t][0])
        got = run.score(replace(b, extra_more=tuple(b.extra_more) + more))
        damage, seconds = got.damage, 1 / got.rate
        for t in on:
            part = infused[t][1]
            if part:
                alt = run.score(replace(b, part=part["part"], extra_more=tuple(b.extra_more) + more))
                damage, seconds = (alt.damage, 1 / alt.rate) if part["how"] == "replaces" else (damage + alt.damage, seconds)
        return float(damage), float(seconds)
    damage = seconds = 0.0
    for mask in itertools.product((False, True), repeat=len(live)):
        weight, b = 1.0, build
        for on, (_, up, change) in zip(mask, live):
            weight *= up if on else 1 - up
            if on:
                b = replace(b, conditions=frozenset(b.conditions) | frozenset(change.get("conditions", ())),
                            extra_more=tuple(b.extra_more) + ((change["more"],) if "more" in change else ()))
        if weight <= 0:
            continue
        for on, p in finds.items():
            if p > 0:
                d, s = use(b, on)
                damage, seconds = damage + weight * p * d, seconds + weight * p * s
    report = {"supply": supply, "maximum": maxima, "duration_s": duration, "keep_chance": keep, "consumes": types,
              "uses": [{"consumes": list(k), "share": p} for k, p in sorted(chain["uses"].items())], "share": chain["share"],
              "held": {**chain["mean"], "verisium": chain["mean_verisium"]}, "infused": {t: {"more_pct": list(m), "part": p} for t, (m, p) in infused.items()},
              "conditions": [{"state": n, "uptime": u} for n, u, _ in states], "main_dps": main.dps}
    if types and not infused:
        report["no_infused_damage"] = "the client states no damage the hit model can put on an infused use of this skill"
    return damage / seconds, report


# ---------------------------------------------------------------- Darkness

def _darkness(run, main, probe):
    from . import eclipse_score
    scenario, game, build = run.scenario, run.snap["game"], run.build
    if "Attack" not in run.tags:
        raise _Refuse("only an Ambushing Attack expends Darkness for damage")
    own = run.skill_rows(build.skill, build.skill_level) + run.main_rows
    words = eclipse_score.ambush_words(run.scorer)
    ambush = run.score(replace(build, conditions=frozenset(build.conditions) | frozenset(words)))
    factor = eclipse_score.ambush_factor(run.scorer.darkness, build) if run.scorer.darkness is not None else Fraction(1)
    q = Fraction(scenario.ambush_share).limit_denominator(10 ** 6)
    if not q:
        raise _Refuse("no use is an Ambushing Attack (ambush_share is 0)")
    maximum = game["BaseMaximumDarkness"] + run.total(res.MAX_DARKNESS)
    crit = Fraction(probe.get("crit_pct", 0)) / 100
    hit = Fraction(main.hit_pct or 0, 100)
    recent_crit = uptime.streams_uptime([(uptime.Stream(float(main.rate * hit * crit), "", float(main.rate), float(hit * crit), "trial"), 1.0)],
                                        RECENTLY_S)
    regen = run.total(res.DARKNESS_REGEN) + run.total(res.DARKNESS_REGEN_CRIT) * Fraction(recent_crit).limit_denominator(10 ** 6)
    events = scenario.events
    gains = Fraction(events.get("darkness_gained", 0)).limit_denominator(10 ** 6)
    if "chaos" in _hit_types(probe) or "Chaos" in run.tags:
        gains += run.total(res.DARKNESS_ON_HIT) * main.rate * hit
    if events.get("enter_stealth"):
        gains += run.total(res.DARKNESS_ON_STEALTH, run.raw, own) * Fraction(events["enter_stealth"]).limit_denominator(10 ** 6)
    income = res.darkness_income(regen, gains, run.total(res.DARKNESS_GAINED))
    if not income:
        raise _Refuse("no Darkness is gained: no regeneration, and events['darkness_gained'] is not declared")
    interval = 1 / (main.rate * q)
    spent = res.darkness_spent(income, interval, maximum)
    count = sum(run.total(s, run.raw, own) for s in res.DARKNESS_COUNT)
    more = res.darkness_more(spent, game["BaseMoreDamagePerDarkness"], count, run.values(res.DARKNESS_COUNT_FINAL, own))
    report = {"maximum": maximum, "income_per_s": income, "ambush_interval_s": interval, "expended": spent, "more_pct": more,
              "count_as_increase": count, "crit_recently_uptime": recent_crit, "ambush_words": list(words), "ambush_factor": factor,
              "main_dps": main.dps}
    ambush_build = replace(build, conditions=frozenset(build.conditions) | frozenset(words))
    per = run.total(res.CHAOS_PER_DARKNESS)
    if per:
        (pct_a, up_a), (pct, up) = res.spent_recently(per, spent, interval)
        report["chaos_damage"] = {"percent": pct, "uptime": up, "ambush_percent": pct_a}

        def with_chaos(b, plain, pct, up):
            if not up or not pct:
                return plain.dps
            on = run.score(replace(b, extra_increased=tuple(b.extra_increased) + ((pct, ("chaos",)),)))
            return up * on.dps + (1 - up) * plain.dps
        return (q * with_chaos(ambush_build, ambush, pct_a, up_a) * factor * (1 + more / 100)
                + (1 - q) * with_chaos(build, main, pct, up)), report
    return q * ambush.dps * factor * (1 + more / 100) + (1 - q) * main.dps, report


MODELS = {"glory": _glory, "combo": _combo, "infusion": _infusion, "darkness": _darkness}
NOT_MODELLED = {
    "glory": ("the hits of more than one projectile of a use",
              "the Glory several skills build at once: one spender per score",
              "a Glory buff on the spender's own hit: the client does not state whether the use that consumes it has it"),
    "combo": ("the extra area and elemental damage of Tempest Bell's shockwaves",
              "Finality, and the bonuses of the spent Combo other than damage (Tailwind, Guard, charges, area)",
              "the movement between the uses of a rotation"),
    "infusion": ("the infused effects that are not damage of a stat set the hit model scores (ground, chains, area, bolt frequency)",
                 "where a Remnant lands (scenario.pickup)"),
    "darkness": ("the Rage a gain of Darkness pushes out", "Darkness lost after 30 seconds without a gain: there is always a gain")}


def _start(scorer, build, enemy, scenario):
    """(run, `Score` of the main skill with the supports the scenario adds, its probe)."""
    probe = {}
    run = _Run(scorer, build, enemy, scenario)
    main = run.score(run.build, probe)
    tribute = dict(build.spirit_inputs).get("tribute")
    run.counts = {"strength": int(probe["totals"]["Str"]), "intelligence": int(probe["totals"]["Int"]),
                  **({"tribute": tribute} if tribute is not None else {})}
    return run, main, probe


def score_resources(scorer, build, enemy, scenario) -> ResourceScore:
    if scorer.resources is None:
        raise ValueError("score_resources needs the resources snapshot (hashes['resources'], catalog.resources)")
    res.check(scenario)
    rule = scorer.rule + SUFFIX
    community = scorer._score(build, enemy)

    def refuse(*why):
        return ResourceScore(community, scenario.resource, "refused", reasons=tuple(why), rule=rule)
    if community.status != "scored":
        return refuse("community score refused", *community.reasons)
    if build.hands:
        return refuse("a build with several hands is not modelled")
    try:
        run, main, probe = _start(scorer, build, enemy, scenario)
        dps, report = MODELS[scenario.resource](run, main, probe)
    except _Refuse as exc:
        return refuse(str(exc))
    consumed = tuple(sorted(set(run.used)))
    unread = tuple(sorted({*run.unread, *(set(run.durations) - set(run.used))}))
    coverage, moved = scorer._count_consumed(community, consumed, {})
    out = ResourceScore(community, scenario.resource, "scored", _sig(dps), _plain(report), consumed, unread, moved,
                        coverage, coverage >= scorer.threshold and "effect_not_scored" not in report, NOT_MODELLED[scenario.resource], (), rule)
    return replace(out, digest=content_hash(out.as_dict()))
