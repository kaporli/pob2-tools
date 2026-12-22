"""More condition wordings derived from the build, the enemy and the scenario (#357, opt-in, scoring side only).

`classify(wording)` returns ("derived", family, key...) like `combat.conditions.classify`; `derive(info, facts, rates, scenario, window_s)`
returns (uptime or None, basis, detail). `combat.conditions` calls both. Client sources are in docs/specs/condition-derivations.md.

Families:
* enemy life: "against Enemies that are on Full Life / Low Life", "for Opening Blows". Hits needed to kill one monster of the build's
  enemy level (its life from DefaultMonsterStats over the build's average hit); the share of those hits that land while its life is full
  (the first hit), at or below the Low Life threshold, or at or above the Opening Blow threshold of its rarity (KeywordPopups).
* self ailment: "while Ignited / Shocked / Chilled / Frozen": the enemy's hit on the player (typed damage after the player's mitigation) against
  the player's Ailment Threshold (half the Life, KeywordPopups); chance per hit and the player's durations from the client popups.
  "while Bleeding": the chance of an enemy hit to bleed is not in the enemy profile, so it is a scenario input.
* resource: "while on Full Energy Shield", "while on Full Mana", "while not on Low Mana".
* leech: "while Leeching (Life)": the build has a leech stat, the skill hits; a leech instance lasts one second (KeywordPopups Leech).
* pool: counts from the build's totals (devotion, resistance, lowest attribute, item base defences).
* recent count: kills, mana spent, spell crits, different spells or attacks cast in the window, ailment types on the enemy.
* scenario state, declared count: states and counts with no source in the build (ground, stealth, empowerment, rage): `Scenario.declared`
  and `Scenario.counts` give them; without a value the uptime is 0 and the basis "no source".
* skill: "with Spells that cost Life".
* build facts (#357, remaining): block chance and overcapped block (shield base block from ShieldTypes), unreserved Spirit, worn charms,
  allocated keystones, socketed Idols and other augments (pools); "while no Mana is Reserved" (unless a stat of the build reserves Mana);
  "while you have no Life Flask uses left" (the flask model's charges from full over the window); Runic Ward full, low and missing
  (`combat.ward`); the seconds an enemy has been ignited (the ignite state over the time of one kill).
"""
from __future__ import annotations

import math
import re

OPENING = re.compile(r"^for Opening Blows$", re.I)
ENEMY_LIFE = re.compile(r"^against Enemies that are on (Full|Low) Life$|^against Enemies on (Low) Life$", re.I)
SELF_AILMENT = re.compile(r"^while (?:you are )?(Ignited|Shocked|Chilled|Frozen)$|^while (Chilled or Frozen)$", re.I)
_SELF = {"ignited": "ignite", "shocked": "shock", "chilled": "chill", "frozen": "freeze", "chilled or frozen": "chill_or_freeze"}
RESOURCE = re.compile(r"^(?:while|when) on (Full) (Energy Shield|Mana)$|^while (not) on Low Mana$", re.I)
ES_RECHARGE = re.compile(r"^if Energy Shield Recharge has started in the past (\d+) seconds$", re.I)
LEECH = re.compile(r"^while Leeching( Life)?$", re.I)
SPELL_LIFE = re.compile(r"^with Spells that cost Life$", re.I)
_SLOTS = {"helmet": "Helmet", "boots": "Boots", "gloves": "Gloves", "body armour": "Body Armour", "shield": "Weapon 2"}
_DEFENCES = {"armour": ("armour",), "evasion rating": ("evasion",), "evasion": ("evasion",), "energy shield": ("energy_shield",),
             "armour and evasion": ("armour", "evasion")}
