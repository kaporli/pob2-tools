# CH-03 offline client slice v1

The [reader](../../scripts/chayula_dat.mjs) opens local Steam bundles with
[pathofexile-dat](https://github.com/SnosMe/poe-dat-viewer) and a pinned
[DAT schema](https://github.com/poe-tool-dev/dat-schema).
[client.py](../../pob2-optimizer/pob2opt/chayula/client.py) reads the default
PSG v3 graph and queries the declared local PoB checkout through the existing
engine adapter. No client launch, modification, account or network is needed
for refresh or verify. The catalog observation schema permits gaps before
[CH-02](chayula-catalog.md) promotion.

## Reproduce

Use the Windows offline Python environment. In a separate tools directory
install the following pinned packages and place the approved schema in
`schema.json`. This setup step needs a package registry and the public
[schema release](https://github.com/poe-tool-dev/dat-schema/releases/download/latest/schema.min.json)
or matching cached copies. The release URL moves. Check SHA-256
`b7b9b258b4eab7631890c5d75814ca0b4b25aaea7470f6549ee0fbad80e0006c`
before use. Revisit column meanings before changing that pin.

```
npm install --ignore-scripts --save-exact node-win-x64@22.16.0 pathofexile-dat@16.1.1 ooz-wasm@2.0.0 pathofexile-dat-schema@8.0.0
```

From the repository root, set the four variables to absolute paths. Use a
fresh private output directory outside every checkout. Never stage its contents.

```powershell
$env:PYTHONPATH = "$PWD/pob2-optimizer;$PWD/pob2-mcp"
$paths = @('--install', $steamGameDirectory, '--tools', $toolsDirectory, '--pob', $pobCheckout, '--out', $privateOutput)
python -m pob2opt.chayula.client refresh @paths
python -m pob2opt.chayula.client verify @paths
python -m pytest tests/unit/test_chayula_client.py tests/unit/test_chayula_reconcile.py -q
```

Verify repeats both reads and checks all four artifacts byte for byte.
The private manifest records bundle, file, schema and extractor hashes,
tool versions, Steam build, PoB tree and commit. Two normalized snapshots
hold row locators. The field diff records both observations, units, gaps,
conflicts, proposed identity renames and quarantine reasons. An empty
family contributes one gap for each required field. The outer join
accounts for fields on either side. Agreement is not an independent
mechanics proof. A change to the extractor requires a fresh capture.

## Local evidence and limits

Steam build 27404403, PoB tree 1_0 at 3d6df1a6600976d50131baa5698e606f31e51db5.
One refresh and three independent verifies agreed. This experimental
runtime does not replace the project pin. Neither source attests a matching
game patch. Every row remains quarantined. No supported score follows.

| Family | Client rows | PoB rows | Equal fields | Conflicts | Gaps |
|---|---:|---:|---:|---:|---:|
| Passive nodes | 5613 | 5422 | 11076 | 501 | 5262 |
| Edges | 6608 | 5695 | 11390 | 0 | 1826 |
| Gem levels | 6189 | 16444 | 12247 | 0 | 40508 |
| Grants | 68 | 90 | 96 | 0 | 234 |
| Support restrictions | 785 | 696 | 2088 | 0 | 267 |
| Modifier ranges | 8238 | 8422 | 7926 | 0 | 19212 |
| Rules | 0 | 0 | 0 | 0 | 1 |

All 112634 comparison fields were accounted for, including explicit gaps.
The client digest is `0ff89f57ae19d1c6367ea0da5d46be78816ec7f8aa1dce5a9be6ff0fef86f5be`.
The PoB digest is `6d718716cb2e2afe3183612e908d22b3b2cd979c483ca32fb8c5af8925db755d`.
The diff digest is `101fd6a21225e62466794a002a8d524f61f5f9c16a7626452ef2aa6385e559f8`.

* Include the full default graph and support catalog for discovery. Compare
  undirected edges by sorted endpoints. Normalize five Lua aliases only
  where the PoB SkillType enum confirms numeric equivalence.
* Client gem levels use minimum and progression requirements through level
  31, carrying earlier requirements forward. PoB levels use its generated
  levelRequirement independently. Missing requirements retain candidates
  for diagnostics. Neither source proves stock, grants or equipability.
* Skill costs are native resource amounts. Non-unit divisors stay unresolved.
  Grant levels and ambiguous display-name resolutions stay missing. No
  server-side combat or order rule is inferred.
* Include generic, flask/charm and jewel modifiers through item level 31.
  These ranges are diagnostic, not observed rolls or a complete acquisition
  pool. The PoB reader exposes a broader modifier domain. Compare only
  explicitly recognized text templates in native units. Unknown lines,
  unmodeled effect translations and unmatched records remain gaps.
* The synthetic tests exercise a matched-source comparison and rejection
  paths. The live reader never assigns a patch based on version proximity.
  Any scoring consumer must use only the supported projection and still
  check mechanic coverage independently.

## Synthetic checks

Run the two test files above. All 43 cases passed locally.

| Fixture or test | Expected and observed |
|---|---|
| test_steam_identity | Wrong app, directory, update state and missing build rejected |
| test_pin_and_snapshot_guards | Wrong Node version, changed schema and changed build rejected |
| test_dirty_runtime_rejected_and_closed | No rows read and adapter closed |
| test_removed_edge_is_gap_on_both_fields | Two missing endpoint fields |
| test_changed_value_is_a_field_level_conflict_and_quarantined | Changed field excluded from support |
| test_renamed_identity_is_reported_not_merged | Identity suggestion only |
| test_reconcile_rejects_drift_introduced_after_snapshot | Invalid schema rejected |
