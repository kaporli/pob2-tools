"""Score a build with what its supports do beyond the hit support catalog (#379, opt-in; docs/specs/support-effects.md).

`score_supported` plans the supports (`combat.support_effects`), scores the hit with their rows, gem levels, cooldown and hits per use, and
runs every model the scorer has a snapshot for with the support stats added: ailments, elemental ailments, stun, leech and recovery (through
the survival), and delivery when the scenario declares targets. A buff that an event of the skill gives is weighted by its share of time,
from the events the models report. `ClientScorer.score` and its digests are unchanged.

The numbers combine as (**model choice**): dps = hit dps x damage taken multiplier (shock, electrocute) x (1 - share of time the player is
stunned) + ailment and damage over time dps. `kill_dps` divides it by the share of life a Culling Strike leaves to deal.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..combat import ailments as ailments_module, elemental as elemental_module, stun as stun_module
from ..combat import support_effects as se
from ..domain.identity import content_hash
from .client_score import Build, EnemyProfile, Score, _sig


@dataclass(frozen=True)
class Scenario:
    """What the build does not give. enemy_level: the monster level of the Ailment, Poise and Withered thresholds. rarity: normal, magic,
    rare or unique. ailments, elemental, stun, delivery: the scenarios of those models (None: the enemy level and rarity above; delivery
    does not run without one). seconds: ((state, seconds), ...) spent "channelling" or "stationary". persistent: ((support id, level),
    ...) on persistent skills that are active, besides those of `Build.reservations`. uptime: a `combat.uptime.Scenario` that weights
    the conditions of the hit rows (None: the conditions the build declares hold, the others do not)."""

    enemy_level: int
    rarity: str = "normal"
    ailments: object = None
    elemental: object = None
    stun: object = None
    delivery: object = None
    seconds: tuple = ()
    persistent: tuple = ()
    uptime: object = None

    def __post_init__(self):
        if self.rarity not in ("normal", "magic", "rare", "unique"):
            raise ValueError("rarity is normal, magic, rare or unique")


@dataclass(frozen=True)
class SupportScore:
    """without: the `Score` with only the supports of the hit catalog. supported: the `Score` with every support read (no buffs).
    hit_dps: its dps with the buffs weighted by their share of time."""

    status: str
    without: Score | None
    supported: Score | None = None
    dps: Fraction | None = None
    kill_dps: Fraction | None = None
    hit_dps: Fraction | None = None
    ailment_dps: Fraction = Fraction(0)
    damage_taken_multiplier: Fraction = Fraction(1)
    player_stunned: Fraction = Fraction(0)
    enemy_output_factor: Fraction = Fraction(1)
    delivery: dict = field(default_factory=dict)
    survival: dict | None = None
    skill_level: int | None = None
    recovery_pct: int = 100
    hits_per_use: Fraction = Fraction(1)
    buffs: tuple = ()
    ailments: dict = field(default_factory=dict)
    elemental: dict = field(default_factory=dict)
    stun: dict = field(default_factory=dict)
    consumed: tuple = ()
    skipped: tuple = ()
    coverage: Fraction = Fraction(0)
    ranked: bool = False
    reasons: tuple = ()
    rule: str = ""
    digest: str = ""

    def as_dict(self):
        def plain_value(x):
            if isinstance(x, Fraction):
                return str(x)
            if isinstance(x, dict):
                return {str(k): plain_value(v) for k, v in x.items()}
            if isinstance(x, (tuple, list)):
                return [plain_value(v) for v in x]
            return x
        out = {k: plain_value(v) for k, v in self.__dict__.items() if k not in ("without", "supported", "digest")}
        return {"schema": "evaluation.support_score/1", "without_digest": self.without.digest if self.without else None,
                "supported_digest": self.supported.digest if self.supported else None, **out}


def _f(x):
    """A model number as an exact Fraction of 12 significant digits."""
    return x if isinstance(x, Fraction) else Fraction(str(_sig(float(x))))


def _share(p, n):
    """Share of time a state holds that each of `n` independent hits in its duration refreshes with chance `p`."""
    p = min(max(p, Fraction(0)), Fraction(1))
    return _f(1 - float(1 - p) ** float(n)) if p and n > 0 else Fraction(0)


def _models(scorer, b, enemy, scn, stats, withered=Fraction(0)):
    """{model: score} of a prepared build for each model the scorer has a snapshot of. withered: percent more damage over time taken from the
    skill's own Withered stacks. Raises ValueError with a refusal."""
    out = {}
    for name, module, run, own in (("elemental", elemental_module, scorer.score_elemental, scn.elemental),
                                   ("stun", stun_module, scorer.score_stun, scn.stun),
                                   ("ailments", ailments_module, scorer.score_ailments, scn.ailments)):
        if getattr(scorer, name) is None:
            continue
        rows = list(stats)
        if name == "ailments":
            rows = _while(rows, out)
            base = own or module.Scenario(enemy_level=scn.enemy_level)
            if any(k[0] != b.skill for k in base.dot_skills):
                raise ValueError("ailments: dot_skills of another skill would take the supports of this one")
            if not base.dot_skills and _own_dot(scorer, b):
                base = replace(base, dot_skills=((b.skill, b.skill_level, b.part),))
            if withered:
                base = replace(base, dot_taken=tuple(base.dot_taken) + (("Withered", withered),))
        else:
            base = own or module.Scenario(enemy_level=scn.enemy_level, rarity=scn.rarity)
        base = replace(base, stats=tuple(base.stats) + tuple(rows))
        got = run(b, enemy, base)
        if got.status == "scored" and name == "ailments" and any(r[1] in _WHILE for r in stats):
            # the other damaging ailment is known only now: a second pass weights the magnitude by its share of time
            out["ailments"] = got
            got = run(b, enemy, replace(base, stats=tuple(own.stats if own else ()) + tuple(_while(list(stats), out))))
        if got.status != "scored":
            raise ValueError(f"{name}: " + "; ".join(got.reasons))
        out[name] = got
    return out


