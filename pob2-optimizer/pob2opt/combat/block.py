"""Block, deflection, evasion caps, Runic Ward and Parry against one repeating enemy hit (#372, opt-in). Rule `block/1`.

Client data only. The formulas are the client's own (executable, Steam build 27491293; functions and constants in
docs/evidence/BLOCK-372/README.md, checked by scripts/check_block_rules.py):

* block: the base chances add up, are scaled once by the increases, rounded half away from zero and capped by the maximum; a projectile
  meets the same base plus the projectile chance, with the projectile increases added. Lucky and unlucky chances roll twice.
* deflection: the rating is a share of evasion and armour plus flat amounts, scaled once; a deflected hit loses 40 percent plus the stats.
* evasion: the cap (95, or 50 with the stat), never while evading is off, and rolled twice with Glancing Blows.
* Parry: 50 percent more Attack damage taken for 2 seconds, each scaled by its own stats; the parried enemy cannot evade Attacks. Every
  active block builds the player's Heavy Stun bar.
* Runic Ward takes the damage that would bring Life under 1.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from . import client_rules, curses, effect_duration, stun, ward
from .incoming import DEFLECTED, HIT_SOURCES, deflect_chance
from .spirit import _factor, f32, round_f32

RULE = "block/1"
READER = "combat/block.py (opt-in ClientScorer.score_block)"
RECENTLY_S = 4            # KeywordPopups Recently
MANA_CHUNK, ES_CHUNK, WARD_CHUNK, ARMOUR_CHUNK = 10, 50, 10, 100
CONDITIONS = frozenset({"surrounded", "sprinting", "moving", "companion_in_presence", "not_cursed", "low_life", "stealth_broken_recently",
                        "magic_barrier", "life_flask_past_8_s"})
CHARGES = ("endurance", "frenzy", "power")

# {stat id: (part, role, needs)}. part: the result the stat feeds. needs: "" or what must hold: worn state (shield, dual, staff, claws,
# focus, off_hand: the stat sits on the off hand item), a declared condition, or a counted charge.
VOCAB = {
    "additional_block_%": ("block", "base", ""),
    "shield_block_%": ("block", "base", "shield"),
    "block_chance_%_while_holding_shield": ("block", "base", "shield"),
    "block_while_dual_wielding_%": ("block", "base", "dual"),
    "block_while_dual_wielding_claws_%": ("block", "base", "claws"),
    "additional_staff_block_%": ("block", "base", "staff"),
    "additional_block_chance_%_while_holding_focus": ("block", "base", "focus"),
    "additional_block_chance_%_when_in_off_hand": ("block", "base", "off_hand"),
    "additional_block_%_while_not_cursed": ("block", "base", "not_cursed"),
    "additional_block_%_per_10%_current_mana": ("block", "base", "mana_chunks"),
    "additional_attack_block_%_per_endurance_charge": ("block", "base", "endurance"),
    "additional_attack_block_%_per_frenzy_charge": ("block", "base", "frenzy"),
    "additional_attack_block_%_per_power_charge": ("block", "base", "power"),
    "local_additional_block_chance_%": ("block", "local_add", "off_hand"),
    "local_block_chance_+%": ("block", "local_inc", "off_hand"),
    "local_no_block_chance": ("block", "local_none", "off_hand"),
    "block_chance_from_equipped_shield_is_%": ("block", "shield_is", "shield"),
    "block_chance_+%": ("block", "inc", ""),
    "block_chance_+%_while_surrounded": ("block", "inc", "surrounded"),
    "block_chance_+%_while_sprinting": ("block", "inc", "sprinting"),
    "block_chance_+%_while_companion_in_presence": ("strike", "strike_inc", "companion_in_presence"),
    "block_chance_+X%_per_100_base_armour_on_armours": ("block", "inc", "armour_chunks"),
    "block_chance_+%_if_blocked_with_active_block_recently": ("block", "inc", "active_recently"),
    "additional_block_chance_against_projectiles_%": ("projectile", "projectile_base", ""),
    "block_chance_+%_against_projectiles": ("projectile", "projectile_inc", ""),
    "additional_maximum_block_%": ("block", "max", ""),
    "additional_maximum_block_%_if_blocked_with_active_block_recently": ("block", "max", "active_recently"),
    "maximum_block_chance_override": ("block", "max_override", ""),
    "override_maximum_block_%_from_bulwark_link": ("block", "max_link", ""),
    "override_block_%_from_bulwark_link": ("block", "chance_link", ""),
    "unique_merit_of_service_block_%_override": ("block", "chance_merit", ""),
    "block_chance_+%_final": ("block", "final", ""),
    "maximum_block_modifiers_apply_to_maximum_resistances_instead": ("block", "max_to_resistance", ""),
    "max_chance_to_block_attacks_if_not_blocked_recently": ("block", "max_if_not_recently", ""),
    "base_block_chance_luck": ("block", "luck", ""),
    "cannot_block": ("block", "cannot", ""),
    "cannot_block_while_no_energy_shield": ("block", "cannot", "no_energy_shield"),
    "base_block_%_damage_taken": ("block", "taken", ""),
    "block_%_damage_taken_from_elemental": ("block", "taken_elemental", ""),
    "life_gained_on_block": ("gain", "life", ""),
    "recover_X_life_on_block": ("gain", "life", ""),
    "recover_%_of_maximum_life_on_block": ("gain", "life_pct", ""),
    "energy_shield_gained_on_block": ("gain", "es", ""),
    "energy_shield_%_of_armour_rating_gained_on_block": ("gain", "es_armour_pct", ""),
    "mana_gained_on_block": ("gain_mana", "mana", ""),
    "mana_%_gained_on_block": ("gain_mana", "mana_pct", ""),
    "base_deflection_rating_%_of_evasion_rating": ("deflect", "of_evasion", ""),
    "base_deflection_rating_%_of_armour": ("deflect", "of_armour", ""),
    "additional_deflection_rating": ("deflect", "flat", ""),
    "+_deflection_rating_per_10_maximum_ward": ("deflect", "flat", "ward_chunks"),
    "+_deflection_rating_per_50_missing_maximum_energy_shield": ("deflect", "flat", "missing_es_chunks"),
    "deflection_rating_+%": ("deflect", "rating_inc", ""),
    "deflection_rating_+%_while_surrounded": ("deflect", "rating_inc", "surrounded"),
    "deflection_rating_+%_while_moving": ("deflect", "rating_inc", "moving"),
    "deflection_rating_+%_if_used_life_flask_in_past_8_seconds": ("deflect", "rating_inc", "life_flask_past_8_s"),
    "base_damage_%_deflected": ("deflect", "prevent", ""),
    "base_damage_%_deflected_if_you_have_magic_barrier": ("deflect", "prevent", "magic_barrier"),
    "base_damage_%_deflected_if_you_have_not_deflected_recently": ("deflect", "prevent_not_recently", ""),
    "base_damage_%_deflected_vs_crit": ("deflect", "prevent_crit", ""),
    "base_deflect_chance_luck": ("deflect", "deflect_luck", ""),
    "deflect_chance_is_lucky_while_on_low_life": ("deflect", "deflect_lucky", "low_life"),
    "deflect_chance_is_lucky_if_stealth_has_broken_recently": ("deflect", "deflect_lucky", "stealth_broken_recently"),
    "always_deflect_if_you_have_endurance_charges": ("deflect", "always_deflect", "endurance"),
    "keystone_glancing_blows": ("evade", "glancing", ""),
    "maximum_chance_to_evade_is_50%": ("evade", "cap_50", ""),
    "base_cannot_evade": ("evade", "cannot_evade", ""),
    "parried_magnitude_+%": ("parry", "magnitude", ""),
    "parry_skill_effect_duration_+%": ("parry", "duration_inc", ""),
    "skill_effect_duration_+%": ("parry", "duration_shared", ""),  # summed by `effect_duration`
    "parry_duration_ms_+": ("parry", "duration_ms", ""),
    "additional_parry_duration_seconds": ("parry", "duration_s", ""),
    "parry_applies_spell_damage_debuff_instead": ("parry", "spell_debuff", ""),
    "parry_stun_threshold_+%_during_parry": ("parry_stun", "parry_threshold", ""),
    "parry_heavy_stun_poise_decay_rate_+%_if_youve_successfully_parried_recently": ("parry_stun", "decay_inc", "active_recently"),
}
STATS = tuple(sorted(VOCAB))
FLAGS = frozenset({"local_none", "max_to_resistance", "max_if_not_recently", "cannot", "deflect_lucky", "always_deflect", "glancing", "cap_50",
                   "cannot_evade", "spell_debuff"})
WARD_STATS = ("local_ward", "local_ward_+%", "base_maximum_ward", "base_maximum_life_%_to_gain_as_maximum_ward", "maximum_ward_+%",
              "ward_regeneration_rate_+%", "base_ward_regeneration_per_minute", "ward_rune_maximum_ward_+%_final",
              "ward_regeneration_rate_is_doubled", "ward_+_per_armour_and_evasion_rating_on_body_armour",
              "ward_+_per_maximum_energy_shield_on_body_armour", "local_hand_wraps_ward_per_2_levels", "base_ward_cost_efficiency_+%",
              "ward_regeneration_rate_+%_if_have_crit_recently", "ward_regeneration_rate_+%_while_sprinting", "recover_X_ward_on_block")
WARD_OFF = "damage_cannot_be_taken_from_ward"
WEAPON_ADDED = ("main_hand_attacks_with_this_weapon_minimum_added_physical_damage_per_1%_block_chance",
                "main_hand_attacks_with_this_weapon_maximum_added_physical_damage_per_1%_block_chance")
STAFF_ADDED = ("quarterstaff_skills_minimum_added_physical_damage_per_1%_block_chance",
               "quarterstaff_skills_maximum_added_physical_damage_per_1%_block_chance")
DAMAGE_STATS = (*WEAPON_ADDED, *STAFF_ADDED)
ROLL_SPEED, DODGE_ALL, BULWARK = "dodge_roll_speed_+%", "dodge_roll_can_avoid_all_damage", "keystone_bulwark"
ROLL_SLOWS = "unique_movement_speed_and_skill_speed_-%_final_per_number_of_times_dodge_rolled_in_past_20_seconds"
ROLL_STATS, ROLL_WINDOW_S, BULWARK_LESS = (ROLL_SPEED, DODGE_ALL, BULWARK, ROLL_SLOWS), 20, 30
PARRY_DAMAGE, PARRY_COLD = "parry_damage_+%", "parry_physical_damage_%_to_convert_to_cold"  # the active block's own hit
SKILL_STATS = {  # stat of the scored skill: why the coverage map counts it as partial
    "global_always_hit": "read by the block score for the scored part; the default scores 13 of 33 gem skill parts that have it and refuses the rest",
    "consume_parried_on_hit": "read for the scored skill; the spear skills that have it need the open skills snapshot (#391)"}
ELEMENTAL = ("fire", "cold", "lightning")
ALL_TYPES = ("physical", "lightning", "cold", "fire", "chaos")


@dataclass(frozen=True)
class Scenario:
    """What the build and the client do not state.

    hit_kind: what the enemy's hit is (`incoming.HIT_SOURCES`), None: the source the enemy profile declares; one of the two is needed.
    blockable: False for a boss skill the client marks as unblockable. active_every: use the active block of the worn items (Parry, or Raise
    Shield) on every n-th enemy hit; 0 never; None: Parry as often as gives the most dps, Raise Shield never. active_wait_s: seconds spent
    ready before the hit comes, on top of the action. conditions: those that hold (CONDITIONS). charges: ((name, count), ...).
    current_mana_pct, missing_energy_shield: for the stats counted per share of them. frozen_share: the share of time the player is Frozen
    and cannot block; None: what the elemental model gives for the enemy's hit, 0 without its snapshot. roll_every: dodge roll away from every
    n-th enemy hit, 0 never. active_skill: "redirection", the Quarterstaff skill, in place of the active block the items grant. active_level:
    the gem level of the active block, for the damage of its own hit (None: that hit is not scored). stats: extra (source, stat id, value)
    rows."""

    hit_kind: str | None = None
    blockable: bool = True
    active_every: int | None = None
    active_wait_s: float = 0
    conditions: frozenset = frozenset()
    charges: tuple = ()
    current_mana_pct: int | None = None
    missing_energy_shield: int | None = None
    frozen_share: float | None = None
    roll_every: int = 0
    active_skill: str | None = None
    active_level: int | None = None
    stats: tuple = ()

    def __post_init__(self):
        if self.hit_kind is not None and self.hit_kind not in HIT_SOURCES:
            raise ValueError(f"unknown hit kind: {self.hit_kind}")
        if set(self.conditions) - CONDITIONS:
            raise ValueError("unknown block conditions: " + ", ".join(sorted(set(self.conditions) - CONDITIONS)))
        if self.active_every is not None and (type(self.active_every) is not int or self.active_every < 0):
            raise ValueError("active_every must be None or an int of at least 0")
        if type(self.roll_every) is not int or self.roll_every < 0:
            raise ValueError("roll_every must be an int of at least 0")
        if self.frozen_share is not None and not 0 <= self.frozen_share <= 1:
            raise ValueError("frozen_share must be None or in 0..1")
        if self.active_skill not in (None, "redirection"):
            raise ValueError("active_skill must be None or redirection")
        if self.active_level is not None and (type(self.active_level) is not int or self.active_level < 1):
            raise ValueError("active_level must be None or an int of at least 1")
        if not self.active_wait_s >= 0:
            raise ValueError("active_wait_s must be at least 0")
        if any(name not in CHARGES or type(n) is not int or n < 0 for name, n in self.charges):
            raise ValueError("charges must be (endurance, frenzy or power, count) pairs")
        if self.current_mana_pct is not None and not 0 <= self.current_mana_pct <= 100:
            raise ValueError("current_mana_pct must be in 0..100")
        if self.missing_energy_shield is not None and self.missing_energy_shield < 0:
            raise ValueError("missing_energy_shield must be at least 0")


# ---- what is worn ------------------------------------------------------------------------------------------------------------------

def worn(snapshot, items, weapon_classes, stats=(), active_skill=None):
    """The worn state the stats name. weapon_classes: {base id: item class id} of the weapon bases. stats: the raw rows, for a weapon that
    grants its own Parry. active_skill: see `Scenario`."""
    from ..catalog.block import GRANTS, PARRY_SHIELDS, SHIELDS, SWORD
    at = {it.get("slot"): it.get("base_id") for it in items}
    main, off = weapon_classes.get(at.get("Weapon 1")), weapon_classes.get(at.get("Weapon 2"))
    other = snapshot["offhand"].get(at.get("Weapon 2"))
    shield = other in SHIELDS
    action = ("parry" if other in PARRY_SHIELDS else "raise" if shield else "parry_swords" if main == off == SWORD else None)
    for source, stat, value in stats:
        if stat in GRANTS and value and source.startswith(f"item:{GRANTS[stat][0]}:") and GRANTS[stat][1] in snapshot["actions"]:
            action = GRANTS[stat][1]
    if active_skill == "redirection":
        if main != "Warstaff":
            raise ValueError("Redirection needs a Quarterstaff")
        action = active_skill
    return {"shield": shield, "off_hand_class": other or off, "off_hand": at.get("Weapon 2") is not None, "dual": bool(main and off),
            "claws": main == off == "Claw", "staff": main == "Warstaff", "focus": other == "Focus", "action": action,
            "off_hand_base": at.get("Weapon 2")}


class Inputs:
    """Sums per role, and which rows gave them."""

    def __init__(self):
        self.sums, self.flags, self.rows, self.skipped = {}, set(), [], []

    def __getitem__(self, role):
        return self.sums.get(role, 0)

    def add(self, row, part, role, times=1):
        if role in FLAGS:
            if row[2]:
                self.flags.add(role)
        else:
            self.sums[role] = self.sums.get(role, 0) + row[2] * times
        self.rows.append((part, tuple(row)))


def read(stats, state, scenario, *, energy_shield=0, ward_maximum=0, active_recently=False, item_armour=0):
    """`Inputs` of the raw rows [(source, stat id, value)]. A row whose need is not met is skipped with the reason. item_armour: the Armour
    of the worn armour pieces and the shield, each with its local modifiers and quality (0x27f6410)."""
    out = Inputs()
    charges = dict(scenario.charges)
    counts = {**{c: charges.get(c, 0) for c in CHARGES}, "ward_chunks": int(ward_maximum) // WARD_CHUNK,
              "armour_chunks": max(0, int(item_armour) // ARMOUR_CHUNK)}
    if scenario.current_mana_pct is not None:
        counts["mana_chunks"] = int(scenario.current_mana_pct) // MANA_CHUNK
    if scenario.missing_energy_shield is not None:
        counts["missing_es_chunks"] = int(scenario.missing_energy_shield) // ES_CHUNK
    held = {**{c: c in scenario.conditions for c in CONDITIONS}, "active_recently": active_recently, "no_energy_shield": energy_shield <= 0,
            **{k: state[k] for k in ("shield", "dual", "staff", "claws", "focus")}}
    for row in stats:
        source, stat, value = row
        if stat not in VOCAB:
            continue
        part, role, need = VOCAB[stat]
        if need == "off_hand":
            if not source.startswith("item:Weapon 2:"):
                out.skipped.append((*row, "not on the off hand item"))
                continue
        elif need in ("mana_chunks", "missing_es_chunks", "ward_chunks", "armour_chunks") or need in CHARGES:
            n = counts.get(need, 0)
            if not n:
                out.skipped.append((*row, f"no count of {need} given"))
                continue
            out.add(row, part, role, n)
            continue
        elif need and not held[need]:
            out.skipped.append((*row, f"does not hold: {need}"))
            continue
        out.add(row, part, role)
    return out


# ---- the chances -------------------------------------------------------------------------------------------------------------------

def shield_block(base, add, inc):
    """The block chance of a shield item: integers, truncated (0x2b72760)."""
    n = (base + add) * (100 + inc)
    return n // 100 if n >= 0 else -(-n // 100)


def lucky(chance, extra):
    """`chance` percent with extra rolls (0x263c340): the best of extra + 1 rolls, or the worst with a negative number, whole percent."""
    if not extra or chance <= 0 or chance >= 100:
        return chance
    p = chance / 100
    p = 1 - (1 - p) ** (extra + 1) if extra > 0 else p ** (1 - extra)
    return math.floor(100 * p + 0.5)


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def block_chance(inp, state, kind, shield_base, base_max):
    """{"chance", "maximum", "uncapped", "effective", "effective_maximum"} in percent against a "strike" or a "projectile"."""
    own = 0
    if state["shield"] and shield_base is not None:
        own = 0 if "local_none" in inp.flags else shield_block(shield_base, inp["local_add"], inp["local_inc"])
        own = inp["shield_is"] or own
    projectile = kind == "projectile"
    base = own + inp["base"] + (inp["projectile_base"] if projectile else 0)
    inc = inp["inc"] + inp["projectile_inc" if projectile else "strike_inc"]  # the companion one is not in 0x263bb20
    uncapped = round_f32(f32(f32(float(base)) * _factor(inc)) * _factor(inp["final"]))
    top = inp["max_override"] or inp["max_link"] or base_max + (0 if "max_to_resistance" in inp.flags else inp["max"])  # 0x263ca90, 0x263c9c0
    held = inp["chance_link"] or inp["chance_merit"]     # replaces the chance and is not capped (0x263c250, 0x263c4a0)
    chance = held or min(uncapped, top)                  # what the client counts and shows: not kept in 0..100
    luck = _clamp(inp["luck"], -1, 1)
    # `cannot_block` zeroes the roll of a hit, not the chance other stats count (0x263c340).
    rolled = [0 if "cannot" in inp.flags else lucky(_clamp(c, 0, 100), luck) for c in (chance, chance if held else top)]
    return {"chance": chance, "maximum": top, "uncapped": uncapped, "effective": rolled[0], "effective_maximum": rolled[1]}


def counted(stats, shield_base, base_max, state=None, item_armour=0):
    """(block chance, overcapped block) in percent, as other stats count them (0x263c250, 0x263c760). state: see `worn`; without it only a
    shield is known (shield_base: its block, None without one). item_armour: see `read`. Conditional stats are left out."""
    state = state or {**dict.fromkeys(("shield", "dual", "staff", "claws", "focus"), False), "shield": shield_base is not None}
    got = block_chance(read(stats, state, Scenario(), item_armour=item_armour), state, "strike", shield_base, base_max)
    return got["chance"], max(0, got["uncapped"] - got["maximum"])


def renewal(chance, top, hits):
    """Blocks per landing hit when the chance is `chance` for the `hits` hits after a block and `top` afterwards: one over the mean number of
    hits from block to block. All in 0..1."""
    miss = (1 - chance) ** hits
    if chance <= 0:
        mean = hits + (1 / top if top > 0 else math.inf)
    else:
        mean = (1 - miss) / chance + (miss / top if top > 0 else (0 if miss == 0 else math.inf))
    return 0.0 if mean == math.inf else 1 / mean


def deflection(inp, evasion, armour, accuracy):
    """{"rating", "chance", "effective", "prevented"} (percent; 0x27f74d0, 0x2b94f10, 0x27f7cd0, 0x27f8520)."""
    raw = int(evasion) * inp["of_evasion"] // 100 + int(armour) * inp["of_armour"] // 100 + inp["flat"]
    rating = round_f32(f32(f32(float(raw)) * _factor(inp["rating_inc"])))
    luck = _clamp(inp["deflect_luck"] + ("deflect_lucky" in inp.flags) + ("glancing" in inp.flags), -1, 1)
    return {"rating": rating, "chance": deflect_chance(rating, accuracy),
            "effective": 100 if "always_deflect" in inp.flags else deflect_chance(rating, accuracy, luck)}


def evasion_chance(inp, natural, luck=0):
    """The chance to evade in percent. natural(cap, rolls): the chance under a cap (None: the client's default) with extra rolls.
    luck: 1 when it is lucky; Glancing Blows takes one roll away (0x277c3f0)."""
    if "cannot_evade" in inp.flags:
        return 0
    return natural(50 if "cap_50" in inp.flags else None, luck - ("glancing" in inp.flags))


# ---- Parry -------------------------------------------------------------------------------------------------------------------------

def debuff(snapshot, inp, stats=(), counts=None, action=None):
    """(percent more damage taken, seconds, duration rows read) of the Parried debuff (0x281c690, 0x281c450). The duration takes the increases
    and multipliers every skill duration shares (`effect_duration.terms` of the raw rows `stats`; counts: attributes, tribute, charges).
    action: the active block, whose stat set can hold a magnitude of its own."""
    from ..catalog.block import MAGNITUDE
    c = snapshot["constants"]
    magnitude = inp["magnitude"] + (action or {}).get(MAGNITUDE, 0)
    more = round_f32(f32(f32(float(c["ParryBaseDamageTakenPluspercentFinalMagnitude"])) * _factor(magnitude)))
    base = c["ParryBaseDurationMS"] + 1000 * inp["duration_s"]
    if base <= 0:
        return more, 0.0, []
    _, shared, final, used = effect_duration.terms(stats, counts=counts)     # its added milliseconds are not read for Parried
    tribute, rows = curses.total(stats, (PER_TRIBUTE,))
    chunks = (counts or {}).get("tribute", 0) // 10
    fixed = [r for r in stats if r[1] == curses.FIXED and r[2]]
    ms = effect_duration.milliseconds(base, inp["duration_ms"], shared + inp["duration_inc"] + chunks * tribute, 0 if fixed else final)
    return more, max(ms, 0) / 1000, used + (rows if chunks else [])


def stun_bar(player, per_block, gap, decay_inc, action):
    """The player's Heavy Stun bar, block by block: {"downtime", "fill_s", "cycle_s"}. player: {"modifier", "modifier_s", "duration_s",
    "decay_per_s"} of the client; per_block: percent of the bar one active block builds; gap: seconds between active blocks.

    A Stun starts at a block and empties the bar, so every Stun is followed by the same blocks: the cycle is the time to the next one. The blocks
    that fall in the Stun do not happen; for modifier_s from its start the threshold is `modifier` percent higher. Between two blocks the bar
    empties after a delay, but the peak right after a block is what Stuns."""
    from ..catalog.block import ACTION_STATS
    out = {"downtime": 0.0, "fill_s": None, "cycle_s": None}
    duration, harder = float(player["duration_s"]), 1 + float(player["modifier"]) / 100
    lost = float(player["decay_per_s"]) * max(100 + float(decay_inc), 0.0) / 100 * max(gap - action[ACTION_STATS[0]] / 1000, 0.0)
    if per_block <= 0:
        return out
    bar, k, first = 0.0, max(math.ceil(duration / gap - 1e-9), 1), True
    while True:
        late = k * gap >= float(player["modifier_s"]) - 1e-9
        bar = max(bar - (0.0 if first else lost), 0.0) + per_block / (1.0 if late else harder)
        if bar < 100 - 1e-9 and late:
            if per_block <= lost:            # it empties between two blocks, and one block does not fill it
                return out
            k += math.ceil((100 - bar) / (per_block - lost) - 1e-9)  # the same step from here on
            bar = 100.0
        if bar >= 100 - 1e-9:
            out.update(cycle_s=k * gap, fill_s=k * gap - duration, downtime=duration / (k * gap))
            return out
        k, first = k + 1, False


def settle(player, decay_inc, action):
    """Seconds between two active blocks from which the bar behaves the same for every longer gap: outside "Recently" and the time the
    threshold is higher after a Stun, and long enough to empty any bar that is not full."""
    from ..catalog.block import ACTION_STATS
    decay = float(player["decay_per_s"]) * max(100 + float(decay_inc), 0.0) / 100
    return max(float(player["modifier_s"]), RECENTLY_S + 1e-6, action[ACTION_STATS[0]] / 1000 + 100 / decay if decay else 0.0)


def parried_window(more, duration_s, use_s, once):
    """Seconds of attacking one Parried debuff can cover, when nothing else ends it: one use when the skill consumes it, nothing when no
    whole use fits, since the hit comes at the end of the use."""
    window = min(duration_s, use_s) if once else duration_s
    return window if more and window >= use_s - 1e-9 else 0.0


def dodge(stats, kind, every, hits_per_s, roll, moving=0.0):
    """What rolling away from every `every`-th enemy hit does. roll: the movement snapshot's "dodge_roll" (its lock is the time no other action
    can start). moving: percent of all movement speed, which shortens the roll as the route model has it. A strike or a projectile is avoided
    (0x27f9fc0), every hit with DODGE_ALL; with Bulwark none is (0x2802410), but the hit deals less. Returns {"every", "cost_s", "kept": share
    of a hit's damage taken in a roll, "speed": factor on the skill's speed, "used": stat ids} for `evaluate`."""
    total = {}
    for _, stat, value in stats:
        if stat in ROLL_STATS:
            total[stat] = total.get(stat, 0) + value
    gap = every / hits_per_s
    faster = (1 + total.get(ROLL_SPEED, 0) / 100) * (1 + moving / 100)
    if faster <= 0:
        raise ValueError("the dodge roll never ends")
    cost = roll["lock_end_ms"] / 1000 / math.sqrt(faster)
    if cost >= gap:
        raise ValueError("the dodge roll takes longer than the hits it meets")
    used = {ROLL_SPEED}
    if total.get(BULWARK):
        kept = 1 - BULWARK_LESS / 100
        used.add(BULWARK)
    else:
        avoided = kind in ("strike", "projectile", "spell_projectile")
        if total.get(DODGE_ALL) and not avoided:
            avoided = True
            used.add(DODGE_ALL)
        kept = 0.0 if avoided else 1.0
    slower = 1.0
    if total.get(ROLL_SLOWS):
        slower = max(0.0, 1 - total[ROLL_SLOWS] * (ROLL_WINDOW_S / gap) / 100)
        used.add(ROLL_SLOWS)
    return {"every": every, "cost_s": cost, "kept": kept, "speed": slower, "used": used & set(total)}


# ---- who meets a hit ---------------------------------------------------------------------------------------------------------------

def hit_shares(unable, active_every=None, roll=None, heavy=0.0, missed=0.0):
    """Which hits are rolled, blocked actively or met passively, as shares of all enemy hits that add up to 1. One hit has one answer.

    unable: share of the time the player is Light Stunned or Frozen: no roll, no active block and no block, but evasion and deflection.
    In the other time every `active_every`-th hit is due an active block and every roll["every"]-th hit, another one, a dodge roll. heavy:
    share of the hits of that time that fall in a Heavy Stun, where nothing helps; missed: share of the active blocks that fall in one.
    A roll that does not avoid its hit leaves it to the passive defences ("rolled" counts it, "passive" too)."""
    able = 1 - unable
    active = able * (1 - missed) / active_every if active_every else 0.0
    others = able * (1 - heavy) - active
    due = 1 - (1 / active_every if active_every else 0.0)          # share of the hits no active block is due for
    rolled = others * min(1 / roll["every"] / due, 1.0) if roll and due > 1e-12 else 0.0
    avoided = rolled if roll and not roll["kept"] else 0.0
    return {"unable": unable, "heavy": able * heavy, "active": active, "rolled": rolled, "avoided": avoided, "passive": max(others - avoided, 0.0)}


def in_stun(bar, duration_s, every, hits_per_s):
    """(share of the hits, share of the active blocks) that fall in the Heavy Stuns of a `stun_bar`. Each Stun starts at an active block, and
    the hits come at an even pace: the one that stuns and the one at its end are not in it."""
    if not bar["cycle_s"]:
        return 0.0, 0.0
    hits = bar["cycle_s"] * hits_per_s
    return (math.ceil(duration_s * hits_per_s - 1e-9) - 1) / hits, (math.ceil(duration_s * hits_per_s / every - 1e-9) - 1) / (hits / every)


def attack_time(every, hits_per_s, cost_s, lasts_s, roll=None):
    """(seconds left to attack, those of them in the lasts_s seconds after an active block) between two active blocks, `every` hits apart. The
    active block takes cost_s and each roll its own time: the actions follow each other, so their times add up. Not above 0: no time is left.
    Every other hit is rolled as often as another; one that comes during the active block is rolled after it."""
    cycle_s = every / hits_per_s
    free = cycle_s - cost_s
    if not roll:
        return free, min(lasts_s, free)
    left = free - cycle_s * hits_per_s / roll["every"] * roll["cost_s"]
    if lasts_s >= free or every < 2:
        return left, left
    one, end = roll["cost_s"], (cost_s + lasts_s) * hits_per_s
    early = min(math.floor(cost_s * hits_per_s + 1e-9), every - 1)                      # hits during the active block
    whole = max(min(math.floor(end - one * hits_per_s + 1e-9), every - 1), early)       # later ones whose roll ends in the lasts_s seconds
    lost = early * min(one, lasts_s) + (whole - early) * one
    lost += sum((end - k) / hits_per_s for k in range(whole + 1, min(math.ceil(end - 1e-9), every)))
    return left, max(lasts_s - lost * every / roll["every"] / (every - 1), 0.0)


def damage_of_block(stats, chance, weapon, staff):
    """({"min", "max"} added physical damage, stat ids used) that a block chance in whole percent gives (0x2673a60, 0x2674a50). weapon: the
    hit is an attack of the main hand; staff: the skill is a Quarterstaff skill. The weapon's own stat counts from the main hand item only."""
    def total(stat):
        return sum(v for src, st, v in stats if st == stat and not (stat in WEAPON_ADDED and src.startswith("item:Weapon 2:")))
    pairs = [p for p, holds in ((WEAPON_ADDED, weapon), (STAFF_ADDED, staff)) if holds]
    added = {k: sum(total(p[i]) for p in pairs) * chance for i, k in enumerate(("min", "max"))}
    return added, {s for p in pairs for s in p if total(s) and chance}


