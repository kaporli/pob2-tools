# Diagnostic contact and manual consumption for #156

Use [contact.py](../../pob2-optimizer/pob2opt/chayula/contact.py) with
synthetic parameters and a geometry map keyed by Sharpened Storm setting
and projectile ID. segment_contact checks an exact segment against a
circular target, with an uncertainty band for target displacement. A
projectile needs both contact and an accuracy pass. Bounds enumerate the
certain and possible extremes for this additive model. A volley specifies
start, interval and count in integer milliseconds. No real spread or
attack cadence is implied.

Each owner has separate stacks per target. Expiry is exclusive. Hits
precede manual pops at the same time. A pop removes that owner's whole
store and applies the declared damage conversion ratio. Each stack rounds
once, after multiplicative synthetic modifiers. Direct and converted amounts
retain exact fractions. A hit bonus affects storage only with an explicit
supported application entry in the #155 register. The actual register has
no such evidence. Even synthetic evidence leaves the result diagnostic.

Run python -m pytest tests/unit/test_chayula_contact.py tests/unit/test_chayula_geometry.py -q
with pob2-optimizer on PYTHONPATH. All 54 cases passed on 3.10 and 3.12.

| Synthetic case | Expected and observed |
|---|---|
| Two applications and repeat pop | 20 available once, then zero |
| Expiry at 1000 ms | Available at 999, expired at 1000 |
| Hit-only increase of one half | Direct 4 to 6, storage unchanged at 10 |
| Level, increased, curse, Wither varied singly | 20, 15, 12 and 11 from base 10 |
| One certain and one uncertain projectile | 1 to 2 hits, never 3 |
| Separate conversion and mitigation | 4 direct plus 5 converted gives 27/4 after mitigation |

For #157 retain both event orders, source ownership and diagnostic status.
Do not infer death ordering from the manual consumption convention.
