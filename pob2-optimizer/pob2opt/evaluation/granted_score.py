"""What the triggered skill score takes from `combat.granted_rules` (#329): the trigger rate, the stat sets, the base damage and the Ignite of
the skills another skill of the build releases. Called by `evaluation.triggered_score`. See docs/specs/granted-skills.md."""
from __future__ import annotations

import math
from dataclasses import replace
from fractions import Fraction

from ..catalog.granted_effects import OWNERS
from ..combat import ailments as ailments_module, curses, empowered_uses, event_rules as ev, granted_rules as gr, skill_timing_mods as timing_mods, triggered as trd, warcries
from . import event_score


def use(scorer, snapshot, spec, entry, stats, scenario, events, mods):
    """The `Granted` of a skill with a rule here, else None."""
    return Granted(scorer, snapshot, spec, entry, stats, scenario, events, mods) if spec.effect in gr.RULES else None


class Granted:
    def __init__(self, scorer, snapshot, spec, entry, stats, scenario, events, mods):
        self.scorer, self.spec, self.entry, self.stats, self.scenario, self.events = scorer, spec, entry, stats, scenario, events
        self.rule = rule = gr.RULES[spec.effect]
        self.owner = snapshot.get("owners", {}).get(OWNERS.get(spec.effect), entry)
        self.notes = [f"inferred: {x}" for x in rule.assumes] + [f"not covered yet: {x}" for x in rule.gaps]
        source = events.source.skill
        if spec.level not in entry["levels"]:
            raise ValueError(f"{spec.effect}: no gem level {spec.level}")
        if rule.source and source not in rule.source:
            raise ValueError(f"{spec.effect}: released by {' or '.join(rule.source)} only, the source is {source}")
        if rule.weapons and self._main_hand() not in rule.weapons:
            raise ValueError(f"{spec.effect}: released by attacks with a {' or '.join(rule.weapons)} only")
        if source in rule.bars:
            raise ValueError(f"{spec.effect}: not released by {source} itself")
        self.plan = self._plan(mods)

    def _main_hand(self):
        base = next((i["base_id"] for i in self.events.source.items if i.get("slot") == "Weapon 1"), None)
        return self.scorer.replay.weapon_class(base) if base else None

    def _total(self):
        """{stat: sum over the build} for the limits."""
        out = {}
        for _, stat, value in self.stats:
            out[stat] = out.get(stat, 0) + value
        return out

    def _creatures(self, stat):
        most = gr.creature_limit(self._value(stat), self._total(), self.owner["types"])
        if not most:
            raise ValueError(f"{self.spec.effect}: the build cannot have these creatures")
        return most

    def _value(self, stat, entry=None):
        """A stat of the skill or of the one that releases it, with the quality of its gem."""
        for e in (self.entry, self.owner) if entry is None else (entry,):
            got = trd.stat_value(e["parts"], stat, self.spec.level)
            if got is not None:
                return got + trd.quality_value(e, stat, self.spec.quality)
        raise ValueError(f"{self.spec.effect}: no {stat} at level {self.spec.level}")

    def _sum(self, stat):
        return sum(v for _, s, v in self.stats if s == stat)

    def _lasts(self, extra_ms=0):
        """The duration of the owner's effect in milliseconds, with the build's modifiers."""
        return curses.skill_duration_ms(self._value(gr.DURATION, self.owner) + extra_ms, self.stats, types=self.owner["types"])[0]

    def _amount(self, name, most=None):
        """A declared amount, or its default; the skill stores no more than `most`."""
        default = gr.AMOUNTS.get(name)
        if name not in self.scenario.amounts and default is not None:
            self.notes.append(f"{name}: {default} (default, declare it with TriggeredScenario.amounts)")
            return Fraction(default)
        value = event_score.amount(self.scenario, name, self.spec.effect)
        if most is not None and value > most:
            self.notes.append(f"{name}: at most {most}, {float(value):g} are declared")
            return Fraction(most)
        return value

    def _plan(self, mods):
        spec, rule = self.spec, self.rule
        ms, uses = self.entry["cooldown"].get(str(spec.level), (0, 0))
        recovery = 100 + mods["recovery_increase"] + trd.quality_value(self.entry, trd.RECOVERY_QUALITY, spec.quality)
        if recovery <= 0:
            raise ValueError("cooldown recovery must stay above zero")
        cooldown, uses = (trd._tick(ms, recovery), max(uses, 1) + mods["uses_added"]) if ms else (0, 1)
        interval = stage = None
        if rule.event == "interval":
            if spec.effect == "WalkingCalamityMeteorPlayer":
                interval = self._value(gr.METEOR) * self._value(gr.LARGE) * 1000
            else:
                interval = gr.interval_us(self._value(gr.INTERVAL), self._sum(gr.FREQUENCY) + trd.quality_value(self.owner, gr.FREQUENCY, spec.quality))
        elif spec.effect == "ArcticArmourPlayer":
            stage = self._value(gr.ARMOUR_STAGE), self._value(gr.ARMOUR_STAGES)
        elif spec.effect == "BriarpatchPlayer":
            cooldown = self._value(gr.PATCH_EVERY) * 1000
        stat = rule.read[0] if rule.read else rule.event
        value = self._value(stat) if rule.read and rule.event != "ice_coating" else 1
        return trd.Plan(spec.effect, spec.level, stat, "skill", value, ev.Rule(rule.event, needs=rule.needs, rarity=rule.rarity, other=rule.other), rule.chance, cooldown, uses, interval, None, stage)

    def _share(self):
        """(the share of the time or of the events that counts, how it is known, declared)"""
        if not self.rule.share:
            return Fraction(1), "", False
        name, default = self.rule.share
        if name in self.scenario.state_uptime:
            got = Fraction(str(self.scenario.state_uptime[name]))
            if not 0 <= got <= 1:
                raise ValueError(f"the share of {name!r} must be between 0 and 1")
            return got, f" x declared {name} share {float(got):.4g}", True
        if self.spec.effect == "ArcticArmourPlayer":  # a declared kind of enemy hit decides it
            kind = getattr(self.events.enemy.hit, "source", "")
            if kind:
                return Fraction(int(kind == "strike")), f" x the enemy's hits are declared as {kind}", False
        if self.rule.count:
            got, basis = self._empowered()
            self.notes.append(f"{name}: {basis} (default, declare it with TriggeredScenario.state_uptime)")
            return got, f" x {name} {float(got):.4g} (Empowered attacks over those made until its cooldown ends)", True
        if default is None:
            extra = 0
            if self.spec.effect == "WolfLunarBlessingBeamAttackPlayer":
                extra = int(event_score.amount(self.scenario, "rage", self.spec.effect) * self._value(gr.PER_RAGE)) if "rage" in self.scenario.amounts else 0
                self.notes.append(f"the buff is {extra / 1000:g} s longer for the Rage spent on it (TriggeredScenario.amounts['rage'], default none)")
            lasts, ms = self._lasts(extra), self.owner["cooldown"].get(str(self.spec.level), (0, 0))[0]
            mods = timing_mods.read(self.stats, frozenset(self.owner["types"]), False, self.events.probe["flags"])
            got = gr.buff_share(lasts, trd._tick(ms, max(100 + mods["recovery_increase"], 1)) if ms else 0)
            self.notes.append(f"{name}: used whenever it is back (TriggeredScenario.state_uptime)")
            return got, f" x {name} {float(got):.4g} (duration over cooldown)", True
        note = f"{name}: {float(default):g} of the time (default, declare it with TriggeredScenario.state_uptime)"
        self.notes += [note] if note not in self.notes else []
        return default, f" x {name} {float(default):g} (default)", True

    def _empowered(self):
        """(the share of the source's uses a skill Empowers that is used whenever it is back, in words)"""
        def own(stat):
            return trd.stat_value(self.owner["parts"], stat, self.spec.level) or 0
        ms, stored = self.owner["cooldown"].get(str(self.spec.level), (0, 1))
        if self.rule.count == warcries.PER_X:
            power = Fraction(str(self.scenario.amounts["warcry_power"])) if "warcry_power" in self.scenario.amounts else gr.POWER[self.scenario.rarity]
            if power < 0:
                raise ValueError("the amount 'warcry_power' must not be negative")
            p100, _ = warcries.scaled_power(int(power * 100), self.stats)
            counts, _, _ = warcries.empowered({s: own(s) for s in (warcries.PER_X, warcries.CAP, warcries.MINIMUM, warcries.SKILL_EMPOWERS)}, self.stats, p100)
            cooldown, _, _ = warcries.cooldown_us(ms, stored, self.stats)
            said = f"the Power near it is {float(power):g}" + ("" if "warcry_power" in self.scenario.amounts else ", the scored enemy alone (TriggeredScenario.amounts['warcry_power'])") + ", "
        else:
            mods = timing_mods.read(self.stats, frozenset(self.owner["types"]), False, self.events.probe["flags"])
            counts, said = ((own(self.rule.count), Fraction(1)),), ""
            cooldown = trd._tick(ms, max(100 + mods["recovery_increase"], 1)) if ms else 0
        made = self.events.uses * cooldown / 10 ** 6
        attacks = empowered_uses.mean(empowered_uses.attacks(counts, self._sum(warcries.KEEP), max(math.ceil(made), 1)))
        return gr.empowered_share(attacks, cooldown, self.events.uses), f"{said}{float(attacks):.4g} Empowered attacks per {cooldown / 10 ** 6:.4g} s, used whenever it is back"

    def stream(self):
        """(Stream of the releases before the chance of the plan, declared)."""
        ev_, event = self.events, self.rule.event
        landed, spec = ev_.trials * ev_.hit_p, self.spec
        share, why, declared = self._share()
        if event == "ignited":
            got = None if "ignited" in self.scenario.state_uptime else ev_.ailment("ignite")
            if "ignited" in self.scenario.state_uptime:
                rate, basis, declared = Fraction(str(self.scenario.state_uptime["ignited"])) * 10 ** 6 / gr.VOLATILE_US, "declared ignited share, a hit every 0.5 s", True
            elif not got:
                rate, basis = Fraction(0), "the source's hits never Ignite the target"
            else:
                lasts = Fraction(got["duration_s"])
                each = lasts * 10 ** 6 // gr.VOLATILE_US
                rate, basis = gr.ignites(landed, got["chance_per_hit"], lasts) * each, f"{each} hits per Ignite of {float(lasts):.4g} s, the next Ignite after it ends"
            out = trd.Stream(rate, basis)
        elif event == "contact":
            out = trd.Stream(gr.CONTACT, "the target stands in it", gr.CONTACT, Fraction(1))
        elif event == "ice_coating":
            coats = landed if ev_.source.skill == "ShatteringPalmPlayer" else None
            if coats is None:
                (out, _), declared = ev_.stream(self.plan), True
                coats = out.events
            broken = Fraction(ev_.base.dps) / self._value(gr.THRESHOLD, self.owner)
            out = trd.Stream(min(coats, broken), "coatings of the target, at most as many as the source's dps can shatter")
        elif event == "spirits":
            new = ev_.uses if spec.effect == "SpiritsOfSoleraiSpell" else landed * share
            limit = self._creatures(gr.SOLERAI) if spec.effect == "SpiritsOfSoleraiSpell" else 1
            number = gr.held_at_once(new, Fraction(self._lasts(), 1000), limit)
            out = trd.Stream(number * 1000 / self.entry["cast_ms"], f"{float(number):.4g} spirits at once{why}, one cast every {self.entry['cast_ms'] / 1000:g} s")
            share, why = Fraction(1), ""
        elif event == "bolts":
            ms, uses = self.owner["cooldown"][str(spec.level)]
            mods = timing_mods.read(self.stats, frozenset(self.owner["types"]), False, ev_.probe["flags"])
            made = trd.held(trd.Stream(landed, ""), trd._tick(ms, max(100 + mods["recovery_increase"], 1)), uses + mods["uses_added"])
            out = trd.Stream(gr.bolts(made, self._creatures(gr.BOLTS), self._value(gr.ATTACKS), Fraction(self.entry["cast_ms"], 1000)), f"{float(made):.4g} new Living Lightnings per second")
            self.plan = replace(self.plan, cooldown_us=0, uses=1)  # its cooldown is that of one creature
        elif event == "spell_use" and "Spell" in ev_.types:
            out = trd.Stream(ev_.uses, "use rate of the source", ev_.uses, Fraction(1))
        else:
            out, by = ev_.stream(self.plan)
            declared = declared or by
            if (self.rule.source or self.rule.once) and event != "use":  # each release needs a use of the source
                out = trd.Stream(min(out.events, ev_.uses), out.basis + ", at most the use rate of the source")
        if spec.effect == "TriggeredArcticTombPlayer":
            rate, self.stages = gr.tomb(out.events, Fraction(self._value(gr.TOMB_STAGE), 1000), self._value(gr.TOMB_STAGES))
            out = trd.Stream(rate, f"{out.basis}; those that find a stage, {float(self.stages):.4g} stages each")
        if spec.effect == "TriggeredWindDancerPlayer":
            rate, self.stages = gr.tomb(out.events, Fraction(self._value(gr.WIND_STAGE), 1000), self._value(gr.WIND_STAGES))
            out = trd.Stream(rate, f"{out.basis}; those that find a stage, {float(self.stages):.4g} stages each")
        if self.rule.amount == "shades":
            helmet = any(i.get("slot") == "Helmet" for i in ev_.source.items)
            many = self._amount("shades", gr.shade_limit(self._total(), ev_.types, helmet))
            out, declared = trd.Stream(out.events * many, f"{out.basis} x {float(many):g} Shades"), True
        if self.plan.cooldown_us:  # choice 4
            out = trd.Stream(out.events, out.basis)
        return out.thinned(share, why), declared or bool(self.rule.amount)

    def parts(self):
        """(((stat set, 1), ...), notes): a release uses each of them."""
        if self.spec.part is None:
            return tuple((p, Fraction(1)) for p, _ in self.rule.parts), ()
        if self.spec.part not in dict(self.rule.parts):
            raise ValueError(f"{self.spec.effect}: not covered yet: stat set {self.spec.part}")
        return ((self.spec.part, Fraction(1)),), ("stat set chosen by the caller",)

    def hits(self, part):
        """(hits of a stat set on the target per release, None, basis)"""
        n = dict(self.rule.parts)[part]
        n = Fraction(self._value(n) if isinstance(n, str) else n)
        return n, None, f"stat set {part}: {n} {'hit' if n == 1 else 'hits'} per release"

    def scored(self, part):
        """The stat set whose crit chance and area a set takes: a set that adds its damage to the first one's has those of the first."""
        return 1 if str(part) in self.entry.get("added", ()) else part

    def base(self, part):
        """The base damage of a stat set that is no spell or weapon range ((type, low, high), ...), or () for one that is."""
        effect = self.spec.effect
        if effect == "TriggeredArcticTombPlayer":
            low, high = (int(self._value(s) * self.stages) for s in (gr.TOMB_LOW, gr.TOMB_HIGH))
            return (("cold", max(low, 1), max(high, 1)),)
        if effect == "SerpentBearerNovaPlayer":
            return self._whole("physical", self._amount("venom", self._value(gr.VENOM_CAP)))
        if effect == "BriarpatchPlayer":
            return self._whole("physical", self._amount("briarpatch_stored", self._value(gr.STORED_CAP)))
        if effect == "TriggeredBurningRunesPlayer":
            return self._whole("fire", Fraction(self.events.probe["totals"]["Mana"]) * self._value(gr.OF_MANA) / 100)
        added = self.entry.get("added", {}).get(str(part))
        if added:
            return tuple((kind, *(r[str(self.spec.level)] for r in ends)) for kind, ends in added.items())
        for kind in ("physical", "fire"):
            low, high = (trd.stat_value((self.entry["parts"][part - 1],), s.format(kind), self.spec.level) for s in gr.SECONDARY)
            if high:
                return ((kind, low, high),)
        return trd.own_damage(self.entry, self.spec.level, part)

    def _whole(self, kind, value):
        value = int(value)
        if value <= 0:
            raise ValueError(f"{self.spec.effect}: it has no damage to deal")
        return ((kind, value, value),)

    def more(self):
        """The final damage multipliers only these skills have ((percent, None), ...)."""
        if self.spec.effect == "HarbingerOfMadnessPlayer":
            return ((self._value(gr.PER_POWER) * gr.POWER[self.scenario.rarity], None),)
        if self.spec.effect == "TriggeredWindDancerPlayer":
            return ((self._value(gr.WIND_DAMAGE) * self.stages, None),)
        return ()

    def ignite(self, built, enemy, rate):
        """The ailment row of a skill that only Ignites "as though dealing" its damage, and notes. The build's damage modifiers of the skill and
        those of the Ignite apply, and it does not crit (inferred)."""
        if self.scorer.ailments is None:
            raise ValueError(f"{self.spec.effect}: its Ignite needs the ailments snapshot (ailments=)")
        probe, scenario = {}, self.scenario
        out = self.scorer._score(built, enemy, probe)
        if out.status != "scored":
            raise ValueError(f"{self.spec.effect}: " + "; ".join(out.reasons))
        settings = scenario.ailments or ailments_module.Scenario(enemy_level=scenario.enemy_level)
        share = Fraction(1)
        if self.rule.event == "contact":  # the Ignite is up while the target stands in it
            share, _, _ = self._share()
        rows = [*self.scorer.raw_stats(built), *(tuple(r) for r in settings.stats)]
        inp = ailments_module.read_stats(self.scorer.ailments, rows, False, False, frozenset(settings.conditions), False)
        inp.chance["ignite"], inp.chance_inc, inp.chance_inc_own["ignite"], inp.chance_more["ignite"] = Fraction(100), 0, 0, Fraction(1)
        ranges = tuple(r for r in probe["ailment_hit"][0] if r[0] == "fire")
        if self.rule.event == "contact":
            rate, ranges = gr.CONTACT, tuple((t, (lo + hi) / 2, (lo + hi) / 2) for t, lo, hi in ranges)
        got = ailments_module.ailment("ignite", self.scorer.ailments, inp, ailments_module.HitInput(ranges, Fraction(1), Fraction(0), Fraction(1), rate), settings, enemy.enemy, self.scorer.rules)
        return ("ignite", got["dps"] * share, got.get("max_stacks")), (f"Ignites as {float(sum(lo + hi for _, lo, hi in ranges)) / 2:.6g} fire damage",)
