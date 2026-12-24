"""Join pinned catalog inputs for an explicit base cast or attack scenario."""
from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import islice
from types import MappingProxyType

from ..domain.identity import content_hash
from . import charges as charges_module, client_build, open_skills as open_module, repeats as repeats_module
from .catalog_replay import Binding, Replay, _index, _isint
from .encounter import Action, simulate
from .events import DEFAULT_MAX_EVENTS, EventLimitExceeded
from .granted_rules import UNTYPED
from .periodic import UnsupportedEffect
from .timing import resolve

RULE = "base-timed-mana/1"


@dataclass(frozen=True)
class TimedRequest:
    action: Action
    level: int
    kind: str
    weapon_us: int = 0
    speed_pct: int = 100
    recovery_pct: int = 100
    drain_during_action: bool = False
    cost_mult: int = 1   # Eldritch Battery (#276): the Mana and ManaPerMinute components are paid this many times
    charges: object = None  # #298, opt-in: a combat.charges.ChargeMethod; needed by (and only valid for) a ConsumesCharges skill
    cost_pct: object = 100  # support catalog v4: the supports' cost multipliers as a percent (int or Fraction, above 0); 100 changes nothing
    stored_add: int = 0  # #353, opt-in: cooldown uses added to a skill that has a cooldown (`combat.skill_timing_mods`)
    triggered_us: int | None = None  # #329, opt-in: the time between two uses of a Triggered skill (`combat.triggered`)
    action_timing: object = None  # #353, opt-in: a combat.action_timing.Rules (the client's cooldown, stored uses and cost functions)
    cooldown: tuple = ()  # #379, opt-in: (ms, stored uses) a support gives to a skill without a cooldown
    min_us: int = 0  # #391, opt-in: the shortest time of a use, after speed
    extra_us: int = 0  # #391, opt-in: time each use adds that speed does not divide (its share of a crossbow reload)
    lasts_ms: int | None = None  # #391, opt-in: how long the object of the use lasts (`open_skills.Open.lasts`); None is the skill's base
    drain_pct: object = 100  # #391, standard mode: the attack speed the cost per second of a channel follows, in percent (`combat.repeats.cost_scales`)
    part: int = 1  # #391, standard mode: the stat set used; the rows of `combat.repeats` hold for the first


@dataclass(frozen=True)
class TimedBinding(Binding):
    duration_us: int = 0
    cooldown_us: int = 0
    stored_uses: int = 1
    charge_use: object = None  # combat.charges.ChargeUse when a charge method applied; duration_us then covers every strike
    strikes: int = 1
    wait_us: int = 0  # #391, opt-in: the shortest time between two uses that place an object; the player is free meanwhile
    use_us: int = 0  # #391, standard mode: the plain use time after speed, where a rule of `combat.repeats` sets duration_us; else 0
    channel_us: int = 0  # #391, standard mode: the part of duration_us before a channel is released; its cooldown starts then
    price: tuple = ()  # (base Mana cost, Eldritch Battery's times, the supports' percent, the action_timing rules) `amount` came from

    def plus_base(self, extra, doubled=False):
        """The use with `extra` more base Mana cost. The client adds it before the supports' multiplier (0x27cf400).
        doubled: Eldritch Battery is on, which a skill without a cost of its own does not know. A triggered use pays nothing."""
        if not extra or not self.price:
            return self
        base, times, pct, rules = self.price
        price = base + extra, 2 if doubled else times, pct, rules
        return replace(self, amount=_amount(*price), price=price)

    @property
    def period_us(self):
        """The time from one use to the next. With one stored use the cooldown of a channel starts at its release; more recharge one after another."""
        held = self.channel_us if self.cooldown_us and self.stored_uses == 1 else 0
        return max(self.duration_us, held + self.cooldown_us, self.wait_us)


@dataclass(frozen=True)
class TimedReport(Replay):
    timing_hash: str | None = None
    profile_hash: str | None = None


