import re
from decimal import Decimal
from fractions import Fraction
from math import floor

NUM = r"(\d+(?:\.\d+)?)"
AMBUSH_RE = re.compile(
    r"Ambushing Hits with this Weapon inflict Corrupted Blood on Hit equal to "
    + NUM + r"% of Damage dealt")
CHAIN_RE = re.compile(
    r"Projectiles from Dagger Skills can Chain from any number of Bleeding targets")
REGEN_RE = re.compile(
    r"Regenerate " + NUM + r" Life per second per 10 Corrupted Blood removed "
    r"by your Hits Recently")
AMBUSH_ID = "local_ambushing_strikes_inflict_corrupted_blood_%_damage_dealt"
CHAIN_ID = "dagger_skill_projectiles_always_chain_from_bleeding_enemies"
REGEN_ID = "life_regeneration_per_minute_per_10_corrupted_blood_removed_by_hits_recently"


def _text(lines):
    # Skip tagged variants whose activation is unknown. Join only the known wrap.
    text = "\n".join(" ".join(line.split()) for line in lines)
    return text.replace("Corrupted Blood on\nHit equal", "Corrupted Blood on Hit equal")


def _entries(tables):
    mods = tables.get("Mods") or []
    rows = mods.values() if isinstance(mods, dict) else mods
    stats = tables.get("Stats") or []
    for m in rows:
        for k in range(1, 9):
            i = m.get("Stat%d" % k)
            if type(i) is not int or i < 0:
                continue
            try:
                sid = stats[i]["Id"]
            except (KeyError, IndexError, TypeError):
                continue
            rng = m.get("Stat%dValue" % k)
            if not (isinstance(rng, (list, tuple)) and len(rng) == 2):
                continue
            yield sid, rng[0], rng[1]


def _r2(fr):
    return Fraction(floor(fr * 100 + Fraction(1, 2)), 100)


def _single(rx, text):
    vals = [m.group(1) for line in text.splitlines() if (m := rx.fullmatch(line))]
    return next(iter(vals)) if len(vals) == 1 else None


def weapon(lines, tables):
    text = _text(lines)
    ents = list(_entries(tables))
    out = {}
    raw = _single(AMBUSH_RE, text)
    if raw is not None:
        x = Fraction(raw)
        if x.denominator == 1 and any(
                s == AMBUSH_ID and lo <= x <= hi for s, lo, hi in ents):
            out["ambush_pct"] = x
    if (any(CHAIN_RE.fullmatch(line) for line in text.splitlines())
            and any(s == CHAIN_ID and lo == hi == 1 for s, lo, hi in ents)):
        out["chain"] = True
    raw = _single(REGEN_RE, text)
    if raw is not None:
        shown = Fraction(raw)
        # Stat is per minute (integer); the line shows per second, 2 decimals.
        # One integer unit per minute changes the display by more than 0.01.
        v = round(shown * 60)
        if _r2(Fraction(v, 60)) == shown and any(
                s == REGEN_ID and lo <= v <= hi for s, lo, hi in ents):
            out["regen_per_ten"] = {
                "display": Decimal(raw).quantize(Decimal("0.01")),
                "per_minute": v,
                "per_second": Fraction(v, 60)}
    return out


def conditional(mods, weapon_damage, removed):
    # Potential only: one qualifying ambush, and every ten removed counted.
    # Says nothing about how often either happens.
    if type(removed) is not int or removed < 0 or weapon_damage < 0:
        raise ValueError("invalid conditional amounts")
    pct = mods.get("ambush_pct", 0)
    cb = Fraction(str(weapon_damage)) * Fraction(pct) / 100
    reg = mods.get("regen_per_ten")
    tens = removed // 10
    rate = reg["per_second"] * tens if reg else Fraction(0)
    return {"corrupted_blood_magnitude": cb, "life_regen_per_second": rate}
