"""Character defences from class, level, allocated nodes and worn items (#252).

Model: pools are max(round(sum(slot * mult * more) + base * mult * more), minimum); resistances are summed uncapped, then
capped; attributes scale with INC and MORE. Rows come from the client stat lexicon (catalog.passives, catalog.gear)
with scope "all". Nothing here is read by the hit model.
"""
from __future__ import annotations

import math

from ..catalog import armour_bases, class_base, keystones
from ..catalog.item_quality import PER_QUALITY_PCT
from ..catalog.engine_constants import MAX_RESIST_CAP, RESIST_FLOOR
from ..catalog.passives import DEFENCE_NAMES
from . import client_pools, client_rules, defence_taken, modifiers, round3 as round3_module

# Resistance penalties and the base maximum (75) come from the client constants on the class index
# (HideoutResistPenalties, Character.ot). The cap 90 and the floor -200 are the client's:
# functions 0x271e470 (fire; cold 0x271e5c0, lightning 0x271eb00, chaos 0x271f060) and 0x271f8f0, catalog.engine_constants.
RESIST_CAP = MAX_RESIST_CAP
ELEMENTS = ("Fire", "Cold", "Lightning")
RESISTS = ELEMENTS + ("Chaos",)
# Slots whose base type has built-in armour, evasion or energy shield (item:GetArmourDataValue, 1264-1292).
# Their values come from the armour bases snapshot (`armour=`); without it they are not modeled.
BASE_DEFENCE_SLOTS = ("Helmet", "Body Armour", "Gloves", "Boots")
BASE_DEFENCES = "item base defences not modeled"
UNKNOWN_BASE = "item base not in the armour bases snapshot"
# Slots whose item defences are added in this order.
ARMOUR_SLOTS = ("Helmet", "Gloves", "Boots", "Body Armour", "Weapon 2")
# On an item with armour data, the untagged BASE and INC mods named
# Armour, ArmourAndEvasion, Evasion, EnergyShield (flags 0, no tags) as local to the item, so they scale its base
# defences, not the character. `maximum_energy_shield_+%` and `global_armour_evasion_energy_shield_+%` are not
# `IsLocal` in the client, which keeps them global.
LOCAL_NAMES = frozenset({"Armour", "ArmourAndEvasion", "Evasion", "EnergyShield", "ArmourAndEnergyShield",
                         "EvasionAndEnergyShield"})
GLOBAL_ON_ITEMS = frozenset({"maximum_energy_shield_+%", "global_armour_evasion_energy_shield_+%"})
# Names whose MORE rows are summed: pools and attributes.
MORE_NAMES = frozenset({"Life", "Mana", "Spirit", "EnergyShield", "Evasion", "Armour", "ArmourAndEvasion"}
                       | set(class_base.ATTRIBUTES))
# Row names a stat on an item or node can have: kind -> what is summed.
_KINDS = {"BASE": "base", "INC": "inc"}


def _rnd(x):
    """Round half up: floor(x + 0.5) on a double."""
    return math.floor(x + 0.5)


def _sums(rows, skip_more=False):
    """{(name, kind): sum} of the applicable defence rows. skip_more: MORE rows go to _mores instead."""
    out = {}
    for r in rows:
        key = (r["name"], r["kind"])
        if skip_more and r["kind"] == "MORE":
            continue
        if r["kind"] not in _KINDS:
            raise ValueError(f"{r['source']}: unsupported {r['name']} {r['kind']}")
        out[key] = out.get(key, 0) + r["value"]
    return out


def _mores(rows):
    """{name: product of 1 + value / 100} of the MORE rows, in row order."""
    out = {}
    for r in rows:
        if r["kind"] == "MORE":
            out[r["name"]] = out.get(r["name"], 1.0) * (1 + r["value"] / 100)
    return out


