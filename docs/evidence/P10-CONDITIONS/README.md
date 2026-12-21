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

Two builds, two scenarios each (`derived`; `route_layout_pins` adds a route, a layout and `pins`). Snapshots: condition keywords `425a72dd...`, ailments `91f155cc...`,
elemental `afe95fe0...`, stun `32ac5241...`, charge sources `800cff61...`.

Fireball (12 nodes): community dps 296.48 (every condition off), weighted 465.50 (128 states). Low Life 0.0244 and Full Life 0.07 (enemy hit every 0.7 s, no recovery), Ignited,
Burning and Elemental Ailments 0.0274 (ignite chance of the hit from the ailment rules, 5 s), Critical Hit Recently 0.2144, Killed Recently 0.0353 (kill rate = dps / monster life
at level 82), per 100 maximum Mana count 4, Elemental Skills 1, Cold Skills 0, Rare and Unique 1 (declared `Build.rarity`), within 2m 1 (declared `Build.distance`). The "while moving"
node is an attack stat on a spell, so no condition is asked for and the route changes nothing (128 states in both scenarios).

Arc (7 nodes): community dps 305.2, weighted 306.13 (8 states). Shocked 0.0085 (inherent chance from the elemental model), Stunned and Heavy Stunned 0.00066 (stun model), Dazed 0, Frozen,
Pinned and Blinded no source (no cold damage, no Pin skill declared with physical damage, no blind chance).
