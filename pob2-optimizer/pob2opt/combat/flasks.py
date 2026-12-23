"""Flasks and charms (#332). Opt-in: nothing calls this module unless asked, so every default result and pinned digest stays.

Client data only (`catalog.flasks`): base recovery, recovery time, maximum charges and charges per use, charm buffs and the
use trigger of a charm (its base implicit mod), the flask-domain mods, and the charge rules of the glossary text (how many
charges a kill grants). Each stat the model reads is named in `LOCAL` (stats of a flask's own mods) or `GLOBAL` (stats of the
rest of the build: items, passives, jewels), with the client text it follows.

Model choices (the client text settles none of them; also in docs/specs/flasks.md):
1. Steady state. A flask or charm is used at the rate its charges allow, never faster than its effect allows (a flask is not used
   again while its recovery lasts, a charm is not triggered again while it lasts). Starting charges and the opening burst are not
   modeled. Charm triggers are declared events per second (`Scenario.events`): the client names the trigger of each charm base
   (the implicit mod) but not how often the build is hit by it.
2. Charges gained = kills per second x charges per kill x (1 + increases): charges per kill are the client glossary figures (Normal
   half the monster's Power, Magic its Power, Rare and Unique twice; a charm half of it) with the rarity mix and the base Power declared
   (the client gives an average monster Power of 1). Charges per second from `generate_x_charges_*_per_minute`, `local_flask_gain_X_*`
   and the chance to gain a charge on kill are added after the increases (the increases apply to kill charges only).
3. Recovery of a Life or Mana flask: base x (1 + local and global increases, summed) x more rows x (1 + Quality). Recovery time =
   client time x (1 + duration increases) x duration more rows / (1 + recovery speed increases). The instant share is recovered at the
   use, the rest evenly over the recovery time. A charm lasts its client time x (1 + duration increases and Quality) x more rows.
   Rounding: maximum charges and charges per use are rounded down (a charge is whole), the recovery amount is not rounded.
4. "During any Flask Effect" holds while any worn Life or Mana flask effect lasts, "while you have an active Charm" while any charm
   effect lasts; the effects are independent: uptime = 1 - product of (1 - uptime of each). A Life or Mana flask's effect lasts its recovery time (an instant flask has no effect time).
5. Effect increases (`flask_effect_+%`, `charm_effect_+%`) scale the stat values a charm or a flask's during-effect line gives, not
   the recovery amount.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .survival_run import Recovery, _rate as _recovery_rate

SCHEMA = "combat.flasks/1"
TENTH = 10  # client recovery_time units per second (catalog.flasks: "Recovers N Life over S Seconds")
LOW_LIFE, LOW_MANA = "low_life", "low_mana"

# --- stats of a flask's own mods (item-local) -------------------------------------------------------------------------
LOCAL = {
    # "{0}% increased Amount Recovered" / "Life Recovered" / "Mana Recovered" / "{0}% more Life Recovered"
    "local_flask_amount_to_recover_+%": "amount_inc", "local_flask_life_to_recover_+%": "amount_inc_life",
    "local_flask_mana_to_recover_+%": "amount_inc_mana", "local_flask_life_to_recover_+%_final": "amount_more_life",
    # "{0}% more Recovery if used while on Low Life / Low Mana" (applies when the scenario declares the state)
    "local_flask_amount_to_recover_+%_when_on_low_life": "low_life_more",
    "local_flask_amount_to_recover_+%_when_on_low_mana": "low_mana_more",
    # "{0}% increased Recovery rate" (a faster recovery is a shorter one)
    "local_flask_recovery_speed_+%": "speed_inc",
    # "{0}% increased Duration" / "{0}% more Duration" (charm: "{0}% increased Duration")
    "local_flask_duration_+%": "duration_inc", "local_flask_duration_+%_final": "duration_more", "local_charm_duration_+%": "duration_inc",
    # "Instant Recovery" (100) and "{0}% of Recovery applied Instantly"
    "local_flask_recovers_instantly": "instant_flag", "local_flask_recovery_amount_%_to_recover_instantly": "instant_share",
    # charges: "increased maximum Charges", "increased Charges per use", "increased Charges gained", on kill, per second
    "local_max_charges_+%": "max_inc", "local_charges_used_+%": "used_inc", "local_charges_added_+%": "gained_inc",
    "local_%_chance_to_gain_flask_charge_on_kill": "kill_chance", "local_flask_gain_X_charges_every_minute": "per_minute",
    "unique_local_flask_uses_no_charges": "no_charges",
    # charm instant recovery ("Recover {0} Life when Used")
    "charm_recover_X_life_when_used": "instant_life", "charm_recover_X_mana_when_used": "instant_mana",
    # during the effect (read by `apply_defences`)
    "local_flask_additional_physical_damage_reduction_%": "during:PhysicalDamageReduction",
    "local_unique_flask_block_%_while_healing": "during:BlockChance",
    "local_unique_flask_additional_maximum_all_elemental_resistances_%_while_healing": "during:ElementalResistMax",
    "local_unique_flask_resist_all_elements_%_during_flask_effect": "during:ElementalResist",
}
# Use triggers of the charm bases (their implicit mods): stat id -> declared event name (`Scenario.events`).
TRIGGERS = {
    "local_flask_use_on_affected_by_freeze": "frozen", "local_flask_use_on_affected_by_bleed": "bleeding",
    "local_flask_use_on_affected_by_poison": "poisoned", "local_flask_use_on_affected_by_ignite": "ignited",
    "local_flask_use_on_affected_by_shock": "shocked", "local_flask_use_on_stunned": "stunned",
    "local_flask_use_on_affected_by_slow": "slowed", "local_flask_use_on_fire_damage_taken": "fire_damage_taken",
    "local_flask_use_on_cold_damage_taken": "cold_damage_taken", "local_flask_use_on_lightning_damage_taken": "lightning_damage_taken",
    "local_flask_use_on_chaos_damage_taken": "chaos_damage_taken", "local_flask_use_on_killing_rare_or_unique_enemy": "kill_rare_or_unique",
    "local_charm_trigger_when_cursed": "cursed"}
# Charm buff stats (BuffDefinitions) that change a number the model has: resistances.
BUFF_RESIST = {"base_fire_damage_resistance_%": "fire", "base_cold_damage_resistance_%": "cold",
               "base_lightning_damage_resistance_%": "lightning", "base_chaos_damage_resistance_%": "chaos"}

# --- stats of the rest of the build (summed over items, passives and jewels) ---------------------------------------------
GLOBAL = {
    "flask_life_to_recover_+%": "life_recovery_inc", "flask_mana_to_recover_+%": "mana_recovery_inc",
    "flask_life_and_mana_to_recover_+%": "recovery_inc",
    "flask_life_recovery_rate_+%": "life_rate_inc", "flask_mana_recovery_rate_+%": "mana_rate_inc",
    "flask_duration_+%": "flask_duration_inc", "charm_duration_+%": "charm_duration_inc",
    "flask_charges_gained_+%": "flask_gained_inc", "life_flask_charges_gained_+%": "life_gained_inc",
    "mana_flask_charges_gained_+%": "mana_gained_inc", "charm_charges_gained_+%": "charm_gained_inc",
    "charges_gained_+%": "all_gained_inc",
    "flask_charges_used_+%": "flask_used_inc", "charm_charges_used_+%": "charm_used_inc", "flask_mana_charges_used_+%": "mana_used_inc",
    "generate_x_charges_for_life_flasks_per_minute": "life_per_minute", "generate_x_charges_for_mana_flasks_per_minute": "mana_per_minute",
    "generate_x_charges_for_any_flask_per_minute": "flask_per_minute", "generate_x_charges_for_charms_per_minute": "charm_per_minute",
    "flask_effect_+%": "flask_effect_inc", "charm_effect_+%": "charm_effect_inc",
    "flasks_%_chance_to_not_consume_charges": "flask_free_chance", "charms_%_chance_to_not_consume_charges": "charm_free_chance",
    "charms_use_no_charges": "charms_free",
    "num_charm_slots": "slots", "local_charm_slots": "slots", "local_additional_charm_slots": "slots",
}
CLAIMED = frozenset(LOCAL) | frozenset(TRIGGERS) | frozenset(GLOBAL)


READER = "flask model (combat/flasks.py, ClientScorer flasks=, opt-in)"
MANA_ONLY = "Mana recovery reaches the score only through the Mana pool of Mind Over Matter (survival timeline); otherwise nothing reads it"
NO_BLOCK_SOURCE = "block applies only to a hit that declares its source (incoming.SourcedHit); the scorer's profile hit is plain"
# Stats the model reads that a scoring path consumes only in part. Every other claimed stat reaches the ClientScorer: recovery and
# charges feed the survival timeline and the flask uptime, effects feed the defence pools, the wordings feed `score_uptime`.
INSTANT_SHARE = "read and reported; a partly instant recovery averages to the same rate, so the score does not change"
PARTIAL = {
    "local_flask_recovery_amount_%_to_recover_instantly": INSTANT_SHARE,
    "local_flask_mana_to_recover_+%": MANA_ONLY, "local_flask_amount_to_recover_+%_when_on_low_mana": MANA_ONLY,
    "charm_recover_X_mana_when_used": MANA_ONLY, "flask_mana_to_recover_+%": MANA_ONLY, "flask_mana_recovery_rate_+%": MANA_ONLY,
    "local_unique_flask_block_%_while_healing": NO_BLOCK_SOURCE}


def claims(own=True) -> dict:
    """{stat id: reader} of the stats the scorer consumes (the coverage map imports it). own=True: a flask's or charm's own mods
    (`LOCAL`, `TRIGGERS`) and the rest of the build (`GLOBAL`). own=False: only the `GLOBAL` stats, which is what the model reads from
    items, passives and jewels (a flask-local stat on another item or a node is not read). Stats in `PARTIAL` are left out."""
    return {s: READER for s in sorted(CLAIMED if own else GLOBAL) if s not in PARTIAL}


def partial_claims(own=True) -> dict:
    """{stat id: (reader, reason)} of the stats read but consumed only in part (see `claims` for own)."""
    return {s: (READER, PARTIAL[s]) for s in sorted(CLAIMED if own else GLOBAL) if s in PARTIAL}


def _rate(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v < float("inf"):
        raise ValueError(f"{what}: expected a finite number >= 0, got {v!r}")
    return float(v)


@dataclass(frozen=True)
class FlaskRecovery(Recovery):
    """`Recovery` whose Life and Mana rates include the flask feed (`recovery`). A subclass, so `Recovery` and the hash of anything that
    holds one keep their fields."""

    flasks: bool = True

    def __post_init__(self):
        for f in self.__dataclass_fields__:
            if f not in ("from_client", "flasks"):
                _recovery_rate(getattr(self, f), f)
        if type(self.from_client) is not bool or type(self.flasks) is not bool:
            raise ValueError("from_client and flasks must be bools")


@dataclass(frozen=True)
class Scenario:
    """The inputs the build's own data does not give; each is declared and reported as declared.

    kill_rate: kills per second. rarity_mix: {normal, magic, rare, unique: share of kills} (shares add to 1). monster_power: the base
    Power of a killed monster (the client says an average monster has 1). events: charm trigger events per second by name
    (`TRIGGERS` values). states: any of "low_life", "low_mana" (the flask is used in that state). use_rate_cap: most uses per second of
    a flask (None: bounded by charges and recovery time only). stats: ((source, stat id, value), ...) of the rest of the build (not the
    `(stat id, value, label)` order of `uptime.Scenario.stats`)."""

    kill_rate: float = 0.0
    rarity_mix: tuple = (("normal", 1.0),)
    monster_power: float = 1.0
    events: tuple = ()
    states: frozenset = frozenset()
    use_rate_cap: float | None = None
    stats: tuple = ()

    def __post_init__(self):
        _rate(self.kill_rate, "kill_rate")
        _rate(self.monster_power, "monster_power")
        mix = dict(self.rarity_mix)
        if not mix or not set(mix) <= {"normal", "magic", "rare", "unique"} or abs(sum(mix.values()) - 1) > 1e-9:
            raise ValueError("rarity_mix: shares of normal, magic, rare and unique that add to 1")
        for k, v in dict(self.events).items():
            _rate(v, f"event {k}")
        if not self.states <= {LOW_LIFE, LOW_MANA}:
            raise ValueError("states: low_life, low_mana")
        if self.use_rate_cap is not None:
            _rate(self.use_rate_cap, "use_rate_cap")
        for s in self.stats:
            if len(s) != 3 or not isinstance(s[1], str) or isinstance(s[2], bool) or not isinstance(s[2], (int, float)):
                raise ValueError("stats: (source, stat id, value)")


@dataclass(frozen=True)
class Item:
    """A worn flask or charm: a base (id or unique name) and its mods as ((stat id, value), ...). Use `from_mods` for client mod rows."""

    base: str
    stats: tuple = ()
    quality: int = 0  # client Quality text: a flask gains 1% more Life and Mana recovery per Quality, a charm 1% increased duration

    def __post_init__(self):
        if type(self.quality) is not int or not 0 <= self.quality <= 20:
            raise ValueError("quality: an integer 0..20 (the client's default maximum)")


def from_mods(index, base, mods, quality=0):
    """An Item from client mod ids: mods = [(mod id, [values] or None)], None or a short list takes the range minimum.
    The base's own implicit mods are added."""
    b = index.base(base)
    stats = []
    for mod_id in list(b["implicit_mods"]) + [m for m, _ in mods]:
        if mod_id not in index.mods:
            raise ValueError(f"unknown flask mod {mod_id}")
    given = dict(mods)
    for mod_id in list(b["implicit_mods"]) + [m for m, _ in mods]:
        rows = index.mods[mod_id]["stats"]
        vals = given.get(mod_id) or []
        stats += [(s, vals[i] if i < len(vals) else rng[0]) for i, (s, rng) in enumerate(rows)]
    return Item(b["id"], tuple(stats), quality)


