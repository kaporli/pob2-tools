"""Dreamer's Wrath and the Decay the explosion consumes (#338, opt-in). Synthetic rows; the client run is opt-in (POB2_CLIENT_INSTALL,
POB2_CLIENT_TOOLS) and its evidence is in docs/evidence/P-338/README.md."""
import json
import os
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(Path(__file__).resolve().parent)]
from pob2opt.catalog import dreamers_wrath as cat  # noqa: E402
from pob2opt.combat import dreamers_wrath as dwm  # noqa: E402
from pob2opt.combat.damage_replay import HitRequest, _base_damage  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402

CONSUME = ("Multiple effects on enemies can be Consumed. Only one Consumption benefit can occur at once.\n\nConsuming a [Debuff] on an enemy "
           "causes the enemy to be immune to that [Debuff] for 1 second.\n\nSome effects allow [Debuff|Debuffs] you inflict to be Consumed "
           "multiple times before actually being removed.")
DECAY = "Decay is a [Debuff] that is applied to enemies by a number of [Chaos] skills."


# ---------------------------------------------------------------- the rotation

def test_a_rotation_counts_the_attacks_after_the_immunity():
    # attacks of 0.5 s: the first lands at 0.5 s, inside the 1 s of immunity; the second lands at 1.0 s and counts
    r = dwm.cycle(attacks=4, attack_s=F(1, 2), use_s=F(3, 5), decay_per_attack=100, decay_per_second=0, immune_s=1)
    assert (r["attacks_counted"], r["attacks_in_immunity"]) == (3, 1)
    assert r["consumed"] == 300
    assert r["period_s"] == F(13, 5) and r["attack_share"] == F(2) / F(13, 5)


def test_no_immunity_counts_every_attack_and_a_long_attack_always_counts():
    assert dwm.cycle(attacks=3, attack_s=F(1, 2), use_s=0, decay_per_attack=7, decay_per_second=0, immune_s=0)["consumed"] == 21
    r = dwm.cycle(attacks=2, attack_s=2, use_s=F(1, 2), decay_per_attack=10, decay_per_second=0, immune_s=1)
    assert (r["attacks_counted"], r["consumed"]) == (2, 20)


def test_every_attack_inside_the_immunity_adds_nothing_and_decay_per_second_accrues_after_it():
    r = dwm.cycle(attacks=1, attack_s=F(1, 2), use_s=F(1, 2), decay_per_attack=50, decay_per_second=10, immune_s=1)
    assert r["attacks_counted"] == 0
    assert r["accrual_s"] == 0 and r["consumed"] == 0  # the period (1 s) is the immunity
    r = dwm.cycle(attacks=3, attack_s=F(1, 2), use_s=F(1, 2), decay_per_attack=0, decay_per_second=10, immune_s=1)
    assert r["accrual_s"] == 1 and r["consumed"] == 10


def test_a_rotation_refuses_nonsense():
    with pytest.raises(ValueError):
        dwm.cycle(attacks=0, attack_s=1, use_s=1, decay_per_attack=1, decay_per_second=0, immune_s=1)
    with pytest.raises(ValueError):
        dwm.cycle(attacks=1, attack_s=0, use_s=1, decay_per_attack=1, decay_per_second=0, immune_s=1)
    for bad in (0, -1, True, 1.5):
        with pytest.raises(ValueError):
            dwm.check(dwm.Scenario(attacks_per_use=bad))
    dwm.check(dwm.Scenario(attacks_per_use=1))


def test_the_claims_name_only_stats_the_path_reads():
    stats = {s for d in dwm.CLAIMS.values() for s in d}
    assert "skill_deal_X_chaos_damage_per_decay_consumed" in stats and "skill_grants_apply_X_decay_on_hit_with_non_herald_attacks" in stats
    # display and unmodelled stats stay unread: the indicator, the proliferation and the radius
    assert not stats & {"skill_show_decay_indicator_when_enemies_have_X_decay", "snap_maximum_proliferation_depth",
                        "herald_of_chayula_active_maximum_proliferation_depth", "active_skill_base_area_of_effect_radius"}


def test_the_decay_rows_are_named_for_the_coverage_of_both_opt_in_paths():
    from pob2opt.combat import ailments
    assert ailments.ROW_NAMES["decay_inflicted_+%"] == ailments.ROW_NAMES["support_decay_decay_inflicted_+%_final"] == ("DecayInflicted",)


