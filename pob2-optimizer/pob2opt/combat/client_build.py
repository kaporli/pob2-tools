"""Rules the client changed between two builds without a stat that tells them apart.

A snapshot says in `sources.steam_build` which build it was captured from; a rule that differs between builds asks `is_new` about the
snapshot it reads, so one engine scores the old and the new client data. A snapshot without a number counts as the old client. Rules that hang on a
new stat (Hulking Form, the coin's Fire per Mana) need nothing here: the old client has no such stat. docs/specs/client-build-rules.md.
"""
from __future__ import annotations

SINCE = 27615557  # the first build with the rules below
# Percent of all damage an Attack gains as Physical (0x2674060): the client adds 10 with Hulking Form and 1 without it. Inferred, see the spec.
UNSTATED_PHYSICAL = 1
NO_USE_LEFT = "no stored use is left: the client does not start a skill with a cooldown and no use"


def is_new(sources):
    """True when the snapshot's `sources` name a build with the new rules."""
    build = (sources or {}).get("steam_build")
    return str(build).isdecimal() and int(build) >= SINCE


def stored_uses(count, new):
    """The stored uses of a skill with a cooldown from the client's sum. Old client: at least 1. New client (0x27a84b0): the sum can reach 0; the
    cooldown record then has room for no use, so the skill cannot be used (0x22bb1f0, 0x22bb170) and the score is refused."""
    if count > 0:
        return count
    if new:
        raise ValueError(NO_USE_LEFT)
    return 1
