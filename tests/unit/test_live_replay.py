import xml.etree.ElementTree as ET

import pytest

from pob2opt.chayula.live import exchange, replay

XML = (b'<PathOfBuilding2><Build level="90" mainSocketGroup="1"/>'
       b'<Tree activeSpec="1"><Spec treeVersion="0_4" nodes="3,1,2"/></Tree>'
       b'<Skills><Skill source="" enabled="true"><Gem skillId="A" enabled="true"/></Skill>'
       b'</Skills></PathOfBuilding2>')
GEAR = [{"slot": "Weapon 1", "id": "5"}, {"slot": "Jewel:7", "id": "6"}]
FIXED = dict(level=90, classId=1, ascendClassId=2, pointsUsed=3, ascendancyPointsUsed=0,
             secondaryAscendancyPointsUsed=0, weaponSet1PointsUsed=0,
             weaponSet2PointsUsed=0, ascendancyNodes=[], treeVersion="0_4")
OUT = dict(reservations=[], life=1, spirit=0, dps=10, requirements=True)


def state():
    return dict(FIXED, allocatedNodes=[1, 2, 3], unreadableNodeKeys=[],
                items={"Weapon 1": {"itemId": 5, "requirements": {"level": 1}}, "Jewel 7": {"itemId": 6, "requirements": {"level": 1}}},
                socketGroups=[{"index": 1, "source": None, "enabled": True,
                               "gems": [{"skillId": "A", "enabled": True}]}],
                mainSocketGroup=1)


class Engine:
    def __init__(self, out):
        self.out = out

    def eval_lua(self, code):
        return dict(self.out)


class Session:
    def __init__(self, st=None, out=None):
        self.st, self.engine, self.loaded = st or state(), Engine(out or OUT), []

    def load_exact_build(self, text):
        self.loaded.append(text)

    def legality_state(self):
        return self.st


def nodes(xml):
    return ET.fromstring(xml).find("Tree/Spec").get("nodes")


def test_replay_accepts_matching_state():
    s = Session()
    result, fixed = replay(s, XML, GEAR)
    assert result["accepted"] is True and fixed == FIXED
    assert s.loaded == [XML.decode()]
    assert replay(s, XML, GEAR, budget=FIXED)[1] == FIXED


def test_replay_rejects_unmet_requirements_or_spirit():
    assert replay(Session(out=dict(OUT, spirit=-1)), XML, GEAR)[0]["accepted"] is False
    assert replay(Session(out=dict(OUT, requirements=False)), XML, GEAR)[0]["accepted"] is False


@pytest.mark.parametrize("key,value", [("pointsUsed", 4), ("ascendancyPointsUsed", 1),
                                       ("weaponSet1PointsUsed", 1)])
def test_replay_rejects_spend_change(key, value):
    with pytest.raises(ValueError, match="spend"):
        replay(Session(), XML, GEAR, budget=dict(FIXED, **{key: value}))


def test_replay_rejects_tree_drift():
    st = state()
    st["allocatedNodes"] = [1, 2, 4]
    with pytest.raises(ValueError, match="tree"):
        replay(Session(st), XML, GEAR)


@pytest.mark.parametrize("edit", [
    lambda g: g.__setitem__("enabled", False),
    lambda g: g["gems"][0].__setitem__("skillId", "B"),
    lambda g: g["gems"][0].__setitem__("enabled", False),
    lambda g: g["gems"].append({"skillId": "C", "enabled": True}),
    lambda g: g.__setitem__("source", "item:5"),
])
def test_replay_rejects_socket_group_change(edit):
    st = state()
    edit(st["socketGroups"][0])
    with pytest.raises(ValueError, match="skill"):
        replay(Session(st), XML, GEAR)


def test_replay_rejects_missing_group_or_main_change():
    st = state()
    st["socketGroups"] = []
    with pytest.raises(ValueError, match="skill"):
        replay(Session(st), XML, GEAR)
    st = state()
    st["mainSocketGroup"] = 2
    with pytest.raises(ValueError, match="skill"):
        replay(Session(st), XML, GEAR)


