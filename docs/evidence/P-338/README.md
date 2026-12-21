# P-338: Dreamer's Wrath scored from client data (#338)

Spec: `docs/specs/dreamers-wrath.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `snapshot.json` | `catalog.dreamers_wrath/1` (`2317fb7d6dee5a16b0c29c5500d710b26449492be25a7058415cde059b8c7212`): the three stat sets of the Herald gem, the timing and cost columns, skill types, the stat texts, the Consume, Decay, Herald and Killing Blow popups, the buff text |
| `score.json` | `scripts/check_dreamers_wrath_score.py`: the opt-in score on the real client snapshots for 12 rows (below), with the pins |
| `pob-results.json` | PoB's Herald level, Dreamer's Wrath use rate and explosion (crit, crit multiplier, average hit with 100 and 200 chaos damage added as its base) for 10 synthetic builds |
| `oracle-rows.json` | the engine rows beside them and every comparison (`scripts/check_dreamers_wrath_pob.py`): 40 of 50 agree, the 10 use-rate rows differ by a constant factor |

```
python -m pob2opt.catalog.dreamers_wrath --install <PoE2 Steam dir> --tools <client tools> --out snapshot.json
python scripts/check_dreamers_wrath_score.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/P-338/score.json
python scripts/check_dreamers_wrath_pob.py --install <PoE2 Steam dir> --tools <client tools> \
  --pob-results docs/evidence/P-338/pob-results.json --json docs/evidence/P-338/oracle-rows.json
