# PoB 0.26.0 ascendancy evidence (2e216b1)

PoB 0.26.0, commit `2e216b11fc941eb494bbd5ac59c4d72723766a0d`, tree 1_0, headless through the pob2-mcp engine class.
PoB is a test oracle here (`scripts/pob_oracle.py`, `scripts/check_client_stats.py`); nothing shipped is derived from it. Spec: `docs/specs/ascendancy.md`.

| File | Made by | Content |
|---|---|---|
| `pob_lines.json`, `pob_flags.json` | `dump_pob_lines.py <PoB checkout> docs/evidence/P07/ascendancy-2e216b1` | PoB's mods per sd line of every tree node; the ModFlag and KeywordFlag bits. Records the PoB commit. |
| `pob_asc.json` | `run_asc.py <PoB checkout> docs/evidence/P07/ascendancy-2e216b1` | 26 ascendancies (level 90, class selected, ascendancy selected, every node allocated): per node whether PoB includes it and the mods it applies; one scenario with the wrong ascendancy selected. |
| `scenarios_asc_in.json`, `pob_asc_def.json` | `run_asc.py` | The same 26 scenarios for `check_defences.py`: class, level, nodes PoB includes, no items; PoB's output for the field set of `docs/evidence/P07/defence-2e216b1/runner_def.lua` that `defences()` returns (Life, Mana, EnergyShield, Spirit, Armour, Evasion, Str, Dex, Int, resistances with OverCap and Total). |

Not in this directory: the client passives excerpt `passives.json` (`--excerpt`), as for `../pob-scenarios-2e216b1`, the client stat snapshot `client_stats.json` (`python -m pob2opt.catalog.client_stats --install $game --tools $tools --out client_stats.json`) and the client constants snapshot `constants.json` (`python -m pob2opt.catalog.client_constants --install $game --tools $tools --out constants.json`, hash `6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b`). Since #259 the passive rows are the client lexicon's, so every offline command needs `--client-stats`; `check_defences.py` offline also needs the constants snapshot (#263).

Checks:

    python scripts/check_client_stats.py --excerpt passives.json --client-stats client_stats.json --pob-lines docs/evidence/P07/ascendancy-2e216b1/pob_lines.json
    python scripts/check_passives.py --excerpt passives.json --pob-lines docs/evidence/P07/ascendancy-2e216b1/pob_lines.json --pob-asc docs/evidence/P07/ascendancy-2e216b1/pob_asc.json --client-stats client_stats.json --allow-uncompared
    python scripts/check_defences.py --passives-excerpt passives.json --client-stats client_stats.json --constants-snapshot constants.json --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --class-stats docs/evidence/P07/defence-2e216b1/class_stats.json --pob-defences docs/evidence/P07/ascendancy-2e216b1/pob_asc_def.json --scenarios docs/evidence/P07/ascendancy-2e216b1/scenarios_asc_in.json --allow "asc Acolyte of Chayula,asc Gemling Legionnaire,asc Infernalist,asc Smith of Kitava"

Defence result (class rows are the excerpt stand-ins; records digest of the run without `--allow` `3d4ec5fa2efd5365744e577175b83c8e8d31ddba82582144148d5ef857a06f66`): 22 of 26 equal PoB exactly, 4 differ and are named in `--allow`
(each prints its applied, ignored and refused sources):

| Ascendancy | Why `defences()` differs from PoB |
|---|---|
| Gemling Legionnaire | Attributes match PoB (nodes 1442, 36822 `all_attributes_+%` INC 3 and 58591 `gemling_all_attributes_+%_final` MORE -20 are named Str, Dex and Int rows). Life, Mana and Evasion still differ: `gemling_double_basic_attribute_bonuses` (node 58591) is a FLAG with no consumer, so the doubled attribute bonuses are not applied. |
| Acolyte of Chayula | `ChaosResist MORE 100` carries a Multiplier tag, so it is conditional. |
| Infernalist | Life-scaled Mana, Energy Shield and Spirit rows are PerStat tags, so conditional. |
| Smith of Kitava | Item-condition, multiplier and fire resistance conversion rows are conditional or unmodeled. |

MORE rows of Life, Mana, Spirit, Energy Shield, Armour, Evasion, ArmourAndEvasion and the attributes are summed (Titan, Oracle, Witchhunter and Invoker now equal PoB). Every remaining difference is a row the engine reports in `ignored` or `refused`; none is a wrong value on an applied row.

Expected output of the commands above, run from the repository root after creating the three inputs (`passives.json` from the client excerpt, `client_stats.json` and `constants.json` with `--out`): `check_client_stats` tree 2522 stats (named 816), PoB oracle 318 agree, 181 disagree (classified); `check_passives` records `90e02549fbfda743f817b547dfb2e00bb97d39cbc941c2018bbb87a72109850d`; `check_defences` with the allow list 22 ok, 4 allowed, records `e705f1ce6b2530bd64d56e959489caa0551a65f9b37fb04ba0a28e1f3cb18124`.
