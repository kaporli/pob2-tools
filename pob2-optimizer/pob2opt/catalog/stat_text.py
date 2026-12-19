"""Parser for the game's stat description files (.csd) and the grammar of their English text (#261).

An entry lists stat ids and variants. A variant has a value condition per stat, a format string with placeholders
and handlers:

    description
    \t1 damage_+%
    \t2
    \t\t1|# "{0}% increased Damage"
    \t\t#|-1 "{0}% reduced Damage" negate 1

`parse_csd` reads that; `phrase` parses the text of one variant into verb, subject, scope and tails. Nothing here
knows what a subject means: the vocabulary is `fixtures/stat_lexicon.json`, read by `client_stats`.
"""
from __future__ import annotations

import re
from fractions import Fraction

__all__ = ["admits", "clean", "entry_wording", "pair", "parse_csd", "phrase", "scale", "uncap"]

_COND = re.compile(r"^(?:(?P<not>!)?(?P<a>-?\d+)|(?P<lo>-?\d+|#)\|(?P<hi>-?\d+|#)|#)$")
# Value handlers that rescale the stat value for display: displayed = value * factor.
_SCALES = {"per_minute_to_per_second": Fraction(1, 60), "milliseconds_to_seconds": Fraction(1, 1000),
           "deciseconds_to_seconds": Fraction(1, 10), "divide_by_one_hundred": Fraction(1, 100),
           "divide_by_ten": Fraction(1, 10), "divide_by_five": Fraction(1, 5), "divide_by_two": Fraction(1, 2),
           "divide_by_fifty": Fraction(1, 50), "double": Fraction(2), "times_twenty": Fraction(20)}
_SIGN = {"negate": -1, "negate_and_double": -1, "divide_by_one_hundred_and_negate": -1}
_PRECISION = re.compile(r"_(?:\d+dp|\d+dp_if_required|if_required|1dp_if_required)$")


def clean(text):
    """The text with `[Key|Label]` and `[Label]` markup reduced to the label."""
    return re.sub(r"\[([^\]|]*\|)?([^\]]*)\]", r"\2", text).replace("\\n", " ").strip()


def _condition(token):
    """(low, high, excluded): bounds (None is open) or the one excluded value, for one stat's condition token."""
    m = _COND.match(token)
    if not m:
        raise ValueError(f"unknown condition {token!r}")
    if m["not"]:
        return (None, None, int(m["a"]))
    if m["a"] is not None:
        return (int(m["a"]), int(m["a"]), None)
    if m["lo"] is None:
        return (None, None, None)
    num = lambda v: None if v == "#" else int(v)  # noqa: E731
    return (num(m["lo"]), num(m["hi"]), None)


def admits(cond, value):
    """Whether a condition (low, high, excluded) holds for a value."""
    low, high, excluded = cond
    return (low is None or value >= low) and (high is None or value <= high) and value != excluded


def _handlers(tail):
    """{name: [stat indexes]} from the words after the format string; a name is followed by integer arguments."""
    out, cur = {}, None
    for tok in tail.split():
        if re.fullmatch(r"-?\d+", tok):
            if cur is not None:
                out[cur].append(int(tok))
        else:
            cur = tok
            out.setdefault(cur, [])
    return out


def parse_csd(text):
    """{stat id: entry} for one file's English text; entry is None for `no_description`, else
    {"stats": [ids], "variants": [{"conds": [(low, high, excluded)], "text", "handlers"}]}.

    A stat described twice with different wording gets `alt` = True on its first entry."""
    out, cur, entries = {}, None, []
    for raw in text.split("\n"):
        if raw.startswith("no_description"):
            for stat in raw.split()[1:]:
                _add(out, stat, None)
            cur = None
        elif raw.startswith("description"):
            cur = {"stats": None, "variants": []}
            entries.append(cur)
        elif cur is not None:
            m = re.match(r"^\t(\d+) (.+)$", raw)
            if m and cur["stats"] is None:
                cur["stats"] = m[2].split()
                continue
            m = re.match(r'^\t\t(.*?) "(.*)"(.*)$', raw)
            if m:
                tokens = m[1].split()
                conds = [_condition(t) for t in tokens if _COND.match(t)]
                # Words such as `table_only` (shown in tables, not on items) are not conditions.
                cur["variants"].append({"conds": conds, "modes": [t for t in tokens if not _COND.match(t)],
                                        "text": m[2], "handlers": _handlers(m[3])})
    for entry in entries:
        for stat in entry["stats"] or ():
            _add(out, stat, entry)
    return out


def _add(out, stat, entry):
    old = out.setdefault(stat, entry)
    if old is not entry and old and entry and entry_wording(old) != entry_wording(entry):
        old["alt"] = True


def entry_wording(entry):
    """The wording of an entry, without markup, case or the word "Global"."""
    return [(v["conds"], clean(v["text"]).lower().replace("global ", ""), v["handlers"]) for v in entry["variants"]]


def scale(handlers):
    """(factor, sign, unknown): the display scale of a variant's handlers, the sign they apply, and the handler
    names this module does not know (a variant with unknown handlers must not be used)."""
    factor, sign, unknown = Fraction(1), 1, []
    for name in handlers:
        base = _PRECISION.sub("", name)
        if name in _SIGN or base in _SIGN:
            sign = -1
        if name == "negate_and_double":
            factor *= 2
        elif name == "divide_by_one_hundred_and_negate":
            factor /= 100
        elif base in _SCALES:
            factor *= _SCALES[base]
        elif name not in _SIGN and name not in ("canonical_line", "reminderstring"):
            unknown.append(name)
    return factor, sign, unknown


