"""Diagnostic encounter replay. Frozen decisions, exact event ordering."""
from dataclasses import dataclass, replace
from fractions import Fraction
from hashlib import sha256
from math import ceil, dist

from . import scenarios as S, rotations as R, chains as C, clock
from .incoming import Life
from .encounter_stats import Run


@dataclass(frozen=True)
class Build:
    kit: R.Kit
    policy: R.Policy
    mitigation: int = 0
    regen: int = 0
    transfer: Fraction = Fraction(1, 2)
    radius: int = 4
    blast: int = 1
    life: int | None = None

    def __post_init__(self):
        Life(1 if self.life is None else self.life, self.mitigation, self.regen)
        if (type(self.transfer) not in (int, Fraction) or not 0 <= self.transfer <= 1
                or any(type(x) is not int or x < 0 for x in (self.radius, self.blast))):
            raise ValueError("invalid chain inputs")

    @property
    def digest(self):
        return sha256(repr(self).encode()).hexdigest()


@dataclass(frozen=True)
class Locked:
    build: Build
    digest: str
    development: tuple

    def __post_init__(self):
        _verified(self.build, self.development)
        if self.digest != self.build.digest:
            raise ValueError("policy changed")

    def replay(self, sc, seed, order):
        if self.build.digest != self.digest:
            raise ValueError("policy changed")
        if sc["split"] != "sealed":
            raise ValueError("expected validation split")
        return _run(self.build, sc, seed, order)


def develop(build, sc, seed, order, *, attack_times=None):
    if sc["split"] != "development":
        raise ValueError("development only")
    return _run(build, sc, seed, order, attack_times=attack_times)


def lock(build, runs):
    return Locked(build, build.digest, tuple(runs))


def _verified(build, runs):
    seen = set()
    for r in runs:
        if r.policy_hash != build.digest:
            raise ValueError("mixed policies")
        seen.add((r.scenario, r.seed, r.order))
    required = {(name + "_dev", seed, order) for name in
                ("route", "moving_boss", "stationary_boss")
                for seed in S.DEV_SEEDS for order in C.ORDERS}
    if not required <= seen:
        raise ValueError("incomplete development")


def _walk(sc, pos, goal):
    """Shortest visible route over corners with a one-metre clearance."""
    from heapq import heappop, heappush

    start, end = tuple(map(Fraction, pos)), tuple(map(Fraction, goal))
    if not S.blocked(sc, start, end, "walk"):
        return [end]
    points = {end}
    for obstacle in sc["obstacles"]:
        x, y, u, v = obstacle["rect"]
        points.update((a, b) for a in (x-1, u+1) for b in (y-1, v+1))
    # A scripted enemy can cross an obstacle that players cannot enter.
    # Approach the nearest visible corner and reconsider next decision.
    if S.blocked(sc, end, end, "walk"):
        choices = [q for q in points if q != start and not S.blocked(sc, start, q, "walk")]
        if choices:
            return [min(choices, key=lambda q: (dist(q, end), dist(q, start), q))]
    seen = set()
    queue = [(0, start, ())]
    while queue:
        length, here, path = heappop(queue)
        if here == end:
            return path
        if here in seen:
            continue
        seen.add(here)
        for point in sorted(points - seen):
            if not S.blocked(sc, here, point, "walk"):
                heappush(queue, (length + dist(here, point), point, path + (point,)))
    raise clock.ClockError("unreachable walk")


