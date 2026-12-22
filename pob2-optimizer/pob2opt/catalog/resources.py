"""Glory, Combo, Infusion, Remnant and Darkness rules of the client (#375).

Reads the `GameConstants` rows and the `KeywordPopups` texts the numbers of each resource were read from, and the stat sets of every player
skill and support that holds a stat of the resource vocabulary (`combat.resources.VOCAB`): constants, implicit flags, the stats of each
gem level, the use time and the cooldown. A support keeps all its stats, so the score can name what it does not read. The stat set an
Infusion adds to or swaps for a skill's hit is named by `INFUSED_SETS`; the capture finds its part number. See docs/specs/resources.md.
"""
from __future__ import annotations

import hashlib
import json
import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.resources/1"
GAME = ("BaseMaximumInfusionCount", "BaseInfusionDurationMs", "InfusionRemnantBaseDuration", "BaseMaximumDarkness",
        "BaseDarknessDecayDelayMs", "BaseDarknessLossPerMinute", "BaseMoreDamagePerDarkness", "BaseDarknessFromRemnants",
        "BaseComboStacksDecayDelayMs")
# SHA-256 of the plain text of each keyword row the numbers of `RULES` were read from: a changed text is refused, to be read again
POPUPS = {"Glory": "4485a6efb2fc4dd5eaf36529b0eb0d4ef5ba746b0b19e7cfa27b10081f1b8106",
          "Combo": "13289266c98f44414ed585f3a94458abf1018c8921263578fc1d20741e36a906",
          "ElementalInfusion": "0a6378f7935a83cc18d065260f4a5b3c9003c076bbc3041f9a40930e8d5c0b4f",
          "VerisiumInfusion": "daabb82d7bcf5cff0c0408c1d5a0b58ef25f2f13b3a453535d1c0e71298638a8",
          "Darkness": "5147197f86f51ea6cd09b24ea37759e42da6b85e072b128a25d6eeee92346c09",
          "Power": "48fefbf9ee4a16299f1a4931ee29a43a346b9e1eca7999f24001095088d79572"}
RULES = {"glory": {"interval_s": "0.5", "idle_loss_per_s": 2, "idle_after_s": 15}, "combo": {"decay_s": 6},
         "infusion": {"duration_s": 20, "maximum": 3}, "darkness": {"more_pct": 2, "maximum": 30, "decay_after_s": 30},
         "power": {"Normal": 1, "Magic": 2, "Rare": 5, "Unique": 20}}
GENERATES = "GeneratesInfusion"  # the skill type of the skills that give Infusions; `GeneratesRemnants`: through a Remnant
CONSUMES = "ConsumesInfusion"
# kept beside the vocabulary: how long a use of the skill lasts, and how often its later stat sets hit
KEEP = ("base_skill_effect_duration", "sand_disk_hit_frequency_ms", "bell_hit_limit", "bell_shockwave_cooldown_ms")
NO_DAMAGE = "base_deal_no_damage"  # read by `deal_no_damage` (0x2703bc0)
# {effect: {infusion type: (stat set id, how)}}. how, from the skill's description: "replaces" the hit, or "adds" one to it.
INFUSED_SETS = {
    "CometPlayer": {"fire": ("CometFireInfusionPlayer", "replaces")},
    "SparkPlayer": {"cold": ("SparkColdInfusedPlayer", "replaces")},
    "BallLightningPlayer": {"fire": ("BallLightningInfusedExplosionPlayer", "adds")},
    "FrostWallPlayer": {"lightning": ("FrostWallInfusedPlayer", "adds")},
    "FrostDartsPlayer": {"cold": ("FrostDartsExplodePlayer", "adds")},
    "EmberFusilladePlayer": {"lightning": ("EmberFusilladeBeamPlayer", "adds")},
}
TABLES = (("Stats", ("Id",)), ("ActiveSkillType", ("Id",)), ("ActiveSkills", ("Id", "ActiveSkillTypes")),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets", "ActiveSkill", "CastTime", "AllowedActiveSkillTypes",
                              "ExcludedActiveSkillTypes")),
          ("GrantedEffectStatSets", ("Id", "ConstantStats", "ConstantStatsValues", "ImplicitStats", "IgnoredStats")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "AdditionalStats", "AdditionalStatsValues", "AdditionalFlags")),
          ("GrantedEffectQualityStats", ("GrantedEffect", "Stats", "AltStats")),
          ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "Cooldown")),
          ("GameConstants", ("Id", "Value", "Divisor")), ("KeywordPopups", ("Id", "Definition")))