def _amount(base, times, pct, rules):
    """The Mana cost of a use. A percent other than 100 rounds down to a whole number (a model choice, see docs/specs/client-score.md)."""
    return int(base * times * Fraction(pct) / 100) if rules is None else rules.cost(base, None, times, pct)[0]


def _base_us(row, kind, weapon_us):
    return row["cast_us"] if kind == "cast" else 1000 * row["attack_time_raw"] or weapon_us


def _timing_index(costs, cost_hash, timing, expected_hash):
    if (not isinstance(timing, dict) or timing.get("schema") not in ("catalog.skill_timing/1", "catalog.skill_timing/2")
            or content_hash(timing) != expected_hash):
        raise ValueError("invalid or stale timing snapshot")
    if (timing.get("cost_snapshot_sha256") != cost_hash
            or not isinstance(costs.get("sources"), dict) or not costs["sources"]
            or timing.get("sources") != costs["sources"]):
        raise ValueError("cost and timing sources differ")
    levels = timing.get("levels")
    if not isinstance(levels, list) or content_hash(levels) != timing.get("levels_sha256"):
        raise ValueError("invalid timing level digest")
    expected = {(r["effect_id"], r["level"]): (r["effect_row"], r["level_row"])
                for r in costs["levels"]}
    index = {}
    for row in levels:
        if (not isinstance(row, dict) or not isinstance(row.get("effect_id"), str)
                or not _isint(row.get("level"), 1) or not _isint(row.get("effect_row"), 0)
                or not _isint(row.get("level_row"), 0)):
            raise ValueError("invalid timing identity")
        key = row["effect_id"], row["level"]
        if key in index or expected.get(key) != (row["effect_row"], row["level_row"]):
            raise ValueError("duplicate or misaligned timing row")
        index[key] = MappingProxyType(dict(row))
    if len(index) != len(expected):
        raise ValueError("incomplete timing snapshot")
    return MappingProxyType(index)


def _profiles(costs, snapshot, expected_hash):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") not in ("catalog.action_profiles/1", "catalog.action_profiles/2")
            or content_hash(snapshot) != expected_hash):
        raise ValueError("invalid or stale action profiles")
    sources = snapshot.get("sources")
    if not isinstance(sources, dict):
        raise ValueError("missing action sources")
    for key, value in costs["sources"].items():
        if key in ("files", "bundles"):
            other = sources.get(key)
            if (not isinstance(other, dict) or not isinstance(value, dict)
                    or any(other.get(k) != v for k, v in value.items())):
                raise ValueError("action inputs differ")
        elif value != sources.get(key):
            raise ValueError("action source mismatch")
    expected = {r["effect_id"]: r["effect_row"] for r in costs["links"] if not r["support"]}
    profiles = snapshot.get("profiles")
    if not isinstance(profiles, list):
        raise ValueError("missing action profiles")
    index = {}
    for row in profiles:
        if not isinstance(row, dict):
            raise ValueError("invalid action profile")
        eid = row.get("effect_id")
        tags = row.get("tags")
        if (not isinstance(eid, str) or eid in index or not _isint(row.get("effect_row"), 0)
                or expected.get(eid) != row["effect_row"] or not _isint(row.get("active_row"), 0)
                or not isinstance(row.get("active_id"), str) or not row["active_id"]
                or type(row.get("gem")) is not bool or type(row.get("manual")) is not bool
                or not isinstance(tags, list) or not all(isinstance(t, str) and t for t in tags)):
            raise ValueError("invalid or duplicate active skill")
        index[eid] = (row["gem"] and row["manual"], frozenset(tags))
    if len(index) != len(expected):
        raise ValueError("incomplete action profiles")
    return MappingProxyType(index)


_SPECIAL = {"Triggered", "InbuiltTrigger", "Instant", "NoAttackOrCastTime", "DynamicCooldown",
            "FixedCastTime", "HasReservation", "ConsumesCharges", "NonWeaponAttack",
            "TriggersOtherSkill", "TotemCastsAlone"}


