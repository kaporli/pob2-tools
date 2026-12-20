"""Coverage gap table of the smoke search: every refused or unapplied unit, its bucket and the client evidence for the verdict.

Reads the score dumps of `scripts/smoke_search_score.py --dump` (one per build) and counts the units the headline coverage
counts: one per applied row, one per unapplied row, one per unread stat id (the refused and partial entries). Each unit
that is not applied is joined to its stat id and the client's evidence for that stat:

  Stats row      IsLocal, IsWeaponLocal, Semantic, Category (PassiveSkillStatCategories name), ContextFlags
  description    the English text of the stat and every Data/StatDescriptions/**/*.csd file that describes it
                 (`scripts/client_csd_files.mjs` reads all of them; the engine's snapshots read three)
  row            the row name and the reason the engine gave

and sorted by an ordered rule table (RULES). A rule is a predicate on that evidence, so the verdict is derived, not
asserted. Verdicts:

  applied-elsewhere  the defences applied the row; the hit scope listed the stat unread (counted twice by the pinned rule)
  judged             inside the single-hit model: the engine decided the row does not touch this hit (scope, weapon class)
  condition          inside the model: needs `HitRequest.conditions` (a model choice, never assumed)
  outside            outside a single connected hit and the survival of the declared enemy hit: the mechanic is named
  inside-open        inside the model (it changes the hit or the survival the model computes) and not implemented
  unclassified       no rule matches (printed so a rule can be added; nothing is hidden in it)

Two numbers besides the headline: `decided`, the share of units that are applied (by either consumer) or judged, and `in-model`, applied or
judged or condition over all units that are not outside. Neither counts toward the 9/10 threshold.

Usage: python scripts/coverage_gap.py --install <game> --tools <reader tools> <hash flags of smoke_search_score.py>
           --dump label=path [--dump label=path ...] [--json out.json] [--md out.md]
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pob2-optimizer"))
from pob2opt.catalog import client_stats, gear, stat_text  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

CHARACTER_FILES = {"stat_descriptions.csd", "passive_skill_stat_descriptions.csd", "advanced_mod_stat_descriptions.csd",
                   "passive_skill_variant_stat_descriptions.csd", "passive_skill_aura_stat_descriptions.csd"}
# Files whose descriptions are for another subject than a character's stats: the file name says which.
CONTENT_FILES = ("atlas", "map", "endgame_map", "expedition", "leaguestone", "tablet", "sanctum", "sentinel",
                 "primordial_altar", "heist", "chest", "monster")
MODEL_REASONS = ("scope:", "weapon class:", "spell hits cannot miss", "attribute: no effect", "weapon condition")
SCOPE_ONLY = re.compile(r"^requires for (Minions|Companions|Allies|Shades|Fragment|Meta|Triggered|Monsters|Rogue|Empowered)", re.I)


def _w(*alts):
    """A regex over the id and the English text: each alternative must stand as whole words (a trailing `*` allows a
    suffix and a trailing `_` is an id prefix, so `freez*` reads freeze and freezing, `map_` reads `map_pack_size`, but
    `rage` never reads `average`). `_` separates words in an id."""
    parts = [("(?<![a-z])(?:" + a[:-1] + ")[a-z]*") if a.endswith("*")
             else ("(?<![a-z])(?:" + a + ")" + ("" if a.endswith("_") else "(?![a-z])")) for a in alts]
    return re.compile("|".join(parts), re.I)


def _has(*alts):
    """Test on the stat id and its English description text. Basis `wording:<what matched>`: the client's own words."""
    rx = _w(*alts)

    def test(e):
        m = rx.search(e["stat"] + " | " + e["text"])
        return f"wording:{m.group(0).lower()!r}" if m else None
    return test


def _both(*tests):
    """The bases of the tests, joined, when all of them hold."""
    def test(e):
        got = [t(e) for t in tests]
        return "+".join(got) if all(got) else None
    return test


def _field(name, pred):
    return lambda e: f"client-field:{name}" if pred(e) else None


def _category(*names):
    return _field("Stats.Category=" + "|".join(names), lambda e: e["category"] in names)


def _engine(reason):
    """A basis that is the engine's own declared boundary (`engine:<reason>`), for a mechanic its spec lists as omitted."""
    return lambda e: "engine:" + reason


def _reason(text, basis):
    """`basis` when the engine's reason for the unit is exactly `text`."""
    return lambda e: basis if e["reason"] == text else None


def _either(*tests):
    def test(e):
        return next((b for b in (t(e) for t in tests) if b), None)
    return test


