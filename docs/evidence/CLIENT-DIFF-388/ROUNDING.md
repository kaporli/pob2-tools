# Rounding (#388)

The 45 scored cases of the default parity check, run once per variant with the rule patched in memory. The accuracy and "more" roundings are applied,
they move no case. The minimum and maximum per damage type are not: they change the digest.

| Variant | Client function | Cases that move | Digest |
|---|---|---|---|
| Accuracy rounds half away from zero (engine: floor) | 0x270add0 | 0 of 45 | unchanged |
| Each "more" product rounds half away from zero (engine: half up) | 0x26460a0, 0x2648a40 | 0 of 45; the two differ only for negative exact halves | unchanged |
| Each damage type's minimum and maximum round to whole numbers, half away from zero, before mitigation | 0x2691a10 and siblings | 36 of 45 | `a38a2664b44a2368ce687cbc4678edb500fb5b1d8d67b7aa63ae23ba85693a66` |
| All three | | the same 36 | the same as above |

Projectile block is read only with the opt-in defence stats, so it cannot move this digest.

Statuses (37 ok) and ranked cases (28 of 45) stay the same in every variant. In the third variant 19 cases rise and 17 fall, the average hit moves by
0.15 on average and 0.54 at most, 15 cases move their DPS by more than 1%: the cases are small hits, so a fixed step is a large share. "Check" is
the DPS difference against the parity reference: 34 cases come closer and 2 move away (`spell_focus_final`, `mixed_09`, both already off by 19% and 67%).

