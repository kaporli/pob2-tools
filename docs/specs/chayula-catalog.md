# Chayula normalized catalog v1

Run `python -m pytest tests/unit/test_chayula_catalog.py -q` from the repository
root. No PoB, game install, network or character files are needed. Part of #145,
issue #148, on top of the [handoffs](chayula-handoffs.md) and the
[protocol](chayula-protocol.md).

[catalog.py](../../pob2-optimizer/pob2opt/chayula/catalog.py) owns the format.
The [fixtures](../../benchmarks/chayula/catalog/) are `synthetic.json` (input) and
`expected.json` (independent synthetic reference values and pins). The handoff
`chayula.catalog/1` row stays the small transport record. This is the data a
catalog provider hands to the generator.

## Shape

Schema `chayula.catalog.normalized/1`. Exact top-level keys: `schema`,
`versions`, `compatibility`, `inputs`, `tables`, `provenance`. Missing, extra or
stale fields are rejected. Add a new schema string for incompatible shapes.

| Part | Content |
|---|---|
| versions | `client_build`, `game_patch`, `pob_tree`, `worker_revision`. Four separate strings. None may be blank or `unknown`. |
| compatibility | `verified`, `partial`, `unknown` or `stale`, as in `PatchProfile`. |
| inputs | `id`, `kind` (`pob_engine`, `captured_rows`, `synthetic`, `official_notes`), `sha256` of the input, `game_patch` it describes. |
| provenance | One pin per row: `row` (`table/id`), `input`, `locator`, `sha256` of the source row. |

Required tables (all seven must be present, empty is allowed):

| Table | Row fields |
|---|---|
| nodes | id, kind (small, notable, keystone, other), name, effects, unknown_effects |
| edges | id, a, b (undirected, stored with a < b, both must be nodes) |
| gem_levels | id, gem, level, effects, unknown_effects |
| support_restrictions | id, support, requires, excludes |
| grants | id, source, skill, level |
| item_rolls | id, base, mod, value, min, max, unit (min <= value <= max) |
| rules | id, name, value, unit |

An effect is `{stat, value, unit}`. Units: `flat`, `pct` (percentage points),
`count`, `ms`. Numbers are finite, never bool, and integral floats become ints.
IDs match `[A-Za-z0-9][A-Za-z0-9_.:/-]{0,159}` and are unique per table. This is
wider than the handoff ID rule so native upstream keys survive unchanged. Rows are
referenced as `table/id`.

Text the catalog cannot model goes in `unknown_effects`. It is kept, hashed and
listed by `unknown_effects(cat)`. It is never dropped or guessed into a stat.

## Identity

| Hash | Covers | Excludes |
|---|---|---|
| data | all table rows | versions, provenance |
| compat | the four versions and compatibility | rows, provenance |
| provenance | input id, kind and hash, every row pin | input `game_patch` |
| catalog | schema, data, compat | provenance |

Rows, inputs, provenance and every list inside a row are sorted before hashing, so
row order never matters. Provenance is separate from compatibility: re-pinning a
source changes `provenance` only, while a new client build, patch, tree, worker or
verdict changes `catalog`.

`dependency_hash(cat, refs)` hashes only the named rows plus `compat`. A result
that lists the rows it read is invalidated by a change to any of them, and by
nothing else.

## Rejections

`normalize` reports validation errors as `field.path: message` in `CatalogError.errors`.
It rejects: an input whose `game_patch` differs from `versions.game_patch`
(mixed patch), a missing or extra table, a duplicate ID or edge, an edge to an
unknown node, a bad unit, a roll outside its range, a row without provenance, a
pin to an unknown row or input, and an unresolved version.

## Adapter

`from_export(export, client_build=, pob_tree=, worker_revision=)` normalizes a
`CatalogExport`. The patch and verdict come from its `PatchProfile`. The other three
versions are not in an export, so the caller states them.

| Table | Source |
|---|---|
| nodes | `passive_nodes`; starts, sockets and masteries map to other, then flags mark notables and keystones; text from `sd` kept as unknown effects unless `parse_effect` returns a stat |
| edges | `passive_edges` (`from`, `to`) |
| gem_levels | `granted_skills.costs` grouped by level, stat `cost.<resource>` |
| other four | left empty |

The adapter checks profile ID, the shared catalog hash and a recomputed hash of the source entities before mapping. Each pin uses the entity ID as locator and the SHA-256 of its `raw_reference`.

## Limitations

* Adapter row shapes (`sd`, `costs`) follow `catalog/entities.py` and the
  compatibility fixtures. They are unverified against a live export.
* A skill without exported costs contributes no cost rows. Absence does not imply free use. Keep the upstream skill catalog for #149.
* Grants, support restrictions, item rolls and rules have no adapter yet. They
  are covered by the synthetic fixture only.
* The synthetic source rows are the raw JSON table records before normalization.
  Hash each raw row and each source map of locator to raw row with domain canonical
  JSON. The resulting catalog digest is
  `9d13b40b21a8363b17d76f3b204d80576a5a4f25663d539e66dc91a832a6c412`.
  This establishes no live patch coverage.
* Keep normalized IDs in their own namespace. Do not truncate native IDs to fit
  the smaller CH-00 transport example.
* Hashes assume the input passed `normalize`.

## Handoff

The run coordinator binds `hashes(cat)["catalog"]` and `["provenance"]` into the run manifest.
#158 and the search stages cite rows as `table/id` and use `dependency_hash` for
cache keys.
