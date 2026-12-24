# Rules that differ between client builds (#388)

Steam build 27491293 (old) and 27615557 (new), `PathOfExileSteam.exe`, static reading only. Addresses here are of the new build. The addresses in every other spec are of the old
one; `docs/evidence/CLIENT-DIFF-388/addresses-27491293-27615557.csv` gives the new address of each and says whether its rule changed. Rules that are not listed here are the same in both builds.

One engine scores both. A rule either hangs on a stat that only the new client has, or asks `combat/client_build.is_new` for the build of the snapshot it reads
(`sources.steam_build`; none counts as the old client). Nothing is an option. Tests: `tests/unit/test_client_build.py`.

## Rules

| Rule | Function | Tied to | Code |
|---|---|---|---|
| Every Attack gains 1% of all damage as extra Physical, 10% instead with Hulking Form (**inferred**, see below) | 0x2674060 | build | `damage_matrix._physical_worked_out` |
| Hulking Form: 7% increased maximum Life | 0x265a020 | stat | `coins.life_rows` |
| Hulking Form: 10% increased area of effect of Attacks | 0x2748f60 | stat | `coins.area_rows` |
| Spells that are not channelled gain a percent of all damage as extra Fire per whole 100 current Mana. The caller states the count; `score_uptime` takes it at full Mana and says so | 0x26744c0, 0x2835690 | stat | `damage_conversion.FIRE_PER_MANA` |
| The same Spells cost a percent of maximum Mana more, rounded half away from zero. It joins the base cost before the supports' multiplier, as every flat Mana cost does (Archmage's too) | 0x27e33a0, 0x27e3be0 | stat | `coins.mana_cost`, `TimedBinding.plus_base` |
| Effective Rage = trunc(Rage x max(0, (increases x more + 100) / 100) x max(0, (100 + F) / 100)). F, the Martial Artist's factor, is new | 0x27d2490 | stat | `rage.effective` |
| The stored uses of a cooldown can be 0, where the old client gave at least 1. A skill with a cooldown and no use cannot start, so the score is refused | 0x27a84b0, 0x22bb1f0, 0x22bb170 | build | `client_build.stored_uses` |
| A thrown trap that has rearmed goes off at once: no tick, and no wait for the 0.2 s after the player's last trap. A trap's first trigger still waits (see below) | 0x1ee2e50, 0x1ee1d10 | build | `deployables.deployed` |
| Multi Trap: its new damage factor, and one stored use less | | stat | `deployables` |
| The skill stolen from a Kalguuran reserves only the additional reservation. The old client reserved nothing for it | 0x27e5a20, 0x277e120 | build | `spirit.reserve` |
| Companion limit: 100 also with the Packleader Buff. The rest is as in the old client (0x27b2d80): 100 with unlimited companions, else 2 with the keystone or the stat for two, else 1. The engine did not have the limit before and applies it to both builds | 0x27c7300 | build (the Packleader Buff) | `minions.companion_limit` |
| Packs of wolves, hyenas and werewolves are out of that limit. In the old client each pack takes one place and its companions are added to the limit (0x2821cf0), so a pack never goes above it by itself. The score takes one companion skill at a time, so it leaves the packs out on both builds | 0x27c7300 | | `minion_score.PACKS` |
| `keystone_feral` lets a skill whose requirement row lists Talisman be used with any attack weapon. The old client took any class in the hand. The engine has no score for such a hand; the rule decides only between "not covered yet" and "not possible in the game", on both builds | 0x22b64d0 | | `weapon_needs.lifted` |
| Cyclone and Arctic Cyclone have no end animation: the action finishes when the channel stops. Not a new rule, both clients play an end only if the animation names one, but these two no longer do | 0x1d8ac90, 0x1d8a9f0 | data (`Animation.AnimationEnd`) | `repeats.end_us` |

Traps in numbers: on the new data Multi Trap scores 0.8 times what the old rules gave there. Cluster Trap and Null Trap hold one use, so Multi Trap leaves them none and
the score is refused. The other 38 rows of the check do not move.

