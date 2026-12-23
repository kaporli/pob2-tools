"""Opt-in defence stats (#316): damage taken, taken as, reduction, block, deflection, gain on block and recoup."""
import dataclasses
import json
import math
import sys
from dataclasses import replace
from functools import partial
from pathlib import Path

import pytest

import client_constants_fixture as cc
from pob2opt.catalog import client_constants, client_stats
from pob2opt.combat import defence_taken as dt
from pob2opt.combat import incoming
from pob2opt.combat.incoming import Defences, Hit, MitigatedDefences as MD, SourcedHit
from pob2opt.domain.identity import content_hash

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_defence_taken  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs" / "evidence" / "defence-taken-316"


def snapshot3():
    """The shipped client values: base maximum block 50 (Character.ot), deflect effect 40 (GameConstants)."""
    snap = cc.snapshot(**{client_constants.BLOCK_MAX_STAT: 50})
    snap["schema"] = client_constants.SCHEMA_DEFENCE
    snap["game_constants"] = {**snap["game_constants"], "BaseShieldRegenCooldownTimeMs": {"value": 4000, "divisor": 1},
                              "BasePercentDamageDeflected": {"value": 40, "divisor": 1}}
    snap["character"]["stats"]["energy_shield_recharge_rate_per_minute_%"] = 750
    snap["recoup"] = {"definition": "Recoup causes you to recover a percentage of the damage you took over 8 seconds.", "seconds": 8}
    return snap


SNAP3 = snapshot3()
RULES3 = client_constants.load(SNAP3, content_hash(SNAP3))
taken_per_hit, survival, max_hit = (partial(f, rules=cc.RULES) for f in (incoming.taken_per_hit, incoming.survival, incoming.max_hit))


def row(name, kind, value, **extra):
    return {"source": "t", "stat": name, "name": name, "kind": kind, "value": value, "tags_required": (),
            "keywords_required": (), "requires": (), **extra}


def hit(**damage):
    return Hit(tuple(damage.items()), 1000, hit_rate=1)


def shit(source="strike", blockable=True, **damage):
    return SourcedHit(tuple(damage.items()), 1000, hit_rate=1, source=source, blockable=blockable)


def test_defaults_leave_every_result_unchanged():
    base = Defences(500, 200, 3000, 1000, (("fire", 40),))
    explicit = MD(500, 200, 3000, 1000, (("fire", 40),), taken=(), taken_as=(), reduction=0, block=(), block_effect=100, deflection=0,
                  deflect_effect=0, block_gain=(0, 0, 0), tracked=False)
    h = Hit((("physical", 300), ("fire", 200), ("chaos", 50)), 1500, 5, 30, hit_rate=1.4)
    assert taken_per_hit(base, h) == taken_per_hit(explicit, h)
    assert survival(base, h, 10) == survival(explicit, h, 10)
    assert taken_per_hit(base, h).damage_chance == 100
    # a plain Defences keeps its fields (and so the hash of every record that holds one)
    assert [f.name for f in dataclasses.fields(Defences)] == [
        "life", "energy_shield", "armour", "evasion", "resistances", "armour_elemental", "mana", "mana_share"]
    assert incoming.mitigated(base) is base and isinstance(incoming.mitigated(base, tracked=True), MD)


def test_client_constants_v3_reads_the_base_block_and_deflect_effect():
    assert (RULES3.block_max_base, RULES3.deflect_effect_base, RULES3.recoup_seconds) == (50, 40, 8)
    assert (cc.RULES.block_max_base, cc.RULES.deflect_effect_base, cc.RULES.recoup_seconds) == (None, None, None)
    liar = json.loads(json.dumps(SNAP3))
    liar["recoup"]["seconds"] = 4
    with pytest.raises(ValueError, match="recoup"):
        client_constants.load(liar, content_hash(liar))
    bad = json.loads(json.dumps(SNAP3))
    del bad["game_constants"]["BasePercentDamageDeflected"]
    with pytest.raises(ValueError):
        client_constants.load(bad, content_hash(bad))


