# Minions and companions (#330, opt-in)

Minions summoned by player skills: their life and defences, the basic attack scored with the typed hit and timed models, the player's
minion modifiers, the summon count, the duration and the spirit reservation. Opt-in: `combat/minions.py` is imported by nothing else,
so `ClientScorer.score` and every pinned digest are unchanged. Parent #80, #23; second package of the coverage map (#324, #317).
Every game value is from the client. Path of Building is used only as a test oracle (below), never in engine code.
The scorer path that uses these numbers is `ClientScorer.score_minions` (docs/specs/minion-score.md).

## What is client data

Snapshot `catalog.minion_stats/2` (`catalog/minion_stats.py`), steam build 27491293, digest
`56118eb513f908cc53b47e78773611616def65ee37784809d570a4894fbcf488` (`docs/evidence/MINIONS/snapshot.json`).

| Item | Source |
|---|---|
| Ally life, minion damage, armour, evasion per minion level (1 to 100) | `DefaultMonsterStats` columns `AllyLife`, `MinionDamage`, `Armour`, `Evasion` (monsters use `MonsterLife` and `Damage`, see `catalog/monster_stats.py`) |
| Gem level to minion level (40 rows, level 10 gives 20) | `MinionGemLevelScaling` |
| Variety life percent, damage percent, attack time (ms), base critical chance (`AttackCrit`: 0.05, Hyena 0.08), basic attack effect | `MonsterVarieties` rows whose id has `PlayerSummoned` (69) or that a summon skill's art row names (16 more) |
| Variety own monster mods (e.g. Raging Spirits +40% attack speed final, `MonsterSummonedSkullFastAttack1`) | `MonsterVarieties` `Mods`, `Mods2`, `Special_Mods`, `Part1_Mods`, `Part2_Mods`, `Endgame_Mods` |
| Skill-to-variety links the client holds | the rules of the section below; `Data.variety_of` gives the variety of 46 of the 62 player summon skills |
| Type: armour and evasion percent, damage spread, "base damage ignores attack speed", resistance rows | `MonsterTypes`, `MonsterResistances` |
| Minion intrinsic stats: attack damage bonus 70 (crit), `global_always_hit`, stun duration | `PlayerMinionIntrinsicStats` |
| Monster critical damage bonus 30 | Monster.ot (`catalog/client_constants`) |
| Which parent stats reach a minion, and for which minion types | `MinionStats` (422 rows; the column named `MinionStat` is the parent's stat, `PlayerStat` the minion's) |
| Limit stat and active count stat of each minion type | `MinionType` |
| Count, duration, conversions, damage multipliers, flags of a minion skill | the stat sets of the 132 skills with a minion type (`GrantedEffectStatSets`, `GrantedEffectStatSetsPerLevel`) |
| Spirit reserved per gem level | `GrantedEffectsPerLevel.Reservation` |
| Basic attack: no stat of its own and a zero set multiplier, so the weapon hit at its full damage | the variety's `GrantedEffects` (18 of 84 effects) |

## What the model does

1. `minion_level(gem level)`: the client table. `minion_skill_gem_level_+` adds to the gem level first.
2. `defences`: life = floor(ally life x variety life percent / 100) plus flat life, times the increased life, rounded down. Armour and
   evasion = level value x type percent / 100, rounded half up (a type percent of 0 leaves the level value). Resistances = type row plus
   modifiers, capped at the Monster.ot maximum (elemental caps plus `minion_maximum_all_elemental_resistances_%`).
3. `base_hit`: floor(minion damage of the level) x variety damage percent / 100, times the attack time in seconds unless the type ignores
   it, spread by the type's damage spread both ways, each end rounded down.
4. `hit`: the physical range goes through `combat.conversion` (the skill's `minion_skill_<from>_damage_%_to_convert_to_<to>` and the
   parent's gain-as rows), `catalog.hit_supports.scale` (increased damage, physical increased, the skill's more multipliers), each end
   rounded half up, then `combat.typed_hit.expected` (crit chance and damage, `combat.mitigation` for the enemy). A minion attack always
   hits because the client says so (`global_always_hit`); a client without it is refused.
5. Attack time goes through `combat.timing.resolve` (a ceiling in microseconds). `timed` replays the attacks with the encounter model
   (`combat.encounter.simulate`); identical minions act independently, so the total is the replay times the count.
6. `damage_taken`: a typed hit against the minion's armour and resistances through `combat.mitigation`.
7. `summon`: minions per use, the limit (the limit stat of the minion type, as the skill sets it, plus limit stats from the parent),
   duration (whole 33 ms server ticks, rounded up), spirit reserved at the gem level after reservation efficiency, and the flags
   `is_resummoning_minion`, `base_deal_no_damage` and `display_statset_no_hit_damage` (reported only). The gem level passed is the
   level the skill is used at, the parent's minion skill levels included: level stats and reservation come from it.
