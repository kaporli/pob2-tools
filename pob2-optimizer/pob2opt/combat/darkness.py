"""Darkness income and Eclipse uptime of a build (#311), opt-in.

Eclipse's own rules come from the client (`catalog.darkness`): the Glory it needs, Glory gained per Darkness gained, the grace
before the drain, the drain per minute at the skill level, the percent the drain rises by every update, the Darkness gained
while it is active, the cast time, Conceal's Darkness per Stealth entry and the Darkness of an Engulf remnant. The build supplies
Maximum Darkness, Darkness gained, Glory retention and Darkness on hit from its nodes and items. The client tables do not state
how often Engulf triggers, how fast the player enters Stealth, impales or hits with Chaos skills: those are declared inputs
(`Declared`). Base Maximum Darkness, the Darkness per Impale and per Remnant, the cap on the Impale source and the natural decay
come from GameConstants (`catalog.darkness`). Impales per second is a hook: a caller (or the Impale model, #314) supplies it, reported with the label "declared" next to the "client" and "build" ones.

The Darkness income is a constant rate per second (one event every `step_s`), the cast attempts come every cast time, and the
trace runs through `combat.eclipse.simulate_eclipse`. Nothing is rolled: a Glory retention chance is spread over the
activations deterministically. See docs/specs/darkness.md.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .eclipse import CAST, DARKNESS, EclipseParams, TraceEvent, simulate_eclipse
from .events import US_PER_S

RETAINED_GLORY = 40  # the retention stat's wording: "retain 40% of Glory"
LOW_LIFE_STAT = "you_count_as_low_life"


@dataclass(frozen=True)
class Declared:
    """Inputs the client tables do not give. Every value is the caller's; none is a game fact.

    engulf_per_s: Engulf in Darkness triggers per second (each leaves one remnant).
    stealth_entries_per_s: Stealth entries per second from Shroud (Conceal gives Darkness for each).
    impales_per_s: Impales per second on Engulfed targets (1 Darkness each, up to 50 per second).
    chaos_hits_per_s: hits per second with Chaos skills (the build's "Gain X Darkness on Hit with Chaos Skills").
    cast_interval_s: seconds between Eclipse cast attempts (None: the client cast time).
    count_overflow: whether Darkness gained above the maximum still gives Glory (True: Ambushing skills spend Darkness, so no gain
    is wasted; False: a full pool wastes every gain, and Glory cannot reach 100 without spending)."""

    engulf_per_s: float = 0.0
    stealth_entries_per_s: float = 0.0
    impales_per_s: float = 0.0
    chaos_hits_per_s: float = 0.0
    cast_interval_s: float | None = None
    count_overflow: bool = True


@dataclass(frozen=True)
class EclipseModel:
    uptime: float
    activations: int
    mean_duration_s: float
    longest_gap_s: float
    refusals: dict
    darkness_wasted: float
    glory_wasted: float
    income_per_s: float
    parts: tuple  # (name, per second, basis) of each income term
    inputs: tuple  # (name, value, basis, source) of each input
    notes: tuple = field(default=())

    def as_dict(self):
        return {"schema": "combat.darkness/1", "uptime": self.uptime, "activations": self.activations,
                "mean_duration_s": self.mean_duration_s, "longest_gap_s": self.longest_gap_s, "refusals": dict(self.refusals),
                "darkness_wasted": self.darkness_wasted, "glory_wasted": self.glory_wasted, "income_per_s": self.income_per_s,
                "income": [list(p) for p in self.parts], "inputs": [list(i) for i in self.inputs], "notes": list(self.notes)}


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


def client_params(snapshot, level, declared, stats, horizon_s, cast_s, retention):
    """`EclipseParams` from the client snapshot, the build's stats and the declared inputs, with the labelled input list."""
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
        darkness_start=dmax, glory_start=need, glory_per_darkness=const["active_skill_generates_%_of_darkness_gained_as_glory"] / 100,
        count_overflow=declared.count_overflow)
    src = "catalog.darkness EclipsePlayer"
    inputs = [
        ("eclipse_level", level, "client", src), ("glory_to_activate", need, "client", src),
        ("glory_per_darkness", params.glory_per_darkness, "client", src), ("grace_s", params.grace_s, "client", src),
        ("drain_per_s", round(drain, 6), "client", f"{src} level {level}"),
        ("drain_rise_per_s", round(rise, 6), "client", src), ("gain_factor_while_active", round(factor, 6), "client", src),
        ("cast_s", cast_s, "client" if declared.cast_interval_s is None else "declared", src),
        ("max_darkness", dmax, "client+build", f"base {base_max} client, +{stats.get('maximum_darkness', 0)} build"),
        ("glory_retention_chance_pct", stats.get("chance_to_retain_40%_of_glory_on_use_%", 0), "build", "nodes and items"),
        ("count_overflow", declared.count_overflow, "declared", "whether gains above the maximum give Glory")]
    return params, inputs