def _sum(stats, table):
    out = {}
    for _, stat, v in stats:
        key = table.get(stat)
        if key:
            out[key] = out.get(key, 0) + v
    return out


def charges_per_kill(index, scenario, share_key):
    """Average charges a kill grants: sum over rarities of mix x base Power x rarity multiplier x share (client glossary)."""
    rules = index.charge_rules
    mix = dict(scenario.rarity_mix)
    share = rules["charm_share_of_power"] if share_key == "charm" else None
    total = 0.0
    for rarity, p in mix.items():
        s = share if share is not None else rules["flask_share_of_power"][rarity]
        total += p * scenario.monster_power * rules["power_by_rarity"][rarity] * s
    return total


def _flask(index, item, scenario, g, slot, ext=None):
    """One row of the report. ext: the multipliers and per second charges of `combat.sustain` ({} or None changes nothing)."""
    ext = ext or {}
    b = index.base(item.base)
    kind = b["kind"]
    loc = _sum([("", s, v) for s, v in item.stats], LOCAL)
    trig = [TRIGGERS[s] for s, _ in item.stats if s in TRIGGERS]
    gl = lambda k: g.get(k, 0)  # noqa: E731
    row = {"slot": slot, "base": b["id"], "name": b["name"], "kind": kind, "reasons": []}
    # charges
    max_inc = loc.get("max_inc", 0)
    row["max_charges"] = max(0, math.floor(b["max_charges"] * (1 + max_inc / 100) + 1e-9))
    if kind == "charm":
        used_inc = loc.get("used_inc", 0) + gl("charm_used_inc")
        free = gl("charms_free") > 0
        free_chance = gl("charm_free_chance")
    else:
        used_inc = loc.get("used_inc", 0) + gl("flask_used_inc") + (gl("mana_used_inc") if kind == "mana" else 0)
        free = bool(loc.get("no_charges"))
        free_chance = gl("flask_free_chance")
    used_more = ext.get("used_more", 1.0) if kind != "charm" else 1.0
    used = 0 if free else max(0, math.floor(b["charges_used"] * (1 + used_inc / 100) * used_more + 1e-9))
    row["charges_used"] = used
    row["free_chance_percent"] = min(max(free_chance, 0), 100)
    # charges gained per second
    kills_inc = loc.get("gained_inc", 0) + gl("all_gained_inc")
    kills_inc += {"life": gl("flask_gained_inc") + gl("life_gained_inc"), "mana": gl("flask_gained_inc") + gl("mana_gained_inc"),
                  "charm": gl("charm_gained_inc")}[kind]
    per_kill = charges_per_kill(index, scenario, "charm" if kind == "charm" else "flask")
    from_kills = scenario.kill_rate * per_kill * max(1 + kills_inc / 100, 0)
    per_min = loc.get("per_minute", 0) + gl("flask_per_minute" if kind != "charm" else "charm_per_minute")
    per_min += gl("life_per_minute") if kind == "life" else gl("mana_per_minute") if kind == "mana" else 0
    chance = loc.get("kill_chance", 0) / 100 * scenario.kill_rate
    from_kills *= ext.get("gained_more", {}).get(kind, 1.0)
    gain = from_kills + per_min / 60 + chance + ext.get("charges_per_s", {}).get(kind, 0.0)
    row["gain"] = {"kills_per_s": scenario.kill_rate, "charges_per_kill": per_kill, "increase_percent": kills_inc,
                   "from_kills_per_s": from_kills, "per_minute_per_s": per_min / 60, "kill_chance_per_s": chance, "per_s": gain}
    effect_inc = gl("charm_effect_inc" if kind == "charm" else "flask_effect_inc")
    row["effect_percent"] = 100 + effect_inc
    # amount, instant share, duration
    base_time = b["recovery_time"] / TENTH
    if kind in ("life", "mana"):
        inc = loc.get("amount_inc", 0) + loc.get(f"amount_inc_{kind}", 0) + gl("recovery_inc") + gl(f"{kind}_recovery_inc")
        more = (1 + loc.get(f"amount_more_{kind}", 0) / 100) if kind == "life" else 1.0
        low = (LOW_LIFE if kind == "life" else LOW_MANA)
        if low in scenario.states:
            more *= 1 + loc.get(f"{low}_more", 0) / 100
        amount = b[kind] * max(1 + inc / 100, 0) * more * (1 + item.quality / 100) * ext.get("more", {}).get(kind, 1.0)
        share = 1.0 if loc.get("instant_flag") else min(max(loc.get("instant_share", 0) + ext.get("instant", {}).get(kind, 0), 0), 100) / 100
        speed = loc.get("speed_inc", 0) + gl(f"{kind}_rate_inc")
        dur_inc = loc.get("duration_inc", 0) + gl("flask_duration_inc")
        duration = base_time * max(1 + dur_inc / 100, 0) * (1 + loc.get("duration_more", 0) / 100) / max(1 + speed / 100, 0.01)
        row.update({"amount": amount, "amount_increase_percent": inc, "instant_share": share, "recovery_time_s": duration,
                    "duration_s": 0.0 if share >= 1 else duration})
        row["gradual_per_s"] = amount * (1 - share) / duration if duration and share < 1 else 0.0
    else:
        dur_inc = loc.get("duration_inc", 0) + gl("charm_duration_inc") + item.quality
        duration = base_time * max(1 + dur_inc / 100, 0) * (1 + loc.get("duration_more", 0) / 100)
        row["duration_s"] = duration
        row["recovery_time_s"] = duration
        row["instant"] = {"life": loc.get("instant_life", 0), "mana": loc.get("instant_mana", 0)}
        row["trigger"] = trig
        row["buff"] = [{"stat": s, "value": v * row["effect_percent"] / 100} for buff in b["buffs"] for s, v in buff["stats"]]
        row["buff_ids"] = [buff["id"] for buff in b["buffs"]]
    during = {k[len("during:"):]: v for k, v in loc.items() if k.startswith("during:")}
    row["during"] = {k: v * row["effect_percent"] / 100 for k, v in during.items()}
    return row


