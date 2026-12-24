"""The calls of `ClientScorer` into the opt-in recovery model (`combat.sustain`, #332, #352, #354)."""
from __future__ import annotations

from dataclasses import replace

from ..catalog.sustain import ALL_CORRUPTED, CHANNELLING, COMPLEMENT, FLASK_GLOBAL, NONE_CORRUPTED, SOCKETS, STATIC, VOCAB
from ..catalog.leech import VAMPIRIC
from ..combat import flasks as flask_module
from ..combat import guard_buffs, incoming, player_line, sustain
from . import guard_buffs_score

COST_EVENT_MANA, COST_EVENT_S = 2000, 2  # the recharge start by Mana spent: Mana per event, least seconds between events
CORPSE_EVENT_S = 3  # seconds between the corpses consumed


def raw_rows(scorer, build):
    """[(source, stat id, value)] of the nodes, worn items, jewels and socketed cores."""
    rows = list(scorer.raw_stats(build))
    soc = getattr(scorer.gear, "socketables", None)
    if soc is not None:
        for item in build.items:
            for core in item.get("soul_cores", ()):
                if core in soc.cores and item.get("base_id") in soc.bases:
                    for row in soc.rows_for(core, [soc.bases[item["base_id"]]]):
                        rows += [(f"soul_core:{item['slot']}:{core}", s, v) for s, v in row["stats"]]
    return rows


def static_counts(scorer, build, attributes):
    """f(wording, source) for the counts the build fixes: filled sockets of the item, corrupted items, Strength."""
    worn = list(build.items)
    corrupted = sum(1 for i in worn if i.get("corrupted"))
    soc = getattr(scorer.gear, "socketables", None)

    def count(wording, source):
        if wording == NONE_CORRUPTED:
            return 1 if not corrupted else 0
        if wording == ALL_CORRUPTED:
            return 1 if worn and corrupted == len(worn) else 0
        if wording == CHANNELLING:
            return 1 if "Channel" in scorer.replay.skill_tags(build.skill) else 0
        if wording == SOCKETS:
            slot = source.split(":")[1] if source.startswith("item:") else None
            item = next((i for i in worn if i.get("slot") == slot), None)
            cores = item.get("soul_cores", ()) if item else ()
            return sum(1 for c in cores if soc is not None and c in soc.cores and soc.cores[c]["type"] in ("Rune", "SoulCore"))
        return int((attributes or {}).get("Str", 0)) // 4
    return count


def flask_report(scorer, build, scenario, raw):
    """The flask report of the build with the wider flask stats. The attributes are not known here: no flask stat counts them."""
    conditions, rows = set(build.conditions), list(raw_rows(scorer, build))
    no_charms = any(s in sustain.NO_CHARMS and v for _, s, v in rows)
    if build.flask_active is True:  # the community method: the effects hold
        conditions |= flask_module.condition_words({"flasks": [{"kind": k} for k in (scorer.flasks.base(i.base)["kind"] for i in build.flasks)
                                                              if k != "charm" or not no_charms]})
    weight = sustain.weigher(conditions, build.counts, build.sustain, static_counts(scorer, build, None))
    return sustain.flask_report(scorer.flasks, tuple(build.flasks), scenario, rows, weight, scorer.sustain.rules,
                                build.sustain, scorer._empty_charm_slots(build, raw) or 0)


