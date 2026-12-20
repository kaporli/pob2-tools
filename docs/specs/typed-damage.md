# Typed hit replay (#223, #224, #225, #226)

Extends the [primary base-hit replay](base-damage.md) under #80. Rule
`typed-hit/1` resolves a connected hit by damage type, applies two support
multipliers and enemy mitigation, adds the attack-time offset and replays an
explicit plan of secondary hits. Schema `catalog.typed_damage/1` keeps every
`catalog.base_damage/1` field and adds `implicits`, `supports` and `offsets`.
A `catalog.base_damage/1` snapshot still replays under `primary-base-hit/1`
and refuses typed inputs.

## Reproduce

Reuse the three [timed replay digests](timed-replay.md). Capture the typed
snapshot and keep its digest with the other inputs. Fetch the PoB comparison
files from PathOfBuilding-PoE2 `2e216b11fc941eb494bbd5ac59c4d72723766a0d`
(`src/Data/Skills/act_*.lua`, `src/Data/Skills/sup_int.lua`, `src/Data/Bases/{mace,axe,staff,bow,flail,dagger,crossbow}.lua`)
into one directory. The comparison is separate from the client evidence.

```powershell
python -m pob2opt.catalog.typed_damage --install $game --tools $tools
python scripts/check_typed_replay.py --install $game --tools $tools --cost-hash $costHash --timing-hash $timingHash --profile-hash $profileHash --damage-hash $typedHash --exports $pobDir
python -m pytest -q tests/unit/test_weapon_implicits.py tests/unit/test_hit_supports.py tests/unit/test_enemy_mitigation.py tests/unit/test_secondary_contacts.py tests/unit/test_typed_replay.py tests/unit/test_damage_replay.py
```

Reviewed inputs (Steam build 27491293):

