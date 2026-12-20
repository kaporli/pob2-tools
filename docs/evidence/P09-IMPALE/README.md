# Impale snapshot (#314)

`snapshot.json` is `catalog.impale/1` captured from Steam build 27491293 with `python -m pob2opt.catalog.impale --install <install>
--tools <tools> --out snapshot.json`. Digest `f14c873c0c80368f70cf45686ce8d11443481608029074d809dfca3a2d37cee3` on Python 3.10 and
3.12 (the printed digest is `content_hash` of the snapshot). The capture checks each GameConstants value against its popup text.

Client sources: `Data/Balance/GameConstants`, `KeywordPopups` (Impale, SpectralImpale, ElectrifiedImpale, EngulfedInDarkness,
Surpassing), `BuffDefinitions` (impaled_debuff, engulfed_in_darkness), `Data/StatDescriptions/stat_descriptions.csd`,
`GrantedEffectStatSets` and `GrantedEffectStatSetsPerLevel`. Base duration: none in the client (`base_duration` is null).
