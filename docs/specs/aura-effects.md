# Aura and buff effects beyond the hit (#351, opt-in)

What auras, heralds and persistent buffs do once reserved: the rows the buff layer reads (`docs/specs/skill-buffs.md`) reach the defences
and the recovery model, the effect of buffs on you scales them, the Presence radius of the build replaces the base radius in the presence
condition, and reserved Life leaves the hits-to-die pool. The reservation steps the executable gives for Life, gem quality and the other
reservation terms are in `combat.spirit` (`docs/specs/spirit-reservation.md`). Parent #80, #23.

Opt-in: `from_client(..., hashes={..., "auras": DIGEST})` (snapshot `catalog.aura_effects/2`). The rule id gains `+auras` and the pins an
`auras` entry only then. `Score.auras` (left out of `as_dict` when None) reports the Presence radius, the effect on self, every route and the
unreserved Life. Default results and the `+buffs` and `+spirit` results of a build without these inputs are unchanged.

## What is client data

| Item | Source |
|---|---|
| A buff statement and its row | the buff layer: the skill's stat text ("[Aura] grants {0:+d}% to [Fire] Resistance"), read by the grammar of passives |
| The stat a buff grants | `BuffDefinitions.Stats` and `GrantedStats` (Discipline's `player_aura_energy_shield` grants `base_total_maximum_energy_shield_+`, Warmth's `player_aura_life_regen` `base_life_regeneration_rate_per_minute`) |
| Magnitude and effect | `KeywordPopups` BuffMagnitude: modifiers to the magnitude come from whoever applies the buff "and are multiplicative with modifiers to the Effect the Buff has on the target"; BuffEffect: effect modifiers come from the target. `aura_effect_+%`: "Aura Skills have X% increased Magnitudes"; `buff_effect_on_self_+%`: "X% increased effect of Buffs on you" |
| Presence radius | `KeywordPopups` Presence: "By default this has a 4 metre radius. The size of this area can be modified by Presence Area modifiers, but not by Skill Area modifiers." (`Character.ot` `base_presence_radius = 40`, 10 units a metre). `presence_area_+%`: "X% increased Presence Area of Effect"; `unique_double_presence_radius`: "Presence Radius is doubled" |
| Reserved Life | `KeywordPopups` Reservation: reservation keeps a part of a resource "from being used for other purposes"; "Reserving a resource does not change the maximum value". The reserved amount is the executable's (below) |
| Gem quality | `GrantedEffectQualityStats` `Stats` and `StatsValuesPermille` (permille per quality point): `base_reservation_efficiency_+%` 500 on Blasphemy, the three banners, Enduring Legacy, Archmage, Cast on Critical, Cast on Dodge, Shard Scavenger, Summon Beast; 1000 on Ghost Dance. The `AltStats` columns need `ascendancy_gemling_enable_thaumaturgy_quality_stats` and are not read |

## The executable (build 27491293, static analysis)

Method as `docs/specs/client-executable.md`; addresses in `catalog.client_executable.LIFE_RESERVATION`.

* **Life instead of Spirit** (function 0x27d5550, `life_reservation_permyriad`): `skill_reserves_life_instead_of_spirit` is set when
  `skill_reserves_X_life_permyriad_per_spirit_instead_of_spirit` is not 0 (0x27d50e0); the Spirit chain then returns 0.
  `base = X x total_base_spirit_reservation` (the base after the support multiplier, before increases) `+ total_base_spirit_reservation_permyriad`;
  `base += trunc(base x (life_reservation_+% + reservation_+%) / 100)` (one truncation of the sum); `base += trunc(base x life_reservation_+%_final / 100)`;
  `base += trunc(base x reservation_+%_final / 100)`; divisor `f32(100 + life_reservation_efficiency_+% + reservation_efficiency_+%) x max((100 + combined_reservation_efficiency_+%_final) / 100, 0)`;
  result `max(0, round half away (f32(base) x 100 / divisor))` permyriad of maximum Life. `life_reservation_efficiency_+%` is `base_life_reservation_efficiency_+%`
  only (0x2768f80); `spirit_reservation_efficiency_+%` is not read. `base_spirit_reservation_permyriad` is held by no skill or support in the data (searched: the
  dump, one hit, the `Stats` row).
