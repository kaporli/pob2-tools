# Planner transfer probe (#167, open)

Source 46069fb. The public [Maxroll PoE2 Planner](https://maxroll.gg/poe2/planner) offered Import / Export → Path of Building → Choose a .xml file on 2026-12-17. Used an isolated signed-out WebKit context with optional cookies rejected. No personal data, saved profile, publication or private API. The synthetic Ranger checks transport only. A real selected finalist is unavailable.

The pinned engine generated [planner.xml](../../benchmarks/chayula/planner.xml), LF SHA256 88113c6275e31ca6bb15969ef42e90d66d4c2a77411dffb5d737d5140817c0e2. The native worker independently measured 35 points, 36 allocated IDs including free class start 50459 and a single occupied weapon slot. In an empty temporary planner, choose that XML, click Import and inspect the new variant. The first import selected 0.5.5 The Forbidden Rites and warned of potential passive loss. A disposable upgrade selected 1.0 Conquerors of Wraeclast.

| Field | Source | 0.5.5 | 1.0 |
|---|---|---|---|
| Class and level | Ranger 65 | Ranger 65 | Ranger 65 |
| Ascendancy | None | Unselected | Unselected |
| Spent points | 35 | 35 | 31, failed |
| Node IDs and 31 Strength overrides | See checklist | Unverified individually | Four fewer points, missing IDs unknown |
| Main skill | Quarterstaff Strike | Visible | Visible |
| Skill details | Item skill, first weapon set, level 8, no supports | Item skill and set visible | Item skill and set visible |
| Tier, level, links | No tier on default attack | Level and links unverified | Level and links unverified |
| Equipment | Fixture Quarterstaff in Weapon 1, remaining 21 slots empty, socket 54127 empty | Exact rolls and slots unverified | Exact rolls and slots unverified |

## Manual fallback

Run from the root with pob2-optimizer on PYTHONPATH. The local checklist records source values only. Compare every field manually. The point count must come from the engine. This mapping targets the active sets of a single-start fixture and cannot certify arbitrary profiles. Unknown active gem tiers, unknown items and missing observations prevent exact handoff.

~~~powershell
python -m pytest -q tests/unit/test_chayula_planner.py
python -c "from pathlib import Path; from pob2opt.chayula.planner import manual; Path('planner-checklist.html').write_text(manual(Path('benchmarks/chayula/planner.xml').read_text(), points=35), encoding='utf-8')"
~~~

Tests mutate node IDs, overrides, sockets, rolls, class, mastery, selection, links, gem level and equipment. The public import route works for this payload but exact 1.0 transfer failed. Keep #167 and #145 open until a matching finalist and verifiable planner profile agree field by field.
