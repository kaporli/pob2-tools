import copy
from fractions import Fraction

import pytest

from pob2opt.combat.damage_replay import DamageReplay, HitRequest
from pob2opt.combat.typed_hit import FollowUp
from pob2opt.combat.mitigation import Enemy
from pob2opt.domain.identity import content_hash
from damage_fixtures import make, spell, go, NULL_REQ

EF, CD = "SupportElementalFocusPlayer", "SupportControlledDestructionPlayer"
EF_STAT = "support_gem_elemental_damage_+%_final"
CD_STAT = "support_controlled_destruction_spell_damage_+%_final"
SUPPORTS = [{"effect_id": EF, "level": 1, "stat_id": EF_STAT, "percent": 25},
            {"effect_id": CD, "level": 1, "stat_id": CD_STAT, "percent": 30}]
BOTH = ((EF, 1), (CD, 1))


def typed(attack=False, offset=0, prohibited=False, mut=None, **level):
    def conv(d):
        d.update(schema="catalog.typed_damage/1", supports=copy.deepcopy(SUPPORTS), implicits=[],
                 offsets=[{"effect_id": "fire", "level": 1, "level_row": 7,
                           "offset_ms": offset, "prohibited": prohibited}])
        if mut:
            mut(d)
    if attack:
        return make(mut=conv, **level)
    return make(("Spell",), NULL_REQ, mut=conv, **{"multiplier_bp": 10000, **level})


def req(**kw):
    return HitRequest(0, "fire", 1, "t", **kw)


def assert_atomic(out):
    assert out.status == "unsupported" and out.result is None and not out.hits


def kinds(out):
    return [r.kind for r in out.result.trace]


def test_schema_and_rule():
    out = go(typed(spell={"fire": [100, 100]}), None, [req()])
    assert out.status == "modeled" and out.rule == "typed-hit/1" and out.hits[0].breakdown


def test_stale_hash_raises():
    *rest, dmg, _ = typed(spell={"fire": [1, 1]})
    with pytest.raises(ValueError):
        DamageReplay(*rest, dmg, "0" * 64)
    dmg["offsets"][0]["offset_ms"] = 5
    with pytest.raises(ValueError):
        DamageReplay(*rest, dmg, content_hash(typed(spell={"fire": [1, 1]})[-2]))


@pytest.mark.parametrize("mut", [
    lambda d: d["offsets"][0].update(offset_ms=True),
    lambda d: d["offsets"][0].update(prohibited=1),
    lambda d: d["offsets"][0].update(level_row=99),
    lambda d: d.update(offsets=[]),
    lambda d: d["implicits"].append({"mod_row": 5}),
])
def test_bad_metadata_raises(mut):
    with pytest.raises(ValueError):
        DamageReplay(*typed(spell={"fire": [1, 1]}, mut=mut))


def test_prohibited_support_refused_but_plain_hit_ok():
    args = typed(prohibited=True, spell={"fire": [100, 100]})
    assert_atomic(go(args, None, [req(supports=((EF, 1),))]))
    assert go(args, None, [req()]).status == "modeled"


def test_unknown_support_refused():
    assert_atomic(go(typed(spell={"fire": [100, 100]}), None, [req(supports=(("Nope", 1),))]))


def test_weapon_class_veto():
    wrong = lambda d: d["weapons"][0].update(class_row=6, class_id="Staff")
    assert_atomic(go(typed(attack=True, mut=wrong)))
    assert_atomic(go(typed(attack=True), None))


def test_odd_half_conversion_floors_each_component():
    def mut(d):
        d["weapons"][0].update(damage_min=11, damage_max=21, implicit_rows=[0])
        d["implicits"].append({"mod_row": 0, "granted": False, "stats": [
            {"stat_id": "local_weapon_implicit_hidden_%_base_damage_is_lightning", "min": 50, "max": 50}]})
    out = go(typed(attack=True, multiplier_bp=10000, mut=mut), reqs=[req()])
    ranges = {k: (lo, hi) for k, lo, hi in out.hits[0].breakdown.ranges}
    assert ranges == {"physical": (5, 10), "lightning": (5, 10)}
    assert out.hits[0].damage == 15


def test_two_supports_scale_separately():
    out = go(typed(spell={"fire": [100, 100], "physical": [100, 100]}), None, [req(supports=BOTH)])
    b = out.hits[0].breakdown
    assert dict(b.before) == {"fire": Fraction(325, 2), "physical": 130}
    assert out.hits[0].damage == 292
    assert b.modifiers == ((EF, 1, EF_STAT, 25), (CD, 1, CD_STAT, 30))


