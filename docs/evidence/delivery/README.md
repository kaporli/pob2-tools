# Skill delivery evidence (#361)

Spec: `docs/specs/delivery-model.md`. Steam build 27491293. Sources: client tables, stat descriptions and the executable (static
analysis only). No Path of Building data is used.

| File | What |
|---|---|
| `delivery-snapshot.json` | `catalog.delivery/1`, SHA-256 `3ccd44c8c0ec53b88e1540c3f2c00370f6fe7e546144485c4f0426c5012538cf`: the popup rules, the 28 vocabulary stats with their client wording, the skill flags per stat set of 150 effects (15 `projectiles_can_shotgun`, 135 `always_pierce`) |

The geometry the model uses is the pinned `catalog.skill_geometry/4` snapshot (`e235ab94...`, `docs/evidence/P07/geometry-2e216b1/skill_geometry_4.json`).

## Reproduce

```
python -m pob2opt.catalog.delivery --install <PoE2 Steam dir> --tools <client tools> --out delivery.json
```

`from_client(..., hashes={..., "delivery": "3ccd44c8...", "skill_geometry": "e235ab94..."})` enables `ClientScorer.score_delivery`.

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

## Searched and not settled by the client files read

* When pierce is rolled (per target, per projectile or per use): searched KeywordPopups `Pierce` and `Surpassing`, CharacterPanelStats rows 548
  and 549, the stat wording of `base_chance_to_pierce_%`, and the registration of `display_projectile_number_of_targets_to_pierce`
  (0x101871, calc 0x27b6660, reads `virtual_projectiles_cannot_pierce`, `virtual_always_pierce`). Not settled; the model rolls once per use
  (model choice). The calc function was not analysed.
* How shotgunning projectiles spread over the targets: the Projectile popup says only that the skill is the exception. Model choice.
* Projectile count and chain final multipliers (`combined_projectile_count_+permyriad_final`, `combined_chain_count_+%_final`): seen as
  inputs of derived stats in the executable, not read by the model.

Nothing here is recorded as server-side.

## Coverage (`docs/evidence/COVERAGE-MAP/`)

| | before | after |
|---|---|---|
| projectiles, chain and fork | 15.88% (154 of 970) | 24.43% (237 of 970) |
| area, range and geometry | 34.36% (335 of 975) | 37.95% (370 of 975) |
| overall pooled | 30.00% (8661) | 30.41% (8779) |
| partial units | 911 | 1059 |

## Default unchanged

Parity `scripts/check_client_score.py` (commands of `docs/evidence/P07/coverage-gap-cfbc04d/README.md`, without `--supports v3`):
records `cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5`, 28 of 45 ranked, on Python 3.12 and 3.10.

## Live check

`from_client` with the `delivery` and `skill_geometry` hashes, Sorceress level 50, six targets on a line 1.5 m apart, enemy level 50:
Spark level 10 scores 6 projectiles, 1 hit on the primary (no shotgun flag) and 6 hits in all; Arc level 10 with a declared
`base_additional_chain_chance_%` 50 expects 7.5 chains. Fireball part 1 has no area radius and is refused (its radius is on another part).
