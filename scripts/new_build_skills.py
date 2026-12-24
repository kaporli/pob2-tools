"""Score every skill on a bare build on one client build, or compare two such files.

    python scripts/new_build_run.py run <map.json> scripts/new_build_skills.py score <install> <tools> <out.json>   (the new build)
    python scripts/new_build_skills.py score <install> <tools> <out.json>                                           (the old build)
    python scripts/new_build_skills.py compare <old.json> <new.json>

`score` takes the bare builds of `refused_skills.py` with the open skills snapshot: every non-support effect of a gem row, every stat set, every
weapon class it can use, at gem levels 1, 10 and 20 where it has them, the costs at those levels, and the traps and totems of
`check_deployables_pob.py` with `score_deployed`, alone and with Multi Trap. `compare` prints the skills whose damage, rate, damage per second,
survival or refusal differs, each with its values at the highest level.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer"), str(ROOT / "scripts")]


def score(install, tools, out):
    import refused_skills as rs
    from pob2opt.catalog import action_profiles, open_skills, skill_charges, skill_conversions, skill_costs, skill_timing, typed_v3
    from pob2opt.domain.identity import content_hash
    snaps = {"cost": skill_costs.capture2(install, tools), "timing": skill_timing.capture2(install, tools),
             "profile": action_profiles.capture2(install, tools), "damage": typed_v3.capture(install, tools, "v3", links2=True),
             "conversions": skill_conversions.capture(install, tools, links2=True), "charges": skill_charges.capture(install, tools),
             "open_skills": open_skills.capture(install, tools)}
    scorer = rs.cs.from_client(install, tools, {**rs.HASHES, **{k: content_hash(v) for k, v in snaps.items()}}, links2=True)
    replay, opened = scorer.replay, scorer.open_skills
    bases = rs.plain_bases(replay)
    rows = {}
    for eid, tags in sorted(replay._tags.items()):
        have = {lv for e, lv in replay._levels if e == eid}
        usable = [c["class_id"] for c in replay._reqs[(eid,)]["allowed"] if c["class_id"] in bases]
        for level in sorted({1, 10, 20} & have or ({min(have)} if have else {1})):
            sets = 1 + ((replay._levels.get((eid, level)) or {}).get("additional_sets") or 0)
            need = opened.value(eid, "active_skill_requires_X_frenzy_charges", level) if rs.FRENZY in tags else None
            for part in range(1, sets + 1):
                charges = max(need, rs.LATER_SETS.get((eid, part), 0)) if need is not None else 0 if rs.power_skill(replay, eid) else None
                for c in usable or [None]:
                    s = rs.run(scorer, eid, level, part, bases.get(c), charges, pair=rs.TWO_WEAPONS in tags)
                    rows[f"{eid}|{part}|{level}|{c or ''}"] = [s.status, rs.reason_of(s), *(None if v is None else float(v) for v in (s.damage, s.rate, s.dps, s.hit_pct)),
                                                               json.dumps(s.as_dict().get("survival"), sort_keys=True)]
    costs = {f"{r['effect_id']}|{r['level']}": {k: v for k, v in r.items() if k not in ("effect_id", "level", "row")} for r in snaps["cost"]["levels"]
             if r["level"] in (1, 10, 20)}
    traps = deployed(install, tools)
    Path(out).write_text(json.dumps({"bases": bases, "rows": rows, "costs": costs, "traps": traps}), encoding="utf-8")
    print(len({k.split("|")[0] for k in rows}), "skills", len(rows), "rows", sum(r[0] == "scored" for r in rows.values()), "scored")


def deployed(install, tools):
    """{deployer|level|support: [status, dps, limit]} of the traps and totems of `check_deployables_pob.py`, alone and with Multi Trap."""
    import check_deployables_pob as dep
    from pob2opt.catalog import deployables
    from pob2opt.domain.identity import content_hash
    pins = {k: content_hash(v) for k, v in deployables.captures(install, tools).items()}
    scns = [{"deployer": e, "class": c, "weapon": w, "level": lv, "mods": [], "supports": s, "name": n} for e, n, c, w in dep.DEPLOYERS for lv in dep.LEVELS
            for s in ([], [["SupportMultiTrapPlayer", "", 1]]) if not s or "Trap" in e]
    out = {}
    for r in dep.engine_side(install, tools, pins, scns):
        en = r["engine"] or {}
        out[f"{r['deployer']}|{r['level']}|{'Multi Trap' if r['supports'] else ''}"] = [
            r["status"], "; ".join(r["reasons"])[:200], {k: en.get(k) for k in ("dps", "damage")}, {k: v for k, v in (en.get("plan") or {}).items() if isinstance(v, (int, float, str))},
            en.get("unapplied")]
    return out


def compare(old, new):
    a, b = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (old, new))
    if a["bases"] != b["bases"]:
        print("plain bases differ", {c: (a["bases"].get(c), b["bases"].get(c)) for c in {*a["bases"], *b["bases"]} if a["bases"].get(c) != b["bases"].get(c)})
    for x in (a, b):  # row numbers move without a change
        x["costs"] = {k: v["components"] if isinstance(v, dict) else v for k, v in x["costs"].items()}
    for name in ("costs", "traps"):
        d = [k for k in sorted(a[name].keys() & b[name].keys()) if a[name][k] != b[name][k]]
        print(f"{name}: {len(d)} of {len(a[name].keys() & b[name].keys())} differ")
        for k in d:
            print("  ", k, a[name][k], "->", b[name][k])
    a, b = a["rows"], b["rows"]
    print("only old", sorted({k.split("|")[0] for k in a.keys() - b.keys()}), "only new", sorted({k.split("|")[0] for k in b.keys() - a.keys()}))
    diff = {}
    for k in sorted(a.keys() & b.keys()):
        if a[k] != b[k]:
            eid, part, level, c = k.split("|")
            diff.setdefault((eid, part), []).append((int(level), c, a[k], b[k]))
    print(len(a.keys() & b.keys()), "rows in both,", len({e for e, _ in diff}), "skills differ")
    for (eid, part), rows in diff.items():
        level, c, x, y = max(rows, key=lambda r: r[0])
        what = [f"{n} {p:g} -> {q:g} ({100 * (q / p - 1):+.1f}%)" if p and q is not None else f"{n} {p} -> {q}"
                for n, p, q in zip(("damage", "rate", "dps", "hit"), x[2:6], y[2:6]) if p != q]
        what += [f"{x[1]} -> {y[1]}"] if x[:2] != y[:2] else []
        what += ["survival"] if x[6] != y[6] else []
        print(f"{eid} set {part} L{level} {c} [{len(rows)} rows]: " + "; ".join(what))


if __name__ == "__main__":
    globals()[sys.argv[1]](*(Path(p) for p in sys.argv[2:]))
