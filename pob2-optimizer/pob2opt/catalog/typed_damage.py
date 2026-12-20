"""Extend the primary-hit projection without changing the historical catalog."""
from ..chayula.client import read_tables
from ..domain.identity import content_hash
from .base_damage import project
from .implicits import project_implicits


def capture(install, tools):
    return build(read_tables(install, tools, extended=True), "catalog.typed_damage/1")


def build(inputs, schema, links2=False):
    data = project(*inputs, links2=links2)
    tables = inputs[-1]["tables"]
    data["schema"] = schema
    data["implicits"] = project_implicits(tables, data["weapons"])
    data["supports"] = []  # the support catalog (v3) is read from the client text by `typed_v3.capture`
    offsets = []
    for row in data["levels"]:
        source = tables["GrantedEffectsPerLevel"][row["level_row"]]
        effect = tables["GrantedEffects"][row["effect_row"]]
        if (source["GrantedEffect"] != row["effect_row"] or source["Level"] != row["level"]
                or effect["Id"] != row["effect_id"] or type(source["offsetMs"]) is not int
                or type(effect["CannotBeSupported"]) is not bool):
            raise ValueError("unresolved level metadata")
        offsets.append({key: row[key] for key in ("effect_id", "level", "level_row")})
        offsets[-1].update(offset_ms=source["offsetMs"], prohibited=effect["CannotBeSupported"])
    data["offsets"] = offsets
    return data


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
