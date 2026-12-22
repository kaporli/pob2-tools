"""Charge generators, maxima, duration modifiers and the "recently" window read from the client (#309).

What the client holds, and where:
* base maximum of each charge type: `max_<type>_charges` in Character.ot (also in `catalog.skill_charges`);
* "recently" is "within the last four seconds": the glossary string `TutorialPanelGlossaryContent80` of ClientStrings;
* the generator, maximum and duration stats listed below: each id must exist in the Stats table, and its English text in
  `Data/StatDescriptions/stat_descriptions.csd` is kept in the snapshot so the rule can be read there.
The base charge duration is in the `Charges` row of KeywordPopups ("Charges last for 15 seconds by default", #318). It is not in
Character.ot, GameConstants, the BuffTemplates rows of the three charge buffs or the stat descriptions (searched). A `/3` snapshot
(`build` with the KeywordPopups table, and `capture`) holds it as `base_duration`; a `/2` snapshot has none, so a scenario then
declares it (`combat.uptime.Scenario.duration_s`, which also overrides the client value).

The classification of each stat (charge type, trigger, chance or always) is engine vocabulary read off the stat text. The
snapshot checks the id exists in the client and keeps the text. See docs/specs/condition-uptime.md.

`/4` (#363) adds Rage and three charge rules. Rage: base maximum, loss per minute and loss delay from GameConstants
(`BaseMaximumRage`, `BaseRageLossPerMinute`, `BaseRageLossDelayMs`), the more Attack damage per Rage and the one Rage-granting
Hit per interval from the `Rage` row of KeywordPopups (its maximum, loss and delay must equal the GameConstants rows). The charge
rules: a generator of a random charge type, "Cannot gain <type> Charges" and the supports' "Supported Skills cannot generate
<type> Charges". See docs/specs/charges-economy.md.
"""
from __future__ import annotations

import hashlib
import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.charge_sources/2"
SCHEMA_DURATION = "catalog.charge_sources/3"
SCHEMA_RAGE = "catalog.charge_sources/4"
SCHEMAS = (SCHEMA, SCHEMA_DURATION, SCHEMA_RAGE)
POPUP_ID = "Charges"
CHARACTER = "Metadata/Characters/Character.ot"
CSD = "Data/StatDescriptions/stat_descriptions.csd"
RECENTLY_ID = "TutorialPanelGlossaryContent80"
TYPES = ("power", "frenzy", "endurance")
MAXIMA = {t: f"max_{t}_charges" for t in TYPES}
# trigger: hit (a hit of the skill), crit, melee_crit, kill, hit_taken, block, stun. kind: "chance" (the value is a percent
# chance per event) or "always" (one charge per event whatever the value).
GENERATORS = {}
for _t in TYPES:
    GENERATORS[f"add_{_t}_charge_on_critical_strike"] = (_t, "crit", "always")
    GENERATORS[f"add_{_t}_charge_on_melee_critical_strike"] = (_t, "melee_crit", "always")
    GENERATORS[f"add_{_t}_charge_on_skill_hit_%"] = (_t, "hit", "chance")
    GENERATORS[f"add_{_t}_charge_on_kill"] = (_t, "kill", "always")