## Which traps go off at once after a rearm

Every thrown trap, so the rule has no condition beside the build. Two places clear the wait:

* 0x1ee2e50 gives a trap its place in the queue of the player. For a skill that throws a trap and a trigger that is not a totem pulse it asks for the number of rearms (0x1ee31f9) and with one or more sets the wait to 0
  (0x1ee3202). No other flag is asked.
* 0x1ee1d10 clears a wait that is left, at the rearm (0x1ee2221), only with a flag in the trap's settings. The flag is 0 by default (0x1ca5330) and the setup of thrown traps sets it without a condition (0x1ca4f00, the one
  setup that reads the trap duration, the arming time and the detonation radius). Hazards and mines have other setups, which leave it at 0; the engine does not score them as traps.

A trap set off by a totem pulse keeps a wait (kind 2, 0x1ee316f): its own queue, 6 ticks apart, like the queue of all other triggers.

## The 1% as Physical is inferred

* The code adds 10 when the character has Hulking Form and 1 when not, to the sum of the stats that give all damage as extra Physical. It is a plain addition, and none of the readers of the
  result takes the 1 away.
* The function runs when one of its inputs changes. `skill_is_attack` is an input, so it runs for every Attack. With no input that is not 0 it does not run: a Spell without a Life cost and without such a stat keeps 0. A Spell
  that costs Life gets the 1% only when the caller declares "for Spells which cost Life".
* The client's keyword text only knows the 10%. A guess: 1 is a slip for 0. What the server does was not seen.
* The same function serves monsters and minions. The engine applies it to the character's own hits only, and only where the damage matrix is on (the standard mode).
* Size: at skill level 20 and with a plain weapon it moves 166 of 467 scored cases (skill, stat set and weapon class; 404 are Attacks) in the standard mode, +0.8% in the mean of all, +2.1% of those that move and at most
  +14.3% (Incendiary Shot). The large ones are tiny hits of a bare build, where one end of the range is rounded up by 1.
* To take it out: `UNSTATED_PHYSICAL = 0` in `combat/client_build.py`. Hulking Form keeps its 10%.

## Changed in the client, no score moves

* **Slow of the movement speed at the contact point** (0x1d8d340, 0x1d8df10). The jump of the slow to its goal now asks first whether the action is still going on: not ended or broken off (0x1c20a70, one
  function for every kind of action). A use that reaches its contact point is going on, so the movement score keeps its rule.
* **Doubled projectiles** (0x1d8d440). Two chances to fire twice the projectiles, one of dagger skills and one of merging skills. The old client counted the successes and multiplied by 1 + count; the new one keeps a yes or no and
  doubles once (read at 0x1d89c10). Only a skill that is both could have tripled. The merging chance sits on crossbows, so no skill can. The engine reads neither chance in a score.
* **Traps set off by a totem pulse** have a queue of their own, each still 0.2 s after the last (0x1ee1d10). The pulse score has only such traps, so it stays.
* The repeat chances of the two hands are gone, as is one aftershock rule of Molten Fissures. No reader used them.
* **Cyclone's half end.** The new client has an animation `CycloneEndHalf` and two timeline entries for it. No function that starts a phase and none of Cyclone's own names it, and no table does. Cyclone's
  release goes to the function every channel uses (0x1d36e50, 0x1d8a9f0), which finds no end. The loop still has one contact and no start; Arctic Cyclone's timeline is the same file.

## Large changes in the data

No rule, but they move a score more than any rule does. The hit of a plain build at skill level 20, standard mode, without the 1%:

| Skill | Damage multiplier | Hit |
|---|---|---|
| Cyclone | 56% to 72% (31% more at most, at other levels) | +23.1%; +28.5% damage per second, as its end no longer takes time |
| Readied sword slash of Sand (stat set 4 of the basic sword attacks) | 78% to 91%; at level 40 207% to 329% | +16.7% with a two hand sword, +8.3% with a one hand sword |
| Worldcutter | 290% to 333% | +14.9% |
| Fire Trap | 398% to 449%; the same at level 1, +37.6% at level 40 | +11.7% |

