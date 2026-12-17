"""Owned inventory and priced upgrade pool from a versioned offline snapshot (#153).

Stdlib only, no network, exact Decimal money. A snapshot is immutable and
hashed. ``build_inventory`` applies named filters in a fixed order, records
every omission with its reason and the per-slot counts after each filter, and
never scores or ranks by price. ``settle`` reconciles spend, budget and stock.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, localcontext
from types import MappingProxyType
from typing import Iterable, Mapping, Optional

ITEM, GEM, SOCKET = "item", "gem", "socket"
KINDS = (ITEM, GEM, SOCKET)
OWNED, LISTING = "owned", "listing"
ENABLER_RARITIES = ("rare", "unique")
STAGES = ("ingested", "league", "identity", "rolls", "level", "price",
          "availability", "slot", "budget", "sample")


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _dec(value) -> Decimal:
    if value is None or isinstance(value, bool):
        raise ValueError("not a number")
    number = Decimal(repr(value) if isinstance(value, float) else str(value))
    if not number.is_finite() or abs(number.as_tuple().exponent) > 24 or len(number.as_tuple().digits) > 32:
        raise ValueError("nonfinite or excessive precision")
    return number


def _int(value, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError("bad integer")
    return value


# ------------------------------------------------------------ snapshot ===

@dataclass(frozen=True)
class Snapshot:
    """Immutable offline capture. Entries are kept as canonical JSON."""

    league: str
    realm: str
    captured_at: str
    synthetic: bool
    approved_source: bool
    source_label: str
    sha256: str
    entries: tuple[str, ...]


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate snapshot field")
        result[key] = value
    return result


def load_snapshot(source, *, expected_sha256: str | None = None,
                  approved_hashes: Iterable[str] = ()) -> Snapshot:
    """Parse JSON text, bytes or a mapping. The hash covers the exact input."""
    if isinstance(source, (str, bytes)):
        raw = source.encode("utf-8") if isinstance(source, str) else source
        data = json.loads(raw.decode("utf-8"), parse_float=Decimal, object_pairs_hook=_unique)
    else:
        data = dict(source)
        raw = _canon(data).encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and expected_sha256.lower() != digest:
        raise ValueError("snapshot hash %s does not match expected %s"
                         % (digest, expected_sha256))
    if not isinstance(data, dict) or data.get("schema") != "chayula.inventory/1":
        raise ValueError("expected chayula.inventory/1")
    if data.get("realm", "poe2") != "poe2":
        raise ValueError("wrong realm")
    for flag in ("synthetic", "approved_source"):
        if flag in data and type(data[flag]) is not bool:
            raise ValueError("invalid flag")
    if not isinstance(data.get("league"), str) or not data["league"].strip():
        raise ValueError("league missing")
    for key in ("league", "captured_at", "entries"):
        if not data.get(key):
            raise ValueError("snapshot field %r is required" % key)
    stamp = str(data["captured_at"])
    if datetime.fromisoformat(stamp.replace("Z", "+00:00")).tzinfo is None:
        raise ValueError("timezone missing")
    entries = data["entries"]
    if not isinstance(entries, (list, tuple)) or not all(
            isinstance(e, Mapping) for e in entries):
        raise ValueError("snapshot entries must be a list of objects")
    return Snapshot(
        league=str(data["league"]), realm=str(data.get("realm", "poe2")),
        captured_at=stamp, synthetic=bool(data.get("synthetic", False)),
        approved_source=(data.get("approved_source") is True
                         and data.get("synthetic") is False
                         and digest in set(approved_hashes)
                         and isinstance(data.get("source_label"), str)
                         and bool(data["source_label"].strip())),
        source_label=str(data.get("source_label", "")), sha256=digest,
        entries=tuple(_canon(e) for e in entries))


# --------------------------------------------------------------- model ===

@dataclass(frozen=True)
class Entry:
    entry_id: str
    kind: str
    source: str
    slot: str
    league: str
    rarity: str
    base: str
    level: int
    mods: tuple[tuple[str, tuple[Decimal, ...]], ...]
    requirements: tuple[tuple[str, int], ...]
    price: Optional[Decimal]
    currency: Optional[str]
    quantity: int
    item_key: str
    enabler: bool = False

    @property
    def owned(self) -> bool:
        return self.source == OWNED


@dataclass(frozen=True)
class Omission:
    entry_id: str
    slot: str
    stage: str
    reason: str


@dataclass(frozen=True)
class Inventory:
    snapshot_sha256: str
    captured_at: str
    league: str
    synthetic: bool
    blocked_reasons: tuple[str, ...]
    pool: Mapping[str, tuple[Entry, ...]]
    omissions: tuple[Omission, ...]
    #: slot -> stage -> surviving count after that stage.
    counts: Mapping[str, Mapping[str, int]]
    stock: Mapping[str, int]
    duplicate_identical_items: int = 0

    @property
    def priced_run_blocked(self) -> bool:
        return bool(self.blocked_reasons)

    @property
    def status(self) -> str:
        return "diagnostic_only" if self.synthetic else (
            "blocked" if self.blocked_reasons else "priced_ready")

    def entries(self) -> list[Entry]:
        return [e for slot in sorted(self.pool) for e in self.pool[slot]]


def _price(raw) -> tuple[Optional[Decimal], Optional[str]]:
    """(amount, currency). Raises ValueError on missing or ambiguous price."""
    options = raw if isinstance(raw, list) else [raw]
    seen = set()
    for option in options:
        if not isinstance(option, Mapping):
            raise ValueError("price missing")
        amount = _dec(option.get("amount"))
        currency = option.get("currency")
        if amount < 0 or not isinstance(currency, str) or not currency.strip():
            raise ValueError("price invalid")
        seen.add((amount, currency.strip()))
    if len(seen) != 1:
        raise ValueError("price ambiguous")
    return next(iter(seen))


def _mods(raw) -> tuple:
    out = []
    if not isinstance(raw, list):
        raise ValueError("missing roll list")
    for mod in raw:
        text, values = mod.get("text"), mod.get("values")
        if not isinstance(text, str) or not text.strip() or not isinstance(values, list):
            raise ValueError("mod incomplete")
        numbers = tuple(_dec(v) for v in values)
        if text.count("#") != len(numbers):
            raise ValueError("roll count differs from placeholders")
        out.append((text, numbers))
    return tuple(out)


def _parse(raw: dict, index: int, league: str, declared: set,
           enabler_slots: set, max_level: int) -> tuple[Entry | None, dict]:
    """Return the entry (if its fields parse) and per-stage failure reasons."""
    err: dict[str, str] = {}
    source = raw.get("source")
    kind = raw.get("kind", ITEM)
    key = "physical_id" if source == OWNED else "listing_id"
    entry_id = str(raw.get(key) or "")
    if kind not in KINDS:
        err["identity"] = "unknown_kind"
    elif source not in (OWNED, LISTING):
        # Historical example gear and guides are never owned or bought.
        err["identity"] = "unacquirable_source"
    elif not isinstance(raw.get(key), str) or not entry_id.strip():
        err["identity"] = "missing_identity"
    elif source == OWNED and raw.get("origin") != "owned_character":
        err["identity"] = "ownership_not_proven"
    if raw.get("league", league) != league:
        err["league"] = "wrong_league"
    try:
        mods = _mods(raw.get("mods"))
    except (ValueError, ArithmeticError, TypeError, AttributeError):
        mods = ()
        err["rolls"] = "incomplete_rolls"
    try:
        level = _int(raw.get("level"))
        if level > max_level:
            err["level"] = "level_too_high"
    except ValueError:
        level = 0
        err["level"] = "missing_level"
    price = currency = None
    if source == LISTING:
        try:
            price, currency = _price(raw.get("price"))
        except (ValueError, ArithmeticError, TypeError):
            err["price"] = "ambiguous_price"
    try:
        quantity = _int(raw.get("quantity", 1))
    except ValueError:
        quantity = 0
        err["availability"] = "bad_quantity"
    if quantity == 0 or raw.get("available", True) is not True:
        err.setdefault("availability", "unavailable")
    slot = str(raw.get("slot") or "")
    if slot not in declared:
        err["slot"] = "undeclared_slot"
    base, rarity = str(raw.get("base", "")), str(raw.get("rarity", "")).lower()
    if not all(isinstance(raw.get(k), str) and raw[k].strip() for k in ("slot", "base", "rarity")):
        err.setdefault("identity", "missing_item_metadata")
    try:
        requirements = tuple(sorted((k, _int(v)) for k, v in raw.get("requirements", {}).items()))
    except (AttributeError, ValueError):
        err.setdefault("rolls", "invalid_requirements")
        requirements = ()
    item_key = hashlib.sha256(_canon([
        kind, slot, base, rarity, level, requirements, [[t, [str(v.normalize()) for v in vs]]
                                    for t, vs in mods]]).encode()).hexdigest()
    entry = Entry(entry_id or "#%d" % index, kind, str(source), slot, league,
                  rarity, base, level, mods, requirements, price, currency,
                  quantity, item_key,
                  kind == ITEM and rarity in ENABLER_RARITIES
                  and slot in enabler_slots)
    return entry, err


def build_inventory(snapshot: Snapshot, *, league: str,
                    declared_slots: Iterable[str],
                    enabler_slots: Iterable[str] | None = None,
                    budget: Mapping[str, object] | None = None,
                    ownership: Optional[tuple] = None,
                    max_level: int = 31,
                    max_per_slot: int | None = None) -> Inventory:
    """Select the pool and record omissions before any scoring.

    Attribute requirements are carried on each entry and never filter: high
    demand is left for repair. Rare and unique enablers in ``enabler_slots``
    skip the sampling cap only; nothing is ordered or cut by price.
    """
    _int(max_level)
    if max_per_slot is not None:
        _int(max_per_slot)
    declared = set(declared_slots)
    enablers = declared if enabler_slots is None else set(enabler_slots)
    limits = None if budget is None else {c: _dec(v) for c, v in budget.items()}
    if limits and any(v < 0 for v in limits.values()):
        raise ValueError("negative budget")
    raws = [json.loads(text) for text in snapshot.entries]
    parsed = []
    first_seen: dict[str, int] = {}
    canon: dict[int, str] = {}
    for i, raw in enumerate(raws):
        raw.setdefault("league", snapshot.league)
        entry, err = _parse(raw, i, league, declared, enablers, max_level)
        if snapshot.league != league:
            err["league"] = "wrong_league"
        canon[i] = _canon(raw)
        ident = entry.entry_id
        if "identity" not in err:
            if ident not in first_seen:
                first_seen[ident] = i
            elif canon[first_seen[ident]] == canon[i]:
                err["identity"] = "duplicate_physical_listing"
            else:
                err["identity"] = "conflicting_identity"
                parsed[first_seen[ident]][1].setdefault(
                    "identity", "conflicting_identity")
        parsed.append((entry, err))

    omissions: list[Omission] = []
    alive: dict[int, Entry] = {}
    slots_seen = {e.slot for e, _ in parsed} | declared
    counts = {s: {} for s in slots_seen}
    survivors = set(range(len(parsed)))
    for stage in STAGES:
        if stage == "ingested":
            pass
        elif stage == "budget":
            for i in sorted(survivors):
                e = parsed[i][0]
                if (limits is not None and e.price is not None
                        and e.price > limits.get(e.currency, Decimal(-1))):
                    reason = ("no_budget_currency" if e.currency not in limits
                              else "over_budget_single_item")
                    parsed[i][1]["budget"] = reason
        elif stage == "sample" and max_per_slot is not None:
            by_slot = defaultdict(list)
            for i in survivors:
                e = parsed[i][0]
                if not e.owned and not e.enabler and "budget" not in parsed[i][1]:
                    by_slot[e.slot].append(i)
            for slot, idxs in by_slot.items():
                idxs.sort(key=lambda i: (parsed[i][0].base,
                                         parsed[i][0].item_key,
                                         parsed[i][0].entry_id))
                groups = defaultdict(list)
                for i in idxs:
                    groups[parsed[i][0].base].append(i)
                order = [g for _, g in sorted(groups.items())]
                kept_n = sum(1 for i in survivors if parsed[i][0].slot == slot
                             and (parsed[i][0].owned or parsed[i][0].enabler)
                             and "budget" not in parsed[i][1])
                room = max(0, max_per_slot - kept_n)
                kept = []
                depth = 0
                while len(kept) < room and any(depth < len(g) for g in order):
                    kept += [g[depth] for g in order if depth < len(g)]
                    depth += 1
                for i in set(idxs) - set(kept[:room]):
                    parsed[i][1]["sample"] = "over_per_slot_bound"
        if stage != "ingested":
            for i in sorted(survivors):
                reason = parsed[i][1].get(stage)
                if reason:
                    e = parsed[i][0]
                    omissions.append(Omission(e.entry_id, e.slot, stage, reason))
                    survivors.discard(i)
        for slot in slots_seen:
            counts[slot][stage] = sum(
                1 for i in survivors if parsed[i][0].slot == slot)
    for i in survivors:
        alive[i] = parsed[i][0]

    pool: dict[str, list[Entry]] = {s: [] for s in sorted(declared)}
    for i in sorted(alive):
        pool[alive[i].slot].append(alive[i])
    final = {s: tuple(sorted(v, key=lambda e: (e.kind, e.item_key, e.entry_id)))
             for s, v in pool.items()}
    keys = defaultdict(int)
    for e in alive.values():
        keys[(e.kind, e.item_key)] += 1
    blocked = []
    if ownership is None:
        blocked.append("unverified_ownership")
    else:
        manifest, proof, protocol, case = ownership
        count = verify_owned(snapshot, manifest, proof, protocol, case)
        if manifest["kind"] != "private":
            blocked.append("synthetic_ownership")
        if not count or count != sum(e.owned for e in alive.values()):
            blocked.append("incomplete_ownership")
    if snapshot.synthetic:
        blocked.append("synthetic_snapshot")
    if not snapshot.approved_source:
        blocked.append("unapproved_source")
    if not any(e.source == LISTING for e in alive.values()):
        blocked.append("no_real_listings")
    return Inventory(
        snapshot_sha256=snapshot.sha256, captured_at=snapshot.captured_at,
        league=league, synthetic=snapshot.synthetic,
        blocked_reasons=tuple(blocked), pool=MappingProxyType(final),
        omissions=tuple(omissions), counts=MappingProxyType({k: MappingProxyType(v) for k, v in counts.items()}),
        stock=MappingProxyType({e.entry_id: e.quantity for e in alive.values()}),
        duplicate_identical_items=sum(n - 1 for n in keys.values() if n > 1))


# -------------------------------------------------------------- ledger ===

@dataclass(frozen=True)
class Ledger:
    spend: Mapping[str, Decimal]
    budget: Mapping[str, Decimal]
    remaining_budget: Mapping[str, Decimal]
    stock_before: Mapping[str, int]
    stock_after: Mapping[str, int]
    lines: tuple[tuple[str, int, Optional[Decimal], Optional[str]], ...]
    violations: tuple[str, ...] = field(default=())

    @property
    def ok(self) -> bool:
        return not self.violations


def settle(inventory: Inventory, picks: Mapping[str, int],
           budget: Mapping[str, object]) -> Ledger:
    """Spend and remaining stock for ``picks`` (entry id -> quantity).

    Spending exactly the budget is allowed; one unit over is a violation.
    Owned picks cost nothing but still consume stock.
    """
    with localcontext() as ctx:
        ctx.prec = 100 + len(str(max(inventory.stock.values(), default=0)))
        return _settle(inventory, picks, budget)


def _settle(inventory, picks, budget):
    limits = {c: _dec(v) for c, v in budget.items()}
    if any(v < 0 for v in limits.values()):
        raise ValueError("negative budget")
    by_id = {e.entry_id: e for e in inventory.entries()}
    spend: dict[str, Decimal] = defaultdict(Decimal)
    after = dict(inventory.stock)
    lines, bad = [], []
    for entry_id in sorted(picks):
        qty = picks[entry_id]
        entry = by_id.get(entry_id)
        if entry is None:
            bad.append("unknown_entry:%s" % entry_id)
            continue
        if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
            bad.append("bad_quantity:%s" % entry_id)
            continue
        if qty > after[entry_id]:
            bad.append("over_stock:%s" % entry_id)
            continue
        after[entry_id] -= qty
        if entry.price is not None:
            spend[entry.currency] += entry.price * qty
        lines.append((entry_id, qty, entry.price, entry.currency))
    remaining = {}
    for currency in sorted(set(limits) | set(spend)):
        if currency not in limits:
            bad.append("no_budget_currency:%s" % currency)
            continue
        remaining[currency] = limits[currency] - spend.get(currency, Decimal(0))
        if remaining[currency] < 0:
            bad.append("over_budget:%s" % currency)
    return Ledger(dict(spend), limits, remaining, dict(inventory.stock), after,
                  tuple(lines), tuple(bad))


def verify_owned(snapshot, manifest, signoff, protocol, case):
    """Match reviewed normalized owned rows to the signed #147 source items.

    Each normalized row carries the original record digest. Reviewers must
    separately approve the snapshot hash to attest the transcription.
    """
    from .inputs import options, verify

    verify(manifest, signoff, protocol)
    expected = set(manifest["save"]["items"])
    expected.update("option." + o["id"] for o in options(manifest, case))
    seen = set()
    for raw in map(json.loads, snapshot.entries):
        if raw.get("source") != OWNED:
            continue
        key = raw.get("physical_id")
        if (key not in expected or key in seen or raw.get("origin") != "owned_character"
                or raw.get("source_sha256") != signoff["items"][key]
                or raw.get("quantity", 1) != 1):
            raise ValueError("unverified owned identity, source or quantity")
        seen.add(key)
    if expected != seen:
        raise ValueError("owned capture incomplete")
    return len(seen)
