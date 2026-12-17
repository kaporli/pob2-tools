"""Unit tests for pob2opt.chayula.inventory (#153).

Run from the repository root:  python -m pytest tests/unit/test_chayula_inventory.py -q

All data is synthetic and generated here. No real listings, no named winners.
Hand-built fixtures state their expected values inline. The randomized tests
compare the module against an independent brute-force oracle written below,
and settle() against exhaustive enumeration of pick vectors.
Tests named test_regression_* are regressions for defects found while reading the
module.
"""

import copy
import hashlib
import itertools
import json
import os
import random
from collections import Counter, defaultdict
from decimal import Decimal

import pytest

from pob2opt.chayula import inventory

LEAGUE = "Dawn"
SLOTS = ("weapon", "ring", "amulet")
STAMP = "2026-12-01T12:00:00Z"
BUDGET = {"div": "5", "ex": "2.5"}
STAGES = ("ingested", "league", "identity", "rolls", "level", "price",
          "availability", "slot", "budget", "sample")
ORDER = ("league", "identity", "rolls", "level", "price", "availability",
         "slot", "budget")
try:
    FIVE = int(os.environ.get("CHAYULA_TEST_BUDGET", "5"))
except ValueError:
    FIVE = 5


# ------------------------------------------------------------- fixtures ===

def life(value=50):
    return {"text": "+# to maximum Life", "values": [value]}


def div(amount):
    return {"amount": amount, "currency": "div"}


def ex(amount):
    return {"amount": amount, "currency": "ex"}


def make(source, ident, /, slot="ring", *, price=None, drop=(), **kw):
    raw = {"kind": "item", "source": source, "slot": slot, "rarity": "magic",
           "base": "Synthetic Ring", "level": 31, "mods": [life()],
           "quantity": 1}
    if source == "owned":
        raw.update(physical_id=ident, origin="owned_character")
    else:
        raw.update(listing_id=ident, price=div(1))
    if price is not None:
        raw["price"] = price
    raw.update(kw)
    for key in drop:
        raw.pop(key, None)
    return raw


def snap_dict(entries, /, **meta):
    data = {"schema": "chayula.inventory/1", "league": LEAGUE, "realm": "poe2", "captured_at": STAMP,
            "synthetic": False, "approved_source": True,
            "source_label": "synthetic unit fixture",
            "entries": copy.deepcopy(list(entries))}
    data.update(meta)
    return data


def build(entries, *, league=LEAGUE, declared=SLOTS, meta=None, **kw):
    if isinstance(entries, inventory.Snapshot):
        snapshot = entries
    else:
        snapshot = inventory.load_snapshot(snap_dict(entries, **(meta or {})))
    return inventory.build_inventory(snapshot, league=league,
                                     declared_slots=declared, **kw)


def ids(inv):
    return {e.entry_id for e in inv.entries()}


def omitted(inv):
    return Counter((o.entry_id, o.slot, o.stage, o.reason)
                   for o in inv.omissions)


BAD_PRICES = [
    [div(1), div(2)],
    [div(1), ex(1)],
    [],
    {"amount": "NaN", "currency": "div"},
    {"amount": -1, "currency": "div"},
    {"amount": 1, "currency": ""},
    {"amount": True, "currency": "div"},
    {"amount": "abc", "currency": "div"},
    {"currency": "div"},
    "5 div",
]
BAD_MODS = [
    [{"text": "+# to Life"}],
    [{"text": "+# to Life", "values": []}],
    [{"text": "# to #", "values": [1]}],
    [{"text": "+# to Life", "values": [1, 2]}],
    [{"text": "+# to Life", "values": [None]}],
    [{"text": "+# to Life", "values": ["x"]}],
    [{"values": [1]}],
    ["not a mod"],
]


def counts_fixture():
    r2 = make("listing", "r2", price=div(3), mods=[life(2)])
    return [
        make("owned", "r1"),
        r2,
        make("listing", "r3", league="Old", mods=[life(3)]),
        make("listing", "r4", price=[div(1), div(2)], mods=[life(4)]),
        make("listing", "r5", price=div(9), mods=[life(5)]),
        copy.deepcopy(r2),
        make("listing", "w1", slot="weapon", mods=[life(6)]),
        make("owned", "w2", slot="weapon", drop=("level",)),
        make("listing", "b1", slot="belt", mods=[life(7)]),
    ]


# ------------------------------------------------------------- snapshot ===

def test_stage_and_kind_names_are_stable():
    assert inventory.STAGES == STAGES
    assert set(inventory.KINDS) == {"item", "gem", "socket"}


def test_hash_covers_exact_input():
    text = json.dumps(snap_dict([make("owned", "o1")]))
    snapshot = inventory.load_snapshot(text)
    assert snapshot.sha256 == hashlib.sha256(text.encode()).hexdigest()
    assert inventory.load_snapshot(text.encode()).sha256 == snapshot.sha256
    assert inventory.load_snapshot(text + " ").sha256 != snapshot.sha256


def test_expected_hash_is_enforced():
    text = json.dumps(snap_dict([make("owned", "o1")]))
    digest = hashlib.sha256(text.encode()).hexdigest()
    assert inventory.load_snapshot(
        text, expected_sha256=digest.upper()).sha256 == digest
    with pytest.raises(ValueError):
        inventory.load_snapshot(text, expected_sha256="0" * 64)


def test_mapping_hash_ignores_key_order():
    data = snap_dict([make("owned", "o1")])
    flipped = dict(reversed(list(data.items())))
    assert (inventory.load_snapshot(data).sha256
            == inventory.load_snapshot(flipped).sha256)