POOLS = (
    (re.compile(r"^per (\d+) Devotion$", re.I), lambda m: ("Devotion", int(m[1]))),
    (re.compile(r"^per (\d+) of your lowest Attribute$", re.I), lambda m: ("LowestAttribute", int(m[1]))),
    (re.compile(r"^per (\d+) Dexterity, up to a maximum of \d+%$", re.I), lambda m: ("Dex", int(m[1]))),
    (re.compile(r"^per (\d+)% (Fire|Cold|Lightning|Chaos) Resistance you have$", re.I), lambda m: ("Resist:" + m[2].lower(), int(m[1]))),
    (re.compile(r"^per (\d+)% (Fire|Cold|Lightning|Chaos) Resistance above 75%$", re.I), lambda m: ("ResistAbove75:" + m[2].lower(), int(m[1]))),
    (re.compile(r"^per (\d+) of the lowest of Armour and Evasion Rating$", re.I), lambda m: ("MinArmourEvasion", int(m[1]))),
    (re.compile(r"^per (\d+)% Chance to Block(?: Attack Damage)?$", re.I), lambda m: ("Block", int(m[1]))),
    (re.compile(r"^per Overcapped Block chance$", re.I), lambda m: ("OvercappedBlock", 1)),
    (re.compile(r"^per (\d+) Unreserved Spirit$", re.I), lambda m: ("UnreservedSpirit", int(m[1]))),
    (re.compile(r"^per Charm$", re.I), lambda m: ("Charm", 1)),
    (re.compile(r"^per allocated Keystone$", re.I), lambda m: ("Keystone", 1)),
    (re.compile(r"^per Idol in your Equipment$", re.I), lambda m: ("Idol", 1)),
    (re.compile(r"^per non-Idol Augment in your Equipment$", re.I), lambda m: ("NonIdolAugment", 1)),
    (re.compile(r"^per (\d+) (?:Item )?(Armour and Evasion|Armour|Evasion Rating|Energy Shield) on Equipped (Helmet|Boots|Gloves|Body Armour|Shield)$",
                re.I), lambda m: (f"Slot:{_SLOTS[m[3].lower()]}:{'+'.join(_DEFENCES[m[2].lower()])}", int(m[1]))),
)
RECENT_COUNT = (
    (re.compile(r"^per Enemy killed Recently$", re.I), lambda m: ("kills", 1)),
    (re.compile(r"^for each (\d+) total Mana you have Spent Recently$", re.I), lambda m: ("mana_spent", int(m[1]))),
    (re.compile(r"^per Critical Hit you've dealt with Spells Recently$", re.I), lambda m: ("spell_crits", 1)),
    (re.compile(r"^for each type of Elemental Ailment on Enemy$|^for Enemies for each Elemental Ailment type among your Ailments on them$|"
                r"^for each Elemental Ailment type among your Ailments on them$", re.I), lambda m: ("ailment_types", 1)),
)
# states and counts the build does not give (the layout, a skill's own buff, a player's choice): the scenario declares them
SCENARIO_STATES = (
    (re.compile(r"^with Ambushing Skills$", re.I), "ambushing", True, "Ambushing is an Attack used from Stealth; the client has no stealth source in the build"),
    (re.compile(r"^for Empowered Attacks$", re.I), "empowered", True, "Empowered comes from a warcry or skill used before the attack"),
    (re.compile(r"^for Ancestrally Boosted Attacks$", re.I), "ancestral_boost", True, "an Ancestral Boost comes from a skill used before the attack"),
    (re.compile(r"^while Sprinting$", re.I), "sprinting", False, "Sprinting is a movement choice (like moving)"),
    (re.compile(r"^while Phasing$", re.I), "phasing", False, "Phasing comes from a skill or an item the build does not list"),
    (re.compile(r"^while Parrying$", re.I), "parrying", False, "Parry is a skill the player chooses to use"),
    (re.compile(r"^while Unbound$", re.I), "unbound", False, "Unbound is a state of a Shapeshift skill's rotation"),
    (re.compile(r"^while you have Arcane Surge$", re.I), "arcane_surge", False, "Arcane Surge comes from a support or an item trigger"),
    (re.compile(r"^during Onslaught$", re.I), "onslaught", False, "Onslaught comes from kills, crits or items"),
    (re.compile(r"^while affected by Zealotry$", re.I), "zealotry", False, "Zealotry is an Aura (declare it)"),
    (re.compile(r"^on Consecrated Ground$", re.I), "consecrated_ground", False, "the ground the player stands on (layout)"),
    (re.compile(r"^for Enemies standing on (Ignited|Chilled) Ground$", re.I), "ground", False, "the ground the enemy stands on (layout)"),
    (re.compile(r"^for Enemies in Jagged Ground you create$", re.I), "jagged_ground", False, "the ground the enemy stands on (layout)"),
    (re.compile(r"^against High Alert Enemies$", re.I), "high_alert", False, "an enemy that has lost sight of the player (stealth, layout)"),
    (re.compile(r"^against Enemies affected by Blood Boils$", re.I), "blood_boils", False, "a state that one skill puts on enemies"),
    (re.compile(r"^(?:against enemies|while an enemy) with an Open Weakness(?: is in your Presence)?$", re.I), "open_weakness", False,
     "a state that one skill puts on enemies"),
    (re.compile(r"^against Enemies with Fully Broken Armour$", re.I), "broken_armour", False, "Armour Break is a state of the enemy (Build declares it)"),
    (re.compile(r"^with Arrow Hits at Close Range$", re.I), "close_range", False, "the distance to the target (layout)"),
    (re.compile(r"^while you have Iron Reflexes$", re.I), "iron_reflexes", False, "a keystone the build allocates (declare)"),
    (re.compile(r"^against Enemies on Consecrated Ground$", re.I), "consecrated_ground_enemy", False, "the ground the enemy stands on (layout)"),
    (re.compile(r"^with (?:arrows that Fork|Hits to Targets they Pierce)$", re.I), "projectile_path", False,
     "whether a projectile forks or pierces depends on the layout of the targets"),
    (re.compile(r"^while Bleeding$", re.I), "self_bleed", False, "the chance of an enemy hit to bleed is not in the enemy profile"),
    (re.compile(r"^for Bone Spells remove 1 Defiler if able to$", re.I), "defiler", ("Bone", "Spell"),
     "Defiler is a Buff another skill grants (KeywordPopups Defiler: up to 10, from the bones of corpses); the build does not list it"),
    (re.compile(r"^for Spells which do not already consume Power Charges consume a Power Charge if able to$", re.I), "spell_power_charge",
     ("Spell",), "a Power Charge at the cast depends on the Power Charge economy with one consumed per cast (the charge model); "
                 "a Spell that already consumes Power Charges does not get it"),
)
SCENARIO_COUNTS = (
    (re.compile(r"^for Every (?:(?P<n>\d+) )?Rage$", re.I), "rage", "Rage depends on the hits dealt and taken over time"),
    (re.compile(r"^per Combo consumed(?:, up to \d+%)?$", re.I), "combo", "Combo depends on the strikes landed and spent (the cap is applied to the row)"),
    (re.compile(r"^for each different (?:Non-Instant )?Spell you've (?:Cast|used)(?: Recently| in the (?:last|past) (?:eight|8) seconds)$", re.I),
     "distinct_spells", "the other spells a player casts are not in the build"),
    (re.compile(r"^for each different (?:Non-Instant )?Attack you've (?:Cast|used)(?: Recently| in the (?:last|past) (?:eight|8) seconds)$", re.I),
     "distinct_attacks", "the other attacks a player uses are not in the build"),
    (re.compile(r"^per leap$", re.I), "leap", "the leaps of a skill's rotation"),
    (re.compile(r"^for each type of Ammunition fired in the past 10 seconds$", re.I), "ammo_types", "the ammunition the player loads"),
    (re.compile(r"^per Curse on you$", re.I), "curses_on_you", "the curses on the player come from enemies"),
    (re.compile(r"^per Curse on Enemy$", re.I), "curses_on_enemy", "the curses on the target are not listed in the build"),
    (re.compile(r"^per Poison on you$", re.I), "poison_on_you", "poison on the player comes from the enemy"),
    (re.compile(r"^for each time they have Pierced$", re.I), "pierced", "the pierces of a projectile depend on the targets' layout"),
    (re.compile(r"^for each time they have Chained$", re.I), "chained", "the chains of a projectile depend on the targets' layout"),
    (re.compile(r"^per (?P<n>\d+)% of target's Armour that is Broken$", re.I), "armour_broken_pct", "the share of the target's Armour that is Broken (Armour Break is a state of the enemy)"),
    (re.compile(r"^per Grand Spectrum$", re.I), "unique_jewels",
     "Grand Spectrum is a unique jewel; the jewel model refuses unique jewels, so the count is declared (Build.spirit_inputs unique_jewels)"),
    (re.compile(r"^per Red Socket$", re.I), "red_sockets",
     "the client gives augment sockets no colour (no socket colour column or stat in the tables), so the build cannot count red sockets"),
    (re.compile(r"^per (?P<n>\d+)% of maximum Life they have missing$", re.I), "minion_missing_life_pct",
     "the minions' missing Life: the minion model has no damage taken"),
    (re.compile(r"^for When you Shapeshift to Human form, per second you were Shapeshifted, up to a maximum of \d+%, for \d+ seconds$", re.I),
     "seconds_shapeshifted", "the seconds spent in a Shapeshift form before reverting are the rotation the player chooses"),
)
WARD = re.compile(r"^while on (full|Low) Runic Ward$|^while (missing) Runic Ward$", re.I)
# The stats of a build that reserve Mana in this client (docs/specs/condition-derivations.md, model choice 41): Heralds reserving 45% Mana (a
# unique item mod) and Mana reserved when a hit takes Mana on Low Life (a disabled ascendancy's passive).
MANA_RESERVES = ("herald_mana_reservation_override_45%", "reserve_mana_when_taking_damage_to_mana_while_on_low_life_for_x_ms")
NO_MANA_RESERVED = re.compile(r"^while no Mana is Reserved$", re.I)
NO_LIFE_FLASK = re.compile(r"^while you have no Life Flask uses left$", re.I)
EVER_IGNITED = re.compile(r"^for Enemies Ignited by you permanently for each second they have ever been Ignited by you, up to a maximum of \d+%$",
                          re.I)
