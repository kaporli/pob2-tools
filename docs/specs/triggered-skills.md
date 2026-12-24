# Triggered skills of items, passives and supports (#329, opt-in)

Heralds, Surges, storms and explosions fed by an amount: `heralds-and-events.md`. Skills another skill of the build releases: `granted-skills.md`.

A skill that something other than Energy triggers: a unique's bolt on a Critical Hit, a passive's blade on a Heavy Stun, a support's Blood
Nova on an Attack Hit. `evaluation.triggered_score.score_triggered` scores it at its trigger rate through the normal hit path and leaves
`ClientScorer.score` untouched: every default result and pinned digest is the same. Energy gems are `trigger-skills.md`. Code:
`catalog/triggered_effects.py` (snapshot `catalog.triggered_effects/1`: 156 skills, 85 supports, 180 trigger stats), `combat/triggered.py`
(the rules), `combat/triggered_claims.py` (what the coverage map may claim), `evaluation/triggered_score.py`. Tests:
`tests/unit/test_triggered_skills.py`. Evidence: `docs/evidence/TRIGGERED/README.md`.

## How a skill is scored

1. **Grant.** The build must carry the node, item modifier or support that grants the skill (`grants` in the snapshot, from `Mods`,
   `PassiveSkills`, `ModGrantedSkills` and the supports' granted effects), and the modifier that switches the trigger on when the client keeps it
   apart from the grant (`SWITCHES`, `LINKED`).
2. **Event.** The trigger stat of the skill, of the modifier or of the support names the event (table below). `RULES` holds one row per
   stat. Several trigger stats on one skill are refused.
3. **Rate.** Events per second x chance x share of time the target is in the required state, held to the cooldown and stored uses.
4. **Damage.** The skill is scored as the build's own skill at its level and quality, with the trigger rate in place of its cast time, no
   cost, no use speed, and the wordings for triggered spells holding. Its `main_hand_weapon_*` range replaces the weapon when it has one.
5. **Hits per trigger.** 1, or one per tick interval over the duration, capped by the limit on how many can exist.

Result: dps per triggered skill, plus the source with the uptime of "if you've Triggered a Skill Recently". A `delivery` layout adds hits on the
primary target and on all targets; `with_ailments` adds the damaging ailments of the triggered hits.

## Events

Derived from the scored source skill and the enemy profile:

| Event | Rate |
|---|---|
| use | uses per second of the source |
| hit, crit, melee_crit | uses x strikes x hit chance (x crit chance) |
| heavy_stun, pin | one per cycle of the stun model (`stun.md`) |
| poison, bleed, shock | landed hits x the chance of the ailment models |
| hit_taken | enemy hits per second that are not evaded |
| lightning_taken | Lightning damage taken per second / the skill's threshold |
| interval | every N ms |

Declared by the caller (`TriggeredScenario.events`, per second), because the build does not state them:
`kill`, `life_flask`, `mana_flask`, `parry`, `power_charge_spent`, `frenzy_charge_spent`, `endurance_charge_spent`, `drench`,
`ignite_consumed`, `hazard`, `trap`, `leap`, `units_travelled`, `ms_moving`, `stag_wisp`, `armour_break`, `pin_consumed`,
`ailment_consumed`, `dismember`, `projectile_end`, `grounding_rod_struck`, `footstep`, `stealth`, `elemental_ground_boost`,
`frenzy_charge_gained`, `endurance_charge_gained`, `curse_removed`, `gas_cloud`, `plant_overgrown`, `witchtoad`, `cursed_ground_held`, `totem_death`, `charge_spent`, `reload`.
A kill rate can also be derived from the dps (`derive_kills`). Time spent moving is `moving_share`. States of the target (ignited, bleeding,
shocked, frozen, pinned) come from the same models, or from `state_uptime` when another skill keeps them up.

## Client sources

Trigger stats: the stat sets of each skill (`GrantedEffectStatSets`, `...PerLevel`), `Mods`, `PassiveSkills`, `TriggerStats`. "text": the
stat's own line in `stat_descriptions.csd`, `skill_stat_descriptions.csd` or `gem_stat_descriptions.csd` states the event. "id": no line; the event is
what the id names and the skill's or support's description says.

| Stat | Event | Conditions | Source |
|---|---|---|---|
| `triggered_on_critical_strike_%` | crit | chance in percent | id |
| `chance_to_trigger_carried_spectral_bell_shockwave_on_crit_%` | crit | chance in percent | id |
| `chance_to_be_trigger_elemental_expression_%` | melee_crit | chance in percent | id |
| `is_triggered_elemental_storm` | crit | source: Spell | id |
| `triggered_on_spell_cast_%` | use | chance in percent, source: Spell | id |
| `weaponmaster_trigger_buried_blade_on_slam` | use | source: Slam | id |
| `trigger_on_hit_vs_frozen_enemy_%` | hit | chance in percent, target frozen | text |
| `triggered_on_poison` | poison | - | id |
| `trigger_on_heavy_stun_%` | heavy_stun | chance in percent | text |
| `trigger_anchor_drop_%` | heavy_stun | chance in percent, rare or unique enemies | id |
| `weaponmaster_trigger_sand_disk_on_heavy_stun_%_chance` | heavy_stun | chance in percent | id |
| `triggered_on_pin` | pin | - | id |
| `trigger_eternal_screams_on_applying_pin_chance_%` | pin | chance in percent | id |
| `cast_when_hit_%` | hit_taken | chance in percent | text |
| `cast_on_damage_taken_%` | lightning_taken | chance in percent | text |
| `attack_trigger_on_kill_%` | kill | chance in percent, source: Attack | text |
| `trigger_toad_spawn_chance_%` | kill | chance in percent | id |
| `triggered_on_killing_shocked_enemy_%_with_enemy_location_as_origin` | kill | chance in percent, target shocked | id |
| `triggered_on_using_life_flask` | life_flask | - | id |
| `trigger_geyser_chance_%` | mana_flask | chance in percent | id |
| `%_chance_to_trigger_skill_on_parry` | parry | chance in percent | id |
| `triggered_moonbeam_on_hit_from_power_charge_spent` | power_charge_spent | - | id |
| `triggered_buried_blade_on_hit_from_frenzy_charge_spent` | frenzy_charge_spent | - | id |
| `triggered_crater_on_slam_landing_from_endurance_charge_spent` | endurance_charge_spent | - | id |
| `triggered_on_drench` | drench | - | id |
| `triggered_elemental_discharge_on_consume_ignite` | ignite_consumed | - | id |
| `skill_is_triggered_when_your_hazard_triggers` | hazard | - | id |
| `skill_is_triggered_after_trap_from_same_weapon_set` | trap | - | id |
| `skill_is_triggered_before_trap_from_same_weapon_set` | trap | - | id |
| `skill_triggered_on_hit_while_have_vivid_stag_wisps` | stag_wisp | - | text |
| `local_%_chance_to_trigger_molten_shower_on_hit_with_this_weapon_per_25_strength` | hit | chance in percent, source: Attack | text |
| `unique_kaoms_roots_trigger_mountains_wake_every_X_ms_while_moving` | ms_moving | - | text |
| `unique_trigger_thunderous_impact_on_landing` | leap | - | id |
| `support_%_chance_to_trigger_forward_sword_on_attack_hit` | hit | chance in percent, source: Attack | id |
| `support_trigger_blood_nova_on_attack_hit` | hit | source: Attack | text |
| `support_trigger_buried_blade_on_hit_%` | hit | chance in percent | text |
| `support_trigger_mana_flare_on_crit` | crit | - | text |
| `support_trigger_brambleslam_on_slam` | use | source: Slam | text |
| `support_crater_trigger_fissure_on_landing` | use | - | text |
| `support_trigger_pummel_on_heavy_stun` | heavy_stun | - | text |
| `support_bone_spire_trigger_on_hit` | pin_consumed | - | text |
| `support_fan_the_flames_trigger_explosion_on_hit_vs_ignited_enemies` | hit | target ignited | text |
| `support_volcanic_eruption_%_chance_to_trigger_vs_ignited_enemies` | hit | chance in percent, target ignited | text |
| `support_%_chance_to_trigger_deadly_current_on_shock_or_electrocute` | shock | chance in percent | text |
| `support_%_chance_trigger_flesh_chunks_on_applying_bleed` | bleed | chance in percent | text |
| `support_lundaras_gale_base_repeat_interval_ms` | interval | - | text |
| `support_armour_explosion` | armour_break | - | text |
| `support_trigger_empowered_fire_explosion_on_kill` | kill | source: Melee, support of another skill | text |
| `grounding_shocks_chance_%_to_create_orb_on_shocking_enemy` | shock | chance in percent | text |
| `base_number_of_runic_aftershocks_allowed` | use | source: Slam | text |
| `consume_enemy_fully_broken_armour_to_trigger_armour_implosion` | armour_break | - | text |
| `consume_ignite_freeze_shock_on_hit_to_trigger_elemental_discharge` | ailment_consumed | source: Spell | text |
| `support_%_chance_trigger_flesh_chunks_on_slice` | dismember | chance in percent, source: Attack | text |
| `trigger_caltrops_at_end_of_projectile_flight` | projectile_end | source: Spear RangedAttack | text |
| `grounding_rod_create_rod_on_electrocuting_enemy` | grounding_rod_struck | source: Attack | text |
| `support_catalysing_elements_triggers_elemental_discharge` | elemental_ground_boost | support of another skill | text |
| `support_on_frenzy_charge_gain_next_X_attacks_trigger_empowered_moonbeam_on_use` | frenzy_charge_gained | later attacks per event, support of another skill | text |
| `support_on_endurance_charge_gain_next_X_attacks_trigger_seviras_wrath_beam_on_use` | endurance_charge_gained | later attacks per event, support of another skill | text |
| `trigger_doom_blast_when_target_is_killed` | kill | support of another skill | text |
| `trigger_doom_blast_when_curse_is_removed` | curse_removed | support of another skill | text |
| `poison_clouds_trigger_cloud_of_vipers` | gas_cloud | support of another skill | text |
| `support_explosive_growth_trigger_explosion_on_plant_growth` | plant_overgrown | support of another skill | text |
| `support_trigger_destructive_escape_on_entering_stealth` | stealth | support of another skill | id |
| `spawn_doedre_toads_on_cursed_ground` | witchtoad | support of another skill | id |
| `trigger_from_hayhoxis_binding_after_x_ms` | cursed_ground_held | support of another skill | text |
| `support_stomping_ground` | footstep | support of another skill | text |
| `dangerous_resolve_explosion_cooldown_ms` | hit_taken | source: Channel | text |

Numbers around the trigger:

| Item | Source |
|---|---|
| Cooldown and stored uses by level | `GrantedEffectsPerLevel.Cooldown`, `StoredUses`; recovery and the server tick as in `skill-timing.md` |
| Blade Pillar on Hit "no more than once every {1} seconds" (150 ms): interval x 100 / (100 + cooldown recovery), to the nearest ms | `gem_stat_descriptions.csd`; executable, function RVA 0x2795500 (`support_trigger_buried_blade_on_hit_base_minimum_interval_ms`, `virtual_cooldown_speed_+%`) |
| Lundara's Gale interval, same formula | `support_lundaras_gale_base_repeat_interval_ms` and its recovery flag; executable, function RVA 0x2795720. The skill itself is refused |
| Deadly Resolve: a stage per 1000 ms of channelling, 3 at most, one spent per trigger, at most one trigger per second | `gain_dangerous_resolve_stack_per_X_ms_channeling`, `maximum_dangerous_resolve_stacks`, `dangerous_resolve_explosion_cooldown_ms`; support description |
| Deadly Resolve: 1% more damage per 5 to 108 Armour, by gem level | `dangerous_resolve_attack_damage_+1%_final_per_X_armour` |
| Damage taken per trigger | `cast_on_damage_taken_threshold`, Lightning only (`cast_on_damage_taken_only_tracks_lightning`) |
| Duration of the effect | `combat.curses.skill_duration_ms` (0x272e9a0, 0x272ef40) |
| Time between hits | `tornado_base_damage_interval_ms`, `solar_orb_base_pulse_frequency_ms`, `sand_disk_hit_frequency_ms`, `grounding_shocks_pulse_delay_ms`, `active_skill_damage_tick_interval_ms` |
| Limits | `number_of_tornados_allowed`, `geyser_base_limit`, `base_number_of_runic_aftershocks_allowed`; at most one Static Shocks on a target (description) |
| Blood Nova, Mana Flare: base damage is a percent of current Life or Mana | `support_blood_nova_%_of_current_life_consumed`, `support_mana_flare_%_of_current_mana_consumed` |
| Which stat set deals the damage (Elemental Storm, Elemental Expression, Valako's Charge) | the skills' descriptions |

## Model choices

1. Uses, hits and crits are trials at the use rate. Kills, enemy hits and declared events are Poisson.
2. One stored use: the wait is the cooldown plus the time to the next success. Several uses recharge one after the other; the loss is
   solved over the backlog. An event with no use left is lost.
3. A target state holds at an event with the probability of its uptime, independent of the event.
4. All hits of a repeating effect land on the target, which stays in it: floor(duration / interval) hits. At a limit, those that exist hit once an interval each.
5. Extra beams, projectiles or fragments of one trigger count as one hit on the target. Only the first hit of a Blade Pillar is scored, and one pillar per slam on the target.
6. What the trigger costs (Runic Ward, charges, Life, Mana, Crushing Pressure) is taken as payable and is not deducted. The Life or Mana left at a trigger is
   `pool_share`, full by default.
7. Level, in the standard mode (`evaluation/granted_levels.py`). A granted effect whose row has a level cap runs at the smaller of the cap (40) and the final level of the gem it is socketed with (0x290ab70):
   73 of the triggered skills, and one support that grants any, Splintering Ice. Every other support has its own level, 1, and so has a skill it grants without a cap. The caller can leave
   the level out (`TriggeredSkill(effect, by=(support, None))`); a level the game cannot have is refused. For a support in another skill (`on`) the level is that skill's, stated.
   Two listed skills of one supported skill whose supports share a family are refused (0x213dc10). A skill without a weapon requirement row works with any worn
   weapon; in the standard mode an attack weapon or an empty main hand, by [weapon-needs.md](weapon-needs.md). Flat Attack damage of the build is added to weapon ranges the skill brings itself.
8. "Next N attacks" after a charge gain: N later uses per gain, never more than the use rate.
9. A damaging ailment of several triggered skills, or of several stat sets of one, counts once: the strongest of its type (keyword text on debuffs). A
   type without a limit on the instances held adds up. The source's own ailments are not in the result.
10. A triggered skill listed twice is refused: one skill has one cooldown.
11. Poisson events against N stored uses: the loss queue M/D/1/N, solved by the flow across each level, which has no differences and so stays exact at any rate; it
    rises to one trigger per cooldown.
12. `support_bone_spire_trigger_on_hit` consumes the Pin, so its rate is declared (`pin_consumed`), not the rate of hits on Pinned enemies.

## Coverage claims

`combat/triggered_claims.py`. Only a skill the live check scores is claimed, and only the stats read as a number. A stat several skills read takes the worst of them.

* A support or modifier that also grants a skill refused here is `partial`, and the reason names the skill. Fan the Flames, Deadly Current, Explosive Growth and Catalysing
  Elements grant an attack and a spell, and one of the two is refused: the chance of Deadly Current is `partial`; the trigger stats of the other three only name
  the event, so they are flags (below). A skill the client marks as unused does not count.
* **Flags stay missing**, as in the Energy trigger model: the 9 that switch a trigger on (`SWITCHES`, `LINKED`), and the 43 other trigger stats that only name the event
  (`ON_OFF`: a value above 0 makes the trigger certain, and the number is not read).

## Refused

`score_triggered` refuses these with the reason in `combat.triggered.REFUSED`. By cause: no hit of its own (37); damage over time only, for `score_dot` (2); it leaves
ground, a remnant or a debuff (3); support or skill marked unused by the client (9), or the one item that grants it (2); no base damage in the stat sets of the skill or its support (3); a share of the Life of a slain
target (1); a use at full Mana, whose share is not modeled (2); base damage by the element of a Ground Surface (1); the Spell version of Fan the Flames, which no Spell can use (2); a rate set by the Wolf attack of the same
gem (1); Shocking Rift (2); no trigger (1); Thorns; shades; Lundara's Gale (gain from Ground Surfaces); Runeforged Blades (cannot hit its
source target). `TriggeredCaltropsPlayer` has a rule but no live score yet: the check has no Spear base whose implicit it can read, so it is not claimed.

## Not read

* Duration modifiers per Frenzy Charge or per recently Frozen enemy, and those of a state (`combat.curses.PER`, `NOT_READ`): the counts are not declared here.
  Strength, Intelligence and a declared Tribute are counted.

* Freeze-fed triggers take the Freeze rate of the elemental ailment model (`elemental-ailments.md`).
* The executable also reads modifiers that no released modifier, passive, support or gem in the coverage collection carries:
  `cast_when_damage_taken_trigger_threshold_+%` (function RVA 0x27dc180: threshold x (100 + x) / 100, cut, at least 1),
  `tornado_damage_frequency_+%` (0x27ee7a0: interval / (1 + x / 100), cut), `virtual_total_limit_+` (0x2761a50) and
  `elemental_storm_cooldown_recovery_speed_+%_final` (0x2793f50). `skill_has_double_limit` (0x2761a50) is on one support and is not read.
* How the server pairs an event with a trigger (order, same-tick events) is not in the client. Of the 75 stats of this spec's own rules (without `combat/event_rules.py`), the
  stat index finds no code that reads 65 by name; of the other 10, 8 are read as on or off switches, one is a limit and one an interval (`scripts/exe_stat_index.py stat <id>`).
  The roll of a trigger chance looks server-side.
