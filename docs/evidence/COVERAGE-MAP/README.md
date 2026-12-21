# Coverage map evidence (#317)

Kind of evidence: independently measured on the client files, classified by the engine's own readers. Spec: `docs/specs/coverage-map.md`.
No Path of Building data is used. Only `modeled` units count toward coverage.

Steam build 27491293, schema `b7b9b258...`. Snapshot hashes (SHA-256): `client_stats` `0d1b66c8...`,
`support_text` `428821e7...`, `passives` `1af67a98...`, `keystones` `7501e7ae...`
(full values in `coverage-map.json`).

## Headline

| Category | Coverage | modeled | partial | conditional | neutral | ignored | gate | missing | Units |
|---|---|---|---|---|---|---|---|---|---|
| overall (pooled, CI tracked) | 17.69% | 5106 | 292 | 2416 | 34 | 102 | 2 | 20915 | 28867 |
| skills | 10.18% | 772 | 0 | 0 | 0 | 0 | 0 | 6813 | 7585 |
| supports | 9.82% | 152 | 0 | 0 | 34 | 102 | 2 | 1258 | 1548 |
| mods (rollable, unique, implicit, runes, soul cores) | 23.95% | 3165 | 270 | 1020 | 0 | 0 | 0 | 8762 | 13217 |
| passives (tree, ascendancies, keystones) | 15.61% | 1017 | 22 | 1396 | 0 | 0 | 0 | 4082 | 6517 |
| balanced (mean of the four) | 14.89% | | | | | | | | |
| mechanic families (mean of 35) | 16.33% | | | | | | | | |

Statuses: `partial` is scored only in an opt-in model (Mana) or a mix; `conditional` needs a condition nothing evaluates;
`neutral`, `ignored` and `gate` are support stats the catalog sets apart and does not apply; `missing` has no reader, no consumer
or no scoring path. A condition counts as modeled only when the uptime model (`combat.uptime.classify`, opt-in) evaluates it: 119
mod and node units (76 hit rows, 43 survival rows). Enemy states are caller inputs and stay conditional.

Entities: skills 2 modeled, 273 partial, 444 missing of 719. A skill is modeled only when every one of
its stats has an engine reader, so the skill number is low by construction. Supports (catalog v4) 27 modeled, 97 partial,
661 missing of 785; a support with a neutral, ignored or gate stat is partial.

Groups: item prefix mods 40.08%, item suffix 17.56%, item unique 21.53%, item implicit
9.31% (each base implicit counted once), runes 24.11% (bonded 24.04%), soul cores
12.09%, flask mods 0% (no flask model), crafted unique 51.35%, reforged and conqueror mods 0%. Passives: small
13.32%, notable 11.84%, ascendancy small 24.79%, ascendancy notable
1.38%, keystone 15.79%. Skills: hit skills 19.49% of their stats (gems), item-granted
19.28%, ascendancy-granted 30.30%; minion delivery 0.86% to 4.49% by grant (the stats the opt-in minion model reads), other delivery and effect families 0%. Deployed skills (#333): the nine PoB-compared deployers, their hit children, four mod stats and one support stat are modeled in the opt-in deployables model (17.37% to 17.69% overall; `docs/specs/deployables.md`).

## Top 15 work packages by distinct stats unlocked

| Rank | Package | Stats | Units |
|---|---|---|---|
| 1 | auras, buffs and reservation | 609 | 1461 |
| 2 | triggers and meta skills | 602 | 1518 |
| 3 | minions and companions | 559 | 1284 |
| 4 | conditions and enemy states | 503 | 2573 |
| 5 | charges and resource economy | 394 | 887 |
| 6 | shock, freeze, chill and electrocute | 334 | 1062 |
| 7 | flasks and charms | 270 | 710 |
| 8 | totems, ballistae and banners | 261 | 645 |
| 9 | stun, pin and crowd control | 250 | 798 |
| 10 | item properties | 250 | 429 |
| 11 | light, visuals and other utility | 228 | 1233 |
| 12 | traps and mines | 228 | 631 |
| 13 | skill timing: cooldown, duration, speed, cost | 224 | 660 |
| 14 | leech, regeneration and recovery | 223 | 1168 |
| 15 | bleeding and poison | 212 | 586 |

The full table, the groups and the family coverage are in `coverage-map.md`. "conditions and enemy states" holds every conditional unit:
the work is evaluating the condition, not the stat. "light, visuals and other utility" is the family of stats whose id names art,
sound or display; it is probably not engine work and is listed so it can be checked. A stat counts in one package only (its first
matching family), so a package can unlock fewer stats than listed when another reader also blocks them.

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

Collecting takes about 90 seconds. With the cache directory the analysis alone needs no client.

## Guard

With the client (the only check that is honest about the engine and the client):

```
PYTHONPATH="pob2-optimizer;scripts" python scripts/coverage_map.py --install <game> --tools <tools> --cache <dir> \
  --baseline docs/evidence/COVERAGE-MAP/coverage-map.json
```

It reads the pins from the live client (build, schema digest, the four snapshot hashes), checks the cache against them, and exits 1 when
a pin differs or any category or the pooled number falls. A malformed record exits 2.

In CI (`offline-tests.yml`, step "Coverage map record"): `python scripts/coverage_map.py --check-record docs/evidence/COVERAGE-MAP/coverage-map.json`
checks, with no client, that the committed record has valid pins and that its counts add up (statuses to units, groups to categories,
categories to the pooled number). CI cannot check that the record matches the engine or the client: that needs the install, and the cache
holds client text that this repository does not publish. An engine change that models more must refresh the record in the same change,
and a reviewer reruns the guard above with the client.

Tests: `python -m pytest tests/unit/test_coverage_map.py -q` (CPython 3.10 and 3.12, offline, synthetic collection, plus the committed record).

## Limits

* The mechanic family is a first-match regular expression table. The category numbers do not use it; the grouping of the backlog does.
* Skills count a stat modeled only when an engine skill reader names it: the engine reads damage levels, conversions, geometry and charges
  from a skill, not its other stats (movement while performing, duration, and so on). The opt-in minion model (`combat/minions.py`,
  `docs/specs/minions.md`) also claims the summon count, duration, limit, damage multiplier and conversion stats of minion skills and
  the minion modifier stats of mods and nodes.
* A granted skill is tagged by its grant (ascendancy, passive, item); some of them are also obtainable as gems.
* Mod domains other than item, flask, jewel, crafted, reforged and conqueror are excluded (counts in `excluded_mod_domains`).
