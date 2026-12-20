"""Whole-build score from client data: expected damage per second, survival against an enemy hit, coverage.

A build is a class, a level, allocated nodes, worn items, a skill with its level and supports, campaign rewards and the
conditions and counts that hold. `ClientScorer.score(build, enemy)` runs the connected hit (typed-hit/7 rows, expected
hit with hit chance and crit), the timed action rate, `defences()` and `incoming.survival()` on one set of client
snapshots. Path of Building is not read. See docs/specs/client-score.md.

Coverage is applied / (applied + unapplied + refused + partial unread), counted once per modifier row or stat id over
both consumers (the hit and the defences). A build below the scorer's threshold is not ranked: `Score.ranked` is False and
`to_candidate` marks it unsupported for `chayula.frontier`. Everything is deterministic and carries the snapshot hashes.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..catalog import armour_bases, class_base, client_constants, gear, monster_stats
from ..catalog import passives as passives_catalog
from ..catalog.passives import DEFENCE_NAMES
from ..combat import charges as charges_module, incoming, mana_model, modifiers
from ..combat.damage_replay import DamageReplay, HitRequest
from ..combat.defences import defences
from ..combat.encounter import Actor, Target
from ..combat.enemy_presets import EnemyPreset
from ..combat.mitigation import Enemy
from ..domain.identity import content_hash

RULE = "client-score/1"
# Opt-in coverage (`coverage="defence-read"`): a stat the hit refuses as item-local but the defences apply (local armour,
# evasion and energy shield on an armour piece) is not counted unread. The default rule counts it, as in the pinned parity.
RULE_DEFENCE_READ = "client-score/1+defence-read"
COVERAGES = {"rows": RULE, "defence-read": RULE_DEFENCE_READ}
THRESHOLD = Fraction(9, 10)  # declared default: a build below it is refused from ranking
MANA = 100_000  # the replay's actor has unlimited mana for a single skill: payment is not scored
WINDOW_US = 120_000_000
PIN_KEYS = ("cost", "timing", "profile", "damage", "passives", "gear", "conversions", "constants", "class_base",
            "armour", "monsters")
_RESIST = {"Fire": "fire", "Cold": "cold", "Lightning": "lightning", "Chaos": "chaos"}


@dataclass(frozen=True)
class Build:
    """class_name, level, skill (client effect id) and skill_level are required. nodes: graph ids; items: worn items as
    `catalog.gear.item_modifiers` takes them (slot, base_id, mods, quality); supports: ((effect id, level), ...);
    rewards: "all" (the client preset), None or reward ids; conditions, counts: as `HitRequest`."""

    class_name: str
    level: int
    skill: str
    skill_level: int
    nodes: tuple = ()
    items: tuple = ()
    supports: tuple = ()
    rewards: object = "all"
    conditions: frozenset = frozenset()
    counts: dict = field(default_factory=dict)
    part: int = 1
    resistance_penalty: int = -60
    jewels: tuple = ()  # jewels in allocated sockets as catalog.jewels.resolve takes them (needs a jewels snapshot)
    enemy_states: tuple = ()  # round 3: enemy states that hold ("Fully Broken Armour"); needs an enemy states snapshot
    choices: tuple = ()  # round 3: ((passive graph id, "Str" | "Dex" | "Int"), ...), the attribute of each "+5 to any Attribute" node
    ascendancy: str | None = None  # client ascendancy id ("Witch3b"); read only with passives="v3" (switchable node options)
    charges: object = None  # #298, opt-in: a combat.charges.ChargeMethod for a skill that consumes charges (needs the charges snapshot)
    distance: object = None  # support catalog v4: metres to the target, for supports whose damage scales with distance


@dataclass(frozen=True)
class EnemyProfile:
    """The enemy a build is scored against: the hit side (`Enemy`: armour, evasion, resistances), the enemy's hit on the
    player and the survival window in seconds. All explicit; `profile()` builds one from a client preset."""

    name: str
    enemy: Enemy
    hit: incoming.Hit
    window_s: float = 10.0


def profile(preset: EnemyPreset, shares, multiplier, *, window_s=10.0, **hit):
    """EnemyProfile of a client preset: shares and multiplier turn the level's damage into one hit (see EnemyPreset.hit)."""
    return EnemyProfile(preset.name, preset.enemy, preset.hit(shares, multiplier, **hit), window_s)