def hits_while_stunned(chance, duration_s, hits_per_s):
    """Share of the enemy's hits that land while the player is Light Stunned by an earlier one. chance: 0..1 per hit; the hits come at an even
    pace, so a Stun shorter than the time between two hits is over before the next."""
    covered = math.ceil(duration_s * hits_per_s - 1e-9) - 1
    return 1 - (1 - min(max(chance, 0.0), 1.0)) ** covered if covered > 0 else 0.0


def active_plan(every, hits_per_s, cost_s, more, duration_s, sure, use_s, once, roll=None):
    """Damage multiplier of the skill when every `every`-th enemy hit is met with the active block, None when there is no time left to attack.
    cost_s: seconds one active block takes from attacking; more: percent more damage while Parried (0: no debuff that helps); sure: the
    multiplier of hits that cannot be evaded; use_s: seconds one use of the skill takes; once: the skill consumes Parried on hit; roll: the
    dodge rolls of the other hits (`dodge`)."""
    cycle_s = every / hits_per_s
    free, lasts = attack_time(every, hits_per_s, cost_s, duration_s, roll)
    if free <= 1e-12:
        return None
    window = min(parried_window(more, lasts, use_s, once), free)
    if window < use_s - 1e-9:
        window = 0.0
    return (free - window + window * (1 + more / 100) * sure) / cycle_s


