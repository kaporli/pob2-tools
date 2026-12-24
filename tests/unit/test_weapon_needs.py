"""Which weapon an attack needs and hits with (#391, standard mode): the snapshot, the rule per hand, the shield and the score. Synthetic rows only; the
client run is in docs/evidence/WEAPON-NEEDS/README.md."""
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_open_skills as opens  # noqa: E402
from damage_fixtures import part as stat_set  # noqa: E402
from hit4_fixtures import wear  # noqa: E402
from test_armour_bases import snapshot as shields  # noqa: E402
from test_client_score import bare, build  # noqa: E402

from pob2opt.catalog import armour_bases, weapon_needs as catalog  # noqa: E402
from pob2opt.combat import damage_replay, modifiers, weapon_needs as wn  # noqa: E402
from pob2opt.combat.triggers import TRIGGERED_WORDS  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import modes, refusals, weapon_score  # noqa: E402
import skill_numbers  # noqa: E402
import test_triggered_skills as released  # noqa: E402

LOW, HIGH = "{}_hand_weapon_minimum_{}_damage", "{}_hand_weapon_maximum_{}_damage"
TEMPLATE = "Stats\n{\n\tunarmed_base_critical_strike_chance = 500\n}\n"
PER = "off_hand_{}_added_{}_damage_per_{}_shield_{}"
RANGER = {"unarmed_min": 2, "unarmed_max": 5, "unarmed_speed": 606}
ATTACK = frozenset({"Attack"})


# ---------------------------------------------------------------- the snapshot

def tables(*sets, bases=()):
    """The client rows of one skill. sets: ({stat: constant}, {stat: {level: value}}, ignored stats) per stat set. bases: (id, name, class)."""
    stats = sorted({s for const, levels, ignored in sets for s in (*const, *levels, *ignored)})
    at = stats.index
    kinds = sorted({k for *_, k in bases})
    return {"Stats": [{"Id": s} for s in stats],
            "GemEffects": [{"GrantedEffect": 0, "AdditionalGrantedEffects": []}],
            "ItemClasses": [{"Id": k} for k in kinds], "BaseItemTypes": [{"Id": i, "Name": n, "ItemClass": kinds.index(k)} for i, n, k in bases],
            "GrantedEffects": [{"Id": "Throw", "IsSupport": False, "StatSet": 0, "AdditionalStatSets": list(range(1, len(sets)))}],
            "GrantedEffectStatSets": [{"ImplicitStats": [], "ConstantStats": [at(s) for s in c], "ConstantStatsValues": list(c.values()),
                                       "IgnoredStats": [at(s) for s in g]} for c, _, g in sets],
            "GrantedEffectStatSetsPerLevel": [{"StatSet": n, "GemLevel": lv, "FloatStats": [at(s)], "BaseResolvedValues": [v], "AdditionalStats": [],
                                               "AdditionalStatsValues": []} for n, (_, levels, _) in enumerate(sets) for s, row in levels.items() for lv, v in row.items()]}


FLASK = ({"main_hand_base_weapon_attack_duration_ms": 714, "main_hand_weapon_critical_strike_chance": 900, "replace_main_hand_unarmed_attack_stats_with_nothing_type": 1},
         {LOW.format("main", "physical"): {1: 10, 2: 20}, HIGH.format("main", "physical"): {1: 30, 2: 40}}, ())


def test_the_snapshot_holds_the_range_time_and_crit_a_skill_brings():
    got = catalog.project(tables(FLASK, bases=(("w1", "Stick", "Wand"), ("b1", "Bow", "Bow"))), TEMPLATE)
    assert got["unarmed_crit_raw"] == 500 and got["casters"] == {"Stick": "Wand", "w1": "Wand"}
    assert got["skills"] == {"Throw": {"1": {
        "attack_ms": {"main": 714}, "crit_raw": {"main": 900}, "replaces": ["main"],
        "ranges": {"main": {"physical": [{"base": 0, "levels": {"1": 10, "2": 20}}, {"base": 0, "levels": {"1": 30, "2": 40}}]}}}}}


def test_a_later_stat_set_keeps_what_it_does_not_ignore():
    low, high = LOW.format("main", "physical"), HIGH.format("main", "physical")
    got = catalog.project(tables(FLASK, ({}, {}, ()), ({}, {}, (low, high))), TEMPLATE)["skills"]["Throw"]
    assert got["2"] == got["1"] and "ranges" not in got["3"] and got["3"]["attack_ms"] == {"main": 714}
    with pytest.raises(ValueError, match="beside the first stat set"):
        catalog.project(tables(FLASK, ({low: 5, high: 6}, {}, ())), TEMPLATE)
    own = catalog.project(tables(FLASK, ({low: 5, high: 6}, {}, (low, high))), TEMPLATE)["skills"]["Throw"]["2"]
    assert own["ranges"]["main"]["physical"] == [{"base": 5, "levels": {}}, {"base": 6, "levels": {}}]


def test_a_half_range_or_an_unclear_template_is_no_snapshot():
    with pytest.raises(ValueError, match="without its least or its most"):
        catalog.project(tables(({LOW.format("off", "fire"): 3}, {}, ())), TEMPLATE)
    for text in ("", TEMPLATE * 2):
        with pytest.raises(ValueError, match="critical"):
            catalog.project(tables(FLASK), text)
    with pytest.raises(ValueError, match="two classes"):
        catalog.project(tables(FLASK, bases=(("w1", "Stick", "Wand"), ("s1", "Stick", "Staff"))), TEMPLATE)