WEAPONS = re.compile(r"^with Weapons$", re.I)


def classify(w):
    """("derived", family, key...) for a wording this module derives, else None."""
    w = w.strip()
    if OPENING.match(w):
        return ("derived", "enemy life", "opening")
    m = ENEMY_LIFE.match(w)
    if m:
        return ("derived", "enemy life", (m.group(1) or m.group(2)).lower())
    m = SELF_AILMENT.match(w)
    if m:
        return ("derived", "self ailment", _SELF[(m.group(1) or m.group(2)).lower()])
    m = RESOURCE.match(w)
    if m:
        if m.group(3):
            return ("derived", "resource", "not_low_mana")
        return ("derived", "resource", "full_" + ("es" if m.group(2).lower().startswith("energy") else "mana"))
    m = ES_RECHARGE.match(w)
    if m:
        return ("derived", "resource", "es_recharge", int(m.group(1)))
    m = LEECH.match(w)
    if m:
        return ("derived", "leech", "life" if m.group(1) else "any")
    if SPELL_LIFE.match(w):
        return ("derived", "skill cost", "life")
    for rx, make in POOLS:
        m = rx.match(w)
        if m:
            return ("derived", "pool", *make(m))
    for rx, make in RECENT_COUNT:
        m = rx.match(w)
        if m:
            return ("derived", "recent count", *make(m))
    for rx, name, attack, why in SCENARIO_STATES:
        if rx.match(w):
            return ("derived", "scenario state", name, attack, why)
    for rx, name, why in SCENARIO_COUNTS:
        m = rx.match(w)
        if m:
            per = int(m.group("n")) if "n" in m.groupdict() and m.group("n") else 1
            return ("derived", "declared count", name, per, why)
    if re.match(r"^per Power of target$", w, re.I):
        return ("derived", "count", "power", 1)
    m = WARD.match(w)
    if m:
        return ("derived", "ward", (m.group(1) or m.group(2)).lower())
    if NO_MANA_RESERVED.match(w):
        return ("derived", "reservation", "no_mana")
    if NO_LIFE_FLASK.match(w):
        return ("derived", "flask", "no_life_uses")
    if EVER_IGNITED.match(w):
        return ("derived", "ailment time", "ignite", 1)
    if WEAPONS.match(w):
        return ("derived", "gear", "weapons")
    return None


