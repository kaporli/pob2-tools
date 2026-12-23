"""Score a build with what its supports do beyond the hit support catalog (#379, opt-in; docs/specs/support-effects.md).

`score_supported` plans the supports (`combat.support_effects`), scores the hit with their rows, gem levels, cooldown and hits per use, and
runs the models with the support stats added: damaging ailments and damage over time (`score_dot`), elemental ailments, stun, leech and
recovery (through the survival), and delivery when the scenario declares targets. Each stat has one reader. A buff that an event of the
skill gives is weighted by its share of time, from the events the models report; several buffs are scored together in each of their joint
states. `ClientScorer.score` and its digests are unchanged. The scorer needs the snapshots in NEEDS.

The numbers combine as (**model choice**): dps = hit dps x damage taken multiplier (shock, electrocute) x (1 - share of time the player is
stunned) + ailment and damage over time dps. `kill_dps` divides it by the share of life a Culling Strike leaves to deal.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..catalog import dot_rules as dot_catalog
from ..catalog import open_skills
from ..catalog.support_effects import SPECTRAL_DAMAGE
from ..combat import dot_rules as dot_module, elemental as elemental_module, gem_levels, stun as stun_module
from ..combat import action_timing, blasts, skill_timing_mods as timing_mods, support_effects as se, support_pace
from ..domain.identity import content_hash
from . import blast_score, gem_score
from .client_score import Build, EnemyProfile, Score, _sig

NEEDS = ("gems", "ailments", "dot_rules", "elemental", "stun", "actions", "leech")  # what the stats of supports reach
SPECTRAL, OWN_PROJECTILE = "with spectral projectiles", "with non spectral projectiles"
BUFFS = 6  # most buffs scored in every joint state


@dataclass(frozen=True)
class Scenario:
    """What the build does not give. enemy_level: the monster level of the Ailment, Poise and Withered thresholds. rarity: normal, magic,
    rare or unique. ailments (a `combat.dot_rules.Scenario`), elemental, stun, delivery: the scenarios of those models (None: the enemy level and rarity above; delivery
    does not run without one). seconds: ((state, seconds), ...) spent "channelling" or "stationary". persistent: ((support id, level),
    ...) on persistent skills that are active, besides those of `Build.reservations`. uptime: a `combat.uptime.Scenario` that weights
    the conditions of the hit rows (None: the conditions the build declares hold, the others do not). overlap: the share of the Aftershocks
    and Echoes that hit the target (also those of an Ancestrally Boosted Strike); None takes all of them and reports what the score is without them
    (`SupportScore.assumptions`). move_speed: metres per second the player moves between two uses of a skill that needs it."""

    enemy_level: int
    rarity: str = "normal"
    ailments: object = None
    elemental: object = None
    stun: object = None
    delivery: object = None
    seconds: tuple = ()
    persistent: tuple = ()
    uptime: object = None
    overlap: object = None
    move_speed: object = None

    def __post_init__(self):
        if self.move_speed is not None and not self.move_speed > 0:
            raise ValueError("move_speed must be positive")
        if self.overlap is not None and not 0 <= self.overlap <= 1:
            raise ValueError("overlap is a share from 0 to 1")
        if self.rarity not in ("normal", "magic", "rare", "unique"):
            raise ValueError("rarity is normal, magic, rare or unique")


@dataclass(frozen=True)
class SupportScore:
    """without: the `Score` with only the supports of the hit catalog and the build's own cooldown stats; it holds no ailment, buff or stun, so
    compare `dps` with the `dps` of the same build scored without the support. supported: the `Score` with every support read (no buffs).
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
    hits_per_use: Fraction = Fraction(1)  # a hit with less damage counts by its share; the Echoes of an Ancestral Boost are in `buffs`
    pace: Fraction = Fraction(1)  # uses per second against the pace without the pauses a support makes the player take
    buffs: tuple = ()
    ailments: dict = field(default_factory=dict)
    elemental: dict = field(default_factory=dict)
    stun: dict = field(default_factory=dict)
    consumed: tuple = ()
    skipped: tuple = ()
    assumptions: tuple = ()  # ((what is taken to hold in the build's favour or is simplified, dps when it does not hold or None), ...)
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
        return {"schema": "evaluation.support_score/2", "without_digest": self.without.digest if self.without else None,
                "supported_digest": self.supported.digest if self.supported else None, **out}


def _f(x):
    """A model number as an exact Fraction of 12 significant digits."""
    return x if isinstance(x, Fraction) else Fraction(str(_sig(float(x))))


