"""The score of a build with the buffs it holds for a time, by stacks or by stages (#351, opt-in). See docs/specs/held-buffs.md.

`ClientScorer.score_held_buffs(build, enemy, scenario)`: the Archon buffs, the skills of `Build.buffs` that `combat.held_buffs` knows, and the
event supports. Every buff is an axis of states; the dps is the expectation over the joint states, less the time spent using the buffs. What a
buff gives the defences enters at its expected value and the survival is run once with it.

`score()` and every pinned digest are unchanged: this is a separate method that reads nothing in the default path.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..catalog.held_buffs import TYPE_OF
from ..catalog.hit_supports import _matches
from ..combat import ailments, aura_effects, curses, elemental, held_buffs as hb, incoming, skill_timing_mods as tm, stun
from ..domain.identity import content_hash
from ..combat import granted_buffs, guard_buffs, ramped_buffs
from . import gathered_buffs_score as gathered, guard_buffs_score, ramped_buffs_score, standing_buffs_score as standing
from .curse_warcry_score import _plain
from .mark_score import _more_crit

NOT_MODELLED = (
    "ailment and buildup bonuses of the Archon buffs, Pinnacle of Power and the Unbound buff",
    "Nature's Archon: overgrown plants, plant skill duration and plant limit; Archon of Undeath: command cooldowns, minion limit and revival",
    "Life Remnants: those of kills and Life above the maximum; Ghost Dance: Shrouds held when the fight starts; Scavenged Plating: Thorns",
    "Blood Sacrifice: Bleeding on every Attack hit, and Life lost to ailments and damage over time",
    "Archon of Chayula: the tornado and Withered on hit; movement speed and ailment immunity while affected by an Archon",
    "Attrition: Culling Strike; Time of Need: removal of curses and ailments; the skills Wind Dancer and Arctic Tomb trigger",
    "Charge Regulation: the charges it consumes (they are held as declared)",
    "Guard skills: what a use of Self Sacrifice takes and gives is spread over the time between two; Jade is gained and Stone Ward stores again once no "
    "Guard is left",
    "Demon Form: the Life it takes is spread evenly over a cycle; Barkskin: the mean of its stacks; Bastion of Light: its Consecrated Ground",
    "Leylines, Oaksworn Flame: where the ground is, beyond the declared share of time on it",
)
SPELL_KINDS = ("flame", "ice", "lightning", "elemental")
ELEMENT_ROW = {t: f"{t.capitalize()}Damage" for t in curses.ELEMENTS}


@dataclass(frozen=True)
class HeldBuffScore:
    """community: the `Score` of the build as declared, without what this score adds. dps: the expectation over the states, less the time
    spent using buffs. buffs: per buff what it does, its uptime and, when left out, why. states: (probability, dps of the state) pairs.
    survival: the survival of the build with the expected defences and recovery. mana: the extra cost of a use and the Mana per second.
    minion_dps: the declared minion damage with the Archon of Undeath. consumed: (source, stat, value) read from the build. skill_stats:
    (effect, stat) read from the buff skills and supports."""

    community: object
    status: str = "scored"
    dps: Fraction | None = None
    using_share: Fraction | None = None
    buffs: tuple = ()
    states: tuple = ()
    survival: dict = field(default_factory=dict)
    mana: dict = field(default_factory=dict)
    minion_dps: Fraction | None = None
    consumed: tuple = ()
    skill_stats: tuple = ()
    not_modelled: tuple = ()
    reasons: tuple = ()
    rule: str = ""
    digest: str = ""

    def as_dict(self):
        out = {k: _plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": "evaluation.held_buffs_score/1", **out, "community_digest": self.community.digest}


class _Model:
    """What the axes need to know of one build."""

    def __init__(self, scorer, build, enemy, scenario, community, probe):
        self.scorer, self.build, self.enemy, self.scenario, self.probe = scorer, build, enemy, scenario, probe
        self.community, self.snap = community, scorer.held_buffs
        self.raw = list(scorer.raw_stats(build)) + [tuple(r) for r in scenario.stats]
        self.tags = frozenset(scorer.replay.skill_tags(build.skill))
        self.spell, self.attack = "Spell" in self.tags, "Attack" in self.tags
        self.consumed, self.skill_stats, self.events = [], [], {}
        ranges, _, _, hit_pct, rate = probe["ailment_hit"]
        self.ranges = tuple(ranges)
        self.hits_per_s = Fraction(rate) * Fraction(hit_pct, 100)
        self.self_effect = aura_effects.effect_on_self(self.raw)[0]
        self.consumed += [r for r in self.raw if r[1] == aura_effects.EFFECT_ON_SELF and r[2]]
        totals = probe["totals"]
        self.max_mana = int(totals["Mana"])
        self.counts = {"strength": int(totals["Str"]), "intelligence": int(totals["Int"])}
        tribute = dict(build.spirit_inputs).get("tribute")
        if tribute is not None:
            self.counts["tribute"] = tribute
        self.held, self.maximum = dict(scenario.charges), {}
        for c in hb.CHARGES:
            self.maximum[c] = max(self.snap["charges"][c] + hb.total(self.raw, hb.MAX_CHARGES[c]), 0)
            if self.held.setdefault(c, self.maximum[c]) > self.maximum[c]:
                raise ValueError(f"{self.held[c]} {c} charges declared, the build holds at most {self.maximum[c]}")
        self.counts["endurance_charges"], self.counts["frenzy_charges"] = self.held["endurance"], self.held["frenzy"]
        self.mods = tm.read(self.raw, self.tags, self.attack, probe["flags"])
        self.extra_cost = 0

    def cost_per_use(self):
        bound = self.probe["bound"].plus_base(self.extra_cost, self.mods.get("doubled", False))
        return tm.cost(bound.amount, self.mods)["mana"]

    # -- events ------------------------------------------------------------------------------------------------------

    def event(self, name):
        """(Event, "") or (None, why): declared, else derived from the hits by the engine's own ailment and stun models."""
        if name not in self.events:
            self.events[name] = self._event(name)
        return self.events[name]

    def support_event(self, sid, name):
        """`event` for an event support. The build's own hits count only when the support can support the skill; else the event is one of another
        skill, and its rate has to be declared."""
        got = self.snap["supports"][sid]
        if _matches(got["allowed"], got["excluded"], self.tags, sid):
            return self.event(name)
        declared = [self.event(n)[0] for n in (("shock", "electrocute") if name == "shock_or_electrocute" else (name,)) if n in dict(self.scenario.events)]
        if declared:
            return max(declared, key=lambda e: e.rate), ""
        return None, "it cannot support this skill" + ("" if name == "mana" else ": declare the event's rate")

    def _event(self, name):
        declared = dict(self.scenario.events)
        if name in declared:
            rate = hb.exact(declared[name])
            return hb.Event(Fraction(1), rate, None, "declared"), ""
        if name == "shock_or_electrocute":
            got = [self.event(n) for n in ("shock", "electrocute")]
            found = [e for e, _ in got if e is not None and e.rate > 0]
            if not found:
                return None, "; ".join(why or "never" for _, why in got)
            return max(found, key=lambda e: e.rate), ""
        if name == "mana":
            cost = self.cost_per_use() * Fraction(self.probe["rate"])
            if not cost or not self.max_mana:
                return None, "the skill spends no Mana"
            return hb.Event(period_s=self.max_mana / cost, basis="Mana cost of the skill"), ""
        level, rarity = self.build.enemy_level, self.build.rarity.lower()
        try:
            if name in ("shock", "chill", "freeze", "electrocute"):
                got = self.scorer.score_elemental(self.build, self.enemy, elemental.Scenario(enemy_level=level, rarity=rarity))
                if got.status != "scored":
                    return None, "; ".join(got.reasons)
                for n, out in got.ailments.items():
                    if n in dict(self.scenario.events):
                        continue
                    if n == "shock":
                        e = hb.Event(hb.exact(out.get("applied_per_hit", 0)), self.hits_per_s, None, "elemental ailment model")
                    elif n == "chill":
                        e = hb.Event(Fraction(1 if out["applies"] else 0), self.hits_per_s, None, "elemental ailment model")
                    else:
                        cycle = out.get("cycle_s")
                        e = hb.Event(period_s=hb.exact(cycle), basis="elemental ailment model") if cycle else None
                    self.events[n] = (e, "" if e is not None else out.get("reason") or "the hits never build it up")
                return self.events[name]
            if name == "armour_broken":
                if self.scorer.debuffs is None:
                    return None, "it needs the debuffs snapshot or a declared rate (Scenario.events 'armour_broken')"
                got = self.scorer.score_debuffs(self.build, self.enemy)
                if got.status != "scored":
                    return None, "; ".join(got.reasons)
                out = got.debuffs.get("armour_break") or {}
                if not out.get("fill_s"):
                    return None, out.get("reason") or "the hits never Fully Break the armour"
                return hb.Event(period_s=hb.exact(out["fill_s"]) + hb.exact(out["broken_s"]), basis="debuff model"), ""
            if name == "heavy_stun":
                got = self.scorer.score_stun(self.build, self.enemy, stun.Scenario(enemy_level=level, rarity=rarity))
                if got.status != "scored":
                    return None, "; ".join(got.reasons)
                cycle = got.dealt["heavy_stun"].get("cycle_s")
                return (hb.Event(period_s=hb.exact(cycle), basis="stun model"), "") if cycle else (None, "the hits never Heavy Stun the enemy")
            if name == "ignite":
                got = self.scorer.score_ailments(self.build, self.enemy, ailments.Scenario(enemy_level=level))
                if got.status != "scored":
                    return None, "; ".join(got.reasons)
                chance = (got.ailments.get("ignite") or {}).get("chance_per_hit")
                return (hb.Event(hb.exact(chance), self.hits_per_s, None, "ailment model"), "") if chance else (None, "the hits do not Ignite")
        except ValueError as exc:
            return None, str(exc)
        return None, f"declare how often it happens (Scenario.events {name!r})"

    # -- helpers -----------------------------------------------------------------------------------------------------

    def mag(self, value, factor=1):
        return hb.scaled(value, self.self_effect * factor)

    def spread(self, mean, make):
        """States of an effect that is linear in its percent, from its mean percent."""
        return [(p, *make(v)) for p, v in hb.bracket(mean * self.self_effect)]

    def lasts(self, effect, ms, buff, kinds, increases=True):
        used = []
        out = hb.duration_s(ms, self.raw, kinds, self.counts, self.snap["buff_category"][buff], increases, used)
        self.consumed += used
        return out

    def cooldown_s(self, level, kinds):
        mods = tm.read(self.raw, frozenset(kinds), False, ())
        self.consumed += [r for r in mods["consumed"] if r[1] in tm.RECOVERY]
        return Fraction(level["cooldown_ms"], 1000) * 100 / tm.recovery_pct(mods)

    def repeat_s(self, ms, kinds, recovers=1):
        """Seconds between two events of a skill that repeats by itself; recovers: cooldown recovery reaches the interval (the skill's flag)."""
        mods = tm.read(self.raw, frozenset(kinds), False, ())
        used = [r for r in mods["consumed"] if r[1] in tm.RECOVERY] if recovers else []
        self.consumed += used
        out = Fraction(curses.half_away(ms * 100 / tm.recovery_pct(mods)) if recovers else ms, 1000)
        if out <= 0:
            raise ValueError("the client states no interval")
        return out

    def use_s(self, skill):
        """Seconds the player takes to use a buff skill: the client cast time over the cast speed increases; 0 for an instant one."""
        if "Instant" in skill["types"] or not skill["cast_ms"]:
            return Fraction(0)
        used = []
        speed = sum(hb.total(self.raw, s, used) for s in ("base_cast_speed_+%", "skill_speed_+%"))
        self.consumed += used
        return Fraction(curses.cast_us(skill["cast_ms"], speed), 10 ** 6)

    def refill_s(self, charge, count):
        rate = dict(self.scenario.charge_rates).get(charge)
        if rate is None:
            return Fraction(0)
        return None if rate == 0 else count / hb.exact(rate)

    def glory_s(self, need, per_event, event):
        """Seconds to gather Glory: the events come at most once per interval."""
        if event is None or event.rate <= 0 or per_event <= 0:
            return None
        return need / (per_event * min(event.rate, Fraction(1000, self.snap["rules"]["glory_interval_ms"])))


