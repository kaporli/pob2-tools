"""Game constants read from the client: Character.ot, Monster.ot, GameConstants, ExperienceLevels, HideoutResistPenalties.

The object files hold the player and monster stat blocks (life per level, damage reduction cap, critical damage
bonus and so on).
See docs/specs/client-constants.md for what the client holds and what it does not.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.client_constants/1"
# /2 adds RECOVERY_CONSTANTS to game_constants. `capture` writes /2 only when asked (`recovery=True`), so /1 snapshots and
# their pinned hashes are unchanged; `load` accepts both.
SCHEMA_RECOVERY = "catalog.client_constants/2"
# /3 adds the recovery constants and DEFENCE_CONSTANTS (the base damage a deflected hit prevents) to game_constants and is written only
# when asked (`defence=True`).
SCHEMA_DEFENCE = "catalog.client_constants/3"
SCHEMAS = (SCHEMA, SCHEMA_RECOVERY, SCHEMA_DEFENCE)
CHARACTER = "Metadata/Characters/Character.ot"
MONSTER = "Metadata/Monsters/Monster.ot"
TABLES = (("GameConstants", ("Id", "Value", "Divisor")), ("ExperienceLevels", ("Level",)),
          ("HideoutResistPenalties", ("Id", "Penalty")))
GAME_CONSTANTS = ("DefaultMaxEvadeChancePercent",)
RECOVERY_CONSTANTS = ("BaseShieldRegenCooldownTimeMs",)  # Energy Shield recharge delay, milliseconds (divisor 1)
DEFENCE_CONSTANTS = ("BasePercentDamageDeflected",)
# /3 also keeps the KeywordPopups `Recoup` definition ("... over 8 seconds") and the seconds read from it.
KEYWORD_POPUPS = ("KeywordPopups", ("Id", "Term", "Definition"))
RECOUP_SECONDS = re.compile(r"over (\d+) seconds")
BLOCK_MAX_STAT = "object_inherent_base_maximum_block_%_from_ot"  # Character.ot: base maximum block chance
ES_RECHARGE_STAT = "energy_shield_recharge_rate_per_minute_%"  # Character.ot, in every snapshot's Stats block

# Stat ids each consumer reads, per object file.
CHARACTER_STATS = ("life_per_level", "mana_per_level", "accuracy_rating_per_level", "base_evasion_rating",
                   "maximum_physical_damage_reduction_%", "base_maximum_all_resistances_%",
                   "base_critical_hit_damage_bonus", "character_inherent_mana_regeneration_rate_per_minute_%")
MONSTER_STATS = ("maximum_physical_damage_reduction_%", "base_maximum_all_resistances_%",
                 "base_critical_hit_damage_bonus")

_NUMBER = re.compile(r"-?\d+(\.\d+)?")


def _value(text, where):
    if text in ("true", "false"):
        return text == "true"
    if text.startswith('"') and text.endswith('"') and len(text) >= 2:
        return text[1:-1]
    if _NUMBER.fullmatch(text):
        return float(text) if "." in text else int(text)
    raise ValueError(f"{where}: unreadable value {text!r}")


def parse_ot(text, where="object file"):
    """{"abstract", "extends", "stats"} of one .ot file. Only the Stats block is read, the other blocks are skipped.

    Refuses a file that extends anything but "nothing" (a parent file would have to be merged), a repeated stat
    and a Stats block that does not close.
    """
    abstract, extends, stats, state = False, None, {}, "head"
    for number, raw in enumerate(text.replace("\r", "").split("\n"), 1):
        line = raw.split("//", 1)[0].strip()
        if not line:
            continue
        here = f"{where}:{number}"
        if state == "head":
            if line == "abstract":
                abstract = True
            elif line.startswith("extends "):
                extends = _value(line[len("extends "):].strip(), here)
            elif line == "Stats":
                state = "open"
        elif state == "open":
            if line != "{":
                raise ValueError(f"{here}: expected '{{' after Stats")
            state = "stats"
        elif state == "stats":
            if line == "}":
                state = "done"
                break
            key, sep, value = line.partition("=")
            if not sep or not key.strip():
                raise ValueError(f"{here}: expected 'stat = value'")
            key = key.strip()
            if key in stats:
                raise ValueError(f"{here}: repeated stat {key}")
            stats[key] = _value(value.strip(), here)
    if state != "done":
        raise ValueError(f"{where}: no closed Stats block")
    if extends != "nothing":
        raise ValueError(f"{where}: extends {extends!r}, only 'nothing' is supported")
    return {"abstract": abstract, "extends": extends, "stats": stats}


def capture(install, tools, recovery=False, defence=False):
    build, versions, digest, raw = read_files(install, tools, (CHARACTER, MONSTER), TABLES + ((KEYWORD_POPUPS,) if defence else ()))
    parsed = {}
    for key, path in (("character", CHARACTER), ("monster", MONSTER)):
        text = raw["contents"].get(path)
        if text is None:
            raise ValueError(f"{path} not found in the client")
        parsed[key] = parse_ot(text, path)
    rows = raw["tables"]["GameConstants"]
    ids = [r["Id"] for r in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("GameConstants: duplicate Id")
    recovery = recovery or defence
    names = GAME_CONSTANTS + (RECOVERY_CONSTANTS if recovery else ()) + (DEFENCE_CONSTANTS if defence else ())
    wanted = {r["Id"]: {"value": r["Value"], "divisor": r["Divisor"]} for r in rows if r["Id"] in names}
    if len(wanted) != len(names):
        raise ValueError("GameConstants: missing " + ", ".join(n for n in names if n not in wanted))
    levels = sorted(r["Level"] for r in raw["tables"]["ExperienceLevels"])
    if levels != list(range(1, len(levels) + 1)):
        raise ValueError("ExperienceLevels: levels are not 1..n")
    extra = {}
    if defence:
        popup = [r["Definition"] for r in raw["tables"]["KeywordPopups"] if r["Id"] == "Recoup"]
        found = RECOUP_SECONDS.search(popup[0]) if len(popup) == 1 else None
        if found is None:
            raise ValueError("KeywordPopups: no single Recoup definition with a duration")
        extra = {"recoup": {"definition": popup[0], "seconds": int(found.group(1))}}
    return {"schema": SCHEMA_DEFENCE if defence else SCHEMA_RECOVERY if recovery else SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            **parsed, **extra, "game_constants": wanted, "max_level": levels[-1],
            "resist_penalties": [{"id": r["Id"], "penalty": r["Penalty"]}
                                 for r in raw["tables"]["HideoutResistPenalties"]]}


def capture_pinned(install, tools, digest, recovery=False, defence=False):
    """(snapshot, hash) of a fresh capture, refused when its hash is not `digest` (the audits' pinning)."""
    snapshot = capture(install, tools, recovery, defence)
    if content_hash(snapshot) != digest:
        raise SystemExit("stale client constants snapshot: " + content_hash(snapshot))
    return snapshot, digest


@dataclass(frozen=True)
class Constants:
    """The client values the engine reads. Percent values are whole percent as the client states them."""

    life_per_level: int
    mana_per_level: int
    accuracy_rating_per_level: int
    base_evasion_rating: int
    max_level: int
    player_physical_cap: int  # maximum_physical_damage_reduction_% in Character.ot
    monster_physical_cap: int  # the same stat in Monster.ot
    player_max_resist: int  # base_maximum_all_resistances_% in Character.ot
    monster_max_resist: int
    player_crit_bonus: int  # base_critical_hit_damage_bonus: extra damage percent on a critical hit
    monster_crit_bonus: int
    mana_regen_per_minute_percent: int  # character_inherent_mana_regeneration_rate_per_minute_%: percent of maximum Mana per minute
    evade_cap: int  # GameConstants DefaultMaxEvadeChancePercent
    resist_penalties: tuple  # distinct HideoutResistPenalties values, 0 down to the endgame penalty
    # Energy Shield recharge: percent of maximum per minute (Character.ot) and the delay in ms (GameConstants, /2 snapshots
    # only). None when the snapshot does not hold it; combat.recovery_model refuses then.
    es_recharge_per_minute_percent: int | None = None
    es_recharge_delay_ms: int | None = None
    # Block and deflection (/3 snapshots only): the base maximum block chance (Character.ot) and the base percent of damage a deflected hit
    # prevents (GameConstants). None when the snapshot does not hold them.
    block_max_base: int | None = None
    deflect_effect_base: int | None = None
    # Seconds the KeywordPopups `Recoup` entry gives ("... over 8 seconds"), /3 only.
    recoup_seconds: int | None = None


def _int(value, where):
    if type(value) is not int:
        raise ValueError(f"{where}: expected integer, got {value!r}")
    return value


def load(snapshot, digest):
    """Validate a captured snapshot against its hash and return Constants."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") not in SCHEMAS
            or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale client constants snapshot")
    side = {}
    for key, names in (("character", CHARACTER_STATS), ("monster", MONSTER_STATS)):
        block = snapshot.get(key)
        stats = block.get("stats") if isinstance(block, dict) else None
        if not isinstance(stats, dict) or block.get("extends") != "nothing":
            raise ValueError(f"client constants: invalid {key} block")
        for name in names:
            if name not in stats:
                raise ValueError(f"client constants: {key} lacks {name}")
            _int(stats[name], f"{key}.{name}")
        side[key] = stats
    ch, mo = side["character"], side["monster"]
    evade = (snapshot.get("game_constants") or {}).get("DefaultMaxEvadeChancePercent")
    if not isinstance(evade, dict) or evade.get("divisor") != 1:
        raise ValueError("client constants: invalid DefaultMaxEvadeChancePercent")
    penalties = tuple(sorted({_int(r.get("penalty"), "resist penalty")
                              for r in snapshot.get("resist_penalties") or []}, reverse=True))
    if not penalties or penalties[0] != 0:
        raise ValueError("client constants: resist penalties must include 0")
    recharge = ch.get(ES_RECHARGE_STAT)
    delay = (snapshot.get("game_constants") or {}).get(RECOVERY_CONSTANTS[0])
    has_recovery = snapshot["schema"] in (SCHEMA_RECOVERY, SCHEMA_DEFENCE)
    deflect = (snapshot.get("game_constants") or {}).get(DEFENCE_CONSTANTS[0])
    if snapshot["schema"] == SCHEMA_DEFENCE:
        if not isinstance(deflect, dict) or deflect.get("divisor") != 1:
            raise ValueError("client constants: invalid " + DEFENCE_CONSTANTS[0])
        _int(deflect.get("value"), DEFENCE_CONSTANTS[0])
        _int(ch.get(BLOCK_MAX_STAT), BLOCK_MAX_STAT)
        recoup = snapshot.get("recoup")
        found = RECOUP_SECONDS.search(recoup.get("definition", "")) if isinstance(recoup, dict) else None
        if found is None or int(found.group(1)) != _int(recoup.get("seconds"), "recoup seconds"):
            raise ValueError("client constants: invalid recoup duration")
    if has_recovery:
        if not isinstance(delay, dict) or delay.get("divisor") != 1:
            raise ValueError("client constants: invalid " + RECOVERY_CONSTANTS[0])
        _int(delay.get("value"), RECOVERY_CONSTANTS[0])
        _int(recharge, ES_RECHARGE_STAT)
    return Constants(
        life_per_level=ch["life_per_level"], mana_per_level=ch["mana_per_level"],
        accuracy_rating_per_level=ch["accuracy_rating_per_level"], base_evasion_rating=ch["base_evasion_rating"],
        max_level=_int(snapshot.get("max_level"), "max_level"),
        player_physical_cap=ch["maximum_physical_damage_reduction_%"],
        monster_physical_cap=mo["maximum_physical_damage_reduction_%"],
        player_max_resist=ch["base_maximum_all_resistances_%"], monster_max_resist=mo["base_maximum_all_resistances_%"],
        player_crit_bonus=ch["base_critical_hit_damage_bonus"], monster_crit_bonus=mo["base_critical_hit_damage_bonus"],
        mana_regen_per_minute_percent=ch["character_inherent_mana_regeneration_rate_per_minute_%"],
        evade_cap=_int(evade.get("value"), "DefaultMaxEvadeChancePercent"), resist_penalties=penalties,
        es_recharge_per_minute_percent=recharge if has_recovery else None,
        es_recharge_delay_ms=delay["value"] if has_recovery else None,
        block_max_base=ch[BLOCK_MAX_STAT] if snapshot["schema"] == SCHEMA_DEFENCE else None,
        deflect_effect_base=deflect["value"] if snapshot["schema"] == SCHEMA_DEFENCE else None,
        recoup_seconds=snapshot["recoup"]["seconds"] if snapshot["schema"] == SCHEMA_DEFENCE else None)


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--recovery", action="store_true", help="schema /2: add the Energy Shield recharge delay")
    parser.add_argument("--defence", action="store_true", help="schema /3: /2 plus the deflect effect (block maximum comes from Character.ot)")
    parser.add_argument("--out", type=Path, help="write the snapshot here (the audits' excerpt mode reads it)")
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve(), args.recovery, args.defence)
    if args.out:
        import json
        args.out.write_text(json.dumps(snapshot), encoding="utf-8")
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
