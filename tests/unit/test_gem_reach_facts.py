"""Which gems the level check counts (#373): `scripts/gem_reach_facts.py` on made-up tables."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import gem_reach_facts as gf  # noqa: E402


def _tables():
    per = {"BaseMultiplier": 0, "BaseResolvedValues": [], "AdditionalStatsValues": [], "FloatStats": [], "AdditionalStats": [],
           "AdditionalFlags": [], "SpellCritChance": 0, "AttackCritChance": 0}
    gem = lambda item, exp, craft, effect: {"BaseItemType": item, "ItemExperienceType": exp, "CraftingTypes": craft, "GemEffects": [effect]}
    return {
        "Stats": [{"Id": "is_area_damage"}, {"Id": gf.NO_DAMAGE}],
        "BaseItemTypes": [{"Id": "a", "Name": "Slam"}, {"Id": "b", "Name": "[DNT-UNUSED] Chop"}],
        "ItemExperienceTypes": [{"Id": "Regular"}, {"Id": "ProgressionPlaytest"}],
        "SkillGems": [gem(0, 0, [1], 0), gem(1, 0, [], 1), gem(1, 0, [], 2), gem(0, 1, [], 3), gem(0, 0, [], 4)],
        "GemEffects": [{"GrantedEffect": i} for i in range(5)],
        "GrantedEffects": [{"Id": i, "StatSet": 0 if i == "Slam" else 1, "AdditionalStatSets": [1, 2] if i == "Slam" else []}
                           for i in ("Slam", "Unused", "UnusedButGranted", "Playtest", "NoSource")],
        "GrantedEffectStatSets": [{"ImplicitStats": [0, 1]}, {"ImplicitStats": [0]}, {"ImplicitStats": []}],
        "GrantedEffectStatSetsPerLevel": [{"StatSet": s, "GemLevel": n, **per, "BaseMultiplier": n if s == 2 else 0}
                                          for s in range(3) for n in (1, 2, 3)]}


def test_who_counts_and_what_deals_damage():
    got = gf.facts(_tables(), {"UnusedButGranted"}, {"Slam": 3, "Unused": 3, "UnusedButGranted": 1, "Playtest": 3, "NoSource": 3})
    assert got["Slam"] == {"out": "", "parts": [2, 3], "flat": ""}  # set 1 deals no damage, set 3 grows with the level
    assert got["Unused"]["out"] and got["Playtest"]["out"]
    assert not got["UnusedButGranted"]["out"] and got["UnusedButGranted"]["flat"] == "one level"
    assert got["NoSource"] == {"out": "", "parts": [1], "flat": "equal rows at every level"}  # no known source is not proof, so it counts


def test_an_effect_is_out_only_when_every_gem_that_holds_it_is():
    t = _tables()
    t["GemEffects"][0]["AdditionalGrantedEffects"] = [1]  # the craftable gem holds the unused gem's effect too
    t["GemEffects"][3]["AdditionalGrantedEffects"] = [5, 6]  # a playtest gem and nothing else, by id 6 with a grant
    t["GrantedEffects"] += [{"Id": i, "StatSet": 1, "AdditionalStatSets": []} for i in ("Extra", "Granted")]
    got = gf.facts(t, {"Granted"}, dict.fromkeys(("Slam", "Unused", "UnusedButGranted", "Playtest", "Extra", "Granted"), 3))
    assert {e: bool(f["out"]) for e, f in got.items()} == {"Slam": False, "Unused": False, "UnusedButGranted": True, "Playtest": True, "Extra": True, "Granted": False}
