# PoB scenarios for condition rows (PoB 0.26.0, commit 2e216b1)

> Digest note (#292): the damage snapshot hash is now `890901cb...` (was `6a14155b...`; the support catalog is v3, read from the client stat text). The commands below use it; the results are unchanged (the rule label of scored builds reads typed-hit/8 where it read typed-hit/6). See `docs/evidence/P07/supports-client-434e656/README.md`.

27 scenarios computed by Path of Building PoE2 0.26.0 at commit 2e216b1, passive tree 1_0, character level 50, enemy `None` at level 50, quality 0,
Rare items at 50% rolls (`Implicits: 0`), nodes allocated directly. Each scenario was run with one condition off and on (config var set off, recalculated twice, set
on, recalculated twice, set off again; stable and reversible in all 27). Each carries the game `requires` strings of the stats it targets. PoB is a test oracle
here. Spec: `docs/specs/typed-hit-7.md`.

| File | Content |
|---|---|
| `scenarios_cond_in.json` | The scenario definitions: class, level, skill, nodes, items (client mod ids, rolled lines), the game `requires` strings, the PoB config vars and which carriers target them. |
| `pob_cond_hits.json` | PoB hit outputs with the condition off and on (`pob_off`, `pob_on`: `hit`, `hit_all`, `global_out`), the changed fields. |
| `pob_cond_def.json` | PoB defence outputs off and on (`pob_def_off`, `pob_def_on`), the changed fields. |
| `condition_map.json` | Game wording to PoB config var, value and polarity (`inverted`). Test tooling for the oracle: not an engine input. |
| `requires_freq.json` | Every `requires` string on a passive or item stat, with its carriers (nodes, item mods). |
| `pob_cond_hit_raw.json`, `pob_cond_def_raw.json` | Runner output before `assemble_cond.py`. |
| `typed7_output.txt` | Output of the audit command below (with `--coverage` and the allow list). |
| `scripts/` | `list_conditions.py`, `gen_cond_inputs.py` (build the inputs), `runner_cond.lua`, `run_cond.py` (run them), `assemble_cond.py`, `summarize.py`. Paths are arguments. |

Not in this directory: the client stat snapshot `client_stats_snapshot.json` (`python -m pob2opt.catalog.client_stats --install $game --tools $tools --out client_stats_snapshot.json`,
8 MB) and the client excerpts (`passive-excerpt/`, `gear-excerpt/`, `p12-dev/`, as for the other P07 sets), which only `gen_cond_inputs.py` and `list_conditions.py` read.

## Reproduce the dataset

Needs a PoB checkout at 2e216b1, `pob2-mcp` on the path, the client excerpts and the client stat snapshot. `$runs` holds the excerpts, `$ds` is this directory.

```powershell
python -I scripts/list_conditions.py <this worktree> $runs $ds              # requires_freq.json
python -I $ds/scripts/gen_cond_inputs.py <this worktree> $runs $ds          # scenarios_cond_in.json, condition_map.json
python $ds/scripts/run_cond.py <PoB checkout at 2e216b1> $ds                # pob_cond_hit_raw.json, pob_cond_def_raw.json
python -I $ds/scripts/assemble_cond.py $ds                                  # pob_cond_hits.json, pob_cond_def.json
```

## Audit

`$game`, `$tools` as in the specs; run from the repository root. Hashes for build 27491293: constants `6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b`,
class base `01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf`, armour bases `1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b`,
passives `ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a`, gear (`catalog.gear_mods/2`) `188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8`,
conversions `9011172d1174756786dd947b866c458e3778b5008fb43b830fba6c6b431bbbc4`, cost `449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3`, timing
`d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895`, profile `28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77`, damage
`890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f`.

```powershell
python scripts/check_conditions.py --install $game --tools $tools --coverage `
  --cost-hash 449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3 --timing-hash d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895 `
  --profile-hash 28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77 --damage-hash 890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f `
  --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --gear-hash 188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8 `
  --conversions-hash 9011172d1174756786dd947b866c458e3778b5008fb43b830fba6c6b431bbbc4 --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b `
  --class-base-hash 01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf --armour-hash 1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b `
  --allow enemy_blinded,endurance_charges
```

Defaults: `--dataset docs/evidence/P07/conditions-2e216b1`, `--reference` the PoB scenario sets of `pob-scenarios-2e216b1` and `lexicon-2e216b1` (skill ids, the PoB weapon
blocks of the bases the scenarios wear, the level 50 enemy: armour 808, evasion 462), `--ascendancy docs/evidence/P07/ascendancy-2e216b1`. `--no-parity` runs only
the coverage, `--coverage` is optional. Without `--allow` the run exits 1 on the two scenarios below.

Expected: 25 ok (20 of them change a modeled field), 1 allowed mismatch, 1 allowed unmapped, exit 0, records
`40aeb64f34c0eb8c6deab1569fa568ce9fd9ce178bb2aab9224a0ace05e5c6f3` (the digest includes the allow list's `allowed:` prefixes).

### What is compared

Each state runs on the engine (`typed-hit/7`) and equals PoB or not. The engine's condition set is the scenario's game strings in the state where the condition
holds (PoB's polarity from `condition_map.json`). A counted wording (`per Frenzy Charge`) goes to `HitRequest.counts` with 3, PoB's maximum charges; the others to
`conditions`. The negated
condition `if you haven't been Stunned Recently` holds in PoB's off state, so the string is supplied there. No condition is inferred from another.

* Hit: hit chance, base crit chance, crit chance, crit multiplier, speed, per-type hit ends (the tolerances of `check_typed_v4.py`). The base accuracy comes
  from the class (`HitRequest.character`), so a missing accuracy row shows as a hit chance difference. Weapons are matched by PoB's weapon block.
* Defences: Life, Mana, EnergyShield, Spirit, Armour, Evasion, attributes, resistances, exactly. PoB fields the engine does not model (taken-hit
  multipliers, EHP, ...) are listed in the scenario notes, not compared.

In 20 scenarios PoB changes a field the engine models and the engine changes it the same way. In 5 (`killed_recently`, `stationary`, `not_stunned_recently`,
`mana_flask_8s`, `in_stealth`) PoB changes only fields the engine does not model: they are ok, and show no engine change.

### Per scenario (hit and defence: PoB changes a modeled field / the engine does)

| Scenario | Game string | Hit | Defence | Result |
|---|---|---|---|---|
| low_life | while on Low Life | yes / yes | no / no | ok |
| full_life | while on Full Life, when on Full Life | yes / yes | no / no | ok |
| low_mana | while on Low Mana | yes / yes | no / no | ok |
| enemy_bleeding | against Bleeding Enemies | yes / yes | no / no | ok |
| enemy_immobilised | against Immobilised Enemies | yes / yes | no / no | ok |
| enemy_low_life | against Enemies that are, on Low Life (two entries) | yes / yes | no / no | ok |
| crit_recently_spell | if you've dealt a Critical Hit Recently | yes / yes | no / no | ok |
| hit_recently | if you have been Hit Recently | no / no | yes / yes | ok |
| ignited | while Ignited | yes / yes | no / no | ok |
| leeching | while Leeching | yes / yes | no / no | ok |
| moving | while moving | yes / yes | yes / yes | ok |
| surrounded | while Surrounded | yes / yes | yes / yes | ok |
| flask_effect | during any Flask Effect | yes / yes | yes / yes | ok |
| have_totem | while you have a Totem | yes / yes | no / no | ok |
| sprinting | while Sprinting | no / no | yes / yes | ok |
| dodge_rolled_recently | if you've Dodge Rolled Recently | no / no | yes / yes | ok |
| shapeshifted | while Shapeshifted | yes / yes | no / no | ok |
| enemy_ailments | against Enemies affected by Elemental Ailments | yes / yes | no / no | ok (the config var `conditionEnemyIgnited` is a guess, kept: it changes the output and the engine equals it) |
| killed_recently, stationary, not_stunned_recently, mana_flask_8s, in_stealth | | no / no | no / no | ok, nothing modeled changes |
| enemy_blinded | against Blinded Enemies | yes / yes | no / no | mismatch (allowed) |
| frenzy_charges | per Frenzy Charge (count 3) | yes / yes | no / no | ok |
| power_charges | per Power Charge (count 3) | yes / yes | no / no | ok |
| endurance_charges | per Endurance Charge | | | unmapped (allowed) |

### Causes of the two differences

* `enemy_blinded`: the engine's two `Damage` INC rows are right (hit ends equal PoB). PoB's Blinded config also lowers the enemy's evasion: hit chance 94 against 88, crit
  chance 4.7 against 4.4. PoB's own accuracy (336) gives 94% at an enemy evasion of 362 to 377 (the scenario's is 462, a reduction of about 20% fits; the PoB source for it
  was not read: unverified). A state effect of a condition, not a row; the engine does not model it.
* `endurance_charges`: the carrier is a line of a unique-only stat (`melee_damage_+%_per_endurance_charge`), no client item mod, and the engine takes items by mod id. Not run.

### Dataset quirk: one stored string, two entries

The dataset keys a stat's `requires` tuple as one string joined with ` ; `. `against Enemies that are ; on Low Life` is two lexicon entries,
`against Enemies that are` and `on Low Life` (the stat text is split at `are` and `on`). The engine matches entries, so the caller supplies both and the audit splits the
dataset string on ` ; `. Before the split `enemy_low_life` showed as a mismatch (nothing enabled).

### Coverage (`--coverage`)

Rows of the client lexicon (build 27491293) that a condition makes applicable: the row names a consumer (damage, crit, accuracy, speed on the hit; the defence pools,
attributes and resistances on `defences()`), no `scale`, no `unapplied`, kind INC, MORE or BASE. Skill tags and weapon classes still decide per skill.

| | Rows | With `requires` | Applicable given the conditions | Hit | Defence | Need 2+ strings | Counted (need a count) |
|---|---|---|---|---|---|---|---|
| Tree (8879 rows) | 2097 | | 1129 | 838 | 291 | 63 | 56 |
| Item mods (6928 stat rows) | 1563 | | 657 | 546 | 111 | 61 | 155 |

The tables per condition string and per counted wording (67 wordings, with `counts=`) (284 strings with a single-string applicable row) is in `typed7_output.txt`; the largest: `for Minions` 263, `for Allies in your Presence` 170, `while Shapeshifted` 49,
`for Companions` 45, `while your Companion is in your Presence` 45, `for Fragment Skills` 35, `while Surrounded` 28, `with Ambushing Skills` 24, `for Hits against you` 23,
`per Power Charge` 20, `per Frenzy Charge` 19, `while moving` 18.

### Ascendancy notables (#246)

PoB's ascendancy scenarios (`../ascendancy-2e216b1`) classify the nodes of each ascendancy; the rows are the client's. Of 206 notables with stats, 2 are fully read without
conditions. Six more are fully read once their conditions and counts are supplied; four of them are counted (`counts=`), and applying the value once would be wrong:

| Ascendancy | Notable | Condition | Counted |
|---|---|---|---|
| Lich | Price of Power | for Spells which do not already consume Power Charges consume a Power Charge if able to | no |
| Ritualist | Corrupted Lifeforce | against Enemies affected by Blood Boils | no |
| Shaman | Sacred Flow | for each of your empty Charm slots | yes |
| Shaman | Druidic Champion | for Every 2 Rage | yes |
| Gemling Legionnaire | Thaumaturgical Infusion | per Blue / Green / Red Support Gem Socketed | yes |
| Gemling Legionnaire | Integrated Efficiency | per Connected Blue / Green / Red Support Gem | yes |

17 more are partly read (at least one more row, others still open subjects, no consumer or refused; listed in `typed7_output.txt`).
