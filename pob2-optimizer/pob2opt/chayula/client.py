"""Read-only, offline PoE 2 Steam and PoB observations for CH-03."""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path
import re
import struct
import subprocess

from ..domain.identity import canonical_json, content_hash, document_hash
from .reconcile import add, empty, reconcile, snapshot

ROOT = Path(__file__).resolve().parents[3]
READER = ROOT / "scripts/chayula_dat.mjs"
FILE_READER = ROOT / "scripts/client_files.mjs"
LEVEL = 31


def graph(raw):
    """Default PSG v3, little endian. Fail closed on truncated or trailing data."""
    pos = 0

    def read(fmt):
        nonlocal pos
        size = struct.calcsize("<" + fmt)
        if pos + size > len(raw):
            raise ValueError(f"truncated PSG at {pos}")
        pos += size
        return struct.unpack_from("<" + fmt, raw, pos - size)

    version, starts = read("H11xI")
    if version != 3:
        raise ValueError("unsupported PSG version")
    roots = {read("Q")[0] for _ in range(starts)}
    nodes, edges = set(), set()
    for _ in range(read("I")[0]):
        for _ in range(read("17xI")[0]):
            node, links = read("I8xI")
            nodes.add(node)
            for _ in range(links):
                other = read("I4x")[0]
                edges.add(tuple(sorted((node, other))))
    if pos != len(raw):
        raise ValueError("PSG schema drift")
    return roots, nodes, sorted(edges)


def installation(root):
    for name in ("PathOfExileSteam.exe", "Bundles2/_.index.bin"):
        if not (root / name).is_file():
            raise ValueError(f"missing {name}, select the Path of Exile 2 Steam directory")
    manifest = root.parent.parent / "appmanifest_2694490.acf"
    if not manifest.is_file():
        raise ValueError("expected Steam appmanifest_2694490.acf above common/")
    values = dict(re.findall(r'"([^"]+)"\s+"([^"]+)"', manifest.read_text(encoding="utf-8")))
    if values.get("appid") != "2694490" or values.get("installdir") != root.name:
        raise ValueError("Steam manifest does not match installation")
    if values.get("StateFlags") != "4" or not values.get("buildid"):
        raise ValueError("Steam build incomplete or updating")
    return values["buildid"]


def _edge(t, a, b, origin):
    a, b = sorted((a, b))
    add(t, "edges", f"{a}-{b}", origin, a=str(a), b=str(b))


def _kind(r, start=False):
    if (start or r.get("IsJewelSocket") or r.get("isJewelSocket")
            or r.get("IsAscendancyStartingNode") or r.get("isAscendancyStart")
            or r.get("type") in ("ClassStart", "OnlyImage", "Mastery")):
        return "other"
    if r.get("IsKeystone") or r.get("isKeystone"):
        return "keystone"
    return "notable" if r.get("IsNotable") or r.get("isNotable") else "small"