@dataclass(frozen=True)
class Score:
    status: str  # "scored" or "refused"
    reasons: tuple  # why refused, else why not ranked (coverage below the threshold)
    ranked: bool
    dps: Fraction | None = None  # expected damage per second: expected damage of one use x uses per second
    damage: Fraction | None = None  # expected damage of one use (hit chance and crit included)
    average_hit: Fraction | None = None  # expected damage of one hit that lands (damage / hit chance)
    rate: Fraction | None = None  # uses per second from the timed replay
    hit_pct: int | None = None
    survival: dict | None = None  # life, energy_shield, armour, evasion, resistances, ehp, total_hits, time_to_death, survives
    coverage: Fraction = Fraction(0)
    threshold: Fraction = THRESHOLD
    applied: tuple = ()
    unapplied: tuple = ()
    refused: tuple = ()
    partial: tuple = ()
    rule: str = ""
    pins: tuple = ()
    digest: str = ""
    charges: dict | None = None  # #298: the charge assumption and what a use consumes; left out of as_dict (and the digest) when None

    def as_dict(self):
        def plain(x):
            if isinstance(x, Fraction) or (isinstance(x, float) and x != x or x in (float("inf"), float("-inf"))):
                return str(x)
            if isinstance(x, dict):
                return {k: plain(v) for k, v in x.items()}
            if isinstance(x, (tuple, list)):
                return [plain(i) for i in x]
            return x
        return {k: plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "charges" or self.charges is not None}


def _sig(x, digits=12):
    """A float to `digits` significant digits. Python 3.12 sums floats with compensation and 3.10 does not, so the survival
    numbers of `incoming` differ in the last bit between interpreters; rounding keeps the digest and the ranking the same."""
    return float(f"{x:.{digits}g}") if x == x and x not in (float("inf"), float("-inf")) else x


def _unread(refused, partial):
    """Unread units: one per (source, stat id) of the refused and partial lists (partial stats are usually also refused)."""
    out = set()
    for entry in list(refused) + list(partial):
        source, stats = entry[0], entry[1]
        for stat in (stats.split(",") if isinstance(stats, str) else stats):
            out.add((source, stat))
    return out


def coverage_of(hit_lists, defence_lists, reward_ignored, defence_read=False):
    """(coverage, applied, unapplied, refused, partial, units): one unit per modifier row or per unread stat id.

    A row is applied when either consumer applied it. A row neither applied is unapplied with the hit's reason, and the
    defences' reason when it is a defence or attribute row. The defences' "not a defence stat" entries and the hit's
    "name not used by the hit" entries for defence rows are not failures of the other consumer and are dropped.
    A build with no row and no unread stat has nothing unread: coverage 1. defence_read (opt-in): a local armour stat
    (`gear._LOCAL_ARMOUR`) whose rows the defences applied is not an unread unit."""
    h_applied, h_unapplied, refused, partial = hit_lists
    d_applied, d_ignored, d_refused, d_partial = defence_lists
    applied = {tuple(r[:4]) for r in h_applied} | {tuple(r[:4]) for r in d_applied}
    why_defence = {}
    for source, name, reason in d_ignored:
        if reason != "not a defence stat":
            why_defence.setdefault((source, name), reason)
    unapplied = {}
    for src, name, kind, value, reason in h_unapplied:
        key = (src, name, kind, value)
        if key in applied:
            continue
        if name in DEFENCE_NAMES or name in class_base.ATTRIBUTES:
            reason = why_defence.get((src, name), reason if "not used by the hit" not in reason else "not applied")
        unapplied[key] = reason
    unapplied = sorted(k + (v,) for k, v in unapplied.items())
    unapplied += [(s, st, "", 0, why) for s, st, why in sorted(reward_ignored)]
    all_refused = sorted({tuple(r) for r in list(refused) + list(d_refused)})
    all_partial = sorted({(s, tuple(st)) for s, st in list(partial) + list(d_partial)})
    unread = _unread(all_refused, all_partial)
    if defence_read:
        unread = {(src, st) for src, st in unread if not (
            st in gear._LOCAL_ARMOUR
            and any((src, name, kind) == a[:3] for name, kind in gear._LOCAL_ARMOUR[st] for a in applied))}
    units = len(applied) + len(unapplied) + len(unread)
    return (Fraction(len(applied), units) if units else Fraction(1), tuple(sorted(applied)), tuple(unapplied),
            tuple(all_refused), tuple(all_partial), (len(applied), len(unapplied), len(unread)))