* **Reserved Life** (0x280b10): `ceil(f32(sum of permyriad) x f32(maximum Life) x 1e-4f)` plus the flat reservations (ceil helper 0x2118f0). The pool's
  maximum stays `maximum_life`.
* **`reservation_efficiency_-2%_per_1`**: subtracted twice from `reservation_efficiency_+%` (instruction 0x276975c in 0x27691b0); it reaches the Spirit and
  the Life chains.
* **`reservation_+%_final`** (0x27680c0): round half away (100 x ... x max(0, (100 + `tactician_spirit_reservation_+%_final_for_permanent_buffs`) / 100) for a
  persistent buff skill x 0.5 with `unique_spirit_reservations_are_halved` - 100).
* **`spirit_reservation_efficiency_+%`** (0x2768fe0): its base stats plus, for a buff skill, trunc(maximum Life / 100) x
  `buff_skills_spirit_reservation_efficiency_+%_per_100_maximum_life`.
* **Weapon sets**: three Spirit pools, one per weapon set (0x21e74f0), each the `spirit` of that set's stats; the affordability check uses the current
  set's pool. The server sets each pool's reserved amount (message handler 0x21f12a1). No code reads `display_skill_reserves_in_all_weapon_sets` or
  `skill_must_reserve_in_all_weapon_sets` (searched by stat index 23762 and 22711; the raw hits are bytes inside other instructions or a sorted id table).

* **Aura magnitude** (calcs 0x2819020, 0x28197d0, 0x281b3e0, one per stat, the same formula): `round half away (f32(to_apply) x max(0, (100 + A) / 100)
  x max(0, (100 + F) / 100))`, A = `combined_aura_magnitude_+%` (exe 3455, calc 0x2797000: `aura_effect_+%`, for a non-curse `non_curse_aura_effect_+%` and
  trunc(devotion / 10) x `non_curse_aura_effect_+%_per_10_devotion`, for a banner `banner_aura_effect_+%`, with 100 tribute
  `aura_effect_+%_if_you_have_at_least_100_tribute`), F = `combined_aura_magnitude_+%_final` (3456, calc 0x27972e0: `enduring_legacy_aura_effect_+%_final`
  only). The buff layer's aura scale (`aura_effect_+%`, banner terms, round half up) gives the same value for the stats it reads; the other A terms are
  not read. The effect of buffs on you is not in this calc (it comes from the target).
* **Unprefixed efficiency stats** (`reservation_efficiency_+%`, `life_reservation_efficiency_+%`, `spirit_reservation_efficiency_+%`) are only derived:
  their calcs (0x27691b0, 0x2768f80, 0x2768fe0) read the `base_` stat and the terms above, never their own value, the recompute (0x2b75640) writes
  over any stored value, and no table or text of the dump holds the three ids. The Life chain therefore reads `base_life_reservation_efficiency_+%`.

## Model choices (for #135)

