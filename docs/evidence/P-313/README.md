# P-313: level of granted and triggered skills (#313)

Spec: `docs/specs/granted-skill-level.md`. Steam build 27491293, snapshot `catalog.granted_skills/1`
(`8d2a588972c735fd23aa34a5bf6e5c4f41b8f1477dcf0604d7970098630bfe27`). Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-levels.json` | PoB's level of every active skill for each synthetic build (and the Fire Mastery control) |
| `oracle-rows.json` | the engine level beside it (`scripts/check_granted_skill_level_pob.py`): 25 of 25 counted rows agree, 2 recorded |

```
python scripts/check_granted_skill_level_pob.py --install <PoE2 Steam dir> --tools <client tools> \
  --pob-results docs/evidence/P-313/pob-levels.json --json docs/evidence/P-313/oracle-rows.json
```

To rerun PoB replace `--pob-results` by `--pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> --save-pob <absolute file>`
(the `Pob2Engine` class, not the MCP server; give absolute paths, the engine changes directory).

## Result

* Tree-granted Herald (node 34817) and its explosion skill, Dreamer's Wrath: engine and PoB agree at character levels 60, 77, 78, 83,
  84, 90 and 100 (levels 14, 17, 18, 18, 19, 20, 20). The level is the highest gem level whose player level requirement the character
  meets, capped at the gem's natural maximum (20).
* Item-granted Grasp of Darkness, stated level 19: 17, 18, 18, 19, 19 at 77, 78, 80, 84, 90. The stated level is a caller input; the
  client tables hold none.
* Level stats on the Herald at character level 80 (base 18): node 63074 (+1 Chaos skills) gives 19, an item with +2 Attack skills 20,
  an item with +1 all skills 19, on both the Herald and its explosion skill. All equal.
* Chaos Mastery linked to the Herald: PoB 18, engine 19. A Fire Mastery control (Fireball at 15) gives 16 in PoB, so PoB applies support
  level stats in general. Why it does not for Chaos Mastery is unverified. The two rows are recorded, not counted.

## Coverage of the hit and timed models (character level 80, item grants at stated level 20)

346 of 346 granted primary active effects have typed damage, cost and timing rows at the resolved level. 1 of 78 granted additional
effects does (Dreamer's Wrath is not one of them): the existing snapshots link only the primary effect of each gem.
