# Item quality and the Marked enemy state (part of #305)

Opt-in; defaults, rule ids and pinned digests are unchanged (new snapshots and flags only). Spec: `docs/specs/client-score.md`, section "Item quality and the Marked enemy state".

## Client sources

Steam build as of `item_quality` `d16f4c0a307adaabb9a692df90069871aa20705ee3084243938b31889fb57d82` and `mark_effects` `dc2fcfa66e9c8e1a3dfa6bdf146cc02f6a46dcf29a1999ba8dcd1e4a7dcddff0` (`catalog.item_quality/1`, `catalog.mark_effects/1`).

* Maximum quality: `Metadata/Items/Weapons/AbstractWeapon.it` and `Metadata/Items/Armours/AbstractArmour.it`, `Quality { max_quality = 20 }`. The intermediate abstract items set none. Leaf base items have no `.it` file in the bundles (1836 of 1840 weapon and armour bases absent), so no per-base maximum.
* The client has no table of the quality effect (no `Quality` table, no GameConstants row). Stats `local_quality_does_not_increase_damage` and `local_quality_does_not_increase_defences` exist. The effect is a model choice.
* Mark: granted effect `WolfPounceMarkPlayer` (active skill `wolf_cross_slash_mark`, Predator's Mark), constant stats `skill_wolf_mark_damage_taken_+%_per_nearby_enemy` = 3 and `skill_wolf_mark_damage_taken_+%_cap` = 45. Description: "Marked target takes {0}% increased damage for each of its enemies within 6 metres of it, up to {1}%".

## Oracle

```
PYTHONPATH="pob2-optimizer;scripts" python scripts/check_quality_marks_pob.py --install $game --tools $tools \
  --pob-results docs/evidence/P09-QUALITY-MARKS/pob_results.json --json oracle-rows.json
```

`pob_results.json` is PoB 0.26.0 (2e216b1, `runs/p12-dev`, headless, not the MCP server); `oracle-rows.json` the 16 rows, all ok; `oracle.txt` is the output of the `--pob-results` rerun (16/16 ok). Drop `--pob-results` and pass `--pob-root runs/p12-dev` to rerun PoB. Items carry `Corrupted` so PoB keeps the written quality.

* Weapon (Sinister Quarterstaff, client base 54..90): increase/quality 0/0 54..90, 0/20 65..108, 25/0 68..113, 25/20 81..135, 100/20 130..216, 25/10 74..124, 25/7 72..120, 40/13 85..142. Engine equal on all 8.
* Armour (Full Plate 270, Ancestral Tiara 109): 270, 324, 486 (50 percent, q20), 522 (+20 flat, 50 percent, q20), 492 (q13), 228 and 187 (energy shield). Engine equal on all 7.
* Mark: the seed's enemy row `DamageTaken` 24 from `Skill:WolfPounceMarkPlayer`. Engine `min(3 x 8, 45)` = 24.

## Model choices for #135

* Quality is a multiplier on the whole local value (increase and flat included), not added to the local increase. The weapon form multiplies the physical range only; added elemental damage is not scaled.
* The mark's count is the caller's `counts` value. The client wording counts enemies within 6 metres of the marked target; the oracle reads 8 from PoB's `MinionPresenceCount` (PoB counts a different thing under the same mod), so the row proves the arithmetic and the cap, not what 8 stands for. A reference must state its count.
* In the seed the Pounce group is not the scored skill, so the engine cannot see it: the caller names it with `("Marked", "WolfPounceMarkPlayer")` and the count.
* Marked adds to Intimidated's increased damage taken; no effect rows scale it.

## Quality limits (searched in the client Mods table)

* `local_maximum_quality_+`: `RingImplicitMaximumQualityAdditional1/2` (+20, +25, ring implicits), `BowImplicitMaximumQualityReducedRange1` (-50 and a range), `EssenceBreach` (+20, an essence mod). `local_maximum_quality_is_%`: `RingImplicitMaximumQualityOverride1` (40), `UniqueMaximumQualityOverride1/2` (200, 40). None has a spawn weight. They are applied from the client data: maximum = group maximum plus the `+` mods, or the override value (the larger of several; the combination is not in the client, unverified against the game).
* `local_item_quality_+`: the stat exists, no Mods row carries it.
* `local_quality_does_not_increase_damage`: only the six `HarvestAlternateWeaponQuality*` mods (domain item, generation type 3, no spawn weight). An item carrying either `does_not_increase` stat is refused. `_defences`: no Mods row.
* A quality above the item's maximum refuses the whole build on purpose; the item is dropped from scoring, not clamped. Quality on jewellery refuses too. `defences()` does not use weapon quality (it changes no defence) but runs the same check on every worn item.

## Not done

* The seed's body armour is quality 22 with no maximum mod, so it refuses under the opt-in.
* Quality on shields and foci is the armour rule and is untested against PoB.
