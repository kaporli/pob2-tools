# Ascendancy notables and keystones (#381)

Spec: `docs/specs/ascendancy-rules.md`. Steam build 27491293.

| File | What |
|---|---|
| `units.md`, `units.json` | every stat of the 434 notable and 38 keystone units: node, status, and for the unscored ones the reason and the issue that owns the family |
| `score-audit.json` | ablation on the real client snapshots: each stat hidden from the rules, score with and without |

```
python scripts/check_ascendancy_score.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/ASCENDANCY-RULES/score-audit.json
python scripts/ascendancy_units.py --collection <coverage_map cache>/collection.json --json docs/evidence/ASCENDANCY-RULES/units.json \
  --md docs/evidence/ASCENDANCY-RULES/units.md
python scripts/ascendancy_stat_reads.py --index <stat_index.sqlite> --dump <client dump> --json <local file>
```

The audit takes minutes, nearly all of it the client capture; the scoring takes seconds. `catalog.ascendancy_rules/1` digest: `4b7770fa12a81f1b6adf4147920560cb2c7aedc2639bdd5b2cad52ceb3ed0a1c`.

## Result

On one cached collection, with and without the claims of this module, on main with #397, #398, #401, #403, #404, #407 and #408:

| | Before | After |
|---|---|---|
| Ascendancy notables, modeled | 77 of 434 (17.74%) | 121 of 434 (27.88%) |
| Ascendancy notables, modeled with a declared input | 6 | 16 |
| Ascendancy notables, partial | 47 | 56 |
| Ascendancy notables, missing | 298 | 236 |
| Keystones, modeled | 13 of 38 (34.21%) | 13 of 38 (34.21%) |
| Keystones, modeled with a declared input | 0 | 1 |
| Keystones, partial | 4 | 5 |
| Keystones, missing | 21 | 19 |
| Every unit, modeled | 11434 of 28867 (39.61%) | 11484 of 28867 (39.78%) |

The rest of the overall gain is the same stats on items and jewels. The audit wears each of those mods too. On an augment they are partial (they also
need the opt-in socketables); on a radius or Conqueror jewel, which the scorer refuses, they are missing.

A stat is claimed only if hiding it changes the DPS, the EHP or the time to death of some build of the audit: of the 74 stats a plan reads, 70 do so
on a node. The 4 that do not are partial, not modeled: Mana from maximum Life, the build up time of Jade, the body armour restriction, and damage that
bypasses Energy Shield (left unread on node 33570; it changes the score on the three item and augment mods that hold it). A stat with an unread line in its
wording is partial too (Tailwind, Arcane Surge, Wildsurge Incantation), and so is one that also names damage over time. The audit builds declare 4 hits
to kill and no Jade count. The gate of the Bonded lines is read by the socketables path:
`bonded_gate` in the audit has a build without and with its node.

## Not found in the executable

The stat index of #374 (`scripts/ascendancy_stat_reads.py`, output kept out of the repo) has 15 stats without a reference (no load of the index, no registration, no list): the effect of Small Passives and of rings and
amulets, the Jade maximum and build up time, damage from Mana while it is higher than Life, the delayed share of the Chronomancer, Life loss over 4 s,
the three per linked support stats, lucky physical damage, Tailwind on skill use, Concentration and its drain, the Adaptation gain. Searched by stat
id and index in the stat index, and by id in every file of the client dump: they occur only in `Stats`, the nodes and mods that hold them, their
descriptions, a buff definition (Jade maximum) and a timer row (Jade build up). Their rule is the stat description or the keyword popup. That is not proof that the
server applies them as worded.
