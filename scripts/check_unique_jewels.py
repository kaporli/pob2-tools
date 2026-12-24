"""Unique and radius jewels (#380) on the real client: does a build reach every jewel stat, and does the score move?

    python scripts/check_unique_jewels.py --install <PoE2 Steam dir> --tools <client tools> --json FILE
    python scripts/check_unique_jewels.py --exe <PathOfExileSteam.exe> --stats <Stats.jsonl of the client dump>

The first form puts every unique jewel mod in a socket, with and without each of its stats, over every jewel socket and with the
passives around it allocated, and records what changes: the passives, the stats the socket gives, a count or the tree rules. With
--collection FILE (collection.json of scripts/coverage_map.py --cache) every jewel unique unit the coverage map calls modeled must be
reached and must move a number of a score: of a level 90 Witch with Arc, else of a build and score method that fit (`cases`, `methods`);
the run fails otherwise. --cache FILE keeps the captured scorer.
The second form checks the readers of the local stats in the executable.
"""
import argparse
import copyreg
import json
import pickle
import re
import sys
from collections import Counter
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path
from types import MappingProxyType

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pob2opt.combat import unique_jewels as uj  # noqa: E402


def _proxy(rows):
    return MappingProxyType(rows)


copyreg.pickle(MappingProxyType, lambda m: (_proxy, (dict(m),)))  # for --cache

BASE = "Metadata/Items/Jewels/JewelStr"
RADIUS_BASES = tuple(f"Metadata/Items/Jewels/JewelRadius{a}" for a in ("Str", "Dex", "Int"))
RULES = (0x22BC4D0, 0x22CFA54)  # the jewel code: totals, passives in radius, conquered passives


def build_scorer(install, tools):
    """The round 3 scorer with every opt-in a modeled jewel stat is read by, and one for deployed skills; ((scorer, deployed), pins)."""
    import p09_reference_run as ref
    from pob2opt.catalog import (ailments, ascendancy_rules, block, charge_sources, condition_keywords, curse_warcry, damage_conversion, deployables, dot_rules,
                                 elemental_ailments, flasks, gem_levels, item_properties, leech, minion_model, minion_monsters, minion_skills, minion_stats, open_skills, skill_buffs, skill_dot,
                                 socketables, spirit_reservation, stun, sustain, unique_jewels)
    from pob2opt.domain.identity import content_hash
    from pob2opt.evaluation import client_score as cs
    modules = {"unique_jewels": unique_jewels, "leech": leech, "conditions": condition_keywords, "uptime": charge_sources, "stun": stun,
               "elemental": elemental_ailments, "flasks": flasks, "spirit": spirit_reservation, "buffs": skill_buffs,
               "curse_warcry": curse_warcry, "ailments": ailments, "skill_dot": skill_dot, "dot_rules": dot_rules, "block": block,
               "damage_conversion": damage_conversion, "minions": minion_stats, "minion_model": minion_model, "minion_monsters": minion_monsters, "minion_skills": minion_skills, "open_skills": open_skills,
               "sustain": sustain, "gems": gem_levels, "ascendancy": ascendancy_rules, "socketables": socketables, "item_properties": item_properties}
    pins = {k: content_hash(m.capture(install, tools)) for k, m in modules.items()}
    base = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH}
    del base["item_quality"]
    scorer = cs.from_client(install, tools, {**base, **pins}, supports="v4", passives="v4", round3=True)
    pins.update({k: content_hash(v) for k, v in deployables.captures(install, tools, "v4").items()})
    own = {k: v for k, v in pins.items() if k not in modules or k == "unique_jewels"}
    return (scorer, cs.from_client(install, tools, {**base, **own}, supports="v4", passives="v4", round3=True, deployables=True)), pins


def sockets(sc):
    known = sc.replay.jewel_index.sockets
    return [s for s in sc.unique_jewels.sockets if not known[s]["anointment_only"] and not known[s]["sinister"]]


def around(sc, socket, most=1300):
    """The passives within `most` of a socket that one build can allocate."""
    index, member = sc.unique_jewels, sc.passives.tree.member
    return tuple(n for d, n in index.sockets[socket] if d <= most and index.kinds[n] not in ("socket", "start") and n not in member)


