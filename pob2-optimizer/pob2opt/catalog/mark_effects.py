"""Mark skills that make the marked enemy take increased damage per nearby enemy, read from the client (#305).

A granted effect whose primary stat set holds the constant stats `<name>_mark_damage_taken_+%_per_nearby_enemy` and `<name>_mark_damage_taken_+%_cap`
(today `WolfPounceMarkPlayer`, the mark Pounce triggers). The skill's client description gives the counted wording
(`for each of its enemies within 6 metres of it`): the caller's `counts` key. The enemy state `("Marked", effect id)` (`combat.round3`) then
takes `min(per_enemy * count, cap)` percent increased damage taken.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from .stat_text import clean

SCHEMA = "catalog.mark_effects/1"
PER = "_mark_damage_taken_+%_per_nearby_enemy"
CAP = "_mark_damage_taken_+%_cap"
TABLES = (("Stats", ("Id",)), ("GrantedEffects", ("Id", "IsSupport", "StatSet", "ActiveSkill")),
          ("GrantedEffectStatSets", ("ConstantStats", "ConstantStatsValues")),
          ("ActiveSkills", ("Id", "StatDescription")))


def _wording(csd, stat):
    """The English text of the stat's description, and the counted clause in it."""
    text = csd.replace("\r", "")
    at = text.find(stat)
    if at < 0:
        raise ValueError(f"{stat}: no description")
    start = text.rfind("\ndescription", 0, at)
    block = re.split(r"\n\s*lang ", text[start:text.find("\ndescription", at)])[0]
    line = re.search(r'"([^"\n]*for each[^"\n]*)"', block)
    if not line:
        raise ValueError(f"{stat}: description has no counted clause")
    sentence = clean(line.group(1))
    return sentence, re.search(r"for each[^,]*", sentence).group(0).strip()


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    t = raw["tables"]
    stats = [r["Id"] for r in t["Stats"]]
    found = {}
    for effect in t["GrantedEffects"]:
        ref, sset = effect["ActiveSkill"], effect["StatSet"]
        if effect["IsSupport"] or type(ref) is not int or not 0 <= ref < len(t["ActiveSkills"]) or not 0 <= sset < len(t["GrantedEffectStatSets"]):
            continue
        row = t["GrantedEffectStatSets"][sset]
        const = {stats[s]: v for s, v in zip(row["ConstantStats"], row["ConstantStatsValues"])}
        pers = [k for k in const if k.endswith(PER)]
        if not pers:
            continue
        stat = pers[0]
        cap = const.get(stat[:-len(PER)] + CAP)
        if len(pers) != 1 or cap is None:
            raise ValueError(f"{effect['Id']}: per-enemy and cap stats do not pair")
        found[effect["Id"]] = {"stat": stat, "per_enemy": const[stat], "cap": cap,
                               "csd": t["ActiveSkills"][ref]["StatDescription"]}
    paths = sorted({f["csd"] for f in found.values()})
    build, versions, digest, raw = read_files(install, tools, paths, TABLES[:1])
    for eid, f in found.items():
        csd = raw["contents"].get(f["csd"])
        if csd is None:
            raise ValueError(f"{f['csd']} not found in the client")
        f["description"], f["wording"] = _wording(csd, f["stat"])
        if type(f["per_enemy"]) is not int or type(f["cap"]) is not int or f["per_enemy"] <= 0 or f["cap"] <= 0:
            raise ValueError(f"{eid}: unreadable magnitudes")
    return {"schema": SCHEMA, "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                                          "files": raw["files"], "bundles": raw["bundles"]},
            "effects": dict(sorted(found.items()))}


def load(snapshot, digest):
    """{effect id: {per_enemy, cap, wording, ...}}; a changed or hand-edited snapshot is refused."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("effects"), dict) or not snapshot["effects"]):
        raise ValueError("invalid or stale mark effects snapshot")
    for e in snapshot["effects"].values():
        if not (type(e.get("per_enemy")) is int and type(e.get("cap")) is int and isinstance(e.get("wording"), str)):
            raise ValueError("invalid mark effect row")
    return dict(snapshot["effects"])
