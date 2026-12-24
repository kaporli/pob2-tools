"""The two kinds of refusal, and which way a number errs whose skill is not settled (standard mode, docs/specs/standard-mode.md).

"not covered yet": the engine lacks a model or an input; the reason names it. "not possible in the game": the client's own rules forbid the
build, or an id is not in the client. A reason that no rule below names is "not covered yet": the engine never calls a build impossible on a guess.
The reasons keep the wording of the code that raises them.
"""
from __future__ import annotations

import re

from ..combat import open_skills

NOT_COVERED = "not covered yet"
NOT_POSSIBLE = "not possible in the game"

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
    r"\bfor a skill that does not consume charges\b",
    # the skill, its supports and the build do not go together
    r"\ba skill takes one support of the category\b", r"\bcannot be supported\b", r"\bcannot support\b", r"\bdoes not support\b", r"\bcannot be empowered\b", r"\bthe build cannot\b", r"\bcannot be used with a\b",
    r"\bdoes not grant\b", r"\bdeals no (?:hit )?damage \(", r"\ba support leaves the skill no damage\b", r"\bno fire damage after Avatar of Fire\b"))
NO_WEAPON = "missing weapon or unsupported requirement"  # one wording for two cases: `kind` takes the weaponless one apart


def kind(reason, weaponless=False):
    """The kind of one reason. weaponless: the skill needs a weapon class the engine reads, and the build wears no weapon."""
    parts = re.split(r"; (?=hand Weapon \d)", reason)
    if len(parts) > 1:  # one reason for each hand: one that is impossible makes the whole impossible
        return NOT_POSSIBLE if any(kind(p, weaponless) == NOT_POSSIBLE for p in parts) else NOT_COVERED
    if weaponless and NO_WEAPON in reason:
        return NOT_POSSIBLE
    if "skill is not settled" in reason:  # every missing need of the use is in one reason
        return NOT_POSSIBLE if re.search(r"\bit needs two weapons\b", reason) else NOT_COVERED
    if _ENGINE.search(reason):
        return NOT_COVERED
    return NOT_POSSIBLE if any(p.search(reason) for p in _IMPOSSIBLE) else NOT_COVERED


def split(reasons, weaponless=False):
    """(({"kind", "reason"}), ...) of the reasons of a refusal, of any score."""
    return tuple({"kind": kind(r, weaponless), "reason": r} for r in reasons)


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


def weaponless(scorer, build):
    """Whether the build's skill needs a weapon the engine reads and the build wears none."""
    from ..catalog import gear
    from ..combat.damage_replay import _SIMPLE
    row = scorer.replay._reqs.get((build.skill,))
    name = None if row is None else row["requirement_id"]
    known = name in _SIMPLE or scorer.open_skills is not None and isinstance(scorer.open_skills, open_skills.Open) and scorer.open_skills.weapon(build.skill, name)
    return bool(name and known) and not any(i.get("slot") in gear.WEAPON_SLOTS for i in build.items)
