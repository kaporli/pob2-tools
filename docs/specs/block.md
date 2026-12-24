# Block, deflection, evasion caps, Runic Ward and Parry (#372)

Opt-in: `ClientScorer.score_block(build, enemy, scenario)`. Rule `block/1`. Snapshot `catalog.block/1` (hash key `block`), beside
`conditions` (/3) and `stun`. `score()` and every digest stay as they were.
`ClientScorer.score_on_block(build, enemy, scenario, uptime)` adds what the blocks set off (rule `on-block/1`, needs `uptime` too).
Evidence: `docs/evidence/BLOCK-372/`.

The enemy hit needs a kind (`Scenario.hit_kind`, or a `SourcedHit` in the enemy profile): the client blocks Strikes and Projectiles and
deflects Attacks, and the engine does not guess which one hits. No kind: refused.

## Rules

| Rule | Formula | Client source |
|---|---|---|
| Shield block | (base + local added) x (100 + local increased) / 100, truncated; or the stated value of "instead of the Shield's value" | function 0x2b72760, 0x263a070 |
| Block chance | round(sum of bases x increases), at most the maximum. Other stats count this number as it is, also below 0 or, with an override, above 100; the roll of a hit keeps it in 0 to 100. The condition facts (`ClientScorer._block`) use the same function | 0x263b4f0, 0x263c190, 0x263c250 |
| Projectile block | the same with the projectile base and increases added before the rounding | 0x263bb20 |
| Maximum | 50 + additions; an override replaces it; nothing is added when the additions go to Resistances | Character.ot, 0x263c8c0, 0x263c9c0, 0x263ca90 |
| Chance override | the bulwark link's or Merit of Service's value replaces the capped chance, for projectiles too (declared rows only) | 0x263c250, 0x263c4a0 |
| Luck | two rolls, the best or the worst | 0x263c340, 0x277c460 |
| At maximum if not blocked recently | mean blocks per hit over the time between two blocks, "recently" 4 s | 0x263b4f0, KeywordPopups Recently |
| Damage of a blocked hit | 0, or the stated percent; elemental damage adds its own percent | KeywordPopups Block, 0x27c8aa0, stat text |
| Deflection rating | (evasion share + armour share + flat) x increases, one pool | 0x27f74d0 |
| Deflect chance | 1.5 x (1 - accuracy / (accuracy + 0.12 x rating)), at most 95 percent | 0x2b94f10 |
| Damage deflected | 40 + additions | GameConstants, 0x27f8520 |
| Evasion | `client_rules.evade` (#388), once: cap 95 or 50, before the rolls; never with the stat; Glancing Blows takes one roll away. The cap of a passive that also doubles Armour stays unread, as there | 0x2756f00, 0x2756b70, 0x277c3f0 |
| Per 2% block chance | value x block / 2, truncated once; the per 5% stats use whole steps (block / 5, truncated, x value) | 0x26b0100, 0x265ff70; 0x26bf9c0, 0x26c2e00, 0x263a070 |
| Gains on block | amount x blocks per landing hit (`defence` also gives `blocks_per_s` and, per damage type, `blocked_share`) | stat texts |
| Block chance per item Armour | increased block x whole hundreds of the Armour of the worn armour pieces and shield (local modifiers and quality included) | 0x263b4f0, 0x27f6410 |
| Damage per block chance | added physical damage of the main hand, or of Quarterstaff skills: value x block percent. Gained as fire: `catalog/damage_conversion.py`, not here | 0x2673a60, 0x2674a50 |
| Stunned or Frozen | no block, no active block, no roll, and none of their time costs. A blocked hit still Stuns, an avoided one does not | KeywordPopups Block |
| Runic Ward maximum | (pieces + flat + share of Life + per 5 body armour rating) x increases x the rune's more | 0x264c310, 0x2b5b6d0 |
| Runic Ward regeneration | (5 percent of the maximum + flat) x increases, doubled by its stat. The function also adds `virtual_ward_recovery_rate_+%`, always 0: registered with no input and a function that returns 0 | 0x2657f80, 0x2658770, 0x2658940, 0xae670 |
| Runic Ward cost | cost of a use / (1 + cost efficiency) | 0x27d38d0 |
| Runic Ward | takes the hits that would be fatal, regenerates between them, and gets the recovery on block back, at most the whole pool per block | KeywordPopups Ward, `combat.ward` |
| Parried | 50 percent more Attack damage taken x magnitude, cannot evade Attacks | GameConstants, 0x281c690, buff `parried` |
| Parried duration | (2 s + added) x (the increases every duration shares, at least -99, + Parry's own + per 10 Tribute) x the shared final multiplier (`effect_duration`) | 0x281c450, 0x281c1d0, 0x2731330 |
| Player Heavy Stun | every active block builds it by the stopped damage x 0.65 over the stun threshold (Parry: 40 percent less threshold); evasion is an equal chance to avoid it; empties 50 percent a second after 2 s without; stunned 3 s: no block, deflection, evasion or damage | 0x2643be0, 0x27e0c50, 0x27ffd00, GameConstants, Character.ot, skill constants |
| Own hit of Parry and Raise Shield | 3 to 4 physical for each 5 of the shield's Armour and Evasion (Raise Shield: Armour), cut to a whole number after the multiplication, x the gem level's multiplier; the shield has no weapon damage. Always hits, 5 percent critical chance | 0x26787e0, 0x26799a0, 0x27caf70, GrantedEffectStatSetsPerLevel |
| Dodge roll | avoids a Strike or a Projectile, every hit with its stat, none with Bulwark (30 percent less hit damage in the roll) | 0x27f9fc0, 0x2802410, KeywordPopups Bulwark |
| Always hits | a skill part with `global_always_hit` uses hit chance 100 (both accuracy checks) | GrantedEffectStatSets |

## Who meets a hit

`block.hit_shares` and `block.attack_time` decide this once; every chance, rate and dps factor follows from them.

* While Light Stunned or Frozen the player does nothing: evasion and deflection are left. The dps of that time is the community dps without
  Parried, since `score_stun` and `score_elemental` count what it costs.
* In a Heavy Stun nothing helps and nothing is dealt. The hits and active blocks inside one are counted one by one.
* In the time left every n-th hit is due an active block and every m-th, another one, a roll. 1/n + 1/m above 1 is refused.
* The hits left meet evasion, then block, then deflection. An avoided hit is not blocked. A hit rolled with Bulwark lands for less, so it is.
* Active blocks and rolls follow each other, so their times add up. No time left to attack is refused. A roll in the time of Parried takes
  attacks on a Parried enemy.

`tests/unit/test_block_schedule.py` runs the fight hit by hit with a fixed seed: damage, blocks, rolls, dps and the Parried time agree.

## Model choices

1. The kind of the enemy hit is declared, like the enemy's level.
2. Parry is used on every n-th enemy hit with the n that gives the most dps, or never when none gives more. Every n that can be the best is compared,
   among the hits no roll meets (`block.best_every` states the bound; a test compares with every n one by one). One Parry costs its action time (0.75
   s) plus `active_wait_s`; the debuff counts for at most the time left to attack. A skill that consumes Parried gets one use of it. A use that takes
   longer than Parried lasts gets nothing from it: the hit comes at the end of the use. When a Parry stat makes another n the best, the dps never
   falls, but fewer hits may be blocked or more time spent Heavy Stunned, so the hits survived can fall. That is the choice of n, not a rule of the
   client: at the old n both numbers are at least what they were. `active_every` fixes n.
3. Raise Shield costs dps and gives none, so it is only used when the scenario declares how often (`active_every`).
4. Buckler, Targe or two one hand swords: Parry. Tower or Crest shield: Raise Shield. The client states this link in KeywordPopups only.
   Off hand daggers and two hand swords whose base has the granting stat: their own Parry. Redirection is declared (`active_skill`).
5. The player's Heavy Stun bar is counted block by block from one Stun to the next: the peak right after a block Stuns, however much the bar
   empties before the next one (`stun.cycle` follows the mean of the enemy's bar).
6. Runic Ward is counted as Life behind Life. It is full when the fight starts and is not spent on gains or Energy Shield.
7. Four stats have no function that loads them, so their stat text is the only source: `parry_stun_threshold_+%_during_parry` (added to the
   other increases of the Stun Threshold), `block_%_damage_taken_from_elemental` (added to the percent of all blocked damage),
   `base_damage_%_deflected_vs_crit` (added for critical hits) and `energy_shield_gained_on_block`.
8. Block, deflection and evasion multiply as independent chances, as `combat.incoming` already did.

9. Light Stun: the chance and length `score_stun` gives (`crowd_control.suffered`). The enemy hits at an even pace, so only a Stun that lasts
   longer than the time between two hits stops a block. The dps a Light Stun costs is in `score_stun`, not here.
   Freeze: the share of time `score` found with the elemental states on, or the declared `frozen_share`. One pass: blocks and
   rolls do not lower it.
10. The own hit of an active block needs a declared gem level (`active_level`) and an enemy hit that is a Strike (else the enemy is out of
    reach). It counts when the n of choice 2 is chosen. Flat added Attack damage and the build's supports are not joined: a floor.
11. A dodge roll is only used when declared (`roll_every`). It costs the time its lock lasts, added to the time of the active blocks and
    shortened by roll speed and by movement speed without a condition.
12. `score_on_block` runs one pass: the charges and conditions of a block do not change the block chance back.
    * Blocks, active blocks and parries are the events `block`, `active_block` and `parry` of `score_uptime`; declaring them too is refused.
    * The dps is the uptime weighted dps times what `score_block` makes of the community dps.
    * Armour if you have blocked recently: the hits survived are the harmonic mean of the two states, weighted by the chance of a block in the
      4 s before a hit. With a recovery timeline `survives` stays that of the player without this Armour: a floor.
    * Damage of the next attack after a Parry: one of the attacks between two parries. The client only holds a flag for it (0x276e640).
    * Shock on block: 4 s, the base magnitude of a Shock (GameConstants) with the player's Shock magnitude, at most the maximum of a Shock.
      No function reads the stat, so the magnitude is a model choice. It is not combined with the Shock of the build's own hits.
    * Fire penetration if you have blocked recently counts with the `damage_conversion` snapshot only: the plain hit model has no penetration.
    * Lucky critical hits against a Parried enemy: two rolls on the share of the attacks that meet the debuff.

## Recovery

With the `leech` or `sustain` snapshot on the scorer (flasks join as in `score`), `score_block` runs the
timeline of `score` again (`combat/sustain.py`) with the block, deflection and evasion of the declared hit. There is no second timeline.

* Life, Mana and Energy Shield gained on block, and recovery over seconds when you block, enter that timeline once. They are not also taken off
  the hit.
* Only `survival["survives"]` and `survival["recovery"]` count recovery. `hits`, `total_hits`, `ehp` and `time_to_death` do not, as in `score`.
* Runic Ward is a reserve behind Life: the timeline spends it and does not refill it from Life recovery.
* Parries and rolls take time from the attacks, so leech and the costs of the skill are scaled by the time left. Leech from the damage a Parry
  adds is not counted.
* A recovery over seconds on block runs once: a new block starts it again (`sustain.md`, choice 14). The client does not settle this (evidence
  README), so it stays open.

## Not modelled

* Block recovery: its text names an effect and the client gives no rule (evidence README), so it stays open.
* Other effects on block. `score_on_block(...).rates` gives the events per second.
  * Intimidate: read by `score_debuffs`, with the blocks of this score when `debuffs.Scenario.block` holds a block scenario.
  * Enfeeble: the client states no level for the curse (`curses-warcries.md`).
  * Critical Weakness on Parry: `mark_score` and `standing_buffs_score` read the state from their own sources only. Open.
  * Chill on attackers and Chill on nearby enemies: no magnitude in the text and no reader. Open.
  * Poison and Corrupted Blood: no model reads the two stats. Open.
  * Block chance of minions and their recovery on block: `score_minions` has no block. Open.
* Physical damage reflected on block: no client statement whether the enemy's Armour lowers it. Culling, ground effects, movement speed on
  block, Fortified, Magic Barrier, and Guard.
* Ward: the regeneration per Ward lost recently, recovery from mana regeneration, overflow, and the added costs of supports.
* The Stun buildup and the area of Parry, and attack speed on the Parry action.

Conditional stats need their condition declared.
