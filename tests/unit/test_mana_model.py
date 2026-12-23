"""Mana pool in survival, Mind Over Matter and mana sustain (#280). Synthetic snapshots; the client and oracle runs are in
docs/evidence/P07/mana-2e216b1/README.md."""
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import client_constants_fixture as cc  # noqa: E402
import test_client_score as TS  # noqa: E402
import test_keystones as TK  # noqa: E402

from pob2opt.catalog import client_constants, keystones as K  # noqa: E402
from pob2opt.combat import incoming, mana_model as MM  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

RULES = cc.RULES
HIT = incoming.Hit((("physical", 30.0),), 0, 0, 0, (), 0, 1.0)


def row(stat, name, kind, value, **kw):
    return {"source": "passive:1", "stat": stat, "name": name, "kind": kind, "value": value, "tags_required": (),
            "keywords_required": (), "requires": (), **kw}


# ---------------------------------------------------------------- the pool in survival

def test_mana_is_taken_before_life_after_energy_shield():
    plain = incoming.survival(incoming.Defences(life=100), HIT, 10, rules=RULES)
    mom = incoming.survival(incoming.Defences(life=100, mana=50, mana_share=100), HIT, 10, rules=RULES)
    assert mom.hits > plain.hits
    # the pools add: mana first, then life, so 100 life and 50 mana last as long as 150 life
    same = incoming.survival(incoming.Defences(life=150), HIT, 10, rules=RULES)
    assert mom.hits == pytest.approx(same.hits, abs=1e-9) and mom.ehp == pytest.approx(same.ehp)
    # energy shield goes first and mana is not spent by it
    es = incoming.survival(incoming.Defences(life=100, energy_shield=30, mana=50, mana_share=100), HIT, 10, rules=RULES)
    assert es.hits == pytest.approx(incoming.survival(incoming.Defences(life=180), HIT, 10, rules=RULES).hits, abs=1e-9)


def test_no_mana_path_by_default_and_a_pool_without_the_share_is_not_used():
    base = incoming.survival(incoming.Defences(life=100), HIT, 10, rules=RULES)
    assert incoming.survival(incoming.Defences(life=100, mana=50), HIT, 10, rules=RULES) == base
    assert incoming.survival(incoming.Defences(life=100, mana=0, mana_share=100), HIT, 10, rules=RULES) == base


def test_max_hit_adds_the_mana_pool_and_the_share_is_validated():
    plain = incoming.max_hit(incoming.Defences(life=100), "fire", rules=RULES)
    assert incoming.max_hit(incoming.Defences(life=100, mana=40, mana_share=100), "fire", rules=RULES) == plain + 40
    for bad in (50, -1, 101):
        with pytest.raises(ValueError):
            incoming.Defences(life=100, mana=1, mana_share=bad)


# ---------------------------------------------------------------- the keystone

def test_mind_over_matter_is_modeled_from_the_client_text():
    index = K.enable_mana(TK.index())
    rule = index["keystone_mana_shield"]
    assert rule.status == "modeled" and rule.flags == ("damage_from_mana_first", "mana_recovery_halved")
    assert "keystone_mana_shield" not in K.REFUSED
    assert set(rule.flags) <= K.DEFENCE_FLAGS
    stale = TK.snapshot()
    next(n for n in stale["nodes"] if n["name"] == "keystone_mana_shield")["definition"] = "All Damage is taken from Mana"
    with pytest.raises(ValueError):
        K.load(stale, K.content_hash(stale))


def test_a_default_index_keeps_the_old_reading():
    """Without the mana option the keystone row is unapplied with its old reason, so a default run is what main gave."""
    rule = TK.index()["keystone_mana_shield"]
    assert rule.flags == () and rule.status == "refused" and rule.reason == K.MANA_OFF
    out = K.read(TK.index(), [TK.row("keystone_mana_shield")])
    assert out.flags == frozenset() and out.rows[0]["unapplied"] == f"keystone {rule.name}: {K.MANA_OFF}"
    base = TK.TD.run(nodes=(1, 5, 7, 9))
    got = TK.defend(["keystone_mana_shield"])
    assert {k: v for k, v in got.items() if k not in ("keystones", "ignored")} == {k: v for k, v in base.items() if k != "ignored"}
    assert got["keystones"]["flags"] == [] and not any(a[1] == "keystone_mana_shield" for a in got["applied"])


