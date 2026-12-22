"""Compare the conversion and penetration model (#376) with the translated client formulas (#374).

    python scripts/check_damage_conversion_formulas.py --formulas <dir of batch-*.jsonl>

The formula files hold one row per stat the client calculates, with an expression over other stats. This evaluates the client's own
totals per pair of damage types and its penetration per type (main hand), and compares them with `combat.damage_matrix`:
* every stat of `catalog.damage_conversion.VOCAB` alone, with the client's gates (skill kinds, states) on and its counts at 1;
* random builds of unconditional stats, which exercise the two steps, the scaling above 100 and "gained as cold instead".
A stat no formula reads is listed: its rule comes from the description text. Fails on any difference that is not in EXPECTED. Read only.
"""
import argparse
import json
import random
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pob2-optimizer"))
from pob2opt.catalog.damage_conversion import VOCAB  # noqa: E402
from pob2opt.combat import damage_matrix as dm  # noqa: E402

TYPES = dm.TYPES
ROLES = {"convert", "gain", "instead_cold"}
FOLLOW = re.compile(r"damage.*(_as_|convert|_gain|lost_to|conversion)|penetrat|reduce_enemy.*resist")
OFF = ("keystone_", "is_holyflame", "skill_is_", "casting_spell", "your_", "cannot_")
EACH = "non_skill_physical_damage_%_to_gain_as_each_element_with_attacks_while_have_"
TWIN = {f"local_{EACH}this_two_handed_hand_weapon": f"{EACH}main_hand_weapon"}  # Stats.MainHandAlias_Stat, the others only change the prefix
# Differ in this comparison and not in the rule: the first four take a raw amount where the model takes whole steps (a cost of 1 is no step of
# 3), and with the last one the client's other gated terms are on as well.
EXPECTED = {
    "non_skill_base_all_damage_%_to_gain_as_lightning_per_50_ward_cost", "non_skill_all_damage_%_to_gain_as_chaos_per_3_life_cost",
    "non_skill_all_damage_%_to_gain_as_fire_+_per_2%_attack_block_chance", "gain_%_of_damage_as_physical_per_20_life_cost_up_to_40_%",
    "active_skill_all_damage_%_as_fire_if_heat_is_consumed",
}
TOTAL = {(a, b): f"total_{a}_damage_permyriad_" + ("lost_to_conversion" if a == b else f"as_{b}") for a in TYPES for b in TYPES}


def f32(x):
    return struct.unpack("f", struct.pack("f", x))[0]


def away(x):
    x = f32(x)
    return int(f32(x + (-0.5 if x < 0 else 0.5)))


class Client:
    def __init__(self, folder):
        self.rows, self.code = {}, {}
        for path in sorted(folder.glob("batch-*.jsonl")):
            for line in path.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                self.rows.setdefault(row["stat"], row)
        self.read = {s for row in self.rows.values() for s in row["reads"] if FOLLOW.search(row["stat"])}

    def compiled(self, stat):
        if stat not in self.code:
            row = self.rows[stat]
            names = sorted({*row["reads"], *map(str, row["other_inputs"])}, key=len, reverse=True)
            text = row["formula"]
            for i, name in enumerate(names):
                text = text.replace(name, f"\0{i}\1")
            text = re.sub("\0(\\d+)\1", r"V(\1)", text)
            text = re.sub(r"is_weapon_type\[[^\]]*\]", "1", re.sub(r"GameConstants\.\w+", "0", text))
            text = re.sub(r"\(100 / (V\(\d+\))\)", r"F(100 / \1)", re.sub(r"\$(\d+)", r"T_\1", text))
            if "result =" not in text:
                body, _, where = text.partition("; where ")
                text = (where + "; " if where else "") + "result = " + body
            self.code[stat] = compile("\n".join(x.strip() for x in text.split(";")), stat, "exec"), names
        return self.code[stat]

    def value(self, stat, env, gate, memo):
        if stat in env:
            return env[stat]
        if stat not in self.rows or not FOLLOW.search(stat):
            return 0 if stat.startswith(OFF) or stat in VOCAB else gate
        if stat not in memo:
            code, names = self.compiled(stat)
            scope = {"V": lambda i: self.value(names[i], env, gate, memo), "F": f32, "round_half_away": away, "trunc": int, "umax": max,
                     "umin": min, "trunc_div": lambda a, b: int(a / b)}
            exec(code, scope)
            memo[stat] = scope["result"]
        return memo[stat]

    def table(self, stats, gates, gate):
        env, memo = {**{s: 0 for s in VOCAB}, **gates, **stats}, {}
        out = {k: self.value(n, env, gate, memo) for k, n in TOTAL.items()}
        return {(a, b): 10000 - v if a == b else max(v, 0) for (a, b), v in out.items()}

    def penetration(self, stats, gates, gate):
        env, memo = {**{s: 0 for s in VOCAB}, **gates, **stats}, {}
        return {t: self.value(f"main_hand_attack_damage_penetrates_{t}_resist_%", env, gate, memo) for t in TYPES if t != "physical"}