def _roles(role):
    return {s: a[2] for s, (channel, a, _) in se.VOCAB.items() if channel == "side" and a[1] == role}


_WHILE = _roles("magnitude_while")


def _held(out, state):
    """Share of time `state` is on the target, from the models that ran."""
    if state == "freeze":
        return _f(out["elemental"].ailments["freeze"].get("downtime", 0)) if out.get("elemental") else Fraction(0)
    if state == "shock":
        return _f(out["elemental"].ailments["shock"].get("uptime", 0)) if out.get("elemental") else Fraction(0)
    if state == "electrocute":
        return _f(out["elemental"].ailments["electrocute"].get("downtime", 0)) if out.get("elemental") else Fraction(0)
    if state == "pinned":
        return _f(out["stun"].dealt.get("pin", {}).get("downtime", 0)) if out.get("stun") else Fraction(0)
    got = out["ailments"].ailments.get({"bleeding": "bleed"}.get(state, state)) if out.get("ailments") else None
    if not got or not got["concurrent"]:
        return Fraction(0)
    p = got["chance_per_hit"]
    return _share(p, got["concurrent"] / p)


def _while(rows, out):
    """The rows, with a magnitude that needs another ailment on the target scaled by the share of time it is there."""
    return [(src, stat, value * _held(out, _WHILE[stat][1])) if stat in _WHILE else (src, stat, value) for src, stat, value in rows]


def _own_dot(scorer, b):
    row = scorer.skill_dot.get((b.skill, b.skill_level, b.part)) if scorer.skill_dot else None
    return bool(row and (row["dot_per_minute"] or row["decay_per_minute"]))