GENERATORS.update({
    "chance_to_gain_endurance_charge_on_block_%": ("endurance", "block", "chance"),
    "add_frenzy_charge_when_hit_%": ("frenzy", "hit_taken", "chance"),
    "gain_power_charge_when_hit_%": ("power", "hit_taken", "chance"),
    "chance_to_gain_endurance_charge_on_bow_crit_%": ("endurance", "bow_crit", "chance"),
    "chance_to_gain_endurance_charge_on_armour_break_%": ("endurance", "armour_break", "chance"),
    "add_frenzy_charge_on_enemy_block": ("frenzy", "enemy_block", "always"),
    "add_power_charge_when_kill_shocked_enemy": ("power", "kill_shocked", "always"),
    "add_frenzy_charge_on_consuming_corpse_%_chance": ("frenzy", "corpse", "chance"),
    # "Consumes Parried on Hit to grant {0} Frenzy Charge" (the Frenzied Riposte support): {0} charges per event.
    "consume_parry_debuff_on_hit_to_gain_X_frenzy_charges": ("frenzy", "consume_parried", "count"),
    "add_power_charge_on_critical_strike_%": ("power", "crit", "chance"),
    "chance_to_gain_endurance_charge_on_crit_%": ("endurance", "crit", "chance"),
    "chance_to_gain_endurance_charge_on_melee_crit_%": ("endurance", "melee_crit", "chance"),
    "add_power_charge_on_hit_%": ("power", "hit", "chance"),
    "add_frenzy_charge_on_kill_%_chance": ("frenzy", "kill", "chance"),
    "add_power_charge_on_kill_%_chance": ("power", "kill", "chance"),
    "endurance_charge_on_kill_%": ("endurance", "kill", "chance"),
    "chance_to_gain_endurance_charge_when_hit_%": ("endurance", "hit_taken", "chance"),
    "power_charge_on_block_%_chance": ("power", "block", "chance"),
    "chance_to_gain_power_charge_on_stun_%": ("power", "stun", "chance"),
})
TRIGGERS = ("hit", "crit", "melee_crit", "bow_crit", "kill", "hit_taken", "block", "stun", "armour_break", "enemy_block",
            "kill_shocked", "corpse", "consume_parried")
# "Gain a Charge every {0} milliseconds": one charge per period, a regular stream (the value is the period in ms).
PERIODIC = {f"body_armour_implicit_gain_{t}_charge_every_x_ms": t for t in TYPES}
PERIODIC.update({"ancestral_spirit_gain_endurance_charge_every_x_ms": "endurance",
                 "supported_offerings_grant_you_a_powercharge_every_x_ms": "power"})
# Chance not to consume the charges of a type on use (all types: no type prefix), and the flag that none are consumed.
SKIP = {f"base_{t}_charge_skip_consume_chance_%": t for t in TYPES}
SKIP.update({f"{t}_charge_skip_consume_chance_%": t for t in TYPES})
SKIP["charge_skip_consume_chance_%"] = "all"
CANNOT_CONSUME = ("cannot_consume_power_frenzy_endurance_charges", "virtual_cannot_consume_power_frenzy_endurance_charges")
# Stats that make hits count as consuming Parried: the Greentusk unique ("All Hits count as Consuming the Parried Debuff while in
# your Main Hand") and the virtual stat it resolves to. They enable the consume_parried trigger at the hit stream.
# stat id -> (trigger, main hand only). Greentusk: "while in your Main Hand", so its mod counts on the Weapon 1 slot only.
ENABLERS = {"local_unique_greentusk": ("consume_parried", True), "virtual_hits_count_as_consuming_parry": ("consume_parried", False)}
# "{0}% chance when you gain a Charge to gain an additional Charge": the charges per gain event become 1 + chance.
MORE = {f"chance_to_gain_1_more_{t}_charge_%": t for t in TYPES}
MORE["chance_to_gain_1_more_charge_%"] = "all"
# "{0}% increased Charge Duration": the increases of a type and of all types add.
DURATION = {"power_charge_duration_+%": ("power",), "endurance_charge_duration_+%": ("endurance",),
            "base_frenzy_charge_duration_+%": ("frenzy",), "charge_duration_+%": TYPES, "base_charge_duration_+%": TYPES}