def _used_axis(m, name, skill, duration, ready_s, states, use=None):
    """Axis of a buff the player uses when it is ready; ready_s None: never."""
    use = m.use_s(skill) if use is None else use
    if ready_s is None:
        return hb.Axis(name, optional=True, report={"uptime": Fraction(0), "left_out": "it never becomes ready"})
    uptime, share = hb.use_cycle(duration, ready_s, use)
    return hb.Axis(name, [(uptime * p, rows, gain) for p, rows, gain in states] if uptime else [], [], share, True,
                   report={"uptime": uptime, "duration_s": duration, "ready_s": ready_s, "use_s": use})


def _skill_axis(m, effect, level, defence=(), supports=()):
    """The `Axis` of one buff skill, or None for the Archon of Chayula, which belongs to the Archon buffs."""
    skill = m.snap["skills"][effect]
    lv = skill["levels"].get(str(level))
    if lv is None:
        raise ValueError(f"{effect} has no level {level}")
    s, src = lv["stats"], f"buff:{effect}"
    names = hb.SKILL_READ[effect]
    lacking = [n for n in names if n not in s]
    if lacking:
        raise ValueError(f"{effect} level {level}: the client states no {lacking}")
    m.skill_stats += [(effect, n) for n in names]
    v = [s[n] for n in names]
    if effect in guard_buffs.SKILL_READ:
        return guard_buffs_score.axis(m, effect, skill, v)
    if effect in ramped_buffs.SKILL_READ:
        return ramped_buffs_score.axis(m, effect, skill, lv, v)
    if effect in standing.sb.SKILL_READ:
        return standing.axis(m, effect, skill, lv, v, defence)
    if effect in gathered.gb.SKILL_READ:
        return gathered.axis(m, effect, skill, lv, v, supports)
    if effect == "TrinityPlayer":
        gain, loss, more, delay, decay = v
        steps, counts = hb.trinity_steps(m.ranges, m.hits_per_s, gain, loss, delay, decay, m.snap["rules"]["affinity_maximum"])
        return hb.Axis(effect, m.spread(steps * more, lambda x: ([hb.row(src, names[2], "ElementalDamage", "MORE", x)], [])),
                       report={"mean_steps": steps, "mean_affinity": counts, "more_elemental": steps * more})
    if effect == "ElementalConfluxPlayer":
        third = Fraction(1, len(curses.ELEMENTS))
        return hb.Axis(effect, [(third, [hb.row(src, names[0], ELEMENT_ROW[t], "MORE", m.mag(v[0]))], []) for t in curses.ELEMENTS],
                       report={"uptime": 1, "more_of_one_element": m.mag(v[0])})
    if effect == "ChargeRegulationPlayer":
        rows = ([hb.row(src, names[0], "Speed", "INC", m.mag(v[0]))] if m.held["frenzy"] else []) + (
            [hb.row(src, names[1], "CritChance", "INC", m.mag(v[1]))] if m.held["power"] else [])
        defence = [hb.row(src, names[2], n, "MORE", m.mag(v[2])) for n in ("Armour", "Evasion", "EnergyShield")] if m.held["endurance"] else []
        return hb.Axis(effect, [(Fraction(1), rows, [])], defence, report={"uptime": 1, "charges": dict(m.held)})
    if effect in ("ArchmagePlayer", "PyromanticPactPlayer"):
        if not m.spell or "Channel" in m.tags:
            return hb.Axis(effect, report={"left_out": "the skill is not a non-channelling Spell"})
        pact = effect == "PyromanticPactPlayer"
        mana = m.max_mana * m.scenario.mana_percent // 100 if pact else m.max_mana
        double = 2 if pact and m.scenario.mana_percent >= m.snap["rules"]["high_mana_percent"] else 1
        cost = curses.half_away(double * m.max_mana * v[1] / 10000)
        m.extra_cost += cost
        gain = m.mag(double * v[0] * (mana // 100))
        return hb.Axis(effect, [(Fraction(1), [], [("DamageGainAsFire" if pact else "DamageGainAsLightning", gain)])] if gain else [],
                       report={"uptime": 1, "gain_percent": gain, "extra_mana_cost": cost})
    if effect == "AttritionPlayer":
        if m.build.rarity not in ("Rare", "Unique"):
            return hb.Axis(effect, report={"left_out": "the enemy is neither Rare nor Unique (Build.rarity)"})
        if not standing.near(m.scorer, m.build, m.raw, m.consumed):
            return hb.Axis(effect, report={"left_out": standing.OUTSIDE})
        mean = hb.attrition_mean(v[0], v[1], m.enemy.window_s)
        return hb.Axis(effect, m.spread(mean, lambda x: ([hb.row(src, names[0], "Damage", "MORE", x)], [])), report={"mean_more_damage": mean})
    if effect in ("WindDancerPlayer", "ArcticTombPlayer"):
        most, per = (v[0], v[1])
        ehit = m.probe["enemy_hit"]
        landing = incoming.taken_per_hit(m.probe["pools"], ehit, rules=m.scorer.rules)
        mean = hb.stage_mean(most, v[2], ehit.hit_rate * (1 - landing.evade_chance / 100))
        value = hb.scaled(mean * per, m.self_effect)
        return hb.Axis(effect, defence=[hb.row(src, names[1], "Evasion" if effect == "WindDancerPlayer" else "Armour", "MORE", value)] if value else [],
                       report={"mean_stages": mean, "more": value})
    if effect == "TimeOfNeedPlayer":
        every = m.repeat_s(v[0], skill["types"], v[2])
        return hb.Axis(effect, life_per_s=v[1] / every, report={"every_s": every, "life": v[1], "life_per_s": v[1] / every})
    if effect == "PinnacleOfPowerPlayer":
        charges = m.held["power"]
        refill = m.refill_s("power", charges)
        if charges < m.maximum["power"]:  # the skill's text: usable only at maximum Power Charges
            return hb.Axis(effect, report={"left_out": "it needs maximum Power Charges"})
        ready = None if refill is None or not charges else max(refill, m.cooldown_s(lv, skill["types"]))
        states = [(Fraction(1), [hb.row(src, names[1], "ElementalDamage", "MORE", m.mag(v[1] * charges))], [])]
        return _used_axis(m, effect, skill, m.lasts(effect, v[0], "elemental_power", skill["types"]), ready, states)
    if effect == "BlessingOfLunarisPlayer":
        used = []
        pct = m.mag(v[1], Fraction(max(100 + hb.total(m.raw, hb.WARCRY_EFFECT, used), 0), 100))
        m.consumed += used
        states = [(Fraction(1), [], [("DamageGainAsCold", pct)])] if m.spell and pct else [(Fraction(1), [], [])]
        return _used_axis(m, effect, skill, m.lasts(effect, v[0], "blessing_of_lunaris", skill["types"]), m.cooldown_s(lv, skill["types"]), states)
    if effect == "ChargedStaffPlayer":
        charges = m.held["power"]
        rows = [hb.row(src, names[1], "LightningMin", "BASE", m.mag(v[1] * charges), ("Attack",), ("Staff",)),
                hb.row(src, names[2], "LightningMax", "BASE", m.mag(v[2] * charges), ("Attack",), ("Staff",))]
        ready = m.refill_s("power", charges) if charges else None
        return _used_axis(m, effect, skill, m.lasts(effect, v[0] * charges, "charged_staff_stack", skill["types"]), ready, [(Fraction(1), rows, [])])
    duration = m.lasts(effect, v[0], {"ShockAndAwePlayer": "fulgurating_strikes", "UnboundAvatarPlayer": "ailment_bearer_buff"}[effect], skill["types"])
    if effect == "ShockAndAwePlayer":
        event, why = m.event("shock")
        gather = m.glory_s(v[1], Fraction(v[2], 100), event)
        rows = [hb.row(src, names[3], "LightningMin", "BASE", m.mag(v[3]), ("Attack",)), hb.row(src, names[4], "LightningMax", "BASE", m.mag(v[4]), ("Attack",))]
        axis = _used_axis(m, effect, skill, duration, None if gather is None else duration + gather, [(Fraction(1), rows, [])])
    else:  # Unbound Avatar: Unbound Fury from Elemental Ailments, gathered while the buff is off
        rate, why = Fraction(0), ""
        for name, each in m.snap["rules"]["unbound_fury"].items():
            event, reason = m.event(name)
            rate += each * event.rate if event is not None else 0
            why = why or reason
        gather = v[2] / rate if rate else None
        ready = None if gather is None else max(duration + gather, m.cooldown_s(lv, skill["types"]))
        axis = _used_axis(m, effect, skill, duration, ready, [(Fraction(1), [hb.row(src, names[1], "ElementalDamage", "MORE", m.mag(v[1]))], [])])
    if "left_out" in axis.report and why:
        axis.report["left_out"] = why
    return axis


def _support_axis(m, sid, level):
    """The `Axis` of one event support (choice 2)."""
    got = m.snap["supports"].get(sid)
    if got is None:
        raise ValueError(f"{sid}: not an event support of the held buffs snapshot")
    s = got["levels"].get(str(level))
    if s is None:
        raise ValueError(f"{sid} has no level {level}")
    src = f"support:{sid}"
    if sid == hb.SURGE:
        event, why = m.support_event(sid, "mana")
        if event is None or not m.spell:
            return hb.Axis(sid, report={"left_out": why or "only a Spell counts the Mana spent"})
        period = event.period_s * s[hb.SURGE_SHARE] / 100
        up = hb.event_uptime(m.lasts(sid, s[hb.SURGE_DURATION], "archon_fire", ()), hb.Event(period_s=period))
        m.skill_stats += [(sid, hb.SURGE_SHARE), (sid, hb.SURGE_DURATION)]
        speed = m.mag(m.snap["rules"]["arcane_surge"]["cast_speed"])
        return hb.Axis(sid, [(up, [hb.row(src, hb.SURGE_SHARE, "Speed", "INC", speed, ("Spell",))], [])], report={"uptime": up, "every_s": period})
    magnitude, dur, name, does, buff = hb.SUPPORT_RULES[sid]
    duration = m.lasts(sid, s[dur], buff, (), buff not in hb.NO_BUFF_INC)
    m.skill_stats += [(sid, x) for x in ((magnitude,) if isinstance(magnitude, str) else magnitude) + (dur,)]
    if buff == "ice_bite" and m.build.rarity == "Unique":
        duration *= Fraction(max(100 + s[hb.VS_UNIQUE], 0), 100)
        m.skill_stats.append((sid, hb.VS_UNIQUE))
    event, why = m.support_event(sid, name)
    up = hb.event_uptime(duration, event)
    report = {"uptime": up, "duration_s": duration, "event": name, "event_rate": event.rate if event else None,
              "basis": event.basis if event else "", **({"left_out": why or "it never happens"} if not up else {})}
    if not up:
        return hb.Axis(sid, report=report)
    if does == "spell_more":
        state = ([hb.row(src, magnitude, "Damage", "MORE", m.mag(s[magnitude]), ("Spell",))], [])
    elif does == "attack_fire":
        state = ([hb.row(src, st, n, "BASE", m.mag(s[st]), ("Attack",)) for st, n in zip(magnitude, ("FireMin", "FireMax"))], [])
    else:
        state = ([], [(does, m.mag(s[magnitude]))])
    return hb.Axis(sid, [(up, *state)], report=report)


def _archon_axis(m, kind, events, percent=None, gather=Fraction(0), source="", use=Fraction(0)):
    """The `Axis` of one Archon kind."""
    used = []
    cycle = hb.archon_cycle(m.snap, m.raw, kind, events, gather, used)
    data = m.snap["archon"]["kinds"].get(kind)
    up = cycle["uptime"]
    if kind in SPELL_KINDS and m.attack:
        up = Fraction(0)  # a non-instant Attack removes it at once (keyword text)
    factor = hb.archon_effect(m.raw, used)
    src, more = f"archon:{kind}", m.mag(data["percent"] if data else percent, factor)
    crit, resist = m.mag(hb.total(m.raw, hb.ARCHON_CRIT, used), factor), hb.total(m.raw, hb.ARCHON_RESIST, used)
    rows, gain, only = [], [], ()  # only: the damage types the Archon still lets Spells deal
    if kind in TYPE_OF:
        conversion = tuple(m.probe["breakdown"].conversion)
        gain = list(hb.conversion_to(conversion, data["type"]))
        rows.append(hb.row(src, "", ELEMENT_ROW[data["type"]], "MORE", more, ("Spell",)))
        only = (data["type"],)
    elif kind == "elemental":
        rows.append(hb.row(src, "", "ElementalDamage", "MORE", more, ("Spell",)))
        only = curses.ELEMENTS
    elif kind == "chayula":
        rows += [hb.row(src, hb.SKILL_READ["ArchonOfChayulaPlayer"][0], f"{t}Damage", "MORE", more) for t in ("Physical", "Chaos")]
    elif kind == "nature" and "Plant" in m.tags:
        rows.append(hb.row(src, "plant_skill_damage_+%", "Damage", "INC", more))
    if crit:
        rows.append(hb.row(src, hb.ARCHON_CRIT, "CritMultiplier", "INC", crit))
    m.consumed += used
    defence = []
    if resist and up:
        value = hb.scaled(resist, factor * m.self_effect * up)
        defence = [hb.row(src, hb.ARCHON_RESIST, f"{t.capitalize()}Resist", "BASE", value) for t in curses.ELEMENTS] if value else []
    share = Fraction(0)
    if use and up:
        share = min(use / (cycle["duration_s"] / up), Fraction(1))
    return hb.Axis(f"archon:{kind}", [(up, rows, gain)] if up else [], defence, share, True, only=tuple(only), minion_more=up * more if kind == "undeath" else Fraction(0),
                   report={**cycle, "uptime": up, "percent": more, "source": source})


def _archons(m, built, supports):
    """[Axis] of the Archon buffs the build can gain: they exclude each other, so the score takes the best one. Also what gave none."""
    out, left = [], []
    gains = [r for r in m.raw if r[1] in hb.GAINS and r[2] > 0]
    for sid, level in supports:
        got = m.snap["supports"].get(sid, {"levels": {}})["levels"].get(str(level), {})
        gains += [(f"support:{sid}", st, v) for st, v in got.items() if st in hb.GAINS and v > 0]
    events, why = [], []
    for source, stat, value in gains:
        name = hb.GAINS[stat]
        event, reason = m.support_event(source[8:], name) if source.startswith("support:") else m.event(name)
        if event is None:
            why.append(f"{stat}: {reason}")
            continue
        if event.period_s is None:
            chance = Fraction(min(value, 100), 100) if stat.endswith("%") and name == "ignite" else Fraction(1)
            event = replace(event, chance=event.chance * chance)
        events.append(event)
        (m.skill_stats.append((source[8:], stat)) if source.startswith("support:") else m.consumed.append((source, stat, value)))
    declared = dict(m.scenario.events).get("archon")
    declared = None if declared is None else [hb.Event(Fraction(1), hb.exact(declared), None, "declared")]
    if m.scenario.archon == "elemental":  # one more source of the same Archon; without a rate it comes as soon as it can
        events = None if declared is None else [*events, *declared]
    if events is None or events:
        out.append(_archon_axis(m, "elemental", events, source="declared" if events is None else ", ".join(e.basis for e in events)))
    if why:
        left.append({"buff": "archon:elemental", "left_out": "; ".join(why)})
    for kind, stats in hb.PLAYER_GAINS.items():
        events = []
        for stat, name in stats.items():
            rows = [r for r in m.raw if r[1] == stat and r[2] > 0]
            if not rows:
                continue
            event, reason = m.event(name)
            if event is None:
                left.append({"buff": f"archon:{kind}", "left_out": reason})
                continue
            m.consumed += rows
            events.append(replace(event, chance=event.chance * Fraction(min(sum(r[2] for r in rows), 100), 100)))
        if m.scenario.archon == kind:
            events = None if declared is None else [*events, *declared]
        if events is None or events:
            out.append(_archon_axis(m, kind, events, source="declared" if events is None else ", ".join(e.basis for e in events)))
    if m.scenario.archon not in (None, "elemental", *hb.PLAYER_GAINS):
        out.append(_archon_axis(m, m.scenario.archon, declared, source="declared"))
    for b in built:
        if b.effect != "ArchonOfChayulaPlayer":
            continue
        skill = m.snap["skills"][b.effect]
        lv = skill["levels"].get(str(b.level))
        if lv is None:
            raise ValueError(f"{b.effect} has no level {b.level}")
        percent, need, share = (lv["stats"][n] for n in hb.SKILL_READ[b.effect])
        m.skill_stats += [(b.effect, n) for n in hb.SKILL_READ[b.effect]]
        chaos = any(t == "chaos" and hi > 0 for t, _, hi in m.ranges)
        power = m.snap["rules"]["power"][m.build.rarity.lower()]
        gather = m.glory_s(need, Fraction(power * share, 100), hb.Event(Fraction(1), m.hits_per_s) if chaos else None)
        if gather is None:
            left.append({"buff": b.effect, "left_out": "the hits deal no Chaos damage, so it gathers no Glory"})
            continue
        out.append(_archon_axis(m, "chayula", None, percent, gather, "Glory from Chaos hits", m.use_s(skill)))
    return out, left


def _joint(axes):
    """[(probability, rows, gain, only, Corrupted Blood per second)] over the independent axes; an axis' missing share is its off state. One axis
    at most limits the damage types: the Archon."""
    states = [(Fraction(1), (), (), (), Fraction(0))]
    for a in axes:
        off = 1 - sum((p for p, _, _ in a.states), Fraction(0))
        own = [(p, tuple(r), tuple(g), a.only, a.blood_per_s) for p, r, g in a.states if p] + ([(off, (), (), (), Fraction(0))] if off > 0 else [])
        states = [(p * q, r + r2, g + g2, o or o2, b + b2) for p, r, g, o, b in states for q, r2, g2, o2, b2 in own]
        if len(states) > hb.STATES_MAX:
            raise ValueError(f"more than {hb.STATES_MAX} joint states: leave some buffs out")
    return states


def _lives(score):
    """Seconds until the build dies in the survival timeline; endless when it does not."""
    s = score.survival
    if s["survives"]:
        return float("inf")
    line = (s.get("recovery") or {}).get("timeline") or {}
    return float(line.get("died_at_s") or s["time_to_death"])


def score_held_buffs(scorer, build, enemy, scenario=None):
    rule = scorer.rule + hb.SUFFIX
    if scorer.held_buffs is None:
        raise ValueError("score_held_buffs needs the held buffs snapshot (hashes={'held_buffs': ...})")
    scenario = scenario or hb.Scenario()
    if not isinstance(scenario, hb.Scenario):
        raise TypeError("scenario must be a combat.held_buffs.Scenario")
    whole_build = build
    placed = tuple(b for b in build.buffs if b.effect in gathered.gb.PLACED)  # no buff skills in the client, so the buff layer has none of them
    if placed:
        build = replace(build, buffs=tuple(b for b in build.buffs if b not in placed))
    probe = {}
    community = scorer._score(build, enemy, probe)

    def refuse(*why):
        return HeldBuffScore(community, "refused", reasons=tuple(why), rule=rule)

    if community.status != "scored":
        return refuse("community score refused", *community.reasons)
    if "pools" not in probe:
        return refuse("held buffs: a build with several hands is not modelled")
    if hb.ARCHON_CONDITION in {" ".join(str(c).lower().split()) for c in build.conditions}:
        return refuse("held buffs: the build declares the Archon condition, and this model derives how long an Archon is held")
    built = [b for b in (*build.buffs, *placed) if b.effect in hb.SKILL_READ]  # the others hand their stats over in `granted_buffs`
    if len({b.effect for b in placed}) < len(placed):
        return refuse("held buffs: a Sigil is in Build.buffs twice")
    supports = [k for k in dict.fromkeys((*map(tuple, build.supports), *map(tuple, scenario.supports))) if k[0] in scorer.held_buffs["supports"]]
    unknown = sorted({k[0] for k in map(tuple, scenario.supports)} - {k[0] for k in supports})
    if unknown:
        return refuse(f"held buffs: not an event support of the snapshot: {unknown}")
    tiers = [re.sub(r"(Two|Three|Four|Five)$", "", k[0]) for k in supports]  # tiers of one support give the same buff
    if len({k[0] for k in map(tuple, scenario.supports)}) != len(scenario.supports) or len(set(tiers)) != len(tiers):
        return refuse("held buffs: the same support twice")
    cache = {}

    def dps_of(axes):
        out, states = Fraction(0), []
        points = sum((a.crit_points for a in axes), Fraction(0))
        for p, rows, gain, only, blood in _joint(axes):
            key = (tuple(tuple(sorted(r.items(), key=lambda kv: kv[0])) for r in rows), gain, only, points)
            if key not in cache:
                b = build if not rows and not gain and not only else replace(
                    build, extra_rows=tuple(build.extra_rows) + rows, extra_gain=tuple(build.extra_gain) + gain, only_types=only)
                if points:
                    cache[key] = _more_crit(lambda b2, seen: scorer._score(b2, enemy, seen), b, points)
                else:
                    got = community if b is build else scorer._score(b, enemy)
                    if got.status != "scored":
                        raise ValueError("a state was not scored: " + "; ".join(got.reasons))
                    cache[key] = got.dps
            value = cache[key] + standing.sb.doubled(cache[key], blood)
            out += p * value
            states.append((p, value))
        share = min(sum((a.use_share for a in axes), Fraction(0)), Fraction(1))
        return out * (1 - share), share, states

    try:
        for b in built:
            if b.uptime is not None or b.rate is not None or b.stacks is not None or b.collect is not None:
                raise ValueError(f"{b.effect}: this model derives how long the buff is held; a declared uptime, rate or count is refused")
        m = _Model(scorer, build, enemy, scenario, community, probe)
        m.whole_build = whole_build  # with the Sigils: their gems count
        costly = ("ArchmagePlayer", "PyromanticPactPlayer")  # first: they raise the Mana cost the Mana events read
        order = sorted((b for b in built if b.effect != "ArchonOfChayulaPlayer"), key=lambda b: b.effect not in costly)
        ghost = [b for b in order if b.effect == standing.sb.GHOST]  # last: it reads the Evasion the other buffs give, and moves no damage
        rites = [b for b in order if b.effect == gathered.gb.RITE]  # after it: it raises no damage and shares its Limit with Sigil of Power
        axes = [_skill_axis(m, b.effect, b.level, supports=b.supports) for b in order if b not in ghost and b not in rites]
        axes += [_support_axis(m, sid, level) for sid, level in supports if sid in hb.SUPPORT_RULES or sid == hb.SURGE]
        archons, left = _archons(m, built, supports)
        best = dps_of(axes)
        dropped = True
        while dropped:  # a use that costs more than it gives is not made (choice 3)
            dropped = False
            for a in [x for x in axes if x.optional and x.states]:
                without = dps_of([x for x in axes if x is not a])
                if without[0] > best[0]:
                    left.append({"buff": a.name, **a.report, "left_out": "using it lowers the damage per second"})
                    axes, best, dropped = [x for x in axes if x is not a], without, True
                    break
        minions = hb.exact(scenario.minion_dps)
        chosen, value = None, best[0] + minions
        for a in archons:
            got = dps_of([*axes, a])
            total = got[0] + minions * (1 + a.minion_more / 100)
            if total > value or total == value and chosen is None and a.states and total >= best[0] + minions:
                chosen, value, best_with = a, total, got
        for a in archons:
            if a is not chosen:
                left.append({"buff": a.name, **a.report, "left_out": "another Archon gives more" if chosen else "it lowers the damage per second"})
        if chosen is not None:
            axes, best = [*axes, chosen], best_with
        dps, share, states = best
        defence = [r for a in axes for r in a.defence]
        axes += [_skill_axis(m, b.effect, b.level, defence) for b in ghost]

        def survival_of(some):
            """The score with what the axes give the defences and the recovery: the scorer's own survival timeline takes both, whichever recovery
            model is loaded."""
            rows = tuple(r for a in some for r in a.defence)
            life, shield = (sum((getattr(a, n) for a in some), Fraction(0)) for n in ("life_per_s", "energy_shield_per_s"))
            guard, stats, counts = (tuple(x for a in some for x in getattr(a, n)) for n in ("guard", "stats", "counts"))
            if not (rows or life or shield or guard or stats or counts):
                return community
            got = scorer._score(replace(build, extra_defence_rows=tuple(build.extra_defence_rows) + rows,
                                        extra_guard=tuple(build.extra_guard) + guard, extra_stats=tuple(build.extra_stats) + stats,
                                        counts={**dict(build.counts), **{k: min(n, dict(build.counts).get(k, n)) for k, n in counts}},
                                        extra_life_per_s=build.extra_life_per_s + float(life),
                                        extra_energy_shield_per_s=build.extra_energy_shield_per_s + float(shield)), enemy)
            if got.status != "scored":
                raise ValueError("the defences were not scored: " + "; ".join(got.reasons))
            return got

        def worth(some):
            """(the damage dealt in the fight, up to the death, the seconds lived)."""
            lives = _lives(survival_of(some))
            return dps_of(some)[0] * hb.exact(min(lives, float(enemy.window_s))), lives

        changed = True
        while changed:  # a buff that moves the time of death is used when it serves best, and not when the build deals less damage in the fight with it
            changed = False
            for a in [x for x in axes if x.defensive]:
                others = [x for x in axes if x is not a]
                top, use = worth(axes), a
                sets = [(dps_of(x)[0], n, x, other) for n, other in enumerate((*a.choices, None)) for x in ([*others, *([other] if other else [])],)]
                for most, _, some, other in sorted(sets, key=lambda x: (-x[0], x[1])):
                    if most * hb.exact(float(enemy.window_s)) < top[0]:
                        break  # not even to the end of the fight do these deal as much
                    got = worth(some)
                    if got > top:
                        top, use = got, other
                if use is not a:
                    changed = True
                    if use is None:
                        left.append({"buff": a.name, **a.report, "left_out": "the build deals no more damage in the fight with it: it costs more than it gives"})
                        axes = others
                    else:
                        use.choices = (a, *(x for x in a.choices if x is not use))
                        axes = [use if x is a else x for x in axes]
                    dps, share, states = dps_of(axes)
        for b in rites:
            axes, added, out_of_use = gathered.rite(b, axes, lambda b: _skill_axis(m, b.effect, b.level, supports=b.supports))
            left += [out_of_use] if out_of_use else []
            if added:
                dps, share, states = dps_of(axes)
        with_defence = survival_of(axes)
    except ValueError as exc:
        return refuse(str(exc))
    survival = dict(with_defence.survival)
    mana = {}
    if m.extra_cost:
        rate = Fraction(probe["rate"])
        per_use = m.cost_per_use()
        mana = {"extra_base_cost": m.extra_cost, "cost_per_use": per_use, "cost_per_second": per_use * rate}
        if "mana" in community.survival:
            gain = community.survival["mana"]["gain"]
            mana.update(gain_per_second=gain, sustains=float(per_use * rate) <= gain)
    own = {r[0] for r in m.raw}
    out = HeldBuffScore(community, "scored", dps, share, tuple({"buff": a.name, **a.report} for a in axes) + tuple(left),
                        tuple(states), survival, mana, minions * (1 + (chosen.minion_more if chosen else 0) / 100) if minions else None,
                        tuple(sorted({r for r in m.consumed if r[0] in own}, key=str)), tuple(sorted(set(m.skill_stats))), NOT_MODELLED, (), rule)
    return replace(out, digest=content_hash(out.as_dict()))
