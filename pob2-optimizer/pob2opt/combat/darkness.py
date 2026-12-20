"""Darkness income and Eclipse uptime of a build (#311), opt-in.

Every game value comes from the client (`catalog.darkness`): Eclipse's Glory need, Glory per Darkness gained, grace, drain per minute
at the skill level, the drain's rise per update, the Darkness gained while active, the cast time; Shroud's cooldown and Conceal's
Darkness per Stealth entry; the Darkness of an Engulf remnant and per Impale on an Engulfed target and the cap on that source; base
Maximum Darkness. The build supplies Maximum Darkness, Darkness gained, Glory retention, Darkness on hit with Chaos skills and the
Engulf trigger (a Mods row whose value is 1) from its nodes, items and jewels.

`Declared` holds scenario choices only, none a game value: whether Shroud is used on cooldown, how many hits per second the build
lands with Chaos skills, how many Engulfed enemies die or are immobilised per second (the Engulf explosion that leaves a remnant),
how many Ambushing attacks per second it makes outside Eclipse (each expends all Darkness) and the cast interval. The Impale source
comes from the Impale model (`combat.impale`, #314): its `eclipse_events(result)` and `eclipse_cap(rules)` are passed to
`eclipse_uptime` as `impale_events` and `impale_cap` (the client's cap, read once by `catalog.impale`); without them the source is
left out and the result says so.

Glory is Darkness gained, so Darkness a full pool cannot hold is not gained (count_overflow is False); Darkness leaves the pool by
the drain of Eclipse and by Ambushing attacks outside Eclipse (`combat.eclipse.SPEND`). While Eclipse lasts an Ambushing attack
only counts as consuming Darkness, so it does not empty the pool. Natural decay (the client's delay is 30 s without a gain) never
starts while there is income, so it is not applied. The trace starts with an empty pool and no Glory and includes the build-up. A
Glory retention chance is spread over the activations deterministically. See docs/specs/darkness.md.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .eclipse import CAST, DARKNESS, SPEND, EclipseParams, TraceEvent, simulate_eclipse
from .events import US_PER_S

RETAINED_GLORY = 40  # the retention stat's wording: "retain 40% of Glory"
LOW_LIFE_STAT = "you_count_as_low_life"
ENGULF_TRIGGER_STAT = "trigger_engulfed_in_darkness_on_hit_with_chaos_skills"


@dataclass(frozen=True)
class Declared:
    """Scenario choices; none is a game value. See the module text."""

    shroud_on_cooldown: bool = False
    shroud_level: int = 1
    chaos_hits_per_s: float = 0.0
    engulfed_explosions_per_s: float = 0.0
    ambush_attacks_per_s: float = 0.0
    cast_interval_s: float | None = None


@dataclass(frozen=True)
class EclipseModel:
    uptime: float
    activations: int
    mean_duration_s: float
    longest_gap_s: float
    refusals: dict
    darkness_wasted: float
    darkness_spent: float
    glory_wasted: float
    income_per_s: float
    parts: tuple  # (name, per second, basis) of each income term
    inputs: tuple  # (name, value, basis, source) of each input
    notes: tuple = field(default=())

    def as_dict(self):
        return {"schema": "combat.darkness/2", "uptime": self.uptime, "activations": self.activations,
                "mean_duration_s": self.mean_duration_s, "longest_gap_s": self.longest_gap_s, "refusals": dict(self.refusals),
                "darkness_wasted": self.darkness_wasted, "darkness_spent": self.darkness_spent, "glory_wasted": self.glory_wasted,
                "income_per_s": self.income_per_s, "income": [list(p) for p in self.parts], "inputs": [list(i) for i in self.inputs],
                "notes": list(self.notes)}


def build_stats(raw):
    """{stat id: summed value} of `mana_model.raw_stats` rows."""
    out = {}
    for _, stat, value in raw:
        out[stat] = out.get(stat, 0) + value
    return out


def retention_sequence(chance_pct, count):
    """Glory kept after each activation: RETAINED_GLORY on the activations where the running chance crosses a whole number,
    else 0. A deterministic spread of the chance (no random draw): over many activations the share is chance_pct."""
    if not 0 <= chance_pct <= 100:
        raise ValueError("retention chance must be in 0..100")
    out, prev = [], 0
    for n in range(1, count + 1):
        cur = int(n * chance_pct // 100)
        out.append(RETAINED_GLORY if cur > prev else 0)
        prev = cur
    return tuple(out)


def client_params(snapshot, level, stats, horizon_s, retention, impale_cap=None):
    """`EclipseParams` from the client snapshot and the build's stats, with the labelled input list."""
    eff = snapshot["effects"]["EclipsePlayer"]
    const = eff["constants"]
    row = eff["levels"].get(str(level))
    if row is None or "eclipse_base_darkness_drain_per_minute" not in row:
        raise ValueError(f"Eclipse has no client level {level}")
    delay = const["eclipse_darkness_drain_update_delay_ms"]
    if delay != 1000:
        raise ValueError(f"the drain updates every {delay} ms; the trace model steps once a second")
    drain = row["eclipse_base_darkness_drain_per_minute"] / 60
    rise = drain * const["eclipse_darkness_drain_+%"] / 100
    factor = 1 + const["darkness_gained_+%_final_from_eclipse_to_grant"] / 100
    need = const["active_skill_requires_X_glory"]
    base_max = snapshot["game"]["BaseMaximumDarkness"]
    dmax = base_max + stats.get("maximum_darkness", 0)
    params = EclipseParams(
        horizon_s=horizon_s, duration_s=horizon_s, activation_glory=need, retention_sequence=retention, darkness_drain_per_s=drain,
        drain_step_per_s=rise, grace_s=const["eclipse_duration_until_darkness_drain_starts_ms"] / 1000,
        active_darkness_gain_factor=factor, darkness_max=dmax, glory_max=need, end_on_empty_darkness=True,
        darkness_start=0.0, glory_start=0.0, glory_per_darkness=const["active_skill_generates_%_of_darkness_gained_as_glory"] / 100,
        count_overflow=False, **({} if impale_cap is None else {"impale_cap_per_s": impale_cap}))
    src = "catalog.darkness EclipsePlayer"
    inputs = [
        ("eclipse_level", level, "scenario", "the Eclipse gem level of the build"), ("glory_to_activate", need, "client", src),
        ("glory_per_darkness", params.glory_per_darkness, "client", src), ("grace_s", params.grace_s, "client", src),
        ("drain_per_s", round(drain, 6), "client", f"{src} level {level}"),
        ("drain_rise_per_s", round(rise, 6), "client", src), ("gain_factor_while_active", round(factor, 6), "client", src),
        ("max_darkness", dmax, "client+build", f"base {base_max} client, +{stats.get('maximum_darkness', 0)} build"),
        ("impale_cap_per_s", params.impale_cap_per_s if impale_cap is not None else None, "client", "combat.impale.eclipse_cap(rules)"),
        ("glory_retention_chance_pct", stats.get("chance_to_retain_40%_of_glory_on_use_%", 0), "build", "nodes, items and jewels"),
        ("start", "empty pool, no Glory", "scenario", "the trace includes the build-up")]
    return params, inputs


