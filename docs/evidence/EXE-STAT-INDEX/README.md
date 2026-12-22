# Stat index of the executable (#374)

`PathOfExileSteam.exe`, Steam build 27491293. Script: `scripts/exe_stat_index.py` (build, queries, batches, recall). The index itself (every stat with
its status and functions) stays outside the repo, in `%LOCALAPPDATA%\pob2-exe-analysis\<build>\index`; `build` makes it again.

| File | What |
|---|---|
| `known-readers.json` | 121 (function, stat) pairs already recorded in the repo's documents and in the charges, aura and curse branches, collected by hand. Two spirit stats were first filed under the wrong function by hand and corrected after reading the spec again |
| `decompile-check.json` | `scripts/check_exe_stat_index.py`: every getter call with a literal index in the decompiled text against the index |

## Status of the 30151 stats

| Status | Stats | Meaning |
|---|---|---|
| derived | 4317 | a calculating function is registered |
| read in code | 11347 | a function loads the index into a getter. 1747 of them only through the virtual getter |
| input only | 73 | registered as an input, no load found |
| other code use | 132 | only written, compared with a stat parameter, or linked |
| data array only | 46 | in a static list that code points at |
| no reference found | 14236 | none of these |

5270 registrations, all with their inputs fully read: 4317 with a function (4157 different ones) and 953 links without one. 15 stats are
registered more than once; the last registration counts.

## Method

Every function of `.pdata` (chained fragments merged) and every leaf function in the gaps is decoded, 161893 in all. Constants are followed
through registers, conditional moves, joins, loops and stack slots to each call. A constant counts only at a parameter that is a stat index:
the getter, the search step of the sorted stat lists, the virtual getter, and every function that passes its own parameter on to one.

## Recall

* 121 of 121 recorded readers are found.
* The 4317 stats with a calculating function are exactly the 4317 with `IsVirtual` in the client's `Stats` table.
* The decompile holds 26187 direct and 10198 virtual getter calls with a literal index. All but 3 are in the index under the function or
  one it reaches by tail jumps. For those 3 no instruction of the named function holds the index; the stats are indexed elsewhere.

Precision was not measured. The 1747 stats read only through the virtual getter rest on the shape of the call (first function of an
object's table, index in edx), not on a known target.

## Open

* Inputs added at run time by 0x2639a20 (three callers, over table rows) are not in `inputs`.
* The 1109 getter calls whose index is not known.

## What "no reference found" proves

No function was found that loads the index as a constant that reaches a known getter, no registration names it, and no static list that was
recognised holds it. It does not prove that the stat does nothing, or that the client ignores it. Not covered:

* an index that comes from data at run time: a table row, a mod, a stat set, a buff, a message from the server (1109 getter calls have an
  index the scan does not know);
* the main or off hand aliases of `Stats` (125 of these stats are the alias of another stat);
* descriptions, which find a stat through its row;
* lists with other fields between the ids, and the numbers 1, 3 and multiples of 8 below 1024 at the virtual getter, which look like
  destructor flags and sizes (kept as unconfirmed).

2858 of the 14236 appear as a plain number somewhere (`constants` table): unconfirmed, mostly chance.
