# Refused skills and weapon bases (#391): evidence

Spec: `docs/specs/open-skills.md`. First part (#410) on c1b84d25, second part on efd3a536 and 0087fc16, third part on fc50f967, Steam build 27491293. From the repository root, `PYTHONPATH` = `pob2-optimizer` and `scripts`:

```powershell
python scripts/refused_skills.py --install $game --tools $tools --json docs/evidence/OPEN-SKILLS/census.json
python scripts/check_moving_skills.py --install $game --tools $tools --json docs/evidence/OPEN-SKILLS/moving.json   # after the census
python scripts/open_skill_groups.py --before <an older census.json> --cache <directory with collection.json>
```

`census.json` holds client ids and the reasons as the code raises them. `before` is the default, `after` adds the `open_skills` snapshot; `as before`
means equal. Method: a level 90 character without items other than the weapon, gem level 20 (or the highest below), a bare enemy, every stat set, every
weapon class the skill can use with the plainest base of the class. A skill that needs two weapons wears a pair, a skill that consumes charges gets none, or the
Frenzy Charges it needs. A skill counts as scored when any stat set scores with any class.

## Counts

| | Total | Default | #410 | #422 | #432 | Now |
|---|---|---|---|---|---|---|
| Skills a player can get (non-support gem effects) | 895 | 149 | 161 | 155 | 180 | 180 |
| Stat sets that score | | 196 | 221 | 156 | 191 | 195 |
| Weapon bases | 456 | 191 | 244 | 298 | 298 | 298 |
| of which spears | 37 | 0 | 33 | 33 | 33 | 33 |
| of which one-handed swords | 27 | 1 | 21 | 21 | 21 | 21 |
| of which crossbows | 38 | 0 | 0 | 23 | 23 | 23 |
| of which Talismans | 31 | 0 | 0 | 31 | 31 | 31 |

70 of the 965 effects are left out: the client marks every gem that holds them unused or as a playtest gem, no uncut gem makes one and nothing grants them (rule of
`gem_reach_facts.py`, #373; `out` in the census). BladeNova, KnifeFlip, FlameSlice, BearLandslide, SpearWindVortex and ViridisWrath are among them.

The default column has one more skill than before: Flicker Strike, now scored with a declared count of 0 Power Charges.

The snapshot opens 63 skills.

**It also refuses 32 skills (77 stat sets) that the default takes** (`refused_only_when_opened`). It checks every skill for what its use needs and for
hits the tables leave open. By the first reason:

| Why | Skills |
|---|---|
| a state of the enemy, or something of another skill: can be culled (3), took enough damage (2), cursed, has an Ailment, Impales, a Minion (2), arrows of other skills | 11 |
| it hits only in answer to an enemy's hit: the parries and Redirection | 5 |
| the first stat set deals no damage and no table says when the other hits: Frozen Locus, Galvanic Field, Sandblast, Tempest Bell, Fungal Terrain | 5 |
| Glory: Hammer of the Gods, Hammer of Ngamahu, Rain of Steel | 3 |
| hits again after an interval: Ball Lightning, Orb of Storms, Thunderstorm | 3 |
| a corpse: Corpse Cloud, Detonate Dead, Volatile Dead | 3 |
| crystals that must be damaged or pushed: Frost Wall | 1 |
| a use as long as an animation: FangsOfAgnarDivide | 1 |

39 of the 77 stat sets belong to these skills. The other 38 are later sets of skills that still score with another set.

Ranked on this bare build: 191 bases by default, 267 now. Every base that is ranked by default stays ranked (`bases_no_longer_ranked` is empty). The 31
bases that score without a rank have one unread implicit, and with no other modifier worn that one unit puts the coverage at 0. Among spears and swords:

| Implicit stat | Bases |
|---|---|
| `base_damage_%_deflected` | 2 spears |
| `leech_%_blood_loss_of_target_on_kill` | 1 spear |
| `local_readied_stance_movement_speed_penalty_+%_final` | 2 one-handed swords |
| `base_item_found_rarity_+%` | 1 one-handed sword |

4 spears stay refused because their implicit adds hits that are not read: 2 with the ancestral boost of Strikes, 2 with the repeated Final Strike.

`before` already has the default refusal of stat sets that deal no damage, see below.

## Reasons, ranked by the skills they block

A skill counts once for each reason that any of its stat sets and weapon classes gives (`blocked_by`). A reason hides the later ones, so opening one
raises another: the special timing and "not settled" rows were behind the cost and the weapon.

| Reason | Default | With `open_skills` |
|---|---|---|
| no direct hit tag | 339 | 339 |
| missing weapon or unsupported requirement | 194 | 121 |
| missing payment components | 51 | 0 |
| skill damage conversion refused | 46 | 33 |
| the stat set deals no damage | 45 | 49 |
| weapon base: no stats | 40 | 0 |
| no resolved spell damage | 38 | 35 |
| stat set part: no damage evidence | 23 | 3 |
| unsupported cost type, unit or amount | 10 | 8 |
| requires a manual gem without special timing or activation rules | 9 | 51 |
| stat set part: invalid damage stats | 9 | 9 |
| the skill consumes charges | 7 | 1 |
| weapon or skill needs additional damage rules | 5 | 8 |
| unresolved spell multiplier | 3 | 3 |
| stat set part: no stat level | 3 | 2 |
| unresolved primary stat level | 3 | 3 |
| unsupported cooldown profile | 3 | 0 |
| channel duration is unresolved | 2 | 2 |
| stat set part ignores damage stats | 2 | 5 |
| skill is not settled | 0 | 121 |
| the client tables do not say which weapons this attack needs and hits with | 0 | 2 |
| the stat set deals no hit damage | 0 | 4 |

The 40 skills of the second part by the first reason that refused them in #410: the weapon 23 (15 crossbow, 8 Talisman), charges 11, cooldown group 3, a
stat that only looks like a conversion 2, no cost 1. Five skills of #410 are refused now: ElementalSundering and Spearfield (later sets only),
PrimalStrikes (combo, scored since the third part), SpearOfSolaris (Glory), SpearWindVortex (unused gem).

An ammunition skill has no damage of its own: its shot carries the bolts.

Refused bases now: 87 an unknown implicit stat, 41 an unmodeled hit modifier, 22 a class the hit does not take (TrapTool), 4 a crit modifier, 2 a base
without damage, 1 several damage conversions, 1 fishing rod (no skill can use it).

## What a group of refused skills blocks

Skills that are not persistent and that were refused with the snapshot of #422, by the first reason. "Units that move": the coverage units that would change their
status if the snapshot took the group and nothing else. "Closer": partial units that would count more skills, then how many more they count together, which ranks
the groups. All computed from the recorded evidence (`scripts/open_skill_groups.py`). An upper bound for the skills without a hit, whose movement stats are taken as if they had a score. Gem level units are not simulated.

| Reason | Refused before | Refused now | Units that move | Units closer | Skills counted more, over all units | Units that then count all |
|---|---|---|---|---|---|---|
| no direct hit tag | 186 | 186 | 41 | 430 | 36522 | 0 |
| missing weapon or unsupported requirement | 133 | 125 | 19 | 505 | 12686 | 0 |
| skill damage conversion refused | 22 | 20 | 24 | 526 | 8044 | 0 |
| the stat set deals no damage | 36 | 36 | 0 | 507 | 6266 | 0 |
| a channelled skill: the hits and the time of one use are not traced | 15 | 15 | 2 | 525 | 4690 | 0 |
| no resolved spell damage | 30 | 30 | 3 | 431 | 2362 | 0 |
| unsupported cost type, unit or amount | 7 | 7 | 0 | 514 | 2129 | 0 |
| it hits only in answer to an enemy's hit | 9 | 9 | 0 | 484 | 1936 | 0 |
| requires a manual gem without special timing or activation rules | 47 | 47 | 0 | 506 | 1915 | 0 |
| it needs a corpse | 7 | 7 | 1 | 507 | 1720 | 0 |
| it can be used only in a state that is not declared (Glory, Combo or charges) | 6 | 6 | 3 | 480 | 914 | 0 |
| channel duration is unresolved | 2 | 2 | 0 | 526 | 891 | 0 |
| the steps of its combo use different stat sets | 7 | 0 | 18 | 445 | 890 | 0 |
| the client tables do not say which weapons this attack needs and hits with | 2 | 2 | 0 | 445 | 890 | 0 |
| the skill consumes charges | 3 | 1 | 0 | 528 | 887 | 0 |
| it hits again after an interval while it lasts | 13 | 11 | 7 | 502 | 730 | 9 |
| the stat set deals no hit damage | 3 | 3 | 3 | 461 | 463 | 0 |
| it lasts as long as it travels, and how often it hits is not traced | 1 | 1 | 1 | 447 | 447 | 0 |
| it needs two weapons (Build.hands) | 5 | 1 | 0 | 445 | 445 | 0 |
| the hits its charges add are not traced | 1 | 1 | 1 | 440 | 440 | 0 |
| it needs Bloodstone Lances on the enemy | 1 | 1 | 0 | 84 | 84 | 0 |
| it hits only an enemy with an Ailment it consumes | 1 | 1 | 0 | 29 | 29 | 0 |
| it needs Impales on enemies | 1 | 1 | 0 | 29 | 29 | 0 |
| its crystals explode only when they are damaged or pushed | 1 | 1 | 0 | 29 | 29 | 0 |
| its ammunition comes back bolt by bolt | 1 | 1 | 2 | 0 | 0 | 0 |
| it can be fired only while another skill lasts | 1 | 1 | 0 | 0 | 0 | 0 |
| it hits only a cursed enemy | 1 | 1 | 0 | 0 | 0 | 0 |
| it hits only an enemy that can be culled | 3 | 3 | 0 | 0 | 0 | 0 |
| it hits only once the enemy took enough damage | 2 | 2 | 0 | 0 | 0 | 0 |
| it needs a Minion | 1 | 1 | 0 | 0 | 0 | 0 |
| it needs a reviving Minion | 1 | 1 | 0 | 0 | 0 | 0 |
| it needs arrows or bolts of other skills | 1 | 1 | 0 | 0 | 0 | 0 |
| its use time is the length of an animation | 2 | 2 | 0 | 0 | 0 | 0 |
| unresolved primary stat level | 1 | 1 | 0 | 0 | 0 | 0 |
| unresolved spell multiplier | 3 | 3 | 0 | 0 | 0 | 0 |
| what this change opened | 25 | 0 | 45 | 490 | 6174 | 0 |
| all | 556 | 531 | 90 | 533 | 85018 | 26 |

Few units move because the snapshot is a second opt-in: a stat that needs it stays partial by the counting rule, even with every skill scored. What moves are the
stats of the skill itself.

### What the counts hold

"Scored for n of m" counts skills a stat can apply to. Left out of m, each by a client row (`left_out` in `docs/evidence/action-rules/real-score.json`):

| Left out | Skills | Of which counts | Client evidence |
|---|---|---|---|
| skills no player can get | 70 | all | every gem that holds it is marked unused or playtest, no uncut gem makes one, nothing grants it (#373) |
| ammunition skills | 18 | all kinds | client type CrossbowAmmoSkill: it loads the shot, which counts |
| skills with an empty cost list | 486 effects | cost stats | no cost type and no amount on any level |
| skills whose every stat set deals no damage | 239 effects | leech | `base_deal_no_damage` |

This removes scored skills too:

| Kind | Before, by default | Before, only opened | Now, by default | Now, only opened |
|---|---|---|---|---|
| skills with a cost | 147 of 514 | not counted | 139 of 375 | 46 |
| attacks | 95 of 302 | 34 | 88 of 239 | 48 |
| skills with action movement stats | 55 of 248 | 6 | 60 of 245 | 11 |

A gem counts by its main and by its additional effects. Reading the additional ones brought ChargedArcBolts back (the craftable Shock and Awe gem holds it) and left out
seven effects that only unused gems hold: MaelstromOfBladesTriggered, SupportTriggeredSavageSnare, TriggeredSupportFromTheGraveIceFragment, TriggeredSupportTotemicAegis,
TriggeredTitanicArrows, TriggeredViridisFang and ViridisWrathEntangle. None of the eight scores. Search: each of the seven is held by one gem, marked `[DNT` and without a crafting type, and
of the 156 client tables that refer to effects, gem effects, gems or items only the gem tables and the effects' own level rows name them or their gem.

A skill
another opt-in scores (totem, trap, minion, curse, mark, warcry) stays in m of the score that does not take it. TheFlawedEdict and DarkTempest have an unused mark in their text but not
on the gem: they stay.

A skill's own movement and use stats apply to that skill alone, so they no longer wait for the other skills. `moving.json` records which movement stats change
the route of their skill: 243 stats of 84 skills by default, and 57 of 19 skills that need the snapshot too and stay partial. A use stat counts when a scored
stat set, the shot of the ammunition or a step of the combo reads it (`use` and `steps` in the census); those of refused skills or sets are missing now. The bolts and the reload speed of an ammunition skill stay partial: the shot is
an additional effect of its gem, which only the links2 snapshots hold. The Frenzy Charge requirement stays partial too: it decides whether a skill can be used, not its score.

## Default scores to correct with engine/hit-rounding

The default is unchanged here. It gives a dps to:

- HammerOfTheGods and HammerOfNgamahu, which need Glory for each use. So do RainOfSteel and the second set of Sandblast. TempestBell needs Combo.
- The second sets of GasArrow and EtherealKnives, which the client shows without hit damage.
- The other skills of `refused_only_when_opened`, such as those that need a corpse.
- Solar Orb (302.27, 172.73 opened), Orb of Storms and Thunderstorm as one hit per cast, although a new cast replaces the object. A Spell Totem with Solar Orb too; opened, it is refused.
- `score_movement` takes the player to stand still during the cooldown of a skill that cannot be used while moving. Only the wait of a placed object is free here.
- The first step of a combo only (Ice Strike 38.32, Tempest Flurry 28.69), or a later step alone.
- Later sets of attacks without `UseSetAttackMulti` at their own value instead of the sum with the primary set: Charged Slash 2, Earthrend 2, the second sets
  of the basic sword attacks, ForgeHammer 3, HammerOfNgamahu 3, PerfectDraw 2, PerfectSquall 2 and 3, TriggeredShockingRift 2. Read in the executable, not checked in the game.

## Hand calculations

From the client rows with plain arithmetic, level 20, the plainest base of the class, a bare enemy. `dps = mean hit x crit x hit chance / time`. The engine gives
the same dps for each.

| Skill | Reason opened | Time of one use | dps |
|---|---|---|---|
| Charged Slash, two-handed sword | own attack speed +15% | 769 / 1.15 = 668.696 ms | 36.657 |
| Earthrend, two-handed sword | own attack speed +10% | 769 / 1.1 = 699.091 ms | 16.236 |
| Rolling Slam, first slam | later set of every use | 833 + 1000 = 1833 ms | 20.255 |
| Unearth | needs no corpse | 950 ms, a spell | 177.342 |
| Leap Slam | looks like a conversion | 833 + 650 + 500 (distance) = 1983 ms | 30.907 |
| Thunderous Leap | cooldown group | 625 + 1100 = 1725 ms | 19.131 |
| Tasalio's Charge | no cost | weapon time | 25.796 |
| Disengage | cooldown group | the cooldown of 1500 ms, 1518 ms in server ticks | 14.913 |
| Bear Maul | Talisman | weapon time | 41.108 |
| Furious Slam | Talisman | + 400 ms from the slower stance | 16.802 |
| Basic crossbow attack | crossbow | 625 + 800 / 7 bolts = 739.286 ms | 43.702 |
| Armour Piercing Bolts | crossbow | + 800 / 21 bolts | 43.865 |
| Siege Cascade | crossbow | + 1143 ms (one bolt, 30% less reload speed) | 6.548 |
| Spear Throw, no charge | Frenzy Charges | weapon time | 32.105 |
| Spear Throw, second set, 1 charge | Frenzy Charges | weapon time | 59.600 |
| Wind Serpent's Fury, 1 charge | Frenzy Charges | 625 / 0.4 = 1562.5 ms | 28.130 |
| Electrocuting Arrow | looks like a conversion | weapon time | 25.998 |
| Ice Strike | combo 1, 1, 2 | 510 + 510 + 1020 ms: 81.404 damage in 2.04 s | 39.905 |
| Tempest Flurry | combo 1, 1, 2, 3 | 510 + 510 + 784.6 + 927.3 ms: 91.124 damage in 2.732 s | 33.356 |
| Solar Orb | hits of a placed object | the 7th hit after 9.8 s, 7 hits of 241.82 | 172.729 |
| Batwing Brume | hits of a placed object, no cost | the 36th hit after 11.88 s, 2 storms, 36 hits of 8.507 | 51.555 |
| Explosive Grenade | grenade | the cooldown of 5000 ms | 15.672 |
| Wyvern Rend | optional charge | weapon time | 43.758 |
| Guillotine Drop | any martial weapon | the cooldown, 10032 ms in server ticks | 5.118 |

## Skills without a hit of their own

360 of the 965 have no Hit type (339 of those a player can get). `needs` in `census.json` says what each needs, `layers` which opt-in model of main takes it, and what that model leaves unread.
Only `Build.buffs` is run; for the other models it says that the skill is in their snapshot. `Build.buffs` with 0 rows means the skill is accepted
there and nothing of it reaches the score. No skill without a hit is closed here.

## Searches

In the stat index of the executable (`exe_stat_index.py` of #374): `stat <id>` for each id below, `stat lucky` and `stat ancestral_boost` for the key
words.

- The two display-only implicits have no stat, granted effect or `ModGrantedSkills` row in the client tables. The capture checks it on every run.
- `physical_damage_is_lucky`: in the client text, no reference found by id. The client counts lucky attack damage as extra rolls.
- `base_damage_%_deflected`, `repeat_last_step_of_combo_attack` and `leech_%_blood_loss_of_target_on_kill` are read in code that concerns
  deflection, the steps of a combo and recovery, not the damage of one hit.
- `local_weapon_implicit_strikes_are_ancestral_boosted_once_every_x_ms`: no reference by id, only its main and off hand aliases.

For the third part, in the stat index and by reading the functions named in the spec: `statset_index_for_*` (0x1c18430), `UseSetAttackMulti` (0x21cb160),
the pulse of Solar Orb (0x1eae030) and Batwing Brume (0x1f221c0), the target list of Twister (0x1fafb80), `main_channelling_action_sustains_every_ms` (0x27f95f0). Orb of
Storms: the interval and the limit were found, the start of the state that fires was not. The limits (`solar_orb_maximum_number_of_orbs` 0x27fa350,
`virtual_batstorm_maximum_number_of_storms_allowed` 0x27629c0) also add the limit stats of the character, which are listed and not counted. 0x1eade10 ends the oldest Solar Orb over the
limit (0x275d7c0 sums the limit stats by kind of skill). It counts the orbs of the actor the skill names, else of the caster; which one that is for a totem was not found.

## Stat sets that deal no damage

- 653 effects have a flagged set, 269 of them gem effects. Tables with `base_deal_no_damage`: `GrantedEffectStatSets.ImplicitStats` (643 rows) and
  `IgnoredStats` (40), `BuffDefinitions` (7 buffs of encounters and states such as the grace period), `CharacterPanelStats`, `MinionStats`. No constant,
  level row, quality stat, support or item mod has it.
- The default gave five of them a dps: the first sets of FrozenLocus, RollingSlam, Sandblast and TempestBell, and the only set of Nightmare. It now
  refuses them. No other stat set of the census changed.
- The other inputs of `deal_no_damage` are on no gem effect. `base_deal_no_spell_damage` is on FeastOfFlesh, which has no Hit type.
  Item mods that stop damage (all spells, critical or non-critical strikes, non-elemental damage, all but one weapon) are not read by the hit: they stay
  unread units of the coverage.

## Always hits

33 gem skill parts have `global_always_hit`. The default scores 13 of them, the opt-in 9 (`always_hit` in `census.json`). The block score reads
the stat for the scored skill, the triggered, minion and Dreamer's Wrath scores for their own hits. `score()` uses the accuracy. No gem effect has `base_skill_cannot_be_avoided_by_dodge_roll_or_evaded_or_blocked`.

## Open

- 340 skills without a hit of their own, and the attacks without a weapon requirement.
- Shields, unarmed attacks, traps, the hits of two weapons for an opened skill.
- Hailstorm Rounds and Plasma Blast (a bolt or a reload of their own), Weaver's Trap and Poison Trap, Eviscerate, Slicing Winds, Eye of Winter: timing or hits not traced.
- Channelled skills, repeated hits and later stat sets (121 skills with a "not settled" part).
- Later sets that hit after every use. What is missing:
  - Earthquake, aftershock: how many of the 4 quakes a steady use keeps until the 4 s are over.
  - Phantasmal Arrow, explosion: whether the arrow is still there after its 1.5 s when the next one is fired.
  - Stormcaller Arrow, bolt: the same, and whether the bolt hits the target the arrow is in.
  - Toxic Growth, burst: when a pustule bursts (15 s, or earlier by what), and how many of the 4 hit one target.
  - Rolling Slam, second slam: its damage stat against Heavy Stunned enemies is refused as a conversion.
- Costs in Life, Ward and Rage, and spells without resolved damage.
- 15 crossbow bases with an implicit that is not read.

## Channels and repeated hits (standard mode)

Rules and sources: `docs/specs/open-skills.md`, "Channels and repeated hits". The census above has no `repeats` snapshot, so these skills keep their old
reasons there. Standard scorer, Steam build 27491293, level 90 without other items, gem level 20, plainest base, bare enemy, 10 second window:

| Skill | Weapon | Uses per second | Damage of a use | Dps | Not covered |
|---|---|---|---|---|---|
| Cyclone | two-handed sword | 4.111 | 6.8 | 28.06 | low |
| Cyclone | two one-handed swords | 3.209 | 8.4 | 26.95 | low |
| Arctic Cyclone | two-handed sword | 4.111 | 13.1 | 53.96 | low |
| Orb of Storms | | 1.25 | 150.7 | 188.38 | |
| Oil Barrage | Talisman | 0.833 | 95.6 | 79.65 | unknown |
| Twister | spear | 1.28 | 12.6 | 16.13 | low |
| Crushing Earth | | 0.4 | 561.8 | 224.71 | low |
| Gathering Storm | quarterstaff | 0.489 | 45.1 | 22.07 | low |
| Perfect Squall | bow | 0.845 | 24.7 | 20.85 | low |
| Siege of Sands | two-handed sword | 0.177 | 86.1 | 15.27 | low |
| Siege of Sands | one-handed sword | 0.181 | 56.2 | 10.14 | low |
| Siege of Time | two-handed sword | 0.094 | 86.1 | 8.06 | low |
| Siege of Time | one-handed sword | 0.095 | 56.2 | 5.31 | low |
| Stormhunt | Talisman | 0.119 | 38.3 | 4.55 | low |
| Worldcutter | two-handed sword | 0.608 | 35.2 | 21.38 | low |

Measured on client build 27491293. On 27615557 Cyclone and Arctic Cyclone have no end animation, so their uses per second are no longer lowered for it.

Orb of Storms had a bound of three hits in 12 seconds before. Cyclone with a single one-handed sword is refused.

**Sweeps.** 20% increased speed, 20% increased damage, 50% more critical hit chance and each gem level from 1 to 20 never lower a score. Speed changes
little where the cooldown decides (Siege of Sands, Siege of Time) and nothing for Stormhunt, whose least time is fixed. Of 776 supports, each alone at level 1, 32 to 44 score per skill and the
others are refused with a reason. The supports that lower a score are Brutality, the added elements, Deadly Ignites, Deadly Poison, Deep Cuts and Melee
Physical Damage, each with a drawback of its own; no rule here adds one.

**PoB 0.26.0 headless** (check only, no quality, enemy level 1 without boss). The hit is the same within 0.3 damage, because the engine keeps the whole
minimum and maximum damage. Uses per second:

| Skill | PoB | Here | Difference |
|---|---|---|---|
| Orb of Storms, Twister (uses) | 1.25, 1.28 | the same | none. PoB counts one twister that hits every second, here each use has its own twister and hits once, so 1.28 hits |
| Siege of Sands, Siege of Time, Stormhunt | 0.1994, 0.0997, 0.1247 | 0.1773, 0.0936, 0.1188 | PoB counts the cooldown alone; the client starts it at the release |
| Cyclone and Arctic Cyclone, two-handed | 4.29 | 4.111 | the end animation, once in the window |
| Cyclone, two swords | 3.325, one weapon per hit | 3.209, both weapons per hit | the same end; PoB does not read the client's flag for both weapons |
| Oil Barrage | 3.75 hits | 0.833 x 3 = 2.5 hits | PoB leaves out the start of 350% of the use time |
| Gathering Storm | 0.660 | 0.489 | PoB counts one attack time, without the end animation |
| Perfect Squall | 0.72 | 0.845 | PoB counts one attack time; the client lets the player release sooner |
| Worldcutter | 1.3 | 0.608 | PoB takes the attack time of the weapon, the client gives the skill its own |
| Crushing Earth | 1.0, 1011 damage | 0.4, 562 damage | PoB counts one second and one stage (+80%); the client asks for 1.5 seconds of channelling |
