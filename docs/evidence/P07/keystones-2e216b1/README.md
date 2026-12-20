# Keystones (#258, #276): evidence

> Digest note (#292): the damage snapshot hash is now `890901cb...` (was `6a14155b...`; the support catalog is v3, read from the client stat text). The commands below use it; the results are unchanged (the rule label of scored builds reads typed-hit/8 where it read typed-hit/6). See `docs/evidence/P07/supports-client-434e656/README.md`.

Base c86084f (#258) and d7aa14a (#276: Giant's Blood and Eldritch Battery), Steam build 27491293, PoB 0.26.0 at 2e216b1 as the oracle (dev only).
Spec: `docs/specs/keystones.md`. Commands run from the repository root:

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'
$tools = "$env:LOCALAPPDATA\pob2-chayula-audit\client-v1"
$E = 'docs/evidence/P07'; $D = "$E/keystones-2e216b1"
$H = '--cost-hash 449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3 --timing-hash d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895 --profile-hash 28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77 --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --gear-hash 188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8 --conversions-hash 9011172d1174756786dd947b866c458e3778b5008fb43b830fba6c6b431bbbc4 --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --class-base-hash 01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf --armour-hash 1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b --monsters-hash 896307cbabff01851c876ebff0f7f535841f89dc0cf50301e47e99c0d6e4e723 --damage-hash 890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f'
$K = '--keystones-hash 7501e7ae297df0cab7c58714325a978121d65f8fe40679c028ce07903d6bed72'
```

New snapshot hash: `catalog.keystones/1` `7501e7ae297df0cab7c58714325a978121d65f8fe40679c028ce07903d6bed72`. Every other hash is unchanged. The reader gains a `--keystones` mode
(`scripts/chayula_dat.mjs`: `--stats` plus the `KeywordPopups` table); the other modes are untouched.

| File | Content |
|---|---|
| `audit-keystones.txt` | Client catalog audit and the keystone table |
| `oracle.txt`, `oracle-rows.json` | PoB comparison, 193 rows (183 hit and defence variants, 10 legality rows) |
| `pob_keystones.json` | The variants and PoB's results (reduced to the compared outputs, plus the legality results), so the comparison replays without PoB |
| `audit-*.txt`, `audit-commands.txt` | Unchanged-digest checks and their commands |

## 1. Catalog audit (client only)

```powershell
python scripts/check_keystones.py --install $game --tools $tools $K --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --markdown $D/table.md
```

Exit 0. Two captures give the same digest (unchanged by #276: the snapshot is client data only). 165 keystone nodes: 38 on the default passive tree (the 38 of #246), 2 with a character keystone id off the tree
(Dance with Death, the unused Ghost Reaver), 125 atlas, league and map nodes. On the tree: 5 modeled (Resolute Technique, Iron Reflexes, Avatar of Fire, Giant's Blood,
Eldritch Battery), 4 partial (Chaos Inoculation, Blackflame Covenant, Blood Magic, Embrace the Night), 29 refused with a stated
mechanic. The table is in `docs/specs/keystones.md`. The script also checks that the off-hand flag the legality checks read (`GiantsBlood`) names the Giant's Blood node of the tree.

## 2. PoB comparison

```powershell
python scripts/check_keystones_pob.py --install $game --tools $tools $H $K `
  --set pob $E/pob-scenarios-2e216b1/pob_hits.json $E/defence-2e216b1/pob_def_raw.json `
  --set lexicon $E/lexicon-2e216b1/pob_lex_hits.json $E/lexicon-2e216b1/pob_lex_def.json `
  --inputs pob $E/pob-scenarios-2e216b1/scenarios_in.json --inputs lexicon $E/lexicon-2e216b1/scenarios_lex_in.json `
  --pob-results $D/pob_keystones.json --json $D/oracle-rows.json
```

Replays the saved PoB side (no PoB needed): expected exit 0 and `{'ok': 193}`. To rerun PoB (pob2-mcp engine class, PoB 0.26.0 at 2e216b1; do not use the pob2 MCP server)
replace the last two arguments by `--pob-root <checkout> --save-pob $D/pob_keystones.json`; `scripts/pob_keystone_runner.lua` runs the variants.

15 scenarios (10 PoB hit scenarios and their `+body` and `+eva` copies, `def_es_evasion_armour` with and without a body armour with energy shield (Golden Mantle), and `mixed_02`, `mixed_09`, `mixed_10`, `mixed_11` as they are: their own
nodes hold keystones in PoB). Each scenario without keystones, with each of the 9 keystones allocated, and with 5 pairs (the two new ones: Eldritch Battery with Chaos Inoculation and with Blood Magic). Compared: AverageHit, AverageDamage, Speed,
TotalDPS, HitChance, CritChance, ManaCost (the cost the replay pays against PoB's `ManaCost`; not for Blood Magic, which PoB pays in Life), Life, Mana, Spirit, Armour, Evasion, Energy Shield, resistance totals and maxima. A variant counts only when its baseline matches.

Result: 193 ok, 0 mismatch, 0 refused; the 135 rows of #258 are unchanged and still ok. The effects PoB shows against the keystone-free baseline: Resolute Technique (Accuracy 336 to 672, hit chance 53 to 75 against
1500 evasion, crit chance to 0, DPS 22.48 to 30.99), Avatar of Fire (damage 29.9 to 22.6 on an attack), Blackflame Covenant (fire spell hit 14.4 to 11.8), Chaos
Inoculation (Life 1), Iron Reflexes (Armour and Evasion swap), Blood Magic (Mana 0), Embrace the Night (Spirit 0), Giant's Blood (Life 699 to 684), Eldritch Battery (`def_es_evasion_armour+body`: Energy Shield 105 to 0, Mana 336 to 424; `fireball_fire_nodes+body`: Energy Shield 74 to 0, Mana 273 to 351, ManaCost 10 to 20;
`spark_lightning_nodes` ManaCost 5 to 10; PoB moves the energy shield base into the mana base before the mana increases, which the engine reproduces). The rule id gains `+9` (for example `typed-hit/6+9`) exactly where a hit flag changed the hit; defence-only keystones stay in the hit report as unapplied.

Two scenarios were dropped (`mace_strike_aspd_crit_acc`, `armour_breaker_amulet_crit`): their baseline is unmapped because their weapon is not reproducible by a client base. That is an earlier limit, not a keystone one.
Whole-build `mixed_09` (Avatar of Fire), `mixed_10` and `mixed_11` (Iron Reflexes, Chaos Inoculation and others) match PoB on the compared fields with keystones read; their coverage stays low
(see oracle.txt) because other stats of those scenarios are unread.

### Giant's Blood legality (#276)

The 10 legality rows (`legality/<main hand>+<off hand>/baseline` and `/keystone_giants_blood`, 5 pairings of Aberrant Sledge, Akoyan Club, Aegis Buckler and Long Quarterstaff) run the PoB variants with a `legality` field
(`scripts/pob_keystone_runner.lua`): the main hand is worn in Weapon 1, PoB's `ItemsTab:IsItemValidForSlot` answers for the off-hand item, and the attribute requirements PoB reads for the worn weapons are kept. The engine side is
`scripts/keystone_legality.py`: `LegalityValidator` over the committed P02 catalog slice and slot probe, with the Giant's Blood node added to the slice. Compared: the off-hand pairing (PoB valid, engine LEGAL), and each weapon requirement
(met by the engine at PoB's value, not met one below). PoB: Str 163 to 489 and Dex 9 to 27 with the keystone; the shield's Dex is not tripled (compared between the two PoB runs, because the slice lists another Dex requirement for the shield than the PoB checkout);
Sledge or Club next to Club, Sledge or Buckler is valid only with the keystone, Club next to Buckler without it. Result: 10 ok.

Not compared: unmodeled lines of the partial keystones, the refused keystones, and keystones from items and jewels (the same rows reach the same code; `tests/unit/test_keystones.py` covers the row path).

## 3. Unchanged digests

See `audit-commands.txt` for the commands.

Each audit script, run as in its README with the new code (outputs `audit-*.txt`), gives the same digest as before:

| Check | Digest | Result |
|---|---|---|
| `check_typed_v4.py` | `664076cae151f765262f75be76e490f16e855a5fb2c9fd19deff9045863a60d8` | 21 ok, 7 allowed:unmapped, 5 allowed:mismatch, 4 allowed:refused, 2 skipped |
| `check_typed_v5.py` | `a12ee642954391e3d1932de870c99282c693598003c0b365123397f7faecfba1` | 23 ok |
| `check_typed_v6.py` | `1a7ef8f654f0b4a4ce56180c64b19e5db39cc48a3dc05931bee7bec3dd9130c7` | 29 ok |
| `check_defences.py` (48 scenarios) | `462c994a1447808c76e77ae7f50f16a69c3a829fce3c3932de17ed534532e8e2` | 48 ok |
| `check_defences.py` (39 end-to-end) | `d6f2bea7a405eaa4e23c000016e8ac276935a2cd0dbbc8c7435e29a50597fda1` | 39 ok |
| `check_defences.py` (lexicon) | `505cba5d70c832217aa36b54d8fcab4804b519957b3c07ea40f432d1fc4abe26` | as before |
| `check_conditions.py` | `40aeb64f34c0eb8c6deab1569fa568ce9fd9ce178bb2aab9224a0ace05e5c6f3` | 20 + 5 ok |
| `check_client_score.py` (parity) | `cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5` | 37 ok, 13 allowed:unmapped, 10 allowed:refused, 2 allowed:skipped, 8 allowed:mismatch |

## 4. Unit tests

```powershell
python -m pytest tests -q
```

3.12 and 3.10 (`py312-a`, `py310-a`): 5600 passed, 185 skipped, 1 xfailed, 0 failed on each (#276; the run was split over 6 processes by test file, the same files). `tests/unit/test_keystones.py`: 16 tests, plus one in `test_client_score.py`;
#276 adds tests in `test_keystones.py` (rules, energy shield to mana, the cost keystone), `test_timed_replay.py` (cost multiplier) and `test_p02_t03_1_slot_rules.py` (Giant's Blood in the off-hand and requirement checks; the old
test that pinned an unknown off-hand pairing now pins the violation and the legal case).
