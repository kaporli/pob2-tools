"""Which stats the client's registered minion, companion and shade formulas read (#330, method of docs/specs/client-executable.md).

    python scripts/exe_minion_formulas.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl [--out file.json | --check file.json]

A virtual stat is registered with `mov edx, <index>`, `lea r8, [formula]` and a call to the registrar. For each stat of `FORMULAS` this
finds the formula and lists the stat ids its code loads as an immediate, in code order, up to the end of the function (int3 padding).
Read only: nothing is run or patched, and only stat ids and RVAs are written. The rules read off the formulas are in
docs/specs/minion-score.md in words. Needs `capstone` (the analysis venv has it)."""
import argparse
import json
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exe_stat_loads import scan, stat_indices, text_section  # noqa: E402

REGISTRAR = 0x26398F0  # (stat set, index, formula, flags): registers the formula of a virtual stat
FORMULAS = (
    "virtual_minion_damage_+%", "virtual_minion_damage_+%_final", "virtual_minion_attack_speed_+%", "virtual_minion_cast_speed_+%",
    "virtual_minion_critical_strike_chance_+%", "virtual_minion_critical_strike_multiplier_+", "virtual_companion_damage_+%",
    "virtual_minion_elemental_resistance_%", "virtual_minion_additional_physical_damage_reduction_%", "virtual_minion_resummon_speed_+%",
    "minion_added_attack_damage_+%_final_from_offensive_multiplier", "virtual_minion_skill_area_of_effect_+%",
    "virtual_minion_cooldown_recovery_+%", "minion_duration", "number_of_zombies_allowed",
    "number_of_husks_allowed", "number_of_raging_spirits_allowed", "number_of_skeletal_constructs_allowed", "number_of_skeletons_allowed",
    "number_of_spectres_allowed", "number_of_wardbound_minions_allowed", "virtual_number_of_wolves_allowed", "virtual_max_azmerian_swarms")
# Asked for with the limit rule: every formula that loads this stat is a temporary minion limit.
TEMPORARY = "temporary_minion_limit_+"


class Image:
    def __init__(self, path, stats):
        from capstone import CS_ARCH_X86, CS_MODE_64, Cs
        data = path.read_bytes()
        self.va, self.text = text_section(data)
        self.index = stat_indices(stats)
        self.names = {v: k for k, v in self.index.items()}
        self.md = Cs(CS_ARCH_X86, CS_MODE_64)

    def code(self, rva, size):
        return self.md.disasm(self.text[rva - self.va:rva - self.va + size], rva)

    def registered(self):
        """{stat id: formula RVA}: every call to the registrar with the index and formula set up before it in the same stub (up to 160 bytes)."""
        out, i = {}, self.text.find(b"\xe8")
        while i >= 0:
            if self.va + i + 5 + struct.unpack_from("<i", self.text, i + 1)[0] == REGISTRAR:
                window = self.text[max(i - 160, 0):i].rpartition(b"\xcc\xcc")[2]
                lea = window.rfind(b"\x4c\x8d\x05", 0, len(window) - 4)
                stat = self.loaded(window)
                if lea >= 0 and stat:
                    at = self.va + i - len(window) + lea
                    out[stat] = at + 7 + struct.unpack_from("<i", window, lea + 3)[0]
            i = self.text.find(b"\xe8", i + 1)
        return out

    def loaded(self, window):
        """The stat of the last `mov edx, <index>` in `window`. A 0xba byte inside another operand reads as a huge index: skip it."""
        at = window.rfind(b"\xba", 0, len(window) - 4)
        while at >= 0:
            stat = self.names.get(struct.unpack_from("<I", window, at + 1)[0])
            if stat:
                return stat
            at = window.rfind(b"\xba", 0, at)
        return None

    def reads(self, rva, size=0x4000):
        """Stat ids loaded by the function at `rva`, in code order."""
        out = []
        for ins in self.code(rva, size):
            if ins.mnemonic == "int3":
                break
            m = re.fullmatch(r"edx, (0x[0-9a-f]+)", ins.op_str) if ins.mnemonic == "mov" else None
            name = self.names.get(int(m[1], 16)) if m else None
            if name and int(m[1], 16) > 0xFF and name not in out:  # small immediates are flags and counts, not stats
                out.append(name)
        return out


def build(image):
    found = image.registered()
    formulas = {}
    for stat in FORMULAS:
        rva = found.get(stat)
        formulas[stat] = None if rva is None else {"rva": hex(rva), "reads": image.reads(rva)}
    starts = sorted((rva, stat) for stat, rva in found.items())
    _, loads = scan(image.va, image.text, image.index[TEMPORARY])
    limits = set()
    for load in (int(x, 16) for x in loads):
        rva, stat = max((s for s in starts if s[0] <= load), default=(None, None))
        if rva is not None and TEMPORARY in image.reads(rva):
            limits.add(stat)
    return {"registered": len(found), "formulas": formulas, "temporary_limits": sorted(limits)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--stats", type=Path, required=True)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--check", type=Path)
    args = ap.parse_args(argv)
    got = build(Image(args.exe, args.stats))
    text = json.dumps(got, indent=1) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8", newline="\n")
    if args.check:
        same = json.loads(args.check.read_text(encoding="utf-8")) == got
        print("record matches" if same else "record differs")
        return 0 if same else 1
    print(f"{got['registered']} registered formulas; not registered: {[k for k, v in got['formulas'].items() if v is None]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