def jewel(node, *mods, base=BASE, name="Megalomaniac", **extra):
    return {"node": node, "base_id": base, "rarity": "Unique", "name": name, "mods": [{"mod_id": m, "values": v} for m, v in mods], **extra}


def rolls(sc, mod):
    """The highest roll of every stat (the smallest ring), and a real choice where the client's range is 0 (the server fills it in)."""
    index = sc.unique_jewels
    fill = {uj.AROUND_KEYSTONE: min(index.keystones), uj.SKILL: next(int(i) for i, r in index.skills.items() if "ArcPlayer" in r)}
    fill.update({s: g for s, g in zip(uj.NOTABLES, sorted(n for n, k in index.kinds.items() if k == "notable"
                                                  and any(s == "spell_damage_+%" for s, _ in sc.passives[n]["stats"])))})
    return [fill.get(s, lo if s == uj.RING else hi) for s, (lo, hi) in mod["stats"]]


def declare(sc, mod, values, allocated):
    """`conquered` rows for every drawn passive of a timeless mod: its first alternate passive and lowest rolls."""
    index, rows = sc.unique_jewels, []
    got = dict(zip([s for s, _ in mod["stats"]], values))
    tables, version = index.conquest, got[uj.CONQUERED]
    for g in allocated:
        kind = index.kinds[g]
        weight, (least, _) = tables["versions"][version][1][kind]
        fits = [r for r in tables["passives"] if r["version"] == version and kind in r["kinds"]
                and r["conqueror"] in (0, got[uj.CONQUEROR]) and r["revisions"][0] <= got[uj.REVISION] <= r["revisions"][1]]
        row = {"node": g}
        if weight:
            row.update(passive=fits[0]["id"], values=[lo for _, (lo, _) in fits[0]["stats"]])
            least += fits[0]["additions"][0]
        extra = [r for r in tables["additions"] if r["version"] == version and kind in r["kinds"]]
        row["additions"] = [[r["id"], [lo for _, (lo, _) in r["stats"]]] for r in extra[:least]]
        rows.append(row)
    return rows


def companions(sc, mod, socket):
    """What the mod needs around it to do anything: a radius from another mod, something for a radius to change, a corrupted magic
    jewel, a jewel in a sinister socket. ([mods on the same jewel], [other jewels])."""
    index, base = sc.unique_jewels, sc.replay.jewel_index
    stats, mods, others = {s for s, _ in mod["stats"]}, [], []
    life = ("UniqueJewelRadiusLife", rolls(sc, base.get("UniqueJewelRadiusLife") or index.mods["UniqueJewelRadiusLife"]))
    if stats <= {uj.BASE_RADIUS, uj.RING}:
        mods.append(life)
    if not stats & {uj.BASE_RADIUS, uj.RING}:
        mods.append(("JewelRadiusImplicitMedium", [1150]))
    spare = [s for s in sockets(sc) if s != socket]
    for n, (rarity, stat) in enumerate(uj.ADORNED.items()):
        if stat in stats:
            plain = next(m for m in base.values() if m["id"] == "JewelAttackDamage")
            others.append({"node": spare[n], "base_id": BASE, "rarity": rarity, "corrupted": True,
                           "mods": [{"mod_id": plain["id"], "values": [plain["stats"][0][1][1]]}]})
    if uj.VOICES in stats:
        voices = next(s for s in index.sockets if uj._voices(base, s))
        others.append(jewel(voices, life, name=next(n for n, limit in index.names.items() if limit is None)))
    return mods, others


AFFIXES = ("JewelRadiusLargeSize", "JewelRadiusSmallNodeEffect", "JewelRadiusNotableEffectNew", "JewelRadiusBlock",
           "JewelRadiusParriedDebuffDuration", "JewelRadiusStunThresholdDuringParry")  # not unique; modeled with the same radius rules


def every_mod(sc):
    index, base = sc.unique_jewels, sc.replay.jewel_index
    return [m for m in list(base.values()) + list(index.mods.values()) if m.get("generation", "UNIQUE") == "UNIQUE" or m["id"] in AFFIXES]


