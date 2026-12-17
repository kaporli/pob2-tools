# Rotation replay (#159)

Base 2a61fec. From repo root with pob2-optimizer on PYTHONPATH run
`python -m pytest -q tests/unit/test_chayula_rotations.py tests/unit/test_chayula_rotation_search.py`.
Synthetic fixture and target SHA256 dc1f5b811eef071a93daa846ac3cf071ebe46dababffef878154b418413b55da (rotation_search test source, LF).
The independent enumeration of 1,024 binary strings at ten decisions predicts 360 for nine attacks and one pop. Exact state search returns the same.
A hit at expiry loses the effect. Moving out during a lock spends the cost and deals zero. Replaying a forged expiry, balance or timestamp raises.

## Seed 11

Stationary x=0 or alternating x=0/12 every 3000 ms with 11 ms phase. Unlimited target life.
Manual curse takes 500 ms. Automatic curse spends mana on eligible contact and affects the triggering hit.
Policy requests setup then nine stacks, with fallback on resource stalls. These are replay samples, with no long-horizon optimality claim.
Windows start at zero and exclude the endpoint. Count starts and pay at start, credit damage on impact.
Starts follow attack, pop, move, wait, curse, buff, flask. Mana starts at 60 and shows spent/recovered/left.
Uptime is buff/curse in ms.

| Target | Curse | Seconds | Starts | Triggers | Mana | Attack | Pop | Uptime |
|---|---|---:|---|---:|---|---:|---:|---|
| still | manual | 5 | 9,0,0,0,2,1,0 | 0 | 44/28/44 | 159 | 0 | 4000/4000 |
| still | manual | 120 | 170,6,0,113,26,15,2 | 0 | 818/758/0 | 2501 | 2430 | 60000/101450 |
| moving | manual | 5 | 7,0,3,0,2,1,0 | 0 | 36/28/52 | 105 | 0 | 4000/4000 |
| moving | manual | 120 | 162,10,79,31,30,15,2 | 0 | 818/758/0 | 2035 | 2784 | 58700/59200 |
| still | auto | 5 | 10,1,0,0,0,1,0 | 1 | 50/28/38 | 162 | 324 | 4000/4000 |
| still | auto | 120 | 170,5,0,166,0,15,2 | 27 | 816/758/2 | 2532 | 1980 | 60000/104500 |
| moving | auto | 5 | 10,0,3,0,0,1,0 | 1 | 45/28/43 | 138 | 0 | 4000/4000 |
| moving | auto | 120 | 167,9,79,85,0,15,2 | 25 | 818/758/0 | 2194 | 2430 | 60000/100000 |

## Handoff

Supply a Kit per legal completion, disabling unavailable actions with zero uses. Only explicit synthetic grant IDs simulate permanent uptime. All inputs are hypothetical. The older mana model assumes fluid recovery and the fixed ladder lacks time-dependent legality. This discrete model charges each lock and finite flask separately.
For #161 carry State between decisions and resolve contacts, deaths and both quarantined order hypotheses separately. These single-target fixtures do not establish live rules, pack damage, defenses or results for the frozen 60-second bosses.
