import sys
from decimal import Decimal
from fractions import Fraction as F
from pathlib import Path

import pytest

from pob2opt.catalog.typed_v3 import project_crit
from pob2opt.combat.damage_replay import DamageReplay, HitRequest, hit_chance
from pob2opt.combat.mitigation import Enemy
from pob2opt.combat.typed_hit import FollowUp
from pob2opt.domain.identity import content_hash
from damage_fixtures import go, part, sets

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

ATTACK_MEAN = F(45, 2)  # weapon 10..20 mean 15, skill multiplier 1.5


def crit_row(part_no=1, attack=None, spell=None, crit=None):
    return {"effect_id": "fire", "level": 1, "part": part_no, "attack_raw": attack, "spell_raw": spell, "crit_raw": crit}


def v3(*parts, attack=False, crit=None, extra=None, mut=None, **level):
    """typed_damage/3 snapshot. crit holds the part 1 row, extra the rows of later parts."""
    def conv(d):
        d["schema"] = "catalog.typed_damage/3"
        d["supports_catalog"] = "v2"
        d["crit"] = [crit or crit_row(attack=0, spell=0)] + list(extra or [])
        if mut:
            mut(d)
    return sets(*parts, attack=attack, mut=conv, **level)


def run(args, accuracy=None, enemy=Enemy(), part_no=1, attack=False):
    return go(args, "bow1" if attack else None,
              [HitRequest(0, "fire", 1, "t", part=part_no, accuracy=accuracy, enemy=enemy)])


def modeled(args, **kw):
    out = run(args, **kw)
    assert out.status == "modeled", out.gaps
    assert out.rule == "typed-hit/3"
    return out.hits[0]


def weight(c, mult=2):
    return 1 - c + c * mult


@pytest.mark.parametrize("accuracy,evasion,want", [
    (-1, 0, 5), (-500, 1000, 5), (0, 100, 5), (1, 10000, 5),       # floor
    (1000, 0, 100), (100, 0, 100), (400, 100, 100),                # cap (raw 125 and 104)
    (100, 1000, 31),                                               # 31.25 rounds down
    (3, 10, 63),                                                   # 62.5 rounds up
    (100, 100, 96),                                                # 96.15
])
def test_hit_chance(accuracy, evasion, want):
    assert hit_chance(accuracy, evasion) == want


def test_hit_chance_undefined_without_accuracy_and_evasion():
    with pytest.raises(ValueError, match="undefined"):
        hit_chance(0, 0)
    out = run(v3(attack=True), accuracy=0, attack=True)
    assert out.status == "unsupported" and "undefined" in out.gaps[0]


def test_spell_always_hits_and_needs_no_accuracy():
    args = v3(spell={"fire": [10, 20]})
    h = modeled(args, enemy=Enemy(evasion=10**9))
    assert (h.breakdown.hit_pct, h.breakdown.crit_pct) == (100, 0) and h.damage == 15
    assert modeled(args, accuracy=-5, enemy=Enemy(evasion=10**9)).breakdown.hit_pct == 100


def test_attack_without_accuracy_refused():
    out = run(v3(attack=True), attack=True)
    assert out.status == "unsupported" and out.result is None and out.hits == ()
    assert "accuracy required" in out.gaps[0]


@pytest.mark.parametrize("bad", [True, 1.5, "10"])
def test_accuracy_must_be_exact_int(bad):
    out = run(v3(attack=True), accuracy=bad, attack=True)
    assert out.status == "unsupported" and "accuracy must be an int" in out.gaps[0]


@pytest.mark.parametrize("bad,exc", [(True, TypeError), (1.0, TypeError), (-1, ValueError)])
def test_enemy_evasion_validated(bad, exc):
    with pytest.raises(exc):
        Enemy(evasion=bad)


def test_attack_crit_from_weapon():
    h = modeled(v3(attack=True), accuracy=1000, attack=True)
    b = h.breakdown
    assert (b.hit_pct, b.base_crit_pct, b.crit_pct, b.crit_multiplier) == (100, 5, 5, 2)
    assert dict(b.before)["physical"] == ATTACK_MEAN * weight(F(1, 20))
    assert dict(b.after)["physical"] == ATTACK_MEAN * weight(F(1, 20))
    assert h.damage == 23


