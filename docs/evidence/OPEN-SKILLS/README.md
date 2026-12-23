# Refused skills and weapon bases (#391): evidence

Spec: `docs/specs/open-skills.md`. First part (#410) on c1b84d25, second part on efd3a536 and 0087fc16, Steam build 27491293. From the repository root, `PYTHONPATH` = `pob2-optimizer` and `scripts`:

```powershell
python scripts/refused_skills.py --install $game --tools $tools --json docs/evidence/OPEN-SKILLS/census.json
```

`census.json` holds client ids and the reasons as the code raises them. `before` is the default, `after` adds the `open_skills` snapshot; `as before`
means equal. Method: a level 90 character without items other than the weapon, gem level 20 (or the highest below), a bare enemy, every stat set, every
weapon class the skill can use with the plainest base of the class. A skill counts as scored when any stat set scores with any class.

## Counts

| | Total | Default | #410 | Now |
|---|---|---|---|---|
| Skills a player can get (non-support gem effects) | 901 | 148 | 161 | 155 |
| Stat sets that score | | 195 | 221 | 156 |
| Weapon bases | 456 | 191 | 244 | 298 |
| of which spears | 37 | 0 | 33 | 33 |
| of which one-handed swords | 27 | 1 | 21 | 21 |
| of which crossbows | 38 | 0 | 0 | 23 |
| of which Talismans | 31 | 0 | 0 | 31 |

64 of the 965 effects are left out: the client marks their gem unused or as a playtest gem, no uncut gem makes them and nothing grants them (rule of
`gem_reach_facts.py`, #373; `out` in the census). BladeNova, KnifeFlip, FlameSlice, BearLandslide, SpearWindVortex and ViridisWrath are among them.

The snapshot opens 49 skills.

**It also refuses 42 skills (89 stat sets) that the default takes** (`refused_only_when_opened`). It checks every skill for what its use needs and for
hits the tables leave open. By the first reason:

| Why | Skills |
|---|---|
| a state of the enemy, or something of another skill: can be culled (3), took enough damage (2), cursed, has an Ailment, Impales, a Minion (2), arrows of other skills | 11 |
| steps of a combo that use different stat sets: Haemorrhage, Ice Strike, Perforate, Shadow Assault, Tempest Flurry | 5 |
| Glory or Combo: Hammer of the Gods, Hammer of Ngamahu, Rain of Steel, Sandblast, Tempest Bell | 5 |
| it hits only in answer to an enemy's hit: the parries and Redirection | 5 |
| hits again after an interval: Ball Lightning, Orb of Storms, Solar Orb, Thunderstorm | 4 |
| two weapons: the basic attacks with two axes, claws, daggers or maces. They score with `Build.hands`; the census wears one weapon | 4 |
| a corpse: Corpse Cloud, Detonate Dead, Volatile Dead | 3 |
| crystals that must be damaged or pushed: Frost Wall, Frozen Locus | 2 |
| only a later stat set scores by default, and no table says when it hits: FungalTerrain, GalvanicFieldBuff | 2 |
| a use as long as an animation: FangsOfAgnarDivide | 1 |

55 of the 89 stat sets belong to these skills. The other 34 are later sets of skills that still score with another set.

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
| no direct hit tag | 340 | 340 |
| missing weapon or unsupported requirement | 197 | 137 |
| missing payment components | 51 | 0 |
| skill damage conversion refused | 46 | 36 |
| the stat set deals no damage | 45 | 49 |
| weapon base: no stats | 40 | 0 |
| no resolved spell damage | 39 | 36 |
| stat set part: no damage evidence | 23 | 21 |
| unsupported cost type, unit or amount | 10 | 7 |
| requires a manual gem without special timing or activation rules | 9 | 48 |
| stat set part: invalid damage stats | 9 | 10 |
| the skill consumes charges | 8 | 3 |
| weapon or skill needs additional damage rules | 5 | 4 |
| unresolved spell multiplier | 4 | 4 |
| stat set part: no stat level | 3 | 3 |
| unresolved primary stat level | 3 | 3 |
| unsupported cooldown profile | 3 | 0 |
| channel duration is unresolved | 2 | 2 |
| stat set part ignores damage stats | 2 | 5 |
| skill is not settled | 0 | 125 |
| the client tables do not say which weapons this attack needs and hits with | 0 | 2 |
| the stat set deals no hit damage | 0 | 5 |

The 40 skills of the second part by the first reason that refused them in #410: the weapon 23 (15 crossbow, 8 Talisman), charges 11, cooldown group 3, a
stat that only looks like a conversion 2, no cost 1. Five skills of #410 are refused now: ElementalSundering and Spearfield (later sets only),
PrimalStrikes (combo), SpearOfSolaris (Glory), SpearWindVortex (unused gem).

An ammunition skill has no damage of its own: its shot carries the bolts.

Refused bases now: 87 an unknown implicit stat, 41 an unmodeled hit modifier, 22 a class the hit does not take (TrapTool), 4 a crit modifier, 2 a base
without damage, 1 several damage conversions, 1 fishing rod (no skill can use it).

## Default scores to correct with engine/hit-rounding

The default is unchanged here. It gives a dps to:

- HammerOfTheGods and HammerOfNgamahu, which need Glory for each use. So do RainOfSteel and the second set of Sandblast. TempestBell needs Combo.
- The second sets of GasArrow and EtherealKnives, which the client shows without hit damage.
- The other skills of `refused_only_when_opened`, such as those that need a corpse.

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

## Skills without a hit of their own

360 of the 965 have no Hit type (340 of those a player can get). `needs` in `census.json` says what each needs, `layers` which opt-in model of main takes it, and what that model leaves unread.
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

33 gem skill parts have `global_always_hit`. The default scores 13 of them, the opt-in 8 (`always_hit` in `census.json`). The block score reads
the stat for the scored skill, the triggered, minion and Dreamer's Wrath scores for their own hits. `score()` uses the accuracy. No gem effect has `base_skill_cannot_be_avoided_by_dodge_roll_or_evaded_or_blocked`.

## Open

- 340 skills without a hit of their own, and the attacks without a weapon requirement.
- Shields, unarmed attacks, traps, off-hand weapons.
- Channelled skills, repeated hits, steps of a combo and later stat sets (125 skills with a "not settled" part).
- Later sets that hit after every use. What is missing:
  - Earthquake, aftershock: how many of the 4 quakes a steady use keeps until the 4 s are over.
  - Phantasmal Arrow, explosion: whether the arrow is still there after its 1.5 s when the next one is fired.
  - Stormcaller Arrow, bolt: the same, and whether the bolt hits the target the arrow is in.
  - Toxic Growth, burst: when a pustule bursts (15 s, or earlier by what), and how many of the 4 hit one target.
  - Rolling Slam, second slam: its damage stat against Heavy Stunned enemies is refused as a conversion.
- Costs in Life, Ward and Rage, and spells without resolved damage.
- 15 crossbow bases with an implicit that is not read.
