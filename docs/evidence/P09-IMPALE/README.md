# Impale snapshot (#314)

`snapshot.json` is `catalog.impale/1` captured from Steam build 27491293 with `python -m pob2opt.catalog.impale --install <install>
--tools <tools> --out snapshot.json`. Digest `f7806d3cf5f4306a21edd4bb0d035cf294a976e681130b586c8368fd13e949b8` on Python 3.10 and
3.12 (the printed digest is `content_hash` of the snapshot). The capture checks each GameConstants value against its popup text.

Client sources: `Data/Balance/GameConstants`, `KeywordPopups` (Impale, SpectralImpale, ElectrifiedImpale, EngulfedInDarkness,
Surpassing), `BuffDefinitions` (impaled_debuff, engulfed_in_darkness), `Data/StatDescriptions/stat_descriptions.csd`,
`GrantedEffectStatSets` and `GrantedEffectStatSetsPerLevel`. Base duration: none in the client (`base_duration` is null).

The duration search also covered ActiveSkills (Description, ShortDescription, WebsiteDescription), GemEffects (SupportText), ClientStrings and the stats of every mod: no source of a base Impale duration, and `impale_lasts_X_ms_instead` is on no skill and no mod.

Checks on this change: `tests` in full on Python 3.12 and 3.10 (6041 passed, 185 skipped, 1 xfailed each); the scoring parity check of
`docs/evidence/P07/score-2e216b1` gives records `cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5` (28 of 45 ranked) on both.