def _uses(row, scenario):
    """(uses per second, basis) of one flask or charm row."""
    used = row["charges_used"]
    gain = row["gain"]["per_s"]
    cap = float("inf") if not used else gain / (used * max(1 - row["free_chance_percent"] / 100, 1e-9))
    dur = row["duration_s"]
    if row["kind"] == "charm":
        r = sum(dict(scenario.events).get(e, 0.0) for e in row["trigger"])
        if not row["trigger"]:
            return 0.0, "no trigger: the base has no use trigger"
        if r == 0:
            return 0.0, "no source: no event of " + ", ".join(row["trigger"]) + " is declared"
        by_event = r / (1 + r * dur)  # not triggered again while it lasts
        return min(by_event, cap), "events, charges" if cap < by_event else "events"
    if not row["max_charges"] or (used and row["max_charges"] < used):
        return 0.0, "the flask cannot hold the charges one use takes"
    window = row.get("recovery_time_s", 0.0)
    by_time = 1 / window if window else float("inf")
    cap2 = min(cap, by_time, float("inf") if scenario.use_rate_cap is None else scenario.use_rate_cap)
    if cap2 == float("inf"):
        return 0.0, "no cap: a flask with no charge cost and no recovery time has no use rate"
    basis = "charges" if cap2 == cap else "recovery time" if cap2 == by_time else "declared cap"
    return cap2, basis


