"""Full local dump of the installed Path of Exile 2 client data, with a search index and a patch diff.

    python scripts/client_dump.py build
    python scripts/client_dump.py search <term> [--tol 0.01] [--table T] [--scope tables|files]
    python scripts/client_dump.py show <table> [--row N|IdText] [--column C]
    python scripts/client_dump.py diff <buildA> <buildB>

The dump lives outside the repo (default %LOCALAPPDATA%/pob2-client-dump/<steam build>/). Only manifest.json is
meant for the repo. See docs/specs/client-dump.md.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE_SCRIPT = ROOT / "scripts/client_dump.mjs"
SCHEMA_VERSION = 1
APPID = "2694490"
SCHEMA_SHA256 = "b7b9b258b4eab7631890c5d75814ca0b4b25aaea7470f6549ee0fbad80e0006c"
TOOL_VERSIONS = {"node-win-x64": "22.16.0", "ooz-wasm": "2.0.0",
                 "pathofexile-dat": "16.1.1", "pathofexile-dat-schema": "8.0.0"}
# Text formats exported (content is sniffed, files that turn out binary are listed, not exported).
TEXT_EXTENSIONS = ("ot", "otc", "it", "ais", "act", "ao", "aoc", "csd", "et", "epk", "trl", "dgr", "env", "gt", "gft",
                   "tsi", "rs", "tmo", "tst", "mtd", "ecf", "cht", "ddt", "clt", "toy", "dlp", "dct", "ui", "geal",
                   "hideout", "atlas", "txt", "xml", "h", "atl", "ffx", "fgp", "filter", "hlsl", "inc", "json", "tgr", "tmd")
# Text formats the client has but the default build leaves out (about 3 GB, rendering assets). Add with --extra-text.
OPTIONAL_TEXT_EXTENSIONS = ("mat", "pet", "fxgraph", "arm")


def local_app_data():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")


def default_root():
    return local_app_data() / "pob2-client-dump"


def default_tools():
    return local_app_data() / "pob2-chayula-audit/client-v1"


def default_install():
    return Path("C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2")


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def steam_build(install):
    """Steam build id of a finished installation, from appmanifest_2694490.acf above common/."""
    install = Path(install)
    manifest = install.parent.parent / f"appmanifest_{APPID}.acf"
    if not manifest.is_file():
        raise ValueError(f"expected Steam appmanifest_{APPID}.acf above common/")
    values = dict(re.findall(r'"([^"]+)"\s+"([^"]+)"', manifest.read_text(encoding="utf-8")))
    if values.get("appid") != APPID or values.get("installdir") != install.name:
        raise ValueError("Steam manifest does not match installation")
    if values.get("StateFlags") != "4" or not values.get("buildid"):
        raise ValueError("Steam build incomplete or updating")
    if not (install / "Bundles2/_.index.bin").is_file():
        raise ValueError("missing Bundles2/_.index.bin, select the Path of Exile 2 Steam directory")
    return values["buildid"]


# ---------------------------------------------------------------- stat description files (.csd)

_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|(\S+)')


def _tokens(line):
    return [(m.group(1) if m.group(2) is None else m.group(2), m.group(2) is None) for m in _TOKEN.finditer(line)]


def _variant(line, n_stats, number, lang):
    toks = _tokens(line)
    quoted = next((i for i, (_, q) in enumerate(toks) if q), None)
    head = [t for t, _ in toks[: quoted if quoted is not None else len(toks)]]
    out = {"lang": lang, "line": number, "conds": head[:n_stats], "flags": head[n_stats:]}
    if quoted is None:
        out["text"] = None
        return out
    out["text"] = toks[quoted][0].replace('\\"', '"')
    handlers = []
    for tok, _ in toks[quoted + 1:]:
        if re.fullmatch(r"-?\d+(\.\d+)?", tok) and handlers:
            handlers[-1].append(tok)
        else:
            handlers.append([tok])
    out["handlers"] = handlers
    return out


def parse_csd(text, path=""):
    """Parse a stat description file into entries. Lines are 1-based. Every language block is kept.

    Entry: {file, line, stats, no_description, variants: [{lang, line, conds, flags, text, handlers}]}
    plus a file level {"include": ...} record per include line.
    """
    entries = []
    entry = None
    state = None          # None, "header", "body"
    n_stats = 0
    remaining = 0
    lang = "English"
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.strip()
        if not line:
            continue
        if state is None or (entry is not None and remaining == 0 and re.match(
                r"(description|no_description|no_identifiers|include)\b", line)):
            word = line.split()[0]
            if word == "include":
                entries.append({"file": path, "line": number, "include": _tokens(line)[1][0]})
            elif word == "no_description":
                entries.append({"file": path, "line": number, "stats": line.split()[1:], "no_description": True,
                                "variants": []})
                entry, state = None, None
                continue
            elif word == "description":
                entry = {"file": path, "line": number, "stats": [], "no_description": False, "variants": []}
                entries.append(entry)
                state, lang, remaining = "header", "English", 0
                continue
            else:
                entries.append({"file": path, "line": number, "unparsed": line})
                continue
            entry, state = None, None
            continue
        if state == "header":
            parts = line.split()
            if parts[0].isdigit() and len(parts) > 1:
                n_stats = int(parts[0])
                entry["stats"] = parts[1: 1 + n_stats]
                state = "body"
            else:
                entry.setdefault("unparsed", []).append([number, line])
            continue
        if state == "body":
            if line.startswith("lang "):
                lang = _tokens(line)[1][0]
                remaining = 0
            elif remaining == 0 and re.fullmatch(r"\d+", line):
                remaining = int(line)
            elif remaining > 0:
                entry["variants"].append(_variant(line, n_stats, number, lang))
                remaining -= 1
            else:
                entry.setdefault("unparsed", []).append([number, line])
    return entries


# ---------------------------------------------------------------- build

def run_node(stage, install, tools, extensions=TEXT_EXTENSIONS):
    node = Path(tools) / "node_modules/node-win-x64/bin/node.exe"
    if not node.is_file():
        node = shutil.which("node")
        if not node:
            raise ValueError("node not found in the tools directory or on PATH")
    cmd = [str(node), "--max-old-space-size=4000", str(NODE_SCRIPT), str(install), str(tools), str(stage),
           ",".join(extensions)]
    result = subprocess.run(cmd, capture_output=True, timeout=3600)
    if result.returncode:
        raise ValueError("export failed: " + result.stderr.decode(errors="replace")[-2000:])


def check_tools(tools):
    tools = Path(tools)
    for package, version in TOOL_VERSIONS.items():
        meta = tools / "node_modules" / package / "package.json"
        if not meta.is_file() or json.loads(meta.read_bytes())["version"].removeprefix("v") != version:
            raise ValueError(f"expected {package}@{version} in tools directory")
    if sha256_file(tools / "schema.json") != SCHEMA_SHA256:
        raise ValueError("unapproved DAT schema digest")


def _jsonl(path):
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            yield json.loads(line)


def write_descriptions(stage):
    """descriptions.jsonl: every .csd parsed into entries."""
    count = {"files": 0, "entries": 0, "variants": 0}
    csd = Path(stage) / "text/csd.jsonl"
    with open(Path(stage) / "descriptions.jsonl", "w", encoding="utf-8") as out:
        if csd.is_file():
            for record in _jsonl(csd):
                count["files"] += 1
                for entry in parse_csd(record["t"], record["p"]):
                    count["entries"] += 1
                    count["variants"] += len(entry.get("variants", ()))
                    out.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return count


def parse_psg(raw):
    """Passive skill graph (.psg): version, roots, groups of nodes with their links. Raises ValueError if it does not fit."""
    pos = 0

    def read(fmt):
        nonlocal pos
        size = struct.calcsize("<" + fmt)
        if pos + size > len(raw):
            raise ValueError(f"truncated at byte {pos}")
        pos += size
        return struct.unpack_from("<" + fmt, raw, pos - size)

    def skip(n):
        nonlocal pos
        if pos + n > len(raw):
            raise ValueError(f"truncated at byte {pos}")
        pos += n
        return raw[pos - n: pos].hex()

    version, variant = read("BB")
    if version != 3:
        raise ValueError(f"unsupported version {version}")
    header_pad = skip(11)
    roots = [read("Q")[0] for _ in range(read("I")[0])]
    groups, link_pads = [], []
    for _ in range(read("I")[0]):
        pad = skip(17)
        nodes = []
        for _ in range(read("I")[0]):
            node = read("I")[0]
            node_pad = skip(8)
            links = []
            for _ in range(read("I")[0]):
                links.append(read("I")[0])
                link_pad = skip(4)
                if link_pad != "00000000":
                    link_pads.append([node, links[-1], link_pad])
            nodes.append({"id": node, "pad": node_pad, "links": links})
        groups.append({"pad": pad, "nodes": nodes})
    if pos != len(raw):
        raise ValueError(f"{len(raw) - pos} trailing bytes")
    return {"version": version, "variant": variant, "header_pad": header_pad, "roots": roots, "groups": groups,
            "link_pads": link_pads}


def write_parsed_binary(stage):
    """parsed/psg.jsonl: one parsed graph per .psg. Returns {ext: {files, parsed, failed: {path: reason}}}."""
    stage = Path(stage)
    summary = {}
    raw_dir = stage / "raw"
    psgs = sorted(raw_dir.rglob("*.psg")) if raw_dir.is_dir() else []
    entry = summary["psg"] = {"files": len(psgs), "parsed": 0, "failed": {}, "nodes": 0, "links": 0}
    (stage / "parsed").mkdir(exist_ok=True)
    with open(stage / "parsed/psg.jsonl", "w", encoding="utf-8") as out:
        for path in psgs:
            name = path.relative_to(raw_dir).as_posix()
            try:
                graph = parse_psg(path.read_bytes())
            except (ValueError, struct.error) as error:
                entry["failed"][name] = str(error)
                continue
            entry["parsed"] += 1
            entry["nodes"] += sum(len(g["nodes"]) for g in graph["groups"])
            entry["links"] += sum(len(n["links"]) for g in graph["groups"] for n in g["nodes"])
            out.write(json.dumps({"file": name, **graph}) + "\n")
    return summary


def has_fts5():
    db = sqlite3.connect(":memory:")
    try:
        db.execute("create virtual table t using fts5(x)")
        return True
    except sqlite3.OperationalError:
        return False
    finally:
        db.close()


def _num(value):
    if isinstance(value, float):
        return value if value == int(value) and abs(value) < 1e15 else float("%.7g" % value)
    return value


def _cells(columns, row):
    """(column index, kind, value) for every searchable cell. kind 0 number, 1 string, 2 row reference, 3 id text."""
    for c, (meta, value) in enumerate(zip(columns, row)):
        if value is None or meta["type"] == "bool" or meta["type"].startswith("raw"):
            continue
        for item in (value if isinstance(value, list) else [value]):
            if item is None or isinstance(item, bool):
                continue
            if isinstance(item, str):
                if item:
                    yield c, 1, item
            elif isinstance(item, dict):
                yield c, 2, item["r"]
                if item.get("id"):
                    yield c, 3, item["id"]
            elif isinstance(item, list):
                for sub in item:
                    if isinstance(sub, (int, float)) and not isinstance(sub, bool) and sub:
                        yield c, 0, _num(sub)
            elif item:
                yield c, 0, _num(item)


def build_index(stage, progress=None):
    """index.sqlite: numbers, strings (tables) and lines (text files). See docs/specs/client-dump.md."""
    stage = Path(stage)
    path = stage / "index.sqlite"
    if path.exists():
        path.unlink()
    db = sqlite3.connect(path)
    db.executescript("""
        pragma journal_mode=off; pragma synchronous=off;
        create table tbls(id integer primary key, name text, rows integer);
        create table cols(t integer, c integer, name text, type text, ref text, primary key(t, c)) without rowid;
        create table rowids(t integer, r integer, id text, primary key(t, r)) without rowid;
        create table nums(v real, t integer, c integer, r integer, k integer);
        create virtual table cellfts using fts5(text, t unindexed, c unindexed, r unindexed, k unindexed,
            tokenize="unicode61 tokenchars '_'");
        create table files(first_rowid integer primary key, path text, ext text, offset integer, nlines integer)
            without rowid;
        create virtual table linefts using fts5(text, content='', tokenize="unicode61 tokenchars '_'");
        create table meta(k text primary key, v text) without rowid;
    """)
    names = sorted(p.stem for p in (stage / "tables").glob("*.jsonl"))
    ref_ids = {}
    for t, name in enumerate(names):
        with open(stage / "tables" / f"{name}.jsonl", encoding="utf-8") as handle:
            header = json.loads(handle.readline())
            db.execute("insert into tbls values (?,?,?)", (t, name, header["rowCount"]))
            db.executemany("insert into cols values (?,?,?,?,?)",
                           [(t, c, m["name"], m["type"] + ("[]" if m["array"] else "") + ("?" if m.get("inferred") else ""),
                             m["ref"])
                            for c, m in enumerate(header["columns"])])
            id_col = next((c for c, m in enumerate(header["columns"]) if m["name"] == "Id" and m["type"] == "string"
                           and not m["array"]), None)
            nums, strs, rowids = [], [], []
            for r, line in enumerate(handle):
                row = json.loads(line)
                if id_col is not None and row[id_col]:
                    rowids.append((t, r, row[id_col]))
                for c, kind, value in _cells(header["columns"], row):
                    if kind == 0 or kind == 2:
                        nums.append((value, t, c, r, 0 if kind == 0 else 1))
                    else:
                        strs.append((value, t, c, r, 0 if kind == 1 else 1))
                if len(nums) > 200000:
                    db.executemany("insert into nums values (?,?,?,?,?)", nums)
                    nums = []
                if len(strs) > 100000:
                    db.executemany("insert into cellfts values (?,?,?,?,?)", strs)
                    strs = []
            db.executemany("insert into nums values (?,?,?,?,?)", nums)
            db.executemany("insert into cellfts values (?,?,?,?,?)", strs)
            db.executemany("insert into rowids values (?,?,?)", rowids)
    db.execute("create index nums_v on nums(v)")
    next_rowid = 1
    for ext_file in sorted((stage / "text").glob("*.jsonl")):
        batch = []
        with open(ext_file, "rb") as handle:
            offset = 0
            for raw in handle:
                record = json.loads(raw)
                lines = record["t"].replace("\r\n", "\n").split("\n")
                db.execute("insert into files values (?,?,?,?,?)",
                           (next_rowid, record["p"], ext_file.stem, offset, len(lines)))
                for i, text in enumerate(lines):
                    if text.strip():
                        batch.append((next_rowid + i, text))
                next_rowid += len(lines)
                offset += len(raw)
                if len(batch) > 100000:
                    db.executemany("insert into linefts(rowid, text) values (?,?)", batch)
                    batch = []
        db.executemany("insert into linefts(rowid, text) values (?,?)", batch)
    db.execute("insert into meta values ('format', ?)", (str(SCHEMA_VERSION),))
    db.commit()
    db.execute("analyze")
    db.commit()
    db.close()


def _aggregate(pairs):
    digest = hashlib.sha256()
    for path, h in sorted(pairs):
        digest.update(f"{path}\t{h}\n".encode())
    return digest.hexdigest()


def remaining_binary(raw, binary):
    """Binary formats that are not exported, or are exported raw without a parser."""
    out = {}
    for ext, info in raw.get("skipped", {}).items():
        if info["looks"] == "binary" and ext not in raw.get("rawExports", {}):
            out[ext or "(no extension)"] = {"files": info["count"], "status": "not exported"}
    for ext, info in raw.get("rawExports", {}).items():
        if ext in binary and binary[ext]["parsed"] == binary[ext]["files"]:
            continue
        if ext == "datc64" and all(v.get("rows") == 0 for v in raw.get("unschemaedInfo", {}).values()):
            out[ext] = {"files": info["files"], "status": "raw, tables without schema, all with 0 rows"}
            continue
        out[ext] = {"files": info["files"], "status": "raw only, no parser"}
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["files"]))


def make_manifest(stage, raw, build, index_sha, descriptions, binary=None, extensions=TEXT_EXTENSIONS):
    stage = Path(stage)
    tables = {}
    parsed = failed = 0
    inferred = raw.get("inferred", {"columns": {}, "layouts": {}})
    for name in sorted(raw["tables"]):
        info = raw["tables"][name]
        entry = {}
        file = stage / "tables" / f"{name}.jsonl"
        if name in raw["failures"]["tables"]:
            reason = raw["failures"]["tables"][name]
            entry = {"status": "absent" if reason.startswith("table file not in") else "failed", "rows": None,
                     "reason": reason}
            failed += 1
        else:
            entry = {"status": "ok", "rows": info["rowCount"], "columns": len(info["columns"]),
                     "sha256": sha256_file(file)}
            parsed += 1
            if name in raw["failures"]["columns"]:
                entry["failed_columns"] = raw["failures"]["columns"][name]
            if name in inferred["columns"]:
                entry["inferred_columns"] = inferred["columns"][name]
            if name in inferred["layouts"]:
                entry["inferred_layout"] = inferred["layouts"][name]
        tables[name] = entry
    files = raw["files"]
    text = {}
    for ext, count in sorted(raw["textCounts"].items()):
        pairs = [(p, h) for p, h in files.items() if p.rsplit(".", 1)[-1].lower() == ext]
        text[ext] = {"files": count, "sha256": _aggregate(pairs)}
    return {
        "schema": SCHEMA_VERSION, "build": build, "appid": APPID, "index_bin_sha256": index_sha,
        "dat_schema_sha256": raw["schema_hash"], "tools": TOOL_VERSIONS,
        "counts": {"tables": len(tables), "parsed": parsed, "failed": failed,
                   "failed_columns": sum(len(v) for v in raw["failures"]["columns"].values()),
                   "inferred_columns": sum(1 for t in inferred["columns"].values() for c in t.values()
                                           if c["type"] != "unknown"),
                   "empty_columns": sum(1 for t in inferred["columns"].values() for c in t.values()
                                        if c["type"] == "unknown"),
                   "inferred_layout_tables": len(inferred["layouts"]),
                   "text_files": sum(raw["textCounts"].values()), "paths_in_index": raw["pathCount"]},
        "tables": tables, "text": text, "descriptions": descriptions,
        "binary_in_text_formats": raw["binaryInTextFormats"],
        "text_extensions": sorted(extensions),
        "unschemaed_tables": raw.get("unschemaedInfo", {p: {} for p in raw["unschemaed"]}),
        "absent_tables": {"searched": len(raw.get("absentNames", {})),
                          "found_in_index": {n: v for n, v in raw.get("absentNames", {}).items() if v["count"]}},
        "datcl64_check": raw.get("datcl64Check"),
        "index_stats": raw.get("indexStats"), "other_indexes": raw.get("otherIndexes"),
        "extensionless_top_dirs": raw.get("extensionlessTopDirs"),
        "binary_exports": {"raw": raw.get("rawExports", {}), "parsed": binary or {}},
        "remaining_binary": remaining_binary(raw, binary or {}),
        "skipped_formats": dict(sorted(raw["skipped"].items(), key=lambda kv: -kv[1]["count"])),
        "bundles": dict(sorted(raw["bundles"].items())),
    }


def build_dump(install, tools, root, *, runner=None, force=False, extra_text=(), log=print):
    """Export the installed build into <root>/<build>/. Idempotent. Refuses to mix builds."""
    install, tools, root = Path(install), Path(tools), Path(root)
    build = steam_build(install)
    if runner is None:
        check_tools(tools)
    index_sha = sha256_file(install / "Bundles2/_.index.bin")
    extensions = tuple(TEXT_EXTENSIONS) + tuple(e for e in extra_text if e not in TEXT_EXTENSIONS)
    dest = root / build
    if (dest / "manifest.json").is_file():
        old = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
        if old["build"] != build or old["index_bin_sha256"] != index_sha:
            raise ValueError(f"{dest} holds a different bundle index than the installed build {build}; "
                             "refusing to mix builds")
        if not force and (dest / "index.sqlite").is_file() and old.get("text_extensions") == sorted(extensions):
            log(f"build {build} already dumped at {dest}")
            return dest
    elif dest.exists() and any(dest.iterdir()):
        raise ValueError(f"{dest} exists without a manifest; remove it or pick another --root")
    root.mkdir(parents=True, exist_ok=True)
    stage = root / f"{build}.partial"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir()
    (runner or (lambda s: run_node(s, install, tools, extensions)))(stage)
    if steam_build(install) != build or sha256_file(install / "Bundles2/_.index.bin") != index_sha:
        raise ValueError("Steam installation changed during export")
    raw = json.loads((stage / "raw.json").read_text(encoding="utf-8"))
    if raw["schema_hash"] != SCHEMA_SHA256 and runner is None:
        raise ValueError("schema changed during export")
    log("export done, parsing descriptions and building the index")
    descriptions = write_descriptions(stage)
    binary = write_parsed_binary(stage)
    build_index(stage)
    manifest = make_manifest(stage, raw, build, index_sha, descriptions, binary, extensions)
    (stage / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True), encoding="utf-8")
    (stage / "files.json").write_text(json.dumps(raw["files"], sort_keys=True), encoding="utf-8")
    (stage / "raw.json").unlink()
    if dest.exists():
        shutil.rmtree(dest)
    stage.rename(dest)
    log(f"dumped build {build} to {dest}")
    return dest


# ---------------------------------------------------------------- search

def resolve_build(root, build=None):
    root = Path(root)
    if build:
        path = root / str(build)
    else:
        found = sorted((p for p in root.glob("*/manifest.json")), key=lambda p: int(p.parent.name)
                       if p.parent.name.isdigit() else -1)
        if not found:
            raise ValueError(f"no dump under {root}; run build first")
        path = found[-1].parent
    if not (path / "manifest.json").is_file():
        raise ValueError(f"no complete dump at {path}")
    return path


def _fts_query(term, prefix):
    tokens = re.findall(r"\w+", term)
    if not tokens:
        return None
    return '"' + " ".join(tokens) + '"' + ("*" if prefix else "")


def _line_text(dump, ext, offset, line_no):
    with open(dump / "text" / f"{ext}.jsonl", "rb") as handle:
        handle.seek(offset)
        record = json.loads(handle.readline())
    lines = record["t"].replace("\r\n", "\n").split("\n")
    return lines[line_no - 1] if 0 < line_no <= len(lines) else ""


def search(dump, term, *, tol=None, table=None, column=None, scope="all", prefix=False, limit=50):
    """Every place `term` occurs. Returns {"tables": [...], "files": [...], "counts": {...}}.

    A number matches numeric cells exactly (or within +-tol) and row references with that row number, and
    also the same token in strings and text. Anything else matches tokens or a phrase (case-insensitive).
    """
    dump = Path(dump)
    db = sqlite3.connect(f"file:{(dump / 'index.sqlite').as_posix()}?mode=ro", uri=True)
    names = {t: n for t, n in db.execute("select id, name from tbls")}
    by_name = {n: t for t, n in names.items()}
    cols = {(t, c): (n, ty, ref) for t, c, n, ty, ref in db.execute("select * from cols")}
    result = {"named_tables": [], "columns": [], "tables": [], "files": [], "counts": {"table_hits": 0, "file_hits": 0}}

    def row_id(t, r):
        found = db.execute("select id from rowids where t=? and r=?", (t, r)).fetchone()
        return found[0] if found else None

    filters, args = "", []
    if table is not None:
        if table not in by_name:
            raise ValueError(f"unknown table {table}")
        filters += " and t=?"
        args.append(by_name[table])
        if column is not None:
            ids = [c for (t, c), meta in cols.items() if t == by_name[table] and meta[0] == column]
            if not ids:
                raise ValueError(f"unknown column {table}.{column}")
            filters += " and c=?"
            args.append(ids[0])
    elif column is not None:
        raise ValueError("--column needs --table")

    def add_table_hit(t, c, r, kind, value):
        hit = {"table": names[t], "column": cols[(t, c)][0], "row": r, "id": row_id(t, r), "kind": kind,
               "value": value}
        if kind == "ref":
            target = cols[(t, c)][2]
            if target in by_name:
                hit["target"] = f"{target}[{value}]"
                hit["target_id"] = row_id(by_name[target], value)
        result["tables"].append(hit)

    if scope in ("all", "tables"):
        if table is None and term in by_name:
            t = by_name[term]
            result["named_tables"].append({
                "table": term, "rows": db.execute("select rows from tbls where id=?", (t,)).fetchone()[0],
                "columns": [name for (tt, _), (name, _, _) in sorted(cols.items()) if tt == t],
                "first_rows": show_rows(dump, term, limit=5)})
        for (t, c), (name, ty, ref) in sorted(cols.items()):
            if (name.lower().startswith(term.lower()) if prefix else name.lower() == term.lower())                     and (table is None or names[t] == table) and len(result["columns"]) < limit:
                top = db.execute("select v, count(*) from nums where t=? and c=? and k=0 group by v "
                                 "order by 2 desc, 1 limit 5", (t, c)).fetchall()
                result["columns"].append({"table": names[t], "column": name, "type": ty, "ref": ref,
                                          "rows": db.execute("select rows from tbls where id=?", (t,)).fetchone()[0],
                                          "top_values": [[int(v) if v == int(v) else v, n] for v, n in top]})
        try:
            number = float(term)
        except ValueError:
            number = None
        if number is not None:
            eps = tol if tol else 1e-9 * max(1.0, abs(number))
            where = "v between ? and ?" + filters
            params = [number - eps, number + eps] + args
            result["counts"]["table_hits"] += db.execute(f"select count(*) from nums where {where}", params).fetchone()[0]
            for v, t, c, r, k in db.execute(f"select v,t,c,r,k from nums where {where} order by t,c,r limit ?",
                                            params + [limit]):
                add_table_hit(t, c, r, "ref" if k else "number", int(v) if v == int(v) else v)
        query = _fts_query(term, prefix)
        if query:
            where = "cellfts match ?" + filters
            params = [query] + args
            result["counts"]["table_hits"] += db.execute(
                f"select count(*) from cellfts where {where}", params).fetchone()[0]
            for text, t, c, r, k in db.execute(
                    f"select text,t,c,r,k from cellfts where {where} order by t,c,r limit ?", params + [limit]):
                add_table_hit(int(t), int(c), int(r), "id-of-reference" if int(k) else "text", text)
    if scope in ("all", "files") and table is None:
        query = _fts_query(term, prefix)
        if query:
            result["counts"]["file_hits"] = db.execute(
                "select count(*) from linefts where linefts match ?", (query,)).fetchone()[0]
            for (rowid,) in db.execute("select rowid from linefts where linefts match ? order by rowid limit ?",
                                       (query, limit)).fetchall():
                first, file, ext, offset, _ = db.execute(
                    "select * from files where first_rowid <= ? order by first_rowid desc limit 1",
                    (rowid,)).fetchone()
                line_no = rowid - first + 1
                result["files"].append({"file": file, "line": line_no,
                                        "text": _line_text(dump, ext, offset, line_no).strip()})
    db.close()
    return result


def format_search(result, limit):
    out = []
    counts = result["counts"]
    out.append(f"tables: {counts['table_hits']} hits, files: {counts['file_hits']} hits "
               f"(showing up to {limit} of each)")
    for named in result["named_tables"]:
        out.append(f"table {named['table']}: {named['rows']} rows, columns {', '.join(named['columns'])}")
        out += ["    " + json.dumps(r, ensure_ascii=False)[:300] for r in named["first_rows"]]
    for col in result["columns"]:
        values = ", ".join(f"{v} x{n}" for v, n in col["top_values"])
        out.append(f"column {col['table']}.{col['column']} ({col['type']}"
                   + (f" -> {col['ref']}" if col["ref"] else "") + f", {col['rows']} rows)"
                   + (f", most common non-zero values: {values}" if values else ""))
    for hit in result["tables"]:
        who = f"{hit['table']}.{hit['column']} row {hit['row']}" + (f" (Id {hit['id']})" if hit["id"] else "")
        if hit["kind"] == "ref":
            extra = f" -> {hit.get('target', 'row')}" + (f" (Id {hit['target_id']})" if hit.get("target_id") else "")
            out.append(f"{who}{extra}")
        elif hit["kind"] == "id-of-reference":
            out.append(f"{who} references {hit['value']}")
        else:
            out.append(f"{who} = {str(hit['value'])[:200]!r}")
    for hit in result["files"]:
        out.append(f"{hit['file']}:{hit['line']}: {hit['text'][:200]}")
    return "\n".join(out)


def show_rows(dump, table, row=None, columns=(), limit=20):
    """Rows of one table as {column: value}. `row` is a row number or text found in the row's Id."""
    file = Path(dump) / "tables" / f"{table}.jsonl"
    if not file.is_file():
        raise ValueError(f"no table {table} in the dump")
    out = []
    with open(file, encoding="utf-8") as handle:
        header = json.loads(handle.readline())
        names = [c["name"] for c in header["columns"]]
        for column in columns:
            if column not in names:
                raise ValueError(f"unknown column {table}.{column}")
        pick = [names.index(c) for c in columns] if columns else range(len(names))
        id_col = names.index("Id") if "Id" in names else None
        for r, line in enumerate(handle):
            cells = json.loads(line)
            if row is not None:
                if str(row).isdigit() and r != int(row):
                    continue
                if not str(row).isdigit() and not (id_col is not None and str(row).lower() in str(cells[id_col]).lower()):
                    continue
            out.append({"row": r, **{names[i]: cells[i] for i in pick}})
            if len(out) >= limit:
                break
    return out