1. **Granted link, per skill.** The client links a skill to its buff row and to the skill stats that fill it for 30 skills only
   (`OngoingBuffVariations`: `ActiveSkill`, `BuffDefinition1`, `BuffDefinition1Stats`, in the order of the buff row's `Stats`; and
   `OngoingTriggerVariations.BuffReserve` for Trail of Caltrops, buff row only). No Purity, Discipline, Warmth or banner is among them, so the
   engine uses the rule below for every skill. Where the tables name the same skill stat they agree with it: all 8 links of Scrap Collector, Grim
   Bargain, Cloak of Darkness and Jagged Edge, and the buff row of Trail of Caltrops. The stats only the table links (Berserk, Archmage, Siren's Scales
   and others) are none the scorer reads as a granted value, and the table is not read. For the other skills, searched: `player_aura_fire_resist` and
   `player_aura_energy_shield` (`client_dump.py search`: four and five hits) are referred to only by `BuffTemplates` (monster auras) and their own
   `BuffVisual`; `GrantedEffects`, `GrantedEffectStatSets`, `GrantedEffectStatSetsPerLevel`, `ActiveSkills` and `BuffVisuals` have no
   column that refers to `BuffDefinitions`, and for the 22 linked skills no number in their `GrantedEffects`, `ActiveSkills` or main
   `GrantedEffectStatSets` row, unnamed columns included, is the buff's row index or that index + 1. The executable has no link either: the skill stats
   (Purity of Fire exe 20453, Discipline 18470, Warmth 27734) are read only by the registrars of their `_magnitude_to_apply` stats (20466 registrar
   0x121a90, calc 0x2819020; 18471 0x121c70, 0x28197d0; 27735 0x122330, 0x281b3e0) and of the curse twin (0x121670); the magnitude stats are
   read only by their registrars; no aligned u32 or nearby u16 copy of the six indexes is in `.rdata` or `.data`; the `GenericPlayerAura`
   factories (0x18a92e0, 0x18a8b20) read no stat; the strings "player_aura_fire_resist", "PurityOfFire" and "_magnitude_to_apply" are not in the
   executable. The buff's values are probably sent by the server (not verified).
   The engine's rule: a skill's own buff row is the `BuffDefinitions` row whose `Name`, without a "[DNT] " prefix and an " Aura" suffix, is the
   skill's displayed name ("Purity of Fire Aura", "Discipline", "Warmth Aura", "[DNT] Transience"); the skill stats of the naming
   `base_skill_buff_<X>_to_apply`, `base_skill_aura_buff_<X>_to_apply`, `skill_buff_grants_<X>` and `<X>_to_grant` grant `base_<X>` or `<X>`,
   whichever that row lists in `Stats` or `GrantedStats` (both or neither: no link). The derived `skill_aura_buff_<X>_magnitude_to_apply` stats
   are the client's result of the magnitude step, held by no skill, and are not links. 38 links on 22 skills in this build
   (`docs/evidence/aura-effects/granted-links.json`). Not linked, by the rule: War Banner's `base_skill_buff_attack_damage_+%_final_to_apply` (its row
   lists `attack_damage_+%_final_from_war_banner`) and `base_skill_buff_banner_accuracy_+%_to_apply` and `..._banner_attack_speed_+%_to_apply` (the row
   lists `accuracy_rating_+%` and `attack_speed_+%`), Defiance and Dread Banner's `..._final_to_apply`; those are read through their text by the buff
   layer. `support_tempered_valour_%_armour_to_apply` is a support's stat (no own buff row). A link is used only for a buff statement the grammar
   cannot read (Discipline's "Total Maximum Energy Shield", Warmth's "Life Regeneration per second").
2. **Rounding.** A granted value is the skill's own statement scaled by the magnitude and the effect on self, as the buff layer scales that
   skill's rows, rounded half up to a whole number (`docs/specs/skill-buffs.md` choice 4). A support's statements are not linked (a support has
   no buff row of its own), so no granted value takes a support's scaling.
3. **Effect on self** multiplies every row a buff skill that is not a curse gives the character, and the rows of its supports' buff statements;
   the Flames of Chayula gain and the enemy's resistance points are not scaled by it.
4. **Total Energy Shield.** "Aura grants +X to Total Maximum Energy Shield" is added after the Energy Shield's increases and more (the word
   "Total"); with Eldritch Battery the build has no Energy Shield and the amount is listed unapplied.
5. **Presence radius** (0x27f17f0): `units = base x isqrt(100 x max(100 + area, 0)) x (2 if doubled) / 100`, rounded to the nearest unit (a
   tenth of a metre), at least one. `area` is `presence_area_+%` plus `presence_area_+%_per_10_tribute` for each whole ten of Tribute
   (declared, `Build.spirit_inputs`). A stealthed player has a radius of one unit: not read.
6. **Unreserved Life.** The hits-to-die pool (and the leech timeline) uses maximum Life less the reserved Life; regeneration and leech keep the
   maximum (the popup: reserving does not change the maximum).
7. **Gem quality**: value = trunc(permille x quality / 1000) per stat (the column is permille per point; the rounding is not stated).
   `Reserve.quality` is declared; it needs this snapshot.
8. **Uptime.** A buff skill with a declared uptime or a rate (a timed buff) gives its defence rows, granted recovery and Total Energy Shield
   times its share of time on (`combat.buffs.states` of the buff alone): the expected value, as the buff states of `score_uptime` weight the hit.
   Inside `score_uptime`'s buff states every held buff is on and the others are absent.
