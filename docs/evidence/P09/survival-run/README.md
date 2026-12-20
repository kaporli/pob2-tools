# Survival gate oracle (#82)

Saved PoB 0.26.0 (2e216b1) defence rows as inputs and PoB values for `combat/survival_run.py`: one enemy hit repeating once a second, no recovery.
PoB is the test oracle only. `oracle.json` holds, per row, the build pools, the hit, PoB `NumberOfMitigatedDamagingHits` and `TotalNumberOfHits`,
and the hit count the timeline needed to kill the build. Replay without PoB: `tests/unit/test_survival_run.py::test_pob_hits_to_die_replay`.

Regenerate (repo root; `$game` and `$tools` as in the specs; the PoB checkout at 2e216b1 is only read for its monster tables):

    PYTHONPATH="pob2-optimizer;scripts" python scripts/check_survival_run.py --raw docs/evidence/P07/defence-2e216b1/pob_def_raw.json --custom docs/evidence/P07/defence-2e216b1/pob_def_custom.json --pob-src <PoB checkout>/src --install $game --tools $tools --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --out docs/evidence/P09/survival-run/oracle.json

Rows needing more than 19998 hits (cap 20000) or infinite are skipped and counted in `skipped_rows` of `oracle.json`: 0 here.

Expected: `rows 63, exact-compared 61, batched by PoB (not compared) 2`, TotalNumberOfHits compared on 48 rows with no evade chance, no MISMATCH.
Two rows (`es_2k_life_1k_None` 165.90, `hybrid_None` 161.65 PoB hits) are above PoB's 50-iteration limit, where PoB batches 8 hits at a time; the timeline steps every hit and
gives 170 and 171. They are printed as INFO and are not failures.

Acceptance line "a build dying before completion fails" (#82): `test_dies_before_completion_fails` in `tests/unit/test_survival_run.py`.