def _share(p, n):
    """Share of time a state holds that each of `n` independent hits in its duration refreshes with chance `p`."""
    p = min(max(p, Fraction(0)), Fraction(1))
    return _f(1 - float(1 - p) ** float(n)) if p and n > 0 else Fraction(0)


@dataclass(frozen=True)
class _Dot:
    """`score_dot` of the build, weighted over the ailments a stat needs on the target. over: ailment, damage over time and Decay dps."""

    ailments: dict
    over: Fraction
    held: Fraction  # the part of `over` that is damage over time of the skill, taken to hold all the time
    consumed: tuple
    skipped: tuple


_STATE = {"enemy Frozen": "freeze", "enemy Poisoned": "poison", "enemy Bleeding": "bleed"}  # conditions of ailment stats the score derives


def _models(scorer, b, enemy, scn, plan):
    """{"elemental" | "stun": score, "dot": `_Dot`} of a prepared build. Raises ValueError with a refusal."""
    out = {}
    for name, module, run, own, rows in (("elemental", elemental_module, scorer.score_elemental, scn.elemental, plan.raw),
                                         ("stun", stun_module, scorer.score_stun, scn.stun, plan.stats)):
        base = own or module.Scenario(enemy_level=scn.enemy_level, rarity=scn.rarity)
        got = run(b, enemy, replace(base, stats=tuple(base.stats) + tuple(rows)))
        if got.status != "scored":
            raise ValueError(f"{name}: " + "; ".join(got.reasons))
        out[name] = got
    out["dot"] = _dot(scorer, b, enemy, scn, plan, out)
    return out


def _dot(scorer, b, enemy, scn, plan, out):
    base = scn.ailments or dot_module.Scenario(enemy_level=scn.enemy_level)
    if any(k[0] != b.skill for k in base.dot_skills):
        raise ValueError("ailments: dot_skills of another skill would take the supports of this one")
    listed = {eid for eid, _ in b.supports}  # `score_dot` reads the supports of the build itself
    base = replace(base, stats=tuple(base.stats) + tuple(r for r in plan.raw if r[0][8:] not in listed))

    def run(more=frozenset()):
        got = scorer.score_dot(b, enemy, replace(base, conditions=frozenset(base.conditions) | more))
        if got.status != "scored":
            raise ValueError("ailments: " + "; ".join(got.reasons))
        return got
    first = run()
    whens = {dot_catalog.VOCAB[s].when for _, s, _ in plan.raw if s in dot_catalog.VOCAB} & set(_STATE)
    states = [(Fraction(1), frozenset())]
    for when in sorted(whens - set(base.conditions) - set(b.conditions)):
        share = _held({**out, "dot": first}, _STATE[when])
        states = [(w * p, held | extra) for w, held in states for p, extra in ((1 - share, set()), (share, {when})) if p]
    scored = [(w, run(held) if held else first) for w, held in states]
    ailments = {n: {**a, "dps": sum(w * s.ailments[n]["dps"] for w, s in scored)} for n, a in first.ailments.items()}
    return _Dot(ailments, _f(sum(w * (s.dps - s.hit_dps) for w, s in scored)), _f(sum(w * s.dot_dps for w, s in scored)),
                tuple(r for _, s in scored for r in s.consumed), tuple(r for _, s in scored for r in s.skipped))


