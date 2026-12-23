# Damage over time taken by the player (#392, opt-in)

Parent #80. `ClientScorer.score_dot_taken(build, enemy, scenario)` reports the survival of a build under damage over time. `score()`, every
pinned digest and the rule id stay as they were; the result carries the rule id `<rule>+dot-taken`. Code: `combat/dot_taken.py` (model),
`evaluation/dot_taken_score.py` (scorer path). Evidence: `docs/evidence/DOT-TAKEN/`. Tests: `tests/unit/test_dot_taken.py`.

## Inputs

* Declared (`combat.dot_taken.Source`): kind (bleeding, poison, ignite, burning_ground, caustic_ground, skill, other), type, amount per second
  before the character's defences, nonlethal or not, duration of one application, seconds between applications.
* Declared (`Scenario`): conditions in the client's wording ("while Sprinting"), counts ("per Endurance Charge"), buff skills held.
* Read from the build: what it does to itself (degeneration, Energy Shield and Mana lost, chaos damage per Endurance Charge, the loss of a listed
  buff skill) and every stat of `VOCAB`.
* Reused, not computed again: resistances, maximum resistances, physical reduction and pools (`combat.defences`), increased and more damage taken
  (`combat.defence_taken`, with `defence_stats=True`), recovery (`combat.leech`, with `leech=`) and the hit timeline (`leech.survives`, which got an
  optional `between` step for what flows between two hits).

## Rules of the client (Steam build 27491293, addresses are RVAs)

Amounts are whole numbers per minute. "Rounded" is half away from zero. No percent factor goes below 0.

| Rule | Function |
|---|---|
| Taken per type = amount x (100 - resistance) x (100 - reduction) x (100 + increased) x (final, in permyriad), then rounded, at least 0 | physical 0x26eef60, fire 0x26efed0, lightning 0x26f2860, chaos 0x26f3ce0 |
| Physical uses additional physical damage reduction (at least 0). Armour and resistance play no part | 0x26eef60 |
| Elemental reduction against damage over time = half of the chaos resistance, truncated, at least 0, with the stat for it | 0x273b750 |
| Lethal fire and cold subtract that reduction, nonlethal fire and cold add it. Nonlethal lightning has none | 0x26f0800 and 0x26f0fc0, 0x26f1cd0 and 0x26f2490, 0x26f39d0 |
| Resistance is capped at the maximum and, for the elements, at -200 from below | 0x271fd50, 0x27237e0 |
| Increased damage taken over time adds to increased damage taken; final values multiply | 0x2772a60, 0x2774220, 0x27765c0, 0x2772080 |
| Damage taken as another type moves first. A type keeps 100 minus its shares (0 to 100), each target gains its share, then rounded. "From Hits" stats play no part | 0x26e8d90, 0x26e9c90 |
| Share that goes around Energy Shield: 100 with Black Doubt's stat, else 0 with either "cannot bypass" body armour stat, else the sum, 0 to 100 | 0x2791e60, 0x2792190 |
| Bleeding and Poison go around Energy Shield, unless one of those two body armour stats is worn | 0x26e60d0, 0x26e5a80, 0x27004b0, 0x2700700 |
| Bleeding taken as fire keeps its way around Energy Shield | 0x26e6d30 |
| Chaos aimed at Energy Shield costs it double; with the stat against it, it counts as the rest | 0x26ff010, 0x2700930, 0x21eb450 |
| Mana before Life: the share (0 to 100; all with Mind Over Matter) is taken from both parts, rounded | 0x2780800, 0x26f94a0 |
| What Energy Shield cannot hold goes on to Mana and Life; what Mana cannot hold goes on to Life | 0x21eb450, 0x21ebba0 |
| Any loss of Energy Shield restarts the recharge delay, and so does damage aimed at an empty Energy Shield. What goes around it does not | 0x21ed6b0, 0x21ed780, 0x21eb450 |
| Nonlethal damage stops at 1 Life | 0x21eb250 |
| Life lost per minute is not damage: no mitigation, straight to Life, percent of the maximum truncated. It can kill | 0x27bf240 |
| Mana and Energy Shield lost: percent of the maximum, rounded | 0x27c8dd0, 0x27d9650 |
| Chaos damage per Endurance Charge is damage and is mitigated | 0x26e7a40 |
| Duration on you: Bleeding and Poison add their stat to the one for all ailments; Ignite adds its reductions and takes off the increase | 0x278a050, 0x278af60, 0x2753250, 0x2752780 |
| Poison taken as fire, cold or lightning uses the same factors as other damage of that type | 0x26f5c30, 0x26f6010, 0x26f6440, 0x26f6820, 0x26f6c60 |
| Chaos damage is applied to Energy Shield before the other damage | 0x21ecad0 |
| Chaos Inoculation: immune to chaos damage and to Bleeding | 0x27249a0, 0x274e8b0 |
| Unaffected by Ignite when maximum Life and Mana differ by at most 500 (with the stat) | 0x274f7e0 |

