"""Which stat sets of each skill have a number in the standard mode with a build that fits, for the coverage map (#388).

`states(scorer, rows)` scores every stat set of `docs/evidence/OPEN-SKILLS/census.json` as the census does. A set that is refused there is tried again with every weapon class,
a second weapon, a shield, no weapon and declared charges, so what remains is the refusal of the engine and not of the bench. `open_stats` turns that into the stats that are not
covered: a stat that only sets without a clean number hold. `radii` says which second and third area radii move a score, and whether only with that radius declared.
`scripts/check_second_options.py` writes both to docs/evidence/STANDARD-MODE/units.json. Rule: docs/specs/standard-mode.md.
"""
from __future__ import annotations

import re
from dataclasses import replace

import refused_skills as census
from pob2opt.combat import damage_replay, delivery, dot_rules, geometry, granted_rules, timed_replay, triggered, triggered_claims
from pob2opt.combat.charges import ChargeMethod
from pob2opt.evaluation import refusals

CLEAN, GAP, REFUSED, NO_DAMAGE = "clean", "gap", "refused", "no damage"
SHIELDS = ("Buckler", "Targe", "TowerShield")
# Refusals another build can cure. What is left of them after every build is the engine's: it cannot give the skill what it needs.
BENCH = re.compile(r"missing weapon or unsupported requirement|incompatible weapon class|item requirements|needs two weapons|pass an explicit charge method|state that is not declared|"
                   r"Frenzy Charge|additional damage rules|FishingRod|with an empty main hand")
PAIR = "its hits with two weapons are not traced"  # another build cures it, unless the skill needs two weapons
NO_WEAPON = refusals.NO_WEAPON  # one wording for a build without the weapon and for a requirement the engine does not read
WAND = "Metadata/Items/Weapons/OneHandWeapons/Wands/FourWand1"  # for the skills whose requirement row names a caster weapon
BY_HAND = "requires a manual gem without special timing or activation rules"
SOURCES = {"TriggeredCaltropsPlayer": "score_triggered has its number, with a projectile attack of a spear as the source"}  # what the sweep of check_triggered_skills.py lacks
RADII = ("active_skill_base_secondary_area_of_effect_radius", "active_skill_base_tertiary_area_of_effect_radius")
WAYS = {"undeclared": ({}, {"mode": "contact"}, {"mode": "area"}), "declared": ({"mode": "area", "radius": "secondary"}, {"mode": "area", "radius": "tertiary"})}
LAYOUTS = tuple(tuple(geometry.Place(f"t{i}", x, y, 1) for i, (x, y) in enumerate(at)) for at in (
    [(x, 0) for x in range(0, 120, 3)], [(30, 0), (34, 0), (30, 6), (39, 3), (44, -8), (18, 12), (50, 20)], [(10, y) for y in (0, 3, 8, 15, -5, -12, 25)]))


def plain(reasons):
    """One text of a refusal, without the hand it was found with."""
    return "; ".join(dict.fromkeys(re.sub(r"^(hand Weapon \d: )?(hit: )?", "", part) for r in reasons for part in re.split(r"; (?=hand Weapon)", r)))


def shields(scorer):
    """The lightest worn base of each shield class: (slot item)."""
    out = []
    for kind in SHIELDS:
        held = [b for b in scorer.armour.values() if scorer.block["offhand"].get(b["id"]) == kind]
        if held:
            out.append({"slot": "Weapon 2", "base_id": min(held, key=lambda b: (b["armour"] + b["evasion"], b["id"]))["id"], "mods": [], "quality": 0})
    return out


def builds(scorer, skill, row, part, bases):
    """The builds to try after the one of the census, most usual first."""
    charges = [None, *(ChargeMethod("census", n) for n in (0, 1, 3))]
    for held in charges:
        for base in (None, *bases.values(), *((WAND,) if "Wand" in (scorer.replay.weapon_classes(skill) or ()) else ())):
            one = replace(census.build(skill, row["level"], int(part), base), charges=held)
            yield one
            if base and base != WAND:
                yield replace(census.build(skill, row["level"], int(part), base, pair=True), charges=held)
            for shield in shields(scorer):
                yield replace(one, items=(*one.items, shield))