def report(index, items, scenario=Scenario(), ext=None):
    """The flask model of a loadout: {"schema", "flasks": [row...], "charm_slots", "rates", "uptime", "refused"}.

    items: the worn `Item`s (Life and Mana flasks and charms). Every row carries its amounts, duration, charges and the use rate with
    its basis. `rates`: recovery per second by resource (average, gradual and instant parts) and use events per second.
    `uptime`: the share of time a flask effect (any, life, mana) and a charm effect holds.
    ext (`combat.sustain`, None changes nothing): multipliers, extra charges per second, "uses" {slot: (per second, basis)} replacing a
    row's use rate, "extra_uses" {slot: per second} beside it, "effect" {slot: uptime}."""
    ext = ext or {}
    g = _sum(scenario.stats, GLOBAL)
    rows, refused = [], []
    for i, it in enumerate(items):
        try:
            rows.append(_flask(index, it, scenario, g, i, ext))
        except ValueError as exc:
            refused.append((i, str(exc)))
    slots = g.get("slots", 0)
    cap = index.charge_rules.get("charm_slots_cap")
    slots = slots if cap is None else min(slots, cap)
    charms = [r for r in rows if r["kind"] == "charm"]
    if len(charms) > slots:
        for r in charms[slots:]:
            refused.append((r["slot"], f"{r['name']}: more charms than charm slots ({slots})"))
        rows = [r for r in rows if r["kind"] != "charm" or r in charms[:slots]]
    life = mana = 0.0
    life_i = mana_i = 0.0
    use_rates = {"flask": 0.0, "life": 0.0, "mana": 0.0, "charm": 0.0}
    up = {"any": [], "life": [], "mana": [], "charm": []}
    for r in rows:
        u, basis = ext["uses"][r["slot"]] if r["slot"] in ext.get("uses", {}) else _uses(r, scenario)
        u += ext.get("extra_uses", {}).get(r["slot"], 0.0)
        r["uses_per_s"], r["use_basis"] = u, basis
        eff = ext.get("effect", {}).get(r["slot"], min(1.0, u * r["duration_s"]))
        r["effect_uptime"] = eff
        if r["kind"] in ("life", "mana"):
            total = r["amount"] * u
            inst = total * r["instant_share"]
            if r["kind"] == "life":
                life += total
                life_i += inst
            else:
                mana += total
                mana_i += inst
            use_rates["flask"] += u
            use_rates[r["kind"]] += u
            up["any"].append(eff)
            up[r["kind"]].append(eff)
            r["recovery_per_s"] = total
        else:
            life += r["instant"]["life"] * u
            mana += r["instant"]["mana"] * u
            life_i += r["instant"]["life"] * u
            mana_i += r["instant"]["mana"] * u
            use_rates["charm"] += u
            up["charm"].append(eff)
            r["recovery_per_s"] = r["instant"]["life"] * u + r["instant"]["mana"] * u

    def combine(xs):
        out = 1.0
        for x in xs:
            out *= 1 - x
        return 1 - out
    uptime = {"any": combine(up["any"]), "life": combine(up["life"]), "mana": combine(up["mana"]),
              "charm": combine(up["charm"])}
    return {"schema": SCHEMA, "flasks": rows, "charm_slots": slots,
            "rates": {"life_per_s": life, "mana_per_s": mana, "life_instant_per_s": life_i, "mana_instant_per_s": mana_i,
                      "uses_per_s": use_rates},
            "uptime": uptime, "refused": refused,
            "declared": {"kill_rate": scenario.kill_rate, "rarity_mix": dict(scenario.rarity_mix),
                         "monster_power": scenario.monster_power, "events": dict(scenario.events), "states": sorted(scenario.states)}}


