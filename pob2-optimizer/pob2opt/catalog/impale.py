"""Impale rules read from the client (#314): GameConstants, keyword texts, stat wording and the impale stats of skills.

What the client holds, and where:
* `GameConstants`: ImpalePercentage (30/100), ImpaleMaximumStacks (20), BaseImpaleAOERadius, the Poison, Spectral and
  Electrified explosion shares, DarknessPerInflictedImpaleOnEngulfedInDarknessEnemies and MaximumDarknessPerSecondFromImpale;
* `KeywordPopups`: Impale, SpectralImpale, ElectrifiedImpale, EngulfedInDarkness and Surpassing. Each number the engine reads is
  checked against the text of the popup, so a constant and its text cannot drift apart unnoticed;
* `BuffDefinitions`: impaled_debuff and engulfed_in_darkness (text only, no stats and no duration);
* the English wording of every impale stat (`Data/StatDescriptions/stat_descriptions.csd`);
* the impale stats of each skill stat set (`GrantedEffectStatSets` constants, `GrantedEffectStatSetsPerLevel` values).
What the client does not hold: a base Impale duration. Searched without a hit: GameConstants, BuffDefinitions (`impaled_debuff` has
no stats), BuffTemplates, the keyword popups, the stat descriptions, ActiveSkills (Description, ShortDescription,
WebsiteDescription), GemEffects (SupportText), ClientStrings, the stat sets of every skill and the stats of every mod
(`impale_lasts_X_ms_instead` exists as a stat with no wording, on no skill and no mod). The duration is a declared input of the scenario (`combat.impale.Scenario.duration_s`).
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.impale/1"
CSD = "Data/StatDescriptions/stat_descriptions.csd"
CONSTANTS = ("ImpalePercentage", "ImpaleMaximumStacks", "BaseImpaleAOERadius", "PoisonImpaleAoEDamagePercentage",
             "SpectralImpaleAoEDamagePercentage", "ElectrifiedImpaleAoEDamagePercentage",
             "DarknessPerInflictedImpaleOnEngulfedInDarknessEnemies", "MaximumDarknessPerSecondFromImpale",
             "ElectrifiedImpaleAOEMoreElectrocutionBuildup")
KEYWORDS = ("Impale", "SpectralImpale", "ElectrifiedImpale", "EngulfedInDarkness", "Surpassing")
# Popups that mention Impale and are kept as text, not modelled: Black Venom (Spectral Impales and Necrotic Poison from area damage on
# extraction), Umbral Souls (Skeletal Reavers: 20% increased Impale magnitude), Death's Chords (the 2nd Chord Impales).
EXTRA_KEYWORDS = ("BlackVenomImpale", "LichSkeletalBuff", "DeathsChords")
UNIT_DIVISORS = (1, 60, 100)  # per second as is, per minute, hundredths
BUFFS = ("impaled_debuff", "engulfed_in_darkness")
TABLES = (("Stats", ("Id",)), ("GameConstants", ("Id", "Value", "Divisor")),
          ("KeywordPopups", ("Id", "Term", "Definition")), ("BuffDefinitions", ("Id", "Description")),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet")),
          ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats", "ConstantStatsValues")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "FloatStats", "BaseResolvedValues", "AdditionalStats",
                                             "AdditionalStatsValues")))


def is_impale_stat(stat_id):
    return "impale" in stat_id.lower()


def wording(csd_text, stat):
    """First English line of the stat's description, or "" when the client has none."""
    text = csd_text.replace("\r", "")
    m = re.search(r"^\t1 " + re.escape(stat) + r"$", text, re.M)
    if not m:
        return ""
    found = re.search(r'\n\t\t[^\n"]*"([^"]*)"', text[m.end():m.end() + 900])
    return found.group(1) if found else ""


def _number(pattern, text, what):
    found = re.findall(pattern, text)
    if len(found) < 1:
        raise ValueError(f"{what}: not found in the client text")
    return found