def with_and_without(sc, mod, socket, stat, call, attribute="Int", alone=False, most=1300, skill="ArcPlayer", **extra):
    """[call(build) with the mod in the socket, the same with the mod short of `stat`]; an exception stands for its result."""
    from pob2opt.evaluation.client_score import Build
    index, base, out = sc.unique_jewels, sc.replay.jewel_index, []
    store, values = base if mod["id"] in base else index.mods, rolls(sc, mod)
    timeless = uj.CONQUERED in {s for s, _ in mod["stats"]}
    pick = () if alone else around(sc, socket, min(most, 1260) if timeless else most)  # a timeless jewel's 1500 x 0.84
    mods, others = companions(sc, mod, socket)
    for drop in (None, stat):
        held = [i for i, (x, _) in enumerate(mod["stats"]) if x != drop]
        j = jewel(socket, *mods, (mod["id"], [values[i] for i in held]))
        if mod["id"] in AFFIXES:
            from pob2opt.catalog import jewels as jewel_catalog
            fits = [b for b in RADIUS_BASES if jewel_catalog._weight(mod, base.bases[b]["tags"]) > 0]
            j = {"node": socket, "base_id": fits[0], "rarity": "Rare", "mods": j["mods"][len(mods):]}
        if timeless and drop not in (uj.CONQUERED, uj.BASE_RADIUS):
            j["conquered"] = declare(sc, mod, values, pick)
        store[mod["id"]] = {**mod, "stats": [mod["stats"][i] for i in held]}
        try:
            out.append(call(Build("Witch", 90, skill, 20, rewards="all", nodes=(socket, *pick, *(o["node"] for o in others)), jewels=(j, *others),
                                  choices=tuple((n, attribute) for n in pick if index.kinds[n] == "attribute"), enemy_level=82, **extra)))
        except ValueError as exc:
            out.append(exc)
        finally:
            store[mod["id"]] = mod
    return out


def reach(sc):
    """{(mod, stat): (first case that reaches it: socket, attribute chosen, alone; what changed)} of every unique mod."""
    places, out = sockets(sc), {}

    def changed_index(build):
        o, new, _ = uj.apply(sc.unique_jewels, sc.replay.jewel_index, sc.passives, build)
        seen = {g: Counter() for g in build.nodes}
        for g in build.nodes:
            for s, v in o[g]["stats"]:
                seen[g][s] += v
        return seen, {"count": new.counts, "declared count": new.spirit_inputs,
                      "tree rules": (getattr(o.tree, "loose", ()), getattr(o.tree, "extra_starts", ()))}

    for mod in every_mod(sc):
        local = bool({s for s, _ in mod["stats"]} & uj.READ) or mod["radius"] in (1, 2)
        for stat in dict.fromkeys(s for s, _ in mod["stats"]):
            changed, why, first = Counter(), "", None
            for s in places if local else places[:1]:
                for attribute, alone in [("Int", False), ("Str", False), ("Int", True)][:3 if {s for s, _ in mod["stats"]} & {*uj.THRESHOLDS, uj.COPY} else 1]:
                    before = sum(changed.values())
                    a, b = with_and_without(sc, mod, s, stat, changed_index, attribute, alone)
                    if isinstance(a, ValueError):
                        why = str(a)[:160]
                    elif isinstance(b, ValueError):
                        changed["refused without it"] += 1
                    else:
                        for g in a[0]:
                            changed.update(q for q in {*a[0][g], *b[0][g]} if a[0][g][q] != b[0][g][q])
                        changed.update(k for k in a[1] if a[1][k] != b[1][k])
                    if first is None and sum(changed.values()) > before:
                        first = (s, attribute, alone)
            out[mod["id"], stat] = (first, [q for q, _ in changed.most_common(6)] if changed else why)
    return out


def enemy_of(sc):
    from pob2opt.combat import enemy_presets
    from pob2opt.evaluation import client_score as cs
    return cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": F(2, 5)},
                      F(1, 2), crit_chance=5, hit_rate=1 / 0.7)


def numbers(sc):
    """A function of a build: the numbers of its score, the applied rows and the raw stats, on the level 82 enemy."""
    enemy = enemy_of(sc)

    def call(build):
        o = sc.score(build, enemy)
        if o.status != "scored":
            raise ValueError(str(list(o.reasons)[:2]))
        s = plain(o.as_dict()["survival"])
        return {"dps": float(o.dps), "damage": float(o.damage), **{k: s[k] for k in ("life", "energy_shield", "armour", "evasion", "resistances", "ehp")},
                "recovery": s.get("recovery")}, Counter(tuple(map(str, a[:4])) for a in o.applied), Counter(map(tuple, sc.raw_stats(build)))
    return call