def needs_mana_model(info):
    """True when the derivation reads the opt-in mana model (`ClientScorer(mana=True)`): without it the condition has no source."""
    return info[1] == "skill cost" or (info[1] == "resource" and info[2] in ("full_mana", "not_low_mana")) or (
        info[1] == "recent count" and info[2] == "mana_spent")


def opt_in_model(info):
    """The opt-in model a derivation reads ("mana": `ClientScorer(mana=True)`, "flasks": `ClientScorer(flasks=)` with `Build.flasks`),
    else "". Without it the condition has no source, so a row that needs it is not counted as modeled."""
    if needs_mana_model(info):
        return "mana"
    if info[1] == "flask" or (info[1] == "pool" and info[2] == "Charm"):
        return "flasks"
    return ""


def scenario_only(info):
    """True for the states and counts the scenario declares (no source in the build)."""
    return info[1] in ("scenario state", "declared count")


# --- derivations ---------------------------------------------------------------------------------------------------------------

def _hits_to_kill(facts):
    """(hits to kill one monster, why not): its life over the build's average hit (no overkill, no pack: model choice 27)."""
    if not facts.monster_life or not facts.hit_damage:
        return None, "needs Build.enemy_level, the monsters snapshot and a hit that deals damage"
    return max(1, math.ceil(facts.monster_life / facts.hit_damage - 1e-9)), ""


