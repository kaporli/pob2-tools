# Refused skills and weapon bases (#391): evidence

Spec: `docs/specs/open-skills.md`. Base 856ce70, Steam build 27491293. From the repository root, `PYTHONPATH` = `pob2-optimizer` and `scripts`:

```powershell
python scripts/refused_skills.py --install $game --tools $tools --json docs/evidence/OPEN-SKILLS/census.json
```

`census.json` holds client ids and the reasons as the code raises them. `before` is the default, `after` adds the `open_skills` snapshot; `as before`
means equal. Method: a level 90 character without items other than the weapon, gem level 20 (or the highest below), a bare enemy, every stat set, every
weapon class the skill can use with the plainest base of the class. A skill counts as scored when any stat set scores with any class.

## Counts

| | Total | Before | After |
|---|---|---|---|
| Skills (non-support gem effects) | 965 | 162 | 178 |
| Stat sets that score | | 212 | 244 |
| Weapon bases | 456 | 191 | 248 |
| of which spears | 37 | 0 | 37 |
| of which one-handed swords | 27 | 1 | 21 |

Of the 248 bases, 165 are ranked on this bare build (13 of 37 spears, 9 of 21 one-handed swords). The others have an implicit stat the hit does not
read, and with no other modifier worn that one unit puts the coverage at 0. `unread` in `census.json` names it per base.

`before` already has the default refusal of stat sets that deal no damage. Without it five more sets scored (217) and one more skill (163,
`NightmarePlayer`): see the last findings. 16 skills are new with the opt-in.

## Groups of refused skills

By the first reason, which hides later ones. "Other branch" follows the skill's client types.

| Reason | Before | After | After, no other branch |
|---|---|---|---|
| no direct hit tag | 360 | 360 | 136 |
| missing weapon or unsupported requirement | 194 | 194 | 62 |
| missing payment components | 61 | 63 | 29 |
| the stat set deals no damage | 45 | 43 | 35 |
| no resolved spell damage | 42 | 42 | 12 |
| skill damage conversion refused | 37 | 37 | 14 |
| weapon base: no stats | 25 | 0 | 0 |
| the skill consumes charges | 9 | 16 | 14 |
| manual gem without special timing | 8 | 8 | 0 |
| unsupported cost type, unit or amount | 8 | 8 | 5 |
| unsupported cooldown profile | 3 | 5 | 4 |
| channel duration is unresolved | 4 | 4 | 3 |
| unresolved spell multiplier | 4 | 4 | 0 |
| unresolved primary stat level | 3 | 3 | 1 |

Refused bases after: 91 of a class the hit does not take (Crossbow 38, Talisman 31, TrapTool 22), 72 an unknown implicit stat, 37 an unmodeled hit
modifier, 4 a crit modifier, 2 a base without damage, 1 several damage conversions, 1 fishing rod (no skill can use it).

## Skills without a hit of their own

360 have no Hit type. `needs` in `census.json` says what each needs, `layers` which opt-in model of main takes it, and what that model leaves unread.
Only `Build.buffs` is run; for the other models it says that the skill is in their snapshot. `Build.buffs` with 0 rows means the skill is accepted
there and nothing of it reaches the score. No skill without a hit is closed here.

## Searches

In the stat index of the executable (`exe_stat_index.py` of #374): `stat <id>` for each id below, `stat lucky` and `stat ancestral_boost` for the key
words, and `func <address>` for the functions.

- The two display-only implicits have no stat, granted effect or `ModGrantedSkills` row in the client tables. The capture checks it on every run.
- `physical_damage_is_lucky`: in the client text, no reference found by id. The client counts lucky attack damage as extra rolls
  (0x277c1a0).
- `base_damage_%_deflected` is read at 0x27f8520 (deflection), `repeat_last_step_of_combo_attack` at 0x22125c0,
  `leech_%_blood_loss_of_target_on_kill` at 0x198a240 (recovery).
- `local_weapon_implicit_strikes_are_ancestral_boosted_once_every_x_ms`: no reference by id in the stat index, only its main and off hand aliases.

## Stat sets that deal no damage

- 653 effects have a flagged set, 269 of them gem effects. Tables with `base_deal_no_damage`: `GrantedEffectStatSets.ImplicitStats` (643 rows) and
  `IgnoredStats` (40), `BuffDefinitions` (7 buffs of encounters and states such as the grace period), `CharacterPanelStats`, `MinionStats`. No constant,
  level row, quality stat, support or item mod has it.
- The default gave five of them a dps: the first sets of FrozenLocus, RollingSlam, Sandblast and TempestBell, and the only set of Nightmare. It now
  refuses them. No other stat set of the census changed.
- The other inputs of `deal_no_damage` (0x2703bc0) are on no gem effect. `base_deal_no_spell_damage` is on FeastOfFlesh, which has no Hit type.
  Item mods that stop damage (all spells, critical or non-critical strikes, non-elemental damage, all but one weapon) are not read by the hit: they stay
  unread units of the coverage.

## Found on the default, not changed

The default uses the accuracy for skills that always hit.

## Open

- Spear and bow skills that consume Frenzy Charges (the charge model reads Power Charges only).
- Attacks without a weapon requirement (90), Crossbow (28) and Talisman (21) skills.
- The rest of the groups above.
