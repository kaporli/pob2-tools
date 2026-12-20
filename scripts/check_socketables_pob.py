"""Dev-only oracle for socketed runes and soul cores (#321): the engine against PoB 0.26.0 (2e216b1, runs/p12-dev).

PoB is an oracle only. Rows:

* lines: for every core and each non-jewellery item class, the numbers on the lines PoB lists for the core socketed in an item
  of that class (`item.runeModLines`, normal and Bonded apart) against the numbers of the engine's `SoulCoreStats` rows
  (`Socketables.rows_for`). A core PoB has no data for (`data.itemMods.Runes`) is counted apart, not compared.
* armour / weapon: a Full Plate and a bow with a rune: the item defence and the weapon's added fire damage PoB computes
  against the engine's local rows.
* effect: "N% increased effect of Socketed Runes" on the item: the scaled numbers of PoB against the engine's.
* bonded: the base Life of a build with a Robust Rune, with and without the Wisdom of the Maji node, against the engine.
Jewellery, quiver and fishing rod classes are not compared: PoB gives them nothing (the client allows `All` stats on jewellery
through `CanSocketInJewellery`; that is engine-only).

With --pob-results the PoB side is read from a saved file; without it PoB runs (--pob2-mcp, --pob-root). The engine side reads
a snapshot file (`python -m pob2opt.catalog.socketables --out`). PYTHONPATH `pob2-optimizer;scripts`.
"""
import argparse
import json
import re
import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "docs" / "evidence" / "P09-T01.1" / "seed" / "export-flicker-main.xml"
NUM = re.compile(r"\d+(?:\.\d+)?")
SKIP_GROUPS = ("jewellery", "other")
RAW = ["Rarity: RARE", "Test", "{base}", "Sockets: {sockets}", "{runes}", "LevelReq: 1", "Implicits: 0", "Corrupted"]
LINES = ("local out={} for _,job in ipairs(%s) do local it=build.itemsTab it:CreateDisplayItemFromRaw(job.raw,false) "
         "local item=it.displayItem local r={core=job.core,cls=job.cls,known=data.itemMods.Runes[job.name]~=nil,lines={}} "
         "for _,m in ipairs(item.runeModLines or {}) do r.lines[#r.lines+1]={m.line,m.bonded and true or false} end "
         "out[#out+1]=r end return out")
EQUIP = ("local it=build.itemsTab it:CreateDisplayItemFromRaw(%s,false) local item=it.displayItem it:AddDisplayItem(true) "
         "local s=it.slots[%s] s:SetSelItemId(item.id) it:PopulateSlots() build.buildFlag=true build.calcsTab:BuildOutput() ")
STR = "local m=build.calcsTab.mainEnv.player.modDB return m:Sum('BASE',nil,'Str')"
LIFE = "local m=build.calcsTab.mainEnv.player.modDB return m:Sum('BASE',nil,'Life')"
NODE = ("local spec=build.spec local n=spec.nodes[%d] if %s then spec.allocNodes[%d]=n else spec.allocNodes[%d]=nil end "
        "build.buildFlag=true build.calcsTab:BuildOutput() return true")


def lua(v):
    """A Lua literal of a JSON value (strings are JSON-quoted, which Lua reads for these texts)."""
    if isinstance(v, dict):
        return "{" + ",".join(f"[{lua(k)}]={lua(x)}" for k, x in v.items()) + "}"
    if isinstance(v, (list, tuple)):
        return "{" + ",".join(lua(x) for x in v) + "}"
    return json.dumps(v, ensure_ascii=False)


def pob_base(e, ids):
    """{id: PoB base name} for the ids PoB knows."""
    code = "local out={} for _,id in ipairs(%s) do local b=data.itemBases[id] if b and b.name then out[id]=b.name end end return out"
    return e.eval_lua(code % lua(ids))


def representative_bases(e, body):
    """One base per non-jewellery class that PoB knows by name and that is not a unique's base."""
    ids = sorted(i for i in body["bases"] if "Unique" not in i and "Demigod" not in i)
    names = pob_base(e, ids)
    out = {}
    for i in ids:
        cls = body["bases"][i]
        if body["classes"][cls]["group"] not in SKIP_GROUPS and i in names and cls not in out:
            out[cls] = (i, names[i])
    return out


