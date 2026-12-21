"""Skill delivery against a declared target layout (#361, opt-in): projectiles, pierce, chain, fork, area radius and the hits each
target takes per use. Read by `ClientScorer.score_delivery`. See docs/specs/delivery-model.md.

Client facts: the skill's counts, flags and radius (`catalog.skill_geometry/4`, through `combat.geometry.skill_geometry`), the
mod and passive stats and their roles (`catalog.delivery/1` VOCAB, from the stat wording), the skill flags `projectiles_can_shotgun`
and `always_pierce` of the part used, and the popup rules: one projectile of a group hits a target unless the skill can shotgun; a Surpassing chance
occurs once per 100% and rolls the rest; a chance that is not Surpassing caps at 100%; a projectile forks into two. Everything else
is marked **model choice** (see the spec) or is a declared input (`Scenario`).
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction
from itertools import product

from . import geometry, geometry_model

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


def read_stats(snapshot, rows, types):
    """Inputs of raw rows [(source, stat id, value)] for a skill with the client types `types`. A stat out of its scope, on a skill
    that is not a projectile (projectile roles), whose projectile count is not modified, or that cannot chain is skipped with why."""
    vocab = snapshot["stats"]
    inp = Inputs()
    for source, stat, value in rows:
        entry = vocab.get(stat)
        if entry is None:
            continue
        role, scope = entry["role"], entry["scope"]
        row = (source, stat, value)
        need = [t for t in scope if t not in types]
        if need:
            inp.skipped.append((*row, "scope: needs " + ", ".join(need)))
        elif role in NEEDS_PROJECTILE and "Projectile" not in types:
            inp.skipped.append((*row, "not a projectile skill"))
        elif role in PROJECTILE_ROLES and "ProjectilesNumberModifiersNotApplied" in types:
            inp.skipped.append((*row, "the skill's projectile count is not modified (ProjectilesNumberModifiersNotApplied)"))
        elif role in CHAIN_ROLES and "CannotChain" in types:
            inp.skipped.append((*row, "the skill cannot chain (CannotChain)"))
        elif type(value) is not int:
            inp.skipped.append((*row, "value is not an integer"))
        else:
            inp.sums[role] += value
            inp.feeds[row] = role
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


def outcomes(geom, inp, flags, fork_blocked, n_targets):
    """[(probability, SkillGeometry)]: each combination of the chance rolls, with the counts of the skill and the mods added
    (**model choice**: counts add; each chance is rolled once per use and the rolls are independent)."""
    s = inp.sums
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
            g = replace(geom, projectiles=geom.projectiles + s["projectiles"] + extra_proj + two,
                        pierce=n_targets if always else geom.pierce + s["pierce"] + extra_pierce,
                        chains=geom.chains + s["chains"] + extra_chain, forks=forks + k2)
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


def evaluate(snapshot, geo_snapshot, effect_id, level, part, supports, rows, types, scenario):
    """The delivery of one skill use against `scenario`. rows: raw (source, stat, value) of the build; types: the skill's client
    types (joined with the skill's ActiveSkillTypes from the /4 snapshot). Returns a dict with the counts, the expected hits and the
    consumed and skipped stats. Raises ValueError on what the geometry refuses."""
    types = set(types) | set((geo_snapshot.get("skill_types") or {}).get("active", {}).get(effect_id, ()))
    mode = scenario.mode or ("contact" if "Projectile" in types else "area")
    inp = read_stats(snapshot, list(rows), types)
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
    shotgun = "projectiles_can_shotgun" in flags
    if mode == "contact":
        outs = outcomes(geom, inp, flags, "projectiles_cannot_fork" in geo_flags, len(scenario.places))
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
PROJECTILE_ONLY = "read for contact uses of projectile skills (it changes nothing for an area use)"


def claims(snapshot_vocab=None):
    """{stat id: reader} of the mod and passive stats `score_delivery` consumes for every skill the stat can apply to (the coverage
    map imports it). The vocabulary is `catalog.delivery.VOCAB`; scoped stats are partial."""
    from ..catalog.delivery import VOCAB
    out = {s: READER for s, (role, scope, _) in VOCAB.items() if not scope}
    return dict(sorted(out.items()))


def partial_claims():
    """{stat id: (reader, reason)} of the stats read only for one skill kind."""
    from ..catalog.delivery import VOCAB
    out = {s: (READER, SCOPED) for s, (role, scope, _) in VOCAB.items() if scope}
    return dict(sorted(out.items()))


# Skill stats `score_delivery` reads besides the ones `catalog.skill_geometry` already claims.
SKILL_STATS = ("projectiles_can_shotgun", "always_pierce")
# Support stats `score_delivery` consumes through `geometry.skill_geometry(supports=)`.
SUPPORT_STATS = ("number_of_additional_projectiles", "number_of_chains", "projectile_base_number_of_targets_to_pierce",
                 "number_of_additional_forks_base", "projectiles_fork", "support_area_of_effect_+%_final",
                 "support_concentrated_effect_skill_area_of_effect_+%_final")