def _content_only(e):
    return (f"client-field:csd-files={','.join(sorted(e['files']))}" if e["files"] and not e["files"] & CHARACTER_FILES
            and all(f.startswith(CONTENT_FILES) for f in e["files"]) else None)


def _no_csd(e):
    return "client-field:no-csd-file" if not e["files"] else None


def _local(e):
    return "client-field:Stats.IsLocal" if e["row"] and (e["row"]["IsLocal"] or e["row"]["IsWeaponLocal"]) else None


_STATE = r"(frozen|chilled|shocked|ignited|hindered|bleeding|poisoned|stunned|blinded)"
# (verdict, mechanic, test). First match wins. A test takes the evidence `e` (stat, text, row, category, files, name, reason)
# and returns the basis of the verdict ("client-field:<field>" or "wording:<text that matched>") or None.
RULES = (
    ("outside", "map, atlas, league or monster content: described only in a content file (not a character stat file)",
     _content_only),
    ("outside", "display or art only: no description in any .csd file and the id says dummy, display or art",
     _both(_no_csd, _has("dummy_stat", "display_nothing", "art_variation", "_art_"))),
    ("outside", "content, league or build-slot mechanic (heist, chest, rogue, fish, gold, brequel, ritual, jewel socket)",
     _has("map_", "chest_", "heist_", "display_heist", "brequel_", "fish_", "gold_", "rogue_", "rarity of (fish|items)",
          "quantity of gold", "rogue perks", "item rarity", "rarity_of_items", "ritual", "tribute", "reliquary",
          "jewel socket", "jewel_slot", "lineage_support", "lockdown", "time before")),
    ("outside", "item property: quality, sockets, synthesis (Stats.IsLocal, no hit or defence quantity)",
     _both(_local, _has("quality", "socket*", "synthes*", "corrupt*", "jewellery_speed", "herald", "mod_when"))),
    ("outside", "minions, companions, allies, totems, traps, mines, banners, extra hits and triggers",
     _either(_category("Minions", "Totems", "Traps", "Mines"),
             _has("minions?", "companions?", "allies", "ally", "shades?", "totems?", "banners?", "aura magnitudes?",
                  "aura_effect", "traps?", "mines?", "hazards?", "command", "puppet*", "aftershock", "fissure",
                  "combo", "wolf", "bear", "werewolf", "spider", "remnants?", "offering*", "mark skills?", "meta skills?",
                  "empowered", "fragment*", "keystone_2_companions"))),
    ("outside", "skill cost, reservation, efficiency (payment is not scored)",
     _has("cost", "reservation", "efficiency", "reserve*", "spirit")),
    ("condition", "enemy-state wording (frozen, hindered, ignited ... enemies): a condition the caller supplies, no ailment is simulated",
     _has(_STATE + "[ _](monsters|enemies)", "(monsters|enemies) (that are |affected by |which are )?" + _STATE,
          "vs_" + _STATE, "against " + _STATE)),
    ("outside", "armour break duration: duration only",
     _has("armour_break_and_sundered_armour_duration", "armour break duration")),
    ("condition", "enemy state (Fully Broken Armour, Exposure, Intimidated, Withered): the caller gives it (HitRequest.enemy_states) with the "
                  "magnitude the client holds on the applying skill; the effect stat scales it",
     _both(_has("fully broken armour", "sundered_armour_debuff_effect", "exposure_effect", "intimidate_effect", "withered_magnitude"),
           _reason("enemy state required", "engine:enemy state required"))),
    ("inside-open", "enemy state effect: not implemented (the round 3 rule reads it)",
     _has("fully broken armour", "sundered_armour_debuff_effect", "exposure_effect", "intimidate_effect", "withered_magnitude")),
    ("outside", "inflicting an enemy state (exposure, intimidate, wither on hit, chance, duration): the state itself is the caller's input",
     _has("inflict.*(exposure|intimidat|wither)", "exposure_on_hit", "(intimidate|wither|exposure)[a-z_ ]*on.hit", "chance_to_intimidate",
          "chance to intimidate", "withered_on_hit", "apply_x_wither", "(exposure|wither\\w*|intimidat\\w*).*(duration|never_expire|infinite)",
          "wither_duration")),
    ("outside", "debuffs and curses on the player (`on you`, expiry): they act on another entity or last over time, not on the declared hit",
     _has("(ailments?|curses?|debuffs?|buffs?|bleeding|poison|ignite|shock|chill|freeze|stun|arcane surge|archon buffs?) on you",
          "on_self", "self_curse", "expire*")),
    ("inside-open", "enemy state stat the round 3 rules do not read (Intimidate, Withered, Exposure wording)",
     _has("intimidat*", "wither*", "exposure")),
    ("outside", "ailments, status and debuffs (Stats.Category Ailments, or ignite, shock, freeze, stun, poison, bleed, pin, slow, "
                "armour break)",
     _either(_category("Ailments"),
             _has("ignit*", "shock*", "freez*", "frozen", "stun*", "poison*", "bleed*", "pin", "buildup", "slow*", "chill*",
                  "ailments?", "corrupted.blood", "hinder*", "threshold", "armour.break", "broken.armour", "sundered",
                  "daze*"))),
    ("outside", "reflect and damage over time taken (not the declared hit)",
     _has("return_to_melee", "reflect*", "damage_taken_per_minute", r"take \{0\} chaos", "chaos damage taken per",
          "thorns", "dot_multiplier", "damage over time")),
    ("outside", "block: the survival model has no block chance",
     _both(_has("block*"), _engine("survival omits block (docs/specs/survival.md, Omitted)"))),
    ("outside", "pierce, chain, fork and grenades: no extra target in a single hit",
     _has("pierce", "fork*", "(?<!temporal[ _])chain(?:s|ing)?", "grenade*")),
    ("outside", "charges: generation, consumption and maximum (no charge economy in a single hit)",
     _has("charges?")),
    ("outside", "recovery, leech, regeneration, recoup, on-kill or on-block gains (not scored: no recovery over time)",
     _has("leech*", "regenerat*", "recoup*", "recover*", "per enemy killed", "on_enemy_death", "on kill", "gained_on",
          "gained when", "life_gain", "mana_gain", "flasks?", "guard", "energy_shield_delay", "recharge*")),
    ("condition", "attribute choice node (`+5 to any Attribute`): the caller names the attribute (Build.choices, round 3)",
     _both(_has("any attribute", "passive_attribute_text"), _reason("attribute choice required", "engine:attribute choice required"))),
    ("inside-open", "attribute choice node (`+5 to any Attribute`): the chosen attribute is a build input the Build does not carry",
     _has("any attribute", "passive_attribute_text")),
    ("outside", "Runic Ward: the survival model has no ward pool",
     _both(_has("runic ward", "ward"), _engine("survival omits ward (docs/specs/survival.md, Omitted)"))),
    ("outside", "deflection: the survival model has no deflection (a chance to reduce a hit before the pools)",
     _both(_has("deflect*"), _engine("survival omits deflect (docs/specs/survival.md, Omitted)"))),
    ("outside", "utility with no effect on one hit's damage or the survival model: movement, area, range, duration, "
                "cooldown, projectile, light, requirements, swap speed, resources",
     _has("movement", "area_of_effect", "area of effect", "range", "duration", "cooldown", "projectile_speed",
          "light_radius", "swap", "attribute_requirements", "requirements", "distance", "travel", "culling", "rearm",
          "shapeshift*", "reload", "use speed", "use_speed", "mana_regeneration", "splash", "proliferat*",
          "energy_generated", "generated", "stacks?", "rage", "infusion", "mana")),
    ("inside-open", "penetration, conversion, gain as extra: changes the hit, not implemented",
     _has("penetrat*", "reduce_enemy_.*resistance", "gain.*as.*extra", "gain_as", "%_to_gain", "converted", "convert_to",
          "to_convert", "as_extra", "damage_gain")),
    ("inside-open", "skill gem level: changes the skill's level row, not implemented",
     _has("skill_gem_level", "gem_level", "level of all", "to level of")),
    ("inside-open", "maximum resistances and defence conversions of the survival model, not implemented",
     _has("maximum.*resist*", "override_maximum", "armour.*applies", "applies_to", "bypass*", "damage_taken_as",
          "taken as", "taken_%_as", "physical_attack_damage_taken", "damage taken", "taken_from",
          "additional_physical_damage_reduction", "physical damage reduction")),
)
# Rules whose verdict also holds for a row with a condition: the row belongs to a mechanic the model leaves out.
SCOPE_RULES = ("minions, companions", "skill cost", "content", "map, atlas", "display or art")


