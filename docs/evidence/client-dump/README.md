# Client dump, real run (#337)

Build 27491293 (Steam `appmanifest_2694490`), `python scripts/client_dump.py build`, 2.5 minutes. Manifest:
[manifest-27491293.json](manifest-27491293.json). Method: [client-dump.md](../../specs/client-dump.md).

## Counts

- Schema tables for PoE 2: 1393. Parsed 1096 (544,273 rows, 94 tables empty). Absent 297. Failed 0.
- The 297 absent tables were searched by name across all 5,027,170 index paths, any directory and extension:
  no hits (`absent_tables.found_in_index` is empty). They are not in this client.
- Untyped array columns (schema type `array` with no element type): 76 columns in 46 tables, none failed now.
  - 11 inferred from the data, with packed-offset evidence for all of them: `Chests._col46` i32,
    `ConquerorsTroopTypes._col10` i32, `DuplicantType._col11` i32, `EffectDrivenSkill._col8` i32,
    `GeometryAttack._col14` i32, `WorldAreas._col53` i32, `NPCAudio._col14` and `_col15` i16,
    `EndgameMapContentAddition._col3`, `MonsterVarieties._col107` and `TableMonsterSpawners._col40` foreign row
    keys (target table unknown).
  - 65 have an empty array in every row, so there is no data to infer a type from. They are exported as empty
    lists (nothing is lost), type `unknown`, counted as `empty_columns`.
- Width mismatch tables, both now exported with inferred extra cells (`inferred_layout` in the manifest):
  - `MapPins`: row 258 bytes, schema 226. 32 extra bytes, exported as 8 i32 cells `_extra23_0..7`. Scores tie at the
    last column and the end of the row; the end is used.
  - `EndgameMapContentVisualIdentity`: row 43 bytes, schema 40. 3 extra bytes, exported as u8 cells
    `_extra4_0..2` (255, 255, 255 in the first rows). Tie between the last column and the end, the end is used.
- Table files in `Data/Balance` with no schema entry: 9, all with 0 rows (raw kept under `raw/`).
- `datcl64`: 1096 tables compared with their `datc64`: same row count and width in all 1096, identical fixed bytes in
  433 (those without strings), 48,524 of 48,524 sampled strings equal when decoded as UTF-32. They are the same
  data, not exported twice.
- Text files exported: 141,589 across 40 extensions (`ao` 86,423, `ot` 10,397, `epk` 9,901, `trl` 6,500, `act`
  2,224, `tmd` 12,732, `csd` 849, `it` 309, ...). The client has no `.otc` or `.ais` files. 744 `.tmd` and 4
  `.txt` files in text formats were binary. `mat`, `pet`, `fxgraph` and `arm` (about 3 GB of rendering assets)
  are left out unless `--extra-text` names them.
- Stat descriptions: 849 `.csd` files, 23,046 entries, 376,129 variants (all languages).
- Size on disk: 1.2 GB. `index.sqlite` is 524 MB.

## Binary formats

- Exported raw (`raw/`): `psg` 6, `dat` 2, `pjd` 1, `slg` 1, `bin` 1, `mtp` 1,887, unschemaed `datc64` 9 (24 MB).
- Parsed: all 6 `.psg` passive skill graphs into `parsed/psg.jsonl` (7,478 nodes, 8,859 links, 0 failures).
- Raw only, no parser: `dat` (2), `pjd`, `slg`, `bin`, `mtp`.
- Not exported, binary: `dds` 166,178, `header` 231,585, `ogg` 68,841, `smd` 35,115, `sm` 35,295, `fmt` 33,175,
  `tdt` 30,520, `tgm` 20,506, `tgt` 19,945, `ast` 19,903, `amd` 19,573, `datcl64` 3,475 (duplicates), `wav` 132,
  `bmp`, `png`, `jpg`, `ttf`; and 3,869,355 extensionless paths (shader caches). Full list: `remaining_binary`.
- Index coverage: 5,027,170 paths but 4,915,200 file records. Sampling 10 paths per skipped extension, all resolve
  except `dds` (0 of 10, the texture data is in the streamed bundles) and `header` (8 of 10).
  `_.index.high.bin` and `_.index.low.bin` (1.8 MB and 1.6 MB, a different format) are hashed, not parsed.

## The four values that were missed

One search each (locations only, values stay in the local dump):

| Search | Result |
| --- | --- |
| `search 6075 --table MonsterVarieties --column Special_Mods` | `MonsterVarieties.Special_Mods` row 23 (`Metadata/Monsters/RagingSpirit/RagingSpiritPlayerSummoned`) -> `Mods[6075]` (`MonsterSummonedSkullFastAttack1`) |
| `search AttackCrit` | column `MonsterVarieties.AttackCrit` (f32, 3465 rows) with its most common values |
| `search Recoup --table KeywordPopups --column Definition` | `KeywordPopups.Definition` row 198 (`Id Recoup`), which holds the 8 second window |
| `search SoulCoreStats` | table `SoulCoreStats`, 539 rows, columns and first rows with stat ids resolved |

`diff` is exercised on synthetic builds in `tests/unit/test_client_dump.py`. Only one real build is installed.
Tests: `tests/unit/test_client_dump.py` and `test_client_dump_infer.py`, 15 pass on Python 3.12 and 3.10 (the
inference tests run the node module on synthetic datc64 files and skip without node).
