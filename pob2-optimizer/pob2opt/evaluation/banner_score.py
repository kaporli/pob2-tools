"""The dps of an attack build that places a banner (#333, opt-in). Rule `banners/3`.

The build is scored with the banner's buff held and without it, and the two are weighted by the share of time the banner stands
(`combat.banners`): its Glory (`resource_score.glory_rate`, #375), its duration and the time it takes to place. A banner that costs more dps
than it gives is not placed, unless the scenario declares how often the character places one. Needs the skill buffs snapshot (#320), which
applies the buff, and the resources snapshot. See docs/specs/deployables.md.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from ..combat import banners, buffs as buffs_module, deployables, resources
from ..domain.identity import content_hash
from .resource_score import glory_rate

RULE = "banners/3"


@dataclass(frozen=True)
class BannerScore:
    status: str  # "scored" or "refused"
    reasons: tuple = ()
    dps: Fraction | None = None  # over the whole cycle, placements included
    dps_without: Fraction | None = None  # the same build without the banner
    dps_with: Fraction | None = None  # while the banner stands
    uptime: Fraction | None = None
    report: dict | None = None
    rule: str = RULE
    digest: str = ""

    def as_dict(self):
        def plain(x):
            if isinstance(x, Fraction):
                return str(x)
            if isinstance(x, dict):
                return {k: plain(v) for k, v in x.items()}
            return [plain(i) for i in x] if isinstance(x, (tuple, list)) else x
        return {k: plain(getattr(self, k)) for k in self.__dataclass_fields__}


def _finish(score):
    return replace(score, digest=content_hash(replace(score, digest="").as_dict()))


def score_banner(scorer, build, enemy, banner, scenario=None):
    """`banner`: the `combat.buffs.BuffSkill` of a banner that costs Glory, not listed in `build.buffs`."""
    scenario = scenario or banners.Scenario()

    def refused(*reasons):
        return _finish(BannerScore("refused", reasons))

    snap = scorer.buffs
    if snap is None:
        return refused("the scorer has no skill buffs snapshot")
    if scorer.resources is None:
        return refused("the Glory of a banner needs the resources snapshot (hashes['resources'])")
    skill = snap["skills"].get(banner.effect)
    if skill is None or "Banner" not in skill["types"]:
        return refused(f"{banner.effect} is not a banner skill in the client")
    if banner.uptime is not None or banner.rate is not None:
        return refused("the uptime of the banner is computed: declare neither uptime nor rate")
    if any("Banner" in snap["skills"].get(b.effect, {"types": ()})["types"] for b in build.buffs):
        return refused("only one banner stands at a time")
    timing = scorer.replay._timed.timing_row(banner.effect, banner.level)
    if timing is None:
        return refused(f"{banner.effect}: no timing row at level {banner.level}")
    without = scorer._score_one(build, enemy)
    with_it = replace(build, buffs=tuple(build.buffs) + (banner,))
    held = scorer._score_one(with_it, enemy)
    for name, s in (("without the banner", without), ("with the banner", held)):
        if s.status != "scored":
            return refused(*(f"{name}: {r}" for r in s.reasons))
    try:
        own = buffs_module._levels(skill["sets"], banner.level, banner.effect)
        for sid, level in banner.supports:
            for stat, v in buffs_module._levels(snap["supports"][sid]["sets"], level, sid).items():
                own[stat] = own.get(stat, 0) + v
        raw = scorer._buff_raw(build)
        faster, left = deployables.skill_speed([*raw, *(("banner", st, v) for st, v in own.items())])
        stands_ms, applied, unread = banners.duration(own, raw, skill["types"], scenario.counts)
        if faster <= -100:
            raise ValueError("the skill speed leaves no speed to place it")
        place = Fraction(timing["cast_us"], 10 ** 6) * 100 / (100 + faster)
        stands = Fraction(stands_ms, 1000)
        pays = resources.Scenario("glory", resources.Use(banner.effect, banner.level, tuple(banner.supports), use_s=place), rarity=build.rarity,
                                  monsters=scenario.enemies, events=dict(scenario.events), rares_in_presence=scenario.rares_in_presence)
        on, off = (glory_rate(scorer, b, enemy, pays, stands) for b in (with_it, build))
        out = banners.cycle(place, stands, on, off, scenario.every_s)
    except ValueError as exc:
        return refused("banner: " + str(exc))
    if out is None and scenario.every_s is not None:
        return refused("banner: the build earns no Glory")
    dps = None if out is None else held.dps * out["uptime"] + without.dps * (out["attacking"] - out["uptime"])
    placed = out is not None and (scenario.every_s is not None or dps > without.dps)
    if not placed:  # the player keeps attacking
        why = "the build earns no Glory" if out is None else "placing the banner costs more dps than it gives"
        out, dps = {"uptime": Fraction(0), "attacking": Fraction(1), "off_s": None, "cycle_s": None}, without.dps
    report = {"banner": banner.effect, "level": banner.level, "place_s": place, "duration_ms": stands_ms, "required_glory": off["required"],
              "glory_per_second_with": on["glory_per_s"], "glory_per_second_without": off["glory_per_s"], "glory_recovered": off["expiry_refund"],
              "increased_generation": off["generation_pct"], "keep_chance": off["keep_chance"], "sources": off["sources"], "no_income": off["no_income"],
              "off_s": out["off_s"], "cycle_s": out["cycle_s"],
              "placed": placed, **({} if placed else {"not_placed": why}),
              "applied": [list(a) for a in (*applied, *off["consumed"])], "unread": [list(u) for u in (*unread, *left)], "digests": [without.digest, held.digest]}
    return _finish(BannerScore("scored", (), dps, without.dps, held.dps, out["uptime"], report))