def client_rows(raw):
    db = raw["tables"]
    roots, active, edges = graph(base64.b64decode(raw["psg"], validate=True))
    t = empty()
    for a, b in edges:
        _edge(t, a, b, f"Default.psg/{a}-{b}")

    def skill_ids(gem):
        for ref in gem["GemEffects"]:
            yield db["GemEffects"][ref]["GrantedEffect"]

    effects = db["GrantedEffects"]
    for i, row in enumerate(db["PassiveSkills"]):
        node = row["PassiveSkillGraphId"]
        if node not in active:
            continue
        origin = f"PassiveSkills/{i}"
        stats = [[db["Stats"][stat]["Id"], row[f"Stat{k}Value"]]
                 for k, stat in enumerate(row["Stats"], 1)]
        add(t, "nodes", str(node), origin, name=row["Name"],
            kind=_kind(row, node in roots), effects=sorted(stats))
        if row["GrantedSkill"] is not None:
            for index in skill_ids(db["SkillGems"][row["GrantedSkill"]]):
                skill = effects[index]["Id"]
                add(t, "grants", f"node/{node}/{skill}", origin,
                    source=f"nodes/{node}", skill=skill, level=None)

    # Keep every potentially available gem. These bounds are not proof of access.
    progression = {(r["ItemExperienceType"], r["ItemCurrentLevel"]): r["Level"]
                   for r in db["ItemExperiencePerLevel"]}
    # As in the PoB exporter, retain the previous requirement after the
    # last progression row. A boosted level must not reset its requirement.
    floors = {}
    for (group, level), requirement in sorted(progression.items()):
        floors[group] = max(floors.get(group, 0), requirement)
        progression[group, level] = floors[group]
    types = {}
    for gem in db["SkillGems"]:
        if gem["MinLevelReq"] <= LEVEL:
            for index in skill_ids(gem):
                types.setdefault(index, set()).add(gem["ItemExperienceType"])
    for idx, r in enumerate(effects):
        if r["IsSupport"]:
            def names(key):
                return sorted(db["ActiveSkillType"][x]["Id"] for x in r[key])
            add(t, "support_restrictions", r["Id"], f"GrantedEffects/{idx}",
                support=r["Id"], requires=names("AllowedActiveSkillTypes"),
                excludes=names("ExcludedActiveSkillTypes"))
    levels = db["GrantedEffectsPerLevel"]
    for i, row in enumerate(levels):
        idx, level = row["GrantedEffect"], row["Level"]
        if idx not in types or all(progression.get((x, level), floors.get(x, 0)) > LEVEL for x in types[idx]):
            continue
        effect = effects[idx]
        skill = effect["Id"]
        resources = [db["CostTypes"][x] for x in effect["CostTypes"]]
        costs = None
        if len(resources) == len(row["CostAmounts"]) and all(x["Divisor"] == 1 for x in resources):
            costs = sorted([[x["Id"], n] for x, n in zip(resources, row["CostAmounts"])])
        add(t, "gem_levels", f"{skill}/{level}", f"GrantedEffectsPerLevel/{i}",
            gem=skill, level=level, costs=costs)

    for i, row in enumerate(db["Mods"]):
        if row["Domain"] not in (1, 2, 11, 22) or row["Level"] > LEVEL:
            continue
        ranges = [[db["Stats"][row[f"Stat{k}"]]["Id"], *row[f"Stat{k}Value"]]
                  for k in range(1, 9) if row[f"Stat{k}"] is not None]
        mod = row["Id"]
        add(t, "item_rolls", mod, f"Mods/{i}", level=row["Level"],
            ranges=sorted(ranges), lines=None)
        for ref in row["GrantedEffectsPerLevel"]:
            grant = levels[ref]
            skill = effects[grant["GrantedEffect"]]["Id"]
            add(t, "grants", f"mod/{mod}/{skill}", f"Mods/{i}",
                source=f"item_rolls/{mod}", skill=skill, level=grant["Level"])
    return t


def level_requirements(root):
    """Read the generated level rows independently of client identity."""
    result = {}
    for path in sorted((root / "src/Data/Skills").glob("*.lua")):
        skill = None
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            match = re.match(r'^skills\["([^"]+)"\] =', line)
            if match:
                skill = match[1]
            elif skill:
                level = re.match(r"^\s*\[(\d+)\] = \{ .*?levelRequirement = (\d+),", line)
                if level:
                    result[skill, int(level[1])] = int(level[2])
    if not result:
        raise ValueError("PoB Skills level schema drift")
    return result


def aliases(root):
    """Lua reverse lookups may emit different keys for one enum value."""
    source = (root / "src/Data/Global.lua").read_text(encoding="utf-8-sig")
    enum = source.split("SkillType = {", 1)[1].split("\n}", 1)[0]
    ids = dict(re.findall(r"^\s*(\w+)\s*=\s*(\d+),", enum, re.M))
    pairs = {"Damage": "Hit", "RequiresShield": "ShieldSkill", "MeleeSingleTarget": "Strike",
             "Triggers": "TriggersOtherSkill", "Trapped": "TriggeredByTrap"}
    return {a: b for a, b in pairs.items() if a in ids and ids[a] == ids.get(b)}


# Deliberately narrow, exact line templates. Unsupported prose stays a gap.
_STATS = {"Physical Damage": "physical_damage_+%", "Attack Damage": "attack_damage_+%",
          "Chaos Damage": "chaos_damage_+%", "Evasion Rating": "evasion_rating_+%",
          "Attack Speed": "attack_speed_+%", "Lightning Damage": "lightning_damage_+%"}
_MODS = {"maximum Life": "base_maximum_life", "maximum Mana": "base_maximum_mana",
         "Strength": "additional_strength", "Intelligence": "additional_intelligence",
         "Dexterity": "additional_dexterity"}


def translated(lines, interval=False):
    values = []
    for line in lines:
        if interval:
            match = re.fullmatch(r"\+\((\d+)-(\d+)\) to (.+)", line)
            if not match or match[3] not in _MODS:
                return None
            values.append([_MODS[match[3]], int(match[1]), int(match[2])])
        else:
            match = re.fullmatch(r"(\d+)% increased (.+)", line)
            if not match or match[2] not in _STATS:
                return None
            values.append([_STATS[match[2]], int(match[1])])
    return sorted(values)


