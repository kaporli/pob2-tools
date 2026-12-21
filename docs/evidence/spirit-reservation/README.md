# Spirit, reservation and auras (#351)

Spec: `docs/specs/spirit-reservation.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-results.json` | PoB's Spirit and reserved Spirit for 24 rows (skill, supports, custom modifier lines) |
| `oracle-rows.json` | the engine rows beside them (`scripts/check_spirit_pob.py`): 23 of 23 compared rows agree, 1 engine-only row (Dominating Aura, not in PoB) |
| `real-score.json` | `scripts/check_spirit_score.py`: the opt-in score on the real client snapshots (a Witch, level 90, campaign Spirit 100: no reservation, one Herald, buff-layer auras, Skeletal Warriors with the minion model (2 free minions) and with 5 declared, four reservations refused for 120 over 100, the same with a Spirit node or a Herald efficiency node) and the audit of all 339 buff skills through the buff layer, with what each reserves |

```
python scripts/check_spirit_pob.py --install <PoE2 Steam dir> --tools <client tools> --pob-results docs/evidence/spirit-reservation/pob-results.json \
  --json docs/evidence/spirit-reservation/oracle-rows.json
python scripts/check_spirit_score.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/spirit-reservation/real-score.json
```

To rerun PoB replace `--pob-results` by `--pob-root <PoB 0.26.0 checkout, absolute> --pob2-mcp <pob2-mcp checkout> --save-pob <absolute file>` (the `Pob2Engine`
class, not the MCP server; absolute paths).

## Snapshot digest (identical on Python 3.10 and 3.12)

| Snapshot | SHA-256 |
|---|---|
| `catalog.spirit_reservation/1` (159 granted effects, 16 base items, the executable steps) | `9baf7779f67a1b85ddd1371a20cde9d386ed2938a19d85c546e4dd09703368a7` |

## Coverage

`docs/evidence/COVERAGE-MAP/` is regenerated: overall 27.06 to 27.54 percent (modeled 7811 to 7951); the family "auras, buffs and reservation" +140 modeled units (172 of 1519 after the merge).
