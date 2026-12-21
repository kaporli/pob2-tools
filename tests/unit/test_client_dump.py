"""scripts/client_dump.py on synthetic fixtures: csd parsing, build, search, show and diff."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts")]
import client_dump as cd  # noqa: E402

pytestmark = pytest.mark.skipif(not cd.has_fts5(), reason="sqlite without FTS5")

CSD = (
    'include "Data/StatDescriptions/base.csd"\n'
    "\n"
    "no_description hidden_stat\n"
    "\n"
    "description\n"
    "\t1 base_life_+%\n"
    "\t2\n"
    '\t\t# "{0}% increased life"\n'
    '\t\t1|# "{0}% more life, \\"quoted\\"" negate 1 divide_by_ten_1dp_if_required 1\n'
    '\tlang "French"\n'
    "\t1\n"
    '\t\t# "{0}% de vie en plus"\n'
    "\n"
    "description\n"
    "\t2 attack_min attack_max\n"
    "\t1\n"
    '\t\t# # "Adds {0} to {1} damage" per_minute_to_per_second 1\n'
)


def column(name, type_="i32", array=False, ref=None):
    return {"name": name, "type": type_, "array": array, "ref": ref}


def write_table(stage, name, columns, rows):
    path = Path(stage) / "tables" / f"{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps({"columns": columns, "rowCount": len(rows)}) + "\n")
        for row in rows:
            handle.write(json.dumps(row) + "\n")


def write_text(stage, ext, files):
    path = Path(stage) / "text" / f"{ext}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for name, text in files.items():
            digest = hashlib.sha256(text.encode()).hexdigest()
            handle.write(json.dumps({"p": name, "h": digest, "t": text}) + "\n")


def runner(variant):
    """Fake export. Variant a is the old build, b a later one."""
    def run(stage):
        mods = [["Id1", {"r": 0, "id": "Strong"}, 25, 0.35],
                ["Id2", {"r": 1, "id": "Weak"}, 6075, 0.5]]
        popups = [["Recoup", "Recoup recovers damage taken over 8 seconds."],
                  ["Power", "Power is a monster stat."]]
        ot = {"metadata/a.ot": "class A\nattack_speed = 1.5\r\nspecial_mod_6075\n"}
        if variant == "b":
            mods[1][2] = 7000
            mods.append(["Id3", None, 1, 1.0])
            popups[0][1] = "Recoup recovers damage taken over 4 seconds."
            ot["metadata/a.ot"] = "class A\nattack_speed = 1.6\n"
            ot["metadata/b.ot"] = "new file\n"
            write_table(stage, "NewTable", [column("Id", "string")], [["x"]])
        write_table(stage, "Mods", [column("Id", "string"), column("Stat", "foreignrow", ref="Stats"),
                                    column("Weight"), column("Crit", "f32")], mods)
        write_table(stage, "Stats", [column("Id", "string")], [["Strong"], ["Weak"]])
        write_table(stage, "MonsterVarieties", [column("Id", "string"),
                                                column("Special_Mods", "foreignrow", True, "Mods")],
                    [["Metadata/Spirit", [{"r": 1, "id": "Id2"}]], ["Metadata/Other", []]])
        write_table(stage, "KeywordPopups", [column("Id", "string"), column("Definition", "string")], popups)
        write_text(stage, "ot", ot)
        write_text(stage, "csd", {"data/statdescriptions/a.csd": CSD})
        names = {p.stem for p in (Path(stage) / "tables").glob("*.jsonl")}
        files = {}
        for ext in ("ot", "csd"):
            for line in (Path(stage) / "text" / f"{ext}.jsonl").read_text("utf-8").splitlines():
                record = json.loads(line)
                files[record["p"]] = record["h"]
        counts = {n: json.loads((Path(stage) / "tables" / f"{n}.jsonl").open(encoding="utf-8").readline())["rowCount"]
                  for n in names}
        raw = {"tables": {n: {"columns": [{}], "rowCount": counts.get(n)} for n in sorted(names | {"Missing", "Broken"})},
               "failures": {"tables": {"Missing": "table file not in the bundle index",
                                       "Broken": "row width mismatch 8/9"},
                            "columns": {"Mods": {"_col9": "array of unknown element type, not readable"}}},
               "unschemaed": [], "textCounts": {"ot": len(ot), "csd": 1},
               "binaryInTextFormats": {"counts": {}, "samples": {}},
               "skipped": {"dds": {"count": 3, "looks": "binary"}}, "bundles": {"_.index.bin": "00"},
               "files": files, "schema_hash": "x", "pathCount": 10}
        (Path(stage) / "raw.json").write_text(json.dumps(raw), encoding="utf-8")
    return run


def install(tmp_path, build="111", index=b"index", flags="4"):
    root = tmp_path / "steam/steamapps/common/Path of Exile 2"
    (root / "Bundles2").mkdir(parents=True, exist_ok=True)
    (root / "Bundles2/_.index.bin").write_bytes(index)
    (tmp_path / "steam/steamapps/appmanifest_2694490.acf").write_text(
        '"AppState"\n{\n\t"appid"\t\t"2694490"\n\t"installdir"\t\t"Path of Exile 2"\n'
        f'\t"StateFlags"\t\t"{flags}"\n\t"buildid"\t\t"{build}"\n}}\n', encoding="utf-8")
    return root


def quiet(*_):
    pass


@pytest.fixture
def dumped(tmp_path):
    out = tmp_path / "dump"
    dest = cd.build_dump(install(tmp_path), tmp_path, out, runner=runner("a"), log=quiet)
    return tmp_path, out, dest


def test_parse_csd():
    entries = cd.parse_csd(CSD, "a.csd")
    assert entries[0] == {"file": "a.csd", "line": 1, "include": "Data/StatDescriptions/base.csd"}
    assert entries[1]["no_description"] and entries[1]["stats"] == ["hidden_stat"]
    life = entries[2]
    assert life["stats"] == ["base_life_+%"] and life["line"] == 5
    first, second, french = life["variants"]
    assert first["text"] == "{0}% increased life" and first["handlers"] == []
    assert second["conds"] == ["1|#"] and second["text"] == '{0}% more life, "quoted"'
    assert second["handlers"] == [["negate", "1"], ["divide_by_ten_1dp_if_required", "1"]]
    assert french["lang"] == "French" and french["text"] == "{0}% de vie en plus"
    assert first["lang"] == "English" and first["line"] == 8
    attack = entries[3]
    assert attack["stats"] == ["attack_min", "attack_max"] and attack["variants"][0]["conds"] == ["#", "#"]


def test_build_manifest_and_idempotence(dumped, tmp_path):
    tmp_path, out, dest = dumped
    manifest = json.loads((dest / "manifest.json").read_text())
    assert manifest["build"] == "111"
    assert manifest["counts"]["tables"] == 6 and manifest["counts"]["failed"] == 2
    assert manifest["tables"]["Missing"]["status"] == "absent"
    assert manifest["tables"]["Broken"]["status"] == "failed"
    assert manifest["tables"]["Mods"]["rows"] == 2 and len(manifest["tables"]["Mods"]["sha256"]) == 64
    assert "_col9" in manifest["tables"]["Mods"]["failed_columns"]
    assert manifest["text"]["ot"]["files"] == 1 and manifest["descriptions"]["entries"] == 4
    assert manifest["skipped_formats"]["dds"]["count"] == 3

    def boom(stage):
        raise AssertionError("must not run")
    assert cd.build_dump(install(tmp_path), tmp_path, out, runner=boom, log=quiet) == dest
    cd.build_dump(install(tmp_path), tmp_path, out, runner=runner("a"), force=True, log=quiet)
    assert json.loads((dest / "manifest.json").read_text())["tables"] == manifest["tables"]
    assert not (out / "111.partial").exists()


def test_refuses_to_mix_builds_and_unfinished_installs(dumped, tmp_path):
    tmp_path, out, dest = dumped
    with pytest.raises(ValueError, match="mix builds"):
        cd.build_dump(install(tmp_path, index=b"patched"), tmp_path, out, runner=runner("a"), log=quiet)
    (out / "222").mkdir()
    (out / "222/stray").write_text("x")
    with pytest.raises(ValueError, match="without a manifest"):
        cd.build_dump(install(tmp_path, build="222"), tmp_path, out, runner=runner("a"), log=quiet)
    with pytest.raises(ValueError, match="incomplete"):
        cd.steam_build(install(tmp_path, flags="1026"))


def test_search_number_reference_and_tolerance(dumped):
    _, _, dest = dumped
    hit = cd.search(dest, "6075")["tables"]
    assert [(h["table"], h["column"], h["row"], h["kind"]) for h in hit] == [("Mods", "Weight", 1, "number")]
    assert hit[0]["id"] == "Id2"
    ref = cd.search(dest, "1", table="MonsterVarieties", column="Special_Mods")["tables"]
    assert ref[0]["kind"] == "ref" and ref[0]["target"] == "Mods[1]" and ref[0]["target_id"] == "Id2"
    assert ref[0]["id"] == "Metadata/Spirit"
    assert cd.search(dest, "0.34", scope="tables")["counts"]["table_hits"] == 0
    near = cd.search(dest, "0.34", tol=0.02, table="Mods")["tables"]
    assert [(h["column"], h["row"], h["value"]) for h in near] == [("Crit", 0, 0.35)]
    assert cd.search(dest, "0.35", table="Mods")["tables"][0]["row"] == 0


def test_search_text_ids_columns_and_files(dumped):
    _, _, dest = dumped
    phrase = cd.search(dest, "over 8 seconds", scope="tables")["tables"]
    assert [(h["table"], h["column"], h["id"]) for h in phrase] == [("KeywordPopups", "Definition", "Recoup")]
    by_id = cd.search(dest, "Id2", scope="tables")["tables"]
    assert {(h["table"], h["column"], h["kind"]) for h in by_id} == {
        ("Mods", "Id", "text"), ("MonsterVarieties", "Special_Mods", "id-of-reference")}
    cols = cd.search(dest, "weight")["columns"]
    assert cols == [{"table": "Mods", "column": "Weight", "type": "i32", "ref": None, "rows": 2,
                     "top_values": [[25, 1], [6075, 1]]}]
    named = cd.search(dest, "KeywordPopups")["named_tables"]
    assert named[0]["rows"] == 2 and named[0]["first_rows"][0]["Id"] == "Recoup"
    lines = cd.search(dest, "special_mod_6075", scope="files")["files"]
    assert lines == [{"file": "metadata/a.ot", "line": 3, "text": "special_mod_6075"}]
    csd = cd.search(dest, "more life")["files"]
    assert csd[0]["file"] == "data/statdescriptions/a.csd" and csd[0]["line"] == 9
    found = cd.search(dest, "attack", prefix=True, scope="files")["files"]
    assert [h["file"] for h in found] == ["data/statdescriptions/a.csd", "metadata/a.ot"]
    assert "base_life" in cd.format_search(cd.search(dest, "base_life", prefix=True, scope="files"), 5)
    with pytest.raises(ValueError):
        cd.search(dest, "1", table="Nope")


def test_show_rows(dumped):
    _, _, dest = dumped
    rows = cd.show_rows(dest, "MonsterVarieties", "spirit", ["Special_Mods"])
    assert rows == [{"row": 0, "Special_Mods": [{"r": 1, "id": "Id2"}]}]
    assert cd.show_rows(dest, "Mods", 1, ["Id"]) == [{"row": 1, "Id": "Id2"}]


def test_diff(tmp_path):
    out = tmp_path / "dump"
    a = cd.build_dump(install(tmp_path, "111"), tmp_path, out, runner=runner("a"), log=quiet)
    b = cd.build_dump(install(tmp_path, "112", index=b"new"), tmp_path, out, runner=runner("b"), log=quiet)
    report = cd.diff_dumps(a, b)
    assert report["tables_added"] == ["NewTable"] and report["tables_removed"] == []
    assert sorted(report["tables_changed"]) == ["KeywordPopups", "Mods"]
    mods = report["tables_changed"]["Mods"]
    assert mods["keyed_by"] == "Id" and mods["added"] == ["Id3"] and mods["removed"] == []
    assert mods["changed"] == [{"key": "Id2", "changes": [["Weight", 6075, 7000]]}]
    assert report["files_added"] == ["metadata/b.ot"] and report["files_removed"] == []
    assert list(report["files_changed"]) == ["metadata/a.ot"]
    assert report["files_changed"]["metadata/a.ot"]["added_lines"] >= 1
    text = cd.format_diff(report)
    assert "~ table Mods" in text and "Weight: 6075 -> 7000" in text and "+ file metadata/b.ot" in text
    same = cd.diff_dumps(a, a)
    assert not same["tables_changed"] and not same["files_changed"]


def test_cli(dumped, capsys):
    _, out, _ = dumped
    assert cd.main(["search", "6075", "--root", str(out), "--scope", "tables"]) == 0
    assert "Mods.Weight row 1" in capsys.readouterr().out
    assert cd.main(["search", "x", "--root", str(out / "missing")]) == 2
