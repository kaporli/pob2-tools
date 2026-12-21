"""Column type inference, PSG parsing and the extra manifest fields of scripts/client_dump.py (#337)."""
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import client_dump as cd  # noqa: E402
import test_client_dump as base  # noqa: E402

INFER = Path(__file__).resolve().parents[2] / "scripts/client_dump_infer.mjs"
NULL = 0xFEFEFEFE


def find_node():
    local = cd.default_tools() / "node_modules/node-win-x64/bin/node.exe"
    return str(local) if local.is_file() else shutil.which("node")


node = pytest.mark.skipif(find_node() is None, reason="node not available")


class Dat:
    """Builds a datc64 file: fixed rows, the 8 byte 0xBB marker, then variable data (offsets count from the marker)."""

    def __init__(self):
        self.var = bytearray(b"\xbb" * 8)
        self.rows = []
        self.starts = []

    def block(self, data):
        offset = len(self.var)
        self.starts.append(offset)
        self.var += data
        return offset

    def text(self, value):
        return self.block(value.encode("utf-16-le") + b"\0\0\0\0")

    def build(self):
        fixed = b"".join(self.rows)
        return struct.pack("<I", len(self.rows)) + fixed + bytes(self.var)


def array_cell(dat, packed, count):
    offset = dat.block(packed) if count else 8
    return struct.pack("<IIII", count, 0, offset, 0)