def hit_of(leaves):
    tags = {t for leaf in leaves for t in leaf.tags} or {"Attack"}
    words = [w for leaf in leaves for w in leaf.requires]
    kinds = [k for leaf in leaves for k in leaf.weapon_skill]
    hit = dm.Hit(frozenset(tags), weapon_skill=kinds[0] if kinds else "", weapon=True, slot="Weapon 1", level=1, conditions=frozenset(words),
                 counts=dict.fromkeys(words, 1))
    gates = {"skill_is_attack": int("Attack" in tags or not tags & {"Spell"}), "casting_spell": int("Spell" in tags), "attack_is_melee": 1}
    names = {"Bear": "skill_is_bear_skill", "Wolf": "skill_is_wolf_skill", "IceFragment": "skill_is_ice_fragment_skill", "Strike": "skill_is_strike_skill",
             "MeleeSingleTarget": "skill_is_strike_skill"}
    gates.update({names[t]: 1 for t in tags if t in names})
    gates.update({f"skill_is_{k.lower()}_skill": 1 for k in kinds})
    return hit, gates


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--formulas", type=Path, required=True)
    args = ap.parse_args(argv)
    client = Client(args.formulas)
    if any(n not in client.rows for n in TOTAL.values()):
        raise SystemExit("the formula files do not hold the conversion totals")
    same, differ, text, plain = 0, [], [], []
    for stat, leaves in VOCAB.items():
        roles = {leaf.role for leaf in leaves}
        twin = TWIN.get(stat, "main_hand_" + stat[6:] if stat.startswith("local_") else stat)
        if not roles <= ROLES | {"pen"} or roles == {"instead_cold"}:
            continue
        if twin not in client.read:
            text.append(stat)
            continue
        hit, gates = hit_of(leaves)
        got = dm.read([("item:Weapon 1:x", stat, 36)], hit)
        if "pen" in roles:
            mine = {t: got.pen.get(t, 0) for t in TYPES if t != "physical"}
            on, off = (client.penetration({twin: v}, gates, 1) for v in (36, 0))
            theirs = {t: on[t] - off[t] for t in on}
        else:
            cells = got.table()
            mine = {(a, b): cells[a][b] * 100 for a in TYPES for b in TYPES}
            gate = int(any(leaf.requires or leaf.hand for leaf in leaves))
            theirs, idle = (client.table({twin: v}, gates, gate) for v in (36, 0))
            theirs = {k: v - idle[k] + (10000 if k[0] == k[1] else 0) for k, v in theirs.items()}
        if any(abs(mine[k] - theirs[k]) > 1e-9 for k in mine):
            differ.append((stat, leaves[0].requires, {k: (float(mine[k]), theirs[k]) for k in mine if mine[k] != theirs[k]}))
            continue
        same += 1
        if roles <= ROLES and not any(leaf.requires or leaf.tags or leaf.weapon_skill or leaf.hand or leaf.weapon for leaf in leaves):
            plain.append(stat)
    print(f"{same} stats equal, {len(differ)} differ, {len(text)} read by no formula")
    for stat, words, cells in differ:
        print("  differs:", stat, words, dict(list(cells.items())[:2]))
    for stat in text:
        print("  text only:", stat)
    rng, wrong, runs = random.Random(376), 0, 3000
    for _ in range(runs):
        env = {s: rng.choice((10, 25, 40, 60, 90)) for s in rng.sample(plain, rng.randint(2, 9))}
        if rng.random() < 0.3:
            env["all_damage_gained_as_cold_instead"] = 1
        cells = dm.read([("passive:1", s, v) for s, v in env.items()], dm.Hit(frozenset({"Attack"}))).table()
        theirs = client.table(env, {"skill_is_attack": 1}, 0)
        wrong += any(abs(cells[a][b] * 100 - theirs[a, b]) > 1e-9 for a, b in theirs)
    print(f"{runs} random builds of {len(plain)} unconditional stats: {wrong} differ")
    return 1 if wrong or {stat for stat, *_ in differ} != EXPECTED else 0


if __name__ == "__main__":
    sys.exit(main())