def _held(out, state):
    """Share of time `state` is on the target, from the models that ran."""
    if state == "freeze":
        return _f(out["elemental"].ailments["freeze"].get("downtime", 0))
    if state == "pinned":
        return _f(out["stun"].dealt.get("pin", {}).get("downtime", 0))
    got = out["dot"].ailments[state]
    p = got.get("chance_per_hit", 0)
    return _share(p, got["concurrent"] / p) if p and got.get("concurrent") else Fraction(0)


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
        return Fraction(1), "one use for each interval"  # `support_pace.boost` gives the share, once the gain is known
    if buff.event == "crit":
        return _share(_f(probe["crit_pct"]) / 100, landing * seconds), "critical hits per second"
    if buff.event in ("bleeding", "pinned"):
        return _held(out, {"bleeding": "bleed"}.get(buff.event, buff.event)), "share of time the state is on the target"
    if buff.event == "poison_stacks":
        cap = buff.duration_s  # the most percent the stat allows
        return min(_f(out["dot"].ailments["poison"].get("active", 0)) * buff.value / cap, Fraction(1)), "poisons on the target"
    if buff.event == "mana_spent":
        cost, mana = probe["bound"].amount, probe["totals"]["Mana"]
        if not cost or not mana:
            return Fraction(0), "the skill costs no mana"
        return min(seconds * cost * rate / (Fraction(mana) * buff.value / 100), Fraction(1)), "mana spent per second"
    if buff.event in ("ignite", "shock", "shock_or_electrocute"):
        if buff.event == "ignite":
            return _share(out["dot"].ailments["ignite"].get("chance_per_hit", Fraction(0)), landing * seconds), "Ignites per second"
        el = out["elemental"]
        shock = _share(el.ailments["shock"].get("applied_per_hit", Fraction(0)), landing * seconds) if el.ailments["shock"].get("applies") else Fraction(0)
        if buff.event == "shock":
            return shock, "Shocks per second"
        cycle = el.ailments["electrocute"].get("cycle_s") if el.ailments["electrocute"].get("applies") else None
        elec = min(seconds / _f(cycle), Fraction(1)) if cycle else Fraction(0)
        return 1 - (1 - shock) * (1 - elec), "Shocks and Electrocutions per second"
    if buff.event == "freeze":
        fr = out["elemental"].ailments["freeze"]
        if not fr.get("applies"):
            return Fraction(0), "no Freeze"
        longer = next((v for _, s, v in buff.stats if s == "support_ice_bite_vs_unique_buff_duration_+%_final"), 0) if scn.rarity == "unique" else 0
        return min(seconds * (100 + longer) / 100 / _f(fr["cycle_s"]), Fraction(1)), "one Freeze per freeze cycle"
    if buff.event == "heavy_stun":
        heavy = out["stun"].dealt["heavy_stun"]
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
    if first == "ancestral":
        double = 2 if any(s == se.DOUBLE and v for _, s, v in buff.stats) else 1
        if buff.effect[1] == "damage":
            return replace(b, support_effects=b.support_effects.plus([se._hit_row(src, stat, "Damage", "MORE", rules["ancestral_boost_more"] * double)]))
        if "Strike" not in scorer.replay.skill_tags(b.skill):
            raise ValueError("the Ancestral Boost of a skill that is no Strike is not modelled")
        # each Echo is the same use of the Strike with less damage: it counts as a hit of its share of damage
        echoes = Fraction(rules["ancestral_strike_echoes"] * double * (100 - rules["clone_echo_less"]), 100)
        return replace(b, support_effects=replace(b.support_effects, hits=b.support_effects.hits * (
            1 + echoes * Fraction(str(1 if scn.overlap is None else scn.overlap)))))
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


def _scored(scorer, b, enemy, scn, plan, rules):
    """(hit dps, dps beside the hits, uses in each state) of a build; a support whose value changes from use to use is weighted over its uses."""
    if plan.states:
        return _states(scorer, b, enemy, scn, plan, rules)
    got = scorer._score(b, enemy)
    if got.status != "scored":
        raise ValueError("; ".join(got.reasons))
    return got.dps, _models(scorer, b, enemy, scn, plan)["dot"].over, None


def _buffs(scorer, b, enemy, scn, plan, rules, probe, out, plain, read, skipped):
    """(hit dps, dps beside the hits, report, how much slower the uses are) of the buffs in `plan`. plain: `_scored` without them. A buff is there for its share of time,
    independently of the others (**model choice**), and each joint state is scored whole, so gains of two buffs add up as rows of one hit do."""
    report, held, slower = [], [], Fraction(1)
    if sum(buff.effect[0] == "ancestral" for buff in plan.buffs) > 1:
        raise ValueError("a skill has one Ancestral Boost at a time: two sources of it are not modelled")
    for buff in plan.buffs:
        try:
            share, basis = _event(scorer, b, buff, probe, out, scn)
            share = min(max(share, Fraction(0)), Fraction(1))
            on = _buffed(scorer, b, buff, rules, scn) if share else None
            if on is None:
                skipped += [(*r, "the event never happens" if not share else "the build declares the state") for r in buff.stats]
                report.append({"support": buff.source, "stat": buff.stat, "event": buff.event, "uptime": share, "basis": basis, "hit_factor": Fraction(1)})
                continue
            hit, over = _scored(scorer, on, enemy, scn, plan, rules)[:2]
        except ValueError as exc:
            raise ValueError(f"{buff.source}: {exc}") from None
        if buff.event == "one_use_each":
            if plan.spectral:
                raise ValueError(f"{buff.source}: a boost of one use each interval together with Spectral Projectiles is not modelled")
            if any(x.event == "one_use_each" for _, x in held):
                raise ValueError(f"{buff.source}: two boosts of one use each interval are not modelled")
            share, slower = support_pace.boost(1 / Fraction(probe["rate"]), Fraction(buff.value, 1000), (hit + over) / (plain[0] + plain[1]))
        if (hit, over) != plain[:2]:
            read += buff.stats
        else:
            skipped += [(*r, "the buff changes nothing of this skill") for r in buff.stats]
        report.append({"support": buff.source, "stat": buff.stat, "event": buff.event, "uptime": share, "basis": basis, "hit_factor": hit / plain[0]})
        held.append((share, buff))
    if len(held) > BUFFS:
        raise ValueError(f"more than {BUFFS} buffs of supports at once: not modelled")
    states = [(Fraction(1), b)]
    for share, buff in held:
        states = [(w * p, (_buffed(scorer, on, buff, rules, scn) or on) if up else on) for w, on in states for p, up in ((1 - share, False), (share, True)) if p]
    if len(states) == 1 and states[0][1] is b:
        return plain[0], plain[1], report, slower
    got = [(w, _scored(scorer, on, enemy, scn, plan, rules)) for w, on in states]
    return _f(slower * sum(w * g[0] for w, g in got)), _f(slower * sum(w * g[1] for w, g in got)), report, slower