def run_infer(tmp_path, dat, mode, arg, starts=None):
    path = tmp_path / "t.datc64"
    path.write_bytes(dat.build())
    result = subprocess.run([find_node(), str(INFER), str(path), mode, str(arg)] + ([json.dumps(starts)] if starts else []), capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr.decode()
    return json.loads(result.stdout)


@node
def test_infer_integer_float_key_and_string_arrays(tmp_path):
    dat = Dat()
    ints = [[1, 2, 3], [], [-4, 5]]
    floats = [[0.5, 1.25], [2.5], []]
    keys = [[7], [NULL, 9], []]
    names = [["ab"], [], ["x", "yz"]]
    for r in range(3):
        row = array_cell(dat, struct.pack(f"<{len(ints[r])}i", *ints[r]), len(ints[r]))
        row += array_cell(dat, struct.pack(f"<{len(floats[r])}f", *floats[r]), len(floats[r]))
        row += array_cell(dat, b"".join(struct.pack("<QQ", k, NULL << 32 | NULL) if k == NULL else
                                          struct.pack("<QQ", k, 0) for k in keys[r]), len(keys[r]))
        offsets = [dat.text(n) for n in names[r]]
        row += array_cell(dat, b"".join(struct.pack("<Q", o) for o in offsets), len(names[r]))
        dat.rows.append(row)
    got = run_infer(tmp_path, dat, "array", 0, dat.starts)
    assert (got["type"], got["width"]) == ("i32", 4) and got["rows"] == ints
    assert "packed offset gaps" in got["evidence"]
    floats_got = run_infer(tmp_path, dat, "array", 16, dat.starts)
    # Small floats are indistinguishable from integers only if they look like small ints: these do not.
    assert floats_got["type"] == "f32" and floats_got["rows"] == floats
    key_got = run_infer(tmp_path, dat, "array", 32, dat.starts)
    assert key_got["type"] == "foreignrow" and key_got["rows"] == [[{"r": 7}], [None, {"r": 9}], []]
    string_got = run_infer(tmp_path, dat, "array", 48, dat.starts)
    assert string_got["type"] == "string" and string_got["rows"] == names


@node
def test_infer_empty_bool_and_failures(tmp_path):
    dat = Dat()
    dat.rows = [array_cell(dat, b"", 0) + array_cell(dat, b"\x01\x00\x01", 3), array_cell(dat, b"", 0) +
                array_cell(dat, b"", 0)]
    assert run_infer(tmp_path, dat, "array", 0, dat.starts) == {"empty": True}
    got = run_infer(tmp_path, dat, "array", 16, dat.starts)
    assert got["type"] == "bool" and got["rows"] == [[True, False, True], []]
    broken = Dat()
    broken.rows = [struct.pack("<IIII", 5, 0, 99999, 0)]
    assert "fail" in run_infer(tmp_path, broken, "array", 0)


@node
def test_infer_layout_finds_inserted_bytes(tmp_path):
    dat = Dat()
    for i in range(40):
        name = dat.text(f"name{i}")
        # schema: string, bool, i32. File has 4 extra bytes between the string and the bool.
        dat.rows.append(struct.pack("<Q", name) + b"\xde\xad\xbe\xef" + bytes([i % 2]) + struct.pack("<i", i))
    cols = [{"type": "string"}, {"type": "bool"}, {"type": "i32"}]
    got = run_infer(tmp_path, dat, "layout", json.dumps(cols))
    assert got["delta"] == 4 and got["at"] == 1 and got["tied"] == [1]
    assert run_infer(tmp_path, dat, "layout", json.dumps(cols + [{"type": "string"}])) is None


def test_parse_psg_roundtrip_and_failures():
    raw = bytes([3, 1]) + bytes(range(11)) + struct.pack("<I", 2) + struct.pack("<QQ", 10, 20)
    raw += struct.pack("<I", 1) + bytes([9]) * 17 + struct.pack("<I", 2)
    raw += struct.pack("<I", 100) + b"\1" * 8 + struct.pack("<I", 1) + struct.pack("<I", 200) + b"\0" * 4
    raw += struct.pack("<I", 200) + b"\2" * 8 + struct.pack("<I", 0)
    graph = cd.parse_psg(raw)
    assert (graph["version"], graph["variant"], graph["roots"]) == (3, 1, [10, 20])
    assert graph["groups"][0]["nodes"] == [{"id": 100, "pad": "01" * 8, "links": [200]},
                                           {"id": 200, "pad": "02" * 8, "links": []}]
    assert graph["groups"][0]["pad"] == "09" * 17 and graph["link_pads"] == []
    with pytest.raises(ValueError, match="trailing"):
        cd.parse_psg(raw + b"x")
    with pytest.raises(ValueError, match="truncated"):
        cd.parse_psg(raw[:-3])
    with pytest.raises(ValueError, match="version"):
        cd.parse_psg(bytes([4, 0]) + raw[2:])


def raw_runner(variant, psg):
    inner = base.runner(variant)

    def run(stage):
        inner(stage)
        raw_file = Path(stage) / "raw.json"
        raw = json.loads(raw_file.read_text())
        raw["inferred"] = {"columns": {"Mods": {"_col9": {"type": "i32", "width": 4, "elements": 3,
                                                          "evidence": "element width 4 from 1/1 packed offset gaps"},
                                                "_col10": {"type": "unknown", "evidence": "every row empty"}}},
                           "layouts": {"Broken": {"schema_width": 8, "row_width": 9, "extra_bytes": 1,
                                                  "inserted_before_column": 1, "tied_positions": [1]}}}
        raw["failures"]["columns"] = {}
        raw["failures"]["tables"].pop("Broken")
        raw["tables"]["Broken"]["rowCount"] = 1
        base.write_table(stage, "Broken", [base.column("Id", "string"), {**base.column("_extra1_0", "u8"),
                                                                        "inferred": "raw"}], [["b", 7]])
        raw["rawExports"] = {"psg": {"files": 1, "bytes": len(psg)}, "mtp": {"files": 2, "bytes": 5}}
        raw["unschemaedInfo"] = {}
        raw["absentNames"] = {"Missing": {"count": 0, "paths": []}}
        raw["skipped"] = {"dds": {"count": 3, "looks": "binary", "sampled": 3, "sample_resolved": 0},
                          "mtp": {"count": 2, "looks": "binary", "sampled": 2, "sample_resolved": 2}}
        raw_file.write_text(json.dumps(raw), encoding="utf-8")
        target = Path(stage) / "raw/metadata/a.psg"
        target.parent.mkdir(parents=True)
        target.write_bytes(psg)
    return run


def test_manifest_has_inferred_columns_layout_and_binary(tmp_path):
    psg = bytes([3, 0]) + bytes(11) + struct.pack("<I", 0) + struct.pack("<I", 0)
    out = tmp_path / "dump"
    dest = cd.build_dump(base.install(tmp_path), tmp_path, out, runner=raw_runner("a", psg), log=base.quiet)
    manifest = json.loads((dest / "manifest.json").read_text())
    counts = manifest["counts"]
    assert (counts["inferred_columns"], counts["empty_columns"], counts["inferred_layout_tables"]) == (1, 1, 1)
    assert counts["failed"] == 1 and counts["failed_columns"] == 0
    assert manifest["tables"]["Mods"]["inferred_columns"]["_col9"]["type"] == "i32"
    assert manifest["tables"]["Broken"]["inferred_layout"]["extra_bytes"] == 1
    assert manifest["binary_exports"]["parsed"]["psg"]["parsed"] == 1
    assert (dest / "parsed/psg.jsonl").read_text().count("\n") == 1
    assert manifest["remaining_binary"]["dds"]["status"] == "not exported"
    assert manifest["remaining_binary"]["mtp"]["status"] == "raw only, no parser"
    assert "psg" not in manifest["remaining_binary"]
    assert manifest["absent_tables"] == {"searched": 1, "found_in_index": {}}


def test_inferred_raw_cells_are_indexed_and_marked(tmp_path):
    psg = bytes([3, 0]) + bytes(11) + struct.pack("<I", 0) + struct.pack("<I", 0)
    dest = cd.build_dump(base.install(tmp_path), tmp_path, tmp_path / "dump", runner=raw_runner("a", psg),
                         log=base.quiet)
    hit = cd.search(dest, "7", table="Broken")["tables"]
    assert [(h["column"], h["row"], h["id"]) for h in hit] == [("_extra1_0", 0, "b")]
    assert cd.search(dest, "_extra1_0")["columns"][0]["type"] == "u8?"


def test_extra_text_rebuilds_once(tmp_path):
    out = tmp_path / "dump"
    cd.build_dump(base.install(tmp_path), tmp_path, out, runner=base.runner("a"), log=base.quiet)
    calls = []

    def counting(stage):
        calls.append(1)
        base.runner("a")(stage)
    cd.build_dump(base.install(tmp_path), tmp_path, out, runner=counting, extra_text=("mat",), log=base.quiet)
    cd.build_dump(base.install(tmp_path), tmp_path, out, runner=counting, extra_text=("mat",), log=base.quiet)
    assert len(calls) == 1
    assert "mat" in json.loads((out / "111/manifest.json").read_text())["text_extensions"]
