# TRIGGERED: skills triggered by items, passives and supports (#329)

Specs: `docs/specs/triggered-skills.md`, `docs/specs/heralds-and-events.md`, `docs/specs/granted-skills.md`. Steam build 27615557. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-oracle.json` | PoB outputs of 9 plain builds with a triggered skill (`scripts/triggered_oracle.py`) |
| `check.json` | `scripts/check_triggered_skills.py`: the 9 rows compared, the damage of one explosion compared with the second oracle file, all skills scored or refused with the reason, and every claimed number changed to see that the dps moves |
| `event-oracle.json` | PoB outputs for the heralds, Surges, storms, Release Toxins and the granted skills on 31 plain builds (`scripts/event_oracle.py`): the damage of one hit only, it has no kill rate |

* Parity: trigger rate, damage per trigger and source rate agree on 8 of 9 rows. `crater-sunder` has no trigger on either side: Sunder does not
  leap, which the support needs.
* 131 of the 204 skills score. The sweep, the claimed numbers, the layouts and "what should help" use the scorer of the standard mode; the comparison with PoB and the loadouts use a scorer
  without the rules PoB lacks (the three steps of Ice Strike). The builds have the Spirit of the campaign rewards. The specs give the cause of each refusal.
* Damage of one explosion: 30 of 31 agree (whole-number rounding of a hit's range aside). Herald of Ash is not compared: PoB gives no damage without an Overkill amount.
* Granted skills: PoB gives no trigger rate for any of the 19 rows, so only the damage of one hit is compared. Walking Calamity and the nine attacks added after #443 (Wind Dancer, Chargedflame, Ice-Tipped Arrows, ...) have no row. Soulbreaker, Serpent Bearer, Briarpatch, Arctic Tomb and the
  Ignite skills have no PoB damage to compare.
* What should help never lowers the dps of the new skills (`helpful`): events, amounts, state shares, quality, use speed, damage, recovery, duration, the chance to keep Surges,
  faster Ignites for Herald of Ash. Faster Ignites do lower Fiery Death: the enemy is Ignited for less time when it dies.
  More projectiles than Surges lower the dps: the one that lands may carry none (0x1d07710). The check asks that this ratio explains the whole drop.
* Geometry (`undelivered`): every claimed radius, chain and projectile number is changed under three layouts. 22 numbers of 19 skills move no hit and are not claimed
  (`NOT_DELIVERED`), 20 of them on skills claimed before. The second radius of Byrnaba's tornados is the range in which they look for enemies to chase (0x1e55600).
* Loadouts (`loadouts`): a better mace raises Herald of Ice and leaves the Spell of Byrnaba's tornado alone (a `Build` holds one weapon set, so a weapon swap is two builds); two
  weapons and a totem as the source are refused as not covered yet, and the two-weapon source keeps its own score.
* Executable, heralds and events: `chance_to_not_consume_instilling_%` is read at 0x1d07f00 in 0x1d07710 and the limit of one Surge a use at 0x1d101c6 in 0x1d10000. No reference
  found (`scripts/exe_stat_index.py stat <id>`): the kill and Overkill stats of the heralds, the `gain_X_instilling_*` stats, `corpse_explosion_monster_life_%`,
  `trigger_bone_shrapnel_explosion_on_killing_pinned_enemy` and the Energy per dead Minion.
* Executable, first part: of the 75 stats of `triggered-skills.md` the rules read, 65 have no reference in the code and 10 are read: 8 as on or off switches,
  `base_number_of_runic_aftershocks_allowed` as a limit and the interval of Lundara's Gale as a number. "No reference found" means the static index finds no code that names the stat, not proof that the client never uses it.
* Several enemies (`layout`): each scored skill is delivered to two enemies next to each other, except 17 whose geometry is not in the data (`NO_GEOMETRY`), which are refused with a layout, and the five without a hit path.
* Doom Blast and Annihilation: together 1623.0 dps, the sum of 464.9 and 1158.1 alone. No other model scores either of them. The two Doom Blasts cannot be there together: their supports share a family.
* 157 claimed numbers, every one moves the dps. The 52 flags (a stat that only switches a trigger on or names its event) are not claimed.

## Repeat

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = '<client folder of build 27615557>'; $tools = "$env:LOCALAPPDATA/pob2-chayula-audit/client-v1"
python -m pob2opt.catalog.triggered_effects --install $game --tools $tools   # 156 effects, 1d2cad1e3605a7636ab5e10ac6e56eb5072b47b0655409769afc6d3275e0591e
python scripts/triggered_oracle.py --pob-root <PoB 2e216b1 checkout> --mcp <pob2-mcp checkout> --out <absolute path>/pob-oracle.json
python -m pob2opt.catalog.event_effects --install $game --tools $tools
python scripts/event_oracle.py --pob-root <PoB 2e216b1 checkout> --mcp <pob2-mcp checkout>
python scripts/check_triggered_skills.py --install $game --tools $tools --json docs/evidence/TRIGGERED/check.json --empowering-json docs/evidence/EMPOWERING/check.json
```

The functions cited in the spec, and any trigger stat:

```powershell
python scripts/exe_stat_index.py stat "cast_on_damage_taken_%"
python scripts/exe_stat_index.py func 0x2795500 0x2795720 0x27dc180 0x27ee7a0 0x2761a50 0x2793f50
```
