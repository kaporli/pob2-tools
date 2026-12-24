"""Survival of a build under damage over time (#392, opt-in): `ClientScorer.score_dot_taken(build, enemy, scenario)`.

`scenario` is a `combat.dot_taken.Scenario`: the damage over time others put on the character. What the build does to itself is read from
its nodes, items, jewels and buff skills. The community score, `score()` and every pinned digest stay as they were; the result is reported
beside it with the rule id `<rule>+dot-taken`. The resistances, maximum resistances, physical reduction, damage taken, pools and recovery
are those of the community score (`combat.defences`, `combat.defence_taken`, `combat.leech`); the timeline with the enemy's hits is
`combat.leech.survives`. Model choices: docs/specs/damage-over-time-taken.md.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from ..combat import dot_taken as model, granted_buffs, incoming, leech, window as window_module
from ..domain.identity import content_hash

SCHEMA = "evaluation.dot_taken_score/1"
SUFFIX = "+dot-taken"
NOT_MODELLED = (
    "Runic Ward: the client lets it absorb damage over time that would take the last point of Life; the survival has no Ward pool.",
    "Corrupted Blood, damage reserved or delayed by a unique, damage that heals, and damage taken that alternates every few seconds: not read.",
    "Hits meet the real Life and Energy Shield: a share of them that goes around Energy Shield is not modelled, and they take Mana before "
    "Life only with Mind Over Matter.",
    "Recoup, Guard and recovery with a condition are not part of the recovery rates used.",
    "Mana, Life and Energy Shield spent on skills are not taken from the pools.",
)
# The names the stat lexicon gives a stat that is read here: an unapplied row of the community score with one of them is the same unit.
ROW_NAMES = {
    "life_degeneration_%_per_minute_not_in_grace": ("LifeLossPercent",), "life_loss_%_per_minute_while_sprinting": ("LifeLossPercent",),
    "life_loss_%_per_minute_while_you_have_soul_eater": ("LifeLossPercent",),
    "mana_degeneration_per_minute_%": ("text:recover:maximum_mana",),
    "mana_degeneration_%_per_minute_not_in_grace": ("text:recover:maximum_mana",),
    "self_bleed_duration_+%": ("BleedDurationOnYou",), "self_poison_duration_+%": ("PoisonDuration",),
    "base_self_ignite_duration_-%": ("IgniteDuration",), "ignite_effect_on_self_+%": ("IgniteEffectOnYou",),
    "self_elemental_status_duration_-%": ("text:elemental_ailment_duration_on_you",),
    "self_elemental_status_duration_-%_per_10_devotion": ("text:elemental_ailment_duration_on_you",),
    "ignite_duration_on_self_+%_while_totem_active": ("text:duration_of_ignites_inflicted_on_you",),
    "base_all_ailment_duration_on_self_+%": ("text:duration_of_ailments_on_you",), "debuff_time_passed_+%": ("DebuffExpirySpeed",),
    "base_avoid_ignite_%": ("AvoidIgniteChance",), "avoid_ignite_%_when_on_low_life": ("AvoidIgniteChance",),
    "base_physical_damage_over_time_taken_+%": ("text:physical_damage_taken_over_time",),
    "all_damage_taken_%_as_fire_damage": ("text:percent:non_fire_damage_is_taken_as_fire_damage",),
    "base_all_damage_bypass_energy_shield_%": ("text:percent:damage_taken_bypasses_energy_shield",),
    "base_chaos_damage_bypass_energy_shield_%": ("text:percent:chaos_damage_taken_bypasses_energy_shield",),
    "elemental_damage_removed_from_mana_before_life_%": ("text:percent:elemental_damage_is_taken_from_mana_before_life",),
    **{s: ("DamageTakenFromManaBeforeLife",) for s in model.VOCAB if "removed_from_mana_before_life" in s and not s.startswith("elemental")},
    **{f"{a}_hit_and_dot_damage_%_taken_as_{b}": (f"text:percent:{a}_damage_taken_as_{b}_damage",)
       for a in model.TYPES for b in model.TYPES if a != b},
}
ROW_NAMES = {s: (*ROW_NAMES.get(s, ()), s) for s in model.VOCAB}  # a flag is listed under its own id
_NEGATED = ("base_self_ignite_duration_-%", "self_elemental_status_duration_-%", "self_elemental_status_duration_-%_per_10_devotion")


@dataclass(frozen=True)
class DotTakenScore:
    """community: the plain `Score`. sources: each declared source with what the character's modifiers make of it. taken: per second after
    the defences, {"total", "by_type", "by_channel"} while every source is on, "phases" up to where the pattern first repeats and
    "repeats_every_s" (None: it does not vary, or repeats too late). pools: what is aimed at each pool per second. net: per second with the
    recovery, once the sources that end have ended (`combat.dot_taken.balance`). survival: the enemy's hits and the damage over time
    together; without_hits: the damage over time alone, "if_none_avoided" when a chance to avoid counts. recovery: the rates used, None when the scorer has no recovery model."""

    community: object
    status: str = "scored"
    reasons: tuple = ()
    rule: str = ""
    sources: tuple = ()
    own: dict | None = None
    taken: dict | None = None
    pools: dict | None = None
    net: dict | None = None
    survival: dict | None = None
    without_hits: dict | None = None
    recovery: dict | None = None
    consumed: tuple = ()
    skipped: tuple = ()
    moved: tuple = ()
    coverage: Fraction = Fraction(0)
    not_modelled: tuple = ()
    digest: str = ""

    def as_dict(self):
        out = {k: _plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": SCHEMA, **out, "community_digest": self.community.digest}


def _plain(x):
    if isinstance(x, Fraction):
        return str(x)
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (tuple, list, set, frozenset)):
        return [_plain(i) for i in x]
    return x


def _tidy(x):
    from .client_score import _sig
    if isinstance(x, dict):
        return {k: _tidy(v) for k, v in x.items()}
    return _sig(float(x)) if isinstance(x, (float, Fraction)) else x


def _skill_rows(scorer, build, scenario):
    """[(source, stat, value)] of the self damage and loss stats of the buff skills the build keeps up."""
    keys = [(b.effect, b.level) for b in build.buffs] + [tuple(k) for k in scenario.skills]
    if not keys:
        return []
    if scorer.buffs is None:
        raise ValueError("a buff skill needs the skill buffs snapshot (buffs=, catalog.skill_buffs)")
    if len({e for e, _ in keys}) < len(set(keys)):
        raise ValueError("a buff skill is listed with two levels")
    out, resolved = [], (scorer.held_buffs or {"skills": {}})["skills"]  # the buff layer keeps some of these as a factor of the level's base
    for effect, level in dict.fromkeys(keys):
        skill = scorer.buffs["skills"].get(effect)
        if skill is None:
            raise ValueError(f"{effect} is not a buff skill of the snapshot")
        for s in skill["sets"]:
            row = s["levels"].get(str(level))
            if row is None and s["levels"]:
                raise ValueError(f"{effect} has no level {level}")
            own = resolved.get(effect, {"levels": {}})["levels"].get(str(level), {"stats": {}})["stats"]
            out += [(f"skill:{effect}", stat, own.get(stat, v)) for stat, v in {**s["constants"], **(row or {})}.items() if stat in model.SKILL_STATS]
    return out


def _recovery(survival, energy_shield):
    """(Recovery, known): the rates of the leech model, else those of the flasks, else none."""
    r = survival.get("recovery")
    if r is not None:
        shield = bool(energy_shield)
        return model.Recovery(float(r["life_per_s"]), float(r["mana_per_s"]), float(r["energy_shield_per_s"]) if shield else 0.0,
                              float(r["energy_shield_recharge_per_s"]) if shield else 0.0, float(r["energy_shield_recharge_delay_s"])), True
    f = survival.get("flasks")
    return (model.Recovery(float(f["life_per_s"]), float(f["mana_per_s"])) if f else model.Recovery()), False


def _end(pools, died):
    return {"survives": died is None, "died_at_s": died, "life_left": pools.life, "mana_left": pools.mana,
            "energy_shield_left": pools.energy_shield}


def _per_second(flow):
    def s(*names):
        return sum(getattr(flow, n + tail) for n in names for tail in ("", "_n")) / 60
    return {"life": {"bypassing_energy_shield": s("life_bypass"), "after_energy_shield": s("life_normal", "life_extra"),
                     "lost": flow.life_loss / 60},
            "mana": {"bypassing_energy_shield": s("mana_bypass"), "after_energy_shield": s("mana_normal", "mana_extra"),
                     "lost": flow.mana_loss / 60},
            "energy_shield": {"normal": s("life_normal", "mana_normal"), "chaos_counts_twice": s("life_extra", "mana_extra"),
                              "drained": (model.EXTRA_HARD * model.aimed(flow)[0] + model.aimed(flow)[1]) / 60,
                              "lost": flow.energy_shield_loss / 60}}


def score_dot_taken(scorer, build, enemy, scenario=None):
    scenario = model.Scenario() if scenario is None else scenario
    if not isinstance(scenario, model.Scenario):
        raise TypeError("expected a combat.dot_taken.Scenario")
    rule = scorer.rule + SUFFIX
    probe = {}
    community = scorer._score(build, enemy, probe)
    if community.status != "scored":
        return DotTakenScore(community, "refused", ("community score refused",) + tuple(community.reasons), rule)
    if "pools" not in probe:
        return DotTakenScore(community, "refused", ("dot taken: a build with several hands is not modelled",), rule)
    try:
        raw = scorer.raw_stats(build) + _skill_rows(scorer, build, scenario) + [tuple(r) for r in scenario.stats]
    except ValueError as exc:
        return DotTakenScore(community, "refused", ("dot taken: " + str(exc),), rule)
    defences, totals, sums = probe["pools"], probe["totals"], probe["taken_sums"]
    facts = model.Facts(frozenset(build.conditions) | scenario.conditions, {**dict(build.counts), **dict(scenario.counts)}, totals["Life"],
                        totals["Mana"], totals["EnergyShield"], totals.get("Str", 0), totals.get("Dex", 0),
                        any(i.get("slot") == "Body Armour" for i in build.items))
    inp = model.Inputs(raw, facts)
    defence = model.Defence(dict(defences.resistances), getattr(defences, "reduction", 0), sums.taken_inc if sums else {},
                            sums.taken_more if sums else {}, defences.mana_share)
    window = enemy.window_s if scenario.window_s is None else scenario.window_s
    try:
        plan = model.plan(scenario.sources, defence, inp, facts, window)
    except ValueError as exc:
        return DotTakenScore(community, "refused", ("dot taken: " + str(exc),), rule)
    phases = plan["phases"]
    # The pools before an opt-in stretched them for what goes around Energy Shield or to Mana (#381): both are counted here.
    life, shield = probe["raw_pools"]
    defences = replace(defences, life=life, energy_shield=shield)
    if getattr(defences, "order", None) is not None:
        defences = replace(defences, order=None)  # the hits-to-die search would count the order of the pools a second time
    # `bypass` (#388) stays: it is about hits, and the search and the timeline both apply it. Damage over time reads its own stats.
    rec, known = _recovery(community.survival, shield)

    def alone(phases):
        pools = start()
        return _end(pools, model.advance(pools, phases, rec, 0.0, window))

    def start():
        return model.Pools(life, totals["Mana"], shield)
    without_hits = alone(phases)
    if any(0 < r["avoid_percent"] < 100 for r in plan["sources"]):
        got = alone(model.plan(scenario.sources, defence, inp, facts, window, avoidance=False)["phases"])
        without_hits["if_none_avoided"] = {k: got[k] for k in ("survives", "died_at_s")}
    hit = probe["enemy_hit"]
    survival = None
    if hit.hit_rate:
        state = start()
        fight = window_module.aligned(defences, hit, scorer.rules, window,
                                      incoming.survival(defences, hit, window, rules=scorer.rules).time_to_death)
        landed = fight.end + 1 / (hit.hit_rate * (1 - incoming.taken_per_hit(defences, hit, rules=scorer.rules).evade_chance / 100))
        try:  # the sources go on until the last hit has landed
            longer = model.plan(scenario.sources, defence, inp, facts, landed)["phases"]
        except ValueError as exc:
            return DotTakenScore(community, "refused", ("dot taken: " + str(exc),), rule)

        def between(life, shield, mana, begin, end, last):
            state.life, state.energy_shield, state.last = life, shield, last
            state.mana = float(totals["Mana"]) if mana is None else mana
            died = model.advance(state, longer, rec, begin, end)
            return state.life, state.energy_shield, state.mana, state.last, died
        got = leech.survives(defences, hit, scorer.rules, fight, None, between=between)
        survival = {**got, "community_survives": community.survival["survives"]}
    first = phases[0]
    shown = phases if plan["period_s"] is None else plan["cycle"]
    by_type = {}
    for amounts in first[2].values():
        for t, v in amounts.items():
            by_type[t] = by_type.get(t, 0) + v
    taken = {"total": sum(by_type.values()) / 60, "by_type": {t: v / 60 for t, v in by_type.items()},
             "by_channel": {c: {t: v / 60 for t, v in a.items()} for c, a in first[2].items()},
             "phases": [{"until_s": u, "total": sum(v for a in r.values() for v in a.values()) / 60} for u, _, r in shown],
             "repeats_every_s": plan["period_s"] if len(shown) > 1 and any(r["every_s"] for r in plan["sources"]) else None}
    own = {"damage_per_second": {t: v / 60 for t, v in plan["self_damage"].items() if v},
           "lost_per_second": {p: v / 60 for p, v in plan["losses"].items() if v}}
    consumed = sorted(inp.used, key=str)
    rows = [(s, st, -v if st in _NEGATED else v) for s, st, v in consumed]
    cov, moved = scorer._coverage_with_ailments(community, rows, ROW_NAMES)
    notes = NOT_MODELLED + granted_buffs.assumed(build)
    if not known:
        notes += ("No recovery model (leech=): Life and Energy Shield do not regenerate, leech or recharge here.",)
    if sums is None:
        notes += ("Increased and more damage taken and physical damage reduction need defence_stats=True: not applied.",)
    out = DotTakenScore(
        community, "scored", (), rule, tuple(_tidy(r) for r in plan["sources"]), _tidy(own), _tidy(taken), _tidy(_per_second(first[1])),
        _tidy(model.balance(plan, rec, start())), None if survival is None else _tidy({**survival, "window_s": window}),
        _tidy({**without_hits, "window_s": window}),
        _tidy({f: getattr(rec, f) for f in rec.__dataclass_fields__}) if known else None, tuple(consumed),
        tuple(sorted(inp.skipped, key=str)) + tuple(inp.left()), moved, cov, notes)
    return replace(out, digest=content_hash(out.as_dict()))