8. `collect`: sums the parent's `(stat, value)` pairs for one minion type and skill. A stat the model does not apply is returned in
   `unread`; one the client limits to other minion types or skills is returned in `out_of_scope`. Applied stats: `minion_damage_+%`,
   `minion_physical_damage_+%`, minion maximum life (all, zombie, skeleton, spectre), flat zombie and spectre life, minion attack speed
   (and attack and cast speed, skeleton), crit chance, crit damage bonus, elemental, single element and chaos resistances, the
   elemental resistance maximum (the cap is Monster.ot `base_maximum_all_resistances_%`), physical gain as cold, lightning and chaos, minion skill gem levels, minion duration, reservation
   efficiency (minion, undead minion), the companion stats (maximum life, attack speed, elemental and chaos resistance, for skills with
   the Companion type), and the limit stats of the minion types.

## Skill to variety link (#356)

Snapshot `catalog.minion_links/2` (`catalog/minion_links.py`, `docs/evidence/MINIONS/links.json`, build 27491293). Rules, tried in this
order; `declared` skips them all. 62 player summon skills (the primary effect of a skill gem with `CreatesMinion`, `Companion` or
`CreatesShades`) of the 132 minion skills:

| Rule | Client data | Skills |
|---|---|---|
| `variety_hash` | stat `spectre_monster_variety_hash` equals `MonsterVarieties.HASH16` of exactly one variety. The executable reads it that way: 16 bit value, table `MonsterVarieties.dat`, function 0x21b11a0 | the 5 Rogue Exile spectre and beast skills (not gems); varieties outside the player summoned set |
| `display_type` | stat `display_minion_monster_type` is the key of `DisplayMinionMonsterType`; only 31 has a row | Summon Ancestral Warrior |
| `character_class` | a minion type named like a `Characters` column (`DeadRinger`; `Clone`, `MirageWarrior` match no skill) takes that column's variety for the declared class | Dead Ringer (12 varieties, one per class) |
| `spectre_override` | the declared monster, mapped by `SpectreOverrides` when its row has a spectre (200 rows), else itself | Summon Spectre |
| `art_variation` | the skill's `SkillArtVariations` row lists the art of its minions (`MonsterVarieties`, rows of `MonsterVarietiesArtVariations`): one for all skills of the row, or one per skill in the same order (the 8 Summon Skeletal skills). The first variety of the base art row is the minion without a cosmetic | 45 skills: Raise Zombie and Husk, the Summon Skeletal skills, Raging Spirits, Unearth, the companions, djinn, beetles, offerings and others |

Resolved by a rule: 48 of 62 gem skills (46 fully; Dead Ringer needs the class, Summon Spectre the monster).

How the client uses the art row: 0x1c22e50 picks the art of a skill by its `skill_art_variation` stat (0 without a cosmetic), 0x1c0f5a0 fetches
the `SkillArtVariations` row, and 0x22fb020 and 0x21c7a60 look the monster art up by (variation, id). It is a link of the art; that the server
spawns the same variety is not visible in the client. Two independent checks agree: the `display_type` rule names the same variety for
Summon Ancestral Warrior, and the oracle below agrees on all 28 skills it names. A skill whose displayed name starts with `[DNT]` is
left out: the row of Summon Bloodbound Courtesan points at the skeleton warrior, a placeholder.

One conflict in the client: the art rows of Squire Companion and Summon Mercenary Companion name `Companions/SquirePlayerSummoned`, while the one row of
`MercenaryCompanionVarieties` (Squire) names `SummonedMercenaryCompanionClone`. No code was found that ties that row to a skill, so the art row is
used. Neither gets a dps here; if the clone is what spawns, their survival numbers are for the wrong monster.

Unresolved, so declared (14): Summon Beast, Tame Beast and Soul Crystal (any monster), Grave Command, Ancestral Spirits (four monsters), Summon
Bloodbound Courtesan, and Bloodstalker, Curtain Call, Duplicity, Into the Shadows, Shadow Assault, Shadow Extraction, Shadowstep, Shroud, whose
rows name no monster art.

"Variety set by level": nothing in the client says so (`MinionGemLevelScaling` is gem level to minion level only;
`SkillTotemVariations.TotemSkinId` is a cosmetic skin of a totem). `minions.resolve_variety` refuses a variety the snapshot lacks (the hash
varieties, Dead Ringer).

An earlier version of this page said 59 of the 62 have no link and that no string of the executable names a player summoned variety. Both were
wrong: that search looked for the varieties and their HASH16 and missed the art tables, which hold row numbers, and the executable has 5
`Metadata/Monsters/Skeletons/PlayerSummoned/...` strings (used by 0x16daf40 and 0x1e609d0, not to spawn a minion of a skill).

