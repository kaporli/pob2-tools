"""Counts and conditions a build's own gear and gems fix (#352, opt-in with a `catalog.item_properties/2` snapshot): the scorer adds them to what
the build declares, in `score` and in every state of `score_uptime`.

  "for Body Armour" ("Body Armour grants ..."): a Body Armour is worn;
  "for each Unique Item Equipped": worn items marked `unique`;
  "per Equipped Item with a Lightning Resistance Modifier" (and Fire, Cold): worn items with a mod the client tags with that resistance
  (`Mods.ImplicitTags`): all Elemental Resistances, two-element, maximum and minion resistances too, penetration not;
  "per Connected Red Support Gem" (and Green, Blue): supports of that colour on the scored skill. The glossary text ConnectedGem calls gems
  connected when one is socketed into the other or both into a third;
  "per Red Support Gem Socketed", "if you have at least N Red Support Gems Socketed": supports of that colour on every skill the build lists.

The colour of a support is the client's (`SkillGems.GemColour`: 1 the Strength, 2 the Dexterity, 3 the Intelligence gems).
Model choices: a socketed core is not a modifier of the item; supports of skills the build does not list are not counted (a floor). A count the build
declares itself wins. The Fire with Lightning and Cold with Lightning Resistance pairs are read with the round 3 lexicon only.
"""
from __future__ import annotations

import re

COLOURS = {1: "Red", 2: "Green", 3: "Blue"}
AT_LEAST = re.compile(r"^if you have at least (\d+) (Red|Green|Blue|Red, Green and Blue) Support Gems Socketed$")
THRESHOLDS = tuple(f"if you have at least {n} {c} Support Gems Socketed" for n in (5, 10) for c in ("Red", "Green", "Blue", "Red, Green and Blue"))
BODY, UNIQUE = "for Body Armour", "for each Unique Item Equipped"
RESIST_ITEM = {e: f"per Equipped Item with a {e.capitalize()} Resistance Modifier" for e in ("fire", "cold", "lightning")}
WORDS = frozenset({BODY, UNIQUE, *RESIST_ITEM.values(), *THRESHOLDS} | {f"per Connected {c} Support Gem" for c in COLOURS.values()}
                  | {f"per {c} Support Gem Socketed" for c in COLOURS.values()})
READER = "equipment counts (combat/equipment_counts.py, opt-in item properties)"
CLAIMS = ("fire_and_cold_resist_+_per_equipped_item_with_a_lightning_resistance_mod",
          "fire_and_lightning_resist_+_per_equipped_item_with_a_cold_resistance_mod",
          "cold_and_lightning_resist_+_per_equipped_item_with_a_fire_resistance_mod",
          "skills_gain_critical_strike_chance_+%_per_sockted_or_adjacent_blue_support_gem",
          "skills_gain_damage_+%_per_sockted_or_adjacent_red_support_gem",
          "skills_gain_skill_speed_+%_per_sockted_or_adjacent_green_support_gem",
          "additional_maximum_all_elemental_resistances_%_if_at_least_5_red_green_blue_supports_socketed",
          "maximum_cold_resistance_+%_if_at_least_5_blue_supports_socketed", "maximum_fire_resistance_+%_if_at_least_5_red_supports_socketed",
          "maximum_lightning_resistance_+%_if_at_least_5_green_supports_socketed", "maximum_cold_resistance_+1_per_X_corresponding_support",
          "maximum_fire_resistance_+1_per_X_corresponding_support", "maximum_lightning_resistance_+1_per_X_corresponding_support",
          "maximum_life_+%_if_10_red_supports_socketed", "body_armour_grants_x_base_fire_damage_resistance_%",
          "body_armour_grants_x_maximum_life_+%", "body_armour_grants_x_strength_+%", "intelligence_+%_per_equipped_unique")

# Counted over every skill of the build: only the scored skill's supports are known without `Build.buffs` and `Build.reservations`.
MORE_THAN_ONE_SKILL = tuple(s for s in CLAIMS if "supports_socketed" in s or s.endswith("_corresponding_support"))
OTHER_SKILLS = "needs the supports of other skills, listed only with the opt-in buffs or spirit models (Build.buffs, Build.reservations)"


def claims():
    """{stat id: (status, reader, reason)} for the coverage map."""
    return {s: ("partial", READER, OTHER_SKILLS) if s in MORE_THAN_ONE_SKILL else ("modeled", READER, "") for s in CLAIMS}


def _colours(effects, table):
    out = dict.fromkeys(COLOURS.values(), 0)
    for effect in effects:
        name = COLOURS.get(table.get(effect))
        if name:
            out[name] += 1
    return out


def derive(build, gear, props):
    """(conditions, {wording: count}) of the build; ((), {}) without the gem colours of a /2 snapshot."""
    table = props.gem_colours
    if table is None:
        return frozenset(), {}
    linked = [e for e, _ in build.supports]
    every = linked + [s if isinstance(s, str) else s[0] for x in (*build.buffs, *build.reservations) for s in getattr(x, "supports", ())]
    own, total = _colours(linked, table), _colours(every, table)
    total["Red, Green and Blue"] = min(total.values())
    held = {w for w in THRESHOLDS if total[AT_LEAST.match(w).group(2)] >= int(AT_LEAST.match(w).group(1))}
    if any(i.get("slot") == "Body Armour" for i in build.items):
        held.add(BODY)
    counts = {UNIQUE: sum(1 for i in build.items if i.get("unique"))}
    for element, wording in RESIST_ITEM.items():
        counts[wording] = sum(1 for i in build.items if any(m.get("mod_id") in props.resist_mods[element] for m in i.get("mods", ())))
    counts.update({f"per Connected {c} Support Gem": n for c, n in own.items()})
    counts.update({f"per {c} Support Gem Socketed": total[c] for c in COLOURS.values()})
    return frozenset(held), counts


def extend(build, gear, conditions, counts):
    """(conditions, counts) with the build's own counts beside the declared ones."""
    props = getattr(gear, "itemprops", None)
    if props is None:
        return conditions, counts
    held, found = derive(build, gear, props)
    return frozenset(conditions) | held, {**found, **counts} if found else counts
