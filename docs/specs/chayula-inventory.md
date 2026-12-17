# Offline inventory for #153

No approved real listing snapshot was available in the local project or
private audit store on 2026-12-17. No live queries were made. **Priced B is
blocked.** The private #147 input has separate ownership observations.
It does not establish a priced marketplace or verified transcription.

Use the [snapshot example](../../benchmarks/chayula/inputs/regression/inventory.json)
for chayula.inventory/1. This SYN-153 diagnostic has a synthetic date of
2026-12-01T12:00:00Z and Git blob content SHA256
d09d4b7801c0009216d725523aecf660496b81bfc196245fe08b4f3e446e0a96
with LF endings. The loader hashes actual bytes including line endings.

1. Select an approved private export, with a timezone, league, source label
   and complete price and roll information. Use exact decimal strings.
   A listing ID identifies one physical offer. Quantity denotes its stock.
   A price is per unit in the stated currency. Level is the required
   character level, capped at 31 by default. Supply an explicit empty mods
   list for upgrades without rolls. Do not copy examples into owned records.
2. Transcribe the signed #147 equipment and case options. Use the signoff
   keys as physical IDs and corresponding original digests as source_sha256.
   Review the transcription, availability, timestamp and scope before
   adding the exact capture digest to the external approved_hashes set.
   An embedded approval flag is insufficient. Real data stays local.
3. Call load_snapshot with the bytes and approved hashes, then build_inventory
   with the selected league, declared slots, budget and ownership tuple
   (manifest, signoff, protocol, case). Inspect counts in STAGES order and
   all omissions before scoring. A slot cap samples non-enablers by base in
   rounds, retaining owned entries and rare and unique enablers.
4. For #154 use only entries with their exact identity, requirements and
   available quantity. Call settle on the whole selection and check both
   ledger.ok and the independent run gate. Do not infer price conversions,
   complete gear legality or gem stock from a balanced ledger.

Run python -m pytest tests/unit/test_chayula_inventory.py -q with
pob2-optimizer on PYTHONPATH. All 182 synthetic tests passed. SYN-153
spent exactly 5 ex (4 + 0.75 + 0.25), leaving zero budget and stock.
Zero-budget, above-cap, ambiguous, wrong-league, duplicate and two distinct
identical items matched their expected outcomes. High requirements survived.
Independent seeded filter and exhaustive ledger tests agreed.
