"""Does flat added damage change a score, and by the right amount? (#402)

    python scripts/check_flat_added_score.py --install <PoE2 Steam dir> --tools <client tools> [--json FILE]

The client adds the flat sources of a hand (0x2674a50 family), of a spell (0x266f3e0 family) and the global ones both read (0x266af80
family) to the base damage of the same type, before every multiplier (0x267fd50 and 0x2690c10 families). On an enemy with no
mitigation every multiplier is common to both parts, so

    score with the stat / score without it = (base minimum + base maximum + added minimum + added maximum) / (base minimum + base maximum)

The base is the weapon's or the spell's own damage in the client tables. Checks, all through `ClientScorer.score`:

* carriers: every mod, passive node, jewel and socketed core that carries one of the 32 plain stats (attack, spell and global of five types,
  cold for spells and attacks; minimum and maximum), at both ends of each roll by itself. Spell stats are also scored on an attack and attack stats on a spell: no change.
* types: the enemy resists half of the added type, so the added part counts half.
* skills: every skill the engine scores at level 1, with each stat pair.
* hands: a dual wield build, each hand against its own weapon.
* conditions: the stats with a condition the uptime model evaluates: with the condition declared, without it, and through `score_uptime`.

Exits with 1 when a number differs. Takes about four minutes, most of it the client capture.
"""
import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.combat import incoming, modifiers  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

PLAIN = re.compile(r"^(attack|spell|spell_and_attack|global)_(minimum|maximum)_added_(physical|fire|cold|lightning|chaos)_damage$")
BOTH = ("global", "spell_and_attack")
ARMOUR = ("Helmet", "Gloves", "Boots", "Body Armour")
NO_WEAPON = ("Crossbow", "Talisman", "TrapTool", "FishingRod")  # classes the hit refuses, and the rod


def scorer_of(install, tools):
    from pob2opt.catalog import ailments, charge_sources, condition_keywords, elemental_ailments, socketables, stun
    extra = {"uptime": charge_sources, "ailments": ailments, "conditions": condition_keywords, "elemental": elemental_ailments, "stun": stun,
             "socketables": socketables}
    hashes = {**ref.HASHES, **ref.V4_HASHES, **{k: content_hash(m.capture(install, tools)) for k, m in extra.items()}}
    del hashes["item_quality"]
    return cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True)


class Bench:
    def __init__(self, scorer):
        self.sc, self.replay = scorer, scorer.replay
        self.classes = defaultdict(list)
        for w in scorer.weapons:
            if not w["implicit_rows"] and w["class_id"] not in NO_WEAPON:
                self.classes[w["class_id"]].append(w)
        self.failed, self.count = [], Counter()
        self.found = self.skills()
        self.attack = {}  # weapon class -> the first skill that scores with it
        for skill, cls in self.found:
            if cls:
                self.attack.setdefault(cls, skill)
        self.main = {"attack": (self.attack["Bow"], "Bow"), "spell": ("FireballPlayer", "")}

    def enemy(self, **kw):
        return cs.EnemyProfile("bare", Enemy(**kw), incoming.Hit((("fire", 1),), 100, 5, self.sc.rules.monster_crit_bonus, (), 0, 1.0), 10.0)

    def weapon(self, cls):
        return {"slot": "Weapon 1", "base_id": self.classes[cls][0]["base_id"], "mods": []}

    def build(self, skill, cls, items=(), cores=(), **kw):
        worn = (({**self.weapon(cls), **({"soul_cores": list(cores)} if cores else {})},) if cls else ()) + tuple(items)
        return cs.Build(kw.pop("class_name", "Ranger"), 90, skill, 1, items=worn, rewards=None, **kw)

    def base(self, skill, cls):
        """Minimum plus maximum base damage from the client tables."""
        if cls:
            w = self.classes[cls][0]
            return w["damage_min"] + w["damage_max"]
        return sum(sum(r) for r in self.replay._levels[(skill, 1)]["spell"].values())

    def scored(self, build, enemy):
        s = self.sc.score(build, enemy)
        if s.status != "scored":
            raise ValueError("; ".join(s.reasons))
        return s

    def expect(self, kind, name, got, want):
        self.count[kind] += 1
        if got != want:
            self.failed.append((kind, name, str(got), str(want)))

    def skills(self):
        """[(skill, weapon class or "")]: every skill that scores at level 1 on a bare enemy."""
        out = []
        for skill, level in self.replay._levels:
            tags = self.replay._tags[skill]
            if level != 1 or "Hit" not in tags:
                continue
            for cls in (self.classes if "Attack" in tags else [""]):
                if self.sc.score(self.build(skill, cls), self.enemy()).status == "scored":
                    out.append((skill, cls))
                    break
        return out