# --- feeds -----------------------------------------------------------------------------------------------------------------


def uptime_inputs(rep, windows=()):
    """({event name: per second}, {condition wording: (uptime, label)}) for `combat.uptime.Scenario(events=, declared=)`.

    events: the use rates ("use_flask", "use_life_flask", "use_mana_flask", "use_charm"). declared: the wordings of the client text
    that the flask model decides ("during any Flask Effect", "during any Mana Flask Effect", "while you have an active Charm"
    and the Life variant)."""
    from . import uptime as up
    u, r = rep["uptime"], rep["rates"]["uses_per_s"]
    events = {"use_flask": r["flask"], "use_life_flask": r["life"], "use_mana_flask": r["mana"], "use_charm": r["charm"]}
    label = "flask model (combat.flasks)"
    declared = {"during any Flask Effect": (up.sig(u["any"]), label), "during any Life Flask Effect": (up.sig(u["life"]), label),
                "during any Mana Flask Effect": (up.sig(u["mana"]), label),
                "while you have an active Charm": (up.sig(u["charm"]), label)}
    for w in windows:
        if up.classify(w, 4) is not None and up.classify(w, 4)[0] == "flask_effect":
            kind = up.classify(w, 4)[1]
            declared[w] = (up.sig(u["charm"] if kind == "charm" else u.get(kind, u["any"])), label)
    return events, declared


