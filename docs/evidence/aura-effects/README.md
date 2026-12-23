# Aura and buff effects evidence (#351)

Kind of evidence: a dev run of the engine on the live client (Steam build 27491293). No Path of Building data. Spec: `docs/specs/aura-effects.md`.

`real-score.json`: `scripts/check_aura_score.py`. `granted-links.json`: every granted link of the live client (38 on 22 skills) with the own buff row
that admits it (`docs/specs/aura-effects.md` choice 1); `OngoingBuffVariations` gives the same granted stat for the 8 links it also holds.

In `real-score.json`, a Witch (level 90, Arc, campaign rewards) against a level 82 enemy that hits with every damage
type, scored twice: with the buff layer only (rule `...+buffs+leech+spirit`, the buff rows reach the hit) and with the aura effects (`...+auras`).
Snapshot hashes are in the file (`auras` `a4d9dc60...`, `spirit` `82718f29...`).

| Case | Fire, Cold, Lightning resistance | Energy Shield | Life regeneration /s | EHP with `+auras` | EHP with `+buffs` only |
|---|---|---|---|---|---|
| no buff | -50, -50, -50 | 0 | 0 | 879.49 | 879.49 |
| Purity of Fire 20 | -9, -50, -50 | 0 | 0 | 945.17 | 879.49 |
| Purity of Fire 20, declared uptime 0.5 | -29, -50, -50 (-50 + 41 x 0.5 = -29.5, truncated toward zero) | 0 | 0 | 911.94 | 879.49 |
| the three Purities 20 | -9, -9, -9 | 0 | 0 | 1111.13 | 879.49 |
| the three Purities, node with 5% increased Aura Magnitudes | -7, -7, -7 (41 x 1.05 = 43.05, 43) | 0 | 0 | 1125.59 | 879.49 |
| Discipline 20 ("+328 to Total Maximum Energy Shield") | -50, -50, -50 | 328 | 0 | 1067.73 | 879.49 |
| Discipline 20, the same node | -50, -50, -50 | 344 (328 x 1.05 = 344.4) | 0 | 1079.49 | 879.49 |
| Warmth 20 (2400 Life regeneration per minute, through the leech model) | -50, -50, -50 | 0 | 40 | 879.49 | 879.49 |
| node with 20% increased Presence Area of Effect | | | | Presence 4.4 m (sqrt(1.2) = 1.0954, cut to 1.09; 40 units x 1.09 = 43.6, rounded to 44) | 4.0 m |

The `+buffs` column shows that the buff layer alone does not reach the defences, which is what this change adds. Warmth's regeneration changes
the survival timeline (`survival.recovery`), not the EHP. The Spirit evidence of #359 (`docs/evidence/spirit-reservation/real-score.json`) was
rerun on this branch: rows equal, only the `spirit` pin moved (snapshot schema `/2`).

Reproduce:

```
PYTHONPATH="pob2-optimizer;scripts" python scripts/check_aura_score.py --install <game> --tools <tools> --json docs/evidence/aura-effects/real-score.json
```

## Coverage

Record regenerated against the live client on main a168bd1 (`docs/evidence/COVERAGE-MAP/coverage-map.json`); `--check-record` and `--baseline` against main's record pass.

| | main | with this change |
|---|---|---|
| overall (modeled units) | 30.69% (8860) | 30.80% (8891, +31) |
| partial units | 1184 | 1243 (+59) |
| auras, buffs and reservation | 11.93% (182 of 1525) | 13.97% (213 of 1525) |
| skills | 10.89% | 10.97% |
| mods | 38.32% | 38.41% |
| passives | 43.06% | 43.27% |
| balanced (mean of the four) | 25.70% | 25.79% |
| mechanic families (mean) | 25.30% | 25.36% |

A unit counts as modeled only when `ClientScorer` with `hashes={"auras": ...}` consumes it as a number in every build that holds it: a buff skill stat
whose statement becomes a defence row or a hit row, or grants Total Energy Shield (6 skill units: Purity of Fire, Ice and Lightning, Impurity,
Discipline, Transience); `aura_effect_+%` and `buff_effect_on_self_+%` on mods and nodes; and the reservation stats decoded from the executable
(`reservation_efficiency_-2%_per_1`, `unique_spirit_reservations_are_halved`, `tactician_spirit_reservation_+%_final_for_permanent_buffs`,
`buff_skills_spirit_reservation_efficiency_+%_per_100_maximum_life`, `base_life_reservation_efficiency_+%`).

Partial, with the reason in the record: Warmth's granted Life regeneration (needs the leech model as well); `presence_area_+%` and
`unique_double_presence_radius` (they change a score only through a presence-conditioned stat, a declared target distance and the condition keywords
snapshot).