class ClientScorer:
    """Scores builds on one set of client snapshots. Build it once (a client capture takes seconds).

    replay: a DamageReplay with class base, passives, gear and conversions (typed-hit/5 or later). costs: its cost
    snapshot (which skill levels drain mana per minute). armour: armour_bases.load() index or None (armour pieces are then
    refused). pins: {name: snapshot hash}, recorded in every score. threshold: the coverage a build needs to be ranked."""

    def __init__(self, replay: DamageReplay, costs: dict, armour=None, pins=None, threshold=THRESHOLD, monsters=None,
                 snapshots=None, coverage="rows", mana=False, charges=None, tree="", mages_legacy=None):
        index, passives, gear, rules, weapon_rows = replay.inputs
        if index is None or passives is None or gear is None or replay.rule not in ("typed-hit/5", "typed-hit/6", "typed-hit/8"):
            raise ValueError("a whole-build score needs an engine with class base, passives and gear (typed-hit/5 or later)")
        if not isinstance(threshold, Fraction) or not 0 <= threshold <= 1:
            raise ValueError("threshold must be a Fraction in 0..1")
        self.replay, self.index, self.passives, self.gear = replay, index, passives, gear
        self.rules, self.weapons, self.armour, self.threshold = rules, weapon_rows, armour, threshold
        self.pins = tuple(sorted((pins or {}).items()))
        self.monsters, self.snapshots = monsters, snapshots
        if coverage not in COVERAGES:
            raise ValueError(f"unknown coverage {coverage!r}")
        if tree not in ("", "on-tree", "connected"):
            raise ValueError(f"unknown tree check {tree!r}")
        self.coverage_rule = coverage
        # The rule id names every opt-in that changes what a score means: the coverage rule and the v3 support wording.
        self.rule = (COVERAGES[coverage] + ("+support-wording" if getattr(replay, "support_wording", None) else "")
                     + ("+round3" if getattr(replay, "round3", False) else "") + ("+mana" if mana else "")
                     + ("+mages-legacy" if mages_legacy is not None else "")
                     + ("+quality" if getattr(replay, "item_quality", None) is not None else "")
                     + ("+options" if getattr(passives, "overrides", None) is not None else "")
                     + {"": "", "on-tree": "+tree", "connected": "+tree-connected"}[tree])
        # #303 (opt-in): "on-tree" refuses a build that allocates a node off the passive tree; "connected" also one not joined
        # to the class start. Needs the passives snapshot with the tree (catalog.passives/4).
        if tree and getattr(passives, "tree", None) is None:
            raise ValueError("a tree check needs the passives snapshot with the tree (catalog.passives/4)")
        self.tree = tree
        self.mana = bool(mana)
        # #298 (opt-in): the skill charges snapshot lets a build carry a charge method (`Build.charges`).
        self.charges = charges
        # (opt-in): the Mage's Legacy snapshot; `from_client` attaches it to the gear index of the replay it builds.
        self.mages_legacy = mages_legacy
        if charges is not None:
            replay.enable_charges(charges)
        if self.mana:
            replay.enable_mana()
        self._drain = {(r["effect_id"], r["level"]): any(c["type_id"] == "ManaPerMinute" for c in r["components"])
                       for r in costs["levels"]}

    def _refused(self, reasons, **extra):
        return Score("refused", tuple(reasons), False, threshold=self.threshold, rule=self.rule, pins=self.pins, **extra)

    def _finish(self, score):
        return Score(**{**score.__dict__, "digest": content_hash(Score(**{**score.__dict__, "digest": ""}).as_dict())})

    def _mana(self, build, d, b, bound, rate, mom, flags):
        """Mana pool, regeneration and sustain of the build (opt-in, `combat.mana_model`): reported, never a refusal."""
        got = modifiers.collect(self.passives, self.gear, self.weapons, tuple(build.nodes), tuple(build.items), scope="all",
                                jewels=tuple(build.jewels), jewel_index=self.replay.jewel_index,
                                **modifiers.options_of(self.passives, build.class_name, build.ascendancy))
        opts = modifiers.options_of(self.passives, build.class_name, build.ascendancy)
        raw = mana_model.raw_stats(self.passives, self.gear, tuple(build.nodes), tuple(build.items), **opts)
        attack = "Attack" in self.replay._tags[build.skill]
        out = mana_model.report(self.rules, d["Mana"], got.rows, raw, flags, paid=bound.amount,
                                drain_per_minute=bound.rate_per_minute or 0, rate=rate, attack=attack,
                                physical_per_use=dict(b.after).get("physical", Fraction(0)), hit_pct=b.hit_pct or 0,
                                conditions=build.conditions, counts=dict(build.counts))
        return {**{k: _sig(v) if isinstance(v, float) else v for k, v in out.items()}, "mind_over_matter": mom}

    def score(self, build: Build, enemy: EnemyProfile) -> Score:
        out = self._score(build, enemy)
        if build.charges is None:
            return out
        # The rule id names the opt-in, also on a refusal.
        return self._finish(replace(out, rule=out.rule + "+charges", digest=""))

    def _score(self, build: Build, enemy: EnemyProfile) -> Score:
        if not isinstance(build, Build) or not isinstance(enemy, EnemyProfile):
            raise TypeError("expected a Build and an EnemyProfile")
        counts = dict(build.counts)
        if build.charges is not None:
            # Charges are assumed present, so every "per Power Charge" row counts them; a different count is a contradiction.
            if counts.get(charges_module.COUNT, build.charges.charges) != build.charges.charges:
                return self._finish(self._refused(["charges: the build's count of Power Charges differs from the charge method"]))
            counts[charges_module.COUNT] = build.charges.charges
            if self.mana:
                return self._finish(self._refused(["mana: the mana report is not modelled with a charge method"]))
        if self.tree:
            try:
                passives_catalog.check_tree(self.passives, tuple(build.nodes), self.tree, build.class_name, build.ascendancy)
            except ValueError as exc:
                return self._finish(self._refused(["passives: " + str(exc)]))
        key = (build.skill, build.skill_level)
        request = HitRequest(0, build.skill, build.skill_level, "target", drain_during_action=self._drain.get(key, False),
                             supports=tuple(build.supports), enemy=enemy.enemy, part=build.part,
                             character=(build.class_name, build.level), nodes=tuple(build.nodes),
                             items=tuple(build.items), conditions=build.conditions, counts=counts,
                             rewards=build.rewards, jewels=tuple(build.jewels), choices=tuple(build.choices),
                             enemy_states=tuple(build.enemy_states), ascendancy=build.ascendancy, charges=build.charges,
                             distance=build.distance)
        try:
            res = self.replay.run(Actor(MANA), [Target("target", 10 ** 12)], [request], WINDOW_US)
        except ValueError as exc:
            return self._finish(self._refused(["hit: " + str(exc)]))
        if not res.result:
            return self._finish(self._refused(["hit: " + g for g in res.gaps]))
        b = res.hits[0].breakdown
        try:
            d = defences(self.index, build.class_name, build.level, tuple(build.nodes), tuple(build.items),
                         self.passives, self.gear, build.resistance_penalty, build.rewards, self.weapons,
                         self.armour, build.conditions, counts, tuple(build.jewels),
                         self.replay.jewel_index, self.replay.keystone_index, self.replay.round3, tuple(build.choices), build.ascendancy,
                         item_quality=self.replay.item_quality)
        except ValueError as exc:
            return self._finish(self._refused(["defences: " + str(exc)]))
        _, reward_ignored = class_base.reward_rows(self.index, build.rewards)
        cov, applied, unapplied, refused, partial, _ = coverage_of(
            (b.applied, b.unapplied, b.refused, b.partial), (d["applied"], d["ignored"], d["refused"], d["partial"]),
            [(s, st, why) for s, st, why in reward_ignored], self.coverage_rule == "defence-read")
        strike = sum(dict(b.after).values(), Fraction(0))
        bound = res.timed.bindings[0]
        damage = strike * bound.strikes  # one use: every strike of a charge-consuming skill (1 without a charge method)
        charge_info = None
        if bound.charge_use is not None:
            charge_info = {**bound.charge_use, "damage_per_strike": strike, "scope": charges_module.SCOPE}
            if bound.charge_use["charges"] > bound.charge_use["client_base_maximum"]:
                charge_info["above_client_base_maximum"] = True
                charge_info["maximum_note"] = charges_module.MAXIMUM_NOTE
        # Steady-state uses per second as the replay schedules them (encounter.py): a use takes the action time, and the
        # cooldown (scaled by recovery) holds the next one back. Stored uses only add an opening burst, serial recharge keeps one
        # use per cooldown, so the period is the longer of the two.
        rate = Fraction(10 ** 6, max(bound.duration_us, bound.cooldown_us))
        resistances = tuple((_RESIST[n].lower(), r["capped"]) for n, r in d["resistances"].items() if r["capped"])
        flags = d.get("keystones", {}).get("flags", ())
        # Mind Over Matter (#280, engine model choice): all damage left after energy shield is taken from Mana before Life.
        mom = "damage_from_mana_first" in flags
        pools = incoming.Defences(d["Life"], d["EnergyShield"], d["Armour"], d["Evasion"], resistances,
                                  d.get("armour_elemental", 0), mana=d["Mana"] if mom else 0, mana_share=100 if mom else 0)
        hit = enemy.hit
        dealt = self.replay.intimidated_pct(request)
        if dealt:
            # Intimidated (round 3, engine model choice): the enemy deals that percent less of every damage type of its declared hit.
            hit = replace(hit, reduced_pct=float(dealt))
        if "chaos" in d.get("keystones", {}).get("immune", ()):
            # Chaos Inoculation (#258, engine model choice): the client text says immune to Chaos Damage. Immunity is not a
            # resistance, so penetration does not lower it: the chaos part of the enemy hit is removed. The text does not settle
            # that; the oracle agrees on the pools (oracle.txt rows */keystone_chaos_inoculation), survival has no oracle row.
            hit = replace(hit, damage=tuple((k, v) for k, v in hit.damage if k != "chaos"))
            if not hit.damage:
                return self._finish(self._refused(["survival: the enemy hit is chaos damage only and the build is immune"]))
        s = incoming.survival(pools, hit, enemy.window_s, rules=self.rules)
        survival = {"life": d["Life"], "energy_shield": d["EnergyShield"], "armour": d["Armour"],
                    "evasion": d["Evasion"], "resistances": resistances, "ehp": _sig(s.ehp), "hits": _sig(s.hits),
                    "total_hits": _sig(s.total_hits), "time_to_death": _sig(s.time_to_death), "survives": not s.dies_before,
                    "window_s": enemy.window_s}
        if self.mana:
            try:
                survival["mana"] = self._mana(build, d, b, bound, rate, mom, flags)
            except ValueError as exc:
                return self._finish(self._refused(["mana: " + str(exc)]))
        ranked = cov >= self.threshold
        reasons = () if ranked else (f"coverage {float(cov):.4f} below threshold {float(self.threshold):.4f}",)
        return self._finish(Score(
            "scored", reasons, ranked, damage * rate, damage, strike * 100 / b.hit_pct if b.hit_pct else None, rate,
            b.hit_pct, survival, cov, self.threshold, applied, unapplied, refused, partial, self.rule, self.pins,
            charges=charge_info))