# ---------------------------------------------------------------- diff

def _key(cell):
    if isinstance(cell, dict):
        return cell.get("id") if cell.get("id") is not None else cell["r"]
    if isinstance(cell, list):
        return [_key(x) for x in cell]
    return cell


def _read_table(path):
    with open(path, encoding="utf-8") as handle:
        header = json.loads(handle.readline())
        rows = [[_key(c) for c in json.loads(line)] for line in handle]
    return header, rows


def _row_keys(header, rows):
    names = [c["name"] for c in header["columns"]]
    if "Id" in names:
        i = names.index("Id")
        ids = [row[i] for row in rows]
        if all(ids) and len(set(ids)) == len(ids):
            return {row[i]: row for row in rows}, "Id"
    return {r: row for r, row in enumerate(rows)}, "row"


def diff_tables(path_a, path_b, limit):
    head_a, rows_a = _read_table(path_a)
    head_b, rows_b = _read_table(path_b)
    cols_a = [c["name"] for c in head_a["columns"]]
    cols_b = [c["name"] for c in head_b["columns"]]
    out = {"columns_added": [c for c in cols_b if c not in cols_a],
           "columns_removed": [c for c in cols_a if c not in cols_b]}
    shared = [c for c in cols_a if c in cols_b]
    map_a, key_a = _row_keys(head_a, rows_a)
    map_b, key_b = _row_keys(head_b, rows_b)
    if key_a != key_b:
        map_a = {r: row for r, row in enumerate(rows_a)}
        map_b = {r: row for r, row in enumerate(rows_b)}
        key_a = "row"
    out["keyed_by"] = key_a
    out["added"] = sorted(map(str, set(map_b) - set(map_a)))
    out["removed"] = sorted(map(str, set(map_a) - set(map_b)))
    changed = []
    for key in map_a:
        if key not in map_b:
            continue
        before, after = map_a[key], map_b[key]
        diffs = []
        for name in shared:
            x, y = before[cols_a.index(name)], after[cols_b.index(name)]
            if x != y:
                diffs.append([name, x, y])
        if diffs:
            changed.append({"key": key, "changes": diffs})
    out["changed_count"] = len(changed)
    out["changed"] = changed[:limit]
    return out


