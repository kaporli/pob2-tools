# Recovery in one timeline: recoup, conditional recovery, Guard, wider flask stats (#332, #352, #354)

Opt-in. `from_client(..., hashes={..., "sustain": H})` or `ClientScorer(sustain=)`; the rule id gains `+sustain`. Without it every result, digest and pin is as before.
Code: `catalog/sustain.py` (snapshot `catalog.sustain/1`, which holds a `catalog.leech/2` body), `combat/sustain.py` (model), `evaluation/sustain_score.py` (scorer calls),
`combat/equipment_counts.py` (counts the gear fixes, opt-in with `item_properties`). Evidence: `docs/evidence/sustain/`.

The snapshot carries its own `catalog.leech` and `catalog.flasks` bodies, so one opt-in runs leech, flasks and this model. With none of the new stats on the
build the timeline is the one of `combat.leech.survives` (tested).

## Client sources

| Rule | Source |
|---|---|
| Recoup time 8 s, Overflow 1.5 x maximum, Guard limit 200% of maximum Life and one buff at a time, Life Recharge 12.5% per second after 4 s, Low Life 35%, Recently 4 s, Eternal Youth, Oasis, Zealot's Oath, Scarred Faith | `KeywordPopups` texts, parsed; a text that no longer states its rule refuses the capture |
| What each stat does and its condition | its stat description |
| Flask and charm lines of uniques in the item domain (58 mods) | `Mods` |
| Life recoup: flat, per Tribute and per 5 Rage shares add into one percent | executable 0x27bc320 (Mana 0x27bc170, physical prevented 0x27f39e0) |
| Life recoup is multiplied by the Life recovery rate and its "more" rows; Life recoup that also (or instead) goes to Energy Shield by those of Energy Shield | 0x26527b0, 0x2657770 |
| Recharge delay: ((override, else base) + additions - sooner) / (1 + faster / 100); never at -100% or less | 0x27988c0, 0x2798b10 |
| Recharge rate: all increases in one sum, with the recovery rate increases of the resource | 0x2799050; Energy Shield 0x2656f70, Life Recharge 0x26520b0 |
| Regeneration: the increases of each condition in one sum, "more" rows multiply | Life 0x26508e0 and 0x2650e80, Mana 0x2653330, Energy Shield 0x2655edc |
| Regeneration given to Energy Shield instead of Life; Life Recharge; overflow | 0x2651890, 0x2652060, 0x2652000 |
| Flask Life recovery: "on Low Life" adds to the increases; Oasis, Eternal Youth and the "more" rows multiply; instant flags | 0x27af1d0, 0x27af710, 0x2800560 |
| Damage taken from Mana before Life: the shares add | 0x2780845 |
| Leech of a resource is removed when its pool fills | `KeywordPopups` texts of leech |
| Leech increase after a Life flask counts for every leech | 0x27191d0 |

RVAs are of `PathOfExileSteam.exe` build 27491293. The one addition to the recharge delay is `energy_shield_recharge_delay_+_ms_if_all_equipped_armour_items_grant_energy_shield`:
no mod, passive, skill stat set or buff row of the client carries it, so the model has no input for it.

## What the model does

* `score`: a conditional stat counts when `Build.conditions` declares its wording (or `Build.counts` its count).
* `score_uptime`: `UptimeScore.sustain` holds the uptime of each condition and `average_survival`, the survival with every conditional recovery stat weighted by
  that uptime and kills at the scenario's (or derived) rate. Flask uses feed the conditions and the conditions feed the flasks, two rounds. Charges a flask or
  charm grants on use join the charge sources.
* `survival["recovery"]["sustain"]`: recoup rows and seconds, recovery per event, recharge starts, overflow, Guard, damage from Mana first, and every stat read
  with its weight.

Stat tables: `VOCAB` (nodes, items, jewels, socketed cores), `FLASK_GLOBAL` (stats of the build that act on flasks), `FLASK_LOCAL` (lines of the flask or charm).

## Model choices (#135)

The client files and the parts of the executable read here do not settle these.

1. A condition weighs 1 or 0 as declared in `score`, its uptime (times the count) in the average.
2. Recovery per event is a rate: events per second x amount. A net loss of Life between hits stops at 1.
3. Each hit starts its own even recoup stream from the damage that left the pools. "Prevented" is the hit's damage of the type before armour, reduction and
   resistance less what is taken; an evaded or blocked hit prevents nothing here (the average hit counts by its chance not to be blocked). The recovery rate rule of Life and Energy Shield is used for Mana.