def to_candidate(identity, spend, score: Score, seed=0):
    """A `chayula.frontier.Candidate` for one scored build. An unranked or refused build is unsupported (`Report.excluded`),
    never a low score. Only damage, survival and spend are measured: route, boss and clear axes stay unmeasured, and setup is
    zero because this model has no setup."""
    from ..chayula import frontier as F
    ok = score.status == "scored"
    live = ok and score.ranked
    survives = bool(live and score.survival["survives"])
    return F.Candidate(identity, spend, (F.Obs(
        seed, legal=True, supported=live, ok=ok, route_survived=survives, route_done=False, stat_ok=survives,
        mob_ok=survives, stat_dps=score.dps if live else None, setup=0 if live else None),))


def rank(entries, seed=0):
    """Deterministic ranking of [(identity, spend, Score)]: ranked builds by dps (descending), then identity; the rest are
    excluded with their reasons. Returns (ranking, excluded, frontier report)."""
    from ..chayula import frontier as F
    ids = [e[0] for e in entries]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate candidate id")
    report = F.compare([to_candidate(i, s, sc, seed) for i, s, sc in entries], (seed,), F.Settings(cap=10 ** 9))
    ranking = sorted(((i, sc) for i, _, sc in entries if sc.status == "scored" and sc.ranked),
                     key=lambda e: (-e[1].dps, e[0]))
    excluded = {i: (sc.reasons or ("not scored",)) for i, _, sc in entries if not (sc.status == "scored" and sc.ranked)}
    return ranking, excluded, report


