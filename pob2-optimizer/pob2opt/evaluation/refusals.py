"""Why a build has no number, and which way a number errs whose skill is not settled (standard mode, docs/specs/standard-mode.md).

"not covered yet": the engine lacks a model or an input; the reason names it. "not possible in the game": the client's own rules forbid the
build, or an id or a level is not in the client. "deals no damage itself": the build can be played and nothing is missing: the client says that
this stat set, or a skill of these types, deals none (a buff, a curse, the use that only starts another stat set). It is no refusal of the build:
reports count it apart from the other two, and a ranking by damage has no place for it. A reason that no rule below names is "not covered yet": the
engine never calls a build impossible on a guess. The reasons keep the wording of the code that raises them; `facts` adds what the client says.
"""
from __future__ import annotations

import re

from ..combat import open_skills

NOT_COVERED = "not covered yet"
NOT_POSSIBLE = "not possible in the game"
NO_DAMAGE = "deals no damage itself"

# A reason that says this is about the engine, whatever else it says.
_ENGINE = re.compile(r"\bnot model+ed\b|\bunmodel+ed\b|\bnot traced\b|\bnot settled\b|\bunsupported\b|\bsnapshot (?:is|needs)|\bneeds the [\w' ]*snapshots?\b|"
                     r"\bthe scorer (?:has no|was built without|lacks)\b|\bthe client (?:tables do not|states no)\b|\bis not read\b|\bhas no rule\b")
_IMPOSSIBLE = tuple(re.compile(p) for p in (
    # an id, a level or a slot the client does not have
    r"\bunknown (?:mod|slot|soul core|passive node|weapon base|class|ascendancy|campaign reward|stat set part|character|mark effect|flask mod|kept modifier|skill number)\b",
    r"\bitem mod .* is not in the gear index\b", r"\bmissing skill level\b", r"\bhas no level\b", r": no level \d", r"\bno (?:gem|such stat set) in the client\b",
    r": not a \w+(?:[ -]\w+)* skill (?:in|of) the client\b", r"\bis not a \w+(?: \w+)* skill in the client\b", r"\blevel must be an integer in\b",
    # the item cannot exist or cannot be worn
    r"\bitem requirements: ", r"\boutside -?\d", r"\brepeats on one item\b", r"\bnot valid in\b", r"\bworn twice\b", r"\bcannot be socketed\b",
    r"\bthe client limit is\b", r"\bsocketed in \d+ sockets; at most\b", r"\btakes \d+ values\b", r"\bjewel slots go in jewels\b",
    # the wrong weapon
    r"\bincompatible weapon class\b", r"\bwears no weapon\b", r"\bdisagrees with the worn weapon\b", r"\bneeds another weapon\b", r"\bit needs two weapons\b",
    # the passive tree
    r"\bpassive node \d+ is (?:not on the passive tree|not connected|of ascendancy)\b", r"\bdoes not belong to\b", r"\bmore than one ascendancy\b",
    r"\ballocated ids repeat\b", r"\bis not in its radius\b", r"\bare choices of one reward\b", r"\breward ids repeat\b",
    # Spirit, Life, charges and limits
    r"\breserved (?:Spirit|Life) .* exceeds\b", r"\breserves \d+ Spirit and the build has \d+ free\b", r"\bis kept up once\b", r"\bis socketed once\b", r": listed twice\b", r": at most \d+ stacks\b",
    r"\bthe skill needs \d+ Frenzy Charge", r"\bthe build holds at most\b", r"\bis above the limit of\b", r"\bonly one banner stands at a time\b",
    r"\bfor a skill that does not consume charges\b", r"\bno stored use is left\b",
    # the skill, its supports and the build do not go together
    r"\ba skill takes one support of the category\b", r"\bcannot be supported\b", r"\bcannot support\b", r"\bdoes not support\b", r"\bcannot be empowered\b", r"\bthe build cannot\b", r"\bcannot be used with a\b",
    r"\bdoes not grant\b"))
_NO_DAMAGE = re.compile(r"\bdeals no (?:hit )?damage \(|\ba support leaves the skill no damage\b|\bno fire damage after Avatar of Fire\b")
# Wordings that hold for more than one case: `facts` looks up which one it is.
NO_WEAPON, NO_LEVEL, NO_SUPPORT, NO_HIT = ("missing weapon or unsupported requirement", "unresolved primary stat level", "unresolved support",
                                           "no direct hit tag")
# Client types of a skill without the type Hit whose damage comes another way: over time, or from what it summons, places, triggers or commands.
_ELSEWHERE = frozenset({"Attack", "Damage", "DamageOverTime", "DegenOnlySpellDamage", "CausesBurning", "Minion", "CreatesMinion", "CreatesCompanion", "CommandsMinions",
                        "MinionsCanExplode", "Companion", "SummonsTotem", "ThrowsTrap", "Hazard", "Detonator", "Meta", "Invocation", "TriggersOtherSkill", "Projectile",
                        "Storm", "Grenade", "AppliesDecay", "CreatesShades", "CreatesGasCloud"})


def kind(reason, known=None):
    """The kind of one reason. known: `facts` of the build."""
    parts = re.split(r"; (?=hand Weapon \d)", reason)
    if len(parts) > 1:  # one reason for each hand: one that is impossible makes the whole impossible
        kinds = {kind(p, known) for p in parts}
        return next(k for k in (NOT_POSSIBLE, NOT_COVERED, NO_DAMAGE) if k in kinds)
    for wording, (which, _) in (known or {}).items():
        if wording in reason:
            return which
    if "skill is not settled" in reason:  # every missing need of the use is in one reason
        return NOT_POSSIBLE if re.search(r"\bit needs two weapons\b", reason) else NOT_COVERED
    if _ENGINE.search(reason):
        return NOT_COVERED
    if _NO_DAMAGE.search(reason):
        return NO_DAMAGE
    return NOT_POSSIBLE if any(p.search(reason) for p in _IMPOSSIBLE) else NOT_COVERED