def test_the_flag_changes_no_pool(monkeypatch):
    real = TK.index
    monkeypatch.setattr(TK, "index", lambda **kw: K.enable_mana(real(**kw)))
    base = TK.TD.run(nodes=(1, 5, 7, 9))
    got = TK.defend(["keystone_mana_shield"])
    assert {k: got[k] for k in ("Life", "Mana", "EnergyShield", "Armour", "Evasion")} == {
        k: base[k] for k in ("Life", "Mana", "EnergyShield", "Armour", "Evasion")}
    assert got["keystones"]["flags"] == ["damage_from_mana_first", "mana_recovery_halved"]
    assert ("passive:900", "keystone_mana_shield", "FLAG", 1) in got["applied"] and got["partial"] == []


# ---------------------------------------------------------------- regeneration

def test_the_client_constant_is_read():
    snap = cc.snapshot()
    assert client_constants.load(snap, client_constants.content_hash(snap)).mana_regen_per_minute_percent == 240
    assert RULES.mana_regen_per_minute_percent == 240


def test_regeneration_is_the_client_rate_of_the_pool():
    assert MM.regeneration(RULES, 100, [], frozenset())["per_second"] == 4.0
    inc = [row("mana_regeneration_rate_+%", "ManaRegen", "INC", 50), row("mana_recovery_rate_+%", "text:mana_recovery_rate", "INC", 25)]
    assert MM.regeneration(RULES, 100, inc, frozenset())["per_second"] == 7.0
    # Mind Over Matter: 50% less Mana Recovery Rate
    assert MM.regeneration(RULES, 100, inc, frozenset({"mana_recovery_halved"}))["per_second"] == 3.5
    flat = [row(MM.REGEN_FLAT_STAT, "text:recover:mana", "RECOVER", 120, requires=("per second",), scale="1/60")]
    assert MM.regeneration(RULES, 100, flat, frozenset())["per_second"] == 6.0
    off = [row("no_mana_regeneration", "no_mana_regeneration", "FLAG", 1)]
    assert MM.regeneration(RULES, 100, off, frozenset())["per_second"] == 0.0
    assert MM.regeneration(RULES, 33, [], frozenset())["per_second"] == 1.3  # 1.32 rounded to 0.1


def test_a_conditional_regeneration_row_needs_its_condition():
    r = row("mana_regeneration_rate_+%_while_shocked", "ManaRegen", "INC", 100, requires=("while Shocked",))
    assert MM.regeneration(RULES, 100, [r], frozenset())["per_second"] == 4.0
    assert MM.regeneration(RULES, 100, [r], frozenset(), frozenset({"while Shocked"}))["per_second"] == 8.0


# ---------------------------------------------------------------- cost and sustain

def test_cost_per_use():
    inc = row("base_mana_cost_-%", "text:mana_cost_of_skills", "INC", -20)
    assert MM.cost_per_use(10, [inc], False)[0] == 8
    assert MM.cost_per_use(10, [row("x", "text:mana_cost_of_attacks", "INC", 50)], True)[0] == 15
    assert MM.cost_per_use(10, [row("x", "text:mana_cost_of_attacks", "INC", 50)], False)[0] == 10
    assert MM.cost_per_use(10, [row("x", "ManaCostEfficiency", "INC", 25)], False)[0] == 8
    assert MM.cost_per_use(0, [inc], False)[0] == 0


def report(**kw):
    args = dict(paid=10, drain_per_minute=0, rate=F(1), attack=True, physical_per_use=F(0), hit_pct=100)
    return MM.report(RULES, kw.pop("mana", 100), kw.pop("rows", []), kw.pop("raw", []), kw.pop("flags", frozenset()),
                     **{**args, **kw})


def test_blood_magic_labels_the_cost_as_life():
    assert report(paid=2)["cost_resource"] == "mana"
    assert report(paid=2, flags=frozenset({"no_mana"}))["cost_resource"] == "life"


def test_sustain_ratio_and_the_time_to_empty():
    ok = report(paid=2)  # regen 4 per second against 2 per second
    assert ok["sustains"] and ok["ratio"] == 2.0 and ok["seconds_to_empty"] is None and ok["cost_per_second"] == 2.0
    bad = report(paid=10)
    assert not bad["sustains"] and bad["ratio"] == 0.4 and bad["seconds_to_empty"] == pytest.approx(100 / 6)
    free = report(paid=0)
    assert free["sustains"] and free["ratio"] is None
    # a drain per minute is a cost per second
    assert report(paid=0, drain_per_minute=120)["cost_per_second"] == 2.0
    # the keystone halves the regeneration and so the ratio
    assert report(paid=2, flags=frozenset({"mana_recovery_halved"}))["ratio"] == 1.0


