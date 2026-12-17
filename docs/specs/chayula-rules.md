# Decay evidence boundary for #155

[Steam 27404403 audit](../../benchmarks/chayula/rules/steam-27404403.json)
records ten unknown rules. The patch key identifies this unresolved build.
No rule is supported. Keep #156 and #157 diagnostic and propagate both
orders to #159–#163 when they affect the result.

## Evidence checked

I reproduced all 14 pointers against the #149 normalized client tables
and the exact experimental PoB checkout. For each client reference verify
content_hash(client["tables"]) against revision and follow locator as a JSON
pointer. For readable sources use git show with revision and path, then read
the numbered line. Descriptive PoB skill data carries no execution authority.

* The client table for passive 14799 describes a transfer of 20 percent to
  another target. The duration modifier on 56063 does not identify a Decay
  lifetime. Passive 2226 modifies infliction and carries survival costs.
* PoB skill data describes non-Herald attack hits, attack kills and a
  separate trigger on living targets. The explosion stat set has a damage
  coefficient and an exclusion on inflicting Decay. The records do not
  resolve actual hit filters, death callback timing or chaining order.
* No observed execution trace established event order or recipient choice.
  The #149 rules family is empty. The Flicker ledger in combat/resolutions.py
  supplies no Chayula execution evidence. No server behavior inferred.

## Contract and reproduction

Call Register.load on a JSON document. Every entry requires units and
affected outcomes. For unknown entries keep descriptive source pointers,
named gaps, assumptions and unresolved orders separate. A supported rule
requires a verified patch, consistent observations, a reviewed execution/
artifact pointer and no assumptions. The parser validates structure and
agreement. The custodian must verify the referenced artifact and patch
before admission. require raises UnsupportedRule for gaps.

Run python -m pytest tests/unit/test_chayula_rules.py -q with pob2-optimizer
on PYTHONPATH. All 53 checks passed. SYN-1 accepts a consistent synthetic
execution reference and rejects mismatched patches, missing observations,
conflicts, client-only claims and ambiguous orders. SYN-ORDER assumes full
consumption, 100 stored units, a transfer fraction of 1/5 and one preselected
eligible survivor. consumption_alternatives returned exactly 20 units when
transfer reads first and 0 after consumption. Source store ended at 0 in
both runs. No recipient receives nothing. More than one possible recipient
requires a separate selection policy. Neither order is a supported default.