def judge(scorer, build):
    """(state, why, build)"""
    score = scorer.score(build, census.ENEMY)
    if score.status == "scored":
        return (GAP, tuple(score.not_covered["missing"]), build) if score.not_covered else (CLEAN, (), build)
    return (NO_DAMAGE if all(r["kind"] == refusals.NO_DAMAGE for r in score.refusals) else REFUSED), (plain(score.reasons),), build


def last(text):
    """The order of the refusals of a set: the one of the build that came furthest is first."""
    return "it needs two weapons" in text, PAIR in text, bool(BENCH.search(text)), "item requirements" in text, len(text), text


def named(scorer, skill, part, text):
    """The refusal in words that hold for every build of the bench. Stops when a weapon is missing that the engine reads: then the bench has none that fits."""
    if "item requirements" in text or "it needs two weapons" in text:
        raise SystemExit(f"{skill}, stat set {part}: no build of the bench has what it needs: {text}")
    if skill in granted_rules.MISSING or skill in granted_rules.RULES:
        return of_another(scorer, skill, int(part))
    if skill in triggered_claims.VERIFIED or skill in triggered.REFUSED or BY_HAND in text:
        if not re.search(r"stat set (\d|part)", text):  # what is said of a stat set holds for the trigger too
            return released(scorer, skill)
    if NO_WEAPON not in text:
        return text
    row, opened = scorer.replay._reqs.get((skill,)), scorer.open_skills
    need = row and row["requirement_id"]
    if need in damage_replay._SIMPLE or opened.weapon(skill, need) or opened.by_hand(skill, row, scorer.replay.skill_tags(skill)):
        raise SystemExit(f"{skill}, stat set {part}: no build of the bench has the weapon it needs: {need}")
    return text.replace(NO_WEAPON, f"the weapon requirement of the skill ({need}) is not read")


def of_another(scorer, skill, part):
    """The reason for a skill another one releases, from `combat.granted_rules`."""
    rule = granted_rules.RULES.get(skill)
    if rule is None:
        why = granted_rules.MISSING[skill].removeprefix("not covered yet: ")
        return f"it is triggered, not used: {why}" if timed_replay.TRIGGERS & scorer.replay.skill_tags(skill) else why
    return released(scorer, skill) if part in dict(rule.parts) else "it is triggered, not used: score_triggered leaves out " + " and ".join(rule.gaps or (f"stat set {part}",))


def released(scorer, skill):
    """Why a skill the player does not use has no number of its own: what `score_triggered` says of it."""
    if skill in triggered_claims.VERIFIED:
        return "it is triggered, not used: score_triggered has its number"
    if skill in triggered.REFUSED:
        return "it is triggered, not used: " + triggered.REFUSED[skill].removeprefix("not covered yet: ")
    tags = scorer.replay.skill_tags(skill)
    if skill in SOURCES:
        return "it is triggered, not used: " + SOURCES[skill]
    if timed_replay.TRIGGERS & tags:
        return "it is triggered, not used, and score_triggered has no rule for its trigger"
    return f"{BY_HAND} ({', '.join(sorted(tags & timed_replay._SPECIAL))})"


def state(scorer, skill, row, part, bases):
    """(state, why, build) of a stat set: the best over the builds of the census, then over `builds`."""
    charges, pair = census.declared(row, part)
    classes = sorted({k for r in row["before"][part].values() for k in r}) or [None]
    found = [judge(scorer, census.build(skill, row["level"], int(part), bases.get(c), charges, pair)) for c in classes]
    order = (CLEAN, GAP, NO_DAMAGE, REFUSED)
    best = min(found, key=lambda f: order.index(f[0]))
    if best[0] == REFUSED and any(BENCH.search(f[1][0]) or PAIR in f[1][0] for f in found):
        for build in builds(scorer, skill, row, part, bases):
            got = judge(scorer, build)
            if got[0] in (CLEAN, GAP):
                return got
            found.append(got)
    if best[0] == REFUSED:
        best = REFUSED, (named(scorer, skill, part, min((f[1][0] for f in found if f[0] == REFUSED), key=last)),), None
    return best