The sign of the nonlethal rule looks like a slip in the client. It is followed because the client is the reference. It matters only with
`additional_elemental_damage_reduction_as_half_of_chaos_resistance`, which no mod or node of the coverage collection carries. With chaos resistance 75
a lethal fire amount is multiplied by 0.63 and a nonlethal one by 1.37.

## Model choices

1. The declared amount is what the source deals before the character's defences and before "magnitude on you". Magnitude of Ignite on you
   multiplies it. The executable computes that sum (0x27debd0) and nothing in it uses the result, so where it applies is a choice.
2. Duration = declared x (100 + duration on you) / 100 / ((100 + faster expiry) / 100). The client has both sums (expiry: 0x27bc580); the
   division is the engine's reading of "expire faster". Faster expiry shortens every declared source with a duration.
3. A renewed source is on for its duration after each application, and the pools follow each burst and pause. A new application renews the
   source and does not add to it. The first is at the start of the window. The pattern goes
   on until the last hit of the timeline has landed, which can be after the window.
   Each application is avoided on its own with the chance to avoid. The pools then follow the chance that one is there at that moment (one
   application: 1 less the chance; n that overlap: 1 less the chance to the power n). This is an expectation, not a worst case:
   `without_hits["if_none_avoided"]` tells how it ends when nothing is avoided.
4. An immunity and "unaffected" both make the source 0.
5. Heartstopper: 50 percent less in the first second, 50 percent more after it (KeywordPopups `Heartstopper`; the 1.5 is also in 0x2772080). By
   its text the second runs from the moment damage over time starts to be taken. It is read as: from none to some, so each burst after a pause
   starts it again, and a source that joins others does not. The executable only reads the buff that gives the 50 percent less, and its name is
   not in the executable, so when it is given is a choice.
6. The final values are rounded to whole percent once, where the client rounds at each step. Two or more final values on one type can differ by
   one percent.
7. Factors are exact fractions, where the client uses single precision. An amount that lands on a half can round the other way.
8. The pools move continuously, not per tick, with the average recovery of the community score.
9. `sustained`: Life lasts for good from full pools, every burst and the sources that end included. The pattern is followed round by round until
   death or until a round leaves the pools as it found them. Nonlethal damage never fails it. None when the pattern repeats too late to follow
   (intervals without a short common multiple).
10. The character's level scaling of damage taken from enemies (0x27c2620) is 0 for a player and left out.

## More of a helpful stat

Random cases with each defence, pool, recovery, avoidance and duration stat raised by a step: the survival never falls, with two exceptions.
Less damage around Energy Shield, or more taken from Mana before Life, can shorten the survival. Example: 1000 damage per
second, Life 1000, regeneration 500, the other pool 1000. Mana before Life 50 to 90 percent: 4.00 to 3.11 s. Around Energy Shield 50 to 0
percent: 4.00 to 3.00 s. The causes:

* Life or Mana is full longer, and what it regenerates meanwhile is wasted.
* Regenerated Energy Shield goes to chaos damage first, at half value.

Both follow from the client's rules. Without any recovery what is left is under 0.1 percent (rounding to whole amounts per minute).

A condition, count or stat of a `Scenario` that the model does not read is refused, and so is a buff skill with two levels. A count is taken as
declared: a maximum (Endurance Charges) is not checked.

## Open

* `energy_shield_recharge_not_delayed_by_damage`: no mod or node carries it, only buffs. Not read.

* Runic Ward: fatal damage over time goes to it (0x21eb6e0). The survival has no Ward pool.
* Duration of Ignite on you: the shield, rare abyss jewel, Fortification and "as all elemental ailments" terms of 0x2752780 are not read. No mod or
  node carries them.
* Corrupted Blood (`virtual_corrupted_blood_X_per_minute`, 0x27c7f70, and its loss and removal stats): a mechanic of its own.
* Damage taken that alternates every 5 seconds between Hits and damage over time (`has_trickster_alternating_damage_taken_+%_final`,
  `has_alternating_damage_taken_+%_final`): the phase at the start is not known.
* Mods named `ChaosDegenerationAura*` and `LightningDegenAura*`: they put an aura on the field (their mod rows name a buff template with a radius),
  and whether the wearer stands in it is not settled. They are not read. Declare the damage as a source.
* Energy Shield lost by the Covenant of Ktash and Ward lost in Leylines: no snapshot holds the first skill, the second needs a Ward pool.
* Hits: a share that goes around Energy Shield is not read, and they take Mana before Life only with Mind Over Matter. The four Mana before Life
  stats are read for damage over time and claimed by the model of the hits (#398). Pools that another opt-in stretched for hits (#406) are not
  used: this model takes the real Life and Energy Shield.
* Recoup, Guard and recovery with a condition: only the rates of the recovery model are used. #398 has a timeline with them.
* The stats of soul cores and runes are not in `ClientScorer.raw_stats`, so the Life lost while sprinting of a soul core is not read.
* `from_client(defence_stats=True)` refuses on a live client: the constants inside the class base snapshot are captured without the defence values
  and then differ. Increased and more damage taken therefore need a scorer built by hand.