def test_split_reads_the_families_and_leaves_the_rest():
    rows = [row("DamageTaken", "INC", 20), row("DamageTaken", "MORE", -10), row("PhysicalDamageTaken", "INC", -15),
            row("text:fire_damage_taken", "INC", -20), row("text:elemental_damage_taken", "MORE", -30), row("Life", "BASE", 5),
            row("BlockChance", "BASE", 20), row("BlockChance", "INC", 50), row("BlockChanceMax", "BASE", 10),
            row("DeflectionFromEvasion", "GAIN_FROM", 20), row("text:percent:physical_damage_from_hits_taken_as_chaos_damage", "PERCENT", 20),
            row("text:percent:elemental_damage_taken_recouped_as_life", "PERCENT", 40), row("LifeRecoup", "BASE", 30)]
    got = dt.split(rows)
    assert [r["name"] for r in got.rest] == ["Life"] and not got.ignored and len(got.applied) == 12
    m = got.mitigation
    # increased rows add inside a type, more rows multiply: physical 1 + (20 - 15)%, fire 1 + (20 - 20)%, elemental more x 0.7 on the three
    assert dt.taken_multipliers(m) == {
        "physical": pytest.approx(1.05 * 0.9), "lightning": pytest.approx(1.2 * 0.9 * 0.7),
        "cold": pytest.approx(1.2 * 0.9 * 0.7), "fire": pytest.approx(1.0 * 0.9 * 0.7), "chaos": pytest.approx(1.2 * 0.9)}
    assert m.shift == {"physical": {"chaos": 20}}
    assert m.recoup == {("elemental", "Life"): 40, ("", "Life"): 30}


def test_split_lists_rows_it_cannot_count_with_the_reason():
    tag = row("DamageTaken", "INC", 5, tags_required=("Attack",))
    cond = row("DamageTaken", "INC", 5, requires=("while on Low Life",))
    kind = row("BlockChance", "OVERRIDE", 5)
    got = dt.split([tag, cond, kind])
    assert [(n, why) for _, n, why in got.ignored] == [
        ("DamageTaken", "conditional row"), ("DamageTaken", "requires while on Low Life"), ("BlockChance", "BlockChance OVERRIDE not read")]
    assert not got.applied
    held = dt.split([cond], frozenset({"while on Low Life"}))
    assert held.mitigation.taken_inc == {t: 5 for t in dt.TYPES} and not held.ignored


def test_a_gain_on_block_row_names_its_own_event():
    got = dt.split([row("LifeRecoverFlat", "RECOVER", 50, requires=("when you Block",)), row("LifeOnBlock", "BASE", 10),
                    row("LifeRecoverFlat", "RECOVER", 9, requires=("when you Kill",))])
    assert got.mitigation.gain["Life"] == 60
    assert [r["requires"] for r in got.rest] == [("when you Kill",)]


def test_block_chance_rounds_caps_and_follows_the_override():
    m = dt.split([row("BlockChance", "BASE", 20), row("BlockChance", "INC", 50), row("BlockChanceMax", "BASE", 10)]).mitigation
    chances, top = dt.block_chances(m, 50)
    assert top == 60 and chances == {"strike": 30, "projectile": 30}
    big = dt.split([row("BlockChance", "BASE", 80), row("BlockProjectileChance", "BASE", 20)]).mitigation
    assert dt.block_chances(big, 50)[0] == {"strike": 50, "projectile": 50}
    # one pool rounded once (client 0x263bb20): (15 + 5) x 1.1 = 22, not round(16.5) + 5.5
    pool = dt.split([row("BlockChance", "BASE", 15), row("BlockProjectileChance", "BASE", 5), row("BlockChance", "INC", 10)]).mitigation
    assert dt.block_chances(pool, 50)[0] == {"strike": 17, "projectile": 22}
    capped = dt.split([row("BlockChance", "BASE", 99), row("BlockChanceMax", "BASE", 90)]).mitigation
    assert dt.block_chances(capped, 50)[1] == 140  # no client clamp (#339): 50 + 90
    assert dt.block_chances(capped, 50, reference_cap=True)[1] == 90
    over = dt.split([row("BlockChance", "BASE", 80), row("BlockChanceMax", "OVERRIDE", 75)]).mitigation
    assert dt.block_chances(over, 50)[0]["strike"] == 75
    with pytest.raises(ValueError):
        dt.split([row("BlockChanceMax", "OVERRIDE", 75), row("BlockChanceMax", "OVERRIDE", 70)])


