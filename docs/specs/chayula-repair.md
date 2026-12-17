# Finite joint repair for #154

Use [assemble and solve](../../pob2-optimizer/pob2opt/chayula/repair.py)
with an explicitly bounded set of trees, worlds and inventory. Only use
reviewed stat and grant projections for that source. Each passive selection
must replay from the supplied original. The assembler takes the exact
per-choice stats on allocated nodes, plus the supplied base. Item effects
are keyed by physical entry ID. Unknown projections are errors.

Use the same currency for the world, tree and stock. Include only incremental
costs in each component to avoid double charging. Separately priced upgrades
are distinct stock units. Socket and support deficits become demands keyed
by sockets:instance and support_stock:effect. Declare only compatible
upgrades in the effects map. A purchased support needs a fresh link check
before it may contribute an effect. Only mark an instance intrinsic if
available without gear. Every other selected instance, including implicit
grantors, requires a matching enabled grant.

The solver enumerates finite slot choices including empty slots and tests
possible equip sequences, starting with the selected tree and no gear.
Every equip step checks requirements without the item's own stats. It
rechecks earlier items, enabled grants, attributes, reservation and spend.
World deficits can be arbitrarily large during equipping. Changing the tree,
loadout or weapon set starts a fresh check. One legal order per completed
selection suffices. The revalidate callback is for final selection predicates,
independent of which legal order reached the selection.

A search cutoff is unresolved even if it leaves an incumbent. The remaining
count excludes choices proved more expensive than the best completion.
Infeasibility applies only to the supplied finite alternatives. For #159 and
#163 preserve this distinction, recheck access after binding concrete gear,
and keep the stock ledger and #153 priced-run block. Neither assembly nor
the finite search replaces the full PatchProfile legality checks or proves
a real character feasible.

## Local reproduction

Run python -m pytest tests/unit/test_chayula_repair.py tests/unit/test_chayula_joint.py -q
with pob2-optimizer on PYTHONPATH. All data is synthetic.

| Fixture | Expected and observed |
|---|---|
| 150 seeded worlds | Exact minimum costs and selection sets matched the permutation oracle |
| Mixed Strength | +5 from travel, +4 and +3 from items, cost 9 |
| Two-swap synergy | Equip x then y, cost 5. One expansion left the result unresolved |
| Five-link chain | Ten attempts unresolved, full search solved |
| Extreme deficit | 100 Strength repaired by five gains of 20 |
| Reservation | 30 plus 100 permits 130 and rejects 131. Removing the enabler invalidates the plan |
| SYN-153 joint | Intelligence travel unlocked a ring and separate support, stock and spend agreed at 4.75 ex |

All 170 focused tests passed on Python 3.10 and 3.12. Fungible upgrades
use one quantity choice per listing. An offer with two units and demand
for one leaves one unit and yields one minimum. Declare weapon_slots for
inactive slots outside the domain. All slots named by any weapon set are
also treated as weapon slots even when an item lacks the flag. Supply
refund_cost in the same currency if refunds count against this cap. The
default zero cost models a separate refund budget enforced by max_swaps.
The synthetic 4.75 case remained feasible with a 0.25 refund cost and
failed with 1 against a cap of 5.
