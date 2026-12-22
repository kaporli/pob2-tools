"""Glory, Combo, Infusion, Remnant and Darkness rules of the client (#375).

Reads the `GameConstants` rows and the `KeywordPopups` texts that state the numbers of each resource, and the stat sets of every player
skill and support that holds a stat of the resource vocabulary (`combat.resources.VOCAB`): constants, implicit flags, the stats of each
gem level, the use time and the cooldown. A support keeps all its stats, so the score can name what it does not read. The stat set an
Infusion adds to or swaps for a skill's hit is named by `INFUSED_SETS`; the capture finds its part number. See docs/specs/resources.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.resources/1"
GAME = ("BaseMaximumInfusionCount", "BaseInfusionDurationMs", "InfusionRemnantBaseDuration", "BaseMaximumDarkness",
        "BaseDarknessDecayDelayMs", "BaseDarknessLossPerMinute", "BaseMoreDamagePerDarkness", "BaseDarknessFromRemnants",
        "BaseComboStacksDecayDelayMs")
POPUPS = ("Glory", "Combo", "ElementalInfusion", "VerisiumInfusion", "Darkness", "Power")
GENERATES = "GeneratesInfusion"  # the skill type of the skills that give Infusions; `GeneratesRemnants`: through a Remnant
CONSUMES = "ConsumesInfusion"
KEEP = ("base_skill_effect_duration",)  # kept beside the vocabulary: how long a use of the skill lasts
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
          ("GrantedEffectStatSets", ("Id", "ConstantStats", "ConstantStatsValues", "ImplicitStats")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "AdditionalStats", "AdditionalStatsValues")),
          ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "Cooldown")),
          ("GameConstants", ("Id", "Value", "Divisor")), ("KeywordPopups", ("Id", "Definition")))


def _plain(text):
    return re.sub(r"\s+", " ", re.sub(r"\[[^\]|]*\|([^\]]*)\]", r"\1", text).replace("[", "").replace("]", "")).strip()


def _find(pattern, texts, name):
    m = re.search(pattern, texts[name])
    if not m:
        raise ValueError(f"KeywordPopups {name}: the text no longer matches {pattern!r}")
    return m


def parse_popups(popups):
    """The numbers of the keyword texts (pure). A text that no longer states one is refused."""
    absent = [p for p in POPUPS if not popups.get(p)]
    if absent:
        raise ValueError(f"KeywordPopups rows not in the client: {absent}")
    t = {k: _plain(popups[k]) for k in POPUPS}
    interval = _find(r"generate Glory once every ([\d.]+) seconds per monster", t, "Glory")
    idle = _find(r"lose (\d+) Glory per second if they haven't gained Glory in the past (\d+) seconds", t, "Glory")
    _find(r"cannot gain Glory for a Skill while any instance of that Skill is active unless that Skill is a Banner", t, "Glory")
    combo = _find(r"gain Combo when you Strike Enemies, and lose all Combo if they do not gain any Combo for (\d+) seconds", t, "Combo")
    infusion = _find(r"grants you the Infusion for (\d+) seconds or until it is Consumed.*up to (\d+) of each", t, "ElementalInfusion")
    _find(r"can be used instead of any of the Elemental Infusions\. Skills will prioritise using non-Verisium Infusions", t, "VerisiumInfusion")
    dark = _find(r"Ambushing Attacks expend all of your Darkness to deal (\d+)% more damage per Darkness expended\. By default you have (\d+) "
                 r"maximum Darkness, and Darkness only decays if you do not gain any for (\d+) seconds", t, "Darkness")
    power = _find(r"Normal: (\d+) Magic: (\d+) Rare: (\d+) Unique monsters always have (\d+) Power", t, "Power")
    return {"glory": {"interval_s": interval[1], "idle_loss_per_s": int(idle[1]), "idle_after_s": int(idle[2])},
            "combo": {"decay_s": int(combo[1])}, "infusion": {"duration_s": int(infusion[1]), "maximum": int(infusion[2])},
            "darkness": {"more_pct": int(dark[1]), "maximum": int(dark[2]), "decay_after_s": int(dark[3])},
            "power": dict(zip(("Normal", "Magic", "Rare", "Unique"), map(int, power.groups())))}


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


def build(tables, vocab):
    """The snapshot from the client tables (pure). vocab: the stat ids the model reads (`combat.resources.VOCAB`)."""
    stats = [r["Id"] for r in tables["Stats"]]
    missing = sorted(set(vocab) - set(stats))
    if missing:
        raise ValueError(f"stat ids not in the client: {missing}")
    want = set(vocab)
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
            found = found or bool(want & (set(own["constants"]) | set(own["implicit"]) | {k for lv in own["levels"].values() for k in lv}))
            rows.append(own)
        types = [kinds[t] for t in tables["ActiveSkills"][e["ActiveSkill"]]["ActiveSkillTypes"]] if e["ActiveSkill"] is not None else []
        if not found and e["Id"] not in INFUSED_SETS and GENERATES not in types:
            continue
        if e["IsSupport"]:
            supports[e["Id"]] = {"allowed": [kinds[t] for t in e["AllowedActiveSkillTypes"]],
                                 "excluded": [kinds[t] for t in e["ExcludedActiveSkillTypes"]], "sets": rows}
            continue
        keep = want | set(KEEP)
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
    rules = parse_popups(popups)
    _agree(rules, game)
    return {"schema": SCHEMA, "game": game, "rules": rules, "skills": skills, "supports": supports, "infused": infused,
            "vocab": sorted(want)}


def capture(install, tools):
    from ..combat.resources import VOCAB
    build_id, versions, digest, raw = read_files(install, tools, (), TABLES)
    return {**build(raw["tables"], VOCAB), "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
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