def test_fields_need_the_v3_constants_for_block_and_deflection():
    m = dt.split([row("BlockChance", "BASE", 20)]).mitigation
    with pytest.raises(ValueError, match="block needs"):
        dt.fields(m, 0, 0, cc.RULES)
    assert dict(dt.fields(m, 0, 0, RULES3)["block"])["strike"] == 20
    d = dt.split([row("DeflectionFromEvasion", "GAIN_FROM", 20)]).mitigation
    with pytest.raises(ValueError, match="deflection needs"):
        dt.fields(d, 0, 4000, cc.RULES)
    assert dt.fields(d, 0, 4000, RULES3)["deflection"] == 800 and dt.fields(d, 0, 4000, RULES3)["deflect_effect"] == 40
    assert dt.fields(dt.Mitigation(), 1, 1, cc.RULES) == {}


def test_deflection_rating_is_one_pool_and_the_flat_stat_is_read():
    m = dt.split([row("DeflectionFromEvasion", "GAIN_FROM", 20), row("text:deflection_rating", "INC", 50),
                  row("text:deflection_rating", "BASE", 1000)]).mitigation
    assert m.deflect_flat == 1000
    assert dt.fields(m, 0, 4000, RULES3)["deflection"] == pytest.approx((1000 + 800) * 1.5)
    assert incoming.deflect_chance(0.5, 1000) == 0
    assert incoming.deflect_chance(10 ** 9, 1000) == 95
    assert incoming.deflect_chance(1000, 1000) == 16  # 100 - round(1000 / 1120 * 150 - 50)


def test_block_and_deflect_apply_only_to_the_hits_the_client_names():
    d = MD(1000, block=tuple((s, 40.0) for s in incoming.BLOCK_SOURCES), deflection=10 ** 9, deflect_effect=40)
    got = taken_per_hit(d, shit("strike", fire=100))
    assert got.block_chance == 40 and got.deflect_chance == 95
    assert got.damage_chance == pytest.approx((1 - 0.4) * (1 - 0.95 * 0.4) * 100)
    assert got.expected == pytest.approx(100 * got.damage_chance / 100 * (1 - got.evade_chance / 100))
    # a block that prevents only part of the hit
    half = replace(d, deflection=0, block_effect=50)
    assert taken_per_hit(half, shit("strike", fire=100)).damage_chance == pytest.approx(80)
    # spells are not deflected; a projectile spell is blocked (a Projectile) and a plain spell is not; a slam-like attack is deflected, not blocked
    assert (lambda g: (g.block_chance, g.deflect_chance))(taken_per_hit(d, shit("spell", fire=100))) == (0, 0)
    assert (lambda g: (g.block_chance, g.deflect_chance))(taken_per_hit(d, shit("spell_projectile", fire=100))) == (40, 0)
    assert (lambda g: (g.block_chance, g.deflect_chance))(taken_per_hit(d, shit("other_attack", fire=100))) == (0, 95)
    # an unblockable skill is not blocked, but it can be deflected
    assert (lambda g: (g.block_chance, g.deflect_chance))(taken_per_hit(d, shit("strike", blockable=False, fire=100))) == (0, 95)
    # a hit that does not declare its kind gets neither
    assert taken_per_hit(d, hit(fire=100)).damage_chance == 100
    # the source picks the chance
    unequal = MD(1000, block=(("strike", 60.0), ("projectile", 20.0)))
    assert taken_per_hit(unequal, shit("strike", fire=1)).block_chance == 60
    assert taken_per_hit(unequal, shit("projectile", fire=1)).block_chance == 20
    with pytest.raises(ValueError):
        SourcedHit((("fire", 1),), 100, source="aura")
    with pytest.raises(ValueError):
        MD(1000, block=(("melee", 1.0),))
    assert incoming.sourced(hit(fire=1), "strike", False).blockable is False


def test_damage_taken_multiplies_after_resistance_and_armour():
    d = MD(1000, armour=10 ** 9, resistances=(("fire", 50),), taken=(("fire", 1.5), ("physical", 0.5)))
    got = taken_per_hit(d, hit(physical=100, fire=100))
    assert got.taken["physical"] == pytest.approx(10 * 0.5) and got.taken["fire"] == pytest.approx(50 * 1.5)
    reduced = taken_per_hit(MD(1000, armour=1000, reduction=10), hit(physical=100))
    assert reduced.physical_reduction == pytest.approx(60)  # armour 50 plus 10
    assert taken_per_hit(MD(1000, reduction=100), hit(physical=100)).taken["physical"] == pytest.approx(10)  # capped at 90


