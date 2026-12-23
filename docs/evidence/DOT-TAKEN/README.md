# Damage over time taken (#392)

Steam build 27491293. Spec: `docs/specs/damage-over-time-taken.md`.

## Stats without a reader in the executable

`python scripts/exe_stat_loads.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl STAT ...`

No load was found of `base_bleeding_magnitude_+%_on_self` and `no_extra_bleeding_damage_while_moving` (not read: declare the amount as it is)
nor of `demon_form_life_loss_per_minute_per_stack` and `skill_base_life_loss_%_per_minute_per_rage_while_not_losing_rage_to_apply` (read by
their wording). `chance_to_be_poisoned_%` is loaded without a formula and not read. The two controls were found.

The scan finds direct loads only, so "none" does not prove the rule is on the server. No stat is classified server_side here.

Carriers were searched in the dump by stat id (`python scripts/client_dump.py search STAT`): the first is on a node and a soul core bond, the
second on a unique mod, `burning_damage_taken_+%` and `degen_effect_+%` only on buffs and on a mod type, and
`additional_elemental_damage_reduction_as_half_of_chaos_resistance` only on a mod type.
The sum of duration on you for elemental ailments has four more terms that are not read, because no mod or node carries them (same search):
`elemental_ailment_duration_on_self_+%_while_holding_shield` (description only), `elemental_ailment_on_self_duration_+%_with_rare_abyss_jewel_socketed`
and `has_ignite_duration_on_self_as_all_elemental_ailments_on_self` (a mod type each), `duration_of_ailments_on_self_+%_per_fortification` (a mastery row).
Demonflame is the name of the buff `demon_form_buff` (BuffDefinitions).

## Bursts

Random patterns (1 to 3 sources, renewed or not, with Energy Shield, recharge, Mana before Life, chaos and Heartstopper) against a simulation by
ticks of 2 ms that shares no code with the model: 1600 over four seeds. Death or survival agrees except in 4, where a burst takes exactly the
last point of Life as it ends. `sustained` agrees with a simulation of 600 s in every case that lives. A smaller version is in the tests.

## Real mods and nodes

`from_client` with the `leech` and defence constants (Sorceress level 80, Life 1071, no Energy Shield, resistances -50):

| Case | Worked out by hand | Engine |
|---|---|---|
| Ignite 200 per second, 4 s, every 4 s; Bleeding 100 per second, 5 s | fire 200 x 1.5 = 300; physical 100 | 300; 100; dead at 1071 / 400 = 2.6775 s |
| the same with node 372 (30% less Ignite magnitude), node 25211 (debuffs expire 25% faster), Bleeding taken as fire, 100 chaos per Endurance Charge (3), 5% of Life lost per second | Ignite 200 x 0.7 x 1.5 = 210 for 3.2 of every 4 s; Bleeding 150 fire for 4 s; chaos 300; Life lost 53.55 | 210 until 3.2 s, again from 4 s; 150 until 4 s; 300; 53.55 |
| chaos ground 100 per second with Heartstopper and node 27491 (5% bypass) | 50 for a second, then 150: 1 + 1021 / 150 = 7.8067 s | 50, 150, dead at 7.80666666667 s |

The second row was rerun on the model with the same stats after bursts became phases; the other two do not change. The class base snapshot was captured with the defence constants for this check (see Open in the spec).

## Coverage

`coverage_map.py --cache` on one collection of build 27491293, before (main 701f1e8, equal to its record) and after:

| | Before | After |
|---|---:|---:|
| modeled, all | 10225 (35.42%) | 10298 (35.67%) |
| modeled_declared, all | 667 | 677 |
| partial, all | 3226 | 3311 |
| missing, all | 13992 | 13824 |
| discovered, all | 10667 (36.95%) | 10740 (37.21%) |
| balanced | 29.73% | 29.89% |
| families mean | 32.29% | 32.75% |
| family "damage over time" | 136 of 371 (36.66%) | 148 of 371 (39.89%) |
| family "bleeding and poison" | 276 of 660 | 305 of 660 |

Counting rule: modeled is what the build supplies by itself (8 units: Life and Energy Shield lost per second) and what needs only the enemy's
damage over time as input (65 units: duration, immunity, avoidance and magnitude for Bleeding, Poison and Ignite, Heartstopper, Chaos
Inoculation). What needs a state or count of the player is modeled_declared. A stat that also names hits, other ailments or other debuffs is
partial, as are Mana lost, the damage taken stats (they need `defence_stats=True`) and the buff skills (they need the skill buffs snapshot).
The Mana before Life stats are used for damage over time and not claimed.

## Default unchanged

`scripts/check_client_score.py` (commands of `docs/evidence/P07/coverage-gap-cfbc04d/README.md`): records
`cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5`.