def pairs(stats):
    """{(scope, type): {"minimum": index, "maximum": index}} of the plain stats of a list."""
    out = defaultdict(dict)
    for i, st in enumerate(stats):
        m = PLAIN.match(st)
        if m:
            out[(m[1], m[3])][m[2]] = i
    return out


def rolls(ranges):
    """The low roll of every stat, then each stat alone at its high roll."""
    low = [r[0] for r in ranges]
    yield low
    for i, (_, hi) in enumerate(ranges):
        if hi != low[i]:
            yield low[:i] + [hi] + low[i + 1:]


def check_values(b, kind, name, stats, values, make, skills):
    """One carrier with given values on each skill. `make(values)`: Build keywords, `make(None)`: without it. Returns the stats that moved."""
    moved = set()
    for scope, (skill, cls) in skills.items():
        plain = b.build(skill, cls, **make(None))
        d0 = b.scored(plain, b.enemy()).damage
        base = b.base(skill, cls)
        added = sum(values[i] for (sc, _), ends in pairs(stats).items() if sc in (scope, *BOTH) for i in ends.values())
        got = b.scored(b.build(skill, cls, **make(values)), b.enemy()).damage
        b.expect(kind, f"{name} on {scope} {values}", got, d0 * F(base + added, base))
        if got != d0:
            moved |= {stats[i] for (sc, _), ends in pairs(stats).items() if sc in (scope, *BOTH) for i in ends.values()}
    return moved


def carriers(b):
    """Every carrier. Returns ({stat: carriers that moved}, [refused or other])."""
    sc, moved, other = b.sc, Counter(), []

    def one(kind, name, stats, ranges, make, skills=b.main):
        try:
            hit = set()
            for values in rolls(ranges):
                hit |= check_values(b, kind, name, stats, values, make, skills)
        except ValueError as exc:
            other.append((kind, name, str(exc)))
            return
        moved.update(hit)
        missed = {s for s in stats if PLAIN.match(s)} - hit
        if missed:
            other.append((kind, name, "no change: " + ", ".join(sorted(missed))))

    for mod_id, entry in sorted(sc.gear.items()):
        stats = [s for s, _ in entry["stats"]]
        if any(map(PLAIN.match, stats)):
            one("mod", mod_id, stats, [r for _, r in entry["stats"]], lambda v, m=mod_id: {
                "items": () if v is None else ({"slot": "Amulet", "base_id": "a", "mods": [{"mod_id": m, "values": v}]},)})
    for node, entry in sorted(sc.passives.items()):
        stats = [s for s, _ in entry["stats"]]
        if any(map(PLAIN.match, stats)):
            values = [v for _, v in entry["stats"]]
            one("passive", node, stats, [(v, v) for v in values], lambda v, n=node: {"nodes": () if v is None else (n,)})
    soc = sc.gear.socketables
    gate = soc.gate["nodes"][0]["graph_id"]
    for core_id, core in sorted(soc.cores.items()):
        for row in core["rows"]:
            for bonded in (False, True):
                if not any(PLAIN.match(s) for s, _ in row["bonded" if bonded else "stats"]):
                    continue
                name = f"{core_id} {row['category']}{' bonded' if bonded else ''}"
                lines = list(row["stats"]) + (list(row["bonded"]) if bonded else [])
                stats, ranges, nodes = [s for s, _ in lines], [(v, v) for _, v in lines], (gate,) if bonded else ()
                cls = next((c for c in ("Bow", *b.attack) if row in soc.rows_for(core_id, [soc.bases[b.classes[c][0]["base_id"]]])), None)
                if cls:
                    one("core", name, stats, ranges, lambda v, c=core_id, n=nodes: {"cores": () if v is None else (c,), "nodes": n},
                        {"attack": (b.attack[cls], cls)})
                    continue
                base = next(x for x, c in sorted(soc.bases.items()) if c in ARMOUR and soc.max_sockets(x) and row in soc.rows_for(core_id, [c]))
                item = {"slot": soc.bases[base], "base_id": base, "mods": []}
                one("core", name, stats, ranges, lambda v, i=item, c=core_id, n=nodes: {
                    "items": (i if v is None else {**i, "soul_cores": [c]},), "nodes": n})
    index = sc.replay.jewel_index
    socket = next(n for n, e in sorted(index.sockets.items()) if not e["anointment_only"] and not e["sinister"] and n in sc.passives)
    jewel_base = sorted(index.bases)[0]
    for mod_id, entry in sorted(index.items()):
        stats = [s for s, _ in entry["stats"]]
        if any(map(PLAIN.match, stats)):  # main has no rollable jewel mod with one: only unique jewels, which the hit refuses (#380)
            one("jewel", mod_id, stats, [r for _, r in entry["stats"]], lambda v, m=mod_id: {
                "nodes": (socket,), "jewels": () if v is None else (
                    {"node": socket, "base_id": jewel_base, "rarity": "Unique", "mods": [{"mod_id": m, "values": v}]},)})
    return moved, other


