# Coverage round 3: evidence

> Digest note (#292): the support catalog is v3 (rows read from the client stat text) and the damage snapshot hash is `890901cb...` (was `6a14155b...`, the v2 hand table). The commands below use the new hash. Every smoke `scores_digest` moved by that pin and by the rule id of scored builds (typed-hit/6 is typed-hit/8), and so did the `ranking_digest` of scorable pools (it embeds the per-score digests): the `smoke-*.json` files carry the new values, every other field equal to a rerun. Old and new values: `docs/evidence/P07/supports-client-434e656/README.md`.

> Digest note (#259 PR 2): the `catalog.skill_conversions/2` hash is now `9011172d...` (was `15d773dd...`: refusal wording only), and the smoke `scores_digest` (and, where candidates are ranked, the `ranking_digest`) embeds that pin. The values below are the reruns of these commands on the new hash: `6310feac...` to `c072c515...`, `c287b3b0...` to `f7196ad8...`, `0380d037...` to `bf1e86b5...`, `121b30c8...` to `d5c66420...`, `3807b883...` to `5acb070d...`, `1c26e7aa...` to `49e01528...`, `3c2a6643...` to `d32803d0...`, `42acec87...` to `17098dbf...`, `122e12d8...` to `1fb06548...`, `54abb2cf...` to `d21474bb...`. Scores, rankings and coverage are unchanged (`docs/evidence/P07/pob-free-2-8782e4d/README.md`). The two enemy-state values were already moved by #283 (`122e12d8...` and `54abb2cf...` reproduce at 48332da, `93597d2c...` and `806edb2e...` at 59436b8); this PR moves them again by the pin only.

Base d7aa14a (origin/main with keystones #275, jewels #273, coverage round 2 #274). Steam build 27491293. Spec: `docs/specs/client-score.md` (Coverage round 3).
Python 3.12 (`.venv/pr2-validation/py312-a`) and 3.10 (`py310-a`). Repo root, PowerShell, `PYTHONPATH` set. `$game`, `$tools`, `$H`, `$V2`, `$SP`, `$E` are those of
`docs/evidence/P07/coverage-gap-cfbc04d/README.md`.

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$D = 'docs/evidence/P07/coverage-3-d7aa14a'
```

## Result

Done criterion: every remaining refusal of `scripts/coverage_gap.py` is classified outside the single-hit model, zero `inside-open`.
Before (`coverage-gap-cfbc04d`): 8 inside-open stats and 3 vocabulary entries. After, with `--round3`:

| Pool | inside-open | unclassified | File |
|---|---|---|---|
| uniform (both builds) | **0** | 0 | `gap-r3.md` |
| client-filtered (both builds) | **0** | 0 | `gap-r3-filtered.md` |
| client-filtered, all enemy states supplied | **0** | 0 | `gap-r3-filtered-state.md` |
| uniform, default rules (no round 3) | 6 stats, the ones round 3 implements | 0 | `gap-default.md` |

Without the state inputs, the stats that scale an enemy state (`exposure_effect_+%`, `base_intimidate_effect_+%`, `withered_magnitude_+%`, the Fully Broken Armour effect) are `condition` ("enemy state required").
With the states supplied (`gap-r3-filtered-state`) they are applied.

## Per-stat decision (client basis)

| Stat | Client Stats row and text | Decision |
|---|---|---|
| `non_skill_base_all_damage_%_to_gain_as_lightning_with_attacks` | Category Damage, not local. `[Attack\|Attacks] [Gain] {0}% of Damage as Extra [Lightning] Damage` | implemented: the Attack keyword reads from the text; joins the skill gain table. Oracle equal (attack; a spell is unaffected) |
| `melee_skill_gem_level_+` | Semantic 3, not local. `{0:+d} to Level of all [Melee] Skills` | implemented: replay at skill level + sum when the skill has the Melee tag. Oracle equal (+1, +2) |
| `override_maximum_damage_resistance_%` | Semantic 1, no category. `Your Maximum Resistances are {0}%` (only on `UniqueMaximumResistancesOverride1` and `...BigRange`: unique mods) | implemented: lexicon v2 `stat_rows` entry guarded by the exact text, four maximum resistances. Oracle equal (value 80) |
| `armour_%_applies_to_fire_cold_lightning_damage` | Category Defences. `{0:+d}% of Armour also applies to Elemental Damage` (11 rollable mods, 43 nodes) | implemented in `incoming.taken_per_hit` (opt-in `Defences.armour_elemental`). Oracle: TotalEHP equal to 1e-9 on one mod and two nodes |
| `display_passive_attribute_text` | Category Attributes, Semantic 3. `+5 to any [Attributes\|Attribute]`. `PassiveSkills.IsAttribute` is the node flag; there are no option nodes (`IsMultipleChoiceOption`), so the attribute is chosen at allocation | implemented as an input: `Build.choices` / `HitRequest.choices` (graph id, attribute). Without a choice the unit is `condition` (`attribute choice required`). The 5 is in the text (stat value 1): `factor` in the lexicon entry. Unit tests, no PoB oracle (a UI choice) |
| `base_deflection_rating_%_of_evasion_rating` | Category Defences. `Gain [Deflect\|Deflection Rating] equal to {0}% of [Evasion\|Evasion Rating]` | outside: `engine:survival omits deflect` (`docs/specs/survival.md`, Omitted). No deflection in the survival model |
| `ward_+_per_armour_and_evasion_rating_on_body_armour`, `ward_+_per_maximum_energy_shield_on_body_armour` | no category. `to maximum [Ward\|Runic Ward] per 5 Armour and Evasion on Equipped Body Armour`. Carried by ascendancy nodes only (`AscendancyShadow2Notable3`) | outside: `engine:survival omits ward`. No ward pool |
| `base_reduce_enemy_{fire,cold,lightning}_resistance_%`, `reduce_enemy_elemental_resistance_%`, `base_penetrate_elemental_resistances_%`, `base_attack_damage_penetrates_elemental_resist_%`, `reduce_enemy_chaos_resistance_with_weapons_%`, `elemental_penetration_can_go_down_to_override` (and the conditional ones the lexicon already read) | `Damage [Penetrates] {0}% Fire Resistance`; for the three per-type stats a second variant for negative values: `Your Hits treat Fire Resistance as {0}% higher than actual value` (the reason the lexicon refused them). The flag: `Your Hits can Penetrate Elemental Resistances down to a minimum of -50%` | implemented: lexicon v2 `stat_rows` (exact texts; negative value = enemy resists more), `round3.PenEnemy`, `mitigation._effective`. Oracle equal on 5 variants at 40% enemy fire resistance (below) |
| `broken_armour_and_sundered_armour_debuff_effect_+%` | `{0}% increased effect of Fully Broken Armour`. `GameConstants.SunderedArmourIncreasedPhysicalDamageTaken` = 25 (client data) | implemented as an enemy-state input (below). No PoB oracle: PoB 0.26.0 has no armour break state in its calculations |
| `base_intimidate_effect_+%`, `withered_magnitude_+%`, `exposure_effect_+%` | `{0}% increased effect of Intimidate`, `{0}% increased Withered Magnitude`, `{0}% increased Exposure Effect`. `BuffDefinitions`: `intimidated` lists `base_damage_taken_+%` and `damage_+%`, `withered` lists `fire_damage_taken_+%_from_hits`, `chaos_damage_taken_+%_from_hits`, `damage_+%` (limit 10 stacks), `exposure_fire` lists `exposure_-_to_total_fire_resistance`: all without values. `BuffTemplates` holds values only for monster auras (`MonsterNearbyEnemiesAreIntimidated` 10 and -10). The exposure magnitude is a stat of the skill that applies it (`all_exposure_on_hit_magnitude` 50, `skill_base_oil_exposure_-_to_total_elemental_resistance` 30, `active_skill_all_elemental_exposure_magnitude` 30); Wither and Intimidate skills carry only durations (`warcry_intimidate_for_ms`, `active_skill_withered_base_duration_ms`) | implemented as enemy-state inputs with a **caller-given magnitude** (below): the client has no base value on the state. The effect stats scale the given magnitude; without the state they are `condition` (`enemy state required`) |
| vocabulary `melee attack speed`, `melee critical damage bonus`, `global evasion rating` | `melee_attack_speed_+%`: `{0}% increased Melee Attack Speed`; `melee_weapon_critical_strike_multiplier_+`: `{0:+d}% to Melee Critical Damage Bonus`; the evasion entry is on conditional stats (`when on Low Life`, `while moving`) | lexicon v2 subjects (Speed with Attack and Melee, CritMultiplier with Melee, Evasion). Oracle: attack speed equal on two nodes. The other two have no unconditional node or item stat in the snapshots to test |

Deflection and ward are decided outside for every run (the gap script, `gap-default.md` too).

### Families the filtered pool draws (gap script rules)

* Enemy states (`HitRequest.enemy_states`, `Build.enemy_states`, smoke `--enemy-state`, `--exposure fire=20`, `--intimidated 10`, `--withered 5x4`): `Fully Broken Armour` (base effect from the pinned `catalog.enemy_states/1`, hash `5da83f2b...`, `--states-hash`), `Exposure` (points per element), `Intimidated` (percent increased damage taken), `Withered` (stacks and percent increased chaos damage taken per stack; at most the client's `BuffDefinitions` limit of 10). The effect stats scale the magnitude. Stats that inflict a state (`all_exposure_on_hit_magnitude`, `...exposure_on_hit_%_chance`, wither on hit, durations) are outside: the state is the caller's input. `base_debuff_slow_magnitude_+%` (slow) is outside with the ailments. `armour_break_and_sundered_armour_duration_+%` is outside (duration only).
* Rule wording, tightened: the broad words `debuffs?`, `curses?`, `hex`, `targets?` are no longer a rule (a stat with them is `unclassified` until a rule names it). `chain*` skips `Temporal Chains`; the player rule reads `ailments, curses, debuffs, buffs, bleeding, poison ... on you`, `on_self`, `expire*`, not any `on you`. `rule-matches.md` lists, for every stat id on a passive node or item mod, the first rule that matches (rows that carry a condition are `condition` in the gap table whatever the wording rule says). The first listing showed two swallowed stats, now unmatched: `enemy_hits_roll_low_damage` (`Enemy hits on you roll low Damage`: a survival input) and `curse_on_hit_%_temporal_chains` (a curse on hit).
* Outside, acts on the player or lasts over time: `curse_effect_on_self_+%` (`Curses on you`), `debuff_time_passed_+%` (`Debuffs on you expire {0}% faster`: duration only).
* Outside, basis stated: block (`engine:survival omits block`), thorns (`to Physical Thorns damage`: damage dealt back to attackers, the declared enemy hit is the only incoming damage), damage over time multiplier, daze (an ailment with a duration, no ailment is simulated), `arrow_base_number_of_targets_to_pierce` (extra targets) and grenades (a separate area skill).

## Rule ids and pins

`client-score/1+round3` (score), `typed-hit/<base>+r3` (hit report; composes with `+9`). Off by default. Digests unchanged on this branch (`audit-*.txt`, exit codes in `audit-exit.txt`):
typed4 `664076ca...` (lexicon line `6b58dd84...`, 3468 scenarios), typed5 `a12ee642...faecfba1`, typed6 `1a7ef8f6...`, defences 48/48 `462c994a...`, 39/39 `d6f2bea7...`, lexicon defences `505cba5d...`,
conditions `40aeb64f...`, scoring parity `cdcf7014...`. Smoke `scores_digest` of the original uniform runs: Warrior `c072c515`, Sorceress `5acb070d` (`smoke-uniform.json`, `smoke-arc-uniform.json`).

```powershell
python scripts/check_round3_pob.py --install $game --tools $tools $H $V2 `
  --set pob $E/pob-scenarios-2e216b1/pob_hits.json $E/defence-2e216b1/pob_def_raw.json `
  --set lexicon $E/lexicon-2e216b1/pob_lex_hits.json $E/lexicon-2e216b1/pob_lex_def.json `
  --inputs pob $E/pob-scenarios-2e216b1/scenarios_in.json --inputs lexicon $E/lexicon-2e216b1/scenarios_lex_in.json `
  --pob-results $D/pob_round3.json --json $D/oracle-rows.json
```

Replays the saved PoB 0.26.0 results (`pob_round3.json`, no PoB needed): 22 ok, 2 variants on nodes that PoB's tree lacks (`oracle.txt`, records `8ab1f14f...`).
Penetration, scenario `fireball_fire_nodes+res+body` (enemy 40% fire resistance), TotalDPS PoB / engine: baseline 7.2225 / 7.2974; +25% fire penetration 10.2319 / 10.338; 40% plus 10% (past zero, stops at 0) 12.0375 / 12.1623; +elemental penetration 9.0281 / 9.1218;
cold penetration on a fire spell unchanged 7.2225 / 7.2974; past zero with the `down to -50%` flag 13.2413 / 13.3786 (the engine is inside the integer-hit-end bound of PoB, as in every parity row). To rerun PoB, drop `--pob-results` and pass
`--pob-root runs/p12-dev --save-pob $D/pob_round3.json` (`scripts/pob_jewel_runner.lua` now also reports the maximum resistance override).

## Smoke numbers

Warrior `Melee1HMacePlayer` 12 and Sorceress `ArcPlayer` 12, `--pool uniform`, seed 7. Ranked is 0 of legal in every row (the 9/10 threshold stays out of reach). Coverage is min / median / max of the row-count metric.

| Build | Pool | Rule | Legal | Coverage min / median / max | scores_digest |
|---|---|---|---|---|---|
| Warrior | original uniform | default | 1944 | 0 / 1/7 / 7/15 | c072c515 |
| Warrior | client-filtered | default | 1944 | 0 / 5/22 / 1/2 | f7196ad8 |
| Warrior | original uniform | round3 (attribute choice Str) | 1944 | 0 / 3/16 / 6/11 | bf1e86b5 |
| Warrior | client-filtered | round3 | 1944 | 1/19 / 5/18 / 11/16 | d5c66420 |
| Sorceress | original uniform | default | 324 | 0 / 1/5 / 7/19 | 5acb070d |
| Sorceress | client-filtered | default | 324 | 0 / 1/6 / 6/13 | 49e01528 |
| Sorceress | original uniform | round3 (Int) | 324 | 0 / 3/10 / 9/17 | d32803d0 |
| Sorceress | client-filtered | round3 | 324 | 1/17 / 2/9 / 7/13 | 17098dbf |

With every state supplied (`--states-hash 5da83f2bea608240d5dc2422c757c911ae558fe5f911dfe8ce9ce8ecedfa4ce9 --enemy-state "Fully Broken Armour" --exposure fire=20 --exposure cold=20 --exposure lightning=20 --intimidated 10 --withered 5x4`, filtered, round3): coverage Warrior 1/20 / 5/16 / 11/17, Sorceress 1/18 / 4/17 / 1/2; digests Warrior `1fb06548`, Sorceress `d21474bb`. Each candidate carries one extra unit, the Withered fire line (`FireDamageTakenFromHits`, listed unapplied, `outside` in the gap with basis `engine:Withered chaos only`) (`smoke-*-r3-filtered-state.json`).

```powershell
python scripts/smoke_search_score.py --install $game --tools $tools $H $V2 --pool uniform --dump $D/dump-warrior.json --out $D/smoke-uniform.json   # original
python scripts/smoke_search_score.py --install $game --tools $tools $H $V2 --pool uniform --pool-filter client --out $D/smoke-filtered.json
python scripts/smoke_search_score.py --install $game --tools $tools $H $V2 --pool uniform --round3 --attribute-choice Str --dump $D/dump-warrior-r3.json --out $D/smoke-r3.json
python scripts/smoke_search_score.py --install $game --tools $tools $H $V2 --pool uniform --pool-filter client --round3 --attribute-choice Str --dump $D/dump-warrior-r3f.json --out $D/smoke-r3-filtered.json
# Sorceress: add $SP and use --attribute-choice Int; files smoke-arc-*.json and dump-sorceress-*.json
python scripts/coverage_gap.py --install $game --tools $tools $H $V2 --round3 --dump warrior=$D/dump-warrior-r3.json --dump sorceress=$D/dump-sorceress-r3.json --json $D/gap-r3.json --md $D/gap-r3.md
```

`gap-default.*` is the same script without `--round3` on the dumps of the original runs; `gap-r3-filtered.*` on the filtered round 3 dumps. The dumps (7 MB each) are not committed.

## Pool filter

`--pool-filter client` (`scripts/pool_fields.py`, DAT columns read with `read_files`): a node must be on the default passive graph and have no `Ascendancy`, `AtlasNodeGroup`, `AtlasSubTree`, `IsRootOfAtlasTree`,
`BrequelTree`, `IsProxyPassive`, `IsAnointmentOnly`, `IsJewelSocket` or `IsAscendancyStartingNode`; a mod must have `Domain` ITEM, `GenerationType` PREFIX or SUFFIX (enum read from the pinned schema) and a `SpawnWeight_Values` entry above 0.
Of 10948 nodes, 5615 are on the default graph and 4852 pass. Of 18698 mods, 1590 pass. The filter changes the draw, so the filtered digests differ from the original ones. It does not check that a mod suits the slot (the gear snapshot has no spawn tags)
or that the nodes connect to the class start. The median coverage rises (Warrior 1/7 to 5/22) and nothing ranks, as before.

## Stale digest

`pob-scenarios-2e216b1/README.md` line 39 gave `5cfb8bda...` for the typed-hit/4 lexicon line. `check_typed_v4.py` with the same arguments at dfb5066, 76f66bf (#266) and c3e1ba4 (#269) prints `5cfb8bda...`; at d536adf, the tip of #270 (typed-hit/7 conditions, a child of c3e1ba4; merged as 3ea957f),
and at every merge after it (cfbc04d, the merge of #272, included) it prints `6b58dd84...`. The counts are the same (3468 scenarios, applied 91). The README line now gives `6b58dd84...` and cites #270.

## Tests

`python -m pytest -q tests/unit` (see the PR for the counts). `test_round3.py` covers the state inputs, the scaling, the order before penetration and the cap, and the Withered limit. The digest checks and the smoke `scores_digest` (`c072c515`, `5acb070d`) were rerun after the merge and are unchanged. New: `tests/unit/test_round3.py` (each consumer, the lexicon version, incoming), `tests/unit/test_coverage_gap.py` (ward, deflection, attribute choice).

## Model choices for #135

* Maximum resistance override: all four maximums take the value; two different overrides refuse the build; the value is not capped at 90 (the oracle value 80 is below it).
* Armour on elemental damage: the share of the armour (percent, summed, at most 100) reduces fire, cold and lightning hits before resistance, with the physical cap and rounding; chaos is excluded; `max_hit` refuses it. The oracle fixes the order (before resistance).
* Skill level: only the active skill is replayed at the higher level; supports keep theirs; a level missing from the snapshots refuses the hit. Rows apply by the skill's tags (Melee) and the supplied conditions.
* Gain as extra from items and nodes: attack scope from the text; added to the skill's own gain table before conversion; a spell is unaffected.
* Attribute choice: one attribute per node, 5 per node from the text; no choice leaves the row unapplied.
* Deflection and ward: outside the model (survival omits them).
* Exposure (given: points per fire, cold, lightning): taken off the enemy's resistance before penetration and the monster cap, floor -200; scaled by `exposure_effect_+%` (`x (100 + sum) / 100`). PoB oracle: its 20-point fire exposure equal, also with penetration after it (7.2225 to 9.63 PoB / 9.73 engine; with 25% penetration 12.0375 / 12.1623); exposure to cold does not touch a fire spell.
* Intimidated (given: percent): increased damage taken of every type, added to the physical increase of Fully Broken Armour and, for chaos, to the Withered increase; scaled by `base_intimidate_effect_+%`. PoB oracle: its 10 percent equal on the hit (47.7304 / 47.6814). PoB also lowers the damage the enemy deals by 10 percent (the client buff lists `damage_+%` next to `base_damage_taken_+%`); the engine's enemy hit is an explicit input, so TotalEHP is not compared for that variant and the reduced damage dealt is not modeled.
* Withered (given: stacks and percent per stack): increased chaos damage taken, `stacks x percent x (100 + sum) / 100`, at most 10 stacks. The client buff lists `fire_damage_taken_+%_from_hits` and `chaos_damage_taken_+%_from_hits` per stack; the engine models chaos only (an engine model choice); the fire line is listed as an unapplied unit of the hit (`FireDamageTakenFromHits`). **No oracle**: PoB 0.26.0 applies Withered as 5 percent increased damage over time taken per stack, not to hits.
* Fully Broken Armour (engine model choice, no oracle): the state is a request input. Its base effect is the client's 25 percent increased physical damage taken; the effect stat adds to it (`25 x (100 + sum) / 100`); it multiplies the physical damage after armour; the partial armour break amount and its duration are not modeled; any other state name is refused.
* Negative penetration (`Your Hits treat Fire Resistance as {0}% higher than actual value`) is an **unsettled engine model choice with no oracle row**: it adds percentage points to the enemy's resistance, `max(res, min(res - pen, cap))` with the monster cap, so it never lowers a resistance. The percentage-point reading and the cap are not settled by the client text.
* Penetration: a hit's enemy resists less by the summed penetration of its type (elemental adds to fire, cold, lightning); positive resistance is never taken below 0, or below -50 with the override row; negative resistance is not penetrated; a negative value is the unsettled choice above; the PoB oracle fixed the floor at 0 (positive values only).

## Open items

* Intimidate, Withered and Exposure take a caller-given magnitude, the client has none on the state (see the spec for where the caller reads it). Withered has no oracle; Intimidated does not model the enemy's reduced damage dealt.
* Not drawn, not implemented: `critical_strikes_penetrates_%_elemental_resistances_while_affected_by_zealotry` (crit-only penetration, no sentence shape).
* `global evasion rating` and `melee critical damage bonus` have no oracle (no unconditional node or item stat in the snapshots).