def test_the_coverage_map_reads_the_same_claims():
    import coverage_map
    assert coverage_map.wrath_claims() is dwm.CLAIMS


# ---------------------------------------------------------------- the client rules from the popups

def test_the_consume_rules_are_parsed_from_the_popups():
    assert cat.rules_from_popups({"Consume": CONSUME, "Decay": DECAY}) == {"immune_seconds": 1, "decay_is_debuff": True,
                                                                              "consumed_is_removed": True}
    assert cat.rules_from_popups({"Consume": CONSUME.replace("for 1 second", "for 3 seconds"), "Decay": DECAY})["immune_seconds"] == 3


@pytest.mark.parametrize("consume, decay", [
    (CONSUME.replace("immune to that", "unaffected by that"), DECAY),
    (CONSUME.replace("before actually being removed", "before something else"), DECAY),
    (CONSUME, DECAY.replace("is a [Debuff]", "is a [Buff]")),
])
def test_a_changed_popup_wording_refuses(consume, decay):
    with pytest.raises(ValueError):
        cat.rules_from_popups({"Consume": consume, "Decay": decay})


def snapshot():
    sets = [{"part": 1, "set_id": "S1", "constants": {}, "implicit": ["base_deal_no_damage"], "ignored": [],
             "levels": {"1": {"floats": {"skill_grants_apply_X_decay_on_hit_with_non_herald_attacks": 4}}}},
            {"part": 2, "set_id": "S2", "constants": {"skill_deal_X_chaos_damage_per_decay_consumed": 1},
             "implicit": ["global_always_hit", "cannot_inflict_decay"], "ignored": [], "levels": {}}]
    return {"schema": cat.SCHEMA, "gem": "G", "popups": {"Consume": CONSUME, "Decay": DECAY},
            "effects": {"H": {"role": "primary", "stat_sets": sets}, "W": {"role": "additional", "stat_sets": [
                {"part": 1, "set_id": "S3", "constants": {}, "implicit": ["base_deal_no_damage"], "ignored": [], "levels": {}}]}}}


def test_load_checks_the_pin_and_adds_the_rules():
    s = snapshot()
    loaded = cat.load(s, content_hash(s))
    assert loaded["rules"]["immune_seconds"] == 1 and "rules" not in s
    with pytest.raises(ValueError, match="stale"):
        cat.load(s, "0" * 64)
    with pytest.raises(ValueError, match="stale"):
        cat.load({**s, "schema": "catalog.dreamers_wrath/0"}, content_hash({**s, "schema": "catalog.dreamers_wrath/0"}))


def test_the_lookups_find_the_roles_and_parts():
    s = snapshot()
    assert cat.effect(s, "additional")[0] == "W"
    assert cat.stat_set(s, "primary", 2)[1]["constants"] == {"skill_deal_X_chaos_damage_per_decay_consumed": 1}
    with pytest.raises(ValueError):
        cat.stat_set(s, "primary", 3)
    with pytest.raises(ValueError):
        cat.effect({"effects": {}}, "primary")


