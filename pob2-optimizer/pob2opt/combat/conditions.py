"""Conditions of modifier rows beyond charges, derived from the build and the scenario (#343, opt-in, scoring side only).

`classify(wording)` returns ("derived", family, detail...) for a wording this module derives, else None. `derive(info, facts, ...)`
gives its (uptime or count, basis, detail). `combat.uptime` calls both; `ClientScorer.score_uptime` builds the `Facts`. Nothing
in the hit model changes.

Families (client sources in docs/specs/condition-derivations.md):
* skill: "with Lightning Skills": the skill's own types (ActiveSkillType ids) have the type. 0 or 1.
* gear: "while Dual Wielding", "while holding a Shield", "while wielding a Quarterstaff", "with Unarmed Attacks": the worn items. 0 or 1.
* pool: "per 10 Dexterity", "per 100 of your maximum Life", "per Level": the count is floor(total / N) of the unconditioned build.
* life: "while on Low Life": the stat that makes you count as on Low Life (1), else the time a window of enemy hits leaves life at or below
  the client threshold (35 percent); "while you have Energy Shield": the pool.
* enemy state: "against Bleeding Enemies", "against Shocked Enemies": 1 - (1 - p)^n over the hits in the state's duration (p the chance per
  hit from the ailment model or the build's chance stats, n hits in the duration), the same trial rule as "recently".
* space: "while Surrounded", "against Enemies within 2m", "while there are no Enemies within 3m": the scenario's enemy distances and the
  target distance, against the client's thresholds (Surrounded: 5 enemies within 3 metres; Presence: 4 metres).
* movement: "while moving", "while stationary": `Scenario.moving_share` (the route).
* enemy kind: "against Unique Enemies": `Build.rarity`; "against Undead enemies": `Scenario.enemy_types`.
* #357, in `combat.condition_states`: enemy life (Opening Blows, enemies on Full or Low Life), self ailments (Ignited, Shocked, Chilled, Frozen),
  resources (Full Energy Shield, Full Mana), leech, more counts (devotion, resistance, item defences), counts of recent events, and the
  states and counts the scenario declares.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

FAMILIES = ("skill", "gear", "pool", "life", "enemy state", "space", "movement", "enemy kind", "enemy life", "self ailment", "resource", "leech",
            "recent count", "scenario state", "declared count", "count", "skill cost", "ward", "reservation", "flask", "ailment time")

_SKILL = re.compile(r"^(?:with|for) (?P<w>[A-Za-z]+(?: Attack)?) Skills?$|^with (?P<w2>Warcries)$", re.I)
# the worn class sets of a named weapon wording: ItemClasses ids of the client's plural weapon words (`catalog.condition_keywords.WEAPON_WORDS`)
_WEAPON = {"quarterstaff": ("quarterstaves",), "staff": ("staves", "quarterstaves"), "maces or sceptres": ("maces", "sceptres")}
_GEAR = re.compile(r"^while (Dual Wielding)$|^while (holding a Shield)$|^while wielding an? (Quarterstaff|Staff|Martial Weapon)$|"
                   r"^with (Maces or Sceptres|Ranged Weapons)$|^with (Unarmed) Attacks$|^while your (Off Hand) is empty$", re.I)
_POOL = re.compile(r"^per (?P<n>\d+) (?P<p>Strength|Dexterity|Intelligence|Spirit|Evasion Rating)(?: you have)?$|"
                   r"^per (?P<n2>\d+) (?:of your )?maximum (?P<p2>Life|Mana)$|^per (?P<p3>Level)$|^per (?P<p4>Equipped Item)$", re.I)
_POOL_KEY = {"strength": "Str", "dexterity": "Dex", "intelligence": "Int", "spirit": "Spirit", "evasion rating": "Evasion",
             "life": "Life", "mana": "Mana"}
_LIFE = re.compile(r"^(?:while |when )?on (Low) Life$", re.I)
_ES = re.compile(r"^while you have Energy Shield$", re.I)
_MANA = re.compile(r"^(?:while |when )?on Low Mana$", re.I)
_SHAPE = re.compile(r"^while Shapeshifted$", re.I)
# states of the enemy with a derivation: the wording's word -> state name
_STATE_WORDS = {"bleeding": "bleed", "ignited": "ignite", "burning": "ignite", "shocked": "shock", "frozen": "freeze",
                "blinded": "blind", "dazed": "daze", "taunted": "taunt", "chilled": "chill", "maimed": "maim", "hindered": "hinder",
                "immobilised": "immobilised", "stunned": "heavy_stun", "heavy stunned": "heavy_stun", "pinned": "pin"}
_ENEMY_STATE = re.compile(r"^against (?P<s>Bleeding|Ignited|Burning|Shocked|Frozen|Blinded|Dazed|Taunted|Chilled|Maimed|Hindered|Immobilised|Heavy Stunned|Stunned|Pinned) enem(?:y|ies)$|"
                          r"^for Enemies (?P<s2>Blinded|Ignited|Frozen|Immobilised|Pinned) by you$|^for Enemies you (?P<s3>Shock)$|"
                          r"^against Enemies affected by (?P<g>Elemental )?Ailments$", re.I)
_WITHIN = re.compile(r"^(?:against Enemies|on targets) within (?P<n>\d+) ?(?:m|metres)$", re.I)
_FURTHER = re.compile(r"^against Enemies further than (?P<n>\d+)m$", re.I)
_NONE_WITHIN = re.compile(r"^while there are no Enemies within (?P<n>\d+)m$", re.I)
_PER_ENEMY = re.compile(r"^per Enemy within (?P<n>\d+) metres$", re.I)
_PRESENCE = re.compile(r"^(?:against targets|for Enemies) in your Presence$", re.I)
_MOVING = re.compile(r"^while (moving|stationary)$", re.I)
_KIND = re.compile(r"^against (Rare and Unique|Rare or Unique|Unique|Rare) (?:E|e)nemies$|^against (Undead|Demons)(?: enemies)?$", re.I)
ELEMENTAL = ("ignite", "shock", "freeze", "chill")
ALL_AILMENTS = ("ignite", "bleed", "poison", "shock", "freeze", "chill")
IMMOBILISED = ("freeze", "electrocute", "pin", "heavy_stun")  # client popup Immobilised: Frozen, Pinned, Heavy Stunned or Electrocuted


@dataclass(frozen=True)
class Facts:
    """What `ClientScorer.score_uptime` knows about the build, the enemy and the scenario for these conditions.

    keywords: the `catalog.condition_keywords` snapshot or None. tags: the skill's ActiveSkillType ids. weapons: (slot, class id) of the
    worn weapons. shield: a shield (not a focus) in the off hand. offhand_empty. level, items. pools: {Str, Dex, Int, Life, Mana, Spirit,
    Evasion, Armour, EnergyShield} of the unconditioned build. low_life_stat: the build has the stat that makes it count as on Low Life.
    survival: the unconditioned score's survival dict. states: {state: {"chance", "duration_s", "basis", "reason"}} of the enemy states
    with a derivation. rarity, enemy_types, distance: the enemy and the target (metres) as declared in the build and scenario."""

    keywords: dict | None = None
    tags: frozenset = frozenset()
    weapons: tuple = ()
    shield: bool = False
    offhand_empty: bool = True
    level: int = 0
    items: int = 0
    pools: dict = field(default_factory=dict)
    low_life_stat: bool = False
    survival: dict | None = None
    states: dict = field(default_factory=dict)
    rarity: str = "Normal"
    distance: float | None = None
    # #357: totals of the stat ids of the build, the monster of the build's enemy level, the build's average hit, the enemy's hit on the player
    # (damage per type that reaches the pools), the enemy's hit rate and the elemental snapshot (player ailments)
    stat_totals: dict = field(default_factory=dict)
    monster_life: float | None = None
    hit_damage: float | None = None
    taken: dict = field(default_factory=dict)
    enemy_hit_rate: float | None = None
    elemental: dict | None = None
    # #357 (remaining): the Runic Ward pool (`combat.ward.pool`), the flask model's rows (None: no flask model), counts the build declares
    # (`Build.spirit_inputs`) and the unconditioned dps
    ward: dict | None = None
    flasks: tuple | None = None
    declared_counts: dict = field(default_factory=dict)
    dps: float | None = None
    # the reasons of worn Life flasks the flask model refuses, and the declared most uses per second of a flask (`flasks.Scenario.use_rate_cap`)
    life_flasks_refused: tuple = ()
    flask_use_cap: float | None = None


def classify(wording):
    """("derived", family, ...) when this module derives the wording, else None."""
    w = wording.strip()
    from . import condition_states
    m = _SKILL.match(w)
    if m:
        words = (m.group("w") or m.group("w2")).lower().split()
        if all(x in SKILL_VOCAB for x in words):
            return ("derived", "skill", tuple(words))
        return condition_states.classify(w)
    m = _GEAR.match(w)
    if m:
        return ("derived", "gear", next(g for g in m.groups() if g).lower())
    m = _POOL.match(w)
    if m:
        if m.group("p3"):
            return ("derived", "pool", "Level", 1)
        if m.group("p4"):
            return ("derived", "pool", "Items", 1)
        key = (m.group("p") or m.group("p2")).lower()
        return ("derived", "pool", _POOL_KEY[key], int(m.group("n") or m.group("n2")))
    m = _LIFE.match(w)
    if m:
        return ("derived", "life", m.group(1).lower())
    if _ES.match(w):
        return ("derived", "life", "es")
    if _MANA.match(w):
        return ("derived", "life", "low_mana")
    if _SHAPE.match(w):
        return ("derived", "skill", ("shapeshift",), "form")
    m = _ENEMY_STATE.match(w)
    if m:
        if m.group("g") is not None or w.lower().endswith("ailments"):
            return ("derived", "enemy state", "elemental" if m.group("g") else "any")
        return ("derived", "enemy state", _STATE_WORDS[(m.group("s") or m.group("s2") or {"shock": "shocked"}[m.group("s3").lower()]).lower()])
    for rx, kind in ((_WITHIN, "within"), (_FURTHER, "further"), (_NONE_WITHIN, "none_within"), (_PER_ENEMY, "per_enemy")):
        m = rx.match(w)
        if m:
            return ("derived", "space", kind, int(m.group("n")))
    if re.match(r"^while Surrounded$", w, re.I):
        return ("derived", "space", "surrounded", 0)
    if _PRESENCE.match(w):
        return ("derived", "space", "presence", 0)
    m = _MOVING.match(w)
    if m:
        return ("derived", "movement", m.group(1).lower())
    m = _KIND.match(w)
    if m:
        kind = (m.group(1) or m.group(2)).lower()
        return ("derived", "enemy kind", {"rare and unique": "rarity:Rare,Unique", "rare or unique": "rarity:Rare,Unique", "unique": "rarity:Unique", "rare": "rarity:Rare",
                                          "undead": "type:Undead", "demons": "type:Demon"}[kind])
    return condition_states.classify(w)


def _vocab():
    from ..catalog import condition_keywords
    return {k: v for k, v in condition_keywords.SKILL_WORDS.items()}


SKILL_VOCAB = _vocab()


def sources_of(info):
    """What a derived condition reads, for the report."""
    return {"family": info[1], "key": list(map(str, info[2:]))}


def _weapon_classes(facts):
    return [c for _, c in facts.weapons if c]


def _gear(kind, facts):
    kw = facts.keywords
    if not kw:
        return None, "needs the condition keywords snapshot (client weapon lists)"
    from . import modifiers
    from ..catalog import condition_keywords as ck
    classes = _weapon_classes(facts)
    martial = [c for c in classes if c in kw["weapons"]["martial"]]
    if kind == "dual wielding":
        n = kw["weapons"]["dual_wield_weapons"]
        return (1.0 if len(martial) >= n else 0.0), f"{n} Martial Weapons, one in each hand (client popup DualWield)"
    if kind == "holding a shield":
        return (1.0 if facts.shield else 0.0), "a shield in the off hand"
    if kind == "unarmed":
        armed = [c for c in classes if c in kw["weapons"]["martial"] or c in kw["weapons"]["caster"]]
        return (1.0 if not armed else 0.0), "no equipped Martial or Caster Weapon (client popup Unarmed)"
    if kind == "off hand":
        return (1.0 if facts.offhand_empty else 0.0), "nothing in the off hand"
    if kind == "martial weapon":
        return (1.0 if martial else 0.0), "a Martial Weapon equipped (client popup MartialWeapon)"
    if kind == "weapons":
        ok = bool(martial) and "Attack" in facts.tags
        return (1.0 if ok else 0.0), "an Attack with a Martial Weapon equipped (client popup MartialWeapon: Martial Weapons can be used to Attack)"
    if kind == "ranged weapons":
        ranged = [c for c in classes if c in modifiers.WEAPON_CLASS_FLAGS and not modifiers.WEAPON_CLASS_FLAGS[c][1]]
        return (1.0 if ranged else 0.0), "a ranged weapon class equipped"
    allowed = {c for w in _WEAPON[kind] for c in ck.WEAPON_WORDS[w]}
    return (1.0 if any(c in allowed for c in classes) else 0.0), "worn weapon class " + "/".join(sorted(allowed))


def _hit_state(name, facts, hit, seconds=None):
    """(uptime, detail) of an enemy state of the skill's hits: 1 - (1 - p)^n over the hits in the state's duration."""
    from . import uptime as up
    st = facts.states.get(name)
    if st is not None and st.get("uptime") is not None:  # a model that gives the time in the state directly (freeze buildup cycle)
        return float(st["uptime"]), "sources", {"state": name, "chance_basis": st["basis"], "duration_s": st.get("duration_s")}
    if st is None or not st.get("chance") or st.get("duration_s") is None:
        why = (st or {}).get("reason") or "no chance to inflict it in the build"
        return 0.0, "no source", {"state": name, "note": why}
    p = hit.p * st["chance"] if hit.kind == "trial" else 0.0
    stream = up.Stream(hit.events * st["chance"], hit.basis, hit.trials, p, hit.kind)
    u = 1.0 - up.stream_miss(stream, st["duration_s"])
    return u, "sources", {"state": name, "chance_per_hit": float(st["chance"]), "duration_s": float(st["duration_s"]),
                          "hits_per_s": hit.trials, "chance_basis": st["basis"]}


def _low_life(facts, scenario, window_s):
    pct = facts.keywords["low_life_pct"] if facts.keywords else None
    if facts.low_life_stat:
        return 1.0, "sources", {"note": "a worn stat makes you count as on Low Life"}
    if pct is None:
        return 0.0, "no source", {"note": "needs the condition keywords snapshot (Low Life threshold)"}
    s = facts.survival
    ttd = (s or {}).get("time_to_death")
    if not scenario.enemy_hits or not s or ttd in (None, float("inf")):
        return 0.0, "sources", {"note": "no enemy hit kills: life stays above the threshold", "threshold_pct": pct}
    life, es = s["life"], s["energy_shield"]
    need = (es + life * (100 - pct) / 100) / (es + life) if es + life else 1.0  # share of the time to death that takes life to the threshold
    t_low = need * ttd
    u = max(0.0, min(window_s, ttd) - t_low) / window_s
    return min(1.0, u), "sources", {"threshold_pct": pct, "seconds_to_low_life": t_low, "seconds_to_death": ttd,
                                    "note": "upper bound: damage taken with no recovery between hits, until the end of the window or death"}


def _low_mana(facts, scenario, window_s):
    pct = facts.keywords["low_mana_pct"] if facts.keywords else None
    m = (facts.survival or {}).get("mana")
    if pct is None:
        return 0.0, "no source", {"note": "needs the condition keywords snapshot (Low Mana threshold)"}
    if not m:
        return 0.0, "no source", {"note": "needs the mana model (ClientScorer(mana=True))"}
    if m.get("cost_resource") == "life" or m["sustains"]:
        return 0.0, "sources", {"note": "regeneration, leech and gain cover the cost: mana does not fall", "threshold_pct": pct}
    t_empty = m["seconds_to_empty"]
    t_low = (100 - pct) / 100 * t_empty
    return min(1.0, max(0.0, window_s - t_low) / window_s), "sources", {
        "threshold_pct": pct, "seconds_to_low_mana": t_low, "seconds_to_empty": t_empty,
        "note": "mana falls at the net cost rate from full; the share of the survival window at or below the threshold"}


MULTIPLY_FIRST_POOL = ("Block", 2)  # the wordings of `modifiers.MULTIPLY_FIRST`


def derive(info, facts, rates, scenario, window_s):
    """(uptime or None, basis, detail) of a derived condition. A count has uptime None and detail["count"]."""
    from . import condition_states
    _, family = info[0], info[1]
    key = info[2:]
    if family == "skill":
        need = [SKILL_VOCAB[x] for x in key[0]] if len(key) == 1 else [("Shapeshift",)]  # the form: a Shapeshift skill is the main skill
        ok = all(any(t in facts.tags for t in ts) for ts in need)
        return (1.0 if ok else 0.0), "sources", {"skill_types": sorted(facts.tags)[:12], "needs": [list(n) for n in need]}
    if family == "gear":
        u, note = _gear(key[0], facts)
        if u is None:
            return 0.0, "no source", {"note": note}
        return u, "sources", {"note": note, "weapons": [list(w) for w in facts.weapons]}
    if family == "pool":
        total = {"Level": facts.level, "Items": facts.items}.get(key[0], facts.pools.get(key[0]))
        if total is None:
            return None, "no source", {"count": 0, "note": f"no {key[0]} total"}
        n = key[1]
        if key == MULTIPLY_FIRST_POOL:
            return None, "sources", {"count": int(total), "total": total, "per": n,
                                     "note": "one pass: the total; the row multiplies by it before it divides (modifiers.MULTIPLY_FIRST)"}
        return None, "sources", {"count": int(total // n), "total": total, "per": n,
                                 "note": "one pass: the total of the build without the counted rows"}
    if family == "life":
        if key[0] == "low":
            return _low_life(facts, scenario, window_s)
        if key[0] == "low_mana":
            return _low_mana(facts, scenario, window_s)
        if key[0] == "es":
            es = (facts.survival or {}).get("energy_shield", 0)
            return (1.0 if es else 0.0), "sources", {"energy_shield": es}
    if family in condition_states.DERIVES:
        return condition_states.derive(info, facts, rates, scenario, window_s)
    if family == "enemy state":
        hit = rates["hit"]
        if key[0] == "immobilised":
            miss, parts = 1.0, {}
            for n in IMMOBILISED:
                u, _, d = _hit_state(n, facts, hit)
                miss *= 1.0 - u
                parts[n] = round(u, 6)
            return 1.0 - miss, "sources" if any(parts.values()) else "no source", {
                "states": parts, "note": "Immobilised is Frozen, Pinned, Heavy Stunned or Electrocuted (client popup); independent states"}
        if key[0] in ("elemental", "any"):
            names = ELEMENTAL if key[0] == "elemental" else ALL_AILMENTS
            miss, parts = 1.0, {}
            for n in names:
                u, _, d = _hit_state(n, facts, hit)
                miss *= 1.0 - u
                parts[n] = round(u, 6)
            return 1.0 - miss, "sources" if any(parts.values()) else "no source", {"states": parts, "note": "independent states"}
        return _hit_state(key[0], facts, hit)
    if family == "space":
        kind, n = key
        kw = facts.keywords
        near = lambda m: sum(1 for d in scenario.enemy_distances if d <= m)  # noqa: E731
        if kind == "surrounded":
            if not kw:
                return 0.0, "no source", {"note": "needs the condition keywords snapshot"}
            if not scenario.enemy_distances:
                return 0.0, "no source", {"note": "no enemy layout declared (Scenario.enemy_distances)"}
            need, m = kw["surrounded"]["enemies"], kw["surrounded"]["metres"]
            return (1.0 if near(m) >= need else 0.0), "declared", {"enemies_within": near(m), "needs": need, "metres": m,
                                                                  "label": "Scenario.enemy_distances"}
        if kind == "none_within":
            if not scenario.enemy_distances:
                return 0.0, "no source", {"note": "no enemy layout declared (Scenario.enemy_distances)"}
            return (1.0 if near(n) == 0 else 0.0), "declared", {"label": "Scenario.enemy_distances"}
        if kind == "per_enemy":
            return None, "declared", {"count": near(n), "label": "Scenario.enemy_distances"}
        if facts.distance is None:
            return 0.0, "no source", {"note": "no target distance (Build.distance)"}
        if kind == "presence":
            if not kw:
                return 0.0, "no source", {"note": "needs the condition keywords snapshot"}
            n = kw["presence_metres"]
            return (1.0 if facts.distance <= n else 0.0), "declared", {"metres": n, "target_metres": facts.distance, "label": "Build.distance"}
        ok = facts.distance <= n if kind == "within" else facts.distance > n
        return (1.0 if ok else 0.0), "declared", {"target_metres": facts.distance, "label": "Build.distance"}
    if family == "movement":
        share = scenario.moving_share
        if share is None:
            return (0.0 if key[0] == "moving" else 1.0), "no source", {"note": "no route declared (Scenario.moving_share): never moving"}
        return (share if key[0] == "moving" else 1.0 - share), "declared", {"label": "Scenario.moving_share"}
    if family == "enemy kind":
        kind, _, vals = key[0].partition(":")
        values = vals.split(",")
        held = facts.rarity in values if kind == "rarity" else any(v in scenario.enemy_types for v in values)
        return (1.0 if held else 0.0), "declared", {"label": "Build.rarity" if kind == "rarity" else "Scenario.enemy_types"}
    raise ValueError(f"unknown family {family}")


# --- recent events ---------------------------------------------------------------------------------------------------------

# "if you've <phrase> recently": phrase -> event name. The rate of each is built by `event_streams`.
EVENTS = ((re.compile(r"^dealt a melee hit$", re.I), "melee_hit"),
          (re.compile(r"^dealt a projectile attack hit$", re.I), "projectile_attack_hit"),
          (re.compile(r"^dealt a non-critical hit$", re.I), "non_crit_hit"),
          (re.compile(r"^cast a spell$", re.I), "cast_spell"),
          (re.compile(r"^attacked$", re.I), "attack"),
          (re.compile(r"^used a movement skill$", re.I), "use_movement"),
          (re.compile(r"^used an? (fire|cold) skill$", re.I), "use_{0}"),
          (re.compile(r"^(ignited|shocked|frozen|chilled) an enemy$", re.I), "inflict_{0}"),
          (re.compile(r"^killed an? (bleeding|cursed|taunted) enemy$", re.I), "kill_{0}"),
          (re.compile(r"^dodge rolled$", re.I), "dodge_roll"),
          (re.compile(r"^triggered a skill$", re.I), "trigger"),
          (re.compile(r"^consumed a corpse$", re.I), "corpse"),
          (re.compile(r"^summoned a totem$", re.I), "totem"),
          (re.compile(r"^consumed an elemental infusion$", re.I), "consume_infusion"),
          (re.compile(r"^used a skill from ready stance$", re.I), "ready_stance"),
          (re.compile(r"^shapeshifted to an animal form$", re.I), "shapeshift"),
          (re.compile(r"^hit an enemy with a melee attack$", re.I), "melee_hit"),
          (re.compile(r"^been heavy stunned$", re.I), "been_heavy_stunned"),
          (re.compile(r"^successfully parried$", re.I), "parry"),
          (re.compile(r"^blocked a hit with a blocking skill$", re.I), "active_block"),
          (re.compile(r"^collected an? (fire|cold|lightning) infusion$", re.I), "collect_infusion_{0}"))
DECLARED_EVENTS = ("dodge_roll", "trigger", "corpse", "totem", "consume_infusion", "ready_stance", "been_heavy_stunned", "parry", "active_block",
                   "collect_infusion_fire", "collect_infusion_cold", "collect_infusion_lightning")
_INFLICT = {"ignited": "ignite", "shocked": "shock", "frozen": "freeze", "chilled": "chill"}


def event_name(phrase):
    for rx, name in EVENTS:
        m = rx.match(phrase)
        if m:
            arg = m.group(1).lower() if m.groups() else None
            if arg and name.startswith("inflict_"):
                return "inflict_" + _INFLICT[arg]
            return name.format(arg) if arg else name
    return None


def event_streams(facts, rates, scenario):
    """{event name: Stream} of the recent events this module reads, from the hit, use and kill streams and the enemy states."""
    from . import uptime as up
    hit, use, kill = rates["hit"], rates["use"], rates.get("kill", up.NONE)
    crit_p = rates["crit"].p if rates["crit"].p is not None else 0.0
    tags = facts.tags

    def none(why):
        return up.Stream(0.0, "no source: " + why, None, None, "none")

    def when(ok, stream, why):
        return stream if ok else none(why)
    out = {"melee_hit": when("Melee" in tags, hit, "not a Melee skill"),
           "projectile_attack_hit": when("Projectile" in tags and "Attack" in tags, hit, "not a Projectile Attack"),
           "cast_spell": when("Spell" in tags, use, "not a Spell"), "attack": when("Attack" in tags, use, "not an Attack"),
           "use_movement": when("Movement" in tags, use, "not a Movement skill"),
           "use_fire": when("Fire" in tags, use, "not a Fire skill"), "use_cold": when("Cold" in tags, use, "not a Cold skill"),
           "shapeshift": when("Shapeshift" in tags, use, "not a Shapeshift skill")}
    hp = hit.p or 0.0
    out["non_crit_hit"] = (up.Stream(hit.trials * (hp - crit_p), "hit rate x chance of a hit that is not critical", hit.trials,
                                     hp - crit_p, "trial") if hit.kind == "trial" else none("no hit stream"))
    for state in ("ignite", "shock", "freeze", "chill"):
        st = facts.states.get(state)
        if st and st.get("chance") and hit.kind == "trial":
            c = float(st["chance"])
            out["inflict_" + state] = up.Stream(hit.events * c, f"hit rate x chance to {state} per hit", hit.trials, hp * c, "trial")
        elif st and st.get("events_per_s"):
            out["inflict_" + state] = up.Stream(float(st["events_per_s"]), st["basis"], None, None, "poisson")
        else:
            out["inflict_" + state] = none("no chance to " + state)
    for state, word in (("bleed", "bleeding"), ("taunt", "taunted")):
        u, basis, _ = _hit_state(state, facts, hit) if hit.kind == "trial" else (0.0, "no source", {})
        out["kill_" + word] = (up.Stream(kill.events * u, f"kill rate x {word} enemy uptime", None, None, "poisson")
                               if kill.events and u else none(f"no kills of {word} enemies"))
    out["kill_cursed"] = none("curses are not read from the build")
    for name in DECLARED_EVENTS:
        out[name] = (up.Stream(float(scenario.events[name]), "declared", None, None, "poisson") if name in scenario.events
                     else none(f"declare Scenario.events[{name!r}] (events per second)"))
    return out


def scenario_only(info):
    """True when the condition depends on scenario inputs only: space, movement, enemy kind and the declared player events (no build source)."""
    if info is None:
        return False
    if info[0] == "derived":
        from . import condition_states
        return info[1] in ("space", "movement", "enemy kind") or condition_states.scenario_only(info)
    return info[0] == "recent" and info[1] in DECLARED_EVENTS