def _text_records(dump, ext, wanted):
    found = {}
    file = Path(dump) / "text" / f"{ext}.jsonl"
    if file.is_file() and wanted:
        for record in _jsonl(file):
            if record["p"] in wanted:
                found[record["p"]] = record["t"]
    return found


def diff_dumps(dump_a, dump_b, limit=20):
    dump_a, dump_b = Path(dump_a), Path(dump_b)
    man_a = json.loads((dump_a / "manifest.json").read_text(encoding="utf-8"))
    man_b = json.loads((dump_b / "manifest.json").read_text(encoding="utf-8"))
    report = {"a": man_a["build"], "b": man_b["build"], "tables_added": [], "tables_removed": [],
              "tables_changed": {}, "files_added": [], "files_removed": [], "files_changed": {}}
    ok = lambda m, n: m["tables"].get(n, {}).get("status") == "ok"
    for name in sorted(set(man_a["tables"]) | set(man_b["tables"])):
        if ok(man_a, name) and not ok(man_b, name):
            report["tables_removed"].append(name)
        elif ok(man_b, name) and not ok(man_a, name):
            report["tables_added"].append(name)
        elif ok(man_a, name) and man_a["tables"][name]["sha256"] != man_b["tables"][name]["sha256"]:
            report["tables_changed"][name] = diff_tables(dump_a / "tables" / f"{name}.jsonl",
                                                         dump_b / "tables" / f"{name}.jsonl", limit)
    files_a = json.loads((dump_a / "files.json").read_text(encoding="utf-8"))
    files_b = json.loads((dump_b / "files.json").read_text(encoding="utf-8"))
    text_exts = set(man_a["text"]) | set(man_b["text"])
    is_text = lambda p: p.rsplit(".", 1)[-1].lower() in text_exts
    texts_a = {p for p in files_a if is_text(p)}
    texts_b = {p for p in files_b if is_text(p)}
    report["files_added"] = sorted(texts_b - texts_a)
    report["files_removed"] = sorted(texts_a - texts_b)
    changed = sorted(p for p in texts_a & texts_b if files_a[p] != files_b[p])
    by_ext = {}
    for p in changed:
        by_ext.setdefault(p.rsplit(".", 1)[-1].lower(), set()).add(p)
    for ext, wanted in by_ext.items():
        old = _text_records(dump_a, ext, wanted)
        new = _text_records(dump_b, ext, wanted)
        for p in sorted(wanted):
            a_lines = old.get(p, "").replace("\r\n", "\n").split("\n")
            b_lines = new.get(p, "").replace("\r\n", "\n").split("\n")
            lines = list(difflib.unified_diff(a_lines, b_lines, lineterm="", n=0))
            report["files_changed"][p] = {
                "added_lines": sum(1 for x in lines if x.startswith("+") and not x.startswith("+++")),
                "removed_lines": sum(1 for x in lines if x.startswith("-") and not x.startswith("---")),
                "sample": [x for x in lines if not x.startswith(("---", "+++", "@@"))][:limit]}
    return report