def test_build_projects_the_rows_of_the_tables():
    stats = ["base_deal_no_damage", "skill_deal_X_chaos_damage_per_decay_consumed", "global_always_hit", "a", "b"]
    tables = {
        "Stats": [{"Id": s} for s in stats],
        "ActiveSkillType": [{"Id": "Attack"}, {"Id": "Chaos"}],
        "GemEffects": [{"Id": cat.GEM, "GrantedEffect": 0, "AdditionalGrantedEffects": [1]}],
        "GrantedEffects": [{"Id": "H", "StatSet": 0, "AdditionalStatSets": [1], "ActiveSkill": 0, "CastTime": 1000, "CostTypes": []},
                           {"Id": "W", "StatSet": 2, "AdditionalStatSets": [], "ActiveSkill": 1, "CastTime": 1000, "CostTypes": []}],
        "GrantedEffectStatSets": [
            {"Id": "S0", "ConstantStats": [], "ConstantStatsValues": [], "ImplicitStats": [0], "IgnoredStats": []},
            {"Id": "S1", "ConstantStats": [1], "ConstantStatsValues": [1], "ImplicitStats": [2], "IgnoredStats": [3]},
            {"Id": "S2", "ConstantStats": [], "ConstantStatsValues": [], "ImplicitStats": [0], "IgnoredStats": []}],
        "GrantedEffectStatSetsPerLevel": [
            {"StatSet": 1, "GemLevel": 1, "FloatStats": [], "BaseResolvedValues": [], "AdditionalStats": [], "AdditionalStatsValues": [],
             "BaseMultiplier": 0, "SpellCritChance": 0, "AttackCritChance": 700}],
        "GrantedEffectsPerLevel": [{"GrantedEffect": 1, "Level": 1, "CostAmounts": [], "Cooldown": 0, "StoredUses": 0, "AttackTime": 600,
                                    "CooldownGroup": 66, "CooldownBypassType": 5}],
        "ActiveSkills": [{"Id": "h", "ActiveSkillTypes": [0], "IsManuallyCasted": False, "IsGem": False},
                         {"Id": "w", "ActiveSkillTypes": [0, 1], "IsManuallyCasted": True, "IsGem": True}],
        "BuffDefinitions": [{"Id": cat.BUFF, "Description": "d", "Stats": [3]}],
        "KeywordPopups": [{"Id": k, "Term": k, "Definition": "x"} for k in cat.POPUPS]}
    body = cat.build(tables, ["description\n\t1 skill_deal_X_chaos_damage_per_decay_consumed\n\t1\n\t\t# \"Deals {0} damage\"\n"])
    assert body["effects"]["W"]["per_level"]["1"]["attack_time_ms"] == 600 and body["effects"]["W"]["types"] == ["Attack", "Chaos"]
    part2 = cat.stat_set(body, "primary", 2)[1]
    assert part2["constants"] == {"skill_deal_X_chaos_damage_per_decay_consumed": 1}
    assert part2["implicit"] == ["global_always_hit"] and part2["ignored"] == ["a"]
    assert part2["levels"]["1"]["attack_crit_raw"] == 700
    assert body["wording"]["skill_deal_X_chaos_damage_per_decay_consumed"] == "Deals {0} damage"
    assert body["buff"]["stats"] == ["a"]
    tables["KeywordPopups"] = tables["KeywordPopups"][:2]
    with pytest.raises(ValueError, match="KeywordPopups lacks"):
        cat.build(tables, [""])


# ---------------------------------------------------------------- the hit request

def test_the_base_damage_is_whole_amounts_of_known_types():
    assert _base_damage((("chaos", 3),)) == {"chaos": (3, 3)}
    for bad in ((("chaos", 0),), (("chaos", 1.5),), (("mind", 1),), (("chaos", 1), ("chaos", 2)), ("chaos",), (("chaos", True),)):
        with pytest.raises(ValueError):
            _base_damage(bad)
    assert HitRequest(0, "s", 1, "t").base_damage == ()  # the default keeps every earlier result


def fixture_hit(base, items=(), tagged=True):
    from hit4_fixtures import wear
    from test_client_score import bare
    from test_gem_links2 import engine
    replay, _ = engine(True)
    if tagged:
        replay._tags["fire"] = frozenset(replay._tags["fire"] | {"NonWeaponAttack"})
    req = HitRequest(0, "fire", 1, "t", enemy=bare().enemy, character=("Ranger", 50), rewards=None,
                     items=tuple(wear(*i) for i in items), base_damage=base)
    return replay.unweighted_hit(req)


def test_a_base_damage_hit_needs_the_non_weapon_attack_type():
    with pytest.raises(ValueError, match="NonWeaponAttack"):
        fixture_hit((("chaos", 1),), tagged=False)


def test_a_base_damage_hit_ignores_the_weapon_always_hits_and_is_linear_in_the_base():
    one, speed = fixture_hit((("chaos", 1),))
    worn, _ = fixture_hit((("chaos", 1),), items=(("Weapon 1", "bow1"),))
    two, _ = fixture_hit((("chaos", 2),))
    assert speed == 100 and one.breakdown.hit_pct == 100
    assert dict(worn.breakdown.after) == dict(one.breakdown.after) and worn.breakdown.ranges == one.breakdown.ranges
    assert dict(two.breakdown.after)["chaos"] == 2 * dict(one.breakdown.after)["chaos"]
    assert set(dict(one.breakdown.after)) == {"chaos"}  # no weapon damage joins the base


def test_a_base_damage_hit_refuses_without_a_base():
    from test_gem_links2 import engine
    replay, _ = engine(True)
    with pytest.raises(ValueError, match="needs a HitRequest with base_damage"):
        replay.unweighted_hit(HitRequest(0, "fire", 1, "t"))


