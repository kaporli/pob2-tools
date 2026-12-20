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

| Input | Source |
|---|---|
| Maximum Darkness | base 30 from GameConstants (`BaseMaximumDarkness`); `maximum_darkness` from the build's nodes, items and jewels |
| Darkness gained, Glory retention chance, Darkness on hit with Chaos skills | build stats (`darkness_gained_+%`, `chance_to_retain_40%_of_glory_on_use_%`, `gain_X_darkness_on_hit_with_chaos_skills`) |
| Engulf triggers per second, Stealth entries per second, Chaos hits per second | declared (`combat.darkness.Declared`); the client tables do not give them |
| Impales per second on Engulfed targets | declared hook (`Declared.impales_per_s`), to be fed by the Impale model (#314); 1 Darkness each and a cap of 5000 hundredths per second (read as 50 per second from KeywordPopups: an inference) are GameConstants |
| Natural decay | GameConstants: 5 per second after 30 s without a gain; it never starts while the income is positive, so it is not applied |
| Whether Darkness gained above the maximum still gives Glory | declared, default yes (Ambushing skills spend Darkness) |
| Ambush share without Eclipse | declared, default 0 |

Not applied, and listed in `notes`: `glory_generation_+%` (the client text does not say it scales the conversion) and `base_darkness_regeneration_per_minute`.

## Model

Darkness income is constant per second (conceal + remnants + Impales, capped at 50 per second as `combat.eclipse` counts them, + hits with Chaos skills, times the build's Darkness gained, applied every `step_s` (0.25 s). Eclipse is cast every cast time. The trace runs through `combat.eclipse.simulate_eclipse` with the client parameters. A retention chance is spread over the
activations deterministically (40 Glory kept on the activations where the running chance crosses a whole number). The result lists every input with its basis: `client`, `build` or `declared`.

`score_eclipse` scores the build as declared, scores it again with the Ambushing wordings that an unapplied row asks for declared (while Eclipse lasts every attack counts as used from Stealth), and returns
`uptime x ambush + (1 - uptime) x ((1 - q) x plain + q x ambush)`. A dual wielded strike that Ambushes hits with both weapons for `active_skill_damage_+%_final_while_dual_wielding_when_ambushing`
(-30): the ambush dps of a `hands` build is the alternating dps times the number of hands times 0.7. That is a model choice: the client gives the percent, not the attack time of such a use.

Tests: `tests/unit/test_chayula_engine.py`. Importer and runner (development tools, outside the engine): `scripts/chayula_import.py`, `scripts/chayula_run.py`; the oracle side is `scripts/chayula_pob_oracle.py`.
