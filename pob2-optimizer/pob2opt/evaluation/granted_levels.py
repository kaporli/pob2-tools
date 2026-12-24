"""The level a listed triggered skill runs at, what it reserves, and which supports cannot share a skill (#329, standard mode).

Client: a granted effect with a level cap in its row (`catalog.gem_levels` "copies") runs at the smaller of the cap and the final level of the gem it is
socketed with (0x290ab70); one without it has the level of the gem that holds it, a support its own. So a support and the skill it grants cannot be at
levels of their own choice. See docs/specs/triggered-skills.md, choice 7."""
from __future__ import annotations

from dataclasses import replace

from ..combat import gem_levels as gl, spirit, support_families
from . import gem_score


def final_level(scorer, source):
    """The final level of the source's gem, with the level stats of the build and its supports. The stated one where the gem is not read."""
    if source.level_final:
        return source.skill_level
    try:
        rows = list(scorer.raw_stats(source)) + gem_score.socket_stats(scorer, source)
        return gl.resolve(scorer.gems, gem_score.carrier(scorer.gems, source.skill), source.skill_level, rows, source.supports, part=source.part).level
    except (ValueError, KeyError):
        return source.skill_level


def settle(scorer, source, spec, same_gem=False):
    """(the `TriggeredSkill` at the level the client gives it, whether that level is final). same_gem: the source's gem holds the skill.
    A stated level the game cannot have is refused; the stated level of the source's gem stands for its final one."""
    support, stated = spec.by or (None, None)
    snap = getattr(scorer, "gems", None)
    if snap is None or not (support or same_gem):
        if spec.level is None or support and stated is None:
            raise ValueError(f"{spec.effect}: state its level" + (", that of its gem or of what grants it" if snap else " (no gem levels snapshot)"))
        return spec, False
    copies = snap["copies"]
    here = same_gem or spec.on is None
    parent = final_level(scorer, source) if here else spec.level  # of a skill that is not the source the listed one has the level
    ok = (None, source.skill_level) if here else (None,)

    def level(effect, given, own, what):
        if effect not in copies and not same_gem:
            if given is not None and given > own:
                raise ValueError(f"{spec.effect}: not possible in the game: {what} level {given}, the gem of the support has at most {own}")
            return given or own
        if parent is None:
            raise ValueError(f"{spec.effect}: state the level of the skill the support is in ({spec.on})")
        want = min(parent, copies.get(effect, parent))
        if given not in (*ok, want):
            raise ValueError(f"{spec.effect}: not possible in the game: {what} level {given}, it has that of the skill it is with ({want})")
        return want

    if not support:
        return replace(spec, level=level(spec.effect, spec.level, None, "skill")), True
    held = level(support, stated, snap["gems"].get(support, {}).get("cap", 1), "support")
    return replace(spec, level=level(spec.effect, spec.level, held, "skill"), by=(support, held)), True


def together(scorer, source, skills):
    """{effect: reason} of the listed skills whose supports the client does not let share the skill they are in."""
    snap, out = getattr(scorer, "gems", None), {}
    if snap is None:
        return out
    families = {s: g.get("family", ()) for s, g in snap["gems"].items()}
    for on in {s.on for s in skills if s.by}:
        here = [s for s in skills if s.by and s.on == on]
        held = {s.by[0] for s in here} | ({s for s, _ in source.supports} if on is None else set())
        for a, b, family in support_families.conflicts(families, sorted(held)):
            for s in here:
                if s.by[0] in (a, b):
                    out[s.effect] = f"not possible in the game: {a} and {b} are both of the support family {family}, one skill cannot have both"
    return out


def reserved(scorer, source, skills, holders, enemy):
    """({effect: reason}, {effect: note}): the listed skills the build has not the Spirit for, by the Spirit model of the standard mode, and those whose
    reservation the client data does not give. holders: {effect: the skill of its gem that reserves}, the skill itself by default."""
    snap = getattr(scorer, "spirit", None)
    if snap is None:
        return {}, {}
    there = {x.effect: tuple(getattr(x, "supports", ())) for x in (*source.reservations, *source.buffs)}
    adds, notes = {}, {}
    for s in skills:
        holder = holders.get(s.effect, s.effect)
        unread = sorted({n for n, _ in there.get(holder, ())} - {n for n, _ in s.supports})
        if unread:
            notes[s.effect] = f"not covered yet: the supports of the reservation of {holder} ({', '.join(unread)}) do not count here: list them in TriggeredSkill.supports"
        if holder in snap["effects"]:
            if holder not in there:
                adds.setdefault(holder, (spirit.Reserve(holder, s.level or 1, tuple(s.supports), quality=s.quality if scorer.auras is not None else 0), []))[1].append(s.effect)
        elif "HasReservation" in scorer.replay.skill_tags(holder):
            said = f"the Spirit is not checked: what {holder} reserves is not in the client data read here"
            notes[s.effect] = f"{notes[s.effect]}; {said}" if s.effect in notes else said
    if not adds:
        return {}, notes
    out = scorer._score(replace(source, reservations=(*source.reservations, *(r for r, _ in adds.values()))), enemy)
    why = [r[r.index("spirit: "):] for r in out.reasons if "spirit: " in r] if out.status != "scored" else []  # after the name of a combo's stat set
    return ({e: why[0] for _, effects in adds.values() for e in effects} if why else {}), notes