def condition_words(rep, active=True):
    """The condition strings that hold while the flasks are active (for `defences(conditions=)` and `HitRequest.conditions`)."""
    if not active:
        return frozenset()
    kinds = {r["kind"] for r in rep["flasks"] if r["kind"] in ("life", "mana", "charm") and not r.get("unusable")}  # unusable: set by combat.sustain
    out = {"during any Flask Effect"} if kinds & {"life", "mana"} else set()
    if "life" in kinds:
        out.add("during any Life Flask Effect")
    if "mana" in kinds:
        out.add("during any Mana Flask Effect")
    if "charm" in kinds:
        out.add("while you have an active Charm")
    # the stat id words of a support (lower case) are matched verbatim too
    return frozenset(out | {w.lower() for w in out})


def recovery(rep, base=None):
    """A `FlaskRecovery` (a `survival_run.Recovery` that marks the flask feed) with the average flask Life and Mana per second added to
    `base` (default zero). The average spreads each use over time; it does not model the timing of a use against a hit."""
    base = base or Recovery()
    r = rep["rates"]
    return FlaskRecovery(life_per_s=base.life_per_s + r["life_per_s"], energy_shield_per_s=base.energy_shield_per_s,
                         mana_per_s=base.mana_per_s + r["mana_per_s"],
                         energy_shield_recharge_per_s=base.energy_shield_recharge_per_s,
                         energy_shield_recharge_delay_s=base.energy_shield_recharge_delay_s, from_client=base.from_client)

