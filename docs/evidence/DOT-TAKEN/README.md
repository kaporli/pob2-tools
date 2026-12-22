# Damage over time taken (#392)

Steam build 27491293. Spec: `docs/specs/damage-over-time-taken.md`.

## Stats without a reader in the executable

`python scripts/exe_stat_loads.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl STAT ...`

| Stat | Index | Loads | Meaning here |
|---|---:|---|---|
| `base_bleeding_magnitude_+%_on_self` | 24514 | none | no rule found: not read |
| `no_extra_bleeding_damage_while_moving` | 3236 | none (68 byte matches, none a load) | no rule found: declare the amount as it is while moving |
| `demon_form_life_loss_per_minute_per_stack` | 19433 | none (7 byte matches) | no rule found; read from its wording as Life lost per declared Demonflame |
| `skill_base_life_loss_%_per_minute_per_rage_while_not_losing_rage_to_apply` | 23759 | none | the skill's value; the stat it gives the character is read by 0x27bf240 |
| `chance_to_be_poisoned_%` | 7238 | 0x534ddf, no formula | not read |
| `ignite_effect_on_self_+%` (control) | 3413 | 0x27dec5b | read |
| `life_degeneration_%_per_minute_not_in_grace` (control) | 15577 | 0x27bf2dd | read |

The scan finds direct loads only, so "none" does not prove the rule is on the server. No stat is classified server_side here.

Carriers were searched in the dump by stat id (`python scripts/client_dump.py search STAT`): the first is on a node and a soul core bond, the
second on a unique mod, `burning_damage_taken_+%` and `degen_effect_+%` only on buffs and on a mod type, and
`additional_elemental_damage_reduction_as_half_of_chaos_resistance` only on a mod type.
The sum of duration on you for elemental ailments (0x2752780) has four more terms that are not read, because no mod or node carries them (same search):
`elemental_ailment_duration_on_self_+%_while_holding_shield` (description only), `elemental_ailment_on_self_duration_+%_with_rare_abyss_jewel_socketed`
and `has_ignite_duration_on_self_as_all_elemental_ailments_on_self` (a mod type each), `duration_of_ailments_on_self_+%_per_fortification` (a mastery row).
Demonflame is the name of the buff `demon_form_buff` (BuffDefinitions).

## Real mods and nodes

`from_client` with the `leech` and defence constants (Sorceress level 80, Life 1071, no Energy Shield, resistances -50):

| Case | Worked out by hand | Engine |
|---|---|---|
| Ignite 200 per second, 4 s, every 4 s; Bleeding 100 per second, 5 s | fire 200 x 1.5 = 300; physical 100 | 300; 100; dead at 1071 / 400 = 2.6775 s |
| the same with node 372 (30% less Ignite magnitude), node 25211 (debuffs expire 25% faster), Bleeding taken as fire, 100 chaos per Endurance Charge (3), 5% of Life lost per second | Ignite 200 x 0.7 x 0.8 x 1.5 = 168; Bleeding 150 fire for 4 s; chaos 300; Life lost 53.55 | 168; 150 until 4 s; 300; 53.55 |
| chaos ground 100 per second with Heartstopper and node 27491 (5% bypass) | 50 for a second, then 150: 1 + 1021 / 150 = 7.8067 s | 50, 150, dead at 7.80666666667 s |

The class base snapshot was captured with the defence constants for this check (see Open in the spec).

## Coverage

`coverage_map.py --cache` on one collection of build 27491293, before (main 116ce3d, equal to its record) and after:

| | Before | After |
|---|---:|---:|
| modeled, all | 9220 (31.94%) | 9228 (31.97%) |
| modeled_declared, all | 230 | 353 |
| partial, all | 1422 | 1465 |
| missing, all | 17222 | 17048 |
| discovered, all | 9498 (32.90%) | 9506 (32.93%) |
| balanced | 26.81% | 26.82% |
| families mean | 26.66% | 26.74% |
| family "damage over time" | 83 of 317 (26.18%) | 91 of 317 (28.71%) |

Counting rule: modeled is only what the build supplies by itself (Life and Energy Shield lost per second). What acts on a declared source, count or
condition is modeled_declared. Mana lost, the damage taken stats (they also need `defence_stats=True`) and the buff skills (they need the skill
buffs snapshot) are partial. The Mana before Life stats are used and not claimed.

## Default unchanged

`scripts/check_client_score.py` (commands of `docs/evidence/P07/coverage-gap-cfbc04d/README.md`): records
`cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5`.
