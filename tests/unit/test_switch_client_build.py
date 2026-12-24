"""The tools that move the pins to another client build (`scripts/switch_client_build.py`, `client_build_*.py`): the parts that need no client."""
import json
import re
import sqlite3
from types import SimpleNamespace

import client_build_addresses as addresses
import client_build_captures as captures
import pytest
import switch_client_build as tool


@pytest.fixture
def tree(tmp_path, monkeypatch):
    monkeypatch.setattr(tool, "ROOT", tmp_path)
    monkeypatch.setattr(tool, "code", lambda: sorted(tmp_path.glob("*.py")))
    return tmp_path


def test_only_the_pins_in_the_table_move(tree):
    a, b, c = "a" * 64, "b" * 64, "c" * 64
    (tree / "one.py").write_bytes(f'X = "{a}"  # build 27491293\r\nY = "{c}"  # build 27491293\r\n'.encode())
    (tree / "two.py").write_bytes(f'Z = "{c}"\n'.encode())
    assert tool.replace({a: b}) == {"one.py": 1}
    assert (tree / "one.py").read_bytes() == f'X = "{b}"  # build 27615557\r\nY = "{c}"  # build 27491293\r\n'.encode()  # line ends stay
    assert (tree / "two.py").read_bytes() == f'Z = "{c}"\n'.encode()


@pytest.mark.parametrize("text", ['{\n "a": 1,\n "b": [\n  2\n ]\n}\n', '{"b":1,"a":"\u00e9"}', '{"a": 1, "b": 2}\n', '{"a":"\\u00e9"}'])
def test_a_snapshot_is_written_in_the_layout_it_had(text):
    kw, end = tool.layout(text)
    assert json.dumps(json.loads(text), **kw) + end == text


def test_the_address_table_is_sorted_and_names_each_address_once():
    rows = [line.split(",") for line in tool.TABLE.read_text(encoding="utf-8").splitlines()]
    assert rows.pop(0) == ["old", "new", "rule"]
    old = [int(r[0], 16) for r in rows]
    assert old == sorted(set(old))
    assert all(re.fullmatch(r"0x[0-9a-f]+", r[1]) or r[2] == "inlined in its caller" for r in rows)


def test_the_new_rules_cite_the_new_address_of_the_old_function():
    rows = dict(line.split(",")[:2] for line in tool.TABLE.read_text(encoding="utf-8").splitlines()[1:])
    assert [rows[x] for x in ("0x265fb30", "0x2793cc0", "0x27bdeb0", "0x1ed2320")] == ["0x2674060", "0x27a84b0", "0x27d2490", "0x1ee2e50"]


def test_a_script_is_moved_to_the_new_addresses(tree, monkeypatch):
    table = tree / "addresses-27491293-27615557.csv"
    table.write_text("old,new,rule\n0x265fb30,0x2674060,changed\n", encoding="utf-8")
    monkeypatch.setattr(tool, "TABLE", table)
    f = tree / "check.py"
    f.write_text('BUILD = "27491293"\nA = "0x265fb30"\nB = 0x1234567\n', encoding="utf-8")
    tool.readdress(type("A", (), {"files": [f]}))
    assert f.read_text(encoding="utf-8") == 'BUILD = "27615557"\nA = "0x2674060"\nB = 0x1234567\n'


# ---------------------------------------------------------------- the comparison before a pin is written

def snap(rows, **more):
    return {"schema": "s/1", "sources": {"steam_build": "1", "files": [1, 2]}, "rows": [{"id": f"r{i}", "v": v} for i, v in enumerate(rows)], **more}


def compared(monkeypatch, old, new, label="one"):
    monkeypatch.setattr(captures, "capture", lambda spec, install, tools: {"old": old, "new": new}[install])
    return captures.compare((label, None, "old", "new", "tools", 5))[1]


def test_the_comparison_counts_rows_and_names_the_keys(monkeypatch):
    got = compared(monkeypatch, snap([1, 2, 3], names=["b", "a"]), snap([1, 5, 3, 4], names=["a", "b"], extra={"x": 1}))
    assert got["tables"] == {"rows": [3, 4], "names": [2, 2], "extra": [0, 1]}  # the sources are no table
    assert got["keys"]["changed"] == ["rows/r1/v", "names"] and got["keys"]["added"] == ["rows/r3", "extra"] and not got["alarms"]
    bag = compared(monkeypatch, snap([], names=list("abcdefghij")), snap([], names=list("jihgfedcbz")))
    assert bag["kinds"] == {"removed": 1, "added": 1} and bag["keys"]["removed"] == ['names/"a"']


@pytest.mark.parametrize("n,stops", [(10, False), (8, False), (7, True), (0, True)])
def test_a_table_that_loses_more_than_a_fifth_is_an_alarm(monkeypatch, n, stops):
    alarms = compared(monkeypatch, snap(range(10)), snap(range(n)))["alarms"]
    assert bool(alarms) is stops and all("rows" in a for a in alarms)