def score_units(sc, units, got):
    """How far each modeled unit gets in a score of its first case. "number": a number of the score moves. "applied": a row the
    score applied changes. "raw": the build's raw stats change, for a model with its own score method. Else the reason."""
    mods, call, out = {m["id"]: m for m in every_mod(sc)}, numbers(sc), {}
    for unit in units:
        key = unit["entity"], unit["stat"]
        socket, attribute, alone = got[key][0]
        try:
            a, b = with_and_without(sc, mods[key[0]], socket, key[1], call, attribute, alone)
        except Exception as exc:  # recorded, the audit goes on
            a = b = exc
        if isinstance(a, Exception):
            out[key] = ["refused", str(a)[:200]]
        elif isinstance(b, Exception):
            out[key] = ["number", "refused without it"]
        else:
            which = moved(a[0], b[0])
            out[key] = ["number", ", ".join(which)] if which else ["applied", ""] if a[1] != b[1] else ["raw", unit["reader"]] if a[2] != b[2] else ["nothing", ""]
    return out


SKILLS = {"One Hand Axe": "Melee1HAxePlayer", "One Hand Mace": "Melee1HMacePlayer", "One Hand Sword": "Melee1HSwordPlayer",
          "Two Hand Axe": "Melee2HAxePlayer", "Two Hand Mace": "Melee2HMacePlayer", "Two Hand Sword": "Melee2HSwordPlayer",
          "Bow": "MeleeBowPlayer", "Claw": "MeleeClawPlayer", "Dagger": "MeleeDaggerPlayer", "Warstaff": "MeleeQuarterstaffPlayer",
          "Flail": "MeleeFlailPlayer", "Spear": "MeleeSpearPlayer"}
HERALDS = ("HeraldOfIcePlayer", "HeraldOfThunderPlayer", "HeraldOfAshPlayer", "GhostDancePlayer")  # 120 Spirit; the build has 104
SPELLS = ("ArcPlayer", "FireballPlayer", "CometPlayer", "EssenceDrainPlayer")


def cases(sc):
    """[(name, build fields)]: spells and the basic attack of every weapon class, each alone, with a shield and with a second weapon."""
    from pob2opt.evaluation.client_score import Build
    enemy, held = enemy_of(sc), {}
    for w in sc.weapons:
        if w["class_id"] in SKILLS and w["class_id"] not in held:
            item = {"slot": "Weapon 1", "base_id": w["base_id"], "mods": []}
            if sc.score(Build("Witch", 90, SKILLS[w["class_id"]], 20, rewards="all", items=(item,), enemy_level=82), enemy).status == "scored":
                held[w["class_id"]] = item
    shield = {"slot": "Weapon 2", "base_id": next(b for b, r in sc.armour.items() if r["item_class"] == "TowerShield"), "mods": []}
    out = [(s, {"skill": s}) for s in SPELLS] + [(c, {"skill": SKILLS[c], "items": (i,)}) for c, i in held.items()]
    ones = {c: i for c, i in held.items() if c.startswith("One Hand") or c in ("Claw", "Dagger", "Flail", "Spear")}
    out += [(f"{s}, shield", {"skill": s, "items": (shield,)}) for s in SPELLS[:1]]
    out += [(f"{c}, shield", {"skill": SKILLS[c], "items": (i, shield)}) for c, i in ones.items()]
    out += [(f"{s}, two weapons", {"skill": s, "items": (i, {**i, "slot": "Weapon 2"}), "hands": ("Weapon 1", "Weapon 2")}) for s in SPELLS[:1] for i in list(ones.values())[:1]]
    out += [(f"{c}, two weapons", {"skill": SKILLS[c], "items": (i, {**i, "slot": "Weapon 2"}), "hands": ("Weapon 1", "Weapon 2")}) for c, i in ones.items()]
    return out, sorted(set(SKILLS) - set(held))


REPORT = {"consumed", "skipped", "coverage", "moved", "not_modelled", "applied", "unapplied", "refused", "partial", "pins", "ranked", "states",
          "conditions", "stats", "rows", "reasons", "coverage_before", "stats_read", "skill_stats", "unread", "notes"}  # what a score lists beside its numbers