def test_attack_crit_from_skill_overrides_weapon():
    args = v3(attack=True, crit=crit_row(attack=1000, spell=0, crit=1000))
    b = modeled(args, accuracy=1000, attack=True).breakdown
    assert b.base_crit_pct == 10
    assert dict(b.before)["physical"] == ATTACK_MEAN * weight(F(1, 10))


def test_skill_crit_zero_column_falls_back_to_weapon():
    assert modeled(v3(attack=True), accuracy=1000, attack=True).breakdown.base_crit_pct == 5


def test_spell_crit_from_skill_data():
    args = v3(spell={"fire": [10, 20]}, crit=crit_row(attack=900, spell=900, crit=900))
    b = modeled(args).breakdown
    assert (b.base_crit_pct, b.crit_pct) == (9, 9)
    assert dict(b.after)["fire"] == 15 * weight(F(9, 100))


def test_spell_without_skill_crit_has_none():
    b = modeled(v3(spell={"fire": [10, 20]})).breakdown
    assert (b.base_crit_pct, b.crit_pct) == (0, 0)


def test_spell_crit_from_spell_column_when_attack_column_is_zero():
    args = v3(spell={"fire": [10, 20]}, crit=crit_row(attack=0, spell=900, crit=900))
    assert modeled(args).breakdown.base_crit_pct == 9


def test_differing_crit_columns_are_refused():
    args = v3(spell={"fire": [10, 20]}, crit=crit_row(attack=500, spell=700, crit=500))
    out = run(args)
    assert out.status == "unsupported" and "crit source ambiguous" in out.gaps[0]
    assert "PoB uses the attack column" in out.gaps[0]
    same = v3(spell={"fire": [10, 20]}, crit=crit_row(attack=700, spell=700, crit=700))
    assert modeled(same).breakdown.base_crit_pct == 7


def test_negative_set_offsets_load_but_negative_crit_raw_does_not():
    base = dict(spell={"fire": [10, 20]}, crit=crit_row(attack=500, spell=0, crit=500))
    ok = v3(part(2, spell={"fire": [10, 20]}, multiplier_bp=10000),
            extra=[crit_row(2, attack=-200, spell=0, crit=300)], **base)
    assert modeled(ok, part_no=2).breakdown.base_crit_pct == 3
    *rest, dmg, _ = v3(part(2, spell={"fire": [10, 20]}, multiplier_bp=10000),
                       extra=[crit_row(2, attack=-200, spell=0, crit=-300)], **base)
    with pytest.raises(ValueError):
        DamageReplay(*rest, dmg, content_hash(dmg))
    *rest, dmg, _ = v3(crit=crit_row(attack=-1, spell=0, crit=0), spell={"fire": [10, 20]})
    with pytest.raises(ValueError):
        DamageReplay(*rest, dmg, content_hash(dmg))


def test_crit_part_uses_its_own_entry():
    args = v3(part(2, spell={"fire": [10, 20]}, multiplier_bp=10000), spell={"fire": [10, 20]},
              crit=crit_row(attack=500, spell=0, crit=500),
              extra=[crit_row(2, attack=300, spell=0, crit=800)])
    assert modeled(args, part_no=1).breakdown.base_crit_pct == 5
    assert modeled(args, part_no=2).breakdown.base_crit_pct == 8


def test_expected_value_with_crit_confirmation():
    # accuracy 3 vs evasion 10 gives 63%. The crit needs a second hit roll: 5% x 0.63.
    h = modeled(v3(attack=True), accuracy=3, enemy=Enemy(evasion=10), attack=True)
    b = h.breakdown
    c = F(5, 100) * F(63, 100)
    assert (b.hit_pct, b.crit_pct) == (63, c * 100)
    assert dict(b.after)["physical"] == F(63, 100) * ATTACK_MEAN * weight(c)
    assert h.damage == int(F(63, 100) * ATTACK_MEAN * weight(c))


