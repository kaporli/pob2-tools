"""Raw stats of the socketed runes, soul cores and idols of worn items (#316).

`catalog.gear._socketed` decides which rows a core gives (item class, Bonded gate, Idol unlock, effect scaling) and turns them into lexicon
rows. Models that read stat ids need the same rows before the lexicon. They are read with an empty lexicon, so there is one rule for both."""
from copy import copy

from . import gear


def raw_stats(index, items, raw):
    """`raw` [(source, stat id, value)] of the nodes, mods and jewels, plus the rows of the cores socketed in the worn items (nothing without
    a socketables snapshot). The Bonded gate is a node stat of `raw`. A value the effect mods make fractional is refused by the gear reader
    and left out here."""
    raw, soc = list(raw), getattr(index, "socketables", None)
    if soc is None:
        return raw
    bonded = any(source.startswith("passive:") and stat == soc.gate["stat"] for source, stat, _ in raw)
    plain = copy(soc)
    plain.derived = {}  # no lexicon: every stat comes back as one (source, stat, scaled value)
    for item in items:
        if not item.get("soul_cores"):
            continue
        found = []
        gear._socketed(plain, item, item["slot"], item["slot"], item["base_id"], index, None, False, "all", bonded, [], found, {}, [], {},
                       item["mods"])
        raw += [(r["source"], r["stat"], r["value"]) for r in found if ":socket" in r["source"] and not r["reason"].startswith("effect ")]
    return raw
