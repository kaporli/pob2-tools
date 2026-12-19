# Keystones (#258): evidence

Base c86084f, Steam build 27491293, PoB 0.26.0 at 2e216b1 as the oracle (dev only). Spec: `docs/specs/keystones.md`. Commands run from the repository root:

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'
$tools = "$env:LOCALAPPDATA\pob2-chayula-audit\client-v1"
$E = 'docs/evidence/P07'; $D = "$E/keystones-2e216b1"
$H = '--cost-hash 449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3 --timing-hash d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895 --profile-hash 28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77 --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --gear-hash 188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8 --conversions-hash 15d773ddae09da0d4245ac9b430d3e4a21d4882236aa35e764badfc95dff2526 --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --class-base-hash 01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf --armour-hash 1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b --monsters-hash 896307cbabff01851c876ebff0f7f535841f89dc0cf50301e47e99c0d6e4e723 --damage-hash 6a14155b19d40b406f2bf4921e5e223a403cac8bea13b49855dc55a332eb2cb7'
$K = '--keystones-hash 7501e7ae297df0cab7c58714325a978121d65f8fe40679c028ce07903d6bed72'
```

New snapshot hash: `catalog.keystones/1` `7501e7ae297df0cab7c58714325a978121d65f8fe40679c028ce07903d6bed72`. Every other hash is unchanged. The reader gains a `--keystones` mode
(`scripts/chayula_dat.mjs`: `--stats` plus the `KeywordPopups` table); the other modes are untouched.

| File | Content |
|---|---|
| `audit-keystones.txt` | Client catalog audit and the keystone table |
| `oracle.txt`, `oracle-rows.json` | PoB comparison, 135 variants |
| `pob_keystones.json` | The variants and PoB's results (reduced to the compared outputs), so the comparison replays without PoB |
| `audit-*.txt`, `audit-commands.txt` | Unchanged-digest checks and their commands |

## 1. Catalog audit (client only)

```powershell
python scripts/check_keystones.py --install $game --tools $tools $K --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --markdown $D/table.md
```

Exit 0. Two captures give the same digest. 165 keystone nodes: 38 on the default passive tree (the 38 of #246), 2 with a character keystone id off the tree
(Dance with Death, the unused Ghost Reaver), 125 atlas, league and map nodes. On the tree: 3 modeled (Resolute Technique, Iron Reflexes, Avatar of Fire),
5 partial (Chaos Inoculation, Blackflame Covenant, Blood Magic, Embrace the Night, Giant's Blood), 30 refused with a stated
mechanic. The table is in `docs/specs/keystones.md`.

## 2. PoB comparison

```powershell
python scripts/check_keystones_pob.py --install $game --tools $tools $H $K `
  --set pob $E/pob-scenarios-2e216b1/pob_hits.json $E/defence-2e216b1/pob_def_raw.json `
  --set lexicon $E/lexicon-2e216b1/pob_lex_hits.json $E/lexicon-2e216b1/pob_lex_def.json `
  --inputs pob $E/pob-scenarios-2e216b1/scenarios_in.json --inputs lexicon $E/lexicon-2e216b1/scenarios_lex_in.json `
  --pob-results $D/pob_keystones.json --json $D/oracle-rows.json
```

Replays the saved PoB side (no PoB needed): expected exit 0 and `{'ok': 135}`. To rerun PoB (pob2-mcp engine class, PoB 0.26.0 at 2e216b1; do not use the pob2 MCP server)
replace the last two arguments by `--pob-root <checkout> --save-pob $D/pob_keystones.json`; `scripts/pob_keystone_runner.lua` runs the variants.

14 scenarios (10 PoB hit scenarios and their `+body` and `+eva` copies, `def_es_evasion_armour`, and `mixed_02`, `mixed_09`, `mixed_10`, `mixed_11` as they are: their own
nodes hold keystones in PoB). Each scenario without keystones, with each of the 8 keystones allocated, and with 3 pairs. Compared: AverageHit, AverageDamage, Speed,
TotalDPS, HitChance, CritChance, Life, Mana, Spirit, Armour, Evasion, Energy Shield, resistance totals and maxima. A variant counts only when its baseline matches.

Result: 135 ok, 0 mismatch, 0 refused. The effects PoB shows against the keystone-free baseline: Resolute Technique (Accuracy 336 to 672, hit chance 53 to 75 against
1500 evasion, crit chance to 0, DPS 22.48 to 30.99), Avatar of Fire (damage 29.9 to 22.6 on an attack), Blackflame Covenant (fire spell hit 14.4 to 11.8), Chaos
Inoculation (Life 1), Iron Reflexes (Armour and Evasion swap), Blood Magic (Mana 0), Embrace the Night (Spirit 0), Giant's Blood (Life 699 to 684). The engine rule is
The rule id gains `+9` (for example `typed-hit/6+9`) exactly where a hit flag changed the hit; defence-only keystones stay in the hit report as unapplied.

Two scenarios were dropped (`mace_strike_aspd_crit_acc`, `armour_breaker_amulet_crit`): their baseline is unmapped because their weapon is not reproducible by a client base. That is an earlier limit, not a keystone one.
Whole-build `mixed_09` (Avatar of Fire), `mixed_10` and `mixed_11` (Iron Reflexes, Chaos Inoculation and others) match PoB on the compared fields with keystones read; their coverage stays low
(see oracle.txt) because other stats of those scenarios are unread.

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

3.12 and 3.10 (`py312-a`, `py310-a`): 5570 passed, 185 skipped, 1 xfailed, 0 failed on each. `tests/unit/test_keystones.py`: 12 tests, plus one in `test_client_score.py`.
