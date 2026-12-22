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

* Block recovery: `virtual_block_recovery_+%` (index 16499, function 0x272de70) adds `stun_recovery_+%` and `block_recovery_+%`; its index is
  loaded only where it is registered. The dump (searched "block_recovery" and "Block Recovery") has the character panel row
  `CharacterPanelStats` BlockRec, the passive `block19` and the stat texts, and no duration it scales. What it changes is not visible in the
  client; the stat stays missing. The stat index of the executable (#374, which also covers data
  arrays and links) agrees: nothing reads the derived stat. Its array hits for index 23 (0x4a5ca90, 0x4a5cab8) are item class numbers.
* `parry_stun_threshold_+%_during_parry`, `block_%_damage_taken_from_elemental`, `base_damage_%_deflected_vs_crit`,
  `energy_shield_gained_on_block`: "no reference found" in the same index. The model follows their stat texts.
  `additional_block_chance_%_when_in_off_hand` is not loaded either, but is registered as the off hand alias of `additional_block_%`. How the server combines them is not visible: an open check.
* Which shield grants Parry or Raise Shield: searched ModGrantedSkills, implicit mods, ItemClasses, the item type files and the popups. Only
  the popups state it.