def test_crit_chance_capped_at_100():
    args = v3(attack=True, crit=crit_row(attack=25000, spell=0, crit=25000))
    b = modeled(args, accuracy=1000, attack=True).breakdown
    assert (b.base_crit_pct, b.crit_pct) == (100, 100)
    assert dict(b.after)["physical"] == ATTACK_MEAN * 2


def test_crit_and_normal_hits_are_mitigated_separately():
    h = modeled(v3(attack=True), accuracy=1000, enemy=Enemy(armour=100), attack=True)

    def kept(m):
        return m * (1 - min(F(3, 4), F(100) / (100 + 10 * m)))
    c = F(1, 20)
    assert dict(h.breakdown.after)["physical"] == (1 - c) * kept(ATTACK_MEAN) + c * kept(2 * ATTACK_MEAN)
    assert dict(h.breakdown.before)["physical"] == ATTACK_MEAN * weight(c)


def test_typed2_snapshot_unchanged_and_refuses_new_inputs():
    args = sets(attack=True)
    h = go(args, "bow1", [HitRequest(0, "fire", 1, "t")])
    assert h.rule == "typed-hit/2" and h.hits[0].damage == 22
    assert (h.hits[0].breakdown.hit_pct, h.hits[0].breakdown.crit_pct) == (100, 0)
    for kw, reason in (({"accuracy": 100}, "accuracy requires"), ({"enemy": Enemy(evasion=5)}, "evasion requires")):
        out = go(args, "bow1", [HitRequest(0, "fire", 1, "t", **kw)])
        assert out.status == "unsupported" and reason in out.gaps[0]


def test_stale_hash_and_bad_rows_refused():
    *rest, dmg, _ = v3(attack=True)
    with pytest.raises(ValueError):
        DamageReplay(*rest, dmg, "0" * 64)
    dmg["crit"][0]["crit_raw"] = 1
    with pytest.raises(ValueError):
        DamageReplay(*rest, dmg, content_hash(v3(attack=True)[-2]))
    for mut in (lambda d: d.update(supports_catalog="v3"), lambda d: d.update(crit=[]),
                lambda d: d["crit"][0].update(crit_raw=True), lambda d: d["crit"][0].update(crit_raw=-1)):
        *rest, dmg, _ = v3(attack=True, mut=mut)
        with pytest.raises(ValueError):
            DamageReplay(*rest, dmg, content_hash(dmg))


def support(eid, *mods, allowed=(), excluded=(), level=1):
    need = {"support_melee_physical_damage_+%_final": ["Melee"]}
    required = sorted({t for stat, _, _ in mods for t in need.get(stat, [])})
    return {"effect_id": eid, "level": level, "effect_row": 1, "level_row": 1, "stat_level_row": 1,
            "required": required, "allowed": list(allowed), "excluded": list(excluded), "added": [],
            "mods": [{"stat": st, "kind": k, "value": v} for st, k, v in mods], "neutral": [], "ignored": []}


FOCUS = support("SupA", ("support_gem_elemental_damage_+%_final", "MORE", 30))
INC = support("SupB", ("damage_+%", "INC", 40), ("support_auto_shotgun_damage_+%_final", "MORE", -10))


def with_supports(*entries, **kw):
    return v3(spell={"fire": [10, 20]}, mut=lambda d: d.update(supports=list(entries)), **kw)


def hit_with(args, *keys, **kw):
    out = go(args, None, [HitRequest(0, "fire", 1, "t", supports=keys, **kw)])
    return out


def test_v2_supports_apply_inc_once_and_each_more_and_trace_every_mod():
    args = with_supports(FOCUS, INC)
    out = hit_with(args, ("SupA", 1), ("SupB", 1))
    assert out.status == "modeled", out.gaps
    b = out.hits[0].breakdown
    assert dict(b.after)["fire"] == 15 * F(140, 100) * F(130, 100) * F(90, 100)
    assert b.modifiers == (("SupA", 1, "support_gem_elemental_damage_+%_final", "MORE", 30),
                           ("SupB", 1, "damage_+%", "INC", 40),
                           ("SupB", 1, "support_auto_shotgun_damage_+%_final", "MORE", -10))
    single = hit_with(args, ("SupA", 1)).hits[0].breakdown
    assert dict(single.after)["fire"] == 15 * F(130, 100) and len(single.modifiers) == 1