def split(reasons, known=None):
    """(({"kind", "reason"}), ...) of the reasons of a refusal, of any score. A reason that `known` settles says what the client has."""
    told = lambda r: "; ".join([r, *(text for wording, (_, text) in (known or {}).items() if wording in r)])  # noqa: E731
    return tuple({"kind": kind(r, known), "reason": told(r)} for r in reasons)


# Which way "one use, one hit, as often as the skill can be used" errs, by the reason that keeps a skill unsettled. Only the count of hits is
# judged: what the hit does not read of the skill is in `Score.gaps["unread"]`.
HIGH, LOW, UNKNOWN = "high", "low", "unknown"
_HIGH = ("it hits only an enemy ", "it hits only once ", "it hits only a cursed enemy", "it hits only in answer ", "it needs a corpse", "it needs Glory ",
         "it needs Impales ", "it needs arrows ", "it needs a Minion", "it needs a reviving Minion", "it can be used only in a state ", "it needs Ready Stance",
         "it needs a Shade", "it needs Bloodstone ")
PASSING = frozenset({"BallLightningPlayer"})  # a projectile that hits again while it is near: every cast hits at least once


def errs(skill, reasons, bounded=()):
    """"high": the need is taken as met at every use; "low": the number is a lower bound (bounded: the skills `Open.repeats` counts by their
    interval); "unknown" when a reason leaves both open."""
    got = {LOW if "after an interval" in r and (skill in bounded or skill in PASSING) else HIGH if r.startswith(_HIGH) else UNKNOWN for r in reasons}
    return got.pop() if len(got) == 1 else UNKNOWN


def not_covered(skill, reasons, bounded=()):
    """The machine-readable gap of a skill that keeps a number the rules do not settle."""
    return {"kind": NOT_COVERED, "missing": list(reasons), "hits_err": errs(skill, reasons, bounded)}


def with_open(gap, note):
    """The gap of a score whose blast report (`blast_score`) leaves something open. note: its "open" text, None without one. The blast that is not
    counted could only add damage, so the count of hits errs low, unless the skill has a gap of its own that errs otherwise."""
    if note is None:
        return gap
    missing = note.removeprefix(NOT_COVERED + ": ")
    if gap is None:
        return {"kind": NOT_COVERED, "missing": [missing], "hits_err": "low"}
    return {**gap, "missing": [*gap["missing"], missing], "hits_err": "low" if gap["hits_err"] == "low" else "unknown"}


def facts(scorer, build):
    """{wording: (kind, what the client says)} for the wordings above that this build settles."""
    replay, out = scorer.replay, {}
    skill, tags = build.skill, replay.skill_tags(build.skill)
    levels = replay.skill_levels(skill)
    if not levels:
        out[NO_LEVEL] = NOT_POSSIBLE, f"unknown skill {skill}"
    elif build.skill_level not in levels:
        out[NO_LEVEL] = NOT_POSSIBLE, f"{skill} has the levels {min(levels)} to {max(levels)}"
    bad = [text for effect, level in build.supports if (text := _no_support(scorer, effect, level))]
    if bad:
        out[NO_SUPPORT] = NOT_POSSIBLE, ", ".join(bad)
    if tags and not tags & _ELSEWHERE:
        out[NO_HIT] = NO_DAMAGE, "the client's types give the skill no hit"
    if text := _wrong_weapon(scorer, build):
        out[NO_WEAPON] = NOT_POSSIBLE, text
    return out


def _no_support(scorer, effect, level):
    """What is wrong with a support that the client does not have at this level, else None. Without the gems snapshot nothing is known."""
    gems = getattr(scorer, "gems", None)
    if gems is None or scorer.replay.has_support(effect, level):
        return None
    gem = gems["gems"].get(effect)
    if gem is None or gem["type"] != "support":
        return f"unknown support {effect}"
    low, high = gem["levels"][0], gem["levels"][-1]
    return None if low <= level <= high else f"{effect} has the levels {low} to {high}"


def _wrong_weapon(scorer, build):
    """What is wrong with the weapon of a skill whose requirement the engine reads, else None: no weapon worn, or none of a class the client allows."""
    from ..catalog import gear
    from ..combat.damage_replay import _SIMPLE
    row = scorer.replay._reqs.get((build.skill,))
    name = None if row is None else row["requirement_id"]
    opened = scorer.open_skills if isinstance(scorer.open_skills, open_skills.Open) else None
    if not name or not (name in _SIMPLE or opened is not None and opened.weapon(build.skill, name)):
        return None
    worn = [i.get("base_id") for i in build.items if i.get("slot") in gear.WEAPON_SLOTS]
    if not worn:
        return "the build wears no weapon"
    bases = scorer.replay._weapons  # every weapon with damage of its own: a wand, a staff, a sceptre and a shield are not in it
    allowed = {c["class_id"] for c in row["allowed"]}
    if allowed <= {w["class_id"] for w in bases.values()} | {"Unarmed"} and not any((b,) in bases for b in worn):
        return f"the skill needs a weapon of another class ({name})"
    return None
