import pytest

from pob2opt.catalog.hit_supports import _grammar, classify_v3, project_supports, stat_class, survey_v3


def _tables(supports):
    """supports: [(effect id, [(stat id, value)])]. One level each, allowed type Hit, no cost change."""
    stats = sorted({s for _, cs in supports for s, _ in cs})
    effects, sets, per_level, stat_levels = [], [], [], []
    for n, (eid, cs) in enumerate(supports):
        effects.append({"Id": eid, "IsSupport": True, "ExcludedActiveSkillTypes": [], "AddedActiveSkillTypes": [],
                        "AddedMinionActiveSkillTypes": [], "SupportWeaponRestrictions": [],
                        "AllowedActiveSkillTypes": [0], "StatSet": n, "AdditionalStatSets": [], "CostTypes": []})
        sets.append({"ConstantStats": [stats.index(s) for s, _ in cs], "ConstantStatsValues": [v for _, v in cs],
                     "ImplicitStats": []})
        per_level.append({"GrantedEffect": n, "Level": 1, "CostMultiplier": 100, "ReservationMultiplier": 100})
        stat_levels.append({"StatSet": n, "GemLevel": 1, "GrantedEffects": [n], "FloatStats": [],
                            "BaseResolvedValues": [], "AdditionalStats": [], "AdditionalStatsValues": [],
                            "BaseMultiplier": 0})
    return {"Stats": [{"Id": s} for s in stats], "ActiveSkillType": [{"Id": "Hit"}], "GrantedEffects": effects,
            "GrantedEffectStatSets": sets, "GrantedEffectsPerLevel": per_level,
            "GrantedEffectStatSetsPerLevel": stat_levels}


def _client(stat, text):
    row = {"Id": stat, "IsLocal": False, "IsWeaponLocal": False, "Semantic": 1, "IsVirtual": False, "Category": 1,
           "IsScalable": True, "ContextFlags": [], "DotFlag": []}
    variant = {"conds": [(1, None, None)], "modes": [], "text": text, "handlers": {}}
    return {"stats": {stat: row}, "text": {stat: {"stats": [stat], "variants": [variant]}}}


def _c(stat, **kw):
    return stat_class(stat, **kw)


def _shape(c):
    return (c["name"], c["kind"], c["types"], c["tags"], c["requires"])


@pytest.mark.parametrize("stat, shape", [
    ("support_foo_cold_damage_+%_final", ("Damage", "MORE", ("cold",), (), [])),
    ("support_foo_cold_and_fire_damage_+%_final", ("Damage", "MORE", ("cold", "fire"), (), [])),
    ("support_foo_elemental_damage_+%_final", ("Damage", "MORE", ("cold", "fire", "lightning"), (), [])),
    ("support_cold_inhibitor_fire_and_lightning_damage_+%_final_if_you_have_a_cold_infusion",
     ("Damage", "MORE", ("fire", "lightning"), (), ["if_you_have_a_cold_infusion"])),
    ("support_foo_damage_+%_final", ("Damage", "MORE", None, (), [])),
    ("support_foo_damage_+%", ("Damage", "INC", None, (), [])),
    ("support_foo_physical_damage_+%", ("Damage", "INC", ("physical",), (), [])),
    ("support_foo_damage_+%_final_vs_bleeding_enemies", ("Damage", "MORE", None, (), ["vs_bleeding_enemies"])),
    ("support_foo_damage_vs_enemies_on_low_life_+%_final", ("Damage", "MORE", None, (), ["vs_enemies_on_low_life"])),
    ("support_foo_damage_+%_final_while_on_low_life", ("Damage", "MORE", None, (), ["while_on_low_life"])),
    ("support_foo_damage_+%_final_per_corpse", ("Damage", "MORE", None, (), ["per_corpse"])),
    ("support_foo_damage_+%_final_against_full_life_enemies",
     ("Damage", "MORE", None, (), ["against_full_life_enemies"])),
    ("support_foo_damage_+%_final_with_momentum", ("Damage", "MORE", None, (), ["with_momentum"])),
    ("support_foo_attack_speed_+%_final", ("Speed", "MORE", None, ("Attack",), [])),
    ("support_foo_cast_speed_+%_final", ("Speed", "MORE", None, ("Cast",), [])),
    ("support_foo_skill_speed_+%_final_per_stack", ("Speed", "MORE", None, (), ["per_stack"])),
    ("support_foo_critical_strike_chance_+%_final", ("CritChance", "MORE", None, (), [])),
    ("support_foo_critical_strike_chance_+%_final_vs_blinded_enemies",
     ("CritChance", "MORE", None, (), ["vs_blinded_enemies"])),
    ("support_foo_accuracy_rating_+%", ("Accuracy", "INC", None, (), [])),
    ("base_penetrate_elemental_resistances_%", ("Penetration", "PENETRATE", ("cold", "fire", "lightning"), (), [])),
    ("foo_minimum_added_fire_damage_if_hit", ("AddedDamage", "BASE", ("fire",), (), ["if_hit"])),
    ("foo_maximum_added_cold_damage", ("AddedDamage", "BASE", ("cold",), (), [])),
])
def test_grammar_models(stat, shape):
    g = _grammar(stat)
    assert (g["name"], g["kind"], g["types"], g["tags"], g["requires"]) == shape
    c = _c(stat)
    if g["name"] == "Damage":  # no scope word and no text: the support may restrict it
        assert c["status"] == "refused" and c["reason"] == "scope unknown without description text"
    else:
        assert c["status"] == "modeled" and c["source"] == "grammar" and _shape(c) == shape