def _event(scorer, b, buff, probe, out, scn):
    """(share of time the buff holds, basis)."""
    rate, landing = Fraction(probe["rate"]), probe["ailment_hit"][4] * Fraction(probe["ailment_hit"][3], 100)
    seconds = None if buff.duration_s is None else buff.duration_s / 1000
    if buff.event == "always":
        return Fraction(1), "every use"
    if buff.event == "every_uses":
        if buff.duration_s <= 0:
            raise ValueError("a count of uses must be positive")
        return 1 / buff.duration_s, f"one use in {buff.duration_s}"
    if buff.event == "one_use_each":
        return min(1 / (rate * Fraction(buff.value, 1000)), Fraction(1)), "one use for each interval"
    if buff.event == "crit":
        return _share(_f(probe["crit_pct"]) / 100, landing * seconds), "critical hits per second"
    if buff.event == "bleeding" or buff.event == "pinned":
        return _held(out, buff.event), "share of time the state is on the target"
    if buff.event == "poison_stacks":
        got = out["ailments"].ailments.get("poison") if out.get("ailments") else None
        cap = buff.duration_s  # the most percent the stat allows
        return (min(_f(got["active"]) * buff.value / cap, Fraction(1)) if got else Fraction(0)), "poisons on the target"
    if buff.event == "mana_spent":
        cost, mana = probe["bound"].amount, probe["totals"]["Mana"]
        if not cost or not mana:
            return Fraction(0), "the skill costs no mana"
        return min(seconds * cost * rate / (Fraction(mana) * buff.value / 100), Fraction(1)), "mana spent per second"
    if buff.event in ("ignite", "shock", "shock_or_electrocute"):
        if buff.event == "ignite":
            got = out["ailments"].ailments.get("ignite") if out.get("ailments") else None
            return (_share(got["chance_per_hit"], landing * seconds) if got else Fraction(0)), "Ignites per second"
        el = out.get("elemental")
        if not el:
            return Fraction(0), "needs the elemental ailment model"
        shock = _share(el.ailments["shock"].get("chance_per_hit", Fraction(0)), landing * seconds) if el.ailments["shock"].get("applies") else Fraction(0)
        if buff.event == "shock":
            return shock, "Shocks per second"
        cycle = el.ailments["electrocute"].get("cycle_s") if el.ailments["electrocute"].get("applies") else None
        elec = min(seconds / _f(cycle), Fraction(1)) if cycle else Fraction(0)
        return 1 - (1 - shock) * (1 - elec), "Shocks and Electrocutions per second"
    if buff.event == "freeze":
        el = out.get("elemental")
        fr = el.ailments["freeze"] if el else {}
        if not fr.get("applies"):
            return Fraction(0), "no Freeze"
        longer = next((v for _, s, v in buff.stats if s == "support_ice_bite_vs_unique_buff_duration_+%_final"), 0) if scn.rarity == "unique" else 0
        return min(seconds * (100 + longer) / 100 / _f(fr["cycle_s"]), Fraction(1)), "one Freeze per freeze cycle"
    if buff.event == "heavy_stun":
        st = out.get("stun")
        heavy = st.dealt["heavy_stun"] if st else {}
        if not heavy.get("stuns"):
            return Fraction(0), "no Heavy Stun"
        return min(seconds / _f(heavy["cycle_s"]), Fraction(1)), "one Heavy Stun per stun cycle"
    raise ValueError(f"unknown event {buff.event!r}")