Tables near the summon skills that are not a skill link: `MercenaryCompanionVarieties` (one row, Squire, to `SummonedMercenaryCompanionClone`, keyed
by 45829 which matches no skill, variety or hash), `SkillTotemVariations` (11 totem skills), `SummonedSpecificMonsters` (read with
`alternate_minion`, monster skills), `GrantedEffects.MinionType` (limit group). The function at 0x276d310 reads `display_minion_monster_type` and
`display_minion_monster_level` for the skill panel life and returns 0 when the type has no row, so values 1, 2, 8 and 20 are display groups.

Oracle: PoB 0.26.0 names the minion of 33 skills (`scripts/check_minion_links_pob.py`, `docs/evidence/MINIONS/varieties.json`). Each is
matched to the client varieties on life, damage, attack time, damage spread, the attack speed flag and name. The client resolves 28 of the 33 and
the variety is among PoB's candidates every time. The other 5 are Ancestral Spirits and four Living Lightning triggers, which have no art row.

## Declared inputs (what the client does not state)

* The variety of a skill no rule above resolves (`Data.variety_of`, `catalog.minion_links`, `minions.resolve_variety`); a declared variety always
  overrides the rule.
* The enemy and the resistance tier (the five columns of a resistance row are not described; the minion rows hold the same value in
  the first four).
* The number of minions and the gem level.

## Model choices (for #135)

* Rounding: ally life x life percent rounds down, then the increased life rounds down; armour and evasion round half up; each end of a
  hit range rounds half up after the modifiers. These came from the oracle runs, not from the client.
* A type armour or evasion of 0 leaves the level value (oracle: 89 for a zombie, 45 for a Rhoa with 50).
* The increased critical damage bonus multiplies the bonus (30 + 70), as the client text says "increased Critical Damage Bonus".
* A stat with a virtual namesake in `MinionStats` (`virtual_minion_damage_+%`) is the total of the real stat and its contributors;
  only the real stat is read. `minion_attack_and_cast_speed_+%` has no map row: the client text applies it to every minion.
* Gain-as rows come from the parent's minion stats and use `combat.conversion` (base before conversion).
* Identical minions do not interact: the count multiplies one replay. A pack companion (Wolf Pack) is one companion for the limit
  (keyword `PackCompanion`); its pack size is a level stat and is not read.
* Not read: companion movement speed and the other companion stats of the map, minion accuracy (attacks always hit), area of effect, movement and resummon speed, command skills, ailments on hit,
  minion spells and attacks with stats of their own (a variety without a basic attack is refused), block, energy shield from life.

## Oracle

`scripts/check_minions_pob.py` runs PoB 0.26.0 headless (`pob2mcp.engine.Pob2Engine` on `runs/p12-dev`, not the MCP server) through
`scripts/pob_minion_runner.lua` and compares 455 fields over 27 scenarios (Raise Zombie at gem levels 1, 10, 20, Raging Spirits,
Unearth, Ravenous Swarm, Wolf Pack, Rhoa Mount, and modifier sets): level, life, armour, evasion, four resistances, spirit, duration,
limit, attack speed, crit chance and bonus, each damage range before the enemy, and the average hit after the enemy's armour and
resistance. 0 mismatches, no known differences (the Raging Spirits +40% attack speed is the variety's `Special_Mods` entry). Evidence: `docs/evidence/MINIONS/parity.json`. PoB's minion level, spectre and
beast skills (a 25% hidden damage constant) and item-only skills (Skeletal Warriors) are not in the comparison.

## Coverage map

Rerun with the client (`docs/evidence/COVERAGE-MAP`): overall 16.09% to 17.37% (4646 to 5013 modeled units), skills 9.04% to 9.81%,
mods 22.67% to 23.80%, passives 12.51% to 14.96%, balanced 13.46% to 14.55%. The minion package falls from 1471 to 1284 unmodeled
units. The resummon and no-hit flags are reported by `summon` but no score reads them, so they are not claimed. See `docs/specs/coverage-map.md` for how a minion stat is claimed.

## Reproduce

```
PYTHONPATH=pob2-optimizer python -m pob2opt.catalog.minion_links --install <game> --tools <tools> --out docs/evidence/MINIONS/links.json
PYTHONPATH="pob2-optimizer;scripts" python scripts/check_minion_links_pob.py --pob2-mcp ~/PycharmProjects/pob2-mcp --pob-root runs/p12-dev --out docs/evidence/MINIONS/varieties.json
PYTHONPATH=pob2-optimizer python -m pob2opt.catalog.minion_stats --install <game> --tools <tools> --out docs/evidence/MINIONS/snapshot.json
PYTHONPATH="pob2-optimizer;scripts" python scripts/check_minions_pob.py --install <game> --tools <tools> \
  --pob2-mcp ~/PycharmProjects/pob2-mcp --pob-root runs/p12-dev --out docs/evidence/MINIONS/parity.json
```

Tests: `tests/unit/test_minions.py`, `tests/unit/test_minion_links.py`, `tests/unit/test_coverage_map.py`.