def test_multidamage_enemy_and_separate_explosion():
    enemy = Enemy(0, (("fire", 50),))
    boom = FollowUp("on_hit", "t", 0, "Boom", "fire", 40)
    out = go(typed(spell={"fire": [100, 100], "cold": [100, 100]}), None,
             [req(supports=((CD, 1),), enemy=enemy, followups=(boom,))])
    b = out.hits[0].breakdown
    assert dict(b.after) == {"fire": 65, "cold": 130}
    sec = b.secondary[0]
    assert (sec.kind, sec.damage, sec.source, sec.before_mitigation) == ("on_hit", 20, "Boom", 40)
    assert kinds(out) == ["cast", "impact", "on_hit"]
    assert out.result.trace[-1].owner == "Boom"


def test_contact_inherits_primary_supports():
    out = go(typed(spell={"fire": [100, 100]}), None,
             [req(supports=((EF, 1),), followups=(FollowUp("contact", "t"),))])
    sec = out.hits[0].breakdown.secondary[0]
    assert (sec.kind, sec.damage, sec.source, sec.before_mitigation) == ("contact", 125, "fire", 125)
    assert kinds(out) == ["cast", "impact", "contact"]


def test_trace_is_deterministic_with_pre_and_post_mitigation():
    args = typed(spell={"fire": [100, 100]})
    reqs = [req(enemy=Enemy(0, (("fire", 20),)), followups=(FollowUp("contact", "t"),))]
    a, b = go(args, None, reqs), go(args, None, reqs)
    assert a.result.trace == b.result.trace
    imp = a.result.trace[1]
    assert (imp.before_mitigation, imp.raw) == (100, 80)
    assert a.result.trace[2].before_mitigation == 100


@pytest.mark.parametrize("item", [
    FollowUp("chain", "t"),
    FollowUp("contact", "t", amount=5),
    FollowUp("contact", "t", source="x"),
    FollowUp("on_hit", "t", 0, "fire", "fire", 5),
    FollowUp("on_kill", "t", 0, "Boom", "fire", 0),
    FollowUp("on_hit", "missing", 0, "Boom", "fire", 5),
    FollowUp("contact", "t", -1),
])
def test_unknown_count_and_trigger_rejected(item):
    assert_atomic(go(typed(spell={"fire": [100, 100]}), None, [req(followups=(item,))]))


def test_followups_must_be_tuple():
    assert_atomic(go(typed(spell={"fire": [100, 100]}), None, [req(followups=[FollowUp("contact", "t")])]))


def test_legacy_snapshot_refuses_typed_requests():
    args = spell(spell={"fire": [100, 100]})
    assert go(args, None, [req()]).rule == "primary-base-hit/1"
    for kw in ({"supports": ((EF, 1),)}, {"enemy": Enemy(1)},
               {"followups": (FollowUp("contact", "t"),)}):
        assert_atomic(go(args, None, [req(**kw)]))


def _two(args, gap, speed):
    reqs = [req(speed_pct=speed), HitRequest(gap, "fire", 1, "t", speed_pct=speed)]
    return kinds(go(args, reqs=reqs))


@pytest.mark.parametrize("speed,gap", [(100, 650_000), (125, 520_000)])
def test_attack_offset_extends_weapon_time(speed, gap):
    args = typed(attack=True, offset=150)
    assert _two(args, gap, speed) == ["cast", "impact", "cast", "impact"]
    assert _two(args, gap - 1, speed) == ["cast", "skip", "impact"]


def test_fixed_attack_time_has_no_override():
    def fix(args):
        args = list(args)
        tim = args[2]
        tim["levels"][0]["attack_time_raw"] = 700
        tim["levels_sha256"] = content_hash(tim["levels"])
        args[3] = content_hash(tim)
        return tuple(args)
    ok = fix(typed(attack=True))
    reqs = [HitRequest(t, "fire", 1, "t") for t in (0, 1_000_000, 2_000_000)]
    out = go(ok, reqs=reqs)
    assert out.status == "modeled" and kinds(out).count("cast") == 3
    assert_atomic(go(fix(typed(attack=True, offset=150)), reqs=reqs[:2]))


def test_missing_implicit_catalog():
    with pytest.raises(ValueError, match="implicit catalog"):
        DamageReplay(*typed(attack=True, mut=lambda d: d.pop("implicits")))


def test_typed_no_support_neutral_matches_legacy():
    legacy = go(make())
    current = go(typed(attack=True))
    assert current.result.raw == legacy.result.raw
    assert current.timed.bindings == legacy.timed.bindings
    assert current.hits[0].breakdown.modifiers == ()


def test_explicit_unknown_plan_is_unsupported():
    assert_atomic(go(typed(attack=True), reqs=[req(followups=None)]))
