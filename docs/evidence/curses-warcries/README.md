# Curses and warcries (#368)

Spec: `docs/specs/curses-warcries.md`. Steam build 27491293. `catalog.curse_warcry/3` hash: see `snapshot` in `real-score.json`.

| File | What |
|---|---|
| `real-score.json` | `scripts/check_curse_warcry.py`: each curse, mark and warcry and two cases of curses on the player scored on the client snapshots, and one before and after row per claimed stat |
| `exe-stat-loads.json` | `scripts/exe_stat_loads.py`: indices and `mov edx` loads of 20 curse, mark and warcry stats |

```
export PYTHONPATH="pob2-optimizer;scripts"
python scripts/check_curse_warcry.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/curses-warcries/real-score.json
python scripts/exe_stat_loads.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl --json docs/evidence/curses-warcries/exe-stat-loads.json <stat ids of the file>
```

The check fails when a stat changes nothing. Each stat is tried from a passive node, from a worn client mod and in a support that carries it; only a stat
with neither a node nor a wearable mod is tried as a declared row.

## Coverage

| | Before (main at 1c38afe) | After |
|---|---|---|
| Family "curses, marks and warcries" as recorded | 13 of 559 (2.33%) | 120 of 674 (17.80%) |
| Same family with the warcry skills moved in, no new claim | 13 of 674 (1.93%) | 120 of 674 (17.80%) |
| "triggers and meta skills" | 74 of 1281 (5.78%) | 74 of 1166 (6.35%) |
| Overall modeled | 9092 of 28867 (31.50%) | 9200 of 28867 (31.87%) |
| Overall partial | 1325 | 1419 |
| Overall modeled_declared | 224 | 224 |
| Balanced | 26.34% | 26.76% |

Measured on a cached live collection; without the claims of this work it gives main's record (9092 modeled, 1325 partial).

Second part (marks, curses on hit and on the player), before is main at 9fc0cb0:

| | Before | After |
|---|---|---|
| Family "curses, marks and warcries" | 120 of 674 (17.80%) | 172 of 674 (25.52%) |
| Family, partial / modeled_declared / missing | 90 / 12 / 437 | 172 / 5 / 322 |
| Overall modeled | 10052 of 28867 (34.82%) | 10104 of 28867 (35.00%) |
| Overall partial / modeled_declared | 2369 / 250 | 2451 / 243 |
| Balanced | 28.65% | 28.77% |

Same cached collection for both, with the unused skills marked from the client dump. The stats that act on every mark are partial: 4 of 5 marks are scored.

* Marks in `real-score.json`: Sniper's Mark is not used on the slow mace hit (8.01, 7.70 with it): one crit in three marks does not pay 0.5 s of use. The other marks
  are scored on a caster with 50 or 100 times its bare damage, which stands for gear: without it the bar never fills, and the mark only costs its use time.
* 37 units of curses on the player are `modeled` with the scenario input as the reason: which curses the enemy or the map keeps on the player.
* About 85 of the units still missing are movement while acting (`can_perform_skill_while_moving` and three stats of movement speed, 21 each), and about 40 are display and
  rule flags: neither is a rule of this family.

* The units of 7 warcry skills (115) moved here from "triggers and meta skills": they carry `EmpowersOtherSkill` but are used by hand. That lowers this family's
  share from 13/559 to 13/674 before any claim, and raises the triggers family's share with nothing newly modeled there.
* A stat is `modeled` when `score_curses` applies it for any main skill. Warcry stats are all `partial`: the main skill must be a Melee Attack or Slam.
* `score_curses` needs two snapshots, `curse_warcry` and `buffs`. `curse_effect_+%` and the curse limit already act in `score()` with `buffs` alone.
* `empowered_attack_damage_+%` is read for the empowered uses and stays `modeled_declared` in the map.

## Searched and not found in the client

| Question | Searched | Result |
|---|---|---|
| When a player recasts a curse or a warcry | dump search `curse`, `warcry`, KeywordPopups `Curse`, `Warcry`, `Hex` | no rule; engine choices 1 and 5 |
| Which curse goes over the curse limit | exe index: `number_of_additional_curses_allowed` and its sums 0x27c3710 and 0x27c3660, the `_on_self` stat (no reference); the `BuffDefinitions` of the curses (one MergeMode and one class for all); dump search `curse` in the texts | the client counts the limit and says one curse by default; nothing says which one is replaced: engine choice 9 |
| Whether players can get the Witch Hunter mark | dump: `ActiveSkills.DisplayedName` and its gem's item name | both carry the client's unused marker: left out of the count of marks |
| `warcry_count_power_from_enemies` | exe index 11082 | one byte match, no `mov edx` load; no effect found, not modeled |
| `mark_effect_+%` | exe index 12218: references, array items and constants all empty; dump search `mark_effect` | mods, passives, one quality row and the character panel use it; no function of the client reads it, no rule for rounding: engine choice 13 |
| Curse effect and duration on self, unaffected and immune | exe index: the sums 0x27d9150, 0x2734600, 0x27f2800, 0x27cca70 and their readers | registered, never read by the client: engine choice 16 |
| The curse on hit stats, `curse_on_block_enfeeble_chance_%` | exe index; dump search `curse_on_hit`, `curse_on_block` | no reference in the executable; two stats state a level, the others none anywhere: declared |
| `you_are_cursed_with_despair` | exe index 13935; dump search `cursed_with_despair` | the client reads it for a sum of curse effect (0x27f0000) and states no level; not modeled |
| Curse on Hit support | dump search `curse on hit` | only the tutorial text `metadata/ui/ingamestate/tutorialpanel/curses.ui`; no such support gem in the coverage collection |
| `warcries_have_infinite_power` | exe index 11136 (load 0x1d98a58); dump: Stats and one ModType row | read by the client, on no mod or node in the collection; not modeled |

No item is recorded as server-side.

## Default unchanged

Parity `scripts/check_client_score.py` (command of `docs/evidence/P07/coverage-gap-cfbc04d/README.md`): records
`cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5`.
