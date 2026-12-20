"""On-tree passive rows and connectivity (#303): the graph reader, the /4 snapshot, the opt-in checks. Synthetic data only;
the client run is in docs/evidence/P09/passive-tree/README.md."""
import base64
import copy
import struct
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent),
                str(Path(__file__).resolve().parents[1])]
import test_client_score as tcs  # noqa: E402
from hit4_fixtures import NODES, passive_snapshot  # noqa: E402

from pob2opt.catalog import passive_tree, passives  # noqa: E402
from pob2opt.combat import modifiers  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402


def psg(roots, graph):
    """A version 3 graph file: `graph` is {node: [linked nodes]}, all in one group."""
    out = struct.pack("<BBB", 3, 0, 2) + bytes([1, 12]) + struct.pack("<I", len(roots))
    out += b"".join(struct.pack("<Q", r) for r in roots)
    out += struct.pack("<I", 1) + struct.pack("<ffIIBI", 0.0, 0.0, 0, 0, 0, len(graph))
    for node, links in graph.items():
        out += struct.pack("<IIII", node, 0, 0, len(links)) + b"".join(struct.pack("<Ii", n, 0) for n in links)
    return out


# 1 is the Ranger and Huntress root; 2, 3, 4 a path from it; 5 hangs off 4; 6 is the Witch root joined to 4;
# 7 has no connection; 8 starts the ascendancy A1 (joined to the root 1) and 9 follows it; 10 belongs to an unused ascendancy.
GRAPH = {1: [2, 8], 2: [1, 3], 3: [2, 4], 4: [3, 5, 6], 5: [4], 6: [4], 7: [], 8: [1, 9], 9: [8, 10], 10: [9]}
ROOTS = [1, 6]


def raw(graph=GRAPH, roots=ROOTS):
    rows = [{"PassiveSkillGraphId": g, "Ascendancy": None, "IsAscendancyStartingNode": False, "Characters": []}
            for g in range(1, 12)]
    rows[0]["Characters"] = [0, 1]
    rows[5]["Characters"] = [2]
    rows[7].update(Ascendancy=0, IsAscendancyStartingNode=True)
    rows[8]["Ascendancy"] = 0
    rows[9]["Ascendancy"] = 1
    return {"binary": {passive_tree.GRAPH: base64.b64encode(psg(roots, graph)).decode()},
            "tables": {"PassiveSkills": rows,
                       "Ascendancy": [{"Id": "A1", "Name": "Real", "Disabled": False, "Character": 0},
                                      {"Id": "A2", "Name": "[DNT-UNUSED] Fisher", "Disabled": False, "Character": 1},
                                      {"Id": "A3", "Name": "Other", "Disabled": True, "Character": 2}],
                       "Characters": [{"Name": "Ranger"}, {"Name": "Huntress"}, {"Name": "Witch"}]}}


# ---------------------------------------------------------------- the graph file

def test_graph_is_read_whole():
    assert passive_tree.parse_graph(psg(ROOTS, GRAPH)) == {"roots": ROOTS, "nodes": GRAPH}


@pytest.mark.parametrize("mutate", [lambda b: b[:-1], lambda b: b + b"\0", lambda b: bytes([4]) + b[1:]])
def test_graph_refuses_a_file_that_does_not_parse_exactly(mutate):
    with pytest.raises(ValueError, match="passive graph"):
        passive_tree.parse_graph(mutate(psg(ROOTS, GRAPH)))


def test_graph_refuses_links_and_roots_outside_it():
    with pytest.raises(ValueError, match="leaves the graph"):
        passive_tree.parse_graph(psg(ROOTS, {**GRAPH, 5: [99]}))
    with pytest.raises(ValueError, match="root is not a node"):
        passive_tree.parse_graph(psg([99], GRAPH))


def test_project_tree_drops_unused_ascendancies_and_reads_starts():
    t = passive_tree.project_tree(raw())
    assert t["nodes"] == [1, 2, 3, 4, 5, 6, 7, 8, 9] and t["unused_ascendancies"] == ["A2", "A3"]
    assert [4, 6] in t["edges"] and [9, 10] not in t["edges"] and t["edges"] == sorted(t["edges"])
    assert t["starts"] == [{"node": 1, "characters": ["Huntress", "Ranger"]}, {"node": 6, "characters": ["Witch"]}]
    assert t["ascendancy_starts"] == [{"node": 8, "ascendancy": "A1"}]
    assert t["ascendancies"] == [{"ascendancy": "A1", "character": "Ranger", "nodes": [8, 9]}]


def test_project_tree_needs_the_graph_and_known_rows():
    with pytest.raises(ValueError, match="not found"):
        passive_tree.project_tree({"binary": {}, "tables": raw()["tables"]})
    r = raw()
    r["tables"]["PassiveSkills"] = r["tables"]["PassiveSkills"][:5]
    with pytest.raises(ValueError, match="not a PassiveSkills row"):
        passive_tree.project_tree(r)