def _socketing(scorer, build, scenario):
    """The reasons the client gives against the supports of the build (`combat.gem_levels.socketing`, one call for all its skills)."""
    held = {}  # one entry per skill: a buff or a reservation may name a skill again
    for effect, supports in [(build.skill, build.supports), *((x.effect, x.supports) for x in (*build.buffs, *build.reservations))]:
        held.setdefault(effect, supports)
    skills = list(held.items()) + [("a persistent skill", (s,)) for s in scenario.persistent]
    raw = list(scorer.raw_stats(build)) + gem_score.socket_stats(scorer, build)
    return gem_levels.socketing(scorer.gems, skills, raw, build.level)


def _losses(snap, plan, conditions):
    """[(source, stat, value, conditions)] of what the supports take away only while a condition holds that the build does not declare."""
    out = []
    for src, stat, value in plan.raw:
        rows = snap["rows"].get(src[8:], {})
        entry = se.VOCAB.get(stat, ("",))
        need = rows[stat]["requires"] if stat in rows else entry[1][3] if entry[0] == "row" else ()
        if value < 0 and need and not set(need) <= set(conditions):
            out.append((src, stat, value, tuple(need)))
    return out


def score_supported(scorer, build: Build, enemy: EnemyProfile, scenario: Scenario, *, assume: bool = True) -> SupportScore:
    """See the module text. A build the plan or a model refuses gives a refused score that names why. assume: also score what the result takes
    to hold in the build's favour (`SupportScore.assumptions`)."""
    snap = scorer.support_effects
    if snap is None:
        raise ValueError("score_supported needs the support effects snapshot (hashes={'support_effects': ...})")
    if not isinstance(scenario, Scenario):
        raise TypeError("scenario must be an evaluation.support_score.Scenario")
    rule = scorer.rule + "+supports"
    without = None

    def refused(*reasons):
        return SupportScore("refused", without, reasons=tuple(reasons), rule=rule)
    lacks = [n for n in NEEDS if getattr(scorer, n, None) is None]
    if lacks:
        return refused("supports: the scorer lacks the snapshots their stats need: " + ", ".join(lacks))
    if build.hands or build.charges is not None or build.support_effects is not None or build.action_timing is not None or build.stored_add:
        return refused("supports: dual wield, a charge method or a prepared build is not modelled")
    if build.enemy_level is None:
        build = replace(build, enemy_level=scenario.enemy_level)
    tags = scorer.replay.skill_tags(build.skill)
    persistent = tuple(scenario.persistent) + tuple(s for r in build.reservations for s in r.supports if s[0] in snap["supports"])
    try:
        problems = _socketing(scorer, build, scenario)
        if problems:
            raise ValueError("; ".join(problems))
        dm = None if build.distance is None else int(Fraction(build.distance) * 10)
        plan = se.plan(snap, tags, tuple(build.supports), scorer.replay._supports, dm, dict(scenario.seconds), persistent,
                       build.level_final, _weapon(scorer, build))
        if plan.move and scenario.move_speed is None:
            raise ValueError(f"{plan.move[0][0][8:]}: needs the speed the player moves at between uses (Scenario.move_speed)")
        if plan.spectral and build.conditions & {OWN_PROJECTILE, SPECTRAL}:  # the caller asks for the hit of one projectile
            plan.skipped += [(*r, "the build declares which projectile hits") for r in plan.spectral[0] if r[1] not in SPECTRAL_DAMAGE]
            plan.spectral = ()
    except ValueError as exc:
        return refused("supports: " + str(exc))
    lengths = _object_rows(scorer, build, plan, tags)
    own_shot = OWN_PROJECTILE not in build.conditions and SPECTRAL not in build.conditions and (bool(plan.spectral) or any(
        OWN_PROJECTILE in need for *_, need in _losses(snap, plan, build.conditions)))
    if own_shot:  # a projectile is one or the other: the hit scored is the skill's own
        build = replace(build, conditions=frozenset(build.conditions) | {OWN_PROJECTILE})
    base = replace(build, supports=plan.catalog, support_effects=se.HitEffects())  # scored by the same rules as with the supports
    probe = {}
    without = scorer._score(base, enemy, probe)
    if without.status == "scored":  # the build's own cooldown recovery is there with and without the supports
        try:
            timed = _cooldown(scorer, base, tags, probe["bound"])[0]
        except ValueError as exc:
            return refused("supports: " + str(exc))
        without = without if timed == base else scorer._score(timed, enemy)
    if without.status != "scored":
        return refused("score without the supports refused", *without.reasons)
    recovery = tuple(r for r in plan.stats if se.VOCAB[r[1]][:2] == ("model", ("leech",)))
    b = replace(base, support_effects=plan.hit, skill_level=build.skill_level + plan.level, extra_stats=build.extra_stats + recovery + tuple(plan.character))
    if scenario.rarity != "normal" and b.rarity == "Normal":
        b = replace(b, rarity=scenario.rarity.capitalize())
    skipped, read = [r for r in plan.skipped if tuple(r[:3]) not in lengths], [*plan.used, *lengths]
    try:
        b, hits, pct, pace = _timed(scorer, b, enemy, plan, tags, read, skipped, 1 if scenario.overlap is None else scenario.overlap, scenario.move_speed)
        if (plan.move or plan.spectral) and plan.states:
            raise ValueError("a support that changes the pace together with one whose value changes from use to use is not modelled")
        probe = {}
        supported = scorer._score(b, enemy, probe)
        if supported.status != "scored":
            return refused(*supported.reasons)
        out = _models(scorer, b, enemy, scenario, plan)
        plain = supported.dps, out["dot"].over, None
        if plan.states:
            if len(plan.states) > 1:
                raise ValueError("two supports whose value changes from use to use are not modelled")
            (rule_, src, stat, _, rows, _), = plan.states
            plain = _scored(scorer, b, enemy, scenario, plan, snap["rules"])
            moved = plain[:2] != (supported.dps, out["dot"].over)
            (read if moved else skipped).extend(rows if moved else [(*r, "changes nothing of this skill") for r in rows])
        hit_dps, ail, report, slower = _buffs(scorer, b, enemy, scenario, plan, snap["rules"], probe, out, plain, read, skipped)
        if plan.states:
            report.append({"support": src, "stat": stat, "event": rule_, "uptime": None, "basis": plain[2], "hit_factor": plain[0] / supported.dps})
        survival = supported.survival
        if slower != 1:  # the player waits for a boost: fewer uses to pay and to recover from
            survival = scorer._score(replace(b, support_effects=replace(b.support_effects, pace=pace * slower)), enemy).survival
        if scenario.uptime is not None:
            hit_dps *= _f(scorer.score_uptime(b, enemy, scenario.uptime).weighted_dps) / supported.dps
    except ValueError as exc:
        return refused("supports: " + str(exc))
    el, st = out["elemental"], out["stun"]
    taken, stunned = _f(el.effects["damage_taken_multiplier"]), st.player_stunned
    culled = _f(st.dealt["culling_share"])  # the share `combat.crowd_control` reads, of every source: nothing here reads a Culling Strike
    if scenario.uptime is None:
        hit_dps *= _control(st, culled, stunned)
    hit_dps *= _f(el.effects["consume_damage_multiplier"])
    dps = hit_dps * taken * (1 - stunned) + ail
    kill = dps / (1 - culled)
    delivered, reached = {}, {r[:2] for r in lengths}
    if scenario.delivery is not None:
        dl = scorer.score_delivery(b, enemy, supports=tuple(build.supports), scenario=replace(scenario.delivery, stats=tuple(scenario.delivery.stats) + tuple(
            r for r in plan.stats if se.VOCAB[r[1]][:2] == ("model", ("delivery",))))) if scorer.delivery is not None else None
        if dl is not None and dl.status == "scored":
            delivered = {"primary_dps": dps * dl.hits["primary"], "total_dps": dps * dl.hits["total"], "hits": dl.hits, "expected": dl.expected}
            read += list(dl.consumed)
            reached |= {r[:2] for r in dl.consumed}
        elif dl is not None:
            delivered = {"refused": list(dl.reasons)}
    for m in (out["dot"], el, st):
        read += [r for r in m.consumed if r[0].startswith("support:")]
        skipped += [r for r in m.skipped if r[0].startswith("support:")]
    read += _recovery_read(supported, plan, recovery, scorer)
    consumed = tuple(dict.fromkeys(o for r in read for o in _own(plan, r)))
    cov, _ = scorer._count_consumed(_spectral_read(supported, plan, read), [(s, x, v) for s, x, v in consumed], timing_mods.ROW_NAMES)
    output = (1 - _f(st.enemy_downtime)) * _f(el.effects["enemy_output_factor"])
    why = () if cov >= scorer.threshold else (f"coverage {float(cov):.4f} below threshold {float(scorer.threshold):.4f}",)
    why += tuple(f"{src}: the drawback {stat} is not scored" for src, stat, _ in plan.shape if (src, stat) not in reached)
    result = SupportScore("scored", without, supported, dps, kill, hit_dps, ail, taken, stunned, output, delivered,
                          _survival(survival, st, output, enemy),
                          b.skill_level, pct, hits, pace * slower, tuple(report), out["dot"].ailments, el.ailments, st.dealt, consumed, tuple(dict.fromkeys(tuple(r) for r in skipped)),
                          _assumptions(scorer, build, enemy, scenario, plan, tags, dps, out["dot"].held, own_shot) if assume else (), cov, not why, why, rule)
    return replace(result, digest=content_hash(result.as_dict()))


