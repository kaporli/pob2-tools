# Mapping-first optimizer milestone

These are proposed issue bodies and amendments for the existing [delivery index](https://github.com/kaporli/pob2-tools/issues/23). Preserve D07 as a reproducible Flicker benchmark. Use D08 model-based evidence throughout. No gameplay session, recording, game automation or owner-supplied measurements are required. The new objective needs its own identifier and result schema. Do not mix historical scores with new ones.

## M1. Build a repeatable, client-sourced patch snapshot

Extend [#133](https://github.com/kaporli/pob2-tools/issues/133) and [#117](https://github.com/kaporli/pob2-tools/issues/117). Start independently of search. Local inputs stay outside Git. The Steam bundle index was found on the development machine. Presence of an index does not establish that the installed patch matches the benchmark.

**Tasks**

1. Accept an explicit install root or discover the Steam library. Record manifest build ID, content hashes, extraction tool revision and schema revision. Distinguish Steam build ID from game patch. Never launch or modify the game.
2. Extract a narrow slice of passive stats and graph references, gem requirements and levels, and item stats. Identify which connectors, descriptive fields and special rules require other sources. Keep raw row identifiers and units through normalization. Compare against the pinned PoB export before extending coverage.
3. Generate an offline patch diff. Classify value, identity, link and unsupported schema changes separately. Invalidate affected catalog, simulation and search caches.

**Acceptance**

- Repeated extraction of unchanged inputs yields the same normalized content hash. A copied fixture with a changed value invalidates the dependent score. A missing table reports its name and affected fields.
- Trace an ordinary Decay passive, a named notable, Herald level scaling and an item modifier to their respective sources. Identify any fields unavailable from the client. Never silently substitute a PoB field under a client provenance label.
- Provide a single local command to refresh a snapshot and a separate offline command to verify it. CI uses small distributable fixtures. The public repo contains no game binaries, extracted bulk assets or personal paths.

## M2. Discover shared passive paths and enabling gear

Split out of [#85](https://github.com/kaporli/pob2-tools/issues/85) and [#86](https://github.com/kaporli/pob2-tools/issues/86). Start now with existing graph exports. The new client importer must implement the same catalog interface.

**Tasks**

1. Implement connected allocation generation, branching refunds, multiple paths, shared travel, intermediary stops and independent attribute choices. Keep a canonical node set and path explanation. Feed items, links and rotations to the same legality and scoring interface.
2. Enumerate small cases exactly. Run the scalable search both seeded and from class start. Preserve exploration of combinations with weak first steps. A failed repair budget means unresolved, never proven impossible.
3. Compare predicted gains after complete reassignment. Record item costs, required stat gains, failed alternatives and the lowest-cost verified completion for each bounded case.

**Acceptance**

- Compare exact output to an independent brute-force implementation on lines, diamonds, cycles, two shared branches and disconnected graphs. Equality covers every legal allocation and the full nondominated set. Different allocation orders yield one candidate.
- On the frozen Dawn topology, discover Lingering Horror and Necrolyte via graph traversal. Verify eight points each, four shared and twelve combined. Include stopping before Necrolyte. Verify 38-point alternatives pay for every new point through legal refunds. Names and IDs may appear in tests only.
- Demonstrate a candidate requiring two simultaneous substitutions that loses under either single substitution. Test zero-cost inventory, mutually exclusive slots and a physical listing that cannot be purchased twice. Missing requirements stay open until alternatives are exhausted or the search limit is recorded.
- Report distinct topology counts, full builds, attempted repairs, rejections by reason, elapsed time and known exact-search gaps separately. Candidate evaluation count alone cannot pass.

## M3. Resolve damage ownership and uncertain event order offline

Extend [#80](https://github.com/kaporli/pob2-tools/issues/80), [#132](https://github.com/kaporli/pob2-tools/issues/132) and [#135](https://github.com/kaporli/pob2-tools/issues/135). Use the bounded investigation approach in [#134](https://github.com/kaporli/pob2-tools/issues/134) for a separate Decay question. Preserve the existing Stonefist scope.

**Tasks**

1. Trace attack contact, application, manual consumption, lethal hits, Herald explosions, transfer, secondary deaths and expiry. Record source, target, time and amount before and after each transition. Distinguish skill text, extracted constants, client implementation, PoB interpretation and modeling assumptions.
2. Inspect tables and readable sources first. Where justified, investigate whether offline client code contains the actual resolution logic. Tooltip formatting and display callbacks do not establish server order. Record unresolved alternatives if the client cannot settle them.
3. Run each plausible order on identical scenarios and retain score intervals, rank reversals and traces. Keep uncertain results separate from supported recommendations under D08.

**Acceptance**

- Fixtures cover one target, a survivor inside transfer range, a survivor outside it, simultaneous lethal hits, a manual pop before death and no eligible recipient. No negative stacks, duplicate consumption or unbounded death cascades.
- A synthetic lethal event with 100 Decay and one eligible survivor distinguishes 20 transferred before full consumption from zero after it. Neither fixture proves the game implements that order. A no-kill comparison receives zero spread benefit.
- A test with a winner reversal produces a conditional report. A stable winner across modeled alternatives carries the assumptions. Missing critical rules remain visible. Offline verification works without game access.

## M4. Measure continuous clearing and traversal

Expand [#81](https://github.com/kaporli/pob2-tools/issues/81) and [#82](https://github.com/kaporli/pob2-tools/issues/82). Build synthetic fixtures in parallel with M1 through M3.

**Tasks**

1. Freeze identical routes for every candidate with coordinates, walls, dense packs, dispersed enemies, stragglers, rare packs, empty travel and a final boss. Version health, resistances, incoming threats, downtime and completion rules. Separate a cold start from a prepared boss scenario.
2. Carry cooldowns, charges, flask contents, resources, minions, remnants, timed buffs and debuffs between packs. Count every prebuff, manual action, movement lock, swap and refill. No free reset or off-clock preparation. Use a single equipment configuration, including only modeled legal weapon swaps.
3. Derive time to engage, time to kill the pack, cleanup time and time to the next engagement from the event timeline. Overlapping movement and damage advance the same clock. Evaluate movement speed, traversal skills, cooldown recovery and on-dodge triggers through their actual time savings. Gate unsupported interactions such as a particular trigger and movement combination individually.

**Acceptance**

- In a damage-free 100 metre unobstructed fixture, 5 m/s and 10 m/s finish in 20 and 10 seconds. An instant kill while moving incurs no duplicate travel time. A blocked dash cannot cross an impassable wall.
- In a ten-pack fixture, a buff with a long cooldown cannot be active at every pack. Repeated setup loses to a faster sustained clearer when the hand-calculated timeline predicts it. A fast runner that leaves required enemies alive fails completion.
- Check a charge-starved opener, a consumable exhausted mid-route, a cooldown that recovers during travel and an interrupted movement action. Test consecutive packs against a single concatenated trace.
- Report median and slow-tail completion times across fixed seeds, time spent moving, setup actions, resource stalls, unfinished packs, deaths and boss time. Label synthetic outputs as predictions. Retain the worst trace for replay.

## M5. Return the frontier and explain the default pick

Expand [#83](https://github.com/kaporli/pob2-tools/issues/83), [#94](https://github.com/kaporli/pob2-tools/issues/94) and [#95](https://github.com/kaporli/pob2-tools/issues/95). Agree on the versioned scoring contract before optimizing against it.

**Proposed policy**

Filter for legality, budget, completion and explicit survival requirements. Keep the nondominated candidates across map time, boss time, risk, setup burden and spend. Display movement time separately and count it once in the map clock. Show the fastest mapper, boss specialist, balanced mapper and cheapest competitive build when distinct. Default to the fastest reliable mapper within an explicit configurable boss-performance tolerance. Until that tolerance is selected, expose the frontier and label any suggested compromise with its exact rule. Keep the specialist views available.

**Acceptance**

- A dominated candidate disappears. The faster mapper with slightly weaker boss performance remains visible. Changing tolerance changes the highlighted pick without changing the underlying frontier or rerunning the simulator. No arbitrary movement multiplier or unearned permanent buff.
- Report absolute and relative differences versus the starting character and nearest alternative. Include the mechanical explanation, weakest scenario, assumptions and a purchase and respec sequence. Reimport a finalist and reproduce its allocated tree, items, links, requirements and supported scores.
- On a Mac-accessible browser report, open each finalist, inspect the timeline and compare the same character across scenarios. Preserve a PoB export, with unsupported mechanics listed separately.

## M6. Run a blind end-to-end benchmark

Extend [#92](https://github.com/kaporli/pob2-tools/issues/92). Freeze inputs before tuning. Keep separate cases for the original level 31 character and the later Dawn inventory. Use Flicker as a second skill family.

**Acceptance**

- Supply the character, required skill, patch, quest state, owned items, budget, fixed market snapshot and scenario suite. No suggested routes, named target items, hand-selected support panels or winning rotations reach the generator. Regression expectations live outside search inputs.
- Log discovery and disposition of the known relevant clusters, chest alternatives, conditional buffs and repair opportunities. Require evidence for rejecting them, not that yesterday's winner always wins.
- Compare against imported, greedy and hand-built baselines using the same evaluator. Publish search seeds, equal wall-time budgets, exact-case comparisons, coverage exclusions, ranking sensitivity and repeatability. Distinguish a validated optimum in a bounded space from a best observed full-scale candidate.
- Re-run through the same interfaces for Flicker. Defer ML until stable labels and holdout comparisons exist.
