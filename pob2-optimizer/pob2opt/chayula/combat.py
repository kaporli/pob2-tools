"""Conditional combat windows. Inputs are local native rows and explicit hypotheses."""
from dataclasses import dataclass
from functools import lru_cache
from math import dist

from . import scenarios as S
from .combat_defense import replay
from .combat_overlap import contacts
from .combat_rank import rank
from .combat_rotation import schedule


@dataclass(frozen=True)
class Case:
    fixture: str
    distance: float
    radius: float
    phase: float
    per_hit: bool
    lethal: bool
    upper_count: bool
    single_contact: bool = False


def cases():
    for fixture in ("route_dev", "stationary_boss_dev"):
        for distance, radius, phase in ((1.5, 0.6, 0.5), (2, 0.35, 0.25)):
            for per_hit in (False, True):
                for lethal in (False, True):
                    for upper in (False, True):
                        for single in (False, True):
                            yield Case(fixture, distance, radius, phase, per_hit, lethal, upper, single)


@lru_cache(maxsize=2)
def packs(fixture):
    if fixture not in ("route_dev", "stationary_boss_dev"):
        raise ValueError("unsupported development fixture")
    sc = S.load(S.DEV_DIR / (fixture + ".json"))
    entities = list(S.entities(sc))
    return [[e for e in entities if e["pack"] == p["id"]] for p in sc["packs"]]


def burst(hp, stored, enemies, killed):
    """Simultaneous lethal wave. Secondary deaths never start another blast."""
    for i in killed:
        for j, enemy in enumerate(enemies):
            if hp[j] > 0 and dist(enemy["pos"], enemies[i]["pos"]) <= 2:
                hp[j] = max(0, hp[j] - stored[i] * (1 - enemy["res"][-1] / 100))


@lru_cache(maxsize=8192)
def _rays(count, angle, targets, phase):
    return contacts(count, angle, targets, phase)


def aim(enemies, hp, name, case, count):
    alive = [i for i, value in enumerate(hp) if value > 0]
    if name == "stab":
        return [(alive[0], 1)]
    # Reposition relative to the leftmost surviving target, facing along +x.
    focus = min(alive, key=lambda i: enemies[i]["pos"][0])
    x, y = enemies[focus]["pos"]
    targets = tuple((enemies[i]["pos"][0] - x + case.distance,
                     enemies[i]["pos"][1] - y, case.radius) for i in alive)
    hits = _rays(count, 60 if name == "fan" else 360, targets, case.phase)
    return [(i, 1 if case.single_contact else n) for i, n in zip(alive, hits) if n]


def run(skills, plan, counts, chance, decay, case, horizon):
    """Replay direct contacts, then truncate the ledger at the first player death."""
    base = skills["stab"]
    groups = packs(case.fixture)
    history, events = [], []
    total = killed = used = missiles = 0
    clear = None
    clock = 0
    attacks = iter(plan["events"])
    elements = ("physical", "fire", "cold", "lightning")
    serial, evade, double = 0, 50, 0
    for enemies in groups:
        hp = [e["life"] for e in enemies]
        stored = [0] * len(hp)
        due = [clock + e["hit"]["interval_ms"] // 2 for e in enemies]
        while any(hp):
            clock, name = next(attacks, (horizon, None))
            incoming = []
            for i, e in enumerate(enemies):
                while hp[i] and due[i] <= clock:
                    incoming.append((due[i], i))
                    due[i] += e["hit"]["interval_ms"]
            for t, i in sorted(incoming):
                element = elements[serial % len(elements)]
                serial += 1
                evade += base["avoid"]
                if evade >= 100:
                    evade -= 100
                else:
                    events.append((t, element, enemies[i]["hit"]["damage"]))
            if name is None:
                break
            row = skills[name]
            count = 1
            if name != "stab":
                count = counts[name][int(case.upper_count)]
                double += chance
                if double >= 100:
                    count *= 2
                    double -= 100
            before, alive = sum(hp), sum(h > 0 for h in hp)
            deaths = []
            for i, n in aim(enemies, hp, name, case, count):
                for j in range(n):
                    missiles += 1
                    hp[i] = max(0, hp[i] - row["hit"] * (1 - enemies[i]["res"][0] / 100))
                    if (case.per_hit or j == 0) and (hp[i] or case.lethal):
                        stored[i] += decay * row["accuracy"] / 100
                    if not hp[i]:
                        deaths.append(i)
                        break
            burst(hp, stored, enemies, deaths)
            kills = alive - sum(h > 0 for h in hp)
            total += before - sum(hp)
            killed += kills
            used += 1
            previous = history[-1][4] if history else 0
            landed = (missiles - previous) * row["accuracy"] / 100
            events.append((clock, "gain", landed * row["onhit"] + kills * row["onkill"]))
            events.append((clock, "leech", landed * row["leech"]))
            history.append((clock, total, killed, used, missiles))
        if any(hp):
            break
    else:
        clear = clock
    defense = replay(base["life"], base["es"], {k: base[k] for k in elements[1:]},
                     base["life_regen"], base["recharge"], base["delay"] * 1000, events,
                     leech_ms=base["duration"] * 1000)
    death = defense["death_ms"]
    if death is not None:
        clear = None
        _, total, killed, used, missiles = next(
            (v for v in reversed(history) if v[0] < death), (0, 0, 0, 0, 0))
    return dict(damage=round(total, 8), survival_ms=horizon if death is None else death,
                death_ms=death, clear_ms=clear, kills=killed, actions=used, contacts=missiles,
                life_min=defense["life_min"])


def optimize(options, cycles, horizon=60000):
    """Supply accepted native skill rows plus separately verified volley and Herald inputs."""
    cycles = tuple(cycles)
    rows, plans = [], {}
    for key, option in options.items():
        skills = option["skills"]
        if set(skills) != {"stab", "fan", "spin"}:
            raise ValueError("requires stab, fan and spin")
        base = skills["stab"]
        if not all(s["accepted"] and s["spirit"] >= 0 for s in skills.values()):
            raise ValueError("infeasible skill configuration")
        for cycle in cycles:
            candidate = key + "/" + "+".join(cycle)
            if candidate in plans:
                raise ValueError("duplicate candidate")
            plan = schedule(skills, cycle, base["mana"], base["regen"], horizon)
            plans[candidate] = dict(actions=len(plan["events"]), blocked=plan["blocked"],
                                    mana_wait_ms=plan["mana_wait_ms"], mana_end=float(plan["mana_end"]))
            for case in cases():
                metrics = run(skills, plan, option["counts"], option["chance"],
                              option["decay"], case, horizon)
                rows.append(dict(candidate=candidate, scenario=str(case), **metrics))
    return dict(ranking=rank(rows), plans=plans, rows=rows, diagnostic_only=True)
