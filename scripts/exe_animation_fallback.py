"""Where the game executable follows the fallback of an animation (#330): the length of an animation a monster's files do not have.

    python scripts/exe_animation_fallback.py --exe <PathOfExileSteam.exe>

A row of the client's `Animation` table names another row at offset 0xa (`Mainhand_AnimationKey` in the community schema). The scan lists the reads of that offset in the two
functions of build 27615557 that look an animation up, and the calls of the first to itself: it asks for the monster's animation and, without one, for the row's fallback. Fails
when one of the two is not there. Read only: the file is opened for reading, nothing is run or patched. Needs `capstone`.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exe_monster_damage_table import Image  # noqa: E402

LOOKUP, CHAIN, FALLBACK = 0x2234D20, 0x207F560, 0xA  # build 27615557


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exe", type=Path, required=True)
    image = Image(ap.parse_args(argv).exe.read_bytes())
    ok = True
    for f in (LOOKUP, CHAIN):
        code = list(image.code(f)) if image.start(f) == f else []
        reads = [hex(i.address) for i in code if i.mnemonic == "mov" and re.search(rf"\[r\w+ \+ {FALLBACK:#x}\]$", i.op_str)]
        again = [hex(i.address) for i in code if i.mnemonic == "call" and i.op_str == hex(f)]
        print(hex(f), "reads the fallback at", reads, "and calls itself at", again)
        ok &= bool(reads) and (f != LOOKUP or bool(again))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