def _share(active, kind):
    """The share of time an effect of `kind` ("flask" or "charm") holds: active True, False, an uptime 0..1, or {"flask": u, "charm": u}."""
    if isinstance(active, dict):
        value = active.get(kind, 0.0)
    else:
        value = 1.0 if active is True else 0.0 if active is False else active
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
        raise ValueError("active: True, False, an uptime in 0..1 or {flask, charm: uptime}")
    return float(value)


def apply_defences(d, rep, active=True, max_resist=None, block_max=None, reference_block_cap=False):
    """`d` (an `incoming.Defences` or `MitigatedDefences`) with the effects of the worn flasks and charms: resistances (charm buffs, "to
    Elemental Resistances during Effect"), maximum elemental resistances, additional physical damage reduction and chance to block
    during the effect. active: True (every effect holds, the worst case for a hit that lands while they last), False (unchanged), an
    uptime 0..1 (each effect scaled, an average) or {"flask": uptime, "charm": uptime}. max_resist: {type: maximum} (default 75, plus the
    maximum lines). block_max: the block cap in percent. Without it the client
    has no cap (#339) and block is not clamped; reference_block_cap uses `defence_taken.BLOCK_CHANCE_CAP` to match a reference result."""
    from dataclasses import fields, replace
    from . import defence_taken, incoming
    sums = {"ElementalResist": 0.0, "ElementalResistMax": 0.0, "PhysicalDamageReduction": 0.0, "BlockChance": 0.0,
            "ArmourPercent": 0.0}  # the double Armour of a charm (+100, set by combat.sustain)
    res = {t: 0.0 for t in BUFF_RESIST.values()}
    for r in rep["flasks"]:
        share = _share(active, "charm" if r["kind"] == "charm" else "flask")
        for b in r.get("buff", ()):
            if b["stat"] in BUFF_RESIST:
                res[BUFF_RESIST[b["stat"]]] += b["value"] * share
        for k, v in r["during"].items():
            if k in sums:
                sums[k] += v * share
    if not (any(res.values()) or any(sums.values())):
        return d
    top = dict(max_resist or {})
    new = dict(d.resistances)
    for t in incoming.ELEMENTS:
        add = res[t] + (sums["ElementalResist"] if t != "chaos" else 0)
        if add:
            cap = top.get(t, 75) + (sums["ElementalResistMax"] if t != "chaos" else 0)
            new[t] = math.trunc(min(new.get(t, 0) + add, cap))
    changes = {"resistances": tuple(sorted(new.items()))}
    if sums["ArmourPercent"]:
        changes["armour"] = d.armour * (1 + sums["ArmourPercent"] / 100)
    if sums["PhysicalDamageReduction"] or sums["BlockChance"]:
        base = {f.name: getattr(d, f.name) for f in fields(d)}
        if not isinstance(d, incoming.MitigatedDefences):
            d = incoming.MitigatedDefences(**base)
        changes["reduction"] = min(max(d.reduction + sums["PhysicalDamageReduction"], 0), 100)
        if sums["BlockChance"]:
            cap = block_max if block_max is not None else (defence_taken.BLOCK_CHANCE_CAP if reference_block_cap else None)
            blocks = dict(d.block)
            for src in incoming.BLOCK_SOURCES:
                blocks[src] = blocks.get(src, 0) + sums["BlockChance"]
                if cap is not None:
                    blocks[src] = min(blocks[src], cap)
            changes["block"] = tuple(blocks.items())
    return replace(d, **changes)


