# CH-01 offline input manifest v1

[inputs.py](../../pob2-optimizer/pob2opt/chayula/inputs.py) builds the input
manifest for [#147](chayula-protocol.md) from a PoB XML export and a facts file.
Fixtures live in [benchmarks/chayula/inputs](../../benchmarks/chayula/inputs).
Run `python -m pytest tests/unit/test_chayula_inputs.py -q` from the repository
root. No PoB, network or private file is needed.

## Cases

* **A**: the saved level 31 Monk, 38 regular passives, zero trade spend.
* **B**: A plus the owned Enfolding Dawn (100 Spirit, cost 0, quantity 1,
  optional) and a cap of 5 Exalted Orbs.

Cases, caps, level, regular passive count and owned options are checked against
[protocol.json](../../benchmarks/chayula/protocol.json). The owned option is
stored under `cases`, never inside `save`. Owned currency
is a separate fact (`save.currency`).

## Files

| File | Role |
|---|---|
| `twin.xml`, `twin-facts.json` | Synthetic CI twin. Opaque node IDs, invented rolls. |
| `signoff.json` | Approved hashes: manifest, item rolls, generator input per case, patch. |
| `twin.redacted.json` | Redacted twin manifest (counts, hashes, unknowns). |
| `regression/dawn-topology.json` | Dawn Spirit and attribute numbers. Regression only. |
| `regression/manual-challengers.json` | Manual challengers. Evaluation only. |

`regression/` is read by tests alone. No function that builds or serializes
generator input accepts a path into it.

## Manifest

`chayula.inputs/1` holds `protocol` (ID and hash), `patch`, `source` (XML
SHA-256), `save`, `prices` and `cases`. `save` holds class, ascendancy, level,
tree version, attributes, regular passive count, sorted allocations, ascendancy
allocations, passive sockets, items (slot and text lines), ordered gem links,
quests, gem stock, currency and refund state. Allocations are unordered.
Gem order is kept.

Supply separate evidence for quest rewards, gem stock, currency, refunds, the patch, the
ascendancy node split or owned options. They come from `chayula.facts/1`. The facts decoder checks known keys and types. Only stage independently reviewed inputs for generation.

## Unknown facts

A missing fact is null and named by path, for example `save.gem_stock.War Banner`
or `cases.B.options.0.lines`. `unresolved(manifest, case)` lists them.
`cost_of` returns 0 only for known stock, a listed price otherwise, or
`Unresolved(name)`. `quest_reward` returns the flag or `Unresolved(name)`.
Neither turns a null into zero, an item or currency. Affected claims are
inconclusive.

## Integrity

`verify(manifest, signoff, protocol)` raises `InputError` with a `code`:

| Code | Cause |
|---|---|
| `schema` | Wrong version, keys or facts. |
| `unsealed` | Signoff missing or incompatible. |
| `level` | Level differs from the protocol. |
| `patch` | Patch null or differs from the signed-off patch. |
| `protocol` | Protocol ID or hash, passive count, cap or owned options differ. |
| `item_hash` | A roll changed without its signed-off hash. |
| `approval` | The manifest hash differs from the approved hash. |
| `generation` | Generator input for a case differs from the approved bytes. |

`approve(manifest, hash)` requires an explicit 64 character hash equal to the
manifest hash. A missing or malformed value fails.

## Generator input

`generation(manifest, case)` returns canonical JSON bytes. It holds the save,
prices, cap, options, protocol, manifest hash and unresolved names. It holds no
expected winner, challenger, topology or historical panel. Bytes are stable
across rebuilds of the same input.

## Commands

```
python -m pob2opt.chayula.inputs seal                # write signoff.json and twin.redacted.json
python -m pob2opt.chayula.inputs verify              # check the twin against signoff.json
python -m pob2opt.chayula.inputs reproduce --xml <local.xml> [--facts <facts.json>] \
    --id <id> --out <dir outside the checkout> [--nonce <secret>] [--approve <manifest hash>]
```

`reproduce` writes `manifest.json` and `redacted.json`, then prints the manifest
hash and unresolved counts. With a matching `--approve` and valid case, level and patch fields it also writes
`generation_A.json` and `generation_B.json`. A wrong hash writes none. It refuses
an output directory inside the checkout. Never commit `manifest.json`.

`seal` records the current content as approved. Review its diff before commit.

## Regression guards

| Remove | Test that fails |
|---|---|
| Fact key allowlist | `test_expected_answers_cannot_enter_through_facts` |
| Item hash comparison | `test_roll_change_without_signed_off_hash_fails` |
| Manifest approval | `test_altered_content_fails_approval`, `test_approval_requires_exact_hash` |
| Level or patch check | `test_rejects_wrong_level`, `test_rejects_wrong_patch` |
| Null naming in `cost_of` | `test_unknown_stock_is_named_never_free` |
| Output path guard | `test_reproduce_refuses_output_inside_checkout` |

## Limits

* The twin is synthetic. It claims transport and integrity, not the real build.
* The regular passive count is declared. PoB XML has no tree data to derive it,
  so allocations and the declared count are not cross-checked.
* Attribute overrides and gem weapon-set flags are preserved. Weapon-set passive splits still need separate evidence.
* Private reimport confirmed deterministic projection. Patch, progression and acquisition evidence remain separate.
* This record does not populate the domain `RunManifest`. #163 binds the
  manifest hash and the market, rules, scenario and policy hashes to it.
* Facts keys are not policed for meaning. Containment of a real generator is #163.
* Private manifests stay outside Git. Only the synthetic twin is approved here.