@pytest.mark.parametrize("stat, reason", [
    ("support_foo_melee_damage_+%_final", "scope word melee"),
    ("support_foo_hit_damage_+%_final", "scope word hit"),
    ("support_foo_damage_over_time_+%_final_if_x", "unrecognised words after damage: over_time"),
    ("support_foo_damage_taken_+%_final", "unrecognised words after damage: taken"),
    ("support_foo_hit_damage_stun_multiplier_+%_final", "unrecognised words after damage: stun_multiplier"),
    ("support_foo_minion_damage_+%_final", "id word minion"),
    ("support_foo_damage_+%_final_cap", "unrecognised words after the value: cap"),
    ("totem_skill_attack_speed_+%", "not a support-scoped"),
    ("support_foo_critical_strike_multiplier_+%_final", "no id grammar"),
    ("support_foo_maximum_physical_damage_+%_final", "id word maximum"),
    ("support_fury_buff_grant_%_added_physical_damage", "percent of damage added"),
    ("support_fiery_demise_buff_grant_maximum_added_fire_damage", "granted through a buff"),
    ("support_foo_chain_count_+", "no id grammar"),
    ("support_foo_critical_damage_taken", "no id grammar"),
])
def test_grammar_refuses(stat, reason):
    c = _c(stat)
    assert c["status"] == "refused" and reason in c["reason"]


def test_ailment_damage_over_time_ids_stay_ignored_as_in_v2():
    assert _c("support_foo_damage_over_time_+%_final")["status"] == "ignored"


def test_geometry_and_ailment_stats_keep_their_status():
    assert _c("support_concentrated_effect_skill_area_of_effect_+%_final")["status"] == "neutral"
    assert _c("wall_maximum_length_+%")["status"] == "neutral"
    assert _c("support_deadly_poison_poison_effect_+%_final")["status"] == "ignored"
    # attack speed is a modeled row (it was a neutral stat of the retired table)
    c = _c("support_melee_physical_damage_attack_speed_+%_final", effect="SupportMeleePhysicalDamagePlayer")
    assert c["status"] == "modeled" and _shape(c) == ("Speed", "MORE", None, ("Attack",), [])


def test_melee_physical_reads_its_scope_from_the_text():
    stat = "support_melee_physical_damage_+%_final"
    c = _c(stat, client=_client(stat, "Supported Skills deal {0}% more [Melee] [Physical] Damage"))
    assert c["source"] == "grammar" and c["text"] == "agrees"
    assert _shape(c) == ("Damage", "MORE", ("physical",), ("Melee",), [])


