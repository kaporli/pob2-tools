# Block, parry and active defence (#372)

Spec: `docs/specs/block.md`. Steam build 27491293.

| File | What |
|---|---|
| `block-snapshot.json` | `catalog.block/1`, digest `0dcc4cab6f0d3d1573e2fae132c8e5e9ef3c441acd9ab902df182b0e7d7a0c48` |
| `exe-rules.json` | `scripts/check_block_rules.py`: 18 functions with the stats and constants they load, 7 stats no function loads |
| `real-score.json` | `scripts/check_block_score.py`: the score on the real client snapshots |

```
python -m pob2opt.catalog.block --install <PoE2 Steam dir> --tools <client tools> --out docs/evidence/BLOCK-372/block-snapshot.json
python scripts/check_block_rules.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl --json docs/evidence/BLOCK-372/exe-rules.json
python scripts/check_block_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot docs/evidence/BLOCK-372/block-snapshot.json \
  --json docs/evidence/BLOCK-372/real-score.json
```

## Why so few units counted

3 of 468 units. The #316 rules (`combat/defence_taken.py`) read block and deflection rows only with the stat lexicon 4 and
`defence_stats=True`, and never claimed a stat in the coverage map. They also could not change a score: the enemy profile's hit declares no
kind, and block and deflection apply only to a hit that does. Local block of a shield was refused as item-local. Parry and Runic Ward had no
model.

## Searches

* No reader of `virtual_block_recovery_+%` (index 16499) or `block_recovery_+%`: the only load of the first is its registration. The dump has
  the stat text and no rule or duration for it. Taken as server-side or unused; the stat stays missing.
* `parry_stun_threshold_+%_during_parry`, `block_%_damage_taken_from_elemental`, `base_damage_%_deflected_vs_crit`,
  `additional_block_chance_%_when_in_off_hand`, `energy_shield_gained_on_block`: no function loads their index. The model follows their stat
  texts. How the server combines them is not visible: an open check.
* Which shield grants Parry or Raise Shield: searched ModGrantedSkills, implicit mods, ItemClasses, the item type files and the popups. Only
  the popups state it.