def income(snapshot, declared, stats):
    """(Darkness per second before Eclipse's factor, [(term, per second, basis)], [notes])."""
    eff, game = snapshot["effects"], snapshot["game"]
    gained = 1 + stats.get("darkness_gained_+%", 0) / 100
    notes = []
    per_stealth = eff["SupportConcealPlayer"]["constants"]["support_enter_shadow_gain_darkness_on_entering_stealth"]
    cooldown = eff["ShroudPlayer"]["cooldown_ms"].get(str(declared.shroud_level))
    if declared.shroud_on_cooldown and not cooldown:
        raise ValueError(f"Shroud has no client cooldown at level {declared.shroud_level}")
    entries = 1000 / cooldown if declared.shroud_on_cooldown else 0.0
    if declared.shroud_on_cooldown:
        notes.append("Shroud's cooldown is the client's at its gem level; cooldown recovery from the build is not applied")
    triggers = declared.chaos_hits_per_s if stats.get(ENGULF_TRIGGER_STAT, 0) > 0 else 0.0
    explosions = min(declared.engulfed_explosions_per_s, triggers)
    if declared.engulfed_explosions_per_s > triggers:
        notes.append("Engulf explosions are capped by the triggers: the Mods row triggers Engulf on a Hit with a Chaos skill")
    terms = [
        ("conceal", entries * per_stealth, "client cooldown and amount, Shroud on cooldown (scenario)"),
        ("engulf remnants", explosions * game["BaseDarknessFromRemnants"],
         "triggers = chaos hits (scenario) x the trigger Mods row (value 1), explosions (scenario) capped by them, x client amount"),
        ("hit with chaos skills", declared.chaos_hits_per_s * stats.get("gain_X_darkness_on_hit_with_chaos_skills", 0),
         "chaos hits (scenario) x build amount")]
    raw = sum(v for _, v, _ in terms) * gained
    return raw, [(n, round(v * gained, 9), b) for n, v, b in terms], notes


