# Condition rows

Rule `typed-hit/7` is [typed-hit/6](typed-hit-6.md) plus conditions. `typed-hit/1` to `/6` are unchanged: their results and
digests are pinned (typed-hit/6 `1a7ef8f6...`; defence records `462c994a...`, `d6f2bea7...`, `505cba5d...`).

## Selection

`HitRequest.conditions` is a `frozenset[str]` (default empty) and `HitRequest.counts` a `dict[str, int]` (default empty, see below). A run with at least one request that carries a non-empty set or dict
reports `rule = "typed-hit/7"` on an engine that is `/6` (`catalog.gear_mods/2` plus `skill_conversions/2`). Every other run
keeps the engine's rule, so a `/6` engine with no conditions gives the same report as before. An engine below `/6` refuses
a request with conditions (`conditions need typed-hit/6 snapshots`). No snapshot or flag changes: the rows already carry
their `requires` from the client lexicon (`client_stats.rows`).

## Matching

A row applies when every entry of its `requires` is in the supplied set. The strings are the game's words as the lexicon stores
them (`while on Low Life`, `if you've Killed Recently`, `if you haven't been Stunned Recently`), compared verbatim, case and
spaces included. A row with two entries needs both. Nothing is inferred between conditions: "while on Full Life" does not
imply "not on Low Life", and a negated condition is supplied by the caller when the state holds. A supplied string that no row
needs has no effect.

The row then goes through the unchanged paths (INC, MORE, BASE, flat added, crit, accuracy, speed, tags, weapon class,
scale, "no consumer"). A condition lifts the `requires` reason only: a row that is unapplied for another reason stays so.

`Breakdown.conditions` lists the supplied strings that enabled an applied row (sorted). `Breakdown.enabled` lists those rows:
`(source, name, kind, value, requires)`. Both are empty without conditions. An unmet row stays in `unapplied` as
`requires <entries>`.

## Defences

`defences(..., conditions=frozenset())` matches the same way. A matching row is a plain row of the totals; the others stay in
`ignored` as `conditional row`. The result gains `enabled`: `[(source, name, kind, value, requires)]`.

A row with `requires` is no longer taken as a local armour row of an item (`LOCAL_NAMES`): a condition is a tag in PoB too, so
the row is global. No pinned result changes (checked on all defence sets).

## Counted conditions

A `requires` entry that counts something (the words `per`, `for each` or `for every`: `per Frenzy Charge`, `for each of your empty
Charm slots`, `for Every 2 Rage`) gives its value per unit. It is not a yes or no condition, so listing it in `conditions` does not
apply the row. `HitRequest.counts` and `defences(counts=...)` are a dict `{wording: n}` (n an int, 0 or more; the wording is
matched verbatim, `n` is the number of units of that wording, so `for Every 2 Rage` takes the number of 2-Rage groups).

* A counted row applies as value times n, through the same paths as any row. `Breakdown.enabled` and the defences `enabled` list the
  scaled value; `Breakdown.counts` lists `(wording, n)` of the counted rows that applied.
* A counted row whose wording is not in `counts` stays unapplied with the reason `count required` (defences: `conditional row`),
  also when the wording is in `conditions`.
* A mixed row (a plain condition and a count) needs both. If the plain condition is missing the reason is `requires ...`.
* A row with more than one counted entry stays unapplied (`several counts not modeled`): their combination is not known.
* A non-empty `counts` selects `typed-hit/7` like `conditions`. `/1` to `/6` and the digests are unchanged.

Of the 1786 rows a condition makes applicable (tree 1129, items 657), 211 count something. 154 have one wording (below, by wording);
the other 57 have several entries (a count plus a plain condition, or several counts).