def _spectral_read(score, plan, read):
    """The score with the damage row of the Spectral Projectiles applied when the pace read it. The hit leaves that row out, for the condition it
    needs: its source and its condition find it, because the loss of the skill's own projectile can have the same value."""
    row = next((r for r in plan.spectral[0] if r[1] == SPECTRAL_DAMAGE[0]), None) if plan.spectral else None
    if row not in read:
        return score
    left = tuple(u for u in score.unapplied if not (u[0] == row[0] and u[1] == "Damage" and u[3] == row[2] and SPECTRAL in str(u[4:])))
    if len(left) == len(score.unapplied):  # the coverage holds equal rows once: the applied loss of the own projectile stands for both
        return score
    return replace(score, unapplied=left, applied=(*score.applied, (row[0], row[1], "", row[2])))


def _smaller(plan):
    """[(what, percent of the damage of a full hit)] of the hits of a use that have another size than the skill's own hit."""
    out = []
    if plan.spectral and plan.spectral[1] != plan.spectral[2]:
        out.append(("a Spectral Projectile", Fraction(100 * (100 + plan.spectral[1]), 100 + plan.spectral[2])))
    if plan.seals and plan.seals[4]:
        out.append(("a repeat of a sealed use", Fraction(100 + plan.seals[4])))
    return out


