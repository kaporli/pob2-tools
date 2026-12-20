# Coverage map evidence (#317)

Kind of evidence: independently measured on the client files, classified by the engine's own readers. Spec: `docs/specs/coverage-map.md`.
No Path of Building data is used.

Steam build 27491293. Snapshot hashes (SHA-256): `client_stats` `0d1b66c8...`, `support_text` `428821e7...`, `passives` `1af67a98...`,
`keystones` `7501e7ae...` (full values in `coverage-map.json`).

## Headline

| Category | Coverage | Modeled | Partial | Missing | Units |
|---|---|---|---|---|---|
| overall (pooled, CI tracked) | 26.80% | 7356 | 6 | 20083 | 27445 |
| skills | 9.60% | 728 | 0 | 6857 | 7585 |
| supports | 18.54% | 287 | 0 | 1261 | 1548 |
| mods (rollable and unique) | 33.79% | 3985 | 2 | 7808 | 11795 |
| passives (tree, ascendancies, keystones) | 36.15% | 2356 | 4 | 4157 | 6517 |
| balanced (mean of the four) | 24.52% | | | | |
| mechanic families (mean of 35) | 20.87% | | | | |

Entities: skills 2 modeled, 253 partial, 464 missing of 719 (a skill is modeled only when every one of its stats has an engine reader). Supports 42 modeled, 168 partial, 575 missing of 785 (catalog v4).

Groups: item prefix mods 56.8%, item suffix 28.0%, item unique 29.2%, jewel unique 29.5%, flask mods 0% (no flask model). Passives:
small 40.7%, notable 31.9%, ascendancy small 49.6%, ascendancy notable 9.0%, keystone 15.8% (6 of 38). Skills: hit skills 18.6% of
their stats, delivery and effect families 0%.

## Top 15 work packages by distinct stats unlocked

| Rank | Package | Stats | Units |
|---|---|---|---|
| 1 | triggers and meta skills | 589 | 1501 |
| 2 | minions and companions | 569 | 1413 |
| 3 | auras, buffs and reservation | 494 | 1074 |
| 4 | charges and resource economy | 394 | 851 |
| 5 | shock, freeze, chill and electrocute | 301 | 968 |
| 6 | flasks and charms | 269 | 695 |
| 7 | totems, ballistae and banners | 257 | 639 |
| 8 | stun, pin and crowd control | 248 | 756 |
| 9 | item properties | 235 | 400 |
| 10 | skill timing: cooldown, duration, speed, cost | 228 | 674 |
| 11 | traps and mines | 228 | 631 |
| 12 | leech, regeneration and recovery | 214 | 1097 |
| 13 | projectiles, chain and fork | 210 | 803 |
| 14 | bleeding and poison | 200 | 542 |
| 15 | light, visuals and other utility | 199 | 1232 |

The full table, the groups and the family coverage are in `coverage-map.md`. "light, visuals and other utility" is the family of stats whose
id names art, sound or display; it is probably not engine work and is listed so it can be checked. A stat counts in one package only
(its first matching family), so a package can unlock fewer stats than listed when another reader also blocks them.

## Files

| Path | What it is |
|---|---|
| `coverage-map.json` | The report: pins, headline numbers, groups, families, the ranked backlog. Sorted keys, LF. |
| `coverage-map.md` | The same as tables (headline, entities, groups, families, backlog top 40). |

## Reproduce

From the repository root, with the client install and the reader tools:

```
PYTHONPATH="pob2-optimizer;scripts" python scripts/coverage_map.py \
  --install "C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2" \
  --tools "$LOCALAPPDATA/pob2-chayula-audit/client-v1" --cache <dir> \
  --json docs/evidence/COVERAGE-MAP/coverage-map.json --md docs/evidence/COVERAGE-MAP/coverage-map.md
```

Collecting takes about 90 seconds. With the cache directory the analysis alone needs no client. Two runs, one with a fresh collection
and one from the cache of an earlier collection, gave byte-identical `coverage-map.json`.

Check against this record (exit 1 when a pin differs or the overall number falls):

```
PYTHONPATH="pob2-optimizer;scripts" python scripts/coverage_map.py --cache <dir> --baseline docs/evidence/COVERAGE-MAP/coverage-map.json
```

Tests: `python -m pytest tests/unit/test_coverage_map.py -q` (CPython 3.10 and 3.12, offline, synthetic collection).

## Limits

* The mechanic family is a first-match regular expression table. The category numbers do not use it; the grouping of the backlog does.
* Skills count a stat modeled only when an engine skill reader names it, so the skill number is low by construction: the engine reads
  damage levels, conversions, geometry and charges from a skill, not its other stats (movement while performing, duration, and so on).
* Mod domains other than item, flask and jewel are excluded (counts in `excluded_mod_domains`).