def _enemy_life(kind, facts):
    kw = facts.keywords
    if not kw or "opening_blow_pct" not in kw:
        return 0.0, "no source", {"note": "needs the condition keywords snapshot (/2)"}
    n, why = _hits_to_kill(facts)
    if n is None:
        return 0.0, "no source", {"note": why}
    life, h = facts.monster_life, facts.hit_damage
    if kind == "full":
        hit_share, frac = 1.0 / n, "the first hit of the kill"
    elif kind == "low":
        pct = kw["low_life_pct"]
        first = math.ceil((1 - pct / 100) * life / h - 1e-9)  # first hit that lands at or below the threshold
        hit_share, frac = max(0, n - first) / n, f"hits that land with the monster at or below {pct} percent"
    else:
        pct = kw["opening_blow_pct"][facts.rarity.lower()] if facts.rarity.lower() in kw["opening_blow_pct"] else None
        if pct is None:
            return 0.0, "no source", {"note": f"no Opening Blow threshold for rarity {facts.rarity}"}
        count = min(n, math.floor((1 - pct / 100) * life / h + 1e-9) + 1)
        hit_share, frac = count / n, f"hits that land with the monster at or above {pct} percent ({facts.rarity})"
    return hit_share, "sources", {"hits_to_kill": n, "monster_life": life, "hit_damage": h, "share_of_hits": hit_share, "note": frac}


def _self_chances(facts, rates):
    """{state: (chance per enemy hit, note)} for ignite and shock: 1 percent per N percent of the threshold dealt (client Flammability, Shock)."""
    kw, taken = facts.keywords, facts.taken
    life = (facts.survival or {}).get("life")
    if not kw or "player_durations" not in kw:
        return None, "needs the condition keywords snapshot (/2)"
    if not taken or not life:
        return None, "needs the enemy hit and the player's life (a scored build with an enemy profile)"
    inc = facts.stat_totals.get("ailment_threshold_+%", 0)
    thr = life * kw["player_threshold_life_share"] * max(0.0, 1 + inc / 100)
    out = {}
    for state, kind, (a, b) in (("ignite", "fire", kw["flammability"]["percent_per_threshold_percent"]),
                                ("shock", "lightning", kw["shock_chance"]["percent_per_threshold_percent"])):
        avoid = min(100, facts.stat_totals.get(f"base_avoid_{state}_%", 0))
        one = taken.get(kind, 0.0) / thr * a / b
        if state == "ignite" and facts.enemy_hit_rate:  # Flammability stacks, each hit adds one for 8 s, up to 100 percent (KeywordPopups Flammability)
            held = math.floor(facts.enemy_hit_rate * kw["flammability"]["stack_duration_s"] + 1e-9)
            one = min(kw["flammability"]["maximum_pct"] / 100, one * (1 + held))
        out[state] = min(1.0, one) * (1 - avoid / 100), thr
    return out, ""


def _self_ailment(name, facts, rates, window_s):
    from . import uptime as up
    hit_rate = facts.enemy_hit_rate
    kw = facts.keywords
    if not hit_rate:
        return 0.0, "sources", {"note": "no enemy hits: the player is never afflicted"}
    if name == "chill_or_freeze":
        a, ba, da = _self_ailment("chill", facts, rates, window_s)
        b, bb, db = _self_ailment("freeze", facts, rates, window_s)
        u = 1 - (1 - a) * (1 - b)
        return u, "sources" if "sources" in (ba, bb) else "no source", {"chill": a, "freeze": b, "note": "independent states"}
    if name in ("ignite", "shock"):
        chances, why = _self_chances(facts, rates)
        if chances is None:
            return 0.0, "no source", {"note": why}
        p, thr = chances[name]
        seconds = kw["player_durations"][name]
        stream = up.Stream(hit_rate * p, "enemy hit rate x chance per hit", hit_rate, p, "trial")
        return 1.0 - up.stream_miss(stream, seconds), "sources", {
            "chance_per_hit": p, "duration_s": seconds, "enemy_hits_per_s": hit_rate, "threshold": thr,
            "note": "chance per hit: percent of the player's Ailment Threshold dealt (typed damage after mitigation) over the client's step; "
                    "ignite: Flammability stacks held by earlier hits (steady state)"}
    # chill and freeze: the elemental model with the player's threshold and durations
    snap = facts.elemental
    if snap is None or not facts.taken or not (facts.survival or {}).get("life") or not kw or "player_durations" not in kw:
        return 0.0, "no source", {"note": "needs the elemental ailments snapshot, the enemy hit and the player's life"}
    from fractions import Fraction
    from . import ailments, elemental
    life = facts.survival["life"]
    thr = Fraction(life * kw["player_threshold_life_share"] * max(0.0, 1 + facts.stat_totals.get("ailment_threshold_+%", 0) / 100))
    n = len(snap["ailment_threshold"])
    c = dict(snap["constants"])
    c["BaseChillDuration"] = kw["player_durations"]["chill"]
    c["FreezeDuration"] = kw["player_durations"]["freeze"]
    mine = {**snap, "ailment_threshold": [thr] * n, "poise_threshold": [thr] * n, "constants": c}
    ranges = tuple((t, Fraction(v), Fraction(v)) for t, v in facts.taken.items())
    hit = ailments.HitInput(ranges, Fraction(1), Fraction(0), Fraction(1), Fraction(hit_rate))
    inp = elemental.read_stats([])
    esc = elemental.Scenario(enemy_level=1)
    try:
        if name == "chill":
            r = elemental.chill(mine, inp, hit, esc)
            u = float(r["uptime"]) if r.get("applies") else 0.0
        else:
            r = elemental.freeze(mine, inp, hit, esc, Fraction(0))
            u = float(r["downtime"]) if r.get("applies") else 0.0
    except ValueError as exc:
        return 0.0, "no source", {"note": str(exc)}
    avoid = min(100, facts.stat_totals.get(f"base_avoid_{name}_%", 0))
    return u * (1 - avoid / 100), "sources", {"threshold": float(thr), "duration_s": kw["player_durations"][name],
                                              "note": "elemental model (combat.elemental) with the player's Ailment Threshold and durations"}