def more_factor(mores, names):
    """The product over the names of round(product, 2), each name rounded on its own. No high-precision names are
    modeled."""
    result = 1.0
    for n in names:
        result *= math.floor(mores.get(n, 1.0) * 10 ** 2 + 0.5) / 10 ** 2
    return result


def _pool(sums, names, base, inc, minimum, slots=(), mores=None, added=0):
    """With no conversion, extra or total:
    max(round(sum(slot * mult * more) + base * mult * more), minimum), mult = 1 + inc / 100 (one product
    per slot, unrounded), more = more_factor over names. Names are the row names whose BASE, INC and MORE are
    summed. slots: the item defences in slot order. added: what an increase of one slot alone adds (more still applies)."""
    base += sum(sums.get((n, "BASE"), 0) for n in names)
    inc += sum(sums.get((n, "INC"), 0) for n in names)
    mult, more, total = 1 + inc / 100, more_factor(mores or {}, names), 0
    total += added * more
    for value in slots:
        total += value * mult * more
    return max(_rnd(total + base * mult * more), minimum)


def item_defences(base, rows, quality=0, max_quality=None):
    """{"Armour", "Evasion", "EnergyShield"} of one armour piece.

    base: an armour_bases row. rows: the item's local rows (names in LOCAL_NAMES, BASE or INC; Defences, Ward and
    the per-level names have no row here and count 0). Each defence is round(flat * (1 + inc / 100) * (1 + q / 100)),
    flat = base + its BASE + the hybrid BASE it shares, inc = its INC + the hybrid INC it shares: Armour with
    ArmourAndEvasion and ArmourAndEnergyShield, Evasion with ArmourAndEvasion and EvasionAndEnergyShield, Energy
    Shield with ArmourAndEnergyShield and EvasionAndEnergyShield (2749-2781). Quality must be 0 (2766, 2773), unless max_quality (the
    client maximum, `catalog.item_quality`) is given: then 0..max, a multiplier on the whole defence, as the formula says (engine model
    choice: the client holds no quality table; the oracle fixes the form, docs/evidence/P09-QUALITY-MARKS).
    """
    if max_quality is None:
        if type(quality) is not int or quality != 0:
            raise ValueError(f"item quality {quality!r} is not modeled (must be 0)")
    elif type(quality) is not int or not 0 <= quality <= max_quality:
        raise ValueError(f"item quality {quality!r} is outside 0..{max_quality}")
    s = _sums(rows)
    out = {}
    for name, key, hybrids in (("Armour", "armour", ("ArmourAndEvasion", "ArmourAndEnergyShield")),
                               ("Evasion", "evasion", ("ArmourAndEvasion", "EvasionAndEnergyShield")),
                               ("EnergyShield", "energy_shield", ("ArmourAndEnergyShield", "EvasionAndEnergyShield"))):
        flat = base[key] + s.get((name, "BASE"), 0) + sum(s.get((h, "BASE"), 0) for h in hybrids)
        inc = s.get((name, "INC"), 0) + sum(s.get((h, "INC"), 0) for h in hybrids)
        out[name] = _rnd(flat * (1 + inc / 100) * (1 + quality * PER_QUALITY_PCT / 100))
    return out