def states(scorer, rows):
    """{effect id: {stat set: (state, why, build)}}. The ammunition of a shot has the states of the shot, which fires it."""
    bases = census.plain_bases(scorer.replay)
    out = {skill: {part: state(scorer, skill, row, part, bases) for part in row["before"]} for skill, row in rows.items()}
    for shot, ammo in scorer.open_skills.ammo.items():
        if shot in out:
            out[ammo] = {"1": next((s for k in (CLEAN, GAP, REFUSED, NO_DAMAGE) for s in out[shot].values() if s[0] == k))}
    return out


def open_stats(scorer, found, rows):
    """{effect id: {"state", "why", "stats"}} of the skills with a stat set that has no clean number for a reason other than that it deals no damage. stats: None for every
    stat, when no set of the skill is clean, else those that no clean set and no set without damage holds."""
    out = {}
    for skill, sets in sorted(found.items()):
        bad = {p: s for p, s in sets.items() if s[0] in (GAP, REFUSED)}
        if not bad:
            continue
        kind = GAP if any(s[0] == GAP for s in bad.values()) else REFUSED
        why = list(dict.fromkeys(w for s in bad.values() if s[0] == kind for w in s[1]))
        if not any(s[0] == CLEAN for s in sets.values()):
            out[skill] = {"state": kind, "why": why, "stats": None}
            continue
        held = {p: scorer.open_skills.stats(skill, int(p)) for p in sets}
        only = set().union(*(held[p] for p in bad)) - set().union(*(held[p] for p in sets if p not in bad))
        if only:
            out[skill] = {"state": "part", "why": [f"stat set {p}: {w}" for p, s in sorted(bad.items()) for w in s[1]], "stats": sorted(only)}
    return out


def _scaled(node, stat, factor):
    if not hasattr(node, "items"):
        return node
    return {k: ({n: int(x * factor) for n, x in v.items()} if hasattr(v, "items") else int(v * factor)) if k == stat else _scaled(v, stat, factor) for k, v in node.items()}


def _names(node):
    return {k for k in node} | {s for v in node.values() if hasattr(v, "items") for s in _names(v)} if hasattr(node, "items") else set()


def dots(scorer, rows):
    """The skills whose own damage over time `score_dot` adds when the caller lists them: it needs no hit of theirs."""
    fire = census.build("FireballPlayer", 20)
    return sorted(s for s, row in rows.items() if any(scorer.score_dot(fire, census.ENEMY, dot_rules.Scenario(
        enemy_level=82, dot_skills=((s, row["level"], int(part)),))).status == "scored" for part in row["before"]))


def radii(scorer, rows, found, nodes, moves):
    """{effect id: {stat: "undeclared", "declared", "no move" or "no scored build"}} of the second and third area radius. Only stat sets with a clean
    number are tried. moves(a, b): whether two scores differ."""
    whole, out = scorer.skill_geometry, {}
    for skill, row in rows.items():
        own = {k: whole[k][skill] for k in ("effects", "parts") if skill in whole[k]}
        stats = [s for s in RADII if any(s in _names(tree) for tree in own.values())]
        if not stats:
            continue
        tried = [replace(s[2], nodes=nodes) for s in found[skill].values() if s[0] == CLEAN]

        def run(way):
            got = []
            for b in tried:
                for at in LAYOUTS:
                    for kw in WAYS[way]:
                        try:
                            s = scorer.score_delivery(b, census.ENEMY, delivery.Scenario(at, **kw))
                        except ValueError:
                            s = None
                        got.append((s.dps, s.total_dps) if s is not None and s.status == "scored" else None)
            return got
        base = {way: run(way) for way in WAYS}
        for stat in stats:
            moved = set()
            for factor in (0.5, 2, 4):
                scorer.skill_geometry = {**whole, **{k: {**whole[k], skill: _scaled(tree, stat, factor)} for k, tree in own.items()}}
                try:
                    moved |= {way for way in WAYS if any(a and b and moves(a, b) for a, b in zip(base[way], run(way)))}
                finally:
                    scorer.skill_geometry = whole
            out.setdefault(skill, {})[stat] = "no scored build" if not tried else next((w for w in WAYS if w in moved), "no move")
    return out