@pytest.mark.parametrize("key", ["league", "captured_at", "entries"])
def test_required_snapshot_fields(key):
    data = snap_dict([make("owned", "o1")])
    del data[key]
    with pytest.raises(ValueError):
        inventory.load_snapshot(data)


@pytest.mark.parametrize("patch", [
    {"captured_at": "yesterday"}, {"entries": "abc"}, {"entries": [1]}])
def test_malformed_snapshot_fields_raise(patch):
    with pytest.raises(ValueError):
        inventory.load_snapshot(snap_dict([make("owned", "o1")], **patch))


def test_timestamp_with_offset_is_accepted():
    data = snap_dict([make("owned", "o1")], captured_at="2026-12-01T12:00:00+00:00")
    assert inventory.load_snapshot(data).captured_at == "2026-12-01T12:00:00+00:00"


def test_snapshot_is_immutable_and_isolated_from_the_source():
    data = snap_dict([make("owned", "o1")])
    snapshot = inventory.load_snapshot(data)
    with pytest.raises(AttributeError):
        snapshot.league = "x"
    assert isinstance(snapshot.entries, tuple)
    assert all(isinstance(e, str) for e in snapshot.entries)
    data["entries"][0]["physical_id"] = "changed"
    data["entries"].append(make("owned", "o2"))
    assert ids(build(snapshot)) == {"o1"}


def test_inventory_carries_snapshot_identity():
    snapshot = inventory.load_snapshot(snap_dict([make("owned", "o1")]))
    inv = build(snapshot)
    assert inv.snapshot_sha256 == snapshot.sha256
    assert inv.captured_at == STAMP
    assert inv.league == LEAGUE
    assert inv.synthetic is False


# ------------------------------------------------------- budget and spend ===

def test_zero_spend_budget():
    inv = build([make("owned", "o1"),
                 make("listing", "free", price=div(0), mods=[life(2)]),
                 make("listing", "paid", price=div("0.01"), mods=[life(3)])],
                budget={"div": 0})
    assert ids(inv) == {"o1", "free"}
    assert ("paid", "ring", "budget", "over_budget_single_item") in omitted(inv)
    ledger = inventory.settle(inv, {"o1": 1, "free": 1}, {"div": 0})
    assert ledger.ok
    assert ledger.spend.get("div", Decimal(0)) == 0
    assert ledger.remaining_budget["div"] == 0
    idle = inventory.settle(inv, {}, {"div": 0})
    assert idle.ok and idle.remaining_budget["div"] == 0


@pytest.mark.parametrize("n", sorted({FIVE, 1, 12}))
def test_spend_exactly_budget_is_allowed_and_one_unit_more_is_not(n):
    entries = [make("listing", "l%d" % i, mods=[life(i)], price=div(1))
               for i in range(n + 1)]
    inv = build(entries, budget={"div": n})
    assert len(inv.entries()) == n + 1
    ok = inventory.settle(inv, {"l%d" % i: 1 for i in range(n)}, {"div": n})
    assert ok.ok and ok.violations == ()
    assert ok.spend["div"] == n and ok.remaining_budget["div"] == 0
    over = inventory.settle(inv, {"l%d" % i: 1 for i in range(n + 1)}, {"div": n})
    assert not over.ok
    assert over.violations == ("over_budget:div",)
    assert over.spend["div"] == n + 1


@pytest.mark.parametrize("n", sorted({FIVE, 1, 12}))
def test_single_item_at_budget_is_kept_and_a_cent_over_is_omitted(n):
    inv = build([make("listing", "edge", price=div(n), mods=[life(1)]),
                 make("listing", "over", price=div(str(Decimal(n) + Decimal("0.01"))),
                      mods=[life(2)])],
                budget={"div": n})
    assert ids(inv) == {"edge"}
    assert ("over", "ring", "budget", "over_budget_single_item") in omitted(inv)


def test_price_currency_without_budget_is_omitted():
    inv = build([make("listing", "chaos", price={"amount": 1, "currency": "chaos"}),
                 make("owned", "o1", mods=[life(9)])], budget={"div": 5})
    assert ids(inv) == {"o1"}
    assert ("chaos", "ring", "budget", "no_budget_currency") in omitted(inv)


def test_no_budget_means_no_price_filter():
    inv = build([make("listing", "dear", price=div(10 ** 6))])
    assert ids(inv) == {"dear"}


def test_decimal_exactness_text_and_mapping():
    entries = [make("listing", "a", price=div(0.1), mods=[life(1)]),
               make("listing", "b", price=div(0.2), mods=[life(2)])]
    sources = [json.dumps(snap_dict(entries)), snap_dict(entries)]
    for source in sources:
        inv = build(inventory.load_snapshot(source))
        ledger = inventory.settle(inv, {"a": 1, "b": 1}, {"div": "0.3"})
        assert ledger.ok
        assert ledger.spend["div"] == Decimal("0.3")
        assert ledger.remaining_budget["div"] == 0


def test_gem_and_socket_upgrades_are_priced_separately():
    inv = build([
        make("owned", "o1"),
        make("listing", "gem1", kind="gem", base="Synthetic Gem",
             rarity="normal", level=21, mods=[], price=div(4)),
        make("listing", "sock1", kind="socket", base="Synthetic Socket",
             rarity="normal", level=0, mods=[], price=ex(2)),
    ], budget={"div": 5, "ex": 2})
    assert {e.kind for e in inv.entries()} == {"item", "gem", "socket"}
    ledger = inventory.settle(inv, {"gem1": 1, "sock1": 1}, {"div": 5, "ex": 2})
    assert ledger.ok
    assert ledger.spend == {"div": Decimal(4), "ex": Decimal(2)}
    assert ledger.remaining_budget == {"div": Decimal(1), "ex": Decimal(0)}


