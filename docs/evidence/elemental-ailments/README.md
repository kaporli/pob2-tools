# Shock, chill, freeze and electrocute (#344)

Spec: `docs/specs/elemental-ailments.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-results.json` | PoB hit ranges, crit, speed, shock chance on hit and crit, shock duration and effect, freeze buildup and duration, the chill gate, for 12 variants of Arc and Frostbolt (level 20), enemy level 82 |
| `oracle-rows.json` | the engine rows beside them (`scripts/check_elemental_pob.py`): 10 of 12 agree to 1e-9 relative, 2 differ by a rule the client states (`differs` gives the reason) |
| `real-score.json` | `scripts/check_elemental_score.py`: the opt-in score on the real client snapshots (a Witch with the passive nodes that carry the stats; a lightning skill, a cold skill, a lightning skill with electrocute allowed and an Electrified Impale explosion), coverage before and after, the survival effect |

```
python -m pob2opt.catalog.elemental_ailments --install <PoE2 Steam dir> --tools <client tools> --out elemental.json
python scripts/check_elemental_pob.py --snapshot elemental.json --pob-results docs/evidence/elemental-ailments/pob-results.json \
  --json docs/evidence/elemental-ailments/oracle-rows.json
python scripts/check_elemental_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot elemental.json \
  --json docs/evidence/elemental-ailments/real-score.json
```

To rerun PoB replace `--pob-results` by `--pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> --save-pob <absolute file>` (the `Pob2Engine` class, not the
MCP server; absolute paths, the engine changes the working directory; the script restarts the engine every 12 builds).

## Snapshot digest (identical on Python 3.10 and 3.12)

| Snapshot | SHA-256 |
|---|---|
| `catalog.elemental_ailments/1` (46 stat ids, 24 constants, 12 popups, 6 buff rows, two monster threshold tables) | `b14082c3d8693b7082eea8c220b5e99e0b2fbf94a3f4a0042adc37e9ac88ce92` |

## Coverage

`docs/evidence/COVERAGE-MAP/` is regenerated: overall 18.86 to 19.88 percent (modeled 5443 to 5738); the family "shock, freeze, chill and electrocute" 0.65 to
25.82 percent. See the README there.