def test_gem_name_must_hold_the_id_words():
    assert _c("support_brutality_critical_strike_chance_+%_final", effect="SupportBrutalityPlayer")["status"] == "modeled"
    c = _c("support_brutality_enraged_critical_strike_chance_+%_final", effect="SupportBrutalityPlayer")
    assert c["status"] == "refused" and "enraged" in c["reason"]
    c = _c("support_last_gasp_attack_and_cast_speed_+%_while_undying", effect="SupportLastGaspPlayer")
    assert c["status"] == "refused"


def test_text_must_agree():
    stat = "support_foo_fire_damage_+%_final"
    assert _c(stat, client=_client(stat, "{0}% more Fire Damage"))["text"] == "agrees"
    for text, why in (("{0}% more Cold Damage", "damage types"), ("{0}% increased Fire Damage", "kind"),
                      ("{0}% more Fire Damage with Bows", "weapon"), ("{0}% more Fire Damage while Surrounded", "condition")):
        c = _c(stat, client=_client(stat, text))
        assert c["status"] == "refused" and c["reason"].startswith("text disagrees") and why in c["reason"], text


def test_scope_word_takes_its_tag_from_the_text():
    stat = "support_foo_melee_damage_+%_final"
    c = _c(stat, client=_client(stat, "{0}% more Melee Damage"), effect="SupportFooPlayer")
    assert c["status"] == "modeled" and c["tags"] == ("Melee",) and c["text"] == "agrees"
    c = _c(stat, client=_client(stat, "{0}% more Damage"))
    assert c["status"] == "refused"


def _verdict(*consts, **kw):
    return survey_v3(_tables([("SupportFooPlayer", list(consts))]), **kw)["SupportFooPlayer"]


def test_support_with_requires_is_modeled_with_its_words():
    v = _verdict(("support_foo_critical_strike_chance_+%_final_if_you_have_charge_x", 20))
    assert v["modeled"] and v["mods"][1] == [
        {"stat": "support_foo_critical_strike_chance_+%_final_if_you_have_charge_x", "name": "CritChance",
         "kind": "MORE", "value": 20, "types": None, "tags": [], "requires": ["if_you_have_charge_x"], "part": None,
         "source": "grammar"}]


def test_v3_requires_can_carry_the_games_words():
    from pob2opt.catalog.hit_supports import game_requires, v3_rows
    stat = "support_foo_critical_strike_chance_+%_vs_immobilised_enemies"
    v = _verdict((stat, 20))
    entry = {"mods": v["mods"][1]}
    client = _client(stat, "{0}% increased Critical Hit Chance against Immobilised enemies")
    words = game_requires([entry], client)
    assert words == {stat: ("against Immobilised enemies",)}
    assert v3_rows(("SupportFooPlayer", 1), entry)[0]["requires"] == ("vs immobilised enemies",)  # the id words
    assert v3_rows(("SupportFooPlayer", 1), entry, words)[0]["requires"] == ("against Immobilised enemies",)
    # a stat without text, or whose text gives another number of conditions, keeps the id words
    assert game_requires([entry], {"stats": {}, "text": {}}) == {}
    assert game_requires([entry], _client(stat, "{0}% increased Critical Hit Chance")) == {}
    # one condition in the text, but not the id's: same count, other content, so the id words stay
    assert game_requires([entry], _client(stat, "{0}% increased Critical Hit Chance against Frozen enemies")) == {}


def test_v3_conditions_are_paired_by_content_not_order():
    from pob2opt.catalog.hit_supports import game_requires
    stat = "support_foo_damage_+%_final_vs_bleeding_enemies_while_on_low_life"
    entry = {"mods": [{"stat": stat, "requires": ["vs_bleeding_enemies", "while_on_low_life"], "name": "Damage",
                       "kind": "MORE", "value": 1, "types": None, "tags": [], "part": None}]}
    text = "{0}% more Damage while on Low Life against Bleeding Enemies"
    assert game_requires([entry], _client(stat, text)) == {stat: ("against Bleeding Enemies", "while on Low Life")}


def test_damage_without_scope_or_text_is_refused():
    v = _verdict(("support_zerphis_legacy_damage_+%_final", 50))
    assert not v["modeled"] and v["reasons"][0] == "scope unknown without description text"


