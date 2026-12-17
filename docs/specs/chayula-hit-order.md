# What counts as a Herald hit? (#196)

Steam 27464856. The strongest reading of the client is **one application
for each successful qualifying hit**. The third Tempest Flurry use can
therefore contribute three applications against one target if all three
strikes land there. Keep a one-per-use alternative until execution evidence
settles any internal limit. An attempted strike alone earns nothing here.

## Reproduce the evidence

Use PowerShell 7 and [the same pinned reader](chayula-recovery.md).
Check Steam build and StateFlags before and after the read. Keep raw
descriptions local. The optional switch adds evidence to the Decay output.

```powershell
$node = "$toolsDirectory/node_modules/node-win-x64/bin/node.exe"
& $node scripts/chayula_dat.mjs $steamGameDirectory $toolsDirectory --order > "$privateOutput/order.json"
Get-FileHash "$privateOutput/order.json"
& $node --test scripts/chayula_order.test.mjs scripts/chayula_decay.test.mjs
python -m pytest -q tests/unit/test_chayula_hit_order.py tests/unit/test_chayula_chains.py
```

Two reads matched SHA-256
`d57ffe3789729dbf6555398c4a6363c529304ad3781e6f042e672aa71895cd2c`.
The original --decay output retained its #194 hash. Check evidence.skills
by GrantedEffects ID and evidence.keywords by KeywordPopups ID. All row
numbers start at zero.

* TempestFlurryPlayer 345 points at ActiveSkills 728. It has Attack, Hit
  and Strike types and describes three strikes on use three. Strike 75
  identifies a direct hit. IceStrikePlayer 225 links to 623 and describes
  a slower finisher on its third use.
* HeraldOfChayulaPlayer 447 links to 938. It checks non-Herald attack
  hits for application and attack killing blows for consumption.
  Hit 101, Herald 197 and KillingBlow 447 distinguish a lethal hit from
  a damage-over-time death. Buff 3360 independently links the two stat IDs
  in this same client. Neither field specifies callback priority.
* HeraldOfChayulaActivePlayer 448 links to 939. A manual explosion on a
  living target can propagate to other Decayed targets hit by the resulting
  explosions. Keep this separate from death transfer. Explosion set 562
  forbids inflicting Decay. That alone does not forbid consuming existing
  Decay on another target.
* Decay 1069 describes a debuff. Consume 176 gives skills priority among
  competing consumption benefits and describes one second of immunity
  after full debuff consumption. The transfer stat does not say it consumes.
  This priority cannot establish whether transfer reads an empty store.
  Treat the immunity as a separate hypothesis for repeated manual use.
  No Herald-specific exception was identified in these rows.
* [PoB's Decay calculation](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/pull/2727)
  excludes the Herald hit and explosion. Its repeated-use treatment for
  per-second effects cannot answer this question.

## Killing-blow traces

Assume one owner, one target, no missed hits, no expiry or cap within the
sequence, additive applications, a single eligible surviving neighbour,
20% copied without subtracting from the source, full consumption and one
raw Chaos damage per unit. Level 9 is an illustration. The sequence omits
any extra fourth-use bolt contact. The synthetic calculation stops at the
lethal contact. It measures pre-mitigation amounts, never target access or DPS.

With the optimizer package on PYTHONPATH run the following Python from
the directory containing order.json.

```python
import json
from pathlib import Path
from pob2opt.chayula.hit_order import all_orders

data = json.loads(Path("order.json").read_bytes())
sets = data["decay"]["effects"]["HeraldOfChayulaPlayer"]["statSets"]
level = next(r for r in sets[0]["levels"] if r["GemLevel"] == 9)
stats = dict(zip(level["FloatStatIds"], level["BaseResolvedValues"], strict=True))
amount = stats["skill_grants_apply_X_decay_on_hit_with_non_herald_attacks"]
for lethal in range(1, 7):
    rows = all_orders((1, 1, 3, 1), lethal=lethal, amount=amount)
    print(lethal, sorted({(t.explosion, t.received) for t in rows}))
```

Contact six is the first in this example that separates all ten modeled
orders using **both** the explosion and the neighbour's received amount.
Distinct pairs by lethal contact were 3, 5, 5, 5, 7 and 10.

| Application | Lethal hit adds before consumption | Explosion | Transfer after consumption | Transfer before lethal addition | Transfer after addition, before consumption |
| --- | --- | ---: | ---: | ---: | ---: |
| First hit of each use | No | 75 | 0 | 15 | n/a |
| First hit of each use | Yes | 100 | 0 | 15 | 20 |
| Every hit | No | 125 | 0 | 25 | n/a |
| Every hit | Yes | 150 | 0 | 25 | 30 |

A fresh target killed on the first contact can distinguish a zero pool
from a 25-unit pool, but cannot distinguish the two hit policies. A zero
amount alone cannot tell whether an empty explosion fired.

The chain resolver reproduces all ten scenarios with one contact per tick.
For the two split reads, pass transfer_before_batch=True to chains.run
with transfer_then_consume. In the first death wave, only earlier stacks
contribute to transfer. All live stacks fuel the explosion. Subsequent
waves can transfer stacks just received. A batch excludes all concurrent
new stacks from that early read, so it cannot distinguish individual
contacts within a tick. The default alternatives call still covers the
two original orders. A separate event replay checks all ten scenarios for
32 partitions of six contacts and six lethal positions. Preserve coincident
scenarios. No store is created on a corpse.

These are falsifiable conditional predictions. No execution trace determined
which order runs on the server. Keep the [register](chayula-rules.md)
unmodified and the blind set sealed.
