"""Keystone passives from the client (#258).

Reads client rows only: the keystone nodes of `PassiveSkills` (IsKeystone), whether the default passive tree (the
`Default` passive skill graph) holds them, their stat ids, and the definition each keystone shows in the game
(`KeywordPopups.Definition`, found by the link in the stat's description text, else by the keystone's name, else the
stat's own description). A keystone allocated on the tree, or granted by a worn item or jewel, arrives as a FLAG row
named by its stat id (the stat lexicon's reading of the stat). This module says which of those flags the engine
reads and what each reads.

The rule table below is engine code, keyed by stat id. A modeled or partly modeled keystone lists the client's
definition lines it was written against; a definition that changed is refused as stale. Every other keystone carries the
mechanic the engine lacks. See docs/specs/keystones.md.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..chayula.client import graph, read_tables
from ..domain.identity import content_hash

__all__ = ["COST_FLAGS", "DEFENCE_FLAGS", "HIT_FLAGS", "LEGALITY_FLAGS", "Effects", "KeystoneIndex", "capture", "enable_mana", "load", "read", "table"]

SCHEMA = "catalog.keystones/1"
PREFIX = "passive_keystone_"
NOT_CHARACTER = "not a character passive (atlas, league or map node)"
NOT_ON_TREE = "not on the default passive tree"
NO_DEFINITION = "the client has no definition text for this keystone"

# Engine flags. The hit reads HIT_FLAGS, `combat.defences` reads DEFENCE_FLAGS.
HIT_FLAGS = frozenset({"accuracy_doubled", "never_crit", "damage_75_to_fire", "fire_spell_fire_to_chaos"})
DEFENCE_FLAGS = frozenset({"life_is_1", "chaos_immune", "evasion_to_armour", "no_mana", "no_spirit",
                           "strength_life_halved", "es_to_mana", "damage_from_mana_first", "mana_recovery_halved",
                           "evade_unlucky", "deflect_lucky"})
# The skill cost is paid by the timed replay (`mana_cost_doubled`), the item rules by the legality checks (#276).
COST_FLAGS = frozenset({"mana_cost_doubled"})
# Mind Over Matter (#280) acts only in the opt-in mana model (`enable_mana`); a default index keeps its row unapplied as before.
MANA_FLAGS = frozenset({"damage_from_mana_first", "mana_recovery_halved"})
MANA_OFF = "no damage path from mana before life in survival, no mana recovery model"
LEGALITY_FLAGS = frozenset({"two_handed_in_one_hand", "weapon_requirements_tripled"})

# stat id -> (definition lines, [flag or None per line], {line index: reason a line has no flag}).
# Lines are the client's text with CRLF turned into LF. A keystone whose lines all have flags is modeled.
MODELED = {
    "resolute_technique": (
        ("[Accuracy] Rating is Doubled", "Never deal [Critical|Critical Hits]"),
        ("accuracy_doubled", "never_crit"), {}),
    "keystone_iron_reflexes": (
        ("[StatConversion|Converts] all [Evasion|Evasion Rating] to [Armour].",),
        ("evasion_to_armour",), {}),
    "keystone_avatar_of_fire": (
        ("75% of Damage [Conversion|Converted] to [Fire] Damage", "Deal no Non-[Fire] Damage"),
        ("damage_75_to_fire", "damage_75_to_fire"), {}),
    "keystone_chaos_inoculation": (
        ("Maximum Life is 1", "Immune to [Chaos] Damage and [Bleeding]"),
        ("life_is_1", "chaos_immune"), {1: "no bleed model (the bleed immunity is not read)"}),
    "keystone_fire_spells_become_chaos_spells": (
        ("[Fire] [Spell|Spells] [Conversion|Convert] 100% of Fire Damage to [Chaos|Chaos Damage]",
         "[Chaos|Chaos Damage] from [Fire] [Spell|Spells] [Contributes] to [Flammability] and [Ignite] "
         "[BuffMagnitude|Magnitudes]",
         "[Ignite] inflicted with [Fire] [Spell|Spells] deals [Chaos|Chaos Damage] instead of Fire Damage"),
        ("fire_spell_fire_to_chaos", None, None),
        {1: "no ignite or flammability model", 2: "no ignite or flammability model"}),
    "keystone_blood_magic": (
        ("You have no Mana", "Skill Mana Costs [StatConversion|Converted] to Life Costs"),
        ("no_mana", None), {1: "skill costs are not converted to life costs (no life cost slot)"}),
    "keystone_darkness": (
        ("You have no [Spirit]", "Base Maximum Nightguard is 100", "+10 to Maximum Nightguard per Level",
         "If you would lose [EnergyShield|Energy Shield] or Life from taking Damage, Reserved that much Nightguard "
         "instead if able", "Nightguard [Reservation] lasts for 5 seconds"),
        ("no_spirit", None, None, None, None), {i: "no nightguard model" for i in (1, 2, 3, 4)}),
    "keystone_giants_blood": (
        ("You can wield [Two-Handed] [Axe|Axes], [Mace|Maces] and [Sword|Swords] in one hand",
         "Triple [Attributes|Attribute] requirements of weapons",
         "Inherent Life granted by [Strength] is halved"),
        ("two_handed_in_one_hand", "weapon_requirements_tripled", "strength_life_halved"), {}),
    "keystone_eldritch_battery": (
        ("[StatConversion|Converts] 100% of maximum [EnergyShield|Energy Shield] to maximum Mana",
         "Doubles Mana Costs"),
        ("es_to_mana", "mana_cost_doubled"), {}),
    "keystone_mana_shield": (
        ("All [DamageTypes|Damage] is taken from Mana before Life", "50% less Mana Recovery Rate"),
        ("damage_from_mana_first", "mana_recovery_halved"), {}),
    "keystone_glancing_blows": (
        ("Chance to [Evasion|Evade] is [Unlucky]", "Chance to [Deflect] is [Lucky]"),
        ("evade_unlucky", "deflect_lucky"), {1: "both lines are read only with the opt-in defence stats, together"}),
}
# Read as a whole or not at all: the deflect side needs the opt-in defence stats.
NEEDS_DEFENCE_STATS = {"keystone_glancing_blows": "needs the opt-in defence stats (deflection); the unlucky evade alone is one side of it"}
# stat id -> the mechanic the engine lacks. A keystone on the tree whose stat is in neither table is refused as stale.
REFUSED = {
    "keystone_zealots_oath": "no life regeneration or energy shield recharge model",
    "keystone_crimson_assault": "no bleed or aggravate model",
    "keystone_auto_invocation": "no invocation or trigger model",
    "keystone_dance_with_death": "no parry or heavy stun model",
    "keystone_unwavering_stance": "no stun or sprint model",
    "keystone_add_mana_to_thresholds_instead_of_energy_shield": "no stun or ailment threshold model",
    "keystone_oasis": "no flask or charm model",
    "keystone_charge_cycle": "no charge model",
    "keystone_emergency_aid": "no companion or flask model",
    "keystone_vaal_pact": "no life leech or life recovery model",
    "keystone_eternal_youth": "no life recharge or flask model",
    "keystone_trarthan_rebellion_technique": "no grenade skill or mana flask model",
    "keystone_conduit": "no charge or ally model",
    "keystone_heartstopper": "no damage over time taken model",
    "keystone_druidic_rage": "no rage model",
    "minions_get_amulet_stats_instead_of_you": "no minion model: the amulet bonuses would move to minions",
    "keystone_2_companions": "no companion or reservation efficiency model",
    "keystone_ancestral_bond": "no totem model",
    "keystone_elemental_equilibrium": "no elemental infusion remnant model",
    "keystone_hex_master": "no curse model",
    "keystone_wildsurge_incantation": "no score reads a skill's duration: the 50% more damage would count without the 75% less duration",
    "keystone_alternate_es_recovery": "no recoup, recharge or energy shield recovery model",
    "keystone_pain_attunement": "no low life or recently hit state, incoming crit bonus is not read from the character",
    "keystone_arcane_archery": "weapon pairing and wand bonus rules are not modeled",
    "keystone_bulwark": "no dodge roll model",
    "keystone_withering_disintegration": "no damage over time or enemy debuff model",
    "keystone_lord_of_the_wilds": "no sceptre pairing or reservation efficiency model",
    "convert_all_life_leech_to_energy_shield_leech": "unused node, no leech model",
    "keystone_hollow_palm_technique": "no unarmed or quarterstaff replacement attack model",
}
FLAG_NAMES = HIT_FLAGS | DEFENCE_FLAGS | COST_FLAGS | LEGALITY_FLAGS


def _lines(text):
    return tuple(text.replace("\r\n", "\n").split("\n"))


def _link(text):
    m = re.match(r"\[([^|\]]+)", text or "")
    return m.group(1) if m else None


def _definition(node, popups, by_term, text):
    """(popup id or None, definition text or None): link of the stat text, else the name, else the stat's own text."""
    own = text.get(node["stats"][0][0]) if node["stats"] else None
    shown = own["variants"][0]["text"] if own and own.get("variants") else None
    link = _link(shown)
    if link in popups:
        return link, popups[link]["Definition"]
    term = by_term.get(node["name"].casefold())
    if term is not None:
        return term["Id"], term["Definition"]
    if shown and not shown.startswith("["):
        return None, shown
    return None, None