def _buffed(scorer, b, buff, rules, scn):
    """The build while the buff holds, or None when the build already has its effect."""
    first, src, stat = buff.effect[0], buff.source, buff.stat
    if first == "vampiric":
        return replace(b, support_effects=b.support_effects.plus([se._hit_row(src, stat, "PhysicalDamage", "MORE", rules["vampiric_physical_more"],
                                                                              ("physical",))]),
                       extra_stats=b.extra_stats + ((src, "base_life_leech_from_physical_attack_damage_permyriad", rules["vampiric_life_leech"] * 100),))
    if first == "arcane_surge":
        return replace(b, support_effects=b.support_effects.plus([se._hit_row(src, stat, "Speed", "INC", rules["arcane_surge_cast_speed"], None, (), ("Cast",))]))
    if first == "exposure":
        if any(isinstance(s, tuple) and s and s[0] == "Exposure" for s in b.enemy_states):
            return None
        points = rules["exposure_points"] * (100 - rules["exposure_less"].get(scn.rarity, 0)) // 100
        return replace(b, enemy_states=tuple(b.enemy_states) + (("Exposure", tuple((t, points) for t in ("fire", "cold", "lightning"))),))
    name, kind, tags = buff.effect
    value = buff.value if buff.event != "poison_stacks" else int(buff.duration_s)
    return replace(b, support_effects=b.support_effects.plus(se._damage_rows(src, stat, name, kind, value, None, (), tags)))


def _withered(plan, probe, thresholds, rules, level):
    """(mean Withered stacks, chance per hit) of the hits: 1 percent for each step of the enemy's Ailment Threshold dealt as chaos damage."""
    _, step, duration, surpass, _ = plan.withered
    ranges, crit_mult, crit_pct, hit_pct, rate = probe["ailment_hit"]
    chaos = sum((Fraction(lo + hi) / 2 for t, lo, hi in ranges if t == "chaos"), Fraction(0))
    chaos *= 1 + Fraction(crit_pct) / 100 * (Fraction(crit_mult) - 1)
    chance = chaos / thresholds[level - 1] * 100 / step
    chance = chance if surpass else min(chance, Fraction(1))
    return min(chance * Fraction(hit_pct, 100) * rate * duration, Fraction(rules["withered_max"])), chance


