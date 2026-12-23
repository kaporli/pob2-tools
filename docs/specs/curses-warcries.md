# Curses, marks and warcries (#368, opt-in)

Coverage family "curses, marks and warcries". Four methods of `ClientScorer`, all separate from `score()`; no default number, rule id or digest changes.

* `score_curses(build, enemy, combat.curses.Scenario)`: hashes `curse_warcry` and `buffs` in `from_client`; rule suffix `+curses`.
* `score_warcry(build, enemy, combat.warcries.Scenario)`: hash `curse_warcry`; rule suffix `+warcry`.
* `score_mark(build, enemy, combat.marks.Scenario)`: hash `curse_warcry`, and `elemental` for the marks that activate on Freeze or Electrocute; rule suffix `+mark`.
* `score_cursed(build, enemy, combat.self_curses.Scenario)`: curses on the player. Hash `curse_warcry`; rule suffix `+cursed`.

Code: `catalog/curse_warcry.py` (snapshot `catalog.curse_warcry/4`), `combat/curses.py`, `combat/warcries.py`, `combat/marks.py`, `combat/self_curses.py`,
`evaluation/curse_warcry_score.py`, `evaluation/mark_score.py`, `evaluation/self_curse_score.py`. Check: `scripts/check_curse_warcry.py`. Evidence:
`docs/evidence/curses-warcries/`. Whole empowered uses, shared with `empowering.md`: `combat/empowered_uses.py`. Tests: `tests/unit/test_curse_warcry.py`, `tests/unit/test_marks_player_curses.py`, `tests/unit/test_empowered_uses.py`.

## Client data

| Item | Source |
|---|---|
| Curse, mark and warcry skills: stats per level, cast time, cooldown, stored uses | GrantedEffects (`CastTime`), GrantedEffectsPerLevel (`Cooldown`, `StoredUses`), GrantedEffectStatSets and StatSetsPerLevel, ActiveSkills |
| Curse enemy effects: all elemental resistances, Total Armour, less damage dealt, slow | stat texts of the curse skills' `.csd` files |
| Curse effect, limit, level cap, less effect on rarer enemies | the skill buffs snapshot (`docs/specs/skill-buffs.md`) |
| Less slow on Magic, Rare and Unique (15, 30, 50 percent) and the floor of 25 percent of base speed | KeywordPopups `Slow` (parsed) |
| Power per rarity: normal 1, magic 2, rare 5, unique 20 | KeywordPopups `Power` (parsed) |
| A warcry empowers Melee skills; the kind (Attack or Slam) | KeywordPopups `Warcry`; the skill's own text of `warcry_empowers_per_X_monster_power` |
| A warcry whose own text empowers "subsequent Attacks" empowers any Attack: Whispers of the Damned, Ferocious Roar | ActiveSkills `Description`. Executable: 0x1dba020 asks for Melee, 0x1dba0a0 does not |
| Gem quality of a warcry | GrantedEffectQualityStats, thousandths of the value per percent, cut |
| Seismic Cry: one more aftershock, `seismic_cry_slam_skill_aftershock_damage_+%_final`; an aftershock deals the damage of the impact unless its skill says otherwise | the stats' texts; KeywordPopups `Aftershock`; `active_skill_aftershock_damage_+%_final` of the slam |
| `base_skill_effect_duration` is no limit on the empowered uses | it is the time enemies stay destabilised (`infernal_cry.csd`) or linked (`whispers_of_the_damned.csd`); Seismic Cry has no such stat. Read by nothing, claimed by nothing |
| Empowered attacks: `empowered_attack_damage_+%` joins the increased damage of all types | 0x26b0100, only when the hit is an Empowered Attack |
| Skills no warcry empowers | stat `cannot_be_empowered_by_warcries` (implicit stat of the stat set) |
| Intimidate (10 percent increased damage taken, 10 reduced dealt), Critical Weakness, one curse per target | KeywordPopups (parsed) |
| When a mark activates and what it gives | texts and stats of the mark skills; `BuffDefinitions` of the marks |

A support states its flags (`curse_apply_as_aura`, `curse_apply_as_curse_zone`, `curse_ignores_curse_limit`) as implicit stats of its stat set. `combat.buffs`
did not read them, so the limit exemption had no effect on real data; it does now, also from a worn mod.

## Rules from the executable

Static analysis, build 27491293, RVAs of function starts, stats by Stats row + 1. The full list with the arithmetic is in the module docstrings.