def test_only_the_pinned_snapshot_loads():
    snap = {"schema": catalog.SCHEMA, "sources": {}, **catalog.project(tables(FLASK), TEMPLATE)}
    assert catalog.load(snap, content_hash(snap))["unarmed_crit_raw"] == 500
    for bad, pin in ((snap, "0" * 64), ({**snap, "schema": "x"}, content_hash({**snap, "schema": "x"}))):
        with pytest.raises(ValueError, match="stale"):
            catalog.load(bad, pin)


# ---------------------------------------------------------------- the rule per hand

def needs(casters=None, **own):
    """`Needs` of the skill "fire" with one stat set."""
    return wn.Needs({"skills": {"fire": {"1": own}} if own else {}, "unarmed_crit_raw": 500, "casters": casters or {"wand1": "Wand"}})


def flat(low, high):
    return [{"base": low, "levels": {}}, {"base": high, "levels": {}}]


def hand(main="Unarmed", off=None, allowed=(), tags=ATTACK, slot=None, skill="fire", **own):
    return needs(**own).hand(skill, 1, tags, frozenset(allowed), wn.Hands(main, off), slot)


@pytest.mark.parametrize("main,off,ok", [("Unarmed", None, ("Weapon 1",)), ("Bow", None, ("Weapon 1",)), ("Talisman", None, ("Weapon 1",)),
                                         ("Dagger", "Claw", ("Weapon 1", "Weapon 2")), ("Dagger", "Buckler", ("Weapon 1",)), ("Wand", "Dagger", ("Weapon 2",)),
                                         ("Wand", None, None), ("Staff", None, None), ("Sceptre", "Buckler", None)])
def test_without_a_row_an_attack_weapon_or_an_empty_main_hand_will_do(main, off, ok):
    if ok:
        assert hand(main, off) == ok
    else:
        with pytest.raises(ValueError, match=f"incompatible weapon class: .* not {main}"):
            hand(main, off)


def test_a_row_is_judged_per_hand():
    shields = ("Buckler", "TowerShield")
    assert hand("Dagger", "Buckler", shields) == ("Weapon 2",) and hand("Unarmed", None, ("Unarmed", "Dagger")) == ("Weapon 1",)
    assert hand("Dagger", "Dagger", ("Dagger",)) == ("Weapon 1", "Weapon 2") and hand("Dagger", "Dagger", ("Dagger",), slot="Weapon 2") == ("Weapon 2",)
    for main, off, allowed in (("Dagger", None, shields), ("Dagger", None, ("Unarmed",)), ("Unarmed", None, ("Dagger",))):
        with pytest.raises(ValueError, match="incompatible weapon class: the skill needs"):
            hand(main, off, allowed)
    with pytest.raises(ValueError, match="only one can use the attack are not traced"):
        hand("Dagger", "Claw", ("Dagger",), slot="Weapon 2")


def test_what_lifts_or_narrows_the_need():
    assert hand("Wand", tags=ATTACK | {wn.USE_GLOBAL}) == hand("Wand", any_weapon=True) == ("Weapon 1",)
    with pytest.raises(ValueError, match="needs Dagger"):  # a row still counts
        hand("Wand", allowed=("Dagger",), tags=ATTACK | {wn.USE_GLOBAL})
    assert hand("Dagger", "Buckler", tags=ATTACK | {wn.OFF_NOT_WEAPON}) == ("Weapon 1",)
    with pytest.raises(ValueError, match="with a weapon in the off hand"):
        hand("Dagger", "Dagger", tags=ATTACK | {wn.OFF_NOT_WEAPON})
    with pytest.raises(ValueError, match="empty main hand"):
        hand("Dagger", skill="MeleeUnarmedPlayer")
    assert hand(skill="MeleeUnarmedPlayer") == ("Weapon 1",)
    with pytest.raises(ValueError, match="thrown axe"):
        hand("One Hand Axe", allowed=("Thrown One Hand Axe",))


def test_the_worn_items_give_the_hands():
    n, classes = needs(), {"bow1": "Bow", "d": "Dagger"}
    items = lambda **k: [{"slot": s.replace("_", " "), "base_id": b} for s, b in k.items()]  # noqa: E731
    assert n.hands(items(Ring_1="r"), classes) == wn.Hands("Unarmed", None)
    assert n.hands(items(Weapon_1="wand1", Weapon_2="d"), classes) == wn.Hands("Wand", "Dagger")
    assert n.hands(items(Weapon_1="odd", Weapon_2="odd"), classes) == wn.Hands("an unknown item", "another off-hand item")
    shield = {"class": "Buckler", "Armour": 1, "Evasion": 2}
    assert n.hands(items(Weapon_2="b"), classes, shield) == wn.Hands("Unarmed", "Buckler", shield)


def source(main="Unarmed", off=None, allowed=(), tags=ATTACK, shield=None, character=RANGER, level=1, stats=frozenset(), **own):
    return needs(**own).source("fire", level, 1, tags, frozenset(allowed), wn.Hands(main, off, shield), character, None, stats)


def test_an_empty_hand_has_the_damage_time_and_crit_of_the_class():
    assert source() == wn.Source("Weapon 1", (("physical", 2, 5),), 606_000, 500)
    assert source("Dagger") is None and source(allowed=("Unarmed",), tags=frozenset({"Spell"})) is None  # the worn weapon, or a spell
    with pytest.raises(ValueError, match="class"):
        source(character=None)
    with pytest.raises(ValueError, match="which hand hits"):
        source(off="Dagger")
    assert source(off="Dagger", allowed=("Unarmed",)) == source() and source(off="Buckler") == source()
    for stat in wn.EMPTY_HAND:
        with pytest.raises(ValueError, match="not modelled"):
            source(stats={stat})
        assert source("Dagger", stats={stat}) is None