def _plain(text):
    return re.sub(r"\s+", " ", re.sub(r"\[[^\]|]*\|([^\]]*)\]", r"\1", text).replace("[", "").replace("]", "")).strip()


def check_popups(popups, digests=None):
    """`RULES`, when every keyword text is still the one its numbers were read from (pure). digests: {row id: SHA-256 of the plain text}."""
    digests = POPUPS if digests is None else digests
    absent = [p for p in digests if not popups.get(p)]
    if absent:
        raise ValueError(f"KeywordPopups rows not in the client: {absent}")
    changed = [p for p, d in digests.items() if hashlib.sha256(_plain(popups[p]).encode()).hexdigest() != d]
    if changed:
        raise ValueError(f"KeywordPopups texts changed, read their rules again: {changed}")
    return json.loads(json.dumps(RULES))


def _agree(rules, game):
    """The popups and `GameConstants` state the same numbers, or the client changed one of them."""
    pairs = (("Combo decay", rules["combo"]["decay_s"] * 1000, game["BaseComboStacksDecayDelayMs"]),
             ("Infusion duration", rules["infusion"]["duration_s"] * 1000, game["BaseInfusionDurationMs"]),
             ("Infusion maximum", rules["infusion"]["maximum"], game["BaseMaximumInfusionCount"]),
             ("Darkness damage", rules["darkness"]["more_pct"], game["BaseMoreDamagePerDarkness"]),
             ("Darkness maximum", rules["darkness"]["maximum"], game["BaseMaximumDarkness"]),
             ("Darkness decay", rules["darkness"]["decay_after_s"] * 1000, game["BaseDarknessDecayDelayMs"]))
    for name, text, value in pairs:
        if text != value:
            raise ValueError(f"{name}: the keyword text says {text}, GameConstants {value}")


def no_damage(tables):
    """{player effect id: {"none": the parts that deal no damage, "sets": how many it has}} of the skills with such a stat set (pure). A later
    set has the stats of the first one that it does not ignore. Only the sets' implicit stats hold the flag; a client that puts it on a
    gem level, a quality or a support is refused, to be read again."""
    flag = [r["Id"] for r in tables["Stats"]].index(NO_DAMAGE)
    sets, effects = tables["GrantedEffectStatSets"], tables["GrantedEffects"]
    held = [flag in (*s["ImplicitStats"], *s["ConstantStats"]) for s in sets]
    elsewhere = ([sets[r["StatSet"]]["Id"] for r in tables["GrantedEffectStatSetsPerLevel"] if flag in (*r["AdditionalStats"], *r["AdditionalFlags"])]
                 + [effects[r["GrantedEffect"]]["Id"] for r in tables["GrantedEffectQualityStats"] if flag in (*r["Stats"], *r["AltStats"])])
    out = {}
    for e in effects:
        if e["StatSet"] is None:
            continue
        own = [e["StatSet"], *(e["AdditionalStatSets"] or ())]
        none = [n for n, s in enumerate(own, 1) if held[s] or (held[own[0]] and flag not in sets[s]["IgnoredStats"])]
        if none and e["IsSupport"]:
            elsewhere.append(e["Id"])
        elif none and "Player" in e["Id"]:
            out[e["Id"]] = {"none": none, "sets": len(own)}
    if elsewhere:
        raise ValueError(f"{NO_DAMAGE} on a gem level, a quality or a support: {sorted(set(elsewhere))[:5]}")
    return out


