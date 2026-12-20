"""Every PoB reference in shipped code is declared in docs/specs/pob-free-inventory.md (#259).

The document lists, per file, how many lines match the pattern below. A new reference in a listed file, or in a file not
listed, fails. Paths are matched exactly. Outside the PoB-facing packages only the files of BY_DESIGN may have any.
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
# Files outside the packages that stay PoB-facing (inventory O1 and O3): the P02 catalog export from a pinned PoB checkout,
# values and rotations recorded from PoB runs, and the mana readers owned by #280.
BY_DESIGN = frozenset({
    "catalog/cli.py", "catalog/context.py", "catalog/evidence.py", "catalog/export.py", "catalog/reader.py",
    "catalog/resolve.py", "catalog/rules.py", "catalog/sources.py", "catalog/compatibility.py",
    "combat/attribution.py", "combat/dreamer_search.py", "combat/flicker.py", "combat/mana.py", "combat/policy.py",
    "combat/resolutions.py", "combat/timeline.py", "combat/values.py",
    "cli.py", "concentration.py", "doctor.py", "harvest.py", "legacy_estimates.py", "policy.py"})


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


def test_engine_code_outside_the_by_design_list_has_no_pob_reference():
    stray = sorted(p for p in _found() if p.split("/")[0] not in PACKAGES and p not in BY_DESIGN)
    assert not stray, stray


def test_pob_facing_packages_are_named():
    for name in PACKAGES:
        assert f"`{name}/`" in DOC, name


def test_oracle_helpers_and_hand_tables_are_not_shipped():
    from pob2opt.catalog import gear, passives
    for name in ("comparable", "COMPARE_KEYS", "_FLAG_TAGS", "_KEYWORD_TAGS", "_STATS", "_DEFENCE_STATS", "_WEAPON_STATS",
                 "_EXTRA", "all_templates", "make_rows", "classify"):
        assert not hasattr(passives, name), name
    for name in ("pob_local", "_LOCAL_POB", "classify", "SCHEMA", "make_rows"):
        assert not hasattr(gear, name), name


def test_hit_supports_has_no_hand_table():
    from pob2opt.catalog import hit_supports
    for name in ("_STATS", "_SPECS", "_NEUTRAL", "classify", "_project_v1", "_project_v2"):
        assert not hasattr(hit_supports, name), name
    # the retired table is a test reference under scripts/, not engine data
    ref = (ROOT / "scripts" / "support_stat_table.py").read_text(encoding="utf-8")
    assert "STATS = {" in ref and "gem_stat_descriptions.csd" in DOC and "T4" in DOC


def test_declared_constants_name_what_was_searched():
    from pob2opt.catalog import engine_constants
    assert "No client source found; searched" in engine_constants.__doc__
    assert (engine_constants.LIFE_PER_STRENGTH, engine_constants.MANA_PER_INTELLIGENCE,
            engine_constants.ACCURACY_PER_DEXTERITY) == (2, 2, 6)
    assert (engine_constants.ARMOUR_RATIO, engine_constants.MAX_RESIST_CAP, engine_constants.RESIST_FLOOR) == (10, 90, -200)
    assert not MARKER.search(engine_constants.__doc__)


def test_conversion_map_has_only_client_ids():
    from pob2opt.catalog.skill_conversions import STAT_MAP
    assert len(STAT_MAP) == 68
    assert not [k for k in STAT_MAP if k.startswith("skill_") or "_to_add_as_" in k]
    # every id is a client Stats id of the pinned build: the 27 of PR 1 plus 11 convert and 30 gain-as ids of PR 2
    assert sum(k.startswith("active_skill_") and "_base_" not in k for k in STAT_MAP) == 41