class Run:
    """One scoring call: the terms go into the leech report (`raw`, `kill_rate`, `adjust`), then `finish` runs the timeline."""

    def __init__(self, scorer, build, attributes, flask_rep, conditions):
        self.scorer, self.build, self.flask_rep = scorer, build, flask_rep
        self.raw = raw_rows(scorer, build)
        weight = sustain.weigher(conditions, build.counts, build.sustain, static_counts(scorer, build, attributes))
        self.terms = sustain.terms(self.raw, weight)
        self.kill_rate = scorer.leech_scenario.kill_rate if build.sustain is None else build.sustain.kill_rate

    def adjust(self, uses_per_s):
        """The `leech.report(adjust=)` of the build, with the share of vampiric strikes. uses_per_s: of every hand together."""
        share = sustain.vampiric_share(self.terms.vampiric, "Strike" in self.scorer.replay.skill_tags(self.build.skill), uses_per_s)
        amount = self.scorer.leech["constants"].get(VAMPIRIC)
        if share and amount is None:
            raise ValueError("a vampiric strike needs a catalog.leech/2 snapshot")
        return sustain.adjust(self.terms, share, amount or 0)

    def event_rates(self, rate, bound, crit_pct, skill_tags):
        kill = self.kill_rate
        uses = float(rate)
        out = {"kill": kill, "crit_kill": kill * float(crit_pct) / 100, "corpse_3s": min(kill, 1 / CORPSE_EVENT_S), "use": uses,
               "cast": uses if "Spell" in skill_tags else 0.0}
        mana = 0.0 if getattr(bound, "resource", "mana") == "life" else float(bound.amount or 0)
        out["mana_2000"] = min(uses * mana / COST_EVENT_MANA, 1 / COST_EVENT_S)
        if self.build.sustain is not None:
            out = {**dict(self.build.sustain.events), **out}
        if self.flask_rep is not None:
            used = self.flask_rep["rates"]["uses_per_s"]
            out.update(use_flask=used["flask"], use_life_flask=used["life"], use_mana_flask=used["mana"], use_charm=used["charm"])
        return out

    def finish(self, rep, rates, d, pools, hit, window_s, rate, bound, crit_pct, skill_tags, flags, paid=None):
        """(timeline or None, report). `rates` holds the leech model's rates plus the flask recovery; it is updated in place. paid: the
        `combat.paid_pools.Paid` of the skill, which only the timeline gets."""
        flask = self.flask_rep["sustain"] if self.flask_rep is not None else None
        scenario = self.build.flask_scenario
        maxima = {"life": float(d["Life"]), "mana": float(d["Mana"]), "energy_shield": float(d["EnergyShield"])}
        active = None if self.build.sustain is not None else self.build.flask_active  # the averaged survival: each effect at its own uptime
        met = incoming.taken_per_hit(pools, hit, rules=self.scorer.rules) if hit.hit_rate else None
        events = self.event_rates(rate, bound, crit_pct, skill_tags)
        events["block"] = hit.hit_rate * (1 - met.evade_chance / 100) * met.block_chance / 100 if met else 0.0
        given = dict(rates)
        barrier = guard_buffs_score.aegis(self.scorer, self.build, d, self.raw)

        def run(pools, hit, rules, window_s, met=None, player=None):
            """(plan, timeline or None, report). met: the `sustain.Met` of `score_block`, whose blocks replace those of the pools."""
            plan, report = sustain.plan(self.terms, rep, given, maxima, pools.armour, self.scorer.sustain.rules, self.scorer.leech["regen"],
                                        events if met is None else {**events, "block": met.blocks_per_s}, flask, active, flags,
                                        getattr(scenario, "monster_power", 1.0))
            if barrier is not None:
                plan = replace(plan, aegis=barrier)
                report.update(aegis=list(barrier), aegis_assumes=guard_buffs.AEGIS_ORDER)
            player = self.build.extra_player if player is None else player
            if player:
                plan = replace(plan, uses=tuple(x for x in player if isinstance(x, player_line.Use)), stacks=next((x for x in player if isinstance(x, player_line.Stacks)), None))
            tl = sustain.survives(pools, hit, rules, window_s, plan if paid is None else paid.plan(plan), met) if hit.hit_rate else None
            if tl is not None:
                report["recouped"] = tl["recouped"]
                report["mana_left"] = tl["mana_left"]
                if "done" in tl:
                    report["uses"] = [[plan.uses[i].name, *x] for i, *x in tl["done"]]
            report["recharge_per_s"], report["recharge_delay_s"] = plan.recharge, plan.delay_s
            return plan, tl, report
        self.again = lambda *a, player=None: run(*a, player=player)[1:]
        plan, tl, report = run(pools, hit, self.scorer.rules, window_s)
        rates.update(life=plan.life, mana=plan.mana, energy_shield=plan.energy_shield)
        return tl, report


def charge_sources(flask_rep):
    """(((charge type, event, chance, label), ...), {event: per second}) of the charges flasks and charms give on use."""
    sources, events = [], {}
    for kind, slot, n, per_s in flask_rep.get("sustain", {}).get("charges", ()):
        name = f"use_flask_slot_{slot}"
        events[name] = per_s
        sources += [(kind, name, 100, f"flask or charm {slot} on use")] * n
    return tuple(sources), events


def average(scorer, build, enemy, scenario, flask_rep, flask_events, evaluate, streams, own_flask_scenario=False):
    """The survival with every conditional recovery stat weighted by its uptime, kills at the scenario's (or derived) rate. evaluate(wording,
    scenario) -> Condition or None; streams: the event rates of `uptime.trigger_rates`; own_flask_scenario: the caller declared the flask
    scenario, whose kill rate then stays."""
    from ..combat import uptime as up
    kill = float(scenario.kill_rate)
    events = {k: float(s.events) for k, s in streams.items() if s.events}
    if flask_rep is not None and not own_flask_scenario and build.flask_scenario.kill_rate != kill:
        build = replace(build, flask_scenario=replace(build.flask_scenario, kill_rate=kill))
    ctx = sustain.Context((), kill, tuple(sorted(events.items())))
    stats = raw_rows(scorer, build)
    wordings = sorted({t[s][2] for t in (VOCAB, FLASK_GLOBAL) for _, s, _ in stats if s in t} - {""} - set(STATIC))
    shown = {}
    for _ in range(2 if flask_rep is not None else 1):  # the flasks' own uptimes feed the conditions, which feed the flasks once more
        if flask_rep is not None:
            flask_rep = scorer._flask_report(replace(build, sustain=ctx))
            f_events, f_declared = flask_module.uptime_inputs(flask_rep)
            changed = {k: v for k, v in f_events.items() if scenario.events.get(k) == flask_events.get(k)}
            scenario = replace(scenario, events={**scenario.events, **changed}, declared={**scenario.declared, **f_declared})
            flask_events = {**flask_events, **changed}
        weights = {}
        for w in wordings:
            ask = COMPLEMENT.get(w, w)
            cond = evaluate(ask, scenario)
            if cond is None:  # no path evaluates it: the build's declared value stays
                weights[w] = 1.0 if w in build.conditions else 0.0
                shown[w] = {"weight": weights[w], "basis": "declared"}
                continue
            value = cond.uptime if cond.uptime is not None else cond.detail.get("count", cond.detail.get("average_charges", 0))
            weights[w] = float(value) if ask == w else 1.0 - float(value)
            shown[w] = {"weight": up.sig(weights[w]), "basis": cond.basis}
        ctx = sustain.Context(tuple(sorted(weights.items())), kill, tuple(sorted(events.items())))
    active = build.flask_active if flask_rep is None else {"flask": flask_rep["uptime"]["any"], "charm": flask_rep["uptime"]["charm"]}
    out = scorer._score(replace(build, sustain=ctx, flask_active=active), enemy)
    return {"weights": shown, "kill_rate": up.sig(kill), "average_survival": out.survival if out.status == "scored" else None,
            "reasons": list(out.reasons)}