def build(tables, vocab, duration=(), digests=None):
    """The snapshot from the client tables (pure). vocab: the stat ids the model reads (`combat.resources.VOCAB`). duration: the stat ids of
    the general skill effect duration (`combat.curses.DURATION_READ`), kept beside them. digests: see `check_popups`."""
    stats = [r["Id"] for r in tables["Stats"]]
    missing = sorted({*vocab, *duration} - set(stats))
    if missing:
        raise ValueError(f"stat ids not in the client: {missing}")
    want = set(vocab)
    keep = {*want, *KEEP, *duration}
    kinds = [r["Id"] for r in tables["ActiveSkillType"]]
    sets = tables["GrantedEffectStatSets"]
    levels, cooldowns = {}, {}
    for r in tables["GrantedEffectStatSetsPerLevel"]:
        if r["AdditionalStats"]:
            levels.setdefault(r["StatSet"], {})[str(r["GemLevel"])] = {stats[s]: v for s, v in zip(r["AdditionalStats"],
                                                                                                 r["AdditionalStatsValues"])}
    for r in tables["GrantedEffectsPerLevel"]:
        if r["Cooldown"]:
            cooldowns.setdefault(r["GrantedEffect"], {})[str(r["Level"])] = r["Cooldown"]
    skills, supports = {}, {}
    for index, e in enumerate(tables["GrantedEffects"]):
        # Player skills: a monster's skill can hold the same stats, and its id does not name the player.
        if "Player" not in e["Id"] or e["StatSet"] is None:
            continue
        rows, found = [], False
        for n in [e["StatSet"], *(e["AdditionalStatSets"] or ())]:
            s = sets[n]
            own = {"id": s["Id"], "constants": {stats[a]: v for a, v in zip(s["ConstantStats"], s["ConstantStatsValues"])},
                   "implicit": sorted(stats[a] for a in s["ImplicitStats"]), "levels": levels.get(n, {})}
            found = found or bool((keep if e["IsSupport"] else want) & (set(own["constants"]) | set(own["implicit"]) | {k for lv in own["levels"].values() for k in lv}))
            rows.append(own)
        types = [kinds[t] for t in tables["ActiveSkills"][e["ActiveSkill"]]["ActiveSkillTypes"]] if e["ActiveSkill"] is not None else []
        if not found and e["Id"] not in INFUSED_SETS and GENERATES not in types:
            continue
        if e["IsSupport"]:
            supports[e["Id"]] = {"allowed": [kinds[t] for t in e["AllowedActiveSkillTypes"]],
                                 "excluded": [kinds[t] for t in e["ExcludedActiveSkillTypes"]], "sets": rows}
            continue
        for own in rows:
            own["constants"] = {k: v for k, v in own["constants"].items() if k in keep}
            own["implicit"] = [k for k in own["implicit"] if k in keep]
            own["levels"] = {lv: kept for lv, row in own["levels"].items() if (kept := {k: v for k, v in row.items() if k in keep})}
        skills[e["Id"]] = {"types": sorted(types), "use_ms": e["CastTime"], "cooldown_ms": cooldowns.get(index, {}),
                           "sets": rows}
    infused = {}
    for effect, by_type in INFUSED_SETS.items():
        ids = [s["id"] for s in skills[effect]["sets"]] if effect in skills else []
        for kind, (set_id, how) in by_type.items():
            if set_id not in ids:
                raise ValueError(f"{effect}: stat set {set_id} is not in the client")
            # Spark has the skill type and the infused set, not the stat: its description names the Infusion
            if CONSUMES not in skills[effect]["types"]:
                raise ValueError(f"{effect}: does not consume Infusions in the client")
            infused.setdefault(effect, {})[kind] = {"part": ids.index(set_id) + 1, "how": how}
    rows = {r["Id"]: r for r in tables["GameConstants"]}
    absent = [g for g in GAME if g not in rows]
    if absent:
        raise ValueError(f"GameConstants rows not in the client: {absent}")
    game = {}
    for g in GAME:
        value, divisor = rows[g]["Value"], rows[g]["Divisor"]
        if value % divisor:
            raise ValueError(f"GameConstants {g}: not a whole number")
        game[g] = value // divisor
    popups = {r["Id"]: r["Definition"] for r in tables["KeywordPopups"] if r["Id"] in POPUPS}
    rules = check_popups(popups, digests)
    _agree(rules, game)
    return {"schema": SCHEMA, "game": game, "rules": rules, "skills": skills, "supports": supports, "infused": infused,
            "no_damage": no_damage(tables), "vocab": sorted(want)}


def capture(install, tools):
    from ..combat.curses import DURATION_READ
    from ..combat.resources import VOCAB
    build_id, versions, digest, raw = read_files(install, tools, (), TABLES)
    return {**build(raw["tables"], VOCAB, DURATION_READ), "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                                                       "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("skills"), dict)):
        raise ValueError("invalid or stale resources snapshot")
    return snapshot


def at_level(entry, level, parts=None):
    """{stat id: value} of a skill's or support's stat sets at a gem level (flags read 1); parts: only these part numbers."""
    out = {}
    for n, s in enumerate(entry["sets"], 1):
        if parts is not None and n not in parts:
            continue
        for row in (s["constants"], dict.fromkeys(s["implicit"], 1), s["levels"].get(str(level), {})):
            for k, v in row.items():
                out[k] = out.get(k, 0) + v
    return out


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    print(snap["sources"]["steam_build"], len(snap["skills"]), "skills", len(snap["supports"]), "supports", content_hash(snap))


if __name__ == "__main__":
    main()