def plain(x):
    """The numbers of a score's dict: no row lists, no digests, at any depth."""
    if isinstance(x, dict):
        return {k: plain(v) for k, v in x.items() if k not in REPORT and not str(k).endswith("digest")}
    return [plain(v) for v in x] if isinstance(x, (list, tuple)) else x


def moved(a, b, name=""):
    """The names of the numbers that differ between two of them."""
    if isinstance(a, dict) and isinstance(b, dict):
        return [n for k in sorted({*a, *b}, key=str) for n in moved(a.get(k), b.get(k), f"{name}.{k}" if name else str(k))]
    return [] if a == b else [name]


WORN = re.compile(r"(?!while wielding a Staff$)(.*unarmed|.*wielding|.*holding|.* skills?$|.*weapon)", re.I)  # what the build itself decides is not declared; the catalogs have no Staff base


def methods(sc, deployed):
    """[(name, scorer, call, build fields)]: every score method a modeled jewel stat is read by, as functions of a build that return the
    numbers of the score. "declared": the states the build's rows ask for hold (never what it wears or uses), and every counted state is 2."""
    from pob2opt.combat.deployables import Scenario as Hit
    from pob2opt.combat import (block, buffs, dot_rules, dot_taken, elemental, flasks, minion_mods, modifiers, self_curses, spirit, stun, uptime)
    from pob2opt.evaluation import minion_score
    enemy, kinds = enemy_of(sc), ("endurance", "frenzy", "power")
    counts = {k: (2, "audit") for k in ("curses", "poison_on_you")}
    amulet = {"slot": "Amulet", "base_id": "Metadata/Items/Amulets/FourAmuletB1a", "mods": [
        {"mod_id": f"ChargeBonusDamagePer{k.capitalize()}Charge", "values": [5]} for k in kinds]}

    def scored(o):
        if getattr(o, "status", "scored") != "scored" or getattr(o, "weighted_dps", 0) is None:
            raise ValueError(str(list(o.reasons)[:2]))
        return plain(o.as_dict())

    def declared(build):
        inner, folded = uj.view(sc, build)
        got = modifiers.collect(inner.passives, inner.gear, inner.weapons, folded.nodes, folded.items, scope="all",
                                **modifiers.options_of(inner.passives, build.class_name, build.ascendancy))
        asked = {w for r in got.rows for w in r.get("requires") or ()}
        words = {w for w in asked if not modifiers.is_counted(w) and not WORN.match(w)}
        return scored(sc.score(replace(build, conditions=frozenset(words), counts={w: 2 for w in asked if modifiers.is_counted(w)}), enemy))

    def legal(build):
        o = sc.score(build, enemy)
        return {"dps": 0} if "exceeds the Spirit pool" in str(o.reasons) else scored(o)

    def weighted(build, **scenario):
        o = sc.score_uptime(build, enemy, uptime.Scenario(counts=counts, **scenario))
        scored(o)
        return o

    def held(build):
        words = {c["condition"] for c in weighted(build).conditions if c.get("uptime") == 0 and not WORN.match(c["condition"])}
        return {"dps": weighted(build, declared={w: (1.0, "audit") for w in words}).weighted_dps}

    on_kill = tuple((k, "kill", 50, "audit") for k in kinds)
    flask = flasks.Item(next(b["id"] for b in sc.flasks.bases.values() if b.get("life")),
                        (("local_unique_flask_resist_all_elements_%_during_flask_effect", 50),))
    chest = {"slot": "Body Armour", "base_id": next(b for b, r in sc.armour.items() if r["item_class"] == "Body Armour" and r["armour"]), "mods": []}
    capped = tuple({"slot": slot, "base_id": amulet["base_id"], "mods": [
        {"mod_id": m, "values": [sc.gear[m]["stats"][0][1][1]]} for m in ("FireResist8", "ColdResist8", "LightningResist8", "ChaosResist6")]}
        for slot in ("Amulet", "Ring 1", "Ring 2"))
    hits = enemy_of(deployed)
    zombies = minion_score.Scenario("RaiseZombiePlayer", 19, enemy_level=82, conditions=frozenset({minion_mods.PRESENCE, minion_mods.COMPANION_NEAR}))
    brutes = replace(zombies, skill="SummonSkeletalBrutesPlayer")
    dots = dot_taken.Scenario(sources=tuple(dot_taken.Source(k, 50, duration_s=4, every_s=8) for k in dot_taken.AILMENTS))
    cursed = self_curses.Scenario(curses=(("DespairPlayer", 10, None), ("EnfeeblePlayer", 10, None)))
    strike = block.Scenario(hit_kind="strike", active_every=0)
    leech = {"slot": "Ring 1", "base_id": amulet["base_id"], "mods": [{"mod_id": "CorruptionLifeLeech1", "values": [300]}]}
    buckler = {"slot": "Weapon 2", "base_id": next(b for b, r in sc.armour.items() if r["item_class"] == "Buckler"), "mods": []}
    return [("score", sc, lambda b: scored(sc.score(b, enemy)), {}),
            ("score_uptime", sc, lambda b: {"dps": weighted(b).weighted_dps}, {}),
            ("score, body armour", sc, lambda b: scored(sc.score(b, enemy)), {"items": (chest,)}),
            ("score, capped resistances", sc, lambda b: scored(sc.score(b, enemy)), {"items": capped}),
            ("score_uptime, conditions declared", sc, held, {}),
            ("score, conditions declared", sc, declared, {"items": (chest,)}),
            ("score_uptime, charges on kill", sc, lambda b: {"dps": weighted(b, kill_rate=0.1, sources=on_kill).weighted_dps}, {"items": (amulet,)}),
            ("score_uptime, many charges on kill", sc, lambda b: {"dps": weighted(b, kill_rate=5, sources=on_kill).weighted_dps}, {"items": (amulet,)}),
            ("score_elemental", sc, lambda b: scored(sc.score_elemental(b, enemy, elemental.Scenario(enemy_level=82))), {}),
            ("score_stun", sc, lambda b: scored(sc.score_stun(b, enemy, stun.Scenario(enemy_level=82))), {}),
            ("score, four Spirit skills", sc, legal, {"reservations": tuple(spirit.Reserve(s, 1) for s in HERALDS)}),
            ("score_curses", sc, lambda b: scored(sc.score_curses(b, enemy)), {"buffs": (buffs.BuffSkill("DespairPlayer", 20),)}),
            ("score, life flask", sc, lambda b: scored(sc.score(b, enemy)), {"flasks": (flask,), "flask_scenario": flasks.Scenario(kill_rate=1.0)}),
            ("score_dot", sc, lambda b: scored(sc.score_dot(b, enemy, dot_rules.Scenario(enemy_level=82, dot_skills=(("FlameWallPlayer", 20),)))), {}),
            ("score_dot_taken", sc, lambda b: scored(sc.score_dot_taken(b, enemy, dots)), {}),
            ("score_cursed", sc, lambda b: scored(sc.score_cursed(b, enemy, cursed)), {}),
            ("score_block", sc, lambda b: scored(sc.score_block(b, enemy, strike)), {}),
            ("score_block, Parry", sc, lambda b: scored(sc.score_block(b, enemy, block.Scenario(hit_kind="strike"))), {"items": (buckler,)}),
            ("score_minions", sc, lambda b: scored(sc.score_minions(b, enemy, zombies)), {}),
            ("score, leech", sc, lambda b: scored(sc.score(b, enemy)), {"items": (leech,)}),
            ("score_uptime, survival", sc, lambda b: scored(weighted(b)), {}),
            ("score_deployed", deployed, lambda b: scored(deployed.score_deployed(b, hits)), {"totem": True}),
            ("score_minions, skeletons", sc, lambda b: scored(sc.score_minions(b, enemy, brutes)), {}),
            ("score_deployed, 20 hits a second on a totem", deployed, lambda b: scored(deployed.score_deployed(b, hits, Hit(hits_per_second=20))), {"totem": True})]


