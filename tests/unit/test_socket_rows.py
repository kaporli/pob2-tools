"""Raw stats of socketed cores (#316): `catalog.socket_rows`, and that `score_hit_taken` reads them."""
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_client_score as TS  # noqa: E402
import test_socketables as S  # noqa: E402

from pob2opt.catalog import socket_rows  # noqa: E402
from pob2opt.combat.incoming import Hit  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

GATE = ("passive:42253", S.SOC.gate["stat"], 1)
ARMOUR = "base_armour_%_applies_to_chaos_damage"  # Panther Idol in a body armour: 10; its Bonded line there: 8% chaos resistance


def read(items, raw=(), idx=None):
    return socket_rows.raw_stats(idx or S.index(), items, list(raw))


def test_rows_of_the_item_class_and_the_bonded_gate():
    items = [S.worn("Body Armour", S.BODY, ["IdolPanther"])]
    source = f"item:Body Armour:socket0:{S.P}IdolPanther"
    assert read(items) == [(source, ARMOUR, 10)]
    assert read(items, [GATE]) == [GATE, (source, ARMOUR, 10), (source + ":bonded", "base_chaos_damage_resistance_%", 8)]
    # the gate is a passive's stat: the same stat from another source opens nothing
    assert len(read(items, [("item:Helmet:x", GATE[1], 1)])) == 2


def test_effect_mod_scales_and_a_fraction_is_left_out():
    items = lambda pct: [S.worn("Body Armour", S.BODY, ["RuneStrength"], mods=[("Eff1", [pct])])]  # noqa: E731
    assert [(s, v) for _, s, v in read(items(100))] == [("additional_strength", 18)]
    assert read(items(10)) == []  # 9.9


def test_no_snapshot_or_no_cores_adds_nothing():
    rows = [("passive:1", "a", 1)]
    assert read([S.worn("Body Armour", S.BODY, ["IdolPanther"])], rows, S.index(socketed=False)) == rows
    assert read([{"slot": "Body Armour", "base_id": S.BODY, "mods": []}], rows) == rows


def test_same_sources_as_the_gear_reader():
    items = [S.worn("Body Armour", S.BODY, ["IdolPanther", "RuneStrength"]), S.worn("Weapon 2", S.BUCKLER, ["IdolSpecial7"])]
    out, mine = S.run(items, bonded=True), read(items, [GATE])[1:]
    assert {s for s, _, _ in mine} == {r["source"] for r in out["rows"] + out["refusals"]}


def test_the_score_reads_a_socketed_core(monkeypatch):
    engine, costs = TS.attack_engine()
    s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    real = cs.defences
    monkeypatch.setattr(cs, "defences", lambda *a, **k: {**real(*a, **k), "Life": 900, "Armour": 7000})
    enemy = replace(TS.profile(), hit=Hit((("chaos", 100.0),), 400, hit_rate=0.2))
    build = TS.build(nodes=(1,))
    worn = replace(build, items=(*build.items, S.worn("Body Armour", S.BODY, ["IdolPanther"])))
    before = s.score_hit_taken(worn, enemy)
    monkeypatch.setattr(s.gear, "socketables", S.SOC, raising=False)
    after = s.score_hit_taken(worn, enemy)
    # 10% of 7000 armour against 100 chaos: 700 / (700 + 1000) = 41%
    assert before.status == after.status == "scored", (before.reasons, after.reasons)
    assert (before.taken["first"]["chaos"], after.taken["first"]["chaos"]) == (100, 59) and after.survival["hits"] > before.survival["hits"]
