"""Deployed skills: totems, ballistae and traps (#333, opt-in).

A deployer is an active skill that places a totem (`SummonsTotem`) or throws a trap (`ThrowsTrap`). It deals no damage itself: the
skill its gem registers beside it (the child) does, at the deployer's level, through the existing hit and timed models. This module
plans what the client puts around that hit:

* placement or throw time: the deployer's own timing row (cast time for a totem, weapon attack time for a trap) at a declared speed;
* trap throw cooldown and stored uses: the per-level timing row;
* limits: a totem's `base_number_of_totems_allowed`, a trap's `TrapBaseLimit` (GameConstants), plus the limit stats of the build;
* totem duration (`base_totem_duration`), rounded up to a whole client tick; trap arming time (`TrapBaseArmingTimeMs`) and expiry
  (`TrapBaseExpirationDurationMs`, 0 is no expiry);
* the damage and speed rows of the build and of the deployable supports, read as client stat ids.

Everything numeric comes from the catalog (`catalog.deployables`). What the client does not state stays a declared scenario input
(`Scenario`): how many totems are placed, how long a trap waits for an enemy, how many times a trap triggers. See
docs/specs/deployables.md.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

from .timing import _TICK_US, resolve

RULE = "deployables/1"

# Client stat ids this model reads and the role of each. The roles are engine vocabulary; the ids and values are the client's.
# Placement and throw speed (INC, additive with the declared speed percent).
PLACEMENT_SPEED = ("summon_totem_cast_speed_+%",)
# Speed of the skill the totem uses: attack skills, cast skills, ballista attacks (INC); the Spell Totem support's is MORE.
TOTEM_ATTACK_SPEED = ("totem_skill_attack_speed_+%",)
TOTEM_CAST_SPEED = ("totem_skill_cast_speed_+%",)
BALLISTA_ATTACK_SPEED = ("ballista_attack_speed_+%",)
SPELL_TOTEM_MORE = ("support_spell_totem_cast_speed_+%_final",)
GRENADE_BALLISTA_MORE = ("support_grenade_ballista_attack_speed_+%_final",)
TOTEM_DURATION = ("totem_duration_+%",)
TRAP_DURATION = ("trap_duration_+%",)
# Limits: added to the deployer's own (totems) or to `TrapBaseLimit` (traps). `number_of_totems_allowed_is_1` sets a totem limit.
TOTEM_LIMIT = ("number_of_additional_totems_allowed",)
BALLISTA_LIMIT = ("additional_ballista_totems_allowed",)
TRAP_LIMIT = ("base_number_of_traps_allowed",)
TOTEM_LIMIT_SET = ("number_of_totems_allowed_is_1",)
TRAP_COOLDOWN = ("placing_traps_cooldown_recovery_+%",)
EXTRA_TRAPS = ("base_number_of_additional_traps_to_attempt_to_throw",)
# Damage: INC rows of the build, MORE rows of the supports. Each applies to the deployed skill's hit.
DAMAGE_INC = {"totem_damage_+%": ("totem", "ballista"), "ballista_damage_+%": ("ballista",), "trap_damage_+%": ("trap",),
              "hazard_damage_+%": ("trap",)}
DAMAGE_MORE = {"support_trap_damage_+%_final": ("trap",), "support_clustertrap_damage_+%_final": ("trap",),
               "support_grenade_ballista_damage_+%_final": ("ballista",)}
EXTRA_THROW_COUNT = EXTRA_TRAPS
# Stat ids on the deployer and its supports that carry no number the model uses: they name the kind or the owner of a skill, or the
# skill deals no damage itself. Read as flags by `catalog.deployables`, so a deployer is recognised by its types and these.
KIND_FLAGS = ("is_hazard", "base_deal_no_damage", "base_skill_summons_ballista_totems", "base_skill_summons_melee_attacking_totems",
              "skill_used_by_totem", "skill_used_by_melee_totem", "base_skill_is_ballistified", "supported_by_spell_totem")
# Stats of a deployer's own stat set that the model reads for a number.
DEPLOYER_STATS = ("base_totem_duration", "base_number_of_totems_allowed")
MOD_STATS = tuple(sorted({*PLACEMENT_SPEED, *TOTEM_ATTACK_SPEED, *TOTEM_CAST_SPEED, *BALLISTA_ATTACK_SPEED, *TOTEM_DURATION,
                          *TRAP_DURATION, *TOTEM_LIMIT, *BALLISTA_LIMIT, *TRAP_LIMIT, *TRAP_COOLDOWN, *DAMAGE_INC}))
# What the oracle comparison (scripts/check_deployables_pob.py) covers: the deployers, the mod stats and the support stats it reads. The
# coverage map counts a stat or a skill as modeled only for these.
VERIFIED_DEPLOYERS = ("DarkEffigyPlayer", "ShockwaveTotemPlayer", "SiegeBallistaPlayer", "ArtilleryBallistaPlayer",
                      "ShrapnelTrapThrowPlayer", "FireTrapThrowPlayer", "ClusterTrapThrowPlayer", "FreezingTrapThrowPlayer",
                      "ElectrocutionTrapThrowPlayer")
VERIFIED_MOD_STATS = ("totem_damage_+%", "summon_totem_cast_speed_+%", "number_of_additional_totems_allowed", "totem_duration_+%")
VERIFIED_SUPPORT_STATS = ("summon_totem_cast_speed_+%",)
SUPPORT_STATS = tuple(sorted({*PLACEMENT_SPEED, *TOTEM_ATTACK_SPEED, *TOTEM_CAST_SPEED, *SPELL_TOTEM_MORE, *GRENADE_BALLISTA_MORE,
                              *TOTEM_DURATION, *TOTEM_LIMIT_SET, *EXTRA_TRAPS, *DAMAGE_MORE}))
STATS = tuple(sorted({*DEPLOYER_STATS, *KIND_FLAGS, *MOD_STATS, *SUPPORT_STATS}))


@dataclass(frozen=True)
class Scenario:
    """What the client does not state. totems: how many totems are placed (None: as many as the limit allows).
    wait_us: how long a thrown trap waits for an enemy after it is armed. triggers: how many times one trap goes off."""

    totems: int | None = None
    wait_us: int = 0
    triggers: int = 1


@dataclass(frozen=True)
class Plan:
    deployer: str
    kind: str
    level: int
    child: str | None
    place_us: int  # placement (totem) or throw (trap) time at the declared speed
    cooldown_us: int  # trap throw cooldown after recovery, 0 for a totem
    stored_uses: int
    limit: int  # totems placed at once, or traps alive at once
    duration_us: int  # totem duration, 0 when the deployed skill does not expire
    arming_us: int  # trap arming time, 0 for a totem
    throws: int  # traps thrown by one throw
    child_speed_pct: int  # speed of the skill the totem uses, a whole percent
    rows: tuple  # the damage rows for the deployed hit
    applied: tuple  # (source, stat id, value, role) the model read
    unapplied: tuple  # (source, stat id, why)


def _ceil_tick(us):
    return -(-us // _TICK_US) * _TICK_US


def _stats(stats, names):
    return [(src, st, v) for src, st, v in stats if st in names]


def _row(source, stat, kind, value, name="Damage"):
    return {"source": source, "stat": stat, "name": name, "kind": kind, "value": int(value), "damage_types": None,
            "tags_required": (), "keywords_required": (), "requires": ()}


def support_stats(snapshot, supports):
    """[(source, stat id, value)] of the deployable supports, the level's stats over the constants; a support that is not one is
    left out. supports: ((effect id, level), ...)."""
    out = []
    table = snapshot["supports"]
    for eid, level in supports:
        entry = table.get(eid)
        if entry is None:
            continue
        stats = dict(entry["constants"])
        stats.update(entry["levels"].get(str(level), {}).get("stats", {}))
        out += [(f"support:{eid}", st, v) for st, v in sorted(stats.items())]
    return out


def plan(snapshot, effect, level, timing_row, weapon_us, stats=(), supports=(), speed_pct=100, recovery_pct=100):
    """The plan of one deployer at a level. timing_row: the deployer's timing row at this level (`TimedReplay.timing_row`);
    weapon_us: the worn weapon's attack time (a trap throw is an attack); stats: [(source, stat id, value)] of the build's nodes and
    items; supports: ((effect id, level), ...). speed_pct: the declared placement or throw speed as a whole percent."""
    d = snapshot["deployers"].get(effect)
    if d is None:
        raise ValueError(f"{effect} is not a deployer in the snapshot")
    if type(level) is not int or str(level) not in d["levels"]:
        raise ValueError(f"{effect}: no level {level}")
    kind = d["kind"]
    sup = support_stats(snapshot, supports)
    allstats = list(stats) + sup
    applied, unapplied = [], []

    def take(names, role, sources=None):
        got = []
        for src, st, v in _stats(allstats, names):
            got.append(v)
            applied.append((src, st, v, role))
        return got

    # placement or throw time
    inc = sum(take(PLACEMENT_SPEED, "placement speed"))
    attack = "Attack" in d["types"]
    duration, cooldown, stored = resolve(timing_row, "attack" if attack else "cast", weapon_us if attack else 0,
                                         speed_pct + inc, recovery_pct)
    cooldown_inc = sum(take(TRAP_COOLDOWN, "trap cooldown recovery")) if kind == "trap" else 0
    if cooldown_inc and cooldown:
        _, cooldown, _ = resolve(timing_row, "attack" if attack else "cast", weapon_us if attack else 0, speed_pct + inc,
                                 recovery_pct + cooldown_inc)
    # limit
    game = snapshot["game"]
    if kind == "trap":
        limit = int(game["TrapBaseLimit"]) + sum(take(TRAP_LIMIT, "trap limit"))
        arming = int(game["TrapBaseArmingTimeMs"]) * 1000
        expiry = int(game["TrapBaseExpirationDurationMs"]) * 1000
        dur_inc = sum(take(TRAP_DURATION, "trap duration")) if expiry else 0
        if not expiry:
            unapplied += [(s, st, "the client gives traps no expiry") for s, st, _ in _stats(allstats, TRAP_DURATION)]
        dur = _ceil_tick(expiry * (100 + dur_inc) // 100) if expiry else 0
        throws = 1 + sum(take(EXTRA_THROW_COUNT, "additional traps per throw"))
    else:
        base = d["constants"].get("base_number_of_totems_allowed")
        if base is None:
            raise ValueError(f"{effect}: the client states no totem limit")
        limit = int(base) + sum(take(TOTEM_LIMIT, "totem limit"))
        if kind == "ballista":
            limit += sum(take(BALLISTA_LIMIT, "ballista limit"))
        if take(TOTEM_LIMIT_SET, "totem limit set to 1"):
            limit = 1
        arming = 0
        base_dur = d["constants"].get("base_totem_duration")
        if base_dur is None:
            raise ValueError(f"{effect}: the client states no totem duration")
        dur_inc = sum(take(TOTEM_DURATION, "totem duration"))
        dur = _ceil_tick(int(base_dur) * 1000 * (100 + dur_inc) // 100)
        throws = 1
    # the speed of the skill a totem uses
    child_speed = Fraction(100)
    if kind != "trap":
        child_inc = sum(take(TOTEM_ATTACK_SPEED + TOTEM_CAST_SPEED, "totem skill speed"))
        if kind == "ballista":
            child_inc += sum(take(BALLISTA_ATTACK_SPEED, "ballista attack speed"))
        child_speed = Fraction(100 + child_inc)
        for stat in SPELL_TOTEM_MORE + GRENADE_BALLISTA_MORE:
            for _, _, v in _stats(allstats, (stat,)):
                child_speed *= Fraction(100 + v, 100)
            take((stat,), "totem skill speed (more)")
    # damage rows
    rows = []
    for src, st, v in _stats(allstats, tuple(DAMAGE_INC) + tuple(DAMAGE_MORE)):
        kinds = DAMAGE_INC.get(st) or DAMAGE_MORE[st]
        if kind not in kinds:
            unapplied.append((src, st, f"applies to {'/'.join(kinds)} skills, not a {kind}"))
            continue
        rows.append(_row(src, st, "INC" if st in DAMAGE_INC else "MORE", v))
        applied.append((src, st, v, "damage"))
    child = next((c["effect"] for c in d["children"] if not c["support"] and "Hit" in c["types"]), None)
    return Plan(effect, kind, level, child, duration, cooldown, stored, limit, dur, arming, throws, int(child_speed),
                tuple(rows), tuple(applied), tuple(unapplied))


def deployed(plan_, scenario=Scenario()):
    """The deployed count the plan sustains and, for a trap, its trigger rate per second (Fractions).

    Totem: one placement takes `place_us` and a totem lives `duration_us`, so at most duration / place totems can be kept up; the
    limit and the scenario's `totems` cap that. Trap: a trap is alive from its throw until it goes off (arming plus the scenario's
    wait), so at most limit / lifetime traps go off per second; the throw rate (one throw per longer of the throw time and the
    cooldown, `throws` traps each) caps that."""
    if plan_.kind == "trap":
        life = Fraction(plan_.arming_us + scenario.wait_us, 10 ** 6)
        throw_rate = Fraction(10 ** 6, max(plan_.place_us, plan_.cooldown_us)) * plan_.throws
        cap = Fraction(plan_.limit) / life if life else throw_rate
        rate = min(throw_rate, cap)
        return {"traps": min(Fraction(plan_.limit), rate * life), "rate": rate * scenario.triggers, "throw_rate": throw_rate,
                "limited_by": "limit" if cap < throw_rate else "throw rate"}
    want = plan_.limit if scenario.totems is None else scenario.totems
    if type(want) is not int or want < 0 or want > plan_.limit:
        raise ValueError(f"totems: 0 to {plan_.limit}")
    keep = Fraction(plan_.duration_us, plan_.place_us)
    return {"totems": min(Fraction(want), keep), "limited_by": "duration" if keep < want else "limit"}