def format_diff(report, limit=20):
    out = [f"build {report['a']} -> {report['b']}",
           f"tables: {len(report['tables_added'])} added, {len(report['tables_removed'])} removed, "
           f"{len(report['tables_changed'])} changed",
           f"text files: {len(report['files_added'])} added, {len(report['files_removed'])} removed, "
           f"{len(report['files_changed'])} changed"]
    out += [f"+ table {n}" for n in report["tables_added"]] + [f"- table {n}" for n in report["tables_removed"]]
    for name, d in report["tables_changed"].items():
        out.append(f"~ table {name} (keyed by {d['keyed_by']}): +{len(d['added'])} rows, -{len(d['removed'])} rows, "
                   f"{d['changed_count']} changed"
                   + (f", columns added {d['columns_added']}" if d["columns_added"] else "")
                   + (f", columns removed {d['columns_removed']}" if d["columns_removed"] else ""))
        out += [f"    + {k}" for k in d["added"][:limit]] + [f"    - {k}" for k in d["removed"][:limit]]
        for row in d["changed"][:limit]:
            out.append(f"    ~ {row['key']}: " + "; ".join(f"{c}: {x!r} -> {y!r}" for c, x, y in row["changes"][:6]))
    out += [f"+ file {p}" for p in report["files_added"][:limit]] + [f"- file {p}" for p in report["files_removed"][:limit]]
    for p, d in list(report["files_changed"].items())[:limit * 5]:
        out.append(f"~ file {p}: +{d['added_lines']} -{d['removed_lines']} lines")
        out += [f"    {x[:160]}" for x in d["sample"][:limit]]
    return "\n".join(out)


