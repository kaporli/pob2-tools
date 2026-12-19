# Campaign rewards (#248)

Rule: engine data comes from the client. `catalog.campaign_rewards/1` decodes which quest grants which stats.
`python -m pob2opt.catalog.campaign_rewards --install $game --tools $tools [--list]` prints the build, the counts and the
snapshot hash. `catalog.class_base/3` embeds it (`campaign_rewards`, `campaign_rewards_sha256`; `index.rewards`).

## Sources (build 27491293, pinned schema)

* `QuestStaticRewards`: stats set with the quest flag (`RewardStats`, `RewardStatsValues`). Permanent. 65 rows only set
  `number_of_broken_faces` or `dummy_stat_display_nothing` (event markers) and are dropped (`markers`).
* `PassiveSkillQuestStaticRewards` with `PassiveSkills`: the `QuestFlagReward*` rows. `PassiveSkill2` names the group row
  of a choice (Medallion, Venom Draught, Tattoos, Goddess of Justice, Kaom or Rakiata); without it the reward is
  permanent. `QuestFlag1` is the gate: `Act<N>BossCompleteOrInAct<N+1>Town` is a campaign reward, `ExpeditionHubFirstVisited`
  (the logbook boons) is endgame.
* `QimahBoon1..7` (static) exclude each other in the game; the client has no group column, so they are grouped by that
  flag prefix. `PoEM_ACT3_CutsceneComplete` (all elemental and chaos resistance -30) is kind `penalty`.

A reward is `{id, table, flag, quest, act, name, kind, phase, group, gates, stats}`, id `passive:<PassiveSkills Id>` or
`static:<QuestFlags Id>`. Rows come from the client stat lexicon (`client_stats.derive`) over the stat text embedded in the
snapshot (`stat_text`), source `reward:<id>`. A stat with no row (movement speed, area of effect) is listed in `ignored`
or refused, never dropped silently.

## Scenario input

`class_base.character(..., rewards=)` and `defences(..., rewards=)`: `"all"` (default), `None`, or a collection of reward
ids (`campaign_rewards.select`: unknown ids, repeats and two rewards of one choice group are refused). The preset "all"
is every permanent reward that is not endgame (14 in this build): `class_base.reward_rows` gives the rows and what is
left out. `quests=True|False` no longer exists.

## Difference from PoB's default

PoB applies nine (`scripts/pob_oracle.py` `POB_DEFAULT_REWARDS`). All nine are client permanent campaign rewards and
produce the same Life, Mana, Spirit, attribute and resistance totals (`scripts/check_campaign_rewards.py`, 22 PoB rows
with options on, off and each off alone: `docs/evidence/campaign-rewards/`). The client preset adds five rewards PoB
does not apply:

| Reward | Stat |
|---|---|
| `static:FinnPotionUsed` (The Outcast, Act 1) | +10 maximum Life |
| `static:QuadrillaBossDropUsed` | +10 Strength |
| `static:MedicineWomanConsumableUsed` | 5% increased maximum Life |
| `static:DominusEstateLibraryBookUsed` | +5% Chaos Resistance |
| `static:ScarecrowDropUsed` | 10% increased Area of Effect (no row) |

The static rows have no gate or act in the client (only Finn has a quest), so "campaign" cannot be told from endgame for
them. PoB's "Molten Shrine" 5% Life option is mapped to `QuestFlagRewardPassiveWaterWheelVial-TitansHeadUsed`
(Mysterious Vial); the client also has `MedicineWomanConsumableUsed` with the same stat, PoB lists one.
The PoB-pinned audits pass `POB_DEFAULT_REWARDS`; the engine default is the client preset.
