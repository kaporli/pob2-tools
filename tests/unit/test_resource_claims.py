"""The coverage claims of the resources score (#375) against the recorded client run, docs/evidence/RESOURCES/runs.json."""
import json
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "pob2-optimizer")]

from pob2opt.combat import resources as res  # noqa: E402

EVIDENCE = Path(__file__).resolve().parents[2] / "docs" / "evidence" / "RESOURCES"
ROWS = json.loads((EVIDENCE / "runs.json").read_text(encoding="utf-8"))["rows"]
# Claimed on a skill or a support only: the row that runs one that has it
OWN = {res.DIFFICULTY: "support DelayedGratification", res.REQUIRED_GLORY: "support MeginordsPride",
       res.REQUIRED_FINAL: "support DaressosPassion", res.SUPPORT_MORE[0]: "support MeginordsPride", res.SUPPORT_MORE[1]: "support ZerphisLegacy",
       res.REQUIRED_COMBO[0]: "spender TempestBellPlayer", res.REQUIRED_COMBO[1]: "support ComboFinisher",
       res.MAX_COMBO: "support Culmination", res.COMBO_MORE: "support ComboFinisher", res.COMBO_MORE_PER: "support Culmination",
       **dict.fromkeys(res.HELD_MORE, None), **dict.fromkeys(res.SIPHON, "skill SiphonElements"),
       res.VERISIUM_GRANT: "skill PoweredByVerisium", res.DARKNESS_REGEN_CRIT: "skill GrimBargain", res.DARKNESS_COUNT[1]: "skill GrimBargain"}
OWN.update({f"active_skill_generates_mp_%_glory_per_{e}": f"event {e} {s}Player" for e, s in (
    ("heavy_stun", "HammerOfTheGods"), ("attack_hit", "WarBanner"), ("chaos_hit", "ArchonOfChayula"), ("elemental_hit", "Apocalypse"),
    ("ignite", "AncestralCry"))})
OWN.update({"active_skill_hundred_times_generates_glory_per_shock": "event shock ShockAndAwePlayer", res.UNIQUE_FINAL: "event attack_hit WarBannerPlayer",
            res.WHILE_ACTIVE: "event attack_hit WarBannerPlayer",
            res.CANNOT_CONSUME_ANY: "support InfusionInhibition", **{res.CANNOT_CONSUME[t]: f"cannot consume {t}" for t in res.TYPES}})
OWN.update({s: "consumer FirestormPlayer" for s in (*res.CONSUMES.values(), "firestorm_damage_+%_final_if_consumed_fire_infusion")})
OWN["arc_damage_+%_final_from_infusion_consumption"] = "consumer ArcPlayer"
OWN.update(zip(res.HELD_MORE, ("support InfusionInhibition", "support FireInhibition", "support ColdInhibition", "support LightningInhibition")))

NOT_SHOWN = {"active_skill_generates_mp_%_glory_per_freeze", "active_skill_hundred_times_generates_glory_per_ignite",  # refused spears only
             res.DARKNESS_COUNT_FINAL, res.DARKNESS_GAINED}  # no skill, support, passive or mod of the snapshots has them


def moved(row, stat=None):
    """The row changes the dps (a banner's: the placements per second), and the model read the stat in it."""
    if row["status"] == "rate":
        return row["uses_per_s"] != row.get("without", 0) and (stat is None or stat in row["consumed"])
    before = row["main_dps"] if row.get("without") is None else row["without"]
    return row["status"] == "scored" and row["dps"] != before and (stat is None or stat in row["consumed"])


@pytest.mark.parametrize("stat", sorted(r.removeprefix("stat ") for r in ROWS if r.startswith("stat ")))
def test_a_claimed_stat_moves_the_score_when_a_client_passive_or_mod_adds_it(stat):
    row = ROWS["stat " + stat]
    assert row["carrier"] is not None and row["status"] in ("scored", "rate")
    assert stat in row["consumed"] and (row["without"] is None or moved(row))
    assert stat in res.claims() or stat in res.partial_claims()


@pytest.mark.parametrize("stat, row", sorted(OWN.items()))
def test_a_claimed_stat_of_a_support_or_skill_moves_the_score(stat, row):
    assert moved(ROWS[row], stat) and stat in res.VOCAB


def test_claimed_skills_were_scored_on_the_client():
    for skill in res.SPENDERS + res.TIME_ONLY:
        assert moved(ROWS["spender " + skill]), skill
        assert not (skill in res.TIME_ONLY and ROWS["spender " + skill]["ranked"]), skill
    for skill in res.BANNERS:
        assert moved(ROWS["banner " + skill]), skill
        assert {status for status, _, _ in res.skill_claims()[skill].values()} == {"partial"}
    for skill in res.CONSUMERS:
        assert ROWS["consumer " + skill]["dps"] > ROWS["consumer " + skill]["main_dps"], skill
    for skill in res.CONSUMES_ONLY:
        assert ROWS["consumer " + skill]["dps"] == ROWS["consumer " + skill]["main_dps"], skill
    named = {*res.SPENDERS, *res.TIME_ONLY, *res.CONSUMERS, *res.CONSUMES_ONLY}
    scored = {r.split()[1] for r, v in ROWS.items() if r.split()[0] in ("spender", "consumer") and v["status"] == "scored"}
    assert named == scored


def test_a_stat_is_not_modeled_and_partial_at_once():
    assert not set(res.claims()) & set(res.partial_claims()) and set(res.claims()) | set(res.partial_claims()) == set(res.VOCAB) - set(res.UNCLAIMED)
    for skill, stats in res.skill_claims().items():
        assert all(status == "modeled" or why for status, _, why in stats.values()), skill


def test_what_no_run_shows_is_known():
    """The claims no recorded run switches on by itself, but for the ones partial because the scenario declares their rate."""
    shown = {r.removeprefix("stat ") for r in ROWS if r.startswith("stat ")} | set(OWN)
    claimed = set(res.claims()) | {s for s, (_, why) in res.partial_claims().items() if "the scenario declares" not in why}
    assert claimed - shown == NOT_SHOWN