```

To rerun PoB replace `--pob-results` by `--pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> --save-pob <absolute file>` (the `Pob2Engine`
class, not the MCP server; absolute paths; the script restarts the engine every 6 builds). Each script takes several minutes (the client
captures).

## Pins (identical on Python 3.10 and 3.12)

| Snapshot | SHA-256 |
|---|---|
| `catalog.skill_costs/2` | `c97ed38f28df1168a92309d16ccf2c1ef082bf7dd1bbaca43020fb67d70ffbf2` |
| `catalog.skill_timing/2` | `9b47d24521da8714b3d6fb3107898e9e51340df0a37a7c7c800b5006e928968e` |
| `catalog.action_profiles/2` | `44b7d9bec44a4126a43be8ca458904ec7aa1c5b6addb95452ffce9c85916bb0d` |
| `catalog.typed_damage/4` (support catalog v4) | `fa652e04435b2e0bb7bddfbce33711f0f4c02a3dfe04b449bcea739182d22161` |
| `catalog.skill_conversions/3` | `e03249d4c8c4a4c9b2cf35ff152e83d6a6a6cdfaa5dc68b902c4c359966bddf8` |
| `catalog.ailments/1` | `91f155cc4b0f366c4f5d19f6ba0bc4d82502c7e9ab593ed8514a579dcef34edc` |
| `catalog.skill_dot/2` | `77afac2b047e941eaa2f714f694bcd639ca87d4cf4efbd0884b9cd9be7838094` |
| `catalog.granted_skills/2` | `8a926262bd1e8795ffbc9ff187c0719c137cddd44a95a0a00786df40aa3a555c` |
| `catalog.dreamers_wrath/1` | `2317fb7d6dee5a16b0c29c5500d710b26449492be25a7058415cde059b8c7212` |

The scorer is `from_client(..., supports="v4", passives="v4", round3=True, links2=True)` with these and the reference run's other pins. No default
pin or digest changes: the opt-in snapshots exist only when their hashes are given.

## Score (Monk, level 80, Mace Strike, nodes 32771 and 34817, enemy level 82)

Herald level 18 at character level 80 (`combat.granted`, node 34817; Chaos Mastery on the Herald gives 19). Mace Strike hits 82 percent of the time and
takes 0.69 s; Dreamer's Wrath takes 0.6 s. 1 chaos damage per Decay, 14 percent crit, 2x crit multiplier, 11 percent increased Chaos Damage from
node 32771: 1.2654 damage per Decay.

| Row | Herald level | Decay per attack | Attacks counted | Decay consumed | Damage per use | Explosion dps | Main attack dps | Total dps | Coverage |
|---|---|---|---|---|---|---|---|---|---|
| one_attack_in_the_immunity (1 attacks) | 18 | 69.700 | 0 | 0.000 | 0.000 | 0.000 | 4.129 | 4.129 | 1 to 1 |
| two_attacks (2 attacks) | 18 | 69.700 | 1 | 69.700 | 88.198 | 44.545 | 5.380 | 49.925 | 1 to 1 |
| three_attacks (3 attacks) | 18 | 69.700 | 2 | 139.400 | 176.397 | 66.066 | 5.985 | 72.051 | 1 to 1 |
| five_attacks (5 attacks) | 18 | 69.700 | 4 | 278.800 | 352.794 | 87.110 | 6.576 | 93.686 | 1 to 1 |
| ten_attacks (10 attacks) | 18 | 69.700 | 9 | 627.300 | 793.785 | 105.838 | 7.102 | 112.940 | 1 to 1 |
| chaos_mastery_level_19 (5 attacks) | 19 | 77.900 | 4 | 311.600 | 394.299 | 97.358 | 6.576 | 103.934 | 1 to 1 |
| chaos_damage_node (5 attacks) | 18 | 69.700 | 4 | 278.800 | 394.112 | 97.312 | 6.576 | 103.888 | 1 to 1 |
| area_damage_node (5 attacks) | 18 | 69.700 | 4 | 278.800 | 384.577 | 94.957 | 7.234 | 102.191 | 1 to 1 |
| decay_nodes (5 attacks) | 18 | 93.398 | 4 | 373.592 | 472.743 | 116.727 | 6.576 | 123.303 | 1/3 to 1 |
| increased_decay_inflicted (5 attacks) | 18 | 104.550 | 4 | 418.200 | 529.190 | 130.664 | 6.576 | 137.240 | 1 to 1 |
| contagion_inflicts_decay (5 attacks) | 18 | 69.700 | 4 | 421.998 | 533.996 | 131.851 | 6.576 | 138.427 | 1 to 1 |
| node_not_allocated | refused: the build does not allocate node/34817, which grants the Herald of Chayula | | | | | | | | |

* A first attack lands 0.69 s after the explosion, inside the 1 s immunity (Consume popup), so it adds no Decay: one attack per pop consumes 0.
  Each further attack adds 69.7 (85 Decay per hit x 0.82).
* `decay_nodes` (nodes 21377 and 45922, 17 percent increased Decay inflicted each): the hit model has no consumer for the `DecayInflicted` row, so the
  two rows were unapplied (coverage 1/3). The Decay layer reads them (x1.34) and the score counts them as applied: 3 of 3. Only these stats and the rows
  the explosion hit applied move; nothing else is counted.
* The explosion's modifiers are the explosion's own: `chaos_damage_node` (13 percent) and `area_damage_node` (10 percent) raise the damage per
  Decay, the first without touching Mace Strike.

## PoB parity (10 synthetic Monk builds: base, character level 100, and nodes or lines for chaos, attack, general, area, melee, crit damage, attack speed, all)

PoB's explosion is the Herald's second stat set with a known amount of chaos damage added as its base (the damage of the stat set itself is 0; the
Decay is not modelled). Enemy level 82, no boss, chaos resistance 0. PoB's regular nodes are given as the custom modifier lines they carry
(its allocation adds the nodes of the path); the engine allocates the same nodes by id.

| Quantity | PoB | Engine | Rows |
|---|---|---|---|
| Herald level | 18 (20 at character level 100) | the same | 10 of 10 agree |
| Explosion crit chance | 14 percent | 14 percent | 10 of 10 |
| Explosion crit multiplier | 2 (2.15 with +15 crit damage) | the same | 10 of 10 |
| Damage per added chaos (slope of the average hit) | 1.2654 base, 1.4136 chaos, 1.3794 attack, general or area, 1.28871 crit damage, 1.78794 all; melee no effect | the same to 1e-6 | 10 of 10 |
| Dreamer's Wrath use rate | 1.00 per second (1.06 with 6 percent attack speed) | 1.667 (1.7667) | 0 of 10: constant factor 5/3 |

The use rate differs by the base use time only: PoB 1 s (`CalcOffence.lua` 3083 to 3085: 1 / (`AttackRate` or 1); its `attackTime` is read at
line 2779 in the off hand pass), the client 600 ms. The executable settles it (layout-inferred, read by address): `main_hand_total_base_attack_duration_ms`
(around RVA 0x27110c0) takes `active_skill_base_attack_time_override`, then the cast time if `cast_time_overrides_attack_duration`, then
`main_hand_base_weapon_attack_duration_ms` (the 500 ms of the set, only the fallback), then the unarmed time; the setter at 0x229f15e fills the
override from `GrantedEffectsPerLevel.AttackTime`. 600 ms applies and PoB's 1 s is a PoB artefact. Attack speed scales both alike. No PoB row for the Decay consumed, the damage per use, the immunity or
the rotation (PoB does not model them); `tests/unit/test_dreamers_wrath_score.py` states their values and checks the committed rows against the
rotation arithmetic.