# ---------------------------------------------------------------- cli

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", type=Path, default=default_root(), help="dump folder (default %%LOCALAPPDATA%%/pob2-client-dump)")
    b = sub.add_parser("build", parents=[common], help="export the installed build")
    b.add_argument("--install", type=Path, default=default_install())
    b.add_argument("--tools", type=Path, default=default_tools())
    b.add_argument("--force", action="store_true", help="rebuild even if this build is already dumped")
    b.add_argument("--extra-text", default="", help="more text extensions to export, e.g. mat,pet (optional: "
                   + ",".join(OPTIONAL_TEXT_EXTENSIONS) + ")")
    s = sub.add_parser("search", parents=[common], help="find a stat id, row Id, number or phrase")
    s.add_argument("term")
    s.add_argument("--build")
    s.add_argument("--tol", type=float, help="numeric tolerance (+-)")
    s.add_argument("--table")
    s.add_argument("--column")
    s.add_argument("--scope", choices=("all", "tables", "files"), default="all")
    s.add_argument("--prefix", action="store_true", help="last word is a prefix")
    s.add_argument("--limit", type=int, default=50)
    s.add_argument("--json", action="store_true")
    w = sub.add_parser("show", parents=[common], help="print rows of a table")
    w.add_argument("table")
    w.add_argument("--row", help="row number, or text contained in the row Id")
    w.add_argument("--column", action="append", default=[])
    w.add_argument("--build")
    w.add_argument("--limit", type=int, default=20)
    d = sub.add_parser("diff", parents=[common], help="compare two dumped builds")
    d.add_argument("build_a")
    d.add_argument("build_b")
    d.add_argument("--limit", type=int, default=20)
    d.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            build_dump(args.install, args.tools, args.root, force=args.force,
                       extra_text=tuple(e for e in args.extra_text.split(",") if e))
        elif args.command == "search":
            result = search(resolve_build(args.root, args.build), args.term, tol=args.tol, table=args.table,
                            column=args.column, scope=args.scope, prefix=args.prefix, limit=args.limit)
            print(json.dumps(result, ensure_ascii=False, indent=1) if args.json
                  else format_search(result, args.limit))
        elif args.command == "show":
            for item in show_rows(resolve_build(args.root, args.build), args.table, args.row, args.column, args.limit):
                print(json.dumps(item, ensure_ascii=False))
        else:
            report = diff_dumps(resolve_build(args.root, args.build_a), resolve_build(args.root, args.build_b),
                                args.limit)
            print(json.dumps(report, ensure_ascii=False, indent=1) if args.json else format_diff(report, args.limit))
    except (ValueError, OSError, subprocess.SubprocessError, sqlite3.Error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