def best_every(plan, hits_per_s, gain_s, window_s, cost_s, settle_s, base=1.0):
    """The plan with the most dps over every n, None when none beats never parrying (`base`, below 1 with dodge rolls).

    gain_s: the most seconds of dps one debuff and the block's own hit add, less the time it costs. Without a Stun no n gives more than
    base + gain / cycle, which falls with n, so the search ends when that is no better than the best found. From settle_s between two blocks
    on, the bar either never fills or fills every k blocks, which costs D / cycle seconds. (base + gain / cycle)(1 - D / cycle) has its one
    peak at cycle = 2 gain D / (gain - base D), and nothing above base when base D >= gain. Without rolls the gain is the same for every such
    n. With them it grows a little with n, as more hits share the rolls: its limit bounds the search, one n at a time."""
    best = None

    def offer(n):
        nonlocal best
        got = plan(n)
        if got is not None and got["multiplier"] > (best["multiplier"] if best else base) + 1e-12:
            best = got
        return got

    def gained(got):
        return (got["multiplier"] / (1 - got["downtime"]) - base) * got["every"] / hits_per_s
    if gain_s <= 0:
        return None
    n = 0
    while True:
        n += 1
        cycle = n / hits_per_s
        if cycle - cost_s >= window_s and base + gain_s / cycle <= (best["multiplier"] if best else base) + 1e-12:
            return best
        got = offer(n)
        if got is None or cycle < max(settle_s, cost_s + window_s) + 1e-9 or got["downtime"] >= 1:
            continue
        lost, limit = got["downtime"] * cycle, gained(plan(1000 * n))
        if limit <= base * lost + 1e-9:
            return best
        peak = 2 * limit * lost / (limit - base * lost) * hits_per_s
        last = n if abs(limit - gained(got)) < 1e-9 else n + 5000
        while n < last:
            n += 1
            if n > peak and (base + limit * hits_per_s / n) * (1 - lost * hits_per_s / n) <= (best["multiplier"] if best else base) + 1e-12:
                return best
            offer(n)
        for m in (math.floor(peak), math.ceil(peak)):
            if m > n:
                offer(m)
        return best


