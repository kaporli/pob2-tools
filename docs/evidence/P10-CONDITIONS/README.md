# Derived conditions evidence (#343)

Spec: `docs/specs/condition-derivations.md`. Steam build 27491293.

| File | What it is |
|---|---|
| `pob-gear-flags.json` | PoB 0.26.0 condition flags of 10 weapon-slot variants (`scripts/check_condition_derivations_pob.py`, PoB run through `Pob2Engine` on `runs/p12-dev`, oracle only) |
| `gear-rows.json` | the 65 rows (10 variants x 6 gear wordings, plus "per 10 Strength" at 5 Strength totals): engine, PoB, agreement. 61 agree (PoB floors the per-10 count like the engine); 4 are expected differences (PoB counts a Wand, Staff or Sceptre alone as Unarmed, the client text does not; PoB does not count a Sceptre for "Maces or Sceptres") |
| `real-client.json` | `scripts/check_condition_derivations.py`: Witch level 90, Fireball level 20, enemy level 82, 12 nodes with conditional stats, scored with `score_uptime` on the real client snapshots, two scenarios |

Snapshot digests of the real run (SHA-256): `catalog.condition_keywords/1` `427d158c...`, `catalog.ailments/1` `91f155cc...`, `catalog.charge_sources/3` `800cff61...`
(full values in `real-client.json`).

## Real client run

Community dps 296.48 (every condition off). Weighted dps 465.50 (128 states; 256 with a route and a layout, the same value because the only
route condition sits on an attack stat and the skill is a spell). Uptimes: Low Life 0.0244 and Full Life 0.07 (enemy hit every 0.7 s, no recovery), Ignited and Burning and
Elemental Ailments 0.0274 (ignite chance of the hit from the ailment rules, 5 s), Critical Hit Recently 0.2144, Killed Recently 0.0353 (kill rate = dps / monster life at level 82),
per 100 maximum Mana count 4, with Elemental Skills 1, with Cold Skills 0, Rare and Unique 1 (declared `Build.rarity`), within 2m 1 (declared `Build.distance`),
moving 0 without a route and 0.3 with `Scenario.moving_share=0.3`. No condition is left unread.
