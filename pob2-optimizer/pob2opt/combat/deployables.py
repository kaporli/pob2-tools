"""Deployed skills: totems, ballistae and traps (#333, opt-in).

A deployer is an active skill that places a totem (`SummonsTotem`) or throws a trap (`ThrowsTrap`). It deals no damage itself: the
skill its gem registers beside it (the child) does, at the deployer's level, through the existing hit and timed models. This module
plans what the client puts around that hit:

* placement or throw time: the deployer's own timing row (cast time for a totem, weapon attack time for a trap) at a declared speed;
* trap throw cooldown and stored uses: the per-level timing row, with the build's cooldown recovery;
* limits: a totem's `base_number_of_totems_allowed`, a trap's `TrapBaseLimit` (GameConstants), plus the limit stats of the build;
* totem duration (`base_totem_duration`), rounded up to a whole client tick, and totem life; trap arming time
  (`TrapBaseArmingTimeMs`), expiry (`TrapBaseExpirationDurationMs`, 0 is no expiry) and rearming;
* the damage, crit and speed rows of the build and of the deployable supports, read as client stat ids.

Everything numeric comes from the catalog (`catalog.deployables`). What the client does not state stays a declared scenario input
(`Scenario`): how many totems are placed, how long a trap waits for an enemy, how often a totem is hit. The rules read from the client
executable are listed with their addresses in docs/specs/deployables.md.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from ..catalog import deployables as catalog
from . import skill_timing_mods as tm, support_eligibility
from .timing import _TICK_US, resolve

RULE = "deployables/2"
READER = "combat/deployables.py (opt-in deployables model)"

# Client stat ids this model reads and the role of each. The roles are engine vocabulary; the ids and values are the client's.
# Placement speed of a totem (INC, additive with the declared speed percent). A trap throw is an attack and does not take it.
PLACEMENT_SPEED = ("summon_totem_cast_speed_+%",)
# Speed of the skill the totem uses, summed with the build's own increases: attacks, casts, ballista attacks (INC).
TOTEM_ATTACK_SPEED = ("totem_skill_attack_speed_+%",)
TOTEM_CAST_SPEED = ("totem_skill_cast_speed_+%",)
BALLISTA_ATTACK_SPEED = ("ballista_attack_speed_+%",)
# The same, once per totem kept up.
ATTACK_SPEED_PER_TOTEM = ("totems_attack_speed_+%_per_active_totem",)
CAST_SPEED_PER_TOTEM = ("totems_spells_cast_speed_+%_per_active_totem",)
# Multipliers of that speed: the Tactician notable and the supports of the two meta totems.
TOTEM_SPEED_MORE = ("ascendency_tactician_totem_skill_speed_+%_final",)
SPELL_TOTEM_MORE = ("support_spell_totem_cast_speed_+%_final",)
GRENADE_BALLISTA_MORE = ("support_grenade_ballista_attack_speed_+%_final",)
# Escalating Totems: skill speed per second a totem has existed, up to a cap.
AGE_SPEED = "totem_skill_skill_speed_+%_per_second_of_totem_current_lifetime_up_to_cap"
AGE_SPEED_CAP = "totem_skill_skill_speed_+%_from_totem_current_lifetime_cap"
TOTEM_DURATION = ("totem_duration_+%",)
TRAP_DURATION = ("trap_duration_+%",)
# Limits: added to the deployer's own (totems) or to `TrapBaseLimit` (traps). `number_of_totems_allowed_is_1` sets a totem limit.
TOTEM_LIMIT = ("number_of_additional_totems_allowed",)
BALLISTA_LIMIT = ("additional_ballista_totems_allowed",)
TRAP_LIMIT = ("base_number_of_traps_allowed", "number_of_additional_traps_allowed")
TOTEM_LIMIT_SET = ("number_of_totems_allowed_is_1",)
TRAP_COOLDOWN = ("placing_traps_cooldown_recovery_+%",)
TRAP_USES = ("trap_skill_added_cooldown_count",)
EXTRA_TRAPS = ("base_number_of_additional_traps_to_attempt_to_throw",)
# Gem levels added to the deployer and the skill it deploys.
TOTEM_LEVEL = ("totem_skill_gem_level_+",)
TRAP_LEVEL = ("trap_skill_gem_level_+", "hazard_skill_gem_level_+")
# Damage: INC rows of the build, MORE rows of the supports. Each applies to the deployed skill's hit.
DAMAGE_INC = {"totem_damage_+%": ("totem", "ballista"), "ballista_damage_+%": ("ballista",), "trap_damage_+%": ("trap",),
              "hazard_damage_+%": ("trap",)}
DAMAGE_MORE = {"support_trap_damage_+%_final": ("trap",), "support_clustertrap_damage_+%_final": ("trap",),
               "support_grenade_ballista_damage_+%_final": ("ballista",)}
# Greatwood: more damage per allied totem near the supported one, up to a number of totems.
NEAR_DAMAGE = "damage_+%_final_per_totem_in_radius_from_support_greatwood"
NEAR_CAP = "support_greatwood_maximum_number_of_active_totems_in_radius_for_effects"
# Crit: (row name, kind) as the client words the stat.
CRIT = {"trap_critical_strike_chance_+%": ("CritChance", "INC", ("trap",)),
        "hazard_critical_strike_chance_+%": ("CritChance", "INC", ("trap",)),
        "trap_critical_strike_multiplier_+": ("CritMultiplier", "BASE", ("trap",)),
        "hazard_critical_strike_multiplier_+": ("CritMultiplier", "INC", ("trap",)),
        "ballista_critical_damage_+%": ("CritMultiplier", "INC", ("ballista",))}
# Trap rearming and arming: the chance a trap rearms after it goes off (percent, "surpassing": over 100 counts for the next one), the
# time it takes (ms; the trap tool's implicit), a trap the player sets off by hand, the seconds after creation in which a hazard
# cannot trigger (Controlled Hazard) and the modifiers of the arming time.
REARM_CHANCE = ("trap_rearm_surpassing_%_chance", "hazard_rearm_surpassing_%_chance")
REARM_TIME = ("trap_implicit_trap_rearm_time_override_ms",)
MANUAL_TRIGGER = ("traps_can_be_manually_triggered",)
NO_TRIGGER_SECONDS = ("hazards_cant_trigger_x_seconds_after_creation",)
ARMING_TIME = ("trap_arming_duration_+%", "skill_detonation_time_+%")
TRAP_IMPLICIT = (REARM_CHANCE[0], *REARM_TIME, TRAP_LIMIT[0])  # worn trap tool implicits read here; the hit model skips them
# Life of a totem and what it takes from a hit: only read into the score when the scenario says how often a totem is hit.
TOTEM_LIFE = ("totem_life_+%",)
TOTEM_LIFE_MORE = ("support_totem_life_+%_final", "support_greatwood_maximum_life_+%_final")
TOTEM_RESIST = ("totem_elemental_resistance_%",)
TOTEM_CHAOS_RESIST = ("totem_chaos_resistance_%",)
TOTEM_RESIST_MAX = ("totem_maximum_all_elemental_resistances_%",)
TOTEM_PHYS_REDUCTION = ("totem_additional_physical_damage_reduction_%",)
TOTEM_REGEN = ("totems_regenerate_%_life_per_minute",)
# The condition that holds for the build while a totem is kept up, in the client's words.
TOTEM_CONDITION = "while you have a Totem"
# Stat ids on the deployer and its supports that carry no number the model uses: they name the kind or the owner of a skill, or the
# skill deals no damage itself. Read as flags by `catalog.deployables`, so a deployer is recognised by its types and these.
KIND_FLAGS = ("is_hazard", "base_deal_no_damage", "base_skill_summons_ballista_totems", "base_skill_summons_melee_attacking_totems",
              "skill_used_by_totem", "skill_used_by_melee_totem", "base_skill_is_ballistified", "supported_by_spell_totem")
# Stats of a deployer's own stat set that the model reads for a number.
DEPLOYER_STATS = ("base_totem_duration", "base_number_of_totems_allowed", *TOTEM_RESIST, *TOTEM_CHAOS_RESIST)

# What the coverage map may claim. The deployers are the ones `score_deployed` scores (docs/evidence/DEPLOYABLES/README.md).
SCORED_DEPLOYERS = ("DarkEffigyPlayer", "FlameEffigyPlayer", "ShockwaveTotemPlayer", "SiegeBallistaPlayer", "ArtilleryBallistaPlayer",
                      "ShrapnelTrapThrowPlayer", "FireTrapThrowPlayer", "ClusterTrapThrowPlayer", "FreezingTrapThrowPlayer",
                      "ElectrocutionTrapThrowPlayer", "ConcussiveTrapThrowPlayer", "NullTrapThrowPlayer")
# Every mod and support stat below reaches the score only for a skill of the kind it names, so none counts as modeled: each is partial
# with its reason. `SCALING` are the ones that change the dps under the default scenario, `LIMITED` the ones that need more than that
# (scripts/check_deployables_claims.py scores each one with and without it).
_KIND = "read only for a skill of the kind the stat names (totem, ballista, trap)"
SCALING_MOD_STATS = (*TOTEM_ATTACK_SPEED, *TOTEM_CAST_SPEED, *BALLISTA_ATTACK_SPEED, *ATTACK_SPEED_PER_TOTEM, *CAST_SPEED_PER_TOTEM,
                     *TOTEM_SPEED_MORE, *TOTEM_LIMIT, *BALLISTA_LIMIT, *TRAP_COOLDOWN, *TOTEM_LEVEL, TRAP_LEVEL[0], REARM_CHANCE[0],
                     "totem_damage_+%", "ballista_damage_+%", "trap_damage_+%", "trap_critical_strike_chance_+%",
                     "trap_critical_strike_multiplier_+", "ballista_critical_damage_+%")
SCALING_SUPPORT_STATS = (*TOTEM_ATTACK_SPEED, *TOTEM_CAST_SPEED, AGE_SPEED, AGE_SPEED_CAP, *TOTEM_DURATION,
                         "support_trap_damage_+%_final", "support_clustertrap_damage_+%_final")
MODELED_DEPLOYER_STATS = ("base_number_of_totems_allowed",)
_HAZARD = "read for traps only: no scoring path has the other hazards"
_LIMITED = "changes the score only when the placements, not the limit, bind"
_LIFE = "changes the score only with a declared rate of hits on a totem"
_WAIT = "changes the score only when the declared wait makes the trap limit bind"
LIMITED_MOD_STATS = {
    **{s: _HAZARD for s in ("hazard_damage_+%", "hazard_critical_strike_chance_+%", "hazard_critical_strike_multiplier_+",
                            REARM_CHANCE[1], TRAP_LEVEL[1])},
    **{s: _LIMITED for s in PLACEMENT_SPEED + TOTEM_DURATION},
    **{s: _LIFE for s in TOTEM_LIFE + TOTEM_RESIST + TOTEM_RESIST_MAX + TOTEM_PHYS_REDUCTION + TOTEM_REGEN},
    **{s: _WAIT for s in (TRAP_LIMIT[0], *REARM_TIME)},
    **{s: "reported: stored uses do not change the steady rate" for s in TRAP_USES},
    "attack_speed_+%_while_totem_active": "read for the skill of a totem only, not for the character's own attacks",
}
LIMITED_SUPPORT_STATS = {
    TOTEM_LIMIT_SET[0]: "changes the score only when the build raises the totem limit",
    REARM_CHANCE[1]: _HAZARD, NO_TRIGGER_SECONDS[0]: _WAIT, "skill_detonation_time_+%": _WAIT,
    **{s: _LIMITED for s in PLACEMENT_SPEED}, **{s: _LIFE for s in TOTEM_LIFE_MORE},
    **{s: "changes the score only with a declared number of totems near the supported one" for s in (NEAR_DAMAGE, NEAR_CAP)},
    EXTRA_TRAPS[0]: "every trap thrown spends a cooldown use: changes the score only when the throw time binds",
}
PARTIAL_MOD_STATS = {**{s: _KIND for s in SCALING_MOD_STATS}, **LIMITED_MOD_STATS}
PARTIAL_SUPPORT_STATS = {**{s: _KIND for s in SCALING_SUPPORT_STATS}, **LIMITED_SUPPORT_STATS}
PARTIAL_DEPLOYER_STATS = {"base_totem_duration": _LIMITED, **{s: _LIFE for s in TOTEM_RESIST + TOTEM_CHAOS_RESIST}}


def claims(info):
    """What the coverage map may count: {"deployers", "children"} (sets of effect ids), "stats" {stat: (status, reader, reason)} of a
    deployer's own stats, "mod_stats" and "support_stats" {stat: (reader, reason)}, all partial. `info` is {"deployers": [...], "scored":
    {deployer: the child the score reads}}; only the scored child of these deployers counts. None gives no claims."""
    if not info:
        return {"deployers": set(), "children": set(), "stats": {}, "mod_stats": {}, "support_stats": {}}
    deployers = set(SCORED_DEPLOYERS) & set(info["deployers"])
    return {"deployers": deployers, "children": {info["scored"][d] for d in deployers if info["scored"].get(d)},
            "stats": {**{s: ("modeled", READER, "") for s in MODELED_DEPLOYER_STATS},
                      **{s: ("partial", READER, why) for s, why in PARTIAL_DEPLOYER_STATS.items()}},
            "mod_stats": {s: (READER, why) for s, why in PARTIAL_MOD_STATS.items()},
            "support_stats": {s: (READER, why) for s, why in PARTIAL_SUPPORT_STATS.items()}}


@dataclass(frozen=True)
class Scenario:
    """What the client does not state. totems: how many totems are placed (None: as many as the limit allows).
    wait_us: how long a thrown trap waits for an enemy to arrive after it is armed (and again after each rearm).
    hits_per_second: how often the enemy's hit lands on one totem (0: totems are not hit and last their duration).
    totems_near: allied totems near a totem supported by Greatwood."""

    totems: int | None = None
    wait_us: int = 0
    hits_per_second: float = 0
    totems_near: int = 0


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
    arming_us: int  # trap arming time (at least the seconds a hazard cannot trigger after creation), 0 for a totem
    rearm_pct: int  # chance a trap rearms after it goes off, percent; over 100 carries over
    rearm_us: int  # time a trap takes to rearm
    manual: bool  # the player sets the trap off: no wait for an enemy
    throws: int  # traps thrown by one throw
    life: int | None  # life of one totem
    guard: dict | None  # what one totem takes from a hit: resistances, maximum, physical reduction, regeneration percent per minute
    per_totem: tuple  # (source, stat id, value): speed increases that count once per totem kept up
    age_speed: tuple | None  # (percent per second, cap): speed a totem gains with age
    near: tuple | None  # (source, percent, cap): more damage per allied totem near the supported one
    rows: tuple  # the damage, crit and speed rows for the deployed hit
    applied: tuple  # (source, stat id, value, role) the model read
    unapplied: tuple  # (source, stat id, why)


def _ceil_tick(us):
    return -(-us // _TICK_US) * _TICK_US


def _half_away(x):
    """Round a Fraction half away from zero (the client's conversion of a duration or a life total)."""
    q = int(abs(x) + Fraction(1, 2))
    return q if x >= 0 else -q


def _stats(stats, names):
    return [(src, st, v) for src, st, v in stats if st in names]


def _row(source, stat, kind, value, name="Damage"):
    return {"source": source, "stat": stat, "name": name, "kind": kind, "value": int(value), "damage_types": None,
            "tags_required": (), "keywords_required": (), "requires": ()}


def support_stats(snapshot, supports):
    """[(source, stat id, value)] of the deployable supports, the level's stats over the constants (a stat without a number is 1); a
    support that is not one is left out. supports: ((effect id, level), ...)."""
    out = []
    table = snapshot["supports"]
    for eid, level in supports:
        entry = table.get(eid)
        if entry is None:
            continue
        stats = {**{s: 1 for s in entry["implicit"]}, **entry["constants"]}
        stats.update(entry["levels"].get(str(level), {}).get("stats", {}))
        out += [(f"support:{eid}", st, v) for st, v in sorted(stats.items())]
    return out


def refused_supports(snapshot, effect, supports):
    """[reason] for the deployable supports whose client type lists admit neither the deployer nor the skill it deploys."""
    d = snapshot["deployers"][effect]
    kinds = [set(d["types"])] + [set(c["types"]) for c in d["children"] if not c["support"]]
    out = []
    for eid, _ in supports:
        entry = snapshot["supports"][eid]
        fits = any((not entry["allowed"] or support_eligibility.matches(entry["allowed"], k))
                   and not (entry["excluded"] and support_eligibility.matches(entry["excluded"], k)) for k in kinds)
        if not fits:
            out.append(f"{eid} does not support {effect}: the client's skill types do not admit it")
    return out


def level_bonus(snapshot, effect, stats):
    """(gem levels the build adds to a deployer, the stats that add them)."""
    names = TRAP_LEVEL if snapshot["deployers"][effect]["kind"] == "trap" else TOTEM_LEVEL
    got = _stats(stats, names)
    return sum(v for _, _, v in got), tuple((src, st, v, "gem level") for src, st, v in got)


def totem_life(snapshot, d, level, increased=0, more=()):
    """Life of one totem: the ally life of the totem level of this gem level, times the life percent of the totem's monster (cut to a
    whole number), times the increases, times the supports' multipliers, rounded half away from zero."""
    totem = d.get("totem")
    if totem is None:
        return None
    base = snapshot["ally_life"][str(snapshot["totem_level"][str(level)])] * totem["life_pct"] // 100
    x = Fraction(base) * (100 + increased) / 100
    for v in more:
        x *= Fraction(100 + v, 100)
    return max(0, _half_away(x))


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
    child = catalog.scored_child(d)
    child_attack = any(c["effect"] == child and "Attack" in c["types"] for c in d["children"] if not c["support"])
    sup = support_stats(snapshot, supports)
    allstats = list(stats) + sup
    applied, unapplied, rows = [], [], []

    def take(names, role):
        got = []
        for src, st, v in _stats(allstats, names):
            got.append(v)
            applied.append((src, st, v, role))
        return got

    def skip(names, why):
        unapplied.extend((src, st, why) for src, st, _ in _stats(allstats, names))

    attack = "Attack" in d["types"]
    game = snapshot["game"]
    life = guard = age = near = None
    per_totem = ()
    if kind == "trap":
        mods = tm.read(allstats, frozenset(d["types"]), attack)
        recovery = recovery_pct + mods["recovery_increase"] + sum(take(TRAP_COOLDOWN, "trap cooldown recovery"))
        if recovery <= 0:
            raise ValueError("trap cooldown recovery must leave a positive percent")
        applied += [(src, st, v, "cooldown") for src, st, v in mods["consumed"] if tm.VOCAB[st] in tm.SCORED_KINDS]
        added = mods["uses_added"] + sum(take(TRAP_USES, "stored uses"))
        duration, cooldown, stored = resolve(timing_row, "attack" if attack else "cast", weapon_us if attack else 0, speed_pct,
                                             recovery)
        stored = stored + added if cooldown else stored
        skip(PLACEMENT_SPEED + TOTEM_DURATION, "applies to totems, not a trap")
        limit = int(game["TrapBaseLimit"]) + sum(take(TRAP_LIMIT, "trap limit"))
        slower = sum(take(ARMING_TIME, "arming time"))
        arming = _half_away(Fraction(int(game["TrapBaseArmingTimeMs"]) * max(100 + slower, 0), 100)) * 1000
        rearm_us = (sum(take(REARM_TIME, "rearm time")) * 1000) or arming
        expiry = int(game["TrapBaseExpirationDurationMs"]) * 1000
        dur_inc = sum(take(TRAP_DURATION, "trap duration")) if expiry else 0
        if not expiry:
            skip(TRAP_DURATION, "the client gives traps no expiry")
        dur = _ceil_tick(expiry * (100 + dur_inc) // 100) if expiry else 0
        throws = 1 + sum(take(EXTRA_TRAPS, "additional traps per throw"))
        hold = sum(take(NO_TRIGGER_SECONDS, "seconds a hazard cannot trigger after creation")) * 10 ** 6
        arming = max(arming, hold)
        rearm_pct = max(0, sum(take(REARM_CHANCE, "rearm chance")))
        manual = bool(take(MANUAL_TRIGGER, "manual trigger"))
    else:
        inc = sum(take(PLACEMENT_SPEED, "placement speed"))
        duration, cooldown, stored = resolve(timing_row, "attack" if attack else "cast", weapon_us if attack else 0,
                                             speed_pct + inc, recovery_pct)
        base = d["constants"].get("base_number_of_totems_allowed")
        if base is None:
            raise ValueError(f"{effect}: the client states no totem limit")
        limit = int(base) + sum(take(TOTEM_LIMIT, "totem limit"))
        if kind == "ballista":
            limit += sum(take(BALLISTA_LIMIT, "ballista limit"))
        else:
            skip(BALLISTA_LIMIT, "applies to ballista skills, not a totem")
        if take(TOTEM_LIMIT_SET, "totem limit set to 1"):
            limit = 1
        arming, rearm_pct, rearm_us, manual, throws = 0, 0, 0, False, 1
        base_dur = d["constants"].get("base_totem_duration")
        if base_dur is None:
            raise ValueError(f"{effect}: the client states no totem duration")
        dur_inc = sum(take(TOTEM_DURATION, "totem duration"))
        dur = _ceil_tick(_half_away(Fraction(int(base_dur) * (100 + dur_inc), 100)) * 1000)
        life = totem_life(snapshot, d, level, sum(take(TOTEM_LIFE, "totem life")), take(TOTEM_LIFE_MORE, "totem life (more)"))
        own = d["levels"][str(level)]["stats"]  # the resistances the skill gives its totem at this level
        guard = {"elemental": own.get(TOTEM_RESIST[0], 0) + sum(take(TOTEM_RESIST, "totem resistance")),
                 "chaos": own.get(TOTEM_CHAOS_RESIST[0], 0) + sum(take(TOTEM_CHAOS_RESIST, "totem resistance")),
                 "maximum": sum(take(TOTEM_RESIST_MAX, "totem maximum resistance")),
                 "physical": sum(take(TOTEM_PHYS_REDUCTION, "totem physical reduction")),
                 "regen": sum(take(TOTEM_REGEN, "totem regeneration"))}
        # the speed of the skill a totem uses: increases join the build's own, multipliers follow
        mine, other = (TOTEM_ATTACK_SPEED, TOTEM_CAST_SPEED) if child_attack else (TOTEM_CAST_SPEED, TOTEM_ATTACK_SPEED)
        skip(other, f"the totem's skill is {'an attack' if child_attack else 'a spell'}")
        if kind == "ballista" and child_attack:
            mine += BALLISTA_ATTACK_SPEED
        else:
            skip(BALLISTA_ATTACK_SPEED, "applies to ballista attacks")
        for src, st, v in _stats(allstats, mine):
            rows.append(_row(src, st, "INC", v, "Speed"))
        take(mine, "totem skill speed")
        for src, st, v in _stats(allstats, TOTEM_SPEED_MORE + SPELL_TOTEM_MORE + GRENADE_BALLISTA_MORE):
            rows.append(_row("deployed:" + src, st, "MORE", v, "Speed"))
        take(TOTEM_SPEED_MORE + SPELL_TOTEM_MORE + GRENADE_BALLISTA_MORE, "totem skill speed (more)")
        mine, other = ((ATTACK_SPEED_PER_TOTEM, CAST_SPEED_PER_TOTEM) if child_attack
                       else (CAST_SPEED_PER_TOTEM, ATTACK_SPEED_PER_TOTEM))
        skip(other, f"the totem's skill is {'an attack' if child_attack else 'a spell'}")
        per_totem = tuple(_stats(allstats, mine))
        take(mine, "totem skill speed per totem")
        grow, cap = take((AGE_SPEED,), "totem skill speed per second"), take((AGE_SPEED_CAP,), "cap of that speed")
        if grow and cap and grow[0] > 0:
            age = (grow[0], cap[0])
        pct, most = take((NEAR_DAMAGE,), "damage per totem near"), take((NEAR_CAP,), "cap of those totems")
        if pct and most:
            near = (next(src for src, st, _ in sup if st == NEAR_DAMAGE), pct[0], most[0])
    # damage and crit rows
    for src, st, v in _stats(allstats, tuple(DAMAGE_INC) + tuple(DAMAGE_MORE) + tuple(CRIT)):
        name, rkind, kinds = CRIT.get(st) or ("Damage", "INC" if st in DAMAGE_INC else "MORE", DAMAGE_INC.get(st) or DAMAGE_MORE[st])
        if kind not in kinds:
            unapplied.append((src, st, f"applies to {'/'.join(kinds)} skills, not a {kind}"))
            continue
        rows.append(_row(src, st, rkind, v, name))
        applied.append((src, st, v, "crit" if st in CRIT else "damage"))
    seen = {(src, st) for src, st, *_ in applied + unapplied}
    unapplied += [(src, st, "support stat the deployables model does not read") for src, st, _ in sup
                  if (src, st) not in seen and st not in KIND_FLAGS]
    return Plan(effect, kind, level, child, duration, cooldown, stored, limit, dur, arming, rearm_pct, rearm_us, manual,
                throws, life, guard, per_totem, age, near, tuple(rows), tuple(applied), tuple(unapplied))


def lifetime_us(plan_, scenario=Scenario(), hit=(), maximum=75):
    """How long one totem stands: its duration, or less when it dies first. hit: ((damage type, amount), ...), the expected damage of one
    enemy hit. Each type is lowered by the totem's resistance (at most `maximum` plus the build's points) or physical reduction, and the
    totem loses that `hits_per_second` times a second less its regeneration."""
    if not scenario.hits_per_second or plan_.life is None:
        return Fraction(plan_.duration_us)
    g = plan_.guard
    taken = Fraction(0)
    for kind, amount in hit:
        cut = {"physical": min(g["physical"], 100), "chaos": min(g["chaos"], maximum)}.get(kind, min(g["elemental"], maximum + g["maximum"]))
        taken += Fraction(amount).limit_denominator(10 ** 6) * (100 - cut) / 100
    loss = taken * Fraction(scenario.hits_per_second).limit_denominator(10 ** 6) - Fraction(plan_.life * g["regen"], 6000)
    if loss <= 0:
        return Fraction(plan_.duration_us)
    return min(Fraction(plan_.duration_us), plan_.life * 10 ** 6 / loss)


def deployed(plan_, scenario=Scenario(), hit=(), maximum=75):
    """The deployed count the plan sustains and, for a trap, its trigger rate per second (Fractions).

    Totem: one placement takes `place_us` and a totem stands `lifetime_us`, so at most lifetime / place totems can be kept up; the
    limit and the scenario's `totems` cap that.

    Trap: a trap goes off once, and once more each time it rearms. The client rolls the rearm chance after each trigger and takes 100
    points off it when the trap rearms, so a chance R (which may pass 100) gives 1 + R / 100 triggers per trap on average. A trap is
    alive from its throw until its last trigger: arming plus the wait for an enemy, then (rearm time plus the wait) per further
    trigger. `manual` traps need no wait. Every trap thrown spends one cooldown use, so traps are thrown at most once per cooldown
    and `throws` per throw time. At most limit traps are alive, so at most limit x triggers / lifetime triggers go off per second."""
    if plan_.kind != "trap":
        want = plan_.limit if scenario.totems is None else scenario.totems
        if type(want) is not int or want < 0 or want > plan_.limit:
            raise ValueError(f"totems: 0 to {plan_.limit}")
        life = lifetime_us(plan_, scenario, hit, maximum)
        keep = life / plan_.place_us
        return {"totems": min(Fraction(want), keep), "lifetime_us": life, "limited_by": "duration" if keep < want else "limit"}
    wait = 0 if plan_.manual else scenario.wait_us
    throw_rate = min(Fraction(10 ** 6 * plan_.throws, plan_.place_us),
                     Fraction(10 ** 6, plan_.cooldown_us) if plan_.cooldown_us else Fraction(10 ** 6 * plan_.throws, plan_.place_us))
    limit = Fraction(plan_.limit)
    triggers = 1 + Fraction(plan_.rearm_pct, 100)
    life = Fraction(plan_.arming_us + wait) + (triggers - 1) * (plan_.rearm_us + wait)
    want = throw_rate * triggers
    cap = limit * triggers * 10 ** 6 / life if life else want
    rate = min(want, cap)
    return {"traps": min(limit, rate / triggers * life / 10 ** 6), "rate": rate, "throw_rate": throw_rate,
            "triggers_per_trap": triggers, "limited_by": "limit" if cap < want else "throw rate"}


def standing_rows(plan_, out, scenario=Scenario()):
    """The rows that depend on what is deployed (`out` of `deployed`): the speed per totem kept up (whole totems), the average of the
    speed a totem gains with age over its lifetime (cut to a whole percent), and Greatwood's damage per totem near."""
    if plan_.kind == "trap":
        return ()
    rows = [_row(src, st, "INC", v * int(out["totems"]), "Speed") for src, st, v in plan_.per_totem]
    if plan_.age_speed:
        grow, cap = plan_.age_speed
        seconds = out["lifetime_us"] / 10 ** 6
        # the client cuts percent x age to a whole number: point v is there from the age v / grow on
        mean = sum(1 - Fraction(v, grow) / seconds for v in range(1, min(cap, int(grow * seconds)) + 1))
        rows.append(_row("deployed:age", AGE_SPEED, "INC", int(mean), "Speed"))
    if plan_.near and scenario.totems_near:
        src, pct, most = plan_.near
        rows.append(_row(src, NEAR_DAMAGE, "MORE", pct * min(scenario.totems_near, most)))
    return tuple(r for r in rows if r["value"])