def capture(install, tools):
    """The snapshot: every keystone node of the client with its stats, tree membership and definition."""
    import base64
    from . import client_stats
    build, versions, digest, raw = read_tables(install, tools, keystones=True)
    t = raw["tables"]
    _, active, _ = graph(base64.b64decode(raw["psg"], validate=True))
    data = client_stats.project(raw)
    popups = {r["Id"]: r for r in t["KeywordPopups"]}
    by_term = {r["Term"].casefold(): r for r in t["KeywordPopups"]}
    nodes = []
    for i, row in enumerate(t["PassiveSkills"]):
        if not row["IsKeystone"]:
            continue
        refs = row["Stats"] or []
        stats = [[t["Stats"][ref]["Id"], row[f"Stat{k}Value"]] for k, ref in enumerate(refs, 1)]
        node = {"graph_id": row["PassiveSkillGraphId"], "id": row["Id"], "name": row["Name"], "stats": stats,
                "on_tree": row["PassiveSkillGraphId"] in active}
        popup, definition = _definition(node, popups, by_term, data["text"])
        node["popup"], node["definition"] = popup, definition
        nodes.append(node)
    nodes.sort(key=lambda n: n["graph_id"])
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            "nodes": nodes}


@dataclass(frozen=True)
class Rule:
    """One keystone's reading: status is modeled, partial or refused."""
    stat: str
    name: str
    graph_id: int
    status: str
    flags: tuple
    reason: str       # why refused, or the unmodeled lines of a partial keystone
    lines: tuple


