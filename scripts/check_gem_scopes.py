"""Which gems a level stat reaches by the client's gem tags, and by the skill types the older readers use (#373).

    python scripts/check_gem_scopes.py --install <PoE2 Steam dir> --tools <client tools> --json FILE

Per level stat of the build: the active and meta gems reached by tags (`combat.gem_levels`), by the skill types and attribute requirement of
`catalog.granted_skills`, and by the tags of its round 3 lexicon row, with the gems only one of the two reaches."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pob2opt.catalog import client_stats, gem_levels, granted_skills  # noqa: E402
from pob2opt.chayula.client import read_files  # noqa: E402
from pob2opt.combat import gem_levels as gl  # noqa: E402

PERCENT = {a: f"{a}RequirementPercent" for a in granted_skills.ATTRIBUTES}


def compare(snap, granted, types, needs, derive):
    """{stat: row}. types: {effect: skill types}; needs: {effect: attributes}; derive(stat): its lexicon rows."""
    reach = {e: set(gl.reaching(snap, e, True)) for e, g in snap["gems"].items() if g["type"] != "support"}
    out, level_stats = {}, granted["level_stats"]
    for stat in sorted(gl.level_stats(snap) - {gl.JEWEL_SKILL, gl.JEWEL_LEVEL}):
        tagged = {e for e, s in reach.items() if stat in s}
        row = out[stat] = {"by_tags": len(tagged)}

        def versus(name, other, row=row, tagged=tagged):
            row[name] = {"gems": len(other), "only_tags": len(tagged - other), "only_types": len(other - tagged),
                         "examples": sorted(tagged ^ other)[:3]}
        if stat in level_stats["global"]:
            g = level_stats["global"][stat]
            versus("granted", {e for e in reach if set(g["types"]) <= types[e] and (not g["requires"] or g["requires"] in needs[e])})
        elif stat in level_stats["per_gem"]:
            versus("granted", set(level_stats["per_gem"][stat]["effects"]) & set(reach))
        else:
            row["granted"] = "refused: " + level_stats["unclassified"].get(stat, {}).get("reason", "not listed")
        for r in derive(stat):
            if r["name"] == "SkillLevel":
                need = set(r["tags_required"]) | set(r["keywords_required"])
                versus("round3", {e for e in reach if need <= types[e]})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    where = args.install.resolve(), args.tools.resolve()
    t = read_files(*where, (), (("ActiveSkillType", ("Id",)), ("ActiveSkills", ("ActiveSkillTypes",)), ("GrantedEffects", ("Id", "ActiveSkill")),
                                ("GemEffects", ("GrantedEffect",)), ("SkillGems", ("GemEffects", *PERCENT.values()))))[3]["tables"]
    types = {e["Id"]: {t["ActiveSkillType"][i]["Id"] for i in (t["ActiveSkills"][e["ActiveSkill"]]["ActiveSkillTypes"] if e["ActiveSkill"]
                                                              is not None else ())} for e in t["GrantedEffects"]}
    needs = {}
    for g in t["SkillGems"]:
        for ref in g["GemEffects"]:
            needs.setdefault(t["GrantedEffects"][t["GemEffects"][ref]["GrantedEffect"]]["Id"], {a for a, c in PERCENT.items() if g[c] > 0})
    stats, lex = client_stats.load(client_stats.capture(*where)), client_stats.lexicon(2)

    def derive(stat):
        got = client_stats.derive(stat, stats["stats"].get(stat), stats["text"].get(stat), lex)
        return client_stats.rows(stat, 1, "scope", got) if got["templates"] else []
    out = compare(gem_levels.load(gem_levels.capture(*where)), granted_skills.load(granted_skills.capture(*where)), types, needs, derive)
    for stat, row in out.items():
        print(stat, row)
    if args.json:
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
