"""Whether the client ships the AI files its monster table names for the minions (#330): it does not, so how a minion chooses between its
effects is a model choice (docs/specs/minion-score.md).

    python scripts/minion_ai_files.py --install <PoE2 Steam dir> --tools <client tools>

Reads MonsterVarieties.AISFile of the varieties of the committed minion snapshot and asks the client's file index for each. Prints the
counts; exits with 1 when a file is found (then the choice can be read), or when the control, a file the client has, is not."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTROL = "metadata/characters/character.ot"
sys.path[:0] = [str(ROOT / "pob2-optimizer")]
from pob2opt.chayula.client import read_files  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    args = ap.parse_args(argv)
    where = args.install.resolve(), args.tools.resolve()
    ours = {v["id"] for v in json.loads((ROOT / "docs/evidence/MINIONS/snapshot.json").read_text(encoding="utf-8"))["varieties"]}
    table = read_files(*where, (), (("MonsterVarieties", ("Id", "AISFile")),))[3]["tables"]["MonsterVarieties"]
    files = sorted({r["AISFile"].lower() for r in table if r["Id"] in ours and r["AISFile"]})
    contents = read_files(*where, (*files, CONTROL))[3]["contents"]
    if contents.get(CONTROL) is None:
        raise SystemExit("the lookup does not find the control file")
    found = [f for f in files if contents.get(f) is not None]
    print(f"{len(ours)} varieties name {len(files)} AI files, {len(found)} of them in the client's files")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
