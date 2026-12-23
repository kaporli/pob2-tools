"""Gem levels, quality and support limits (#373). Synthetic tables only; the client run is in docs/evidence/GEM-LEVELS/README.md."""
from dataclasses import replace
from fractions import Fraction as F
from types import SimpleNamespace

import pytest

from pob2opt.catalog import gem_levels as catalog
from pob2opt.combat import damage_replay, gem_levels as gl
from pob2opt.combat.buffs import BuffSkill
from pob2opt.combat.spirit import Reserve
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs, gem_score

STATS = ["spell_all", "fire_spell", "fire_all", "fire_supported", "curse_all", gl.ALL, gl.ELEMENTAL, gl.CORRUPTED, gl.CORRUPTED_SPELL,
         gl.JEWEL_SKILL, gl.JEWEL_LEVEL, "despair_gem_level_+", gl.SUPPORT_LEVEL, "supported_fire_skill_gem_level_+",
         gl.SUPPORT_LEVEL + "_if_no_other_supports", gl.SUPPORT_LEVEL + "_if_one_other_support", gl.SUPPORT_QUALITY, gl.QUALITY,
         gl.ALT_QUALITY, gl.LINEAGE, "active_skill_damage_+%_final", gl.RECOVERY, "curse_effect_+%", "other_stat"]
S = {s: i for i, s in enumerate(STATS)}
EFFECTS = ["Fireball", "Despair", "Slam", "Boom", "SupFire", "SupAll", "SupAlone", "SupPair", "SupMixed", "SupCopy", "Meta"]
E = {e: i for i, e in enumerate(EFFECTS)}
TAGS = ["spell", "fire", "curse", "melee"]


def tables(top=24):
    def gem(kind, effect, exp=0, own=None, need=1):
        return {"BaseItemType": 1 if effect == E["SupFire"] else 0, "GemType": kind, "GemColour": 1, "GlobalSkillLevelStat": None if own is None else S[own], "ItemExperienceType": exp,
                "MinLevelReq": need, "GemEffects": [effect]}

    supports = {"SupFire": ["supported_fire_skill_gem_level_+"], "SupAll": [gl.SUPPORT_LEVEL, gl.SUPPORT_QUALITY],
                "SupAlone": [gl.SUPPORT_LEVEL + "_if_no_other_supports"], "SupPair": [gl.SUPPORT_LEVEL + "_if_one_other_support"],
                "SupMixed": ["supported_fire_skill_gem_level_+", "other_stat"], "SupCopy": ["other_stat"]}
    values = {"SupAll": [1, 5], "SupAlone": [3], "SupPair": [2]}
    sets = [{"ConstantStats": [S[x] for x in supports.get(e, [])], "ImplicitStats": [],
             "ConstantStatsValues": values.get(e, [1] * len(supports.get(e, [])))} for e in EFFECTS]
    tags = {"Fireball": [0, 1], "Despair": [0, 2], "Slam": [3]}
    gems = [gem(0, 0), gem(0, 1, own="despair_gem_level_+", need=30), gem(0, 2)] + [gem(1, E[e], 1) for e in EFFECTS[4:10]] + [gem(2, 10)]
    return {
        "Stats": [{"Id": s} for s in STATS],
        "GemTags": [{"Id": t, "LocalLevelStat": S["fire_spell"] if t == "fire" else None, "LocalQualityStat": {
            "spell": S["spell_all"], "fire": S["fire_all"], "curse": S["curse_all"]}.get(t),
            "GlobalSpellLevelStat": S["supported_fire_skill_gem_level_+"] if t == "fire" else None} for t in TAGS],
        "SkillGems": gems,
        "GemEffects": [{"Id": e, "GrantedEffect": i, "AdditionalGrantedEffects": [E["Boom"]] if e == "Slam" else [], "GemTags": tags.get(e, []),
                        catalog.INSIDE_COLUMN: 2 if e == "Meta" else -1}
                       for i, e in enumerate(EFFECTS)],
        "ActiveSkillType": [{"Id": t} for t in ("Fire", "SingleLevel")],
        "GrantedEffects": [{"Id": e, "IsSupport": e.startswith("Sup"), "StatSet": i, "AdditionalStatSets": [],
                            "AllowedActiveSkillTypes": [0] if e == "SupFire" else [],
                            "ExcludedActiveSkillTypes": [1] if e == "SupAlone" else [],
                            catalog.PARENT_COLUMN: 40 if e == "SupCopy" else 0} for i, e in enumerate(EFFECTS)],
        "GrantedEffectsPerLevel": [{"GrantedEffect": i, "Level": n} for i, e in enumerate(EFFECTS)
                                   for n in (range(1, top + 1) if i < 4 else [1]) if n != 23],
        "GrantedEffectStatSets": sets,
        "GrantedEffectStatSetsPerLevel": [],
        "GrantedEffectQualityStats": [
            {"GrantedEffect": 0, "Stats": [S["active_skill_damage_+%_final"]], "StatsValuesPermille": [333], "ApplyToStatSets": [0],
             "AltStats": [S[gl.RECOVERY]], "AltStatValuesPermille": [-500], "AltApplyToStatSets": []},
            {"GrantedEffect": 1, "Stats": [S["curse_effect_+%"]], "StatsValuesPermille": [500], "ApplyToStatSets": [],
             "AltStats": [], "AltStatValuesPermille": [], "AltApplyToStatSets": []}],
        "SkillGemsForUniqueStat": [{"Index": 7, "SkillGems": [2]}],
        "SupportGems": [{"SkillGem": 4, "Family": [0], "IsLineage": True, catalog.SINGLE_COLUMN: False}], "SupportGemFamily": [{"Id": "All"}],
        "BaseItemTypes": [{"Tags": []}, {"Tags": [0]}], "Tags": [{"Id": catalog.RUNEFORGED}],
        "KalguuranSupportGemLimitPerLevel": [{"Level": 17, "SupportCount": 2}, {"Level": 1, "SupportCount": 1}],
        "ItemExperiencePerLevel": [{"ItemExperienceType": 0, "ItemCurrentLevel": n, "Level": 1 if n == 1 else 4 * n} for n in range(1, 21)]
        + [{"ItemExperienceType": 1, "ItemCurrentLevel": 1, "Level": 1}],
    }


