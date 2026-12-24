"""Model-tier clear and boss workloads (G3M, #132 item 2, #89 item 1). See docs/specs/workloads.md.

A workload is a versioned, hashed definition: a target layout and route, a monster level read from the client table
`catalog.monster_stats` (DefaultMonsterStats: life, armour, evasion, accuracy, damage), a pinned client monster variety read from
`catalog.monster_varieties` (life and damage multiplier, attack time, resistances through the monster type), and the values the
client files read here do not state. Every such value is an explicit assumption with a basis and at least one alternative (other
client rows where the value is a row choice), and `sensitivity` runs the alternatives. Nothing here reads an owner recording, an
encounter name or an Observation.

The result is a model-tier result: proxy clear time (or proxy boss time), survival pass or fail, and the assumptions. It is
never labelled an actual map completion time, and `gameplay_validated` is always False.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from ..catalog import client_values, client_values_pinned, monster_base, monster_resistances, monster_stats, monster_varieties
from ..combat import geometry, incoming, survival_run
from ..combat.enemy_presets import calculated, natural
from ..domain.identity import content_hash

SCHEMA = "workload/2"
RESULT_SCHEMA = "workload-result/2"
SET_SCHEMA = "workload-set/2"
SET_VERSION = "p09-model-workloads/2"  # the pinned evidence set (WORKLOADS, BY_ID, workload_set() with no argument)
SET_VERSION_3 = "p09-model-workloads/3"  # client rarity multipliers
SET_VERSION_4 = "p09-model-workloads/4"  # resistances by rarity and monster level; the default for new runs (DEFAULT_SET_VERSION)
DEFAULT_SET_VERSION = SET_VERSION_4
TIER = "G3M"
VALIDATION = "model_estimate"
LABEL = "model-tier proxy time; not actual map completion time"
MONSTER_STATS_SHA256 = "896307cbabff01851c876ebff0f7f535841f89dc0cf50301e47e99c0d6e4e723"
MONSTER_VARIETIES_SHA256 = "ae7841af90ab7acdd62e219e9a2e30a3581e2f418ba305bf7f300541ce8b229d"
US = 1_000_000
KINDS = ("clear", "boss")
NOT_MODELED = (
    "monster behaviour, pathing and collision (every living target attacks on a fixed interval)",
    "encounter scripting: adds, phase triggers, telegraphed attacks and dodging (windows and the second stream are stated, not derived)",
    "monster rarity: no rarity life or damage multiplier is in the client files read, so it is an assumption",
    "monster modifiers (Mods rows of a variety) and the monster type's Armour, Evasion and DamageSpread (units not stated, not applied)",
    "block, suppression, flasks, leech, recoup (see combat/incoming and combat/survival_run)",
    "player movement skills, terrain and loot pickup",
)
_TYPES = ("physical", "fire", "cold", "lightning", "chaos")
RULE_PREFIX = "first row in table order under Metadata/Monsters/ with "


def _a(value, alternatives, basis):
    return {"value": value, "alternatives": alternatives, "basis": basis}


def _row(index, id, rule):
    return {"index": index, "id": id, "rule": rule}


@dataclass(frozen=True)
class WorkloadDef:
    id: str
    kind: str
    layout: str  # "dense" (grid) or "spread" (line): the geometry presets
    assumptions: dict = field(compare=True)
    set_version: str = SET_VERSION

    def __post_init__(self):
        if self.kind not in KINDS or self.layout not in ("dense", "spread"):
            raise ValueError("kind is clear or boss, layout is dense or spread")
        for key, a in self.assumptions.items():
            if set(a) != {"value", "alternatives", "basis"} or not a["alternatives"] or not a["basis"]:
                raise ValueError(f"assumption {key}: value, a non-empty alternatives list and a basis are required")
            if a["value"] in a["alternatives"]:
                raise ValueError(f"assumption {key}: an alternative equals the value")
        required = _REQUIRED if self.set_version == SET_VERSION else (_REQUIRED - {"rarity_life_pct"}) | {"rarity"}
        if self.set_version == SET_VERSION_4:
            required |= {"resistance_between_levels"}
        missing = required - set(self.assumptions)
        if missing:
            raise ValueError(f"missing assumptions: {sorted(missing)}")
        if self.kind == "boss" and self.layout != "spread":
            raise ValueError("a boss workload is one target")

    def value(self, key):
        return self.assumptions[key]["value"]

    def positions(self):
        """The resolved target positions of one stop, `[name, x, y]` in layout order: they are part of the hash."""
        return [[p.name, p.x, p.y] for p in _layout(self, 1).places]

    def to_dict(self):
        return {"schema": SCHEMA, "set_version": self.set_version, "id": self.id, "kind": self.kind, "layout": self.layout,
                "layout_positions": self.positions(),
                "sources": {"monster_stats": monster_stats.SCHEMA, "monster_stats_sha256": MONSTER_STATS_SHA256,
                            "monster_varieties": monster_varieties.SCHEMA, "monster_varieties_sha256": MONSTER_VARIETIES_SHA256,
                            "level_columns": ["life", "armour", "evasion", "accuracy", "damage"],
                            "variety_columns": ["life_multiplier", "damage_multiplier", "attack_speed", "resistances"],
                            "route_unit": "ten units are one metre (client area radius unit)"},
                "assumptions": self.assumptions, "tier": TIER, "gameplay_validated": False}

    @property
    def hash(self):
        return content_hash(self.to_dict())

    def with_rarity(self, rarity):
        """The same workload with the client's life and damage multipliers of `rarity` (normal, magic, rare, unique) in place of
        the declared `rarity_life_pct`; the damage multiplier scales `attack_multiplier_pct`. A new hash."""
        if "rarity" in self.assumptions:  # sets /3 and /4: the rarity is an assumption of its own
            return self if rarity == self.value("rarity") else self.variant("rarity", rarity)
        life_pct, damage_pct = rarity_percents(rarity)
        attack = self.assumptions["attack_multiplier_pct"]
        scaled = attack["value"] * damage_pct
        if scaled % 100:
            raise ValueError("attack_multiplier_pct does not scale to a whole percent")
        a = self.assumptions["rarity_life_pct"]
        return WorkloadDef(f"{self.id}~rarity={rarity}", self.kind, self.layout,
                           {**self.assumptions, "rarity_life_pct": {**a, "value": life_pct},
                            "attack_multiplier_pct": {**attack, "value": scaled // 100}}, self.set_version)

    def variant(self, key, value):
        """The same workload with one assumption set to one of its listed alternatives (a new hash)."""
        a = self.assumptions.get(key)
        if a is None or value not in a["alternatives"]:
            raise ValueError(f"{key}: {value!r} is not a listed alternative")
        return WorkloadDef(f"{self.id}~{key}={json.dumps(value, sort_keys=True, separators=(',', ':'))}", self.kind, self.layout,
                           {**self.assumptions, key: {**a, "value": value, "alternatives": [a["value"]] +
                                                      [x for x in a["alternatives"] if x != value]}}, self.set_version)


def rarity_percents(rarity):
    """(life percent, damage percent) of a monster rarity, from the client's rarity mods (`catalog.client_values`).

    Sets /3 and /4 (`DEFAULT_SET_VERSION`) have the rarity as an assumption of its own (normal, magic, rare, unique) and read these values.
    Set /2 (`WORKLOADS`, kept for its pinned evidence) still lists 100 with 150 and 300; `with_rarity` applies them to it.

    `monster_life_+%_final_from_rarity` and `monster_rarity_damage_+%_final` are `+% final` (more) stats: Magic 148 and 0,
    Rare 700 and 0, Unique 2800 and -35. A Normal monster has no rarity mod (100, 100)."""
    if rarity == "normal":
        return 100, 100
    row = client_values.load(client_values_pinned.SNAPSHOT, client_values_pinned.DIGEST)["rarity"].get(rarity)
    if row is None:
        raise ValueError("rarity is normal, magic, rare or unique")
    return 100 + row["monster_life_+%_final_from_rarity"], 100 + row["monster_rarity_damage_+%_final"]


_REQUIRED = frozenset({"monster_level", "variety", "resistance_tier", "rarity_life_pct", "attack_time_scale_pct",
                       "layout_count", "layout_spacing_units", "route_stops", "route_leg_units", "route_speed_units_per_s",
                       "attack_multiplier_pct", "attack_shares_pct", "hit_horizon_s", "threshold_min_life_pct",
                       "threshold_timeout_s"})

_B_LEVEL = "the monster level is chosen; its life, armour, evasion, accuracy and damage are client values (DefaultMonsterStats)"
_B_VARIETY = ("a client MonsterVarieties row, pinned by index and id and chosen by the rule in the row; its LifeMultiplier, DamageMultiplier, "
              "AttackSpeed and (through its MonsterTypes row) resistances are client values. The alternatives are other client rows")
_B_TIER = ("the client resistance rows have five tier columns and the files read here do not say which applies; the baseline is the "
           "fourth, which equals 15 (minor) and 30 (major), the lowest non-zero column")
_B_RARITY = ("no rarity life multiplier is in the client files read (the rarity scaling tables are in the pinned schema, not in the "
             "installed client); 100 is the variety's own multiplier alone")
_B_SCALE = "monster attack time modifiers (Mods rows) are not traced; 100 is the variety's AttackSpeed read as milliseconds"
_B_MULT = "the client files read here do not give the damage effectiveness of the monster's attack; a declared percent of the level damage"
_B_SHARES = "the split of one hit over damage types is not client data"
_B_ROUTE = "route length and speed are not client data; Character.ot Pathfinding.base_speed 37 has no stated unit"
_B_LAYOUT = "layout presets are geometry inputs (combat/geometry dense_layout and spread_layout); packs are not client data"
_B_HORIZON = "the incoming hits are declared for this long; a clear that outlasts it fails rather than escapes the hits"
_B_THRESH = "a stated pass threshold, not game data"


def _common(level, variety, alts, count, spacing, stops, leg, speed, shares, horizon, timeout):
    return {
        "monster_level": _a(level, [level - 5, level + 4], _B_LEVEL),
        "variety": _a(variety, alts, _B_VARIETY),
        "resistance_tier": _a(4, [3, 1], _B_TIER),
        "rarity_life_pct": _a(100, [150, 300], _B_RARITY),
        "attack_time_scale_pct": _a(100, [67, 150], _B_SCALE),
        "layout_count": _a(count, [max(1, count // 2), count + count // 2], _B_LAYOUT),
        "layout_spacing_units": _a(spacing, [spacing // 2 + 1, spacing * 2], _B_LAYOUT),
        "route_stops": _a(stops, [1, stops + 1], _B_ROUTE),
        "route_leg_units": _a(leg, [leg // 2, leg * 2], _B_ROUTE),
        "route_speed_units_per_s": _a(speed, [speed * 3 // 5, speed * 3 // 2], _B_ROUTE),
        "attack_multiplier_pct": _a(100, [50, 200], _B_MULT),
        "attack_shares_pct": _a(shares, [{"fire": 100}, {"physical": 50, "fire": 50}] if shares != {"fire": 100}
                                else [{"physical": 100}], _B_SHARES),
        "hit_horizon_s": _a(horizon, [horizon * 2], _B_HORIZON),
        "threshold_min_life_pct": _a(0, [10, 25], _B_THRESH),
        "threshold_timeout_s": _a(timeout, [timeout // 2, timeout * 2], _B_THRESH),
    }


# Pinned client MonsterVarieties rows (index, id) and the rule that selects each (checked by a test against the snapshot).
ANY = _row(0, "Any", "the row with Id Any (the generic monster): life 100, damage 100, attack 830, no resistances")
FIRE_SKELETON = _row(406, "Metadata/Monsters/Skeletons/Basic/GraveSkeletonCasterFire",
                     RULE_PREFIX + "life 100, damage 100, attack 1500, not a boss, resistance rows [5]")
HUMANOID = _row(1072, "Metadata/Monsters/CrazedCannibalPicts/PictMaleAxeShield",
                RULE_PREFIX + "life 110, damage 100, attack 1500, not a boss, resistance rows [0]")
BOSS_250 = _row(1142, "Metadata/Monsters/VaalMonsters/ViperNapuatzi/ViperNapuatziAzmeriStandalone",
                RULE_PREFIX + "life 250, damage 250, attack 1500, BossHealthBar, resistance rows [0]")
BOSS_288 = _row(1620, "Metadata/Monsters/TwilightOrderSoldiers/TwilightOrderGuardBoss",
                RULE_PREFIX + "life 288, damage 250, attack 1500, BossHealthBar, resistance rows [0]")
BOSS_375 = _row(1557, "Metadata/Monsters/KaruiChieftain/KaruiCaptainBoss",
                RULE_PREFIX + "life 375, damage 285, attack 1500, BossHealthBar")
BOSS_PHASED = _row(1496, "Metadata/Monsters/SirenMonster/SirenBoss",
                   RULE_PREFIX + "life 288, damage 283, attack 1500, BossHealthBar, resistance rows [2, 11]")
BOSS_SLOW = _row(429, "Metadata/Monsters/TitanBoss/TitanBoss",
                 RULE_PREFIX + "life 300, damage 313, attack 6000, BossHealthBar")


def _definitions():
    clear_dense = WorkloadDef("p09-model-clear-dense", "clear", "dense", _common(
        80, ANY, [FIRE_SKELETON, HUMANOID], 24, 12, 2, 300, 100, {"physical": 100}, 120, 90))
    clear_spread = WorkloadDef("p09-model-clear-spread", "clear", "spread", _common(
        80, FIRE_SKELETON, [ANY, HUMANOID], 12, 60, 3, 300, 100, {"physical": 100}, 120, 90))
    boss_open = _common(80, BOSS_250, [BOSS_288, BOSS_375], 1, 1, 1, 200, 100, {"physical": 100}, 300, 240)
    boss_phased = _common(83, BOSS_PHASED, [BOSS_SLOW, BOSS_250], 1, 1, 1, 200, 100, {"physical": 100}, 300, 240)
    for b in (boss_open, boss_phased):
        b["layout_count"] = _a(1, [2], "a boss workload is one target; the alternative adds a second boss body (a test only)")
        b["layout_spacing_units"] = _a(1, [2], _B_LAYOUT)
        b["route_stops"] = _a(1, [2], _B_ROUTE)
    boss_phased["targetable_windows_s"] = _a(
        [[0, 20], [30, 50], [60, 300]], [[[0, 20], [35, 55], [70, 300]], [[0, 300]]],
        "invulnerability windows are stated relative to the boss's arrival; the client files read here state no encounter timing")
    boss_phased["slam_interval_us"] = _a(6_000_000, [4_000_000, 9_000_000],
                                         "a second attack stream is not in the client files read; a stated interval")
    boss_phased["slam_multiplier_pct"] = _a(400, [200, 800], _B_MULT)
    boss_phased["slam_shares_pct"] = _a({"fire": 100}, [{"physical": 100}], _B_SHARES)
    boss_open["targetable_windows_s"] = _a([[0, 300]], [[[0, 60], [75, 300]]],
                                           "a boss that is always targetable; the alternative adds one invulnerable gap")
    return (clear_dense, clear_spread,
            WorkloadDef("p09-model-boss-open", "boss", "spread", boss_open),
            WorkloadDef("p09-model-boss-phased", "boss", "spread", boss_phased))


WORKLOADS = _definitions()
BY_ID = {w.id: w for w in WORKLOADS}
_B_RARITY_3 = ("the monster rarity is chosen; the client's multipliers are the Mods rows MonsterMagic2, MonsterRare2, MonsterUnique2 "
               "and the `...5` rows (`monster_life_+%_final_from_rarity` 148, 700, 2800; `monster_rarity_damage_+%_final` 0, 0, -35): "
               "life x2.48, x8, x29 and damage x1, x1, x0.65 as more multipliers. Normal has none (x1)")


def _definitions_3():
    out = []
    for w in WORKLOADS:
        a = {k: v for k, v in w.assumptions.items() if k != "rarity_life_pct"}
        a["rarity"] = _a("normal", ["magic", "rare", "unique"], _B_RARITY_3)
        out.append(WorkloadDef(w.id, w.kind, w.layout, a, SET_VERSION_3))
    return tuple(out)


WORKLOADS_3 = _definitions_3()
BY_ID_3 = {w.id: w for w in WORKLOADS_3}
BY_RARITY = "rarity"  # the value of `resistance_tier` that follows the workload's rarity
_B_TIER_4 = ("the client's resistance rows hold four values per element, read as Normal, Magic, Rare, Unique in the order of the client's Rarity "
             "table; no file or function read here names them, so it is a choice. The baseline follows the workload's rarity; a number is one "
             "of the four for every rarity (sets /2 and /3 read 4, the unique value, at its first level)")
_B_BETWEEN = ("a unique value is a list with the monster levels it belongs to (minor 15, 15, 20, 45 at 0, 45, 64, 76); no function of the client that "
              "reads it was found, so how it goes between two levels is a choice. It matters for the unique value below the last level only")


def _definitions_4():
    out = []
    for w in WORKLOADS_3:
        a = {**w.assumptions, "resistance_tier": _a(BY_RARITY, [4, 3, 1], _B_TIER_4),
             "resistance_between_levels": _a(monster_resistances.BETWEEN[0], list(monster_resistances.BETWEEN[1:]), _B_BETWEEN)}
        out.append(WorkloadDef(w.id, w.kind, w.layout, a, SET_VERSION_4))
    return tuple(out)


WORKLOADS_4 = _definitions_4()
BY_ID_4 = {w.id: w for w in WORKLOADS_4}
SETS = {SET_VERSION: WORKLOADS, SET_VERSION_3: WORKLOADS_3, SET_VERSION_4: WORKLOADS_4}


def workload_set(version=SET_VERSION):
    """The set definition: /2 by default (its pinned evidence), `DEFAULT_SET_VERSION` (/4) for new runs."""
    if version not in SETS:
        raise ValueError(f"unknown workload set {version!r}")
    wls = SETS[version]
    return {"schema": SET_SCHEMA, "version": version, "tier": TIER, "gameplay_validated": False,
            "monster_stats_sha256": MONSTER_STATS_SHA256, "monster_varieties_sha256": MONSTER_VARIETIES_SHA256,
            "workloads": [w.to_dict() for w in wls], "hashes": {w.id: w.hash for w in wls},
            "set_hash": content_hash([w.hash for w in wls])}


# ------------------------------------------------------------------ the monster side

@dataclass(frozen=True)
class ClientData:
    levels: dict  # monster_stats.load()
    tables: monster_varieties.Tables
    base: object = None  # opt-in (#388): monster_base.load(), the armour and evasion the client calculates


def load_data(stats_pair, varieties_pair, base=None):
    """The client data of the workloads from two (snapshot, hash) pairs; a hash other than the pinned one is refused. base: the
    constants of `catalog.monster_base.capture` (the minion model snapshot holds them); then monsters have the armour and evasion the client
    calculates from their type."""
    if stats_pair[1] != MONSTER_STATS_SHA256:
        raise ValueError("the workloads are defined against monster stats " + MONSTER_STATS_SHA256)
    if varieties_pair[1] != MONSTER_VARIETIES_SHA256:
        raise ValueError("the workloads are defined against monster varieties " + MONSTER_VARIETIES_SHA256)
    return ClientData(monster_stats.load(*stats_pair), monster_varieties.load(*varieties_pair),
                      None if base is None else monster_base.load(base))


def _fractions(shares_pct):
    if not shares_pct or any(t not in _TYPES or type(p) is not int or p < 0 for t, p in shares_pct.items()) \
            or sum(shares_pct.values()) != 100:
        raise ValueError("shares are whole percents of the damage types and sum to 100")
    return {t: Fraction(p, 100) for t, p in shares_pct.items()}


def variety(wl, data):
    """The pinned client variety row of the workload (refused if the snapshot's row at that index has another id)."""
    v = wl.value("variety")
    return data.tables.variety(v["index"], v["id"])


def resistances(wl, data):
    """{element: percent} of the variety's type (client rows): in set /4 those of the workload's rarity at its monster level, in the frozen
    sets /2 and /3 the value of the declared tier at its first level."""
    tier, row = wl.value("resistance_tier"), variety(wl, data)
    if tier != BY_RARITY and tier not in (1, 2, 3, 4):
        raise ValueError("resistance_tier is 1 to 4" + (f" or {BY_RARITY!r}" if wl.set_version == SET_VERSION_4 else ""))
    rarity = wl.value("rarity") if tier == BY_RARITY else monster_resistances.RARITIES[tier - 1]
    if wl.set_version != SET_VERSION_4:
        return data.tables.resistances_of(row, rarity, 0)
    return data.tables.resistances_of(row, rarity, wl.value("monster_level"), wl.value("resistance_between_levels"))


def interval_us(wl, data):
    """The main attack interval: the variety's AttackSpeed read as milliseconds, scaled by the stated percent."""
    return variety(wl, data).attack_speed * 1000 * wl.value("attack_time_scale_pct") // 100


def preset(wl, data, rules):
    """The natural client monster of the workload's level with the variety's resistances (`combat.enemy_presets`), before the monster
    maximum: a major unique value is 90 from level 76, and the hit applies the maximum after exposure (`combat.mitigation`)."""
    res = tuple(sorted((k, v) for k, v in resistances(wl, data).items() if v))
    if data.base is not None:
        kind = data.tables.types[variety(wl, data).type]
        return calculated(data.levels, rules, wl.value("monster_level"), data.base, kind["armour"], kind["evasion"], res)
    return natural(data.levels, rules, wl.value("monster_level"), res)


def enemy_profile(wl, data, rules):
    """The enemy a build is scored against for this workload: `evaluation.client_score.EnemyProfile`. Imported here so the
    module stays light for callers that only run workloads."""
    from . import client_score
    p = preset(wl, data, rules)
    return client_score.profile(p, _fractions(wl.value("attack_shares_pct")), _multiplier(wl, data),
                                hit_rate=US / interval_us(wl, data))


def _rarity_pcts(wl):
    """(life percent, damage percent) of the workload's rarity: the client's under sets /3 and /4, (the declared life percent, 100) under /2."""
    if "rarity" in wl.assumptions:
        return rarity_percents(wl.value("rarity"))
    return wl.value("rarity_life_pct"), 100


def _multiplier(wl, data):
    return Fraction(variety(wl, data).damage_multiplier * wl.value("attack_multiplier_pct") * _rarity_pcts(wl)[1], 1_000_000)


# ------------------------------------------------------------------ the build side

@dataclass(frozen=True)
class ManaInputs:
    """Opt-in mana sustain: pool, total regeneration and gain per second, whole Mana per use."""

    pool: int
    gain_per_s: float
    cost_per_use: int

    def __post_init__(self):
        if type(self.pool) is not int or self.pool < 0 or type(self.cost_per_use) is not int or self.cost_per_use < 0:
            raise ValueError("pool and cost_per_use are whole numbers >= 0")
        if isinstance(self.gain_per_s, bool) or not isinstance(self.gain_per_s, (int, float)) or not 0 <= self.gain_per_s < math.inf:
            raise ValueError("gain_per_s is a finite number >= 0")


@dataclass(frozen=True)
class BuildInputs:
    """What a build brings to a workload. `damage_per_hit` is the expected damage of one use against this workload's enemy
    (`enemy_profile`); `scored_against` is that workload's hash, or None when the caller does not say."""

    defences: incoming.Defences
    geometry: geometry.SkillGeometry
    mode: str
    interval_us: int
    damage_per_hit: int
    hit_delay_us: int = 0
    stacking: str = "refuse"
    max_casts: int = 100_000
    recovery: survival_run.Recovery = survival_run.Recovery()
    evasion: bool = False
    mana: ManaInputs | None = None
    scored_against: str | None = None

    @classmethod
    def from_score(cls, score, geom, mode, *, hit_delay_us=0, scored_against=None, **kw):
        """From a `client_score.Score`: expected damage of one use, the use rate, the defences and (if the score has a mana
        report that pays in Mana) the mana sustain inputs. Mind Over Matter is read from the score's mana report: the build keeps
        its mana pool as a damage pool and has no mana sustain inputs (`run(mana_sustain=True)` refuses it for that reason)."""
        if score.status != "scored" or score.damage is None or not score.rate:
            raise ValueError("the score is refused: " + "; ".join(score.reasons))
        s = score.survival
        res = tuple((k, v) for k, v in s["resistances"]) if not isinstance(s["resistances"], dict) else tuple(s["resistances"].items())
        m = s.get("mana")
        mom = bool(m and m.get("mind_over_matter"))
        d = incoming.Defences(s["life"], s["energy_shield"], s["armour"], s["evasion"], res,
                              mana=m["mana"] if mom else 0, mana_share=100 if mom else 0)
        d = incoming.mitigated(d, **s.get("rolls", {}))  # #388: the score's evade cap and extra rolls; a plain Defences without them
        if s.get("immune"):  # #388: the types the build takes nothing of; the workload's hits keep their size
            d = incoming.immune(d, tuple(s["immune"]))
        mana = None
        if m and not mom and m.get("cost_resource") == "mana":
            mana = ManaInputs(int(m["mana"]), float(m["gain"]), int(m["cost_per_use"]))
        charges = None if score.charges is None else {k: str(v) if isinstance(v, Fraction) else v for k, v in score.charges.items()}
        if charges is not None:
            if mode == "area":
                raise ValueError("area mode applies the whole damage of a use to every target; a charged build's strikes "
                                 "all hit the cast target (single-target model), so area mode is refused")
            cls = ChargedBuildInputs
            kw = {**kw, "charges": charges}
        return cls(d, geom, mode, max(1, round(US / score.rate)), max(1, int(score.damage)), hit_delay_us=hit_delay_us,
                   mana=mana, scored_against=scored_against, **kw)


@dataclass(frozen=True)
class ChargedBuildInputs(BuildInputs):
    """BuildInputs of a charge-consuming skill (#298): `charges` is the assumption from `Score.charges`, recorded in the result. A
    subclass so that the fields, and the hash, of a plain `BuildInputs` stay as they were."""

    charges: dict | None = None


# ------------------------------------------------------------------ the run

def _layout(wl, hp):
    p = wl.value
    if wl.kind == "boss":
        arrive = -(-p("route_leg_units") * US // p("route_speed_units_per_s"))
        windows = tuple((arrive + a * US, arrive + b * US) for a, b in p("targetable_windows_s"))
        places = (geometry.Place("boss", 0, 0, hp, windows),)
        if p("layout_count") > 1:
            places += tuple(geometry.Place(f"boss{i}", i * p("layout_spacing_units"), 0, hp, windows)
                            for i in range(1, p("layout_count")))
        return geometry.Layout(places)
    make = geometry.dense_layout if wl.layout == "dense" else geometry.spread_layout
    return make(p("layout_count"), p("layout_spacing_units"), hp)


def life(wl, data):
    """Life of each target: the level row's life x the variety's LifeMultiplier x the stated rarity percent."""
    hp = data.levels[wl.value("monster_level")].life * variety(wl, data).life_multiplier * _rarity_pcts(wl)[0] // 10_000
    if hp < 1:
        raise ValueError("monster life rounds to zero")
    return hp


def _hits(wl, data, pre, route):
    p = wl.value
    horizon_us = p("hit_horizon_s") * US
    streams = [(interval_us(wl, data), _multiplier(wl, data), p("attack_shares_pct"))]
    if "slam_interval_us" in wl.assumptions:
        streams.append((p("slam_interval_us"), Fraction(p("slam_multiplier_pct"), 100), p("slam_shares_pct")))
    out = []
    for interval, mult, shares in streams:
        hit = pre.hit(_fractions(shares), mult, hit_rate=US / interval)
        count = -(-horizon_us // interval)
        for si, stop in enumerate(route.stops):
            for place in stop.layout.places:
                out.append(survival_run.EnemyHit(0, hit, count, interval, si, place.name))
    return tuple(out)


def _mana_check(mana, uses, hit_delay_us):
    """Can the pool pay every use? Regeneration is continuous and capped at the pool; a use is paid at its cast time."""
    have, last, low = float(mana.pool), 0, float(mana.pool)
    for _, hit_t, *_rest in uses:
        t = hit_t - hit_delay_us
        have = min(mana.pool, have + mana.gain_per_s * (t - last) / US)
        last = t
        if have < mana.cost_per_use:
            return {"pass": False, "first_short_at_us": t, "min_mana": round(min(low, have), 3)}
        have -= mana.cost_per_use
        low = min(low, have)
    return {"pass": True, "first_short_at_us": None, "min_mana": round(low, 3)}


def _charge_notes(charges):
    if charges is None:
        return []
    out = ["charges: the count is the caller's assumption; generation and expiry are not modelled, and every strike hits the cast "
           "target. " + charges["scope"]]
    if charges.get("above_client_base_maximum"):
        out.append("charges: " + charges["maximum_note"])
    return out


def run(wl, build, data, rules, *, mana_sustain=False):
    """Run one workload for one build and return the G3M result dict. `build` is a `BuildInputs`, `data` a `ClientData`.
    `mana_sustain=True` (opt-in) also requires the build to pay every use (see `_mana_check`); it is refused first for a Mind Over
    Matter build, where mana is also the damage pool, and then for a build without mana inputs."""
    if not isinstance(wl, WorkloadDef) or not isinstance(build, BuildInputs) or not isinstance(data, ClientData):
        raise TypeError("expected a WorkloadDef, BuildInputs and ClientData")
    if build.scored_against is not None and build.scored_against != wl.hash:
        raise ValueError("the build's damage was scored against another workload")
    if mana_sustain and build.defences.mana_share:
        raise ValueError("mana sustain is refused for a Mind Over Matter build: mana is also the damage pool and is not shared")
    if mana_sustain and build.mana is None:
        raise ValueError("mana sustain needs BuildInputs.mana (a build that pays in Mana, without Mind Over Matter)")
    pre = preset(wl, data, rules)
    layout = _layout(wl, life(wl, data))
    p = wl.value
    stops = tuple(geometry.Stop(layout, p("route_leg_units")) for _ in range(p("route_stops")))
    route = geometry.Route(stops, p("route_speed_units_per_s"))
    scen = survival_run.Scenario(build.defences, rules, survival_run.Workload(_hits(wl, data, pre, route)), build.recovery,
                                 build.evasion)
    cast = geometry.Cast(build.mode, build.interval_us, build.damage_per_hit, build.hit_delay_us, stacking=build.stacking,
                         max_casts=build.max_casts)
    proxy = geometry.simulate(route, build.geometry, cast, scen)
    s = proxy.survival
    horizon_us = p("hit_horizon_s") * US
    checks = {"complete": proxy.complete, "alive": s["died_at_us"] is None,
              "life_floor": s["min_life"] >= build.defences.life * p("threshold_min_life_pct") / 100,
              "within_timeout": proxy.complete and proxy.clear_time_us <= p("threshold_timeout_s") * US,
              "within_hit_horizon": s["end_us"] <= horizon_us, "mana": None}
    mana = None
    if mana_sustain:
        mana = _mana_check(build.mana, proxy.uses, build.hit_delay_us)
        checks["mana"] = mana["pass"]
    reasons = []
    if not checks["complete"]:
        reasons.append("clear incomplete: " + proxy.reason)
    if not checks["alive"]:
        reasons.append(s["reason"])
    elif not checks["life_floor"]:
        reasons.append(f"life fell to {s['min_life']}, below the {p('threshold_min_life_pct')} percent floor")
    if checks["complete"] and not checks["within_timeout"]:
        reasons.append(f"proxy time above the {p('threshold_timeout_s')} s timeout")
    if not checks["within_hit_horizon"]:
        reasons.append(f"the clear outlasts the {p('hit_horizon_s')} s of declared hits")
    if mana is not None and not mana["pass"]:
        reasons.append(f"mana cannot pay a use at {mana['first_short_at_us']} us")
    ok = all(v for v in checks.values() if v is not None)
    time_key = "proxy_clear_time_us" if wl.kind == "clear" else "proxy_boss_time_us"
    survival = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in s.items() if k not in ("not_modeled",)}
    v = variety(wl, data)
    return {"schema": RESULT_SCHEMA, "tier": TIER, "validation": VALIDATION, "gameplay_validated": False, "label": LABEL,
            "workload": {"id": wl.id, "hash": wl.hash, "kind": wl.kind, "set_version": wl.set_version},
            "monster_stats_sha256": MONSTER_STATS_SHA256, "monster_varieties_sha256": MONSTER_VARIETIES_SHA256,
            time_key: proxy.clear_time_us, "complete": proxy.complete,
            "pass": ok, "reasons": reasons, "checks": checks, "survival": survival, "mana": mana,
            "client_values": {"variety": v.id, "life_multiplier": v.life_multiplier, "damage_multiplier": v.damage_multiplier,
                              "attack_speed": v.attack_speed, "target_life": life(wl, data),
                              "attack_interval_us": interval_us(wl, data), "resistances": resistances(wl, data)},
            "geometry": {"casts": proxy.casts, "kills": proxy.kills, "travel_us": proxy.travel_us, "fight_us": proxy.fight_us,
                         "wait_us": proxy.wait_us, "blocked_hits": proxy.blocked_hits,
                         "max_targets_in_a_use": proxy.max_targets_in_a_use, "label": proxy.label},
            "build": {"damage_per_hit": build.damage_per_hit, "interval_us": build.interval_us, "life": build.defences.life,
                      "energy_shield": build.defences.energy_shield, "damage_scored_against": build.scored_against,
                      **({"charge_assumption": build.charges} if getattr(build, "charges", None) is not None else {})},
            "assumptions": {k: a["value"] for k, a in sorted(wl.assumptions.items())},
            "not_modeled": list(NOT_MODELED) + list(s["not_modeled"])
            + _charge_notes(getattr(build, "charges", None))}


def sensitivity(wl, build, data, rules, *, mana_sustain=False):
    """Run the workload and each listed alternative of each assumption, one at a time. `build` is a `BuildInputs` or a
    function of a workload returning one (rescore a build when the enemy changes). Rows: key, value, pass, time, reasons."""
    def one(w, key, value):
        b = build(w) if callable(build) else build
        r = run(w, b, data, rules, mana_sustain=mana_sustain)
        t = r.get("proxy_clear_time_us", r.get("proxy_boss_time_us"))
        return {"key": key, "value": value, "pass": r["pass"], "time_us": t, "reasons": r["reasons"]}
    rows = [one(wl, None, None)]
    for key in sorted(wl.assumptions):
        for alt in wl.assumptions[key]["alternatives"]:
            rows.append(one(wl.variant(key, alt), key, alt))
    return rows


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="Write the workload set definitions.")
    parser.add_argument("--write", type=Path, required=True)
    parser.add_argument("--set", default=DEFAULT_SET_VERSION, choices=tuple(SETS))
    args = parser.parse_args(argv)
    args.write.write_text(json.dumps(workload_set(args.set), indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(workload_set(args.set)["set_hash"])


if __name__ == "__main__":
    main()