# -------------------------------------------------- identity and duplicates ===

@pytest.mark.parametrize("source", ["owned", "listing"])
def test_duplicate_physical_listing_is_dropped_once_without_inflating_stock(source):
    first = make(source, "dup", quantity=3)
    inv = build([first, copy.deepcopy(first), make("owned", "o1", mods=[life(9)])])
    assert [e.entry_id for e in inv.entries()].count("dup") == 1
    assert inv.stock["dup"] == 3
    assert inventory.Omission("dup", "ring", "identity",
                              "duplicate_physical_listing") in inv.omissions


def test_conflicting_records_for_one_listing_drop_both():
    inv = build([make("listing", "c1", price=div(2)),
                 make("listing", "c1", price=div(3))])
    assert "c1" not in ids(inv)
    assert [o.reason for o in inv.omissions if o.entry_id == "c1"] == [
        "conflicting_identity"] * 2


def test_two_legitimate_identical_items_are_both_kept():
    inv = build([make("listing", "b1", price=div(2)),
                 make("listing", "b2", price=div(2))])
    assert ids(inv) == {"b1", "b2"}
    assert inv.duplicate_identical_items == 1
    ledger = inventory.settle(inv, {"b1": 1, "b2": 1}, {"div": 4})
    assert ledger.ok and ledger.spend["div"] == 4
    assert ledger.stock_after == {"b1": 0, "b2": 0}


def test_identical_owned_items_with_distinct_physical_ids_are_kept():
    inv = build([make("owned", "a1"), make("owned", "a2")])
    assert ids(inv) == {"a1", "a2"}
    assert inv.stock == {"a1": 1, "a2": 1}


def test_items_differing_in_one_roll_are_not_identical():
    inv = build([make("listing", "x1", mods=[life(50)]),
                 make("listing", "x2", mods=[life(51)])])
    assert inv.duplicate_identical_items == 0


def test_numerically_equal_rolls_are_identical():
    inv = build([make("listing", "x1", mods=[life(50)]),
                 make("listing", "x2", mods=[life(50.0)])])
    assert inv.duplicate_identical_items == 1


def test_unacquirable_and_unproven_entries_never_enter_the_pool():
    entries = [
        make("listing", "hist", source="example"),
        make("listing", "nosrc", drop=("source",)),
        make("owned", "unproven", drop=("origin",)),
        make("owned", "guide", origin="build_guide"),
        make("listing", "weird", kind="widget"),
        make("owned", "good", mods=[life(7)]),
    ]
    inv = build(entries)
    assert ids(inv) == {"good"}
    assert all(e.owned for e in inv.entries())
    got = {o.entry_id: (o.stage, o.reason) for o in inv.omissions}
    assert got == {
        "hist": ("identity", "unacquirable_source"),
        "nosrc": ("identity", "unacquirable_source"),
        "unproven": ("identity", "ownership_not_proven"),
        "guide": ("identity", "ownership_not_proven"),
        "weird": ("identity", "unknown_kind"),
    }


def test_historical_example_gear_alone_yields_nothing_owned():
    inv = build([make("listing", "h%d" % i, source="example", mods=[life(i)])
                 for i in range(3)])
    assert inv.entries() == []
    assert inv.priced_run_blocked


def test_missing_identity_is_omitted():
    inv = build([make("owned", "x", drop=("physical_id",)),
                 make("owned", "y", mods=[life(2)])])
    assert ids(inv) == {"y"}
    assert [o.reason for o in inv.omissions] == ["missing_identity"]


# --------------------------------------------------- league and field checks ===

def test_wrong_league_entry_is_omitted_and_matching_league_is_kept():
    inv = build([make("owned", "o1"),
                 make("listing", "old", league="Old", mods=[life(2)]),
                 make("listing", "same", league=LEAGUE, mods=[life(3)])])
    assert ids(inv) == {"o1", "same"}
    assert omitted(inv) == Counter({("old", "ring", "league", "wrong_league"): 1})


def test_snapshot_of_another_league_is_fully_omitted_and_blocked():
    inv = build([make("owned", "o1"), make("listing", "l1", mods=[life(2)])],
                league="Old")
    assert inv.entries() == []
    assert {o.reason for o in inv.omissions} == {"wrong_league"}
    assert len(inv.omissions) == 2
    assert inv.priced_run_blocked


@pytest.mark.parametrize("bad", BAD_PRICES)
def test_ambiguous_or_invalid_price_is_omitted(bad):
    inv = build([make("listing", "p1", price=bad), make("owned", "o1", mods=[life(2)])])
    assert ids(inv) == {"o1"}
    assert ("p1", "ring", "price", "ambiguous_price") in omitted(inv)


def test_listing_without_price_is_omitted():
    inv = build([make("listing", "p1", drop=("price",))])
    assert inv.entries() == []
    assert ("p1", "ring", "price", "ambiguous_price") in omitted(inv)


def test_repeated_identical_price_options_are_one_price():
    inv = build([make("listing", "p1", price=[div(2), div("2.0"), div(2)])])
    (entry,) = inv.entries()
    assert entry.price == Decimal(2) and entry.currency == "div"


def test_currency_whitespace_is_stripped():
    inv = build([make("listing", "p1", price={"amount": 2.5, "currency": " div "})],
                budget={"div": 3})
    (entry,) = inv.entries()
    assert entry.currency == "div" and entry.price == Decimal("2.5")


@pytest.mark.parametrize("mods", BAD_MODS)
def test_incomplete_rolls_are_omitted(mods):
    inv = build([make("listing", "m1", mods=mods), make("owned", "o1", mods=[life(2)])])
    assert ids(inv) == {"o1"}
    assert ("m1", "ring", "rolls", "incomplete_rolls") in omitted(inv)


