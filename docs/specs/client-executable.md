# Client executable analysis (#339)

Static, read-only analysis of the installed game binary for client-side formulas and constants. Nothing was run, patched or
injected; no network use. Build and addresses below are for Steam build 27491293 (manifest `buildid`). Addresses are RVAs from
image base 0x140000000. The values live in `pob2opt/catalog/client_executable.py`; no decompiled code, binary or client content is
kept in the repo.

## Method

* File: `PathOfExileSteam.exe`, 85.9 MB, the game. `PathOfExile_x64Steam.exe` (496 KB) is a launcher. `.text` entropy 6.45: not packed.
* Tools (venv under `%LOCALAPPDATA%\pob2-exe-analysis\27491293\`): Python 3.12, `pefile` (sections, strings), `capstone` (x86-64
  disassembly), `numpy` (scan for rip-relative references). No Ghidra: the targeted scans below were enough and cheap. Small scripts
  there: strings dump, xref scan, immediate scan, disassembler, a function summary.
* The binary holds no stat ids as text. Stat code refers to a stat by its row number in `Stats` (the #337 dump, `Stats.jsonl`),
  and the exe number is the dump row number counting the header as row 0, so `exe index = data row index + 1` (verified on the
  deflect chain and `virtual_maximum_block_%`, whose neighbours are named in the code as the data predicts).
* Reading a stat is `mov edx, <index>` then a call to one getter. Derived stats are registered with `mov edx, <index>` and a call
  to one registrar, with the calculating function as `r8` and the stat ids it reads as an array. Finding a stat's registrar gives its
  formula; finding the immediate for a dependency gives its readers.
* `GameConstants` rows are loaded by name in one function (0x2b150c0 on) into globals. `DefaultMaxEvadeChancePercent` and
  `BasePercentDamageDeflected` have no reader through a rip-relative load (searched .text); the client does not use them there.

## Results

| Target | Result | Where |
|---|---|---|
| Armour ratio | found: 10 | 0x2b94cd0, constant at 0x2b94cfb: reduction = A / (A + 10 * D), A absolute armour, D the hit damage |
| Armour cap | found, not a constant: reduction = min(maximum, extra + A/(A+10D)), maximum is the stat `maximum_physical_damage_reduction_%` (50 under `maximum_physical_damage_reduction_is_50%` or the Sacred Bastion keystone, 0x27da230). The 90 is data. | 0x2b94d2e |
| Resistance floor | found: -200 | 0x271fa78: resistance = min(maximum, max(uncapped, -200)); 0x271f8f0 for fire, same shape per element |
| Resistance cap | found: maximum resistance = min(sum, 90) | 0x271e59c (0x271e470, fire; the other elements are separate functions of the same shape, not read one by one) |
| Block cap 90 | not found. Maximum block = `object_inherent_base_maximum_block_%_from_ot` + `combined_additional_maximum_block_%` (0x263c9c0), with `maximum_block_chance_override` and the bulwark override (0x263ca90); block = min(uncapped, maximum) (0x263c190). No 90 in these functions or in 0x263b000 to 0x263d000. | |
| Deflect chance | found: min(0.95, max(0, 1.5 * (1 - A / (A + 0.12 * B)))), A the accuracy, B the deflection rating, 0 if B is 0, truncated after 100 times. Equals the engine's `100 - round(A/(A+0.12B)*150 - 50)`. | 0x2b94f10 (0.95 at 0x2b94f32, 0.12 at 0x2b94f5b, 1.5 at 0x2b94f6f); callers 0x2757130, 0x2757370 |
| Deflect: always, rolls | `always_deflect` returns 100; `total_extra_deflect_rolls` n gives 1-(1-p)^(n+1) (n>0) or p^(|n|+1) (n<0) | 0x2757370 |
| Deflect cap 95 | found: 0.95 | 0x2b94f32 |
| Armour display | the sheet estimate rounds half away from zero; the physical reduction uses the reference physical damage stat | 0x2758640 |
| Monster AttackSpeed unit | not client-side. No code reads a monster attack speed column (loader columns are positional, no names in the binary). | |
| MonsterResistances tier columns | not client-side. The resistance display (weak and strong icons, `UpdateResistanceData`) takes values from the server data; the constants near its icon code are layout sizes (50, 40, -20). | |
| Withered hit values | not client-side. The only Withered code reads skill duration and chance stats (0x27b3040, 0x27ec660); magnitude and stacks come from the data. | |
| Per-variety monster Power | not client-side. No derived stat or constant for monster Power; the table in `KeywordPopups.Power` is the source. | |
| Engulf trigger rate | not client-side. Only `cannot_be_engulfed_in_darkness` and `consume_engulfed_in_darkness_on_hit` are registered (flags); the rate is in the skill stat set. | |
| Skill-to-minion variety link | not client-side. Data link (skill and monster tables), no code path found. | |
| Item-granted skill level | not client-side. Searched the stats registered for granting skills by item; none compute a level. | |

For every target both sides were searched: the data dump (`client_dump.py search` over `index.sqlite`: tables, text files, stat
descriptions; e.g. `MonsterVarieties.AttackSpeed` is a plain i32 column, 1500 most common, with no unit text; `MonsterResistances` has
24 rows of unnamed tier columns; Withered and Engulf hits are skill texts and stat sets) and the executable (by stat index, by string
and by constant). "Not client-side" means no computation was found in either. It does not prove the server holds none; it means the client does not.

Difference left as is: the sheet's deflect estimate truncates (`cvttss2si`) where the engine rounds, and the sheet's armour
estimate rounds half away from zero. The engine rounds both. A change would be a new opt-in version; the sheet value is only an
estimate (`chance_to_deflect_%_estimate`), so the engine keeps its checked rounding. No value changed, so no pinned digest moved.

## Wired

`catalog.engine_constants` now reads `ARMOUR_RATIO` (10), `RESIST_FLOOR` (-200), `DEFLECT_RATING_SCALE` (0.12),
`DEFLECT_ACCURACY_SCALE` (150 = 100 * 1.5), `DEFLECT_ACCURACY_OFFSET` (50 = 150 - 100) and `DEFLECT_CHANCE_CAP` (95) from
`catalog.client_executable`. Old and new values are equal. `MAX_RESIST_CAP` stays from the client text and a test checks it equals the
code's 90. `BLOCK_CHANCE_CAP` stays declared. Tests: `tests/unit/test_client_executable.py`.