# ---- one evaluation ----------------------------------------------------------------------------------------------------------------

def evaluate(snapshot, stats, state, scenario, *, kind, shield_base, base_max, life, energy_shield, armour, evasion, natural_evade,
             evade_luck=0, accuracy, crit_chance, crit_bonus, hits_per_s, ward_pool, player_stun, threshold, attack, sure, use_s, once,
             counts=None, item_armour=0, own_s=0.0, off_share=0.0, roll=None):
    """Everything the enemy hit of `kind` meets, and the active block that is chosen. Pure.

    natural_evade, evade_luck: see `evasion_chance`. player_stun: see `stun_bar`; plus "weighted": the stun damage of one hit. threshold: a
    function of extra percent of Stun Threshold. item_armour: see `read`. own_s: the damage of the active block's own hit, as seconds of the
    skill's dps. off_share: share of the enemy's hits that find the player Stunned or Frozen, who cannot act or block. roll: `dodge`.
    sure: damage multiplier of a hit that cannot be evaded. Which hit meets what is `hit_shares`, what is left to attack `attack_time`: every
    number below follows from these. Returns a dict; `shares` is `hit_shares`, `factors` the share of each damage type a hit that is not
    evaded keeps, `blocks_per_landing` the blocks such a hit stands for (active ones included), `blocks_per_s` the same per second,
    `blocked_share` the share of each type a block prevents. The time the player is Stunned or Frozen keeps the dps it has in the community
    score: what it costs is in `score_stun` and `score_elemental`."""
    maximum_ward = ward_pool["maximum"] if ward_pool else 0
    source = {"strike": "strike", "projectile": "projectile", "spell_projectile": "projectile"}.get(kind)
    can_block = source is not None and scenario.blockable
    kw = {"energy_shield": energy_shield, "ward_maximum": maximum_ward, "item_armour": item_armour}
    first = read(stats, state, scenario, **kw)
    action = snapshot["actions"][state["action"]] if state["action"] and can_block and "cannot" not in first.flags else None
    parries = bool(action) and state["action"] != "raise"
    evade = evasion_chance(first, natural_evade, evade_luck)

    more, duration, lasting = debuff(snapshot, first, stats, counts, action)
    helped = parries and (attack != ("spell_debuff" in first.flags))
    cost_s = (action["action_ms"] / 1000 + scenario.active_wait_s) if action else 0

    speed = roll["speed"] if roll else 1.0
    idle = 1 - hits_per_s / roll["every"] * roll["cost_s"] if roll else 1.0    # share of the time left to attack without an active block
    free_hits = 1 - (1 / roll["every"] if roll else 0.0)                   # share of the hits no roll meets

    def plan(every):
        gain = active_plan(every, hits_per_s, cost_s, more if helped else 0, duration, sure if attack else 1.0, use_s, once, roll)
        if gain is None or 1 / every > free_hits + 1e-9:
            return None
        from ..catalog.block import ACTION_STATS
        gap = every / hits_per_s
        limit = float(threshold(first["parry_threshold"] if parries else 0)) * (1 + action[ACTION_STATS[1]] / 100)
        per = 100 * player_stun["weighted"] * player_stun["scale"] / limit if limit > 0 else 1e9
        per *= 1 - evade / 100  # the client: evasion is an equal chance to avoid this buildup
        inp = read(stats, state, scenario, active_recently=parries and gap <= RECENTLY_S, **kw)
        bar = stun_bar(player_stun, per, gap, inp["decay_inc"], action)
        return {"every": every, "gap_s": gap, "cost_s": cost_s, "multiplier": (gain * speed + own_s / gap) * float(1 - bar["downtime"]), "per_block_pct": per,
                "downtime": float(bar["downtime"]), "in_stun": in_stun(bar, float(player_stun["duration_s"]), every, hits_per_s),
                "seconds_to_heavy_stun": None if bar["fill_s"] is None else float(bar["fill_s"])}

    chosen = None
    if scenario.active_every:
        if action is None:
            raise ValueError("no active block: the worn items grant none, or this hit cannot be blocked")
        if 1 / scenario.active_every > free_hits + 1e-9:
            raise ValueError("more dodge rolls and active blocks than enemy hits")
        chosen = plan(scenario.active_every)
        if chosen is None:
            raise ValueError("the active blocks and rolls take longer than the hits they meet: no time left to attack")
    elif scenario.active_every is None and (helped or parries and own_s) and free_hits > 1e-9:
        window_s = parried_window(more if helped else 0, duration, use_s, once)
        most = (window_s * ((1 + more / 100) * (sure if attack else 1.0) - 1) - cost_s) * speed + own_s
        chosen = best_every(plan, hits_per_s, most, window_s, cost_s, settle(player_stun, first["decay_inc"], action), idle * speed)
    if off_share >= 1:
        chosen = None                                             # never able to act
    recently = chosen is not None and chosen["gap_s"] <= RECENTLY_S
    inp = read(stats, state, scenario, active_recently=recently, **kw)
    down = chosen["downtime"] if chosen else 0.0
    shares = hit_shares(off_share, chosen and chosen["every"], roll, *(chosen["in_stun"] if chosen else ()))
    active, able = shares["active"], (1 - off_share) * (1 - down)
    dodged = evasion_chance(inp, natural_evade, evade_luck) / 100
    evaded = dodged * (shares["passive"] + shares["unable"])
    evade, lands = 100 * evaded, 1 - evaded
    window = math.floor(RECENTLY_S * hits_per_s * lands)          # landing hits inside "Recently"

    block = block_chance(inp, state, source, shield_base, base_max) if can_block else None
    passive = 0.0
    if block:
        passive = block["effective"] / 100
        if "max_if_not_recently" in inp.flags and not recently and "cannot" not in inp.flags:
            passive = renewal(passive, block["effective_maximum"] / 100, window)
    alone = 1 - active - shares["avoided"]                         # the hits left to the passive defences, when there are any
    passive_mean = passive * shares["passive"] / alone if alone > 1e-12 else 0.0
    keep = {t: _clamp((inp["taken"] + (inp["taken_elemental"] if t in ELEMENTAL else 0)) / 100, 0, 1) for t in ALL_TYPES}

    deflect = None
    off = 0.0
    if kind in DEFLECTED:
        deflect = deflection(inp, evasion, armour, accuracy)
        p = deflect["effective"] / 100
        deflect["met"] = p * (shares["passive"] + shares["unable"]) / alone if alone > 1e-12 else 0.0
        prevent = snapshot["constants"]["BasePercentDamageDeflected"] + inp["prevent"]
        prevent += inp["prevent_not_recently"] * (1 - deflect["met"] * (1 - passive_mean)) ** window
        crit = _clamp(crit_chance * lands / 100, 0, 1)
        heavy = 1 + crit_bonus / 100
        share = crit * heavy / (1 - crit + crit * heavy)          # of the hit's mean damage, what crits deal
        deflect["prevented"] = _clamp(prevent, 0, 100) * (1 - share) + _clamp(prevent + inp["prevent_crit"], 0, 100) * share
        off = p * deflect["prevented"] / 100
    softer = shares["rolled"] * (1 - roll["kept"]) if roll and roll["kept"] else 0.0   # rolled hits that land for less
    factors = {t: ((shares["passive"] - softer) * (1 - dodged) * (1 - passive * (1 - keep[t])) * (1 - off)
                   + shares["unable"] * (1 - dodged) * (1 - off) + shares["heavy"] + active * keep[t]) / lands for t in ALL_TYPES}
    blocks = (active + shares["passive"] * (1 - dodged) * passive) / lands
    parts = {"evade"} | ({"block", "gain", "gain_mana"} if can_block else set()) | ({source} if can_block else set())
    parts |= {"deflect"} if deflect and deflect["rating"] > 0 or deflect and "always_deflect" in inp.flags else set()
    if chosen:
        parts |= {"parry_stun"} | ({"parry"} if helped else set())
    consumed = [row for part, row in inp.rows if part in parts]
    if "parry" in parts:
        consumed += [tuple(r) for r in lasting if tuple(r) not in consumed]
    skipped = inp.skipped + [(*row, "does not apply to this hit or to an unused Parry") for part, row in inp.rows if part not in parts]
    if "parry" in parts:
        skipped += [(*r, why) for r in stats for _, _, why in effect_duration.unread([r], counts=counts)]
    working, acting = idle, {}
    if chosen:
        free, lasts = attack_time(chosen["every"], hits_per_s, cost_s, duration, roll)
        working = free / chosen["gap_s"]
        # roll_s, parried_s: seconds of rolls and of attacks on a Parried enemy between two active blocks;
        # attack_share: the part of all time attacking that is not spent Stunned or Frozen
        acting = {**chosen, "roll_s": chosen["gap_s"] - cost_s - free, "parried_s": lasts,
                  "attack_share": able * working / ((able * working + off_share) or 1)}
    if roll and able:
        consumed += [tuple(r) for r in stats if r[1] in roll["used"]]
    gains = {"life": inp["life"] + life * inp["life_pct"] / 100, "mana": inp["mana"], "mana_pct": inp["mana_pct"],
             "energy_shield": inp["es"] + armour * inp["es_armour_pct"] / 100}
    return {"block": block, "deflect": deflect, "evade": evade, "lands": lands, "passive_block": passive_mean, "active_share": active,
            "shares": shares,
            "factors": factors, "blocks_per_landing": blocks, "blocks_per_s": blocks * lands * hits_per_s,
            "blocked_share": {t: 1 - keep[t] for t in ALL_TYPES}, "gains": gains, "consumed": consumed, "skipped": skipped,
            "pace": off_share + able * working * speed,            # uses of the skill, against a player who only attacks
            "active": {"action": action["effect"] if action else None, **acting},
            "parried": {"more_pct": more, "duration_s": duration, "helps": helped} if parries else None,
            "multiplier": off_share + (1 - off_share) * (chosen["multiplier"] if chosen else idle * speed)}


