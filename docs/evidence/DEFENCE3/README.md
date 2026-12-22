# Mana pace, hits taken by state and kind, Thorns (#316): evidence

Client build 27491293, static analysis. Rules and model choices: `docs/specs/mana-pace.md`, `docs/specs/hit-taken.md`.

| File | Content | Script |
|---|---|---|
| `real-score.json` | every claimed stat, scored on the client snapshots with and without it, per kind of carrier (mod, node, socketed core, Bonded line) | `scripts/check_defence3_score.py` |
| `no-reader.json` | the search for claimed stats that no function of the executable reads | `scripts/check_defence3_readers.py` |

```
python scripts/check_defence3_score.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/DEFENCE3/real-score.json
python scripts/check_defence3_readers.py --analysis <pob2-exe-analysis/27491293> --exe <PathOfExileSteam.exe> --dump <pob2-client-dump/27491293> --json docs/evidence/DEFENCE3/no-reader.json
```