| Rule | RVA |
|---|---|
| Curse activation delay: base x increases x support finals, rounded half away; 0 with the no delay flags; doubled with Hex Master | 0x27ddb40, 0x27dde90, 0x27ddff0 |
| Curse duration: base x increases x finals, rounded half away; 0 as an aura; infinite with `curses_never_expire`; only base plus added time with `fixed_skill_effect_duration` | 0x2733e60, 0x2734130, 0x2734380, 0x27db510, 0x2732b30 |
| The skill effect duration increases are summed and floored at -99; the buff and curse duration increases are added after that floor | 0x27313e0, 0x27b0800, 0x2734130 |
| Duration finals: consumed Power Charge, the general skill effect duration finals, Impending Doom, the jewel | 0x2734380, 0x2732510, 0x1d79e40 |
| Power: sum x `warcry_monster_power_+%` x the Echoing Cry final, truncated | 0x1d985d0 |
| Minimum Power: the largest of 10 with the flag stat, a skill's and quality's | 0x1d99c50 |
| Empowered count: own + added + 3 on a chance + Power term with minimum benefit and cap | 0x1d9a290, 0x1d9a6f0, 0x27ed8d0 |
| Chance not to count an empowered attack, rolled per attack | 0x1dd79b0 |
| Curse cast speed, read by the calculator of `intermediary_combined_cast_speed_+%` | 0x2712150, registered at 0xd5a00 |
| Warcry speed in place of cast speed | 0x28037d0, 0x275a911 |
| Warcry cooldown recovery adds to the general one for a warcry; the bypass flag skips the cooldown | 0x2793f50 (`virtual_cooldown_speed_+%`, registered at 0xf8230), 0xf8140; 0x2795940 |
| Mark use speed: a rate in hundredths of a use per second, from `mark_use_speed_+%` alone | 0x275a890 |
| Mark duration and the buff of an activated mark: the skill effect duration with `mark_skill_duration_+%` for a mark | 0x272e9a0, 0x272ef40, 0x27313e0 |
| Curse magnitudes: base x increases x finals, rounded half away to a whole number | 0x2817b80 to 0x2818b70, 0x279b510, 0x279b750 |
| The sums of curse effect and duration on self, unaffected and immune are registered and nothing in the client reads them | 0x27d9150, 0x2734600, 0x27f2800, 0x27cca70 |

## Engine choices

1. Curses are cast one after the other at the start of the window, in `Build.buffs` order, and recast so that a curse lands as the old one ends, or as soon as the
   player is free. A curse whose duration is not longer than its cast is cast once: keeping it up would take all the player's time. Uptime is the share of
   the window the casts cover. The schedule is deterministic, so the event streams of `combat.uptime` are not used. The client states no recast policy.
2. The casting time of curses, and the use time of the warcry, is taken off the main skill's time.
3. A curse effect is scaled and rounded to a whole number, half away from 0, as the client does. The rarity of the enemy is part of that scale, as in `combat.buffs`.
   A slow is lessened by rarity once more (Slow text) and stops at the floor.
4. Damage is the time average over the curse states. Survival runs once, with the enemy's hit rate and damage at their time average.
5. The warcry is used again once it is off cooldown and its empowered attacks are spent. Cycle = max(cooldown, use time + empowered uses / rate), averaged over
   the whole numbers of uses. When this scores below never using the warcry, it is not used: `dps` is the better of the two, `used` says which,
   `rotation_dps` is the score with the warcry. `Scenario.forced` scores the rotation in any case.
6. The warcry counts the declared enemies (`combat.geometry.Layout`) within its radius of the player.
7. The chance of 3 more empowered attacks is two cases. A chance not to count one is rolled per attack, so the uses until the count is spent are a negative
   binomial. **The uses never outlast the window**: one use of the warcry empowers at most the whole uses that fit in `EnemyProfile.window_s` after it. This is what
   bounds a chance of 100%, where the count is never spent. The client states no time limit for the empowered attacks of a warcry (Empowered popup, dump searches
   `exert`, `empower`; no warcry has `base_osm_duration`, the time other empowering skills state).
8. The strongest curse under the limit is still the one `combat.buffs` picks by per-type resistance. Declare `Build.curses` to pick another, such as Elemental Weakness.

9. Curse on hit: every landing hit applies the curse with its chance, at the level its stat states, with the curse's own delay and duration and no cast. Uptime is the
   chance that at least one hit of the last duration applied it, averaged over the window. No function of the client reads these stats. Several sources of one curse roll
   one by one, 1 - (1 - p1)(1 - p2), and the level is that of a source in proportion to its chance; levels that differ take the longest delay and shortest duration.
   The curse limit for curses that land at different times: the client does not show which one goes (search in the evidence file). The reading is that the curse that landed
   last stays and the oldest goes. A cast curse that went comes back at its next planned cast; an aura puts its curse back all the time, so it keeps its place.
10. Curse zone: the target stays in the zone, so it is a curse with the same delay and duration.
11. Curse area: only with a declared layout. A curse whose radius does not reach the declared target has no effect; its cast still takes time.
12. A cursed target: more damage taken multiplies the hit (it adds to a declared Intimidated); chaos resistance is lowered before penetration; a spell's gain per
    curse and the damage per curse on the enemy count the curses up.
