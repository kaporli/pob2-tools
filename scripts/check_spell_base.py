"""The base spell damage rule of `catalog.minion_effects.scaled` against the values the client itself resolved (#330).

    python scripts/check_spell_base.py --install <PoE2 Steam dir> --tools <client tools>

Takes every value of GrantedEffectStatSetsPerLevel that scales exponentially by the damage effectiveness, computes it at the level of its
row and compares it with BaseResolvedValues. Prints the counts; exits with 1 when more than one value in ten thousand differs."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer")]
from pob2opt.catalog import minion_effects as me  # noqa: E402
from pob2opt.chayula.client import read_files  # noqa: E402

TABLES = (("GameConstants", ("Id", "Value", "Divisor")), ("EffectivenessCostConstants", ("Id",)), ("GrantedEffectStatSets", me.SET_COLUMNS),
          ("GrantedEffectStatSetsPerLevel", (*me.LEVEL_COLUMNS, "BaseResolvedValues")))


def decimal(x):
    """A 32 bit float as the decimal it was written as (seven digits)."""
    return float(f"{x:.7g}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    args = ap.parse_args(argv)
    t = read_files(args.install.resolve(), args.tools.resolve(), (), TABLES)[3]["tables"]
    constants = {r["Id"]: r["Value"] / r["Divisor"] for r in t["GameConstants"]}
    constants = [constants[k] for k in me.CONSTANTS]
    bases = [r["Id"] for r in t["EffectivenessCostConstants"]]
    total = equal = 0
    for r in t["GrantedEffectStatSetsPerLevel"]:
        rates = [decimal(t["GrantedEffectStatSets"][r["StatSet"]][c]) for c in me.SET_COLUMNS]
        for value, how, base, want in zip(r["FloatStatsValues"], r["StatInterpolations"], r["InterpolationBases"], r["BaseResolvedValues"]):
            if how == me.EXPONENTIAL and bases[base] == me.DAMAGE:
                total += 1
                equal += me.scaled(decimal(value), rates, constants, decimal(r["ActorLevel"])) == want
    print(f"{total} values that scale by the damage effectiveness, {equal} equal to the client's own")
    return 0 if total and (total - equal) * 10 ** 4 <= total else 1


if __name__ == "__main__":
    sys.exit(main())
