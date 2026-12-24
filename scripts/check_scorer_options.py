"""Build a scorer with every `client_score.from_client` option on the real client, one at a time, and score one build with it.

    python scripts/check_scorer_options.py --install <PoE2 Steam dir> --tools <client tools> [--only NAME ...] [--json FILE]

The parity and evidence scripts pin hashes and turn on the options they need, so an option none of them uses can break unnoticed (the defence
stats did, #316). This script takes the hash of each optional snapshot from a fresh capture: it checks that an option works, not that a pin is
current. Every capture is read once per run. An option passes when the scorer is built, a small build is scored and its own probe holds.
Exit code 1 when one fails. `tests/unit/test_scorer_options.py` keeps the list complete.
"""
import argparse
import importlib
import json
import sys
import traceback
from dataclasses import fields, replace
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.combat import client_pools, delivery, enemy_presets, flasks, geometry, incoming, leech, movement  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs, modes  # noqa: E402

# {hash name: (catalog module, extra capture arguments)} of the optional snapshots.
SNAPSHOTS = {
    "ailments": ("ailments",), "auras": ("aura_effects",), "buffs": ("skill_buffs",), "charges": ("skill_charges",),
    "conditions": ("condition_keywords",), "darkness": ("darkness",), "delivery": ("delivery",), "deployables": ("deployables",),
    "dreamers_wrath": ("dreamers_wrath",), "durations": ("skill_durations",), "elemental": ("elemental_ailments",),
    "enemy_states": ("enemy_states",), "flasks": ("flasks",), "granted": ("granted_skills",), "item_properties": ("item_properties",),
    "item_quality": ("item_quality",), "jewels": ("jewels",), "keystones": ("keystones",), "leech": ("leech",),
    "mages_legacy": ("mages_legacy",), "marks": ("mark_effects",), "minions": ("minion_stats",), "skill_dot": ("skill_dot",),
    "skill_geometry": ("skill_geometry", 4), "socketables": ("socketables",), "spirit": ("spirit_reservation",), "stun": ("stun",),
    "uptime": ("charge_sources",), "ascendancy": ("ascendancy_rules",), "block": ("block",), "curse_warcry": ("curse_warcry",),
    "damage_conversion": ("damage_conversion",), "debuffs": ("debuffs",), "dot_rules": ("dot_rules",), "gems": ("gem_levels",),
    "held_buffs": ("held_buffs",), "minion_model": ("minion_model",), "minion_monsters": ("minion_monsters",), "minion_skills": ("minion_skills",), "movement": ("movement",), "open_skills": ("open_skills",),
    "resources": ("resources",), "support_effects": ("support_effects",), "sustain": ("sustain",),
    "unique_jewels": ("unique_jewels",),
}
ROUND3 = {"supports": "v4", "passives": "v4", "round3": True}
V3 = {"supports": "v3", "passives": "v2"}


def catalog(name):
    return importlib.import_module("pob2opt.catalog." + name)


def memoize():
    """Read every client capture once: each catalog `capture*` function keeps its results for this run."""
    import copy
    import functools
    import pkgutil

    import pob2opt.catalog as package

    def wrap(fn):
        kept = {}

        @functools.wraps(fn)  # `catalog.kept.Reader` names a kept capture after its function
        def call(*args, **kw):
            key = content_hash([[a if isinstance(a, dict) else str(a) for a in args], {k: v if isinstance(v, dict) else str(v) for k, v in kw.items()}])
            if key not in kept:
                kept[key] = fn(*args, **kw)
            return copy.deepcopy(kept[key])
        return call
    for info in pkgutil.iter_modules(package.__path__):
        module = catalog(info.name)
        for name, fn in list(vars(module).items()):
            if name.startswith("capture") and callable(fn) and getattr(fn, "__module__", "") == module.__name__:
                setattr(module, name, wrap(fn))


def build(**kw):
    return cs.Build("Witch", 90, "FireballPlayer", 20, rewards=None, **kw)