def support_wording_hash(wording):
    """SHA-256 of a `hit_supports.game_requires` map."""
    return content_hash({k: list(v) for k, v in sorted(wording.items())})


def from_client(install, tools, hashes, threshold=THRESHOLD, supports="v3", coverage="rows", support_wording=None, round3=False,
                mana=False, passives="v2", tree=""):
    """A ClientScorer from a Steam install and the reader tools, every snapshot pinned to a given SHA-256.

    hashes: {name: hash} for PIN_KEYS, and optionally "jewels" (catalog.jewels/1, #247), "keystones" (catalog.keystones/1,
    #258) and "charges" (catalog.skill_charges/1, #298: lets a build carry a `combat.charges.ChargeMethod`) and "mages_legacy" (catalog.mages_legacy/1, #301: the unique belt's
    legacy lines give their stats; the rule id gains `+mages-legacy`): without "jewels"
    a build with jewels is refused, without "keystones" a keystone flag stays unapplied, and every pin
    and digest is the same as before. Raises when a capture differs from its hash. supports: the support catalog of the
    damage snapshot ("v3", typed-hit/8: supports read from the client stat text; "v2" and "v1", a hand table, are retired). coverage: "rows" (the pinned rule) or "defence-read".
    support_wording (supports "v3" only): the SHA-256 of the wording map (`support_wording_hash`). v3 support rows then carry
    the game's condition words ("against Immobilised enemies") from the stat's client description instead of the stat id
    words, so a caller's lexicon conditions match them. The map is rebuilt from the client and must equal the hash; the score
    rule id gains `+support-wording` and the pins list the hash. round3: the round 3 rules (stat lexicon version 2, `combat.round3`); the
    score rule id gains `+round3`.
    mana (#280): the mana pool, regeneration and sustain are reported in `survival["mana"]` and the rule id gains `+mana`.
    passives (#289): "v2" (the pinned snapshot) or "v3" (catalog.passives/3, with the switchable node options; the passives hash is that of
    the /3 snapshot). With "v3" the build's class and ascendancy select the option of a switchable node everywhere the passives are read
    (hit, defences, mana), and the rule id gains `+options`. "v4" is /3 plus the passive tree (catalog.passives/4). tree (#303, needs
    "v4"): "on-tree" or "connected" refuses a build with nodes off the tree (or not joined to the class start); the rule id gains
    `+tree` or `+tree-connected`. Optional hashes "item_quality" (catalog.item_quality/1, #305: worn items' "quality" is applied, 0 to the
    client maximum; the rule id gains `+quality`) and "marks" (catalog.mark_effects/1, needs round3: the enemy state ("Marked", effect id))."""
    from ..catalog import (action_profiles, enemy_states, gear, jewels, keystones, passives as passives_catalog, skill_conversions, skill_costs, skill_timing, typed_v3)
    if "enemy_states" in hashes and not round3:
        raise ValueError("an enemy states hash needs round3")
    missing = [k for k in PIN_KEYS if k not in hashes]
    if missing:
        raise ValueError(f"missing snapshot hashes: {missing}")
    constants = client_constants.capture_pinned(install, tools, hashes["constants"])
    inputs = []
    for module, key in ((skill_costs, "cost"), (skill_timing, "timing"), (action_profiles, "profile"), (typed_v3, "damage")):
        inputs.extend((module.capture(install, tools, supports) if module is typed_v3 else module.capture(install, tools),
                       hashes[key]))
    costs = inputs[0]
    if passives not in ("v2", "v3", "v4"):
        raise ValueError(f"unknown passives snapshot {passives!r}")
    pas, gears = passives_catalog.capture(install, tools, overrides=passives == "v3", tree=passives == "v4"), gear.capture(install, tools)
    conv = skill_conversions.capture(install, tools)
    classes = class_base.capture(install, tools)
    jewel_snap = jewels.capture(install, tools) if "jewels" in hashes else None
    keystone_snap = keystones.capture(install, tools) if "keystones" in hashes else None
    if "enemy_states" in hashes and not round3:
        raise ValueError("an enemy states hash needs round3")
    states_snap = enemy_states.capture(install, tools) if "enemy_states" in hashes else None
    if "marks" in hashes and not round3:
        raise ValueError("a marks hash needs round3")
    replay = DamageReplay(*inputs, passives=(pas, hashes["passives"]), gear=(gears, hashes["gear"]), constants=constants,
                          conversions=(conv, hashes["conversions"]), class_base=(classes, hashes["class_base"]),
                          jewels=(jewel_snap, hashes["jewels"]) if jewel_snap is not None else None,
                          keystones=(keystone_snap, hashes["keystones"]) if keystone_snap is not None else None, round3=round3,
                          enemy_states=(states_snap, hashes["enemy_states"]) if states_snap is not None else None)
    if "item_quality" in hashes:
        from ..catalog import item_quality
        replay.item_quality = item_quality.load(item_quality.capture(install, tools), hashes["item_quality"])
    if "marks" in hashes:
        from ..catalog import mark_effects
        replay.marks = mark_effects.load(mark_effects.capture(install, tools), hashes["marks"])
    if support_wording:
        if supports not in ("v3", "v4"):
            raise ValueError("support_wording needs the v3 or v4 support catalog")
        from ..catalog import client_stats, hit_supports
        wording = hit_supports.game_requires(inputs[6]["supports"], client_stats.load_support(
            client_stats.capture(install, tools), client_stats.capture_support(install, tools)))
        if support_wording_hash(wording) != support_wording:
            raise ValueError("stale support wording: " + support_wording_hash(wording))
        replay.support_wording = wording
    armour = armour_bases.load(armour_bases.capture(install, tools), hashes["armour"])
    snap = monster_stats.capture(install, tools)
    if content_hash(snap) != hashes["monsters"]:
        raise ValueError("stale monster stats snapshot: " + content_hash(snap))
    charge_snap = None
    if "charges" in hashes:
        from ..catalog import skill_charges
        charge_snap = skill_charges.load(skill_charges.capture(install, tools), hashes["charges"])
    legacy_snap = None
    if "mages_legacy" in hashes:
        from ..catalog import mages_legacy
        legacy_snap = mages_legacy.load(mages_legacy.capture(install, tools), hashes["mages_legacy"])
    if legacy_snap is not None:
        replay.inputs[2].legacy = legacy_snap  # the index this call created, not a caller's
    extra = ((("jewels",) if jewel_snap else ()) + (("keystones",) if keystone_snap else ())
             + (("enemy_states",) if states_snap else ()) + (("charges",) if charge_snap else ())
             + (("mages_legacy",) if legacy_snap else ())
             + (("item_quality",) if "item_quality" in hashes else ()) + (("marks",) if "marks" in hashes else ()))
    pins = {k: hashes[k] for k in PIN_KEYS + extra}
    if support_wording:
        pins["support_wording"] = support_wording
    return ClientScorer(replay, costs, armour, pins, threshold,
                        monster_stats.load(snap, hashes["monsters"]),
                        {"costs": costs, "profiles": inputs[4], "damage": inputs[6], "passives": pas, "gear": gears,
                         **({"jewels": jewel_snap} if jewel_snap else {}),
                         **({"keystones": keystone_snap} if keystone_snap else {}),
                         **({"enemy_states": states_snap} if states_snap else {})},
                        coverage, mana, charge_snap, tree, legacy_snap)