def check_texts(constants, keywords):
    """Every number of the rules must equal the one in its keyword popup. Raises with the first difference."""
    def pct(name):
        row = constants[name]
        return row["value"] * 100 // row["divisor"] if (row["value"] * 100) % row["divisor"] == 0 else None

    impale, spectral = keywords["Impale"], keywords["SpectralImpale"]
    checks = [
        ("ImpalePercentage", pct("ImpalePercentage"), int(_number(r"stores (\d+)%", impale, "Impale stored share")[0])),
        ("ImpaleMaximumStacks", constants["ImpaleMaximumStacks"]["value"],
         int(_number(r"maximum of (\d+) Impale", impale, "Impale maximum")[0])),
        ("PoisonImpaleAoEDamagePercentage", pct("PoisonImpaleAoEDamagePercentage"),
         int(_number(r"equal to (\d+)% of the stored damage", impale, "Poison eruption")[0])),
        ("SpectralImpaleAoEDamagePercentage", pct("SpectralImpaleAoEDamagePercentage"),
         int(_number(r"equal to (\d+)% of the stored damage", spectral, "Spectral explosion")[0])),
        ("ElectrifiedImpaleAoEDamagePercentage", pct("ElectrifiedImpaleAoEDamagePercentage"),
         int(_number(r"equal to (\d+)% of the stored damage", keywords["ElectrifiedImpale"], "Electrified explosion")[0])),
        ("DarknessPerInflictedImpaleOnEngulfedInDarknessEnemies",
         constants["DarknessPerInflictedImpaleOnEngulfedInDarknessEnemies"]["value"],
         int(_number(r"grants the Impaler (\d+) \[Darkness\]", keywords["EngulfedInDarkness"], "Darkness per Impale")[0])),
        ("MaximumDarknessPerSecondFromImpale (hundredths)",
         constants["MaximumDarknessPerSecondFromImpale"]["value"] // 100,
         int(_number(r"up to (\d+) times per second", keywords["EngulfedInDarkness"], "Darkness cap")[0])),
    ]
    for name, have, text in checks:
        if have != text:
            raise ValueError(f"{name}: constant {have} differs from the popup text {text}")
    # The unit of the Darkness cap is not stated by the row. The popup says 50 a second: of the plausible units only hundredths
    # (5000 / 100) gives 50; per second as is (5000) and per minute (5000 / 60) do not. No other `*PerSecond*` row of GameConstants
    # relates to a popup (the per-minute rows are raw counts per minute), so the text is the only check. A different result refuses.
    cap, text = constants["MaximumDarknessPerSecondFromImpale"], int(re.findall(r"up to (\d+) times per second", keywords["EngulfedInDarkness"])[0])
    if [d for d in UNIT_DIVISORS if cap["value"] == text * d * cap["divisor"]] != [100]:
        raise ValueError("MaximumDarknessPerSecondFromImpale: the unit is not settled by the popup text")
    radius = float(_number(r"within ([\d.]+) metres", spectral, "explosion radius")[0])
    if constants["BaseImpaleAOERadius"]["value"] != radius * 10:
        raise ValueError("BaseImpaleAOERadius differs from the popup text")


def skill_rows(stat_ids, effects, sets, per_level):
    """{stat set id: {"effects": [...], "constants": {stat: value}, "levels": {stat: {level: value}}}} of the sets with an impale stat."""
    names = {i: s for i, s in enumerate(stat_ids) if is_impale_stat(s)}
    out = {}
    for row in sets:
        const = {}
        refs = list(row["ImplicitStats"] or []) + list(row["ConstantStats"] or [])
        for ref in refs:
            if ref in names:
                const.setdefault(names[ref], None)
        for ref, value in zip(row["ConstantStats"] or [], row["ConstantStatsValues"] or []):
            if ref in names:
                const[names[ref]] = value
        if const:
            out[row["Id"]] = {"effects": [], "constants": const, "levels": {}}
    index = {}
    for i, row in enumerate(sets):
        if row["Id"] in out:
            index[i] = row["Id"]
    for r in per_level:
        key = index.get(r["StatSet"])
        pairs = list(zip(r["FloatStats"] or [], r["BaseResolvedValues"] or [])) + \
            list(zip(r["AdditionalStats"] or [], r["AdditionalStatsValues"] or []))
        for ref, value in pairs:
            if ref in names:
                if key is None:
                    key = sets[r["StatSet"]]["Id"]
                    out.setdefault(key, {"effects": [], "constants": {}, "levels": {}})
                out[key]["levels"].setdefault(names[ref], {})[str(r["GemLevel"])] = value
    for eff in effects:
        key = sets[eff["StatSet"]]["Id"] if isinstance(eff["StatSet"], int) and eff["StatSet"] < len(sets) else None
        if key in out and not eff["IsSupport"]:
            out[key]["effects"].append(eff["Id"])
    return {k: {"effects": sorted(v["effects"]), "constants": dict(sorted(v["constants"].items())),
                "levels": {s: dict(sorted(l.items(), key=lambda kv: int(kv[0]))) for s, l in sorted(v["levels"].items())}}
            for k, v in sorted(out.items())}