def mitigation(sc, enemy):
    """A passive that adds Block, against a hit that declares its source (a plain profile hit gets no block, nor does a shield base give any)."""
    enemy = replace(enemy, hit=incoming.SourcedHit(**{f.name: getattr(enemy.hit, f.name) for f in fields(enemy.hit)}, source="strike"))
    nodes = sorted(int(g) for g, n in sc.passives.items() if any(s == "additional_block_%" for s, _ in n["stats"]))
    got = sc.score(build(nodes=(nodes[0],)), enemy)
    return got.status == "scored" and "+defence" in got.rule and got.survival["mitigation"]["block_chance"] > 0


def flask(sc, enemy):
    item = flasks.from_mods(sc.flasks, "Ruby Charm", [])
    got = sc.score(build(flasks=(item,)), enemy)
    return got.status == "scored" and "+flasks" in got.rule and got.digest != sc.score(build(), enemy).digest


def delivered(sc, enemy):
    places = tuple(geometry.Place(str(n), 10 * n, 0, 1) for n in range(1, 4))
    return sc.score_delivery(build(), enemy, delivery.Scenario(places)).status == "scored"


def travelled(sc, enemy):
    """A route has a score, and a slow on the player lowers it."""
    free, slowed = (sc.score_movement(build(), enemy, movement.Scenario(60, life=1000, slows=slows)) for slows in ((), (movement.action_speed.Slow(30),)))
    return free.status == slowed.status == "scored" and slowed.dps < free.dps


def past_shield(sc, enemy):
    """A passive that lets damage bypass Energy Shield is read."""
    nodes = sorted(int(g) for g, n in sc.passives.items() if {client_pools.ALL} <= {s for s, _ in n["stats"]} and client_pools.MANA_FROM_LIFE not in dict(n["stats"]))
    got = sc.score(build(nodes=(nodes[0],)), enemy)
    return got.status == "scored" and "+hit-rules" in got.rule and client_pools.ALL not in {u[1] for u in (*got.refused, *got.partial)} and any(
        a[0] == f"passive:{nodes[0]}" for a in got.applied)


def worded(sc, enemy):
    return "+support-wording" in sc.score(build(), enemy).rule


def defence_read(sc, enemy):
    return "+defence-read" in sc.score(build(), enemy).rule


# {option: (from_client arguments, optional hashes, probe)}. Each optional hash alone; the arguments with the ones they need.
OPTIONS = {
    "supports_v3": (V3, (), None),
    "supports_v4": ({"supports": "v4"}, (), None),
    "passives_v3": ({"passives": "v3"}, (), None),
    "passives_v4": ({"passives": "v4"}, (), None),
    "round3": (ROUND3, (), None),
    "coverage": ({**V3, "coverage": "defence-read"}, (), defence_read),
    "coverage_settled": ({**ROUND3, "coverage": "settled", "defence_stats": True}, (), None),
    "support_wording": ({**V3, "support_wording": True}, (), worded),
    "mana": ({**ROUND3, "mana": True}, (), None),
    "tree_on": ({**ROUND3, "tree": "on-tree"}, (), None),
    "tree_connected": ({**ROUND3, "tree": "connected"}, (), None),
    "links2": ({**ROUND3, "links2": True}, (), None),
    "deployables": ({**V3, "deployables": True}, ("deployables",), None),
    "defence_stats": ({**ROUND3, "defence_stats": True}, (), mitigation),
    "hit_rules": ({**ROUND3, "hit_rules": True}, (), past_shield),
    **{k: (ROUND3, (k,), None) for k in SNAPSHOTS if k not in ("deployables", "delivery", "skill_geometry", "flasks", "support_effects", "unique_jewels", "movement", "minion_model", "minion_monsters", "minion_skills")},
    "unique_jewels": (ROUND3, ("jewels", "unique_jewels"), None),
    "minion_model": (ROUND3, ("minions", "ailments", "elemental", "stun", "minion_model", "minion_monsters", "minion_skills"), None),
    "flasks": (ROUND3, ("flasks",), flask),
    "movement": (ROUND3, ("uptime", "conditions", "movement"), travelled),
    "delivery": (ROUND3, ("delivery", "skill_geometry"), delivered),
    "support_effects": (ROUND3, ("gems", "ailments", "dot_rules", "elemental", "stun", "leech", "support_effects"), None),
    # everything on together, the options of the standard mode (evaluation/modes.py)
    "all": ({**modes.OPTIONS, "support_wording": True}, tuple(SNAPSHOTS), mitigation),
}