def pob_rows(raw, requirements, type_aliases):
    names = {}
    for r in raw["granted_skills"]:
        names.setdefault(r.get("name"), set()).add(r["id"])
    def canonical(flags):
        return sorted(type_aliases.get(flag, flag) for flag in flags)

    t = empty()
    for row in raw["passive_nodes"]:
        node = row["id"]
        origin = f"passive_nodes/{node}"
        add(t, "nodes", str(node), origin, name=row["name"], kind=_kind(row),
            effects=translated(row["stats"]))
        for text in row["stats"]:
            if text.startswith("Grants Skill: "):
                label = text.removeprefix("Grants Skill: ")
                matches = names.get(label, set())
                skill = next(iter(matches)) if len(matches) == 1 else None
                add(t, "grants", f"node/{node}/{skill or label}", origin,
                    source=f"nodes/{node}", skill=skill, level=None)
        for other in row["linked"]:
            _edge(t, node, other, origin)
    for row in raw["granted_skills"]:
        skill = row["id"]
        origin = f"granted_skills/{skill}"
        if row["support"]:
            add(t, "support_restrictions", skill, origin, support=skill,
                requires=canonical(row["requireSkillTypes"]), excludes=canonical(row["excludeSkillTypes"]))
        costs = {}
        for charge in row["costs"]:
            costs.setdefault(charge["level"], []).append([charge["resource"], charge["amount"]])
        for level in range(1, row["levelCount"] + 1):
            key = f"{skill}/{level}"
            if requirements.get((skill, level), 0) <= LEVEL:
                add(t, "gem_levels", key, origin, gem=skill, level=level,
                    costs=sorted(costs[level]) if level in costs else None)
    for row in raw["item_modifiers"]:
        if row.get("level", 0) <= LEVEL:
            add(t, "item_rolls", row["id"], f'item_modifiers/{row["group"]}/{row["id"]}',
                level=row.get("level"), ranges=translated(row["lines"], True) or None, lines=row["lines"])
    return t


def capture(root):
    from ..catalog.reader import EngineCatalogReader
    from ..evaluation import EngineAdapter, pob_worker_spec

    adapter = EngineAdapter(pob_worker_spec(root), start_timeout_s=600,
                            screen_timeout_s=300, detailed_timeout_s=300)
    try:
        reader = EngineCatalogReader(adapter, timeout_s=300)
        identity = reader.describe()
        if identity["pob_dirty_hash"]:
            raise ValueError("expected clean PoB checkout")
        return identity["pob_commit"], {name: reader.rows(name) for name in
                                        ("passive_nodes", "granted_skills", "item_modifiers")}
    finally:
        adapter.close()


def read_tables(root, tools, *, mechanics=False, timing=False, profiles=False, damage=False, extended=False,
                sets=False, typed3=False, base=False, armour=False, stats=False, keystones=False, overrides=False,
                links2=False):
    build = installation(root)
    node = tools / "node_modules/node-win-x64/bin/node.exe"
    versions = {"node-win-x64": "22.16.0", "ooz-wasm": "2.0.0",
                "pathofexile-dat": "16.1.1", "pathofexile-dat-schema": "8.0.0"}
    for package, version in versions.items():
        meta = tools / "node_modules" / package / "package.json"
        if not meta.is_file() or json.loads(meta.read_bytes())["version"].removeprefix("v") != version:
            raise ValueError(f"expected {package}@{version} in tools directory")
    cmd = [node, READER, root, tools]
    if links2:
        cmd.append("--links2")
    elif overrides:
        cmd.append("--overrides")
    elif keystones:
        cmd.append("--keystones")
    elif stats:
        cmd.append("--stats")
    elif armour:
        cmd.append("--armour")
    elif base:
        cmd.append("--base")
    elif typed3:
        cmd.append("--typed3")
    elif sets:
        cmd.append("--sets")
    elif extended:
        cmd.append("--extended")
    elif damage:
        cmd.append("--damage")
    elif profiles:
        cmd.append("--profiles")
    elif timing:
        cmd.append("--timing")
    elif mechanics:
        cmd.append("--mechanics")
    result = subprocess.run(cmd, capture_output=True, timeout=300)
    if result.returncode:
        raise ValueError("check Bundles2 and pinned schema: " + result.stderr.decode(errors="replace"))
    raw = json.loads(result.stdout)
    digest = document_hash((tools / "schema.json").read_bytes())
    if raw["schema_hash"] != digest:
        raise ValueError("schema changed during extraction")
    if installation(root) != build:
        raise ValueError("Steam installation changed during extraction")
    return build, versions, digest, raw