def build(csd_text, tables):
    """The snapshot body from the client texts and tables (pure; `capture` reads them)."""
    stat_ids = [r["Id"] for r in tables["Stats"]]
    rows = {r["Id"]: r for r in tables["GameConstants"]}
    missing = [n for n in CONSTANTS if n not in rows]
    if missing:
        raise ValueError("GameConstants missing: " + ", ".join(missing))
    constants = {n: {"value": rows[n]["Value"], "divisor": rows[n]["Divisor"]} for n in CONSTANTS}
    for n, c in constants.items():
        if type(c["value"]) is not int or type(c["divisor"]) is not int or c["divisor"] <= 0:
            raise ValueError(f"{n}: invalid value or divisor")
    pops = {r["Id"]: r["Definition"].replace("\r", "") for r in tables["KeywordPopups"]}
    missing = [k for k in KEYWORDS if k not in pops]
    if missing:
        raise ValueError("KeywordPopups missing: " + ", ".join(missing))
    keywords = {k: pops[k] for k in KEYWORDS}
    extra = {k: pops[k] for k in EXTRA_KEYWORDS if k in pops}
    buffs = {r["Id"]: r["Description"] for r in tables["BuffDefinitions"] if r["Id"] in BUFFS}
    if set(buffs) != set(BUFFS):
        raise ValueError("BuffDefinitions missing: " + ", ".join(sorted(set(BUFFS) - set(buffs))))
    check_texts(constants, keywords)
    stats = {s: wording(csd_text, s) for s in sorted(i for i in stat_ids if is_impale_stat(i))}
    return {"schema": SCHEMA, "constants": constants, "keywords": keywords, "extra_keywords": extra, "buffs": buffs, "stats": stats,
            "skills": skill_rows(stat_ids, tables["GrantedEffects"], tables["GrantedEffectStatSets"],
                                 tables["GrantedEffectStatSetsPerLevel"]),
            "darkness_cap_unit": {"divisor": 100, "basis": "popup text 50 a second; divisors 1 and 60 do not match"},
            "base_duration": None,
            "base_duration_note": "no client source found; declared in the scenario. impale_lasts_X_ms_instead is read when a "
                                  "source has it. Searched: GameConstants, BuffDefinitions, KeywordPopups, stat descriptions, "
                                  "ActiveSkills Description/ShortDescription/WebsiteDescription, GemEffects SupportText, "
                                  "ClientStrings, the stat sets of every skill, and the stats of Mods (none carries the stat)"}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (CSD,), TABLES)
    if raw["contents"].get(CSD) is None:
        raise ValueError(f"{CSD} not found in the client")
    body = build(raw["contents"][CSD], raw["tables"])
    return {**body, "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                                "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("constants"), dict) or not isinstance(snapshot.get("skills"), dict)):
        raise ValueError("invalid or stale impale snapshot")
    return snapshot


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        import json
        args.out.write_bytes((json.dumps(snap, indent=1, sort_keys=True) + "\n").encode())
    print(snap["sources"]["steam_build"], len(snap["stats"]), len(snap["skills"]), content_hash(snap))


if __name__ == "__main__":
    main()