def rule(e):
    """(verdict, mechanic, basis) of the first rule that matches the evidence `e`, else None."""
    for verdict, mechanic, test in RULES:
        basis = test(e)
        if basis:
            return verdict, mechanic, basis
    return None


def classify(base, stat, name, why, evidence):
    """(verdict, bucket, basis) of one unit. `evidence(stat, name, why)` builds the client evidence when a stat rule needs it.
    basis is `client-field:<field>`, `wording:<matched text>` (the client's description text or stat id) or `engine:<reason>`
    when the engine's own verdict decides."""
    if base == "applied":
        return "applied", "applied", "engine:applied"
    if why == "item-local stat" and stat in gear._LOCAL_ARMOUR:
        return ("applied-elsewhere", "local armour, evasion or energy shield: the defences applied it",
                "client-field:Stats.IsLocal+gear._LOCAL_ARMOUR")
    if why.startswith("not modeled: fire_damage_taken_+%_from_hits"):
        return ("outside", "Withered fire line: the engine models the chaos line only (engine model choice; reported, not applied)",
                "engine:Withered chaos only")
    if why.startswith(MODEL_REASONS):
        return "judged", "row scope or weapon class does not match this hit: the model's own verdict", "engine:" + why.split(":")[0]
    if why.startswith(("requires", "count required", "several counts", "conditional row")):
        found = rule(evidence(stat, name, why))
        if found and found[0] == "outside" and found[1].startswith(SCOPE_RULES):
            return found
        if why.startswith("requires for "):
            return found or ("inside-open", "skill-group scope word (`for ...`) the scope vocabulary does not hold: " + why,
                             "wording:" + why)
        if SCOPE_ONLY.match(why):
            return ("outside", "scope words name minions, allies, companions or content: no such target in a single hit",
                    "wording:" + why)
        return ("condition", "a condition the caller must supply (HitRequest.conditions): " + (
            "conditional row" if why == "conditional row" else why), "wording:" + why)
    return rule(evidence(stat, name, why)) or ("unclassified", "no rule", "none")


