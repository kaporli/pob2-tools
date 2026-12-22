# Block, deflection, evasion caps, Runic Ward and Parry (#372)

Opt-in: `ClientScorer.score_block(build, enemy, scenario)`. Rule `block/1`. Snapshot `catalog.block/1` (hash key `block`), beside
`conditions` (/3) and `stun`. `score()` and every digest stay as they were. Evidence: `docs/evidence/BLOCK-372/`.

The enemy hit needs a kind (`Scenario.hit_kind`, or a `SourcedHit` in the enemy profile): the client blocks Strikes and Projectiles and
deflects Attacks, and the engine does not guess which one hits. No kind: refused.

## Rules

| Rule | Formula | Client source |
|---|---|---|
| Shield block | (base + local added) x (100 + local increased) / 100, truncated; or the stated value of "instead of the Shield's value" | function 0x2b72760, 0x263a070 |
| Block chance | round(sum of bases x increases), at most the maximum | 0x263b4f0, 0x263c190 |
| Projectile block | the same with the projectile base and increases added before the rounding | 0x263bb20 |
| Maximum | 50 + additions; an override replaces it; nothing is added when the additions go to Resistances | Character.ot, 0x263c8c0, 0x263c9c0, 0x263ca90 |
| Chance override | the bulwark link's or Merit of Service's value replaces the capped chance, for projectiles too (declared rows only) | 0x263c250, 0x263c4a0 |
| Luck | two rolls, the best or the worst | 0x263c340, 0x277c460 |
| At maximum if not blocked recently | mean blocks per hit over the time between two blocks, "recently" 4 s | 0x263b4f0, KeywordPopups Recently |
| Damage of a blocked hit | 0, or the stated percent; elemental damage adds its own percent | KeywordPopups Block, 0x27c8aa0, stat text |
| Deflection rating | (evasion share + armour share + flat) x increases, one pool | 0x27f74d0 |
| Deflect chance | 1.5 x (1 - accuracy / (accuracy + 0.12 x rating)), at most 95 percent | 0x2b94f10 |
| Damage deflected | 40 + additions | GameConstants, 0x27f8520 |
| Evasion | cap 95, or 50, before the rolls; never with the stat; Glancing Blows: evasion rolls twice for the worst, deflection for the best (`client_rules`, #388) | 0x2756b70, 0x2756af0, KeywordPopups |
| Per 2% block chance | value x block / 2, truncated once; the per 5% stats use whole steps (block / 5, truncated, x value) | 0x26b0100, 0x265ff70; 0x26bf9c0, 0x26c2e00, 0x263a070 |
| Gains on block | amount x blocks per landing hit (`defence` also gives `blocks_per_s` and, per damage type, `blocked_share`) | stat texts |
| Runic Ward | takes the hits that would be fatal, regenerates 5 percent a second between them | KeywordPopups Ward, `combat.ward` |
| Parried | 50 percent more Attack damage taken x magnitude, 2 s x duration, cannot evade Attacks | GameConstants, 0x281c690, 0x281c450, buff `parried` |
| Player Heavy Stun | every active block builds it by the stopped damage x 0.65 over the stun threshold (Parry: 40 percent less threshold); evasion is an equal chance to avoid it; empties 50 percent a second after 2 s without; stunned 3 s: no block, deflection, evasion or damage | 0x2643be0, 0x27e0c50, 0x27ffd00, GameConstants, Character.ot, skill constants |
| Always hits | a skill part with `global_always_hit` uses hit chance 100 (both accuracy checks) | GrantedEffectStatSets |

## Model choices

1. The kind of the enemy hit is declared. A projectile-only stat is `partial` for that reason.
2. Parry is used on every n-th enemy hit with the n that gives the most dps, or never when none gives more. A better Parried can make
   another n the best dps, with fewer hits blocked or more time Heavy Stunned: the dps never falls, the hits survived can. `active_every` fixes n. One Parry costs its action time
   (0.75 s) plus `active_wait_s`; the debuff counts for at most the time left to attack. A skill that consumes Parried gets one use of it.
3. Raise Shield costs dps and gives none, so it is only used when the scenario declares how often (`active_every`).
4. Buckler, Targe or two one hand swords: Parry. Tower or Crest shield: Raise Shield. The client states this link in KeywordPopups only.
5. The player's Heavy Stun bar is counted block by block from one Stun to the next: the peak right after a block Stuns, however much the bar
   empties before the next one (`stun.cycle` follows the mean of the enemy's bar).
6. Runic Ward is counted as Life behind Life. It is full when the fight starts and is not spent on gains or Energy Shield.
7. Four stats have no function that loads them, so their stat text is the only source: `parry_stun_threshold_+%_during_parry` (added to the
   other increases of the Stun Threshold), `block_%_damage_taken_from_elemental` (added to the percent of all blocked damage),
   `base_damage_%_deflected_vs_crit` (added for critical hits) and `energy_shield_gained_on_block`.
8. Block, deflection and evasion multiply as independent chances, as `combat.incoming` already did.

## Not modelled

Block recovery (what it changes is not visible in the client); Guard; charges, buffs, ailments and curses on block; the time a Light Stunned
or Frozen player cannot block; damage of Parry and Raise Shield; block per Armour on worn items; added
damage per block chance; Runic Ward costs; dodge roll stats; block of minions. Conditional stats need their condition declared.
