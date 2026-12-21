# Spirit, reservation and auras (#351, opt-in)

The Spirit pool a build has, what each persistent skill reserves (a skill, its level, its supports), the reservation efficiency, and a
legality verdict: reserved Spirit must not exceed the pool. Parent #80, #23. Builds on the buff layer of #320/#327
(`docs/specs/skill-buffs.md`). The hit model is unchanged: default results and pinned digests are the same.

Opt-in: `from_client(..., hashes={..., "spirit": DIGEST})` (snapshot `catalog.spirit_reservation/2`; /1 before the Life chain was decoded in #351 part 2). The rule id gains `+spirit` and the pins a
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
truncate toward zero; the last steps are float32 (`combat.spirit.f32`) and round half away from zero (add 0.5, or -0.5 below zero, in float32,
then truncate), clamped at 0. The engine does the float steps in float32 as the client does (a Fraction would round differently at some
boundaries, for example a base above 2^24).

```
base      = trunc((Reservation of the skill's level + base_spirit_reservation + additional_base_spirit_reservation)
                  x combined_support_reservation_multiplier_permyriad / 10000)             function 0x27d1280
  totem   : with keystone_ancestral_bond on a skill that summons totems the base is round(7500 / (100 + totem_reservation_efficiency_+%))
            in float32 (0x7fffffff when the divisor is not positive) in place of the first bracket, then the multiplier as above.
            The keystone text says "Totems reserve 75 Spirit each": 7500 / 100. The constant is 7500, read as a float immediate.
base     += trunc(base x reservation_+% / 100)
base     += trunc(base x reservation_+%_final / 100)
divisor   = f32(100 + spirit_reservation_efficiency_+% + reservation_efficiency_+%) x max((100 + combined_reservation_efficiency_+%_final) / 100, 0)
reserved  = max(0, round_half_away(f32(base) x 100 / divisor))                            function 0x27d4b20 (a divisor of 0 or less reserves all)
pool      = round_half_away(f32(base Spirit) x max((100 + increases) / 100, 0) x max((100 + vivisection final) / 100, 0)
                            x (0.5 with keystone_lord_of_the_wilds))                       function 0x27f4340, no minimum
```

`reservation_efficiency_+%` of a skill is its base stat plus the stats of the kinds the skill is, each behind the client's own flag stat
(function 0x27691b0): `skill_is_aura_skill`, `skill_is_herald_skill`, `skill_is_meta`, `skill_creates_minions` (else the non-minion stat),
`skill_creates_companions`, skeleton, undead and remnant skills. The max with 0 is function 0x1c1b70.

Base Spirit (function 0x27f4a24, the sum is clamped at 0 there, so the pool has no negative base; no other clamp is in the pool code):
`base_spirit`, the campaign rewards, `virtual_base_spirit_from_equipment` (`base_spirit_from_equipment` and `base_spirit_per_socketed_idol` times the
idols; none with `cannot_gain_spirit_from_equipment`), the Spirit of the base items (`ItemSpirit`) with their local terms, maximum Life divided by X
(`ascendancy_beidats_will_spirit_+_per_X_maximum_life`, `unique_prism_guardian_spirit_+_per_X_maximum_life`; integer divide), the base Energy Shield and
Evasion of the body armour divided by X, the Strength, Dexterity or Intelligence terms at 200, `spirit_+_per_empty_charm_slot` times the empty charm
slots, and `spirit_+_per_2_levels` times the level over 2 (truncated). Then the conversion `round(before + Life x max(max_life_%_as_spirit / 100, 0))`
(function 0x27f47a0). The increases are `spirit_+%`, `spirit_+%_per_equipped_corrupted_item` per corrupted item, and the tribute and unique jewel terms.
`spirit_does_not_exist` (UniqueRemoveSpirit1) gives 0; `local_cannot_give_spirit` (UniqueNoLocalSpirit1) takes the item's own Spirit away.

## Model choices (for #135)

1. **Supports.** The multipliers multiply; the product is kept in permyriad and cut after the fourth decimal (the client stat is an integer; the
   executable does not show how it forms it). A support's own Reservation is added to the skill's before the multiplier.
2. **`_final` stats** (`reservation_+%_final`, `combined_reservation_efficiency_+%_final`, `vivisection_spirit_+%_final`) multiply across sources and
   the combined percent is cut toward zero to a whole number: the client code takes one integer.
3. **Efficiency kinds and totems.** The flag stats (`skill_is_aura_skill`, ..., `skill_summons_totems`) are set in code, not in data. A skill has the
   flag of the skill type of the same name (`catalog.spirit_reservation.FLAG_TYPES`, `TOTEM_TYPE`).
4. **Local Spirit of a base item** rounds half away from zero per item; the function that applies `local_spirit_+%` is not in the code read.
   `body_armour_grants_spirit_+%` ("Body Armour grants X% increased Spirit") scales the Spirit the worn body armour gives (its base item and its Spirit
   mods), rounded the same way; the function that applies it was not found. Per socket Spirit (`local_spirit_+_per_rune_or_soul_core`) counts the
   item's `soul_cores` and `runes`, and joins the item's local Spirit before the local increase.
5. **One weapon set.** The client lets weapon sets differ (the Spirit popup). A build declares one loadout: every worn item counts.
6. **Clamp.** The client clamps the base at 0 (cmovg in 0x27f4a24); the engine adds no other clamp (the increase factors are clamped at 0 as
   in the client, so the result is not negative).
7. **Life instead of Spirit.** A skill with `skill_reserves_life_instead_of_spirit` reserves no Spirit (client). Its Life reservation is the
   executable's function 0x27d5550, decoded in #351 (`docs/specs/aura-effects.md`): the permyriad per Spirit times the base after the support
   multiplier, one truncation of the Life and generic increases, the Life final then the generic final, the generic and Life efficiency only (no
   Spirit efficiency); reported as a percent of maximum Life and refused above 100. With `+auras` the reserved Life (the client's ceiling) leaves the
   hits-to-die pool.
8. **Minions.** `MultipleReservation` skills reserve per minion beyond `first_X_minions_have_0_base_spirit_reservation` (Skeletal Warriors: 2). The
   count of minions is `combat.minions.summon(...).initial` (minions per use) when the scorer has the minion data (`hashes={"minions": ...}`), else
   `Reserve.minions` declared, else the build is refused. The per-minion amount is the skill's reservation through the steps above.
   Why initial: the client gives the limit and the per-use count but not how many the player keeps alive.
9. **Meta skills.** `combat.spirit.from_plan(snapshot, plan)` makes the `Reserve` of a meta gem from its `combat.triggers.Plan` (the meta gem at its
   level, the energy supports the plan read, its hidden support), so the reservation uses the supports the trigger model already holds. Meta skills
   reserve their level's amount; the spells socketed in them do not reserve.
10. **Maximum Life** in the Life terms and the conversion is the build's maximum Life; the body armour's Energy Shield and Evasion are the base item's
    (the client stat names the base value; local modifiers are not added). Empty charm slots are the charm slot stats of the build (capped by the
    client limit of the flask model) less the charms worn (`Build.flasks`).
11. **Declared inputs** (`Build.spirit_inputs`): tribute, idols socketed and stackable unique jewels. A stat that needs one of them without a
    declaration is listed in `Score.spirit["pool_unread"]`.
12. **Refused, not guessed:** a support that does not fit the skill, a level the client does not have, a skill the snapshot does not list as reserving,
    a minion skill with no count.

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
and with Dialla, 0.9 x 1.2) and Clarity with Dialla and efficiency. PoB gives the pool a minimum of 1 and the engine does not (rows start at 100). The totem branch, the Life reservation, the minion count, the pool
terms of choice 4 and the float32 steps have unit tests on synthetic tables and no PoB row (PoB's rows for them differ in structure or are absent).

## What remains

* Companion Spirit and Spectre costs per monster variety: not in the client data (searched, `docs/specs/aura-effects.md`).
* `spirit_+_per_2_levels` is a soul core stat: it needs the socketables snapshot to appear in the raw stats of an item.
* Gem quality: read with `+auras` (`Reserve.quality`, `GrantedEffectQualityStats`); the Thaumaturgy alternative quality stats are not.
* Weapon sets with different Spirit are not modelled: the client keeps one pool per set and the server sets what each holds (`docs/specs/aura-effects.md`).
* Defences and regeneration of auras: read with `+auras` (`docs/specs/aura-effects.md`); movement speed and enemy thresholds remain.
* Mana reservation: no skill in the client holds a Mana reservation base (`docs/specs/aura-effects.md`).
* Decoded in #351 and read: `reservation_efficiency_-2%_per_1`, `unique_spirit_reservations_are_halved`,
  `tactician_spirit_reservation_+%_final_for_permanent_buffs`, `buff_skills_spirit_reservation_efficiency_+%_per_100_maximum_life`,
  `base_life_reservation_efficiency_+%`.
