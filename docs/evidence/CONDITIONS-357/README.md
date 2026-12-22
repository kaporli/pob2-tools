# Open condition wordings evidence (#357)

Spec: `docs/specs/condition-derivations.md`. Steam build 27491293. Parent #80, #23.

| File | What it is |
|---|---|
| `open-wordings.json` | `scripts/check_open_conditions.py` (schema /2): the wordings still open (none after the last round) and, under `settled`, the 29 wordings (37 occurrences, per mod or passive unit, scope wordings excluded) that #364 left open, each with the wording the engine reads now, how it is settled (the uptime model's family and key, or the scope family) and what was searched (`client_dump.py search` hit counts and first tables, and the count of lines of the executable strings that hold the term). Regenerated from a fresh coverage collection of the live client (Steam build 27491293) |
| `pob-counts.json` | PoB 0.26.0 raw results (`scripts/check_conditions_357_pob.py`, PoB run through `Pob2Engine` on `runs/p12-dev`, oracle only): plain-item defences by slot, attribute totals, cold resistance totals |
| `count-rows.json` | the 19 rows compared with the engine: 12 client armour bases against PoB's ArmourOn, EvasionOn and EnergyShieldOn, 3 "per 5 of your lowest Attribute" counts, 4 "per 1% Cold Resistance above 75%" counts. 19 agree |
| `pob-block.json` | PoB 0.26.0 raw results (`scripts/check_conditions_357_block_pob.py`, PoB run through `Pob2Engine` on `runs/p12-dev`, oracle only): BlockChance, BlockChanceOverCap, BlockChanceMax and ShieldBlockChance of 4 client shield bases (by name) with 4 sets of local and global block modifiers |
| `block-rows.json` | the 16 rows compared with the engine's block and overcapped block (`ClientScorer._block` with the /3 snapshot: ShieldTypes.Block, the base maximum 50 of Character.ot). 16 agree |
| `real-client.json` | `scripts/check_conditions_357.py`: Witch level 90, Fireball and Arc level 20, enemy level 82 (Rare), 9 passive nodes found by stat id that carry new wordings, scored with `score_uptime` under `derived` (kills derived) and `declared` (a leech stat and a Rage count declared) |

Snapshot digests of the real run (SHA-256): `catalog.condition_keywords/2` `3a62a102...`, `catalog.ailments/1` `91f155cc...`, `catalog.elemental_ailments` `afe95fe0...`,
`catalog.stun` `32ac5241...`, `catalog.charge_sources/3` `800cff61...` (full values in `real-client.json`).

## Real client run

Fireball (community dps 296.48): Opening Blows 0.1075 (a Rare at level 82: hits to kill from the monster's life and the average hit, the first hit lands at or above 90 percent),
"per 5 of your lowest Attribute" count 1, Ignited 1.0 (the profile's Fire hit against half the Life as threshold: the chance per hit with stacked Flammability reaches 100 percent, 5 s, a hit every 0.7 s), Chilled 1.0 (the
Cold hit is far above the minimum chill and the chill lasts 2 s), Leeching 0 with no leech stat and 0.8333 with the declared stat (one hit trial a second at the hit chance),
Full Energy Shield 0 (no Energy Shield). Weighted dps 497.28 (`derived`) and 538.18 (`declared`). Arc (community 305.20): Opening Blows 0.101, Leeching 0 and 0.9091, weighted 343.72
and 389.67. "Ignited", "Chilled" and the others are steady-state values with Flammability stacking, as stated in the spec (model choices 30 to 36).

## PoB rows

PoB's ArmourOn, EvasionOn and EnergyShieldOn of a plain item equal the client base values when `main.defaultItemQuality` is 0 (PoB gives a non-unique item 20 percent quality by
default; the first run, at the default, gave 1.2 times the client values for all 12 bases and was not used). A base name shared by several client bases (the unique shield variants)
is left out of the rows. "per 1% Cold Resistance above 75%": PoB agrees with the capped reading the engine takes from the executable (a build with a -50 penalty, 125 to 150 added); PoB is not the source of that choice (spec, model choice 34).

## Block rows (last round)

The engine's block chance and overcapped block come from the executable (spec model choice 37): the shield's own block truncated in integers, the total rounded half away
from zero, the maximum and the overcap from the `block_%` and `overcapped_block_%` code. PoB agrees on all 16 rows (bases 20, 25, 25 and 28, the client values). A first engine
version that rounded the shield's own block differed on 2 rows (Venerable Defender with +5% and 20% increased: 39.6; Aegis Buckler with +6% and 30% increased: 33.8); the
executable's code (function 0x2b72760, integer division) settled it, not PoB.

## Coverage (last round)

Main 00d4ba2 against this change, both on one cached collection of the live client (Steam build 27491293). The collection is older than #369, so its skills row is 6 units below
main's record on both sides; the difference is what counts. The record in `docs/evidence/COVERAGE-MAP/` is main's here and is regenerated at the merge.

| | before | after |
|---|---|---|
| overall | 30.78% | 30.85% |
| modeled | 8885 | 8905 |
| modeled_declared | 231 | 237 |
| partial | 1242 | 1245 |
| conditional | 387 | 358 |
| mods | 38.41% | 38.52% |
| passives | 43.27% | 43.35% |
| balanced | 25.77% | 25.82% |
| mechanic families, mean | 25.34% | 25.42% |

Skills and supports do not move. The 29 units that leave `conditional`: 20 modeled, 6 `modeled_declared`, 3 `partial` (per Charm and the Life flask rows need
the opt-in flask model). Occurrences whose other wording names an entity (Banners' affected targets, Arrows, Undead Minions, Companions, Minions) stay `conditional` under that
entity's family.

Two modeled units have no reachable carrier yet: "per allocated Keystone" and "while no Mana is Reserved" are each on one unique jewel mod, and the jewel model refuses unique
jewels. The coverage map counts a unit by its stat, not by its carrier, as for the other unique jewel mods.