def file_kind(name):
    """character (a file the engine's snapshots read, plus the passive variant and aura files), content (a file named for
    maps, the atlas, league or heist content) or skill, gem and other."""
    return "character" if name in CHARACTER_FILES else "content" if name.startswith(CONTENT_FILES) else "skill, gem or other"


def csd_index(tools, install, wanted):
    """{stat id: {csd file name}} for the stat ids wanted, over every Data/StatDescriptions csd file of the client."""
    node = tools / "node_modules/node-win-x64/bin/node.exe"
    with tempfile.TemporaryDirectory() as out:
        subprocess.run([str(node), str(Path(__file__).with_name("client_csd_files.mjs")), str(install), str(tools), out],
                       check=True, capture_output=True, timeout=600)
        found = defaultdict(set)
        inventory = {}
        for path in sorted(Path(out).rglob("*.csd")):
            name = (path.name if path.parent == Path(out) else "specific_skill_stat_descriptions/" + path.name)
            described = stat_text.parse_csd(path.read_text(encoding="utf-8"))
            inventory[name] = {"stats": len(described), "kind": file_kind(name)}
            for stat in described:
                if stat in wanted:
                    found[stat].add(name)
    return found, inventory


def units_of(score, stat_of):
    """[(verdict base, source, stat id or '', row name, reason)] for one candidate's score dict."""
    out = [("applied", a[0], "", a[1], "") for a in score["applied"]]
    for src, name, kind, value, why in score["unapplied"]:
        out.append(("unapplied", src, stat_of(src, name), name, why))
    seen = set()
    for src, stat, why in score["refused"]:
        seen.add((src, stat))
        out.append(("unread", src, stat, "", why))
    for src, stats in score["partial"]:
        for stat in stats:
            if (src, stat) not in seen:
                out.append(("unread", src, stat, "", "partly read"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    for key in cs.PIN_KEYS:
        ap.add_argument("--" + key.replace("_", "-") + "-hash", required=True)
    ap.add_argument("--dump", action="append", required=True, metavar="LABEL=PATH")
    ap.add_argument("--round3", action="store_true", help="the dumps are of a round 3 run (stat lexicon version 2)")
    ap.add_argument("--audit-rules", type=Path, help="write the stats of both snapshots each wording rule matches (to read for a hit-affecting stat a rule swallows)")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--md", type=Path)
    args = ap.parse_args(argv)
    hashes = {k: getattr(args, k + "_hash") for k in cs.PIN_KEYS}
    scorer = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes, Fraction(9, 10), round3=args.round3)
    snap = client_stats.capture(args.install.resolve(), args.tools.resolve())
    stats = {r["Id"]: r for r in snap["stats"]}
    category = {i: c["Name"] for i, c in enumerate(snap["categories"])}
    text = {}
    for source in (scorer.snapshots["passives"], scorer.snapshots["gear"]):
        for stat, item in source["stat_text"].items():
            e = item["entry"]
            if e and e["variants"]:
                text.setdefault(stat, stat_text.clean(e["variants"][0]["text"]))
    nodes = {n["graph_id"]: n for n in scorer.snapshots["passives"]["nodes"]}
    mods = {m["id"]: m for m in scorer.snapshots["gear"]["mods"]}
    derived = {"p": scorer.passives.derived, "g": scorer.gear.derived}

    def stats_of(src):
        if src.startswith("passive:"):
            return "p", [s for s, _ in nodes[int(src[8:])]["stats"]]
        return "g", [s for s, _ in mods[src.split(":", 2)[2]]["stats"]]

    def stat_of(src, name):
        if ":" not in src or src.startswith(("reward", "enemy_state")):
            return ""
        side, ids = stats_of(src)
        for s in ids:
            r = derived[side].get(s)
            if r and r["templates"] and name in [t["name"] for t in r["templates"]]:
                return s
        return ""

    dumps = {}
    for item in args.dump:
        label, _, path = item.partition("=")
        dumps[label] = json.loads(Path(path).read_text(encoding="utf-8"))
    wanted = {u[2] for d in dumps.values() for sc in d.values() for u in units_of(sc, stat_of) if u[2]}
    # Every stat of the passive and item snapshots with no text in the three files the engine reads (lever: no description text).
    silent = {s for side in ("p", "g") for s, r in derived[side].items()
              if not r["templates"] and r["reason"] == client_stats.NO_TEXT}
    files, inventory = csd_index(args.tools.resolve(), args.install.resolve(), wanted | silent)
    occurrences = Counter(s for n in nodes.values() for s, _ in n["stats"] if s in silent)
    occurrences.update(s for m in mods.values() for s, _ in m["stats"] if s in silent)
    by_files = Counter()
    ids = Counter()
    for s, n in occurrences.items():
        k = ("described only in content files" if files.get(s) and not files[s] & CHARACTER_FILES
             and all(f.startswith(CONTENT_FILES) for f in files[s])
             else "described in a skill, gem or character file" if files.get(s) else "in no .csd file")
        by_files[k] += n
        ids[k] += 1
    report_silent = {k: {"occurrences": by_files[k], "stat_ids": ids[k]} for k in by_files}

    def evidence(stat, name, reason):
        row = stats.get(stat)
        return {"stat": stat, "text": text.get(stat, ""), "row": row, "name": name, "reason": reason,
                "category": category.get(row["Category"]) if row and row["Category"] is not None else None,
                "files": files.get(stat, set())}

    def verdict(base, src, stat, name, why):
        return classify(base, stat, name, why, evidence)

    report = {"builds": {}, "buckets": [], "no_description_text_in_the_snapshots": report_silent, "csd_inventory": inventory}
    table = defaultdict(lambda: defaultdict(lambda: {"rows": 0, "stats": set(), "files": set(), "sample": ""}))
    audit = {}  # (verdict, bucket) -> {stat or row name: evidence and rows per build}
    for label, d in dumps.items():
        n_cand = len(d)
        stats_n = Counter()
        decided = in_model = threshold_decided = threshold_inmodel = ranked = 0
        for sc in d.values():
            counts = Counter()
            for u in units_of(sc, stat_of):
                v, mech, basis = verdict(*u)
                counts[v] += 1
                if v != "applied":
                    reason = re.sub(r"requires .*", "requires ...", re.sub(r"(scope|weapon class): .*", r"\1 ...", u[4])) or "unread"
                    b = table[(v, mech)][label]
                    b["rows"] += 1
                    b["stats"].add(u[2] or u[3])
                    b["reason"] = reason
                    if not b["sample"] and u[2]:
                        b["sample"] = u[2]
                    key = u[2] or u[3]
                    row = stats.get(u[2]) or {}
                    ev = audit.setdefault((v, mech), {}).setdefault(key, {
                        "rows": Counter(), "reasons": set(), "text": text.get(u[2], ""),
                        "category": evidence(u[2], u[3], u[4])["category"], "files": files.get(u[2], set()), "basis": set(),
                        "is_local": bool(row.get("IsLocal") or row.get("IsWeaponLocal"))})
                    ev["rows"][label] += 1
                    ev["reasons"].add(reason)
                    ev["basis"].add(basis)
            total = sum(counts.values())
            a, j, c, o = counts["applied"] + counts["applied-elsewhere"], counts["judged"], counts["condition"], counts["outside"]
            if total:
                decided += Fraction(a + j, total) >= Fraction(9, 10)
            denominator = total - o
            in_model += (denominator == 0) or Fraction(a + j + c, denominator) >= Fraction(9, 10)
            ranked += sc["ranked"]
            stats_n.update(counts)
        report["builds"][label] = {"candidates": n_cand, "ranked_original_metric": ranked,
                                   "decided_at_9_10": int(decided), "in_model_at_9_10": int(in_model),
                                   "units": dict(stats_n)}
    for (v, mech), per in sorted(table.items(), key=lambda kv: (-sum(x["rows"] for x in kv[1].values()), kv[0])):
        report["buckets"].append({"verdict": v, "mechanic": mech,
                                  "rows": {k: x["rows"] for k, x in per.items()},
                                  "distinct_stats": {k: len(x["stats"]) for k, x in per.items()},
                                  "basis": sorted({k for e in audit.get((v, mech), {}).values() for b in e["basis"]
                                                  for k in re.findall(r"client-field|wording|engine", b)}),
                                  "example": next((x["sample"] for x in per.values() if x["sample"]), "")})
    lines = ["| verdict | bucket (client evidence) | " + " | ".join(f"{k} rows" for k in dumps) + " | stats | basis | example |",
             "|---|---|" + "---|" * len(dumps) + "---|---|---|"]
    for b in report["buckets"]:
        lines.append(f"| {b['verdict']} | {b['mechanic']} | " + " | ".join(str(b["rows"].get(k, 0)) for k in dumps)
                     + f" | {max(b['distinct_stats'].values())} | {', '.join(b['basis'])} | `{b['example']}` |")
    NL = chr(10)
    text_out = NL.join(lines)
    detail = ["", "Every stat of every bucket, with the client evidence the rule read:", "",
              "| verdict: bucket | stat id or row name | " + " | ".join(f"{k} rows" for k in dumps)
              + " | reason | basis | Stats.Category | IsLocal | csd files | English text |",
              "|---|---|" + "---|" * len(dumps) + "---|---|---|---|---|---|"]
    for (v, mech), per in sorted(audit.items()):
        for key, ev in sorted(per.items()):
            detail.append(f"| {v}: {mech[:50]} | `{key}` | " + " | ".join(str(ev["rows"].get(k, 0)) for k in dumps)
                          + f" | {'; '.join(sorted(ev['reasons']))} | {'; '.join(sorted(ev['basis'])).replace('|', '/')} | {ev['category'] or ''} | {ev['is_local']} | "
                          + f"{', '.join(sorted(ev['files']))} | {ev['text'][:80].replace('|', '/')} |")
    report["stats"] = {f"{v}: {m}": {k: {"rows": dict(e["rows"]), "reasons": sorted(e["reasons"]), "text": e["text"],
                                         "category": e["category"], "files": sorted(e["files"]), "is_local": e["is_local"],
                                         "basis": sorted(e["basis"])}
                                     for k, e in per.items()} for (v, m), per in audit.items()}
    text_out += NL + NL.join(detail)
    if args.audit_rules:
        every = {s for side in ("p", "g") for s in derived[side]}
        used = {s for n in nodes.values() for s, _ in n["stats"]} | {s for m in mods.values() for s, _ in m["stats"]}
        all_files, _ = csd_index(args.tools.resolve(), args.install.resolve(), used & every)
        files.update(all_files)
        matched = defaultdict(list)
        for s in sorted(used & every):
            found = rule(evidence(s, "", ""))
            if found:
                matched[(found[0], found[1])].append((s, text.get(s, "")))
        out = ["# Stats of the two snapshots by the first wording rule that matches", "",
               "Every stat id on a passive node or item mod (not only the drawn ones). Read a bucket for a stat that changes one hit or the survival numbers.", ""]
        for (v, mech), items in sorted(matched.items()):
            out += [f"## {v}: {mech} ({len(items)})", ""] + [f"* `{s}`: {t[:110]}" for s, t in items] + [""]
        args.audit_rules.write_text(NL.join(out) + NL, encoding="utf-8")
    print(text_out)
    print(json.dumps({"builds": report["builds"], "no_description_text": report_silent}, indent=1))
    if args.json:
        args.json.write_text(json.dumps(report, indent=1, default=str) + "\n", encoding="utf-8")
    if args.md:
        args.md.write_text(text_out + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