def run_pob(mcp, root, body, keep_lines=None):
    sys.path.insert(0, str(mcp.resolve()))
    from pob2mcp.engine import Pob2Engine
    e = Pob2Engine(str(root.resolve()))
    e.call("load_build_xml", {"xml": SEED.read_text(encoding="utf-8")})
    bases = representative_bases(e, body)
    out = {"bases": {c: b for c, b in bases.items()}, "lines": [] if keep_lines is None else keep_lines, "calc": []}
    for cls, (_, name) in sorted(bases.items() if keep_lines is None else ()):
        jobs = [{"core": k, "cls": cls, "name": c["name"], "raw": "\n".join(RAW).format(base=name, sockets="S", runes="Rune: " + c["name"])}
                for k, c in sorted(body["cores"].items())]
        out["lines"] += e.eval_lua(LINES % lua(jobs))

    def item(base, runes, extra=(), slot="Body Armour"):
        raw = "\n".join(RAW).format(base=base, sockets=" ".join("S" * 1 for _ in runes), runes="\n".join("Rune: " + r for r in runes))
        raw = "\n".join(raw.split("\n") + list(extra))
        return EQUIP % (json.dumps(raw), json.dumps(slot))

    e.eval_lua(item("Full Plate", ["Iron Rune"]) + "return 1")
    out["calc"].append({"kind": "armour", "input": ["Full Plate", "Iron Rune"], "pob": e.eval_lua(
        "local a=build.itemsTab.items[build.itemsTab.slots['Body Armour'].selItemId].armourData return a.Armour")})
    bow = bases["Bow"][1]
    e.eval_lua(item(bow, ["Desert Rune"], slot="Weapon 1") + "return 1")
    out["calc"].append({"kind": "weapon", "input": [bow, "Desert Rune"], "pob": e.eval_lua(
        "local w=build.calcsTab.mainEnv.player.weaponData1 return {w.FireMin,w.FireMax}")})
    for pct in (0, 25, 50, 100):
        extra = [f"{pct}% increased effect of Socketed Runes"] if pct else []
        e.eval_lua(item("Full Plate", ["Iron Rune"], extra) + "return 1")
        armour = e.eval_lua("local a=build.itemsTab.items[build.itemsTab.slots['Body Armour'].selItemId].armourData return a.Armour")
        e.eval_lua(item("Full Plate", ["Robust Rune"], extra) + "return 1")
        out["calc"].append({"kind": "effect", "input": [pct], "pob": {"armour": armour, "str": e.eval_lua(STR)}})
    for on in (False, True):
        e.eval_lua(NODE % (42253, "true" if on else "false", 42253, 42253))
        # the build's other items carry runes too: take the difference of this item
        for runes, pct in (([], 0), (["Robust Rune"], 0), (["Robust Rune"], 100)):
            extra = [f"{pct}% increased effect of Socketed Runes"] if pct else []
            e.eval_lua(item("Full Plate", runes, extra) + "return 1")
            out["calc"].append({"kind": "bonded", "input": [on, runes, pct], "pob": e.eval_lua(LIFE)})
    return out


def numbers(lines, bonded):
    return sorted(round(float(x), 4) for text, b in lines if b == bonded for x in NUM.findall(text))


def norm(text):
    return " ".join(text.lower().split())


def _fmt(value, spec):
    value = Fraction(value)
    shown = str(int(value)) if value.denominator == 1 else f"{float(value):.2f}".rstrip("0").rstrip(".")
    return ("+" + shown if spec and spec.startswith("+") and value >= 0 else shown)


def shown(text, pairs):
    """The lines the client text gives for a row's [stat, value] pairs, as strings: the variant admitted by the values, its placeholders
    after the handlers (per minute to per second, negate, divide by a hundred, ...). A stat the text has no entry for shows nothing."""
    from pob2opt.catalog import stat_text
    values, done, out = dict(pairs), set(), []
    for stat, value in pairs:
        entry = (text.get(stat) or {}).get("entry")
        if entry is None or stat in done:
            continue
        ids = entry["stats"]
        done |= set(ids)
        vals = [values.get(i, 0) for i in ids]
        variant = next((v for v in entry["variants"] if all(stat_text.admits(c, x) for c, x in zip(v["conds"], vals))), None)
        if variant is None:
            out.append(f"<no variant for {stat}>")
            continue

        def put(m):
            i = int(m.group(1))
            factor, sign, _ = stat_text.scale({n: a for n, a in variant["handlers"].items() if i + 1 in a})
            return _fmt(vals[i] * factor * sign, m.group(2))

        out.append(norm(stat_text.clean(re.sub(r"\{(\d+)(?::([^}]*))?\}", put, variant["text"]))))
    return out


