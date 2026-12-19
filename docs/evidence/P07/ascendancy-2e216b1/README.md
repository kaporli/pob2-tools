# PoB 0.26.0 ascendancy evidence (2e216b1)

PoB 0.26.0, commit `2e216b11fc941eb494bbd5ac59c4d72723766a0d`, tree 1_0, headless through the pob2-mcp engine class.
PoB is a test oracle here (`scripts/pob_oracle.py`, `scripts/check_client_stats.py`); nothing shipped is derived from it. Spec: `docs/specs/ascendancy.md`.

| File | Made by | Content |
|---|---|---|
| `pob_lines.json`, `pob_flags.json` | `dump_pob_lines.py <PoB checkout> <this dir>` | PoB's mods per sd line of every tree node; the ModFlag and KeywordFlag bits. Records the PoB commit. |
| `pob_asc.json` | `run_asc.py <PoB checkout> <this dir>` | 26 ascendancies (level 90, class selected, ascendancy selected, every node allocated): per node whether PoB includes it and the mods it applies; one scenario with the wrong ascendancy selected. |
| `scenarios_asc_in.json`, `pob_asc_def.json` | `run_asc.py` | The same 26 scenarios for `check_defences.py`: class, level, nodes PoB includes, no items; PoB's output for the field set of `../defence-2e216b1/runner_def.lua` that `defences()` returns (Life, Mana, EnergyShield, Spirit, Armour, Evasion, Str, Dex, Int, resistances with OverCap and Total). |

Not in this directory: the client passives excerpt `passives.json` (`--excerpt`), as for `../pob-scenarios-2e216b1`, the client stat snapshot `client_stats.json` (`python -m pob2opt.catalog.client_stats --install $game --tools $tools --out client_stats.json`) and the client constants snapshot `constants.json` (`python -m pob2opt.catalog.client_constants --install $game --tools $tools --out constants.json`, hash `6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b`). Since #259 the passive rows are the client lexicon's, so every offline command needs `--client-stats`; `check_defences.py` offline also needs the constants snapshot (#263).

Checks:

    python scripts/check_client_stats.py --excerpt passives.json --client-stats client_stats.json --pob-lines <this dir>/pob_lines.json
    python scripts/check_passives.py --excerpt passives.json --pob-lines <this dir>/pob_lines.json --pob-asc <this dir>/pob_asc.json --client-stats client_stats.json --allow-uncompared
    python scripts/check_defences.py --passives-excerpt passives.json --client-stats client_stats.json --constants-snapshot constants.json --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --class-stats ../defence-2e216b1/class_stats.json --pob-defences <this dir>/pob_asc_def.json --scenarios <this dir>/scenarios_asc_in.json --allow "asc Acolyte of Chayula,asc Gemling Legionnaire,asc Infernalist,asc Invoker,asc Oracle,asc Smith of Kitava,asc Titan,asc Witchhunter"

Defence result (class rows are the excerpt stand-ins; records digest of the run without `--allow` `5a8fc389daf7d5ed731c0d657e97c49e265d029bb57139ad6a2a52e77a8dfee4`): 18 of 26 equal PoB exactly, 8 differ and are named in `--allow`
(each prints its applied, ignored and refused sources):

| Ascendancy | Why `defences()` differs from PoB |
|---|---|
| Titan | `Life MORE 15` (node 12000) is refused as "not summed". |
| Oracle | `Life MORE -15` and `Mana MORE -15` (node 30904) are refused as "not summed". |
| Witchhunter | `ArmourAndEvasion MORE -50` (node 38601) is refused as "not summed". |
| Invoker | `Evasion MORE -25` (node 65173) not summed; per-stat Spirit rows are conditional. |
| Gemling Legionnaire | `Str, Dex, Int MORE -20` (node 58591) not summed; other attribute rows are INC. |
| Acolyte of Chayula | `ChaosResist MORE 100` carries a Multiplier tag, so it is conditional. |
| Infernalist | Life-scaled Mana, Energy Shield and Spirit rows are PerStat tags, so conditional. |
| Smith of Kitava | Item-condition, multiplier and fire resistance conversion rows are conditional or unmodeled. |

Every difference is a row the engine reports in `ignored` or `refused`; none is a wrong value on an applied row.