def test_the_own_range_takes_the_place_of_the_unarmed_one():
    flask = {"ranges": {"main": {"fire": flat(10, 30), "cold": flat(0, 4)}}, "attack_ms": {"main": 714}, "crit_raw": {"main": 900}, "replaces": ["main"]}
    assert source(allowed=("Unarmed",), **flask) == wn.Source("Weapon 1", (("cold", 0, 4), ("fire", 10, 30)), 714_000, 900)
    with pytest.raises(ValueError, match="states no base damage"):
        source(allowed=("Unarmed",), replaces=["main"])
    with pytest.raises(ValueError, match="states no base damage"):
        source("Dagger", tags=ATTACK | {wn.NON_WEAPON})
    assert source("Dagger", tags=ATTACK | {wn.NON_WEAPON}, ranges={"main": {"fire": flat(1, 2)}}).base == (("fire", 1, 2),)  # not the dagger beside it
    levels = {"ranges": {"main": {"fire": [{"base": 1, "levels": {"1": 2}}, {"base": 1, "levels": {"1": 4}}]}}}
    assert source(**levels).base == (("fire", 3, 5),)
    with pytest.raises(ValueError, match="at level 2"):
        source(level=2, **levels)


SHIELDS = ("Buckler", "TowerShield")


def test_a_shield_adds_its_rating_per_step_each_term_cut_on_its_own():
    shield = lambda armour, evasion: {"class": "Buckler", "Armour": armour, "Evasion": evasion}  # noqa: E731
    hit = lambda s, main="Dagger", **own: source(main, "Buckler", SHIELDS, shield=s, **own)  # noqa: E731
    per = lambda rating, step, low, high, kind="physical": [kind, rating, step, *flat(low, high)]  # noqa: E731
    # 2 x 44 / 15 is 5.87, cut to 5; 2 x (44 // 15) would be 4.
    got = hit(shield(44, 0), ranges={"off": {"physical": flat(3, 7)}}, per_shield=[per("armour", 15, 2, 3)], replaces=["off"])
    assert got == wn.Source("Weapon 2", (("physical", 3 + 5, 7 + 8),), 0, None)  # and nothing of the dagger or of an empty hand
    # Each stat cuts its own term: 14 // 5 + 19 // 5 is 5, the sum of both ratings under one stat is 33 // 5 = 6.
    assert hit(shield(14, 19), per_shield=[per("armour", 5, 1, 1), per("evasion", 5, 1, 1)]).base == (("physical", 5, 5),)
    assert hit(shield(14, 19), per_shield=[per("armour_and_evasion", 5, 1, 1)]).base == (("physical", 6, 6),)
    assert hit(shield(10, 0), per_shield=[per("armour", 5, 1, 1), per("armour", 5, 2, 3, "fire")]).base == (("fire", 4, 6), ("physical", 2, 2))
    with pytest.raises(ValueError, match="deals no damage"):
        hit(shield(0, 90), per_shield=[per("armour", 5, 1, 1)])
    with pytest.raises(ValueError, match="needs the defences"):
        hit(None, per_shield=[per("armour", 5, 1, 1)])
    with pytest.raises(ValueError, match="no rule"):
        hit(shield(9, 9), per_shield=[per("armour", 5, 1, 1)], stats={wn.NO_PER_RATING})


def test_a_shield_skill_without_a_shield_or_without_a_base_has_no_source():
    with pytest.raises(ValueError, match="hits with a worn shield"):
        source("Dagger", allowed=("Dagger", "Buckler"), per_shield=[["physical", "armour", 5, *flat(1, 1)]])
    with pytest.raises(ValueError, match="states no base damage"):
        source("Wand", "Buckler", SHIELDS)
    with pytest.raises(ValueError, match="with Wand in the main hand"):
        source("Wand", allowed=("Wand",))


# ---------------------------------------------------------------- the score

def scorer(*allowed, own=None, tags=(), mode=True, parts=(), **kw):
    """The scorer of the open skills with another requirement row: none, or the classes given."""
    s = opens.opened(tags=tags, parts=parts, **kw)
    row = s.replay._reqs[("fire",)]
    row.update(requirement_id="Any Of These" if allowed else None, allowed=[{"wield_row": 0, "class_row": {"Bow": 5}.get(c, 90), "class_id": c, "two_slots": False} for c in allowed])
    hands = {"skills": {"fire": own} if own else {}, "unarmed_crit_raw": 500, "casters": {"wand1": "Wand"}}
    return modes.set_mode(s, hands=hands if mode else None)


def own_crit(s):
    """The stat set states its critical chance, as a hit without a weapon needs."""
    s.replay._crits["fire", 1, 1] = {**s.replay._crits["fire", 1, 1], "crit_raw": 0}
    return s


def run(s, *items, enemy=None, **kw):
    return s.score(build(items=items, **kw), enemy or bare())


BOW = wear("Weapon 1", "bow1")
OWN = {"1": {"ranges": {"main": {"physical": flat(10, 30)}}, "attack_ms": {"main": 1000}, "crit_raw": {"main": 0}, "replaces": ["main"]}}
OWN_HIT = F(3, 2) * 20  # the damage multiplier of the first stat set, and the mean of 10 and 30


def test_an_attack_without_a_row_hits_with_the_worn_weapon():
    got = run(scorer(), BOW)
    assert got.status == "scored" and (got.dps, got.rate, got.average_hit) == (opens.PLAIN.dps, opens.PLAIN.rate, opens.PLAIN.average_hit)
    assert not got.not_covered


def test_an_attack_with_an_empty_hand_takes_the_class_and_never_the_weapon():
    got, worn = run(scorer()), run(scorer(), BOW)
    assert got.status == "scored" and got.rate == F(10 ** 6, 606_000)
    # 2 to 5 at the same 5% critical chance, against 10 to 20 of the bow
    assert got.average_hit / worn.average_hit == F(2 + 5, 10 + 20)
    assert run(scorer("Unarmed", "Bow")).dps == got.dps and run(scorer("Unarmed", "Bow"), BOW).dps == worn.dps