def _es_recharge(info, facts, scenario):
    """Energy Shield Recharge starts after the base delay (client popup ESRecharge) with no loss: hits every 1/rate seconds keep it from starting
    unless the gap exceeds the delay, then it has run for min(window, gap - delay) of each gap. The faster start stat divides the delay."""
    kw, s = facts.keywords, facts.survival or {}
    if not kw or "es_recharge_delay_s" not in kw:
        return 0.0, "no source", {"note": "needs the condition keywords snapshot (/2)"}
    if not s.get("energy_shield"):
        return 0.0, "sources", {"note": "no Energy Shield: nothing recharges"}
    rate = facts.enemy_hit_rate if scenario.enemy_hits else None
    if not rate:
        return 0.0, "sources", {"note": "no enemy hits: no Energy Shield is lost, so no recharge starts"}
    rec = (s.get("recovery") or {}).get("recharge_delay_s")  # the leech model's delay (sooner and faster start stats applied) when it is on
    delay = rec if rec is not None else kw["es_recharge_delay_s"] / max(0.01, 1 + facts.stat_totals.get("energy_shield_delay_-%", 0) / 100)
    gap = 1.0 / rate
    return max(0.0, min(float(info[3]), gap - delay)) / gap, "sources", {
        "delay_s": delay, "seconds_between_hits": gap, "note": "regular enemy hits; the recharge starts a delay after the last loss (sooner-start stats not read)"}


def _resource(info, facts, rates, scenario, window_s):
    from . import conditions
    kind = info[2]
    if kind == "es_recharge":
        return _es_recharge(info, facts, scenario)
    s = facts.survival or {}
    if kind == "full_es":
        es = s.get("energy_shield", 0)
        rate = facts.enemy_hit_rate if scenario.enemy_hits else None
        if not es:
            return 0.0, "sources", {"note": "no Energy Shield: never full"}
        if not rate:
            return 1.0, "sources", {"note": "no enemy hits: Energy Shield stays full"}
        return min(1.0, (1.0 / rate) / window_s), "sources", {
            "note": "floor: full until the first enemy hit, no recharge between hits"}
    m = s.get("mana")
    if kind == "not_low_mana":
        u, basis, detail = conditions._low_mana(facts, scenario, window_s)
        return (None if u is None else 1.0 - u), basis, detail
    if not m:
        return 0.0, "no source", {"note": "needs the mana model (ClientScorer(mana=True))"}
    if m.get("cost_resource") == "life" or m["sustains"]:
        return 1.0, "sources", {"note": "regeneration, leech and gain cover the cost: mana stays full"}
    use = rates["use"].events
    return (min(1.0, (1.0 / use) / window_s) if use > 0 else 1.0), "sources", {
        "note": "floor: full until the first use pays its cost, no regeneration"}


_LEECH_STAT = re.compile(r"(?:^|_)(life|mana|energy_shield)_leech_.*permyriad$")


