# D09. Mapping-first build discovery

**Product direction agreed 2026-12-16.** This decision records the owner's priorities for planning. It authorizes no change to a scoring formula, schema, existing validation gate or benchmark identity. Implementation is pending a scope discussion in the [project hub](https://github.com/kaporli/pob2-tools/issues/23).

## Decision

Keep a single repository and the current package boundaries. The product should generate complete playable builds given a skill or goal, patch, level, budget, inventory and preferences. Favor reliable map clearing with competitive boss performance. Preserve explicit specialist choices. A remotely connected player should be able to inspect results on a Mac through a browser without a local PoB installation.

[D07](D07-flicker-strike-objective.md) remains authoritative for the versioned sustained Flicker benchmark. Its single-target winner no longer defines the desired default for the wider product. [D08](D08-model-based-evidence.md) governs model-based acceptance. No owner gameplay experiments, clips or manual in-game validation are prerequisites.

## Consequences

- Measure continuous pack engagement, kill time, cleanup, travel, failure and setup overhead. Cooldowns, resources, buffs, movement commitments and minions carry across packs. A setup usable once per boss cannot receive permanent mapping credit. Model on-dodge triggers, traversal and cooldown interactions only when supported. Cast on Dodge, Divine Flight and Temporalis are motivating examples, not validated combinations.
- Show a nondominated set across clearing, bossing, survival, setup and cost. A dominated build has at least one strictly better alternative with no worse value in any compared dimension. Keep the highest-DPS result visible. Explain the cost of each compromise. Movement matters through actual elapsed time and should not receive duplicate credit.
- Own the canonical data, search, encounters, uncertainty and reports. Source versioned values from local game files when available, with provenance for PoB, curated rules and inferred behavior. Keep PoB for supported primitives, differential checks and import/export. Keep private data local. The [existing offline investigation](https://github.com/kaporli/pob2-tools/issues/134) illustrates the intended scope of REA. Client artifacts cannot establish inaccessible server-only behavior.
- Prioritize exact enumeration of bounded cases, independent comparisons and measured search quality. Machine learning can guide later exploration once labels are reliable. The product must work independently of training.
- Test the original level 31 character and an owned-Dawn alternative separately. Use the same interfaces for Flicker. No named winning passives, preselected rare listings or privileged rotations may leak into the blind generator. A specified skill must be legally available. A broad Eclipse objective can admit different skill engines.

## Questions for scope review

1. What boss-performance tolerance and survival floor, if any, should highlight a balanced mapper? Which setup demands should be hard limits? The preference for mapping implies no fixed numeric weights.
2. Which route geometry, encounter mix and failure rules should define the first synthetic map? Distinguish travel, active combat and time spent on stragglers.
3. Which patch and market snapshot, owned inventory and budget should be frozen for the first blind comparison? Keep the original gear and later examples distinct.
4. Which unresolved interactions should produce conditional alternatives, and which prevent a supported recommendation under D08?

See [the search design](../architecture/autonomous-search.md) and [benchmark limitations](../benchmarks/dreamers-wrath.md).