def test_multi_roll_mod_is_kept_with_exact_values():
    mod = {"text": "Adds # to # Damage", "values": [1, 5]}
    (entry,) = build([make("owned", "o1", mods=[mod])]).entries()
    assert entry.mods == (("Adds # to # Damage", (Decimal(1), Decimal(5))),)


@pytest.mark.parametrize("kw", [{"drop": ("level",)}, {"level": -1}, {"level": True}])
def test_missing_or_invalid_level_is_omitted(kw):
    inv = build([make("listing", "v1", **kw)])
    assert omitted(inv) == Counter({("v1", "ring", "level", "missing_level"): 1})


@pytest.mark.parametrize("kw,reason", [
    ({"quantity": 0}, "unavailable"), ({"available": False}, "unavailable"),
    ({"quantity": -1}, "bad_quantity"), ({"quantity": "2"}, "bad_quantity"),
    ({"quantity": True}, "bad_quantity")])
def test_unavailable_entries_are_omitted(kw, reason):
    inv = build([make("listing", "q1", **kw)])
    assert omitted(inv) == Counter({("q1", "ring", "availability", reason): 1})


def test_undeclared_slot_is_omitted_and_pool_has_declared_slots_only():
    inv = build([make("listing", "s1", slot="belt"), make("owned", "o1", mods=[life(2)])])
    assert set(inv.pool) == set(SLOTS)
    assert ids(inv) == {"o1"}
    assert ("s1", "belt", "slot", "undeclared_slot") in omitted(inv)


def test_entry_failing_several_checks_is_omitted_once_at_the_first_stage():
    inv = build([make("listing", "multi", league="Old", slot="belt",
                      price=[div(1), div(2)], drop=("level",))])
    assert [(o.stage, o.reason) for o in inv.omissions] == [("league", "wrong_league")]


def test_high_attribute_demand_is_kept_for_repair():
    inv = build([make("listing", "heavy",
                      requirements={"str": 9999, "int": 0, "dex": 250})],
                budget={"div": 5})
    (entry,) = inv.entries()
    assert entry.requirements == (("dex", 250), ("int", 0), ("str", 9999))


# ---------------------------------------------------------------- enablers ===

def test_rare_and_unique_items_are_enablers_in_every_declared_slot():
    entries = [make("listing", "%s-%s" % (slot, rarity), slot=slot, rarity=rarity,
                    mods=[life(i)])
               for i, (slot, rarity) in enumerate(
                   itertools.product(SLOTS, ("rare", "unique", "Rare", "magic", "normal")))]
    entries.append(make("listing", "gem-rare", kind="gem", rarity="rare", mods=[]))
    inv = build(entries)
    assert len(inv.entries()) == len(entries)
    for entry in inv.entries():
        expected = entry.kind == "item" and entry.rarity in ("rare", "unique")
        assert entry.enabler is expected, entry.entry_id
    assert sum(e.enabler for e in inv.entries()) == len(SLOTS) * 3


def test_enabler_slots_restrict_enablers():
    entries = [make("listing", "r1", slot="ring", rarity="rare"),
               make("listing", "w1", slot="weapon", rarity="rare", mods=[life(2)])]
    inv = build(entries, enabler_slots=("weapon",))
    flags = {e.entry_id: e.enabler for e in inv.entries()}
    assert flags == {"r1": False, "w1": True}


# --------------------------------------------------- counts and omissions ===

def test_per_slot_counts_after_every_filter():
    inv = build(counts_fixture(), budget={"div": 5})
    assert dict(inv.counts["ring"]) == {
        "ingested": 6, "league": 5, "identity": 4, "rolls": 4, "level": 4,
        "price": 3, "availability": 3, "slot": 3, "budget": 2, "sample": 2}
    assert dict(inv.counts["weapon"]) == {
        "ingested": 2, "league": 2, "identity": 2, "rolls": 2, "level": 1,
        "price": 1, "availability": 1, "slot": 1, "budget": 1, "sample": 1}
    assert dict(inv.counts["belt"]) == {
        "ingested": 1, "league": 1, "identity": 1, "rolls": 1, "level": 1,
        "price": 1, "availability": 1, "slot": 0, "budget": 0, "sample": 0}
    assert dict(inv.counts["amulet"]) == {stage: 0 for stage in STAGES}
    assert inv.pool["amulet"] == ()
    assert omitted(inv) == Counter({
        ("r3", "ring", "league", "wrong_league"): 1,
        ("r2", "ring", "identity", "duplicate_physical_listing"): 1,
        ("r4", "ring", "price", "ambiguous_price"): 1,
        ("r5", "ring", "budget", "over_budget_single_item"): 1,
        ("w2", "weapon", "level", "missing_level"): 1,
        ("b1", "belt", "slot", "undeclared_slot"): 1})
    assert ids(inv) == {"r1", "r2", "w1"}


# ----------------------------------------------------------------- sampling ===

def _plain(n, slot="ring", prefix="p", price=1):
    return [make("listing", "%s%d" % (prefix, i), slot=slot, base="B%d" % i,
                 mods=[life(i)], price=div(price)) for i in range(n)]


def test_cap_limits_only_non_exempt_entries():
    exempt = [make("owned", "o1", mods=[life(90)]),
              make("listing", "e1", rarity="unique", mods=[life(91)])]
    inv = build(exempt + _plain(6), max_per_slot=4)
    assert {"o1", "e1"} <= ids(inv)
    assert len(ids(inv)) == 4
    sampled = [o for o in inv.omissions if o.stage == "sample"]
    assert len(sampled) == 4
    assert all(o.reason == "over_per_slot_bound" and o.entry_id.startswith("p")
               for o in sampled)
    assert inv.counts["ring"]["budget"] == 8 and inv.counts["ring"]["sample"] == 4


