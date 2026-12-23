# Leech, regeneration and recovery (#354, opt-in)

Parent #80, #23; coverage package #324 ("leech, regeneration and recovery"). With `ClientScorer(..., leech=<catalog.leech/2 snapshot>)` (or
`from_client(..., hashes={..., "leech": H})`) a score gains `survival["recovery"]`: the leech, regeneration, recovery on hit and recovery on kill
of the build, and the survival verdict becomes a timeline that uses them. Without the snapshot nothing changes: `score()`, every pinned digest and
the rule id are as before. Rule id with it: `client-score/1+leech`. Code: `catalog/leech.py` (snapshot), `combat/leech.py` (model),
`evaluation/client_score.py` (`_leech`, the survival block). Evidence: `docs/evidence/leech/`. Tests: `tests/unit/test_leech.py`.
The existing `combat/recovery_model.py` and the leech part of `combat/mana_model.py` are not changed; the new model reads the stats by id from
the nodes and worn items and does not use the stat lexicon. A `catalog.leech/1` snapshot still loads: it lacks the leech of a vampiric strike, so a build
with one is refused.

## What is client data

| Item | Source |
|---|---|
| Leech recovers a share of the damage a Hit dealt over one second; only one instance per resource recovers at a time; it is removed when the pool is full | KeywordPopups `LifeLeech`, `ManaLeech`, `EnergyShieldLeech`, `Leech` (parsed; a change in the wording refuses the snapshot) |
| A hit above 40,000 total damage counts as 40,000, the type ratios kept | same popups; GameConstants `EffectiveMaxDamageForLeech` 40000 (parsed value must equal the constant) |
| Monsters have a Leech Resistance that grows with level; it reduces how much you recover | popups; DefaultMonsterStats `LeechResistance` and `RareUniqueLeechResistance` per level (permyriad: level 60 is 7336, level 82 is 9316) |
| Energy Shield recharge: 12.5 percent of the maximum per second after a 4 second delay | ESRecharge popup; Character.ot `energy_shield_recharge_rate_per_minute_%` 750; GameConstants `BaseShieldRegenCooldownTimeMs` 4000 (all three must agree) |
| Mana regeneration: Character.ot `character_inherent_mana_regeneration_rate_per_minute_%` 240 (4 percent of the maximum per second) | Character.ot |
| The leech and regeneration stat ids and their texts (63 ids) | `Stats`, `stat_descriptions.csd` |
| Life leech of a vampirically boosted strike | GameConstants `VampiricStrikePhysicalAttackDamageLeechedAsLifePermyriad` |

## The client's own calculation (static analysis, build 27491293, #388)

| Rule | Function |
|---|---|
| One permyriad number per damage type and hand: (100 + increases) x sum / 100, cut to a whole number | Life 0x2719b50, 0x2719ec0, 0x271a220, 0x271a580, 0x271a8e0; Mana 0x271ba70, 0x271bfb0, 0x271c380 |
| The local stat of a weapon counts for that hand only | 0x2719aa0, 0x271b740 |
| Increases of every leech, and those of one resource, in one sum | 0x27191d0 |
| Vaal Pact joins the increases of amount and of speed, each as one whole percent | 0x2719670, 0x2791810 |
| Life leech given to Energy Shield takes no Life-only increase and no Vaal Pact | 0x271ae90, 0x271b070, 0x271b250, 0x271b430 |
| Spell leech | 0x271ab80, 0x271cc10 |
| Life leech per spell cast, a whole amount of maximum Life | 0x271cd00, 0x271ced0 |
| A vampiric boost needs a Strike skill | 0x1d7e490 |

## What the client does not state (searched in the data dump and the executable)

* A maximum leech rate: no constant, no stat, no popup text. The only limit is the single instance. The executable's leech code is the
  aggregate stat `total_*_recovery_per_minute_from_leech` = `base_recovery_per_minute_from_*_leech` x (100 + recovery rate) / 100 x (100 + final) / 100 and a per-frame tick
  that applies it; the instances live outside the client. Searched: `Stats.jsonl`, `GameConstants`, `KeywordPopups`, string and constant scans, the
  registrars of the leech stats (calcs at RVA 0x26524a0, 0x2655860, 0x26574f0, 0x2791570, 0x2719320, 0x277cbb0, tick 0x21ebcc0).
