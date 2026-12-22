# Ascendancy notables and keystones (#381)

Spec: `docs/specs/ascendancy-rules.md`. Steam build 27491293.

| File | What |
|---|---|
| `units.md`, `units.json` | every stat of the 434 notable and 38 keystone units: node, status, and for the unscored ones the reason and the issue that owns the family |
| `score-audit.json` | ablation on the real client snapshots: each stat hidden from the rules, score with and without |
| `stat-reads.json` | every stat of the rules in the executable's stat index (#374): index, status, functions that read it; for a stat without one, the dump files that hold its id |

```
python scripts/check_ascendancy_score.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/ASCENDANCY-RULES/score-audit.json
python scripts/ascendancy_units.py --collection <coverage_map cache>/collection.json --json docs/evidence/ASCENDANCY-RULES/units.json \
  --md docs/evidence/ASCENDANCY-RULES/units.md
python scripts/ascendancy_stat_reads.py --index <stat_index.sqlite> --dump <client dump> --json docs/evidence/ASCENDANCY-RULES/stat-reads.json
```

The audit takes minutes, nearly all of it the client capture; the scoring takes seconds. `catalog.ascendancy_rules/1` digest: `4b7770fa12a81f1b6adf4147920560cb2c7aedc2639bdd5b2cad52ceb3ed0a1c`.

## Result

On one cached collection, with and without the claims of this module:

| | Before | After |
|---|---|---|
| Ascendancy notables, modeled | 38 of 434 (8.76%) | 114 of 434 (26.27%) |
| Ascendancy notables, modeled with a declared input | 5 | 10 |
| Ascendancy notables, missing | 365 | 289 |
| Ascendancy notables, partial | 9 | 14 |
| Keystones, modeled | 6 of 38 (15.79%) | 6 of 38 (15.79%) |
| Keystones, modeled with a declared input | 0 | 1 |
| Keystones, partial | 4 | 6 |
| Every unit, modeled | 9220 of 28867 (31.94%) | 9342 of 28867 (32.36%) |

The rest of the overall gain is the same stats on items, jewels and augments. The audit wears each of those mods too. One unit of them, the
radius jewel mod for damage taken from Mana, follows the map's rule of counting by stat id, but the scorer refuses radius jewels.

A stat is claimed only if hiding it changes the DPS, the EHP or the time to death of some build of the audit: 74 of 77 do. The 3 that do not
(Mana from maximum Life, the build up time of Jade, the body armour restriction) are partial, not modeled. A stat with an unread line in its wording
is partial too (Tailwind, Arcane Surge, Glancing Blows, Wildsurge Incantation). The gate of the Bonded lines is read by the socketables path:
`bonded_gate` in the audit has a build without and with its node.

## Not found in the executable

`stat-reads.json` has 15 stats without a reference (no load of the index, no registration, no list): the effect of Small Passives and of rings and
amulets, the Jade maximum and build up time, damage from Mana while it is higher than Life, the delayed share of the Chronomancer, Life loss over 4 s,
the three per linked support stats, lucky physical damage, Tailwind on skill use, Concentration and its drain, the Adaptation gain. Searched by stat
id and index in the stat index, and by id in every file of the client dump: they occur only in `Stats`, the nodes and mods that hold them, their
descriptions, a buff definition (Jade maximum) and a timer row (Jade build up). Their rule is the stat description or the keyword popup. That is not proof that the
server applies them as worded.