def ward_as_life(ward_pool, per_landing, landings_per_s, blocks_per_landing=0.0):
    """Extra Life that stands for the Runic Ward behind it: the Ward takes the hits that would be fatal while it regenerates between them.
    per_landing: damage one landing hit deals after block and deflection. Each block gives back `on_block` of the pool. inf when it
    regenerates faster than the hits take it."""
    maximum = ward_pool["maximum"] if ward_pool else 0
    if maximum <= 0 or per_landing <= 0:
        return 0.0
    if maximum <= per_landing:
        return float(maximum)
    gain = min(ward_pool.get("on_block", 0), maximum)             # one block fills the pool at most
    back = max((ward_pool["regen_per_s"] - ward_pool["spend_per_s"]) / landings_per_s + gain * blocks_per_landing, 0)
    if back >= per_landing:
        return math.inf
    return per_landing * (maximum - back) / (per_landing - back)


# ---- coverage claims (scripts/coverage_map.py imports them) --------------------------------------------------------------------------

_CASE = "applies only when the scenario declares its condition or count"
_CHOICE = "applies while the player parries or raises a shield, a choice of the player"
_ROLL = "applies when the player dodge rolls away from hits (Scenario.roll_every), a choice of the player"
_OWN = "the own hit of a Parry: needs its gem level (Scenario.active_level) and a player who parries"
PER_TRIBUTE = "parry_skill_effect_duration_+%_per_10_tribute"
# Read by `client_rules` (#388), whose claims hold for the community score too; here only so that they are not counted twice.
SHARED = {client_rules.EVADE_50, client_rules.CANNOT_EVADE, client_rules.DEFLECT_LUCKY_STEALTH, client_rules.DEFLECT_LUCKY_LOW_LIFE,
          "keystone_glancing_blows"}
