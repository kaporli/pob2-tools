# Armour Break, Exposure and other enemy debuffs (#378)

Spec: `docs/specs/enemy-debuffs.md`. Steam build 27491293.

| File | What |
|---|---|
| `snapshot.json` | `catalog.debuffs/1`: popup numbers, rarity modifiers, 920 skill rows and 12 supports. Hash `9bc30167b4cd12d7b9569afe99301d56092fc507cdfaf00b1791ae4f4e76d6d7` |
| `real-score.json` | `scripts/check_debuffs_score.py`: each claimed stat on a client mod or passive node, each support, each skill |
| `exe-stats.json` | what the stat index of the executable (#374) holds for the 112 stats of the family: index, status, functions that read it |

```
python -m pob2opt.catalog.debuffs --install <PoE2 Steam dir> --tools <client tools> --out docs/evidence/enemy-debuffs/snapshot.json
python scripts/check_debuffs_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot docs/evidence/enemy-debuffs/snapshot.json \
  --json docs/evidence/enemy-debuffs/real-score.json
```

## Real client run

A level 90 Warrior, Boneshatter level 20 with a mace and the largest added damage of each type, against the natural level 82 monster (5375
armour, 40% resistances, rare). All 54 stats counted as modeled or declared move the score. "Moves" is a relative change above 1e-9 of the dps
or of the time to death. Examples: the fire exposure chance of a unique mod 5.2%, the crit break of another 15.9%.

Skills that hold one of the stats: 18. The hit model scores three of them (Armour Breaker, Redirection, Sunder); the others are refused with
every weapon tried and are counted partial. Supports: 10 of 12 are scored; Exposing Cry needs a Warcry and Styrn's Ferocity a shield attack.

## Server-side

61 of the 112 stats have no reference in the client's code (`exe-stats.json`, status "no reference found"), among them the chance to Intimidate,
Exposure Effect, the effect of Fully Broken Armour, the percent breaks other than the Physical one and the rarity modifiers. Their number and
wording are in the client's data; the formula that applies them runs on the server. The spec lists the reading used for each.

`from_client(defence_stats=True)` raises "client constants differ from the class base constants" on the real client, so the damage taken and block
stats of this family could not be run through it. They are counted partial.