@pytest.mark.parametrize("entry,reason", [
    (support("SupA", ("support_gem_elemental_damage_+%_final", "MORE", 30), allowed=("Attack",)), "does not support"),
    (support("SupA", ("support_gem_elemental_damage_+%_final", "MORE", 30), excluded=("Spell",)), "does not support"),
    (support("SupA", ("support_melee_physical_damage_+%_final", "MORE", 30), allowed=("Spell",)), "requires"),
])
def test_v2_eligibility_uses_active_skill_types(entry, reason):
    out = hit_with(with_supports(entry), ("SupA", 1))
    assert out.status == "unsupported" and reason in out.gaps[0]
    ok = support("SupA", ("support_gem_elemental_damage_+%_final", "MORE", 30), allowed=("Spell",), excluded=("Attack",))
    assert hit_with(with_supports(ok), ("SupA", 1)).status == "modeled"


def test_v2_supports_scale_primary_and_contacts_but_not_explosions():
    plan = (FollowUp("contact", "t"), FollowUp("on_hit", "t", source="other", damage_type="fire", amount=10))
    out = hit_with(with_supports(FOCUS), ("SupA", 1), followups=plan)
    assert out.status == "modeled", out.gaps
    contact, boom = out.hits[0].breakdown.secondary
    assert out.hits[0].damage == 19 and contact.damage == 19  # 15 x 1.3 floored
    assert (boom.damage, boom.before_mitigation, boom.source) == (10, 10, "other")


def test_cannot_crit_support_zeroes_crit_and_is_traced():
    quiet = {**support("SupC", ("support_gem_elemental_damage_+%_final", "MORE", 30)), "cannot_crit": True,
             "implicit": ["global_cannot_crit"]}
    args = with_supports(quiet, FOCUS, crit=crit_row(attack=900, spell=900, crit=900))
    plain = hit_with(args, ("SupA", 1)).hits[0].breakdown
    assert plain.base_crit_pct == 9
    b = hit_with(args, ("SupC", 1)).hits[0].breakdown
    assert (b.base_crit_pct, b.crit_pct) == (0, 0)
    assert dict(b.after)["fire"] == 15 * F(130, 100)
    assert b.modifiers[-1] == ("SupC", 1, "global_cannot_crit", "FLAG", 1)
    both = hit_with(args, ("SupA", 1), ("SupC", 1)).hits[0].breakdown
    assert both.crit_pct == 0


def test_v2_catalog_accepted_with_v2_entries_and_unselected_supports_are_inert():
    args = with_supports(FOCUS)
    assert go(args, None, [HitRequest(0, "fire", 1, "t")]).hits[0].damage == 15


def raw_tables(base=0, spell=0, set_spell=0, set_attack=0):
    return {"GrantedEffectStatSetsPerLevel": [{"AttackCritChance": base, "SpellCritChance": spell},
                                              {"AttackCritChance": set_attack, "SpellCritChance": set_spell}]}


LEVELS = [{"effect_id": "fire", "level": 1, "stat_level_row": 0}]
PARTS = [{"effect_id": "fire", "level": 1, "part": 2, "stat_level_row": 1}]


@pytest.mark.parametrize("base,own,want", [
    (0, 0, [None, None]), (500, 0, [500, None]),       # a set without its own value sets no override
    (500, 300, [500, 800]), (0, 300, [None, 300]),
])
def test_project_crit_follows_skills_lua(base, own, want):
    rows = project_crit(raw_tables(base, set_attack=own), LEVELS, PARTS)
    assert [r["crit_raw"] for r in rows] == want
    assert [r["attack_raw"] for r in rows] == [base, own]


def test_project_crit_falls_back_to_spell_column():
    rows = project_crit(raw_tables(spell=700, set_spell=200), LEVELS, PARTS)
    assert [(r["spell_raw"], r["crit_raw"]) for r in rows] == [(700, 700), (200, 900)]
    # the attack column wins when nonzero
    rows = project_crit(raw_tables(base=500, spell=700, set_attack=100), LEVELS, PARTS)
    assert [r["crit_raw"] for r in rows] == [500, 600]