def widest(b):
    """{(scope, type): (mod id, stats, ranges)}: for each pair a mod that holds nothing else."""
    out = {}
    for mod_id, entry in sorted(b.sc.gear.items()):
        stats = [s for s, _ in entry["stats"]]
        p = pairs(stats)
        if len(stats) == 2 and len(p) == 1 and not entry["granted"]:
            out.setdefault(next(iter(p)), (mod_id, stats, [r for _, r in entry["stats"]]))
    return out


def ring(mod_id, values, slot="Ring 1"):
    return ({"slot": slot, "base_id": "r", "mods": [{"mod_id": mod_id, "values": values}]},)


def types(b, pure):
    """The enemy resists half of the added type: the added part counts half, the rest in full."""
    for (scope, typ), (mod_id, _, ranges) in sorted(pure.items()):
        skill, cls = b.main["spell" if scope == "spell" else "attack"]
        own = {"physical"} if cls else set(b.replay._levels[(skill, 1)]["spell"])
        if typ == "physical" or typ in own:
            continue
        values, enemy, base = [r[0] for r in ranges], b.enemy(resistances=((typ, 50),)), b.base(skill, cls)
        d0 = b.scored(b.build(skill, cls), enemy).damage
        got = b.scored(b.build(skill, cls, ring(mod_id, values)), enemy).damage
        b.expect("type", f"{scope} {typ}", got, d0 * (base + F(sum(values), 2)) / base)


def every_skill(b, pure):
    for skill, cls in b.found:
        d0, base = b.scored(b.build(skill, cls), b.enemy()).damage, b.base(skill, cls)
        for (scope, typ), (mod_id, _, ranges) in sorted(pure.items()):
            values = [r[0] for r in ranges]
            added = sum(values) if scope in (*BOTH, "attack" if cls else "spell") else 0
            got = b.scored(b.build(skill, cls, ring(mod_id, values)), b.enemy()).damage
            b.expect("skill", f"{skill} {cls} {scope} {typ}", got, d0 * F(base + added, base))