SNAP = {**catalog.build(tables()), "sources": {}}


def level(effect, n, raw=(), supports=(), **kw):
    return gl.resolve(SNAP, effect, n, raw, supports, **kw).level


# ---------------------------------------------------------------- snapshot

def test_snapshot_reads_types_tags_caps_and_copies():
    g = SNAP["gems"]
    assert g["Fireball"]["type"] == "active" and g["Fireball"]["tags"] == ["fire", "spell"]
    assert (g["Fireball"]["natural_max"], g["Fireball"]["cap"]) == (20, 22)  # level 24 exists, but level 23 breaks the run
    assert g["SupAll"]["lineage"] and g["SupAll"]["family"] == ["All"] and g["SupAll"]["only_level_stats"]
    assert not g["SupMixed"]["only_level_stats"] and "level_stats" not in g["SupCopy"]
    assert SNAP["copies"] == {"SupCopy": 40} and SNAP["jewel_skills"] == {"7": ["Slam"]}
    assert SNAP["tags"]["fire"] == {"spell": "fire_spell", "all": "fire_all", "supported": "supported_fire_skill_gem_level_+"}


def test_snapshot_is_pinned():
    assert catalog.load(SNAP, content_hash(SNAP)) is SNAP
    with pytest.raises(ValueError):
        catalog.load(SNAP)


# ---------------------------------------------------------------- the build bonus

@pytest.mark.parametrize("stat,fireball,despair,slam", [
    (gl.ALL, 1, 1, 1), ("spell_all", 1, 1, 0), ("fire_spell", 1, 0, 0), ("fire_all", 1, 0, 0), ("curse_all", 0, 1, 0),
    (gl.ELEMENTAL, 1, 0, 0), ("despair_gem_level_+", 0, 1, 0), ("other_stat", 0, 0, 0), (gl.CORRUPTED, 0, 0, 0)])