def test_project_crit_signed_set_offsets():
    rows = project_crit(raw_tables(spell=900, set_spell=-300), LEVELS, PARTS)
    assert [(r["spell_raw"], r["crit_raw"]) for r in rows] == [(900, 900), (-300, 600)]
    rows = project_crit(raw_tables(base=500, set_attack=-200), LEVELS, PARTS)
    assert [r["attack_raw"] for r in rows] == [500, -200] and rows[1]["crit_raw"] == 300
    with pytest.raises(ValueError):
        project_crit(raw_tables(base=-1), LEVELS, [])


def test_project_crit_missing_rows():
    empty = project_crit(raw_tables(), [{**LEVELS[0], "stat_level_row": None}], [])
    assert empty[0]["crit_raw"] is None and empty[0]["attack_raw"] is None


@pytest.mark.parametrize("bad", [True, -1, 1.5, None])
def test_project_crit_rejects_inexact_columns(bad):
    with pytest.raises(ValueError):
        project_crit(raw_tables(base=bad), LEVELS, [])


LUA = """	levels = {
		[1] = { critChance = 9, levelRequirement = 0, },
		[2] = { levelRequirement = 3, },
	},
	statSets = {
		[1] = {
			label = "Main",
			levels = {
				[1] = { baseMultiplier = 1.5, actorLevel = 1, },
			},
		},
		[2] = {
			label = "Burst",
			levels = {
				[1] = { critChance = 8.5, actorLevel = 1, },
				[2] = { actorLevel = 1, },
			},
		},
	}
"""


def test_audit_parses_exported_crit_chance():
    from check_typed_v3 import level_crits, set_crits
    assert level_crits(LUA) == {1: Decimal(9), 2: None}
    assert set_crits(LUA) == {1: {1: None}, 2: {1: Decimal("8.5"), 2: None}}


def test_audit_compares_crit_by_label():
    from check_typed_v3 import compare_crit
    texts = {"act_str": {("skills", "fire"): [LUA]}, "act_int": {}, "act_dex": {}}
    snap = {"parts": [{"effect_id": "fire", "level": 1, "part": 2, "label": "Burst", "status": "ok"}],
            "crit": [crit_row(1, crit=900), crit_row(2, crit=850)]}
    c = compare_crit(texts, snap)
    assert (c["comparable"], c["mismatched"]) == (2, 0)
    snap["crit"] = [crit_row(1, crit=None), crit_row(2, crit=800)]
    assert compare_crit(texts, snap)["mismatched"] == 2


def test_audit_expected_value_from_raw_rows():
    from check_typed_v3 import expected_hit
    tables = {"Stats": [{"Id": "spell_minimum_base_fire_damage"}, {"Id": "spell_maximum_base_fire_damage"}]}
    row = {"FloatStats": [0, 1], "BaseResolvedValues": [10, 20], "BaseMultiplier": 0,
           "AttackCritChance": 900, "SpellCritChance": 900}
    hit, crit, mean, damage = expected_hit(tables, [row], 1, None, False, 0)
    assert (hit, crit, mean) == (100, 9, 15)
    assert damage == 15 * F(3, 4) * weight(F(9, 100))  # 25% fire resistance
    assert expected_hit(tables, [{**row, "AttackCritChance": 500}], 1, None, False, 0) == "crit source ambiguous"
    assert expected_hit(tables, [{**row, "AttackCritChance": 0}], 1, None, False, 0)[1] == 9
    two = [{**row, "AttackCritChance": 0, "SpellCritChance": 900}, {**row, "AttackCritChance": 0, "SpellCritChance": -300}]
    assert expected_hit(tables, two, 2, None, False, 0)[1] == 6