| Wording | Rows | Tree | Item |
|---|---|---|---|
| per Power Charge | 20 | 0 | 20 |
| per Frenzy Charge | 19 | 0 | 19 |
| per Endurance Charge | 13 | 0 | 13 |
| for Every Rage | 4 | 3 | 1 |
| for each time they have Pierced | 4 | 2 | 2 |
| per 25 Strength | 4 | 0 | 4 |
| per Level | 4 | 0 | 4 |
| per 10 Dexterity | 4 | 0 | 4 |
| per 20 Dexterity | 4 | 0 | 4 |
| per 10 Intelligence | 3 | 1 | 2 |
| per 10 Devotion | 3 | 0 | 3 |
| per socketed Grand Spectrum | 3 | 0 | 3 |
| per 5 of your lowest Attribute | 2 | 1 | 1 |
| per {0} Maximum Life | 2 | 2 | 0 |
| for each different Spell you've Cast in the last eight seconds | 2 | 2 | 0 |
| per Connected Red Support Gem | 2 | 1 | 1 |
| per Connected Green Support Gem | 2 | 1 | 1 |
| per Connected Blue Support Gem | 2 | 1 | 1 |
| per 25 Dexterity | 2 | 0 | 2 |
| for each Shocked Enemy you've Killed Recently | 2 | 0 | 2 |
| per 1% Chance to Block Attack Damage | 2 | 0 | 2 |
| per 15 Dexterity | 2 | 0 | 2 |
| per 20 Spirit | 2 | 0 | 2 |
| for each 200 total Mana you have Spent Recently | 2 | 0 | 2 |
| per 20 Intelligence | 2 | 0 | 2 |
| for each Corrupted Item Equipped | 2 | 0 | 2 |
| per 10 Strength | 1 | 1 | 0 |
| for each different Non-Instant Spell you've used in the past 8 seconds | 1 | 1 | 0 |
| for Every 10 Rage | 1 | 1 | 0 |
| for each of your empty Charm slots | 1 | 1 | 0 |
| per 100 maximum Mana | 1 | 1 | 0 |
| for each Minion in your Presence, up to a maximum of 80% | 1 | 1 | 0 |
| per Combo consumed, up to 40% | 1 | 1 | 0 |
| per 20 Dexterity, up to a maximum of 12% | 1 | 1 | 0 |
| for each type of Ammunition fired in the past 10 seconds | 1 | 1 | 0 |
| per Red Support Gem Socketed | 1 | 1 | 0 |
| per Green Support Gem Socketed | 1 | 1 | 0 |
| per Blue Support Gem Socketed | 1 | 1 | 0 |
| for each time you've Warcried Recently | 1 | 1 | 0 |
| for each Hazard triggered in the last 8 seconds, up to 50% | 1 | 1 | 0 |
| per 1% Chance to Block | 1 | 1 | 0 |
| per 15 Strength | 1 | 1 | 0 |
| per Blinded Enemy in your Presence | 1 | 1 | 0 |
| for each different Non-Instant Attack you've used in the past 8 seconds | 1 | 1 | 0 |
| per non-Idol Augment in your Equipment | 1 | 1 | 0 |
| for Every 2 Rage | 1 | 1 | 0 |
| per Enemy killed Recently | 1 | 1 | 0 |
| per Enemy within 2 metres | 1 | 1 | 0 |
| per 200 of the lowest of Armour and Evasion Rating | 1 | 0 | 1 |
| per 1% Cold Resistance above 75% | 1 | 0 | 1 |
| per 8 Strength | 1 | 0 | 1 |
| per 450 Evasion Rating | 1 | 0 | 1 |
| per 20 Strength | 1 | 0 | 1 |
| per 10% of target's Armour that is Broken | 1 | 0 | 1 |
| for each Unique Item Equipped | 1 | 0 | 1 |
| per 5% Chance to Block Attack Damage | 1 | 0 | 1 |
| per 1% Lightning Resistance above 75% | 1 | 0 | 1 |
| for each Warcry Empowering them | 1 | 0 | 1 |
| per Undead Minion | 1 | 0 | 1 |
| per Overcapped Block chance | 1 | 0 | 1 |
| per Power of target | 1 | 0 | 1 |
| per Combo consumed | 1 | 0 | 1 |
| for each time they have Chained | 1 | 0 | 1 |
| per Charm | 1 | 0 | 1 |
| for each different Non-Instant Spell you've Cast Recently | 1 | 0 | 1 |
| per 10 Unreserved Spirit | 1 | 0 | 1 |
| per 10 Spirit | 1 | 0 | 1 |

## Limits

* Some strings come from stat text the lexicon splits in two entries (`against Enemies that are`, `on Low Life`). Both are
  required, and the caller supplies both.
* A condition can also change something PoB models as a state, not a row. `against Blinded Enemies` lowers the enemy's evasion
  in PoB (hit chance 94 against 88). The engine reads rows only.

## Audit

`scripts/check_conditions.py` (commands and expected results in `docs/evidence/P07/conditions-2e216b1/README.md`):
the 27 PoB scenarios (each run with the condition off and on) on the engine, hit fields and defence fields, and `--coverage`.
