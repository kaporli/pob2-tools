# Periodic damage replay

Use the generic encounter simulator with resolved inputs. An Action with
positive ticks applies its effect on impact if the target survives. The first
tick follows one interval later. Each stream has at most one queued tick.
The simulator uses target and effect_id to identify a group. An omitted ID
selects a separate group by skill. Explicit IDs never alias implicit IDs.

| effect_mode | On reapplication while active |
|---|---|
| stack (default) | Each impact starts an independent stream with its own owner and damage. |
| refresh | Keep the prior owner, damage and next tick time. Reset remaining ticks to the incoming count. Require the same interval. |
| overwrite | Cancel the previous stream and start a full new interval with the new owner, damage and count. |

Impacts precede ticks at equal times. A refresh counts a tick due now toward
the new remaining count. An overwrite cancels it. Canceled events still use
the event budget. Attack costs apply at cast only. Target death stops damage.
Effects at exactly 120 seconds appear in the trace and remain outside the
fixed score window.

For example, A impacts at 1 microsecond and B at 11. Both apply two ticks
ten microseconds apart with the same explicit ID. A deals five per tick and
B deals nine. Stacking deals 28 in total. Refreshing deals 10, both credited
to A at 11 and 21. Overwriting deals 18, both credited to B at 21 and 31.

These are explicit simulation choices. No skill is automatically assigned
a game rule. Inconsistent group rules fail before the encounter begins.
Catalog replay reports an unsupported outcome for these combinations.
Damage calculation, resistances and target selection remain caller inputs.

Run `python -m pytest -q tests/unit/test_periodic_effects.py tests/unit/test_periodic_oracle.py tests/unit/test_catalog_replay.py tests/unit/test_encounter.py tests/unit/test_encounter_recovery.py`.