# ---------------------------------------------------------------- the /4 snapshot

OPTIONS = {"characters": ["Ranger", "Huntress", "Witch"], "ascendancies": ["A1", "A2", "A3", "A4"], "class": [], "ascendancy": []}
TREE = {"graph": passive_tree.GRAPH, "unused_ascendancies": ["A2"], "nodes": [1, 2, 3, 4, 5, 6, 7, 8, 9],
        "edges": [[1, 2], [1, 8], [2, 3], [3, 4], [4, 5], [4, 6], [8, 9]],
        "starts": [{"node": 1, "characters": ["Huntress", "Ranger"]}, {"node": 6, "characters": ["Witch"]}],
        "ascendancy_starts": [{"node": 8, "ascendancy": "A1"}],
        "ascendancies": [{"ascendancy": "A1", "character": "Ranger", "nodes": [8, 9]},
                         {"ascendancy": "A4", "character": "Ranger", "nodes": [5]}]}


def snapshot(schema=passives.SCHEMA_TREE):
    snap = {**passive_snapshot(*NODES), "schema": schema, "overrides": OPTIONS}
    if schema == passives.SCHEMA_TREE:
        snap["tree"] = copy.deepcopy(TREE)
    return snap


def index(schema=passives.SCHEMA_TREE):
    snap = snapshot(schema)
    return passives.load(snap, content_hash(snap))


def test_load_reads_the_tree_and_older_schemas_have_none():
    ix = index()
    assert ix.tree.nodes == frozenset(range(1, 10)) and ix.tree.start["Ranger"] == 1 and ix.tree.detached(7)
    assert ix.tree.roots == frozenset({1, 6}) and ix.tree.ascendancy_start == {"A1": 8}
    assert index(passives.SCHEMA_OPTIONS).tree is None
    old = passive_snapshot(*NODES)
    assert passives.load(old, content_hash(old)).tree is None


def test_the_tree_section_is_validated():
    snap = snapshot()
    for mutate in (lambda t: t.pop("edges"), lambda t: t["nodes"].append(99), lambda t: t["nodes"].reverse(),
                   lambda t: t["edges"].append([9, 1]), lambda t: t["edges"].append([1, 2]),
                   lambda t: t["starts"][0].update(characters=["Nobody"]),
                   lambda t: t["ascendancy_starts"][0].update(ascendancy="Nope"),
                   lambda t: t["unused_ascendancies"].append("Nope"),
                   lambda t: t["unused_ascendancies"].append("A2"),
                   lambda t: t["starts"].pop(),                                   # Witch has no start
                   lambda t: t["ascendancies"][1].update(nodes=[8]),
                   lambda t: t["ascendancies"][1].update(character="Nobody"),
                   lambda t: t["ascendancies"][0].update(ascendancy="A2")):
        bad = copy.deepcopy(snap)
        mutate(bad["tree"])
        with pytest.raises(ValueError):
            passives.load(bad, content_hash(bad))
    stray = {**snapshot(passives.SCHEMA_OPTIONS), "tree": snap["tree"]}
    with pytest.raises(ValueError, match="invalid or stale"):
        passives.load(stray, content_hash(stray))
    missing = {k: v for k, v in snap.items() if k != "tree"}
    with pytest.raises(ValueError, match="invalid or stale"):
        passives.load(missing, content_hash(missing))


# ---------------------------------------------------------------- the checks

def test_on_tree_refuses_rows_the_tree_does_not_hold():
    ix = index()
    assert passives.node_modifiers(ix, [1, 2], tree="on-tree")["rows"]
    with pytest.raises(ValueError, match="passive node 17 is not on the passive tree"):
        passives.node_modifiers(ix, [2, 17, 18], tree="on-tree")
    assert passives.node_modifiers(ix, [2, 17])["rows"]      # the default reads every row, as before


def test_the_checks_need_the_tree_and_a_known_mode():
    with pytest.raises(ValueError, match="no tree"):
        passives.node_modifiers(index(passives.SCHEMA_OPTIONS), [2], tree="on-tree")
    with pytest.raises(ValueError, match="unknown tree check"):
        passives.node_modifiers(index(), [2], tree="yes")
    with pytest.raises(ValueError, match="unknown passive node"):
        passives.node_modifiers(index(), [999], tree="on-tree")


def reasons(allocated, character="Ranger", ascendancy=None, mode="connected"):
    return passive_tree.check(index().tree, allocated, mode, character, ascendancy)


