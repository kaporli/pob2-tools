# Local link availability for #151

Call build_index in [links.py](../../pob2-optimizer/pob2opt/chayula/links.py)
with the active instances, currently live grants, available support copies,
catalog pairs and verified patch. A class entitlement or equipped item
contributes a grant only while present. A triggered skill refers to the
grantor instance through Grant.via. Use stable IDs across all inputs.

pairs_from_coverage consumes the existing catalog.supports.skill_coverage
result plus a same-export domain of support effect IDs. Use the granted skill
entity ID as Skill.skill_id and the support effect ID as Support.support_id.
Engine errors invalidate this adapter input. The catalog answer covers base
types only. Supply level-specific restrictions and effects for each stock
copy. Character eligibility, including access to the gem level itself, must
already have been checked. The local level gate compares the required active
level against the active instance. Unknown patch with applicable bans leaves
compatibility unresolved.

For #152, consume index.links by instance, then enforce global copy, socket,
grant, and Spirit limits for the chosen loadout. An imported flag of false
means available outside the save. An absent copy is unresolved unless a
definitive exclusion applies. Missing effects need independent evidence.
No score or engine legality claim follows from a link.

Run python -m pytest tests/unit/test_chayula_links.py -q from the repository
with pob2-optimizer on PYTHONPATH. All 258 synthetic cases passed locally.

| Fixture | Expected and observed |
|---|---|
| matrix_world | 12 pairs with exact reasons for tier, tag, level and socket failures |
| absent_matrix | Two unresolved and two excluded combinations |
| stock_outside_import_and_inherited_patch_restrictions | Zero effect link, unknown patch unresolved, banned grantor excluded |
| oracle_agreement | All 200 seeded worlds match, including cycles and missing instances |
| exhaustive_single_support_matrix | All 16 combinations of four gates agree |

No private import, real stock or matching patch is asserted here.
