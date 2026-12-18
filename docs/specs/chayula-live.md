# Local snapshot screening

This diagnostic joins a private PoB export, a local client projection and a trusted
PoB checkout. The project engine pin stays unchanged. Use a separate process
and a private directory outside the repository. Treat engine logs, grant sources,
tables and the entire result as private.

1. Complete the desktop import described in [snapshot capture](chayula-snapshot.md).
   Record the client build and desktop version. Retain the original XML.
2. Use the same pinned tools and schema as the existing client reader. Run
   `node scripts/chayula_dat.mjs GAME TOOLS --live > CLIENT.json` twice, using
   different output names. Compare the SHA-256 hashes and check the client build
   again. This adds base names and ascendancy membership to the default graph.
3. Choose a clean compatible PoB checkout with its trusted Lua runtime. Run
   Python in the project environment with pob2-optimizer and pob2-mcp on PYTHONPATH.
   Pass an unused output path. For example, a **synthetic** selection would be

```python
from pob2opt.chayula.live import run

run("source.xml", "CLIENT.json", "runtime",
    [(3, "Skill A", 2, "Linked B"), (3, "Skill A", 3, "Linked C")],
    "diagnostics.json")
```

Selectors use one-based active group and linked gem indices with exact names.
Each independently disables one link on a fresh copy. The chosen main attack
stays fixed. No in-game toggle state is inferred. The source and client hashes
and runtime commit accompany the results. Record the screening code revision
and client build alongside the output.

## Reading the evidence

- Reference coverage counts IDs and textual base matches. Magic affixes can
  make base names ambiguous. Inspect source_support for incomplete modifier
  parses. Even a parsed line can have unmodelled conditions.
- The pool contains only observed equipped instances with their original slots,
  jewel parents, linked runes and item grants. No stash, trades, substitutions or
  independent copies. A Tree source must be allocated. It does not imply a
  jewel grant. Slot checks do not prove every equipment rule.
- The first row in each variant is its unchanged tree. Subsequent pairs remove
  one ordinary node without disconnecting the remaining allocation, then add a
  neighbor. Starts, jewels, explicit attribute choices, grants, ascendancies
  and keystones are excluded. Weapon-specific budgets are unsupported.
  Native tree, spend, slots and skill mismatches abort. An accepted row means
  attributes pass and Spirit is nonnegative. It does not certify game legality.
- The shortlist keeps notables and tracked defensive and resource floors.
  It selects a representative for improvements in direct DPS, life, energy
  shield, evasion and chaos resistance. Ties follow sorted node IDs after DPS.
  Capped resistances can hide changes to excess resistance.
- Compare each proxy run by scenario, seed and order. The three public development
  fixtures use identical conditions across candidates. Zero mitigation uses
  life alone. Full mitigation isolates offense and travel. Neither models actual
  defense. Preserve deaths and timeouts. Never score a death as a fast clear.
- Only a single mean hit per action consistent with PoB DPS is eligible.
  Accuracy is already reflected in that mean. The fixture applies its first
  resistance to this input. This is a relative stress test with synthetic enemy
  scaling. Reach is two metres. Movement assumes five metres per second times
  the native multiplier, rounded to whole metres per one-second action.
  Mana, damage and action milliseconds are rounded. The fixture caps starting
  mana. No recovery from flasks, real projectile patterns, slows or Decay chains
  enter these timings. Both transfer orders should therefore agree.
- The separate synthetic unit traces vary contact counting, lethal inclusion
  and transfer order for two hypothetical contacts. They do not predict
  character damage or resolve server ordering. Any recommendation depending
  on those effects remains open.
