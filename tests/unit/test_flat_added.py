"""Flat added damage in the whole build score and in the coverage map (#402). The numbers are worked out by hand from the client's
rule: added damage joins the base of its type before the skill multiplier (0x2674a50, 0x266f3e0, 0x266af80; used in 0x2690c10, 0x267fd50)."""
import hashlib
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import coverage_map as cm  # noqa: E402
import test_client_score as tcs  # noqa: E402
from hit4_fixtures import wear  # noqa: E402

from pob2opt.catalog import client_stats as C  # noqa: E402
from pob2opt.combat import modifiers  # noqa: E402

ROW = {"IsLocal": False, "IsWeaponLocal": False, "Semantic": 3}


def result(name, tags=(), requires=()):
    return C._result([C._template(name, "BASE", tags)], requires)


def scorer(tags, requires=(), typ="Fire", values=(4, 8)):
    """The bow scorer of test_client_score with a ring mod "Flat" that adds `values` of one type."""
    s = tcs.scorer(threshold=F(0))
    stats = ["flat_min", "flat_max"]
    s.gear["Flat"] = {"id": "Flat", "level": 1, "granted": False, "stats": [[x, [v, v]] for x, v in zip(stats, values)]}
    s.gear.derived.update({x: result(typ + end, tags, requires) for x, end in zip(stats, ("Min", "Max"))})
    return s


def damage(s, flat=True, **kw):
    items = (wear("Weapon 1", "bow1"),) + ((wear("Ring 1", "r", ("Flat", [4, 8])),) if flat else ())
    got = s.score(tcs.build(items=items, **kw), tcs.bare())
    assert got.status == "scored", got.reasons
    return got


# The bow deals 10 to 20, the skill has a multiplier of 150%, the crit chance is 5% with a bonus of 100% and nothing is mitigated:
# (10 + 20) / 2 x 1.5 x 1.05 = 23.625. With 4 to 8 added: (14 + 28) / 2 x 1.5 x 1.05 = 33.075.
BARE, ADDED = F(23625, 1000), F(33075, 1000)


@pytest.mark.parametrize("typ", ("Physical", "Fire", "Cold", "Lightning", "Chaos"))
@pytest.mark.parametrize("tags", (("Attack",), ()))
def test_attack_and_global_added_damage_of_every_type_joins_the_base(typ, tags):
    s = scorer(tags, typ=typ)
    assert damage(s, flat=False).damage == BARE
    got = damage(s)
    assert got.damage == ADDED and got.dps == ADDED * got.rate
    assert {a[1] for a in got.applied} >= {typ + "Min", typ + "Max"}


def test_increased_damage_scales_the_added_part_too():
    # 30% increased damage: 33.075 x 1.3
    assert damage(scorer(("Attack",)), nodes=(1,)).damage == ADDED * F(13, 10)


def test_each_end_counts_by_itself():
    s = scorer(("Attack",))
    s.gear.derived["flat_min"] = result("Life")  # only the maximum adds: (10 + 28) / 2 x 1.5 x 1.05
    assert damage(s).damage == F(38, 2) * F(3, 2) * F(105, 100)


def test_a_spell_stat_leaves_an_attack_alone():
    got = damage(scorer(("Spell",)))
    assert got.damage == BARE and {u[1] for u in got.unapplied} >= {"FireMin", "FireMax"}


def test_a_condition_and_a_count_gate_the_added_damage():
    s = scorer((), ("while tested",))
    assert damage(s).damage == BARE
    assert damage(s, conditions=frozenset({"while tested"})).damage == ADDED
    s = scorer((), ("per Frenzy Charge",))
    assert damage(s).damage == BARE
    # three charges: 12 to 24 added, (22 + 44) / 2 x 1.5 x 1.05
    assert damage(s, counts={"per Frenzy Charge": 3}).damage == F(66, 2) * F(3, 2) * F(105, 100)


