# Block, parry and active defence (#372)

Spec: `docs/specs/block.md`. Steam build 27491293.

| File | What |
|---|---|
| `block-snapshot.json` | `catalog.block/1`, digest `a3a987ba5ea998fbd04fd70dbc89c03c39c9467059b28a5b05dddb7b284ed49b` |
| `exe-rules.json` | `scripts/check_block_rules.py`: 18 functions, whether they load the stats and constants of the rule, 7 stats no function loads. `--addresses` adds the addresses, for local use |
| `real-score.json` | `scripts/check_block_score.py`: the score on the real client snapshots |

```
python -m pob2opt.catalog.block --install <PoE2 Steam dir> --tools <client tools> --out docs/evidence/BLOCK-372/block-snapshot.json
python scripts/check_block_rules.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl --json docs/evidence/BLOCK-372/exe-rules.json
python scripts/check_block_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot docs/evidence/BLOCK-372/block-snapshot.json \
  --json docs/evidence/BLOCK-372/real-score.json
```

## Why so few units counted

3 of 468 units when the issue was opened. The #316 rules (`combat/defence_taken.py`) read block and deflection rows only with the stat lexicon 4 and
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

## Order of the per-N% block stats

Every stat of the dump named per N% block chance (searched `per_N%...block` in the Stats table), B the block chance, v the value:

| Stat | Function | Order |
|---|---|---|
| `damage_+%_with_shield_skills_per_2%_attack_block` | 0x26b0100 | B x v / 2, truncated |
| `non_skill_all_damage_%_to_gain_as_fire_+_per_2%_attack_block_chance` | 0x265ff70 | v x B / 2, truncated |
| `spell_damage_+%_per_5%_block_chance` | 0x26bf9c0 | B / 5 truncated, x v |
| `attack_damage_+%_per_5%_block_chance` | 0x26c2e00 | B / 5 truncated, x v |
| `chance_to_block_attack_damage_per_5%_chance_to_block_on_equipped_shield_+%` | 0x263a070 | shield block / 5 truncated, x v |

The stats per 1% have no order. The engine counted whole steps for all of them; `modifiers.Share` now multiplies first for the two per 2% stats.
0x27aa580 only asks whether `x%_of_armour_applies_to_elemental_damage_per_5%_chance_to_deflect_each_hit` is there.

## Coverage

One client collection, counted with and without the claims of `combat/block.py`:

| | Before (main with #399) | After |
|---|---|---|
| Block, parry and active defence | 16 of 471 (3.4%) | 280 of 471 (59.4%) |
| All units modeled | 9751 of 28867 (33.78%) | 10073 of 28867 (34.89%) |
| Balanced | 27.73% | 28.64% |

322 units become modeled and 104 partial. No unit loses its status and none changes family.

Partial, with the reason in the map: stats of socketed augments and their Bonded stats (`raw_stats` reads nodes, item mods and jewels), radius
and unique jewels (refused by the scorer), the implicit of a spear (see below), stats that need a declared condition or count, stats that need an
active block Recently, the off hand alias of `additional_block_%`, `global_always_hit` (18 units) and `consume_parried_on_hit` (3). The evade cap,
"cannot evade", Glancing Blows and the lucky deflect stats are claimed by `combat/client_rules.py` (#388) and not again here.

## On the real client snapshots

`real-score.json`: a level 90 Warrior with a one hand mace (Mace Strike), a shield and one passive per stat, against the natural level 82
monster hitting every 0.7 s. "Hits" is the number of enemy hits survived, "covered" the share of the build's rows that count.

| Case | dps | Hits | Covered |
|---|---|---|---|
| Buckler, no passives, Strike | 7.92 to 7.92 | 1.01 to 1.26 | all |
| Buckler, passives, Strike or Projectile | 7.92 to 7.92 | 1.01 to 1.25 | 3 to 9 of 17 |
| The same, Spell (not blockable) | 7.92 to 7.92 | 1.01 to 1.01 | 3 to 3 of 17 |
| Tower shield, Strike | 7.92 to 7.92 | 1.01 to 1.31 | 3 to 9 of 17 |
| Tower shield raised on every 4th hit | 7.92 to 4.66 | 1.01 to 1.43 | 3 to 10 of 17 |
| Buckler, evasion body armour and Runic Ward boots | 7.92 to 7.92 | 1.10 to 1.50 | 3 to 12 of 17 |
| Buckler with a local block modifier | 7.92 to 7.92 | 1.01 to 1.31 | 0 to all |
| A skill that always hits | 19.79 to 23.82 | 1.01 to 1.26 | all |

This Warrior survives one hit, so nearly every active block fills the Heavy Stun bar and no number of Parries gives more dps: the stats of
Parry are not read here. `test_the_number_of_parries_is_the_best_of_all` covers builds where Parry pays.

No spear can be scored by the engine: the implicit
`SpearImplicitDisplaySpearThrow1` has no stat and `catalog.implicits` refuses it. That is outside this change and stays open.