def _leech(kind, facts, rates):
    from . import uptime as up
    kw = facts.keywords
    hit = rates["hit"]
    if not kw or "leech_seconds" not in kw:
        return 0.0, "no source", {"note": "needs the condition keywords snapshot (/2)"}
    rec = ((facts.survival or {}).get("recovery") or {}).get("leech")
    if rec is not None:  # the leech model is on (ClientScorer(leech=)): it matched the stats to the skill's damage types, scope and the enemy's resistance
        have = {r for r, row in rec.items() if row.get("rate", 0) > 0 and (kind == "any" or r == "life")}
        source = "leech model (combat.leech)"
    else:
        have = {st for st, v in facts.stat_totals.items() if v and _LEECH_STAT.search(st) and not st.startswith("virtual_")
                and (kind == "any" or "life_leech" in st)}
        source = "leech stats of the build (damage types not matched to the skill's)"
    if not have:
        return 0.0, "no source", {"note": "no leech in the build"}
    if hit.kind != "trial":
        return 0.0, "no source", {"note": "no hit stream"}
    u = 1.0 - up.stream_miss(hit, kw["leech_seconds"])
    return u, "sources", {"leeching": sorted(have)[:6], "instance_s": kw["leech_seconds"], "source": source,
                          "note": "a hit with leech starts one second of recovery; recovery that stops at full pools is not modelled (an upper bound)"}