def test_a_small_a_missing_and_a_refused_table(monkeypatch):
    assert not compared(monkeypatch, snap(range(9)), snap(range(1)))["alarms"]  # nine rows are too few to judge a share
    assert compared(monkeypatch, snap([1]), snap([]))["alarms"] == ["rows is empty, had 1 rows"]
    gone = snap([1])
    del gone["rows"]
    assert compared(monkeypatch, snap([1]), gone)["alarms"] == ["rows is gone, had 1 rows"]
    parts = compared(monkeypatch, {"damage": snap([1])}, {"damage": snap([])}, label="deployables:captures v4")
    assert parts["alarms"] == ["damage/rows is empty, had 1 rows"]

    def broken(spec, install, tools):
        if install == "new":
            raise ValueError("a column is gone")
        return snap([1])
    monkeypatch.setattr(captures, "capture", broken)
    assert "a column is gone" in captures.compare(("one", None, "old", "new", "tools", 5))[1]["alarms"][0]


def test_no_pin_is_written_until_the_alarm_is_accepted_by_name(tree, monkeypatch):
    a, b = "a" * 64, "b" * 64
    (tree / "one.py").write_text(f'X = "{a}"\n', encoding="utf-8")
    pins = tree / "pins.json"
    pins.write_text(json.dumps({"gear": [a, b]}), encoding="utf-8")
    monkeypatch.setattr(captures, "report", lambda *x, **k: {"gear": ["mods is empty, had 9 rows"], "lexicon": ["texts is gone, had 3 rows"]})
    monkeypatch.setattr(tool, "snapshots", lambda pins: {})
    monkeypatch.setattr(tool, "pinned_values", lambda *x: None)
    monkeypatch.setattr(tool, "sweep", lambda *x: {"gear": {"": b}})
    monkeypatch.setattr(captures, "jobs", dict)

    def renew(*accept, write=True):
        return tool.renew(SimpleNamespace(old="old", new="new", tools="tools", pins=pins, jobs=1, write=write, accept=list(accept)))
    for accept in ((), ("gear",), ("gear", "lexicon", "other")):  # an alarm nobody accepted, or a name that has none
        assert renew(*accept) == 1 and a in (tree / "one.py").read_text(encoding="utf-8")
    assert renew("gear", "lexicon", write=False) == 0 and a in (tree / "one.py").read_text(encoding="utf-8")
    assert renew("gear", "lexicon") == 0 and b in (tree / "one.py").read_text(encoding="utf-8")


# ---------------------------------------------------------------- the address table

def test_the_table_says_what_was_read_by_hand():
    rows, by_hand = {int(r["old"], 16): r for r in addresses.rows_of(addresses.TABLE)}, addresses.read(addresses.READ)
    assert {a: rows[a]["rule"] for a in by_hand} == {a: verdict for a, (_, verdict) in by_hand.items()}
    assert all(rows[a]["new"] == new for a, (new, _) in by_hand.items() if new)
    # the functions of the rearmed trap, and an address inside one of them
    assert [rows[a]["rule"].split(" (")[0] for a in (0x1ed11f0, 0x1ed121e, 0x1ed1760, 0x1ed2320)] == ["changed"] * 4


def pairs(*rows):
    db = sqlite3.connect(":memory:")
    db.execute("create table pair(old int primary key, new int, old_size int, new_size int, class text, how text, why text, stats int)")
    db.execute("create table frag(start int primary key, stop int, func int)")
    for old, new, size, kind in rows:
        db.execute("insert into pair values(?,?,?,?,?,'','',0)", (old, new, size, size, kind))
        db.execute("insert into frag values(?,?,?)", (old, old + size, old))
    return db


def test_a_row_comes_from_the_pair_and_the_verdict():
    db = pairs((0x20000, 0x30000, 64, "moved"), (0x20100, 0x30200, 64, "changed"), (0x20200, None, 64, "unmatched"), (0x20300, 0x30300, 64, "registers"))
    read = {0x20100: ("", "changed"), 0x20200: ("", addresses.INLINED), 0x40000: ("0x50000", "constant")}
    want = [0x20000, 0x20010, 0x20100, 0x20110, 0x20200, 0x20310, 0x40000]
    assert addresses.table(want, db, read) == [
        ("0x20000", "0x30000", "same"), ("0x20010", "0x30010", "same"), ("0x20100", "0x30200", "changed"), ("0x20110", "0x30200", "changed" + addresses.INSIDE),
        ("0x20200", "", addresses.INLINED), ("0x20310", "0x30300", "same" + addresses.INSIDE), ("0x40000", "0x50000", "constant")]
    with pytest.raises(ValueError, match="no verdict.*0x20100"):  # a changed function nobody read is never "same"
        addresses.table([0x20100], db, {})
    with pytest.raises(ValueError, match="0x60000"):
        addresses.table([0x60000], db, {})
    assert addresses.table([0x60000, 0x20], db, {}, strict=False) == []