def test_connected_walks_from_the_class_start():
    assert reasons([2, 3, 4, 5]) == []
    assert reasons([1, 2, 3]) == []                      # the start itself may be listed
    assert reasons([3, 4]) == ["passive node 3 is not connected to the Ranger start",
                               "passive node 4 is not connected to the Ranger start"]
    assert reasons([2, 4, 5]) == ["passive node 4 is not connected to the Ranger start",
                                  "passive node 5 is not connected to the Ranger start"]


def test_another_classes_root_is_not_walked_through():
    assert reasons([2, 3, 4, 6]) == ["passive node 6 is not connected to the Ranger start"]
    assert reasons([6, 4, 3, 2], character="Witch") == []
    assert reasons([4, 3], character="Witch") == [] and reasons([3, 2], character="Witch") != []


def test_detached_nodes_need_no_path():
    assert index().tree.detached(7) and reasons([7]) == [] and reasons([7, 2]) == []


def test_an_ascendancy_start_is_free_for_its_ascendancy_only():
    assert reasons([9], ascendancy="A1") == []
    assert reasons([9]) == ["passive node 9 is not connected to the Ranger start"]
    assert reasons([8, 9]) == []                         # allocated explicitly
    with pytest.raises(ValueError, match="unknown ascendancy"):
        reasons([9], ascendancy="A2")


def test_ascendancy_nodes_must_belong_to_the_character_and_one_ascendancy():
    assert reasons([9], ascendancy="A1") == [] and reasons([8, 9]) == [] and reasons([2, 3, 4, 5]) == []
    # Huntress shares the Ranger root but A1 is a Ranger ascendancy
    assert reasons([9], character="Huntress", ascendancy="A1") == [
        "ascendancy A1 does not belong to Huntress", "passive node 9 is of ascendancy A1, which does not belong to Huntress"]
    assert reasons([8], character="Huntress") == ["passive node 8 is of ascendancy A1, which does not belong to Huntress"]
    assert reasons([2, 3, 4, 5, 8, 9]) == ["passive nodes of more than one ascendancy: A1, A4"]
    assert reasons([2, 3, 4, 5, 8, 9], ascendancy="A1") == ["passive node 5 is of ascendancy A4, not A1"]
    assert reasons([9], character="Witch", ascendancy="A1") == [
        "ascendancy A1 does not belong to Witch", "passive node 9 is of ascendancy A1, which does not belong to Witch"]


def test_connected_needs_a_known_character_and_on_tree_comes_first():
    with pytest.raises(ValueError, match="unknown character"):
        reasons([2], character="Nobody")
    with pytest.raises(ValueError, match="unknown character"):
        reasons([2], character=None)
    assert reasons([2, 17]) == ["passive node 17 is not on the passive tree"]
    assert reasons([17], character=None, mode="on-tree") == ["passive node 17 is not on the passive tree"]


def test_collect_passes_the_check_on():
    ix = index()
    with pytest.raises(ValueError, match="not on the passive tree"):
        modifiers.collect(ix, None, [], (2, 17), (), tree="on-tree")
    with pytest.raises(ValueError, match="not connected"):
        modifiers.collect(ix, None, [], (3,), (), character="Ranger", tree="connected")


# ---------------------------------------------------------------- the whole-build score

def tree_scorer(monkeypatch, mode):
    monkeypatch.setattr(tcs, "passive_snapshot", lambda *nodes: snapshot())
    engine, costs = tcs.attack_engine()
    return cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, tree=mode)


def test_the_score_refuses_off_tree_builds_only_when_asked(monkeypatch):
    plain = tree_scorer(monkeypatch, "")
    off = plain.score(tcs.build(nodes=(2, 17)), tcs.profile())
    assert off.status != "refused" and off.rule == plain.rule and "tree" not in off.rule
    on = tree_scorer(monkeypatch, "on-tree")
    got = on.score(tcs.build(nodes=(2, 17)), tcs.profile())
    assert got.status == "refused" and got.rule == plain.rule + "+tree" and got.reasons == (
        "passives: passive node 17 is not on the passive tree",)
    assert on.score(tcs.build(nodes=(2, 3)), tcs.profile()).status != "refused"


def test_the_connected_rule_is_named_and_needs_the_tree(monkeypatch):
    s = tree_scorer(monkeypatch, "connected")
    assert s.rule.endswith("+tree-connected")
    assert s.score(tcs.build(nodes=(2, 3)), tcs.profile()).status != "refused"
    got = s.score(tcs.build(nodes=(3,)), tcs.profile())
    assert got.status == "refused" and got.reasons == ("passives: passive node 3 is not connected to the Ranger start",)
    monkeypatch.undo()
    engine, costs = tcs.attack_engine()
    with pytest.raises(ValueError, match="catalog.passives/4"):
        cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, tree="on-tree")
    with pytest.raises(ValueError, match="unknown tree check"):
        cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, tree="nope")