def test_cap_applies_per_slot():
    inv = build(_plain(3) + _plain(3, slot="weapon", prefix="w"), max_per_slot=2)
    assert len(inv.pool["ring"]) == 2 and len(inv.pool["weapon"]) == 2


def test_exempt_entries_may_exceed_the_cap_but_nothing_else_does():
    entries = [make("owned", "o1", mods=[life(90)]),
               make("listing", "e1", rarity="unique", mods=[life(91)])] + _plain(1)
    inv = build(entries, max_per_slot=1)
    assert ids(inv) == {"o1", "e1"}


def test_enabler_exemption_follows_enabler_slots():
    entries = [make("owned", "o1", mods=[life(90)]),
               make("listing", "e1", rarity="rare", mods=[life(91)])]
    assert ids(build(entries, max_per_slot=1)) == {"o1", "e1"}
    capped = build(entries, max_per_slot=1, enabler_slots=("weapon",))
    assert ids(capped) == {"o1"}
    assert ("e1", "ring", "sample", "over_per_slot_bound") in omitted(capped)


def test_budget_filter_runs_before_the_cap():
    entries = [make("listing", "a", base="A", price=div(9), mods=[life(1)]),
               make("listing", "b", base="B", price=div(1), mods=[life(2)])]
    inv = build(entries, budget={"div": 2}, max_per_slot=1)
    assert ids(inv) == {"b"}
    assert ("a", "ring", "budget", "over_budget_single_item") in omitted(inv)


def test_sampling_does_not_depend_on_price():
    def chosen(prices):
        entries = [make("listing", "p%d" % i, base="B%d" % i, mods=[life(i)],
                        price=div(prices[i])) for i in range(6)]
        return ids(build(entries, max_per_slot=3))
    base = chosen([1, 2, 3, 4, 5, 6])
    assert len(base) == 3
    assert chosen([6, 5, 4, 3, 2, 1]) == base == chosen([3, 1, 6, 2, 5, 4])


def test_result_does_not_depend_on_snapshot_order():
    entries = counts_fixture() + _plain(4, prefix="s") + [
        make("listing", "k1", price=div(2), mods=[life(40)]),
        make("listing", "k1", price=div(3), mods=[life(40)])]
    kw = {"budget": {"div": 5}, "max_per_slot": 3}
    ref = build(entries, **kw)
    for seed in range(8):
        shuffled = list(entries)
        random.Random(seed).shuffle(shuffled)
        inv = build(shuffled, **kw)
        assert inv.pool == ref.pool
        assert omitted(inv) == omitted(ref)
        assert inv.counts == ref.counts
        assert inv.stock == ref.stock
        assert inv.duplicate_identical_items == ref.duplicate_identical_items


# ------------------------------------------------------------ priced gating ===

def test_synthetic_snapshot_is_diagnostic_only_even_when_approved():
    inv = build([make("listing", "l1")], meta={"synthetic": True, "approved_source": True})
    assert inv.priced_run_blocked
    assert inv.status == "diagnostic_only"
    assert "synthetic_snapshot" in inv.blocked_reasons


def test_missing_flags_default_to_blocked():
    data = snap_dict([make("listing", "l1")])
    del data["synthetic"], data["approved_source"]
    inv = build(inventory.load_snapshot(data))
    assert inv.priced_run_blocked and inv.status == "blocked"
    assert "unapproved_source" in inv.blocked_reasons


def test_owned_only_inventory_keeps_priced_run_blocked():
    inv = build([make("owned", "o1")])
    assert "no_real_listings" in inv.blocked_reasons


def test_priced_run_blocked_when_every_listing_is_omitted():
    inv = build([make("owned", "o1"), make("listing", "dear", price=div(9),
                                            mods=[life(2)])], budget={"div": 1})
    assert inv.priced_run_blocked


def test_approved_snapshot_still_requires_verified_ownership():
    data = snap_dict([make("owned", "o1"), make("listing", "l1", mods=[life(2)])])
    assert build(inventory.load_snapshot(data)).priced_run_blocked
    digest = inventory.load_snapshot(data).sha256
    inv = build(inventory.load_snapshot(data, approved_hashes=[digest]))
    assert inv.blocked_reasons == ("unverified_ownership",)
    assert inv.priced_run_blocked


# ------------------------------------------------------------------- settle ===

def pool_inv():
    return build([
        make("owned", "o1", mods=[life(1)]),
        make("listing", "a", price=div(2), quantity=2, mods=[life(2)]),
        make("listing", "b", price=ex("1.5"), mods=[life(3)]),
        make("listing", "c", slot="weapon", price=div("0.5"), quantity=4, mods=[life(4)]),
    ])


def test_empty_picks_leave_everything_untouched():
    inv = pool_inv()
    ledger = inventory.settle(inv, {}, {"div": 3, "ex": 1})
    assert ledger.ok and ledger.lines == ()
    assert sum(ledger.spend.values()) == 0
    assert ledger.remaining_budget == {"div": Decimal(3), "ex": Decimal(1)}
    assert ledger.stock_after == ledger.stock_before == inv.stock