def test_damage_taken_as_moves_a_share_before_resistance():
    d = MD(1000, resistances=(("chaos", 50),), taken_as=(("physical", (("chaos", 20),)),))
    got = taken_per_hit(d, hit(physical=100, chaos=10))
    assert got.taken["physical"] == pytest.approx(80) and got.taken["chaos"] == pytest.approx((10 + 20) * 0.5)
    over = MD(1000, taken_as=(("physical", (("fire", 70), ("chaos", 60))),))
    assert taken_per_hit(over, hit(physical=100)).taken == pytest.approx({"physical": 0, "lightning": 0, "cold": 0, "fire": 70, "chaos": 60})
    with pytest.raises(ValueError):
        MD(1000, taken_as=(("aura", ()),))


def test_survival_counts_the_block_share_and_never_dies_when_a_block_heals_more():
    plain = MD(1000)
    blocked = replace(plain, block=tuple((s, 50.0) for s in incoming.BLOCK_SOURCES))
    h = shit("strike", fire=100)
    assert survival(blocked, h, 1).hits == pytest.approx(survival(plain, h, 1).hits * 2, rel=0.05)
    heals = replace(blocked, block_gain=(500, 0, 0), tracked=True)
    assert survival(heals, h, 1).hits == math.inf
    assert survival(replace(blocked, tracked=True), h, 1).recoupable[0][0] == "fire"


def test_max_hit_divides_by_the_damage_taken_multiplier_and_refuses_taken_as():
    base = MD(1000, resistances=(("fire", 50),))
    assert max_hit(base, "fire") == 2000
    assert max_hit(replace(base, taken=(("fire", 2.0),)), "fire") == 1000
    assert max_hit(replace(base, taken=(("fire", 0.0),)), "fire") == math.inf
    assert max_hit(replace(base, reduction=50), "physical") == 2000
    with_armour = replace(base, armour=5000, reduction=20)
    assert max_hit(with_armour, "physical") > max_hit(replace(base, armour=5000), "physical")
    with pytest.raises(ValueError, match="taken as"):
        max_hit(replace(base, taken_as=(("fire", (("cold", 10),)),)), "fire")


def test_recoup_rows_are_a_share_of_the_damage_that_reached_the_pools():
    m = dt.split([row("LifeRecoup", "BASE", 30), row("text:percent:physical_damage_taken_recouped_as_life", "PERCENT", 40),
                  row("DamageTakenRecoupedAsLifeManaEnergyShield", "PERCENT", 10)]).mitigation
    d = MD(300, tracked=True)
    result = survival(d, Hit((("physical", 100), ("fire", 100)), 100, hit_rate=2), 1, rules=cc.RULES)
    rep = dt.recoup_report(m, result, 8, {"Life": 1.5})
    damage = dict(result.recoupable)
    want = (0.4 * 1.5 * damage["physical"]) + (0.4 * 1.5 * (damage["physical"] + damage["fire"]))
    assert rep["Life"]["total"] == pytest.approx(want) and rep["Life"]["percent"] == pytest.approx(60)
    assert rep["Life"]["per_s_max"] == pytest.approx(want / 8)
    assert rep["Life"]["per_s_avg"] == pytest.approx(want / (result.time_to_death + 8))
    assert set(rep) == {"Life", "Mana", "EnergyShield"}
    forever = survival(MD(10 ** 9, tracked=True), hit(fire=1), 1)
    assert dt.recoup_report(m, forever, 8) == {}


