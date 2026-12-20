"""Charge generators, maxima, duration modifiers and the "recently" window read from the client (#309).

What the client holds, and where:
* base maximum of each charge type: `max_<type>_charges` in Character.ot (also in `catalog.skill_charges`);
* "recently" is "within the last four seconds": the glossary string `TutorialPanelGlossaryContent80` of ClientStrings;
* the generator, maximum and duration stats listed below: each id must exist in the Stats table, and its English text in
  `Data/StatDescriptions/stat_descriptions.csd` is kept in the snapshot so the rule can be read there.
The base charge duration is in the `Charges` row of KeywordPopups ("Charges last for 15 seconds by default", #318). It is not in
Character.ot, GameConstants, the BuffTemplates rows of the three charge buffs or the stat descriptions (searched). A `/2`
snapshot (`build(..., popups=...)`, and `capture`) holds it as `base_duration`; a `/1` snapshot has none, so a scenario then
declares it (`combat.uptime.Scenario.duration_s`, which also overrides the client value).

The classification of each stat (charge type, trigger, chance or always) is engine vocabulary read off the stat text. The
snapshot checks the id exists in the client and keeps the text. See docs/specs/condition-uptime.md.
"""
from __future__ import annotations

import hashlib
import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.charge_sources/1"
SCHEMA_DURATION = "catalog.charge_sources/2"
SCHEMAS = (SCHEMA, SCHEMA_DURATION)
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
TRIGGERS = ("hit", "crit", "melee_crit", "kill", "hit_taken", "block", "stun")
# "{0}% chance when you gain a Charge to gain an additional Charge": the charges per gain event become 1 + chance.
MORE = {f"chance_to_gain_1_more_{t}_charge_%": t for t in TYPES}
# "{0}% increased Charge Duration": the increases of a type and of all types add.
DURATION = {"power_charge_duration_+%": ("power",), "endurance_charge_duration_+%": ("endurance",),
            "base_frenzy_charge_duration_+%": ("frenzy",), "charge_duration_+%": TYPES, "base_charge_duration_+%": TYPES}
STATS = tuple(sorted(set(GENERATORS) | set(MORE) | set(DURATION) | set(MAXIMA.values())))
TABLES = (("Stats", ("Id",)), ("ClientStrings", ("Id", "Text")), ("KeywordPopups", ("Id", "Definition")))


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


def base_duration(popups):
    """{"seconds", "source", "text_sha256"} from the Charges keyword popup: 'Charges last for 15 seconds by default'."""
    text = next((r["Definition"] for r in popups if r["Id"] == POPUP_ID), None)
    m = re.search(r"Charges last for (\d+) seconds by default", re.sub(r"\s+", " ", text or ""))
    if not m:
        raise ValueError("the Charges keyword popup is not as expected")
    return {"seconds": int(m.group(1)), "source": f"KeywordPopups.{POPUP_ID}",
            "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}


def build(ot_text, csd_text, stat_ids, strings, popups=None):
    """The snapshot body from the client texts (pure; `capture` reads them). With `popups` it is a `/2` snapshot."""
    known = set(stat_ids)
    missing = [s for s in STATS if s not in known]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    seconds, text = recently(strings)
    gens = {s: {"charge": c, "trigger": g, "kind": k, "wording": wording(csd_text, s),
                            "classified_by_id": not wording(csd_text, s)} for s, (c, g, k) in sorted(GENERATORS.items())}
    return {"schema": SCHEMA if popups is None else SCHEMA_DURATION, "character_maxima": maxima(ot_text), "recently_seconds": seconds, "recently_text": text,
            "generators": gens,
            "more": {s: {"charge": t, "wording": wording(csd_text, s)} for s, t in sorted(MORE.items())},
            "duration": {s: {"charges": list(t), "wording": wording(csd_text, s)} for s, t in sorted(DURATION.items())},
            "maximum": {s: {"charge": t, "wording": wording(csd_text, s)} for t, s in MAXIMA.items()},
            "base_duration": None if popups is None else base_duration(popups),
            **({"base_duration_note": "no client source found; declared in the uptime scenario"} if popups is None else {})}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (CHARACTER, CSD), TABLES)
    for path in (CHARACTER, CSD):
        if raw["contents"].get(path) is None:
            raise ValueError(f"{path} not found in the client")
    body = build(raw["contents"][CHARACTER], raw["contents"][CSD], [r["Id"] for r in raw["tables"]["Stats"]],
                 raw["tables"]["ClientStrings"], raw["tables"]["KeywordPopups"])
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
