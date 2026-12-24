"""The tool that moves the pins to another client build (`scripts/switch_client_build.py`): the parts that need no client."""
import json
import re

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