def test_the_own_range_brings_its_time_and_crit():
    got, empty = run(scorer("Unarmed", own=OWN)), run(scorer("Unarmed"))
    assert got.rate == 1
    assert got.average_hit == OWN_HIT  # its critical chance is 0; the 2 to 5 of the class are not added
    assert empty.average_hit > F(3, 2) * F(7, 2)  # 5% critical chance of an empty hand


@pytest.mark.parametrize("allowed,items,why", [((), (wear("Weapon 1", "wand1"),), "not Wand"), (("Unarmed",), (BOW,), "needs Unarmed"), (("Dagger",), (), "needs Dagger")])
def test_a_wrong_weapon_is_not_possible_in_the_game(allowed, items, why):
    got = run(scorer(*allowed), *items)
    assert got.status == "refused" and why in " ".join(got.reasons) and {r["kind"] for r in got.refusals} == {refusals.NOT_POSSIBLE}


def test_the_listed_class_in_the_off_hand_hits_with_that_weapon():
    """Two weapons are never scored with the damage of the wrong one, nor called impossible when one of them may be used."""
    s = scorer("Dagger")
    row = {**s.replay._weapons[("bow1",)], "weapon_row": 1, "base_id": "d1", "class_id": "Dagger", "class_row": 90, "damage_min": 100, "damage_max": 200}
    s.replay._weapons, s.replay._weapon_rows = {**s.replay._weapons, ("d1",): row}, [*s.replay._weapon_rows, row]
    s.replay._two_slots = {**s.replay._two_slots, "Dagger": False}
    dagger = wear("Weapon 2", "d1")
    alone = run(s, dagger)
    assert alone.status == "scored" and alone.average_hit == 10 * run(scorer(), BOW).average_hit
    assert run(s, wear("Weapon 1", "wand1"), dagger).average_hit == alone.average_hit  # the Wand gives nothing
    for kw in ({}, {"hands": ("Weapon 1", "Weapon 2")}):
        got = run(s, BOW, dagger, **kw)
        assert got.status == "refused" and {r["kind"] for r in got.refusals} == {refusals.NOT_COVERED}, got.reasons
    s.replay._reqs[("fire",)]["requirement_id"] = "Dagger"  # a row the hit reads by itself
    got = run(s, BOW, dagger, hands=("Weapon 1", "Weapon 2"))
    assert got.status == "refused" and "not traced" in got.reasons[0] and {r["kind"] for r in got.refusals} == {refusals.NOT_COVERED}
    assert {r["kind"] for r in run(s, BOW).refusals} == {refusals.NOT_POSSIBLE}


def test_the_rule_takes_only_the_rows_no_older_rule_reads():
    o, row = scorer().open_skills, lambda name, *kinds: {"requirement_id": name, "allowed": [{"class_id": c} for c in kinds]}  # noqa: E731
    assert o.by_hand("fire", row(None), ATTACK) and o.by_hand("fire", row("Any Shield", "Buckler"), ATTACK) and o.by_hand("fire", row("Wand", "Wand"), frozenset())
    assert not o.by_hand("fire", row(None), frozenset({"Spell"}))  # a spell without a row asks for nothing
    assert not o.by_hand("fire", row("Dagger", "Dagger"), ATTACK) and not o.by_hand("fire", row("Odd", "Dagger", "Odd class"), ATTACK)
    assert not scorer(mode=False).open_skills.by_hand("fire", row(None), ATTACK)


def test_a_talisman_takes_no_skill_without_a_form(monkeypatch):
    s = scorer(weapon="Talisman")
    got = run(s, BOW)
    assert got.status == "refused" and "without a form" in got.reasons[0] and {r["kind"] for r in got.refusals} == {refusals.NOT_POSSIBLE}
    for tag in ("UsableWhileShapeshifted", "Persistent"):
        assert run(scorer(weapon="Talisman", tags=(tag,)), BOW).status == "scored", tag
    assert run(scorer(weapon="Talisman", tags=("Triggered",)), BOW, triggered_us=10 ** 6).status == "scored"  # a trigger is no use
    assert "form" not in " ".join(run(scorer(weapon="Talisman", tags=("Triggered",)), BOW).reasons)  # it is not used at all, and says that
    assert "states no base damage" in run(scorer(weapon="Talisman", tags=("NonWeaponAttack",)), BOW).reasons[0]  # with every weapon
    monkeypatch.setitem(s.open_skills.forms, "fire", "Bear")
    assert run(s, BOW).status == "scored" and run(scorer(), BOW).status == "scored"
    o = scorer().open_skills
    assert o.with_talisman("fire", 1, ATTACK, {"usable_with_talisman"}) and not o.with_talisman("fire", 1, ATTACK, {"base_strength"})
    monkeypatch.setattr(o, "stats", lambda skill, part: frozenset({"usable_while_shapeshifted"}))
    assert o.with_talisman("fire", 1, ATTACK)