_NUM = r"(?:\{[^}]*\}|\+?\d+)"
_VERBS = {"increased": "INC", "reduced": "INC", "more": "MORE", "less": "MORE"}
# Verbs that join a scope to a number: "Herald Skills have", "Minions cause", "Archon Buffs also grant".
_LEAD = r"(?:have|has|deal|gain|cause|causes|take|takes|grant|grants|also grant|also grants)"
# Sentence shapes. `scope` is the words before "have" or "deal": whose skills or what the stat is about.
_SHAPES = (
    ("amount", re.compile(rf"^(?:(?P<scope>.+?) {_LEAD} )?(?:an? )?{_NUM}%? (?P<verb>increased|reduced|more|less) (?P<rest>.+)$", re.I)),
    ("break", re.compile(rf"^(?:(?P<scope>.+?) )?Break {_NUM}%? increased (?P<rest>.+)$", re.I)),
    ("to", re.compile(rf"^(?:(?P<scope>.+?) {_LEAD} )?{_NUM}%? (?:additional )?to (?P<rest>.+)$", re.I)),
    ("extra", re.compile(rf"^(?:(?P<scope>.+?) )?Gain {_NUM}% (?:of )?(?:(?P<src>.+?) )?Damage as (?:extra )?(?P<dst>.+?) Damage$", re.I)),
    ("chance", re.compile(rf"^(?:(?P<scope>.+?) (?:have|has) )?(?:an? )?{_NUM}%? (?:additional |surpassing )?chance (?P<rest>.+)$", re.I)),
    ("penetrate", re.compile(rf"^(?:(?P<scope>.+?) )?Damage Penetrates {_NUM}%? (?:of )?(?:Enemy )?(?P<rest>.+)$", re.I)),
    ("faster", re.compile(rf"^(?P<what>.+?) {_NUM}%? (?P<verb>faster|slower)(?P<post>.*)$", re.I)),
    ("gain_from", re.compile(rf"^Gain (?P<what>.+?) equal to {_NUM}%? of (?P<rest>.+)$", re.I)),
    ("recover", re.compile(rf"^(?P<verb>Recover|Gain|Add|Regenerate|Lose) {_NUM}%? (?:of )?(?P<rest>.+)$", re.I)),
    ("percent", re.compile(rf"^{_NUM}% (?:of )?(?P<rest>.+)$", re.I)),
)
_KINDS = {"to": "BASE", "extra": "EXTRA", "chance": "CHANCE", "recover": "RECOVER", "percent": "PERCENT",
          "break": "BREAK", "penetrate": "PENETRATE", "gain_from": "GAIN_FROM"}
# Added damage: "Adds # to # Fire Damage to Attacks", "Allies in your Presence deal # to # added Attack Fire Damage".
_PAIR = re.compile(rf"^(?:Adds |(?P<scope>.+?) (?:deal|have) )?{_NUM}(?: minimum)? to {_NUM} (?:added |additional )?"
                   rf"(?:(?P<qual>attack|spell) )?(?P<dtype>[A-Za-z]+?) (?P<thorns>thorns )?damage(?P<rest>.*)$", re.I)
_CAP = re.compile(r",? up to a maximum of \{1[^}]*\}%?")


def pair(text):
    """{"scope", "qual", "dtype", "thorns", "rest"} for an added damage range ("Adds {0} to {1} Fire Damage"), else None."""
    m = _PAIR.match(clean(text))
    return {k: (v or "") for k, v in m.groupdict().items()} if m else None


def uncap(text):
    """(text without the cap clause, True) for "..., up to a maximum of {1}%", else (text, False)."""
    out = _CAP.sub("", text)
    return out, out != text


def phrase(text, markers):
    """Parse the English text of one variant: {"shape", "kind", "scope", "rest", ...} or None.

    kind is INC or MORE for increased/reduced/more/less, BASE for "+X to", EXTRA for "gain as extra", CHANCE,
    RECOVER (recover, gain, add, regenerate), PERCENT ("X% of ..."), BREAK ("Break X% increased Armour"),
    PENETRATE ("Damage Penetrates X% ..."), FASTER ("X% faster" and "slower") and GAIN_FROM ("Gain X equal to Y% of Z").
    `rest` is the subject and its tails."""
    text = clean(text)
    for shape, pattern in _SHAPES:
        m = pattern.match(text)
        if not m:
            continue
        d = {k: v for k, v in m.groupdict().items() if v}
        verb = d.get("verb", "").lower()
        kind = {"amount": _VERBS.get(verb), "faster": "FASTER"}.get(shape) or _KINDS.get(shape)
        rest = d.get("rest", "")
        if shape == "faster":
            rest = (d["what"] + " " + d.get("post", "").strip()).strip()
        elif shape == "gain_from":
            rest = f"{d['what']} from {rest}"
        return {"shape": shape, "kind": kind, "scope": d.get("scope", ""), "rest": rest,
                "src": d.get("src", ""), "dst": d.get("dst", ""), "verb": verb}
    return None


def split_tails(rest, markers):
    """(subject words, [(marker, words)]) of text such as "Damage with Bows while on Low Life"."""
    pattern = re.compile(r"\b(" + "|".join(sorted(markers, key=len, reverse=True)) + r") ", re.I)
    pieces, last, subject, marker = [], 0, None, None
    for m in pattern.finditer(rest):
        if marker is not None and m.start() == last:  # "while on Low Life": one clause, not two
            continue
        if subject is None:
            subject = rest[:m.start()].strip()
        else:
            pieces.append((marker, rest[last:m.start()].strip()))
        marker, last = m[1].lower(), m.end()
    if subject is None:
        return rest.strip(), []
    pieces.append((marker, rest[last:].strip()))
    return subject, pieces
