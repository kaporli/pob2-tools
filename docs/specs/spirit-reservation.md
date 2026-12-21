# Spirit, reservation and auras (#351, opt-in)

The Spirit pool a build has, what each persistent skill reserves (a skill, its level, its supports), the reservation efficiency, and a
legality verdict: reserved Spirit must not exceed the pool. Parent #80, #23. Builds on the buff layer of #320/#327
(`docs/specs/skill-buffs.md`). The hit model is unchanged: default results and pinned digests are the same.

Opt-in: `from_client(..., hashes={..., "spirit": DIGEST})` (snapshot `catalog.spirit_reservation/1`). The rule id gains `+spirit` and the pins a
`spirit` entry only then. `Build.reservations` is a tuple of `combat.spirit.Reserve(effect, level, supports, socketed)`; the skills of
`Build.buffs` that reserve Spirit in the client are charged too (the others are listed as reserving nothing). A build with reservations and no
snapshot is refused. `Score.spirit` (left out of `as_dict` when None) carries the pool, its terms, every skill's steps and the verdict. A
build that reserves more than its pool is refused with the totals and the skills.

## What is client data

| Item | Source |
|---|---|
| Spirit a skill reserves, at each gem level | `GrantedEffectsPerLevel.Reservation` (139 granted effects have a non-zero value; most are the same at every level, the Summon Skeletal skills grow with level) |
| Spirit a support adds to the skill it supports (Clarity, Vitality, Precision and others) | the same column on the support's rows |
| Reservation multiplier of a support (Dialla's Desire 90, Ambush 120, Durability 110, Curse Effect 140...) | `GrantedEffectsPerLevel.ReservationMultiplier` (percent, 100 when unchanged) |
| Skills that reserve through a stat | stat sets: `base_spirit_reservation` (Dominating Aura -30, Summon Ancestral Warrior 60), `blasphemy_base_spirit_reservation_per_socketed_curse` (60), `enduring_legacy_base_spirit_reservation_per_socketed_banner` (60), `skill_no_cost_or_reservation`, `skill_reserves_life_instead_of_spirit` |
| Which supports fit a skill | the support's `AllowedActiveSkillTypes` and `ExcludedActiveSkillTypes` against the skill's `ActiveSkillTypes` (the support catalog's reader) |
| Spirit of a base item | `ItemSpirit` (the sixteen sceptre bases, 100) |
| Spirit from the campaign | the campaign reward rows (`catalog.campaign_rewards`, `class_base.reward_rows`): 100 with all of them |
| Spirit from passives and gear | the stat ids `base_spirit`, `base_spirit_from_equipment`, `spirit_+%`, `local_spirit_+%` of the allocated nodes and worn mods |
| Efficiency is a divisor | `KeywordPopups` `Efficiency`: 50% increased leaves 67% of the base, 100% leaves 50%. Parsed and checked against the divisor of the executable; a snapshot that disagrees is refused |
| The formula | the executable (below) |

Searched and not found: a base Spirit per level or per class (no column with Spirit in `Characters` or any class table; the pool function reads no
level or class term besides the soul core stat `spirit_+_per_2_levels`, listed unread). The pool of a new character is therefore 0 plus the campaign rewards.

## The formula (client executable, build 27491293)

Read by static analysis (method in `docs/specs/client-executable.md`; addresses in `catalog.client_executable.RESERVATION`). Integer steps
truncate toward zero; the last step rounds half away from zero (adds or subtracts 0.5, truncates) and is clamped at 0.

```
base      = trunc((Reservation of the skill's level + base_spirit_reservation + additional_base_spirit_reservation)
                  x combined_support_reservation_multiplier_permyriad / 10000)             function 0x27d1280
base     += trunc(base x reservation_+% / 100)
base     += trunc(base x reservation_+%_final / 100)
divisor   = (100 + reservation_efficiency_+% + spirit_reservation_efficiency_+%) x (100 + combined_reservation_efficiency_+%_final) / 100
reserved  = max(0, round_half_away(base x 100 / divisor))                                 function 0x27d4b20 (a divisor of 0 or less reserves all)
pool      = round_half_away(base Spirit x (100 + sum of spirit_+%) / 100)                  function 0x27f4340, no minimum
```

`reservation_efficiency_+%` of a skill is its base stat plus the stats of the kinds the skill is, each behind the client's own flag stat
(function 0x27691b0): `skill_is_aura_skill`, `skill_is_herald_skill`, `skill_is_meta`, `skill_creates_minions` (else the non-minion stat),
`skill_creates_companions`, skeleton, undead and remnant skills. Base Spirit adds `base_spirit`, `base_spirit_from_equipment` (none with
`cannot_gain_spirit_from_equipment`), the Spirit of the base items, and the Strength, Dexterity or Intelligence terms at 200.

## Model choices (for #135)

1. **Supports.** The multipliers multiply; the product is kept in permyriad and cut after the fourth decimal (the client stat is an integer; the
   executable does not show how it forms it). A support's own Reservation is added to the skill's before the multiplier, as the client's base stat
   sums them.
2. **`_final` stats** (`reservation_+%_final`, `combined_reservation_efficiency_+%_final`) multiply across sources and the combined percent is
   cut toward zero to a whole number: the client code takes one integer.
3. **Efficiency kinds.** The flag stats are set in code, not in data. A skill has the flag of the skill type of the same name
   (`catalog.spirit_reservation.FLAG_TYPES`: Aura, Herald, Meta, CreatesMinion, Companion, CreatesSkeletonMinion, CreatesUndeadMinion,
   GeneratesRemnants).
4. **Local Spirit of a base item** (a sceptre) rounds half away from zero per item; the function that applies `local_spirit_+%` is not in the
   code read.
5. **One weapon set.** The client lets weapon sets differ (the Spirit popup). A build declares one loadout: every worn item counts.
6. **No minimum.** The pool can be 0 (the client function has no clamp; the pool of a negative base is 0). The defence model keeps its own
   minimum of 1 and is not changed.
7. **Per socketed skills.** Blasphemy and Enduring Legacy reserve per socketed Curse or Banner; the count is a declared input (`Reserve.socketed`).
8. **Refused, not guessed:** a skill or support that reserves Life instead of Spirit (Atzir's Communion), a support that does not fit the
   skill, a level the client does not have, a skill the snapshot does not list as reserving.

## Result

`combat.spirit.pool(snapshot, raw stats, reward rows, items, attributes)` gives `{pool, base, increase_percent, terms, unread}`;
`resolve(snapshot, reservations, raw stats, pool)` gives `{pool, reserved, free, legal, skills}` (per skill: types, steps, support terms,
efficiency stats, the base after modifiers, the reserved amount). `ClientScorer._spirit` reads the stats of the nodes and worn mods
(`mana_model.raw_stats`), the reward rows and the defence attributes, and refuses an illegal build.

## Auras through the buff layer

Every one of the 339 buff skills of the client (23 of them of type Aura) goes through `combat.buffs.resolve` at its highest level
(`scripts/check_spirit_score.py`, `docs/evidence/spirit-reservation/real-score.json`): 1316 statements, 18 read as hit rows, the rest listed with
the reason (675 are not buff statements, 602 have no client text, 9 are not a sentence shape the grammar reads, 4 have no consumer, 4 are enemy
resistance effects the buff layer does not model, 3 have an open subject). The aura effect families are the buff layer's: `aura_effect_+%` scales an
Aura or Banner row, `curse_effect_+%` a Curse, `support_buffed_heralds_buff_effect_+%_final` and `remnant_effect_+%` the others; reservation is
independent of them. 85 of the buff skills reserve Spirit in the client; those are charged when kept up through `Build.buffs`.

## Oracle

PoB 0.26.0 at 2e216b1 (oracle only; `scripts/check_spirit_pob.py`, `docs/evidence/spirit-reservation/`). 23 of 23 compared rows agree on Spirit and
reserved Spirit (1 engine-only row, Dominating Aura, which PoB does not have): the base reservation of Withering Presence and Herald of Ice,
pool terms (flat, increased, both, equipment), efficiency (all skills, Spirit only, an odd 7 percent, by kind on and off the skill's kind, a
"more" efficiency), increased reservation, the three together, and the supports Dialla's Desire, Clarity, Vitality, Atmospheric Mana, Ambush (alone
and with Dialla, 0.9 x 1.2) and Clarity with Dialla and efficiency. PoB gives the pool a minimum of 1 and the engine does not (rows start at 100).

## What remains

* Minion and Meta reservations need inputs the build does not declare (how many minions are free, spectre costs, companion Spirit); listed in the
  report notes, not scored. Summon skills reserve through `Build.reservations` like any skill.
* Spirit from body armour (evasion and energy shield per Spirit), from life, per charm slot, per level (soul cores), per idol and with 100 Tribute
  is named by the client and listed unread in `Score.spirit["pool_unread"]`. Weapon sets with different Spirit are not modelled.
* Gem quality that raises Spirit reservation efficiency (`base_spirit_reservation_efficiency_+%` on the gem's quality) is not read.
* The effects of auras on the player's defences, regeneration, movement speed and enemy thresholds (the statements listed unread above) need
  consumers in the defence and survival models; the buff layer reads their text but the scorer does not use those rows.
* Reservation of Life and Mana (Atzir's Communion, Blood Magic style stats) is refused.