def test_support_refused_by_one_unreadable_stat():
    v = _verdict(("support_foo_accuracy_rating_+%", 20), ("support_foo_mystery_thing", 5))
    assert not v["modeled"] and v["reasons"][0].startswith("no id grammar")


def test_added_damage_needs_both_ends():
    ok = _verdict(("foo_minimum_added_fire_damage", 5), ("foo_maximum_added_fire_damage", 9))
    assert ok["modeled"] and [m["part"] for m in ok["mods"][1]] == ["maximum", "minimum"]
    one = _verdict(("foo_minimum_added_fire_damage", 5))
    assert not one["modeled"] and "unpaired added damage" in one["reasons"]
    mixed = _verdict(("foo_minimum_added_fire_damage", 5), ("foo_maximum_added_cold_damage", 9))
    assert "unpaired added damage" in mixed["reasons"]


def test_unreadable_levels_are_reported_not_raised():
    t = _tables([("SupportFooPlayer", [("support_foo_damage_+%_final", 20)])])
    t["GrantedEffectStatSetsPerLevel"].pop()
    v = survey_v3(t)["SupportFooPlayer"]
    assert not v["modeled"] and v["reasons"][0].startswith("unreadable levels")
    assert project_supports(t, "v3") == []


def test_v1_and_v2_are_retired():
    t = _tables([("SupportFooPlayer", [("support_foo_damage_+%_final", 20)])])
    for catalog in ("v1", "v2"):
        with pytest.raises(ValueError, match="retired.*v3"):
            project_supports(t, catalog)
    with pytest.raises(ValueError, match="unknown support catalog"):
        project_supports(t, "v5")


def _clients(pairs):
    out = {"stats": {}, "text": {}}
    for stat, text in pairs:
        one = _client(stat, text)
        out["stats"].update(one["stats"])
        out["text"].update(one["text"])
    return out


def test_formerly_tabled_supports_come_from_the_text():
    stats = {"support_gem_elemental_damage_+%_final": ("SupportA", "Supported Skills deal {0}% more Elemental Damage"),
             "damage_+%": ("SupportB", "Supported Skills deal {0}% increased Damage"),
             "support_area_concentrate_area_damage_+%_final": ("SupportC", "Supported Skills deal {0}% more Area Damage")}
    t = _tables([(eid, [(stat, 30)]) for stat, (eid, _) in stats.items()])
    entries = project_supports(t, "v3", _clients([(s, text) for s, (_, text) in stats.items()]))
    assert {e["effect_id"] for e in entries} == {"SupportA", "SupportB", "SupportC"}
    by = {e["effect_id"]: e["mods"][0] for e in entries}
    assert (by["SupportA"]["types"], by["SupportA"]["tags"]) == (("cold", "fire", "lightning"), [])
    assert (by["SupportC"]["types"], by["SupportC"]["tags"]) == (None, ["Area"])
    assert by["SupportB"]["kind"] == "INC" and by["SupportB"]["source"] == "grammar"
    # without the client text the same ids are refused (no table to fall back on)
    assert project_supports(t, "v3") == []


def test_v3_is_deterministic():
    t = _tables([("SupportFooPlayer", [("support_foo_damage_+%_final", 20)])])
    assert project_supports(t, "v3") == project_supports(t, "v3")


def test_classify_v3_reports_cost_and_structure_like_v2():
    t = _tables([("SupportFooPlayer", [("support_foo_damage_+%_final", 20)])])
    t["GrantedEffectsPerLevel"][0]["CostMultiplier"] = 120
    assert "cost or reservation multiplier" in survey_v3(t)["SupportFooPlayer"]["reasons"]
    assert classify_v3({"id": "x", "allowed": [], "excluded": [], "added": [], "weapons": [], "sets": [],
                        "cost_types": [], "implicit": [], "constants": [], "levels": [], "cost_reservation": []}
                       )["modeled"] is False


def test_supported_skills_wording_is_not_a_condition():
    stat = "support_foo_damage_+%_final"
    c = _c(stat, client=_client(stat, "Supported Skills deal {0}% more Damage"))
    assert c["status"] == "modeled" and c["text"] == "agrees"
