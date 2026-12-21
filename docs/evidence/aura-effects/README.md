# Aura and buff effects evidence (#351)

Kind of evidence: a dev run of the engine on the live client (Steam build 27491293). No Path of Building data. Spec: `docs/specs/aura-effects.md`.

`real-score.json`: `scripts/check_aura_score.py`. `granted-links.json`: every granted link of the live client (38 on 22 skills) with the own buff row
that admits it (`docs/specs/aura-effects.md` choice 1).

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
| node with 20% increased Presence Area of Effect | | | | Presence 4.3 m (sqrt(1.2) = 1.0954, cut to 1.09; 40 units x 1.09 = 43.6, cut to 43) | 4.0 m |

The `+buffs` column shows that the buff layer alone does not reach the defences, which is what this change adds. Warmth's regeneration changes
the survival timeline (`survival.recovery`), not the EHP. The Spirit evidence of #359 (`docs/evidence/spirit-reservation/real-score.json`) was
rerun on this branch: rows equal, only the `spirit` pin moved (snapshot schema `/2`).

Reproduce:

```
PYTHONPATH="pob2-optimizer;scripts" python scripts/check_aura_score.py --install <game> --tools <tools> --json docs/evidence/aura-effects/real-score.json
```
