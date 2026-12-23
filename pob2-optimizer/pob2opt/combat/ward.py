"""Runic Ward: the pool of a build and the share of time it is full, low or missing (#357, opt-in, scoring side only).

Client sources (docs/specs/condition-derivations.md, model choices 37 to 39):
* KeywordPopups Ward: "Runic Ward is a last line of protection, absorbing fatal damage instead of your Life ... Runic Ward constantly
  regenerates at a default rate of 5% per second". LowWard: "You are on Low Runic Ward if you have 35% of your maximum Runic Ward or less"
  (both parsed into `catalog.condition_keywords` /3).
* ArmourTypes.Ward: the Ward of an armour base (`catalog.armour_bases`).
* Stats read: READ below. The maximum is 0x264c310, the regeneration 0x2657f80 with 0x2658770 and 0x2658940 (it also adds
  `virtual_ward_recovery_rate_+%`, always 0: the client registers it with no input and a function that returns 0, 0xae670), the cost
  0x27d38d0, the Ward of an item per level 0x2b5b6d0.
* CostTypes Ward, WardPercent, WardPerMinute: what the main skill spends (`catalog.skill_costs`).

The pool is not part of the survival model: Ward does not change Life, Energy Shield or the time to death, so default scores stay.
"""
from __future__ import annotations

import math

READ = ("local_ward", "local_ward_+%", "base_maximum_ward", "base_maximum_life_%_to_gain_as_maximum_ward", "maximum_ward_+%",
        "ward_regeneration_rate_+%", "base_ward_regeneration_per_minute", "ward_rune_maximum_ward_+%_final", "ward_regeneration_rate_is_doubled",
        "ward_+_per_armour_and_evasion_rating_on_body_armour", "ward_+_per_maximum_energy_shield_on_body_armour",
        "local_hand_wraps_ward_per_2_levels", "base_ward_cost_efficiency_+%", "ward_regeneration_rate_+%_if_have_crit_recently",
        "ward_regeneration_rate_+%_while_sprinting", "recover_X_ward_on_block")
NOT_READ = ("local_socketable_%_maximum_weapon_damage_to_gain_as_maximum_ward", "ward_cost_+", "ward_can_overcap", "cannot_recover_ward",
            "ward_regeneration_rate_+1%_final_per_x%_ward_lost_from_hits_up_to_100%", "ward_regeneration_rate_-1%_per_X_maximum_ward",
            "base_ward_regeneration_per_minute_%", "recover_ward_as_well_as_mana_from_mana_regeneration")
LOCAL = ("local_ward", "local_ward_+%", "local_hand_wraps_ward_per_2_levels")


def _rnd(x):
    return math.floor(x + 0.5)


def pool(stats, items, armour, life, keywords, cost=None, uses_per_s=0.0, *, level=0, item_defences=None, crit_recently=0.0, sprinting=False):
    """{"maximum", "regen_per_s", "spend_per_s", "cost_per_use", "uses_per_s", "low_pct", "pieces", "not_read"} of a build, or None
    without the /3 keywords snapshot.

    stats: [(source, stat id, value)] of the build (item mods carry the source "item:<slot>:<mod>"). items: the worn items (slot, base_id).
    armour: the armour bases index (None: no base Ward is read). life: maximum Life. cost: {"flat", "percent", "per_s"} of the main skill's
    Ward cost (CostTypes Ward, WardPercent, WardPerMinute), None when it costs no Ward. uses_per_s: uses of the main skill per second.

    Each worn armour piece gives round((base Ward + its local_ward) x (1 + its local_ward_+% / 100)), as the other local defences of an item
    (the executable sends local_ward_+% through the item's local defence function, 0x2b5b420, the one its Armour goes through).
    The maximum is round((pieces + base_maximum_ward + Life x base_maximum_life_%_to_gain_as_maximum_ward / 100 + the body armour gains) x
    (1 + maximum_ward_+% / 100) x (1 + ward_rune_maximum_ward_+%_final / 100)); a body armour gain is its value for each whole 5 of the piece's
    Armour and Evasion, or Energy Shield (item_defences: {slot: {"Armour", "Evasion", "EnergyShield"}}).
    Regeneration is (the client's default percent of the maximum per second + base_ward_regeneration_per_minute / 60) x (1 + the increases /
    100), doubled by ward_regeneration_rate_is_doubled. crit_recently: the share of time with a critical hit in the past 4 s. The cost of a use
    is divided by 1 + base_ward_cost_efficiency_+% / 100. level: the character's, for the items that gain Ward per 2 levels."""
    if not keywords or "ward" not in keywords:
        return None
    from ..catalog import armour_bases
    pieces, local = [], {}
    for src, st, v in stats:
        if st in LOCAL and src.startswith("item:"):
            slot = src.split(":", 2)[1]
            local.setdefault(slot, {}).setdefault(st, 0)
            local[slot][st] += v
    for it in items:
        slot = it.get("slot")
        row = (armour_bases.find(armour, it["base_id"]) if armour is not None and slot in armour_bases.SLOT_CLASSES
               and isinstance(it.get("base_id"), str) else None)
        own = local.get(slot, {})
        base = (row["ward"] if row else 0) + own.get("local_ward", 0) + own.get("local_hand_wraps_ward_per_2_levels", 0) * level // 2
        if base:
            pieces.append([slot, _rnd(base * (1 + own.get("local_ward_+%", 0) / 100))])  # rounded per item, as its local defences
    total = {}
    for src, st, v in stats:
        if st in READ and not st.startswith("local_"):
            total[st] = total.get(st, 0) + v
    base = sum(v for _, v in pieces) + total.get("base_maximum_ward", 0) + (life or 0) * total.get("base_maximum_life_%_to_gain_as_maximum_ward", 0) / 100
    body = (item_defences or {}).get("Body Armour", {})
    base += int(body.get("Armour", 0) + body.get("Evasion", 0)) // 5 * total.get("ward_+_per_armour_and_evasion_rating_on_body_armour", 0)
    base += int(body.get("EnergyShield", 0)) // 5 * total.get("ward_+_per_maximum_energy_shield_on_body_armour", 0)
    maximum = max(0, _rnd(base * max(0.0, 1 + total.get("maximum_ward_+%", 0) / 100) * max(0.0, 1 + total.get("ward_rune_maximum_ward_+%_final", 0) / 100)))
    inc = total.get("ward_regeneration_rate_+%", 0) + crit_recently * total.get("ward_regeneration_rate_+%_if_have_crit_recently", 0)
    inc += total.get("ward_regeneration_rate_+%_while_sprinting", 0) if sprinting else 0
    regen = maximum * keywords["ward"]["regen_pct_per_s"] / 100 + total.get("base_ward_regeneration_per_minute", 0) / 60
    regen = max(0.0, regen * max(0.0, 1 + inc / 100)) * (2 if total.get("ward_regeneration_rate_is_doubled") else 1)
    cost = cost or {}
    per_use = cost.get("flat", 0) + cost.get("percent", 0) * maximum / 100
    if per_use:
        saved = 100 + total.get("base_ward_cost_efficiency_+%", 0)
        per_use = per_use * 100 / saved if saved > 0 else math.inf  # 0x27d38d0: the largest number, so the skill cannot be paid
    spend = per_use * uses_per_s + cost.get("per_s", 0)
    return {"maximum": maximum, "regen_per_s": regen, "spend_per_s": spend, "cost_per_use": per_use, "uses_per_s": uses_per_s,
            "low_pct": keywords["ward"]["low_pct"], "pieces": pieces, "on_block": total.get("recover_X_ward_on_block", 0),
            "not_read": sorted({st for _, st, v in stats if v and st in NOT_READ})}


