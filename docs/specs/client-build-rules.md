# Rules that differ between client builds (#388)

Steam build 27491293 (old) and 27615557 (new), `PathOfExileSteam.exe`, static reading only. Addresses here are of the new build. The addresses in every other spec are of the old
one; `docs/evidence/CLIENT-DIFF-388/addresses-27491293-27615557.csv` gives the new address of each. Rules that are not listed here are the same in both builds.

One engine scores both. A rule either hangs on a stat that only the new client has, or asks `combat/client_build.is_new` for the build of the snapshot it reads
(`sources.steam_build`; none counts as the old client). Nothing is an option. Tests: `tests/unit/test_client_build.py`.

## Rules

| Rule | Function | Tied to | Code |
|---|---|---|---|
| Every Attack gains 1% of all damage as extra Physical, 10% instead with Hulking Form (**inferred**, see below) | 0x2674060 | build | `damage_matrix._physical_worked_out` |
| Hulking Form: 7% increased maximum Life | 0x265a020 | stat | `coins.life_rows` |
| Hulking Form: 10% increased area of effect of Attacks | 0x2748f60 | stat | `coins.area_rows` |
| Spells that are not channelled gain a percent of all damage as extra Fire per whole 100 current Mana. The caller states the count; `score_uptime` takes it at full Mana and says so | 0x26744c0, 0x2835690 | stat | `damage_conversion.FIRE_PER_MANA` |
| The same Spells cost a percent of maximum Mana more, rounded half away from zero, before the cost multipliers | 0x27e33a0 | stat | `coins.mana_cost` |
| Effective Rage = trunc(Rage x max(0, (increases x more + 100) / 100) x max(0, (100 + F) / 100)). F, the Martial Artist's factor, is new | 0x27d2490 | stat | `rage.effective` |
| The stored uses of a cooldown can be 0, where the old client gave at least 1. A skill with a cooldown and no use cannot start, so the score is refused | 0x27a84b0, 0x22bb1f0, 0x22bb170 | build | `client_build.stored_uses` |
| A trap that has rearmed goes off at once: no tick, and no wait for the 0.2 s after the player's last trap. A trap's first trigger still waits | 0x1ee2e50, 0x1ee1d10 | build | `deployables.deployed` |
| Multi Trap: its new damage factor, and one stored use less | | stat | `deployables` |
| The skill stolen from a Kalguuran reserves only the additional reservation. The old client reserved nothing for it | 0x27e5a20, 0x277e120 | build | `spirit.reserve` |
| Companion limit: 100 with unlimited companions or, new, the Packleader Buff; else 2 with the keystone or the stat for two; else 1. Packs of wolves, hyenas and werewolves no longer add to it | 0x27c7300 | build | `minions.companion_limit` |

Traps in numbers: on the new data Multi Trap scores 0.8 times what the old rules gave there. Cluster Trap and Null Trap hold one use, so Multi Trap leaves them none and
the score is refused. The other 38 rows of the check do not move.

## The 1% as Physical is inferred

* The code adds 10 when the character has Hulking Form and 1 when not, to the sum of the stats that give all damage as extra Physical. It is a plain addition, and none of the readers of the
  result takes the 1 away.
* The function runs when one of its inputs changes. `skill_is_attack` is an input, so it runs for every Attack. With no input that is not 0 it does not run: a Spell without a Life cost and without such a stat keeps 0. A Spell
  that costs Life gets the 1% only when the caller declares "for Spells which cost Life".
* The client's keyword text only knows the 10%. A guess: 1 is a slip for 0. What the server does was not seen.
* The same function serves monsters and minions. The engine applies it to the character's own hits only, and only where the damage matrix is on (the standard mode).
* To take it out: `UNSTATED_PHYSICAL = 0` in `combat/client_build.py`. Hulking Form keeps its 10%.

## Changed in the client, no score moves

* **Slow of the movement speed at the contact point** (0x1d8d340, 0x1d8df10). The jump of the slow to its goal now asks first whether the action is still going on: not ended or broken off (0x1c20a70, one
  function for every kind of action). A use that reaches its contact point is going on, so the movement score keeps its rule.
* **Doubled projectiles** (0x1d8d440). Two chances to fire twice the projectiles, one of dagger skills and one of merging skills. The old client counted the successes and multiplied by 1 + count; the new one keeps a yes or no and
  doubles once (read at 0x1d89c10). Only a skill that is both could have tripled. The merging chance sits on crossbows, so no skill can. The engine reads neither chance in a score.
* **Traps set off by a totem pulse** have a queue of their own, each still 0.2 s after the last (0x1ee1d10). The pulse score has only such traps, so it stays.
* The repeat chances of the two hands are gone, as is one aftershock rule of Molten Fissures. No reader used them.

## New content

Read by readers that were there: the cast speed, elemental damage, elemental resistance and exposure nodes of the new clusters, trap damage, trap cooldown and the arming time of traps (the trap score), the second half of the
Sorceress notable (all damage can Chill as well as Shock), the life, resistance, damage, armour, Spirit, block, cooldown and critical damage taken lines of the new uniques, bases and conqueror mods.
Coins are not an item slot of the engine. Their stats come in through `Build.extra_stats`; the coverage map leaves the whole coin mod domain out, as it did before.

Not covered yet, and named as such in a score:

| What | Why |
|---|---|
| Toxic Residue | the support sits on a skill that makes gas clouds; what it changes is the poison of other Projectiles that pass through them (0x279d910). No score joins two skills this way |
| Scattered Fragments | Projectile speed, its random spread and the distance of the fragments: the engine has no Projectile speed in a score |
| Coins other than Hulking Form and Pyromantic Pact | no coin slot |
| Two essence mods: Corrupted Blood on critical hits and on hits of Empowered Spells | no reader for that debuff from a mod |
| Unaffected by Poison; Glory on reaching maximum Rage; the corpse cloud of the conqueror boots | no reader |
| Winter's Bite: its base damage as Cold | an implicit no rule reads |
| New runes: blood ground of the bat idol, Life regeneration while sprinting, Minion leech and its share for the player | no reader |
| Nodes: Echoed Spell area, cast speed per Spell Echoed Recently, damage luck of traps set off from Stealth, Mana cost efficiency on Low Mana, the movement penalty of Lightning Skills in use | no reader, or a count the caller has to give |

## Moving the pins

Nothing here runs by itself. Order, in a clean worktree, with `$OLD`, `$NEW` (client copies, never the Steam folder) and `$TOOLS`:

@@SWITCH@@
