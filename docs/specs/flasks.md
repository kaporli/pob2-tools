# Flasks and charms (#332)

Opt-in. Without it `combat.survival_run`, `combat.uptime`, `evaluation.client_score` and every pinned digest give what they gave before.
Parent #80, #23, coverage-map package #324. Code: `catalog/flasks.py` (snapshot), `combat/flasks.py` (model), `scripts/flask_import.py`
(importers), `scripts/check_flasks_pob.py` (reference check). Evidence: `docs/evidence/flasks-332/`, `docs/evidence/COVERAGE-MAP/`.

## Client sources

Every game value comes from the client. `catalog.flasks/1` (`capture(install, tools)`, new snapshot, no other schema changes) reads:

| Table | What |
|---|---|
| `Flasks` | per base: Life and Mana recovered per use, recovery time (tenths of a second), utility buffs, base item row |
| `ComponentCharges` | per base (keyed by metadata path): maximum charges, charges per use. The second pair equals the first on every row; capture refuses a row where they differ |
| `UtilityFlaskBuffs`, `BuffDefinitions` | the stats a charm grants while it lasts (fire, cold, lightning, chaos resistance values; the rest are immunities and item rarity) |
| `BaseItemTypes` (`Implicit_Mods`) | the implicit mod of a charm base is its use trigger (`local_flask_use_on_affected_by_freeze`, `..._fire_damage_taken`, `local_charm_trigger_when_cursed`, ...). Every one of the 13 charm bases has one |
| `Mods` (domain 2) | 182 flask and charm mods (affixes and uniques), stat ids and ranges |
| `KeywordPopups` Flask, Charm, Power | charges per kill: Normal enemies half their Power, Magic their Power, Rare and Unique twice; a charm half of the monster's Power; Power multiplied by rarity (Normal 1, Magic 2, Rare 5, Unique 20); an average monster has Power 1; the charm slots are capped at 3 |
| `KeywordPopups` Quality | a flask gains 1% more Life and Mana recovery per Quality, a charm 1% increased duration per Quality (default maximum 20) |

Capture fails closed: the glossary text must read, the two charge pairs must agree, every referenced row must exist. The reference unit of
`RecoveryTime` is tenths of a second (the item text reads "Recovers N Life over S Seconds"); the client has no constant for it, so it is an
engine reading, confirmed by the reference rows (Lesser Life Flask 30 is 3 seconds). Searched without finding a client value for: the number of
flask slots, an initial charge count, a flask or charm cooldown, and when a charm may fire again. Triggers are read, how often the build meets
them is a declared input (below). Per-base `.it` files were searched (`Metadata/Items/Flasks/<base>.it`: absent; the abstract flask
files carry no numbers).

Snapshot of the build used here: `docs/evidence/flasks-332/flasks-snapshot.json` (hash `ff125346...`, 32 bases, 182 mods; numbers and ids only).

## What is modeled