def test_a_talisman_takes_no_spell_without_a_form(monkeypatch):
    def spell(*tags, form=None, mode=True, held=BOW, triggered_us=None, **kw):
        s = opens.opened(tags=("Spell", *tags), weapon="Talisman")
        s.replay._tags["fire"] = s.replay._tags["fire"] - {"Attack"}
        s.replay._reqs[("fire",)] = {"requirement_id": None, "allowed": []}
        timed = s.replay._timed
        timed._profiles = {"fire": (True, timed._profiles["fire"][1] - {"Attack", *tags})}
        timed._timing = {k: {**v, "cast_us": 10 ** 6} for k, v in timed._timing.items()}
        s.replay._levels["fire", 1] = {**s.replay._levels["fire", 1], "multiplier_bp": 10000, "spell": {"fire": [10, 30]}}
        s = modes.set_mode(s, hands={"skills": {}, "unarmed_crit_raw": 500, "casters": {}} if mode else None)
        s.open_skills.forms = {"fire": form} if form else {}
        got = run(s, held, triggered_us=triggered_us, **kw)
        assert triggered_us or (got.status == "scored") != (wn.FORMLESS in " ".join(got.reasons)), got.reasons
        return got.reasons if wn.FORMLESS in " ".join(got.reasons) else ()
    assert spell() and {r["kind"] for r in refusals.split(spell())} == {refusals.NOT_POSSIBLE}
    for ok in (spell("UsableWhileShapeshifted"), spell("Persistent"), spell("Instant"), spell("Triggered"), spell("Herald"), spell(form="Bear"),
               spell(mode=False), spell(held=wear("Weapon 2", "bow1")), spell("Triggered", triggered_us=10 ** 6), spell(triggered_us=10 ** 6),
               spell(conditions=TRIGGERED_WORDS)):
        assert not ok
    assert wn.FORMLESS not in " ".join(run(scorer(), BOW).reasons)
    collect = modifiers.collect

    def states(*args, **kw):
        got = collect(*args, **kw)
        return replace(got, left=[*got.left, ("item:1", "usable_with_talisman", 1)])
    monkeypatch.setattr(modifiers, "collect", states)
    assert not spell()


def test_the_talisman_is_the_last_reason():
    s = scorer(weapon="Talisman")
    s.replay._timed._costs = {k: "unsupported cost type, unit or amount" for k in s.replay._timed._costs}
    assert "unsupported cost" in run(s, BOW).reasons[0] and {r["kind"] for r in run(s, BOW).refusals} == {refusals.NOT_COVERED}


def test_a_keystone_that_lets_the_hand_use_the_skill_is_not_called_impossible(monkeypatch):
    hollow, feral = "keystone_hollow_palm_technique", "keystone_feral"
    assert "not modelled" in wn.lifted({hollow}, (), {"Warstaff"}, "Unarmed") and not wn.lifted({hollow}, (), {"Dagger"}, "Unarmed")
    assert not wn.lifted({hollow}, (), {"Warstaff"}, "Bow") and not wn.lifted(set(), (), {"Warstaff"}, "Unarmed")
    face = next(s for s in wn.LIFT_EMPTY if "facebreaker" in s)
    assert face in wn.lifted({face}, (), {"One Hand Mace"}, "Unarmed") and not wn.lifted({face}, (), {"Dagger"}, "Unarmed")
    assert feral in wn.lifted({feral}, (), {"Talisman"}, "Bow") and not wn.lifted({feral}, (), {"Bow"}, "Spear")
    assert not wn.lifted({feral}, (), {"Talisman"}, "Wand") and not wn.lifted({feral}, (), {"Talisman"}, "Unarmed")
    assert wn.lifted({wn.LIFT_GRENADE}, {"Grenade"}, {"Crossbow"}, "Bow") and not wn.lifted({wn.LIFT_GRENADE}, (), {"Crossbow"}, "Bow")
    assert not any(wn.lifted({wn.LIFT_GRENADE}, {"Grenade"}, {"Crossbow"}, main) for main in ("Unarmed", "Wand"))
    s = scorer("Dagger", "Warstaff")
    collect = modifiers.collect
    for stats, kind in (([], refusals.NOT_POSSIBLE), ([("passive:1", hollow, "no rule")], refusals.NOT_COVERED)):
        def states(*args, **kw):
            got = collect(*args, **kw)
            return replace(got, refused=[*got.refused, *stats])
        monkeypatch.setattr(modifiers, "collect", states)
        assert {r["kind"] for r in run(s).refusals if "hand" in r["reason"] or "weapon class" in r["reason"]} == {kind}
    row = s.replay._reqs[("fire",)]
    monkeypatch.setitem(s.replay._reqs, ("fire",), {**row, "requirement_id": "Any Martial Weapon"})  # a row of an older rule
    assert "not modelled" in run(s).reasons[0] and "not modelled" in run(s, wear("Ring 1", "bow1")).reasons[0]
    assert "not modelled" in run(s, wear("Weapon 2", "bow1")).reasons[0]
    assert run(s, BOW).status == "refused" and "not modelled" not in run(s, BOW).reasons[0]  # the bow is not the empty hand
    older = lambda of, *kinds: monkeypatch.setitem(of.replay._reqs, ("fire",), {  # noqa: E731
        **row, "requirement_id": "Any Martial Weapon", "allowed": [{**row["allowed"][0], "class_id": c} for c in kinds]})
    older(s, "Unarmed", "Warstaff")
    assert "not modelled" not in run(s).reasons[0]
    older(s, "Bow", "Warstaff")
    assert "not modelled" in run(s, wear("Ring 1", "bow1")).reasons[0]
    assert "not modelled" not in " ".join(run(s, wear("Weapon 2", "bow1")).reasons) and "not modelled" not in " ".join(run(s, BOW).reasons)
    fits = scorer("Unarmed", "Warstaff", tags=(wn.OFF_NOT_WEAPON,))  # the empty main hand is listed; the weapon in the off hand is what forbids it
    assert "not modelled" not in run(fits, wear("Weapon 2", "bow1")).reasons[0] and "incompatible" in run(fits, wear("Weapon 2", "bow1")).reasons[0]
    stats[:] = [("passive:1", feral, "no rule")]
    held = scorer("Talisman", weapon="Talisman")  # it holds what the row lists: the keystone is not what refuses it
    for name in ("Any", "Any Martial Weapon"):
        held.replay._reqs["fire",]["requirement_id"] = name
        assert run(held, BOW).status == "refused" and "not modelled" not in run(held, BOW).reasons[0]
    monkeypatch.setitem(s.replay._reqs, ("fire",), row)
    with pytest.raises(ValueError, match="not modelled"):
        weapon_score.check_row(s, "fire", (), {hollow})
    with pytest.raises(ValueError, match="incompatible"):
        weapon_score.check_row(s, "fire", (BOW,), {hollow})


