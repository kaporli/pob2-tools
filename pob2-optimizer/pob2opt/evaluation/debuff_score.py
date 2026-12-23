"""`ClientScorer.score_debuffs` (#378, opt-in): the community score of a build with the debuffs its hits put on the enemy.

Every joint state of the debuffs (`combat.debuffs.dimensions`) is scored by the unchanged hit model against the enemy as that state leaves
it, and the results are weighted by the probability of the state. Intimidate and Blind also weaken the enemy's hits in the survival model.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..combat import debuffs as model, incoming, modifiers, round3, support_eligibility, support_families
from ..domain.identity import content_hash

NOT_MODELLED = (
    "debuffs on Block other than Intimidate, on Heavy Stun, on ignite, shock or freeze, on kill, by Warcries, minions, ground and traps: not read",
    "skills that consume Fully Broken Armour: refused",
    "Daze: `score_stun` reads it (its only number is Heavy Stun buildup)",
    "movement speed of the enemy (Maim, Hinder, Debilitate): no score reads it",
    "Armour Break of the enemy's hits on the player: the client holds no monster break amount for a profile")


@dataclass(frozen=True)
class DebuffScore:
    """community: the `Score` without the debuffs (and without the supports only this model reads, `supports`, and their cost). dps: the mean over the
    joint states. debuffs: what each debuff is and its uptime. survival: time to death with the enemy's weakened hits (None when the
    profile has no hit rate). cost: what a use costs with the supports' cost multipliers, and the mana report of a scorer with `mana=True`;
    no score limits dps by mana. states: joint states and distinct scorings. consumed, skipped, moved, coverage: as in `ElementalScore`."""

    community: object
    status: str = "scored"
    dps: Fraction | None = None
    hit_dps: Fraction | None = None
    debuffs: dict = field(default_factory=dict)
    survival: dict | None = None
    states: dict = field(default_factory=dict)
    supports: tuple = ()
    consumed: tuple = ()
    skipped: tuple = ()
    moved: tuple = ()
    coverage: Fraction = Fraction(0)
    ranked: bool = False
    not_modelled: tuple = ()
    reasons: tuple = ()
    rule: str = ""
    digest: str = ""
    cost: dict = field(default_factory=dict)

    def as_dict(self):
        out = {k: _plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": "evaluation.debuff_score/1", **out, "community_digest": self.community.digest}


def _plain(x):
    if isinstance(x, float):
        return float(f"{x:.12g}") if x == x and x not in (float("inf"), float("-inf")) else str(x)
    if isinstance(x, Fraction):
        return str(x)
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, (tuple, list, set, frozenset)):
        return [_plain(i) for i in (sorted(x) if isinstance(x, (set, frozenset)) else x)]
    return x


@dataclass(frozen=True)
class _Seen(model.DebuffedEnemy):
    """The enemy as it is, that keeps every version of itself the hit model makes (`log`): the hit's own rows (`with_hit`), then the
    build's buffs and curses (`buffs.apply_enemy`), then the conversion model's rules (`damage_matrix.Read.enemy`)."""

    log: list = field(default_factory=list, compare=False, repr=False)

    def __post_init__(self):
        super().__post_init__()
        self.log.append(self)

    def own(self):
        """What the build's own rows do to the enemy (`HitFacts.own`), None when nothing. The copies of one hit's mitigation are not logged."""
        return self.log[-1] if len(self.log) > 1 else None


def _supportable(replay, build):
    """Whether the skill takes supports. A level the engine does not know is left to the hit model, which refuses it."""
    try:
        return replay.takes_supports(build.skill, build.skill_level)
    except KeyError:
        return True


def _own_supports(snapshot, build, tags, supportable):
    """(supports left to the hit model, [(source, stat, value)], ids read here, their cost multiplier in percent). A support whose every
    stat is in the vocabulary is read here, after the checks the hit model makes of a support: the skill can be supported, and its types
    are allowed. Two supports of one category (`families`) are refused, whoever reads them."""
    left, rows, ids, cost = [], [], [], Fraction(100)
    support_families.refuse(snapshot["families"], [sid for sid, _ in build.supports])
    for sid, level in build.supports:
        entry = snapshot["supports"].get(sid)
        if entry is None:
            left.append((sid, level))
            continue
        if not supportable:
            raise ValueError(f"{build.skill} cannot be supported")
        if (entry["excluded"] and support_eligibility.matches(entry["excluded"], tags)
                or entry["allowed"] and not support_eligibility.matches(entry["allowed"], tags)):
            raise ValueError(f"{sid} cannot support {build.skill}: its skill types do not allow it")
        if level not in dict(entry["cost_pct"]):
            raise ValueError(f"support {sid} has no level {level}")
        cost = cost * dict(entry["cost_pct"])[level] / 100
        ids.append(sid)
        rows += [(f"support:{sid}", s, v) for s, v in entry["stats"].items()]
    return tuple(left), rows, tuple(ids), cost


def _facts(probe, own):
    """`HitFacts` of a scored hit. own: `_Seen.own`."""
    b = probe["breakdown"]
    average = {t: (Fraction(lo) + Fraction(hi)) / 2 for t, lo, hi in b.ranges}
    return model.HitFacts(average, Fraction(b.crit_multiplier), float(Fraction(b.crit_pct) / 100), float(Fraction(b.hit_pct, 100)),
                          float(probe["ailment_hit"][4]), own)


def _survival(pools, hit, dims, window_s, rules, community):
    """The survival with the enemy's hits weakened: each state's loss rate (1 / time to death) weighted by its probability."""
    if not hit.hit_rate:
        return None
    rate = 0.0
    for p, combo in model.joint({k: v for k, v in dims.items() if k in ("intimidated", "blind")}):
        dealt = accuracy = 1.0
        for o in combo:
            dealt, accuracy = dealt * o.dealt, accuracy * o.accuracy
        weaker = replace(hit, accuracy=int(hit.accuracy * accuracy + 1e-9), reduced_pct=100 - (100 - hit.reduced_pct) * dealt)
        s = incoming.survival(pools, weaker, window_s, rules=rules)
        rate += p * (1 / s.time_to_death if s.time_to_death > 0 else float("inf"))
    ttd = float(f"{1 / rate:.12g}") if rate > 0 else float("inf")
    return {"time_to_death": ttd, "survives": not ttd < window_s, "window_s": window_s,
            "community_time_to_death": community["time_to_death"], "community_survives": community["survives"]}


def score_debuffs(scorer, build, enemy, scenario=None):
    snap = scorer.debuffs
    if snap is None:
        raise ValueError("score_debuffs needs the debuffs snapshot (hashes={'debuffs': ...}, catalog.debuffs)")
    scenario = scenario if scenario is not None else model.Scenario()
    rule = scorer.rule + model.SUFFIX
    tags = scorer.replay.skill_tags(build.skill)
    attack = "Attack" in tags
    probe, asked, refused, cost = {}, set(), None, Fraction(100)
    try:
        left, support_rows, ids, cost = _own_supports(snap, build, set(tags), _supportable(scorer.replay, build))
    except ValueError as exc:
        left, support_rows, ids, refused = build.supports, [], (), str(exc)
    build = replace(build, supports=left)
    with modifiers.record_requires() as seen:
        community = scorer._score(build, enemy, probe)
    asked = set(seen)

    def refuse(*reasons):
        return DebuffScore(community, "refused", reasons=reasons, rule=rule)
    if refused:
        return refuse(refused)
    if community.status != "scored":
        return refuse("community score refused", *community.reasons)
    if "breakdown" not in probe:
        return refuse("debuffs: a build with several hands is not modelled")
    stated = [s if isinstance(s, str) else s[0] for s in build.enemy_states]
    clash = sorted({round3.FULLY_BROKEN, round3.EXPOSURE, round3.INTIMIDATED} & set(stated))
    if clash:
        return refuse("the build declares an enemy state this model computes: " + ", ".join(clash))
    clash = sorted(w for w in {*build.conditions, *build.counts} if w.casefold() in model.COMPUTED)
    if clash:
        return refuse("the build declares a condition this model computes: " + ", ".join(clash))
    skill = snap["skill_stats"].get((build.skill, build.skill_level, build.part), {})
    rows = list(scorer.raw_stats(build)) + [(f"skill:{build.skill}", s, v) for s, v in skill.items()]
    conversion = scorer.replay.conversion  # #376: the hit model then applies the build's resistance rules itself, once
    if conversion is not None:
        rows = [r for r in rows if r[1] not in model.HIT_RULES]
    rows += support_rows + [tuple(r) for r in scenario.stats]
    inp = model.read_stats(rows, attack, "Spell" in tags, frozenset(scenario.conditions))
    if inp.refused:
        return refuse(*inp.refused)
    rarity = scenario.rarity or build.rarity.lower()
    if cost != 100:
        build = replace(build, cost_pct=build.cost_pct * cost / 100)
    plain_cost, paid = probe["bound"].amount, community
    seen_enemy = _Seen(enemy.enemy.armour, enemy.enemy.resistances, enemy.enemy.evasion)
    if any(role.startswith("break_pct") for role in inp.sums) or cost != 100 or conversion is not None:  # the hit's own penetration, and the supports' cost
        probe = {}
        paid = scorer._score(build, replace(enemy, enemy=seen_enemy), probe)
        if paid.status != "scored":
            return refuse("the hit with its supports' cost was not scored", *paid.reasons)
    cost = {"supports_pct": cost, "per_use": probe["bound"].amount, "per_use_without_supports": plain_cost,
            **({"mana": paid.survival["mana"]} if "mana" in paid.survival else {})}
    try:
        own = seen_enemy.own()
        if own is not None and own.negate_pct:  # the chance joins the other debuffs' states instead of the mean over one hit
            inp.sums["negate_chance"] = inp["negate_chance"] + float(own.negate_pct)
        hit = _facts(probe, own)
        pools, ehit = probe["pools"], probe["enemy_hit"]
        met = incoming.taken_per_hit(pools, ehit, rules=scorer.rules)
        blocks = (ehit.hit_rate or 0.0) * (1 - met.evade_chance / 100) * met.block_chance / 100
        if scenario.block is not None:                        # the blocks and parries of `score_block` (#372), not the community block rate
            blocked = scorer.score_block(build, enemy, scenario.block)
            if blocked.status != "scored":
                return refuse(*blocked.reasons)
            blocks = blocked.defence["blocks_per_s"]
        dims, report = model.dimensions(inp, hit, enemy.enemy, scorer.rules, snap, rarity, blocks)
        pen, as_ = model.fixed(inp)
        states = model.joint(dims)
    except ValueError as exc:
        return refuse(str(exc))
    done = {tuple(a[:4]) for a in community.applied}
    cache, total, enabled = {}, Fraction(0), set()
    for p, combo in states:
        words = frozenset(w for o in combo for w in o.words if w in asked)
        counts = {k: v for o in combo for k, v in o.counts if k in asked}
        foe = replace(model.enemy_in(enemy.enemy, combo, pen, as_), negate_pct=None)
        key = (foe, words, tuple(sorted(counts.items())))
        if key not in cache:
            got = scorer._score(replace(build, conditions=frozenset(build.conditions) | words, counts={**build.counts, **counts}),
                                replace(enemy, enemy=foe))
            if got.status != "scored":
                return refuse("a debuff state was not scored: " + "; ".join(got.reasons))
            cache[key] = got.dps
            enabled |= {tuple(a[:4]) for a in got.applied} - done
        total += model.num(p) * cache[key]
    consumed, skipped = model.used(inp, report)
    consumed += [(source, name, value) for source, name, _, value in sorted(enabled, key=str)]
    names = {**model.ROW_NAMES, **{name: (name,) for _, name, _, _ in enabled}}
    coverage, moved = scorer._coverage_with_ailments(community, consumed, names)
    out = DebuffScore(community, "scored", model.num(total) if len(states) > 1 else cache[key], community.dps, report,
                      _survival(pools, ehit, dims, enemy.window_s, scorer.rules, community.survival),
                      {"joint": len(states), "scored": len(cache)}, ids, tuple(consumed), tuple(skipped), moved, coverage,
                      coverage >= scorer.threshold, NOT_MODELLED, (), rule, cost=cost)
    return replace(out, digest=content_hash(out.as_dict()))
