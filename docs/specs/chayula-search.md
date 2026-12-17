# Bounded offline search (#163)

Base 23ec4bc. Set PYTHONPATH to pob2-optimizer from the repository root. Choose a new output file.

~~~powershell
python -m pob2opt.chayula.search benchmarks/chayula/joint.json archive.json --budget 32 --seed 19
python -m pytest -q tests/unit/test_chayula_search.py tests/unit/test_chayula_search_oracle.py
~~~

## Evidence

The domain, rules and public development scenario context hashes to b3449e64867e9b05c5c97766346b7171629687a629543fcd9eecd2fb0c36acbe.
The archive SHA256 was 4bbb898042c2b8c87d867ccd50d4279a8f075fcec931b07c792c0ef010f67757 on Python 3.10 and 3.12. Cache disabled, cold and warm produced identical bytes. Throughput on 3.12 measured 8.80 expansions/s without cache. The warm run had 16 hits, zero physical timelines. Time and hits are reported separately from the deterministic payload.

Independent Cartesian enumeration predicted 16 feasible branches among 32. The archive contained exactly those identities and every compared metric matched under both orders. The oracle independently constructs each kit and computes medians, sharing encounter physics. Both trees and both link sets were reached, with 20 equip attempts (the repairs field) and 288 logical timelines. Two branches failed equip requirements and 14 failed final dexterity. Weaker individual steps enable the pair and unlock the more demanding link. Best observed stationary damage per second was 15000/7. Fastest route medians were 72 and 73.5 seconds by order. No supported picks.

## Contract and limitations

Input describes an upstream finite repair domain, synthetic rolls, patch identity, kit, additive link effects, policy choices, optional imported identity and anchor item IDs. Choose only prevalidated trees, link sets and mapped synthetic effects. Class start uses the first tree. No reading validation layouts, winner panels or user data. Search interleaves seeds, joint repairs and a seeded permutation of full assignments. A branch counts once including rejection. Every gear set is verified independently of price ranking. The inner attempt limit defaults to 500. Unfinished branches or search produce budget status. Only a fully explored empty legal set produces infeasible.

Canonical branch IDs are scoped to this domain. Cache keys include patch, base, stock, cap, selected tree, items, links and weapon set, scenario, rules, orders and projected policy. Changes to seed scheduling or unused tree rolls preserve unaffected entries. Cache and locks are caller-owned in-memory mappings. Use search with locks={} and retain that mapping to replay a selected Locked value through replay with the custodian bundle. This separate entry point accepts no generator or tuning arguments. Never pass private validation inputs to search. The archive records scores, identities, equip steps, rejection reasons and running diagnostic extremes. No claim beyond supplied dimensions. #164 should measure misses independently. #166 must still verify legality at the engine boundary.
