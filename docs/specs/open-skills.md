# Refused skills and weapon bases (#391)

The opt-in has the rule suffix `+open`. Census: `scripts/refused_skills.py`, result and counts in `docs/evidence/OPEN-SKILLS/`.

`from_client(hashes={..., "open_skills": <hash>})` loads `catalog.open_skills/1`. Without it every score, rule id and digest is as before, except for
the next section.

## Default: a stat set that deals no damage

`catalog.no_damage` lists the stat sets with `base_deal_no_damage` (client `deal_no_damage`, 0x2703bc0). `ClientScorer` refuses such a set, and
the reason names the sets of the skill without the flag. It does not switch to another set: the caller picks it with `Build.part`. Before this,
the hit took the weapon damage for it.

- The flag is only in `GrantedEffectStatSets.ImplicitStats`. A flag in a constant, a level row, a gem quality or a support stops the capture.
- A later set has the flag of the primary set unless its `IgnoredStats` name it.
- The list is read from the client on each `from_client` call and must be of the same Steam build as the damage snapshot. It is not in `pins`:
  a pin would change the digest of every score, and the list can only refuse.
- A hit from a declared base damage (Dreamer's Wrath) is not checked: its damage does not come from the stat set.

## Snapshot

| Field | Source | Meaning |
|---|---|---|
| `display_only` | `Mods`, `ModFamily`, `BaseItemTypes.Implicit_Mods`, `WeaponTypes`, `ModGrantedSkills` | Weapon implicits with no stat, no granted effect, no granted skill and only the family `DisplayOnlyCharacterSkill`. They print the skill the class gives. A weapon implicit without stats that does not fit this stops the capture |
| `skills` | `GemEffects`, `GrantedEffects`, `GrantedEffectStatSets`, `GrantedEffectStatSetsPerLevel` | The stat ids of every stat set of every non-support gem effect, with the ids a later set ignores |
| `lucky_rolls` | `KeywordPopups.Lucky` | 2. The wording is pinned by hash |

## Rules

1. Display-only implicits are skipped. They refused every spear base and most one-handed swords (`SpearImplicitDisplaySpearThrow1`,
   `SwordImplicitDisplayOffHandParry1`).
2. An implicit stat that the default hit skips (`implicits._NEUTRAL`: sockets, weapon range, ...) is skipped the same way, without a row. A base
   that is ranked by default stays ranked.
3. An implicit stat that leaves the hits of a use as they are (`combat.open_skills.BASE_STATS`) is skipped and listed in `Score.refused` as
   `base:<base id>` with what is left out. It counts as an unread unit, so it lowers the coverage.
4. Any other stat that is not read keeps the base refused. That includes stats that add hits: the ancestral boost of Strikes and the repeated
   Final Strike.
5. `physical_damage_is_lucky`: the mean of the physical part is `min + (max - min) * 2/3`.
6. A base damage type that starts at 0 is kept (one spear deals 0 to 133 Lightning).
7. `MeleeSpearOffHandPlayer` and `MeleeSwordShieldPlayer` are refused. The client tables ask for a spear or a one-handed sword only. No table says
   what the other hand must hold, or which hand hits.
8. `Score.gaps` lists every stat of the scored stat set that the hit does not read. It is a report: it does not lower the coverage.

A later stat set has the stats of the primary set without its `IgnoredStats`, and its own.

`global_always_hit` is not read here: the block score reads it for the scored skill (docs/specs/block.md). `gaps` lists it.

## Model choices

- Opt-in, because the default refuses these bases in the pinned parity set, and three of its rows would change.
- `gaps` is outside the coverage. Counting it would lower the coverage of every skill that is already accepted.
- Lucky physical damage is an unverified approximation. The keyword text says the better of two rolls is used; the client has no reader of this stat
  in the stat index, so its roll is not known. Two assumptions:
  - The roll is continuous. With whole numbers the mean is slightly higher: 60.16 instead of 60 for 38 to 71.
  - The final physical part is lucky, for spells and for the other hand too (the stat is not local). Physical damage converted to another type
    gets no luck.

## Not modeled

- Lucky physical damage in the ailment and stun scores: they use the plain range.
- Damage stats of a skill that only `gaps` shows, such as more damage at a distance (Rake) or in the first half second of a hazard (Spearfield).
