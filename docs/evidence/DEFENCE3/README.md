# Mana pace, hits taken by state and kind, Thorns (#316): evidence

Client build 27491293, static analysis. Rules and model choices: `docs/specs/mana-pace.md`, `docs/specs/hit-taken.md`.

| File | Content | Script |
|---|---|---|
| `real-score.json` | every claimed stat, scored on the client snapshots with and without it, per kind of carrier (mod, node, socketed core, Bonded line) | `scripts/check_defence3_score.py` |
| `no-reader.json` | the search for claimed stats that no function of the executable reads | `scripts/check_defence3_readers.py` |

```
python scripts/check_defence3_score.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/DEFENCE3/real-score.json
python scripts/check_defence3_readers.py --analysis <pob2-exe-analysis/27491293> --exe <PathOfExileSteam.exe> --dump <pob2-client-dump/27491293> --json docs/evidence/DEFENCE3/no-reader.json
```

## Live check

113 stats with a carrier, each kind of carrier on its own: all change the dps or the survival, none is refused. 26 claimed stats have no item mod,
node or core in the snapshots. The four Lightning Resistance pair stats change the hits of `score()`.

The case of each stat was scored again with `defence_stats=True` and the ascendancy rules on. The hits are equal except on six carriers
(`options_differ`). Each of those has another stat that those options read: Adaptations, armour of a Normal body armour, doubled chaos resistance,
Pain Attunement, Block. That the other stat makes the difference was not isolated. Flasks, `sustain`, `score_block` and damage over time
were not on in this comparison.

`from_client(defence_stats=True)` and all options together build and score on the live client: `scripts/check_scorer_options.py --only defence_stats all`.

## Stats without a reader

20 claimed stats have no reader in the stat index. The search in 162671 decompiled functions and in the executable's text: 10 have no code that
uses their number, and none is named in the executable. The other 10 share their number with arguments of other functions. Those opened are text
lookups by row (0x28380a0, 0x28386d0, 0x2838780) and a flag set (0x14ebb0); the rest were not opened. The dump has them in `Mods` or
`PassiveSkills`. That the server reads them is an inference, not checked. Their rule is the stat text.

## Coverage

`modeled` units on one collection, engine/auras3 f14400c3 against this branch: 11857 to 12596 of 28867 (41.07% to 43.63%).
`modeled_declared` 850 to 866, `partial` 4210 to 3794, `missing` 11190 to 10876.

| Family | Before | After | Units |
|---|---|---|---|
| Life, Mana and Energy Shield pools | 1097 | 1483 | 1597 |
| Damage taken, reflect and Thorns | 445 | 647 | 760 |
| Skill timing | 525 | 586 | 1244 |
| Penetration and conversion | 403 | 437 | 615 |
| Critical strikes | 356 | 381 | 450 |
| Armour break and enemy debuffs | 252 | 275 | 351 |
| Item properties | 304 | 310 | 555 |
| Movement and travel | 121 | 123 | 576 |