def test_audit_mitigates_crit_and_normal_hits_apart_for_attacks():
    from check_typed_v3 import expected_hit
    row = {"FloatStats": [], "BaseResolvedValues": [], "BaseMultiplier": 5000,
           "AttackCritChance": 0, "SpellCritChance": 0}
    hit, crit, mean, damage = expected_hit({"Stats": []}, [row], 1, {"physical": (10, 20)}, True, 500)
    assert (hit, crit, mean) == (88, 5, ATTACK_MEAN)

    def kept(m):
        return m * (1 - min(F(3, 4), F(300) / (300 + 10 * m)))
    c = F(5, 100) * F(88, 100)
    assert damage == F(88, 100) * ((1 - c) * kept(ATTACK_MEAN) + c * kept(2 * ATTACK_MEAN))


def test_low_hit_chance_keeps_a_valid_hit():
    # mean 15 at 5% hit chance is 0.75 and floors to 0, but the base hit is positive
    args = v3(attack=True)
    out = run(args, accuracy=1, enemy=Enemy(evasion=10**6), attack=True)
    assert out.status == "modeled", out.gaps
    b = out.hits[0].breakdown
    assert b.hit_pct == 5 and out.hits[0].damage == 1  # 22.5 * 0.05 * 1.0025 = 1.13
    tiny = run(v3(attack=True, mut=lambda d: d["weapons"][0].update(damage_min=1, damage_max=1)),
               accuracy=1, enemy=Enemy(evasion=10**6), attack=True)
    assert tiny.status == "modeled" and tiny.hits[0].damage == 0
    empty = v3(spell={})
    assert run(empty).status == "unsupported"


def test_audit_support_eligibility_and_scaling_are_independent_of_the_catalog():
    from check_typed_v3 import eligible, invalid, scale_means, support_sets
    e = support("A", ("support_gem_elemental_damage_+%_final", "MORE", 30), allowed=("Hit", "Spell", "AND"), excluded=("Minion",))
    assert eligible(e, {"Hit", "Spell"}) and not eligible(e, {"Hit"}) and not eligible(e, {"Hit", "Spell", "Minion"})
    assert eligible({**e, "allowed": [], "excluded": []}, {"Attack"})
    assert not eligible(support("B", ("support_melee_physical_damage_+%_final", "MORE", 10)), {"Attack"})
    means = {"physical": F(10), "fire": F(10)}
    out = scale_means(means, [{"stat": "damage_+%", "kind": "INC", "value": 40},
                              {"stat": "support_gem_elemental_damage_+%_final", "kind": "MORE", "value": 30},
                              {"stat": "support_x_damage_+%_final", "kind": "MORE", "value": -10}])
    assert out == {"physical": 10 * F(140, 100) * F(90, 100), "fire": 10 * F(140, 100) * F(130, 100) * F(90, 100)}
    assert invalid([{"kind": "MORE", "value": -100}]) and not invalid([{"kind": "MORE", "value": -50}])
    a, b = support("A"), support("B")
    assert support_sets([a, b], set()) == [(a,), (b,), (a, b)]
    clash = ({**a, "added": ["Cold"]}, {**b, "allowed": ["Cold"]})
    assert support_sets(list(clash), {"Cold"}) == [(clash[0],), (clash[1],)]


SUP_LUA = """	statSets = {
		[1] = {
			constantStats = {
				{ "support_gem_elemental_damage_+%_final", 30 },
			},
			stats = {
				"damage_+%",
			},
			levels = {
				[1] = { 40, actorLevel = 1, },
			},
		},
	}
"""


def test_support_parity_reads_constants_and_level_values_from_each_support_file():
    from compare_typed_exports import SUPPORT_FILES, _counts, _supports
    assert set(SUPPORT_FILES) == {"sup_int", "sup_str", "sup_dex"}
    texts = {"sup_int": {}, "sup_str": {}, "sup_dex": {("skills", "SupA"): [SUP_LUA]}}
    ok = support("SupA", ("support_gem_elemental_damage_+%_final", "MORE", 30), ("damage_+%", "INC", 40))
    bad = support("SupA", ("support_gem_elemental_damage_+%_final", "MORE", 31))
    gone = support("SupA", ("support_gem_elemental_damage_+%_final", "MORE", 30), ("damage_+%", "INC", 40), level=2)
    out = {"supports": _counts()}
    _supports(texts, [ok, bad, gone, support("Other")], out)
    assert out["supports"] == {"comparable": 2, "missing": 2, "ambiguous": 0, "mismatched": 1}