def score_supported(scorer, build: Build, enemy: EnemyProfile, scenario: Scenario) -> SupportScore:
    """See the module text. A build the plan or a model refuses gives a refused score that names why."""
    snap = scorer.support_effects
    if snap is None:
        raise ValueError("score_supported needs the support effects snapshot (hashes={'support_effects': ...})")
    if not isinstance(scenario, Scenario):
        raise TypeError("scenario must be an evaluation.support_score.Scenario")
    rule = scorer.rule + "+supports"
    without = None

    def refused(*reasons):
        return SupportScore("refused", without, reasons=tuple(reasons), rule=rule)
    if build.hands or build.charges is not None or build.support_effects is not None:
        return refused("supports: dual wield, a charge method or a prepared build is not modelled")
    if build.enemy_level is None:
        build = replace(build, enemy_level=scenario.enemy_level)
    tags = scorer.replay.skill_tags(build.skill)
    persistent = tuple(scenario.persistent) + tuple(s for r in build.reservations for s in r.supports if s[0] in snap["supports"])
    try:
        dm = None if build.distance is None else int(Fraction(build.distance) * 10)
        plan = se.plan(snap, tags, tuple(build.supports), scorer.replay._supports, dm, dict(scenario.seconds), persistent)
    except ValueError as exc:
        return refused("supports: " + str(exc))
    base = replace(build, supports=plan.catalog)
    without = scorer._score(base, enemy)
    if without.status != "scored":
        return refused("score without the supports refused", *without.reasons)
    recovery = tuple(r for r in plan.stats if se.VOCAB[r[1]][:2] == ("model", ("leech",)))
    b = replace(base, support_effects=plan.hit, skill_level=build.skill_level + plan.level, extra_stats=build.extra_stats + recovery + tuple(plan.character))
    if scenario.rarity != "normal" and b.rarity == "Normal":
        b = replace(b, rarity=scenario.rarity.capitalize())
    skipped, read = list(plan.skipped), list(plan.used)
    try:
        b, hits, pct = _timed(scorer, b, enemy, plan, tags, read, skipped)
        probe = {}
        supported = scorer._score(b, enemy, probe)
        if supported.status != "scored":
            return refused(*supported.reasons)
        stats = [r for r in plan.stats if r not in recovery]
        withered = Fraction(0)
        if plan.withered:
            source = scorer.elemental or scorer.ailments
            if source is None:
                skipped.append((*plan.withered[0], "needs the ailments or elemental snapshot (Ailment Threshold)"))
            else:
                stacks, _ = _withered(plan, probe, source["ailment_threshold"], snap["rules"], scenario.enemy_level)
                withered = stacks * snap["rules"]["withered_dot_taken"]
        out = _models(scorer, b, enemy, scenario, stats, withered)
        if withered and out.get("ailments") and (out["ailments"].ailment_dps or out["ailments"].dot_dps):
            read += plan.withered[4]
    except ValueError as exc:
        return refused("supports: " + str(exc))
    hit_dps, ail = supported.dps, _over_time(out)
    if scenario.uptime is not None:
        hit_dps = _f(scorer.score_uptime(b, enemy, scenario.uptime).weighted_dps)
    report, plain_hit = [], supported.dps
    for buff in plan.buffs:
        try:
            share, basis = _event(scorer, b, buff, probe, out, scenario)
            share = min(max(share, Fraction(0)), Fraction(1))
            on = _buffed(scorer, b, buff, snap["rules"], scenario) if share else None
            if on is None:
                skipped += [(*r, "the event never happens" if not share else "the build declares the state") for r in buff.stats]
                report.append({"support": buff.source, "stat": buff.stat, "event": buff.event, "uptime": share, "basis": basis, "hit_factor": Fraction(1)})
                continue
            with_buff = scorer._score(on, enemy)
            if with_buff.status != "scored":
                return refused(*with_buff.reasons)
            ratio = with_buff.dps / plain_hit
            over = _over_time(_models(scorer, on, enemy, scenario, stats, withered))
        except ValueError as exc:
            return refused(f"supports: {buff.source}: {exc}")
        hit_dps *= 1 - share + share * ratio
        if _over_time(out):
            ail *= 1 - share + share * over / _over_time(out)
        if ratio != 1 or over != _over_time(out) or buff.effect[0] == "vampiric" and with_buff.survival != supported.survival:
            read += buff.stats
        else:
            skipped += [(*r, "the buff changes nothing of this skill") for r in buff.stats]
        report.append({"support": buff.source, "stat": buff.stat, "event": buff.event, "uptime": share, "basis": basis, "hit_factor": ratio})
    for rule_, src, stat, value, rows, parts in plan.states:
        try:
            on, over, uses = _states(scorer, b, enemy, scenario, (rule_, src, stat, value, parts), snap["rules"], stats, withered)
        except ValueError as exc:
            return refused(f"supports: {src}: {exc}")
        hit_dps *= on / plain_hit
        if _over_time(out):
            ail *= over / _over_time(out)
        (read if on != plain_hit or over != _over_time(out) else skipped).extend(
            rows if on != plain_hit or over != _over_time(out) else [(*r, "changes nothing of this skill") for r in rows])
        report.append({"support": src, "stat": stat, "event": rule_, "uptime": None, "basis": uses, "hit_factor": on / plain_hit})
    el, st = out.get("elemental"), out.get("stun")
    taken = _f(el.effects["damage_taken_multiplier"]) if el else Fraction(1)
    stunned = st.player_stunned if st else Fraction(0)
    dps = hit_dps * taken * (1 - stunned) + ail
    kill = dps
    for row, rarities in plan.cull:
        if scenario.rarity in rarities:
            kill = dps * 100 / (100 - snap["rules"]["culling"][scenario.rarity])
            read.append(row)
        else:
            skipped.append((*row, "the enemy is not " + " or ".join(rarities)))
    delivered = {}
    if scenario.delivery is not None:
        dl = scorer.score_delivery(b, enemy, supports=tuple(build.supports), scenario=replace(scenario.delivery, stats=tuple(scenario.delivery.stats) + tuple(
            r for r in stats if se.VOCAB[r[1]][:2] == ("model", ("delivery",))))) if scorer.delivery is not None else None
        if dl is not None and dl.status == "scored":
            delivered = {"primary_dps": dps * dl.hits["primary"], "total_dps": dps * dl.hits["total"], "hits": dl.hits, "expected": dl.expected}
            read += list(dl.consumed)
        elif dl is not None:
            delivered = {"refused": list(dl.reasons)}
    models = [m for m in (out.get("ailments"), el, st) if m is not None]
    for m in models:
        read += [r for r in m.consumed if r[0].startswith("support:")]
        skipped += [r for r in m.skipped if r[0].startswith("support:")]
    read += _recovery_read(supported, plan, recovery, scorer)
    consumed = tuple(dict.fromkeys(o for r in read for o in _own(plan, r)))
    cov, _ = scorer._count_consumed(supported, [(s, x, v) for s, x, v in consumed], {})
    output = (1 - (_f(st.enemy_downtime) if st else 0)) * (_f(el.effects["enemy_output_factor"]) if el else 1)
    ranked = cov >= scorer.threshold
    result = SupportScore("scored", without, supported, dps, kill, hit_dps, ail, taken, stunned, output, delivered,
                          _survival(supported.survival, st, output, enemy),
                          b.skill_level, pct, hits, tuple(report), out["ailments"].ailments if out.get("ailments") else {},
                          el.ailments if el else {}, st.dealt if st else {}, consumed, tuple(dict.fromkeys(tuple(r) for r in skipped)), cov, ranked,
                          () if ranked else (f"coverage {float(cov):.4f} below threshold {float(scorer.threshold):.4f}",), rule)
    return replace(result, digest=content_hash(result.as_dict()))