# Client categories PoB cannot place: it keys a row by the lower-cased category id, and no PoB item type is named "sword".
POB_CATEGORY_GAPS = ("Sword",)


def engine_lines(soc, core, cls):
    text = soc.body["stat_text"]
    normal, bonded = [], []
    for row in soc.rows_for(core, cls):
        if row["category"] in POB_CATEGORY_GAPS:
            continue
        normal += shown(text, row["stats"])
        bonded += shown(text, row["bonded"])
    return words(normal), words(bonded)


def words(lines):
    """The words of the lines, sorted: PoB wraps long lines, so the wording is compared, not the line breaks."""
    return sorted(" ".join(lines).split())


def pob_lines(lines, bonded):
    return words([norm(re.sub(r"^Bonded:\s*", "", t)) for t, b in lines if b == bonded])


def engine_side(body, pob):
    from pob2opt.catalog import socketables
    from pob2opt.combat.defences import _rnd
    from pob2opt.catalog.gear import GearIndex, item_modifiers
    from pob2opt.domain.identity import content_hash
    soc = socketables.load(body, content_hash(body))
    life = {}
    rows, tally = [], {"compared": 0, "ok": 0, "pob_has_no_data": 0}
    for r in pob["lines"]:
        if not r["known"]:
            tally["pob_has_no_data"] += 1
            continue
        if any(x["category"] in POB_CATEGORY_GAPS for x in soc.rows_for(r["core"], r["cls"])):
            tally["pob_category_gap_rows"] = tally.get("pob_category_gap_rows", 0) + 1  # compared without those rows
        want = engine_lines(soc, r["core"], r["cls"])
        got = (pob_lines(r["lines"], False), pob_lines(r["lines"], True))
        ok = want == got
        tally["compared"] += 1
        tally["ok"] += ok
        if not ok:
            rows.append({"kind": "lines", "input": [r["core"], r["cls"]], "engine": want, "pob": got, "lines": r["lines"], "ok": False})
    idx = GearIndex({})
    idx.derived = {}
    idx.socketables = soc
    by_name = {c["name"]: k for k, c in body["cores"].items()}
    base_of = {c: b for c, (b, _) in pob["bases"].items()}
    for c in pob["calc"]:
        if c["kind"] == "armour":
            out = item_modifiers([{"slot": "Body Armour", "base_id": base_of["Body Armour"], "mods": [], "soul_cores": [by_name["Iron Rune"]]}], idx, [])
            inc = sum(r["value"] for r in out["rows"] if r["name"] == "Armour" and r["kind"] == "INC")
            base = 270  # Full Plate base armour (client armour_bases)
            got = _rnd(base * (1 + inc / 100))
            rows.append({"kind": "armour", "input": c["input"], "engine": got, "pob": c["pob"], "ok": got == c["pob"]})
        elif c["kind"] == "weapon":
            out = item_modifiers([{"slot": "Weapon 1", "base_id": base_of["Bow"], "mods": [], "soul_cores": [by_name["Desert Rune"]]}], idx,
                                 [{"base_id": base_of["Bow"]}])
            got = out["local"]["Weapon 1"]["added"]["fire"]
            rows.append({"kind": "weapon", "input": c["input"], "engine": got, "pob": c["pob"], "ok": got == c["pob"]})
        elif c["kind"] == "effect":
            pct = c["input"][0]
            eidx = GearIndex({"Eff": {"id": "Eff", "level": 1, "granted": False, "stats": [[soc.effect["Rune"], [0, 100]]]}})
            eidx.derived = {}
            eidx.socketables = soc
            mods = [{"mod_id": "Eff", "values": [pct]}] if pct else []

            def worn(core):
                return [{"slot": "Body Armour", "base_id": base_of["Body Armour"], "mods": mods, "soul_cores": [by_name[core]]}]

            out = item_modifiers(worn("Iron Rune"), eidx, [])
            inc = sum(r["value"] for r in out["rows"] if r["name"] == "Armour" and r["kind"] == "INC")
            armour = _rnd(270 * (1 + inc / 100))
            rows.append({"kind": "effect armour", "input": c["input"], "engine": armour, "pob": c["pob"]["armour"],
                         "ok": armour == c["pob"]["armour"]})
            out = item_modifiers(worn("Robust Rune"), eidx, [])
            got = sum(r["value"] for r in out["rows"] if r["stat"] == "additional_strength")
            if pct == 0:
                strength0 = (c["pob"]["str"], got)
            want = c["pob"]["str"] - strength0[0] + strength0[1]  # PoB's Strength with the rune, as the engine's own base
            exact = Fraction(strength0[1] * (100 + pct), 100)
            # PoB scales 9 Strength by 125% to 11 (it drops the fraction); the client gives no rounding, so the engine refuses the line.
            ok = got == want if exact.denominator == 1 else (got == 0 and bool(out["refusals"]) and want == int(exact))
            rows.append({"kind": "effect strength", "input": c["input"], "engine": got, "pob": want, "ok": ok,
                         **({} if exact.denominator == 1 else {"note": f"exact {exact}: PoB drops the fraction, the engine refuses the line"})})
        elif c["kind"] == "bonded":
            cores = [by_name[n] for n in c["input"][1]]
            pct = c["input"][2]
            eidx = GearIndex({"Eff": {"id": "Eff", "level": 1, "granted": False, "stats": [[soc.effect["Rune"], [0, 100]]]}})
            eidx.derived = {}
            eidx.socketables = soc
            mods = [{"mod_id": "Eff", "values": [pct]}] if pct else []
            out = item_modifiers([{"slot": "Body Armour", "base_id": base_of["Body Armour"], "mods": mods, "soul_cores": cores}],
                                 eidx, [], bonded=c["input"][0])
            life[(c["input"][0], len(c["input"][1]), pct)] = (sum(r["value"] for r in out["rows"] if r["stat"] == "base_maximum_life"), c["pob"])
    for pct in (0, 100):
        if (True, 1, pct) not in life:
            continue
        # PoB's Life also moves with the rune's Strength: the Bonded gain is the node-on difference minus the node-off one.
        pob_gain = ((life[(True, 1, pct)][1] - life[(True, 0, 0)][1]) - (life[(False, 1, pct)][1] - life[(False, 0, 0)][1]))
        got = life[(True, 1, pct)][0] - life[(False, 1, pct)][0]
        rows.append({"kind": "bonded", "input": ["Robust Rune", f"{pct}% rune effect", "node allocated minus not allocated"],
                     "engine": got, "pob": pob_gain, "ok": got == pob_gain})
        rows.append({"kind": "bonded", "input": ["Robust Rune", f"{pct}% rune effect", "node not allocated: Bonded Life applied"],
                     "engine": life[(False, 1, pct)][0], "pob": 0, "ok": life[(False, 1, pct)][0] == 0})
    return rows, tally