Changed as much and not in this list, as the plain build does not score them: the backstab of Shadow Extraction (281% to 374%) and Queen's Procession (78% to 65%).

A sample of the new modifiers, each on a plain Boneshatter build: 7% maximum Life 1126 to 1205; 3% Life regeneration outlasts the fight that killed the build; 20 Spirit; 40% Chaos Resistance; 25% gained as Chaos +25.5%
and 20% gained as Physical +19.6% (the 1% is already there); 20% more Evasion of the hand wraps 7 to 8, cut to a whole number; the halved Rage effect gives half of the damage Rage gave (+7.05 to +3.52 per second); losing
all Rage at the maximum lowers it further (+2.35).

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
| Conqueror modifiers worn by id (74, were 70) | the gear list holds the item domain only, for both builds. The coverage map counts their stats by the readers those have |
| New runes: blood ground of the bat idol, Life regeneration while sprinting, Minion leech and its share for the player | no reader |
| Nodes: Echoed Spell area, cast speed per Spell Echoed Recently, damage luck of traps set off from Stealth, Mana cost efficiency on Low Mana, the movement penalty of Lightning Skills in use | no reader, or a count the caller has to give |

## Effect on the reference scenarios

`scripts/check_client_score.py`, 45 scored scenarios, records digests:

| Scorer | Build 27491293 | Build 27615557 |
|---|---|---|
| minimal | `cdcf70147649...`, 28 ranked | the same |
| standard | `060bd738cb2f...`, 27 ranked | `40c6a71005bf...`, 27 ranked |

Three scenarios move, all by the 1% as Physical: one rounded end of the Physical hit goes up by 1. Without that rule the new data gives the old digest, so no changed value of the client moves a scenario.
The digest also covers the verdict of each scenario; these three have a declared cause now (`check_client_score.py`).

| Scenario | Physical hit | DPS |
|---|---|---|
| `ice_shot_elemental_nodes` | 2 to 4, now 2 to 5 | +1.8% |
| `flail_melee` | 19 to 34, now 20 to 34 | +2.6% |
| `bow_shot_class` | 19 to 39, now 20 to 39 | +3.0% |

The hits of these scenarios are small, so 1% rounds away in the 14 other Attacks. A large hit gains about 1% before the enemy's Armour.

## Effect on the coverage map

| | Build 27491293 | Build 27615557 |
|---|---|---|
| Units | 28867 | 28979 |
| Modeled | 12294 (42.59%) | 12332 (42.55%) |
| Declared | 1372 | 1372 |
| Partial | 4504 | 4514 |
| Missing | 9390 | 9450 |

No unit that both builds have, of a modifier or a passive, changes between modeled and not modeled. The rest is new, removed or renumbered content: 112 units more, 38 more of them modeled. The share falls because the new content is modeled less often (34%) than the old.

* Skills, modeled 778 to 777: Cobra Lash lost its line for endless poison stacks. The line it got instead (more chains after the first poisoned target) has no reader.
* Supports, 389 to 390: Multi Trap has its own damage factor and an added use, and no longer the factor of Cluster Trap.
* The conqueror boots' corpse cloud: its modifier now has a second line, so the rule for a modifier that only grants a skill no longer holds. Missing, was without a combat number.

The stat classification was read again on the new executable. One art variation (electrocute) has a new calculation, and the werewolf visuals choose a hit effect: both without a combat number. The other verdicts hold.

## Moving the pins

`scripts/switch_client_build.py` did it for build 27615557 and does it again after a join that brings a new pin. What the next build needs:

