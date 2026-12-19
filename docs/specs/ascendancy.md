# Ascendancy and keystone coverage (#246)

Hand-writing one stat at a time does not scale to the ascendancy nodes, so the stat table gains a derived source:
the templates PoB itself parses for the tree nodes. `catalog/derived_stats.py` holds the derivation and the committed
table `catalog/fixtures/derived_stats.json`; `scripts/derive_stats.py` writes and checks it.

## Derivation

Inputs: the client passives, `pob_lines.json` (PoB's mods per sd line of every tree node, `scripts/dump_pob_lines.py`)
and `pob_flags.json`. PoB 0.26.0, tree 1_0.

1. A node's client stats (without `display_` and `dummy_` stats; zero values dropped when the counts differ) and its sd
   lines must correspond one to one. Other nodes, and nodes whose lines PoB merged, are skipped.
2. Stats are paired with lines by value: a line fits a stat when it has no mod (unparsed) or a mod whose value is the
   client value, its negation or a flag (flag stats carry the value 1). A unique pairing is used. When several fit
   (same values), the pairing is the one whose lines equal the templates other nodes agree on; when that is not unique
   the node is listed as ambiguous and adds nothing. A stat whose value no line of its node carries is recorded as
   refused for its value, wherever it is paired.
3. A stat is accepted when every paired occurrence gives the same mods (name, type, flags, keyword flags, tags; the
   `{type = "Global"}` tag is dropped) and every value is `client`, `negated` or `flag`. Otherwise it is refused with the
   variants and example nodes as evidence: `conflicting PoB parse`, `PoB parses no modifier`, `PoB value is not the client
   value`, `PoB modifier type is not modeled`.

`passives._STATS` and the defence and weapon tables stay authoritative. Of the 88 hand-written stats seen on the tree,
all derive to the same rows except six where PoB adds a mod the hand table omits on purpose (`All`, `StrDex`, `StrInt`,
`DexInt`, `WarcrySpeed`, `TotemPlacementSpeed`; `EXTRA_OK` in `check_passives.py`).

## Rows

`node_modifiers(..., scope="all")` and `passives.make_rows(..., node=True)` give derived rows in the hit-row shape plus
`requires`, a sorted tuple (empty when unconditional). Flags and keyword flags the hit model reads become
`tags_required`, `keywords_required` and `weapon_class` as before. Everything else becomes a requirement:
`condition:<var>`, `!condition:<var>`, `<actor>:<var>`, `multiplier:<var>`, `flag:<Name>`, `keyword:<Name>`, or
`tag:<raw PoB tag>` (per-stat, skill-type and counted tags). A row with `requires` is unapplied unless the scenario
supplies each entry. Kinds are `INC`, `MORE`, `BASE`, `FLAG` (value 1), `OVERRIDE`. Row values are PoB's (`negated` keeps
PoB's sign). Scope `"hit"` is untouched: derived rows are never read there, so typed-hit/4 and /5 do not change.

`combat/defences.py` ignores rows with `requires` ("conditional row") and refuses an unconditional defence row of a kind
it cannot sum (`Life MORE not summed`), so a derived `MORE` or `OVERRIDE` is reported, not dropped. `classify(stat,
scope, node=True)` includes the table; its derived reason replaces the pattern reason when PoB's parse conflicts or
no pattern applies. A refused keystone's refusal carries `detail` (name, reason, PoB mod names).

## Keystones

A keystone has one client stat and several sd lines, so lines cannot be paired with stats. It is modeled only when
PoB parsed every sd line without merging lines, and every mod is an unconditional `INC`, `MORE` or `BASE` of a name the
engine reads (hit and defence names) or the `NeverCrit` flag. PoB's own values are kept (`fixed`). On the 1_0 tree none
qualifies: 0 of 38. 38 are refused, each with its reason and PoB mod names (`check_passives.py` prints them):
no sd line parsed (Conduit, Elemental Equilibrium, Emergency Aid, Heartstopper, Indomitable Will, Necromantic Talisman,
Resonance, Ritual Cadence), some lines unparsed (Ancestral Bond, Bulwark, Embrace the Night, Pain Attunement, Primal
Hunger, Scarred Faith, Trarthan Ingenuity, Trusted Kinship, Unwavering Stance), lines merged (Hollow Palm Technique,
Wildsurge Incantation), a list or tagged mod (Blackflame Covenant, Crimson Assault, Resolute Technique, Zealot's Oath),
or no engine slot for a parsed mod (Arcane Archery, Avatar of Fire, Blood Magic, Chaos Inoculation, Eldritch Battery,
Eternal Youth, Giant's Blood, Glancing Blows, Iron Reflexes, Lord of the Wilds, Mind Over Matter, Oasis, Vaal Pact,
Whispers of Doom, Withering Disintegration). `NeverCrit` appears only in Resolute Technique, with a tagged `Accuracy`.

## Offline result (passive excerpt, PoB 0.26.0 tree 1_0)

* Table: 741 templates (338 unconditional, 403 with `requires`; 300 seen on one node only), 521 refusals (297 PoB parses no
  modifier, 179 value not the client value, 38 keystones, 6 conflicts, 1 type). 78 nodes ambiguous.
* Nodes in PoB's tree, ascendancy nodes only (all modeled / partly / none / no stats), typed-hit/4 table, then with the
  defence and weapon tables, then with the derived table:
  small 46/2/170/5, 88/3/127/5, 185/5/28/5; notable 0/0/206/54, 0/2/204/54, 42/26/138/54; start nodes 26 with no stats.
  Of the 227 all-modeled nodes, 40 have a conditional row. All 5443 nodes: keystone 0/0/38 at every step.
* Parity (`check_passives.py --pob-lines`): 3638 comparable nodes, 4955 compared rows, 0 mismatches, the derived table
  equals a fresh derivation.
* `runs/asc-excerpt/run_asc.py` (PoB, `SelectClass`, `SelectAscendClass`, every ascendancy node allocated): 26
  ascendancies, 483 nodes. PoB includes 467 in its calculation and each derived row is among the mods it applies
  (`--pob-asc`, 316 rows). The other 16 are Master at Arms weapon options a selection enables. With another
  ascendancy selected PoB includes none of the nodes.

## Limits

* 300 templates rest on a single node. Two stats conflict because PoB gives one node's line no mod or another's value.
* `FLAG` and `OVERRIDE` rows and rows with names no consumer reads (charms, flasks, ailments) exist, nothing applies them.
* Values scaled by PoB (per minute, per N) are refused as `PoB value is not the client value`.
* The client in use is the excerpt; on the live client run `check_passives.py --install ... --pob-lines` and
  `derive_stats.py` again.