# #363. "{0}% chance to gain a Power, Frenzy, or Endurance Charge on kill": one charge of a random type per event (trigger, kind).
RANDOM = {"power_frenzy_or_endurance_charge_on_kill_%": ("kill", "chance")}
# "Cannot gain Power Charges": no charge of the type is gained. "Supported Skills cannot generate Frenzy Charges" (a support's
# constant stat): the events of the supported skill (its hits, crits and kills) give no charge of the type.
CANNOT_GAIN = {f"cannot_gain_{t}_charges": t for t in TYPES}
NO_GENERATE = {f"skill_cannot_generate_{t}_charges": t for t in TYPES}
# Rage (#363): stat id -> (role, scope) in `combat.rage`. hit: Rage per Hit of the skill (scope any, attack, melee, melee axe, or the
# main hand weapon's local stat); when_hit: Rage when Hit by an Enemy; the maximum, the loss, the effect and the two gain rules.
RAGE = {"base_gain_x_rage_on_hit": ("hit", "any"), "gain_x_rage_on_attack_hit": ("hit", "attack"),
        "gain_x_rage_on_melee_hit": ("hit", "melee"), "gain_x_rage_on_hit_with_axes": ("hit", "melee_axe"),
        "local_gain_X_rage_on_hit": ("hit", "main_hand"), "gain_x_rage_when_hit": ("when_hit", ""),
        "maximum_rage": ("maximum", ""), "maximum_rage_+_while_wielding_axe": ("maximum", "axe"),
        "maximum_rage_is_doubled": ("doubled", ""), "rage_decay_speed_+%": ("loss_speed", ""), "no_inherent_rage_loss": ("no_loss", ""),
        "rage_loss_delay_ms_+": ("delay", ""), "rage_loss_delay_recovery_rate_+%": ("delay_speed", ""),
        "rage_effect_+%": ("effect", ""), "gain_max_rage_on_rage_gain_from_hit_%_chance": ("to_maximum", ""),
        "lose_all_rage_on_reaching_maximum_rage": ("lose_all", ""), "keystone_druidic_rage": ("druidic", "")}
RAGE_GAME = ("BaseMaximumRage", "BaseRageLossPerMinute", "BaseRageLossDelayMs")
RAGE_POPUP = "Rage"
STATS = tuple(sorted(set(GENERATORS) | set(MORE) | set(DURATION) | set(MAXIMA.values()) | set(PERIODIC) | set(SKIP)
                     | set(CANNOT_CONSUME) | set(ENABLERS) | set(RANDOM) | set(CANNOT_GAIN) | set(NO_GENERATE) | set(RAGE)))
TABLES = (("Stats", ("Id",)), ("ClientStrings", ("Id", "Text")), ("KeywordPopups", ("Id", "Definition")),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet")), ("GrantedEffectStatSets", ("ConstantStats", "ConstantStatsValues", "ImplicitStats")),
          ("Mods", ("Id", *[f"Stat{k}" for k in range(1, 6)], *[f"Stat{k}Value" for k in range(1, 6)])),
          ("SoulCoreStats", ("SoulCore", "Stats", "StatsValues")), ("SoulCores", ("BaseItemType",)), ("BaseItemTypes", ("Id",)),
          ("GameConstants", ("Id", "Value", "Divisor")))


def maxima(ot_text):
    out = {}
    for t, name in MAXIMA.items():
        found = re.findall(r"^\s*" + name + r"\s*=\s*(\d+)\s*$", ot_text.replace("\r", ""), re.M)
        if len(found) != 1:
            raise ValueError(f"{name} not found once in Character.ot")
        out[t] = int(found[0])
    return out


def wording(csd_text, stat):
    """First English line of the stat's description, or "" when the client has none (the stat exists without text)."""
    text = csd_text.replace("\r", "")
    m = re.search(r"^\t1 " + re.escape(stat) + r"$", text, re.M)
    if not m:
        return ""
    found = re.search(r'\n\t\t[^\n"]*"([^"]*)"', text[m.end():m.end() + 900])
    return found.group(1) if found else ""


WORDS = {"four": 4, "eight": 8, "two": 2, "three": 3, "five": 5, "six": 6, "ten": 10}


def recently(strings):
    """(seconds, text) of the glossary entry for "Recently": 'a keyword which is short for "within the last four seconds"'."""
    text = next((r["Text"] for r in strings if r["Id"] == RECENTLY_ID), None)
    m = re.search(r"within the last (\w+) seconds", text or "")
    if not m or m.group(1) not in WORDS:
        raise ValueError("the Recently glossary entry is not as expected")
    return WORDS[m.group(1)], text