def test_a_stat_reaches_the_gems_with_its_tag(stat, fireball, despair, slam):
    raw = [("n", stat, 1)]
    assert [level(e, 10, raw) - 10 for e in ("Fireball", "Despair", "Slam")] == [fireball, despair, slam]


def test_the_stats_add_up_and_are_clamped():
    raw = [("a", gl.ALL, 2), ("b", "fire_all", 1), ("b", "fire_spell", 1)]
    assert level("Fireball", 10, raw) == 14
    assert level("Fireball", 20, raw) == 22  # the cap, not a refusal
    assert level("Fireball", 3, [("a", gl.ALL, -9)]) == 1


def test_corrupted_gems():
    raw = [("a", gl.CORRUPTED, 1), ("a", gl.CORRUPTED_SPELL, 2)]
    assert level("Fireball", 10, raw) == 10
    assert level("Fireball", 10, raw, corrupted=True) == 13
    assert level("Slam", 10, raw, corrupted=True) == 11


def test_a_jewel_names_its_gem_by_number():
    raw = [("j", gl.JEWEL_SKILL, 7), ("j", gl.JEWEL_LEVEL, 2), ("k", gl.JEWEL_SKILL, 8), ("k", gl.JEWEL_LEVEL, 5)]
    assert level("Slam", 10, raw) == 12 and level("Fireball", 10, raw) == 10
    assert gl.resolve(SNAP, "Slam", 10, raw).rows == (("j", gl.JEWEL_SKILL, 7), ("j", gl.JEWEL_LEVEL, 2))


def test_a_support_gem_gets_no_bonus():
    assert level("SupFire", 1, [("a", gl.ALL, 3)]) == 1


# ---------------------------------------------------------------- supports

def test_support_levels_follow_tags_and_the_number_of_supports():
    fire, alone, pair = ("SupFire", 1), ("SupAlone", 1), ("SupPair", 1)
    assert level("Fireball", 10, supports=[fire]) == 11 and level("Slam", 10, supports=[fire]) == 10
    assert level("Fireball", 10, supports=[alone]) == 13
    assert level("Fireball", 10, supports=[alone, fire]) == 11  # two supports: the lone one gives nothing
    assert level("Fireball", 10, supports=[pair, fire]) == 13 and level("Fireball", 10, supports=[pair]) == 10
    assert level("Fireball", 10, supports=[pair, fire, ("Meta", 1)]) == 13  # a meta gem is not counted


def test_the_support_part_is_clamped_first():
    # 22 + 1 stays at the cap before the build's -2 comes off
    assert level("Fireball", 22, [("a", gl.ALL, -2)], [("SupFire", 1)]) == 20


def test_an_effect_copies_its_parents_level():
    lv = gl.resolve(SNAP, "Fireball", 15, [("a", gl.ALL, 1)], [("SupCopy", 1)])
    assert lv.copies == {"SupCopy": 16} and gl.copied(SNAP, "SupCopy", 44) == 40


# ---------------------------------------------------------------- quality

def test_quality_adds_up_and_is_truncated():
    lv = gl.resolve(SNAP, "Fireball", 10, [("a", gl.QUALITY, 5)], [("SupAll", 1)], quality=10)
    assert lv.quality == 20 and lv.quality_stats == (("active_skill_damage_+%_final", 6),)  # 333 x 20 / 1000 = 6.66
    assert gl.trunc(-333, 20) == -6
    assert gl.resolve(SNAP, "Fireball", 10, quality=20, part=2).quality_stats == ()  # the stat belongs to the first stat set


def test_the_alternate_quality_needs_its_node():
    lv = gl.resolve(SNAP, "Fireball", 10, [("a", gl.ALT_QUALITY, 1)], quality=20)
    assert lv.quality_stats == (("active_skill_damage_+%_final", 6), (gl.RECOVERY, -10))


# ---------------------------------------------------------------- granted level and socketing

