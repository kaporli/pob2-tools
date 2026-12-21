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
| `catalog.spirit_reservation/2` (#351 part 2: adds the decoded Life chain addresses, `exe_life`) | `82718f2950d5dc259bd6173715460b4e85cb8780a6e8ad6e208dd0b71b106620` |

`real-score.json` was rerun with `/2`: every row is equal to the `/1` run; only the `spirit` pin changed. `oracle-rows.json` and `pob-results.json`
are the PoB comparison made with `/1`; `/2` changes no row there (no compared row reserves Life or reads the stats decoded in part 2).

## Coverage

`docs/evidence/COVERAGE-MAP/` is regenerated: overall 29.26 to 29.80 percent (modeled 8447 to 8602); the family "auras, buffs and reservation" 2.43 to 11.97 percent (37 to 182 of 1520 units).
