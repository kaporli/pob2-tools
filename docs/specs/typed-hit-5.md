# Skill damage conversion and gain-as (#242)

> Retired audit (#259, PR 2): `python scripts/check_typed_v5.py` (records digest `a12ee642...`) is gone with `catalog.gear_mods/1`. Its first
> digest line is reproduced by `check_typed_v6.py` (same value). `catalog.skill_conversions/1` is no longer read. The label `typed-hit/5`
> remains for a run with passives and conversions but no gear snapshot. The conversion map has 68 ids (the 11 `active_skill_<src>_...to_convert_to_<dst>`
> and 30 `active_skill_<src|all>_...to_gain_as_<dst>` ids were added) and the refusal reasons are reworded (below). The text is otherwise the
> record of the rule.

Rule `typed-hit/5` is [typed-hit/4](typed-hit-4.md) plus the skill's own conversion and gain-as
stats. `typed-hit/1` to `/3` are unchanged: their digests are pinned evidence and they still ignore
conversion (known wrong for converting skills). `typed-hit/4` still refuses every conversion row.

## Selection

The rule follows the conversions snapshot passed to `DamageReplay(conversions=...)`:
`catalog.skill_conversions/1` gives `typed-hit/4`, `catalog.skill_conversions/2` gives `typed-hit/5`.
The digest pins the snapshot, so the rule cannot change without a new reviewed input. No flag.
`/5` needs passives or gear like `/4`. Gear and passive conversion rows are not modeled and stay refused.

## Snapshot /2

`python -m pob2opt.catalog.skill_conversions --install $game --tools $tools` (the `--schema` option and `/1` are gone, #259 PR 2).
`/1` stays reproducible. `/2` rows: `{effect_id, level, part, area, stats, mods, refused}`, one per level and part.

* `stats`: every nonzero stat id matching `convert|gain_as|gained_as|add_as|added_as`, or any other id with
  `damage` and `gain` that does not concern life, mana, shield, charges, leech, ward, spirit or rage (`/1` keeps
  only the first three), in the primary or per-level sets. Parts also take the primary set's hits.
* `mods`: unconditional stats as `{stat, name, value}`, `name` from the engine's row vocabulary (`STAT_MAP`, 68 client ids;
  `SkillPhysicalDamageConvertToCold`, `DamageGainAsFire`, `PhysicalDamageGainAsFire`...). Values of one
  stat add up across the sets.
* `refused`: `{stat, reason}`. Reasons: "conditional stat" (flag or condition in the id: with attacks,
  with spells, vs burning, windstorm), "global conversion mod, not a skill conversion" (`base_physical_...`),
  "random element conversion", "minion modifier", "no unconditional engine stat mapping" (skill-specific
  stats the map lacks, e.g. wyvern or twister gain-as).

A level or part with any `refused` stat is refused: "skill damage conversion refused: <stat> (<reason>)".

## Rule

Applied to the base by type, after the skill multiplier and flat added damage, before INC and MORE
(`CalcOffence.lua` 4351-4390), so supports, passives and gear then scale the resulting types.

1. Skill conversion (`processDamageConversion`, 74-107): per source type in the order physical, lightning,
   cold, fire, chaos, `max(sum of Skill<From>DamageConvertTo<To>, 0)` per destination. A total over 100 scales
   every destination by `100 / total`.
2. Whole percent (2702-2709): each destination is `round(x * 100) / 100` (round half up), the unconverted
   share `mult = 1 - min(total / 100, 1)`. Three 40% rows give 33 each and 1% stays. Global conversion
   (gear, passives) is absent, so this is all of PoB's second pass.
3. Gain (4320-4343): `max(sum of DamageGainAs<To> and <From>DamageGainAs<To>, 0) / 100` for every source
   type, including a type gaining as itself (PoB has no guard).
4. Summed base (4381-4390): `base * mult + converted + gained`. `converted` is
   `sum of other base * conv[other][type]` (`calcConvertedDamage`, 156-171); `gained` is
   `sum of (other base * mult + converted into other) * gain[other][type]` (`calcGainedDamage`, 173-190).
   Everything reads the pre-conversion base: conversions do not chain, and gain applies to converted damage.
5. A type with a zero summed range is dropped (`calcDamage` returns 0).

Modifier inheritance: PoB at 2e216b1 does not inherit. `calcDamage` (193-232) is not recursive: it takes
INC and MORE for the type being computed only (`damageStatsForTypes` of that type's flag). Damage converted
physical to cold takes cold, elemental and generic increases and not physical ones (`Breakdown.ranges`
shows it). The PoE1 behaviour of applying the source type too does not exist here.

Exact arithmetic (`Fraction`); PoB rounds each end to an integer at 4422, covered by the audit tolerance.
`BaseHit.low_bp` and `high_bp` stay the pre-conversion sums. `Breakdown.conversion` lists the applied
`(mod name, value)` rows.

## Audit

```powershell
python -m pob2opt.catalog.skill_conversions --install $game --tools $tools
python scripts/check_typed_v5.py --install $game --tools $tools --cost-hash $c --timing-hash $t --profile-hash $p --damage-hash $d --passives-hash $pa --gear-hash $g --conversions-hash $cv --constants-hash $k --pob-hits pob_hits.json [--targets targets.json]
python -m pytest -q tests/unit/test_typed_hit5.py tests/unit/test_check_typed_v5.py
```

1. Regression: every level and part outside the snapshot equals `typed-hit/3` under `/5`; `typed-hit/4`
   given the same rows as `/1` still refuses them.
2. Every row without `refused` runs under `/5` and its ranges, before and after mitigation are recomputed
   from the stat ids with a separate parser and whole-percent matrices. Rows with `refused` must be refused
   with the conversion reason. The engine's modeled or refused split must equal the independent grammar.
3. `--pob-hits`: as `check_typed_v4.py`; `ice_shot_elemental_nodes`, `lightning_arrow_phys_lightning` and
   `lightning_arrow_conc_area` are no longer refused by design and must match within the usual tolerance.

The real-data audit has not been run (no game install in this worktree). PoB's own numbers for the three
scenarios (Lightning Arrow 80% physical to lightning: 10.4..20.8 gives 2.08..4.16 and 8.32..16.64; Ice Shot
80% to cold: 9.5..19 gives 1.9..3.8 and 7.6..15.2) are unit tests of `combat/conversion.py`.

## PoB scenario findings (0.26.0)

Dataset, runner and audit commands: `docs/evidence/P07/pob-scenarios-2e216b1/`.

* `ice_shot_elemental_nodes`: conversion is right (80% physical to cold, physical 9.5..19 gives cold 7.6..15.2).
  PoB's 9..19 and 1..21 are the summed base x 1.24 (12% elemental plus 12% from node 34612, "increased damage
  with bows", `Damage` INC with the Bow weapon flag). The engine refuses `bow_damage_+%` (passive stat not modeled),
  so it applies 12% only. Not a conversion issue.
* `lightning_arrow_conc_area`: see Area flag. Run the audit with `--allow ice_shot_elemental_nodes` (node 34612
  `bow_damage_+%` is refused by the passives table and listed in `Breakdown.refused`).

## Area flag

PoB's hit flags come from the stat set's `baseFlags` (`CalcActiveSkill.lua` 180-187 copy them, 626-628 turn
`area` into `ModFlag.Area`), which the skill data sets from the `is_area_damage` stat. The skill type Area does
not set it (Lightning Arrow has the type and no flag), and `CalcOffence.lua` 735 sets `skillFlags.area` from a
radius after the hit flags are built. Snapshot `/2` therefore lists every level and part (rows without
conversion stats have empty `stats`, `mods` and `refused`) with `area`: `is_area_damage` is an implicit stat of
that set, or a constant, per-level or additional stat with a nonzero value. A part uses its own set only.

Under `typed-hit/5` the Area tag of the row scope (`tags_required`, `keywords_required`) comes from `area`, not
from the skill types. A support's allowed and excluded skill types still use the skill types (PoB `CanSupport`);
a support row that needs a tag the hit's flags lack is skipped, not refused (PoB: the mod just does not apply),
and is left out of `Breakdown.modifiers`. A level or part with no row is refused: "no area flag for this level
or part". `typed-hit/4` is unchanged. The audit compares every row's `area` with the raw tables.

## Reviewed snapshot (Steam 27491293)

Conversions `catalog.skill_conversions/2` hash
`9011172d1174756786dd947b866c458e3778b5008fb43b830fba6c6b431bbbc4` (was `15d773ddae09da0d4245ac9b430d3e4a21d4882236aa35e764badfc95dff2526`
before #259 PR 2: only the refusal wording changed, see below): 7643 level and part rows
carry conversion or gain-as stats, 5402 of them convertible under typed-hit/5. Audit records
digest `a12ee642954391e3d1932de870c99282c693598003c0b365123397f7faecfba1` (run with the allow list
below): 2079 converting rows recomputed independently from raw client tables. PoB 0.26.0
(2e216b1) end-to-end: 23 of 39 exact; allowed: 7 Morning Star (client base newer than PoB),
ice_shot_elemental_nodes (passive `bow_damage_+%` refused), 5 refused gear or passive mods
(as in typed-hit/4), rain_of_arrows_ring_amulet (manual gem gate); 2 skipped (quality).
The typed-hit/4 audit (conversions /1 `612515dd...`, digest `664076ca...`) is retired.
