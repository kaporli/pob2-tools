"""A shipped module that names PoB must be listed in docs/specs/pob-free-inventory.md (#259)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "pob2-optimizer" / "pob2opt"
DOC = (ROOT / "docs" / "specs" / "pob-free-inventory.md").read_text(encoding="utf-8")
MARKER = re.compile(r"\bPoB\b|PathOfBuilding|Misc\.lua|SkillStatMap|ModParser|Calc(?:Defence|Offence|Perform|Tools|Setup|ActiveSkill)"
                    r"|Data\.lua|Item\.lua|bases\.lua|Common\.lua")
AREAS = ("catalog", "combat")
# PoB-facing packages and modules named as areas in the document.
BY_DESIGN = ("evaluation", "coverage", "lua", "parsers", "chayula", "acquisition", "domain", "storage", "schemas", "market", "sources")


def _shipped():
    for path in sorted(PACKAGE.rglob("*.py")):
        rel = path.relative_to(PACKAGE).as_posix()
        if rel.split("/")[0] not in BY_DESIGN:
            yield rel, path


def test_modules_naming_pob_are_inventoried():
    missing = [rel for rel, path in _shipped()
               if MARKER.search(path.read_text(encoding="utf-8")) and f"`{rel}" not in DOC and f"{rel}" not in DOC]
    assert not missing, f"not in docs/specs/pob-free-inventory.md: {missing}"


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