def sources(stat_ids, tables):
    """{"supports", "mods", "soul_cores"}: the stats of this module on supports (constant stats of the stat set, and its implicit
    stats as 1), on mods
    (Mods to Stats, by mod id, values as [min, max]) and on soul cores (SoulCoreStats, by base item id; the bonded stats are
    not read). Only stats in `STATS` are kept. Empty without tables."""
    if not tables:
        return {"supports": {}, "mods": {}, "soul_cores": {}}
    wanted = {i for i, n in enumerate(stat_ids) if n in set(STATS)}
    sets = tables["GrantedEffectStatSets"]
    supports = {}
    for e in tables["GrantedEffects"]:
        if not e["IsSupport"] or type(e["StatSet"]) is not int or not 0 <= e["StatSet"] < len(sets):
            continue
        row = sets[e["StatSet"]]
        found = [[stat_ids[s], v] for s, v in zip(row["ConstantStats"], row["ConstantStatsValues"]) if s in wanted]
        # #363: a flag the client lists without a value (ImplicitStats, e.g. Ferocity's "cannot generate Frenzy Charges") reads as 1.
        found += [[stat_ids[s], 1] for s in row.get("ImplicitStats") or () if s in wanted]
        if found:
            supports[e["Id"]] = found
    mods = {}
    for m in tables["Mods"]:
        found = []
        for k in range(1, 6):
            s, v = m[f"Stat{k}"], m[f"Stat{k}Value"]
            if s in wanted:
                found.append([stat_ids[s], list(v) if isinstance(v, (list, tuple)) else [v, v]])
        if found:
            mods[m["Id"]] = found
    cores, base = {}, tables["BaseItemTypes"]
    for r in tables["SoulCoreStats"]:
        found = [[stat_ids[s], v] for s, v in zip(r["Stats"], r["StatsValues"]) if s in wanted]
        ref = tables["SoulCores"][r["SoulCore"]]["BaseItemType"]
        if found:
            cores.setdefault(base[ref]["Id"], []).extend(found)
    return {"supports": dict(sorted(supports.items())), "mods": dict(sorted(mods.items())), "soul_cores": dict(sorted(cores.items()))}


