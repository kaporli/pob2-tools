# Coverage map evidence (#317)

Kind of evidence: independently measured on the client files, classified by the engine's own readers. Spec: `docs/specs/coverage-map.md`.
No Path of Building data is used. Only `modeled` units count toward coverage.

Steam build 27491293, schema `b7b9b258...`. Snapshot hashes (SHA-256): `client_stats` `0d1b66c8...`,
`support_text` `428821e7...`, `passives` `1af67a98...`, `keystones` `7501e7ae...`
(full values in `coverage-map.json`).

## Headline

| Category | Coverage | modeled | modeled_declared | partial | conditional | neutral | ignored | gate | missing | Units |
|---|---|---|---|---|---|---|---|---|---|---|
| overall (pooled, CI tracked) | 29.01% | 8375 | 107 | 911 | 625 | 34 | 102 | 2 | 18711 | 28867 |
| skills | 10.09% | 765 | 0 | 106 | 0 | 0 | 0 | 0 | 6714 | 7585 |
| supports | 9.82% | 152 | 0 | 10 | 0 | 34 | 102 | 2 | 1248 | 1548 |
| mods (rollable, unique, implicit, runes, soul cores) | 36.08% | 4769 | 11 | 611 | 289 | 0 | 0 | 0 | 7537 | 13217 |
| passives (tree, ascendancies, keystones) | 41.26% | 2689 | 96 | 184 | 336 | 0 | 0 | 0 | 3212 | 6517 |
| balanced (mean of the four) | 24.31% | | | | | | | | | |
| mechanic families (mean of 35) | 24.01% | | | | | | | | | |

Statuses: `partial` is scored only in an opt-in model (Mana) or a mix; `conditional` needs a condition nothing evaluates;
`neutral`, `ignored` and `gate` are support stats the catalog sets apart and does not apply; `missing` has no reader, no consumer
or no scoring path. A condition counts as modeled only when the uptime model (`combat.uptime.classify`, opt-in `ClientScorer.score_uptime`) derives it from the build and
the scenario (#343, `docs/specs/condition-derivations.md`). A row whose conditions depend on scenario inputs only (space, movement, enemy kind, declared
player events: "while moving", "while Surrounded", "against Unique Enemies", "if you've Dodge Rolled Recently") is `modeled_declared`: the engine
consumes the declared input, but the build supplies nothing, so it is counted apart and is not in the coverage number. A wording that names another entity
(minions, totems, allies, items) is not a state with an uptime and is filed under that entity's family.

Entities: skills 2 modeled, 273 partial, 444 missing of 719. A skill is modeled only when every one of
its stats has an engine reader, so the skill number is low by construction. Supports (catalog v4) 27 modeled, 97 partial,
661 missing of 785; a support with a neutral, ignored or gate stat is partial.