def eclipse_uptime(snapshot, level, declared, stats, horizon_s=600.0, step_s=0.25, impale_events=(), impale_cap=None) -> EclipseModel:
    """Run the trace: constant Darkness income every `step_s`, a cast attempt every cast interval, Ambushing attacks that expend
    the pool, for `horizon_s` seconds from an empty state. impale_events: `combat.impale.eclipse_events(result)`; impale_cap:
    `combat.impale.eclipse_cap(rules)` (required with events)."""
    if impale_events and impale_cap is None:
        raise ValueError("impale events need the client cap: pass combat.impale.eclipse_cap(rules) as impale_cap")
    if horizon_s <= 0 or step_s <= 0:
        raise ValueError("horizon_s and step_s must be positive")
    cast_s = declared.cast_interval_s or snapshot["effects"]["EclipsePlayer"]["cast_time_ms"] / 1000
    rate, parts, notes = income(snapshot, declared, stats)
    chance = stats.get("chance_to_retain_40%_of_glory_on_use_%", 0)
    params, inputs = client_params(snapshot, level, stats, horizon_s, retention_sequence(chance, int(horizon_s / cast_s) + 2), impale_cap)
    events = [TraceEvent(int(round(i * step_s * US_PER_S)), DARKNESS, rate * step_s) for i in range(1, int(horizon_s / step_s))]
    events += [TraceEvent(int(round(i * cast_s * US_PER_S)) + 1, CAST) for i in range(1, int(horizon_s / cast_s))]
    events += list(impale_events)
    if not impale_events:
        notes.append("impales on Engulfed targets: not supplied; pass combat.impale.eclipse_events(result) and eclipse_cap(rules) (#314)")
    if declared.ambush_attacks_per_s > 0:
        gap = 1 / declared.ambush_attacks_per_s
        events += [TraceEvent(int(round(i * gap * US_PER_S)), SPEND) for i in range(1, int(horizon_s / gap))]
    else:
        notes.append("no Ambushing attacks outside Eclipse are declared: nothing expends Darkness, so a full pool wastes its gains")
    result = simulate_eclipse(params, events)
    lengths = [(b - a) / US_PER_S for a, b in result.windows]
    if stats.get("glory_generation_+%", 0):
        notes.append(f"glory_generation_+% {stats['glory_generation_+%']} is on the build and not applied: the client text does not say it scales the Darkness conversion")
    if stats.get("base_darkness_regeneration_per_minute", 0):
        notes.append("base_darkness_regeneration_per_minute is on the build and not applied")
    scenario = [("cast_s", cast_s, "client" if declared.cast_interval_s is None else "scenario", "catalog.darkness EclipsePlayer"),
                ("ambush_attacks_per_s", declared.ambush_attacks_per_s, "scenario", "Ambushing attacks outside Eclipse"),
                ("chaos_hits_per_s", declared.chaos_hits_per_s, "scenario", ""), ("shroud_on_cooldown", declared.shroud_on_cooldown, "scenario", ""),
                ("engulfed_explosions_per_s", declared.engulfed_explosions_per_s, "scenario", "")]
    return EclipseModel(
        uptime=round(result.uptime_fraction, 6), activations=result.activations,
        mean_duration_s=round(sum(lengths) / len(lengths), 6) if lengths else 0.0,
        longest_gap_s=round(result.longest_gap_us / US_PER_S, 6), refusals=dict(result.refusals),
        darkness_wasted=round(result.darkness_wasted, 6), darkness_spent=round(result.darkness_spent, 6),
        glory_wasted=round(result.glory_wasted, 6), income_per_s=round(rate, 9), parts=tuple(parts),
        inputs=tuple(inputs) + tuple(scenario), notes=tuple(notes))
