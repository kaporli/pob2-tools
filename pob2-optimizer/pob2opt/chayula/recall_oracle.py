"""Independent finite reference for chayula recall. Imports nothing from search,
repair, branches, completion or frontier. Everything is derived from `data`."""
from fractions import Fraction
from itertools import chain, combinations, permutations, product

from ..domain.identity import content_hash
from .encounter import Build
from .rotations import Kit, Policy, Spec

CASES = ("paths", "links", "gear")
_SUPPORTED = {"dex"}


def _subsets(seq):
    seq = list(seq)
    return chain.from_iterable(combinations(seq, n) for n in range(len(seq) + 1))


def _path_trees(data):
    """Every subset of path nodes whose members all have their parent present."""
    paths = data["paths"]
    bonuses = data.get("bonuses", {})
    nodes = sorted(paths)
    out = []
    for sub in _subsets(nodes):
        chosen = set(sub)
        if all(paths[n] == "" or paths[n] in chosen for n in sub):
            tid = "/".join(sorted(chosen)) or "start"
            dmg = sum(int(bonuses.get(n, 0)) for n in sub)
            out.append((tid, {"attack.damage": dmg}))
    return out


def _given_trees(data):
    return [(t["id"], dict(t.get("stats", {}))) for t in data["problem"]["trees"]]


def _equippable(chosen, base_dex):
    """True if some equip order meets every item's dex requirement."""
    for order in permutations(chosen):
        dex = base_dex
        ok = True
        for it in order:
            req = it.get("requires", {})
            if set(req) - _SUPPORTED:
                raise ValueError(f"unsupported requirement in {it['id']}: {sorted(req)}")
            if dex < req.get("dex", 0):
                ok = False
                break
            dex += it.get("attrs", {}).get("dex", 0)
        if ok:
            return True
    return False


def enumerate(data, case):  # noqa: A001
    """Return {canonical id: (Build, Fraction spend)} for every legal build."""
    if case not in CASES:
        raise ValueError(f"unknown case {case!r}")
    prob = data["problem"]
    trees = _path_trees(data) if case == "paths" else _given_trees(data)
    items = {it["id"]: it for it in prob["items"]}
    free = sorted(items)
    cap = Fraction(str(prob["cap"]))
    policies = sorted(data["policies"])
    out = {}

    for (tid, tstats), lo, ws, pid, extra in product(
        trees,
        prob["loadouts"],
        prob["weaponsets"],
        policies,
        _subsets(free),
    ):
        ids = sorted(extra)
        chosen = [items[i] for i in ids]
        slots = [it["slot"] for it in chosen]
        if len(slots) != len(set(slots)):
            continue
        spend = sum((Fraction(str(it.get("cost", 0))) for it in chosen), Fraction(0))
        if spend > cap:
            continue
        base_dex = tstats.get("dex", 0)
        if not _equippable(chosen, base_dex):
            continue
        total_dex = base_dex + sum(it.get("attrs", {}).get("dex", 0) for it in chosen)
        if total_dex < lo.get("demands", {}).get("dex", 0):
            continue
        ident = content_hash(
            dict(tree=tid, links=lo["id"], weapon=ws["id"], items=ids, policy=pid)
        )
        damage = (tstats.get("attack.damage", 0)
                  + sum(it.get("attrs", {}).get("attack.damage", 0) for it in chosen)
                  + data["links"][lo["id"]].get("attack.damage", 0))
        settings = dict(data["kit"])
        actions = []
        for raw in settings.pop("specs"):
            spec = raw.copy()
            if spec["name"] == "attack":
                spec["damage"] += damage
            actions.append(Spec(**spec))
        params = data["policies"][pid]
        policy = Policy(params["pop_at"], tuple(params["prepare"]))
        kit = Kit(tuple(actions), **settings)
        out[ident] = Build(kit, policy, **data["rules"]), spend
    return out