| Snapshot | SHA-256 |
|---|---|
| costs | `449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3` |
| timing | `d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895` |
| profiles | `28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77` |
| typed damage | `56872b62ea853fad6a5a7deceaead934b4586aea9b643fdb6f87e6d76f3370e5` (since #292 `bf4ccc43a283ba005762ffe9e6203efaa2c42e5bfaa59336e8a5b8b5dae54c17`: the snapshot no longer carries the v1 support entries, `supports` is empty; the support scenarios of this audit are retired) |

A changed client or digest is refused. The audit also rereads the client and
fails if the build or file hashes moved between reads.

## Audit result

* 3368 modeled levels (2048 attack, 1320 spell) across 87 effects of 28432
  rows. Same level set as `primary-base-hit/1`: no new levels. Records digest
  `e788e63029b173258c5d51541ed202fc47c688fc684ee38685c561aa21b6d779`.
* 5936 attack and weapon pairs that the base replay excluded for an implicit
  now resolve. 21 bases with implicits are in scope. Excluded bases: 143
  unsupported stat, 52 multiple implicit mods, 25 not exactly one stat, 70 out
  of scope class (Crossbow, Talisman, TrapTool, FishingRod, Dev).
* 280 modeled attack levels carry a nonzero offset. The audit checks each
  duration against `ceil((ms + offset) * 100000 / (100 + speed))`.
* Supports: 2 support levels modeled. Excluded: 2379 with unmodeled
  modifiers or conditions, 536 with a cost or reservation multiplier.
* PoB comparison: 14642 offset rows, 1160 nonzero, 22 weapons and 2 supports
  match with no mismatch or ambiguity. 12608 offset rows have no PoB level.
* Remaining level gaps are unchanged from the base replay (stat set ownership,
  hit tag, requirements, unresolved spell damage and timing).

Each modeled level runs one scenario: enemy with 300 armour and 25% fire,
cold and lightning resistance, Elemental Focus (and Controlled Destruction for
spells), one repeated contact and one 20 fire `on_hit` explosion from a
separate source. The audit recomputes means, mitigation, event order, parent
ids, owners and totals with independent arithmetic.

## Rules

**Weapon implicits (#223).** `Mods` rows linked from `BaseItemTypes` are
projected with their stats. Supported forms:

* `local_weapon_implicit_hidden_%_base_damage_is_<type>`: a fixed percent
  1..100 moves base physical damage to that type. Each type floors
  independently, matching PoB `bases.lua`. Totals can sit up to one point per
  type below the unconverted range (11 to 25 at 33% cold gives 7 to 16
  physical and 3 to 8 cold).
* paired `local_weapon_implicit_hidden_added_{minimum,maximum}_<type>_damage`
  with fixed values: added flat damage of that type.

Several implicit mods per base are allowed when every stat is applied or
neutral (#230). Stats fall into three classes:

* applied: the conversion and hidden added forms above. Conversion floors per
  type first, then added flat damage is summed per type. The plain
  `local_{minimum,maximum}_added_<type>_damage` pair is refused: it occurs only
  on Storm Blade bases at 0 to 0 and PoB `bases.lua` does not read it.
* neutral: an allowlist in `implicits.py` of stats that cannot change the base
  hit range of one connected hit (range, stun, leech, ward, block, spirit,
  sockets, ailment and on-kill chances, aura grants, display). Crush and
  armour break are refused instead, since they lower enemy mitigation for
  later hits. Neutral stats are not
  applied and are listed by `weapon_ignored_stats`.
* refused: known hit modifiers (crit modifier deferred to #232, area, chain,
  extra projectiles, lucky damage, boosted strikes, repeat combo, splash,
  aftershock, deflect) and any unknown stat.

PoB `bases.lua` writes a type twice when it is both converted and added
(Verisium crossbow: `LightningMax` 230 and 67, the last wins). The comparison
counts such bases as ambiguous. The model sums both parts.

Rejected: granted effects, rolled conversion or added values, more than one
conversion, duplicate added pairs of one type, and classes outside the base
replay. The skill multiplier applies to every type after the weapon ranges are
built.

**Supports (#225).** Only `SupportElementalFocusPlayer` (requires Hit) and
`SupportControlledDestructionPlayer` (requires Hit and Spell) are projected.
The projection checks support flags, allowed skill types, one constant stat
and its value, cost and reservation of 100 and empty stat extras. Summed
increased modifiers apply first, then each selected support's more multiplier
separately. Elemental Focus scales fire, cold and lightning only. A support on
an effect with `CannotBeSupported`, a duplicate, an unknown level or a missing
tag is refused. Every applied multiplier is listed in `Breakdown.modifiers`.

**Support catalog v2 (#231).** `project_supports(tables, catalog="v2")` models a
support only if every stat is an unconditional more or increased damage
modifier (table `_STATS`: kind, damage types, required skill tags) or a stat
that does not change one hit (`_NEUTRAL`). `v1` stays the two supports above
with unchanged output. Each v2 entry carries the allowed and excluded type
lists, the mods and the neutral stats. `scale` sums all increased once, then
applies each more separately, filtered by damage type. The allowed and
excluded lists are postfix (`AND`, `OR`, `NOT`); leftover operands are OR'd. A
support is refused when the active skill fails the allowed list, matches the
excluded list or lacks a mod's required tag. Types follow the stat map of
PoB 2e216b1 (`ElementalDamage`, `PhysicalDamage`, `Hit`, `Melee`, `Area`,
`Attack`). Ailment and damage-over-time stats are ignored for one hit and
listed on the entry. Added types `Duration`, `Cooldown` and `SupportedBy*` are
allowed (markers); a selection where one support adds a type another filters on
is refused. An empty allowed list supports any skill, as PoB `CalcTools.lua:132`
does (Wall Fortress has one, so its less multiplier is eligible everywhere).
Implicit support flags are read from `GrantedEffectStatSets.ImplicitStats`:
six are allowlisted as neutral for one hit (ailment and armour break
suppression, wall shape), `global_cannot_crit` forces crit chance to 0 under
`typed-hit/3`, any other flag is refused. On the real client (Steam 27491293)
v2 has 13 entries: Controlled Destruction, Elemental Focus, Melee Physical
Damage, Concentrated Area, Wall Fortress (2), Deadly Poison (2), Deep Cuts (2)
and Deadly Ignites (3). `scripts/survey_supports.py` prints exclusions by
reason from a public support excerpt.

**Secondary hits (#224).** The caller passes `FollowUp` entries. A `contact`
repeats the primary hit with the same mitigated amount and owner. `on_hit`
and `on_kill` explosions need a source that differs from the skill, a damage
type and a positive amount. They never inherit the skill's supports. In the
encounter, contacts follow an accepted primary, explosions follow the primary
and each connected contact (`on_kill` only on a kill). Explosions trigger
nothing and contacts do not trigger contacts. Each record of a planned action
has a unique `event_id`, the `parent_id` of its trigger and an `owner`. The
plan's worst case counts against the event budget before the run starts.
Contact counts and explosion amounts are scenario inputs, not game data.

**Mitigation and timing (#226).** Each type uses the exact mean of its
scaled range. The hit deals the floored sum of the mitigated means. Physical
damage taken is `1 - min(3/4, armour / (armour + 10 * physical mean))`. Resistances are explicit,
in [-200, 75], unlisted types are 0. Both 75% caps are PoB `monsterConstants`
(`maximum_physical_damage_reduction_%`, `base_maximum_all_resistances_%`);
the player physical cap of 90% does not apply. Reports carry before and after
mitigation per record. The attack-time offset is column 23 of
`GrantedEffectsPerLevel`, unnamed in the pinned schema. The reader refuses
the capture if that column gains a name or changes type. A nonzero offset on a
spell, a fixed attack time or a negative value is refused.

## Limits

No accuracy, critical hits, damage rolls, ailments, quality, equipment
affixes, penetration, exposure or conditional enemy states. Two supports
only. The column 23 mapping rests on PoB parity, not a named schema field.
Contacts and explosions describe a stated scenario: no skill's real contact
count or trigger rule is recovered here. No DPS, build legality or live
patch claim follows from this audit. Remaining uncertainty is tracked under
#117 (patch evidence) and #135 (rule promotion).