def _survival(survival, stun, output, enemy):
    """The survival with the enemy hitting `output` times as often (Heavy Stun, Freeze, Electrocute, Chill), as `score_stun` and
    `score_elemental` do it, and the player's block off while it is stunned (`stun.survival`). time_to_death None: the enemy never hits."""
    if not survival or not enemy.hit.hit_rate:
        return survival
    total = stun.survival["total_hits"] if stun and stun.survival else survival["total_hits"]
    rate = float(_f(enemy.hit.hit_rate) * output)
    death = _sig(total / rate) if rate > 0 else None
    # a timeline with leech or flasks that the build survives is survived with fewer enemy hits too
    survives = death is None or death >= enemy.window_s or bool(survival["survives"] and total >= survival["total_hits"])
    return {**survival, "total_hits": total, "time_to_death": death, "survives": survives, "enemy_hit_rate": _sig(rate)}


def _states(scorer, b, enemy, scn, entry, rules, stats, withered):
    """(hit dps, damage over time dps, share or number of uses in each state) of a value that changes from use to use."""
    rule, src, stat, value, parts = entry
    if rule == "since_crit":
        cap, crit_damage, crit_damage_cap = parts
        seconds = -(-cap // value)
        rows = [[se._hit_row(src, stat, "CritChance", "INC", min(value * s, cap))]
                + ([se._hit_row(src, stat, "CritMultiplier", "MORE", max(crit_damage * s, crit_damage_cap))] if crit_damage else [])
                for s in range(seconds + 1)]
    else:
        limit, disabled_ms = parts
        rows = [[se._hit_row(src, stat, "Speed", "MORE", value * s, None, (), ("Attack",))] for s in range(limit + 1)]
    dps, over, probes = [], [], []
    for extra in rows:
        on, probe = replace(b, support_effects=b.support_effects.plus(extra)), {}
        got = scorer._score(on, enemy, probe)
        if got.status != "scored":
            raise ValueError("; ".join(got.reasons))
        dps.append(got.dps)
        over.append(_over_time(_models(scorer, on, enemy, scn, stats, withered)))
        probes.append(probe)
    rates = [Fraction(p["rate"]) for p in probes]
    if rule == "since_crit":
        crit = []
        for p, rate in zip(probes, rates):
            _, _, crit_pct, hit_pct, landed = p["ailment_hit"]
            crit.append(_share(_f(crit_pct) / 100 * Fraction(hit_pct, 100), landed / rate))
        shares = se.since_crit(1 / rates[0], crit, seconds)
        return _f(sum(w * d for w, d in zip(shares, dps))), _f(sum(w * d for w, d in zip(shares, over))), tuple(_f(w) for w in shares)
    uses, total, _ = se.recent_uses([1 / r for r in rates], rules["recently_s"], limit, Fraction(disabled_ms, 1000))
    hit = sum(n * d / r for n, d, r in zip(uses, dps, rates)) / total
    return _f(hit), _f(sum(n / r * d for n, d, r in zip(uses, over, rates)) / total), tuple(uses)


def _over_time(out):
    a = out.get("ailments")
    return a.dps - a.hit_dps if a else Fraction(0)


def _own(plan, row):
    """The support's own stat rows of a row a model read (a persistent support's stat reaches the models under their id)."""
    if row in plan.renamed:
        return plan.renamed[row]
    return [next((r for r in plan.stats if r[:2] == row[:2]), row)] if row[1] in _WHILE else [row]


def _recovery_read(supported, plan, recovery, scorer):
    """The leech and recovery rows the survival used."""
    if scorer.leech is None or not supported.survival or "recovery" not in supported.survival:
        return []
    got = supported.survival["recovery"]
    leeched = [r for r in recovery if got["leech"].get("life" if "_life_" in r[1] else "mana", {}).get("rate")]
    flask = "flasks" in supported.survival
    return leeched + [r for r in plan.character if r[1] in got["stats_read"] or flask and r[1].startswith("flask_")]


def _timed(scorer, b, enemy, plan, tags, read, skipped):
    """(build, hits per use, recovery percent): the cooldown recovery and the hits of one use, once the use time is known."""
    from ..combat import skill_timing_mods as tm
    probe = {}
    first = scorer._score(b, enemy, probe)
    if first.status != "scored":
        raise ValueError("; ".join(first.reasons))
    base_pct = pct = b.recovery_pct
    bound = probe["bound"]
    if (plan.recovery_inc or plan.recovery_more) and bound.cooldown_us > 0:
        mods = tm.read(scorer.raw_stats(b), tags, "Attack" in tags, probe["flags"])
        speed = Fraction(max(100 + mods["recovery_increase"] + plan.recovery_inc, 0))
        for more in plan.recovery_more:
            speed = speed * (100 + more) / 100
        pct = int(speed)  # a whole percent (**model choice**: rounded down)
        if pct < 1:
            raise ValueError("cooldown recovery must stay above 0 percent")
        b = replace(b, recovery_pct=pct)
    elif plan.recovery_inc or plan.recovery_more:
        for r in [r for r in read if se.VOCAB.get(r[1], ("",))[0] == "cooldown"]:
            read.remove(r)
            skipped.append((*r, "the skill has no cooldown"))
    hits, used = se.hit_count(plan, tags, Fraction(bound.duration_us, 10 ** 6))
    read += used
    if plan.seals:
        cooldown = Fraction(bound.cooldown_us * base_pct, pct * 10 ** 6) if bound.cooldown_us else Fraction(0)
        base_us = scorer.replay.use_time_us(b.skill, b.skill_level, "cast")[0]  # seals need a Spell
        more, share, slower = se.repeats(plan, Fraction(bound.duration_us, 10 ** 6), Fraction(base_us, 10 ** 6), cooldown, scorer.support_effects["rules"]["repeat_time_pct"])
        hits = (hits + more * share) * slower
        read += plan.seals[0]
    if hits != 1:
        b = replace(b, support_effects=replace(b.support_effects, hits=hits))
    return b, hits, pct

