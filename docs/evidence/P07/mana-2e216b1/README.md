# Mana pool, Mind Over Matter and mana sustain (#280): evidence

> Digest note (#292): the damage snapshot hash is now `890901cb...` (was `6a14155b...`; the support catalog is v3, read from the client stat text). The commands below use it; the results are unchanged (the rule label of scored builds reads typed-hit/8 where it read typed-hit/6). See `docs/evidence/P07/supports-client-434e656/README.md`.

Steam build 27491293, PoB 0.26.0 at 2e216b1 as the oracle (dev only, never read by the engine). Specs: `docs/specs/keystones.md` (Mind Over Matter), `docs/specs/client-score.md`
(the `mana` option), `docs/specs/client-constants.md` (regeneration rate). Code: `pob2opt/combat/mana_model.py`, `combat/incoming.py` (`Defences.mana`, `mana_share`),
`catalog/keystones.py`, `catalog/client_constants.py`, `evaluation/client_score.py`. Commands run from the repository root:

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'
$tools = "$env:LOCALAPPDATA\pob2-chayula-audit\client-v1"
$E = 'docs/evidence/P07'; $D = "$E/mana-2e216b1"
```

`$H` and `$K` are the hash lines of `docs/evidence/P07/keystones-2e216b1/README.md`. No snapshot hash changes: the constants snapshot already holds the whole `Character.ot` Stats block, so
reading `character_inherent_mana_regeneration_rate_per_minute_%` (240) needs no new capture, and the keystone rules are engine code, not part of `catalog.keystones/1`
(`7501e7ae...` unchanged).

| File | Content |
|---|---|
| `oracle.txt`, `oracle-rows.json` | PoB comparison, 84 variants |
| `pob_mana.json` | The variants and PoB's results (reduced to the compared outputs), so the comparison replays without PoB |

## PoB comparison

```powershell
python scripts/check_mana_pob.py --install $game --tools $tools $H $K `
  --set pob $E/pob-scenarios-2e216b1/pob_hits.json $E/defence-2e216b1/pob_def_raw.json `
  --set lexicon $E/lexicon-2e216b1/pob_lex_hits.json $E/lexicon-2e216b1/pob_lex_def.json `
  --inputs pob $E/pob-scenarios-2e216b1/scenarios_in.json --inputs lexicon $E/lexicon-2e216b1/scenarios_lex_in.json `
  --pob-results $D/pob_mana.json --json $D/oracle-rows.json
```

Replays the saved PoB side: exit 0 and `{'ok': 84}`. To rerun PoB (pob2-mcp engine class, PoB 0.26.0 at 2e216b1; not the pob2 MCP server) replace the last two arguments by
`--pob-root <checkout> --save-pob $D/pob_mana.json`. `scripts/pob_keystone_runner.lua` runs the variants (its kept outputs gain `ManaRegenRecovery`, `ManaPerSecondCost`, `TotalNumberOfHits`).

10 scenarios (7 PoB hit scenarios, two of them with a body armour, `def_es_evasion_armour` with and without a body armour, `mixed_02`), each without keystones and with Mind Over Matter, Eldritch Battery,
both, Mind Over Matter with Chaos Inoculation, and with Blood Magic: 50 variants. Three scenarios (`mace_strike_phys_pct`, `fireball_fire_nodes`, `spark_lightning_nodes`) also run with passive nodes
that hold mana modifiers, alone and with Mind Over Matter: 1468 (+10% Mana Regeneration Rate), 16790 (+15% regeneration, 20% Mana Cost Efficiency), 3567 (10% reduced Mana Cost) and 14324 (+15% Mana Recovery Rate): 24 variants.
The engine side is `client_score` with `mana=True` and the keystones snapshot.

Compared: the hit fields and the defences of `check_keystones_pob.compare` (ManaCost aside), then ManaRegenRecovery (exact), ManaCost (whole Mana of one use after cost modifiers and Eldritch Battery, exact),
ManaPerSecondCost (within the speed rounding of the hit), TotalNumberOfHits and TotalEHP (relative 1e-9, PoB's default enemy hit).

Result: 84 ok, 0 mismatch. Effects against the baseline of `pob/fireball_fire_nodes`: Mind Over Matter ManaRegenRecovery 10.9 to 5.5, total hits 2.588 to 3.623, TotalEHP 502.1 to 702.8 (Mana 273, Life 683); with
Eldritch Battery ManaCost 10 to 20 and ManaPerSecondCost 8.33 to 16.67; node 1468 ManaRegenRecovery 12; node 16790 ManaRegenRecovery 12.6 and ManaCost 8; node 3567 Mana 294, ManaCost 11; node 14324 ManaRegenRecovery 12.6.

Exceptions, kept in the script with their cause:
* `lexicon/def_es_evasion_armour` and its `+body` copy: no survival field is compared. The scenario's node 65173 grants `evasion_rating_also_reduces_physical_damage`, which the engine refuses; its keystone-free
  survival differs from PoB's (TotalEHP 647.8 against 654.8). The cause is inferred from the stat, not isolated by a PoB run without the node. Pools, regeneration and cost are compared.
* With Chaos Inoculation TotalEHP is not compared: PoB still counts the immune chaos damage in its damage sum, the engine removes it. The hit counts agree.
* Blood Magic: the cost is paid in Life in PoB, so ManaCost and ManaPerSecondCost are not compared (as in the keystone oracle).
* Passive nodes holding attack mana costs (2069, 45875) are not in PoB's tree here, so the `attack_mana_cost_+%` row has a unit test and no oracle row.

Not covered by the oracle (no scenario holds the stat): mana leech and on-hit gains (`combat.mana_model.LEECH`, `GAIN`), flat "Regenerate N Mana per second" rows, conditional regeneration rows, skills with a cooldown
(PoB reads its Speed, the engine's rate is cooldown-bound).

## Unchanged checks

The keystone oracle replays as before: `check_keystones_pob.py` with `--pob-results $D/../keystones-2e216b1/pob_keystones.json`: `{'ok': 193}`. Its output equals `keystones-2e216b1/oracle.txt` (Mind Over Matter acts only with the `mana` option, so `lexicon/mixed_11/baseline` keeps coverage 0.333). The catalog audit (`check_keystones.py`) gives 6 modeled, 4 partial, 28 refused on the tree, snapshot hash unchanged.
The pinned audits of `keystones-2e216b1/audit-commands.txt` (typed4, typed5, typed6, defences-48, defences-39, defences-lexicon, conditions, parity) are rerun with the same commands and their outputs equal the saved `audit-*.txt`
(see the pull request for the results).