4. An event that starts the recharge comes at a rate r: the mean wait is (1 - e^(-r x delay)) / r.
5. Guard comes once per use period, the first after one period, and takes damage of every type.
6. Damage from Mana first is taken after Energy Shield while Mana lasts. The skill's own Mana cost is not subtracted from that Mana.
7. Scarred Faith takes the monster Power the flask scenario declares (default 1).
8. A chance for faster Recoup uses the mean speed.
9. `equipment_counts`: a Fire, Cold or Lightning Resistance modifier is a mod the client tags with that resistance (`Mods.ImplicitTags`): all Elemental
   Resistances, two-element, maximum and minion resistances count, penetration does not. The client only reads the number of such items
   (0x2720090, 0x2720190, 0x2721610, 0x2721710); nothing in it writes the number (stat index and decompiled text searched by id and index), so the
   tag is the closest client source. A socketed core is not a modifier of the item. Supports of skills the build does not list are not counted.
10. Recoup of a flask or charm effect counts by `Build.flask_active` (True 1, False 0, a share as given), in the averaged survival by the uptime of that
   flask or charm. A charm that cannot be used recoups nothing.
11. One event starts the recharge at most once: chances of the same event add up to 100%.
12. "On Low Life", "on Full Life" and "not on Full Life" hold for the whole timeline or not at all (`score`), or by their uptime (`score_uptime`). The timeline
   does not evaluate them from its own Life, so these stats count as declared by the user.

13. Leech is removed when its pool is full. A hit on a full pool then meets no leech until one of the build's own hits lands, half an interval later on
   average. Vaal Pact, leech overflow, the excess that goes to Energy Shield and the stat that keeps the effects avoid it for Life.
14. A recovery over seconds "when you Block" runs once: a new block starts it again. The chance that it runs is the chance that one of the hits of those seconds
   was blocked. The hit has to declare its source to be blocked (`Defences.block`); the stats `block.md` reads (gains on block) are other stats.
15. Life leeched per spell cast is one more instance of Life leech: over time the larger of it and the hits' leech recovers.
16. A vampiric boost changes the leech only; its more Physical Damage is not in the hit. The client marks the use of the skill, so a boost covers all its hits.
   A timer ("once every x seconds") is a buff on the character, one per stat (0x1d77e30, asked at 0x1d7e490), so it counts
   the uses of both hands. Whichever weapon has the stat, it counts for both: the check compares no hand, but whether the stats it reads (0x1c175b0) are already
   those of the striking hand is not settled. The uses are taken as exactly regular: every n-th is boosted, n = the timer x the use rate
   rounded up. Each hand gets the same share. With several timers the largest share counts, a floor: the client keeps them apart.
17. A channelling skill that is scored is channelled the whole time.
18. The skill's Life and Energy Shield cost comes off the net rates of the timeline, after everything above ([skill timing](skill-timing.md#life-and-energy-shield-paid)).

## Cases where more is worse

Recovery that arrives on a full pool is lost, and a timer waits for a whole use. Four stats can therefore lower the result:

* Leech, because a full pool removes it (choice 13, the client's glossary). 1000 Life, hits of 100 per second, a new hit of the build 0.25 s later on average:
  after 4.5 s 130 Life leeched per second leave 962.5 Life and 140 leave 935, because 140 fills the pool before every hit.
  * The verdict of a build with Life only and other recovery that is constant and not below 0 never turns from "survives" to "dies" by it. After a hit on a full
    pool the Life that the j-th hit finds is M - j x hit + j x other recovery + leech x (seconds with leech so far), and those seconds are the same for every
    amount. More leech finds more Life at each j, so it is full again no later and dies no earlier. Tested on 3000 random fights (fixed seed).
  * Two cases remain, by the client's rule alone. By hand, with the enemy's hits at 1, 2, 3 s, the build's own at 0.5, 1.5, 2.5 s and leech from an own hit
    until the pool is full. Energy Shield leech with Life behind it: 100 Life, 100 Energy Shield, 100 a hit. 99 per second is never full again: 50.5 Life lost at
    the second hit, then 1 per hit, dead at the 52nd. 101 fills the pool before every second hit: 49.5 Life lost at each hit between, dead at the sixth. Life
    leech beside a Life cost: 100 Life, 45 a hit, 40 Life paid per second. 79 finds 99.5 Life at the first hit and 6 less at each later one, dead at the 11th.
    81 is full just before the first hit and has no leech for half a second after it: it finds 99.5, 55, 51, 47 and 43, dead at the fifth.
  * The timeline has the same rule with the mean time to the next own hit and with leech running at the start, so its falls lie at other amounts (that cost: 39
    dies at the third hit, 41 at the second). Recoup, Guard and the recharge are not in the proof.
* Use rate, with a vampiric timer (choice 16): 1.00 use per second boosts every use of a 1000 ms timer, 1.01 every second one, 0.505 per second. It is a step of the
  client only when the uses come exactly regularly; the count is never above one boost per timer.
* Damage taken from Mana first. 1000 Life, 400 Mana, a hit of 200 per second: without Life recovery the build dies at 7 s with 25%, 50% and 100%. With 100
  Life regenerated per second it dies at 13 s with 50% and at 11 s with 100%: Mana takes the first hits alone and the regeneration of those seconds is lost.
* Faster Recoup, by less than 0.1% of Life: 1000 Life, hits of 50, 50% recouped, 50 Life regenerated per second leave 988.3 Life at 50% increased speed and
  987.5 at 100%, because more of a stream lands after the pool is full.

## Partial, with the reason

* Stats that only move Mana (Mana recoup, regeneration, recovery on kill, Mana flask amounts): Mana reaches the survival only when damage is taken from Mana.
  `leech.py` counts the unconditional Mana regeneration stats as modeled under an older reading; that claim is not changed here.
* Charges a flask or charm grants on use: only `score_uptime` with a charge model reads them.
* `recharge_flasks_on_crit`, `gain_flask_charge_on_crit_chance_%_while_at_maximum_frenzy_charges`, `life_flask_recovery_is_instant` and its Low Life form:
  they change the uptimes of `score_uptime` and no number of `score`.
* `equipment_counts` over every skill (at least 5 or 10 supports of a colour, per N supports of a colour): the supports of other skills are known only with
  `Build.buffs` or `Build.reservations`.
* Everything that happens on a kill (recovery on kill, recharge on kill, "on kill effects occur twice"): needs a declared kill rate or `derive_kills`, as the
  charge generators on kill. The flask charges from kills need one too; `flasks.py` counts the charge stats as modeled and that is not changed here.
* A partly instant flask recovery (`flask_recovery_amount_%_to_recover_instantly`, its Low Life form and the flask's own
  `local_flask_recovery_amount_%_to_recover_instantly`, counted as modeled before): it averages to the same rate. A fully instant flask has no effect time,
  which changes the uptimes.
* Deflected-hit recoup, and everything on block: the profile hit of `score` does not declare its source. `score_block` declares it (`block.md`, Recovery).
* Leech stats of attacks, recovery and leech per spell cast, recoup while channelling: "scored for n of m" skills of the kind (`skill_kinds`).
* Vampiric strikes: the leech is read, the more damage is not.

## Server side or read another way

145 stats of the model and of the item requirement rules were searched with `scripts/exe_stat_loads.py`. For 48 no `mov edx` load of the stat index was found, among them `recoup_speed_+%`,
`damage_taken_goes_to_life_mana_es_over_4_seconds_%`, `flask_recovery_amount_%_to_recover_instantly`, `charm_gain_X_guard_for_duration` and
`local_strength_requirement_+%`. The stat index of the executable (#374) agrees: of those 48 it has no reference
for 46, `life_mana_flasks_restore_mana_life` is only compared with a stat parameter (0x48b600, 0xa48be0) and `local_strength_requirement_+%` is only in a data
array. That does not prove the client never reads them. Their effect is taken from the stat text; how they combine is a model choice.

## Open

* Recovery of Runic Ward in the timeline: `score_block` spends Ward as a reserve (`block.md`). Whether a second block starts a second recovery over
  seconds: the client does not settle it.
* Recoup against enemies with Open Weakness; movement speed applied to the recharge rate.
* Flask lines: ailment, curse and bleeding removal, Onslaught, possession, ground effects, minion and companion recovery, stats that exist on supports only,
  `non_unique_life_flasks_always_applied...`.
* Dps weights of flask conditions under `derive_kills` use the flask rate at the declared kill rate until #371, which recomputes the flask report. A flask scenario
  the build declares keeps its own kill rate in both.
* "Fire and Lightning" and "Cold and Lightning" Resistances, plain (ring implicits, uniques, jewels) or per item with the third resistance: the stat lexicon
  reads only the Fire and Cold pair.
* Socketed cores are read by the item's own class; the "as well" classes reach only the item's rows (`catalog.gear`).
