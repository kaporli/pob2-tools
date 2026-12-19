import copy

import pytest

from pob2opt.catalog.skill_timing import project_timing


def make_tables():
    return {
        "GrantedEffects": [
            {"Id": "Fireball", "CastTime": 700, "CooldownNotRecoverDuringActive": True},
            {"Id": "Arc", "CastTime": 0, "CooldownNotRecoverDuringActive": False},
        ],
        "GrantedEffectsPerLevel": [
            {"GrantedEffect": 0, "Level": 1, "Cooldown": 250, "AttackTime": 1000,
             "AttackSpeedMultiplier": -10, "CooldownGroup": 3, "CooldownBypassType": 1,
             "StoredUses": 2},
            {"GrantedEffect": 0, "Level": 2, "Cooldown": 0, "AttackTime": 0,
             "AttackSpeedMultiplier": 5, "CooldownGroup": 0, "CooldownBypassType": 0,
             "StoredUses": 0},
            {"GrantedEffect": 1, "Level": 1, "Cooldown": 10, "AttackTime": 5,
             "AttackSpeedMultiplier": 0, "CooldownGroup": 7, "CooldownBypassType": 2,
             "StoredUses": 1},
        ],
    }


def make_costs():
    return [
        {"effect_id": "Fireball", "level": 2, "level_row": 1, "effect_row": 0},
        {"effect_id": "Arc", "level": 1, "level_row": 2, "effect_row": 1},
        {"effect_id": "Fireball", "level": 1, "level_row": 0, "effect_row": 0},
    ]


def test_projection_sorted_and_values():
    out = project_timing(make_tables(), iter(make_costs()))
    assert [(r["effect_id"], r["level"]) for r in out] == [
        ("Arc", 1), ("Fireball", 1), ("Fireball", 2)]
    arc, fb1, fb2 = out
    assert arc["cast_us"] == 0 and arc["cooldown_us"] == 10_000
    assert arc["cooldown_paused_while_active"] is False
    assert fb1["cast_us"] == 700_000 and fb1["cooldown_us"] == 250_000
    assert fb1["cooldown_paused_while_active"] is True
    assert fb1["attack_time_raw"] == 1000
    assert fb1["attack_speed_multiplier_raw"] == -10
    assert fb1["cooldown_group_raw"] == 3
    assert fb1["cooldown_bypass_raw"] == 1
    assert fb1["stored_uses"] == 2
    assert fb2["attack_speed_multiplier_raw"] == 5 and fb2["cooldown_us"] == 0
    assert (fb1["level_row"], fb1["effect_row"]) == (0, 0)


def test_empty_rows_and_input_not_mutated():
    tables, costs = make_tables(), make_costs()
    before = copy.deepcopy((tables, costs))
    assert project_timing(tables, []) == []
    project_timing(tables, costs)
    assert (tables, costs) == before


def mutate_cost(i, key, value):
    def f(tables, costs):
        costs[i][key] = value
    return f


def mutate_table(name, i, key, value):
    def f(tables, costs):
        tables[name][i][key] = value
    return f


def drop_table_field(name, i, key):
    def f(tables, costs):
        del tables[name][i][key]
    return f


def dup_cost(tables, costs):
    costs.append(dict(costs[0]))


def dup_with_source(tables, costs):
    costs.append(dict(costs[0], level=3))