def test_a_granted_gem_follows_the_character_level():
    assert [gl.granted_level(SNAP, "Fireball", n) for n in (1, 8, 11, 12, 90)] == [1, 2, 2, 3, 20]
    need = {int(k): v for k, v in SNAP["requirements"][SNAP["gems"]["Despair"]["exp_type"]].items()}
    own = SNAP["gems"]["Despair"]["min_level_req"]
    at_own = max(k for k, v in need.items() if v <= own)
    assert gl.granted_level(SNAP, "Despair", 1) == gl.granted_level(SNAP, "Despair", own) == at_own  # the level for the gem's own requirement


def test_lineage_supports_are_limited():
    skills = [("Fireball", [("SupAll", 1)]), ("Slam", [("SupAll", 1)])]
    assert gl.socketing(SNAP, skills, [], 90) == ["SupAll: 2 copies of a lineage support, the limit is 1"]
    assert gl.socketing(SNAP, skills, [("a", gl.LINEAGE, 1)], 90) == []
    assert "6 support positions" in gl.socketing(SNAP, [("Slam", [(f"Sup{i}", 1) for i in range(7)])], [], 90)[0]


def test_two_supports_of_one_family_are_refused():
    snap = {"gems": {"A": {"family": ["Area"]}, "B": {"family": ["Area", "Seal"]}, "C": {"family": []}}}
    assert gl.socketing(snap, [("Slam", [("A", 1), ("C", 1), ("B", 1)])], [], 90) == ["Slam: A and B are both of the support family Area"]
    assert gl.socketing(snap, [("Slam", [("C", 1), ("C", 1)])], [], 90) == ["Slam: C is listed twice"]
    assert gl.socketing(snap, [("Slam", [("A", 1)]), ("Fireball", [("B", 1)])], [], 90) == []


def test_single_copy_and_runeforged_supports_have_a_limit_over_the_character():
    gems = {"One": {"single": True}, "R1": {"runeforged": True}, "R2": {"runeforged": True}, "RL": {"runeforged": True, "lineage": True}}
    snap = {"gems": gems, "runeforged_limits": [[1, 1], [17, 2]]}
    both = [("Slam", [("One", 1)]), ("Fireball", [("One", 1)])]
    assert gl.socketing(snap, both, [("a", gl.LINEAGE, 5)], 90) == ["One: 2 copies of a single-copy support, the limit is 1"]
    runes = [("Slam", [("R1", 1), ("R2", 1), ("RL", 1)])]
    assert gl.socketing(snap, runes, [], 16) == ["2 runeforged supports, the limit at level 16 is 1"]
    assert gl.socketing(snap, runes, [], 17) == []


def test_the_snapshot_holds_the_support_limits():
    gems = SNAP["gems"]
    assert [e for e, g in gems.items() if g.get("runeforged")] == ["SupFire"]
    assert SNAP["runeforged_limits"] == [[1, 1], [17, 2]]
    t = tables()
    t["SupportGems"][0][catalog.SINGLE_COLUMN] = True
    assert [e for e, g in catalog.build(t)["gems"].items() if g.get("single")] == [e for e, g in gems.items() if g.get("lineage")]


# ---------------------------------------------------------------- the score

class Fake:
    """What `score_gems` asks of a scorer: dps is the skill level times the supports it was given."""

    gems, rule, threshold, deployables, granted = SNAP, "r", F(0), None, None
    replay = SimpleNamespace(skill_tags=lambda e: {"Slam": {"Melee"}, "Fireball": {"Fire", "Spell"}, "Nope": set()}.get(e, set()))
    _count_consumed = staticmethod(cs.ClientScorer._count_consumed)

    def __init__(self, raw=()):
        self.raw, self.seen = list(raw), []

    def raw_stats(self, build):
        return self.raw

    def _score(self, build, enemy):
        self.seen.append(build)
        applied = () if build.level_final else (("n", "x", "Damage", 1),)
        return cs.Score("scored", (), True, F(build.skill_level), rate=F(1), applied=applied,
                        unapplied=tuple((s, st, "SkillLevel", v) for s, st, v in self.raw))


BUILD = cs.Build("Witch", 90, "Fireball", 10)