`combat.flasks.report(index, items, Scenario)` reads two stat tables, `LOCAL` (the flask's own mods) and `GLOBAL` (items, passives, jewels),
and returns per flask: amount, instant share, recovery time, maximum charges, charges per use, charges gained per second with its parts, use
rate with its basis, effect uptime, charm buffs and trigger; and for the loadout: Life and Mana recovered per second, use rates, the uptime of
any Life or Mana flask effect, a Life effect, a Mana effect and a charm effect.

| Family | Stats read (client text) | Result |
|---|---|---|
| Recovery | amount (`local_flask_amount_to_recover_+%`, Life or Mana only, `local_flask_life_to_recover_+%_final`, "more if used on Low Life or Low Mana"), global Life and Mana recovery, recovery rate | amount per use, recovery time, gradual rate |
| Instant | `local_flask_recovers_instantly`, `local_flask_recovery_amount_%_to_recover_instantly`, charm "Recover N Life or Mana when Used" | instant share, instant recovery per use |
| Duration | local and global duration increases, final duration, charm duration, Quality | recovery time, charm duration |
| Charges | maximum, used, gained (local and global, per kind: Life, Mana, charm, all), per second, per minute, chance on kill, no charges, chance not to consume | maximum, per use, gain per second |
| Charm slots | `num_charm_slots`, `local_charm_slots`, `local_additional_charm_slots`, the client cap of 3 | charms beyond the slots are refused with a reason |
| Triggers | the 13 implicit trigger stats of the charm bases | the declared event rate of that name decides the use rate |
| Effect size | `flask_effect_+%`, `charm_effect_+%` | scales charm buff values and during-effect lines |
| During the effect | local physical damage reduction, chance to block, resistances, maximum elemental resistances | `apply_defences` |
| Conditions | "during any Flask Effect", "during any Life or Mana Flask Effect", "while you have an active Charm", "if you've used a Life, Mana or any Flask in the past N seconds" | `uptime.classify`, `uptime_inputs` |

Feeds:

* Uptime (`combat.uptime`, opt-in): `classify` reads the four effect wordings and the three "used a flask" events. The condition rows of items
  and passives with those wordings (for example "increased Cast Speed during any Mana Flask Effect", "increased Damage if you've used a Life
  Flask in the past 8 seconds") take their uptime from `flasks.uptime_inputs(report)` (`Scenario.declared` for the effect wordings,
  `Scenario.events` for the use rates). Without it the effect wordings have uptime 0 and say "no source"; the "used" events have no source.
  The use events are Poisson at the use rate (`1 - exp(-rate x window)`).
* Defences: `apply_defences(Defences, report, active)` adds charm resistances, during-effect resistances, maximum resistance, physical
  reduction and block (a `MitigatedDefences` when it needs one). `active` is True (the worst case for a hit that lands while an effect
  lasts), False, or an uptime 0..1 (each effect scaled, an average). `condition_words` returns the wordings that hold while the effects are
  active, for `defences(conditions=)` and `HitRequest.conditions`.
* Survival timeline (`survival_run`, geometry runs): `recovery(report, base)` returns a `survival_run.Recovery` with the average flask Life and Mana per second added (a `FlaskRecovery`,
  a subclass of `Recovery` with `flasks=True`; `Recovery` itself is unchanged. The result then lists `recovery.flasks` and drops "flasks" from `not_modeled`).

## ClientScorer (opt-in)

`from_client(..., hashes={..., "flasks": <catalog.flasks/1 hash>})` or `ClientScorer(..., flasks=<catalog.flasks.load index>)`; the rule id gains
`+flasks`. A build carries `Build.flasks` (worn `combat.flasks.Item`s), `Build.flask_scenario` (a `combat.flasks.Scenario`) and `Build.flask_active`.
Without the opt-in, or with `Build.flasks == ()`, every result, digest and pin is the old one; a build with flasks and no snapshot is refused.
The rest of the build's stats (nodes, worn mods, jewels) are the global flask stats.

* `score` (the community method, like charges assumed present): the effects hold (`flask_active=True`). The wordings of `condition_words` join the
  build's conditions, so the item, passive and support rows that ask for them apply in the hit and defence paths. `apply_defences` changes the pools
  (resistances, maximum resistance, physical reduction, block), and the hits-to-die search becomes `flasks.survives`, a timeline that adds the
  average flask Life and Mana per second between hits (the same answer with no recovery, see [leech.md](leech.md) point 10). `survival["survives"]` follows the timeline;
  `survival["flasks"]` lists each flask (uses per second and its basis, effect uptime, charges), the rates and the uptimes.
  `flask_active=False` leaves the effects off, a number or `{"flask": u, "charm": u}` scales each by its uptime.
* `score_uptime`: the flask report gives `Scenario.events` (`use_flask`, `use_life_flask`, `use_mana_flask`, `use_charm`) and `Scenario.declared`
  (the effect wordings). What the caller declares wins. Each condition state is scored with `flask_active=False` (the state decides the wordings),
  so the weighted dps mixes the states by the uptimes. `UptimeScore.flasks` reports the uptimes and the survival with each effect scaled by its uptime
  (the effect rows of items and passives are weighted in the dps, not in that survival). The flask scenario defaults to the uptime scenario's kill rate
  and events.
* Tests: `tests/unit/test_flask_scorer.py` (defence, survival, hit and uptime through the scorer, charm resistances against the reference).
  Reference through the scorer: `pob_charm_resist.json` (`run_scorer_cases.py`): PoB changes of the four resistances with Ruby, Sapphire, Topaz and
  Amethyst charms worn, three at once, and Charm Effect from a ring (9 cases, 36 changes) equal the scorer's. Flask-domain during-effect lines
  (Granite-style) have no reference row: the PoE 2 base items of this build have none; their pools change is tested against the engine's own arithmetic.

## Model choices (for #135)

1. Steady state: a flask or charm is used at the rate its charges allow and its effect permits; no opening burst, no starting charges. A flask
   is not used again while its recovery lasts; a charm is not triggered again while it lasts (client text silent). Charm uses per second =
   `r / (1 + r x duration)` for an event rate `r`, at most charges gained per second over charges per use.
2. Charges gained: kills per second x charges per kill x (1 + increases). Charges per kill are the glossary figures with the rarity mix and the
   base monster Power declared. Per-second and per-minute generation and the chance to gain a charge on kill are added after the increases.
3. Amounts: base x (1 + summed increases) x more rows x (1 + Quality). Recovery time x (1 + duration increases) x duration more / (1 + recovery
   speed). The reference agrees on every case; Quality is a "more" on recovery as the client text says.
4. Duration and Quality on a charm are summed with the other increases (client text: "1% increased duration per Quality"). The reference
   multiplies them; the one reference row that has both is a reported known difference.
5. Maximum charges and charges per use are rounded down. The reference keeps a fractional maximum; the check compares with the rounded value.
6. Effects of different flasks are independent: uptime of any = 1 - product of (1 - uptime of each). A flask that recovers instantly has no
   effect time.
7. Effect increases scale buff values (charm resistances, during-effect lines), not recovery.
8. The average recovery spreads each use over time. It does not place a use against a hit; the timeline only sees a per-second rate.

## Declared inputs

`Scenario`: kills per second, the rarity mix of kills, the base Power of a killed monster (client average: 1), charm trigger events per second by
name, the low-life and low-mana states, an optional cap on flask uses per second, and the raw stats of the rest of the build. No default is
assumed for the trigger events: a charm with no declared event has no use.

## Reference rows

`scripts/check_flasks_pob.py` (offline) compares the engine with 59 reference items (PoB 0.26.0 at 2e216b1 as test oracle: 31 base items and
28 items with mods, built headless with `Pob2Engine`, never the MCP server; `run.py`, `custom_flasks.lua`, `cases.json`, `pob_flasks.json`).
443 values: 442 equal, 1 known difference (choice 4), 0 different. Compared: duration, maximum charges, charges per use, Life and Mana
base, instant and gradual parts, instant share, gain per second from per-minute, gain increase. The reference forces Quality 20 on flasks and
keeps charm data only for charms, so flask rows use Quality 20. Output: `docs/evidence/flasks-332/check.txt`. Test:
`test_the_reference_rows_match`.

    python docs/evidence/flasks-332/run.py <PoB checkout at 2e216b1> docs/evidence/flasks-332   # needs pob2-mcp on PYTHONPATH
    python scripts/check_flasks_pob.py --out docs/evidence/flasks-332/check.txt

## Importers

`scripts/flask_import.py`: the account API character export (rows with `inventoryId` "Flask": flasks and charms, base type, client mod ids
and stat values) and a build file (`<Item>` text and the `Flask N` and `Charm N` slots; each line is matched to a flask mod by its stat
reading through the client stat descriptions). Both give `combat.flasks.Item`s with the base's own trigger. A line or mod that is not mapped is
listed with its reason. Unverified: charms are read from rows with `inventoryId` "Flask" like flasks; no real character export is in the
repository (the existing fixture is synthetic), so the inventory id and the shape of the mod rows of a flask are assumed. The build file slot names
(`Flask N`, `Charm N`) are the ones the build tool lists. `chayula_import` still lists flasks and charms as not scored by the hit scorer and points at this tool.

## Coverage

Claimed stats (`combat.flasks.claims()` and `partial_claims()`, imported by `scripts/coverage_map.py`): 64 stat ids, each read by the model (the
test `test_a_claimed_stat_changes_the_report` runs every one) and reaching the scorer (`tests/unit/test_flask_scorer.py`). With them and the
uptime wordings the map goes from 17.37% to 18.86% overall; flask mods from 0% to 52% prefix, 73% suffix, 33% unique, 100% implicit; the family
"flasks and charms" from 0.14% to 52.16%. A flask's own stats count
only on flask-domain mods (the model reads them from the flask); the global stats count on items, passives and jewels.

Modeled means a `ClientScorer` path consumes the stat (rule of `docs/specs/coverage-map.md`). Partial, with the reason in the map: Mana
recovery stats (`local_flask_mana_to_recover_+%`, `..._when_on_low_mana`, `charm_recover_X_mana_when_used`, `flask_mana_to_recover_+%`,
`flask_mana_recovery_rate_+%`: only a Mind Over Matter Mana pool reads Mana in the timeline) and `local_unique_flask_block_%_while_healing`
(block applies only to a hit that declares its source; the scorer's profile hit is plain).

## Refused, with the reason

| Family | Reason |
|---|---|
| Ailment immunities and removal, curse removal, "use on affected by" on rolled flasks | no ailment model in survival; the charm base trigger is read, the immunity is not scored |
| Onslaught, Soul Eater, rage, charges and similar effects during the effect | no consumer of those states |
| Speed during the effect on the flask itself (`local_attack_cast_movement_speed_+%_during_flask_effect`) | flask-domain mods are not in the gear index, so the hit rows cannot take them; the same line on a ring or node works through the uptime wordings |
| Guard (`charm_gain_X_guard_for_duration`, guard from flask recovery) | no guard pool in the survival model |
| Consecrated, chilled, smoke ground, knockback, taunt, flee, minion heal, zealot's oath, bloodworms | no area or minion model for them |
| `local_unique_flask_instantly_recovers_%_maximum_life`, recover all mana | need the maximum pool at the use; the rate feed has none |
| Life recovery also to Energy Shield or Mana, overcap, "instead" rules, removal of recovery from the other pool | no consumer |
| Recovery gained on skill use, on crit, per Power Charge, flask charge theft | no per-event flask model |
| Flask slots (2), starting charges, wells and checkpoints | not in the client files searched |
| Hybrid and unique flasks with a base outside the 32 client rows | no row |

## Remaining

The `+sustain` opt-in (`docs/specs/sustain.md`) reads Guard, the item-domain flask lines, "also recovers", "instead" and overcap rules, charge transfers and
recovery per flask use. Not read by either: flask-domain during-effect hit lines into the hit rows, guard, ailment immunity as an avoided hit share, instant recovery proportional to the
pool, a timed use schedule against the hit schedule (the survival timeline uses the average rate), and the remaining 224 stats of the
"flasks and charms" backlog package.
