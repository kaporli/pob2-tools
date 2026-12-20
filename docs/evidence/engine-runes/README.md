# Socketed runes, soul cores and Bonded lines (#321)

Opt-in; defaults, rule ids and pinned digests are unchanged (a new snapshot `catalog.socketables/1` and a `socketables` hash for `ClientScorer.from_client`). Spec: `docs/specs/socketables.md`.

## Client snapshot

Steam build 27491293. `socketables.json` is the capture (`python -m pob2opt.catalog.socketables --install ... --tools ... --out socketables.json`), content hash `fee1659d0e927ef96c1c3c73fac02c7535576ff3b1023cc5eac40aedfea363c0`.

* 318 cores (226 Rune, 52 Soul Core, 35 Idol, 4 Abyssal Eye, 1 Congealed Mist), 539 `SoulCoreStats` rows, 37 categories, 32 equipment item classes, 1881 equipment bases with socket data.
* Two Bonded gates. Build: stat `ascendancy_shaman_gain_additional_socketable_mods`, node `AscendancyDruid2Notable8` "Wisdom of the Maji" (graph id 42253). Item: `local_non_fox_idols_gain_additional_socketable_mods` on the Fox Idol row opens the other Idols of that item. Label `[ShamanOnlyMods|Bonded]:`. Keyword `ShamanOnlyMods`: "Some modifiers on Runes and Idols are available only to players who have allocated the Shaman's Wisdom of the Maji Ascendancy Notable."
* Sockets per class maximum (client `Sockets.socket_info`): 2 for body armour, bow, crossbow, quarterstaff, staff, talisman, trap and the two-hand axe, mace and sword; 1 for the other weapons, shields, focus, helmet, gloves, boots, wand and sceptre; 6 for ring, amulet, belt, quiver (minimum item level 9999: not a drop count).

## Coverage (`coverage.json`, `scripts/socketables_coverage.py`)

Every (core, item class) pair the client gives stats for (3076 pairs) through `item_modifiers` with Bonded on: 6796 stat lines, 5825 applied (a global row, a weapon local value or an armour local row), 971 refused with the client lexicon's own reason: 505 item-local stats the weapon block does not model (leech, stun multiplier, ward, requirements, ...), 298 stats whose description variants differ in wording, 165 texts outside the grammar, 4 other. Nothing is dropped silently.

## Oracle (`oracle.txt`, `oracle-rows.json`, `pob_results.json`)

```
PYTHONPATH="pob2-optimizer;scripts" python scripts/check_socketables_pob.py --snapshot docs/evidence/engine-runes/socketables.json \
  --pob-results docs/evidence/engine-runes/pob_results.json --json oracle-rows.json
```

`pob_results.json` is PoB 0.26.0 (2e216b1, `runs/p12-dev`, headless Pob2Engine, not the MCP server). 14 calc rows and 8559 line rows, all ok.

* lines: every core (318) in every non-jewellery item class PoB has (27 classes): the lines PoB lists (normal and Bonded apart) equal, as wording with numbers (stat identity), the lines the client text gives for the engine's rows (variant, placeholders after handlers; line breaks ignored). 8559 compared, 8559 equal. 27 (core, class) pairs are counted apart because PoB has no data for the core (`pob_has_no_data`). 2 compare without the `Sword` rows (below).
* armour: Full Plate (270) with an Iron Rune (16% increased Armour, Evasion and Energy Shield): 313 both. With "25%, 50%, 100% increased effect of Socketed Runes": 324, 335, 356 both.
* weapon: a bow with a Desert Rune: added fire 7 to 11 both.
* effect on a rune's Strength (9): 0% 9; 100% 18 both. 25% and 50%: PoB gives 11 and 13 (it drops the fraction of 11.25 and 13.5); the engine refuses the line, the client giving no rounding.
* bonded: a Robust Rune (Bonded +20 Life on armour), Life gain with the node allocated minus not allocated: 20 both; with "100% increased effect of Socketed Runes" 40 both (the effect scales Bonded lines). Without the node the engine applies none of the Bonded lines and lists them in `inactive`.
* real item: the seed's twice corrupted unique body armour (`docs/evidence/P09-T01.1/seed/export-as-imported.xml`, `Sockets: S S S`, Panther Idol, Fox Idol, Soul Core of Tacati) resolves through `scripts/socketed_import.py` and goes through the gear path (`tests/unit/test_socketables.py`). Its 3 sockets exceed the client class maximum of 2: the importer infers `extra_socket` (maximum plus one) and the engine accepts that one extra socket, a labelled choice (spec; `mod-search.json` is the search for a client source: no `Mods` row carries `local_extra_socket`). The same file lists the Mods rows and bases for the benefit-as-class stats (amulet, ring and belt implicits) and `local_has_X_sockets`.

Differences, all on the PoB side: PoB gives nothing on jewellery, quiver and fishing rod (engine-only, client flag `CanSocketInJewellery`); PoB keys the `Sword` category rows by an item type that does not exist, so One Hand and Two Hand Swords get none of them from PoB (2 pairs, `pob_category_gap_rows`); PoB's armour rounding and the engine's `item_defences` agree.

## Tests

`tests/unit/test_socketables.py` (real client categories, classes, limits, gate and six cores in `tests/socketables_subset.json`, cut with `scripts/make_socketables_fixture.py`).
