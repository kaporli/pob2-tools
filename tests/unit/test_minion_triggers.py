"""How a chosen monster comes to its damage (#330): effects that one of its actions sets off, cooldowns of one group, damage over time, a last use and a declared
rate. The ties are checked on made-up rows, the score on monsters of the committed client snapshot, against sums worked out here from the client's numbers."""
import dataclasses
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(Path(__file__).resolve().parent)]
from test_client_score import bare, build  # noqa: E402
from test_minion_score import DATA, REACH, SKILLS, make  # noqa: E402

from pob2opt.catalog import minion_skills as cs, minion_triggers as tr  # noqa: E402
from pob2opt.combat import minion_effects as me, minion_kinds as mk, minion_reach as mr  # noqa: E402
from pob2opt.evaluation import minion_score as ms  # noqa: E402

SPECTRE, ROOT_ID = "SummonSpectrePlayer", "Metadata/Monsters/"
SCORER = make()
FULL, MODEL = REACH.data, REACH.model


def monster(end):
    (found,) = [v for v in REACH.possible(DATA.skill(SPECTRE)) if v.endswith("/" + end)]
    return found


SAPLING, ELITE, STATUE, ORB, STAG = (monster(x) for x in ("BaneSapling", "BreachElitePaleElite1", "TumourStatue7_", "ExcavatorOrb", "SpiritStag"))
WRETCH, BANNER, MINE, WATCHER, GIANT = (monster(x) for x in ("CoffinWretch1", "ProcessionBanner", "VaalHumanoidCannonLightningSkitterMine_", "Watcher", "VaalSavageGiant"))
HAG, ROOTED, FORGEMAN = monster("TrenchHag"), monster("RootedGuy5"), monster("VaalForgemanIncursion")


def score(variety, *stats, count=1, **kw):
    out = SCORER.score_minions(build(), bare(), ms.Scenario(SPECTRE, 10, variety, count, stats=tuple(("d", k, v) for k, v in stats), **kw))
    assert out.status == "scored", out.reasons
    return out


