"""The time bound of the minion attacks that last as long as their animation on a monster without an attack time (#330).

    python scripts/minion_animation_ends.py --install <PoE2 Steam dir> --tools <client tools>

No table holds the length of an animation: it is in the model's binary skeleton. The monster's .act file names the animation of the effect and its
.ao file the timed events of that animation; the last one ends no later than the animation. Prints that time for each effect of
`combat.minion_effects.ANIMATION_MS`, and exits with 1 when it differs."""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer")]
from pob2opt.chayula.client import read_files  # noqa: E402
from pob2opt.combat.minion_effects import ANIMATION_MS  # noqa: E402

TABLES = (("MonsterVarieties", ("Id", "ACTFiles", "AOFiles")), ("GrantedEffects", ("Id", "Animation")), ("Animation", ("Id",)))


def last_event(text, animation):
    """The latest time (seconds) of an event of the animation in an .ao file."""
    ends = [0.0]
    for m in re.finditer(rf'"name":\s*"{re.escape(animation)}",\s*"events":\s*(?=\[)', text):
        for event in json.JSONDecoder().raw_decode(text, m.end())[0]:
            ends += [event.get("time", 0.0), event.get("end_time", 0.0)]
    return max(ends)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    args = ap.parse_args(argv)
    where = args.install.resolve(), args.tools.resolve()
    tables = read_files(*where, (), TABLES)[3]["tables"]
    files = {r["Id"]: (r["ACTFiles"], r["AOFiles"]) for r in tables["MonsterVarieties"]}
    kinds = {r["Id"]: tables["Animation"][r["Animation"]]["Id"] for r in tables["GrantedEffects"] if r["Id"] in ANIMATION_MS}
    varieties = json.loads((ROOT / "docs/evidence/MINIONS/snapshot.json").read_text(encoding="utf-8"))["varieties"]
    wrong = 0
    for effect, want in ANIMATION_MS.items():
        variety = next(v["id"] for v in varieties if effect in v["effects"])
        act, ao = (f[0].lower() for f in files[variety])
        texts = {k: v.replace("\0", "") for k, v in read_files(*where, (act, ao))[3]["contents"].items()}
        name = re.search(rf'^\s*{kinds[effect]}\s*=\s*"(\w+)"', texts[act], re.M)[1]
        got = round(last_event(texts[ao], name) * 1000)
        wrong += got != want
        print(f"{effect}: {kinds[effect]} is {name}, its last event ends at {got} ms ({'as' if got == want else 'not as'} in the model)")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
