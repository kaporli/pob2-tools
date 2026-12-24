"""Rage from the build's own sources (#363, opt-in: `ClientScorer.score_uptime` with a `catalog.charge_sources/4` snapshot).

Client rules (docs/specs/charges-economy.md):
* GameConstants: base maximum 30 (`BaseMaximumRage`), loss 300 per minute (`BaseRageLossPerMinute`, one Rage every 0.2 s), loss delay
  4000 ms (`BaseRageLossDelayMs`).
* KeywordPopups `Rage`: 1% more Attack damage per 1 Rage; the loss is paused for the delay upon gaining Rage or after taking damage;
  only one Hit every 0.5 seconds can cause you to gain Rage.
* Executable (static reading, build 27491293): the maximum is trunc((base + `maximum_rage` + `natures_sustenance_additional_maximum_rage`
  + `maximum_rage_+_while_wielding_axe` with an axe in either hand + `maximum_rage_+_while_shapeshifted` when shapeshifted +
  `max_rage_+_if_glory_skill_used_in_last_20_seconds` when one was used + `maximum_rage_per_equipped_one_handed_sword` per hand)
  x 2 with `maximum_rage_is_doubled` (a yes or no, however many sources) x 2 with the Druidic Rage keystone), function 0x27d5fe0;
  its Tribute terms and the per Glory Skill term have no source on the tree, a mod or a gem (#388). The base values are global fields 0x1cc, 0x1d0, 0x1d4, taken as the GameConstants rows; the loss per minute is
  max(0, trunc(base x (100 + `virtual_rage_decay_speed_+%`) / 100)), 0 with `no_inherent_rage_loss`, function 0x27d6f10; the delay is
  max(0, trunc((base + `rage_loss_delay_ms_+`) x 100 / (100 + `rage_loss_delay_recovery_rate_+%`))), function 0x27d6b00; the Rage that
  per-Rage effects use is trunc(Rage x max(0, ((`rage_effect_+%` + `rage_effect_+%_per_blade_pillar_in_presence` x Buried Blades) x
  max(0, (100 + `master_at_arms_restraint_rage_effect_+%_final`) / 100) + 100) / 100)) in 32 bit floats, 0 with the Druidic Rage
  keystone, function 0x27bdeb0, and `attack_damage_+%_final_from_rage` equals it (function 0x27be500).
* Rage regeneration per minute (functions 0x27d6680, 0x27d6920): `base_rage_regeneration_per_minute` + `gain_x_rage_per_minute_while_sprinting`
  while sprinting + with Druidic Rage trunc(Rage spent Recently x 0.25 x 60) + trunc(maximum Rage x
  `base_rage_regeneration_rate_per_minute_%` / 100), at least 0. The function also adds the parts of Mana and Life regeneration that are
  converted to Rage (not read). With `mana_regeneration_rate_modifiers_apply_to_rage_regeneration` the sum is scaled by
  trunc(sum x (100 + Mana regeneration rate) / 100) (function 0x27d6610).
* Rage cost of a use (functions 0x27d0460, 0x27d3550): v = trunc(support cost multiplier x (the skill's own cost +
  `natures_sustenance_added_rage_cost`)), then round half away(v x 100 / (100 + `base_attack_skill_cost_efficiency_+%` for an attack +
  `base_rage_cost_efficiency_+%`)). A skill with a Rage cost of its own is refused by the replay, so that part is 0 here.
* Rage per Hit: `base_gain_x_rage_on_hit` on any Hit, `gain_x_rage_on_attack_hit` on an Attack Hit, `gain_x_rage_on_melee_hit` on a
  Melee Hit (the sum the executable forms in function 0x27be0ea); the stat texts give the axe and main hand weapon ones.

Engine choices:
1. Hits dealt and hits taken are Poisson streams (the hits of the skill at its landed hit rate, the enemy's at its hit rate: an upper
   bound, evasion is not applied). After a Rage gain no Hit, dealt or taken, grants Rage for the 0.5 s gate, so the gap between two
   gains is 0.5 s plus an exponential wait (a dead time that does not extend).
2. The state is read at the gains. Within a gap the loss delay restarts at each hit taken; after each restart Rage stays for the delay,
   then one Rage is lost every 60 / loss per minute seconds, the first a full interval after the delay. When the delay plus one
   interval is shorter than the gate, losses within the gate are not counted (noted in the report).
3. A gain at the maximum is lost; "gain up to your maximum Rage" (chance per Hit gain, only when the Hit grants Rage) sets the maximum;
   "lose all Rage on reaching maximum" empties it on the gain that reaches the maximum.
4. Under choices 1 to 3 the count is the time average over the gaps, computed in closed form per gap and solved as a float linear
   system over the gains.
5. Druidic Rage (keystone): Rage has no effect with it (function 0x27bdeb0), so Rage is reported and not weighted.
6. A Rage count declared in the scenario (`Scenario.counts["rage"]`, #357) replaces the derived one.
7. Regeneration (#388) is a lower bound: it lowers the loss per minute (net loss = loss - regeneration, at least 0). When it is above the
   loss and no use costs Rage, Rage sits at the maximum (unless reaching the maximum empties it). While the loss is paused the regeneration would add Rage; that
   part is left out, and a regeneration up to the loss gives no Rage without another source. The client text does not say
   whether regenerating Rage pauses the loss.
8. A state that changes the maximum or the regeneration (a Glory Skill used, Sprinting) counts only when the scenario declares it with uptime 1;
   Shapeshifted also holds for a Shapeshift skill. A declared uptime between 0 and 1 is refused when a stat reads the state. Buried Blades and
   Rage spent Recently are declared counts (`Scenario.counts`).
9. With a Rage cost the count is a chain over the uses (`spending`), started empty: a use pays, its Hits then grant Rage, then the
   regeneration minus the full loss of one use interval is added (the loss is never paused, Rage on being hit is left out: both keep it
   a lower bound). The count is the Rage left after paying, over the uses Rage pays for. The share of the uses it pays for is reported;
   the damage per second is not reduced by it.
10. The Mana regeneration rate that scales the Rage regeneration is the sum of the unconditional increases. A conditional one counts only
   when it is a reduction, and a reduction per charge, Spirit or other count leaves the regeneration out: the bound holds in every state.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from fractions import Fraction

from .spirit import f32

SCHEMA = "combat.rage/1"
READER = "combat/rage.py (opt-in Rage model, score_uptime)"
MAX_RAGE = 1000  # engine guard on the state count, not a game value


# #388: the stats of the client functions that the snapshot's roles do not hold, read by stat id.
MAX_PLUS = "natures_sustenance_additional_maximum_rage"
MAX_SHAPESHIFTED = "maximum_rage_+_while_shapeshifted"
MAX_GLORY = "max_rage_+_if_glory_skill_used_in_last_20_seconds"
MAX_PER_SWORD = "maximum_rage_per_equipped_one_handed_sword"
EFFECT_PER_BLADE = "rage_effect_+%_per_blade_pillar_in_presence"
EFFECT_FINAL = "master_at_arms_restraint_rage_effect_+%_final"
EFFECT_WHOLE = "ascendancy_martial_artist_rage_effect_+%_final"  # from build 27615557 on
REGEN = "base_rage_regeneration_per_minute"
REGEN_PCT = "base_rage_regeneration_rate_per_minute_%"
REGEN_SPRINT = "gain_x_rage_per_minute_while_sprinting"
REGEN_MANA_RATE = "mana_regeneration_rate_modifiers_apply_to_rage_regeneration"
SHAPESHIFTED = "while Shapeshifted"
GLORY = "if you've used a Skill that Requires Glory in the past 20 seconds"
SPRINTING = "while Sprinting"
BLADES, SPENT = "buried_blades", "rage_spent"  # Scenario.counts
COST_ADDED = "natures_sustenance_added_rage_cost"
COST_EFFICIENCY = "base_rage_cost_efficiency_+%"
COST_EFFICIENCY_ATTACK = "base_attack_skill_cost_efficiency_+%"
ALL_ONE_HANDED = "local_varunastra_weapon_counts_as_all_1h_melee_weapon_types"
MANA_RATES = ("mana_regeneration_rate_+%", "life_and_mana_regeneration_rate_+%")
COSTS = frozenset({COST_ADDED, COST_EFFICIENCY, COST_EFFICIENCY_ATTACK})
EXTRA = COSTS | frozenset({MAX_PLUS, MAX_SHAPESHIFTED, MAX_GLORY, MAX_PER_SWORD, EFFECT_PER_BLADE, EFFECT_FINAL, EFFECT_WHOLE, REGEN, REGEN_PCT, REGEN_SPRINT,
                   REGEN_MANA_RATE})
HELD = {MAX_SHAPESHIFTED: SHAPESHIFTED, MAX_GLORY: GLORY, REGEN_SPRINT: SPRINTING}  # the state each stat needs
AXES = ("One Hand Axe", "Two Hand Axe")
DRUIDIC_REGEN = 0.25


@dataclass(frozen=True)
class Facts:
    """What the maximum, the Rage effect and the regeneration read beside the stats (#388). axe: an axe in either hand; swords: one hand
    swords worn (a weapon that counts as all One Handed Melee Weapon Types is both); states: the wordings that hold all the time; partly:
    those declared with an uptime between 0 and 1; blades: Buried Blades in the Presence; spent: Rage spent Recently; uses_per_s: uses of
    the skill per second; support_cost_pct: the product of the supports' cost multipliers."""
    axe: bool = False
    swords: int = 0
    states: frozenset = frozenset()
    blades: int = 0
    spent: int = 0
    uses_per_s: float = 0.0
    support_cost_pct: Fraction = Fraction(100)
    partly: frozenset = frozenset()


def facts(items, weapons, scenario, tags=(), stats=(), uses_per_s=0.0, support_cost_pct=Fraction(100)):
    """The `Facts` of a build: worn weapons ({slot, base_id}) by the weapon rows' class and the raw stats of the weapon itself, the
    scenario's declared states and counts, the uses per second and the supports' cost multiplier."""
    classes = {w["base_id"]: w["class_id"] for w in weapons}
    worn = {i["slot"]: classes.get(i.get("base_id")) for i in items if i.get("slot") in ("Weapon 1", "Weapon 2")}
    every = {slot for slot in worn if any(st == ALL_ONE_HANDED and v and src.startswith(f"item:{slot}:") for src, st, v in stats)}
    declared = {w: scenario.declared.get(w, (0,))[0] for w in (SHAPESHIFTED, GLORY, SPRINTING)}
    if "Shapeshift" in tags:
        declared[SHAPESHIFTED] = 1
    count = lambda name: scenario.counts.get(name, (0,))[0]  # noqa: E731
    return Facts(bool(every) or any(c in AXES for c in worn.values()), sum(s in every or c == "One Hand Sword" for s, c in worn.items()),
                 frozenset(w for w, u in declared.items() if u == 1), count(BLADES), count(SPENT), float(uses_per_s), support_cost_pct,
                 frozenset(w for w, u in declared.items() if 0 < u < 1))


def facts_of(replay, weapons, build, scenario, stats, uses_per_s):
    """`facts` of a scored build (`client_score.Build`): its items, skill tags and supports (`replay`: the DamageReplay)."""
    pct = Fraction(100)
    for key in build.supports:
        pct *= Fraction((replay._supports.get(tuple(key)) or {}).get("cost_pct", 100), 100)
    return facts(build.items, weapons, scenario, replay.skill_tags(build.skill), stats, uses_per_s, pct)


def use_cost(extra, attack, facts):
    """Rage one use costs, in the client's order (see the module text). Unread efficiency would only lower it."""
    base = math.trunc(Fraction(facts.support_cost_pct) * extra.get(COST_ADDED, 0) / 100)
    divisor = 100 + extra.get(COST_EFFICIENCY, 0) + (extra.get(COST_EFFICIENCY_ATTACK, 0) if attack else 0)
    if base <= 0:
        return 0
    return math.inf if divisor <= 0 else math.floor(Fraction(base * 100, divisor) + Fraction(1, 2))


def mana_rate_pct(stats):
    """The Mana regeneration rate increase that holds in every state (engine choice 10), or None when no bound is known."""
    total = 0
    for _, stat, value in stats:
        if stat in MANA_RATES:
            total += value
        elif "mana_regeneration_" in stat and "+%" in stat and value < 0:
            if "_per_" in stat or "_for_each_" in stat:
                return None
            total += value
    return max(total, -100)


def effective(k, effect_pct, effect_final_pct=0, whole_final_pct=0):
    """The Rage per-Rage effects use (executable function 0x27bdeb0, in build 27615557 0x27d2490), in 32 bit floats: trunc(k x max(0, (effect x
    final + 100) / 100) x max(0, (100 + whole final) / 100)). The second final multiplies the whole; the old client has no such stat."""
    inc = f32(f32(effect_pct) * f32(max(0.0, (100 + effect_final_pct) / 100)))
    out = f32(f32(k) * f32(max(0.0, f32(inc + 100) / 100)))
    return math.trunc(f32(out * f32(max(0.0, (100 + whole_final_pct) / 100))) if whole_final_pct else out)


@dataclass
class RageState:
    maximum: int
    dist: list
    basis: str  # "sources" or "no source"
    gains_per_s: float
    rage_per_gain: int
    resets_per_s: float
    loss_per_minute: float
    delay_s: float
    effect_pct: int
    more_per_rage_pct: float
    parts: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    effect_final_pct: int = 0
    regen_per_minute: int = 0
    cost_per_use: int = 0
    uses_paid: float = 1.0
    effect_whole_pct: int = 0

    @property
    def average(self):
        return sum(k * p for k, p in enumerate(self.dist))

    @property
    def at_max(self):
        return self.dist[-1] if self.maximum > 0 else 0.0

    @property
    def at_least_one(self):
        return 1.0 - self.dist[0]

    def effective(self, k):
        return effective(k, self.effect_pct, self.effect_final_pct, self.effect_whole_pct)

    def more_pct(self, k):
        """The more Attack damage of k Rage, in percent (KeywordPopups `Rage`)."""
        return self.more_per_rage_pct * self.effective(k)

    def expected_multiplier(self):
        return sum(p * (100 + self.more_pct(k)) / 100 for k, p in enumerate(self.dist))

    def as_dict(self):
        from .uptime import sig
        return {"schema": SCHEMA, "maximum": self.maximum, "basis": self.basis, "gains_per_s": sig(self.gains_per_s),
                "rage_per_gain": self.rage_per_gain, "resets_per_s": sig(self.resets_per_s),
                "loss_per_minute": sig(self.loss_per_minute),
                **({"regeneration_per_minute": self.regen_per_minute} if self.regen_per_minute else {}), "loss_delay_s": sig(self.delay_s), "effect_pct": self.effect_pct,
                **({"effect_final_pct": self.effect_final_pct} if self.effect_final_pct else {}),
                **({"effect_whole_pct": self.effect_whole_pct} if self.effect_whole_pct else {}),
                **({"cost_per_use": self.cost_per_use, "uses_paid": sig(self.uses_paid)} if self.cost_per_use else {}),
                "distribution": [sig(p) for p in self.dist], "average": sig(self.average), "at_maximum": sig(self.at_max),
                "expected_attack_multiplier": sig(self.expected_multiplier()), "parts": [list(p) for p in self.parts],
                "notes": list(self.notes)}


def _solve(a, b):
    """x with x a = b for a square matrix a (rows), by Gaussian elimination with partial pivoting on the transpose."""
    n = len(a)
    m = [[a[j][i] for j in range(n)] + [b[i]] for i in range(n)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[piv][c]) < 1e-300:
            raise ValueError("the Rage chain has no unique stationary distribution")
        m[c], m[piv] = m[piv], m[c]
        inv = 1.0 / m[c][c]
        m[c] = [x * inv for x in m[c]]
        for r in range(n):
            if r != c and m[r][c]:
                f = m[r][c]
                m[r] = [x - f * y for x, y in zip(m[r], m[c])]
    return [m[i][n] for i in range(n)]


def _capped_convolve(a, b, cap):
    out = [0.0] * (cap + 1)
    for i, x in enumerate(a):
        if x:
            for j, y in enumerate(b):
                out[min(cap, i + j)] += x * y
    return out


def _losses(kappa, start, delay_s, tau, cap):
    """P(j losses) in one stretch between two resets of the loss delay, j in 0..cap: an exponential stretch (hazard `kappa`) that starts
    with the delay already running for an age whose mean of exp(kappa x age) is `start`. The first loss falls at delay + tau after
    the reset, then one per tau: P(at least j) = start x exp(-kappa (delay + j tau))."""
    reach = [1.0] + [min(1.0, start * math.exp(-kappa * (delay_s + j * tau))) for j in range(1, cap + 1)]
    return [reach[j] - reach[j + 1] for j in range(cap)] + [reach[cap]]


def gap_losses(maximum, gain_rate, taken_rate, granting_taken, delay_s, tau, lockout_s):
    """(P(N = n) for n in 0..maximum, the expected time spent with n losses) over one gap between two Rage gains.

    A gap is the lockout (`lockout_s`, no gain) and then an exponential wait for the next gain (hazard `gain_rate`, the Rage-granting
    hits dealt and taken). Hits taken reset the delay at `taken_rate`; after the lockout a hit taken that grants Rage is a gain, so only
    a non-granting hit taken resets within the wait. The losses of the stretches between resets add up. With the delay plus one loss
    interval at least the lockout no loss falls in the lockout (the engine does not count one that would)."""
    m = maximum
    if tau is None or m <= 0:
        return [1.0] + [0.0] * m, [lockout_s + 1.0 / gain_rate] + [0.0] * m
    rho0 = taken_rate
    rho = 0.0 if granting_taken else taken_rate
    kappa = gain_rate + rho
    # E[exp(kappa x age)] at the end of the lockout: the age is the lockout when no hit is taken in it, else the time since the last one.
    if rho0 > 0:
        k = kappa - rho0
        start = math.exp(k * lockout_s) + (rho0 * (math.exp(k * lockout_s) - 1) / k if abs(k) > 1e-12 else rho0 * lockout_s)
    else:
        start = math.exp(kappa * lockout_s)
    first = _losses(kappa, start, delay_s, tau, m)
    fresh = _losses(kappa, 1.0, delay_s, tau, m)
    c = rho / kappa
    # S = sum over further stretches c^i fresh^(*i): S = e0 + c fresh * S, solved in order of n (fresh[0] > 0)
    s = [0.0] * (m + 1)
    for n in range(m):
        acc = (1.0 if n == 0 else 0.0) + c * sum(fresh[j] * s[n - j] for j in range(1, n + 1))
        s[n] = acc / (1 - c * fresh[0])
    s[m] = max(0.0, 1 / (1 - c) - sum(s[:m]))  # m or more losses: the rest of the total mass
    total = _capped_convolve(first, s, m)
    norm = sum(total)
    dist = [x / norm for x in total]
    # time with n losses: the lockout at 0 (no loss in it), then the wait: memoryless, so its time splits as the loss count does
    time = [x / gain_rate for x in dist]
    time[0] += lockout_s
    return dist, time


def distribution(maximum, hit_rate, gain, to_max, taken_rate, when_hit, loss_per_minute, delay_s, lockout_s=0.0, lose_all=False):
    """P(Rage = k), k in 0..maximum, under the engine choices of this module.

    hit_rate: hits dealt per second (Poisson), each granting `gain` Rage, or with chance `to_max` the maximum (only when `gain` > 0:
    "if you would gain Rage on Hit"). taken_rate: hits taken per second, each granting `when_hit` Rage and resetting the loss delay.
    lockout_s: after a gain no Hit, dealt or taken, grants Rage for this long (one Rage-granting Hit every 0.5 s)."""
    m = maximum
    dealt = hit_rate if gain > 0 else 0.0
    taken = taken_rate if when_hit > 0 else 0.0
    lam = dealt + taken
    if m <= 0 or lam <= 0:
        return [1.0] + [0.0] * max(0, m)
    tau = 60.0 / loss_per_minute if loss_per_minute > 0 else None
    losses, time = gap_losses(m, lam, taken_rate, taken > 0, delay_s, tau, lockout_s)

    def after(level, add, full):
        new = m if full else min(m, level + add)
        return 0 if lose_all and new >= m else new

    pd, pt = dealt / lam, taken / lam
    rows = []
    for r in range(m + 1):
        row = [0.0] * (m + 1)
        for n, p in enumerate(losses):
            if p <= 0:
                continue
            level = max(0, r - n)
            if pd:
                row[after(level, gain, True)] += p * pd * to_max
                row[after(level, gain, False)] += p * pd * (1 - to_max)
            if pt:
                row[after(level, when_hit, False)] += p * pt
        rows.append(row)
    a = [[rows[i][j] - (1.0 if i == j else 0.0) for j in range(m + 1)] for i in range(m + 1)]
    for i in range(m + 1):  # replace one balance equation by the normalisation
        a[i][m] = 1.0
    pi = _solve(a, [0.0] * m + [1.0])
    pi = [max(0.0, x) for x in pi]
    total = sum(pi)
    pi = [x / total for x in pi]
    out = [0.0] * (m + 1)  # time average over a gap: after a gain at level R the level is max(0, R - losses so far)
    for r, w in enumerate(pi):
        if w <= 0:
            continue
        for n, t in enumerate(time):
            out[max(0, r - n)] += w * t
    s = sum(out)
    return [x / s for x in out]


def spending(maximum, cost, uses_per_s, gains_per_s, gain, to_max, net_per_minute, lose_all=False):
    """(P(Rage = k) after paying, over the uses Rage pays for; the share of the uses it pays for), engine choice 9.

    gains_per_s: Rage gains per second from the skill's Hits (the 0.5 s gate applied), at most the uses' share each; net_per_minute:
    regeneration minus the full loss. A use that Rage does not pay for is not made: it costs nothing and grants nothing."""
    m, empty = maximum, [1.0] + [0.0] * max(0, maximum)
    if m <= 0 or uses_per_s <= 0 or cost > m:
        return empty, 0.0
    whole, frac = divmod(gains_per_s / uses_per_s, 1)
    step, part = divmod(net_per_minute / 60 / uses_per_s, 1)

    def at(level):
        level = max(0, min(m, level))
        return 0 if lose_all and level >= m else level

    def spread(levels, n):
        for _ in range(n):  # one gain: to the maximum with chance `to_max`, else `gain`
            out = {}
            for k, p in levels.items():
                for new, q in ((at(m), to_max), (at(k + gain), 1 - to_max)):
                    out[new] = out.get(new, 0.0) + p * q
            levels = out
        return levels

    rows = []
    for k in range(m + 1):
        levels = {k: 1.0}
        if k >= cost:
            low = spread({k - cost: 1.0}, int(whole))
            levels = {x: p * (1 - frac) for x, p in low.items()}
            for x, p in spread(low, 1).items():
                levels[x] = levels.get(x, 0.0) + p * frac
        row = [0.0] * (m + 1)
        for x, p in levels.items():
            row[at(x + int(step))] += p * (1 - part)
            row[at(x + int(step) + 1)] += p * part
        rows.append(row)
    # A restart from 0 with a tiny chance keeps the solution unique and picks the one a chain started empty reaches.
    eps = 1e-9
    a = [[(1 - eps) * rows[i][j] + (eps if j == 0 else 0.0) - (1.0 if i == j else 0.0) for j in range(m + 1)] for i in range(m + 1)]
    for i in range(m + 1):
        a[i][m] = 1.0
    pi = [max(0.0, x) for x in _solve(a, [0.0] * m + [1.0])]
    paid = sum(pi[cost:]) / sum(pi)
    if paid < 1e-6:
        return empty, 0.0
    out = pi[cost:] + [0.0] * cost
    return [x / sum(out) for x in out], paid


def refusal(stats, facts):
    """Why the Rage count cannot be derived, or "": a stat reads a state that is declared for only a part of the time (engine choice 8)."""
    for _, stat, _ in stats:
        if HELD.get(stat) in facts.partly:
            return f"Rage: {HELD[stat]!r} is declared with an uptime between 0 and 1; {stat} needs it to hold always or never"
    return ""


def state(stats, snapshot, hit_events_per_s, enemy_hits_per_s, attack, melee, axe, declared=None, facts=None):
    """The `RageState` of a build from its raw stats [(source, stat id, value)] and the event rates.

    hit_events_per_s: the skill's landed hits per second; enemy_hits_per_s: hits taken per second. attack, melee: the skill's types;
    axe: an axe is wielded (Weapon 1), for the Rage per Hit. declared: a fixed Rage count (`Scenario.counts["rage"]`), used as stated.
    facts: the `Facts` of the build (default: none hold, and the axe of the maximum is the main hand's)."""
    facts = Facts(axe=axe) if facts is None else facts
    rule = snapshot["rage"]
    roles = rule["stats"]
    base_max, inc_max, doubled, per_hit, when_hit, speed, delay_add, delay_speed, effect, to_max = rule["maximum"], 0, 0, 0, 0, 0, 0, 0, 0, 0
    no_loss = lose_all = druidic = False
    parts, notes, cost_parts = [("GameConstants.BaseMaximumRage", rule["maximum"])], [], []
    extra = {}
    for source, stat, value in stats:
        if stat in EXTRA and stat not in roles:
            if HELD.get(stat) in (None, *facts.states):
                extra[stat] = extra.get(stat, 0) + value
                (cost_parts if stat in COSTS else parts).append((source, stat, value))
            continue
        r = roles.get(stat)
        if not r:
            continue
        role, scope = r["role"], r["scope"]
        used = True
        if role == "hit":
            ok = (scope == "any" or (scope == "attack" and attack) or (scope == "melee" and melee)
                  or (scope == "melee_axe" and melee and axe) or (scope == "main_hand" and attack and source.startswith("item:Weapon 1:")))
            if ok:
                per_hit += value
            used = ok
        elif role == "when_hit":
            when_hit += value
        elif role == "maximum":
            if scope == "axe" and not facts.axe:
                used = False
            else:
                inc_max += value
        elif role == "doubled":
            doubled = doubled or bool(value)
        elif role == "loss_speed":
            speed += value
        elif role == "no_loss":
            no_loss = no_loss or bool(value)
        elif role == "delay":
            delay_add += value
        elif role == "delay_speed":
            delay_speed += value
        elif role == "effect":
            effect += value
        elif role == "to_maximum":
            to_max += value
        elif role == "lose_all":
            lose_all = lose_all or bool(value)
        elif role == "druidic":
            druidic = druidic or bool(value)
        if used:
            parts.append((source, stat, value))
    inc_max += sum(extra.get(s, 0) for s in (MAX_PLUS, MAX_SHAPESHIFTED, MAX_GLORY)) + extra.get(MAX_PER_SWORD, 0) * facts.swords
    maximum = math.trunc((base_max + inc_max) * (2 if doubled else 1) * (2 if druidic else 1))
    maximum = max(0, min(maximum, MAX_RAGE))
    effect += extra.get(EFFECT_PER_BLADE, 0) * facts.blades
    regen = (math.trunc(facts.spent * DRUIDIC_REGEN * 60) if druidic else 0) + extra.get(REGEN, 0) + extra.get(REGEN_SPRINT, 0)
    regen = max(0, math.trunc(regen + math.trunc(extra.get(REGEN_PCT, 0) * maximum / 100)))
    if extra.get(REGEN_MANA_RATE) and regen:
        scale = mana_rate_pct(stats)
        if scale is None:
            regen = 0
            notes.append("a reduction of the Mana regeneration rate depends on a count: the Rage regeneration is left out")
        else:
            regen = regen * (100 + scale) // 100
            notes.append(f"Rage regeneration scaled by {scale}% Mana regeneration rate (conditional increases are left out)")
    cost = use_cost(extra, attack, facts)
    parts += cost_parts if cost else []
    loss = 0.0 if no_loss else max(0, math.trunc(rule["loss_per_minute"] * (100 + speed) / 100))
    delay = max(0, math.trunc((rule["loss_delay_ms"] + delay_add) * 100 / (100 + delay_speed))) / 1000 if delay_speed > -100 else math.inf
    lockout = rule["hit_interval_s"]
    hits = hit_events_per_s or 0.0
    hits_taken = enemy_hits_per_s or 0.0
    dealt = hits if per_hit > 0 else 0.0  # "gain up to your maximum" needs a Rage gain on Hit to replace
    taken = hits_taken if when_hit > 0 else 0.0
    paid = 1.0
    if declared is not None:
        k = min(declared, maximum)
        dist = [0.0] * (maximum + 1)
        dist[k] = 1.0
        basis = "declared"
    elif cost:  # engine choice 9
        gained = 1.0 / (lockout + 1.0 / dealt) if dealt > 0 else 0.0
        dist, paid = spending(maximum, cost, facts.uses_per_s, gained, per_hit, min(1.0, to_max / 100), regen - loss, lose_all)
        basis = "sources" if dist[0] < 1 else "no source"
        notes.append("each use costs Rage: the count is what is left after paying, a lower bound" + (
            "" if paid > 1 - 1e-6 else f"; Rage pays for {paid:.0%} of the uses at this rate, the damage per second is not reduced"))
    elif regen > loss and not lose_all and maximum > 0:  # engine choice 7
        dist = [0.0] * maximum + [1.0]
        basis = "sources"
    else:
        net = max(0, loss - regen)
        if regen:
            notes.append("Rage regeneration is counted against the loss only (a lower bound)")
        loss, gross = net, loss
        if math.isfinite(delay) and loss and delay + 60.0 / loss < lockout:
            notes.append("the loss delay plus one loss interval is shorter than the Rage gate: losses within the gate are not counted")
        dist = distribution(maximum, hits, per_hit, min(1.0, to_max / 100), hits_taken, when_hit, loss,
                            delay if math.isfinite(delay) else 1e12, lockout, lose_all)
        basis = "sources" if dealt + taken > 0 and maximum > 0 else "no source"
        loss = gross
    gains = 1.0 / (lockout + 1.0 / (dealt + taken)) if dealt + taken > 0 else 0.0
    if druidic:
        notes.append("keystone_druidic_rage: no Rage effect, so Rage is reported and not weighted; its regeneration needs the declared "
                     "count of Rage spent Recently")
    out = RageState(maximum, dist, basis, gains, per_hit, gains + hits_taken, loss, delay, effect,
                    rule["more_attack_damage_pct"], parts, notes, extra.get(EFFECT_FINAL, 0), regen, cost, paid)
    out.druidic, out.effect_whole_pct = druidic, extra.get(EFFECT_WHOLE, 0)
    return out


# Coverage claims (scripts/coverage_map.py): the stats score_uptime reads as numbers that change the score through the Rage count.
MODELED = ("base_gain_x_rage_on_hit", "gain_x_rage_when_hit", "maximum_rage", "maximum_rage_is_doubled", "rage_decay_speed_+%",
           "no_inherent_rage_loss", "rage_loss_delay_ms_+", "rage_loss_delay_recovery_rate_+%", "rage_effect_+%",
           "gain_max_rage_on_rage_gain_from_hit_%_chance", "lose_all_rage_on_reaching_maximum_rage",
           MAX_PLUS, "maximum_rage_+_while_wielding_axe", EFFECT_WHOLE)
DECLARED = {MAX_SHAPESHIFTED: "declared: " + SHAPESHIFTED + " (holds without it for a Shapeshift skill)", MAX_GLORY: "declared: " + GLORY, EFFECT_PER_BLADE: "declared count: " + BLADES}  # {stat id: the input it needs}
_FLOOR = "a lower bound: counted against the inherent loss only, not while the loss is paused"
PARTIAL = {"gain_x_rage_on_attack_hit": "read only for an Attack skill",
           "gain_x_rage_on_melee_hit": "read only for a Melee skill",
           "local_gain_X_rage_on_hit": "an item-local stat: read from the main hand weapon (Weapon 1) only, for an Attack",
           "gain_x_rage_on_hit_with_axes": "read only for a Melee skill with an axe in the main hand (Weapon 1)",
           COST_ADDED: "read in the Rage count; the damage is not reduced when Rage does not pay for every use",
           COST_EFFICIENCY: "read for the added Rage cost only: a skill with a Rage cost of its own is refused",
           REGEN_MANA_RATE: "conditional increases of the Mana regeneration rate are left out",
           REGEN: _FLOOR, REGEN_PCT: _FLOOR, REGEN_SPRINT: _FLOOR + "; needs " + SPRINTING + " declared"}


def claims():
    return {s: READER for s in MODELED}


def partial_claims():
    return {s: (READER, why) for s, why in PARTIAL.items()}