| Case | Average hit | Change | DPS | Change | Check before | Check after |
|---|---|---|---|---|---|---|
| freezing_shards_nodes_weapon | 5.308 to 5.770 | +0.462 | 4.424 to 4.808 | +8.70% | -8.00% | +0.00% |
| spark_lightning_nodes | 7.913 to 7.630 | -0.283 | 11.305 to 10.900 | -3.58% | +3.71% | +0.00% |
| spell_staff_final | 9.755 to 10.080 | +0.325 | 12.194 to 12.600 | +3.33% | -3.22% | +0.00% |
| armour_breaker_flat_fire_nodes | 11.839 to 11.550 | -0.289 | 14.094 to 13.750 | -2.44% | +2.46% | -0.04% |
| firebolt_crit_nodes | 12.295 to 12.528 | +0.233 | 13.661 to 13.920 | +1.90% | -1.86% | +0.00% |
| ice_shot_elemental_nodes | 29.945 to 29.400 | -0.545 | 33.688 to 33.075 | -1.82% | +1.85% | -0.00% |
| tornado_shot_deadly_poison_pct_acc | 0.934 to 0.917 | -0.016 | 1.305 to 1.282 | -1.75% | +1.83% | +0.04% |
| spell_focus_final | 6.654 to 6.540 | -0.114 | 9.506 to 9.343 | -1.72% | -18.60% | -20.00% |
| bow_shot_bare | 23.263 to 23.625 | +0.362 | 29.078 to 29.531 | +1.56% | -1.53% | +0.00% |
| bow_shot_class | 8.700 to 8.576 | -0.124 | 10.733 to 10.580 | -1.43% | +1.45% | -0.00% |
| dagger_stab | 3.888 to 3.933 | +0.045 | 7.031 to 7.113 | +1.16% | -2.47% | -1.34% |
| fireball_fire_nodes | 14.595 to 14.445 | -0.150 | 12.162 to 12.037 | -1.03% | +1.04% | +0.00% |
| def_immunities | 6.181 to 6.243 | +0.062 | 7.255 to 7.329 | +1.01% | -1.05% | -0.05% |
| mixed_10 | 5.803 to 5.861 | +0.059 | 5.851 to 5.911 | +1.01% | -0.96% | +0.04% |
| fireball_controlled_destruction | 37.128 to 37.500 | +0.372 | 30.940 to 31.250 | +1.00% | -0.99% | +0.00% |
| fireball_spell_dmg_weapon | 23.775 to 23.540 | -0.235 | 19.813 to 19.617 | -0.99% | +1.00% | -0.00% |
| freezing_shards_controlled_destruction | 17.160 to 17.000 | -0.160 | 14.300 to 14.167 | -0.93% | +0.94% | -0.00% |
| boneshatter_phys_aspd | 16.653 to 16.800 | +0.147 | 15.148 to 15.282 | +0.88% | -0.88% | -0.00% |
| frostbolt_cold_nodes | 8.882 to 8.960 | +0.078 | 11.435 to 11.536 | +0.88% | -0.88% | -0.00% |
| mixed_02 | 4.187 to 4.151 | -0.036 | 4.725 to 4.684 | -0.86% | +0.91% | +0.04% |
| def_resists | 4.472 to 4.506 | +0.034 | 5.704 to 5.747 | +0.76% | -0.80% | -0.05% |
| mace_strike_bare_club | 17.724 to 17.850 | +0.126 | 25.687 to 25.870 | +0.71% | -0.76% | -0.05% |
| firebolt_cast_speed_ring | 14.137 to 14.040 | -0.097 | 17.122 to 17.004 | -0.69% | +0.69% | -0.00% |
| mixed_01 | 5.256 to 5.220 | -0.036 | 7.007 to 6.960 | -0.68% | +0.63% | -0.05% |
| lightning_arrow_phys_lightning | 29.736 to 29.925 | +0.189 | 34.494 to 34.713 | +0.64% | -0.63% | -0.00% |
| mixed_09 | 5.889 to 5.853 | -0.036 | 6.913 to 6.871 | -0.62% | -66.72% | -66.93% |
| spell_area_phys | 14.359 to 14.445 | +0.086 | 11.966 to 12.037 | +0.60% | -0.59% | +0.00% |
| bow_shot_phys_flat | 58.489 to 58.800 | +0.311 | 70.215 to 70.588 | +0.53% | -0.49% | +0.04% |
| frostbolt_cold_flat_res_pen | 18.897 to 18.816 | -0.081 | 23.621 to 23.520 | -0.43% | +0.43% | +0.00% |
| spark_added_lightning_amulet | 24.352 to 24.297 | -0.055 | 34.789 to 34.710 | -0.23% | +0.23% | +0.00% |
| firebolt_elemental_focus | 17.786 to 17.820 | +0.034 | 19.762 to 19.800 | +0.19% | -0.19% | +0.00% |
| arc_cold_fire_mix | 18.458 to 18.475 | +0.017 | 16.780 to 16.796 | +0.09% | -0.09% | +0.00% |
| lightning_arrow_conc_area | 13.870 to 13.860 | -0.010 | 15.950 to 15.938 | -0.08% | +0.08% | +0.00% |
| bow_shot_aspd_crit | 12.876 to 12.868 | -0.008 | 15.864 to 15.854 | -0.06% | +0.06% | -0.00% |
| fireball_witch_ring_amulet | 18.861 to 18.872 | +0.011 | 15.718 to 15.727 | +0.06% | -0.06% | -0.00% |
| mace_strike_phys_pct | 29.909 to 29.925 | +0.016 | 43.347 to 43.370 | +0.05% | -0.10% | -0.05% |

## Sheet or hit?

Known: 0x2691a10 and its siblings round the scaled part of each damage type to a whole number, 0x2699570 adds the whole unscalable part and stores
the result as a stat (`main_hand_minimum_fire_damage` and siblings). That stat feeds the total damage, the average hit (0x275b560), the mitigated
estimates, the ailment displays, and one stat that is no display: `minimum_unscalable_added_fire_damage_to_add_to_oil_ground_ignite` (0x2707c30),
which no other function in the executable reads. The stat index holds no reader of the damage stats that rolls a hit.

Inferred: the server rolls a hit between these whole numbers. The client holds the values and an effect built on them, not the roll. Nothing found
says otherwise.

## The two cases that move away

Both miss rows the default score lists as unapplied; both are unranked and already allowed mismatches in `check_client_score.py`. No arithmetic is wrong.

* `spell_focus_final`: five passives gain elemental damage as extra damage. The engine's 1.11 to 11.1 lightning rounds to 1 to 11. With 6% gained
  as each element the reference has 1 to 12 lightning, 0 to 1 fire, 0 to 1 cold: 7.5 x 1.09 = 8.175, its average hit.
* `mixed_09`: Avatar of Fire converts 75% of the damage to fire and the rest is not dealt. 16.98 to 28.3 physical becomes 13 to 21 fire:
  17 x 1.0405 = 17.6885, the reference's average hit. The keystone is modeled on the opt-in keystone path only.