* The duration (one second is popup text only), the speed rule (leech rate +% shortens it), what a second hit does while an instance runs, how the
  monster resistance is applied to the amount (nothing in the executable reads `resist_life_leech_permyriad`), where the 40,000 cap is applied
  (the loaded global has no reader), the removal at full pool (only the flag stat `base_life_leech_does_not_stop_at_full_life` (derived into `life_leech_does_not_stop_at_full_life`) is registered). Unresolved,
  searched: dump + exe. The executable shows Vaal Pact as 33 percent of the rate (a multiplier) and 50 percent more amount.

## Model choices (the engine's; list for #135)

1. Damage of a hit = its damage after the enemy's mitigation. The popup says "Hits that deal more than 40,000 total damage", so the cap applies per hit: the
   normal hit and the critical hit are capped apart and the leech is their expected value. The score derives the critical hit as the normal hit times the crit
   multiplier (the enemy's mitigation of the larger hit is not redone). The cap is not applied to each roll of the damage range.
2. Leech per hit = sum of damage by type x the client's permyriad number of the type x (1 - resistance / 10000). Resistance by enemy level (and Rare or Unique
   column by rarity; the two columns are equal at every level of the dump, so the pairing of rarities to columns is unverified and moot, and whether Rare and
   Unique monsters add resistance (the executable has a stat for it) is unverified and not applied), from the scenario or the build's `enemy_level` and `rarity`; a score without a level is refused (`leech: ...`).