OUTCOME = re.compile(r"(dps|\w*_dps|damage|ehp|life|energy_shield|armour|evasion|resistances|recovery\..*|survival\..*|without_hits\..*)$")  # a result, not a step on the way


def prove(sc, deployed, units, got):
    """{(mod, stat): [score method, build case, numbers that move]} for units the first build only carries: the first case that moves damage
    or survival, else []."""
    mods, out, (places, _) = {m["id"]: m for m in every_mod(sc)}, {}, cases(sc)
    totems = [(s, {"skill": s, "items": f.get("items", ())}) for s in deployed.deployables["deployers"] if "Totem" in s for _, f in places]
    kinds = methods(sc, deployed)
    for key in units:
        socket, attribute, alone = got[key][0]
        mod = mods[key[0]]
        local = bool({s for s, _ in mod["stats"]} & uj.READ) or mod["radius"] in (1, 2)
        out[key] = []
        every = [(m, p) for m in kinds for p in (totems if m[3].get("totem") else places)]
        first = [(m, (totems if m[3].get("totem") else places)[0]) for m in kinds]  # every method on one build, then all builds
        for (name, scorer, call, extra), (case, fields) in first + every:
            fields = {**extra, **fields, "items": (*fields.get("items", ()), *extra.get("items", ()))}
            fields.pop("totem", None)
            try:
                a, b = with_and_without(scorer, mod, socket, key[1], call, attribute, alone or not local, **fields)
            except Exception as exc:
                a = b = exc
            names = [n for n in moved(a, b) if OUTCOME.match(n)] if isinstance(a, dict) and isinstance(b, dict) else []
            if names:
                out[key] = [name, case, ", ".join(names[:4])]
                break
    return out