def test_leech_and_on_hit_gains_read_client_stat_ids():
    raw = [("p", "base_mana_leech_from_physical_attack_damage_permyriad", 500), ("p", "mana_gain_per_target", 3),
           ("p", "base_mana_gained_on_enemy_death", 2)]
    got = report(paid=10, raw=raw, physical_per_use=F(100), rate=F(2), hit_pct=50)
    assert got["leech"] == pytest.approx(10.0)  # 5% of 100 physical x 2 uses per second
    assert got["on_hit"] == pytest.approx(3.0)  # 2 uses per second x 50% hit chance x 3
    assert got["gain"] == pytest.approx(4.0 + 10.0 + 3.0) and got["ratio"] == pytest.approx(17 / 20)
    assert got["unread"] == [("p", "base_mana_gained_on_enemy_death")]
    spell = report(paid=10, raw=raw, physical_per_use=F(100), attack=False)
    assert spell["leech"] == 0 and spell["on_hit"] == 0
    blocked = report(raw=raw + [("p", "base_cannot_leech_mana", 1)], physical_per_use=F(100))
    assert blocked["leech"] == 0
    amount = [row("x", "ManaLeechAmount", "INC", 100)]
    assert report(raw=raw, rows=amount, physical_per_use=F(100))["leech"] == pytest.approx(10.0)
    halved = report(raw=raw, physical_per_use=F(100), flags=frozenset({"mana_recovery_halved"}))
    assert halved["leech"] == pytest.approx(2.5)


def test_raw_stats_of_nodes_and_items():
    passives = {7: {"stats": [["a", 3], ["b", 4]]}}
    gear = {"m1": {"stats": [("c", (0, 9)), ("d", (0, 9))]}}
    items = [{"slot": "Weapon 1", "mods": [{"mod_id": "m1", "values": [5, 6]}]}]
    assert MM.raw_stats(passives, gear, (7,), items) == [("passive:7", "a", 3), ("passive:7", "b", 4),
                                                          ("item:Weapon 1:m1", "c", 5), ("item:Weapon 1:m1", "d", 6)]


# ---------------------------------------------------------------- the score

def with_flags(monkeypatch, flags, mana=500):
    real = cs.defences

    def patched(*a, **k):
        return {**real(*a, **k), "Mana": mana, "keystones": {"flags": list(flags), "immune": []}}
    monkeypatch.setattr(cs, "defences", patched)


def test_default_score_has_no_mana_keys_and_the_option_gates_them():
    s = TS.scorer()
    got = s.score(TS.build(nodes=(1,)), TS.profile())
    assert "mana" not in got.survival and not got.rule.endswith("+mana")
    m = TS.attack_engine()
    on = cs.ClientScorer(m[0], m[1], None, {"damage": "t"}, cs.THRESHOLD, mana=True)
    assert on.replay.keystone_index is None or on.replay.keystone_index["keystone_mana_shield"].flags
    sc = on.score(TS.build(nodes=(1,)), TS.profile())
    assert sc.rule == got.rule + "+mana" and sc.survival["mana"]["mana"] > 0
    assert {k: v for k, v in sc.survival.items() if k != "mana"} == got.survival
    assert sc.survival["mana"]["mind_over_matter"] is False
    assert sc.survival["mana"]["regeneration"] == pytest.approx(sc.survival["mana"]["mana"] * 0.04, abs=0.05)
    assert sc.survival["mana"]["cost_per_second"] >= 0


def test_mind_over_matter_raises_survival_and_reports_the_halved_regeneration(monkeypatch):
    engine, costs = TS.attack_engine()
    on = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, mana=True)
    plain = on.score(TS.build(nodes=(1,)), TS.profile())
    with_flags(monkeypatch, ("damage_from_mana_first", "mana_recovery_halved"))
    got = on.score(TS.build(nodes=(1,)), TS.profile())
    assert got.survival["ehp"] > plain.survival["ehp"] and got.survival["mana"]["mind_over_matter"] is True
    assert got.survival["mana"]["mana"] == 500 and got.survival["mana"]["recovery_more"] == 0.5
    assert got.survival["mana"]["regeneration"] == 10.0  # 500 x 4% x 0.5


def test_eldritch_battery_reaches_the_cost_doubled_once(monkeypatch):
    from pob2opt.combat.damage_replay import DamageReplay
    engine, costs = TS.attack_engine()
    on = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, mana=True)
    more = [("declared", "base_mana_cost_-%", -10)]
    monkeypatch.setattr(on, "raw_stats", lambda build: more)
    paid = on.score(TS.build(), TS.profile()).survival["mana"]["cost_per_use"]
    base = next(b for b in range(1, 200) if b + b // 10 == paid)  # 10% more, truncated
    monkeypatch.setattr(DamageReplay, "_cost_keystone", lambda self, ks, applied, unapplied, pays: (2, tuple(applied), tuple(unapplied)))
    with_flags(monkeypatch, ("mana_cost_doubled",))
    assert on.score(TS.build(), TS.profile()).survival["mana"]["cost_per_use"] == 2 * (base + base // 10)
