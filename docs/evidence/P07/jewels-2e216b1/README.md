# Jewels (#247): evidence

> Digest note (#292): the damage snapshot hash is now `890901cb...` (was `6a14155b...`; the support catalog is v3, read from the client stat text). The commands below use it; the results are unchanged (the rule label of scored builds reads typed-hit/8 where it read typed-hit/6). See `docs/evidence/P07/supports-client-434e656/README.md`.

Base cfbc04d, Steam build 27491293, PoB 0.26.0 at 2e216b1 as the oracle (dev only). Spec: `docs/specs/jewels.md`. Commands run from the repository root:

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'
$tools = 'C:\Users\Elias\AppData\Local\pob2-chayula-audit\client-v1'
$E = 'docs/evidence/P07'; $D = "$E/jewels-2e216b1"
$H = '--cost-hash 449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3 --timing-hash d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895 --profile-hash 28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77 --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --gear-hash 188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8 --conversions-hash 9011172d1174756786dd947b866c458e3778b5008fb43b830fba6c6b431bbbc4 --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --class-base-hash 01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf --armour-hash 1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b --monsters-hash 896307cbabff01851c876ebff0f7f535841f89dc0cf50301e47e99c0d6e4e723 --damage-hash 890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f'
$J = '--jewels-hash 23184289b9b7305c429ad3b5ed66d5eb3c7cdd02f4e8007f3eb7798a965ebbed'
```

New snapshot hash: `catalog.jewels/1` `23184289b9b7305c429ad3b5ed66d5eb3c7cdd02f4e8007f3eb7798a965ebbed`
(`python -m pob2opt.catalog.jewels --install $game --tools $tools`). Every other hash is unchanged.

| File | Content |
|---|---|
| `audit-jewels.txt` | Client catalog audit |
| `oracle.txt`, `oracle-rows.json` | PoB comparison, 103 variants |
| `pob_jewels.json` | The variants and PoB's results (reduced to the compared outputs), so the comparison replays without PoB |
| `audit-typed4.txt`, `audit-typed5.txt`, `audit-typed6.txt`, `audit-defences-48.txt`, `audit-defences-39.txt`, `audit-defences-lexicon.txt`, `audit-conditions.txt`, `audit-parity.txt` | Unchanged-digest checks |

## 1. Catalog audit (client only)

```powershell
python scripts/check_jewels.py --install $game --tools $tools $J --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a
```

Exit 0. Two captures give the same digest. Counts:

* bases of class `Jewel`: 9; plain 3 (Ruby, Emerald, Sapphire); refused 6 (4 Time-Lost: radius; Diamond and Timeless: `not_for_sale`).
* jewel-domain mods (domain 11, from the bases' `ModDomain`): 906 = 472 unique-generation (refused), 214 radius (refused), 158 modeled, 51 that no plain base rolls (spawn weight 0), 11 corrupted-generation (refused).
* the 158 modeled mods: 148 with every stat read by the client lexicon, 10 with the one stat refused (8 `variants differ in wording`, 2 `text is not a sentence shape the grammar reads`). Row kinds of the read stats: INC 127, BASE 6, CHANCE 6, RECOVER 5, PERCENT 2, FASTER 2.
* rarity limits from `Rarity`: Magic 1 prefix, 1 suffix, 1 to 2 mods; Rare 3 and 3, 4 to 6 mods; Normal and Unique 0.
* sockets (`IsJewelSocket`): 68, all passive nodes of the passives snapshot. 6 are sinister (`PassiveJewelSlots.SinisterJewelSocket`) and anointment-only (`PassiveSkills.IsAnointmentOnly`): `voices_jewel_slot1` to `5` (62152 26178 23960 39087 3367) and `DeliriumAnoint_ZarokhsGift_` (11184). They come from the Voices unique or an anoint, and jewels there are refused. 62 tree sockets remain. `AscendancyWitch3Notable1` is an ascendancy notable flagged as a socket; it stays a socket and its ascendancy is not checked here.
* the audit's `records` line (a digest of bases, reason counts, reading states and socket ids): `188581af33546d372b6d457118cda4c8fce2e0152d752060609eb7a46f778e06`.

## 2. PoB comparison

```powershell
python scripts/check_jewels_pob.py --install $game --tools $tools $H $J `
  --set pob $E/pob-scenarios-2e216b1/pob_hits.json $E/defence-2e216b1/pob_def_raw.json `
  --set lexicon $E/lexicon-2e216b1/pob_lex_hits.json $E/lexicon-2e216b1/pob_lex_def.json `
  --inputs pob $E/pob-scenarios-2e216b1/scenarios_in.json --inputs lexicon $E/lexicon-2e216b1/scenarios_lex_in.json `
  --pob-results $D/pob_jewels.json --json $D/oracle-rows.json
```

Replays the saved PoB side (no PoB needed): expected exit 0, `{'ok': 102, 'allowed:mismatch': 1}`, records `b3cf9b28888b30cb547599eb06cd4904d38d687fa7f1dee6b7e2dfd8eb26b881`.
To rerun PoB (needs the pob2-mcp engine class and a PoB 0.26.0 checkout at 2e216b1; `--pob-root`, `--pob2-mcp`; do not use the pob2 MCP server) replace the last
two arguments by `--pob-root <checkout> --save-pob $D/pob_jewels.json`; it gave the same records digest.

Eight PoB scenarios run as 11 setups (`mace_strike_phys_pct` and `fireball_fire_nodes` also with a body armour worn, `+body`, and `fireball_fire_nodes` against 40% fire resistance, `+res`). Each setup is scored without jewels
and with the jewel configurations that fit its skill (one or two jewels, sockets 26725 and 36634). The jewel is an item in the socket in PoB (line text from PoB's `ModJewel.lua`); the engine reads the client mod by id and rolls the same value.
103 variants: 11 baselines and 92 with jewels, 82 of them change a PoB output. A variant is compared on `AverageHit`, `AverageDamage`, `Speed`, `TotalDPS`, hit chance (within the rounding bounds of PoB's integer hit ends, as in `check_client_score.py`) and
on Life, Armour, Evasion, Energy Shield and the resistance totals and maxima (exact). A variant counts only when its jewel-less baseline matches.

Result: 102 ok, 1 allowed mismatch, 0 refused.

| Mod kinds | Variants with an effect in PoB | Result |
|---|---|---|
| increased attack, physical, melee damage (`JewelAttackDamage`, `JewelPhysicalDamage`, `JewelMeleeDamage`) | TotalDPS changes | equal within the bound |
| attack speed, cast speed | Speed and TotalDPS change | equal |
| critical damage bonus | CritMultiplier changes | equal |
| accuracy | hit chance changes in 3 scenarios | equal |
| elemental, fire, spell damage | TotalDPS changes | equal |
| armour, evasion, energy shield (increased) | Armour 2, Evasion 10, Energy Shield 4 scenarios | exact |
| maximum fire, cold, lightning resistance | resistance maxima change in every scenario | exact |
| two jewels in two sockets, Magic and Rare jewels | all of the above | equal |

The mismatch: `pob/fireball_fire_nodes+res/refused_penetration`. "Damage Penetrates 9% Fire Resistance" is a stat the lexicon refuses (`variants differ in wording`). The engine lists it as refused
(coverage 0.75) and does not apply it, so the hit is 8.00 against PoB's 9.23 DPS against an enemy with 40% fire resistance. Against an enemy with 0% resistance PoB does not apply it either (the same jewel in the
other scenarios is equal). No other variant differs. Baselines: all 8 scenarios and their `+body` and `+res` copies are equal to PoB within the same bounds as the whole-build parity.

Socket sets (printed first in `oracle.txt`): the client has 62 tree sockets. PoB's tree 1_0 has 66 jewel sockets: the 6 sinister and anointment-only nodes above (PoB does not exclude them) and 60 of the 62 client tree sockets. The two client tree sockets PoB lacks are `AscendancyWitch3Notable1` and `jewel_slot2019`. Every comparison socket (26725, 36634) is a tree socket in both.

Not compared: maximum life, flat resistances and critical chance on plain jewels (the client has no such mod on Ruby, Emerald or Sapphire in this build), radius and timeless jewels (refused), and anything with a stat the lexicon
refuses besides the one case above. The unit tests apply life and unread stats with synthetic mods.

## 3. Unchanged digests

Each audit script, run as in its README, with the new code (outputs `audit-*.txt`):

| Check | Digest | Result |
|---|---|---|
| `check_typed_v4.py` | `664076cae151f765262f75be76e490f16e855a5fb2c9fd19deff9045863a60d8` | 21 ok, 7 allowed:unmapped, 5 allowed:mismatch, 4 allowed:refused, 2 skipped |
| `check_typed_v5.py` | `a12ee642954391e3d1932de870c99282c693598003c0b365123397f7faecfba1` | 23 ok |
| `check_typed_v6.py` | `1a7ef8f654f0b4a4ce56180c64b19e5db39cc48a3dc05931bee7bec3dd9130c7` (and the typed-hit/5 line `a12ee642...`) | 29 ok |
| `check_defences.py` (48 scenarios) | `462c994a1447808c76e77ae7f50f16a69c3a829fce3c3932de17ed534532e8e2` | 48 ok |
| `check_defences.py` (39 end-to-end) | `d6f2bea7a405eaa4e23c000016e8ac276935a2cd0dbbc8c7435e29a50597fda1` | 39 ok |
| `check_defences.py` (lexicon) | `505cba5d70c832217aa36b54d8fcab4804b519957b3c07ea40f432d1fc4abe26` | as before |
| `check_conditions.py` | `40aeb64f34c0eb8c6deab1569fa568ce9fd9ce178bb2aab9224a0ace05e5c6f3` | 20 + 5 ok |
| `check_client_score.py` (whole-build parity, support catalog v2) | `cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5` | 29 of 45 ranked, TotalEHP equal on 42 |

`catalog/passives.py` is not changed; the passives snapshot hash `ae8a3f68...` is the one the pairing check in section 1 loads. The passives audit digest `58ce0ea1...` needs inputs that are not in the repository and was not rerun.
The gear snapshot (`gear_mods/2`) hash `188fa6d2...` is unchanged: the gear change is one function, `gear.is_jewel_slot`, and the slot check that uses it.

## 4. Unit tests

```powershell
python -m pytest tests -q
```

3.12 and 3.10 (`py312-a`, `py310-a`): 5555 passed, 185 skipped, 1 xfailed on each. `tests/unit/test_jewels.py`: 36 tests (socket legality, refusals with reasons, opt-in identity, a stat of each kind, pinned and stale snapshots).
