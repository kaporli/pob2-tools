# Skill delivery evidence (#361)

Spec: `docs/specs/delivery-model.md`. Steam build 27491293. Sources: client tables, stat descriptions and the executable (static
analysis only). No Path of Building data is used.

| File | What |
|---|---|
| `delivery-snapshot.json` | `catalog.delivery/1`, SHA-256 `7c53c4c71e5a7964970d3777155cd25ec2c00335018f3ff7d8d1d0456268f135`: the popup rules, the 28 vocabulary stats with their client wording, the skill flags per stat set of 174 effects (15 `projectiles_can_shotgun`, 135 `always_pierce`, 25 `projectiles_crossbow_barrage`, 11 of them with `crossbow_barrage_uses_manual_cooldown_each_time`) |

The geometry the model uses is the pinned `catalog.skill_geometry/4` snapshot (`e235ab94...`, `docs/evidence/P07/geometry-2e216b1/skill_geometry_4.json`).

## Reproduce

```
python -m pob2opt.catalog.delivery --install <PoE2 Steam dir> --tools <client tools> --out delivery.json
```

`from_client(..., hashes={..., "delivery": "7c53c4c7...", "skill_geometry": "e235ab94..."})` enables `ClientScorer.score_delivery`.

## Client sources

* KeywordPopups rows 66 (Chain), 67 (Pierce), 68 (Fork), 69 (Split), 76 (Projectile), 156 (Return), 667 (Surpassing).
* CharacterPanelStats, tab `SkillProjectiles`: rows 544 to 557 list the stats the character sheet shows for delivery (`NumProjectiles`,
  `Split`, `Pierce`, `PierceChance`, `Fork`, `Chain`, `Return`, `Shotgun`). Row 557 `Shotgun` shows `projectiles_can_shotgun`.
* `Data/StatDescriptions/stat_descriptions.csd`: the wording of each vocabulary stat (`catalog.delivery.VOCAB`).

## Executable (stats by Stats row + 1; registrar `0x1426398f0`)

Derived stats whose registration lists the stats read here (`catalog.delivery.EXECUTABLE`):

| Derived stat | Registration RVA | Calc RVA | Reads |
|---|---|---|---|
| `virtual_chance_to_fire_1_additional_projectile_%_with_rollover` | 0xf5e40 | 0x278e750 | `chance_to_fire_1_additional_projectile_%_with_rollover`, `..._with_bow_attacks` |
| `virtual_chance_to_fire_2_additional_projectiles_%` | 0xf5f40 | 0x278e810 | `spell_skills_fire_2_additional_projectiles_final_chance_%`, `projectile_attacks_%_chance_to_fire_2_additional_projectiles_while_moving` |
| `virtual_projectile_chance_to_fork_%` | 0x108a90 | 0x27ca940 | `projectile_chance_to_fork_%`, `projectiles_fork_chance_%_if_youve_dealt_melee_hit_recently` |
| `virtual_chance_to_fork_extra_projectile_%` | 0x126160 | 0x2826750 | `chance_to_fork_extra_projectile_%`, `chance_to_fork_extra_projectile_%_per_10_tribute` |
| `virtual_always_pierce` | 0x1018d0 | 0x27b6800 | `always_pierce`, `projectiles_pierce_while_phasing` |
| `unscaled_number_of_chains_for_projectiles_from_modifiers` | 0xf6b91 | 0x2790750 | `intermediary_number_of_chains_from_modifiers`, `number_of_additional_chains_for_spell_projectiles`, `arrow_chains_+`, `skill_projectiles_are_arrows` and two phasing stats |

The registrations confirm which stats feed each count and that the bow and spell variants join the general stat. The calculating functions
were not disassembled: the arithmetic comes from the popups (Surpassing, the 100% cap) and is marked as such in the spec.

## Executable: when the chances roll (static analysis)

