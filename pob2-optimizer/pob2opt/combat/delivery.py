"""Skill delivery against a declared target layout (#361, opt-in): projectiles, pierce, chain, fork, area radius and the hits each
target takes per use. Read by `ClientScorer.score_delivery`. See docs/specs/delivery-model.md.

Client facts: the skill's counts, flags and radius (`catalog.skill_geometry/4`, through `combat.geometry.skill_geometry`), the
mod and passive stats and their roles (`catalog.delivery/1` VOCAB, from the stat wording), the skill flags `projectiles_can_shotgun`
and `always_pierce` of the part used, and the popup rules: one projectile of a group hits a target unless the skill can shotgun; a Surpassing chance
occurs once per 100% and rolls the rest; a chance that is not Surpassing caps at 100%; a projectile forks into two. Everything else
is marked **model choice** (see the spec) or is a declared input (`Scenario`).
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields, replace
from fractions import Fraction
from itertools import product

from ..catalog.delivery import SHOTS
from . import geometry, geometry_model, hit_kind, projectile_count

READER = "delivery model (opt-in, score_delivery)"
# Area stats (roles `area_inc` of the vocabulary): increased area of effect, added and then scaled into the radius by
# `geometry.skill_geometry(area_rows=)`.
AREA_STATS = ("base_skill_area_of_effect_+%", "attack_area_of_effect_+%", "spell_area_of_effect_+%")
# The stat lexicon's row names of the consumed stats (the hit model leaves these rows unapplied): the coverage of a score moves them.
ROW_NAMES = {**{s: (geometry_model.AREA,) for s in AREA_STATS},
             "chance_to_fire_1_additional_projectile_%_with_rollover": ("AdditionalProjectileChance",),
             "chance_to_fire_1_additional_projectile_%_with_rollover_with_bow_attacks": ("AdditionalProjectileChance",),
             "base_chance_to_pierce_%": ("PierceChance",)}
PROJECTILE_ROLES = ("projectiles", "projectiles_surpass", "projectiles_two_chance")
CHAIN_ROLES = ("chains", "chain_chance")
FORK_ROLES = ("fork", "forks", "fork_chance", "fork_extra_chance")
# Skill flags of the /4 geometry snapshot that stop chains (`geometry.skill_geometry` zeroes the skill's chains for them).
CHAIN_FLAGS = ("base_projectiles_cannot_chain", "skill_cannot_chain_from_enemies")
NEEDS_PROJECTILE = PROJECTILE_ROLES + ("pierce", "pierce_surpass", "always_pierce", "fork", "forks", "fork_chance", "fork_extra_chance")
# Roles a skill reads whatever it is. A stat whose role or wording limits it to a skill kind (scope) is partial for the coverage map.
CONTACT = ("projectiles", "projectiles_surpass", "projectiles_two_chance", "pierce", "pierce_surpass", "always_pierce", "chains",
           "chain_chance", "fork", "forks", "fork_chance", "fork_extra_chance")
ROLES = CONTACT + ("area_inc",)


@dataclass(frozen=True)
class Scenario:
    """Declared inputs (not game data). places: `geometry.Place` targets, positions in radius units (10 per metre, client).
    primary: the target the single-target dps is for (default the first place). mode: "area" or "contact" (default contact for a
    skill with the Projectile type, else area). aim: the area centre (default the primary's position). origin: the caster.
    paths: a `geometry_model.Paths`; contact uses then follow projectile paths (pierce, chain range, forks), else the nearest
    targets up to the ceiling. chain_range_units: a declared chain range; without it the path model takes the client's.
    stats: extra (source, stat id, value) rows."""

    places: tuple
    primary: str | None = None
    mode: str | None = None
    aim: tuple | None = None
    center: str = "aim"
    origin: tuple = (0, 0)
    radius: str = "primary"
    paths: object = None
    chain_range_units: int | None = None
    stats: tuple = ()

    def __post_init__(self):
        if not self.places or not all(isinstance(p, geometry.Place) for p in self.places):
            raise ValueError("places: at least one geometry.Place")
        names = [p.name for p in self.places]
        if len(set(names)) != len(names):
            raise ValueError("places: names must be unique")
        if self.primary is not None and self.primary not in names:
            raise ValueError("primary: not a place name")
        if self.mode not in (None, "area", "contact"):
            raise ValueError("mode is 'area', 'contact' or None")


@dataclass
class Inputs:
    sums: dict = field(default_factory=lambda: {r: 0 for r in ROLES})
    feeds: dict = field(default_factory=dict)  # (source, stat, value) -> role
    skipped: list = field(default_factory=list)


ARROW_PIERCE = frozenset({"arrow_base_number_of_targets_to_pierce"})


BOW_ATTACKS = "chance_to_fire_1_additional_projectile_%_with_rollover_with_bow_attacks"  # asks the type of the skill (0x278e750), the other Bow stats ask for arrows


def read_stats(snapshot, rows, types, flags=frozenset(), count=None):
    """Inputs of raw rows [(source, stat id, value)] for a skill with the client types `types` and the geometry flags `flags` of its
    part. A stat out of its scope, on a skill that is not a projectile (projectile roles), whose projectile count is not modified,
    that cannot chain (type or flag) or cannot fork is skipped with why. count: the `projectile_count.Count` of the part, in the standard mode."""
    vocab = snapshot["stats"]
    inp = Inputs()
    arrows = 0
    for source, stat, value in rows:
        entry = vocab.get(stat)
        if entry is None:
            continue
        role, scope = entry["role"], entry["scope"]
        row = (source, stat, value)
        if count is not None and count.arrows is not None and "Bow" in scope and stat != BOW_ATTACKS:
            if not count.arrows:
                inp.skipped.append((*row, "the projectiles are no arrows"))
                continue
            scope = [t for t in scope if t != "Bow"]
        need = [t for t in scope if t not in types]
        if need:
            inp.skipped.append((*row, "scope: needs " + ", ".join(need)))
        elif role in NEEDS_PROJECTILE and "Projectile" not in types:
            inp.skipped.append((*row, "not a projectile skill"))
        elif role in PROJECTILE_ROLES and "ProjectilesNumberModifiersNotApplied" in types:
            inp.skipped.append((*row, "the skill's projectile count is not modified (ProjectilesNumberModifiersNotApplied)"))
        elif role in PROJECTILE_ROLES and count is not None and count.why:
            inp.skipped.append((*row, count.why))
        elif role in CHAIN_ROLES and "CannotChain" in types:
            inp.skipped.append((*row, "the skill cannot chain (CannotChain)"))
        elif role in CHAIN_ROLES and set(CHAIN_FLAGS) & set(flags):
            inp.skipped.append((*row, "the skill cannot chain (" + ", ".join(sorted(set(CHAIN_FLAGS) & set(flags))) + ")"))
        elif role in FORK_ROLES and "projectiles_cannot_fork" in flags:
            inp.skipped.append((*row, "the skill cannot fork (projectiles_cannot_fork)"))
        elif type(value) is not int:
            inp.skipped.append((*row, "value is not an integer"))
        else:
            if stat in ARROW_PIERCE:
                arrows += value
            else:
                inp.sums[role] += value
            inp.feeds[row] = role
    if arrows:
        inp.sums["pierce"] += 1  # the arrow pierce counts of a build give one target in all (0x27b61b0)
    return inp


def _bernoulli(chance):
    """[(probability, 0 or 1)] of a chance in 0..1 (Fraction)."""
    if chance <= 0:
        return [(Fraction(1), 0)]
    if chance >= 1:
        return [(Fraction(1), 1)]
    return [(1 - chance, 0), (chance, 1)]


def _surpass(pct):
    """[(probability, occurrences)] of a Surpassing chance in percent (client: once per 100%, then a chance on the rest)."""
    whole, rest = divmod(max(pct, 0), 100)
    return [(p, whole + k) for p, k in _bernoulli(Fraction(rest, 100))]


def _capped(pct):
    """A chance that is not Surpassing: capped at 100% (client, Surpassing popup)."""
    return _bernoulli(Fraction(min(max(pct, 0), 100), 100))


@dataclass(frozen=True)
class Delivered(geometry.SkillGeometry):
    """A skill geometry whose ceiling applies the Fork popup (row 68): a projectile forks into two the first time it collides and does
    not pierce that target, so the forking projectile's first hit ends it and each of its 1 + forks halves carries the pierce and chain
    budget: 1 + (1 + forks) x (1 + pierce + chains) targets per projectile. Without forks it is the geometry ceiling."""

    @property
    def contact_cap(self):
        if not self.forks:
            return self.projectiles * (1 + self.pierce + self.chains)
        return self.projectiles * (1 + (1 + self.forks) * (1 + self.pierce + self.chains))


def outcomes(geom, inp, flags, fork_blocked, n_targets, single=False, count=projectile_count.Count(), own=None):
    """[(probability, Delivered)]: each combination of the chance rolls, with the counts of the skill and the mods added (**model
    choice**; a count is floored at 1 projectile and 0 pierce, chains and forks). Executable: the additional projectile chances (0x1d7c05c,
    0x1d7c0ca), the chain chance (0x1d7c2a6), the pierce chance (0x1cf376c) and the fork chance (0x1cf395e) are rolled once per use on
    the skill's action object, a roll of 0 to 99 against the chance (a Surpassing chance adds floor(p / 100) first). The extra projectile
    when forking is rolled at each fork event (0x1d023f0); here it is rolled once per use (**model choice**), which is exact for one
    projectile. single: one projectile whatever adds more (`shot_cap`). count: the rule of the part's projectile count; own: that count without the
    supports, which only a count that is not modified needs."""
    s = inp.sums
    own = geom.projectiles if own is None else own
    supported = geom.projectiles - own
    always = "always_pierce" in flags or s["always_pierce"] > 0
    forked = geom.forks > 0 or s["fork"] > 0
    parts = [_surpass(s["projectiles_surpass"]), [(p, 2 * k) for p, k in _capped(s["projectiles_two_chance"])],
             _surpass(s["pierce_surpass"]), _capped(s["chain_chance"]),
             _capped(s["fork_chance"]) if not forked else [(Fraction(1), 0)]]
    out = []
    for combo in product(*parts):
        prob = Fraction(1)
        for p, _ in combo:
            prob *= p
        extra_proj, two, extra_pierce, extra_chain, fork_roll = (k for _, k in combo)
        forks = 0
        if not fork_blocked:
            base = geom.forks if geom.forks else (1 if (s["fork"] or fork_roll) else 0)
            forks = base + (s["forks"] if base else 0)
        extra = _capped(s["fork_extra_chance"]) if forks else [(Fraction(1), 0)]
        for p2, k2 in extra:
            g = Delivered(**{**vars(geom), "projectiles": 1 if single else count.projectiles(own, supported + s["projectiles"] + extra_proj + two),
                             "pierce": n_targets if always else max(0, geom.pierce + s["pierce"] + extra_pierce + count.instead("pierce", supported + s["projectiles"])),
                             "chains": max(0, geom.chains + s["chains"] + extra_chain), "forks": max(0, forks + k2)})
            out.append((prob * p2, g))
    return out


def resolve(places, outcome_list, scenario, mode, shotgun):
    """Expected hits per use: {"primary": hits on the primary target, "total": all hits, "targets": distinct targets hit}. Without
    `projectiles_can_shotgun` a target takes at most one hit of a use (client, Projectile popup); with it, the extra projectiles of
    a use go to the selected targets nearest first (**model choice**, `geometry.resolve_use` stacking)."""
    primary = scenario.primary or places[0].name
    aim = scenario.aim
    if aim is None:
        p = next(x for x in places if x.name == primary)
        aim = (p.x, p.y)
    exp = {"primary": Fraction(0), "total": Fraction(0), "targets": Fraction(0)}
    for prob, g in outcome_list:
        hits = geometry.resolve_use(places, g, mode, aim, scenario.origin, center=scenario.center, stacking="stack",
                                    radius=scenario.radius, paths=scenario.paths if mode == "contact" else None)
        names = list(hits.targets)
        if mode == "contact" and not shotgun:
            names = list(dict.fromkeys(names))
        exp["primary"] += prob * names.count(primary)
        exp["total"] += prob * len(names)
        exp["targets"] += prob * len(set(names))
    return exp


def shot_cap(snapshot, skill, part, rate, bound):
    """The projectiles per use the cooldown pays for, at `rate` uses per second, or None when each projectile is free. A skill with both `SHOTS` flags
    fires them one after the other, for as long as a use of the cooldown is free (0x1cf5410), and no more than the uses it stores (0x2762630). That
    a shot takes the use it asks for is inferred. bound: the bound action, with the cooldown and the stored uses."""
    if bound is None or bound.cooldown_us <= 0 or not set(SHOTS) <= set(snapshot["skill_flags"].get(skill, {}).get(str(part), ())):
        return None
    return min(Fraction(10 ** 6, bound.cooldown_us) / rate, Fraction(max(bound.stored_uses, 1)))


def held_back(got, one, cap, vocab):
    """`evaluate`'s result when the cooldown pays for `cap` projectiles per use. one: the result of a use with one projectile. A target is hit no
    more than by one use of all projectiles or by `cap` uses of one."""
    out = {**got, "hits": {k: min(v, cap * one["hits"][k]) for k, v in got["hits"].items()}}
    if cap <= 1 and got["mode"] == "contact":  # more projectiles change nothing
        idle = [r for r in got["consumed"] if vocab.get(r[1], {}).get("role") in PROJECTILE_ROLES]
        out.update(consumed=tuple(r for r in got["consumed"] if r not in idle), skipped=(*got["skipped"], *((*r, HELD) for r in idle)))
    return out


HELD = "each projectile needs a free use of the cooldown, which one projectile per use takes already"


def kind_of(scorer, build, scenario, supports):
    """(scenario, types, count) of a use. In the standard mode the types are those of the hit (`combat.hit_kind`), which also settle a mode the caller
    leaves open, and count is the rule of its projectile count; None in the minimal one. Melee stays the type of the skill: the client asks it for the
    added projectiles of melee attacks (0x278df30, `ActiveSkillType.FlagStat`). A declared path is a contact use. A hit of a projectile skill that
    is no projectile lands on the primary target, not on the one nearest the character."""
    types, hit = scorer.replay.skill_tags(build.skill), scorer.replay.hit_tags(build)
    if not scorer.replay.hit_kinds:
        return scenario, types, None
    stats, held = scorer.replay.set_stats(build.skill, build.part), scorer.replay.held(build)
    count = projectile_count.of(stats, hit_kind.dual(held.values()), None if stats is None else hit_kind.fires_arrows(stats, held.get("Weapon 1")))
    hit = hit - {"Melee"} | types & {"Melee"}
    straight, mode = scenario.paths is None and scenario.chain_range_units is None, scenario.mode
    if hasattr(scenario, "connecting"):  # a flight is a contact use
        if "Projectile" in hit or "Projectile" not in types or scenario.connecting is not None:
            return scenario, hit, count
        scenario, mode = Scenario(**{f.name: getattr(scenario, f.name) for f in fields(Scenario)}), "contact"
    elif mode is None and not straight:
        mode = "contact" if "Projectile" in types else "area"
    elif mode is None:
        try:
            geom = geometry.skill_geometry(scorer.skill_geometry, build.skill, build.skill_level, part=build.part, supports=tuple(supports), own_area=True)
        except ValueError:  # `evaluate` refuses it with the reason
            return scenario, hit, count
        mode = hit_kind.mode(types, hit, geom.radius_units is not None)
    scenario = replace(scenario, mode=mode)
    if mode == "contact" and straight and "Projectile" in types and "Projectile" not in hit:
        scenario = primary_first(scenario)
    return scenario, hit, count


def primary_first(scenario):
    """The scenario with its targets taken from the primary one outward, the order of `combat.projectile_flight`."""
    first = next((p for p in scenario.places if p.name == scenario.primary), scenario.places[0])
    return replace(scenario, places=(first, *(p for p in scenario.places if p is not first)), primary=first.name, origin=(first.x, first.y))


def own_count(geo_snapshot, effect_id, level, part, count):
    """The projectiles of the part alone, where `count` keeps those of the supports out; else None."""
    return geometry.skill_geometry(geo_snapshot, effect_id, level, part=part, own_area=True).projectiles if count is not None and count.fixed else None


def evaluate(snapshot, geo_snapshot, effect_id, level, part, supports, rows, types, scenario, single=False, count=None):
    """The delivery of one skill use against `scenario`. rows: raw (source, stat, value) of the build; types: the skill's client
    types (joined with the skill's ActiveSkillTypes from the /4 snapshot). Returns a dict with the counts, the expected hits and the
    consumed and skipped stats. Raises ValueError on what the geometry refuses. single: as `outcomes`. count: the rule of the part's
    projectile count (`kind_of`); then types are those of the hit, and the skill's own are not added."""
    types = set(types) | (set() if count is not None else set((geo_snapshot.get("skill_types") or {}).get("active", {}).get(effect_id, ())))
    mode = scenario.mode or ("contact" if "Projectile" in types else "area")
    inp = read_stats(snapshot, list(rows), types)  # for the area rows, which do not depend on the part's flags
    area = [(src, geometry_model.AREA, "INC", value) for (src, stat, value), role in inp.feeds.items() if role == "area_inc"]
    chain = {}
    if scenario.chain_range_units is not None:
        chain = {"chain_range_units": scenario.chain_range_units}
    elif scenario.paths is not None:
        chain = {"client_chain_range": True}
    geom = geometry.skill_geometry(geo_snapshot, effect_id, level, part=part, supports=tuple(supports), area_rows=tuple(area),
                                   own_area=True, **chain)
    flags = set(snapshot["skill_flags"].get(effect_id, {}).get(str(geom.part), ()))
    geo_flags = set((geo_snapshot.get("flags") or {}).get(effect_id, {}).get(str(geom.part), ()))
    inp = read_stats(snapshot, list(rows), types, geo_flags, count)
    shotgun = "projectiles_can_shotgun" in flags
    if mode == "contact":
        outs = outcomes(geom, inp, flags, "projectiles_cannot_fork" in geo_flags, len(scenario.places), single, count or projectile_count.Count(),
                        own_count(geo_snapshot, effect_id, level, geom.part, count))
        if scenario.paths is not None and any(g.forks and g.pierce for _, g in outs):
            raise ValueError("the path model pierces before it forks; the Fork popup says a forking projectile does not pierce "
                             "that target: use the ceiling model (no paths) for a skill that forks and pierces")
    else:
        outs = [(Fraction(1), geom)]
    exp = resolve(scenario.places, outs, scenario, mode, shotgun)
    consumed, skipped = [], list(inp.skipped)
    for row, role in inp.feeds.items():
        if (role == "area_inc") == (mode == "area"):
            consumed.append(row)
        else:
            skipped.append((*row, "a contact use: the radius changes nothing" if role == "area_inc"
                            else "an area use: projectile counts change nothing"))
    expected = {k: sum((p * getattr(g, k) for p, g in outs), Fraction(0)) for k in ("projectiles", "pierce", "chains", "forks")}
    return {"mode": mode, "shotgun": shotgun, "always_pierce": "always_pierce" in flags or inp.sums["always_pierce"] > 0,
            "radius_units": geom.radius_of(scenario.radius) if mode == "area" else None, "expected": expected,
            "outcomes": len(outs), "hits": exp, "consumed": tuple(consumed), "skipped": tuple(skipped)}


SCOPED = "read only for a skill of the kind the stat names (attack, spell, bow, lightning, grenade, melee)"
PROJECTILE_ONLY = ("read only for contact uses of projectile skills whose count it can change (not for an area use, a skill without the "
                   "Projectile type, ProjectilesNumberModifiersNotApplied or a cannot-fork flag)")
CHAIN_ONLY = "read only for contact uses of skills that can chain (not CannotChain, base_projectiles_cannot_chain or skill_cannot_chain_from_enemies)"
AREA_ONLY = "read only for area uses (it changes the radius)"
SKILL_ONLY = "read only for contact uses of the skill that carries it"
SUPPORT_ONLY = "read only through geometry.skill_geometry(supports=) for a skill the support can support, in the use it changes"


def _reason(role, scope):
    if scope:
        return SCOPED
    if role == "area_inc":
        return AREA_ONLY
    if role in CHAIN_ROLES:
        return CHAIN_ONLY
    return PROJECTILE_ONLY


def claims():
    """{stat id: reader} of the mod and passive stats `score_delivery` consumes for every build (the coverage map imports it). None:
    each vocabulary stat is read only in a case (a skill kind, the Projectile type, a skill that can chain, an area or contact use)."""
    return {}


def partial_claims():
    """{stat id: (reader, reason)} of the vocabulary stats, each read only in a case (as the leech model counts its scoped stats)."""
    from ..catalog.delivery import VOCAB
    return {s: (READER, _reason(role, scope)) for s, (role, scope, _) in sorted(VOCAB.items())}


# Skill stats `score_delivery` reads besides the ones `catalog.skill_geometry` already claims: partial (SKILL_ONLY). The first of
# `SHOTS` is not claimed: without the second, as on a crossbow shot, it changes nothing here.
SKILL_STATS = ("projectiles_can_shotgun", "always_pierce", SHOTS[1])
# Support stats `score_delivery` consumes through `geometry.skill_geometry(supports=)`: partial (SUPPORT_ONLY).
SUPPORT_STATS = ("number_of_additional_projectiles", "number_of_chains", "projectile_base_number_of_targets_to_pierce",
                 "number_of_additional_forks_base", "projectiles_fork", "support_area_of_effect_+%_final",
                 "support_concentrated_effect_skill_area_of_effect_+%_final")
