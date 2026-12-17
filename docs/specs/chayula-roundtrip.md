# Pinned PoB round trip (#166)

Base 90741a8. [Predeclared tolerance](https://github.com/kaporli/pob2-tools/issues/166#issuecomment-7807715202) is zero for semantic fields and discrete outcomes. XML element ordering that carries no identity is immaterial. Gem and support order remains significant.

## Reproduction

Set PYTHONPATH to pob2-optimizer and pob2-mcp. Set POB2_ROOT to a clean checkout of the repository submodule commit ce566eac45ea8a86477f513c7ee65a1ebe60014e with its Windows runtime.

~~~powershell
python -m pytest -q tests/unit/test_chayula_roundtrip.py
python -m pytest -q tests/engine/test_chayula_native.py
foreach ($file in Get-ChildItem tests/engine/test_*.py) {
    python -m pytest -q -m engine $file.FullName
    if ($LASTEXITCODE) { throw $file.Name }
}
~~~

The monolithic native suite exited 87 at the existing 3072 MiB guard. With unchanged limits, 18 existing modules passed separately (184 tests, zero skips). The new native test passed separately. Offline CI deliberately omits the native runtime.

## Evidence and scope

The real pinned worker loaded a synthetic quarterstaff, two selected nodes and generated skill groups. Two isolated interpreters read the original and export. The first comparison detected lost automatic leveling. Preserving characterLevelAutoMode removed the only observed difference. The fixture checks static transport on the pin. It has no measured combat result.

In the richer synthetic codec fixture the input is supported_build with explicit support level 2 and quality 0. Unordered nodes round-trip. Mutating a node, attribute override, support identity or level, or weapon set raises a semantic diff. Independent simulated engine responses test loss of grants, reservations and effective levels. Unknown legality blocks delivery. Tests for the positive legality path stub the verdict and cannot establish actual character legality.

The first class-start p0 branch in joint.json replays 18 development outcomes from policy a4bfee2687ab07a53011a5203d198780530b5198193820b6aafeec199a9227f3. Sidecar digest 223790f81ad481e6e89ffcb6d038d474c0bc49f8a389e59e5baa549e452bd77a. A one-ms change fails. The caller must supply the candidate projection and matching catalog and profile. bind records the canonical identity with the supplied model. finalist requires a verified matching patch, a clean pinned engine, canonical item and build equality, successful independent legality validation and exact replay.

## Redacted live gate

No matching live patch attestation, approved inventory, priced case or supported finalist exists in #147, #149 and #153. No player save or private build was exported. Do not substitute the experimental runtime or use synthetic success to close the live audit. #167 and #168 must keep field-level planner verification and real finalist replay open.
