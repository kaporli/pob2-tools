# Refused skills and weapon bases (#391, opt-in)

Rule suffix `+open`. Census: `scripts/refused_skills.py`, result and counts in `docs/evidence/OPEN-SKILLS/`.

`from_client(hashes={..., "open_skills": <hash>})` loads `catalog.open_skills/1`. Without it every score, rule id and digest is as before.

## Snapshot

| Field | Source | Meaning |
|---|---|---|
| `display_only` | `Mods`, `ModFamily`, `BaseItemTypes.Implicit_Mods`, `WeaponTypes`, `ModGrantedSkills` | Weapon implicits with no stat, no granted effect, no granted skill and only the family `DisplayOnlyCharacterSkill`. They print the skill the class gives. A weapon implicit without stats that does not fit this stops the capture |
| `skills` | `GemEffects`, `GrantedEffects`, `GrantedEffectStatSets`, `GrantedEffectStatSetsPerLevel` | The stat ids of every stat set of every non-support gem effect, with the ids a later set ignores |
| `lucky_rolls` | `KeywordPopups.Lucky` | 2. The wording is pinned by hash |

## Rules

1. Display-only implicits are skipped. This opens every spear base (one needs rule 4 too) and most one-handed swords (`SpearImplicitDisplaySpearThrow1`,
   `SwordImplicitDisplayOffHandParry1`).
2. An implicit stat that does not change the damage of one hit is skipped, and listed in `Score.refused` as `base:<base id>` with what is left
   out. It counts as an unread unit, so it lowers the coverage. The list is `combat.open_skills.BASE_STATS`. Any other unknown stat keeps the
   base refused.
3. `physical_damage_is_lucky`: the mean of the physical part is that of the better of two even rolls, `min + (max - min) * 2/3`.
4. A base damage type that starts at 0 is kept (one spear deals 0 to 133 Lightning).
5. A stat set with `base_deal_no_damage` is refused: "the stat set deals no damage" (client `deal_no_damage`, 0x2703bc0). The default scores
   such a set with the weapon damage.
6. A stat set with `global_always_hit` or `base_skill_cannot_be_avoided_by_dodge_roll_or_evaded_or_blocked` has a hit chance of 100 (client
   0x275ce60). The default uses the accuracy.
7. `Score.gaps` lists every stat of the scored stat set that the hit does not read. It is a report: it does not lower the coverage.

A later stat set has the stats of the primary set without its `IgnoredStats`, and its own.

## Model choices

- Opt-in, because the default refuses these bases in the pinned parity set, and three of its rows would change.
- `gaps` is outside the coverage. Counting it would lower the coverage of every skill that is already accepted.
- An even spread between the ends of the damage range, as the plain mean has. The Lucky rule reads the final physical part, so it holds for
  spells and for the hits of the other hand: the stat is not local.
- The coverage of a base that already scored can fall with the opt-in (its skipped implicits are now listed). Its dps changes only by rules 3, 5
  and 6.

## Not modeled

- Ancestral boost of a Strike: the two echoes and their period (`local_weapon_implicit_strikes_are_ancestral_boosted_once_every_x_ms`). The
  Strike's score is too low by them.
- The repeated Final Strike (`repeat_last_step_of_combo_attack`): a score is of one stat set, not of the combo.
- Lucky physical damage in the ailment and stun scores: they use the plain range.
- Damage stats of a skill that only `gaps` shows, such as more damage at a distance (Rake) or in the first half second of a hazard (Spearfield).
