# Recovery timeline, wider flask stats, item requirement rules (#332, #352, #354)

Specs: `docs/specs/sustain.md`, `docs/specs/item-properties.md`. Steam build 27491293.

| File | What |
|---|---|
| `score.json` | `scripts/check_sustain_score.py` on the live client: for each modeled stat, one client item mod or node that carries it, scored with and without the stat. 79 change the survival timeline, 1 stat has no item mod or node. The same for the 10 modeled stats of `combat.equipment_counts`: all change the score |

```
python -m pob2opt.catalog.sustain --install <PoE2 Steam dir> --tools <client tools> --out sustain.json
python -m pob2opt.catalog.item_properties --install <PoE2 Steam dir> --tools <client tools> --out itemprops.json
python scripts/check_sustain_score.py --install <PoE2 Steam dir> --tools <client tools> --json score.json
```

## Snapshot digests

| Snapshot | SHA-256 |
|---|---|
| `catalog.sustain/1` (154 stats, 58 item-domain flask mods, the leech and flask bodies) | `8ce9de2130d15f6ef99e501f5ec17b4db08405f17406b6af48b5b624455cab81` |
| `catalog.item_properties/2` (1788 base rows, 99 stat texts, class flags, support gem colours, mods by resistance tag) | `333d9660643119633942726e138c945b68221c91f64ddec4d011e0be9b7d68e6` |

The snapshots hold client text and are not committed.

## Coverage

Of the first model: same collection before (main 4a6496c, same modeled counts as the record on main) and after.

| Family | Before | After |
|---|---|---|
| overall | 9748 of 28867 (33.77%) | 10037 of 28867 (34.77%) |
| flasks and charms | 387 of 743 (52.1%) | 452 of 741 (61.0%) |
| item properties | 292 of 565 (51.7%) | 303 of 552 (54.9%) |
| leech, regeneration and recovery | 439 of 1103 (39.8%) | 597 of 1102 (54.2%) |
| life, mana and energy shield pools | 1049 of 1592 (65.9%) | 1086 of 1597 (68.0%) |

A unit's family depends on its status, so the family sizes move a little.

## Oracle

`scripts/check_item_properties_pob.py` on the saved rows of `docs/evidence/item-properties/`: 17 of 17 agree with the new snapshot and rounding. The recovery
timeline, the martial-weapon increase and the melee rules have no reference row.