def run(raw=(), inputs=None, **kw):
    sc = Fake(raw)
    return sc, gem_score.score_gems(sc, replace(BUILD, **kw), None, inputs)


def test_score_runs_the_build_at_the_resolved_levels():
    raw = [("n", gl.ALL, 2), ("n", "curse_all", 1)]
    sc, out = run(raw, supports=(("SupFire", 1), ("SupCopy", 1)), buffs=(BuffSkill("Despair", 5),))
    assert out.status == "scored" and out.dps == 13 and out.community.dps == 10
    last = sc.seen[-1]
    assert last.level_final and last.supports == (("SupCopy", 13),)  # the level support is read, not handed on
    assert last.buffs[0].level == 8
    assert out.consumed == (("n", gl.ALL, 2), ("n", "curse_all", 1), ("support:SupFire", "supported_fire_skill_gem_level_+", 1))
    assert out.gems["main"]["level"] == 13 and out.digest == run(raw, supports=(("SupFire", 1), ("SupCopy", 1)),
                                                                buffs=(BuffSkill("Despair", 5),))[1].digest


def test_a_stat_that_reaches_no_gem_is_skipped():
    _, out = run([("n", "curse_all", 1), ("n", gl.QUALITY, 5)])
    assert out.consumed == (("n", gl.QUALITY, 5),) and out.skipped == (("n", "curse_all", 1, "reaches no gem of the build"),)
    assert gem_score.score_gems(Fake([("n", gl.QUALITY, 5)]), replace(BUILD, skill="Slam"), None).skipped[0][3].startswith("no quality stat")


def test_quality_reaches_the_hit_rows():
    sc, out = run(inputs=gl.Inputs(quality=(("Fireball", 20),)))
    row, = sc.seen[-1].extra_rows
    assert (row["name"], row["kind"], row["value"]) == ("Damage", "MORE", 6) and out.gems["main"]["quality"] == 20


def test_an_explosion_uses_the_gem_that_carries_it():
    _, out = run([("n", gl.ALL, 1)], skill="Boom")
    assert out.gems["main"]["effect"] == "Slam" and out.dps == 11


def test_refusals():
    two = dict(supports=(("SupAll", 1),), buffs=(BuffSkill("Despair", 5, supports=(("SupAll", 1),)),))
    assert "lineage" in run(**two)[1].reasons[0]
    ok = run([("n", gl.LINEAGE, 1)], **two)[1]
    assert ok.status == "scored" and ("n", gl.LINEAGE, 1) in ok.consumed
    assert "no gem in the client" in run(skill="Nope")[1].reasons[0]
    assert run(skill="Slam", supports=(("SupFire", 1),))[1].reasons == ("gems: SupFire cannot support Slam",)
    assert "granted skills snapshot" in run(inputs=gl.Inputs(granted="node/1"))[1].reasons[0]
    sc = Fake()
    sc.gems = None
    assert gem_score.score_gems(sc, BUILD, None).status == "refused"


def test_a_grant_gives_the_level():
    sc = Fake([("n", gl.ALL, 1)])
    sc.granted = {"grants": [{"source": s, "level": lv, "effects": [{"effect_id": "Fireball", "role": "primary"}]}
                             for s, lv in (("node/5", None), ("mod/M", None), ("mod/L", 7))]}
    item = {"slot": "Ring 1", "base_id": "b", "mods": [{"mod_id": "M"}, {"mod_id": "L"}]}
    build = replace(BUILD, level=12, skill_level=1, nodes=(5,), items=(item,))

    def score(**kw):
        return gem_score.score_gems(sc, build, None, gl.Inputs(**kw))
    assert score(granted="node/5").dps == 4  # level 3 at character level 12, and +1
    assert score(granted="mod/L").dps == 8 and score(granted="mod/M", granted_level=2).dps == 3
    assert "states no level" in score(granted="mod/M").reasons[0]
    assert "no stated level" in score(granted="node/5", granted_level=3).reasons[0]
    assert "not in the build" in gem_score.score_gems(sc, replace(build, nodes=()), None, gl.Inputs(granted="node/5")).reasons[0]