def _control(st, culled, stunned):
    """The hit dps with a Pinned enemy that does not evade and the rows that name a Heavy Stunned, Dazed or Pinned enemy, against the hit dps
    without them, from the stun score (which has the culled life and the player's stuns in its dps as well)."""
    if not st.hit_dps or stunned >= 1:
        return Fraction(1)
    got = _f(st.dps) * (1 - culled) / (1 - stunned) / st.hit_dps
    return Fraction(str(round(float(got), 9)))  # the parts are rounded numbers: no more digits than they share


def _assumptions(scorer, build, enemy, scenario, plan, tags, dps, held, own_shot):
    """What the score takes to hold in the build's favour and the caller did not declare, with the dps when it does not."""
    out = []
    if plan.spectral:  # `score_supported` declared the skill's own projectile, which would leave the spectral ones out here
        build = replace(build, conditions=build.conditions - {OWN_PROJECTILE})
    if scenario.overlap is None and (se.hit_count(plan, tags, 1)[0] != 1 or any(x.effect[:2] == ("ancestral", "strike") for x in plan.buffs)):
        out.append(("every Aftershock and Echo hits the target (Scenario.overlap)",
                    score_supported(scorer, build, enemy, replace(scenario, overlap=0), assume=False).dps))
    if plan.spectral:
        out.append(("every Spectral Projectile hits the target", score_supported(
            scorer, replace(build, conditions=build.conditions | {OWN_PROJECTILE}), enemy, scenario, assume=False).dps))
    elif own_shot:
        out.append(("the projectile that hits is the skill's own, not a spectral one", score_supported(
            scorer, replace(build, conditions=build.conditions - {OWN_PROJECTILE} | {SPECTRAL}), enemy, scenario, assume=False).dps))
    for src, stat, value, need in _losses(scorer.support_effects, plan, build.conditions):
        if (own_shot or plan.spectral) and SPECTRAL in need or OWN_PROJECTILE in need:
            continue  # said above, or the build declares a spectral projectile
        counted = any(n.startswith("per ") for n in need)  # a number, not a condition a build can declare
        out.append((f"{src}: {stat} {value} is off: not declared: {', '.join(need)}", None if counted else score_supported(
            scorer, replace(build, conditions=frozenset(build.conditions) | set(need)), enemy, scenario, assume=False).dps))
    for what, pct in _smaller(plan):  # those models take one size of hit
        out.append((f"{what} counts as {float(pct):.4g}% of a full hit for ailments, stun and recovery on hit, not as a hit of its own size", None))
    if any(x.effect[:2] == ("ancestral", "strike") for x in plan.buffs):
        pct = 100 - scorer.support_effects["rules"]["clone_echo_less"]
        out.append((f"an Echo of an Ancestral Boost counts as {pct}% of a full hit for ailments and stun, not as a hit of its own size, and recovery leaves it out", None))
    if "Channel" in tags and any(x.event == "one_use_each" for x in plan.buffs):
        out.append(("one hit of the channelled skill counts as one use for the boost", None))
    if scorer.mana and any(s[0] != "since_crit" for s in plan.states):
        out.append(("the mana cost is that of uses without the pauses the best pace takes", None))
    if plan.seals:
        out.append(("the target stands in the skill for every repeat of a sealed use", None))
        out.append(("the progress to the next Seal is never lost", None))
    if held:
        out.append(("the skill's damage over time is on the target all the time", dps - held))
    if any(se.VOCAB[r[1]][0] == "side" and se.VOCAB[r[1]][1][1] == "threshold_more" for r in plan.stats):
        out.append(("the skill is in use whenever an enemy hits (stun threshold while using or channelling)", None))
    return tuple(out)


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


