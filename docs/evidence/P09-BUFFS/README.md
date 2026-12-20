# P09-BUFFS: buffs and persistent effects granted by skills (#320)

Spec: `docs/specs/skill-buffs.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-results.json` | what PoB puts on the player or the enemy for each row (gain as Chaos, banner rows, curse resistance, Direstrike) |
| `oracle-rows.json` | the engine rows beside them (`scripts/check_skill_buffs_pob.py`): 13 of 13 compared rows agree, 2 engine-only rows listed |

```
python scripts/check_skill_buffs_pob.py --install <PoE2 Steam dir> --tools <client tools> \
  --pob-results docs/evidence/P09-BUFFS/pob-results.json --json docs/evidence/P09-BUFFS/oracle-rows.json
```

To rerun PoB replace `--pob-results` by `--pob-root <PoB 0.26.0 checkout> --pob2-mcp <pob2-mcp checkout> --save-pob <file>` (the `Pob2Engine`
class, not the MCP server).

Snapshot `catalog.skill_buffs/1`, digest `635f993d59f4eff61b729397ee4a521e2b8c1ea50c53a88ce0acb73a7f7d62d8` (339 buff skills, 74 supports
that fit them; same on Python 3.10 and 3.12). Client facts parsed from `KeywordPopups`: Purple Flame 7% of damage as extra Chaos, 10 stacks,
8 s; curse effect 15 / 30 / 50 percent less on Magic / Rare / Unique; curse limit 1; Flame colours Red, Blue, Purple (no split).

PoB inputs: one socket group per row, 'Is Banner Planted?' for the banner, 'Is the enemy a Boss?' None (Normal) or Pinnacle (Unique), 'Purple
Flames collected' for the stacks, Low Life for Direstrike. Rows where the engine goes beyond PoB: War Banner attack speed (client text, no PoB row).