def test_round_three_adds_nothing_to_a_final_level(monkeypatch):
    monkeypatch.setattr(damage_replay.modifiers, "collect", lambda *a, **k: SimpleNamespace(rows=()))
    monkeypatch.setattr(damage_replay.round3_module, "take", lambda *a, **k: SimpleNamespace(level=2))
    engine = object.__new__(damage_replay.DamageReplay)
    engine.__dict__.update(_round3=True, _v4=True, _tags={"Fireball": frozenset()}, _passives={}, _gear={}, _weapon_rows={}, _jewels=None,
                           _keystones=None)
    monkeypatch.setattr(damage_replay.modifiers, "options_of", lambda *a, **k: {})
    req = damage_replay.HitRequest(0, "Fireball", 14, "t", nodes=(1,))
    assert engine._releveled(req).level == 16
    assert engine._releveled(replace(req, level_final=True)).level == 14


def test_a_level_support_must_fit_the_skill():
    assert gl.misfits(SNAP, [("SupFire", 1), ("SupAlone", 1)], [{"Fire"}]) == []
    assert gl.misfits(SNAP, [("SupFire", 1), ("SupAlone", 1)], [{"SingleLevel"}]) == ["SupFire", "SupAlone"]
    assert gl.misfits(SNAP, [("SupFire", 1)], [{"Other"}, {"Fire"}]) == []  # one effect of the gem is enough
    assert gl.misfits(SNAP, [("SupFire", 1)], [set()]) == []


def test_coloured_supports_are_counted():
    fire, life = "maximum_fire_resistance_+%_if_at_least_5_red_supports_socketed", "maximum_life_+%_if_10_red_supports_socketed"
    damage = "skills_gain_damage_+%_per_sockted_or_adjacent_red_support_gem"
    raw = [("n", fire, 1), ("n", life, 5), ("n", damage, 5)]
    sup = (("SupFire", 1), ("SupMixed", 1))
    sc, out = run(raw, supports=sup, buffs=(BuffSkill("Despair", 5, supports=(("SupCopy", 1), ("SupMixed", 1))),),
                  inputs=gl.Inputs(other_supports=(("Red", 1),)))
    last = sc.seen[-1]
    assert last.conditions == {"if you have at least 5 Red Support Gems Socketed"}
    assert last.counts["per Connected Red Support Gem"] == 2 and last.counts["per Connected Blue Support Gem"] == 0
    assert ("n", fire, 1) in out.consumed and ("n", damage, 5) in out.consumed
    assert ("n", life, 5, "too few support gems of the colour") in out.skipped
    with pytest.raises(ValueError):
        gl.Inputs(other_supports=(("White", 1),))


def test_the_colour_words_are_the_ones_the_lexicon_gives():
    from pob2opt.catalog import client_stats
    from pob2opt.combat import modifiers
    assert all(modifiers.is_counted(w) for w, _ in gl.CONNECTED_STATS.values())
    assert not any(modifiers.is_counted(w) for w, _ in gl.COLOUR_STATS.values())
    stat = "maximum_life_+%_if_10_red_supports_socketed"
    words = gl.COLOUR_STATS[stat][0].replace("Support Gems", "[SupportGem|Support Gems]")
    text = {"stats": [stat], "variants": [{"conds": [[None, None, None]], "modes": [], "handlers": {}, "text": "{0}% increased Damage " + words}]}
    row, = client_stats.rows(stat, 1, "x", client_stats.derive(stat, {"IsLocal": False, "IsWeaponLocal": False, "Semantic": 1, "IsVirtual": False}, text, client_stats.lexicon(2)))
    assert row["requires"] == (gl.COLOUR_STATS[stat][0],)