def spectrum(sc):
    """The score with 0 to 3 Grand Spectrum jewels of every kind: the count comes from the jewels."""
    from pob2opt.evaluation.client_score import Build
    call, held, out = numbers(sc), sockets(sc)[:3], {}
    for mod in every_mod(sc):
        if any(s == uj.STACKS for s, _ in mod["stats"]):
            one = [call(Build("Witch", 90, "ArcPlayer", 20, rewards="all", nodes=tuple(held), enemy_level=82, jewels=tuple(
                jewel(x, (mod["id"], rolls(sc, mod)), name="Grand Spectrum") for x in held[:n])))[0] for n in range(4)]
            out[mod["id"]] = [{k: r[k] for k in one[0] if one[0][k] != one[3][k]} for r in one]
    return out


GARB = {"slot": "Amulet", "base_id": "Metadata/Items/Amulets/FourAmuletB1a", "corrupted": True,  # the mod of a body armour no low build can wear
        "mods": [{"mod_id": "VerisiumSacrificialGarbImplicitLifePerCorruptedItem1", "values": [1]}]}


def together(sc):
    """{rule: [with the rule, the same number reached another way]}: a jewel under gem levels, ascendancy rules and item properties at once,
    in one build each for a Witch3 and a Warrior1. Both numbers of a rule are equal when it counts once."""
    from pob2opt.evaluation.client_score import Build
    enemy, places = enemy_of(sc), sockets(sc)
    effect, small = (next(g for g in sc.passives if any(s == stat for s, _ in sc.passives[g]["stats"]))
                     for stat in ("phylactery_jewel_socket_effect_+%", "small_passives_effect_+%"))
    places = [p for p in places if p != effect]
    prism = next(m for m in every_mod(sc) if any(s == uj.SKILL for s, _ in m["stats"]))
    skill = lambda level: jewel(places[0], (prism["id"], [rolls(sc, prism)[0], level]), name="Prism of Belief")
    rare = lambda node: {"node": node, "base_id": BASE.replace("Str", "Int"), "rarity": "Magic", "mods": [{"mod_id": "JewelSpellDamage", "values": [8]}]}

    def dps(cls, ascendancy, own, jewels, level=20, items=(GARB,)):
        b = Build(cls, 90, "ArcPlayer", level, rewards="all", nodes=(*own, *places[:3]), jewels=jewels, items=items, ascendancy=ascendancy, enemy_level=82)
        out = sc.score_gems(b, enemy)
        if out.status != "scored":
            raise ValueError(str(out.reasons))
        return [float(out.dps), out.survival["life"]]
    lich, titan = ("Witch", "Witch3", (effect,)), ("Warrior", "Warrior1", (small,))
    both = (skill(3), rare(effect))
    near = [n for n in around(sc, places[1], 1000) if sc.unique_jewels.kinds[n] == "small"][:4]
    lost = {"node": places[1], "base_id": RADIUS_BASES[2], "rarity": "Magic", "mods": [{"mod_id": "JewelRadiusSpellDamage", "values": [2]}]}
    out = {"plain": [dps(*lich, ()), dps(*titan, ())],
           "the jewel's skill levels": [dps(*lich, both), dps(*lich, (both[1],), 23)],
           "the Phylactery's effect": [dps(*lich, both), dps(*lich, (skill(3), rare(places[1]), rare(places[2])))],
           "corrupted items": [[x[1] for x in (dps(*lich, both), dps(*lich, both, items=()))], [x[1] for x in (dps(*lich, ()), dps(*lich, (), items=()))]],
           "a jewel is no small passive": [dps(*titan, (skill(3), rare(places[1]))), dps("Warrior", "Warrior1", (), (skill(3), rare(places[1])))]}
    raw = lambda own: sum(v for g, s, v in sc.raw_stats(Build("Warrior", 90, "ArcPlayer", 20, rewards="all", nodes=(*own, places[1], *near), jewels=(lost,),
                                                              ascendancy="Warrior1", enemy_level=82)) if s == "spell_damage_+%")
    out["small passives with a radius stat"] = [raw((small,)), raw(()) * 3 / 2]
    return out