def survives(pools, hit, rules, window_s, life_per_s=0.0, mana_per_s=0.0, life_floor=None, energy_shield_per_s=0.0):
    """The hits-to-die search of `incoming.survival` as a timeline with recovery: a hit every 1 / (hit rate x (1 - evade chance)) seconds
    (the first after one interval), each taking its `taken_per_hit` damage after block and deflection, the pools refilling by the declared
    Life and Mana per second between hits (capped at the pool; Mana only for a pool that takes damage first). Returns {"survives",
    "died_at_s", "life_left"}. With no recovery it gives the same answer as `incoming.survival`, always with a `window.aligned` window.
    life_floor, window_s: as in `leech.survives`. energy_shield_per_s: what a buff regenerates (#351)."""
    from . import incoming, window as win
    fight = win.of(window_s)
    window_s = fight.end
    inc = incoming.taken_per_hit(pools, hit, rules=rules)
    taken = {k: v * inc.damage_chance / 100 for k, v in inc.taken.items()}
    taken = {k: v for k, v in taken.items() if v > 0}
    block = inc.block_chance / 100
    gain = tuple(g * block for g in incoming._opt(pools, "block_gain", (0, 0, 0)))
    dt = 1 / (hit.hit_rate * (1 - inc.evade_chance / 100))
    life, es = float(pools.life), float(pools.energy_shield)
    mana = [float(pools.mana)] if pools.mana_share else None
    t = 0.0
    for _ in range(200_000):
        step, inside = dt, min(t + dt, window_s) - t  # the hit meets the recovery up to its landing, the report ends with the window
        t += dt
        before = life
        low = -math.inf if life_floor is None else min(life, life_floor)
        healed = min(pools.life, max(life + life_per_s * inside, low))
        life = min(pools.life, max(life + life_per_s * step, low))
        if mana is not None:
            mana[0] = min(pools.mana, mana[0] + mana_per_s * step)
        if energy_shield_per_s:
            es = min(pools.energy_shield, es + energy_shield_per_s * step)
        life, es, overkill = incoming._reduce(life, es, dict(taken), mana, incoming._opt(pools, "bypass", ()))
        if life <= 0 and fight.dies(win.death(t, dt, overkill, taken)):
            return {"survives": False, "died_at_s": fight.shown(t), "life_left": 0.0}
        if t >= window_s:
            return {"survives": True, "died_at_s": None, "life_left": before}
        if life <= 0:
            return {"survives": True, "died_at_s": None, "life_left": healed}
        if any(gain):
            life = min(pools.life, life + gain[0])
            es = min(pools.energy_shield, es + gain[2])
            if mana is not None:
                mana[0] = min(pools.mana, mana[0] + gain[1])
    return {"survives": True, "died_at_s": None, "life_left": life}