def test_socketed_runes_and_cores_are_read(monkeypatch):
    found = {"rows": [{"source": "item:Helmet:socket0:core", "stat": gl.ALL, "value": 1}] * 2 + [
        {"source": "item:Helmet:mod", "stat": gl.ALL, "value": 9}],
        "refusals": [{"source": "item:Helmet:socket1:core", "stat": "curse_all", "value": 2, "reason": "open subject"},
                     {"source": "item:Helmet:socket1:core", "stat": gl.ALL, "value": 5, "reason": "effect 150% gives a fractional value"}]}
    seen = {}
    monkeypatch.setattr(gem_score.gear, "item_modifiers", lambda *a, bonded: seen.update(bonded=bonded) or found)
    sc = Fake([("passive:1", "gate", 1)])
    sc.gear = SimpleNamespace(socketables=SimpleNamespace(gate={"stat": "gate"}))
    sc.replay = SimpleNamespace(skill_tags=Fake.replay.skill_tags, _weapon_rows=[])
    build = replace(BUILD, items=({"slot": "Helmet", "base_id": "b", "mods": (), "soul_cores": ("core", "core")},))
    assert gem_score.socket_stats(sc, build) == [("item:Helmet:socket0:core", gl.ALL, 1), ("item:Helmet:socket1:core", "curse_all", 2)]
    assert seen == {"bonded": True} and gem_score.score_gems(sc, build, None).dps == 11
    assert gem_score.socket_stats(sc, BUILD) == []


def test_skill_slots_are_nine_and_up_to_three_more():
    snap = {"gems": {**{f"s{i}": {"type": "active"} for i in range(13)}, "m": {"type": "meta"}, "sup": {"type": "support"}}}
    ten, all13 = [f"s{i}" for i in range(10)], [f"s{i}" for i in range(13)]
    assert gl.slots(snap, ten, [])[0].startswith("10 skill gems, the build has 9 skill slots")
    assert gl.slots(snap, ten[:9] + ["sup"], []) == [] == gl.slots(snap, ten, [("n", gl.SLOTS, 1)])
    # a meta gem takes a slot and does not lift the limit; the skills declared inside it take none
    assert gl.slots(snap, [*all13, "m"], [])[0].startswith("14 skill gems")
    assert gl.slots(snap, [*ten, "m"], [], {"s0"}) and not gl.slots(snap, [*ten, "m"], [], {"s0", "s1"})
    assert gl.slots(snap, ten, [("n", gl.SLOTS, -2)]) and "12 skill slots" in gl.slots(snap, all13, [("n", gl.SLOTS, 9)])[0]


def test_more_speed_from_quality_reaches_the_hit():
    from pob2opt.combat import modifiers
    lv = gl.Level("A", 1, 1, 0, 0, 20, 20, quality_stats=(("active_skill_cast_speed_+%_final", 20),))
    rows, _, unread = gem_score.quality_rows(lv)
    got = modifiers.bucket(list(rows), {"Spell"}, False)
    assert got.speed_more == [20] and not got.unapplied and not unread


def test_the_place_of_a_skill_inside_a_meta_gem_is_checked():
    snap = {"gems": {**{f"s{i}": {"type": "active"} for i in range(7)}, "m": {"type": "meta"}}}
    skills = [(f"s{i}", ()) for i in range(7)] + [("m", (("x", 1),))]
    assert gl.misplaced(snap, skills, [(f"s{i}", "m") for i in range(5)]) == []
    assert "6 support positions" in gl.misplaced(snap, skills, [(f"s{i}", "m") for i in range(6)])[0]
    one = {"gems": {**snap["gems"], "m": {"type": "meta", "inside": 1}}}
    assert not gl.misplaced(one, skills, [("s0", "m")]) and gl.misplaced(one, skills, [("s0", "m"), ("s1", "m")]) == ["m: 2 skills, it takes 1"]
    assert gl.misplaced(snap, skills, [("s0", "s1")]) == ["s0 cannot sit in s1"]
    assert gl.misplaced(snap, skills, [("s9", "m")]) == ["s9 is not in the build"]
    assert gl.misplaced(snap, skills, [("s0", "m2")]) == ["m2 is not in the build"]
    with pytest.raises(ValueError):
        gl.Inputs(inside=(("s0", "m"), ("s0", "m2")))


