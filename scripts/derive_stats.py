"""Derive modifier templates from PoB's per-line parse of the passive tree (#246). See docs/specs/ascendancy.md.

Writes (--write) or checks (default) pob2opt/catalog/fixtures/derived_stats.json. Inputs: the client passives
(--excerpt passives.json, or --install and --tools with --passives-hash), --pob-lines (dump_pob_lines.py) and
--pob-flags (pob_flags.json, next to --pob-lines by default).
"""
import argparse
import json
import sys
from pathlib import Path

import check_passives
from pob2opt.catalog import derived_stats
from pob2opt.domain.identity import content_hash


def table_from(index, pob, flags):
    result = derived_stats.derive(index, pob, flags)
    source = {"pob": pob["pob_version"], "tree": pob["tree_version"], "passives": content_hash(
        [index[g] for g in sorted(index)])}
    return derived_stats.build_table(result, source), result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    check_passives.add_input_args(ap)
    ap.add_argument("--pob-lines", type=Path, required=True)
    ap.add_argument("--pob-flags", type=Path)
    ap.add_argument("--write", action="store_true", help="rewrite the committed table")
    args = ap.parse_args(argv)
    index, label = check_passives.read_index(args, ap)
    pob = json.loads(args.pob_lines.read_text(encoding="utf-8"))
    flags = json.loads((args.pob_flags or args.pob_lines.with_name("pob_flags.json")).read_text(encoding="utf-8"))
    table, result = table_from(index, pob, flags)
    print(label, "PoB", pob["pob_version"], "tree", pob["tree_version"])
    print(f"templates {len(table['templates'])}, refused {len(table['refused'])}, "
          f"ambiguous nodes {len(result['ambiguous'])}")
    text = json.dumps(table, indent=1, sort_keys=True) + "\n"
    if args.write:
        derived_stats.TABLE_PATH.write_text(text, encoding="utf-8")
        print("wrote", derived_stats.TABLE_PATH)
        return 0
    same = derived_stats.TABLE_PATH.read_text(encoding="utf-8") == text
    print("committed table is", "current" if same else "STALE")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
