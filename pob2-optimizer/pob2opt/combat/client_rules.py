"""Rules read from the client's own functions (#388): critical damage bonus, evade and deflect, inherent attribute bonuses.

Each rule names the function of `PathOfExileSteam.exe`, build 27491293 (static reading). The stat lexicon has no consumer for these
stats: they arrive as FLAG rows named by the stat id and marked "open subject" (the item-local one is refused). `take` moves the ones a
rule reads to the applied rows. A build without them keeps every result.

* Critical damage bonus (0x274c6e0 main hand, 0x274c910 off hand, 0x274cb40 spells): 0 with `no_critical_strike_multiplier`, or with
  `local_no_critical_strike_multiplier` on the weapon that hits; else 250 with `critical_strike_multiplier_is_250`; else the usual sum.
* Evade (0x2756f00): p = 1 - clamp(1 - 0.95 evasion / (4 accuracy + evasion), 1 - cap, 1), then 1 - (1 - p)^(n + 1) for n = 1 and
  p^2 for n = -1. The cap is 50 with `maximum_chance_to_evade_is_50%` (0x2756b70), else the GameConstants row. `base_cannot_evade`: 0.
  n = min((Stealth broken Recently and its lucky stat) - (Glancing Blows), 1) (0x277c3f0).
* Deflect (0x2757130, 0x2757330): d = clamp((1 - accuracy / (0.12 rating + accuracy)) x 1.5, 0, 0.95), rolled the same way, times 100,
  truncated. n = clamp(Glancing Blows + `base_deflect_chance_luck` + lucky on Low Life + lucky with Stealth broken Recently, -1, 1)
  (0x27f7cd0).
* Inherent attribute bonuses (0x281da90 Life, 0x281dc00 Mana, 0x281dd10 Accuracy): Strength 2 Life, Intelligence 2 Mana, Dexterity 6
  Accuracy per point. Three stats move an attribute's bonus to another total at that total's own rate, `gain_no_inherent_bonus_from_X`
  removes it, `gemling_double_basic_attribute_bonuses` doubles all. Giant's Blood halves the whole Life part.
"""
from __future__ import annotations

from .spirit import f32

READER = "combat/client_rules.py (client functions)"
STEALTH_BROKEN = "if Stealth has broken Recently"  # the client's wording; the caller declares it in `Build.conditions`
LOW_LIFE = frozenset({"while on Low Life", "on Low Life"})

CRIT_250 = "critical_strike_multiplier_is_250"
NO_CRIT_BONUS = "no_critical_strike_multiplier"
LOCAL_NO_CRIT_BONUS = "local_no_critical_strike_multiplier"
EVADE_50 = "maximum_chance_to_evade_is_50%"
CANNOT_EVADE = "base_cannot_evade"
EVADE_LUCKY_STEALTH = "chance_to_evade_hits_is_lucky_if_broken_stealth_recently"
DEFLECT_LUCKY_STEALTH = "deflect_chance_is_lucky_if_stealth_has_broken_recently"
DEFLECT_LUCKY_LOW_LIFE = "deflect_chance_is_lucky_while_on_low_life"
STR_TO_ACCURACY = "strength_inherently_grants_accuracy_instead_of_life"
DEX_TO_MANA = "dexterity_inherently_grants_mana_instead_of_accuracy"
INT_TO_LIFE = "intelligence_inherently_grants_life_instead_of_mana"
DOUBLED = "gemling_double_basic_attribute_bonuses"
NONE_FROM = {a: f"gain_no_inherent_bonus_from_{w}" for a, w in (("Str", "strength"), ("Dex", "dexterity"), ("Int", "intelligence"))}
# Keystones that remove an attribute's inherent bonus too (functions 0x281d980, 0x281d9f0, 0x281da40). Their other effects are not read, so
# their rows stay unapplied. Only Iron Grip and Iron Will have a source (a mod) in the client data.
KEYSTONE_NONE = {"Str": frozenset({"keystone_iron_grip", "keystone_iron_will", "keystone_supreme_prodigy", "keystone_alternate_strength_bonus"}),
                 "Dex": frozenset({"keystone_supreme_prodigy", "keystone_alternate_dexterity_bonus"}),
                 "Int": frozenset({"keystone_supreme_prodigy", "keystone_alternate_intelligence_bonus"})}