9. **Weapon sets.** A build declares one loadout: one Spirit pool with every worn item (`docs/specs/spirit-reservation.md` choice 5). The client's
   per-set pools hold what the server reserves in each set, which the client does not compute.

## Routes

| Statement | Consumer | Needs |
|---|---|---|
| A buff row named as a defence total (resistances, maximum resistances, Life, Mana, Energy Shield, Armour, Evasion, attributes) | `combat.defences.defences(extra_rows=...)`: survival pools, resistances, EHP | `+auras` |
| A buff row the hit reads (Damage, Speed, Accuracy, ...) | the hit model (since #320) | `+buffs` |
| A granted recovery stat (`base_life_regeneration_rate_per_minute`, every stat of `catalog.leech.VOCAB`) | `combat.leech` raw stats: regeneration in the survival timeline | `+auras`, `leech=` (else listed "needs the leech model"; the coverage map counts it partial) |
| `base_total_maximum_energy_shield_+` | Energy Shield after its modifiers | `+auras` |
| Reserved Life (`Score.spirit["life_reserved_percent"]`) | the hits-to-die pool | `+auras`, `+spirit` |
| Presence radius | `combat.conditions` presence check in `score_uptime` | `+auras`, a declared `Build.distance`, and a stat with a presence condition (condition keywords snapshot) or a buff of the Presence (`score_held_buffs`, `score_dot`); partial in the coverage map: `score_debuffs` (`enemy_in_presence`), `score_resources` (`rares_in_presence`) and the allies of `score_minions` take a declared presence and do not read the radius |

## Server-side or not in the client (searched)

* **Companion and Spectre Spirit.** `GrantedEffectsPerLevel.Reservation` is 0 for Summon Beast (types HasReservation, Companion) and Bind Spectre;
  Summon Spectre 50, Rhoa Mount 100, Mercenary 100. No per variety cost: searched `MonsterVarieties` (every int and float column; `_col116` follows
  `ObjectSize`, not Spirit), `SpectreOverrides` (`_col2` empty), `MercenaryCompanionVarieties`, every table for Spirit with spectre, companion, tame or
  beast, Stats ids matching (companion|spectre|beast|tame|monster_variety|minion) with (spirit|reserv), `KeywordPopups` Companion and Minion, the
  `.ot` files (only `set_base_spirit = 10000` in rogueexilebase.ot). One `BuffDefinitions` row says "[DNT-UNUSED] You have spectres, reserving your
  spirit" with no number. A Companion or Spectre skill reserves what its levels hold; the variety's part is not modelled.
* **Mana reservation.** No skill or support holds a Mana reservation base (`base_mana_reservation_permyriad`, `base_life_reservation_permyriad`:
  only the `Stats` row; `GrantedEffectsPerLevel` has one `Reservation` column, Spirit). Mana reservation efficiency (0x27689d0 subtracts twice the
  -2%_per_1 stats) therefore changes no reservation; its stats stay missing.
* **Weapon set split**: server-side (above).

## Oracle

PoB is not used as an oracle here: PoB 0.26.0 applies aura rows through its own buff tables. `tests/unit/test_aura_effects.py` states the expected
values on synthetic tables (links, presence radius, effect on self, routes, Life chain, -2% per 1, final terms, per 100 Life, gem quality,
unreserved Life, the scorer). `scripts/check_aura_score.py` runs the real client (`docs/evidence/aura-effects/`).

## What remains

* Herald buffs: their buff definitions name stats (`herald_of_ice`: `cold_damage_+%`, `base_chance_to_freeze_%`) but no skill or support stat
  carries a value for them; the herald explosions are hits of their own. `herald_of_*_buff_effect_+%` has nothing to scale.
* Statements with no buff phrase ("Enemies in your Presence have X% more Stun Threshold", Wind Dancer and Arctic Armour stages, Attrition,
  Elemental Conflux, Archmage) and the mods with an open subject ("Enemies in your Presence have no Elemental Resistances", "... are Intimidated").
* Archon buffs (effect, duration, recovery period), recoup (`defence_taken` reports it, no score reads it), allies and minions in your presence.