def test_a_weapon_the_older_rules_ask_more_of_is_read_by_the_hand_rule():
    assert run(scorer(weapon="Crossbow"), BOW).average_hit == run(scorer(), BOW).average_hit


def test_a_stat_set_without_damage_gives_none_from_its_own_range():
    s = scorer("Unarmed", own=OWN)
    s.replay.no_damage = {"fire": [True]}
    got = run(s)
    assert got.status == "refused" and "deals no damage" in got.reasons[0] and {r["kind"] for r in got.refusals} == {refusals.NO_DAMAGE}
    s = own_crit(scorer(tags=("Triggered", "NonWeaponAttack")))
    s.replay.no_damage = {"fire": [True]}
    assert run(s, BOW, triggered_us=10 ** 6, base_damage=(("physical", 10, 30),)).status == "scored"  # a given amount is no damage of the set


def test_an_attack_a_trap_sets_off_at_an_untraced_moment_is_refused(monkeypatch):
    s = scorer()
    monkeypatch.setattr(s.replay, "deployed_skills", frozenset({"fire"}))
    assert "how often is not traced" not in " ".join(run(s, BOW).reasons)
    monkeypatch.setitem(wn.DEPLOYED, "fire", "it explodes, and how often is not traced")
    assert "it explodes, and how often is not traced" in " ".join(run(s, BOW).reasons)


def test_the_record_says_why_a_released_skill_has_no_number(monkeypatch):
    s = scorer(tags=("Triggered",))
    text = "hit: " + skill_numbers.BY_HAND
    assert skill_numbers.named(s, "fire", 1, text) == "it is triggered, not used, and score_triggered has no rule for its trigger"
    assert skill_numbers.named(scorer(tags=("Instant",)), "fire", 1, text) == skill_numbers.BY_HAND + " (Instant)"
    with monkeypatch.context() as m:
        m.setitem(skill_numbers.SOURCES, "fire", "score_triggered has its number with a spear")
        assert skill_numbers.named(s, "fire", 1, text) == "it is triggered, not used: score_triggered has its number with a spear"
    later = "the client tables do not say when stat set 2 hits"
    monkeypatch.setitem(skill_numbers.triggered.REFUSED, "fire", "not covered yet: the client gives it no trigger")
    assert skill_numbers.named(s, "fire", 1, text) == "it is triggered, not used: the client gives it no trigger" and skill_numbers.named(s, "fire", 2, later) == later
    monkeypatch.setattr(skill_numbers.triggered_claims, "VERIFIED", frozenset({"fire"}))
    assert skill_numbers.named(s, "fire", 1, "anything") == "it is triggered, not used: score_triggered has its number"


def test_the_bench_goes_on_after_a_reason_another_weapon_cures():
    with pytest.raises(ValueError) as why:
        source(allowed=("Unarmed",), replaces=["main"])
    assert skill_numbers.BENCH.search(str(why.value)) and not skill_numbers.BENCH.search("the client tables do not say when stat set 2 hits")


def test_the_record_stops_when_the_bench_has_no_weapon_the_engine_reads():
    with pytest.raises(SystemExit, match="no build of the bench"):
        skill_numbers.named(scorer("Buckler"), "fire", 1, skill_numbers.NO_WEAPON)
    s = scorer("Odd class")
    assert skill_numbers.named(s, "fire", 1, skill_numbers.NO_WEAPON) == "the weapon requirement of the skill (Any Of These) is not read"


def test_outside_the_mode_nothing_opens():
    for s, items in ((scorer(mode=False), ()), (scorer(mode=False), (BOW,)), (scorer("Unarmed", mode=False), ()), (scorer("Unarmed", own=OWN, mode=False), ())):
        got = run(s, *items)
        assert got.status == "refused" and any("weapon" in r for r in got.reasons)


def test_a_non_weapon_attack_scores_only_with_a_range_of_its_own():
    assert run(scorer(own=OWN, tags=("NonWeaponAttack",)), BOW).average_hit == OWN_HIT
    assert run(scorer(tags=("NonWeaponAttack",)), BOW).status == "refused"


def test_a_later_stat_set_gets_no_number_from_the_rule_of_the_first():
    for own in (OWN, {**OWN, "2": OWN["1"]}):
        s = scorer("Unarmed", own=own, parts=(stat_set(),))
        assert run(s).average_hit == OWN_HIT and "do not say when stat set 2 hits" in run(s, part=2).reasons[0]