def defences(index, class_name, level, nodes, items, passives, gear, resistance_penalty=-60, rewards="all",
             weapons=(), armour=None, conditions=frozenset(), counts=None, jewels=(), jewel_index=None,
             keystone_index=None, round3=False, choices=(), ascendancy=None, item_quality=None, defence_stats=False, rules=None,
             extra_rows=(), asc=None, hit_rules=False):
    """Life, Mana, EnergyShield, Spirit, Armour, Evasion, attributes and resistances of a character.

    index: the class base index (class_base.load). passives, gear: the passive and gear mod indexes.
    nodes: tuple of graph ids. items: tuple of worn items as catalog.gear.item_modifiers takes them, with
    weapons the project_weapons list (a base listed there is a weapon). resistance_penalty: one of the
    ConfigOptions list (0, -10, ..., -60). rewards: the campaign rewards taken ("all" is the client preset,
    None takes none, else a collection of reward ids; catalog.campaign_rewards). Their rows count like node rows.

    Returns {"Life", "Mana", "EnergyShield", "Spirit", "Armour", "Evasion", "attributes": {Str, Dex, Int},
    "resistances": {"Fire": {"total", "max", "capped", "overcap"}, ...}, "applied": [(source, name, kind,
    value)], "ignored": [(source, name, reason)], "refused": [(source, stats, reason)], "partial":
    [(source, stats)]}. "ignored" also lists the reward stats no total reads. total is the uncapped value, capped the value after the maximum and the floor, overcap the
    amount above the maximum. refused covers stats no row stands for and items with base defences (not modeled).
    armour: the armour bases index (armour_bases.load). With it, a worn armour piece adds its base defences with
    its local defence rows applied (item_defences); an item may carry "quality", which must be 0. A base not in
    the index (by id, else unique name) or of a class the slot cannot hold stays refused. Without it every
    armour piece is refused as before.
    conditions: the game's condition strings that hold (typed-hit/7), matched verbatim against the rows' `requires`.
    A row whose every `requires` entry is in the set is taken as an unconditional row; the others stay "conditional row".
    counts: {counted wording: n}. A row that counts something ("per Frenzy Charge") takes its value times n; without the count
    it stays "conditional row".
    "enabled" lists the rows a condition enabled: (source, name, kind, value, requires).
    jewels, jewel_index: jewels in allocated sockets and their catalog.jewels index (#247); their rows count like item rows.
    keystone_index (#258): a catalog.keystones index. The keystone flags of the nodes, items and jewels then change the pools
    (Chaos Inoculation, Iron Reflexes, Blood Magic, Embrace the Night, Giant's Blood, Eldritch Battery) and the result gains "keystones":
    {"flags": [...], "immune": [...]}. Without it nothing changes and the key is absent.
    ascendancy: the build's ascendancy id; with the class name it selects switchable node options when `passives` holds them
    (catalog.passives/3). A /2 passive index ignores both.
    round3 (opt-in, `combat.round3`): attribute choices (`choices`: ((graph id, attribute), ...)), maximum resistance overrides and
    the share of armour that applies to elemental damage (result key "armour_elemental", percent) are read. Without it nothing changes.
    item_quality (opt-in): the `catalog.item_quality.load` maxima; a worn armour piece's "quality" then counts (0..max) instead of
    having to be 0.
    defence_stats (opt-in, #316; needs stat lexicon version 4): damage taken, damage taken as, physical reduction, block, deflection, gain on
    block and recoup rows are read (`combat.defence_taken`); the result gains "mitigation": {"fields": keyword arguments of
    `incoming.Defences`, "sums": the `defence_taken.Mitigation`}. rules: client constants /3 snapshot for the base maximum block and the base
    deflect effect (default: the class index's constants). Without it nothing changes and the key is absent.
    extra_rows (opt-in, #351): rows of the shape of `client_stats.rows` from another source (the buff rows of persistent skills,
    `combat.aura_effects.defence_rows`); they count like node rows. Empty: nothing changes.
    asc (opt-in, #381): the `combat.ascendancy.Plan` of the build; its hooks change the slot values, the inherent attribute bonuses, the
    pool bases and the resistances. None: nothing changes.
    hit_rules (opt-in, #388): the damage that bypasses Energy Shield is read into "rolls" (`combat.client_pools`).
    """
    counts = {} if counts is None else counts
    modifiers.check_inputs(conditions, counts)
    if type(resistance_penalty) is not int or resistance_penalty not in index.constants.resist_penalties:
        raise ValueError(f"resistance_penalty must be one of {index.constants.resist_penalties}")
    c, k = index.constants, index.unsourced
    row, level = class_base._class(index, class_name), class_base._level(level, index)
    got = modifiers.collect(passives, gear, weapons, nodes, items, scope="all", jewels=jewels, jewel_index=jewel_index,
                            **modifiers.options_of(passives, class_name, ascendancy))
    ks = keystones.read(keystone_index, got.rows, defence_stats) if keystone_index is not None else None
    flags = ks.flags if ks is not None else frozenset()
    inherent, client_rows = client_rules.inherent(got, client_rules.INHERENT)  # #388
    rolls, roll_rows = client_rules.rolls(got, flags, conditions, defence_stats, **({} if asc is None else {"doubled_armour_read": True}))
    past, past_rows = client_pools.bypass(got, conditions) if hit_rules else ({}, [])
    rolls = {**rolls, **past}
    client_rows += roll_rows + past_rows
    r3 = round3_module.defence_rows(got.rows, conditions, counts, choices) if round3 else None
    dt = defence_taken.split(got.rows if r3 is None else r3.rest, conditions, counts) if defence_stats else None
    taken, reward_ignored = class_base.reward_rows(index, rewards)
    weapon_ids = {w["base_id"] for w in weapons}
    armour_slots = {it["slot"] for it in items
                    if it["slot"] in BASE_DEFENCE_SLOTS or (it["slot"] == "Weapon 2" and it["base_id"] not in weapon_ids)}
    use, ignored, local, local_rows, applied_local, unsummed = [], [], {}, {}, [], []
    for r in list(dt.rest if dt is not None else got.rows if r3 is None else r3.rest) + list(extra_rows):
        if (r["source"].startswith("item:") and r["source"].split(":", 2)[1] in armour_slots
                and r["name"] in LOCAL_NAMES and r["stat"] not in GLOBAL_ON_ITEMS
                # Only untagged, flag-free mods of these names are local.
                # A condition is a tag too: such a row is global, whether or not the condition holds.
                and not r["tags_required"] and not r["keywords_required"] and not r.get("weapon_class")
                and not r.get("requires")):
            local.setdefault(r["source"], []).append(r["stat"])
            local_rows.setdefault(r["source"].split(":", 2)[1], []).append(r)
        elif r["name"] not in DEFENCE_NAMES and r["name"] not in class_base.ATTRIBUTES:
            ignored.append((r["source"], r["name"], "not a defence stat"))
        elif r.get("unapplied") or r.get("scale"):
            ignored.append((r["source"], r["name"], "unapplied row"))
        elif (r["tags_required"] or r["keywords_required"] or r.get("weapon_class")
              or not modifiers.conditions_hold(r, conditions, counts)):
            ignored.append((r["source"], r["name"], "conditional row"))
        elif r["kind"] not in _KINDS and not (r["kind"] == "MORE" and r["name"] in MORE_NAMES):
            # a defence row the totals cannot take (OVERRIDE, MORE on a resistance): not silently dropped
            unsummed.append((r["source"], r["stat"], f"{r['name']} {r['kind']} not summed"))
        else:
            factor = modifiers.resolve(r, conditions, counts)[1]
            use.append({**r, "value": modifiers.times(r["value"], factor)} if factor != 1 or isinstance(factor, modifiers.Share) else r)
    refused = list(got.refused) + unsummed
    limits, effective = {}, {}
    if item_quality is not None:
        # Weapon quality does not change a defence; it is still checked here with every other worn item (jewellery refuses, a quality
        # above the item's maximum refuses the whole build), so the two paths agree.
        from ..catalog import item_quality as item_quality_catalog
        found = {it["slot"]: item_quality_catalog.limit(it, weapon_ids, item_quality, gear) for it in items}
        limits = {slot: f[2] for slot, f in found.items()}
        effective = {slot: f[1] for slot, f in found.items()}
    slot_values, own = {"Armour": [], "Evasion": [], "EnergyShield": []}, {}
    worn = {it["slot"]: it for it in items if it["slot"] in armour_slots}
    for slot in ARMOUR_SLOTS:
        it = worn.get(slot)
        if it is None:
            continue
        base = None if armour is None else armour_bases.find(armour, it["base_id"])
        if base is None:
            refused += [(src, ",".join(dict.fromkeys(stats)), BASE_DEFENCES) for src, stats in local.items()
                        if src.split(":", 2)[1] == slot]
            refused.append((f"item:{slot}", it["base_id"], BASE_DEFENCES if armour is None else UNKNOWN_BASE))
            continue
        if base["item_class"] not in armour_bases.SLOT_CLASSES[slot]:
            raise ValueError(f"item:{slot}: {it['base_id']} is a {base['item_class']}, not valid in {slot}")
        rows = local_rows.get(slot, [])
        own[slot] = item_defences(base, rows, effective.get(slot, it.get("quality", 0)), None if item_quality is None else limits[slot])
        for name, value in own[slot].items():
            slot_values[name].append(value if asc is None else asc.slot(name, slot, value))
        applied_local += [(r["source"], r["name"], r["kind"], r["value"]) for r in rows]
    counted = use + taken
    attrs = class_base.attributes(index, class_name, [r for r in counted if r["name"] in class_base.ATTRIBUTES])
    s = _sums([r for r in counted if r["name"] in DEFENCE_NAMES], skip_more=True)
    mo = _mores([r for r in use if r["name"] in DEFENCE_NAMES])
    # Base Life and Mana: 12 / 4 per level on the client base, Str and Int bonuses (catalog.engine_constants).
    # Campaign reward rows are in `s` with the node and item rows.
    # Giant's Blood (engine model choice): the client text says the inherent life of Strength is halved. The client constant
    # life_per_strength is 2, so the engine gives exactly 1 life per Strength; the text does not settle the rounding of an odd
    # constant. Checked by the oracle: oracle.txt rows */keystone_giants_blood (Life 699 to 684 on mace_strike_phys_pct).
    per_strength = k["life_per_strength"] / 2 if "strength_life_halved" in flags else k["life_per_strength"]
    life_add = 0 if asc is None else asc.base_life()
    life = _pool(s, ("Life",), row["base_life"] + c.life_per_level * level + per_strength * client_rules.life_points(attrs, inherent) + life_add, 0, 1, mores=mo)
    mana_add, shield_add = (0, 0) if asc is None else (asc.per_life("Mana", life), asc.per_life("EnergyShield", life))
    mana_base = row["base_mana"] + c.mana_per_level * level + k["mana_per_intelligence"] * client_rules.mana_points(attrs, inherent) + mana_add
    if "es_to_mana" in flags:
        # Eldritch Battery (engine model choice): the client text says 100% of maximum Energy Shield converts to maximum Mana.
        # The energy shield base (each worn slot's value and the flat rows) joins the mana base before the mana modifiers, so
        # mana increases and more rows scale it, and energy shield increases and more rows do not carry over; the text does
        # not settle that order. Checked by the oracle: oracle.txt rows */keystone_eldritch_battery (Mana 336 to 347).
        mana_base += sum(slot_values["EnergyShield"]) + s.get(("EnergyShield", "BASE"), 0) + shield_add
    mana = _pool(s, ("Mana",), mana_base, 0, 1, mores=mo)
    spirit = _pool(s, ("Spirit",), 0, 0, 1, mores=mo)
    # 1378-1457: BASE of Armour and ArmourAndEvasion, INC of the same names (Defences is not a modeled name).
    if "evasion_to_armour" in flags:
        # Iron Reflexes (engine model choice): the client text says all Evasion Rating converts to Armour. The engine adds the
        # evasion base (each slot's and the global one) to the armour base before the armour modifiers, so armour increases and
        # more rows scale it; evasion is 0. The client text does not settle that order. Checked by the oracle: oracle.txt rows
        # */keystone_iron_reflexes (Armour 216 to 410, Evasion 194 to 0 on fireball_fire_nodes+body).
        evasion_base = c.base_evasion_rating + sum(s.get((n, "BASE"), 0) for n in ("Evasion", "ArmourAndEvasion"))
        armour_total = _pool(s, ("Armour", "ArmourAndEvasion"), evasion_base, 0, 0,
                             slot_values["Armour"] + slot_values["Evasion"], mo)
        evasion = 0
    else:
        armour_total = _pool(s, ("Armour", "ArmourAndEvasion"), 0, 0, 0, slot_values["Armour"], mo)
        evasion = _pool(s, ("Evasion", "ArmourAndEvasion"), c.base_evasion_rating, 0, 0, slot_values["Evasion"], mo)
    shield = 0 if "es_to_mana" in flags else _pool(s, ("EnergyShield",), shield_add, 0, 0, slot_values["EnergyShield"], mo,
                                                       0 if asc is None else asc.focus_shield())
    res = {}
    if asc is not None:
        asc.resistances(s, counted)
    for name in RESISTS:
        elemental = name in ELEMENTS
        names = (f"{name}Resist",) + (("ElementalResist",) if elemental else ())
        maxes = (f"{name}ResistMax",) + (("ElementalResistMax",) if elemental else ())
        base = sum(s.get((n, "BASE"), 0) for n in names)
        if elemental:
            base += resistance_penalty
        # 934-948: total = base * max(1 + inc / 100, 0), truncated toward zero (m_modf); 951-967: max, floor, overcap.
        inc = max(1 + sum(s.get((n, "INC"), 0) for n in names) / 100, 0)
        total = math.trunc(base * inc)
        if asc is not None:
            total = asc.resist_total(name, total)
        top = math.trunc(min(RESIST_CAP, c.player_max_resist + sum(s.get((n, "BASE"), 0) for n in maxes)))
        if r3 is not None and f"{name}ResistMax" in r3.max_resist:
            top = r3.max_resist[f"{name}ResistMax"]
        res[name] = {"total": total, "max": top, "capped": max(min(total, top), RESIST_FLOOR),
                     "overcap": max(0, total - top)}
    applied = [(r["source"], r["name"], r["kind"], r["value"]) for r in use] + applied_local + client_rows
    mitigation = None
    if dt is not None:
        applied += [(src, name, kind, value) for src, _, name, kind, value in dt.applied]
        ignored += dt.ignored
        mitigation = {"fields": defence_taken.fields(dt.mitigation, armour_total, evasion, rules or c), "sums": dt.mitigation}
    if r3 is not None:
        applied += r3.applied
        ignored += r3.ignored
    if ks is not None:
        # Pool overrides come last: the client text sets Maximum Life to 1, no Mana and no Spirit, whatever the modifiers say.
        # Chaos immunity is reported in result["keystones"]["immune"], not as a resistance (see client_score).
        if "life_is_1" in flags:
            life = 1
        if "no_mana" in flags:
            mana = 0
        if "no_spirit" in flags:
            spirit = 0
        applied += ks.applied(keystones.DEFENCE_FLAGS)
    enabled = [(r["source"], r["name"], r["kind"], r["value"], tuple(r["requires"])) for r in use if r.get("requires")]
    return {"Life": life, "Mana": mana, "EnergyShield": shield, "Spirit": spirit, "Armour": armour_total,
            "Evasion": evasion, "attributes": attrs, "resistances": res, "applied": applied,
            "ignored": ignored + reward_ignored, "refused": refused, "partial": list(got.partial) + (ks.partial if ks is not None else []),
            "items": own,  # {slot: its own Armour, Evasion and Energy Shield} (#372)
            "enabled": enabled, **({} if r3 is None else {"armour_elemental": r3.armour_elemental}),
            **({} if mitigation is None else {"mitigation": mitigation}), **({"rolls": rolls} if rolls else {}),
            **({} if ks is None else {"keystones": {"flags": sorted(flags),
                                                    "immune": ["chaos"] if "chaos_immune" in flags else []}})}