def _recent_count(info, facts, rates, scenario, window_s, recently_s=4):
    from . import conditions, uptime as up
    kind = info[2]
    hit, use, kill = rates["hit"], rates["use"], rates.get("kill", up.NONE)
    if kind == "kills":
        r = kill.events
        return None, "sources" if r > 0 else "no source", {"count": int(r * recently_s), "events_per_s": r, "window_s": recently_s,
                                                             "note": "whole kills expected in the window (a lower bound)"}
    if kind == "mana_spent":
        m = (facts.survival or {}).get("mana")
        if not m:
            return None, "no source", {"count": 0, "note": "needs the mana model (ClientScorer(mana=True))"}
        per_s = float(m["cost_per_second"]) if m.get("cost_resource") == "mana" else 0.0
        return None, "sources" if per_s else "no source", {"count": int(per_s * recently_s // info[3]), "spent_per_s": per_s,
                                                           "window_s": recently_s}
    if kind == "spell_crits":
        ok = "Spell" in facts.tags
        r = rates["crit"].events if ok else 0.0
        return None, "sources" if r > 0 else "no source", {"count": int(r * recently_s), "events_per_s": r, "window_s": recently_s,
                                                           "note": "whole critical hits expected in the window (a lower bound)"}
    if kind == "ailment_types":
        total = 0.0
        for n in conditions.ELEMENTAL:
            u, _, _ = conditions._hit_state(n, facts, hit)
            total += u
        return None, "sources" if total else "no source", {"count": int(total), "mean": total,
                                                           "note": "expected number of Elemental Ailments on the enemy, rounded down"}
    raise ValueError(kind)


def _scenario_state(info, facts, scenario):
    name, need, why = info[2], info[3], info[4]
    need = ("Attack",) if need is True else tuple(need or ())  # the skill types the state applies to
    if any(t not in facts.tags for t in need):
        return 0.0, "sources", {"note": f"{name} applies to {' '.join(need)} skills only: the main skill is not one"}
    return 0.0, "no source", {"note": why + ": declare it (Scenario.declared)"}


def _flask_uses(facts, window_s):
    """"while you have no Life Flask uses left": each worn Life flask from full at the start of the window, used whenever it has the
    charges of a use and its recovery has ended (the flask model's use rule), refilled by its charge gain; the share of the window in
    which no Life flask has the charges of a use."""
    if facts.life_flasks_refused:
        return 0.0, "no source", {"refused": list(facts.life_flasks_refused), "note": "the flask model refuses a worn flask: its uses are unknown"}
    life = [r for r in facts.flasks or () if r["kind"] == "life"]
    if not life:
        return 0.0, "no source", {"note": "no Life flask in the build: whether the condition then holds is not in the client's code, so it "
                                          "does not count (Scenario.declared)"}
    empty = None
    for r in life:
        spans = _empty_spans(r, window_s, facts.flask_use_cap)
        empty = spans if empty is None else _intersect(empty, spans)
    share = sum(b - a for a, b in empty) / window_s
    return min(1.0, share), "sources", {"flasks": [r["name"] for r in life], "window_s": window_s,
                                        "note": "from full at the start of the window; a use whenever the charges and the recovery allow it"}


def _empty_spans(row, window_s, use_cap=None):
    """[(start, end)] of the window in which one flask holds fewer charges than a use takes. A use needs the full charges of a use; a free
    use chance lowers what it removes to the expected value. use_cap: the declared most uses per second (`flasks.Scenario.use_rate_cap`)."""
    need = row["charges_used"]
    used = need * (1 - row.get("free_chance_percent", 0) / 100)
    top, gain = row["max_charges"], row["gain"]["per_s"]
    if need <= 0 and top:
        return []
    if not top or top < need:
        return [(0.0, window_s)]  # as `flasks._uses`: it cannot hold the charges of one use
    if used <= 0 or use_cap == 0:
        return []
    wait = max(row.get("recovery_time_s") or 0.0, 1 / use_cap if use_cap else 0.0)
    t, charges, ready, spans = 0.0, float(top), 0.0, []
    for _ in range(100000):
        if t >= window_s:
            break
        if charges + 1e-9 >= need:
            if t + 1e-12 < ready:  # the recovery of the last use still runs
                charges = min(top, charges + gain * (ready - t))
                t = ready
                continue
            charges -= used
            ready = t + wait
            continue
        if gain <= 0:
            spans.append((t, window_s))
            break
        t2 = t + (need - charges) / gain
        spans.append((t, min(t2, window_s)))
        charges, t = need, t2
    return spans


def _intersect(a, b):
    out = []
    for x0, x1 in a:
        for y0, y1 in b:
            lo, hi = max(x0, y0), min(x1, y1)
            if hi > lo:
                out.append((lo, hi))
    return out


def _ignited_seconds(facts, rates):
    """The whole seconds a target has been ignited by you, at the middle of one kill: the ignite uptime times half the time a kill takes
    (monster life over the build's dps), rounded down (a lower bound)."""
    from . import conditions
    u, _, _ = conditions._hit_state("ignite", facts, rates["hit"])
    if not facts.monster_life or not facts.dps:
        return None, "no source", {"count": 0, "note": "needs Build.enemy_level, the monsters snapshot and a dps"}
    kill_s = facts.monster_life / facts.dps
    return None, "sources" if u else "no source", {"count": int(u * kill_s / 2), "ignite_uptime": u, "seconds_per_kill": kill_s,
                                                   "note": "ignited seconds at the middle of a kill, whole seconds"}


DERIVES = ("enemy life", "self ailment", "resource", "leech", "recent count", "scenario state", "declared count", "count", "skill cost",
           "ward", "reservation", "flask", "ailment time")


def derive(info, facts, rates, scenario, window_s):
    family = info[1]
    if family == "enemy life":
        return _enemy_life(info[2], facts)
    if family == "self ailment":
        return _self_ailment(info[2], facts, rates, window_s)
    if family == "resource":
        return _resource(info, facts, rates, scenario, window_s)
    if family == "leech":
        return _leech(info[2], facts, rates)
    if family == "recent count":
        return _recent_count(info, facts, rates, scenario, window_s)
    if family == "scenario state":
        return _scenario_state(info, facts, scenario)
    if family == "declared count":
        name, per, why = info[2], info[3], info[4]
        entry = scenario.counts.get(name)
        if entry is None and name in facts.declared_counts:  # a count the build declares (Build.spirit_inputs)
            entry = (facts.declared_counts[name], "Build.spirit_inputs")
        if entry is None:
            return None, "no source", {"count": 0, "note": why + f": declare Scenario.counts[{name!r}]"}
        return None, "declared", {"count": int(entry[0]) // per, "label": entry[1]}
    if family == "ward":
        from . import ward
        return ward.state(info[2], facts.ward, facts.survival, scenario, window_s)
    if family == "reservation":
        held = [st for st in MANA_RESERVES if facts.stat_totals.get(st)]
        if held:
            return 0.0, "no source", {"stats": held, "note": "the build has a stat that reserves Mana, and how much of the time is not derived: "
                                                             "declare it (Scenario.declared)"}
        return 1.0, "sources", {"note": "nothing in the build reserves Mana: the skills' Reservation column is Spirit (Life where a stat says "
                                        "so) and the build has neither stat that reserves Mana"}
    if family == "flask":
        return _flask_uses(facts, window_s)
    if family == "ailment time":
        return _ignited_seconds(facts, rates)
    if family == "count":
        kw = facts.keywords
        if not kw or "monster_power" not in kw:
            return None, "no source", {"count": 0, "note": "needs the condition keywords snapshot (/2)"}
        return None, "sources", {"count": kw["monster_power"][facts.rarity.lower()], "note": "monster power of the target's rarity (client Power)"}
    if family == "skill cost":
        m = (facts.survival or {}).get("mana")
        if "Spell" not in facts.tags:
            return 0.0, "sources", {"note": "not a Spell"}
        if not m:
            return 0.0, "no source", {"note": "needs the mana model (ClientScorer(mana=True))"}
        return (1.0 if m.get("cost_resource") == "life" else 0.0), "sources", {"cost_resource": m.get("cost_resource")}
    raise ValueError(f"unknown family {family}")
