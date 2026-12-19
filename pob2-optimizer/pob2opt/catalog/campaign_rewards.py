"""Campaign quest rewards from the client (#248): which quest grants which stats, permanent or by choice.

Two client sources, both read from the Data/Balance tables with the pinned schema:

* `QuestStaticRewards`: stats granted when the quest flag is set (`RewardStats`, `RewardStatsValues`). Every row is
  permanent; phase `campaign` with a `QuestKey`, else `unplaced` (no quest, gate or item in the
  client). The client has no group column for the Seven Pillars boons (flags `QimahBoon*`), which exclude each other
  in the game; they are grouped by that flag prefix (`CHOICE_PREFIXES`).
* `PassiveSkillQuestStaticRewards`: the `QuestFlagReward*` rows of `PassiveSkills`. `PassiveSkill2` names the group
  row of a choice (Medallion, Venom Draught, the tattoos, Goddess of Justice); a row without it is permanent.
  `QuestFlag1` is the gate: `Act<N>BossCompleteOrInAct<N+1>Town` is a campaign reward, any other flag (the logbook
  boons, gated by the Expedition hub) is endgame. `PassiveSkills` supplies the stats.

A reward is `{id, table, flag, quest, act, name, kind, phase, group, gates, stats}`, kind `permanent`, `choice` or
`penalty` (every value negative: the Act 3 resistance penalty, which the engine models as `resistance_penalty`).
The preset "all" is every permanent reward with campaign evidence (phase `campaign`); `unplaced` and `endgame` rewards are
selected by id. A scenario takes a set of reward ids instead
(`select`). Rows come from the client stat lexicon (`client_stats.derive`) over the description text of the stats.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files, read_tables
from ..domain.identity import content_hash

SCHEMA = "catalog.campaign_rewards/1"
PRESET_ALL = "all"
TABLES = (("QuestStaticRewards", ("QuestFlag", "RewardStats", "RewardStatsValues", "QuestKey")),
          ("Quest", ("Id", "Act")),
          ("QuestFlags", ("Id",)),
          ("Stats", ("Id",)),
          ("PassiveSkillQuestStaticRewards", ("PassiveSkill1", "QuestFlag1", "QuestFlag2", "PassiveSkill2")),
          ("PassiveSkills", ("Id", "Name", "Stats") + tuple(f"Stat{k}Value" for k in range(1, 8))))
# Stat ids that mark an event and change nothing ("number_of_broken_faces" on gem pickups, a display stub).
MARKER_STATS = frozenset({"number_of_broken_faces", "dummy_stat_display_nothing"})
CHOICE_PREFIXES = ("QimahBoon",)
_CAMPAIGN_GATE = re.compile(r"^Act\d+BossCompleteOrInAct\d+Town$")
_ROW_KEYS = ("Id", "IsLocal", "IsWeaponLocal", "Semantic")
_KEYS = ("id", "table", "flag", "quest", "act", "name", "kind", "phase", "group", "gates", "stats")


def _ref(rows, index, where):
    if type(index) is not int or not 0 <= index < len(rows):
        raise ValueError(f"{where}: bad row reference {index!r}")
    return rows[index]


def _kind(stats, group):
    if group:
        return "choice"
    return "penalty" if stats and all(v < 0 for _, v in stats) else "permanent"


def project(tables):
    """Rewards from the decoded tables, sorted by id. Rewards with no stat besides markers are dropped (`markers`).

    Returns {"rewards": [...], "markers": n}."""
    flags, stat_ids = tables["QuestFlags"], tables["Stats"]
    quests, passives = tables["Quest"], tables["PassiveSkills"]
    out, markers = [], 0
    for i, row in enumerate(tables["QuestStaticRewards"]):
        where = f"QuestStaticRewards[{i}]"
        ids, values = row["RewardStats"], row["RewardStatsValues"]
        if len(ids) != len(values):
            raise ValueError(f"{where}: stat and value counts differ")
        stats = [[_ref(stat_ids, s, where)["Id"], v] for s, v in zip(ids, values)]
        kept = [s for s in stats if s[0] not in MARKER_STATS]
        if not kept:
            markers += bool(stats)
            continue
        flag = _ref(flags, row["QuestFlag"], where)["Id"]
        quest = None if row["QuestKey"] is None else _ref(quests, row["QuestKey"], where)
        group = next((p for p in CHOICE_PREFIXES if flag.startswith(p)), None)
        out.append({"id": f"static:{flag}", "table": "QuestStaticRewards", "flag": flag,
                    "quest": quest and quest["Id"], "act": quest and quest["Act"], "name": flag,
                    "kind": _kind(kept, group), "phase": "campaign" if quest else "unplaced", "group": group,
                    "gates": [], "stats": kept})
    for i, row in enumerate(tables["PassiveSkillQuestStaticRewards"]):
        where = f"PassiveSkillQuestStaticRewards[{i}]"
        node = _ref(passives, row["PassiveSkill1"], where)
        stats = [[_ref(stat_ids, s, where)["Id"], node[f"Stat{k}Value"]] for k, s in enumerate(node["Stats"], 1)]
        kept = [s for s in stats if s[0] not in MARKER_STATS]
        if not kept:
            continue
        gates = [_ref(flags, row[k], where)["Id"] for k in ("QuestFlag1", "QuestFlag2") if row[k] is not None]
        parent = None if row["PassiveSkill2"] is None else _ref(passives, row["PassiveSkill2"], where)["Id"]
        out.append({"id": f"passive:{node['Id']}", "table": "PassiveSkillQuestStaticRewards", "flag": gates[0],
                    "quest": None, "act": None, "name": node["Name"], "kind": _kind(kept, parent),
                    "phase": "campaign" if _CAMPAIGN_GATE.match(gates[0]) else "endgame",
                    "group": parent and f"passive:{parent}", "gates": gates, "stats": kept})
    ids = [r["id"] for r in out]
    if len(set(ids)) != len(ids):
        raise ValueError("QuestStaticRewards, PassiveSkillQuestStaticRewards: duplicate reward id")
    return {"rewards": sorted(out, key=lambda r: r["id"]), "markers": markers}


def capture(install, tools):
    from . import client_stats
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    projected = project(raw["tables"])
    wide_build, _, _, wide = read_tables(install, tools, stats=True)
    if wide_build != build:
        raise ValueError("stat text is from another Steam build")
    data = client_stats.project(wide)
    wanted = sorted({s for r in projected["rewards"] for s, _ in r["stats"]})
    stat_text = {s: {"row": ({k: data["stats"][s][k] for k in _ROW_KEYS} if s in data["stats"] else None),
                     "entry": data["text"].get(s)} for s in wanted}
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            **projected, "stat_text": stat_text}


class Rewards(dict):
    """{reward id: reward} with `derived` ({stat id: client_stats.derive() result}) and `preset` (ids of "all")."""

    derived: dict
    preset: frozenset


def load(snapshot, digest):
    """Validate a captured snapshot and return its Rewards index."""
    from . import passives
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA
            or not isinstance(snapshot.get("rewards"), list) or not isinstance(snapshot.get("stat_text"), dict)
            or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale campaign rewards snapshot")
    index = Rewards()
    for i, r in enumerate(snapshot["rewards"]):
        where = f"rewards[{i}]"
        if (not isinstance(r, dict) or set(r) != set(_KEYS) or not isinstance(r["id"], str) or r["id"] in index
                or r["kind"] not in ("permanent", "choice", "penalty") or r["phase"] not in
                ("campaign", "endgame", "unplaced") or (r["kind"] == "choice") != bool(r["group"])
                or not r["stats"] or any(not (isinstance(s, list) and len(s) == 2 and isinstance(s[0], str)
                                              and type(s[1]) is int) for s in r["stats"])):
            raise ValueError(f"{where}: malformed reward")
        index[r["id"]] = r
    index.derived = passives.derive_all(snapshot["stat_text"])
    index.preset = frozenset(i for i, r in index.items() if r["kind"] == "permanent" and r["phase"] == "campaign")
    return index


def select(index, rewards=PRESET_ALL):
    """The taken reward ids: "all" is the preset, None or an empty collection is none, else the given ids.

    Refuses unknown ids and two rewards of one choice group."""
    if rewards == PRESET_ALL and isinstance(rewards, str):
        return index.preset
    if rewards is None:
        return frozenset()
    if isinstance(rewards, (str, bytes)) or not isinstance(rewards, (list, tuple, set, frozenset)):
        raise ValueError(f"rewards must be {PRESET_ALL!r}, None or a collection of reward ids")
    taken = list(rewards)
    if len(set(taken)) != len(taken):
        raise ValueError("reward ids repeat")
    groups = {}
    for i in taken:
        if not isinstance(i, str) or i not in index:
            raise ValueError(f"unknown campaign reward {i!r}")
        group = index[i]["group"]
        if group and groups.setdefault(group, i) != i:
            raise ValueError(f"{i} and {groups[group]} are choices of one reward ({group})")
    return frozenset(taken)


def rows(index, taken):
    """Modifier rows and refusals of the taken rewards, as `passives.node_modifiers` returns them.

    Rows use the client lexicon's shape with source `reward:<id>`; a stat it cannot read is a refusal."""
    from . import client_stats, passives
    out, refusals = [], []
    for rid in sorted(taken):
        for stat, value in index[rid]["stats"]:
            result = index.derived.get(stat) or {"templates": None, "reason": passives.NO_STAT_TEXT}
            if result["templates"]:
                out += client_stats.rows(stat, value, f"reward:{rid}", result)
            else:
                refusals.append({"source": f"reward:{rid}", "stat": stat, "value": value, "reason": result["reason"]})
    return {"rows": out, "refusals": refusals}


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--list", action="store_true", help="print every reward")
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    digest = content_hash(snapshot)
    if args.list:
        index = load(snapshot, digest)
        for rid, r in index.items():
            print(rid, r["kind"], r["phase"], r["group"] or "-", r["stats"], "preset" if rid in index.preset else "")
    print(snapshot["sources"]["steam_build"], len(snapshot["rewards"]), "rewards,", snapshot["markers"],
          "marker-only dropped, preset", len(load(snapshot, digest).preset), digest)
