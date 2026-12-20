"""Project primary (non-support) gem links into action profiles."""


def _int(v):
    if type(v) is not int or v < 0:
        raise ValueError("expected non-negative int, got %r" % (v,))
    return v


def _bool(v):
    if type(v) is not bool:
        raise ValueError("expected bool, got %r" % (v,))
    return v


def _str(v):
    if type(v) is not str or not v:
        raise ValueError("expected non-empty string, got %r" % (v,))
    return v


def _list(v):
    if type(v) is not list:
        raise ValueError("expected list, got %r" % (v,))
    return v


def _field(row, key, check):
    if type(row) is not dict or key not in row:
        raise ValueError("missing key %r" % (key,))
    return check(row[key])


def _row(tables, name, index):
    rows = _field(tables, name, _list)
    if index >= len(rows):
        raise ValueError("%s row %d out of range" % (name, index))
    row = rows[index]
    if type(row) is not dict:
        raise ValueError("%s row %d is not a dict" % (name, index))
    return row


def project_profiles(tables, links):
    """Return profiles sorted by effect_id for each unique primary link."""
    if type(tables) is not dict:
        raise ValueError("tables must be a dict")
    try:
        it = iter(links)
    except TypeError:
        raise ValueError("links must be iterable")
    seen = {}
    for link in it:
        effect_id = _field(link, "effect_id", _str)
        effect_row = _field(link, "effect_row", _int)
        support = _field(link, "support", _bool)
        effect = _row(tables, "GrantedEffects", effect_row)
        if (_field(effect, "Id", _str) != effect_id
                or _field(effect, "IsSupport", _bool) != support):
            raise ValueError("link does not match GrantedEffects row %d" % effect_row)
        key = (effect_id, effect_row)
        if support or key in seen:
            continue
        active_row = _field(effect, "ActiveSkill", _int)
        active = _row(tables, "ActiveSkills", active_row)
        type_rows = _field(active, "ActiveSkillTypes", _list)
        tags = {
            _field(_row(tables, "ActiveSkillType", _int(i)), "Id", _str)
            for i in type_rows
        }
        seen[key] = {
            "effect_id": effect_id,
            "effect_row": effect_row,
            "active_row": active_row,
            "active_id": _field(active, "Id", _str),
            "manual": _field(active, "IsManuallyCasted", _bool),
            "gem": _field(active, "IsGem", _bool),
            "tags": sorted(tags),
        }
    return [seen[k] for k in sorted(seen)]


def capture2(install, tools):
    """catalog.action_profiles/2 (#313): profiles of the additional effects of gems too (`gem_links2`)."""
    from ..chayula.client import read_tables
    from ..chayula.p12_lineage import gem_links2

    build, versions, digest, raw = read_tables(install, tools, links2=True)
    tables = raw["tables"]
    return {
        "schema": "catalog.action_profiles/2", "patch_verified": False,
        "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                    "files": raw["files"], "bundles": raw["bundles"]},
        "profiles": project_profiles(tables, gem_links2(tables)),
    }


def capture(install, tools):
    """Read the extra active-skill table without changing existing snapshot hashes."""
    from ..chayula.client import read_tables
    from ..chayula.p12_lineage import gem_links

    build, versions, digest, raw = read_tables(install, tools, profiles=True)
    tables = raw["tables"]
    return {
        "schema": "catalog.action_profiles/1", "patch_verified": False,
        "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                    "files": raw["files"], "bundles": raw["bundles"]},
        "profiles": project_profiles(tables, gem_links(tables)),
    }


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    from ..domain.identity import content_hash

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"], len(snapshot["profiles"]), content_hash(snapshot))