def ticks(milliseconds):
    return F(-(-milliseconds // 33) * 33, 1000)


# ---- which action sets off which effect ------------------------------------------------------------------------------------------------

class Rows:
    """Made-up effects: {name: {"anim", "cd", "kind", "implicit", "constants", "types", "names", "time"}}."""

    def __init__(self, **effects):
        self.effects = effects

    def of(self, e):
        x = self.effects[e]
        return x.get("kind", ""), set(x.get("implicit", ())), dict(x.get("constants", {})), set(x.get("types", ()))

    def animated(self, e):
        return self.effects[e].get("anim", False)

    def cooldown(self, e):
        return self.effects[e].get("cd", 0)

    def named(self, e):
        return self.effects[e].get("names")

    def time(self, e):
        return self.effects[e].get("time", "attack")

    def damage(self, e):
        return self.effects[e].get("hit", e)


def ties(damaging, skip=(), **effects):
    return tr.ties(Rows(**effects), list(effects), set(damaging), set(skip))


FLIES = {"implicit": (tr.PROJECTILE,)}


def test_the_client_states_a_tie_by_number_or_by_row():
    action = {"anim": True, "constants": {tr.SETS_OFF: 4}}
    assert ties("p", a=action, p={"constants": {tr.SET_OFF: 4}}) == [("p", "a", "id")]
    assert ties("p", a={"anim": True, "names": "p"}, p={}) == [("p", "a", "row")]
    assert ties("p", a={"anim": True, "names": "p"}, b=action, p={"constants": {tr.SET_OFF: 4}}) == [("p", "b", "id")]  # the number before the row
    # another number is no tie, and an effect with a statement is not guessed at when the stated action deals damage itself
    assert ties("px", a=action, x={"anim": True}, p={"constants": {tr.SET_OFF: 5}}) == []
    assert ties("ap", a={"anim": True, "names": "p", **FLIES}, b={"anim": True, **FLIES}, p=FLIES) == []


def test_a_projectile_is_set_off_by_the_one_projectile_action():
    shot = {"anim": True, **FLIES}
    assert ties("pm", m={"anim": True}, a=shot, p=FLIES) == [("p", "a", "projectile")]
    assert ties("pm", m={"anim": True}, a=shot, p={}) == []  # the effect is no projectile
    assert ties("pma", m={"anim": True}, a=shot, p=FLIES) == []  # the action deals its own damage
    assert ties("pm", m={"anim": True}, a=shot, b={**shot, "cd": 5}, p=FLIES) == []  # which of two
    assert ties("pm", m={"anim": True}, a=shot, b=shot, p=FLIES) == [("p", "a", "projectile")]  # the same rate either way


def test_the_only_action_sets_the_damage_off():
    assert ties("p", a={"anim": True}, p={}) == [("p", "a", "only")]
    assert ties("pm", m={"anim": True}, a={"anim": True}, p={}) == []  # an action deals damage itself
    assert ties("p", a={"anim": True}, b={"anim": True, "time": ("cast", 7)}, p={}) == []  # two that take different times
    assert ties("p", a={"anim": True}, b={"anim": True, "cd": 9, "time": ("cast", 7)}, p={}) == [("p", "a", "only")]  # the rest of the time
    two = {"a": {"anim": True}, "b": {"anim": True}}
    assert ties("pq", **two, p={}, q={}) == [] and [x[0] for x in ties("pq", **two, p={"hit": 1}, q={"hit": 1})] == ["p", "q"]
    hits = {"anim": True, "types": (tr.HIT,)}
    assert ties("pq", a=hits, b={"anim": True, "time": ("cast", 7)}, p={"types": (tr.HIT,)}, q={}) == [("p", "a", "only")]
    ground = {"kind": tr.GROUND, "types": (tr.HIT,)}
    assert ties("p", a=hits, b=hits, p=ground) == [] and ties("p", a=hits, p=ground) == [("p", "a", "only")]


def test_what_is_never_tied():
    a = {"anim": True}
    assert ties("p", skip="p", a=a, p={}) == []  # it goes off as the monster dies
    assert ties("p", a={**a, "implicit": (tr.COMMAND,)}, p={}) == []  # a command
    assert ties("p", a=a, p={"cd": 3}) == [] and ties("p", a=a, p={"anim": True}) == []  # the monster uses it itself


# ---- lengths of animations -------------------------------------------------------------------------------------------------------------

def test_an_animation_falls_back_and_a_view_is_a_part_of_a_sequence():
    act = 'Slash = "slash_a" "slash_b"\nMelee = "hit"\n'
    chain = {"Bite": "Claw", "Claw": "Melee", "Round": "Trip", "Trip": "Round"}
    assert cs.named(act, "Bite", chain) == cs.sequences(act, "Melee") != []
    assert cs.named(act, "Round", chain) == []  # a circle ends
    files = {"m/a.ao": 'extends "m/b"\nview_of = "hit"\nview_name = "half"\nview_begin = "200"\nview_end = "700"\n',
             "m/b.ao": 'extends "nothing"\nview_of = "hit"\nview_name = "half"\nview_begin = "1"\nview_of = "hit"\nview_name = "rest"\nview_begin = "400"\n'}
    seen = cs.views(files.get, "m/a.ao")
    assert seen == {"half": ("hit", 200.0, 700.0), "rest": ("hit", 400.0, None)}  # the file's own view before that of the one it extends
    table = {"hit": 1000.0}
    assert [cs.length(x, table, seen) for x in ("hit", "half", "rest", "none")] == [1000, 500, 600, None]


# ---- the score -------------------------------------------------------------------------------------------------------------------------

def test_an_effect_has_the_time_and_the_cooldown_of_its_action():
    """The mortar of the Bane Sapling: its throw takes the 1.77 s of its animation, every 2 s. The impact alone states 1 s and no cooldown."""
    by = me.tie(MODEL, "GSBaneSaplingMortarImpact", SAPLING)
    assert (by.action, by.link, by.spell, by.timed, by.ms, by.timing["cooldown_ms"]) == ("MMSBaneSapling", "projectile", True, True, 1770, 2000)
    out = score(SAPLING)
    (own,) = out.minion["own_effects"]
    assert own["use_s"] == F(177, 100) and own["uses_per_s"] == 1 / ticks(2000) and out.minion_dps >= own["per_hit"] * own["uses_per_s"] > 0
    assert any("goes off once per use of MMSBaneSapling (assumption" in n for n in out.notes)
    # both impacts of one throw: one is counted, the other named
    assert me.left_out(FULL, MODEL, SAPLING) == [f"GSBaneSaplingMortarImpactWall: {me.TOGETHER}"]


def test_a_tie_the_client_states_is_no_assumption():
    for v, effect, link in ((ELITE, "GSBreachElitePaleEliteBoltImpact", "id"), (STATUE, "GSTumourStatueLIghtningStrike", "row")):
        assert me.tie(MODEL, effect, v).link == link and effect in me.uses(FULL, MODEL, v).alone
        assert not any("goes off once per use" in n for n in score(v).notes)
    assert score(ELITE).minion["attack_s"] == F(1333, 1000)  # the animation of the beam
    assert any("goes off once per use" in n for n in score(STAG).notes)


def test_the_speed_of_the_action_counts_not_that_of_the_effect():
    """The orb's explosion is a spell, its charge an attack: attack speed makes it more frequent, cast speed does nothing. A slam is a spell."""
    plain, attack, cast = (score(ORB, *s).minion["attack_s"] for s in ((), (("minion_attack_speed_+%", 50),), (("minion_cast_speed_+%", 50),)))
    assert plain == cast == F(FULL.variety(ORB).attack_speed, 1000) and attack == plain / F(3, 2)
    plain, attack, cast = (score(STAG, *s).minion["attack_s"] for s in ((), (("minion_attack_speed_+%", 50),), (("minion_cast_speed_+%", 50),)))
    assert plain == attack == 3 and cast == 2
    s = DATA.skill(SPECTRE)
    sorts = REACH.sorts(s, ORB)
    assert "GSExcavatorOrbExplosion" in sorts["attack"] and "GSExcavatorOrbExplosion" in sorts["spell"]


def test_the_actions_own_speed_counts():
    hit = attack(ROOTED, "GSRootedGuyPodDamage")
    assert me.tie(MODEL, "GSRootedGuyPodDamage", ROOTED).speed == -12 and hit["use_us"] == -(-F(10 ** 8, 88) // 1)


def attack(variety, effect, **kw):
    return ms.attack(FULL, MODEL, variety, 20, minion(), bare().enemy, SCORER.rules, skill=DATA.skill(SPECTRE), facts={}, popups=MODEL["popups"], effect=effect, **kw)


def minion():
    """The minion's modifiers from the summon gem alone, at the level of `score`."""
    return ms.modifiers_of(DATA, MODEL, DATA.skill(SPECTRE), [], (), {}, ms.Scenario(SPECTRE, 10), 10)[1]


def test_a_part_without_an_action_is_not_used():
    """The spikes of the Forgeman's slam: four effects, and nothing says which of its actions they belong to."""
    spikes = [e for e in FULL.variety(FORGEMAN).effects if "SunderSpike" in e]
    assert spikes and not set(spikes) & set(me.uses(FULL, MODEL, FORGEMAN).alone)
    assert all(f"{e}: {me.PART}" in me.left_out(FULL, MODEL, FORGEMAN) for e in spikes)
    for v in REACH.possible(DATA.skill(SPECTRE)):
        used = me.uses(FULL, MODEL, v)
        for e in (used.default, *used.own):
            assert e is None or e not in SKILLS.parts or me.tie(MODEL, e, v), (v, e)


def test_two_effects_of_one_action_are_never_called_one():
    """Even when they are the same hit: whether both reach the target is not known."""
    same = 0
    for v in REACH.possible(DATA.skill(SPECTRE)):
        used, left = me.uses(FULL, MODEL, v), me.left_out(FULL, MODEL, v)
        for e in FULL.variety(v).effects:
            for other in used.alone:
                a, b = me.tie(MODEL, e, v), me.tie(MODEL, other, v)
                if e != other and a and b and a.action == b.action and not me.refusal(FULL, MODEL, e, v):
                    assert f"{e}: {me.TOGETHER}" in left
                    same += me.alike(FULL, MODEL, e, other, v)
    assert same


def test_an_action_without_a_known_length_is_not_scored():
    v, effect = SAPLING, "GSBaneSaplingMortarImpact"
    key = (v, effect)
    model = {**MODEL, "effects": {**MODEL["effects"], "set_off": {key: dataclasses.replace(MODEL["effects"]["set_off"][key], ms=None)}}}
    assert "length" in me.refusal(FULL, model, effect, v) and not me.refusal(FULL, MODEL, effect, v)


def test_an_effect_of_its_own_comes_before_one_that_is_set_off():
    for v in REACH.possible(DATA.skill(SPECTRE)):
        used = me.uses(FULL, MODEL, v)
        if used.default and me.tie(MODEL, used.default, v):
            free = [e for e in FULL.variety(v).effects if e in FULL.effects and not me.refusal(FULL, MODEL, e, v) and not me.times(MODEL, e, v)["cooldown_ms"]
                    and me.COMMANDABLE not in FULL.effects[e].implicit and not me.is_aura(FULL, MODEL, e)]
            assert all(me.tie(MODEL, e, v) for e in free), v


# ---- effects that are the same hit -------------------------------------------------------------------------------------------------------

def test_the_choice_between_equal_hits_is_not_an_assumption():
    """An alternative is only called equal when the score is the same with it."""
    seen = 0
    for v in set(REACH.possible(DATA.skill(SPECTRE))) - MODEL["effects"]["summoned"]:
        used, left = me.uses(FULL, MODEL, v), {x.split(":")[0] for x in me.left_out(FULL, MODEL, v)}
        for e in FULL.variety(v).effects:
            if used.default and e in FULL.effects and e not in used.alone and e not in left and not me.refusal(FULL, MODEL, e, v):
                a, b = attack(v, used.default), attack(v, e)
                assert all(a[k] == b[k] for k in ("ranges", "per_hit", "crit_pct", "use_us", "area", "lasts_s", "spell")), (v, e)
                seen += 1
    assert seen > 100


@pytest.mark.parametrize("change", [{"base_multiplier": 99999}, {"constants": (("base_critical_strike_multiplier_+", 50),)}, {"implicit": ("global_poison_on_hit",)}])
def test_another_hit_is_another_effect(change):
    v = next(v for v in REACH.possible(DATA.skill(SPECTRE)) for u in [me.uses(FULL, MODEL, v)] if u.default and "Attack" in FULL.effects[u.default].types and not me.tie(MODEL, u.default, v))
    e = FULL.effects[me.uses(FULL, MODEL, v).default]
    twin = dataclasses.replace(e, id="twin")
    data = lambda x: dataclasses.replace(FULL, effects={**FULL.effects, "twin": x})  # noqa: E731
    model = {**MODEL, "timing": {**MODEL["timing"], "twin": MODEL["timing"][e.id]}, "effects": {**MODEL["effects"], "animations": {}}}
    assert me.alike(data(twin), model, e.id, "twin", v) and not me.alike(data(dataclasses.replace(twin, **change)), model, e.id, "twin", v)
    slower = {**model, "timing": {**model["timing"], "twin": {**MODEL["timing"][e.id], "attack_speed_multiplier": -30}}}
    assert not me.alike(data(twin), slower, e.id, "twin", v)


# ---- cooldowns of one group --------------------------------------------------------------------------------------------------------------

def test_effects_of_one_group_wait_for_each_other():
    """Four slams of one group, 10 s each: one of them per 10 s, the best one. With separate cooldowns each would be used that often."""
    slams = [e for e in me.uses(FULL, MODEL, GIANT).own]
    assert len(slams) == 4 and len({MODEL["timing"][e]["group"] for e in slams}) == 1 and MODEL["timing"][slams[0]]["group"] != cs.NO_GROUP
    out, cd = score(GIANT), ticks(MODEL["timing"][slams[0]]["cooldown_ms"])
    (own,) = out.minion["own_effects"]
    assert own["uses_per_s"] == 1 / cd and own["per_hit"] == max(attack(GIANT, e)["per_hit"] for e in slams)
    apart = make()
    timing = {k: {**t, "group": cs.NO_GROUP} for k, t in SKILLS.timing.items()}
    apart.minion_skills = dataclasses.replace(SKILLS, timing=timing)
    more = apart.score_minions(build(), bare(), ms.Scenario(SPECTRE, 10, GIANT, 1))
    assert len(more.minion["own_effects"]) == 4 and more.minion_dps > out.minion_dps


def test_the_uses_of_a_group_fill_its_time_at_most():
    seen = 0
    for v in REACH.possible(DATA.skill(SPECTRE)):
        groups = {}
        for e in me.uses(FULL, MODEL, v).own:
            t = me.times(MODEL, e, v)
            groups.setdefault(t.get("group", cs.NO_GROUP), []).append(e)
        if any(g != cs.NO_GROUP and len(x) > 1 for g, x in groups.items()) and seen < 12:
            rates = {o["effect"]: o["uses_per_s"] for o in score(v, count=2, enemy_level=20).minion.get("own_effects", ())}
            for g, x in groups.items():
                if g != cs.NO_GROUP:
                    assert sum(rates.get(e, 0) * me.times(MODEL, e, v)["cooldown_ms"] for e in x) <= 1000, v
            seen += 1
    assert seen == 12


# ---- damage over time ----------------------------------------------------------------------------------------------------------------------

def area(variety, effect):
    return mk.area_dps(MODEL, effect, 20, bare().enemy, SCORER.rules, ms._pools(minion(), MODEL["popups"]))


def test_damage_over_time_counts_while_it_lasts():
    """One second of damage per 2.3 s. A third minion covers the rest, and then more of them add nothing, as one at a time deals damage."""
    effect = "CoffinWretchBabySoulrend1"
    per_s = area(WRETCH, effect)
    assert me.lasting(FULL, MODEL, effect) == 1000 and per_s > 0
    one, two, three = (score(WRETCH, count=n) for n in (1, 2, 3))
    assert one.minion_dps == per_s * F(10, 23) and two.minion_dps == 2 * one.minion_dps and three.minion_dps == per_s
    assert score(WRETCH, ("minion_damage_+%", 50)).minion_dps == one.minion_dps * F(3, 2)
    assert score(WRETCH, ("minion_cast_speed_+%", 15)).minion_dps == pytest.approx(one.minion_dps * F(115, 100), rel=1e-5)
    assert any("deals damage over time for 1.00 s after a use" in n for n in one.notes)


def test_a_cooldown_effect_that_lasts_is_not_used_while_it_lasts():
    """The hag's vortex: 4 s of damage, every 8 s. Two hags keep one up, so a third one does not cast it."""
    rate = lambda n, *st: next(o["uses_per_s"] for o in score(HAG, *st, count=n).minion["own_effects"] if o["effect"] == "CGETrenchHagVortex") * n  # noqa: E731
    lasts = F(me.lasting(FULL, MODEL, "CGETrenchHagVortex"), 1000)
    assert rate(1) < 1 / lasts and all(rate(n, ("minion_cooldown_recovery_+%", x)) == 1 / lasts for n in (1, 3) for x in (60, 190, 300))


def test_a_nova_that_burns_is_used_as_often_as_it_pays():
    """It hits less than the melee attack it takes the time of, so four demolishers use it once per burn, below what its cooldown allows."""
    v, effect = monster("BlackbarkDemolisherStandalone"), "GSBlackbarkDemolisherBurningNova"
    hit = attack(v, effect)
    (own,) = score(v, ("minion_cooldown_recovery_+%", 60), count=4).minion["own_effects"]
    assert hit["per_hit"] and hit["area"] and own["effect"] == effect and float(own["uses_per_s"] * 4) == pytest.approx(float(1 / hit["lasts_s"]), rel=1e-6)


def test_a_drain_is_there_all_the_time_and_once():
    effect = "ABTTProcessionBannerDrain"
    assert me.uses(FULL, MODEL, BANNER).auras == (effect,)
    one, two = score(BANNER), score(BANNER, count=2)
    assert one.minion_dps == two.minion_dps == area(BANNER, effect) > 0
    assert score(BANNER, ("minion_damage_+%", 100)).minion_dps == 2 * one.minion_dps


# ---- once a life, and a declared rate ----------------------------------------------------------------------------------------------------

def test_a_monster_that_dies_with_its_damage_deals_it_once_a_life():
    """The mine goes off after 1 s and is back after 7.5 s; two of them share the timer, which the second death makes half as long again."""
    used = me.uses(FULL, MODEL, MINE)
    assert used.last == "SkitterMineDetonate" and used.default is None and not used.own
    one, two = score(MINE), score(MINE, count=2)
    hit = attack(MINE, used.last, triggered=True)
    use, back = F(hit["use_us"], 10 ** 6), one.revive_s
    assert one.minion_dps == hit["per_hit"] / (use + back) and two.minion_dps == 2 * hit["per_hit"] / (use + back * F(3, 2))
    assert score(MINE, ("minion_resummon_speed_+%", 50)).minion_dps > one.minion_dps
    with pytest.raises(ValueError, match="dies with it"):
        attack(MINE, used.last)


def test_a_monster_with_another_effect_does_not_die_for_it():
    v = monster("VaalConstructSkitterbotSpawned")
    assert me.uses(FULL, MODEL, v).last is None and f"SkitterbotCorneredSuicideExplode: {me.DIES}" in me.left_out(FULL, MODEL, v)


def test_an_effect_nothing_sets_off_needs_a_declared_rate():
    out = score(WATCHER)
    assert out.minion_dps is None and any(mk.USES in n and "is not scored" in n for n in out.notes)
    one, two = (score(WATCHER, count=n, counts={mk.USES: 30}) for n in (1, 2))
    hit = attack(WATCHER, me.uses(FULL, MODEL, WATCHER).asked, triggered=True)["per_hit"]
    assert one.minion_dps == hit / 2 and two.minion_dps == hit
    assert score(WATCHER, counts={mk.USES: 0}).minion_dps == 0


# ---- the claims ----------------------------------------------------------------------------------------------------------------------------

def test_an_assumed_effect_has_a_number_but_does_not_count_for_a_damage_stat():
    s = DATA.skill(SPECTRE)
    assert set(REACH.sorts(s, STAG)["damage"].values()) == {mr.TIED}
    assert set(REACH.sorts(s, WATCHER)["damage"].values()) == {mr.ASKED} and set(REACH.sorts(s, MINE)["damage"].values()) == {mr.DYING}
    n, m, why = REACH.monsters_scored(s)
    assert n == m and not why
    assert REACH.monsters_scored(s, "damage")[2][mr.TIED] > 10 and REACH.monsters_scored(s, "damage")[0] < m


def test_an_attack_that_a_spell_sets_off_does_not_count_for_attack_speed():
    s, siege = DATA.skill(SPECTRE), monster("TwilightOrderSoldierCrossbowSIEGE")
    slower, sorts = score(siege).minion_dps, REACH.sorts(s, siege)
    assert mr.CAST in sorts["attack"].values() and mr.CAST not in {*sorts["damage"].values(), *sorts["spell"].values()}
    assert score(siege, ("minion_attack_speed_+%", 50)).minion_dps == slower < score(siege, ("minion_cast_speed_+%", 50)).minion_dps


def test_a_drain_names_the_assumption_that_the_damage_modifiers_scale_it():
    assert any("drain grows with the minion's damage modifiers" in n for n in score(BANNER).notes)
    assert not any("drain" in n for n in score(STATUE).notes)
