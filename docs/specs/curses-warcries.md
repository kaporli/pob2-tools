# Curses and warcries (#368, opt-in)

Coverage family "curses, marks and warcries". Two methods of `ClientScorer`, both separate from `score()`; no default number, rule id or digest changes.

* `score_curses(build, enemy, combat.curses.Scenario)`: hashes `curse_warcry` and `buffs` in `from_client`; rule suffix `+curses`.
* `score_warcry(build, enemy, combat.warcries.Scenario)`: hash `curse_warcry`; rule suffix `+warcry`.

Code (whole empowered uses, shared with `empowering.md`: `combat/empowered_uses.py`): `catalog/curse_warcry.py` (snapshot `catalog.curse_warcry/2`), `combat/curses.py`, `combat/warcries.py`, `evaluation/curse_warcry_score.py`.
Check: `scripts/check_curse_warcry.py`. Evidence: `docs/evidence/curses-warcries/`. Tests: `tests/unit/test_curse_warcry.py`.

## Client data

| Item | Source |
|---|---|
| Curse and warcry skills: stats per level, cast time, cooldown, stored uses | GrantedEffects (`CastTime`), GrantedEffectsPerLevel (`Cooldown`, `StoredUses`), GrantedEffectStatSets and StatSetsPerLevel, ActiveSkills |
| Curse enemy effects: all elemental resistances, Total Armour, less damage dealt, slow | stat texts of the curse skills' `.csd` files |
| Curse effect, limit, level cap, less effect on rarer enemies | the skill buffs snapshot (`docs/specs/skill-buffs.md`) |
| Less slow on Magic, Rare and Unique (15, 30, 50 percent) and the floor of 25 percent of base speed | KeywordPopups `Slow` (parsed) |
| Power per rarity: normal 1, magic 2, rare 5, unique 20 | KeywordPopups `Power` (parsed) |
| A warcry empowers Melee skills; the kind (Attack or Slam) | KeywordPopups `Warcry`; the skill's own text of `warcry_empowers_per_X_monster_power` |
| A warcry whose own text empowers "subsequent Attacks" empowers any Attack: Whispers of the Damned, Ferocious Roar | ActiveSkills `Description`. Executable: 0x1dba020 asks for Melee, 0x1dba0a0 does not |
| Gem quality of a warcry | GrantedEffectQualityStats, thousandths of the value per percent, cut |
| Seismic Cry: one more aftershock, `seismic_cry_slam_skill_aftershock_damage_+%_final`; an aftershock deals the damage of the impact unless its skill says otherwise | the stats' texts; KeywordPopups `Aftershock`; `active_skill_aftershock_damage_+%_final` of the slam |
| `base_skill_effect_duration` is no limit on the empowered uses | Infernal Cry: "Destabilises Enemies for {0} seconds" (`infernal_cry.csd`); Whispers: "Links enemies' fates for {0} second duration" (`whispers_of_the_damned.csd`); Seismic Cry has no such stat. Read by nothing, claimed by nothing |
| Empowered attacks: `empowered_attack_damage_+%` joins the increased damage of all types | 0x26b0100, only when the hit is an Empowered Attack |
| Skills no warcry empowers | stat `cannot_be_empowered_by_warcries` (implicit stat of the stat set) |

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

## Engine choices

1. Curses are cast one after the other at the start of the window, in `Build.buffs` order, and recast so that a curse lands as the old one ends, or as soon as the
   player is free. A curse whose duration is not longer than its cast is cast once: keeping it up would take all the player's time. Uptime is the share of
   the window the casts cover. The schedule is deterministic, so the event streams of `combat.uptime` are not used. The client states no recast policy.
2. The casting time of curses, and the use time of the warcry, is taken off the main skill's time.
3. A curse effect is scaled and rounded as `combat.buffs` does (resistance and armour to a whole point, half up). A slow is lessened by rarity and stops at the floor.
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

## Rows the curse score does not read

`CurseScore.unread` lists each build row the client's delay and duration rules read and the score does not, with the reason (a count that is not
declared, no declared Power Charge use, a state or skill kind outside the model). A row in `Scenario.stats` that these rules do not know is refused.

## Coverage claims

* Curses: `score_curses` scores any main skill, so a curse stat applied to every curse the build casts is `modeled`. It needs the buffs snapshot too.
* Infernal Cry, Whispers of the Damned, Seismic Cry: their own Power, cap, gain and aftershock stats are `modeled_declared`. Every kind of skill they empower is
  scored; the enemies in range, their rarity and (Seismic) that one is Heavy Stunned are declared. Their radius is `partial`: it is read for the enemies counted, not for what the warcry itself does to them.
* The other warcries: `partial`. What Intimidating Cry (its shockwave), Arctic Howl (its added cold) and Ferocious Roar (its broken Armour) give the attacks they
  empower is not scored; Ancestral Cry and Fortifying Cry are refused.
* The modifiers of every warcry (Power, count, chance, speed, cooldown, area): `partial` for the same reason.
* A stat read only when declared, or only on a soul core, is `partial`.

## Not modeled

* Curse zones (refused), curses applied by a hit, curse area on several targets, Curse of Repulsion's detonation, the slower expiry under Temporal Chains.
* Curses on the player (`curse_effect_on_self_+%`, `self_curse_duration_+%`): no enemy curse is declared.
* Marks: `mark_effect_+%`, mark use speed and duration. The mark state of the hit model reads only the mark that names nearby enemies.
* Warcry buffs and debuffs other than the empowered gain-as: Intimidate, guard, rage, Arctic Howl's added cold, explosions, the hit of the warcry itself.
* Ancestral Cry and Fortifying Cry (no `warcry_empowers_per_X_monster_power`: refused), the empowered uses from endurance charges and ice crystals.
* Warcry supports: the snapshot has none; their stats count only when declared in `Scenario.stats`.
* Hex Master: refused by the keystone rules (`docs/specs/keystones.md`), as before.