def test_multi_currency_spend_reconciles_exactly():
    inv = pool_inv()
    picks = {"a": 2, "b": 1, "c": 3}
    budget = {"div": "5.5", "ex": "1.5"}
    ledger = inventory.settle(inv, picks, budget)
    assert ledger.ok
    assert ledger.spend == {"div": Decimal("5.5"), "ex": Decimal("1.5")}
    for currency, limit in budget.items():
        assert ledger.spend[currency] + ledger.remaining_budget[currency] == Decimal(limit)
    assert ledger.stock_after == {"o1": 1, "a": 0, "b": 0, "c": 1}
    tight = inventory.settle(inv, picks, {"div": 5, "ex": "1.5"})
    assert tight.violations == ("over_budget:div",)


def test_pick_in_currency_without_budget_is_a_violation():
    ledger = inventory.settle(pool_inv(), {"b": 1}, {"div": 10})
    assert not ledger.ok
    assert "no_budget_currency:ex" in ledger.violations
    assert "ex" not in ledger.remaining_budget


def test_over_stock_unknown_and_bad_quantities_are_violations():
    inv = pool_inv()
    over = inventory.settle(inv, {"a": 3}, {"div": 100})
    assert over.violations == ("over_stock:a",)
    assert over.stock_after["a"] == 2
    assert sum(over.spend.values()) == 0
    assert inventory.settle(inv, {"nope": 1}, {"div": 1}).violations == ("unknown_entry:nope",)
    twice = inventory.settle(inv, {"o1": 2}, {"div": 1})
    assert twice.violations == ("over_stock:o1",)
    for qty in (0, -1, True, 1.5, "1"):
        assert inventory.settle(inv, {"a": qty}, {"div": 9}).violations == ("bad_quantity:a",)


def test_settle_is_pure_and_lines_are_sorted():
    inv = pool_inv()
    before = dict(inv.stock)
    picks = {"c": 2, "o1": 1, "a": 1}
    first = inventory.settle(inv, picks, {"div": 9})
    second = inventory.settle(inv, picks, {"div": 9})
    assert first == second
    assert inv.stock == before
    assert first.stock_after is not inv.stock
    assert first.lines == (("a", 1, Decimal(2), "div"),
                           ("c", 2, Decimal("0.5"), "div"),
                           ("o1", 1, None, None))


@pytest.mark.parametrize("seed", range(20))
def test_settle_matches_exhaustive_enumeration(seed):
    rng = random.Random(1000 + seed)
    raws, truth = [], {}
    for i in range(rng.randint(2, 4)):
        if rng.random() < 0.3:
            raws.append(make("owned", "o%d" % i, mods=[life(i)],
                             quantity=rng.randint(1, 2)))
            truth["o%d" % i] = None
        else:
            amount = rng.choice(["0.1", "0.2", "0.7", "1", "2.5"])
            currency = rng.choice(["div", "ex"])
            raws.append(make("listing", "l%d" % i, mods=[life(i)],
                             quantity=rng.randint(1, 3),
                             price={"amount": amount, "currency": currency}))
            truth["l%d" % i] = (Decimal(amount), currency)
    inv = build(raws)
    budget = rng.choice([{"div": "1", "ex": "1"}, {"div": "3.3", "ex": "0.3"},
                         {"div": 0, "ex": 5}, {"div": "2.5"}])
    limits = {c: Decimal(str(v)) for c, v in budget.items()}
    pool = inv.entries()
    ranges = [range(inv.stock[e.entry_id] + 1) for e in pool]
    for qtys in itertools.product(*ranges):
        picks = {e.entry_id: q for e, q in zip(pool, qtys) if q}
        spend, missing = defaultdict(Decimal), set()
        for pid, qty in picks.items():
            if truth[pid] is None:
                continue
            amount, currency = truth[pid]
            spend[currency] += amount * qty
            if currency not in limits:
                missing.add(currency)
        expected = ({"no_budget_currency:%s" % c for c in missing}
                    | {"over_budget:%s" % c for c in limits
                       if spend.get(c, Decimal(0)) > limits[c]})
        ledger = inventory.settle(inv, picks, budget)
        assert set(ledger.violations) == expected, picks
        assert ledger.ok == (not expected)
        if not expected:
            for c in limits:
                assert ledger.spend.get(c, Decimal(0)) == spend.get(c, Decimal(0))
                assert ledger.remaining_budget[c] == limits[c] - spend.get(c, Decimal(0))
            for e, q in zip(pool, qtys):
                assert ledger.stock_after[e.entry_id] == inv.stock[e.entry_id] - q


# ------------------------------------------------- independent build oracle ===

def _n(value):
    if isinstance(value, bool) or value is None:
        raise ValueError
    number = Decimal(repr(value) if isinstance(value, float) else str(value))
    if not number.is_finite():
        raise ValueError
    return number


def _oracle_price(raw):
    seen = set()
    for option in (raw if isinstance(raw, list) else [raw]):
        if not isinstance(option, dict):
            raise ValueError
        amount, cur = _n(option.get("amount")), option.get("currency")
        if amount < 0 or not isinstance(cur, str) or not cur.strip():
            raise ValueError
        seen.add((amount, cur.strip()))
    if len(seen) != 1:
        raise ValueError
    return next(iter(seen))


def _rolls_ok(raw):
    for mod in raw.get("mods") or []:
        if not isinstance(mod, dict):
            return False
        text, values = mod.get("text"), mod.get("values")
        if not isinstance(text, str) or not isinstance(values, list):
            return False
        try:
            [_n(v) for v in values]
        except (ValueError, ArithmeticError):
            return False
        if text.count("#") != len(values):
            return False
    return True