def test_whole_damage_rounds_the_explosion_not_the_damage_of_one_decay():
    from types import SimpleNamespace

    from pob2opt.combat.client_hits import whole
    from pob2opt.evaluation.dreamers_wrath_score import _per_decay

    def explode(n):  # 50% more than one chaos damage per Decay, in whole numbers
        lo, hi = (x / 10_000 for x in whole({"chaos": (n * 15_000, n * 15_000)})["chaos"])
        return SimpleNamespace(after=(("chaos", (lo + hi) / 2),), ranges=(("chaos", lo, hi),))
    one = explode(1)
    assert dict(one.after)["chaos"] == 2  # 1.5 alone would be 2
    damage, ranges = _per_decay(explode, one, 70, True)
    assert damage == F(3, 2) and ranges == (("chaos", F(3, 2), F(3, 2)),)
    # 70.25 Decay on average: 105 at 70 and 107 (106.5) at 71
    assert _per_decay(explode, one, F(281, 4), True)[0] * F(281, 4) == F(3, 4) * 105 + F(1, 4) * 107
    assert _per_decay(explode, one, F(1, 2), True)[0] == 2  # half of the uses consume one Decay, the others nothing
    assert _per_decay(explode, one, 70, False) == (2, one.ranges) and _per_decay(explode, one, 0, True)[0] == 2


# ---------------------------------------------------------------- the client (opt-in)

EVIDENCE = ROOT / "docs" / "evidence" / "P-338" / "score.json"


@pytest.mark.skipif(not EVIDENCE.exists(), reason="no committed evidence")
def test_the_committed_evidence_is_the_rotation_it_states():
    rows = json.loads(EVIDENCE.read_text(encoding="utf-8"))["rows"]
    assert rows
    assert [r["status"] for r in rows].count("refused") == 1 and "does not allocate" in next(
        r for r in rows if r["status"] == "refused")["reasons"][0]
    for row in (r for r in rows if r["status"] == "scored"):
        d, u, e = row["decay"], row["use"], row["explosion"]
        r = dwm.cycle(attacks=row["attacks_per_use"], attack_s=F(u["attack_seconds"]), use_s=F(u["wrath_seconds"]),
                      decay_per_attack=F(d["per_attack"]), decay_per_second=F(d["per_second"]), immune_s=d["immune_seconds"])
        assert F(row["consumed"]) == r["consumed"] and F(u["period_seconds"]) == r["period_s"]
        assert F(row["damage_per_use"]) == r["consumed"] * F(e["damage_per_decay_after_enemy"])
        assert F(row["explosion_dps"]) == F(row["damage_per_use"]) / r["period_s"]
        assert F(row["total_dps"]) == F(row["main_dps"]) + F(row["explosion_dps"])
        assert F(row["coverage"]) >= F(row["coverage_before"])


@pytest.mark.skipif(not (os.environ.get("POB2_CLIENT_INSTALL") and os.environ.get("POB2_CLIENT_TOOLS")),
                    reason="needs the PoE 2 install and the reader tools")
def test_client_snapshot_holds_the_facts_the_model_reads():
    install, tools = Path(os.environ["POB2_CLIENT_INSTALL"]), Path(os.environ["POB2_CLIENT_TOOLS"])
    snap = cat.load(s := cat.capture(install, tools), content_hash(s))
    if str(snap["sources"]["steam_build"]) == "27491293":  # the pin of docs/evidence/P-338/README.md, the same on every interpreter
        assert content_hash(s) == "5886199a0e1936194576703cddbfa65666ca954ee540669399f1431a7fe602f4"
    herald, wrath = cat.effect(snap, "primary")[1], cat.effect(snap, "additional")[1]
    assert snap["rules"]["immune_seconds"] == 1
    part2 = cat.stat_set(snap, "primary", 2)[1]
    assert part2["constants"]["skill_deal_X_chaos_damage_per_decay_consumed"] == 1
    assert {"global_always_hit", "cannot_inflict_decay"} <= set(part2["implicit"])
    assert wrath["per_level"]["20"]["attack_time_ms"] == 600 and wrath["per_level"]["20"]["cooldown_ms"] == 0
    assert "Triggerable" in wrath["types"] and "Hit" not in wrath["types"] and "Hit" in herald["types"]
    assert snap["wording"]["skill_deal_X_chaos_damage_per_decay_consumed"] == "Deals {0} [Chaos] damage per [Decay] [Consume|Consumed]"
