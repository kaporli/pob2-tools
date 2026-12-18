"""Build a private, reproducible client inventory and two PoB spot checks."""
import argparse
from pathlib import Path
import subprocess

from ..domain.identity import canonical_json, document_hash
from . import client, p12_diff, p12_inventory, p12_lineage, p12_sample


def revision(root):
    def git(*args):
        return subprocess.check_output(["git", "-C", root, *args], timeout=60).strip()

    if git("rev-parse", "--show-prefix") or git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError("expected a clean PoB checkout root")
    return git("rev-parse", "HEAD").decode("ascii")


def report(root, tools, pob, upstream):
    commits = [revision(pob), revision(upstream)]
    build, versions, digest, raw = client.read_tables(root, tools, mechanics=True)
    physical = p12_inventory.inventory(root, raw["bundles"])
    tables = raw["tables"]
    links = p12_lineage.gem_links(tables)
    strength = p12_lineage.modifier(tables, "Strength1")
    samples = p12_sample.compare_samples(
        links, strength, *((pob / "src/Data" / name).read_text(encoding="utf-8-sig")
                           for name in ("Gems.lua", "ModItem.lua")))
    changed = p12_diff.revision_diff(pob, upstream)
    if commits != [revision(pob), revision(upstream)] or client.installation(root) != build:
        raise ValueError("inputs changed during capture")
    scripts = [Path(m.__file__) for m in (client, p12_diff, p12_inventory, p12_lineage, p12_sample)]
    return {
        "schema": "chayula.inventory/1", "patch_verified": False,
        "sources": {"steam_build": build, "physical": physical, "logical": raw["files"],
                    "tools": versions, "schema_sha256": digest,
                    "code": {p.name: document_hash(p.read_bytes())
                             for p in [*scripts, Path(__file__), client.READER]},
                    "pob": commits[0], "upstream": commits[1]},
        "gem_links": links, "Strength1": strength, "samples": samples,
        "changed_files": changed,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["refresh", "verify"])
    for name in ("install", "tools", "pob", "upstream", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    roots = [p.resolve(strict=True) for p in (args.install, args.tools, args.pob, args.upstream)]
    path = args.out.resolve()
    if args.out.is_symlink() or any(path.is_relative_to(r) for r in [*roots, client.ROOT]):
        parser.error("use a private output file outside the source trees")
    result = report(*roots)
    data = canonical_json(result)
    if args.action == "refresh":
        with path.open("xb") as f:
            f.write(data)
    elif data != path.read_bytes():
        parser.error("inventory or comparison changed")
    print(document_hash(data), len(result["gem_links"]), len(result["changed_files"]),
          {k: all(v["matches"].values()) for k, v in result["samples"].items()})


if __name__ == "__main__":
    main()