Groups: item prefix mods 42.38%, item suffix 23.54%, item unique 23.28%, item implicit
12.50% (each base implicit counted once), runes 25.89% (bonded 25.40%), soul cores
12.09%, flask mods 51.85% prefix, 72.50% suffix, 32.84% unique, 100.00% implicit (#332 flask model, ClientScorer flasks=), crafted unique 51.35%, reforged and conqueror mods 0%. Passives: small
18.87%, notable 15.63%, ascendancy small 29.91%, ascendancy notable
1.84%, keystone 15.79%. Skills: hit skills 19.49% of their stats (gems), item-granted
19.28%, ascendancy-granted 30.30%; minion delivery 0.86% to 4.49% by grant (the stats the opt-in minion model reads), other delivery and effect families 0%. Deployed skills (#333): the nine oracle-compared deployers, their hit children, four mod stats and one support stat are modeled in the opt-in deployables model (18.86% to 19.12% overall; only stats a scorer path consumes as numbers; `docs/specs/deployables.md`).

## Change in #353 (cooldown recovery, stored uses, skill duration and cost)

Against main before this PR (overall 28.81%, modeled 8316, partial 681, mods 35.81%, passives 40.91%, skills 10.09%, balanced 24.16%, families mean 23.86%):
overall 29.01% (modeled 8375, partial 911), mods 36.08%, passives 41.26%, skills 10.09%, balanced 24.31%, families mean 24.01%.

A stat counts as modeled only when `ClientScorer.score_timing` uses it as a number that changes the score: cooldown recovery (`base_cooldown_speed_+%`,
`base_spell_cooldown_speed_+%`, which change the rate and the dps) and added cooldown uses (`added_cooldown_count_if_not_instant`, which change the cooldown rounding and the
stored uses). The skill effect duration, the Mana and Life cost stats and the base skill effect duration of hit skills (`base_skill_effect_duration`,
`base_secondary_skill_effect_duration`) only fill report fields (the cost also feeds the opt-in mana sustain check): they are `partial` (230 more units), not counted.
Stats that need a skill type the scorer cannot score, a state nothing evaluates, or a support stat row stay missing. Speed was already modeled.

Families. The cooldown recovery stats were filed under "leech, regeneration and recovery" because its regex matched "recover" in "Cooldown Recovery Rate"; the regex now
excludes a "cooldown" before it, so they join the skill timing family. Before: leech, regeneration and recovery 36.13% (422 of 1168 units); skill timing 41.45% (468 of 1129 units).
After: leech, regeneration and recovery 38.86% (422 of 1086 units); skill timing 43.99% (527 of 1198 units).
Spec `docs/specs/skill-timing.md`, evidence `docs/evidence/skill-timing/`.

## Change in #354 (leech, regeneration and recovery)

Against main before this PR (overall 27.06%, modeled 7811, partial 425, mods 33.89%, passives 37.06%, balanced 22.71%, families mean 22.07%):
overall 28.81% (modeled 8316, partial 681), mods 35.81%, passives 40.91%, skills 10.09%, balanced 24.16%, families mean 23.86%. The "leech,
regeneration and recovery" family went from 0% (0 of 1168 units) to 36.13% modeled (422 units), and 256 more units are partial. A mod or passive
stat counts as modeled when `ClientScorer(leech=)` reads it for every build (`combat.leech.claims`): leech amount and speed increases, instant leech
percent, cannot leech, conversion, Life and Mana regeneration, Energy Shield recharge rate and delay, recovery rates. A stat read only in a case is
`partial` with its reason (`combat.leech.partial_claims`): leech and recovery on hit by attack or spell scope, local weapon stats from the striking
weapon, also and instead damage types, and recovery on kill, which needs a declared kill rate. Conditional stats (while stationary, on block, per rage),
thorns, overflow, the Vaal Pact keystone (modeled in the score but left to the keystone rules here) and the stats of skills and supports stay as they were.
Spec `docs/specs/leech.md`, reference checks `docs/evidence/leech/`.

## Change in #345 (stun, heavy stun, poise, daze and pin)

Against main before this PR (overall 20.16%, modeled 5819, partial 386, mods 27.11%, passives 20.24%, balanced 16.81%, families mean 18.81%):
overall 21.21% (modeled 6122, partial 425), mods 28.25%, passives 22.57%, balanced 17.68%, families mean 19.87%. The "stun, pin and crowd
control" family went from 0.12% (1 of 802 units) to 37.30% (304 of 815).

A mod or passive stat counts as modeled when `ClientScorer(stun=).score_stun` consumes it: the stun threshold, avoidance and duration reach the
player's dps and the survival; the bonuses against Heavy Stunned, Stunned, Dazed and Pinned enemies (five stats, weighted by the state's uptime) reach the dps; the buildup, Daze and threshold stats reach the enemy's Heavy Stun downtime, which lowers the enemy's hit rate in the
survival. The Pin stats and the stats that need a declared condition are `partial` with their reason. Skill and support stats are unchanged.
Spec `docs/specs/stun.md`, reference checks `docs/evidence/stun/`.

## Change in #352 (item properties)

Against main before this PR (overall 28.81%, modeled 8316, mods 35.81%, passives 40.91%, balanced 24.16%, families mean 23.86%):
overall 29.26% (modeled 8447), mods 36.76%, passives 41.00%, balanced 24.42%, families mean 24.69%. The "item properties" family went from
27.23% (174 of 639 units) to 49.26% (268 of 544): its regex no longer takes `corrupted_blood`, `corrupting_cry`, `generic_ongoing_trigger_*`, `stone_skin_*` and
`body_armour_grants_*` stats (the family has 544 units instead of 639; four conditional "body armour" units stay by scope). A stat counts as modeled when a scorer path consumes it (`hashes={"item_properties": ...}`): the requirement
check, the stats per socket filled and per corrupted item (only where the stripped text gives rows a consumer reads), the alternate quality that sets a local
weapon stat, and the stats `catalog.socketables` and `catalog.item_quality` already read. The rest carries its reason in `catalog.item_properties`. Spec: `docs/specs/item-properties.md`.

## Change in #344 (shock, chill, freeze and electrocute)

Against main before this PR (overall 19.14%, modeled 5524, mods 26.13%, passives 17.78%, skills 10.02%, balanced 15.94%, families mean 17.92%):
overall 20.16% (modeled 5819), mods 27.11%, passives 20.24%, skills 10.09%, balanced 16.81%, families mean 18.81%. The "shock, freeze, chill and
electrocute" family went from 0.65% (7 of 1069 units) to 25.82% (276 of 1069). A stat counts as modeled when `ClientScorer.score_elemental` (opt-in,
`hashes={"elemental": ...}`) consumes it; the stats the client names and the model does not read (a second Shock or Chill, a maximum Shock magnitude)
stay missing. Spec: `docs/specs/elemental-ailments.md`.