def income(snapshot, declared, stats):
    """(Darkness per second before Eclipse's factor, [(term, per second, basis)]). The build's "Darkness gained" percent scales
    every term. Natural decay (client: 5 per second after 30 s without a gain) never starts while the income is positive, so it
    does not reduce the income; with no income the pool is not modelled to matter."""
    eff, game = snapshot["effects"], snapshot["game"]
    gained = 1 + stats.get("darkness_gained_+%", 0) / 100
    per_stealth = eff["SupportConcealPlayer"]["constants"]["support_enter_shadow_gain_darkness_on_entering_stealth"]
    terms = [
        ("conceal", declared.stealth_entries_per_s * per_stealth, "declared rate x client amount"),
        ("engulf remnants", declared.engulf_per_s * game["BaseDarknessFromRemnants"], "declared rate x client amount"),
        ("impales on Engulfed targets", min(declared.impales_per_s * game["DarknessPerInflictedImpaleOnEngulfedInDarknessEnemies"],
                                            game["MaximumDarknessPerSecondFromImpale"] / 100),
         "declared impales per second x client amount, capped at the client's 5000 hundredths per second (inference)"),
        ("hit with chaos skills", declared.chaos_hits_per_s * stats.get("gain_X_darkness_on_hit_with_chaos_skills", 0),
         "declared rate x build amount")]
    raw = sum(v for _, v, _ in terms) * gained
    parts = [(n, round(v * gained, 9), b) for n, v, b in terms]
    return raw, parts


def eclipse_uptime(snapshot, level, declared, stats, horizon_s=600.0, step_s=0.25) -> EclipseModel:
    """Run the trace: constant Darkness income every `step_s`, a cast attempt every cast interval, for `horizon_s` seconds."""
    if horizon_s <= 0 or step_s <= 0:
        raise ValueError("horizon_s and step_s must be positive")
    cast_s = declared.cast_interval_s or snapshot["effects"]["EclipsePlayer"]["cast_time_ms"] / 1000
    rate, parts = income(snapshot, declared, stats)
    chance = stats.get("chance_to_retain_40%_of_glory_on_use_%", 0)
    activations_max = int(horizon_s / cast_s) + 2
    params, inputs = client_params(snapshot, level, declared, stats, horizon_s, cast_s, retention_sequence(chance, activations_max))
    events = []
    steps = int(horizon_s / step_s)
    for i in range(1, steps):
        events.append(TraceEvent(int(round(i * step_s * US_PER_S)), DARKNESS, rate * step_s))
    casts = int(horizon_s / cast_s)
    for i in range(1, casts):
        events.append(TraceEvent(int(round(i * cast_s * US_PER_S)) + 1, CAST))
    result = simulate_eclipse(params, events)
    lengths = [(b - a) / US_PER_S for a, b in result.windows]
    notes = []
    if stats.get("glory_generation_+%", 0):
        notes.append(f"glory_generation_+% {stats['glory_generation_+%']} is on the build and not applied: the client text does not say it scales the Darkness conversion")
    if stats.get("base_darkness_regeneration_per_minute", 0):
        notes.append("base_darkness_regeneration_per_minute is on the build and not applied (outside Eclipse it only refills a pool the trace refills anyway)")
    return EclipseModel(
        uptime=round(result.uptime_fraction, 6), activations=result.activations,
        mean_duration_s=round(sum(lengths) / len(lengths), 6) if lengths else 0.0,
        longest_gap_s=round(result.longest_gap_us / US_PER_S, 6), refusals=dict(result.refusals),
        darkness_wasted=round(result.darkness_wasted, 6), glory_wasted=round(result.glory_wasted, 6), income_per_s=round(rate, 9),
        parts=tuple(parts), inputs=tuple(inputs) + (("darkness_income_per_s", round(rate, 9), "declared+client+build", "see income"),),
        notes=tuple(notes))