DOUBLE_ARMOUR = "double_armour_effect"  # beside the evade cap on one passive; not read
INHERENT = frozenset({STR_TO_ACCURACY, DEX_TO_MANA, INT_TO_LIFE, DOUBLED, *NONE_FROM.values()})
STATS = INHERENT | {CRIT_250, NO_CRIT_BONUS, LOCAL_NO_CRIT_BONUS, EVADE_50, CANNOT_EVADE, EVADE_LUCKY_STEALTH, DEFLECT_LUCKY_STEALTH,
                    DEFLECT_LUCKY_LOW_LIFE}


def _drop(refused, partial, gone):
    """`refused` and `partial` without the (source, stat id) pairs of `gone`."""
    left = [r for r in refused if (r[0], r[1]) not in gone]
    parts = []
    for source, stats in partial:
        keep = tuple(s for s in stats if (source, s) not in gone)
        if keep:
            parts.append((source, keep))
    return left, parts


def take(got, wanted):
    """Move the FLAG rows of `wanted` out of a `modifiers.Collected` (changed in place). Returns (stat ids, applied rows)."""
    hits = [r for r in got.rows if r["kind"] == "FLAG" and r["name"] in wanted and r["value"]]
    if hits:
        got.rows = [r for r in got.rows if not any(r is h for h in hits)]
    return frozenset(r["name"] for r in hits), [(r["source"], r["name"], r["kind"], r["value"]) for r in hits]


def _take_local(got, stat, slot):
    """The same for an item-local stat of the weapon in `slot`, which the lexicon refuses."""
    hits = sorted({(r[0], r[1]) for r in got.refused if r[1] == stat and r[0].startswith(f"item:{slot}:")})
    if hits:
        got.refused, got.partial = _drop(got.refused, got.partial, set(hits))
    return [(source, stat, "FLAG", 1) for source, _ in hits]


def settle(applied, refused, partial):
    """The refused and partial lists without the item-local stats the hit applied (the defences list them as refused too)."""
    gone = {(a[0], a[1]) for a in applied if a[1] == LOCAL_NO_CRIT_BONUS}
    return _drop(refused, partial, gone) if gone else (refused, partial)


def crit_bonus(got, attack, slot):
    """(critical damage bonus in percent or None, applied rows). slot: the weapon slot of an attack's hit."""
    found, rows = take(got, {CRIT_250, NO_CRIT_BONUS})
    local = _take_local(got, LOCAL_NO_CRIT_BONUS, slot) if attack and slot is not None else []
    if local or NO_CRIT_BONUS in found:
        return 0, rows + local
    return (250 if found else None), rows


def rolled(p, n):
    """The chance after n extra rolls: the better of them for n > 0, the worse for n < 0 (float32, powf at 0x2bf570)."""
    if n > 0:
        return f32(1 - f32(f32(1 - p) ** (n + 1)))
    return f32(p ** (1 - n)) if n < 0 else p


def evade(evasion, accuracy, cap, n=0):
    """The evade chance in percent, before the character sheet rounds it half up."""
    if evasion <= 0:
        return 0.0
    miss = f32(f32(f32(evasion) * f32(0.95)) / f32(f32(f32(accuracy) * 4) + f32(evasion)))
    hit = min(max(f32(1 - miss), f32(1 - f32(f32(cap) / 100))), 1.0)
    return f32(rolled(f32(1 - hit), n) * 100)


def deflect(rating, accuracy, n=0):
    """The deflect chance in whole percent."""
    rating = int(rating + 0.5)  # the client's deflection rating is a whole number, rounded (0x27f74d0)
    if rating < 1:
        return 0
    d = f32(f32(1 - f32(f32(accuracy) / f32(f32(f32(rating) * f32(0.12)) + f32(accuracy)))) * 1.5)
    return int(f32(rolled(min(max(d, 0.0), f32(0.95)), n) * 100))


