# Standard mode: every finished model on

`pob2opt.evaluation.modes` holds the two scorers a caller starts from (#388). `standard` is the default of the scripts. `minimal` is the scorer of the
older records: every finished model that is an option of `client_score.from_client` is off in it.

```python
from pob2opt.evaluation import modes
scorer = modes.standard(install, tools)                 # every option, every snapshot pinned in modes.HASHES
older = modes.minimal(install, tools)                   # records digest cdcf7014..., 28 of 45 ranked
older = modes.minimal(install, tools, {"jewels": h})    # the minimal scorer with the options a record names
```

A score of the standard mode carries the pin `("mode", "standard/1")` beside the hash of every snapshot. The minimal scorer has no such pin, so an old
record and its digest are unchanged.

## Pins and kept captures

`HASHES` is the only list of the mode's hashes: a model whose snapshot changes changes one line. `from_client` checks every snapshot against its hash.
Reading all of them takes about eight minutes, so `catalog.kept.Reader` keeps the captures in `POB2_SNAPSHOTS`, else `%LOCALAPPDATA%/pob2-snapshots`, outside
the repository. A kept capture is used only when the Steam build and the size and time of the bundle index are those it was read from and its SHA-256
is a pinned one. Then the scorer starts in about eight seconds. `fresh=True` reads everything from the client.

## Options

| Option | Value | Why this one |
|---|---|---|
| `supports`, `passives` | `v4` | the newest catalogs; `round3` needs them |
| `round3`, `mana`, `defence_stats`, `hit_rules`, `links2` | on | |
| `deployables` | on | its captures hold those of `links2`, so the two do not exclude each other |
| `tree` | `on-tree` | `connected` is stricter, but it also refuses a build whose jewel opens a second start. It stays a choice of the caller |
| `coverage` | `settled` | `defence-read` counts a local armour stat that the defences applied as read, but refuses two weapons. `settled` counts the same and takes both |
| `support_wording` | pinned | |
| every optional snapshot | on | |

A test compares the mode with the options and the snapshots `scripts/check_scorer_options.py` turns on, so a new one cannot be left out unnoticed.

## Options that refused or broke each other

| Pair | What happened | Now |
|---|---|---|
| `leech` and no enemy level | every build was refused, because Leech Resistance depends on the level | the level of the enemy profile; without one the highest of the client table, which gives the least leech (`scenario.enemy_level_assumed`) |
| `item_properties` and a base outside its tables | an error for the whole build | the item is reported in `gaps["unchecked"]`, its requirements are not checked |
| `item_properties` and `keystones` | Giant's Blood on an item tripled the requirements, but no longer halved the Life of Strength, and nothing said so | the row goes to both |
| `mana` and a charge method | refused | one cost a use, one hit for every strike |
| `coverage="defence-read"` and two weapons | refused | `coverage="settled"` |
| `damage_conversion` and conditions | an error for a conversion per character level when the build declares any condition | the level is a count like the others |
| `open_skills` and 32 skills the minimal scorer takes | refused | they keep a number with a gap, see below |
| `open_skills` and a triggered skill or a herald with a weapon requirement | refused, because the rules asked when its later stat set hits | the trigger says when |

`item_properties` and `spirit` refuse builds that the minimal scorer scores: a weapon whose attributes the character lacks, or minions without the Spirit
for them. Those are rules of the game, not conflicts.

No stat is read twice. `--stats` of the check leaves out each option in turn and lists each stat that moves one value in two different ways.
The result and the reason for each row are in `docs/evidence/STANDARD-MODE/README.md`.

## Two kinds of refusal

`Score.refusals` holds `{"kind", "reason"}` for each reason of a refused score. The reasons keep their wording.

* `not covered yet`: the engine lacks a model, or an input the caller can declare. The reason names it.
* `not possible in the game`: the client's rules forbid the build (weapon class, attributes, passive tree, Spirit, supports), or an id is not in the client.

`evaluation.refusals.kind` decides by the reason. A reason it does not know is `not covered yet`: a build is never called impossible on a guess.
`refusals.split(reasons)` does the same for the reasons of any other result (`score_minions`, `score_deployed` and the rest).

## Skills that are not settled

The open skills rules (`docs/specs/open-skills.md`) refuse a skill whose use needs something undeclared, or whose hits the client tables leave open. 32
skills that the minimal scorer gives a number are among them. In the standard mode a skill that the minimal scorer takes keeps its number, and
`Score.not_covered` (`gaps["not_covered"]`) says what is missing:

```json
{"kind": "not covered yet", "missing": ["it needs a corpse"], "hits_err": "high"}
```

`hits_err` judges one thing: one hit a use, at the full use rate.

* `high`: the skill needs a state or an object at every use, and the number takes it as always there.
* `low`: the number is a lower bound. Orb of Storms counts one hit after each interval while the orb lasts, and the next use waits for the orb to end
  (`catalog.repeats`). Before, it was one hit a cast at full cast speed. Ball Lightning counts one hit a cast.
* `unknown`: the client tables do not say when or how often the hit comes.

What the hit does not read of the skill is in `gaps["unread"]` as before. Solar Orb needs no gap: the open skills rules count its pulses.

Such a score is not `Score.fully_covered`. `client_score.rank` keeps it in its place, the frontier (which recommends) leaves it out. A deployed skill,
a triggered skill, a spell of a trigger gem and the damage of a travel skill carry the gap in their own result.

A skill that both scorers refuse stays refused until its rules are finished.

## Scripts

`smoke_search_score.py`, `coverage_gap.py`, `check_client_score.py`, `p09_reference_run.py` and `chayula_run.py` start in the standard mode. In the first
three any hash flag, or `--mode minimal`, chooses the minimal scorer, so the commands in the older evidence still give the older records. The last two take
`--mode records` for theirs. The checks of one model (`check_*.py`) keep their own small scorer, and so do three tools that describe older records or
compare scorers: `refused_skills.py`, `deployables_socketed_survey.py` and `p09_damage_breakdown.py`. The `pob2opt` command line starts no client scorer.

`scripts/check_standard_mode.py` runs the reference scenarios with both scorers and scores every skill of the open skills census in the standard mode.

## Coverage map

`scripts/standard_units.py` changes the units of `coverage_map.py` after its readers have decided them.

* Up: a unit that is partial only because its reader needs a second option, when that option is in the mode and `scripts/check_second_options.py`
  recorded that a score of the mode moves with the stat (`docs/evidence/STANDARD-MODE/units.json`). The whole reason must match one of `GROUNDS`. A
  reason that names anything else as well (scored for n of m, a kind of skill, a report field, a missing rule) keeps the unit partial. A stat of the
  movement model becomes `modeled_declared`, because the player's route is declared.
* Down: the modeled units of a skill that the mode never scores without a gap (`gap` of the same record) are partial, with the gap as the reason.

The record names the hash of the pins it was made with, and a unit test fails when `modes.HASHES` is newer: run `check_second_options.py` again then.

## Not done here

* A malformed call (a level that is no integer) counts as `not covered yet`.
