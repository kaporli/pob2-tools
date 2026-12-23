# Charge-consuming skills under a stated charge assumption (#298, opt-in)

The timed replay refuses a skill with the client skill type `ConsumesCharges` (Flicker Strike, and 54 others). With an explicit
`ChargeMethod` it models Flicker Strike. Nothing changes without the opt-in: every default result and pinned digest is the same.

## What is client data and what is an assumption

| Item | Source |
|---|---|
| Which skills consume charges, and which charge type | `ActiveSkillTypes` of the active skill (`ConsumesCharges`, `SkillConsumesPowerChargesOnUse`), read by `catalog/skill_charges.py` |
| Additional strikes per charge: 2 | stat set constant `flicker_strike_additional_flickers_from_power_charges` of `FlickerStrikePlayer` |
| Attack speed of the additional strikes: 185 percent more | stat set constant `flicker_strike_repeat_attack_speed_+%_final` |
| Meaning of both | client text in `skill_stat_descriptions.csd`, kept in the snapshot (`flicker_wording`): "Teleports and Strikes {0} additional times per Power Charge, with {1}% more Attack Speed" |
| Mana cost, attack time, no cooldown, no stored uses | the existing cost and timing snapshots (level rows of `GrantedEffectsPerLevel`; Flicker Strike has `Cooldown` 0 and `StoredUses` 0) |
| Damage of one strike | the existing hit model (base multiplier, weapon, nodes, items) |
| Base maximum of each charge type (3) | `Character.ot`, recorded in the snapshot as `character_maxima`; reported, never used as a gate |
| **Charges present on every use** | **assumption, stated by the caller**: `ChargeMethod(method, charges)` |

A count above 100 is refused (engine guard, a sanity bound). A count above the client base maximum of the type is accepted and
noted in `Score.charges` and in the workload `not_modeled`: the build must raise the maximum, and the engine does not check it.
`workloads.BuildInputs.from_score` refuses area mode for a charged build (all strikes hit the cast target, so area mode would apply the
whole use to every target). The `charges:` note and `charge_assumption` say the result is not a `p09-flicker-v2` result.

Not read from the client, and not needed under the assumption: charge generation, charge duration, the build's maximum. The count is
the caller's (the accepted method sets the build's maximum, from the build's own sources). The `method` string is a label of the
protocol the caller follows (for P09 `pob-community-v2`, `docs/decisions/D07-flicker-strike-objective.md`); the engine records it
and does not interpret it.

Skills that consume Frenzy Charges score with `open_skills` and the same `ChargeMethod` (docs/specs/open-skills.md): one hit per use, without what
the charges add to the skill.

## Opt-in

```python
from pob2opt.combat.charges import ChargeMethod
scorer = client_score.from_client(install, tools, {**hashes, "charges": CHARGES_HASH})   # catalog.skill_charges/1, pinned
score = scorer.score(Build(..., skill="FlickerStrikePlayer", charges=ChargeMethod("pob-community-v2", 5)), enemy)
inputs = workloads.BuildInputs.from_score(score, geometry, "contact")                       # carries score.charges
workloads.run(wl, inputs, data, rules)   # result["build"]["charge_assumption"], and a "charges:" line in not_modeled
```

Lower layers: `TimedReplay.enable_charges(snapshot)` and `DamageReplay.enable_charges(snapshot)`, then `HitRequest(charges=...)`.
Hash a fresh capture with `python -m pob2opt.catalog.skill_charges --install ... --tools ...` (Steam build 27491293:
`e0faffe6fe6e30f8fe1110fac2c464bd354f27601da1e3c634ea00fa09f19c9a`).

Refusals (each names its reason): a `ConsumesCharges` skill without a method ("pass an explicit charge method"); a method on a skill
that consumes no charges; a method without the charges snapshot; a skill whose charge types are not Power (Power together with RequiresCharges is accepted) or a skill whose client constants
do not state strikes per charge (the other 54 skills); secondary hits on the action; a `counts` entry for `per Power Charge`
that differs from the method; the `mana` report together with a method.

## Model (choices for #135)

For n charges: strikes = 1 + 2n. One action per use. The first strike takes the action time the timed replay resolves (weapon attack
time and the skill's attack speed multiplier). Each additional strike takes that time divided by 2.85. Time of a use =
ceil(first x (285 + 100 x (strikes - 1)) / 285) microseconds. Damage of a use = strikes x the damage of one strike. The score's
`rate` is uses per second of that whole action, `dps` = damage per use x rate, `average_hit` stays per strike, `damage` is per use.
Mana is paid once per use. Choices:

1. All charges are consumed on each use (the client skill type says the skill consumes Power Charges on use; it states no other count).
2. Every strike lands on the cast target. The client text sends the additional strikes to nearby enemies; the single-target reading
   matches the benchmark's one target and understates a clear.
3. `per Power Charge` rows count the assumed charges: the scorer sets `counts["per Power Charge"]` to the method's count (and refuses
   a different caller count). The same count feeds the defences.
4. The Charged Staff buff, charge generation and expiry are not modelled. The method label does not extend the D07 method beyond its
   scope: a workload result under it is a model-tier reading, not a result of `p09-flicker-v2` (whose protocol limits
   `pob-community-v2` to `flicker_sustained_v1`) until the owner amends the protocol.
5. Score rule id gains `+charges`. `Score.charges` (method, charges, strikes, constants used, damage per strike, client base maximum)
   is left out of `as_dict` when None, so default digests are unchanged.

## Oracle

PoB 0.26.0 (2e216b1) as test oracle only (`scripts/p09_charge_oracle.py`, `scripts/check_charge_skills.py`). Plain builds, bare enemy,
0 to 5 charges: strikes per use, strike damage, strikes per second, use rate, damage per use and DPS agree (24 of 24 rows). PoB rounds
the averaged speed bonus of the additional strikes to a whole percent; the engine does not, so Speed differs by up to 0.23 percent.
Damage agrees within the oracle's integer rounding of the stored hit ends. Evidence: `docs/evidence/P09-CHARGES/README.md`.
