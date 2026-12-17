# Finite loadouts for #152

[enumerate_loadouts](../../pob2-optimizer/pob2opt/chayula/loadouts.py)
takes a #151 AvailabilityIndex, declared group options, LocalSkill
instances and required instance IDs. Use Option.label to distinguish
automation modes. Grantors are included and charged once even if they have
no supports. Active records come from the same grant and patch checks as
the local links. Pass the available Spirit and all global limits explicitly.
An omitted Spirit limit means unlimited diagnostic capacity.

Support instances are physical identities. A distinct allocation of two
copies is retained because effects and restrictions can differ. The same
world reached through different group orders is emitted once. For uncut
stock, use a second index built from the same actives with a validated
cut template per effect. Specify per-effect counts and a shared uncut_total
when one resource can fund several effects. No uncut link follows from an
absent gem alone. Costs are exact fractions. A stock deficit may carry a
provisional socket count and needs a fresh link check after acquisition.

For #154, repair each deficit before evaluation. Set allow_deficits=False
to return only complete choices. effective_links exposes assigned nonzero
effects and rejects unrepaired worlds. Missing effects still require
coverage review. The encounter evaluator must independently check activation.
No global scoring or real gem access is claimed.

Run python -m pytest tests/unit/test_chayula_loadouts.py tests/unit/test_chayula_links.py -q
with pob2-optimizer on PYTHONPATH. All 274 tests passed on 3.10 and 3.12.

| Synthetic case | Expected and observed |
|---|---|
| F-CART | Eight legal choices, equal to independent Cartesian product |
| Two-copy paired swap | Both losing single changes and the better paired change present |
| F-SPIRIT | Deficit 10 at 20 available, feasible at 50 |
| F-COST | 7 combined cost, including a cut and its grant chain |
| Shared uncut | One cannot fund two different effects, two can |
| Inactive and missing effects | Fixture score 2, unused bonus 100 ignored |
| Mixed exclusions and deficits | Both reasons preserved without a sort error |