def hands(b, pure):
    """Two different one-handed maces: each hand gets the ring's damage on top of its own weapon."""
    skill, slots = b.attack["One Hand Mace"], ("Weapon 1", "Weapon 2")
    pair = [b.classes["One Hand Mace"][i] for i in (0, 2)]
    worn = tuple({"slot": s, "base_id": w["base_id"], "mods": []} for s, w in zip(slots, pair))

    def damage(hands, extra=()):
        return b.scored(cs.Build("Warrior", 90, skill, 1, items=worn + extra, rewards=None, hands=hands), b.enemy()).damage

    # one hand alone: the same skill with that weapon only (the hit chance is 100% and the ring has no other stat)
    alone = [b.scored(cs.Build("Warrior", 90, skill, 1, items=({**w, "slot": "Weapon 1"},), rewards=None), b.enemy()).damage for w in worn]
    b.expect("hands", "bare", damage(slots), sum(alone) / 2)
    for (scope, typ), (mod_id, _, ranges) in sorted(pure.items()):
        values = [r[0] for r in ranges]
        added = 0 if scope == "spell" else sum(values)
        want = sum(d * F(w["damage_min"] + w["damage_max"] + added, w["damage_min"] + w["damage_max"]) for d, w in zip(alone, pair)) / 2
        b.expect("hands", f"{scope} {typ}", damage(slots, ring(mod_id, values)), want)


CHARGE = re.compile(r"^per (Power|Frenzy|Endurance) Charge$")
ATTRIBUTE = re.compile(r"^per (\d+) (Strength|Dexterity|Intelligence)$")
ENEMY = {"against Ignited Enemies": "fire", "against Chilled Enemies": "cold", "against Shocked Enemies": "lightning"}  # state, damage that causes it
BLOCKED, SHIELD = "if you've Blocked Recently", "while holding a Shield"