# #333: a deployed child (the skill a totem or a trap uses) carries these types because its deployer triggers it.
TRIGGERS = frozenset({"Triggered", "Herald"})  # client types of a skill an event releases (a herald: its explosion)


def released(skill, tags):
    """Whether an event or another skill can release the skill: by its client types, or by `granted_rules.UNTYPED`."""
    return bool(TRIGGERS & tags) or skill in UNTYPED
_DEPLOYED = {"Triggered", "InbuiltTrigger", "TriggersOtherSkill", "TotemCastsAlone"}


class TimedReplay:
    def __init__(self, costs, cost_hash, timing, timing_hash, profiles, profile_hash):
        self._costs = _index(costs, cost_hash, allow_rate=True)
        self._timing = _timing_index(costs, cost_hash, timing, timing_hash)
        self._cost_hash = cost_hash
        self._timing_hash = timing_hash
        self._new = client_build.is_new(timing.get("sources"))
        self._profiles = _profiles(costs, profiles, profile_hash)
        self._profile_hash = profile_hash
        self._charges = None
        self.open_skills = None  # #391, opt-in: a combat.open_skills.Open (set by the damage replay)
        self.deployed = frozenset()  # #333, opt-in: effect ids of deployed children (see catalog.deployables)

    def timing_row(self, skill, level):
        """The timing row of an effect level (None for an unknown level)."""
        return self._timing.get((skill, level))

    def enable_charges(self, snapshot):
        """Opt in to charge-consuming skills (#298): `snapshot` is a validated catalog.skill_charges/1. A request still needs
        its own `charges` method; without one the skill is refused as before."""
        self._charges = snapshot

    def use_time_us(self, skill, level, kind, weapon_us=0, speed_pct=100, recovery_pct=100):
        """(duration_us, cooldown_us, stored uses) of a use of the skill level from the client timing row, with no activation rule
        checked: the use time of a skill the timed replay refuses (a NonWeaponAttack such as Dreamer's Wrath). Refused for an unknown level."""
        row = self._timing.get((skill, level))
        if row is None:
            raise ValueError("no timing row for this skill level")
        if self.open_skills is not None and skill in self.open_skills.repeats:  # as in `_bind`: no other skill shares its cooldown
            row = {**row, "cooldown_group_raw": open_module.OWN_GROUP}
        return resolve(row, kind, weapon_us, speed_pct, recovery_pct)

    def base_us(self, skill, level, kind, weapon_us=0):
        """The use time of the skill level before every speed modifier, the gem's own too."""
        return _base_us(self._timing[skill, level], kind, weapon_us)

    def pays_mana(self, skill, level):
        """True when the skill level has a Mana or ManaPerMinute cost (False for an unknown level)."""
        cost = self._costs.get((skill, level))
        return not isinstance(cost, str) and cost is not None and bool(cost.amount or cost.rate_per_minute)

    def _bind(self, request):
        if not isinstance(request, TimedRequest) or not isinstance(request.action, Action):
            raise ValueError("expected TimedRequest with Action")
        a = request.action
        if not _isint(request.level, 1) or not isinstance(a.skill, str):
            raise ValueError("invalid effect or level")
        for value in (a.duration_us, a.cooldown_us, a.cost, a.mana_per_minute):
            if type(value) is not int or value != 0:
                raise ValueError("manual timing and cost overrides are excluded")
        if type(a.stored_uses) is not int or a.stored_uses != 1:
            raise ValueError("manual stored uses are excluded")
        if request.triggered_us is not None:
            return self._bind_triggered(request)
        key = a.skill, request.level
        cost = self._costs.get(key, "missing skill level")
        opened = None if a.skill in self.deployed else self.open_skills
        if opened is not None and cost == open_module.NO_COST and a.skill in opened.free:
            cost = Binding(a.skill, request.level, self._timing[key]["level_row"], 0, None)  # the client's cost list is empty
        if isinstance(cost, str):
            raise ValueError(cost)
        manual, tags = self._profiles[a.skill]
        special = tags & _SPECIAL
        if a.skill in self.deployed:
            # a deployed child is used by its totem or trap, not cast from a gem slot: its own timing and cost apply
            manual, special = True, special - _DEPLOYED
        elif opened is not None and opened.hands is not None and opened.hands.own(a.skill, request.part):
            special = special - {"NonWeaponAttack"}  # what it hits with is known (`weapon_needs`)
        elif opened is not None and a.skill in opened.ammo:
            manual = True  # the ammunition skill is the one a player uses; it puts the shot in place of the basic attack
        use = None
        if request.charges is not None:
            if "ConsumesCharges" not in tags:
                raise ValueError("a charge method was given for a skill that does not consume charges")
            if a.secondary:
                raise ValueError("secondary hits are not modelled for a charge-consuming skill")
            special = special - {"ConsumesCharges"}
        elif opened is not None and a.skill in open_module.OPTIONAL_CHARGES:
            special = special - {"ConsumesCharges"}  # scored without the charge
        elif "ConsumesCharges" in tags:
            raise ValueError("the skill consumes charges: pass an explicit charge method (charges=ChargeMethod(...))")
        if not manual or special:
            raise ValueError("requires a manual gem without special timing or activation rules")
        if request.charges is not None:
            if opened is not None and open_module.FRENZY in tags:
                if self._charges is None:
                    raise ValueError("charge skills need a skill charges snapshot (enable_charges)")
                use = opened.frenzy(a.skill, request.level, request.charges, self._charges["character_maxima"])
            else:
                use = charges_module.plan(self._charges, a.skill, request.charges)
        if tags & {"Spell", "Attack"} != ({"Attack"} if request.kind == "attack" else {"Spell"}):
            raise ValueError("action kind does not match the client tags")
        repeats, plain_us, channel_us = None if opened is None else opened.repeat(a.skill, request.part), 0, 0
        if "Channel" in tags and cost.rate_per_minute is None and repeats is None:
            raise ValueError("channel duration is unresolved")
        if request.drain_during_action is not (cost.rate_per_minute is not None):
            raise ValueError("rate components require an explicit action-length drain")
        row = self._timing[key]
        if type(request.stored_add) is not int or request.stored_add < 0:
            raise ValueError("invalid added cooldown uses")
        if request.cooldown:
            if row["cooldown_us"] > 0:
                raise ValueError("a support gives a cooldown to a skill that has one")
            row = {**row, "cooldown_us": request.cooldown[0] * 1000, "stored_uses": request.cooldown[1]}
        if request.stored_add and row["cooldown_us"] > 0:
            row = {**row, "stored_uses": row["stored_uses"] + request.stored_add}
        if request.action_timing is not None:
            row = request.action_timing.row(row, self._new)
        if opened is not None and row["cooldown_group_raw"] != open_module.OWN_GROUP:
            row = {**row, "cooldown_group_raw": open_module.OWN_GROUP}  # one skill is used: no other shares its cooldown
        duration, cooldown, uses = resolve(row, request.kind, request.weapon_us, request.speed_pct, request.recovery_pct)
        duration, strikes = max(duration, request.min_us) + request.extra_us, 1
        if repeats is not None:
            base, plain_us = _base_us(row, request.kind, request.weapon_us), duration
            channel_us = repeats_module.channel_us(repeats, base, duration)
            strikes, duration = repeats_module.use(repeats, base, duration, cooldown, request.speed_pct)
        if type(request.cost_mult) is not int or request.cost_mult < 1:
            raise ValueError("invalid cost multiplier")
        pct = request.cost_pct
        if isinstance(pct, bool) or not isinstance(pct, (int, Fraction)) or pct <= 0:
            raise ValueError("invalid cost percent")
        price = cost.amount, request.cost_mult, pct, request.action_timing
        amount = _amount(*price)
        rate = None if cost.rate_per_minute is None else int(cost.rate_per_minute * request.cost_mult * Fraction(pct) / 100)
        if request.action_timing is not None:
            rate = request.action_timing.cost(cost.amount, cost.rate_per_minute, request.cost_mult, pct)[1]
        rate = rate if rate is None or request.drain_pct == 100 else int(rate * Fraction(request.drain_pct) / 100)
        damage, before = a.damage, a.before_mitigation
        strikes = strikes if use is None else use.strikes
        pulses, wait = None if opened is None else opened.pulses(a.skill, request.level, request.lasts_ms), 0
        if pulses is not None:
            strikes, wait = pulses
        elif opened is not None:  # a skill that is nothing but its delayed blast waits for the limit only when that is the longer time
            wait = opened.blast_wait_us(a.skill, request.level, request.lasts_ms, tags)
            wait = wait if wait > max(duration, cooldown) else 0
        if use is not None:
            duration = use.duration_us(duration)
        damage = damage * strikes
        before = None if before is None else before * strikes
        binding = TimedBinding(a.skill, request.level, cost.level_row, amount, rate, duration, cooldown, uses,
                               None if use is None else use.as_dict(), strikes, wait, plain_us, channel_us, price)
        drain = (rate or 0) * channel_us // duration if channel_us else rate or 0  # the action pays all its time: the same Mana for a use
        held = channel_us if cooldown and uses == 1 else 0
        bound = replace(a, duration_us=duration, cooldown_us=max(held + cooldown, wait), stored_uses=1 if wait > cooldown else uses,
                        cost=amount, mana_per_minute=drain, damage=damage, before_mitigation=before)
        return bound, binding

    def open_facts(self, skill, level):
        """(the cost row or why there is none, the cooldown group) of a skill level, as the opt-in of #391 needs them."""
        return self._costs.get((skill, level)), self._timing[skill, level]["cooldown_group_raw"]

    def _bind_triggered(self, request):
        """A Triggered skill (client type) at the rate of its trigger: one use every `triggered_us`, which already holds the cooldown.
        Nothing is cast (client text: a Triggered Skill occurs without an attack or cast time) and no cost is taken (model choice)."""
        a = request.action
        if not _isint(request.triggered_us, 1):
            raise ValueError("triggered_us must be a positive whole number of microseconds")
        if not released(a.skill, self._profiles[a.skill][1]):
            raise ValueError("a trigger period needs a skill of the client type Triggered")
        if request.charges is not None or a.secondary:
            raise ValueError("a triggered skill with a charge method or secondary hits is not modelled")
        return (replace(a, duration_us=request.triggered_us),
                TimedBinding(a.skill, request.level, self._timing[a.skill, request.level]["level_row"], 0, None, request.triggered_us, 0, 1))

    def run(self, actor, targets, requests, limit_us, *, max_events=DEFAULT_MAX_EVENTS):
        if not _isint(max_events, 1):
            raise ValueError("invalid event budget")
        actions, bindings, profiles = [], [], {}
        try:
            for i, req in enumerate(islice(requests, max_events + 1)):
                if i == max_events:
                    raise EventLimitExceeded("request count exceeds event budget")
                action, binding = self._bind(req)
                profile = (req.level, req.kind, action.cooldown_us, action.stored_uses)
                if profiles.setdefault(action.skill, profile) != profile:
                    raise ValueError("inconsistent skill profile")
                actions.append(action)
                bindings.append(binding)
        except ValueError as exc:
            return TimedReport("unsupported", (str(exc),), None, (), rule=RULE)
        try:
            result = simulate(actor, targets, actions, limit_us, max_events=max_events)
        except UnsupportedEffect as exc:
            return TimedReport("unsupported", (str(exc),), None, (), rule=RULE)
        return TimedReport("modeled", (), result, tuple(bindings), self._cost_hash,
                           RULE, self._timing_hash, self._profile_hash)
