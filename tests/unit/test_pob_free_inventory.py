"""Every PoB reference in shipped code is declared in docs/specs/pob-free-inventory.md (#259).

The document lists, per file, how many lines match the pattern below. A new reference in a listed file, or in a file not
listed, fails. Paths are matched exactly.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "pob2-optimizer" / "pob2opt"
DOC = (ROOT / "docs" / "specs" / "pob-free-inventory.md").read_text(encoding="utf-8")
MARKER = re.compile(r"\bpob\b|path\s*of\s*building|pathofbuilding|Misc\.lua|SkillStatMap|ModParser"
                    r"|Calc(?:Defence|Offence|Perform|Tools|Setup|ActiveSkill)|Data\.lua|Item\.lua|bases\.lua|Common\.lua",
                    re.IGNORECASE)
PACKAGES = ("evaluation", "lua", "parsers", "chayula", "acquisition", "coverage", "domain", "storage", "market", "sources",
            "schemas")


def _declared():
    block = re.search(r"```pob-refs\n(.*?)```", DOC, re.S)
    assert block, "no pob-refs block"
    out = {}
    for line in block.group(1).splitlines():
        path, count = line.rsplit(" ", 1)
        assert path not in out, f"{path} listed twice"
        out[path] = int(count)
    return out


def _found():
    out = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        n = sum(1 for line in path.read_text(encoding="utf-8").splitlines() if MARKER.search(line))
        if n:
            out[path.relative_to(PACKAGE).as_posix()] = n
    return out


def test_pob_references_match_the_inventory():
    declared, found = _declared(), _found()
    assert found == declared, {k: (declared.get(k), found.get(k)) for k in set(declared) | set(found)
                               if declared.get(k) != found.get(k)}


def test_pob_facing_packages_are_named():
    for name in PACKAGES:
        assert f"`{name}/`" in DOC, name


def test_oracle_helpers_are_not_shipped():
    from pob2opt.catalog import gear, passives
    for name in ("comparable", "COMPARE_KEYS", "_FLAG_TAGS", "_KEYWORD_TAGS"):
        assert not hasattr(passives, name)
    for name in ("pob_local", "_LOCAL_POB"):
        assert not hasattr(gear, name)


def test_conversion_map_has_only_client_ids():
    from pob2opt.catalog.skill_conversions import STAT_MAP
    assert len(STAT_MAP) == 27
    assert not [k for k in STAT_MAP if k.startswith("skill_") or "_to_add_as_" in k]