13. Mark effect scales what a mark puts on its target, rounded half away, not the buff its activation gives. No function of the client reads `mark_effect_+%`; Assassin's
    Mark carries a flag that extends it to Critical Weakness, which shows it does not reach that by itself. The one case where more effect lowers the score: the client's
    keyword text for activating a mark says it uses the mark up, so a freeze that comes sooner ends the bonuses against a marked enemy sooner.
14. A mark is used again when it is gone and off cooldown (the mean of the longer of the two, not the longer of the means), or when the buff of its last activation ends,
    whichever gives more damage. Sniper's Mark
    activates on the first landing crit. Its stat is a
    term of the target's own sum (0x2707fb0), so it multiplies the bonus instead of joining the attacker's increases. The other marks activate when the main skill
    freezes or electrocutes the target, from an empty bar, in whole hits.
15. Critical Weakness adds to the total crit chance: the score is interpolated between the build's own chance and a sure crit.
16. Curses on the player are a scenario input: effect, level and the time between applications. Magnitude and duration are multiplied by (100 + the stat on self) / 100, magnitude
    rounded half away. Curses are up independently. Over the limit the rule of choice 9: the one that landed last stays. A curse without an interval is put back all the time and keeps its place
    (of too many, the last declared stay); timed ones share the places left, with even and independent ages (a later curse that already ran out still counts as later, which matters only from two
    free places on). Unaffected: they count without effect. Immune: there is none.
17. Reflected curses are the build's own at the caster's magnitude, without the less effect on rarer enemies, applied each time the curse is recast.
18. Survival under changing states averages the damage over time: the hits to die are the reciprocal average over the states.
19. A player does not do what costs dps. A mark is used only when the average over its cycle is more than the score without it (`MarkScore.rotation_dps`, `used`), and each
    curse is cast as often as gives the most dps, down to never (`CurseScore.rotation_dps` with every curse kept up, `without_dps`, `used` per curse).
    `Scenario.forced` keeps them in: True for a mark, True or a tuple of effect ids for curses. Enfeeble and Temporal Chains give no dps, so a cast one acts only when
    forced; from an aura or a hit they cost nothing and act.

## Rows the curse score does not read

`CurseScore.unread` lists each build row the client's delay and duration rules read and the score does not, with the reason (a count that is not
declared, no declared Power Charge use, a state or skill kind outside the model). A row in `Scenario.stats` that these rules do not know is refused.

## Coverage claims

* `modeled`: a stat that changes the score of any main skill beside a curse or a mark. `scripts/check_curse_warcry.py` has a row for each.
* Infernal Cry, Whispers of the Damned, Seismic Cry: their own Power, cap, gain and aftershock stats are `modeled_declared`. Every kind of skill they empower is
  scored; the enemies in range, their rarity and (Seismic) that one is Heavy Stunned are declared. Their radius is `partial`: it is read for the enemies counted, not for what the warcry itself does to them.
* The other warcries: `partial`. What Intimidating Cry (its shockwave), Arctic Howl (its added cold) and Ferocious Roar (its broken Armour) give the attacks they
  empower is not scored; Ancestral Cry and Fortifying Cry are refused.
* The modifiers of every warcry (Power, count, chance, speed, cooldown, area): `partial`, "scored for n of m warcries", counted from the collection. They become
  `modeled` by themselves when every warcry is scored, except the chance to keep the count, which other empowering skills use too.
* The stats that act on every mark are `partial`, "scored for n of m marks", counted from the collection: a mark counts as scored when the model claims its own stats.
  Skills whose name the client marks as unused are left out (the Witch Hunter mark). They become `modeled` by themselves when every mark is scored.
* The stats that change a curse on the player are `modeled` with the scenario input they need as the reason: which curses the enemy or the map keeps on the player.
* `partial`: a stat read only when declared, only through a declared layout, only when the main skill freezes or electrocutes.

## Not modeled

* Marks: Bloodhound's Mark and the mark of the unused WitchHunter skill (refused: no activation rule here); charges, Blood Explosion and Onslaught on activation; Heavy Stun and
  Pin as activations; Culling Strike, Armour Break, leech and ailment magnitude against marked enemies; several marks and marks that spread.
* Curses: Curse of Repulsion's detonation, Hexblast's use of a curse, the slower expiry under Temporal Chains, spreading, Dark Whispers, Pacify, curse effect in the last half of
  the duration. A build with `coil_of_undoing_curse_magnitude_+%_final` is refused: the resistance part of a curse is scaled in `combat.buffs`, whose lexicon is pinned.
* Curses on block and `you_are_cursed_with_despair`: the client states no level.
* Warcry buffs and debuffs other than the empowered gain-as: Intimidate, Lunar Blessing, guard, rage, Arctic Howl's added cold, explosions, the hit of the warcry itself, recovery.
* Ancestral Cry and Fortifying Cry (no `warcry_empowers_per_X_monster_power`: refused), the empowered uses from endurance charges and ice crystals.
* Warcry and mark supports: the snapshot has none; their stats count only when declared in `Scenario.stats`.
* Hex Master: refused by the keystone rules (`docs/specs/keystones.md`), as before.