def _states(scorer, b, enemy, scn, plan, rules):
    """(hit dps, damage over time dps, share or number of uses in each state) of a value that changes from use to use."""
    (rule, src, stat, value, _, parts), = plan.states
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
        over.append(_models(scorer, on, enemy, scn, plan)["dot"].over)
        probes.append(probe)
    rates = [Fraction(p["rate"]) for p in probes]
    if rule == "since_crit":
        crit = []
        for p, rate in zip(probes, rates):
            _, _, crit_pct, hit_pct, landed = p["ailment_hit"]
            crit.append(_share(_f(crit_pct) / 100 * Fraction(hit_pct, 100), landed / rate))
        shares = se.since_crit(1 / rates[0], crit, seconds)
        return _f(sum(w * d for w, d in zip(shares, dps))), _f(sum(w * d for w, d in zip(shares, over))), tuple(_f(w) for w in shares)
    worth = [(d + o) / r for d, o, r in zip(dps, over, rates)]
    uses, total, _ = se.best_pace([1 / r for r in rates], rules["recently_s"], limit, Fraction(disabled_ms, 1000), worth)
    hit = sum(n * d / r for n, d, r in zip(uses, dps, rates)) / total
    return _f(hit), _f(sum(n / r * d for n, d, r in zip(uses, over, rates)) / total), tuple(uses)


def _own(plan, row):
    """The support's own stat rows of a row a model read (a persistent support's stat reaches the models under their id)."""
    return plan.renamed.get(row, [row])


def _recovery_read(supported, plan, recovery, scorer):
    """The leech and recovery rows the survival used."""
    if scorer.leech is None or not supported.survival or "recovery" not in supported.survival:
        return []
    got = supported.survival["recovery"]
    leeched = [r for r in recovery if got["leech"].get("life" if "_life_" in r[1] else "mana", {}).get("rate")]
    flask = "flasks" in supported.survival
    return leeched + [r for r in plan.character if r[1] in got["stats_read"] or flask and r[1].startswith("flask_")]


def _object_rows(scorer, build, plan, tags):
    """The duration rows of the supports that decide how long the object of a skill of `open_skills.PULSES` lasts (#391, opt-in): the hit request
    gets them. None for any other skill, whose duration no score reads."""
    if scorer.open_skills is not None and build.skill in open_skills.FUSES:  # what sets the delay and the limit of a blast (#333)
        found = blasts.of(scorer.open_skills, build.skill, build.skill_level, [tuple(r) for r in plan.raw], tags, build.charges)
        rows = list(found.read) if found is not None and found.most is not None else []
        plan.hit = replace(plan.hit, duration=tuple(rows))
        return rows
    if scorer.open_skills is None or build.skill not in open_skills.PULSES:
        return []
    rows = scorer.open_skills.lasts(build.skill, build.skill_level, [tuple(r) for r in plan.raw], tags)[1]
    plan.hit = replace(plan.hit, duration=tuple(rows))
    return list(rows)


