# Held buffs on the live client (#351)

Kind of evidence: a dev run of the engine on the live client (Steam build 27491293). No Path of Building data. Spec: `docs/specs/held-buffs.md`.

```
PYTHONPATH="pob2-optimizer;scripts" python scripts/check_held_buffs_score.py --install <game> --tools <tools> --json docs/evidence/held-buffs/real-score.json
```

`real-score.json` holds a level 90 Witch with Arc and a level 90 Monk with a quarterstaff and Tempest Flurry, both against a Unique level 82
enemy: the 15 skills, every Archon kind and every event support one at a time, and the stat sweeps. The script fails when a case is refused or
when more of a helpful stat lowers the damage per second. Result: every case scored, every sweep flat or rising.

The builds have no gear or passives besides the quarterstaff, so read the numbers as ratios. Arc deals 305.2 damage per second alone.

| Case | dps | Why |
|---|---:|---|
| Pinnacle of Power | 442.5 | 45 percent more, held all the time (12 s against a 4 s cooldown) |
| Pyromantic Pact | 402.9 | 32 percent gained as fire on full Mana |
| Blessing of Lunaris | 366.8 | half the time up, 5 percent of the time spent using it |
| Archon, any elemental kind | 330.6 | 25 percent more for 10 of every 30 seconds |
| Unbound Avatar | 305.2 | the bare build almost never gives an ailment |

Tempest Flurry deals 121.3 alone and 195.7 with Charged Staff.

Rows named `node` allocate a real passive, with no scenario stat: each one is read from the build and moves the damage or the resistances. Rows
named `armour` wear one armour and evasion body armour (230 armour, 215 evasion): Wind Dancer gives 221 evasion, Arctic Tomb 239 armour, Charge
Regulation 276 and 258. Time of Need gives 77.5 Life per second, too little to survive this enemy; the unit test holds a case it does survive.

The defence rows are the same with the sustain and aura opt-ins on, off, or one of them on (checked by hand on this build). Rows named `wears`
put an event support on the skill itself: the hit model refuses each one.

The four `mana` rows add maximum Mana or lower the cost. They fall: both effects count the Mana spent against the maximum.