NOT_CURSED = "additional_block_%_while_not_cursed"     # what the enemy does to the player is a scenario input
DECLARED = {
    **{s: _CASE for s, (_, _, need) in VOCAB.items() if need in CONDITIONS | set(CHARGES) | {"mana_chunks", "missing_es_chunks"} and s != NOT_CURSED},
    **{s: _CHOICE for s, (part, _, need) in VOCAB.items() if part in ("parry", "parry_stun") or need == "active_recently"},
    **dict.fromkeys((DODGE_ALL, BULWARK, ROLL_SLOWS), _ROLL), **dict.fromkeys((PARRY_DAMAGE, PARRY_COLD), _OWN), PER_TRIBUTE: _CHOICE,
    "ward_regeneration_rate_+%_while_sprinting": _CASE,
}
PARTIAL = {
    **{s: "comes from a buff or link the engine does not read: a declared row only" for s in (
        "override_maximum_block_%_from_bulwark_link", "override_block_%_from_bulwark_link", "unique_merit_of_service_block_%_override",
        "block_chance_+%_final")},
    **dict.fromkeys(STAFF_ADDED, "read for the Quarterstaff skills the scorer scores; it refuses the others"),
    "base_ward_cost_efficiency_+%": "applies only to a skill that costs Runic Ward",
    "additional_block_chance_%_when_in_off_hand": "no function of the client loads it: that it adds to the block chance is its text only",
    "mana_gained_on_block": "a survival number only while Mana takes damage before Life",
    "mana_%_gained_on_block": "a survival number only while Mana takes damage before Life",
    "maximum_block_modifiers_apply_to_maximum_resistances_instead": "takes the maximum block away; the maximum Resistances it gives are not added",
    "cannot_block_while_no_energy_shield": "read for a build without Energy Shield; losing it in the fight is not modelled",
}