def _cooldown(scorer, b, tags, bound, rows=()):
    """(build, recovery percent, rows read): the build with its own cooldown recovery, added time and added uses, and the recovery `rows` of its
    supports, by the rules of `score_timing` (`combat.action_timing`). A skill without a cooldown is left as it is."""
    raw = list(scorer.raw_stats(b)) + scorer._action_rows(b, supports=()) + list(rows)
    if b.recovery_pct != 100:
        raw.append((gem_score.SOURCE, "base_cooldown_speed_+%", b.recovery_pct - 100))  # the quality of the gem (`score_gems`)
    got = action_timing.read(raw, tags, "Attack" in tags, action_timing.Scenario())
    if bound.cooldown_us <= 0 and got["add_ms"] <= 0:
        return b, 100, []
    pct = got["recovery_percent"]
    if pct < 1:
        raise ValueError("cooldown recovery must stay above 0 percent")
    rules = action_timing.Rules(got["add_ms"], got["unique_ms"], got["added"], got["multiply"])
    timed = replace(b, recovery_pct=pct, action_timing=None if rules == action_timing.Rules() else rules)
    return timed, pct, [r for r in got["scored"] if r[0] != gem_score.SOURCE]


def _weapon(scorer, build):
    """The item class in the main hand, or None."""
    held = {i.get("base_id") for i in build.items if i.get("slot") == "Weapon 1"}
    return next((w["class_id"] for w in scorer.weapons if w["base_id"] in held), None)


def _timed(scorer, b, enemy, plan, tags, read, skipped, overlap, move_speed):
    """(build, hits per use, recovery percent, uses per second against the pace without a pause): the cooldown, the hits of one use and the
    pace, once the use time is known. The hits do not count the pace."""
    probe = {}
    first = scorer._score(b, enemy, probe)
    if first.status != "scored":
        raise ValueError("; ".join(first.reasons))
    rows = [r for r in plan.used if se.VOCAB.get(r[1], ("",))[0] == "cooldown"]
    timed, pct, used = _cooldown(scorer, b, tags, probe["bound"], rows)
    read += [r for r in used if r not in read]
    if probe["bound"].cooldown_us <= 0 and not used:
        for r in rows:
            read.remove(r)
            skipped.append((*r, "the skill has no cooldown"))
    if timed != b:
        b, probe = timed, {}
        first = scorer._score(b, enemy, probe)
        if first.status != "scored":
            raise ValueError("; ".join(first.reasons))
    bound = probe["bound"]
    blast = blast_score.blast_of(scorer, b)
    if bound.wait_us and (plan.hits or plan.seals) and blast is None:
        raise ValueError("a support that repeats the use places more objects than last at once: their hits are not modelled")
    hits, used = se.hit_count(plan, tags, Fraction(bound.duration_us, 10 ** 6), overlap)
    read += used
    period, pace = 1 / Fraction(probe["rate"]), Fraction(1)
    if plan.seals:
        cooldown = Fraction(bound.cooldown_us, 10 ** 6)
        base_us = scorer.replay.use_time_us(b.skill, b.skill_level, "cast")[0]  # seals need a Spell
        more, share, pace = se.repeats(plan, Fraction(bound.duration_us, 10 ** 6), Fraction(base_us, 10 ** 6), cooldown, scorer.support_effects["rules"]["repeat_time_pct"])
        hits += more * share
        read += plan.seals[0]
    if plan.move:  # **model choice**: the player does not use the skill while he moves the distance
        moving = max(Fraction(bound.duration_us, 10 ** 6) + plan.move[1] / Fraction(str(move_speed)), period)
        pace, period = pace * period / moving, moving
        read.append(plan.move[0])
    if plan.spectral:
        rows, spectral, own, duration, delay, most = plan.spectral
        more, slower = support_pace.spectral(period, duration, delay, most, Fraction(100 + spectral, 100 + own))
        hits, pace = hits * more, pace * slower
        (read if more != 1 else skipped).extend(rows if more != 1 else [(*r, "the player does not pause for them") for r in rows])
    if hits != 1 and blast is not None and blast.part == 1:  # each repeat is one more blast that takes a place
        repeats = [r for r in (*used, *(plan.seals[0] if plan.seals else ()), *(plan.spectral[0] if plan.spectral else ())) if r in read]
        read[:] = [r for r in read if r not in repeats]
        skipped.extend((*r, blast_score.REPEATS) for r in repeats)
        hits = Fraction(1)
    if hits != 1 or pace != 1:
        b = replace(b, support_effects=replace(b.support_effects, hits=hits, pace=pace))
    return b, hits, pct, pace

