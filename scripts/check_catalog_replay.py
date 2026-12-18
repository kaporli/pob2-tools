"""Check every primary effect level against a second local DAT read."""
import argparse
from collections import Counter
from pathlib import Path

from pob2opt.catalog.skill_costs import capture
from pob2opt.chayula.client import read_tables
from pob2opt.combat.catalog_replay import CatalogReplay
from pob2opt.combat.encounter import Actor, Action, Target
from pob2opt.domain.identity import content_hash


def check(install, tools, expected_hash):
    snapshot = capture(install, tools)
    engine = CatalogReplay(snapshot, expected_hash)
    build, _, digest, raw = read_tables(install, tools, mechanics=True)
    sources = snapshot["sources"]
    if (build, digest, raw["files"]) != (sources["steam_build"], sources["schema_sha256"], sources["files"]):
        raise ValueError("client input changed between reads")
    tables = raw["tables"]
    counts = Counter()
    records = []
    for row in snapshot["levels"]:
        source = row["level_row"]
        level = tables["GrantedEffectsPerLevel"][source]
        effect = tables["GrantedEffects"][level["GrantedEffect"]]
        types = [tables["CostTypes"][i] for i in effect["CostTypes"]]
        expected = not effect["IsSupport"] and types == [{"Id": "Mana", "Divisor": 1}]
        request = (Action(0, effect["Id"], "target", 1, 1), level["Level"])

        def run(mana):
            return engine.run(Actor(mana), [Target("target", 2)], [request], 2)

        initial = 100_000
        replay = run(initial)
        result = replay.result
        if expected:
            amount, = level["CostAmounts"]
            if (replay.status != "modeled" or result is None or result.actor.mana != initial - amount
                    or result.trace[0].mana_spent != amount or result.effective != 1
                    or replay.bindings[0].level_row != source):
                raise ValueError(f"payment mismatch at level row {source}")
            if amount:
                low = run(amount - 1).result
                if low is None or low.effective or low.actor.mana != amount - 1:
                    raise ValueError(f"unaffordable payment at level row {source}")
            counts["paid" if amount else "zero"] += 1
        else:
            if replay.status != "unsupported" or result is not None:
                raise ValueError(f"unsupported row accepted at {source}")
            counts["unsupported"] += 1
        records.append([source, replay.status, result.actor.mana if result else None])
    print(build, dict(counts), content_hash(records))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--expected-hash", required=True)
    args = parser.parse_args()
    check(args.install.resolve(), args.tools.resolve(), args.expected_hash)
