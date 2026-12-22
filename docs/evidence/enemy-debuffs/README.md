# Armour Break, Exposure and other enemy debuffs (#378)

Spec: `docs/specs/enemy-debuffs.md`. Steam build 27491293.

| File | What |
|---|---|
| `snapshot.json` | `catalog.debuffs/1`: popup numbers, rarity modifiers, 920 skill rows, 12 supports with their cost per level, 7 support categories. Hash `5a5c78bce15fd116ca77aa4fe1b27f4384d1b43ec7fc94c46fb45d23ff5a83c2` |
| `real-score.json` | `scripts/check_debuffs_score.py`: each claimed stat on a client mod or passive node, each support, each skill |
| `exe-stats.json` | `scripts/check_debuffs_exe.py`: what the stat index of the executable (#374) holds for 111 stats: index, status, functions that read it |

```
python -m pob2opt.catalog.debuffs --install <PoE2 Steam dir> --tools <client tools> --out docs/evidence/enemy-debuffs/snapshot.json
python scripts/check_debuffs_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot docs/evidence/enemy-debuffs/snapshot.json \
  --json docs/evidence/enemy-debuffs/real-score.json
python scripts/check_debuffs_exe.py --index <stat_index.sqlite> --json docs/evidence/enemy-debuffs/exe-stats.json
```

## Real client run

A level 90 Warrior, Boneshatter level 20 with a mace and the largest added damage of each type, against the natural level 82 monster (5375
armour, 40% resistances, rare). All 54 stats claimed as modeled or declared move the score (4 of them, penetration, through round 3): 41 on a client mod or passive node, 9 as the row of a
skill or support that holds them, 4 only as a declared row, because no mod, node or scored support holds them (the cold and the lightning "also
applies to" stats, the chaos percent break, the support Sunder). Those four count no unit on the coverage map. "Moves" is a relative change above 1e-9 of the dps
or of the time to death. Examples: the fire exposure chance of a unique mod 5.2%, the crit break of another 15.9%.

Skills that hold one of the stats: 18. The hit model scores three of them (Armour Breaker, Redirection, Sunder); the others are refused with
every weapon tried and are counted partial. Supports: 10 of 12 are scored; Exposing Cry needs a Warcry and Styrn's Ferocity a shield attack.
A use of Boneshatter costs 60, 72 with a penetration support and 66 with Blind II (`cost_per_use`).

## No client code by name

59 of the 111 stats have the status "no reference found": no client function loads them by a constant index. Among them are the chance to
Intimidate, Exposure Effect, the effect of Fully Broken Armour, every percent break but the Physical one and the rarity modifiers. Ten of the 59 are
local weapon stats, which the client can read through the main and off hand alias (it does for the flat break and for Blind). For the others the
client may still use the index from data at run time, so this does not prove that the server applies them; it does mean that no client formula was
found. Numbers and wording come from the client's data, and the spec lists each reading.

## Found on the way

`from_client(round3=True, defence_stats=True)` raises "client constants differ from the class base constants" on the real client, also with the
constants hash that `docs/specs/defence-stats.md` names: it captures the class base with the plain constants. The damage taken and block stats of
this family could not be run through it and are counted partial.
