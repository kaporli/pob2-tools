# Stat index of the executable (#374)

`PathOfExileSteam.exe`, Steam build 27491293. Script: `scripts/exe_stat_index.py` (build, queries, batches, recall). The index itself (every stat with
its status and functions) stays outside the repo, in `%LOCALAPPDATA%\pob2-exe-analysis\<build>\index`; `build` makes it again.

| File | What |
|---|---|
| `known-readers.json` | 121 (function, stat) pairs already recorded in the repo's documents and in the charges, aura and curse branches, collected by hand. Two spirit stats were first filed under the wrong function by hand and corrected after reading the spec again |
| `decompile-check.json` | `scripts/check_exe_stat_index.py`: wrappers and literal stat ids in the decompiled text against the index |

## Status of the 30151 stats

| Status | Stats | Meaning |
|---|---|---|
| derived | 4317 | a calculating function is registered |
| read in code | 11370 | a function loads the index into a getter. 1747 of them only through the virtual getter |
| input only | 73 | registered as an input, no load found |
| other code use | 132 | only written, compared with a stat parameter, or linked |
| data array only | 46 | in a static list that code points at |
| no reference found | 14213 | none of these |

5270 registrations, all with their inputs fully read: 4317 with a function (4157 different ones) and 953 links without one. 15 stats are
registered more than once; the last registration counts.

## Method

Every function of `.pdata` (chained fragments merged) and every leaf function in the gaps is decoded, 257830 in all. About 95000 of them are
short jumps that the decompile does not list, by their shape unwind thunks. The gaps have no list of functions: they are cut at padding, where the code of a function ends, and at the function starts of the
decompile when that is there. Without it the build says so; on this build the index has the same references either way (the code alone finds
42611 of the decompile's 42616 leaf functions).

Constants are followed through registers, conditional moves, joins, loops and stack slots to each call. A constant counts only at a parameter
that is a stat index: the getter, the search step of the sorted stat lists, the virtual getters, and every function that passes its own
parameter on to one. A function that passes it on to a virtual getter only counts when a literal id from 1024 up goes through it, since the
same vtable offsets have other uses in other classes.

There are two virtual getters: offset 0 of the stats object, and offset 0x78 of an object that holds one (vtable 0x3620b18, function
0xee5da0). The second is found by its shape and gives 5 reads of 4 `map_incursion_room` stats.

## Recall

* 121 of 121 recorded pairs are found: 115 as a read in that function, 5 only because the function registers or calculates the stat, and 1
  only as an input of what the function calculates.
* The 4317 stats with a calculating function are exactly the 4317 with `IsVirtual` in the client's `Stats` table.
* Wrappers: in the decompiled text of 162671 functions, every function that hands a parameter on, unchanged, to a known getter or wrapper is
  itself known.
* Literal ids: the same text holds 29043 direct and 11110 virtual getter calls with a literal index. All are in the index, under the function
  or one it reaches by tail jumps, but for 4 pairs in 2 functions (0x1976b80, 0x7cb390) whose machine code does not hold the id: there the
  decompiler ran on into other code. The 4 stats are indexed elsewhere.

This covers literal ids and direct wrappers. It says nothing about ids that are computed, read from memory, or passed on through a local
variable, a structure or an unknown virtual function.

Precision was not measured. The 1747 stats read only through the virtual getter rest on the shape of the call (first function of an
object's table, index in edx), not on a known target.

## Open

* Inputs added at run time by 0x2639a20 (three callers, over table rows) are not in `inputs`. They are resolved in
  `docs/specs/client-executable.md`.
* The 319 getter calls whose index is not known.
* Virtual functions other than the two getters that are given a stat id: offsets 0x40, 0x48, 0x50 and 0x58 (seen with a value next to the id,
  so probably a set or add) and 0x240 and 0x248 (a trigger call). About ten calls. Their targets are not resolved, and the ids are in
  `constants` as passed to `virtual +<offset>`, not in `refs`.

## A new build

`build` takes the build id from the dump and stops when the analysis folder or, for the installed executable, Steam says another. It stops
without replacing the index when there is no getter that checks against the number of stat rows, no registrar with at least 1000 callers and ten
times those of the next candidate, or no list search; and, after the analysis, when more than 1% of the `IsVirtual` stats disagree with the
registrations, more than 5% of the registrations are not fully read, or more than a tenth of the getter calls have no known index. `validate`
fails on any `IsVirtual` mismatch and any lost reader (the recorded addresses are of build 27491293). `--reuse` refuses a saved scan of another
executable, stats table, function list or scan code.

## What "no reference found" proves

No function was found that loads the index as a constant that reaches a known getter, no registration names it, and no static list that was
recognised holds it. It does not prove that the stat does nothing, or that the client ignores it. Not covered:

* an index that comes from data at run time: a table row, a mod, a stat set, a buff, a message from the server (319 getter calls have an
  index the scan does not know);
* the main or off hand aliases of `Stats` (125 of these stats are the alias of another stat);
* descriptions, which find a stat through its row;
* lists with other fields between the ids, and the numbers 1, 3 and multiples of 8 below 1024 at the virtual getter, which look like
  destructor flags and sizes (kept as unconfirmed).

2835 of the 14213 appear as a plain number somewhere (`constants` table): unconfirmed, mostly chance.
