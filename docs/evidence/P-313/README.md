# P-313: level of granted and triggered skills (#313)

Spec: `docs/specs/granted-skill-level.md`. Steam build 27491293, snapshot `catalog.granted_skills/2`
(`8a926262bd1e8795ffbc9ff187c0719c137cddd44a95a0a00786df40aa3a555c`). Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-levels.json` | PoB's level of every active skill for each synthetic build (and the Fire Mastery control) |
| `oracle-rows.json` | the engine level beside it (`scripts/check_granted_skill_level_pob.py`): 31 of 31 counted rows agree, 2 recorded |
| `level-stats.json` | the client classification of every level-modifier stat id, the client strings kept as evidence, Chaos Mastery's type lists and text |
| `additional-effects.json` | `scripts/check_additional_effect_replay.py`: the /2 snapshot digests and the score status of each of the 78 additional effects |

```
python scripts/check_granted_skill_level_pob.py --install <PoE2 Steam dir> --tools <client tools> \
  --pob-results docs/evidence/P-313/pob-levels.json --json docs/evidence/P-313/oracle-rows.json
python scripts/check_additional_effect_replay.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/P-313/additional-effects.json
```

To rerun PoB replace `--pob-results` by `--pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> --save-pob <absolute file>`
(the `Pob2Engine` class, not the MCP server; give absolute paths, the engine changes directory).

## Level oracle

* Tree-granted Herald (node 34817) and its explosion skill, Dreamer's Wrath: engine and PoB agree at character levels 60, 77, 78, 83, 84, 90 and 100
  (levels 14, 17, 18, 18, 19, 20, 20). The clamp by the character's level has no client text; PoB confirms it.
* Item-granted Grasp of Darkness, stated level 19, with the clamp on (`item_gate=True`, as PoB does): 17, 18, 18, 19, 19 at 77, 78, 80, 84, 90.
  Without the clamp (the default) the stated level stands: 19 at 80.
* Level stats on the Herald at character level 80 (base 18): node 63074 (+1 Chaos skills) 19; +2 Attack skills 20; +1 all skills 19; +1 Herald skill
  gems 19 on the Herald and on Dreamer's Wrath (the gem's level); +1 Fire skills and +1 Projectile skills no change. All equal.
* Chaos Mastery linked to the Herald: client text "Supports [Chaos] Skills, granting them an additional level", allowed `Chaos`, excluded
  `SingleLevelSkill` (`level-stats.json`): the engine gives 19. PoB gives 18. A Fire Mastery control (Fireball at 15) gives 16 in PoB, so PoB applies
  support level stats in general; why it does not for Chaos Mastery is unverified. The two rows are recorded, not counted.

## Additional effects (gem_links2)

`catalog.skill_costs/2` `c97ed38f...`, `skill_timing/2` `9b47d245...`, `action_profiles/2` `44b7d9be...`, `typed_damage/4` `1d0fbf62...`,
`skill_conversions/3` `e03249d4...` (full digests in the spec). All 424 granted active effects (346 primary, 78 additional) have rows at the
resolved level. Scored as a one-skill Monk build: 0 of 78 additional effects score. Reasons: 35 no `Hit` type, 28 weapon requirement, 9 payment
components, 5 no resolved spell damage, 1 skill damage conversion. Dreamer's Wrath (`HeraldOfChayulaActivePlayer`, level 18) has its rows in all
four snapshots and is refused by the hit model with "no direct hit tag" (opt-in test `test_client_dreamers_wrath_has_rows_and_reaches_the_hit_model`
passes against the client). The /1 and /3 snapshots have no row for it.

## Digests unchanged

Parity `scripts/check_client_score.py` (docs/evidence/P07/coverage-gap-cfbc04d/README.md commands, with and without `--supports v3`): records
`cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5` (28 of 45 ranked, TotalEHP equal on 42) on Python 3.12 and 3.10, as before.