| What | RVA | Finding |
|---|---|---|
| `display_projectile_number_of_targets_to_pierce` calc | 0x27b6660 | 0 under `virtual_projectiles_cannot_pierce`; else `projectile_number_of_targets_to_pierce`, plus `unscaled_number_of_additional_projectiles` when projectile modifiers apply to pierce, scaled by 10000 + `combined_projectile_count_+permyriad_final` in that case. A display value: no chance is read there. |
| Pierce chance roll | 0x1cf376c in 0x1cf3390 | reads `base_chance_to_pierce_%`, adds floor(p / 100) to the action object's +0x6e0, rolls the rest through a roll callback, +1 on success. |
| Fork chance roll | 0x1cf395e in 0x1cf3390 | reads `virtual_projectile_chance_to_fork_%`, sets the fork flag +0x6e2 on success. Same function also rolls `projectile_randomly_fork_chain_or_pierce` (a draw of 0 to 299: 200 and up sets the fork flag, 100 to 199 adds one at +0x6da, below 100 adds one pierce). |
| Pierce getter | 0x1cf8250 | `projectile_number_of_targets_to_pierce` + the rolled +0x6e0. |
| Projectile chances | 0x1d7c05c, 0x1d7c0ca in 0x1d7bf80 | the Surpassing 1-projectile chance adds floor(p / 100) and a 0 to 99 roll to +0x3c4; the 2-projectile chance adds 2 on a 0 to 99 roll. |
| Chain chance | 0x1d7c2a6 in 0x1d7bf80 | reads `additional_chain_chance_%` (registered at 0xf6acd, calc 0x2790630: lightning, local attack and base chain chances summed), +1 to +0x3cc on a 0 to 99 roll. |
| Fork event | 0x1d022c0 | spawns 2 projectiles at an angle of pi/2 radians (0x1d022f3) scaled by `forking_angle_+%`; `virtual_chance_to_fork_extra_projectile_%` (0x1d02362) at 100 or more gives 3, else a 0 to 99 roll (0x1d023f0) gives 3. Called from 0x1cf90aa, 0x1cfc331, 0x1d0ec29. |
| Shotgun flag | 0x1d0d5b0 | virtual getter returning `projectiles_can_shotgun` (in five vtables). |

The functions at 0x1d7bf80 and 0x1cf3390 work on one object type (the stats accessor through +0x1cc, the same fields +0x124, +0x168,
+0x3a0, +0x3f8), which holds the use's added projectiles (+0x3c4) and chains (+0x3cc) as well as the rolled pierce (+0x6e0) and fork flag
(+0x6e2); its constructor at 0x1cf2090 is called from many skill implementations. So the pierce, fork, chain and projectile chances are
rolled once per use and shared by its projectiles, as the model computes them. The extra projectile when forking is rolled per fork event;
the model rolls it once per use (model choice, exact for one projectile).

## Searched and not settled by the client files read

* How shotgunning projectiles spread over the targets: the Projectile popup says only that the skill is the exception; the flag's getter
  is at 0x1d0d5b0 and its callers go through vtables, not traced. Model choice (the geometry stacking).
* The roll callback used by the pierce and fork chances (+0x10 of the object at +0x38 of the caller): not disassembled; the arithmetic
  is taken as the other rolls' (a chance out of 100), which the Surpassing popup states.
* Projectile count and chain final multipliers (`combined_projectile_count_+permyriad_final`, `combined_chain_count_+%_final`): seen in
  the executable, not read by the model.

Nothing here is recorded as server-side.

## Coverage (`docs/evidence/COVERAGE-MAP/`)

Every stat the model reads is read only in a case, so it is `partial` and the coverage numbers do not move: modeled 8739 (30.27%) before and
after, partial 922 to 1187 (+265: 146 in "projectiles, chain and fork", 119 in "area, range and geometry").

## Default unchanged

Parity `scripts/check_client_score.py` (commands of `docs/evidence/P07/coverage-gap-cfbc04d/README.md`, without `--supports v3`):
records `cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5`, 28 of 45 ranked, on Python 3.12 and 3.10.

## Live check

`from_client` with the `delivery` and `skill_geometry` hashes, Sorceress level 50, six targets on a line 1.5 m apart, enemy level 50:
Spark level 10 scores 6 projectiles, 1 hit on the primary (no shotgun flag) and 6 hits in all; Arc level 10 with a declared
`base_additional_chain_chance_%` 50 expects 7.5 chains. Fireball part 1 has no area radius and is refused (its radius is on another part).
