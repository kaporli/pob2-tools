# Skill delivery model (#361, opt-in)

`ClientScorer.score_delivery(build, enemy, scenario)` scores a build's skill delivered to a declared target layout: projectile count,
pierce, chain, fork and the area radius decide the hits each target takes per use. `score()` and every digest are unchanged: the
method needs the hashes `delivery` (`catalog.delivery/1`) and `skill_geometry` (`catalog.skill_geometry/4`) in `from_client`, and the
rule id gains `+delivery` on its result only. Code: `catalog/delivery.py`, `combat/delivery.py`, `evaluation/client_score.py`.
Evidence: `docs/evidence/delivery/`. Geometry it builds on: `docs/specs/scenario-geometry.md`.

## Client data (`catalog.delivery/1`)

| What | Source |
|---|---|
| One projectile of a group hits a target "unless otherwise specified" | KeywordPopups `Projectile` |
| A Surpassing chance occurs once per 100% and rolls the rest; other chances cap at 100% | KeywordPopups `Surpassing` |
| A forking projectile splits into two at its first collision | KeywordPopups `Fork` |
| Pierce and Fork take priority over Chain; a chain does not hit a target twice | KeywordPopups `Chain` |
| Split range 6 m (recorded, not used) | KeywordPopups `Split` |
| The role and scope of each mod and passive stat (`VOCAB`, 28 stats) | English wording in `Data/StatDescriptions/stat_descriptions.csd`; a wording that changes refuses the capture |
| `projectiles_can_shotgun`, `always_pierce` per skill and part (150 effects) | GrantedEffects -> GrantedEffectStatSets ImplicitStats / ConstantStats (StatSet, then AdditionalStatSets); `projectiles_can_shotgun` is CharacterPanelStats row 557 `Shotgun` |
| Skill counts, radius, chain range, supports, fork flags, skill types | `catalog.skill_geometry/4` |
| Which stats feed the client's derived counts | executable registrations, `catalog.delivery.EXECUTABLE` (RVAs in the evidence README) |

Scope words map to ActiveSkillType ids: Attack, Spell, Bow (Arrows, Bow Attacks), Lightning, Grenade, Melee. Gate types:
`Projectile` (projectile roles need it), `ProjectilesNumberModifiersNotApplied` (added projectiles skipped), `CannotChain` (chains skipped).

## Model (`combat/delivery.py`)

Marked **client**, **model choice** or **declared**.

* Mode (**declared**, default contact for a skill with the Projectile type, else area). An area use reads the area stats only; a contact use
  reads the projectile, pierce, chain and fork stats only. A stat that changes nothing for the mode is listed as skipped, not consumed.
* Counts (**model choice**: the skill's counts and the mods' add). Projectiles: skill count (or override) + added + Surpassing roll
  (**client**: floor(p/100) plus a p mod 100 chance) + 2 times the capped "2 additional projectiles" chance. Pierce: skill + added + Surpassing
  roll; `always_pierce` (skill flag or `base_arrows_always_pierce`) pierces every target of the layout. Chains: skill + added + capped chance.
  Forks: the skill's forks, or 1 when a mod forks the projectile or the fork chance rolls; additional forks add only to a forking projectile;
  "an additional Projectile when Forking" adds one fork with its chance. `projectiles_cannot_fork` blocks all forks.
* Rolls (**model choice**): each chance is rolled once per use, independently; the expectation is exact over every combination. The client
  text does not say whether pierce is rolled per target or per projectile.
* Hits: `geometry.resolve_use` for each combination (nearest targets up to the ceiling, or the path model with `Scenario.paths`).
  Without `projectiles_can_shotgun` a target takes at most one hit of a use (**client**). With it, extra projectiles go to the selected targets
  round-robin, nearest first (**model choice**, the existing geometry stacking).
* Area: the `area_inc` stats in scope are INC rows of the area multiplier, with the skill's own area stats and its supports
  (`skill_geometry(own_area=True)`); the radius follows `docs/specs/scenario-geometry.md`.
* Score: `dps` = community dps x expected hits on the primary target per use; `total_dps` = community dps x expected hits on all targets.
  The community dps is one hit per use on one target.

## Coverage

`combat.delivery.claims()` (modeled) and `partial_claims()` (read only for one skill kind, as the leech model does for its scoped stats),
`SKILL_STATS` (the two skill flags) and `SUPPORT_STATS` (support counts and area stats read through `skill_geometry(supports=)`).
Recognition flags of a skill (`base_is_projectile`, `projectile_uses_contact_position`, `skill_can_fire_arrows`, ...) are not claimed:
they only recognise a skill.

## Not modelled

Return, Split, terrain chains; projectile speed and travel time; projectile range; the final multipliers of the counts
(`combined_projectile_count_+permyriad_final`, `combined_chain_count_+%_final`); local weapon delivery stats; conditional delivery stats
(phasing, melee hit recently, while moving); per-skill delivery stats (Tornado Shot, Rain of Arrows, Volcano and others); melee range and
strike distance; jewel radius stats; support stats outside the geometry snapshot (for example the pierce chance of a support).
