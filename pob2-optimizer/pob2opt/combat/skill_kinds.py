"""Kinds of skill a stat names, and what the coverage map says of such a stat: partial while the score refuses skills of the kind (#345, #353).

The counts come from `docs/evidence/action-rules/real-score.json` ("kinds": the player skills of each kind and the ones the community score
takes on the live client, by default or with the open skills snapshot of #391), so a claim moves to its full status by itself once every skill of the kind scores.
"""
from __future__ import annotations

LABEL = {"spell": "spells", "projectile spell": "projectile spells", "not instant": "skills that are not instant", "Channel": "channelling skills"}


def holds(kind, tags, attack):
    """Whether a skill is of the kind (None: every skill)."""
    if kind is None:
        return True
    if kind == "spell":
        return "Spell" in tags and not attack  # the client asks whether a spell is cast (0x2793f50): a warcry is neither spell nor attack
    if kind == "projectile spell":
        return "Spell" in tags and not attack and "Projectile" in tags
    if kind == "not instant":
        return "Instant" not in tags
    return kind in tags


def left_out(opened, unused):
    """{why: [skill ids]} no count of skills may hold. opened: a `combat.open_skills.Open`. unused: the skills no player can get (#373).
    unused and ammunition are in no count: an ammunition skill makes no use of its own, it counts by the shot it loads. no_cost: the client's
    cost list is empty on every level, so no cost stat applies. no_damage: every stat set deals no damage, so no stat of damage dealt applies."""
    none = "base_deal_no_damage"
    return {"unused": sorted(unused), "ammunition": sorted({opened.ammo[s] for s in opened.ammo}), "no_cost": sorted(opened.free),
            "no_damage": sorted(e for e, sets in opened.skills.items() if sets and all(none in opened.stats(e, n) for n in range(1, len(sets) + 1)))}


def counts(evidence):
    """{kind: (scored, skills)} of the recorded "kinds"."""
    return {k: (len(v["scored"]) + len(v.get("open", ())), v["skills"]) for k, v in evidence["kinds"].items()}


def claim(kind, kinds, status="modeled", why=""):
    """(status, reason) of a stat that names the kind and whose rule claims `status`; None when no skill of the kind scores. kinds None: the
    counts are not known, so the stat is partial."""
    if kind is None:
        return status, why
    if kinds is None:
        return "partial", "scored for some of the " + LABEL.get(kind, kind + " skills") + (f"; {why}" if why else "")
    scored, skills = kinds[kind]
    if not scored:
        return None
    if scored == skills or status == "partial":
        return status, why
    return "partial", f"scored for {scored} of {skills} {LABEL.get(kind, kind + ' skills')}" + (f"; {why}" if why else "")
