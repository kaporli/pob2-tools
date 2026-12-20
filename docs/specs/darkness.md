# Darkness, Glory and Eclipse (#311, opt-in)

`ClientScorer.score_eclipse(build, enemy, EclipseScenario)` weights the score of a build by its Eclipse uptime. It needs the darkness snapshot (`from_client` hashes with `"darkness"`,
`catalog.darkness/1`). Nothing changes for a scorer built without it.

## Client values (`catalog/darkness.py`)

Read from the stat sets of `EclipsePlayer`, `SupportConcealPlayer`, `EngulfedInDarknessFromHitWithChaosSkillsPlayer`, `ShroudPlayer`, `MeleeDaggerDaggerPlayer` and `WhirlingBladesPlayer`:
Glory needed (`active_skill_requires_X_glory`), Glory per Darkness gained (`active_skill_generates_%_of_darkness_gained_as_glory`), grace before the drain
(`eclipse_duration_until_darkness_drain_starts_ms`), drain per minute per skill level (`eclipse_base_darkness_drain_per_minute`), the percent the drain rises by every update
(`eclipse_darkness_drain_+%`, `eclipse_darkness_drain_update_delay_ms`), the Darkness gained while active (`darkness_gained_+%_final_from_eclipse_to_grant`), the cast time, the cooldown of
Shroud, the GameConstants rows (base Maximum Darkness, decay, Darkness per Impale, the Impale cap, per Remnant), Conceal's Darkness per Stealth entry, and the Darkness of an Engulf remnant (the one number only the `engulfed_in_darkness` skill description gives; the capture refuses a client whose
text no longer states it). Every stat id the model reads must exist in the client `Stats` table.

## Inputs

Every game value is the client's. `Declared` holds scenario choices only.

| Input | Source |
|---|---|
| Maximum Darkness | base 30 (`GameConstants.BaseMaximumDarkness`) + `maximum_darkness` of the build's nodes, items and jewels |
| Conceal | 10 per Stealth entry (client); entries per second = 1 / Shroud's client cooldown at its gem level when `shroud_on_cooldown` (scenario); cooldown recovery of the build is not applied |
| Engulf | the build's Mods row `trigger_engulfed_in_darkness_on_hit_with_chaos_skills` (value 1: trigger on a Hit with a Chaos skill, no chance, and the triggered skill has no cooldown in the client): triggers per second = `chaos_hits_per_s` (scenario). A remnant (3 Darkness, client) needs an explosion (a kill, Immobilise or Consume of an Engulfed enemy): `engulfed_explosions_per_s` (scenario), capped by the triggers |
| Hit with Chaos skills | `gain_X_darkness_on_hit_with_chaos_skills` of the build x `chaos_hits_per_s` |
| Impales on Engulfed targets | hook `Declared.impales_per_s` for the Impale model (#314); None leaves the source out. 1 Darkness each (client); cap = `catalog.darkness.impale_cap_per_s` (below) |
| Darkness gained, Glory retention chance | build stats (`darkness_gained_+%`, `chance_to_retain_40%_of_glory_on_use_%`) |
| Spending | Ambushing attacks outside Eclipse expend all Darkness (KeywordPopups Darkness); `ambush_attacks_per_s` (scenario). While Eclipse lasts they only count as consuming it. Glory is Darkness gained, so gains a full pool cannot hold are not credited |
| Natural decay | client: after 30 s without a gain (`BaseDarknessDecayDelayMs`); never starts while there is income, so not applied. The loss row's unit (`BaseDarknessLossPerMinute` 300) is not settled by the client text and is not used |

Impale cap unit: `GameConstants.MaximumDarknessPerSecondFromImpale` is 5000 and the client's own text for the same rule (`KeywordPopups` EngulfedInDarkness) says "up to 50 times per second". The capture requires N x 100 to equal the stored
value and refuses a client where they differ. `catalog.darkness.impale_cap_per_s` is the one reader; `combat.eclipse.EclipseParams.impale_cap_per_s` takes it (default 50, the earlier value).

Not applied, and listed in `notes`: `glory_generation_+%` (the client text does not say it scales the conversion), `base_darkness_regeneration_per_minute`, and the 2% more damage per Darkness expended (`BaseMoreDamagePerDarkness`).

## Model

Darkness income is constant per second (conceal + remnants + chaos hits + the Impale hook, times the build's Darkness gained), applied every `step_s` (0.25 s). Eclipse is cast every cast time. The trace starts with an empty pool and no Glory and includes
the build-up (about 100 / income seconds of a 600 s horizon). It runs through `combat.eclipse.simulate_eclipse` with the client parameters. A retention chance is spread over the activations deterministically. The result lists every input with its basis:
`client`, `build` or `scenario`.

`score_eclipse` scores the build as the caller declared it (conditions and counts kept), scores it again with the Ambushing wordings the client stat lexicon requires of stats whose id names Ambush, and returns
`uptime x ambush + (1 - uptime) x ((1 - q) x plain + q x ambush)`. A skill's own Ambush stats (`active_skill_damage_+%_final_when_ambushing`; `..._while_dual_wielding_when_ambushing`, which makes a dual wielded strike hit with both weapons) are constants of its
stat set, captured for every granted effect in `catalog.darkness` (`ambush_damage`). The hit does not read them (they are not in `stat_sets.DAMAGE_STATS`), so `ambush_factor` applies them once; a test pins both facts. The attack time of a both-weapons use is not in the client: that is a model choice.

Tests: `tests/unit/test_chayula_engine.py`. Importer and runner (development tools, outside the engine): `scripts/chayula_import.py`, `scripts/chayula_run.py`; the oracle side is `scripts/chayula_pob_oracle.py`.