## Change in #332 (flasks and charms)

Against main before this PR (overall 17.37%, modeled 5013, partial 292, mods 23.80%, passives 14.96%, balanced 14.55%, families mean 16.01%):
overall 18.86% (modeled 5443, partial 364), mods 25.97%, passives 17.14%, balanced 15.64%,
families mean 17.68%. The "flasks and charms" family went from 0.14% (1 of 711 units) to 52.16% (386 of 740).

A unit counts as modeled only when a `ClientScorer` path consumes it (`ClientScorer(flasks=)`, `Build.flasks`): recovery and charges reach the
survival timeline, the effects reach the defence pools, the flask uptimes reach the hit rows through `score_uptime`. A flask's own stats
count only on flask-domain mods; the global ones on items, passives and jewels. Stats the model reads that no scoring path consumes in full are
`partial` with their reason: Mana recovery (only a Mind Over Matter Mana pool reads it) and block from a flask (the scorer's profile hit
declares no source). Spec `docs/specs/flasks.md`, reference checks `docs/evidence/flasks-332/`.

## Change in #343 (conditions and enemy states)

Against main before this PR (overall 21.21%, modeled 6122, conditional 2374, mods 28.25%, passives 22.57%, balanced 17.68%, families mean 19.87%):
overall 27.06% (modeled 7811, modeled_declared 107, conditional 625), mods 33.89%, passives 37.06%, balanced 22.71%, families mean 22.07%. Two changes make the difference:

1. Conditions derived (`score_uptime`), with the old collector text: overall 22.42% (modeled 6473, modeled_declared 107, conditional 1916).
2. The collector read every stat with the gem file's wording first ("Supported Skills have ... Accuracy Rating"), also for the mods and passive nodes,
   which the engine reads with the stat's own wording. 1310 mod and node units then showed a "for Supported Skills" condition that the engine
   never sees. The collection now keeps both texts (`base` for mods and nodes, `entry` for skills and supports). The rest of the rise, and
   not a condition derivation.

## Top 15 work packages by distinct stats unlocked

| Rank | Package | Stats | Units |
|---|---|---|---|
| 1 | auras, buffs and reservation | 616 | 1482 |
| 2 | triggers and meta skills | 604 | 1534 |
| 3 | minions and companions | 603 | 1446 |
| 4 | charges and resource economy | 392 | 864 |
| 5 | shock, freeze, chill and electrocute | 322 | 793 |
| 6 | item properties | 275 | 465 |
| 7 | totems, ballistae and banners | 261 | 637 |
| 8 | stun, pin and crowd control | 233 | 511 |
| 9 | traps and mines | 231 | 635 |
| 10 | light, visuals and other utility | 228 | 1235 |
| 11 | skill timing: cooldown, duration, speed, cost | 225 | 661 |
| 12 | flasks and charms | 224 | 354 |
| 13 | leech, regeneration and recovery | 223 | 1168 |
| 14 | bleeding and poison | 212 | 586 |
| 15 | projectiles, chain and fork | 211 | 803 |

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