def test_more_flat_damage_never_lowers_the_score():
    dps = []
    for n in range(0, 60, 7):
        s = scorer(("Attack",), values=(n, 2 * n))
        items = (wear("Weapon 1", "bow1"), wear("Ring 1", "r", ("Flat", [n, 2 * n])))
        dps.append(s.score(tcs.build(items=items), tcs.bare()).dps)
    assert dps == sorted(set(dps))


# ---------------------------------------------------------------- the opt-in lexicon rows

def test_rows_can_be_keyed_by_a_hash_of_the_client_text(monkeypatch):
    lex, stat = C.lexicon(2), "made_up_stat"
    rule = {"sha256": hashlib.sha256(b"one {0}\ntwo {1}").hexdigest(), "rows": [["ColdMin", "BASE", ["Spell"]]]}
    monkeypatch.setitem(lex["stat_rows"], stat, rule)
    entry = {"stats": [stat, "other"], "variants": [{"text": t, "conds": [[None, None, None]] * 2, "modes": [], "handlers": {}}
                                                    for t in ("one {0}", "two {1}")]}
    assert [t["name"] for t in C.derive(stat, ROW, entry, lex)["templates"]] == ["ColdMin"]
    entry["variants"][1]["text"] = "two {1} more"
    assert C.derive(stat, ROW, entry, lex)["templates"] is None


@pytest.mark.parametrize("version", (2, 4))
def test_cold_damage_to_spells_and_attacks_applies_to_both(version):
    """The client adds it in the attack total (0x2676650) and in the spell total (0x2670a10); the default lexicon reads it as a condition."""
    given = C.lexicon(version)["stat_rows"]
    assert "stat_rows" not in C.lexicon(1)
    rows = []
    for end in ("minimum", "maximum"):
        g = given[f"spell_and_attack_{end}_added_cold_damage"]
        rows += C.rows("x", 5, "item:Ring 1:m", C._result([C._template(n, k, t) for n, k, t in g["rows"]], g.get("requires", ())))
    for tags, attack in (({"Hit", "Attack"}, True), ({"Hit", "Spell"}, False)):
        b = modifiers.bucket(rows, tags, attack, weapon_flags=frozenset())
        assert b.flat == {"cold": [5, 5]}  # once, not twice
    per_charge = given["spell_minimum_added_cold_damage_per_power_charge"]
    assert per_charge["rows"] == [["ColdMin", "BASE", ["Spell"]]] and per_charge["requires"] == ["per Power Charge"]


# ---------------------------------------------------------------- the coverage map

@pytest.mark.parametrize("requires, status", (((), "modeled"), (("per Frenzy Charge",), "modeled"), (("while levitating",), "conditional")))
def test_the_map_counts_flat_rows_the_hit_reads(monkeypatch, requires, status):
    monkeypatch.setattr(C, "derive", lambda *a, **k: result("FireMin", ("Attack",), requires))
    assert cm.classify_derived("x", {}, {}, None)[0] == status


def test_the_map_keeps_other_rows_without_a_consumer_missing(monkeypatch):
    for name in ("ThornsFireMin", "IgniteMagnitude"):
        monkeypatch.setattr(C, "derive", lambda *a, _n=name, **k: result(_n))
        assert cm.classify_derived("x", {}, {}, None) == ("missing", "", f"no consumer for {name}")


def test_flat_damage_on_a_unique_jewel_counts_like_on_an_item(monkeypatch):
    monkeypatch.setattr(C, "derive", lambda *a, **k: result("FireMin", ("Attack",)))
    from test_coverage_map import collection
    data, stat = collection(), "attack_minimum_added_fire_damage"
    data["mods"] = [{"id": k, "domain": d, "kind": "unique", "stats": [stat], "granted": False} for k, d in (("J", "jewel"), ("I", "item"))]
    data["stats"][stat] = {"row": {"Id": stat, **ROW, "Semantic": 1}, "entry": None}
    got = {u["entity"]: u["status"] for u in cm.analyse(data)["units"] if u["stat"] == stat}
    assert got == {"J": "modeled", "I": "modeled"}  # the unique jewel model puts it on the socket (#380)
