"""Rage from the build's own sources (#363, opt-in: `ClientScorer.score_uptime` with a `catalog.charge_sources/4` snapshot).

Client rules (docs/specs/charges-economy.md):
* GameConstants: base maximum 30 (`BaseMaximumRage`), loss 300 per minute (`BaseRageLossPerMinute`, one Rage every 0.2 s), loss delay
  4000 ms (`BaseRageLossDelayMs`).
* KeywordPopups `Rage`: 1% more Attack damage per 1 Rage; the loss is paused for the delay upon gaining Rage or after taking damage;
  only one Hit every 0.5 seconds can cause you to gain Rage.
* Executable (static reading, build 27491293): the maximum is trunc((base + `maximum_rage` + `maximum_rage_+_while_wielding_axe` with an
  axe + ...) x 2 per doubling (`maximum_rage_is_doubled`, the Druidic Rage keystone)), function 0x27d5fe0 (the doublings read as one
  multiplicative factor); the base values are global fields 0x1cc, 0x1d0, 0x1d4, taken as the GameConstants rows; the loss per minute is
  max(0, trunc(base x (100 + `virtual_rage_decay_speed_+%`) / 100)), 0 with `no_inherent_rage_loss`, function 0x27d6f10; the delay is
  max(0, trunc((base + `rage_loss_delay_ms_+`) x 100 / (100 + `rage_loss_delay_recovery_rate_+%`))), function 0x27d6b00; the Rage that
  per-Rage effects use is trunc(Rage x max(0, (100 + `rage_effect_+%`) / 100)), 0 with the Druidic Rage keystone, function 0x27bdeb0,
  and `attack_damage_+%_final_from_rage` equals it (function 0x27be500).
* Rage per Hit: `base_gain_x_rage_on_hit` on any Hit, `gain_x_rage_on_attack_hit` on an Attack Hit, `gain_x_rage_on_melee_hit` on a
  Melee Hit (the sum the executable forms in function 0x27be0ea); the stat texts give the axe and main hand weapon ones.

Engine choices:
1. Events are Poisson streams. A Rage-granting Hit stream of r hits per second with a 0.5 s lockout after each gain gives r / (1 + 0.5 r)
   gains per second (a dead time that does not extend). Taking damage is the enemy hit stream of the uptime model (an upper bound).
2. The state is read at the events that reset the loss delay (gains and hits taken). Between two of them (an exponential gap) Rage stays
   for the delay, then one Rage is lost every 60 / loss per minute seconds, the first one a full interval after the delay.
3. A gain at the maximum is lost; "gain up to your maximum Rage" (chance per Hit gain) sets the maximum; "lose all Rage on reaching
   maximum" empties it on the gain that reaches the maximum.
4. The count is the time average over the gaps (exact for the chain above), solved as a float linear system.
5. Druidic Rage (keystone): its regeneration per Rage spent is not modelled; with it, Rage is reported and not weighted.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

SCHEMA = "combat.rage/1"
READER = "combat/rage.py (opt-in Rage model, score_uptime)"
MAX_RAGE = 1000  # engine guard on the state count, not a game value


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
        """The Rage per-Rage effects use (executable function 0x27bdeb0): trunc(k x max(0, (100 + effect) / 100))."""
        return math.trunc(k * max(0.0, (100 + self.effect_pct) / 100) + 1e-9)

    def more_pct(self, k):
        """The more Attack damage of k Rage, in percent (KeywordPopups `Rage`)."""
        return self.more_per_rage_pct * self.effective(k)

    def expected_multiplier(self):
        return sum(p * (100 + self.more_pct(k)) / 100 for k, p in enumerate(self.dist))

    def as_dict(self):
        from .uptime import sig
        return {"schema": SCHEMA, "maximum": self.maximum, "basis": self.basis, "gains_per_s": sig(self.gains_per_s),
                "rage_per_gain": self.rage_per_gain, "resets_per_s": sig(self.resets_per_s),
                "loss_per_minute": sig(self.loss_per_minute), "loss_delay_s": sig(self.delay_s), "effect_pct": self.effect_pct,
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


def distribution(maximum, gain_rate, gain, to_max, hit_rate, when_hit, loss_per_minute, delay_s, lose_all=False):
    """P(Rage = k), k in 0..maximum, under the engine choices of this module.

    gain_rate: Rage-granting Hit gains per second (after the lockout), each `gain` Rage (or the maximum with chance `to_max`).
    hit_rate: hits taken per second, each `when_hit` Rage. Both reset the loss delay."""
    m = maximum
    lam = gain_rate + hit_rate
    if m <= 0 or lam <= 0 or (gain <= 0 and to_max <= 0 and when_hit <= 0):
        return [1.0] + [0.0] * max(0, m)
    tau = 60.0 / loss_per_minute if loss_per_minute > 0 else None

    def after(level, add, full):
        if full:
            new = m
        else:
            new = min(m, level + add)
        if lose_all and add + (m if full else 0) > 0 and new >= m:
            return 0
        return new

    def decay(r):  # P(level after the gap = r - n) for n in 0..r: the losses in an exponential gap
        if tau is None or r == 0:
            return [0.0] * r + [1.0]
        out = [0.0] * (r + 1)
        reach = [math.exp(-lam * (delay_s + k * tau)) for k in range(r + 1)]  # P(at least k losses), k >= 1
        out[r] = 1.0 - reach[1] if r >= 1 else 1.0
        for k in range(1, r):
            out[r - k] = reach[k] - reach[k + 1]
        out[0] = reach[r]
        return out

    pg, ph = gain_rate / lam, hit_rate / lam
    rows = []
    for r in range(m + 1):
        row = [0.0] * (m + 1)
        for level, p in enumerate(decay(r)):
            if p <= 0:
                continue
            if pg:
                row[after(level, gain, True)] += p * pg * to_max
                row[after(level, gain, False)] += p * pg * (1 - to_max)
            if ph:
                row[after(level, when_hit, False)] += p * ph
        rows.append(row)
    a = [[rows[i][j] - (1.0 if i == j else 0.0) for j in range(m + 1)] for i in range(m + 1)]
    for i in range(m + 1):  # replace one balance equation by the normalisation
        a[i][m] = 1.0
    pi = _solve(a, [0.0] * m + [1.0])
    pi = [max(0.0, x) for x in pi]
    total = sum(pi)
    pi = [x / total for x in pi]
    # Time average: after a reset at level R the level stays R until the first loss, then falls one per interval to 0.
    out = [0.0] * (m + 1)
    for r, w in enumerate(pi):
        if w <= 0:
            continue
        if tau is None or r == 0:
            out[r] += w / lam
            continue
        first = math.exp(-lam * (delay_s + tau))
        out[r] += w * (1 - first) / lam
        for k in range(1, r):
            out[r - k] += w * math.exp(-lam * (delay_s + k * tau)) * (1 - math.exp(-lam * tau)) / lam
        out[0] += w * math.exp(-lam * (delay_s + r * tau)) / lam
    s = sum(out)
    return [x / s for x in out]


def state(stats, snapshot, hit_events_per_s, enemy_hits_per_s, attack, melee, axe):
    """The `RageState` of a build from its raw stats [(source, stat id, value)] and the event rates.

    hit_events_per_s: the skill's landed hits per second; enemy_hits_per_s: hits taken per second. attack, melee: the skill's types;
    axe: an axe is wielded (Weapon 1)."""
    rule = snapshot["rage"]
    roles = rule["stats"]
    base_max, inc_max, doubled, per_hit, when_hit, speed, delay_add, delay_speed, effect, to_max = rule["maximum"], 0, 0, 0, 0, 0, 0, 0, 0, 0
    no_loss = lose_all = druidic = False
    parts, notes = [("GameConstants.BaseMaximumRage", rule["maximum"])], []
    for source, stat, value in stats:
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
            if scope == "axe" and not axe:
                used = False
            else:
                inc_max += value
        elif role == "doubled":
            doubled += 1 if value else 0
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
            if druidic:
                doubled += 1
        if used:
            parts.append((source, stat, value))
    maximum = math.trunc((base_max + inc_max) * 2 ** doubled)
    maximum = max(0, min(maximum, MAX_RAGE))
    loss = 0.0 if no_loss else max(0, math.trunc(rule["loss_per_minute"] * (100 + speed) / 100))
    delay = max(0, math.trunc((rule["loss_delay_ms"] + delay_add) * 100 / (100 + delay_speed))) / 1000 if delay_speed > -100 else math.inf
    lockout = rule["hit_interval_s"]
    gain_rate = 0.0
    if (per_hit > 0 or to_max > 0) and hit_events_per_s > 0:
        gain_rate = hit_events_per_s / (1 + lockout * hit_events_per_s)
    hits_taken = enemy_hits_per_s or 0.0
    dist = distribution(maximum, gain_rate, per_hit, min(1.0, to_max / 100), hits_taken, when_hit, loss,
                        delay if math.isfinite(delay) else 1e12, lose_all)
    basis = "sources" if (gain_rate > 0 and (per_hit > 0 or to_max > 0)) or (hits_taken > 0 and when_hit > 0) else "no source"
    if druidic:
        notes.append("keystone_druidic_rage: No Rage effect and the Rage regeneration per Rage spent are not modelled; Rage is "
                     "reported, not weighted")
    out = RageState(maximum, dist, basis, gain_rate, per_hit, gain_rate + hits_taken, loss, delay, effect,
                    rule["more_attack_damage_pct"], parts, notes)
    out.druidic = druidic
    return out


# Coverage claims (scripts/coverage_map.py): the stats score_uptime reads as numbers that change the score through the Rage count.
MODELED = ("base_gain_x_rage_on_hit", "gain_x_rage_on_attack_hit", "gain_x_rage_on_melee_hit", "gain_x_rage_on_hit_with_axes",
           "gain_x_rage_when_hit", "maximum_rage", "maximum_rage_+_while_wielding_axe", "maximum_rage_is_doubled", "rage_decay_speed_+%",
           "no_inherent_rage_loss", "rage_loss_delay_ms_+", "rage_loss_delay_recovery_rate_+%", "rage_effect_+%",
           "gain_max_rage_on_rage_gain_from_hit_%_chance", "lose_all_rage_on_reaching_maximum_rage")
PARTIAL = {"local_gain_X_rage_on_hit": "an item-local stat: read from the main hand weapon (Weapon 1) only, for an Attack"}


def claims():
    return {s: READER for s in MODELED}


def partial_claims():
    return {s: (READER, why) for s, why in PARTIAL.items()}