def claims():
    """{stat id: (status, reader, reason)} of the mod and passive stats `score_block` turns into a different survival or dps."""
    from ..catalog.block import GRANTS
    own = {**dict.fromkeys(GRANTS, _CHOICE), **DECLARED}
    out = {}
    for s in sorted({*VOCAB, *WARD_STATS, *DAMAGE_STATS, *own, WARD_OFF} - {"skill_effect_duration_+%"} - SHARED):
        status, why = ("partial", PARTIAL[s]) if s in PARTIAL else ("modeled_declared", own[s]) if s in own else ("modeled", "")
        why = why or ("a curse on the player is a scenario input" if s == NOT_CURSED else "")
        out[s] = (status, READER, why)
    return out


def skill_claims():
    """{stat id: (reader, reason)} of the skill stats read for the scored skill only: partial."""
    return {s: (READER, why) for s, why in SKILL_STATS.items()}


# The names the stat lexicon gives the rows of these stats in a score's unapplied list (the coverage count moves them to applied).
ROW_NAMES = {
    **{s: ("BlockChance", "BlockAttackChance") for s, (part, role, _) in VOCAB.items() if part in ("block", "strike") and role in ("base", "inc", "strike_inc")},
    "additional_block_chance_against_projectiles_%": ("BlockProjectileChance",), "block_chance_+%_against_projectiles": ("BlockChance",),
    "additional_maximum_block_%": ("BlockChanceMax",), "recover_X_life_on_block": ("LifeRecoverFlat",),
    "base_deflection_rating_%_of_evasion_rating": ("DeflectionFromEvasion",), "base_deflection_rating_%_of_armour": ("DeflectionFromArmour",),
    "parried_magnitude_+%": ("ParriedDebuffMagnitude",), "parry_skill_effect_duration_+%": ("ParriedDebuffDuration",),
    "parry_stun_threshold_+%_during_parry": ("StunThreshold",), "base_maximum_ward": ("WardMax",), "maximum_ward_+%": ("WardMax",),
}


def ward_state(stats, items, armour, life, keywords, cost, rate, **more):
    """The Runic Ward pool (`combat.ward`), None without one or when no damage is taken from it."""
    if any(st == WARD_OFF and v for _, st, v in stats):
        return None
    got = ward.pool(stats, items, armour, life, keywords, cost, rate, **more)
    return got if got and got["maximum"] > 0 else None