def _run(b, sc, seed, order, *, attack_times=None):
    S.validate(sc)
    if order not in C.ORDERS:
        raise ValueError("unknown order")
    events = {e["id"]: e["t"] for e in S.event_inputs(sc, seed)}
    player = Life(b.life or sc["start"]["life"], b.mitigation, b.regen)
    kit = b.kit
    state = R.initial(kit)
    state = replace(state, mana=min(state.mana, sc["start"]["mana"]), pos=0)
    pos = tuple(sc["start"]["pos"])
    enemies = {e["id"]: e for e in S.entities(sc)}
    hp = {k: Fraction(v["life"]) for k,v in enemies.items()}
    active, completed, kills = set(), {}, {}
    flags = {"unsupported:synthetic", "unresolved:" + order}
    setup = wait = tail = cleanup = last = resource = 0
    preparations = []
    damage = Fraction()
    stacks = ()
    focus = None
    status = "timeout"
    finish = sc["finish"]
    deadline = sc["timeout_ms"]
    boss = sc["kind"].endswith("_boss")
    move = kit.specs[R.ACTIONS.index("move")]
    while True:
        t = state.t
        todo = [p for p in sc["packs"] if p["id"] not in completed]
        for p in todo:
            pid, trigger = p["id"], p["trigger"]
            if pid in active:
                continue
            kind = trigger["type"]
            if (kind == "start" or kind == "kill" and trigger["ref"] in completed
                    or kind == "proximity" and dist(pos, p["pos"]) <= trigger["radius"]
                    or kind == "time" and events[pid+".spawn"] <= t):
                active.add(pid)
                player.activate(sc, seed, pid, t)
        player.advance(t, hp)
        if player.dead:
            status = "death"
            break
        if not todo and (not finish or dist(pos, finish["pos"]) <= finish["radius"]):
            status = "success"
            break
        if t >= deadline:
            if boss and damage:
                status = "window"
            break
        if t - last >= sc["stall_ms"]:
            status = "stall"
            break

        pack = todo[0] if todo else None
        pid = pack["id"] if pack else None
        group = sorted(k for k in hp if enemies[k]["pack"] == pid)
        victim = group[0] if group and pid in active else None
        if victim != focus:
            state = replace(state, stacks=(), curse_until=0)
            focus = victim
        def destination(ms):
            if not pack:
                return finish["pos"]
            if boss:
                return S.position_at(pack, ms)
            return enemies[victim]["pos"] if victim else pack["pos"]

        def target(ms):
            return ceil(dist(pos, destination(ms)))

        if victim:
            action = b.policy.choose(kit, state, target)
        else:
            action = "move" if target(t) else "wait"
        due = t + kit.specs[R.ACTIONS.index(action)].lock
        end = min(deadline, due, last + sc["stall_ms"])
        for p in todo:
            key = p["id"] + ".spawn"
            if p["id"] not in active and key in events and t < events[key] <= end:
                active.add(p["id"])
                player.activate(sc, seed, p["id"], events[key])
        player.advance(end, hp)
        dt = player.t - t
        setup += dt if action in ("buff", "curse") else 0
        if action in ("buff", "curse"):
            preparations.append((action, t, player.t))
        if action == "wait":
            wait += dt
            if victim and state.mana < kit.specs[0].cost:
                resource += dt
        cleanup += dt if not todo else 0
        if player.dead:
            status = "death"
            break
        if due > end:
            if end < deadline:
                status = "stall"
            elif boss and damage:
                status = "window"
            break
        state, hit = R.step(kit, state, action, target)
        if action == "move":
            travel = clock.ClockState(t=t, pos=tuple(map(float, pos)), speed=1000*move.step/move.lock)
            try:
                travel, _ = clock.run(sc, travel, [{"op":"walk", "path":_walk(sc, pos, destination(t))}], until_ms=end)
            except clock.ClockError:
                status = "blocked"
                break
            pos = travel.pos
            state = replace(state, pos=0)
            last = end
        if action not in ("attack", "pop") or hit.outcome != "ok":
            continue

        if attack_times is not None and action == "attack":
            attack_times.append(end)
        # Rotation expiry controls pop legality. Track transferred magnitude separately.
        stacks = tuple(s for s in stacks if s.expiry > end and s.target in hp)
        attack, pop = kit.specs[:2]
        if action == "attack" and attack.duration and kit.max_stacks and pop.per_stack:
            own = [s for s in stacks if s.target == victim and ">" not in s.instance]
            if len(own) >= kit.max_stacks:
                stacks = tuple(s for s in stacks if s != min(own, key=lambda x:x.expiry))
            stacks += (C.Stack(C.OWNER, victim, end, end+attack.duration, pop.per_stack, str(end)),)
        bonus = Fraction()
        if action == "pop":
            bonus = sum(s.magnitude for s in stacks if s.target == victim and ">" in s.instance)
            stacks = tuple(s for s in stacks if s.target != victim)
        amount = Fraction((hit.damage + bonus) * (100-enemies[victim]["res"][0]), 100)
        targets = [C.Target(k, tuple(enemies[k]["pos"]), hp[k]) for k in group]
        result = C.run(targets, stacks, [C.Ev(end, "damage", victim, amount)], order,
                       transfer=b.transfer, radius=b.radius, blast=b.blast, blast_radius=b.radius)
        flags.update(result.flags)
        if result.failure:
            status = result.failure
            break
        stacks = result.stacks
        for k, life in result.health:
            loss = hp[k] - max(0, life)
            damage += loss
            if loss:
                last = end
            if life <= 0:
                kills[k] = end
                del hp[k]
            else:
                hp[k] = life
        if all(k in kills for k in group):
            completed[pid] = end
            tail += end - min(ms for k, ms in kills.items() if enemies[k]["pack"] == pid)
    return Run(sc["id"], seed, status, player.t, player.minimum, tuple(kills.items()),
               tuple(completed.items()), tail, setup, wait, cleanup, damage,
               tuple(player.trace), tuple(sorted(flags)), b.digest, order, resource, tuple(preparations))