3. Shares by type (the table above). Life: physical leech is the sum of the physical, any-damage, per Rage, vampiric and local stats. Fire, cold and lightning get
   the any-damage stat, or without one that sum when an "also recovers based on" stat names them; chaos gets the sum with its stat, else the any-damage stat.
   "Chaos instead of physical" takes physical away. Mana: elemental damage gets the sum with "instead of physical" (physical and chaos then get nothing), "other
   damage types" or its own "also" stat. Spell leech: every type. A sum that is not whole (a condition weighted by its uptime) is read between the two whole numbers.
   Attack stats need an Attack skill, spell stats a non-attack skill. A weapon's local stat counts when the weapon is the striking hand (Weapon 1, or the
   hand of `Build.hands`). With several hands each is reported at the cycle's uses with its own hit and local stats, and the report is their mean: a hand
   strikes once per cycle, which is its part of the time (`probe["hands"]`, #424) times its own rate.
4. Duration = 1 s / (1 + increased speed); at least 1/100 of the rate. Instances = duration x landed hits per second (expected simultaneous
   instances). Over-time rate = amount / duration x min(instances, 1) x recovery rate; the maximum rate is amount / duration. The expected hit is used whatever the
   number of instances (no "strongest of several" roll).
5. Instant share: the stat percent, 1 for the weapon's instant stat, and for "instant on critical" the part of the rest that critical hits leech. Instant leech has no recovery rate
   factor and is recovered at the hit rate.
6. Recovery rate (Life, Mana, Energy Shield) multiplies leech over time and regeneration, not instant leech, on hit or on kill. Mind Over Matter halves Mana recovery.
7. Regeneration: Life = (flat / 60 + maximum x percent per minute / 6000) x (1 + regeneration and recovery increases); Mana = (maximum x client rate / 6000 +
   flat / 60) x the same; Energy Shield recharge = maximum x client rate / 6000 x (1 + recharge increases + recovery increases), one sum (executable 0x2656f70), after a delay of
   (client delay - sooner) / (1 + faster start). Nothing is rounded (the existing recovery and mana models round to 0.1).
8. On hit: a flat amount per landed hit. On kill: flat, per level and percent of maximum, times `Scenario.kill_rate` (declared; no client value). Average rates, not paced.
9. Convert: life leech converted to energy shield leech moves its amount, speed and instants to Energy Shield (recovery rate of Energy Shield applies), with only
   the increases of every leech and of Energy Shield leech.
10. Timeline (`combat.leech.survives`): the hit loop of the flask timeline with Life, Mana (when Mind Over Matter takes damage first) and Energy Shield inflow as
    constant rates, and the recharge starting `delay` after the last hit that took Energy Shield or Life. Used only when some rate is not 0 (with none the
    hits-to-die answer stands). With no recovery every timeline (leech, flasks, sustain, damage over time) answers as the search, at any hit
    rate and pool, and so does a rate near 0 (`combat.window`): the part of the killing hit no pool could take comes off the interval before
    it, as in the search, and where the batched search counts another time to death than whole hits do (chaos on Energy Shield, a Mana share),
    recovery adds only the seconds it moves the timeline's own death. The hit that ends the timeline meets the recovery (and the damage over time) up to its
    landing, also after the window, so the time of death does not depend on the window; the pools reported are those at its end. `died_at_s` is when the killing hit lands, at most the end. Flask recovery (#332) is added to the Life and Mana rates when both are on. Leech counts as an average inflow although it
    needs hits.
11. Vaal Pact (`keystone_vaal_pact`) from its client text (KeywordPopups `VaalPact`, parsed): Life leech amount x 1.5, Life leech speed x 0.33 (the executable's
    multiplier for "67% less quickly"), Life regeneration, Life on hit and Life on kill are 0 ("Cannot Recover Life other than from Leech"). Not being removed at
    full Life changes nothing here. `cannot_leech_or_regenerate_mana` ("Cannot Leech or Regenerate Mana") also sets Mana regeneration to 0.
12. Sustain: with `mana=True` too, `survival["recovery"]["mana_sustain"]` compares the Mana per second of this model (regeneration, leech, on hit, on kill)
    with the skill's Mana cost per second of the mana model. `life_sustain` and `energy_shield_sustain` do the same for a skill that pays those pools, and the
    timeline takes that cost (`combat/paid_pools.py`, [skill timing](skill-timing.md#life-and-energy-shield-paid)).

## Reading

The model reads the stat ids of `catalog.leech.VOCAB` from the allocated nodes and the worn items' mods (`mana_model.raw_stats`): leech by damage type and
scope, amount and speed increases, also/instead types, instant (percent, weapon, on critical), cannot leech, conversion, flat recovery per hit (attack,
spell, weapon-local), flat, per level and percent recovery per kill, Life and Mana regeneration (flat, percent, increases, recovery), Energy Shield
recharge rate, delay and "sooner", no regeneration. Stats the client names that need a state or a pool nothing here models are `UNMODELLED` and listed
in `survival["recovery"]["unread"]`. Not read: jewels and socketables, base implicits, skill and support stats of the same ids, conditional stats (while
stationary, per rage, recently, on block), thorns, recoup (see `defence_taken`), flasks (see `flasks`), ward, remnants, life recharge like Energy Shield.

## Parity

`scripts/check_leech_pob.py` runs PoB 0.26.0 (2e216b1, `runs/p12-dev`) through `Pob2Engine` on 28 variants (a spell and an attack; Life and Mana leech,
amount and speed increases, instant, the damage cap, three enemy levels, local weapon leech, instant weapon leech, also and instead types, on hit,
regeneration, recovery rate, Energy Shield recharge and delay) and compares the engine on PoB's own hit. 21 agree to 1e-6 relative; 7 differ by a rule the
client does not state (the strongest roll of several instances; PoB capping the lowest and the highest roll apart, where the type ratios differ, 0.005 percent here). PoB rounds Life, Mana and
Energy Shield per second to 0.1; the engine does not. See `docs/evidence/leech/README.md`.

## Coverage

`coverage_map.leech_claims()` returns the stats the model reads for every build as modeled (increases, regeneration, recharge, switches, conversion). A stat of
attacks or of spells is partial, "scored for n of m", until the score takes every such skill (`skill_kinds`, "Attack" counted from the same record). Partial too:
a declared kill rate or Rage, and what moves Mana alone. Skill and support stats and the Vaal Pact
keystone are not claimed here. Before and after on the same cache:
see `docs/evidence/COVERAGE-MAP/README.md`.

## What remains

The `+sustain` opt-in (`docs/specs/sustain.md`) reads leech overflow and excess to Energy Shield, the delay override, jewels and socketables as sources,
conditional leech and regeneration stats and Life Recharge, on top of this model. Without it these stay out: leech overflow and excess to Energy Shield, the delay override, jewels and socketables as sources, conditional leech and regeneration stats, bleeding and
ignite conditions, vampiric strikes, leech per cast, leech from thorns and minions, a paced (instance by instance) leech and a hit-by-hit timeline of the player's own hits, life recharge,
ward, the real monster rarity rule for Leech Resistance and what a second hit does while an instance runs (a client rule, if any, is not in the client).
