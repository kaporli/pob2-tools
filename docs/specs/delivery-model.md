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

* Mode (**declared**, default contact for a skill with the Projectile type, else area; in the standard mode the blast of a projectile skill is an area
  use, `docs/specs/hit-kind.md`). An area use reads the area stats only; a contact use
  reads the projectile, pierce, chain and fork stats only. A stat that changes nothing for the mode is listed as skipped, not consumed.
* Counts (**model choice**: the skill's counts and the mods' add; floored at 1 projectile and at 0 pierce, chains and forks). Projectiles:
  skill count (or override) + added + Surpassing roll (**client**: floor(p/100) plus a p mod 100 chance) + 2 times the capped
  "2 additional projectiles" chance. Pierce: skill + added + Surpassing roll; `always_pierce` (skill flag or `base_arrows_always_pierce`)
  pierces every target of the layout. Chains: skill + added + capped chance; none for `CannotChain` or the flags `base_projectiles_cannot_chain`
  and `skill_cannot_chain_from_enemies` (mod chains included, **client** flags of the /4 snapshot). Forks: the skill's forks, or 1 when a mod
  forks the projectile or the fork chance rolls; additional forks add only to a forking projectile; "an additional Projectile when Forking"
  adds one fork with its chance. `projectiles_cannot_fork` blocks all forks and the fork stats.
* Rolls (**client**, executable). The additional projectile chances (reads at 0x1d7c05c and 0x1d7c0ca), the chain chance
  (`additional_chain_chance_%`, read at 0x1d7c2a6) are rolled once per use in the function at 0x1d7bf80; the pierce chance (0x1cf376c)
  and the fork chance (0x1cf395e) once per use in the function at 0x1cf3390. Both write to the skill's action object, the same object that
  holds the use's added projectile count (+0x3c4) and added chains (+0x3cc); the pierce roll adds to +0x6e0, which the getter at 0x1cf8250
  adds to `projectile_number_of_targets_to_pierce` for every projectile of the use. The projectile and chain rolls draw 0 to 99
  (0x14063b190 with 0 and 99) and succeed when the chance is above the draw; the pierce and fork rolls pass the chance to a roll callback
  (+0x10 of the object at +0x38 of the caller's state; not disassembled). A Surpassing chance adds floor(p / 100) first and rolls the rest
  (division by 100 at 0x1cf377e and 0x1d7c07a). So every projectile of a
  use shares the rolls, as the model computes them. The expectation is exact over every combination.
  The extra projectile when forking is rolled at each fork event (0x1d023f0 in the fork function at 0x1d022c0: 2 projectiles, 3 when the
  roll succeeds; base fork angle pi/2 radians stored at 0x1d022f3, scaled by `forking_angle_+%`). The model rolls it once per use
  (**model choice**): exact for one projectile and while the layout does not cap the targets.
* Hits: `geometry.resolve_use` for each combination (nearest targets up to the ceiling, or the path model with `Scenario.paths`).
  Without `projectiles_can_shotgun` a target takes at most one hit of a use (**client**). With it, extra projectiles go to the selected targets
  round-robin, nearest first (**model choice**, the existing geometry stacking). The flag is read by a virtual getter at 0x1d0d5b0 (five
  vtables); how the hit code spreads shotgunning projectiles was not traced. Under the stacking rule, pierce adds no hit once the
  selected targets outnumber the projectiles (**model choice**, disclosed: Incendiary Shot, 10 projectiles, pierce 1, 6 targets gives 10 hits
  with or without the pierce).
* Fork (**client**, KeywordPopups row 68): a projectile forks into two the first time it collides and does not pierce that target. The
  ceiling is 1 + (1 + forks) x (1 + pierce + chains) targets per forking projectile (`combat.delivery.Delivered`). The path model pierces
  before it forks, so a skill that forks and pierces is refused there.
* Area: the `area_inc` stats in scope are INC rows of the area multiplier, with the skill's own area stats and its supports
  (`skill_geometry(own_area=True)`); the radius follows `docs/specs/scenario-geometry.md`.
* Score: `dps` = community dps x expected hits on the primary target per use; `total_dps` = community dps x expected hits on all targets.
  The community dps is one hit per use on one target.

* Grenades. A skill with both flags `projectiles_crossbow_barrage` and `crossbow_barrage_uses_manual_cooldown_each_time` (the player's grenades) fires its
  projectiles one after the other, and the next one only while a use of its cooldown is free (**client**, 0x1cf5410, 0x222e940). That holds for every
  projectile whatever adds it: the loop runs to the skill's whole number of projectiles (0x1cf7aa0, with the added ones from 0x1cf7880), at most the uses
  the cooldown stores (0x2762630). That a shot takes the use it asks for is inferred: the code that takes it was not found. So a use has at most
  `recovered uses per second / attacks per second` projectiles, and extra ones add nothing while the cooldown sets the pace; they are then listed as
  skipped. The primary target counts one hit per use, a lower bound. A skill without the second flag pays nothing for more projectiles.

## Coverage

Every vocabulary stat, the skill flags (`SKILL_STATS`) and the support stats read through `skill_geometry(supports=)`
(`SUPPORT_STATS`) are `partial` (`combat.delivery.partial_claims`, with the case as the reason): each is read only in a case (a skill kind,
the Projectile type, a skill that can chain, an area or a contact use, a support that can support the skill), as the leech model counts
its scoped stats. `claims()` (modeled) is empty.
In the standard mode the stat set, not the types, says whether a use fires projectiles or arrows and how many: `docs/specs/hit-kind.md`.

## Not modelled

The time between the grenades of one attack; Return, Split, terrain chains; projectile speed and travel time; projectile range; the final multipliers of the counts
(`combined_projectile_count_+permyriad_final`, `combined_chain_count_+%_final`); local weapon delivery stats; conditional delivery stats
(phasing, melee hit recently, while moving); per-skill delivery stats (Tornado Shot, Rain of Arrows, Volcano and others); melee range and
strike distance; jewel radius stats; support stats outside the geometry snapshot (for example the pierce chance of a support).