def base_duration(popups):
    """{"seconds", "source", "text_sha256"} from the Charges keyword popup: 'Charges last for 15 seconds by default'."""
    text = next((r["Definition"] for r in popups if r["Id"] == POPUP_ID), None)
    m = re.search(r"Charges last for (\d+) seconds by default", re.sub(r"\s+", " ", text or ""))
    if not m:
        raise ValueError("the Charges keyword popup is not as expected")
    return {"seconds": int(m.group(1)), "source": f"KeywordPopups.{POPUP_ID}",
            "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}


_RAGE_TEXT = (("more_attack_damage_pct", r"Rage grants (\d+)% more \[Attack(?:\|Attack)?\] damage per 1 Rage"),
              ("maximum", r"By default, you have (\d+) maximum Rage"),
              ("loss_interval_s", r"lose 1 Rage every ([\d.]+) seconds"),
              ("loss_delay_s", r"Rage loss is paused for (\d+) seconds upon gaining Rage, or after taking damage"),
              ("hit_interval_s", r"Only one \[Hit\] every ([\d.]+) seconds can cause you to gain Rage"))


def rage(popups, game_rows):
    """The Rage rules: GameConstants (maximum, loss per minute, loss delay) and the KeywordPopups `Rage` text (more Attack damage per
    Rage, one Rage-granting Hit per interval). The text's own maximum, loss and delay must equal the GameConstants rows."""
    rows = {r["Id"]: r for r in game_rows}
    absent = [g for g in RAGE_GAME if g not in rows]
    if absent:
        raise ValueError(f"GameConstants rows not in the client: {absent}")
    game = {g: rows[g]["Value"] / rows[g]["Divisor"] for g in RAGE_GAME}
    text = next((r["Definition"] for r in popups if r["Id"] == RAGE_POPUP), "") or ""
    flat = re.sub(r"\s+", " ", text)
    said = {}
    for key, rx in _RAGE_TEXT:
        m = re.search(rx, flat)
        if not m:
            raise ValueError(f"the Rage keyword popup no longer states {key}")
        said[key] = float(m.group(1))
    if (said["maximum"] != game["BaseMaximumRage"] or abs(60 / said["loss_interval_s"] - game["BaseRageLossPerMinute"]) > 1e-9
            or said["loss_delay_s"] * 1000 != game["BaseRageLossDelayMs"]):
        raise ValueError("the Rage keyword popup and GameConstants disagree")
    return {"maximum": int(game["BaseMaximumRage"]), "loss_per_minute": game["BaseRageLossPerMinute"],
            "loss_delay_ms": game["BaseRageLossDelayMs"], "more_attack_damage_pct": said["more_attack_damage_pct"],
            "hit_interval_s": said["hit_interval_s"],
            "sources": {"game_constants": list(RAGE_GAME), "popup": f"KeywordPopups.{RAGE_POPUP}",
                        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}}


def build(ot_text, csd_text, stat_ids, strings, tables=None):
    """The snapshot body from the client texts and tables (pure; `capture` reads them). With the KeywordPopups table it is `/3`, with
    GameConstants as well `/4` (Rage and the random, cannot gain and cannot generate charge rules)."""
    popups = (tables or {}).get("KeywordPopups")
    game_rows = (tables or {}).get("GameConstants")
    known = set(stat_ids)
    missing = [s for s in STATS if s not in known]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    seconds, text = recently(strings)
    gens = {s: {"charge": c, "trigger": g, "kind": k, "wording": wording(csd_text, s),
                            "classified_by_id": not wording(csd_text, s)} for s, (c, g, k) in sorted(GENERATORS.items())}
    schema = SCHEMA if popups is None else SCHEMA_DURATION if game_rows is None else SCHEMA_RAGE
    extra = {}
    if schema == SCHEMA_RAGE:
        extra = {"random": {s: {"trigger": g, "kind": k, "wording": wording(csd_text, s)} for s, (g, k) in sorted(RANDOM.items())},
                 "cannot_gain": {s: {"charge": t, "wording": wording(csd_text, s)} for s, t in sorted(CANNOT_GAIN.items())},
                 "no_generate": {s: {"charge": t, "wording": wording(csd_text, s)} for s, t in sorted(NO_GENERATE.items())},
                 "rage": {**rage(popups, game_rows),
                          "stats": {s: {"role": r, "scope": sc, "wording": wording(csd_text, s)} for s, (r, sc) in sorted(RAGE.items())}}}
    return {"schema": schema, "character_maxima": maxima(ot_text), "recently_seconds": seconds, "recently_text": text,
            "generators": gens,
            "more": {s: {"charge": t, "wording": wording(csd_text, s)} for s, t in sorted(MORE.items())},
            "duration": {s: {"charges": list(t), "wording": wording(csd_text, s)} for s, t in sorted(DURATION.items())},
            "maximum": {s: {"charge": t, "wording": wording(csd_text, s)} for t, s in MAXIMA.items()},
            "periodic": {s: {"charge": t, "wording": wording(csd_text, s)} for s, t in sorted(PERIODIC.items())},
            "skip_consume": {s: {"charge": t, "wording": wording(csd_text, s)} for s, t in sorted(SKIP.items())},
            "cannot_consume": {s: {"wording": wording(csd_text, s)} for s in CANNOT_CONSUME},
            "enablers": {s: {"trigger": t, "main_hand_only": mh, "wording": wording(csd_text, s)} for s, (t, mh) in sorted(ENABLERS.items())},
            **sources(stat_ids, tables),
            "base_duration": None if popups is None else base_duration(popups),
            **({"base_duration_note": "no client source found; declared in the uptime scenario"} if popups is None else {}), **extra}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (CHARACTER, CSD), TABLES)
    for path in (CHARACTER, CSD):
        if raw["contents"].get(path) is None:
            raise ValueError(f"{path} not found in the client")
    body = build(raw["contents"][CHARACTER], raw["contents"][CSD], [r["Id"] for r in raw["tables"]["Stats"]],
                 raw["tables"]["ClientStrings"], raw["tables"])
    return {**body, "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                                "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") not in SCHEMAS or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("generators"), dict)):
        raise ValueError("invalid or stale charge sources snapshot")
    return snapshot


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    print(snap["sources"]["steam_build"], len(snap["generators"]), content_hash(snap))


if __name__ == "__main__":
    main()