def rolls(got, flags, conditions, deflection=True, doubled_armour_read=False):
    """(fields of `incoming.MitigatedDefences`, applied rows) of the evade and deflect stats. flags: the keystone flags.
    deflection: the engine reads deflection rating (opt-in defence stats); without it the deflect stats stay unread.
    doubled_armour_read: the doubled armour of the same passive is scored too (#381, opt-in), so its evade cap is."""
    stealth, low = STEALTH_BROKEN in conditions, bool(LOW_LIFE.intersection(conditions))
    wanted = {EVADE_50, CANNOT_EVADE} | ({EVADE_LUCKY_STEALTH} if stealth else set())
    if deflection:
        wanted |= ({DEFLECT_LUCKY_STEALTH} if stealth else set()) | ({DEFLECT_LUCKY_LOW_LIFE} if low else set())
    # One side of a passive is not scored alone: with doubled armour from the same source the cap stays unread (`DOUBLE_ARMOUR`).
    sided = {r["source"] for r in got.rows if r["name"] == DOUBLE_ARMOUR and not doubled_armour_read}
    kept = [r for r in got.rows if r["name"] == EVADE_50 and r["source"] in sided]
    got.rows = [r for r in got.rows if not any(r is k for k in kept)]
    found, rows = take(got, wanted)
    got.rows += kept
    out = {}
    if CANNOT_EVADE in found:
        out["evade_cap"] = 0
    elif EVADE_50 in found:
        out["evade_cap"] = 50
    n = (EVADE_LUCKY_STEALTH in found) - ("evade_unlucky" in flags)
    if n:
        out["evade_rolls"] = n
    luck = ("deflect_lucky" in flags) + (DEFLECT_LUCKY_STEALTH in found) + (DEFLECT_LUCKY_LOW_LIFE in found)
    if deflection and luck:
        out["deflect_rolls"] = 1
    return out, rows


def inherent(got, wanted):
    """(stats that change the inherent bonuses, applied rows): `take` of `wanted`, plus the keystones of `KEYSTONE_NONE`, whose rows
    stay in `got`."""
    found, rows = take(got, wanted)
    keys = frozenset().union(*KEYSTONE_NONE.values())
    return found | {r["name"] for r in got.rows if r["kind"] == "FLAG" and r["name"] in keys and r["value"]}, rows


def _none(stats, attribute):
    return NONE_FROM[attribute] in stats or not KEYSTONE_NONE[attribute].isdisjoint(stats)


def _from(stats, attribute, moved):
    """1 when the attribute keeps its own bonus, 0 when a stat moves or removes it."""
    return 0 if moved in stats or _none(stats, attribute) else 1


def _to(stats, attribute, moved):
    return 1 if moved in stats and not _none(stats, attribute) else 0


def life_points(attrs, stats):
    """Attribute points that grant Life, at Strength's rate."""
    return (attrs["Str"] * _from(stats, "Str", STR_TO_ACCURACY) + attrs["Int"] * _to(stats, "Int", INT_TO_LIFE)) * (2 if DOUBLED in stats else 1)


def mana_points(attrs, stats):
    """Attribute points that grant Mana, at Intelligence's rate."""
    return (attrs["Int"] * _from(stats, "Int", INT_TO_LIFE) + attrs["Dex"] * _to(stats, "Dex", DEX_TO_MANA)) * (2 if DOUBLED in stats else 1)


def accuracy_points(attrs, stats):
    """Attribute points that grant Accuracy, at Dexterity's rate. The stat text of the Strength variant says +5 per point; the function
    multiplies both attributes by 6 (12 when doubled), which is used here."""
    return (attrs["Dex"] * _from(stats, "Dex", DEX_TO_MANA) + attrs["Str"] * _to(stats, "Str", STR_TO_ACCURACY)) * (2 if DOUBLED in stats else 1)


ACCURACY_STATS = frozenset({STR_TO_ACCURACY, DEX_TO_MANA, DOUBLED, NONE_FROM["Str"], NONE_FROM["Dex"]})


# Coverage claims (scripts/coverage_map.py): stat id -> (status, reader, reason).
def claims():
    out = {s: ("modeled", READER, "") for s in (INHERENT | {CRIT_250, NO_CRIT_BONUS, CANNOT_EVADE})}
    out[EVADE_50] = ("partial", READER, "read from an item; the passive that also doubles armour keeps it unread, since its other side is not read")
    for s in ("keystone_iron_grip", "keystone_iron_will"):
        out[s] = ("partial", READER, "only the loss of Strength's inherent bonus is read")
    out[LOCAL_NO_CRIT_BONUS] = ("modeled", READER, "")
    out[EVADE_LUCKY_STEALTH] = ("modeled_declared", READER + "; condition declared: " + STEALTH_BROKEN, "")
    deflect_only = "read only with the opt-in defence stats, for a hit that declares its kind"
    out[DEFLECT_LUCKY_STEALTH] = ("partial", READER, deflect_only + "; condition declared: " + STEALTH_BROKEN)
    out[NONE_FROM["Int"]] = ("partial", READER, "changes maximum Mana only, which is scored only in the opt-in mana model")
    out[DEFLECT_LUCKY_LOW_LIFE] = ("partial", READER, deflect_only + "; condition declared: while on Low Life")
    return out