def wording_hash(install, tools):
    from pob2opt.catalog import client_stats, hit_supports, typed_v3
    entries = typed_v3.capture(install, tools, "v3")["supports"]
    stats = client_stats.load_support(client_stats.capture(install, tools), client_stats.capture_support(install, tools))
    return cs.support_wording_hash(hit_supports.game_requires(entries, stats))


def scorer(install, tools, kwargs, names):
    """The scorer of one option; every hash is that of a fresh capture."""
    kwargs = {"supports": "v3", "passives": "v2", **kwargs}
    v4, links2 = kwargs["passives"] == "v4", kwargs.get("links2", False)
    promoted = catalog("deployables").captures(install, tools, kwargs["supports"]) if kwargs.get("deployables") else None

    def first(name, *args, **kw):
        module = catalog(name)
        return module.capture2(install, tools) if links2 else module.capture(install, tools, *args, **kw)
    snaps = promoted or {"cost": first("skill_costs"), "timing": first("skill_timing"), "profile": first("action_profiles"),
                         "damage": catalog("typed_v3").capture(install, tools, kwargs["supports"], links2=links2),
                         "conversions": catalog("skill_conversions").capture(install, tools, links2=links2)}
    snaps = {**snaps, "passives": catalog("passives").capture(install, tools, overrides=kwargs["passives"] == "v3", tree=v4),
             "constants": catalog("client_constants").capture(install, tools, defence=kwargs.get("defence_stats", False)),
             **{k: catalog(SNAPSHOTS[k][0]).capture(install, tools, *((links2,) if k == "damage_conversion" else SNAPSHOTS[k][1:]))
                for k in names if k != "deployables"}}
    if kwargs.get("support_wording"):
        kwargs["support_wording"] = wording_hash(install, tools)
    return cs.from_client(install, tools, {**ref.HASHES, **{k: content_hash(v) for k, v in snaps.items()}}, **kwargs)


def profile(sc):
    return cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                         "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)


def check(install, tools, name):
    """{"status", "rule", "dps"} of one option, or its error."""
    kwargs, names, probe = OPTIONS[name]
    try:
        sc = scorer(install, tools, kwargs, names)
        sc.leech_scenario = leech.Scenario(enemy_level=82)  # the leech model refuses a scenario without it
        enemy = profile(sc)
        got = sc.score(build(), enemy)
        if got.status != "scored":
            return {"status": "refused", "error": "; ".join(got.reasons)}
        if probe is not None and not probe(sc, enemy):
            return {"status": "probe failed", "rule": got.rule}
        return {"status": "ok", "rule": got.rule, "dps": str(got.dps)}
    except (Exception, SystemExit) as exc:
        last = traceback.extract_tb(exc.__traceback__)[-1]
        return {"status": "error", "error": f"{type(exc).__name__}: {exc}", "at": f"{Path(last.filename).name}:{last.lineno}"}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--only", nargs="+", choices=sorted(OPTIONS))
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    memoize()
    out = {}
    for name in args.only or OPTIONS:
        out[name] = check(args.install.resolve(), args.tools.resolve(), name)
        print(name, *(f"{k}={v}" for k, v in out[name].items()), flush=True)
    bad = [k for k, v in out.items() if v["status"] != "ok"]
    print(f"{len(out) - len(bad)} of {len(out)} options work" + (": failed " + ", ".join(bad) if bad else ""))
    if args.json:
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
