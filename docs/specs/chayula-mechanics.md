# Grant, dagger and defense diagnostics

This follows [snapshot screening](chayula-live.md). Use a trusted disposable
PoB process and keep every input, report and log outside the repository.
The pin and the desktop build stay unchanged.

## Reproduction

Run `node scripts/chayula_dat.mjs GAME TOOLS --mechanics` twice, redirecting
each output to a different private JSON file. Require matching hashes and a
stable client build. This projection includes primary effect levels beyond the
historical Decay screen. Record the runtime revision and original XML digest.

Use a feasible copy from the screening step, with a direct main attack,
two daggers, a shared passive tree and no alternate weapon sets. A linked gem
can be disabled in memory with `live_groups.disable_gem`. The inputs below
are local paths. Start a fresh session per case. The trial changes two possible
skill flags in memory, so never reuse that session for regular calculations.

```python
import json
from pathlib import Path
from pob2opt.evaluation.worker import PobSession
from pob2opt.chayula.live_mechanics import probe

xml = Path("variant.xml").read_bytes()
tables = json.loads(Path("mechanics.json").read_bytes())["tables"]
output = Path("probe.json").resolve()
session = PobSession({"pob_root": str(Path("runtime").resolve())})
try:
    result = probe(session, xml, tables, targets=1)
finally:
    session.close()
with output.open("x", encoding="utf-8") as handle:
    json.dump(result, handle, default=str, sort_keys=True)
```

## Interpretation

The original capture uses the unmodified engine. Match primary active effects
by group identity and effect ID. A tree grant follows PassiveSkills.GrantedSkill
through SkillGems, GemEffects and GrantedEffects. Item grants come from
the native equipped item list. Group numbers can change after merging.

The experimental checkout at 3d6df1a processes imported skills in
`Classes/ImportTab.lua`. In `Modules/CalcSetup.lua`, legacy group matching
uses the fromTree and fromItem flags, source and level checks. The trial
only enables a flag for a matching pair with one bound parent, one unsourced
group, equal gem identities and no extra links on the generated grant.
The tree case also requires absent crafting metadata. That absence alone
cannot establish exclusivity. The item case checks the imported level
against the original item grant. The engine can reduce an item grant to
a level permitted by character level and attributes before bonuses.
Check flags_tested and support_ids. Linked skill IDs and enabled states must
survive. A merged Herald yields one conditional base Decay amount. Never add
the competing levels. This experiment cannot observe server buff state.

Projectile cases use the primary stat set at effective level, standard quality,
the dual dagger multiplier and an allocated doubling passive. The range
brackets rounding of quality and final count before doubling. It excludes
extra projectiles from resource spending, alternate quality and other modifiers.
Compare a single doubling roll per volley, distinct targets and a hypothetical
all-overlap ceiling. Optional chaining assumes already bleeding targets and
one additional distinct destination per primary. No proc or overlap estimate
is automatically applied to DPS. Weapon line matches require compatible local
stat ranges. Conditional Corrupted Blood and recovery require a qualifying
weapon hit or actual removals. No uptime is inferred.

Exposure uses incoming attack times from uninterrupted public development
runs. Each replay treats all hits as one element. It applies the corresponding
resistance, a deterministic melee evasion accumulator with four starting
phases, then shield and life. Recovery includes native life regeneration.
The second case adds mean life on hit per completed attack and life on kill.
Damage at the same time precedes those gains. No shield recharge, physical
or chaos damage, leech, block, hit interruption, curse slow or flask automation
is assumed. A missing death time means alive at the end of the recorded
window. Inspect trace_status before interpreting survival. Seeds, phases and
transfer orders are paired sensitivities, never independent samples.
