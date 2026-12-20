# Crit-only penetration and Intimidate's reduced enemy damage: evidence

> Digest note (#292): the support catalog is v3 (rows read from the client stat text) and the damage snapshot hash is `890901cb...` (was `6a14155b...`, the v2 hand table). The commands below use the new hash. Every smoke `scores_digest` moved by that pin and by the rule id of scored builds (typed-hit/6 is typed-hit/8), and so did the `ranking_digest` of scorable pools (it embeds the per-score digests): the `smoke-*.json` files carry the new values, every other field equal to a rerun. Old and new values: `docs/evidence/P07/supports-client-434e656/README.md`.

> Digest note (#259 PR 2): the `catalog.skill_conversions/2` hash is now `9011172d...` (was `15d773dd...`: refusal wording only), and the smoke `scores_digest` (and, where candidates are ranked, the `ranking_digest`) embeds that pin. The values below are the reruns of these commands on the new hash: `6310feac...` to `c072c515...`, `3807b883...` to `5acb070d...`. Scores, rankings and coverage are unchanged (`docs/evidence/P07/pob-free-2-8782e4d/README.md`).

Base 851cf6d (origin/main after #277). Issue #279. Spec: `docs/specs/client-score.md` (Coverage round 3, the two rows after `exposure_effect_+%`).
Python 3.12 (`.venv/pr2-validation/py312-a`) and 3.10 (`py310-a`). Repo root, PowerShell, `PYTHONPATH` set. `$game`, `$tools`, `$H`, `$V2`, `$E` are those of
`docs/evidence/P07/coverage-3-d7aa14a/README.md`.

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$D = 'docs/evidence/P07/crit-intimidate-851cf6d'
```

## Result

Both rules are opt-in under round 3 (`client-score/1+round3`, `typed-hit/<base>+r3`). Defaults and pinned digests are unchanged (below).

| Rule | Client basis | Oracle (PoB 0.26.0, 2e216b1) |
|---|---|---|
| Crit-only penetration | stat `critical_strikes_penetrates_%_elemental_resistances_while_affected_by_zealotry`, text `Critical Hits Penetrate {0}% of Enemy Elemental Resistances while affected by Zealotry`; mod `ZealotryCriticalStrikesPenetratesElementalResistances` (8 to 10). The twin stat `non_critical_strikes_penetrate_elemental_resistances_%` (`Non-Critical Hits Penetrate ...`) has the same shape and is on no item or node | 3 rows equal |
| Intimidated, damage dealt | `BuffDefinitions` `intimidated` stats are `base_damage_taken_+%` and `damage_+%` (no values); the monster aura `MonsterNearbyEnemiesAreIntimidated` carries 10 and -10 | 2 rows equal including TotalEHP (1e-9) |

`oracle.txt`: 26 ok, 2 variants on nodes that PoB's tree lacks (as before). The Intimidated rows no longer drop TotalEHP.

Rows (TotalDPS PoB / engine, scenario `fireball_fire_nodes+res+body`, enemy 40% fire resistance, baseline 7.2225 / 7.2974):

| Variant | PoB | Engine |
|---|---|---|
| `crit_pen_zealotry_mod` (condition supplied) | 7.38 | 7.4565 |
| `crit_pen_zealotry_no_condition_mod` | 7.2225 | 7.2974 |
| `crit_pen_zealotry_and_fire_pen_mods` (plus 25% fire penetration) | 10.3894 | 10.4971 |
| `intimidated_10_state` (mace, TotalEHP 632.54 to 707.06) | TotalEHP 707.0574 | 707.0574 |
| `intimidated_10_state_spell` (TotalEHP 619.13 to 692.10) | TotalEHP 692.1046 | 692.1046 |

The DPS gaps are the integer-hit-end bound of every parity row. PoB sets the Zealotry condition through `player_flags` (`scripts/pob_jewel_runner.lua`: a Condition flag on the player that no config option sets).

```powershell
python scripts/check_round3_pob.py --install $game --tools $tools $H $V2 `
  --set pob $E/pob-scenarios-2e216b1/pob_hits.json $E/defence-2e216b1/pob_def_raw.json `
  --set lexicon $E/lexicon-2e216b1/pob_lex_hits.json $E/lexicon-2e216b1/pob_lex_def.json `
  --inputs pob $E/pob-scenarios-2e216b1/scenarios_in.json --inputs lexicon $E/lexicon-2e216b1/scenarios_lex_in.json `
  --pob-results $D/pob_round3.json --json $D/oracle-rows.json
```

Replays the saved PoB results (`pob_round3.json`, no PoB needed). To rerun PoB, drop `--pob-results` and pass `--pob-root runs/p12-dev --save-pob $D/pob_round3.json`.

## Digests unchanged

`audit-*.txt` (the commands of `docs/evidence/P07/keystones-2e216b1/audit-commands.txt`; exit codes in `audit-exit.txt`, all 0): typed4 `664076ca...` (21 ok), typed5 `a12ee642...` (23 ok), typed6 `1a7ef8f6...` (29 ok),
defences 48/48 `462c994a...`, 39/39 `d6f2bea7...`, lexicon `505cba5d...`, conditions `40aeb64f...`, scoring parity `cdcf70147649...` (29 of 45 ranked).
Smoke `scores_digest` of the original uniform runs (`smoke-uniform.json`, `smoke-arc-uniform.json`): Warrior `c072c515`, Sorceress `5acb070d`.

## Gap

`scripts/coverage_gap.py` was not rerun. Neither stat is drawn from the pinned seed pools (the round 3 README lists the Zealotry stat as not drawn), so no classification changes. Unverified for other seeds.

## Model choices for #135

* Crit-only penetration: the penetration is added to the hit's own only for the crit part of the expected hit (crit chance x hit chance, the weight the engine already uses); the non-crit part keeps the hit's own. A hit that cannot crit takes the non-crit part. The 0 stop and the -50 floor are those of ordinary penetration. Applies to fire, cold and lightning (the text says elemental).
* `while affected by Zealotry` is a caller condition (the game's words in `conditions`); without it the row is unapplied.
* Non-crit penetration: the same rule on the non-crit part. No item or node carries it; unit tests only.
* Intimidated damage dealt: the one caller magnitude (scaled by the Intimidate effect rows, at most 100) is used for the enemy's damage dealt as well as for its damage taken. The client lists both stats on the buff without values and the aura values are symmetric (10 and -10). Every damage type of the declared enemy hit is multiplied by `1 - pct / 100`.
* TotalEHP counts in the declared hit: hits to die (with the reduced hit) times the declared damage, so Intimidate raises EHP by `1 / (1 - pct / 100)`. The oracle fixes this.

## Open items

* The Intimidated magnitude is still the caller's (no client value on the state).
