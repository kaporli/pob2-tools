"""Client stat text for the hand-table stats (tests/hand_stat_text.json) and synthetic snapshots built on it.

The fixture holds, for each stat of the PoB-derived hand table, the `Stats` row fields and the parsed English
description entry from the client (build 27491293). Passive indexes in tests read their rows from it through the
client stat lexicon, as the engine does with a real snapshot.
"""
import json
from pathlib import Path

from pob2opt.catalog import gear, passives

_PATH = Path(__file__).with_name("hand_stat_text.json")
HAND_TEXT = json.loads(_PATH.read_text(encoding="utf-8"))


def entry(stat, *variants, semantic=3, local=False):
    """A synthetic stat_text item: variants are (text, handlers dict) or text; the value condition is any value."""
    vs = [{"conds": [[None, None, None]], "modes": [], "text": v if isinstance(v, str) else v[0],
           "handlers": {} if isinstance(v, str) else v[1]} for v in variants]
    return {"row": {"Id": stat, "IsLocal": local, "IsWeaponLocal": False, "Semantic": semantic},
            "entry": {"stats": [stat], "variants": vs}}


SYNTH = {}  # synthetic stat items registered by tests (see synthetic)


def synthetic(monkeypatch, stat, text, name=None):
    """Register a synthetic stat with game-style text. With `name`, the text's subject (the words after the verb, in
    lower case) is added to the lexicon as that row name, for names the client vocabulary lacks (FireMin)."""
    from pob2opt.catalog import client_stats
    monkeypatch.setitem(SYNTH, stat, entry(stat, text))
    if name:
        lex = client_stats.lexicon()
        subject = text.split(" to ", 1)[1].lower()
        monkeypatch.setitem(lex["subjects"], subject, [(name, ())])
        monkeypatch.setitem(lex, "by_length", sorted(lex["subjects"], key=len, reverse=True))
        monkeypatch.setitem(lex, "consumers", [*lex["consumers"], name])


def stat_text(stats, extra=None):
    """{stat: item} for the stats, from the fixture or `extra` (synthetic items win)."""
    extra = {**SYNTH, **(extra or {})}
    none = {"row": None, "entry": None}  # a stat the client does not know: refused
    return {s: extra[s] if s in extra else HAND_TEXT.get(s, none) for s in sorted(set(stats))}


def snapshot_text(nodes, extra=None):
    """stat_text for the stats on the nodes of a snapshot or of [(graph_id, [(stat, value)])]."""
    stats = {s for _, stats_ in nodes for s, _v in stats_}
    return stat_text(stats, extra)


def index(plain, only=None, extra=None):
    """A PassiveIndex from a plain {graph_id: node} index, with rows read from the fixture text."""
    out = passives.PassiveIndex(plain)
    out.derived = passives.derive_all(stat_text({s for n in plain.values() for s, _ in n["stats"]}, extra), only)
    return out


def gear_index(plain, only=None, extra=None):
    """A GearIndex from a plain {mod_id: mod} index, with rows read from the fixture text."""
    out = gear.GearIndex(plain)
    out.derived = passives.derive_all(stat_text({s for m in plain.values() for s, _ in m["stats"]}, extra), only)
    return out
