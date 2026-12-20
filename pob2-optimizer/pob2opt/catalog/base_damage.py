"""Pinned offline inputs for primary attack and spell base hits."""
from ..chayula.client import read_tables
from ..chayula.p12_lineage import gem_links, gem_links2
from ..domain.identity import content_hash
from .action_profiles import project_profiles
from .damage_levels import project_levels
from .skill_costs import project_costs
from .weapons import project_requirements, project_weapons


def capture(install, tools):
    return project(*read_tables(install, tools, damage=True))


def project(build, versions, digest, raw, links2=False):
    """links2 (#313): also the effects a gem lists as additional (`gem_links2`). The default is unchanged."""
    tables = raw["tables"]
    links = gem_links2(tables) if links2 else gem_links(tables)
    profiles = project_profiles(tables, links)
    costs = project_costs(tables, links)
    return {
        "schema": "catalog.base_damage/1", "patch_verified": False,
        "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                    "files": raw["files"], "bundles": raw["bundles"]},
        "requirements": project_requirements(tables, profiles),
        "weapons": project_weapons(tables),
        "levels": project_levels(tables, costs, profiles),
    }


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"],
          {k: len(snapshot[k]) for k in ("weapons", "requirements", "levels")},
          content_hash(snapshot))
