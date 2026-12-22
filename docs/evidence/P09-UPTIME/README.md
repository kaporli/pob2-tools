# P09-UPTIME: condition uptime from the build's own sources (#309)

Spec: `docs/specs/condition-uptime.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-charge-inputs.json` | PoB `PowerChargesMax`, `FrenzyChargesMax`, `EnduranceChargesMax` and the three durations for ten amulet variants |
| `oracle-rows.json` | the engine rows beside them (`scripts/check_condition_uptime_pob.py`): 30 of 30 agree |

```
python scripts/check_condition_uptime_pob.py --install <PoE2 Steam dir> --tools <client tools> \
  --pob-results docs/evidence/P09-UPTIME/pob-charge-inputs.json --json docs/evidence/P09-UPTIME/oracle-rows.json
```

To rerun PoB replace `--pob-results` by `--pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> --save-pob <file>` (the `Pob2Engine` class,
not the MCP server; give absolute paths, the engine changes directory).

## Client facts (`catalog.charge_sources/2`, digest `284ae8dc4e6c197bb701c0551b3a7973bb839ad60155024fb3a5a6c59815edb1`)

* Maximum of each charge type: 3 (`Character.ot`).
* "Recently": ClientStrings `TutorialPanelGlossaryContent80`, "within the last four seconds".
* 22 generator stat ids at the first version (31 in /2) (the ones with no English text, such as `add_frenzy_charge_on_kill`, are classified by id only and flagged `classified_by_id`), 3 additional-charge stats, 5 duration stats, 3 maximum stats: all present in the `Stats` table; text kept in the snapshot.
* No base charge duration found (Character.ot and its parent `nothing`, GameConstants, the BuffTemplates rows of the charge buffs, stat descriptions,
  ClientStrings). It is a declared scenario value. PoB's base is 15 s.

## Oracle result

PoB computes no charge uptime. It computes maximum and duration per charge type, and those are compared: ten variants (none, +max of each type,
duration of each type, a type-neutral duration, and mixes) x three types. Maximum equal in all 30. Duration equal in all 30 after PoB's floor to whole
seconds (the engine keeps 20.25 where PoB shows 20). The engine's declared base is PoB's 15 s, so this checks the composition of the increases:
a type's increases and the all-charge increases add, and `max_<type>_charges` rows add to the base 3.

The distribution of the charge count, the recently uptimes, Full Life, Herald and the mixture are checked by unit tests with stated values
(`tests/unit/test_condition_uptime.py`): for example 0.5 gains per second for 4 seconds is Poisson mean 2, so P(0) = e^-2 and
P(3 or more) = 1 - 5 e^-2; 2 hits a second at 10 percent crit per hit over 4 seconds is 8 trials, so "haven't crit recently" is 0.9^8 = 0.430, not the Poisson e^-0.8 = 0.449 (the 30 percent crit case: 0.7^8 = 0.0576, not e^-2.4 = 0.0907).

## Worked example (synthetic fixture, not a real build)

Supports with `per frenzy charge` (10 percent increased damage), `while at maximum frenzy charges` (20 percent more), `if you've dealt a
critical hit recently` (50 percent more) and `while affected by a herald` (40 percent more); declared kill rate 0.5 per second, a declared
frenzy source of 100 percent on kill, base duration 10 s, Herald declared 1.

| Condition | Uptime | Basis |
|---|---|---|
| frenzy charges, average count | 2.960 of 3 | sources (shared expiry; 2.828 with the "independent" reading, the default before #363) |
| while at maximum frenzy charges | 0.9799 | sources (0.8753 independent) |
| critical hit recently | 0.3366 | sources (1 - (1 - p)^n over the trials of 4 seconds) |
| while affected by a herald | 1.0 | declared |

Community score (no condition declared) 47.25 dps; uptime-weighted 119.85 dps (116.73 independent).

## Follow-up: Flicker Strike under uptime, supports, soul cores, periodic generators

| File | What |
|---|---|
| `flicker-rows.json` | 12 rows (`scripts/check_consuming_uptime_pob.py`): engine weighted dps against the saved PoB Flicker rows at the forced count where generation is certain |
| `greentusk-frenzied-riposte.json` | real client: the stats read for a worn `GreentuskUnique` and the Frenzied Riposte support, and the resulting frenzy charge state |

```
python scripts/check_consuming_uptime_pob.py --install <PoE2 Steam dir> --tools <client tools> <check_client_score hashes> \
  --charges-hash e0faffe6fe6e30f8fe1110fac2c464bd354f27601da1e3c634ea00fa09f19c9a --uptime-hash 284ae8dc4e6c197bb701c0551b3a7973bb839ad60155024fb3a5a6c59815edb1 \
  --json docs/evidence/P09-UPTIME/flicker-rows.json
```

The snapshot is `catalog.charge_sources/2` (31 generator stats, 5 periodic, 7 skip-consume, 5 supports, 117 mods, 9 soul cores), digest `284ae8dc4e6c197bb701c0551b3a7973bb839ad60155024fb3a5a6c59815edb1` on Python 3.10 and 3.12.

Client facts for Greentusk on Master at Arms: Master at Arms is the Duelist ascendancy start node (no stats). Greentusk is the unique mod
`GreentuskUnique` (`local_unique_greentusk`, "All Hits count as Consuming the Parried Debuff while in your Main Hand"). The charges come
from the support Frenzied Riposte (`consume_parry_debuff_on_hit_to_gain_X_frenzy_charges` = 1, "Consumes Parried on Hit to grant 1 Frenzy Charge").
The soul core "Legacy of Greentusk" gives only parry duration and area. Real client, a Flicker Strike weapon, 0.70 hits a second, 15 s: frenzy average 2.9998 of 3
(shared expiry, the default since #363; 2.998 independent).

Oracle result: 12 of 12 rows agree (no generator = PoB at 0 charges; a charge per strike = PoB at 3 and, with two more maximum charges, at 5).
The earlier 30 of 30 maximum and duration rows still agree. Partial generation, skip consume and ageing are unit tests with stated values
(`tests/unit/test_charge_generators.py`).