BAD = [
    dup_cost,
    dup_with_source,
    mutate_cost(0, "level_row", True),
    mutate_cost(0, "effect_row", False),
    mutate_cost(0, "level_row", 1.0),
    mutate_cost(0, "level_row", "1"),
    mutate_cost(0, "level_row", -1),
    mutate_cost(0, "level_row", 99),
    mutate_cost(0, "effect_row", 1),
    mutate_cost(0, "effect_id", "Arc"),
    mutate_cost(0, "effect_id", ""),
    mutate_cost(0, "effect_id", 5),
    mutate_cost(0, "level", 1),
    mutate_cost(0, "level", True),
    mutate_cost(0, "level", 0),
    mutate_table("GrantedEffectsPerLevel", 0, "GrantedEffect", False),
    mutate_table("GrantedEffectsPerLevel", 0, "Level", True),
    mutate_table("GrantedEffects", 0, "Id", ""),
    mutate_table("GrantedEffects", 0, "CastTime", -1),
    mutate_table("GrantedEffects", 0, "CastTime", True),
    mutate_table("GrantedEffects", 0, "CastTime", 1.5),
    mutate_table("GrantedEffects", 0, "CooldownNotRecoverDuringActive", 1),
    mutate_table("GrantedEffectsPerLevel", 0, "Cooldown", -1),
    mutate_table("GrantedEffectsPerLevel", 0, "AttackTime", -1),
    mutate_table("GrantedEffectsPerLevel", 0, "AttackSpeedMultiplier", True),
    mutate_table("GrantedEffectsPerLevel", 0, "StoredUses", -1),
    mutate_table("GrantedEffectsPerLevel", 0, "CooldownGroup", "3"),
    mutate_table("GrantedEffectsPerLevel", 0, "CooldownBypassType", 1.0),
    mutate_table("GrantedEffectsPerLevel", 0, "GrantedEffect", 1),
    drop_table_field("GrantedEffects", 0, "CastTime"),
    drop_table_field("GrantedEffects", 0, "CooldownNotRecoverDuringActive"),
    drop_table_field("GrantedEffectsPerLevel", 0, "Cooldown"),
    drop_table_field("GrantedEffectsPerLevel", 0, "StoredUses"),
    drop_table_field("GrantedEffectsPerLevel", 0, "CooldownGroup"),
]


@pytest.mark.parametrize("mutate", BAD)
def test_invalid_inputs_raise(mutate):
    tables, costs = make_tables(), make_costs()
    mutate(tables, costs)
    with pytest.raises(ValueError):
        project_timing(tables, costs)


@pytest.mark.parametrize("key", ["effect_id", "level", "level_row", "effect_row"])
def test_missing_cost_field_raises(key):
    costs = make_costs()
    del costs[0][key]
    with pytest.raises(ValueError):
        project_timing(make_tables(), costs)


@pytest.mark.parametrize("tables", [None, [], {}, {"GrantedEffects": []},
                                    {"GrantedEffectsPerLevel": []}])
def test_malformed_tables_raise(tables):
    with pytest.raises(ValueError):
        project_timing(tables, make_costs())


@pytest.mark.parametrize("costs", [None, 5, [None], ["x"], [[1, 2]]])
def test_malformed_cost_rows_raise(costs):
    with pytest.raises(ValueError):
        project_timing(make_tables(), costs)


def test_capture_reuses_cost_identity(monkeypatch):
    from pob2opt.catalog import skill_costs, skill_timing
    from pob2opt.chayula import client, p12_lineage
    from pob2opt.domain.identity import content_hash

    tables = make_tables()
    tables["CostTypes"] = [{"Id": "Mana", "Divisor": 1}]
    for effect in tables["GrantedEffects"]:
        effect["CostTypes"] = [0]
    for level in tables["GrantedEffectsPerLevel"]:
        level["CostAmounts"] = [2]
    links = [{"effect_id": e["Id"], "effect_row": i} for i, e in enumerate(tables["GrantedEffects"])]
    raw = {"tables": tables, "files": {"a": "x"}, "bundles": {"b": "y"}}

    def read(install, tools, *, timing):
        assert timing
        return "123", {"tool": "1"}, "digest", raw

    monkeypatch.setattr(client, "read_tables", read)
    monkeypatch.setattr(p12_lineage, "gem_links", lambda tables: links)
    snapshot = skill_timing.capture(None, None)
    costs = skill_costs.cost_snapshot(*read(None, None, timing=True))
    assert snapshot["cost_snapshot_sha256"] == content_hash(costs)
    assert snapshot["levels_sha256"] == content_hash(project_timing(tables, make_costs()))
    assert snapshot["patch_verified"] is False
    tables["GrantedEffectsPerLevel"][0]["CostAmounts"] = [3]
    assert skill_timing.capture(None, None)["cost_snapshot_sha256"] != snapshot["cost_snapshot_sha256"]