def test_the_shield_of_the_build_reaches_the_hit(monkeypatch):
    own = {"1": {"ranges": {"off": {"physical": flat(3, 7)}}, "per_shield": [["physical", "armour", 15, *flat(2, 3)]], "replaces": ["off"]}}
    s, shield = scorer("Shield", own=own), wear("Weapon 2", "Metadata/S1")
    s.armour = armour_bases.load(*shields())
    own_crit(s)
    s.replay._meta = {**s.replay._meta, ("fire", 1): {**s.replay._meta["fire", 1], "offset_ms": 800}}  # the attack time of the skill
    with pytest.MonkeyPatch.context() as m:
        m.setattr(wn, "SHIELDS", frozenset({"Shield"}))  # the class of the shield of the synthetic bases
        points = s.armour["Metadata/S1"]["armour"]
        got = run(s, BOW, shield)
        assert got.status == "scored" and got.rate == F(1000, 800)  # not the 500 ms of the bow
        assert got.average_hit == F(3, 2) * F(3 + 2 * points // 15 + 7 + 3 * points // 15, 2)
        assert "needs Shield" in run(s, BOW).reasons[0]
        seen = []
        monkeypatch.setattr(damage_replay.client_hits, "read", lambda char, slot, *a: seen.append(slot) or ({}, []))
        for one, items in ((s, (BOW, shield)), (scorer(), ())):
            one.replay.hit_rules = True
            assert run(one, *items).status == "scored"
        assert list(dict.fromkeys(seen)) == ["Weapon 2", "Weapon 1"]  # the local stats of the hand that hits, not of the bow beside the shield
        s.replay.hit_rules = False
        for other in (scorer(), scorer("Shield", own=own, mode=False)):  # a row that names no shield, no mode
            other.armour, request = s.armour, SimpleNamespace(skill="fire", items=(BOW, shield))
            assert weapon_score.with_shield(other, request, None) is request


def test_the_two_basic_attacks_score_their_first_stat_set_only():
    s = scorer()
    for skill in opens.UNSETTLED:
        s.open_skills.check(skill, 1)
        with pytest.raises(ValueError, match="do not say when stat set 2 hits"):
            s.open_skills.check(skill, 2)
        with pytest.raises(ValueError):
            scorer(mode=False).open_skills.check(skill, 1)


def test_what_a_use_needs_is_named(monkeypatch):
    monkeypatch.setitem(wn.STATES, "fire", "a Minion uses it on command")
    assert "a Minion uses it on command" in " ".join(run(scorer(), BOW).reasons)
    monkeypatch.delitem(wn.STATES, "fire")
    assert "in answer to an enemy's hit" in " ".join(run(scorer(tags=("ActiveBlock",)), BOW).reasons)
    monkeypatch.setattr(wn, "BLOCKS_WHILE", frozenset({"fire"}))
    assert run(scorer(tags=("ActiveBlock",)), BOW).status == "scored"


@pytest.mark.parametrize("table,entry,errs", [("OPEN", ("the way back is not counted", refusals.LOW), refusals.LOW), ("ASSUMED", "its own range is assumed", refusals.UNKNOWN)])
def test_a_number_that_leaves_something_out_says_so(monkeypatch, table, entry, errs):
    monkeypatch.setitem(getattr(wn, table), "fire", entry)
    got = run(scorer(), BOW)
    assert got.status == "scored" and got.not_covered["hits_err"] == errs and (entry if errs != refusals.LOW else entry[0]) in str(got.not_covered["missing"])
    late = run(scorer(tags=("Triggered",)), BOW, triggered_us=10 ** 6).not_covered  # what a use leaves out is not what a trigger does
    assert bool(late) == (table == "ASSUMED") and not opens.PLAIN.not_covered


def test_a_gap_of_the_first_stat_set_is_none_of_a_later_one(monkeypatch):
    monkeypatch.setitem(wn.OPEN, "fire", ("the way back is not counted", refusals.LOW))
    s, gaps = scorer(), {"not_covered": None}
    assert weapon_score.report(s, build(items=(BOW,)), gaps)["not_covered"]["hits_err"] == refusals.LOW
    assert weapon_score.report(s, build(items=(BOW,), part=2), gaps) is gaps


def test_a_weapon_only_the_text_names_is_an_assumption_without_it(monkeypatch):
    monkeypatch.setitem(wn.NAMED, "fire", "Bow")
    assert not run(scorer(), BOW).not_covered
    got = run(scorer())
    assert got.status == "scored" and got.not_covered["hits_err"] == refusals.UNKNOWN and "names a Bow" in got.not_covered["missing"][0]
    monkeypatch.setitem(wn.OPEN, "fire", ("the way back is not counted", refusals.LOW))
    assert run(scorer(), BOW).not_covered["hits_err"] == refusals.LOW
    both = run(scorer()).not_covered
    assert both["hits_err"] == refusals.UNKNOWN and "way back" in both["missing"][0] and "names a Bow" in both["missing"][0]


def test_the_own_weapon_stats_of_a_number_with_a_gap_are_partial():
    own = [LOW.format("off", "physical"), PER.format("minimum", "physical", 15, "armour"), "main_hand_base_weapon_attack_duration_ms", "main_hand_weapon_critical_strike_chance"]
    got = wn.claims({"ShieldThrowPlayer": [*own, "always_pierce", "replace_off_hand_unarmed_attack_stats_with_nothing_type"], "Other": own})
    assert set(got) == {"ShieldThrowPlayer"} and set(got["ShieldThrowPlayer"]) == set(own)
    assert set(got["ShieldThrowPlayer"].values()) == {("partial", wn.READER, wn.OPEN["ShieldThrowPlayer"][0])}


# ---------------------------------------------------------------- the triggered path

def test_a_triggered_attack_is_held_to_the_same_hands():
    given = dict(triggered_us=10 ** 6, base_damage=(("physical", 10, 30),))
    tags = ("Triggered", "NonWeaponAttack")
    read = run(scorer(tags=tags, own=OWN), BOW, triggered_us=10 ** 6)
    assert (read.average_hit, read.rate) == (OWN_HIT, 1)  # neither the bow beside it nor the 1000 ms of its own time
    for kw in (given, {"triggered_us": 10 ** 6}):
        got = run(scorer(tags=tags), wear("Weapon 1", "wand1"), **kw)
        assert got.status == "refused" and "with Wand in the main hand is not traced" in " ".join(got.reasons)
        assert {r["kind"] for r in got.refusals} == {refusals.NOT_COVERED}
    empty = run(scorer(tags=("Triggered",)), triggered_us=10 ** 6)
    assert empty.status == "scored" and empty.rate == 1  # the trigger's pace, not the 606 ms of the empty hand


def test_a_given_base_damage_does_not_pass_the_requirement_row():
    given = dict(triggered_us=10 ** 6, base_damage=(("physical", 10, 30),))
    for tags in (("Triggered", "NonWeaponAttack"), ("Triggered",)):
        for name, kinds in (("Dagger", ("Dagger",)), ("Any Martial Weapon", ("Dagger", "Bow")), ("Any Of These", ("Unarmed", "Bow"))):
            s = own_crit(scorer(*kinds, tags=tags))
            s.replay._reqs[("fire",)]["requirement_id"] = name
            if tags == ("Triggered",):
                s.replay._tags["fire"] = s.replay._tags["fire"] - {"Attack"} | {"Spell"}
            for items, kind in (((), "Unarmed"), ((BOW,), "Bow"), ((wear("Weapon 1", "wand1"),), "Wand")):
                got = run(s, *items, **given)
                if kind in kinds:
                    assert got.status == "scored", (tags, name, kind, got.reasons)
                else:
                    assert {r["kind"] for r in got.refusals} == {refusals.NOT_POSSIBLE}, (tags, name, kind, got.reasons)


@pytest.mark.parametrize("mode", [True, False])
def test_the_requirement_row_of_a_triggered_skill_holds_in_every_mode(mode):
    s, wand, shield = scorer(mode=mode), wear("Weapon 1", "wand1"), wear("Weapon 2", "Metadata/S1")
    def check(allowed, *items):
        s.replay._reqs[("fire",)] = {"requirement_id": "Any", "allowed": [{"class_id": c} for c in allowed]}
        weapon_score.check_row(s, "fire", items)
    s.armour = None
    check(("Bow", "Unarmed")), check(("Bow", "Unarmed"), BOW), check((), wand), check(("Unarmed",), shield), check(("Bow",), wear("Weapon 2", "bow1"))
    s.armour = armour_bases.load(*shields())
    check(("Shield",), BOW, shield)
    for allowed, items in ((("Bow",), ()), (("Bow", "Unarmed"), (wand,)), (("Bow", "Unarmed"), (wand, shield)), (("Shield",), (BOW,)), (("Unarmed",), (BOW,))):
        with pytest.raises(ValueError, match="incompatible weapon class: the skill needs " + " or ".join(allowed)):
            check(allowed, *items)


def test_a_triggered_skill_that_deals_no_hit_is_held_to_its_row_too(monkeypatch):
    """Herald of Ash ignites by an amount: the hit rule never sees it."""
    s = scorer("Unarmed", "Bow", tags=("Melee",))
    monkeypatch.setattr(released.tcs, "scorer", lambda: s)
    released.scorer("boom", types=("Triggered",))
    monkeypatch.setattr(released.ts.event_score, "ash_ignite", lambda *a: (("ignite", F(7), 1), ()))
    one = lambda sc, *items: released.one(released.snapshot(boom=released.effect({"cast_when_hit_%": 100})), sc=sc, source=build(items=items))  # noqa: E731
    assert one(s).triggered_dps == one(s, BOW).triggered_dps == 7
    monkeypatch.setitem(s.replay._reqs, ("boom",), {**s.replay._reqs[("boom",)], "allowed": [{"class_id": "Bow"}]})
    bad = one(s)
    assert bad.status == "refused" and "boom: incompatible weapon class: the skill needs Bow" in bad.reasons[0]
    monkeypatch.setitem(s.replay._reqs, ("boom",), {**s.replay._reqs[("boom",)], "allowed": [{"class_id": "Warstaff"}]})
    monkeypatch.setattr(s, "raw_stats", lambda b: [("passive:1", "keystone_hollow_palm_technique", 1)])
    assert "not modelled" in one(s).reasons[0]


def test_the_own_range_is_the_one_the_trigger_model_gives():
    assert weapon_score.own_range(scorer(own=OWN), "fire", 1, 1) == (("physical", 10, 30),)
    for s in (scorer(), scorer(own=OWN, mode=False)):
        assert weapon_score.own_range(s, "fire", 1, 1) == ()
    assert weapon_score.own_range(scorer(own=OWN), "fire", 2, 1) == ()
    spell = scorer(own=OWN)
    spell.replay._tags["fire"] = frozenset({"Hit", "Spell"})
    assert weapon_score.own_range(spell, "fire", 1, 1) == ()  # a spell keeps the range the trigger model reads


@pytest.mark.parametrize("states,given", [(10, ()), (11, (("physical", 11, 30),))])
def test_the_trigger_model_leaves_the_range_to_the_rule_when_both_read_the_same(monkeypatch, states, given):
    s = scorer(own=OWN, tags=("Melee",))
    monkeypatch.setattr(released.tcs, "scorer", lambda: s)
    released.scorer("boom", types=("NonWeaponAttack",))
    for held in (s.open_skills.hands.skills, s.open_skills.skills):
        held["boom"] = held["fire"]
    seen, score = [], s._score
    monkeypatch.setattr(s, "_score", lambda b, *a, **kw: seen.append(b) or score(b, *a, **kw))
    entry = released.effect({"cast_when_hit_%": 100, LOW.format("main", "physical"): states, HIGH.format("main", "physical"): 30},
                            types=("Attack", "Hit", "NonWeaponAttack", "Triggered"))
    released.one(released.snapshot(boom=entry), sc=s, source=build(items=(BOW,)))
    assert {b.base_damage for b in seen if b.skill == "boom"} == {given}