def _is_count(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def oracle(raws, budget):
    limits = None if budget is None else {c: Decimal(str(v)) for c, v in budget.items()}
    errs = [{} for _ in raws]
    names, slots, prices = [], [], []
    for i, raw in enumerate(raws):
        err = errs[i]
        kind, src = raw.get("kind", "item"), raw.get("source")
        ident = raw.get("physical_id" if src == "owned" else "listing_id")
        names.append(str(ident) if ident else "#%d" % i)
        slots.append(str(raw.get("slot") or ""))
        if raw.get("league", LEAGUE) != LEAGUE:
            err["league"] = "wrong_league"
        if kind not in ("item", "gem", "socket"):
            err["identity"] = "unknown_kind"
        elif src not in ("owned", "listing"):
            err["identity"] = "unacquirable_source"
        elif not ident:
            err["identity"] = "missing_identity"
        elif src == "owned" and raw.get("origin") != "owned_character":
            err["identity"] = "ownership_not_proven"
        if not _rolls_ok(raw):
            err["rolls"] = "incomplete_rolls"
        if not _is_count(raw.get("level")):
            err["level"] = "missing_level"
        price = None
        if src == "listing" or raw.get("price") is not None:
            try:
                price = _oracle_price(raw.get("price"))
            except (ValueError, ArithmeticError):
                err["price"] = "ambiguous_price"
        prices.append(price)
        qty = raw.get("quantity", 1)
        if not _is_count(qty):
            err["availability"] = "bad_quantity"
        elif qty == 0 or raw.get("available") is False:
            err["availability"] = "unavailable"
        if slots[i] not in SLOTS:
            err["slot"] = "undeclared_slot"
        if limits is not None and price is not None:
            if price[1] not in limits:
                err["budget"] = "no_budget_currency"
            elif price[0] > limits[price[1]]:
                err["budget"] = "over_budget_single_item"
    first = {}
    for i, raw in enumerate(raws):
        if "identity" in errs[i]:
            continue
        key = (raw.get("kind", "item"), raw.get("source"), names[i])
        if key not in first:
            first[key] = i
        elif ({"league": LEAGUE, **raws[first[key]]} == {"league": LEAGUE, **raw}):
            errs[i]["identity"] = "duplicate_physical_listing"
        else:
            errs[i]["identity"] = "conflicting_identity"
            errs[first[key]].setdefault("identity", "conflicting_identity")
    fate = []
    for err in errs:
        stage = next((s for s in ORDER if s in err), None)
        fate.append(None if stage is None else (stage, err[stage]))
    index = {s: n for n, s in enumerate(STAGES)}
    pool = {s: sorted((raws[i].get("kind", "item"), names[i])
                      for i in range(len(raws)) if fate[i] is None and slots[i] == s)
            for s in SLOTS}
    om = Counter((names[i], slots[i], fate[i][0], fate[i][1])
                 for i in range(len(raws)) if fate[i])
    counts = {}
    for slot in set(SLOTS) | set(slots):
        counts[slot] = {
            stage: sum(1 for i in range(len(raws)) if slots[i] == slot
                       and (fate[i] is None or index[fate[i][0]] > index[stage]))
            for stage in STAGES}
    stock = {names[i]: raws[i].get("quantity", 1)
             for i in range(len(raws)) if fate[i] is None}
    return pool, om, counts, stock


def random_entries(rng, count):
    out = []
    while len(out) < count:
        roll = rng.random()
        if out and roll < 0.12:
            out.append(copy.deepcopy(rng.choice(out)))
            continue
        if out and roll < 0.17:
            twin = copy.deepcopy(rng.choice(out))
            twin["note"] = "changed"
            out.append(twin)
            continue
        source = rng.choice(["owned", "listing", "listing", "listing"])
        kind = rng.choice(["item"] * 4 + ["gem", "socket"])
        raw = make(source, "%s%s%d" % (source[0], kind[0], rng.randint(0, count * 3)),
                   slot=rng.choice(SLOTS + ("belt",)), kind=kind,
                   rarity=rng.choice(["magic", "rare", "unique", "normal"]),
                   mods=[life(rng.randint(1, 3))],
                   quantity=rng.choice([1, 1, 1, 2, 3]))
        if source == "listing":
            raw["price"] = rng.choice([
                div("0.5"), div(1), div(3), div(7), ex("1.5"), ex(4), div(5),
                div(0), {"amount": 1, "currency": "chaos"}])
            if rng.random() < 0.07:
                raw["price"] = rng.choice(BAD_PRICES)
        elif rng.random() < 0.06:
            raw.pop("origin")
        if rng.random() < 0.05:
            raw["league"] = "Old"
        elif rng.random() < 0.2:
            raw["league"] = LEAGUE
        if rng.random() < 0.05:
            raw.pop("level")
        if rng.random() < 0.05:
            raw["mods"] = rng.choice(BAD_MODS)
        if rng.random() < 0.04:
            raw["quantity"] = rng.choice([0, -1, "2"])
        if rng.random() < 0.04:
            raw["available"] = False
        if rng.random() < 0.04:
            raw["source"] = "example"
        if rng.random() < 0.04:
            raw["kind"] = "widget"
        out.append(raw)
    return out


@pytest.mark.parametrize("budget", [None, BUDGET], ids=["no-budget", "budget"])
@pytest.mark.parametrize("seed", range(30))
def test_build_matches_independent_oracle(seed, budget):
    raws = random_entries(random.Random(seed), 40)
    inv = build(raws, budget=budget)
    pool, om, counts, stock = oracle(raws, budget)
    for slot in SLOTS:
        assert sorted((e.kind, e.entry_id) for e in inv.pool[slot]) == pool[slot]
    assert omitted(inv) == om
    assert {s: dict(c) for s, c in inv.counts.items()} == counts
    assert dict(inv.stock) == stock
    kept = sum(len(v) for v in inv.pool.values())
    assert kept + len(inv.omissions) == len(raws)
    for slot, per_stage in inv.counts.items():
        series = [per_stage[s] for s in STAGES]
        assert series == sorted(series, reverse=True)
    for slot in SLOTS:
        assert inv.counts[slot]["sample"] == len(inv.pool[slot])


def test_random_corpus_reaches_every_omission_reason():
    seen = set()
    for seed in range(30):
        _, om, _, _ = oracle(random_entries(random.Random(seed), 40), BUDGET)
        seen |= {(stage, reason) for (_, _, stage, reason) in om}
    required = {
        ("league", "wrong_league"), ("identity", "duplicate_physical_listing"),
        ("identity", "conflicting_identity"), ("identity", "unacquirable_source"),
        ("identity", "ownership_not_proven"), ("identity", "unknown_kind"),
        ("rolls", "incomplete_rolls"), ("level", "missing_level"),
        ("price", "ambiguous_price"), ("availability", "unavailable"),
        ("availability", "bad_quantity"), ("slot", "undeclared_slot"),
        ("budget", "over_budget_single_item"), ("budget", "no_budget_currency")}
    assert required <= seen


# --------------------------------------------------- regressions (defects) ===

@pytest.mark.parametrize("bad", [
    {"str": "high"}, {"str": -5}, {"str": 120.0}, ["str", 100], 100])
def test_regression_malformed_requirements_must_not_crash_the_build(bad):
    inv = build([make("listing", "bad1", requirements=bad),
                 make("owned", "ok", mods=[life(2)])])
    accounted = ids(inv) | {o.entry_id for o in inv.omissions}
    assert {"bad1", "ok"} == accounted
    assert ids(inv) == {"ok"}


def test_regression_owned_item_with_reference_price_is_not_budget_filtered():
    inv = build([make("owned", "o1", price=div(100))], budget={"div": 5})
    assert ids(inv) == {"o1"}


def test_regression_owned_item_with_reference_price_costs_nothing_in_settle():
    inv = build([make("owned", "o1", price=div(100))])
    ledger = inventory.settle(inv, {"o1": 1}, {"div": 5})
    assert ledger.ok
    assert ledger.spend.get("div", Decimal(0)) == 0
    assert ledger.remaining_budget["div"] == 5
    assert ledger.stock_after["o1"] == 0


def test_regression_entry_ids_must_be_unique_across_the_pool():
    entries = [make("owned", "X", mods=[life(1)]),
               make("listing", "X", mods=[life(2)]),
               make("listing", "X", kind="gem", base="Synthetic Gem",
                    rarity="normal", level=20, mods=[])]
    try:
        inv = build(entries)
    except ValueError:
        return
    pool_ids = [e.entry_id for e in inv.entries()]
    assert len(pool_ids) == len(set(pool_ids))
    assert len(pool_ids) + len(inv.omissions) == len(entries)


def test_regression_string_false_must_not_approve_a_source():
    try:
        inv = build([make("listing", "l1")], meta={"approved_source": "false"})
    except ValueError:
        return
    assert inv.priced_run_blocked


def test_owned_binding_matches_case_and_signed_source():
    from pob2opt.chayula import inputs

    manifest = inputs.load_twin()
    protocol = json.loads(inputs.PROTOCOL.read_bytes())
    proof = json.loads((inputs.DIR / "signoff.json").read_bytes())
    rows = [make("owned", key, source_sha256=value) for key, value in proof["items"].items()]

    def check(case):
        snap = inventory.load_snapshot(snap_dict(rows, synthetic=True))
        return inventory.verify_owned(snap, manifest, proof, protocol, case)

    assert check("B") == len(rows)
    data = snap_dict(rows + [make("listing", "l")])
    digest = inventory.load_snapshot(data).sha256
    snapshot = inventory.load_snapshot(data, approved_hashes=[digest])
    context = (manifest, proof, protocol, "B")
    assert "synthetic_ownership" in build(snapshot, ownership=context).blocked_reasons
    # Exercise the private branch using generated data, never a real signoff.
    private = dict(manifest, kind="private")
    context = (private, inputs.make_signoff(private), protocol, "B")
    assert build(snapshot, ownership=context).status == "priced_ready"
    with pytest.raises(ValueError):
        check("A")
    rows[0]["source_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        check("B")


def test_level_cap_rolls_and_source_envelope():
    inv = build([make("listing", "high", level=32), make("listing", "ok", level=31),
                 make("listing", "gap", drop=("mods",))])
    assert ids(inv) == {"ok"}
    assert {o.reason for o in inv.omissions} == {"level_too_high", "incomplete_rolls"}
    for change in ({"schema": "old"}, {"realm": "other"}, {"synthetic": "false"},
                   {"captured_at": "2026-01-01"}):
        with pytest.raises(ValueError):
            inventory.load_snapshot(snap_dict([make("owned", "x")], **change))
    with pytest.raises(ValueError, match="duplicate"):
        inventory.load_snapshot('{"entries": [], "entries": []}')


def test_synthetic_b_regression():
    from pathlib import Path
    p = Path(__file__).parents[2] / "benchmarks/chayula/inputs/regression/inventory.json"
    snapshot = inventory.load_snapshot(p.read_bytes())
    inv = inventory.build_inventory(snapshot, league="SYN-153", budget={"ex": 5},
                                    declared_slots=["ring", "support", "upgrade"])
    assert inv.status == "diagnostic_only" and inv.priced_run_blocked
    ledger = inventory.settle(inv, dict.fromkeys(["own", "buy", "cut", "slot"], 1), {"ex": 5})
    assert ledger.ok and ledger.spend == {"ex": 5} and ledger.remaining_budget == {"ex": 0}
    assert not any(ledger.stock_after.values())
