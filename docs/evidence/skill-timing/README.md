# Skill timing: cooldown recovery, stored uses, skill effect duration and cost (#353)

Spec: `docs/specs/skill-timing.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-results.json` | PoB's cooldown, speed, mana and life cost and skill effect duration for 22 variants of Frost Bomb, Frost Wall and Arc (level 20), mod lines on an amulet |
| `oracle-rows.json` | the engine rows beside them (`scripts/check_timing_pob.py`, through `ClientScorer.score_timing`): 17 of 22 agree. 5 differ in one field by a rule the client states (`differs` names the field and the reason; any other field would be a `mismatch`): 4 durations, which the client rounds to a millisecond and the oracle up to its 33 ms tick, and 1 Mana cost, whose wording the oracle does not read |
| `real-score.json` | `scripts/check_timing_score.py`: the opt-in score on the real client snapshots (a Witch with passive nodes that carry the stats: Frost Bomb with 15 percent cooldown recovery, Bunkerbuster with Expert Planning, duration and cost nodes, Arc with cost nodes and cost converted to Life), with coverage before and after |

```
python -m pob2opt.catalog.skill_durations --install <PoE2 Steam dir> --tools <client tools>
python scripts/check_timing_pob.py --install <PoE2 Steam dir> --tools <client tools> --durations-hash <sha256 below> \
  --pob-results docs/evidence/skill-timing/pob-results.json --json docs/evidence/skill-timing/oracle-rows.json
python scripts/check_timing_score.py --install <PoE2 Steam dir> --tools <client tools> --durations-hash <sha256 below> \
  --json docs/evidence/skill-timing/real-score.json
```

To rerun PoB replace `--pob-results` by `--pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> --save-pob <absolute file>` (the `Pob2Engine` class, not the
MCP server; absolute paths, the engine changes the working directory; the script restarts the engine every 10 builds).

## What the oracle shows

* Cooldown: Frost Bomb (6 s, one stored use) with 15, 20, 50 and 25 percent recovery: the cooldown in seconds and the uses per second agree on every row,
  so the tick rounding (33 ms, up) is the same.
* Duration: Frost Bomb (secondary, 8 s) and Frost Wall (primary, 8 s) with 25 percent increased: the oracle rounds up to its tick, 8.019 and 10.032
  seconds. The client function has no tick, so since #388 the engine gives 8.000 and 10.000: these 4 rows differ by design (`pob-results.json` keeps the oracle's values).
* Cost: Arc (81 Mana). Increase, reduction, efficiency, their combinations, attack-only stats having no effect on a spell, 40, 50 and 100 percent converted to
  Life, Life efficiency, and the base Life cost equal to the base Mana cost: all agree, including the 40.5 tie (40 Mana, 41 Life), which the client's rounding explains (the Mana part truncates, the Life part rounds half away; see the spec). Differs: "increased Mana Cost
  Efficiency of Spells" (PoB does not read the wording; the client states the stat).
* No PoB row: added cooldown uses (PoB does not read the line) and Bunkerbuster, which PoB gives no cooldown.

Bunkerbuster in the real score (Expert Planning: +1 cooldown use and 30 percent recovery): 4 stored uses, cooldown 3.077 s, 0.25 to 0.325 uses per second, dps 59.8 to 77.7.

## Snapshot digest (identical on Python 3.10 and 3.12; `real-score.json` is byte-identical on both)

| Snapshot | SHA-256 |
|---|---|
| `catalog.skill_durations/1` (866 effects with a duration stat) | `6b9afab3b4e75339853d8df3ebf4dc25a4f4940c69b6c148511660536aae613b` |

## Coverage

`docs/evidence/COVERAGE-MAP/` is regenerated: overall 29.80% to 30.00% (modeled 8602 to 8661; 230 more units partial). Only cooldown recovery and added
uses count as modeled; duration and cost stats are partial. The skill timing family 41.45% to 43.99% and the leech, regeneration and recovery family
36.13% to 38.86% after the cooldown recovery stats moved. See the README there.
