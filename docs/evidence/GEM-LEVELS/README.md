# Gem levels, supports and granted skills (#373)

Spec: `docs/specs/gem-levels.md`. Steam build 27491293. Client data and executable only; no PoB rows here.

| File | What |
|---|---|
| `reach.json` | recorded client run of `scripts/check_gem_levels.py`: which gems the score moves with a level (`gems`, reasons in `why`), per level stat the gems it reaches (`stats`), a real mod, node, rune or soul core per stat scored with and without it (`sources`), quality stats (`quality`), level supports, each scored with and without it (`supports`, `support_sources`), and every grant (`grants`) |
| `scope.json` | `scripts/check_gem_scopes.py`: gems a level stat reaches by gem tag (this model) and by skill type (the older readers), with the differences |

```
python scripts/check_gem_levels.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/GEM-LEVELS/reach.json
python scripts/check_gem_scopes.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/GEM-LEVELS/scope.json
```

`evaluation.gem_claims` reads the coverage claims from `reach.json` and refuses a record of another snapshot. A level stat or level support is
`modeled` only when a level moves the score of every gem it reaches and a real source of it moves a score. Until then it is `partial`, "scored for n
of m gems", with both numbers read from the record.

## Snapshot digest

| Snapshot | SHA-256 |
|---|---|
| `catalog.gem_levels/1` (1442 gems: 659 active, 727 support, 56 meta) | `7f210b9de7f3402b5a4e3870db0040e77b1e09c563556d9ad9ea1a51ad6b6081` |

## What the client run shows

- Gems: 715 active and meta gems, 63 of them left out because a player cannot get them (`left_out`; rule in `scripts/gem_reach_facts.py`).
  A level moves the score of 205 of the other 652 (150 as the main skill, 12 deployed, 6 as a buff skill, 37 as the main skill with the open skills snapshot). The rest is mostly refused by the
  hit model (`why`). Only stat sets that deal damage are scored.
- Level and support count stats: 37 of 60 move the score from a real source. For the others `sources` says why: no source in the snapshots, or no
  gem they reach is scored as a main skill.
- Level supports: all 10 that only carry level and quality stats move the score of a gem they fit.
- Grants (skill per source): nodes 1 modeled, 98 not scored; base items 18 modeled, 1 deployed, 94 not scored; item mods 1 modeled, 17 declared, 1 deployed, 153 not scored. "declared" needs the level
  the item states.
- Quality: the score reads 4 of 258 quality stats, on 9 of the 521 gem and stat pairs. Two more have a reader, but no scored gem. The rest has no reader, or its gem is not scored.

## Coverage

Both sides from one cached collection. "Before" is `scripts/coverage_map.py` of the base with #404 and the PRs before it (d3b09af3). The support
limits decide whether a build is accepted, so they add no units. The collection has no conversion support list (#403): those units count as missing on both sides.

| | Units | Before | After |
|---|---|---|---|
| overall | 28867 | 11533 modeled + 816 declared (39.95%, 42.78% with declared) | the same |
| skill gem levels and support slots | 255 | 1 modeled, 253 partial, 1 missing (0.39%) | the same |
| granted skills and slots | 436 | 16 modeled + 14 declared, 1 partial, 405 missing (3.67%, 6.88%) | the same |

## Searches without a result

By stat id in the stat index of the executable (#374; `exe_stat_index.py stat <id>`):

| Stats | Found |
|---|---|
| `local_display_socketed_gems*` | 182 ids without a code reference, 1 in a data array only |
| `local_display_grants*` | 79 without a reference |
| `local_socketed_*` | 50 without a reference; 2 with one, about runes |
| `local_gem_level_+`, `local_item_additional_skill_slots` | no reference |

Which skill a base item with several `ItemInherentSkills` entries (three amulets) grants: the table name has one reference in the executable
(0xb3a660) and that function three callers (0x187d500, 0x21cba80, 0xb19530); none picks an entry. No row of `Stats`, `Mods`, `ClientStrings`,
`FlavourText`, `KeywordPopups` or `ItemClasses` found by the item's name or id says it.

For the stats in the table: this shows no code that names them. It does not show that they do nothing, so their units stay missing.

## For other families

- Every spear attack (28 gems) refuses with `mod[1993]: no stats`: the base's implicit `SpearImplicitDisplaySpearThrow1` has no stats (hit model).
- Elemental Weakness: its enemy effect `elemental_resistances` is not modelled, so its level moves nothing (curses, #368).
- The type scopes of `combat.granted` and round 3 differ from the client's gem tags (`scope.json`).
