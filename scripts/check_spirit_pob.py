"""Dev-only oracle for Spirit and reservation (#351): `combat.spirit` against PoB 0.26.0 (2e216b1, runs/p12-dev). PoB is an oracle, never engine data.

Each row builds a PoB build with one socket group (a skill and its supports) and PoB's custom modifier lines, reads PoB's Spirit and
reserved Spirit, and compares them with what `combat.spirit.pool` and `resolve` give from the client snapshot (`catalog.spirit_reservation`)
for the same skill, level, supports and the client stats the same modifiers stand for. The campaign reward Spirit (100) is in both.

With --pob-results the PoB side is read from a saved file (no PoB needed); without it PoB runs (--pob2-mcp, --pob-root). PYTHONPATH
`pob2-optimizer;scripts`.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_skill_buffs_pob as base  # noqa: E402  (the PoB document and gem helpers)

CONFIG = "build.configTab.input.customMods=%s build.configTab:BuildModList() build.buildFlag=true build.calcsTab:BuildOutput() return 1"
OUT = "local o=build.calcsTab.mainEnv.player.output return {o.Spirit,o.SpiritReserved}"
WP, HERALD, ARCTIC, DOMINATING = "WitheringPresencePlayer", "HeraldOfIcePlayer", "ArcticArmourPlayer", "DominatingAuraPlayer"
EFF, EFF_S = "reservation_efficiency_+%", "spirit_reservation_efficiency_+%"
AURA, HER = "reservation_efficiency_+%_of_aura_skills", "reservation_efficiency_+%_of_herald_skills"
FINAL = "combined_reservation_efficiency_+%_final"
ALL = "20% increased Reservation Efficiency of Skills"


def row(rid, skill, supports=(), mods=(), stats=(), level=20, only=None):
    return {**({"engine_only": only} if only else {}), "id": rid, "skill": skill, "level": level, "supports": [list(s) for s in supports], "mods": list(mods),
            "stats": [list(s) for s in stats]}


ROWS = [
    row("wp", WP), row("herald", HERALD),
    row("pool_flat_20", WP, mods=["+20 to Spirit"], stats=[("base_spirit", 20)]),
    row("pool_inc_20", WP, mods=["20% increased Spirit"], stats=[("spirit_+%", 20)]),
    row("pool_flat_30_inc_20", WP, mods=["20% increased Spirit", "+30 to Spirit"], stats=[("spirit_+%", 20), ("base_spirit", 30)]),
    row("pool_equipment_15_inc_7", WP, mods=["+15 to Spirit", "7% increased Spirit"],
        stats=[("base_spirit_from_equipment", 15), ("spirit_+%", 7)]),
    row("eff_20", WP, mods=[ALL], stats=[(EFF, 20)]),
    row("eff_spirit_20", WP, mods=["20% increased Spirit Reservation Efficiency of Skills"], stats=[(EFF_S, 20)]),
    row("eff_7", WP, mods=["7% increased Reservation Efficiency of Skills"], stats=[(EFF, 7)]),
    row("eff_aura_on_aura", WP, mods=["Aura Skills have 20% increased Reservation Efficiency"], stats=[(AURA, 20)]),
    row("eff_aura_on_herald", HERALD, mods=["Aura Skills have 20% increased Reservation Efficiency"], stats=[(AURA, 20)]),
    row("eff_herald_on_herald", HERALD, mods=["Herald Skills have 20% increased Reservation Efficiency"], stats=[(HER, 20)]),
    row("eff_herald_on_aura", WP, mods=["Herald Skills have 20% increased Reservation Efficiency"], stats=[(HER, 20)]),
    row("eff_more_50", WP, mods=["50% more Reservation Efficiency of Skills"], stats=[(FINAL, 50)]),
    row("reservation_inc_20", WP, mods=["20% increased Reservation"], stats=[("reservation_+%", 20)]),
    row("reservation_inc_20_eff_20_more_50", WP,
        mods=["20% increased Reservation", ALL, "50% more Reservation Efficiency of Skills"],
        stats=[("reservation_+%", 20), (EFF, 20), (FINAL, 50)]),
    row("dialla", WP, supports=[("SupportDiallasDesirePlayer", 1)]),
    row("clarity", WP, supports=[("SupportClarityPlayer", 1)]),
    row("vitality", WP, supports=[("SupportVitalityPlayer", 1)]),
    row("atmospheric_mana", WP, supports=[("SupportAtmosphericManaPlayer", 1)]),
    row("ambush_on_arctic", ARCTIC, supports=[("SupportAmbushPlayer", 1)]),
    row("dialla_ambush_on_arctic", ARCTIC, supports=[("SupportDiallasDesirePlayer", 1), ("SupportAmbushPlayer", 1)]),
    row("clarity_dialla_eff_20", WP, supports=[("SupportClarityPlayer", 1), ("SupportDiallasDesirePlayer", 1)], mods=[ALL], stats=[(EFF, 20)]),
    row("dominating", DOMINATING, only="PoB 0.26.0 has no Dominating Aura skill (its build ignores the gem); the client has 40 at the level and base_spirit_reservation -30"),
]


def run_pob(mcp, root):
    sys.path.insert(0, str(mcp.resolve()))
    from pob2mcp.engine import Pob2Engine
    e = Pob2Engine(str(root.resolve()))
    out = {}
    for r in ROWS:
        e.call("load_build_xml", {"xml": base.DOC.replace("{gems}", base.gems(r)), "name": r["id"]})
        e.eval_lua(CONFIG % json.dumps("\n".join(r["mods"])))
        spirit, reserved = e.eval_lua(OUT)
        out[r["id"]] = {"spirit": spirit, "reserved": reserved}
    return out


def engine_side(install, tools):
    from pob2opt.catalog import spirit_reservation as catalog
    from pob2opt.combat import spirit
    from pob2opt.domain.identity import content_hash
    snap = catalog.capture(install, tools)
    digest = content_hash(snap)
    catalog.load(snap, digest)
    reward = [{"name": "Spirit", "kind": "BASE", "value": 100, "source": "reward"}]
    results = []
    for r in ROWS:
        raw = [("custom", s, v) for s, v in r["stats"]]
        info = spirit.pool(snap, raw, reward)
        got = spirit.resolve(snap, (spirit.Reserve(r["skill"], r["level"], tuple(tuple(s) for s in r["supports"])),), raw, info)
        results.append((r, {"spirit": got["pool"], "reserved": got["reserved"]}))
    return results, digest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--pob-results", type=Path)
    ap.add_argument("--save-pob", type=Path)
    ap.add_argument("--pob2-mcp", type=Path, default=Path.home() / "PycharmProjects/pob2-mcp")
    ap.add_argument("--pob-root", type=Path)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    for name in ("pob_results", "save_pob", "json", "install", "tools", "pob2_mcp", "pob_root"):  # the PoB engine changes directory
        if getattr(args, name):
            setattr(args, name, getattr(args, name).resolve())
    pob = json.loads(args.pob_results.read_text(encoding="utf-8")) if args.pob_results else run_pob(args.pob2_mcp, args.pob_root)
    if args.save_pob:
        args.save_pob.write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    results, digest = engine_side(args.install, args.tools)
    rows = []
    for r, mine in results:
        theirs = pob[r["id"]]
        ok = mine == theirs or "engine_only" in r
        rows.append({"row": r["id"], "skill": r["skill"], "supports": r["supports"], "pob_mods": r["mods"], "stats": r["stats"],
                     "engine": mine, "pob": theirs, "ok": ok, "compared": "engine_only" not in r,
                     **({"engine_only": r["engine_only"]} if "engine_only" in r else {})})
        print("ok      " if ok else "MISMATCH", r["id"], "engine", mine, "pob", theirs)
    print(f"{sum(r['ok'] for r in rows if r['compared'])}/{sum(r['compared'] for r in rows)} compared agree; spirit_reservation {digest}")
    if args.json:
        args.json.write_text(json.dumps({"rows": rows, "spirit_reservation": digest}, indent=1, sort_keys=True) + "\n", encoding="utf-8",
                             newline="\n")
    return 0 if all(r["ok"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