def state(kind, ward, survival, scenario, window_s):
    """(uptime, basis, detail) of "while on full Runic Ward" (kind "full"), "while on Low Runic Ward" ("low") and "while missing Runic Ward"
    ("missing").

    Ward falls only when the main skill spends it or when a hit would be fatal (client: it absorbs fatal damage instead of Life). Spending:
    each use takes its cost, which regenerates in cost / regeneration seconds, so the share of time below full is spend / regeneration
    (at most 1). Fatal damage: with enemy hits that kill within the window (the survival model's time to death T, which has no Ward), the
    Ward takes the damage from T on at the rate Life and Energy Shield were lost, so it is not full after T. Low Runic Ward: the time the
    net loss (spend plus the damage after T, less regeneration) takes the Ward to the threshold, and the dip of one use when its cost
    alone passes the threshold. Upper bounds for low and missing (no other Ward recovery is read)."""
    if ward is None:
        return 0.0, "no source", {"note": "needs the condition keywords snapshot (/3) for the Ward rules"}
    top = ward["maximum"]
    if top <= 0:
        return 0.0, "sources", {"note": "no Runic Ward: the build has no maximum Ward, so it is never full, low or missing"}
    regen, spend = ward["regen_per_s"], ward["spend_per_s"]
    s = survival or {}
    ttd = s.get("time_to_death")
    fatal = ttd if scenario.enemy_hits and ttd not in (None, float("inf")) and ttd < window_s else None
    spend_share = (min(1.0, spend / regen) if regen > 0 else 1.0) if spend > 0 else 0.0
    before = fatal if fatal is not None else window_s
    full = before / window_s * (1 - spend_share)
    detail = {"maximum_ward": top, "regen_per_s": regen, "spend_per_s": spend, "fatal_at_s": fatal, "below_full_from_spending": spend_share,
              "not_read": ward.get("not_read", [])}
    if kind == "full":
        return full, "sources", {**detail, "note": "full unless the skill spends Ward or a hit is fatal"}
    if kind == "missing":
        return 1.0 - full, "sources", {**detail, "note": "missing after a spend until it regenerates, and after a fatal hit"}
    drop = top * (100 - ward["low_pct"]) / 100
    damage = (s.get("life", 0) + s.get("energy_shield", 0)) / fatal if fatal else 0.0
    net1, net2 = spend - regen, spend + damage - regen
    t_low = None
    if net1 > 0 and (fatal is None or drop / net1 <= fatal):
        t_low = drop / net1
    elif fatal is not None and net2 > 0:
        t_low = fatal + (drop - max(0.0, net1) * fatal) / net2
    by_drain = max(0.0, window_s - t_low) / window_s if t_low is not None else 0.0
    dip = ward["cost_per_use"] - drop
    by_use = min(1.0, ward["uses_per_s"] * dip / regen) if dip > 0 and regen > 0 and ward["uses_per_s"] else 0.0
    return min(1.0, max(by_drain, by_use)), "sources", {**detail, "threshold_pct": ward["low_pct"], "seconds_to_low": t_low,
                                                          "note": "net loss to the threshold, or the dip of one use"}
