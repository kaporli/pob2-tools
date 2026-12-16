# Maintainer guide

The [pinned project hub](https://github.com/kaporli/pob2-tools/issues/23) holds the current scope, dependencies and work assignments. This guide links the decisions, interfaces and evidence that should survive a change of contributor or a new chat.

## Read first

1. Read [D09](decisions/D09-mapping-first.md) for product direction and open choices, then [D08](decisions/D08-model-based-evidence.md) for the offline evidence standard.
2. Review [the search audit](architecture/autonomous-search.md) and [the level 31 findings](benchmarks/dreamers-wrath.md). The latter separates the early gear experiments, the Dawn profile and the passive follow-up.
3. Read the [specification index](specs/README.md), [decision index](decisions/README.md) and [test manifest](../tests/MANIFEST.md) before changing contracts or interpreting a green test run.
4. Use the linked issue for scope. [Delivery conventions](specs/delivery.md) explain handoffs and reviews.

## Where things live

| Location | Responsibility |
|---|---|
| [pob2-mcp](../pob2-mcp/pob2mcp/) | Windows runtime bridge, Lua bootstrap, MCP, trade and account adapters |
| [catalog](../pob2-optimizer/pob2opt/catalog/) | Entities, passive edges, rules, compatibility and source lineage |
| [domain](../pob2-optimizer/pob2opt/domain/) and [storage](../pob2-optimizer/pob2opt/storage/) | Records, identity, persistence and cache inputs |
| [evaluation](../pob2-optimizer/pob2opt/evaluation/) and [coverage](../pob2-optimizer/pob2opt/coverage/) | Engine integration, legality, evidence gaps and supported mechanics |
| [combat](../pob2-optimizer/pob2opt/combat/) | Event loop, mana, flasks, Flicker, Dreamer and Eclipse models |
| [Lua helpers](../pob2-optimizer/pob2opt/lua/) | Legacy tree and skill optimization baselines |
| [scripts](../scripts/) | Reproduction commands, evidence capture, diagnostic searches and audits |
| [benchmarks](../benchmarks/) and [tests](../tests/) | Versioned workloads, synthetic fixtures and executable checks |
| [Evidence](evidence/) and [reviews](reviews/) | Dated technical artifacts. Check the revision and patch before reusing a result. |

The intended general search package belongs under the optimizer according to the [architecture contract](specs/architecture.md). The bounded Dreamer gear enumerator does not implement that contract. Keep existing import paths and historical evidence stable as functionality moves.

## Recording knowledge

- Record a product or contract decision with its rationale, evidence, uncertainty and supersession scope in [decisions](decisions/). Preserve old benchmark identifiers.
- Keep reusable experiments in [benchmark notes](benchmarks/) with exact source revisions, inputs or their private provenance, baseline, assumptions, adverse cases and limits. A local run folder alone is insufficient for a public reproducibility claim.
- Keep new task status, blockers and reviews in GitHub Issues and PRs. Link stable technical documents from them. Never publish raw client files, private character data, tokens, seller identifiers or machine-specific working paths.
- Cache and report source identity separately from rule confidence. Two readers of the same upstream record are one source of evidence. A passing offline fixture establishes the behavior of that model.