def check_exe(exe, stats, out=None):
    """The immediate loads of every local stat the rules read: inside the jewel code, elsewhere, or none (then the rule is the stat's
    text). The seed of a timeless jewel has loads outside the jewel code only."""
    import exe_stat_loads as loads
    va, text = loads.text_section(exe.read_bytes())
    index, rows = loads.stat_indices(stats), {}
    for stat in sorted(uj.READ):
        matches, found = loads.scan(va, text, index[stat])
        inside = [r for r in found if RULES[0] <= int(r, 16) < RULES[1]]
        rows[stat] = {"index": index[stat], "jewel code": inside, "elsewhere": len(found) - len(inside), "byte matches": matches}
        print(f"{stat:100} {len(inside)} {len(found) - len(inside)} {matches}")
    if out:
        out.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("--install", "--tools", "--json", "--cache", "--collection", "--exe", "--stats"):
        ap.add_argument(name, type=Path)
    args = ap.parse_args(argv)
    if args.exe:
        return check_exe(args.exe, args.stats, args.json)
    if args.cache and args.cache.exists():
        (sc, deployed), pins = pickle.loads(args.cache.read_bytes())
    else:
        (sc, deployed), pins = build_scorer(args.install.resolve(), args.tools.resolve())
        if args.cache:
            args.cache.write_bytes(pickle.dumps(((sc, deployed), pins)))
    got = reach(sc)
    result = {"pins": pins, "spectrum": spectrum(sc),
              "reached": sum(1 for f, _ in got.values() if f), "not reached": {f"{m} | {s}": what for (m, s), (f, what) in got.items() if not f}}
    print("reached", sum(1 for f, _ in got.values() if f), "of", len(got))
    result["together"] = together(sc)
    lost = [k for k, (a, b) in result["together"].items() if a != b and k != "plain"]
    print("rules that count once together", len(result["together"]) - 1 - len(lost), "not:", lost)
    if args.collection:
        import coverage_map
        units = coverage_map.analyse(json.loads(args.collection.read_text(encoding="utf-8")))["units"]
        units = [u for u in units if (u["group"] == "jewel unique" or u["entity"] in AFFIXES or "unique jewel model" in u["reader"]) and u["status"] in ("modeled", "modeled_declared")]
        gone = [(u["entity"], u["stat"]) for u in units if not got.get((u["entity"], u["stat"]), (None,))[0]]
        found = score_units(sc, [u for u in units if (u["entity"], u["stat"]) not in gone], got)
        second = prove(sc, deployed, [k for k, v in found.items() if v[0] != "number"], got)
        found = {k: second[k] if k in second else ["score", "ArcPlayer, first build", v[1]] for k, v in found.items()}
        gone += [k for k, v in found.items() if not v]
        lost += gone
        result["modeled units"] = {f"{m} | {s}": v for (m, s), v in sorted(found.items())}
        print("modeled units", len(units), Counter(v[0] for v in found.values() if v), "no number moves:", gone)
    if args.json:
        args.json.write_text(json.dumps(result, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8", newline="\n")
    return 1 if lost else 0


if __name__ == "__main__":
    sys.exit(main())