def test_lexicon_5_reads_the_defence_stats_and_nothing_else_changes():
    v1, v2, v4 = client_stats.lexicon(1), client_stats.lexicon(2), client_stats.lexicon(4)
    assert v4["subjects"] == v2["subjects"] and "stat_rows" not in v1
    assert set(v2["stat_rows"]) < set(v4["stat_rows"])
    row_ = {"IsLocal": False, "IsWeaponLocal": False, "Semantic": 1}
    entry = {"stats": ["base_block_%_damage_taken"],
             "variants": [{"text": "You take {0}% of damage from Blocked Hits", "conds": [(None, None, None)], "modes": [], "handlers": []}]}
    assert client_stats.derive(entry["stats"][0], row_, entry)["templates"] is None
    assert [(t["name"], t["kind"]) for t in client_stats.derive(entry["stats"][0], row_, entry, v4)["templates"]] == [("BlockEffect", "BASE")]
    flat = {"stats": ["additional_deflection_rating"],
            "variants": [{"text": "{0:+d} to [Deflect|Deflection Rating]", "conds": [(None, None, None)], "modes": [], "handlers": []}]}
    assert [(t["name"], t["kind"]) for t in client_stats.derive(flat["stats"][0], row_, flat, v4)["templates"]] == [("text:deflection_rating", "BASE")]
    entry["variants"][0]["text"] = "You take {0}% of damage from Blocked Hits sometimes"
    assert client_stats.derive(entry["stats"][0], row_, entry, v4)["templates"] is None
    # r3 rows are unchanged
    entry = {"stats": ["override_maximum_damage_resistance_%"],
             "variants": [{"text": "Your Maximum Resistances are {0}%", "conds": [(None, None, None)], "modes": [], "handlers": []}]}
    assert client_stats.derive(entry["stats"][0], row_, entry, v4) == client_stats.derive(entry["stats"][0], row_, entry, v2)


def test_the_reference_rows_match(tmp_path, capsys, monkeypatch):
    """The 336 rows of docs/evidence/defence-taken-316 (PoB 0.26.0 at 2e216b1) with the shipped client values: no mismatch."""
    snap = tmp_path / "constants.json"
    snap.write_text(json.dumps(SNAP3), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["check", "--raw", str(EVIDENCE / "pob_taken.json"), "--install", "x", "--tools", "x",
                                      "--constants-hash", content_hash(SNAP3), "--constants-snapshot", str(snap)])
    assert check_defence_taken.main() == 0
    out = capsys.readouterr().out
    assert "MISMATCH" not in out
    table = {line[:38].strip(): line[38:].split() for line in out.splitlines()[1:]}
    assert table["TotalEHP"] == ["274", "274"] and table["max hit refused (taken as)"] == ["220", "220"]
    assert table["client text differs (asserted)"] == ["62", "62"]
    assert all(total == ok for total, ok in table.values())


def test_defences_reads_nothing_new_without_the_flag_and_adds_the_key_with_it():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_defences import run
    off, on = run(nodes=(1, 2, 13)), run(nodes=(1, 2, 13), defence_stats=True, rules=RULES3)
    assert "mitigation" not in off
    assert on["mitigation"]["fields"] == {} and on["mitigation"]["sums"].recoup == {}
    assert {k: v for k, v in on.items() if k != "mitigation"} == off


def test_the_whole_build_score_reports_the_mitigation_only_when_asked():
    import test_client_score as tcs
    from pob2opt.combat.damage_replay import DamageReplay
    engine, costs = tcs.attack_engine()
    with pytest.raises(ValueError, match="need round3"):
        DamageReplay(*tcs.sets(attack=True), defence_stats=True)
    args = tcs.sets(attack=True, mut=lambda d: d.update(schema="catalog.typed_damage/3", supports_catalog="v2", supports=[], crit=[
        {"effect_id": "fire", "level": 1, "part": 1, "attack_raw": 0, "spell_raw": 0, "crit_raw": None}]) or d["weapons"].append(
        {**tcs.BOW, "base_id": "bow2", "weapon_row": 1, "base_row": 4}))
    pas, gears = tcs.passive_snapshot(*tcs.NODES), tcs.gear2()
    opted = DamageReplay(*args, passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)), conversions=tcs.conversions2(),
                         class_base=tcs.class_with(tcs.camp.SNAPSHOT), round3=True, defence_stats=True)
    assert opted.defence_stats and not engine.defence_stats
    plain = tcs.cs.ClientScorer(engine, costs, None, {"damage": "t"}, tcs.cs.THRESHOLD).score(tcs.build(), tcs.profile())
    got = tcs.cs.ClientScorer(opted, args[0], None, {"damage": "t"}, tcs.cs.THRESHOLD).score(tcs.build(), tcs.profile())
    assert got.status == "scored" and got.rule.endswith("+round3+defence") and "mitigation" not in plain.survival
    assert got.survival["mitigation"] == {"block_chance": 0, "deflect_chance": 0, "damage_chance": 100, "recoup": {}}
    assert {k: v for k, v in got.survival.items() if k != "mitigation"} == plain.survival
