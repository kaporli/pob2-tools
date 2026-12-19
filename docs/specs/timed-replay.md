# Catalog-timed encounter replay (#80)

Rule `base-timed-mana/1` models a single actor performing explicit, non-overlapping
actions. It binds timing and payment before the first event. Damage, requests,
target selection, weapon timing and aggregate rate factors are scenario inputs.
No build import, game launch or recording is involved.

## Reproduce

Use the [offline catalog setup](skill-costs.md). Obtain and retain three
SHA-256 digests for a reviewed installation. Pass them independently of
the new capture. All raw data stays local.

```powershell
python -m pob2opt.catalog.skill_costs --install $game --tools $tools
python -m pob2opt.catalog.skill_timing --install $game --tools $tools
python -m pob2opt.catalog.action_profiles --install $game --tools $tools
python scripts/check_timed_replay.py --install $game --tools $tools --cost-hash $costHash --timing-hash $timingHash --profile-hash $profileHash
python -m pytest -q tests/unit/test_action_profiles.py tests/unit/test_combat_timing.py tests/unit/test_timed_replay.py tests/unit/test_encounter_payments.py
```

The audit requests one synthetic hit per catalog level with an 800 ms weapon
interval, 100% speed and recovery rates and enough mana. It opts into an
animation-length drain for rate rows. It compares payment, impact time,
cooldown and stored uses to separate rational calculations. Counts describe
this model's coverage. Keep the existing flat-only replay for older fixtures.

## Replay API

```python
from pob2opt.catalog import action_profiles, skill_costs, skill_timing
from pob2opt.combat.encounter import Action, Actor, Target
from pob2opt.combat.timed_replay import TimedReplay, TimedRequest

engine = TimedReplay(skill_costs.capture(game, tools), cost_hash,
                     skill_timing.capture(game, tools), timing_hash,
                     action_profiles.capture(game, tools), profile_hash)
request = TimedRequest(Action(0, effect_id, "target", 10, 0), level,
                       "attack", weapon_us=800_000, speed_pct=125,
                       recovery_pct=110)
report = engine.run(Actor(30), [Target("target", 100)], [request], 5_000_000)
```

Use absolute Paths and an exact primary effect ID. A zero duration in the
request is a placeholder for resolution. The simulator still rejects
zero-length actions. A mismatched snapshot fails construction. An unsupported
request refuses the script atomically. Bindings and hashes accompany modeled
results. A binding records the planned payment. Inspect cast records and
`result.drained_units` for actual expenditure.

## Evidence and assumptions

* Profiles join GrantedEffects.ActiveSkill to ActiveSkills and resolve
  ActiveSkillTypes through ActiveSkillType. Only manual gems with an
  unambiguous Attack or Spell tag qualify. The simulator rejects explicit
  triggers, instant actions, reservation skills and other special profiles
  listed in timed_replay.py. Eligibility for a specific character remains unknown.
* Base attack interval uses positive AttackTime in milliseconds or the
  supplied weapon interval. Apply the level attack speed multiplier to rate
  exactly once. Casts use positive CastTime. Divide the interval by the
  requested speed factor and round up to a microsecond. See PoB
  [attack rate](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/ce566eac45ea8a86477f513c7ee65a1ebe60014e/src/Modules/CalcOffence.lua#L2579-L2580)
  and [speed](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/ce566eac45ea8a86477f513c7ee65a1ebe60014e/src/Modules/CalcOffence.lua#L2874-L2887).
* Scale cooldown by inverse recovery rate. Single uses round up to the
  [33 ms PoB tick](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/ce566eac45ea8a86477f513c7ee65a1ebe60014e/src/Modules/Data.lua#L241).
  Multiple uses round up only to microseconds per
  [the cooldown formula](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/ce566eac45ea8a86477f513c7ee65a1ebe60014e/src/Modules/CalcOffence.lua#L410-L433).
  Stored uses begin full unless supplied with pending absolute recharge times.
  Model recharge serially from cast start. The common raw group 66 and bypass
  5 are treated as independent skills without bypass for this scenario only.
  Reject other codes and paused recovery. These assumptions require separate
  evidence before applying to game-specific rules.
* Mana pays once at cast. ManaPerMinute requires explicit
  `drain_during_action=True`. The model uses the animation interval only,
  excluding projectile travel. It requires sufficient mana after regeneration
  for the whole interval before starting. Actual drain stops at termination.
  Gross drain units are 1/60,000,000 mana. The pool retains the exact balance
  as whole mana plus millionths and sixtieths of a millionth. Recovery above
  the unreserved cap is discarded. A skipped attempt consumes no charge or mana.
* Channel duration is a scenario choice. This path does not infer a player's
  hold time, cost conversions, percentage costs, support multipliers, dynamic
  speed changes, charge bypass or final character damage. Keep rankings and
  patch verification unchanged.