class KeystoneIndex(dict):
    """{stat id: Rule} for the keystone stats of the default tree, plus `nodes` ({graph id: node}) and `source`."""

    nodes: dict
    source: dict
    hash: str


def status_of(node):
    """(status, flags, reason, lines) of one keystone node by the rule tables."""
    stat = node["stats"][0][0] if node["stats"] else ""
    if not node["id"].startswith(PREFIX) and stat not in MODELED and stat not in REFUSED:
        return "refused", (), NOT_CHARACTER, ()
    if not node["on_tree"]:
        return "refused", (), NOT_ON_TREE + ("; " + REFUSED[stat] if stat in REFUSED else ""), ()
    if stat in MODELED:
        want, flags, why = MODELED[stat]
        have = _lines(node["definition"]) if node["definition"] else None
        if have != want:
            raise ValueError(f"stale keystone rule for {stat}: the client definition changed")
        used = tuple(dict.fromkeys(f for f in flags if f))
        missing = "; ".join(sorted(set(why.values()))) if why else ""
        return ("partial" if missing else "modeled"), used, missing, want
    if stat in REFUSED:
        return "refused", (), REFUSED[stat], ()
    raise ValueError(f"stale keystone rules: {node['id']} ({stat}) has no rule")


def load(snapshot, digest):
    """Validate a captured snapshot and return its KeystoneIndex. A changed or hand-edited snapshot is refused as stale, and
    so is a snapshot whose keystone definitions differ from the rules."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or not isinstance(snapshot.get("nodes"), list)
            or not isinstance(snapshot.get("sources"), dict) or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale keystones snapshot")
    index = KeystoneIndex()
    index.nodes, index.source, index.hash = {}, snapshot["sources"], digest
    for n in snapshot["nodes"]:
        if (not isinstance(n, dict) or type(n.get("graph_id")) is not int or not isinstance(n.get("stats"), list)
                or n["graph_id"] in index.nodes):
            raise ValueError("invalid keystones snapshot: malformed or repeated node")
        index.nodes[n["graph_id"]] = n
        status, flags, reason, lines = status_of(n)
        if n["on_tree"] and n["stats"]:
            stat = n["stats"][0][0]
            if stat in index:
                raise ValueError(f"keystone stat {stat} on two nodes")
            if set(flags) & MANA_FLAGS:
                status, flags, reason = "refused", (), MANA_OFF
            index[stat] = Rule(stat, n["name"], n["graph_id"], status, flags, reason, lines)
    for stat in list(MODELED) + list(REFUSED):
        if stat not in index and not any(stat == (n["stats"][0][0] if n["stats"] else "") for n in index.nodes.values()):
            raise ValueError(f"stale keystone rules: {stat} is no keystone of the snapshot")
    return index


def enable_mana(index):
    """A copy of `index` whose Mind Over Matter rule carries its flags (the opt-in mana model)."""
    out = KeystoneIndex(index)
    out.nodes, out.source, out.hash = index.nodes, index.source, index.hash
    for stat, rule in index.items():
        status, flags, reason, lines = status_of(index.nodes[rule.graph_id])
        if set(flags) & MANA_FLAGS:
            out[stat] = Rule(stat, rule.name, rule.graph_id, status, flags, reason, lines)
    return out


def check_pairing(index, passive_index, passive_sources=None):
    """Refuse a keystones snapshot of another Steam build than the passives snapshot, or with nodes it does not list."""
    if passive_sources is not None and passive_sources.get("steam_build") != index.source["steam_build"]:
        raise ValueError("stale keystones snapshot: another Steam build than the passives snapshot")
    missing = sorted(g for g in index.nodes if g not in passive_index)
    if missing:
        raise ValueError(f"stale keystones snapshot: nodes {missing[:3]} are not passive nodes of the passives snapshot")


@dataclass
class Effects:
    """What the keystone flags of one build say. `flags` are the engine flags set, `rows` the modifier rows with the
    consumed keystone rows removed (a refused or consumer-less keystone row stays and carries its reason), `consumed`
    the keystone rows the hit or the defences read, `partial` the keystones with unmodeled lines."""
    flags: frozenset = frozenset()
    rows: list = field(default_factory=list)
    keystone_rows: list = field(default_factory=list)   # [(row, Rule)]
    partial: list = field(default_factory=list)         # [(source, (stat,))]

    def applied(self, flags):
        """The keystone rows whose rule sets a flag of `flags`, as (source, name, kind, value) entries."""
        return [(r["source"], r["name"], r["kind"], r["value"]) for r, rule in self.keystone_rows
                if set(rule.flags) & flags]


def read(index, rows, defence_stats=False):
    """Effects of a build's modifier rows: the FLAG rows named by a keystone stat of the tree. Without such a row the
    result carries the same rows and no flag. defence_stats: the opt-in defence stats are read; without them a keystone whose benefit
    needs them (`NEEDS_DEFENCE_STATS`) stays unapplied as a whole, so its drawback is not scored alone."""
    out, flags, partial, found = [], set(), [], []
    for r in rows:
        rule = index.get(r["name"]) if r["kind"] == "FLAG" and not r.get("requires") else None
        if rule is None:
            out.append(r)
            continue
        found.append((r, rule))
        if rule.stat in NEEDS_DEFENCE_STATS and not defence_stats:
            out.append({**r, "unapplied": f"keystone {rule.name}: {NEEDS_DEFENCE_STATS[rule.stat]}"})
        elif rule.flags:
            flags |= set(rule.flags)
            if rule.status == "partial":
                partial.append((r["source"], (rule.stat,)))
        else:
            out.append({**r, "unapplied": f"keystone {rule.name}: {rule.reason}"})
    return Effects(frozenset(flags), out, found, partial)


def table(index):
    """Rows of the keystone table: (graph id, id, name, stat, status, flags, missing mechanic), tree keystones first."""
    rows = []
    order = lambda kv: (not kv[1]["on_tree"], not kv[1]["id"].startswith(PREFIX), kv[1]["name"], kv[0])
    for g, n in sorted(index.nodes.items(), key=order):
        status, flags, reason, _ = status_of(n)
        rows.append((g, n["id"], n["name"], n["stats"][0][0] if n["stats"] else "", status, flags, reason))
    return rows