def conditions(b):
    """The stats with one condition the uptime model evaluates. Three scores per carrier: the condition declared (a counted one three
    times), not declared (no change), and `score_uptime`, where the added part counts by the uptime or count it reports. The report
    itself is checked where the number is known: charges declared, attribute total // step, block uptime 1 - exp(-rate x 4 s), shield 1."""
    import coverage_map as cm
    from pob2opt.combat import uptime
    sc, seen = b.sc, {}

    def words(stats, derived):
        found = [derived.get(s) or {} for s in stats]
        if len(stats) != 2 or not all(d.get("templates") and len(d["requires"]) == 1 for d in found):
            return None
        rows = [t for d in found for t in d["templates"]]
        w = found[0]["requires"][0]
        if any(t["name"] not in modifiers._FLAT for t in rows) or not cm.evaluated_condition(w) or found[1]["requires"][0] != w:
            return None
        need = {x for t in rows for x in (*t["tags"], *t["keywords"])}
        return w, [x for x in ("attack", "spell") if need <= {x.capitalize()}]

    def check(name, w, scopes, value, make):
        for scope in scopes:
            skill, cls = (b.attack["One Hand Mace"], "One Hand Mace") if w == SHIELD else b.main[scope]
            base, added = b.base(skill, cls), sum(value)
            kw, scenario, extra, count, items = {}, uptime.Scenario(), 0, None, ()
            if m := CHARGE.match(w):
                scenario, count = uptime.Scenario(charges={m[1].lower(): 2}), 2
            elif m := ATTRIBUTE.match(w):
                stat = "additional_" + m[2].lower()
                mod = next(k for k, e in sorted(sc.gear.items()) if [x for x, _ in e["stats"]] == [stat] and e["stats"][0][1][0] >= 20)
                more = sc.gear[mod]["stats"][0][1][0]
                items = ({"slot": "Amulet", "base_id": "a", "mods": [{"mod_id": mod, "values": [more]}]},)
                probe = {}
                sc._score(b.build(skill, cls), b.enemy(), probe)
                count = (probe["totals"][m[2][:3]] + more) // int(m[1])
                if count < 1:
                    raise ValueError(f"{w}: no count to check")
            elif w in ENEMY:
                want = [f"{'attack' if cls else 'spell'}_{end}imum_added_{ENEMY[w]}_damage" for end in ("min", "max")]
                mod, roll = max(((k, [r[1] for _, r in e["stats"]]) for k, e in sc.gear.items() if [x for x, _ in e["stats"]] == want),
                                key=lambda x: (sum(x[1]), x[0]))
                items, extra = ring(mod, roll, "Ring 2"), sum(roll)
                kw["enemy_level"] = 1
            elif w == BLOCKED:
                scenario, count = uptime.Scenario(events={"block": 0.25}), 1 - math.exp(-0.25 * 4)
            elif w == SHIELD:
                shield = next(k for k, c in sorted(sc.gear.socketables.bases.items()) if c == "TowerShield")
                items, count = ({"slot": "Weapon 2", "base_id": shield, "mods": []},), 1
            else:
                raise ValueError(f"{w}: no check written")
            build = lambda v, **k: b.build(skill, cls, **{**kw, **k, **make(v, items)})  # noqa: E731
            d0 = b.scored(build(None), b.enemy()).damage
            whole = base + extra
            b.expect("condition off", f"{name} {scope}", b.scored(build(value), b.enemy()).damage, d0)
            counted = modifiers.is_counted(w)
            on = {"counts": {w: 3}} if counted else {"conditions": frozenset({w})}
            b.expect("condition on", f"{name} {scope}", b.scored(build(value, **on), b.enemy()).damage,
                     d0 * F(whole + added * (3 if counted else 1), whole))
            r = sc.score_uptime(build(value), b.enemy(), scenario)
            if r.weighted_dps is None:
                raise ValueError(f"{name}: " + "; ".join(r.reasons))
            told = next(c for c in r.conditions if c["condition"] == w)
            share = told.get("count", told.get("uptime", count))
            if count is not None and not math.isclose(share, count, rel_tol=1e-9):
                b.failed.append(("uptime report", name, share, count))
            want = float(b.scored(build(None), b.enemy()).dps) * (1 + share * added / whole)
            b.count["uptime"] += 1
            if share <= 0 or not math.isclose(r.weighted_dps, want, rel_tol=1e-9):
                b.failed.append(("uptime", f"{name} {scope}", r.weighted_dps, want))
            seen.setdefault(w, set()).update({f"{scope} x{share:.4g}"})

    for mod_id, entry in sorted(sc.gear.items()):
        stats = [s for s, _ in entry["stats"]]
        got = words(stats, sc.gear.derived)
        if got:
            check(mod_id, *got, [r[0] for _, r in entry["stats"]], lambda v, items, m=mod_id: {
                "items": items + (() if v is None else ring(m, v))})
    soc = sc.gear.socketables
    for core_id, core in sorted(soc.cores.items()):
        for row in core["rows"]:
            got = words([s for s, _ in row["stats"]], soc.derived)
            if got:  # weapon runes: worn on the bow, the spell is scored with the bow in hand
                bow = {**b.weapon("Bow"), "soul_cores": [core_id]}
                values = [v for _, v in row["stats"]]
                check(core_id, got[0], ["attack"] if "attack" in got[1] else [], values, lambda v, items, c=core_id: {
                    "items": items, "cores": () if v is None else (c,)})
                if "spell" in got[1]:
                    check(core_id, got[0], ["spell"], values, lambda v, items, i=bow: {"items": items + (() if v is None else (i,))})
    return seen


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    return run(scorer_of(args.install.resolve(), args.tools.resolve()), args.json)


def run(sc, out=None):
    b = Bench(sc)
    moved, other = carriers(b)
    pure = b.pure = widest(b)
    types(b, pure)
    every_skill(b, pure)
    hands(b, pure)
    seen = conditions(b) if sc.uptime is not None else {}
    print("checks", dict(b.count))
    print("skills scored", len(b.found), "attacks", sum(1 for _, c in b.found if c), "spells", sum(1 for _, c in b.found if not c))
    print("stats that moved a score", len(moved), dict(moved))
    print("pairs", sorted(pure))
    print("other", len(other))
    for o in other:
        print("  ", *o)
    print("conditional stats", len(seen))
    for k, v in sorted(seen.items()):
        print("  ", k, sorted(v))
    print("failed", len(b.failed))
    if out:
        report = {"checks": dict(sorted(b.count.items())), "skills": {"attacks": sum(1 for _, c in b.found if c), "spells": sum(1 for _, c in b.found if not c)},
                  "carriers_per_stat": dict(sorted(moved.items())), "refused": [list(o) for o in other],
                  "conditions": {k: sorted(v) for k, v in sorted(seen.items())}, "failed": b.failed}
        out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    for x in b.failed[:40]:
        print("  ", *x)
    return 1 if b.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