* `switch_client_build.py`: measures the captures, writes the pins and snapshots, moves the addresses in a script, and runs a check on the old copy under the new pins (`run`).
* `client_build_captures.py`: the list of captures, and the comparison of two copies. `renew` runs it before it writes: rows of each table and the changed, added and removed keys. It writes nothing when a table is gone,
  empty or has lost more than a fifth of its rows, or when a reader refuses, until `--accept NAME` names that capture. None did for this build. Only the top tables of a snapshot are judged; a list inside a row that goes empty shows in the counts and
  keys only.
* `client_build_functions.py`: pairs the functions of two executables by content and says which changed. Its output stays outside the repository.
* `client_build_addresses.py`: writes the address table from those pairs and from `read-27491293-27615557.csv`, the verdict and reason for each function read by hand. It stops at a changed function without a verdict.

Client copies by path, never the Steam folder:

```
python scripts/switch_client_build.py measure "$OLD" "$NEW" "$TOOLS" pins.json     # every capture on both copies
python scripts/switch_client_build.py renew "$OLD" "$NEW" "$TOOLS" pins.json --write      # pins in the code, snapshots under docs/evidence that code opens
python scripts/check_gem_levels.py --install "$NEW" --tools "$TOOLS" --json docs/evidence/GEM-LEVELS/reach.json
python scripts/check_minion_links_pob.py --pob2-mcp <pob2-mcp> --pob-root <PoB 0.26.0> --out docs/evidence/MINIONS/varieties.json
python scripts/switch_client_build.py run pins.json scripts/check_client_score.py --mode standard --install "$OLD" --tools "$TOOLS"      # the old digest
<python with pefile and capstone> scripts/client_build_functions.py decode <exe> <out.pickle>      # once for each executable, then match (see its help)
python scripts/client_build_addresses.py pairs.sqlite --cited
```

Last, after the final join with main, the records a default command reads:

```
PINS=$(python -c "import json,sys; print(*(f'--pin {k.split(chr(47))[1]}={n}' for k, (o, n) in json.load(open(sys.argv[1])).items() if k.startswith('deployables:captures/')))" pins.json)
python scripts/deployables_socketed_survey.py --install "$NEW" --tools "$TOOLS" $PINS --json docs/evidence/DEPLOYABLES/socketed.json      # before the coverage map, which reads it
python scripts/refused_skills.py --install "$NEW" --tools "$TOOLS" --json docs/evidence/OPEN-SKILLS/census.json
python scripts/check_moving_skills.py --install "$NEW" --tools "$TOOLS" --json docs/evidence/OPEN-SKILLS/moving.json                      # after the census
python scripts/check_second_options.py --install "$NEW" --tools "$TOOLS" --json docs/evidence/STANDARD-MODE/units.json                  # a unit test compares its pins; before the coverage map
python scripts/switch_client_build.py readdress scripts/stat_status_build.py scripts/stat_status_scan.py scripts/stat_status_walk.py
python scripts/stat_status_build.py --list > ids.txt
<python with pefile and capstone> scripts/stat_status_scan.py --stats-file ids.txt --dump <dump of the new build> --exe <new executable> --json scan.json
python scripts/stat_status_build.py --scan scan.json --dump <dump of the new build>
python scripts/coverage_map.py --install "$NEW" --tools "$TOOLS" --cache <dir> --json docs/evidence/COVERAGE-MAP/coverage-map.json --md docs/evidence/COVERAGE-MAP/coverage-map.md
```

By hand, where the scripts stop: `stat_status_walk.py` fails on a derived stat or a reader without a verdict (this time the electrocute art variation, two entries), and its `LINK` is the calculation that returns 0.
For `open.json`, scan the stats of the four families too and give `stat_status_build.py` the collection of the coverage map (`--collection <dir>/collection.json`).
A renewed pin says nothing about a rule: read the keys `renew` prints. Cyclone's missing end was found that way.

What stays on the old build: every other record under docs/evidence, with its build number; the P09 workloads, a frozen benchmark whose suite holds their hashes; `client_executable.BUILD`, which names the build of the addresses beside it.