def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", type=Path, required=True)
    ap.add_argument("--pob-results", type=Path)
    ap.add_argument("--save-pob", type=Path)
    ap.add_argument("--keep-lines", type=Path, help="run PoB for the calc rows only, keeping the line results of this file")
    ap.add_argument("--pob2-mcp", type=Path, default=Path.home() / "PycharmProjects/pob2-mcp")
    ap.add_argument("--pob-root", type=Path)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    for k in ("snapshot", "pob_results", "save_pob", "keep_lines", "json", "pob2_mcp", "pob_root"):
        if getattr(args, k):
            setattr(args, k, getattr(args, k).resolve())  # the engine changes the working directory
    body = json.loads(args.snapshot.read_text(encoding="utf-8"))
    kept = json.loads(args.keep_lines.read_text(encoding="utf-8"))["lines"] if args.keep_lines else None
    pob = json.loads(args.pob_results.read_text(encoding="utf-8")) if args.pob_results else run_pob(args.pob2_mcp, args.pob_root, body, kept)
    if args.save_pob:
        args.save_pob.write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    rows, tally = engine_side(body, pob)
    for r in rows:
        print("ok      " if r["ok"] else "MISMATCH", r["kind"], r["input"], "engine", r["engine"], "pob", r["pob"])
    print(tally)
    if args.json:
        args.json.write_text(json.dumps({"rows": rows, "tally": tally}, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 0 if all(r["ok"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
