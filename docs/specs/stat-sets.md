# Skills with multiple stat sets (#229)

Rule `typed-hit/2` on schema `catalog.typed_damage/2` lets a request pick one
stat set (a "part") of a skill. It keeps every `catalog.typed_damage/1` field
and adds `parts`. `typed_damage/1` and `base_damage/1` snapshots behave as
before: a level with additional sets is refused ("multiple stat sets require
ownership rules") and any `part` other than 1 is refused.

## Reader

`chayula_dat.mjs --sets` is a superset of `--extended` and also selects
`GrantedEffectStatSets` `Label`, `UseSetAttackMulti`, `IgnoredStats` and
`GrantedEffectLabels` (`Id`, `Text`). `--extended` output is unchanged, so the
typed/1 digest still reproduces. Capture with
`python -m pob2opt.catalog.stat_sets --install $game --tools $tools`.

## Parts

`GrantedEffects.StatSet` is part 1. `AdditionalStatSets` gives parts 2..n in
list order. For each level row with additional sets, `parts` holds one entry
per additional set:

`effect_id`, `level`, `part`, `set_row`, `set_id`, `label` (text or null),
`use_set_attack_multi`, `ignored` (stat ids), `stat_level_row`,
`multiplier_bp`, `spell` and `status`.

* The set's `GrantedEffectStatSetsPerLevel` row is the one with the same
  `StatSet` and `GemLevel` that lists the effect. Missing: `no stat level`.
  Not listing the effect: `unlisted stat level`. The primary level must also
  resolve (`unresolved primary level`). Duplicate rows already fail the capture.
* `multiplier_bp` is `10000 + BaseMultiplier` of the set row. A zero
  `BaseMultiplier` gives 10000.
* `spell` is the merged spell damage range: base set values first, then the
  set's, as PoB concatenates them. A damage stat on both sides, or an invalid
  value, gives `invalid damage stats` and no range.
* A set with `BaseMultiplier` 0 and no damage stat of its own at that level
  has `no damage evidence`. It is recorded, not modeled.

### PoB quirk

PoB `skills.lua` has two branches for set index above 1. With
`UseSetAttackMulti` it exports `BaseMultiplier / 10000 + 1`. Without it, it
first sums the skill's multiplier with `BaseMultiplier / 10000`, then
overwrites that sum with the same `BaseMultiplier / 10000 + 1`. Both branches
export the set row's value alone, so `use_set_attack_multi` is recorded but
does not change `multiplier_bp`. This follows what PoB exports. It is not
corrected.

## Replay

`HitRequest.part` defaults to 1.

* Part 1 resolves the primary set exactly as in typed/1, also on skills with
  additional sets.
* Part k above 1 uses that entry's `spell` and `multiplier_bp`. Weapon
  ranges, supports, mitigation, follow-ups, timing, costs and weapon
  requirements are those of the primary effect.
* Attack parts keep the attack rules: a part with its own damage stats is
  refused ("additional damage rules"). Spell parts keep the unit multiplier
  rule: a nonzero `BaseMultiplier` on a spell part is refused.
* Refusals, each with its own reason: `invalid stat set part` (not an int or
  below 1), `unknown stat set part`, `stat set part: <status>` for every
  status except `ok`, `stat set part ignores damage stats` when `ignored`
  holds a `spell_{minimum,maximum}_base_<type>_damage` stat.
* The snapshot is refused at load if `parts` does not hold exactly parts
  2..n for every level, or an entry is malformed.

## PoB parity

`scripts/compare_typed_exports.py` adds a `sets` pass when the snapshot has
`parts`. It reads `statSets[k].levels[L].baseMultiplier` from `act_*.lua` and
compares it with `multiplier_bp` (absent means 10000). Entries without a
multiplier count as `unresolved`.

## Reproduce

Reuse the cost, timing and profile digests of [typed damage](typed-damage.md).
Fetch the PoB comparison files as described there.

```powershell
python -m pob2opt.catalog.stat_sets --install $game --tools $tools
python scripts/check_stat_sets.py --install $game --tools $tools --cost-hash $costHash --timing-hash $timingHash --profile-hash $profileHash --damage-hash $setsHash --exports $pobDir
python -m pytest -q tests/unit/test_stat_sets.py tests/unit/test_typed_replay.py tests/unit/test_damage_replay.py
```

Steam build 27491293: `parts` statuses are ok 6702, no damage evidence 2068,
invalid damage stats 760, no stat level 273, level list differs 47.
typed/2 digest `29c13dcfbf208eb15029a83e9d5774ba1e196d0894679b0d8762180b7afc4526` (since #292 `72d14141243eab54ddc7f5ae480b44181db7cfbe39f16153f8a1e351caf229d1`: the snapshot no longer carries the v1 support entries).
Audit records digest `48b27b93a58625b9b4d9d7f4702e8f8a54b9c224b97725023c8e08578da6d718`:
3235 of 6889 multi-set levels have a modeled part (4664 attack, 1080 spell
parts). PoB 2e216b1 by label: 4346 comparable, 0 mismatched, 80 ambiguous,
2276 missing, 3148 unresolved.

A part is refused when its gem level list differs from the primary set's:
PoB pairs set rows with primary rows by position, the model by gem level, and
the two agree only when the lists match. Parts whose `IgnoredStats` (PoB
`RemoveStats`) touch a damage stat are refused. PoB parity covers multipliers
only, not spell ranges; the audit recomputes ranges from the raw tables.

The audit runs part 1 and every later part of each level with the first bare
in-class weapon, recomputes the base range from the raw tables (primary and set
`FloatStats` damage values, set `BaseMultiplier`) and fails on any difference.
It refuses a moved build, and with `--exports` any PoB multiplier mismatch.

## Limits

Game data does not say when a part fires, how often, or whether parts share
a hit. The part is a scenario input like a `FollowUp` plan. There are no
trigger, sequencing or ownership semantics, no summing of parts, and no
modeling of sets with `no damage evidence`. `IgnoredStats` is only checked
against the spell damage stats. Spell parts with a nonzero `BaseMultiplier`
and attack parts with their own damage stats stay excluded.
