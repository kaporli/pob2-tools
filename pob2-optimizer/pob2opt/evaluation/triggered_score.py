"""Score the triggered skills of a build that are not triggered by Energy (#329, opt-in): granted by an item, a passive or a support.

`score_triggered(scorer, snapshot, source, skills, enemy, scenario)` leaves `scorer.score` untouched. The source skill is scored as
always and gives the events: its uses, hits and crits per second, and with the scorer's stun, ailment and elemental models its Heavy
Stuns, Pins, Poisons, Bleeds, Shocks and the time the target is Ignited, Bleeding, Shocked, Frozen or Pinned. The enemy profile gives the
hits taken. Kills are declared or derived from the dps (`combat.uptime.Scenario`); every other event is declared. The rule of the
trigger stat, its chance and the cooldown make the trigger rate (`combat.triggered`), and each skill is then scored by the scorer as
the build's skill at its own level with that rate in place of its cast time, with the wordings for triggered spells holding. See
docs/specs/triggered-skills.md.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..combat import ailments as ailments_module, elemental as elemental_module, event_rules as ev, granted_rules as gr, incoming, skill_timing_mods as timing_mods
from ..combat import stun as stun_module, triggered as trd, uptime as up
from ..combat.unique_jewels import folded
from . import event_score, granted_levels, granted_score, weapon_score
from .client_score import Build, EnemyProfile

ELEMENTS = ("fire", "lightning", "cold")
OTHER_TARGETS = "not covered yet: the other targets of the layout, for damage outside the hit model (all_targets_dps is the primary target's)"
BY_TOTEM = frozenset({"SummonsTotem", "UsedByTotem"})  # client types: the totem hits and kills, not the player
_ATTRIBUTES = {"Strength": "Str", "Intelligence": "Int", "Dexterity": "Dex"}


@dataclass(frozen=True)
class TriggeredSkill:
    """effect: client effect id. level: the level it runs at (`combat.granted` gives a granted skill's level), None in the standard mode for a skill
    of the source's gem or of a support in it: the client gives it (`evaluation.granted_levels`). A level the game cannot have is refused. quality: percent. supports: ((effect id, level), ...) supporting the triggered
    skill itself. by: (support effect id, support level or None as above) for a skill a support of the source grants; only its trigger stats are read here
    (its other stats count when it is also in `Build.supports`, for a support the hit model reads). part: a stat set to score instead of the
    model's choice. hits: declared hits per trigger on the target, in place of the derived number (one place only: a skill that hits
    several times for a reason the client data does not state). on: the client effect id of the supported skill when it is not the source
    (a Curse, a Plant); its triggers are then declared events."""

    effect: str
    level: int | None = None
    quality: int = 0
    supports: tuple = ()
    by: tuple | None = None
    part: int | None = None
    hits: object = None
    on: str | None = None


@dataclass(frozen=True)
class TriggeredScenario:
    """What the build does not give. rarity: "normal", "magic", "rare" or "unique". enemy_level: the monster level of its Ailment and
    Poise Thresholds. events: the `combat.uptime.Scenario` with the kill rate (or `derive_kills`) and the declared event rates per
    second, named as in `combat.triggered.DECLARED`. moving_share: the share of time spent moving, for triggers while moving.
    pins: the source's hits build up Pin. ailments, elemental, stun: scenarios of those models in place of the defaults the level and
    rarity give. with_ailments: add the damaging ailments of the triggered skills (needs the ailments snapshot).
    delivery: a `combat.delivery.Scenario` target layout; the hits of each triggered skill are then multiplied by the hits a use
    lands on its primary target (needs the delivery and skill geometry snapshots). assume_granted: do not ask the build for the node or
    modifier that grants the skill (a skill a gem gives, a herald too, is there when it is listed). pool_share: {"Life" or "Mana": share 0..1} left when a skill that consumes a percent of it triggers
    (default 1). state_uptime: {state of `combat.triggered.STATES`: share 0..1} of a target state another skill of the build keeps up, in
    place of what the source gives; the trigger is then declared. For Herald of Ash "overkilled": the share of kills whose Overkill reaches
    its threshold. amounts: {name of `combat.event_rules.AMOUNTS`: value}, the mean over the
    events that count, for skills whose damage is a share of it; "projectiles": those a use of the source fires, for a Surge."""

    rarity: str
    enemy_level: int
    events: object = field(default_factory=up.Scenario)
    moving_share: object = None
    pins: bool = False
    ailments: object = None
    elemental: object = None
    stun: object = None
    with_ailments: bool = False
    delivery: object = None
    assume_granted: bool = False
    pool_share: dict = field(default_factory=dict)
    state_uptime: dict = field(default_factory=dict)
    amounts: dict = field(default_factory=dict)


@dataclass(frozen=True)
class TriggeredResult:
    effect: str
    level: int
    trigger: dict
    events: Fraction  # triggering events per second after the chance, before the cooldown
    basis: str
    rate: Fraction  # triggers per second
    hits: Fraction  # hits per trigger on the target
    damage: Fraction  # one hit: expected damage with hit chance and crit
    dps: Fraction
    ailment_dps: Fraction
    parts: tuple  # ((part, share), ...)
    declared: bool  # the event rate is declared, not derived from the build
    notes: tuple = ()
    ailments: tuple = ()  # ((ailment, dps, instances held at most or None for no limit), ...), the strongest stat set of each
    all_targets_dps: Fraction | None = None  # hits, and the Ignite of Herald of Ash, on every target of the declared layout (`TriggeredScenario.delivery`)
    not_covered: tuple = ()  # standard mode: `Score.not_covered` of each stat set that has one

    def as_dict(self):
        return {"effect": self.effect, "level": self.level, "trigger": self.trigger, "events": str(self.events), "basis": self.basis,
                "rate": str(self.rate), "hits": str(self.hits), "damage": str(self.damage), "dps": str(self.dps),
                "ailment_dps": str(self.ailment_dps), "ailments": [[n, str(d), m] for n, d, m in self.ailments], "parts": [[p, str(s)] for p, s in self.parts], "declared": self.declared,
                "notes": list(self.notes), "all_targets_dps": None if self.all_targets_dps is None else str(self.all_targets_dps),
                **({"not_covered": list(self.not_covered)} if self.not_covered else {})}


@dataclass(frozen=True)
class TriggeredScore:
    community: object  # the plain Score of the source skill
    status: str
    triggered_dps: Fraction | None = None  # the hits of every skill and of each ailment the strongest (`strongest`)
    total_dps: Fraction | None = None  # source dps (with the uptime of "if you've Triggered a Skill Recently") plus triggered dps
    source_dps: Fraction | None = None
    recent_uptime: Fraction | None = None
    skills: tuple = ()
    reasons: tuple = ()  # of a refusal; of a scored result, the listed skills left out of the sum and why

    def as_dict(self):
        def plain(x):
            return None if x is None else str(x)
        return {"schema": "evaluation.triggered_score/1", "status": self.status, "community_dps": plain(self.community.dps),
                "community_digest": self.community.digest, "source_dps": plain(self.source_dps),
                "triggered_dps": plain(self.triggered_dps), "total_dps": plain(self.total_dps),
                "recent_uptime": plain(self.recent_uptime), "skills": [s.as_dict() for s in self.skills], "reasons": list(self.reasons)}


def strongest(rows):
    """The ailments that count of ((name, dps, limit), ...): damaging ailments of one type do not stack over the skills (client text: debuffs of the
    same type do not stack), so of each the strongest; without a limit on the instances held (None) they add up."""
    out = {}
    for name, dps, limit in rows:
        best, _ = out.get(name, (Fraction(0), limit))
        out[name] = (best + dps if limit is None else max(best, dps), limit)
    return tuple((name, dps, limit) for name, (dps, limit) in sorted(out.items()))


class _Events:
    """The event streams of a scored source, each model run once when a trigger asks for it."""

    def __init__(self, scorer, source, enemy, scenario, base, probe):
        self.scorer, self.source, self.enemy, self.scenario, self.base, self.probe = scorer, source, enemy, scenario, base, probe
        self.types = set(scorer.replay.skill_tags(source.skill))
        self.uses = Fraction(base.rate)
        self.trials = self.uses * probe["strikes"]
        self.hit_p = Fraction(base.hit_pct) / 100
        self.crit_p = self.hit_p * Fraction(probe["crit_pct"]).limit_denominator(10 ** 6) / 100
        self._stun = self._ailments = self._elemental = None

    def stun(self):
        if self._stun is None:
            sc = self.scenario
            if self.scorer.stun is None:
                raise ValueError("Heavy Stun and Pin events need the stun snapshot (hashes['stun'])")
            ssc = sc.stun or stun_module.Scenario(enemy_level=sc.enemy_level, rarity=sc.rarity, pins=sc.pins)
            out = self.scorer.score_stun(self.source, self.enemy, ssc)
            if out.status != "scored":
                raise ValueError("stun score refused: " + "; ".join(out.reasons))
            self._stun = out.dealt
        return self._stun

    def pin(self):
        got = self.stun().get("pin")
        if got is None:
            raise ValueError("Pin events need a source whose hits build up Pin (TriggeredScenario.pins)")
        return got

    def ailment(self, name):
        if self._ailments is None:
            if self.scorer.ailments is None:
                raise ValueError(f"{name} events need the ailments snapshot (ailments=)")
            out = self.scorer.score_ailments(self.source, self.enemy, self.scenario.ailments
                                             or ailments_module.Scenario(enemy_level=self.scenario.enemy_level))
            if out.status != "scored":
                raise ValueError("ailment score refused: " + "; ".join(out.reasons))
            self._ailments = out.ailments
        return self._ailments.get(name)

    def elemental(self, name):
        if self._elemental is None:
            if self.scorer.elemental is None:
                raise ValueError(f"{name} events need the elemental ailments snapshot (hashes['elemental'])")
            out = self.scorer.score_elemental(self.source, self.enemy, self.scenario.elemental or elemental_module.Scenario(
                enemy_level=self.scenario.enemy_level, rarity=self.scenario.rarity))
            if out.status != "scored":
                raise ValueError("elemental ailment score refused: " + "; ".join(out.reasons))
            self._elemental = out.ailments
        got = self._elemental[name]
        return got if got.get("applies") else None

    def _on_hit(self, chance, basis):
        return trd.Stream(self.trials * self.hit_p * chance, basis, self.trials, self.hit_p * chance)

    def _cycle(self, got, name):
        if not got["stuns"]:
            return trd.Stream(Fraction(0), f"no {name}: {got.get('reason', 'no buildup')}")
        rate = 1 / Fraction(got["cycle_s"])
        return trd.Stream(rate, f"one {name} per cycle of the stun model ({float(got['cycle_s']):.4g} s)", rate, Fraction(1))

    def uptime(self, state):
        """(share of time the target is in the state, basis)."""
        if state in self.scenario.state_uptime:
            return Fraction(str(self.scenario.state_uptime[state])), f"declared {state} share"
        if state == "pinned":
            return Fraction(self.pin()["downtime"]), "Pinned share of the stun model"
        if state == "frozen":
            got = self.elemental("freeze")
            return (Fraction(got["downtime"]) if got else Fraction(0)), "Frozen share of the elemental ailment model"
        if state == "shocked":
            got = self.elemental("shock")
            return (Fraction(got["uptime"]) if got else Fraction(0)), "Shocked share of the elemental ailment model"
        if state in ("blood_loss", "detonated", "overkilled"):
            return event_score.state(self.scenario, state)
        got = self.ailment({"ignited": "ignite", "bleeding": "bleed", "poisoned": "poison"}[state])
        if not got:
            return Fraction(0), f"the source's hits never leave the target {state}"
        # At least one of the hits in the last ailment duration applied it (hits are regular trials, uptime model choice 4).
        n = self.trials * Fraction(got["duration_s"])
        p = float(self.hit_p * got["chance_per_hit"])
        share = 1.0 if p >= 1 and n >= 1 else 1 - (1 - min(p, 1.0)) ** float(n)
        return Fraction(share).limit_denominator(10 ** 9), f"chance that a hit of the last {float(got['duration_s']):.4g} s left the target {state}"

    def stream(self, plan):
        """(Stream of the events of a trigger, before its chance; declared: the rate is not derived from the build)."""
        event = plan.rule.event
        if event in ("use", "hit", "crit", "melee_crit"):
            if event == "melee_crit" and not ("Melee" in self.types and "Attack" in self.types):
                raise ValueError(f"{plan.effect}: {self.source.skill} is not a Melee Attack")
            if event == "use":
                return trd.Stream(self.uses, "use rate of the source", self.uses, Fraction(1)), False
            if event == "hit":
                return self._on_hit(Fraction(1), "use rate x strikes x hit chance"), False
            return trd.Stream(self.trials * self.crit_p, "hit rate x critical hit chance", self.trials, self.crit_p), False
        if event == "heavy_stun":
            return self._cycle(self.stun()["heavy_stun"], "Heavy Stun"), False
        if event == "pin":
            return self._cycle(self.pin(), "Pin"), False
        if event in ("poison", "bleed"):
            got = self.ailment(event)
            return (self._on_hit(Fraction(got["chance_per_hit"]), f"landed hits x chance to {event} (ailment model)") if got
                    else trd.Stream(Fraction(0), f"the source does not {event}")), False
        if event == "shock":
            got = self.elemental("shock")
            return (self._on_hit(Fraction(got["applied_per_hit"]), "landed hits x Shocks per hit (elemental ailment model)") if got
                    else trd.Stream(Fraction(0), "the source does not Shock")), False
        if event in ("hit_taken", "lightning_taken"):
            ehit = self.probe["enemy_hit"]
            got = incoming.taken_per_hit(self.probe["pools"], ehit, rules=self.scorer.rules)
            landing = Fraction(ehit.hit_rate).limit_denominator(10 ** 6) * (100 - Fraction(got.evade_chance)) / 100
            if event == "hit_taken":
                return trd.Stream(landing, "enemy hits per second that are not evaded (enemy profile)"), False
            taken = Fraction(got.taken.get("lightning", 0)).limit_denominator(10 ** 6) * Fraction(got.damage_chance).limit_denominator(10 ** 6) / 100
            rate = landing * taken / plan.threshold
            return trd.Stream(rate, f"Lightning damage taken per second / {plan.threshold}", rate or None, Fraction(1) if rate else None), False
        if event == "interval":
            rate = Fraction(10 ** 6, plan.interval_us)
            return trd.Stream(rate, f"every {plan.interval_us / 1e6:g} s", rate, Fraction(1)), False
        if event == "ms_moving":
            if self.scenario.moving_share is None:
                raise ValueError(f"{plan.effect}: needs the share of time spent moving (TriggeredScenario.moving_share)")
            rate = Fraction(10 ** 6, plan.interval_us)
            share = Fraction(str(self.scenario.moving_share))
            return trd.Stream(rate * share, f"every {plan.interval_us / 1e6:g} s of moving x declared share {share}"), True
        esc = self.scenario.events
        if event == "kill":
            if esc.derive_kills:
                esc = self.scorer._derive_kills(self.source, esc, self.base)
            return trd.Stream(Fraction(str(esc.kill_rate)), esc.kill_basis), True
        if event not in esc.events:
            raise ValueError(f"{plan.effect}: the rate of {event!r} is not known: declare it (TriggeredScenario.events)")
        return trd.Stream(Fraction(str(esc.events[event])), "declared"), True


def _parts(entry, spec, events, level):
    """((stat set, share), ...) a trigger uses, and notes."""
    if spec.part is not None:
        if not 1 <= spec.part <= len(entry["parts"]):
            raise ValueError(f"{spec.effect}: no stat set {spec.part}")
        return ((spec.part, Fraction(1)),), ("stat set chosen by the caller",)
    rule = trd.PARTS.get(spec.effect)
    if rule is None:
        return ((1, Fraction(1)),), ()
    kind, by = rule
    if kind == "part":
        return ((by, Fraction(1)),), ()
    if kind == "element":
        ranges = {t: Fraction(lo + hi) / 2 for t, lo, hi in events.probe["breakdown"].ranges if t in ELEMENTS and hi}
        if not ranges:
            raise ValueError(f"{spec.effect}: the source's hits deal no Elemental Damage")
        top = max(ELEMENTS, key=lambda t: ranges.get(t, Fraction(0)))
        return ((by[top], Fraction(1)),), (f"highest elemental damage type of the source's hit: {top}",)
    attrs = {name: Fraction(events.probe["totals"][_ATTRIBUTES[name]]) for name in by}
    total = sum(attrs.values())
    if not total:
        raise ValueError(f"{spec.effect}: the build has no attributes")
    return tuple((by[n], v / total) for n, v in attrs.items() if v), ("stat set chances in proportion to the attributes",)


def _final_damage(entry, spec, scenario, armour):
    """The skill's own final damage multipliers ((percent, None), ...)."""
    out = [trd.quality_value(entry, trd.FINAL_DAMAGE, spec.quality)]
    if scenario.rarity == "unique":
        out.append(trd.stat_value(entry["parts"], trd.FINAL_VS_UNIQUE, spec.level) or 0)
    per = trd.stat_value(entry["parts"], trd.FINAL_PER_ARMOUR, spec.level)
    if per:
        out.append(int(armour) // per)
    return tuple((v, None) for v in out if v)


def _score_skill(scorer, snapshot, source, spec, enemy, scenario, events, stats, named=()):
    entry = snapshot["effects"].get(spec.effect)
    if entry is None:
        raise ValueError(f"{spec.effect}: {gr.MISSING.get(spec.effect, 'not a triggered skill of the client')}")
    spec, final = granted_levels.settle(scorer, source, spec, same_gem=source.skill in getattr(gr.RULES.get(spec.effect), "source", ()))
    if spec.supports:
        try:
            scorer.replay.check_supports(spec.effect, spec.supports)
        except ValueError as exc:
            raise ValueError(f"{spec.effect}: {exc}") from exc
    support, support_level = spec.by or (None, 1)
    if support is None and not scenario.assume_granted and trd.granted(snapshot, spec.effect, source.nodes, source.items) is None:
        raise ValueError(f"{spec.effect}: no node or item modifier of the build grants it")
    types = set(entry["types"])
    attack = "Attack" in types
    mods = timing_mods.read(stats, frozenset(types), attack, events.probe["flags"])
    own = granted_score.use(scorer, snapshot, spec, entry, stats, scenario, events, mods)  # None: a skill of `combat.triggered`
    plan = own.plan if own else trd.plan(
        snapshot, spec.effect, spec.level, quality=spec.quality, stats=stats, support=support, support_level=support_level,
        strength=int(events.probe["totals"]["Str"]), recovery_increase=mods["recovery_increase"], uses_added=mods["uses_added"])
    rule = plan.rule
    if spec.on is not None and not rule.other:
        raise ValueError(f"{spec.effect}: its trigger is an event of the source, not of {spec.on}")
    barred = [t for t in rule.bars if t in events.types]
    if barred:
        raise ValueError(f"{spec.effect}: not triggered by {' '.join(barred)} skills, {source.skill} is one")
    supported = events.types if spec.on is None else set(scorer.replay.skill_tags(spec.on))
    missing = [t for t in rule.needs if t not in events.types]
    if missing:
        raise ValueError(f"{spec.effect}: triggered by {' '.join(missing)} skills only, {source.skill} is not one")
    if rule.rarity and scenario.rarity not in rule.rarity:
        raise ValueError(f"{spec.effect}: triggers on {' or '.join(rule.rarity)} enemies only")
    if support is not None:
        _matching(snapshot, spec.effect, support, supported)
    try:
        weapon_score.check_row(scorer, spec.effect, source.items, {r[1] for r in stats})
    except ValueError as exc:
        raise ValueError(f"{spec.effect}: {exc}") from None
    fed = ()
    if rule.event == "surge":
        (stream, fed), declared = event_score.surges(events, plan, entry, stats), True
    else:
        stream, declared = own.stream() if own else events.stream(plan)
        plan = own.plan if own else plan
    if plan.stat in ev.PER_AMOUNT:
        stream = trd.Stream(stream.events / plan.value, f"{stream.basis} {ev.PER_AMOUNT[plan.stat]} per second / {plan.value}")
    chance, why = plan.chance, "" if plan.chance == 1 else f" x {float(plan.chance) * 100:g}% chance"
    for state in (*([rule.state] if rule.state else ()), *rule.also, *([ev.NEEDS_STATE[spec.effect]] if spec.effect in ev.NEEDS_STATE else ())):
        share, basis = events.uptime(state)
        declared = declared or state in (*scenario.state_uptime, *ev.STATES[1:])
        chance *= share
        why += f" x {basis} {float(share):.4g}"
    if chance > 1:  # each trigger still needs a use of the source
        stream = trd.Stream(min(stream.events * chance, events.uses), stream.basis + f" x {chance} later uses, at most the use rate")
        chance, why = Fraction(1), ""
    stream = stream.thinned(chance, why)
    if plan.stat == ev.ASH and ev.MONSTER_LIFE in scenario.amounts and not ev.ash_ready(
            event_score.amount(scenario, "overkill", spec.effect), event_score.amount(scenario, ev.MONSTER_LIFE, spec.effect), plan.value):
        raise ValueError(f"{spec.effect}: not possible in the game: the declared overkill, a mean over the kills that reach {plan.value}% "
                         "of the enemy's maximum Life, is under that share of the declared monster_life")
    if plan.stat == ev.THUNDER:
        count = plan.value + trd.quality_value(entry, ev.THUNDER, spec.quality)
        stream = trd.Stream(ev.next_hits(stream.events, count, events.trials * events.hit_p), stream.basis + f"; the next {count} landed hits each strike")
    rate = trd.triggers(stream, plan)
    parts, notes = own.parts() if own else _parts(entry, spec, events, spec.level)
    parts = fed or parts
    if not rate:
        return TriggeredResult(spec.effect, spec.level, plan.as_dict(), stream.events, stream.basis, Fraction(0), Fraction(0), Fraction(0),
                               Fraction(0), Fraction(0), parts, declared, notes + ("never triggered",))
    declared = declared or any(trd.stat_value(entry["parts"], s, spec.level) is not None for s in (*ev.SCALED, *ev.UNSCALED, ev.IGNITES))
    notes += (f"not covered yet: {ev.GAPS[spec.effect]}",) if spec.effect in ev.GAPS else ()
    chase = trd.stat_value(entry["parts"], ev.CHASE, spec.level)
    if chase:
        notes += (f"inferred: the target stays in it for all its hits, and it chases enemies for its first {chase / 1000:g} s only",)
    dps = hit_sum = damage_sum = everyone = Fraction(0)
    ailments = []
    counted = {"strength": int(events.probe["totals"]["Str"]), "intelligence": int(events.probe["totals"]["Int"]),
               **{k: v for k, v in dict(source.spirit_inputs).items() if k == "tribute"}}
    pools = {k: Fraction(events.probe["totals"][k]) * Fraction(str(scenario.pool_share.get(k, 1))) for k in ("Life", "Mana")}
    pin_s = events.pin()["duration_s"] if rule.event == "pin" else None
    gaps = ()
    for part, share in parts:
        hits, limit, basis = own.hits(part) if own else trd.hits_per_trigger(entry, spec.level, part, rows=stats, counts=counted, pin_s=pin_s,
                                                  granting=(snapshot["supports"][support],) if support else ())
        if spec.hits is not None:
            hits, basis = Fraction(str(spec.hits)), "declared hits per trigger"
        dealing = rate if limit is None else min(rate, limit)
        if dealing < rate:
            notes += (f"limit reached: {float(limit):.4g} triggers per second deal damage",)
        conditions = frozenset(source.conditions) | (trd.TRIGGERED_WORDS if "Spell" in types and spec.effect not in gr.UNTYPED else frozenset())
        landing = dealing * share * hits
        if not landing:  # shorter than the time to its first hit
            notes += (basis,)
            continue
        ignite, said = event_score.ash_ignite(scorer, entry, spec, part, source, scenario, enemy, stats, dealing * share)
        if ignite:  # it deals no hit
            ailments.append(ignite)
            notes += said + event_score.unread_supports(scorer, spec)
            if spec.hits is not None:
                notes += ("declared hits per trigger add nothing: only the strongest Ignite counts",)
            if scenario.delivery is not None:
                everyone += ignite[1]
                notes += (OTHER_TARGETS,)
            continue
        fixed, said = event_score.unscaled(scorer, entry, spec, part, scenario, enemy)
        notes += said
        if spec.effect in ev.ONLY_UNSCALED:
            dps, hit_sum, damage_sum = dps + landing * fixed, hit_sum + share * hits, damage_sum + share * fixed
            everyone += landing * fixed
            notes += event_score.unread_supports(scorer, spec)
            if scenario.delivery is not None:
                notes += (OTHER_TARGETS,)
            continue
        notes += tuple(f"not covered yet: {what}" for stat, what in ev.NOT_READ.items() if trd.stat_value((entry["parts"][part - 1],), stat, spec.level))
        base = own.base(part) if own else trd.own_damage(entry, spec.level, part, event_score.pools(entry, part, spec.level, scenario, spec.effect, pools))
        ranged = weapon_score.own_range(scorer, spec.effect, part, spec.level)
        if ranged and ranged == base:
            base = ()  # the standard mode reads the same range itself, by the rule that holds for every attack (`weapon_needs`)
        built = replace(source, skill=spec.effect, skill_level=spec.level, supports=tuple(spec.supports), part=own.scored(part) if own else part, charges=None,
                        conditions=conditions, extra_more=tuple(source.extra_more) + _final_damage(entry, spec, scenario, events.probe["totals"]["Armour"]) + (own.more() if own else ()),
                        base_damage=base,
                        level_final=final or source.level_final, always_hit=bool(trd.stat_value((entry["parts"][part - 1], entry["parts"][0]), trd.ALWAYS_HIT, spec.level)),
                        speed_pct=100, recovery_pct=100, stored_add=0, hands=source.hands if attack else (),
                        triggered_us=max(int(Fraction(10 ** 6) / landing), 1))
        for stat, (pool, _) in trd.POOL_DAMAGE.items():
            if pool in pools and trd.stat_value((entry["parts"][part - 1],), stat, spec.level):
                notes += (f"{float(pools[pool]):g} {pool} at each trigger (share declared, full by default); what it consumes is not taken from the pool",)
        if "NonWeaponAttack" in types and not (built.base_damage or ranged):
            raise ValueError(f"{spec.effect}: its base damage is not in the client's stat sets")
        if own and own.rule.ignites:
            ignite, said = own.ignite(built, enemy, dealing * share)
            ailments.append(ignite)
            notes += said + ((OTHER_TARGETS,) if scenario.delivery is not None else ())
            everyone += ignite[1]
            continue
        out = scorer._score(built, enemy)
        if out.status != "scored":
            raise ValueError(f"{spec.effect}: " + "; ".join(out.reasons))
        gaps += (out.not_covered,) if out.not_covered else ()
        if scenario.delivery is not None:
            got = scorer.score_delivery(built, enemy, scenario.delivery)
            if got.status != "scored":
                raise ValueError(f"{spec.effect}: delivery refused: " + "; ".join(got.reasons))
            everyone += landing * got.hits["total"] * (out.damage + fixed)
            landing *= got.hits["primary"]
            basis += f"; {float(got.hits['primary']):.4g} of them land on the primary target of the layout"
        if scenario.with_ailments:
            got = scorer.score_ailments(built, enemy, scenario.ailments or ailments_module.Scenario(enemy_level=scenario.enemy_level))
            if got.status != "scored":
                raise ValueError(f"{spec.effect}: ailments refused: " + "; ".join(got.reasons))
            ailments += [(n, x["dps"], x["max_stacks"]) for n, x in got.ailments.items()]
        dps += landing * (out.damage + fixed)
        hit_sum += share * hits
        damage_sum += share * (out.damage + fixed)
        notes += (basis,)
    notes += (tuple(own.notes) if own else ()) + tuple(named)
    ailments = strongest(ailments)
    return TriggeredResult(spec.effect, spec.level, plan.as_dict(), stream.events, stream.basis, rate, hit_sum, damage_sum, dps,
                           sum((x[1] for x in ailments), Fraction(0)), parts, declared, tuple(dict.fromkeys(notes)), ailments, None if scenario.delivery is None else everyone, gaps)


def _matching(snapshot, effect, support, source_types):
    """A support that grants an attack and a spell version triggers the one that matches the supported skill (client text)."""
    from ..combat.support_eligibility import matches
    sup = snapshot["supports"].get(support)
    if sup is None:
        raise ValueError(f"{support}: grants no triggered skill")
    if (sup["excluded"] and matches(sup["excluded"], source_types)) or (sup["allowed"] and not matches(sup["allowed"], source_types)):
        raise ValueError(f"{support} cannot support the source (the client's allowed and excluded types)")
    kinds = {("Attack" in snapshot["effects"][e]["types"]) for e, x in snapshot["effects"].items()
             if any(g["kind"] == "support" and g["id"] == support for g in x["grants"])}
    if len(kinds) == 2 and ("Attack" in snapshot["effects"][effect]["types"]) != ("Attack" in source_types):
        raise ValueError(f"{effect}: {support} triggers the version that matches the supported skill")


@folded
def score_triggered(scorer, snapshot, source: Build, skills, enemy: EnemyProfile, scenario: TriggeredScenario) -> TriggeredScore:
    """snapshot: `catalog.triggered_effects`, or None for the one the standard mode holds (`scorer.triggered`, heralds and event skills included).
    source: the Build whose skill causes the events. skills: `TriggeredSkill`s."""
    snapshot = scorer.triggered if snapshot is None else snapshot
    if snapshot is None:
        raise ValueError("score_triggered needs the triggered effects snapshot (the standard mode has it)")
    probe = {}
    community = scorer.score(source, enemy)
    base = scorer._score(source, enemy, probe) if community.status == "scored" else community
    if community.status == "scored" and (source.charges is not None or source.hands):
        return TriggeredScore(community, "refused", reasons=("not covered yet: a source with a charge method or two weapons",))
    if BY_TOTEM & set(scorer.replay.skill_tags(source.skill)):
        return TriggeredScore(community, "refused", reasons=("not covered yet: the hits and kills of a totem as events",))
    if base.status != "scored" or "breakdown" not in probe:
        return TriggeredScore(community, "refused", reasons=("community score refused",) + tuple(community.reasons))
    twice = sorted({s.effect for s in skills if sum(x.effect == s.effect for x in skills) > 1})
    if twice:
        return TriggeredScore(community, "refused", reasons=(f"listed more than once: {', '.join(twice)} (one skill, one cooldown)",))
    events = _Events(scorer, source, enemy, scenario, base, probe)
    stats = [tuple(r) for r in scorer.raw_stats(source)] + [(label, stat, value) for stat, value, label in scenario.events.stats]
    results, missed = [], []
    refused, said = granted_levels.reserved(scorer, source, skills, gr.HOLDERS, enemy)
    refused.update(granted_levels.together(scorer, source, skills))
    for spec in skills:  # one skill without a number does not take away the others' or the source's
        try:
            if spec.effect in refused:
                raise ValueError(f"{spec.effect}: {refused[spec.effect]}")
            results.append(_score_skill(scorer, snapshot, source, spec, enemy, scenario, events, stats, [said[spec.effect]] if spec.effect in said else ()))
        except ValueError as exc:
            missed.append(str(exc))
    if missed and not results:
        return TriggeredScore(community, "refused", reasons=tuple(missed))
    try:
        recent = trd.recent_uptime(r.rate for r in results if "Triggered" in snapshot["effects"][r.effect]["types"])  # a herald is no Triggered Skill
        source_dps = community.dps
        if recent and trd.RECENT_WORDS not in source.conditions:
            with_words = scorer._score(replace(source, conditions=frozenset(source.conditions) | {trd.RECENT_WORDS}), enemy)
            if with_words.status == "scored":
                source_dps = community.dps * (1 - recent) + with_words.dps * recent
    except ValueError as exc:
        return TriggeredScore(community, "refused", skills=tuple(results), reasons=(str(exc),))
    ailments = strongest(x for r in results for x in r.ailments)
    dps = sum((r.dps for r in results), Fraction(0)) + sum((x[1] for x in ailments), Fraction(0))
    return TriggeredScore(community, "scored", dps, source_dps + dps, source_dps, recent, tuple(results), tuple(f"not counted: {m}" for m in missed))