def test_a_main_skill_named_again_as_a_reservation_or_a_buff_counts_once(monkeypatch):
    monkeypatch.setitem(SNAP["gems"]["SupFire"], "single", True)
    supports = (("SupFire", 1),)
    assert run(supports=supports, reservations=(Reserve("Fireball", 10, supports),))[1].dps == 11
    assert run(supports=supports, buffs=(BuffSkill("Fireball", 10, supports=supports),))[1].dps == 11
    refused = run(supports=supports, reservations=(Reserve("Despair", 5, supports),))[1]
    assert "2 copies of a single-copy support" in refused.reasons[0]


def test_a_support_listed_twice_refuses():
    assert run(supports=(("SupFire", 1),))[1].dps == 11
    for kw in ({"supports": (("SupFire", 1), ("SupFire", 1))}, {"buffs": (BuffSkill("Despair", 5, supports=(("SupMixed", 1), ("SupMixed", 1))),)}):
        assert "listed twice" in run(**kw)[1].reasons[0]
    with pytest.raises(ValueError, match="listed twice"):
        gl.resolve(SNAP, "Fireball", 10, (), (("SupFire", 1), ("SupFire", 1)))


def test_the_cap_is_the_lowest_of_the_gem_and_what_it_carries():
    assert catalog.cap_of({1, 2, 3, 5}, 2) == 3 and catalog.cap_of({1}, 1) == 1
    assert catalog.cap_of({1}, 20) == 19  # no level at the natural maximum
    assert {v["cap"] for v in SNAP["gems"].values() if v["type"] == "support"} == {1} and SNAP["gems"]["Meta"]["inside"] == 2
    changed = tables()
    changed["GrantedEffectsPerLevel"] = [r for r in changed["GrantedEffectsPerLevel"] if r["GrantedEffect"] != E["Boom"] or r["Level"] < 22]
    assert SNAP["gems"]["Slam"]["cap"] == 22 and catalog.build(changed)["gems"]["Slam"]["cap"] == 21


def test_a_level_that_already_holds_the_bonuses_refuses():
    from pob2opt.combat.granted import GrantedSkill
    skill = object.__new__(GrantedSkill)
    object.__setattr__(skill, "effect_id", "Fireball")
    object.__setattr__(skill, "level", 12)
    built = skill.scored_build(BUILD)
    assert built.skill_level == 12
    for build in (built, replace(BUILD, level_final=True)):
        assert "already holds" in gem_score.score_gems(Fake([("n", gl.ALL, 2)]), build, None).reasons[0]


def test_a_source_that_lists_several_skills_grants_the_named_one():
    def effects(*groups):
        return [{"effect_id": e, "role": "additional" if i else "primary"} for g in groups for i, e in enumerate(g)]
    sc = Fake()
    sc.granted = {"grants": [{"source": "base/b", "effects": effects(("Fireball", "Boom"), ("Despair",))},
                             {"source": "node/5", "effects": effects(("Slam",))}]}
    build = replace(BUILD, nodes=(5,), items=({"slot": "Amulet", "base_id": "b", "mods": ()},))

    def free(**kw):
        return gem_score._free(sc, build, gl.Inputs(**kw))
    assert free() == {"Slam"}  # nothing of the amulet is free while its skill is not named
    assert free(granted_effects=(("base/b", "Despair"),)) == {"Slam", "Despair"}
    assert free(granted="base/b") == {"Slam", "Fireball", "Boom"}  # the main skill names it
    for kw, why in (({"granted_effects": (("base/b", "Slam"),)}, "does not grant"), ({"granted_effects": (("base/c", "Slam"),)}, "not in the build"),
                    ({"granted": "base/b", "granted_effects": (("base/b", "Despair"),)}, "grants one skill")):
        with pytest.raises(ValueError, match=why):
            free(**kw)


def test_the_hit_request_keeps_the_final_level():
    """The damage over time score sends the same build through `_request`."""
    import sys
    from pathlib import Path
    sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
    import test_client_score as tcs
    engine, costs = tcs.attack_engine()
    scorer = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    for final in (False, True):
        assert scorer._request(replace(tcs.build(), level_final=final), tcs.profile(), {}).level_final is final