def read_files(root, tools, paths=(), tables=()):
    """Bundle files and DAT columns from the client, read by scripts/client_files.mjs with the same pinned tools.

    paths: bundle index paths, returned as UTF-8 text in raw["contents"] (None when absent).
    tables: (name, columns) pairs read from Data/Balance/<name>.datc64 into raw["tables"].
    Returns (steam build, tool versions, schema digest, raw) with raw["files"] and raw["bundles"] the SHA-256 of
    every file and bundle read.
    """
    build = installation(root)
    node = tools / "node_modules/node-win-x64/bin/node.exe"
    versions = {"node-win-x64": "22.16.0", "ooz-wasm": "2.0.0",
                "pathofexile-dat": "16.1.1", "pathofexile-dat-schema": "8.0.0"}
    for package, version in versions.items():
        meta = tools / "node_modules" / package / "package.json"
        if not meta.is_file() or json.loads(meta.read_bytes())["version"].removeprefix("v") != version:
            raise ValueError(f"expected {package}@{version} in tools directory")
    cmd = [node, FILE_READER, root, tools, *paths, *(f"table:{name}:{','.join(columns)}" for name, columns in tables)]
    result = subprocess.run(cmd, capture_output=True, timeout=300)
    if result.returncode:
        raise ValueError("check Bundles2 and pinned schema: " + result.stderr.decode(errors="replace"))
    raw = json.loads(result.stdout)
    digest = document_hash((tools / "schema.json").read_bytes())
    if raw["schema_hash"] != digest:
        raise ValueError("schema changed during extraction")
    if installation(root) != build:
        raise ValueError("Steam installation changed during extraction")
    return build, versions, digest, raw


def extract(root, tools, pob):
    build, versions, digest, raw = read_tables(root, tools)
    tables = client_rows(raw)
    commit, exported = capture(pob)
    versions_file = (pob / "src/GameVersions.lua").read_text(encoding="utf-8-sig")
    declared = re.search(r"treeVersionList = \{([^}]+)\}", versions_file)
    tree = re.findall(r'"([0-9_]+)"', declared[1])[-1] if declared else None
    sources = {"steam_build": build, "pob_tree": tree, "bundles": raw["bundles"], "files": raw["files"],
               "schema_sha256": digest,
               "tools": versions, "pob_commit": commit,
               "tree_versions_sha256": document_hash((pob / "src/GameVersions.lua").read_bytes()),
               "extractor": {p.name: document_hash(p.read_bytes()) for p in
                             (Path(__file__), Path(__file__).with_name("reconcile.py"), READER)}}
    # Neither a Steam build number nor a PoB commit attests a game patch.
    client = snapshot(tables, source_hash=content_hash(raw["files"]), patch=None,
                      kind="captured_rows")
    peer_tables = pob_rows(exported, level_requirements(pob), aliases(pob))
    # Bind the PoB commit and canonical rows. The raw reader contains unordered
    # Lua aliases and unrelated fields that are not reproducible across processes.
    peer = snapshot(peer_tables, source_hash=content_hash([commit, peer_tables]),
                    patch=None, kind="pob_engine")
    diff = reconcile(client, peer)
    manifest = {"schema": "chayula.extraction/1", "sources": sources,
                "mode": "local_steam_and_pob", "level": LEVEL,
                "quarantined": len(diff["quarantine"]),
                "gaps": ["patch_equivalence", "untranslated_stats", "grant_levels",
                         "non_unit_cost_divisors", "mechanic_rules", "item_roll_instance"],
                "client": client["data_hash"], "pob": peer["data_hash"],
                "families": diff["families"], "accounted": diff["accounted"],
                "patch_verified": diff["patch_verified"], "diff": content_hash(diff)}
    return {"manifest": manifest, "client": client, "pob": peer, "diff": diff}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("refresh", "verify"))
    for name in ("install", "tools", "pob", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args(argv)
    out = args.out.resolve()
    try:
        protected = (ROOT, args.install.resolve(), args.pob.resolve())
        if any(out.is_relative_to(path) for path in protected):
            raise ValueError("select a private output directory outside the checkouts and game")
        if args.command == "refresh" and out.exists() and any(out.iterdir()):
            raise ValueError("refresh requires an empty output directory")
        if args.command == "verify" and not (out / "manifest.json").is_file():
            raise ValueError("missing private manifest, run refresh first")
        artifacts = extract(args.install.resolve(), args.tools.resolve(), args.pob.resolve())
        if args.command == "refresh":
            out.mkdir(parents=True, exist_ok=True)
        for key, value in artifacts.items():
            path = out / (key + ".json")
            data = canonical_json(value)
            if args.command == "refresh":
                with path.open("xb") as f:
                    f.write(data)
            elif path.read_bytes() != data:
                raise ValueError(f"{key} differs from independent extraction ({content_hash(value)})")
        m = artifacts["manifest"]
        print(json.dumps({k: m[k] for k in ("client", "pob", "accounted", "patch_verified", "diff")}))
        return 0
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