@pytest.mark.parametrize("edit", [
    lambda i: i["Weapon 1"].__setitem__("itemId", 9),
    lambda i: i.pop("Jewel 7"),
    lambda i: i.__setitem__("Helmet", {"itemId": 8}),
])
def test_replay_rejects_equipped_id_change(edit):
    st = state()
    edit(st["items"])
    with pytest.raises(ValueError, match="slot"):
        replay(Session(st), XML, GEAR)


def test_exchange_none_returns_input():
    assert exchange(XML, None) is XML


def test_exchange_swaps_one_node_in_place():
    assert nodes(exchange(XML, (1, 9))) == "3,9,2"


@pytest.mark.parametrize("pair", [(1, 2), (8, 9), (1, 3)])
def test_exchange_rejects_stale_pair(pair):
    with pytest.raises(ValueError, match="stale"):
        exchange(XML, pair)


def test_direct_only_development_comparison():
    from pob2opt.chayula.live import measure
    from pob2opt.chayula import scenarios, chains
    out = measure(dict(hit=825, rate=3, mana=400, cost=0, regen=15, life=200, speed=1))
    fixtures = ("route_dev", "moving_boss_dev", "stationary_boss_dev")
    for mode in ("0", "100"):
        runs = out[mode]["runs"]
        assert len(runs) == 18
        assert {(r["scenario"], r["seed"], r["order"]) for r in runs} == {
            (sc, seed, order) for sc in fixtures
            for seed in scenarios.DEV_SEEDS for order in chains.ORDERS}
        # Transfer is absent, so order alone cannot change a direct-only result.
        assert len({(r["scenario"], r["seed"], r["status"], r["elapsed_ms"],
                     r["damage"]) for r in runs}) == 9
    assert "death" in out["0"]["failures"]
    assert "death" not in out["100"]["failures"]


def test_direct_damage_requires_one_mean_hit_per_cycle():
    from pob2opt.chayula.live import direct
    row = dict(rate=2, hit=25, dps=50, speed=1, life=100)
    assert direct(row)
    for change in (dict(rate=0), dict(hit=0), dict(dps=100), dict(rate=float("nan"))):
        assert not direct(dict(row, **change))
    assert not direct({})


def test_native_level_gate():
    st = state()
    st["items"]["Weapon 1"]["requirements"]["level"] = 91
    with pytest.raises(ValueError, match="level"):
        replay(Session(st), XML, GEAR)


def test_screen_retains_rejections_and_protects_notables(monkeypatch):
    from pob2opt.chayula import live
    pairs = [(1, 4), (2, 4), (3, 4), (3, 5)]
    nodes = {i: {"IsNotable": i == 1} for i in range(1, 6)}
    monkeypatch.setattr(live, "prepare", lambda *_: ({"equipment": GEAR}, pairs, nodes))
    monkeypatch.setattr(live, "support", lambda *_: {})
    monkeypatch.setattr(live, "disable_gem", lambda data, *args: data)
    monkeypatch.setattr(live, "measure", lambda row: row["dps"])
    values = iter([50, 50, 100, 90, 60, 45])

    def evaluate(*args):
        dps = next(values)
        row = dict(rate=1, hit=dps, dps=dps, speed=1, life=100, es=10,
                   evasion=20 if dps == 45 else 10, fire=0, cold=0, lightning=0,
                   chaos=0, accuracy=90, mana=30, regen=1, cost=0, accepted=dps != 90)
        return row, FIXED

    monkeypatch.setattr(live, "replay", evaluate)
    report = live.screen(None, XML, {}, [(1, "A", 2, "B")])
    v = report["variants"][0]
    assert [r["pair"] for r in v["rows"]] == [None] + pairs
    assert not v["rows"][2]["accepted"]
    assert [c["outcomes"] for c in v["encounters"]] == [50, 60, 45]
    assert len(report["synthetic_unit_order_sensitivity"]) == 10
