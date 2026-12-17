"""Strict read-only versioned register of Chayula combat rules.

All ten rules require units and outcomes. Named unknowns are legal under
an unverified patch. Only verified patches may carry supported entries.
Execution references are reviewed input, never inferred from client text.
See docs/specs/chayula-rules.md for the evidence boundary.
"""
from __future__ import annotations

import json
import re
from fractions import Fraction
from types import MappingProxyType

SCHEMA_VERSION = 1
RULE_NAMES = ("application", "duration", "stacking", "hits", "consumption",
              "death", "transfer", "explosions", "target_eligibility",
              "mitigation")
SOURCE_TYPES = frozenset({"client_table", "client_text", "execution",
                          "readable_source"})
EVIDENCE_TYPES = {"execution"}
ORDERS = ("transfer_then_consume", "consume_then_transfer")
_REF = re.compile(r"[^\s:#]+[:#]\S+")


class RegisterError(ValueError):
    """Invalid, missing, conflicting or unverified register content."""


class UnsupportedRule(LookupError):
    """The rule is a named unknown and cannot be relied on."""


def _obj(x, keys, where):
    if not isinstance(x, dict) or set(x) != set(keys):
        raise RegisterError(f"{where}: expected exactly keys {sorted(keys)}")
    return x


def _text(x, where):
    if not isinstance(x, str) or not x.strip():
        raise RegisterError(f"{where}: non-empty string required")
    return x.strip()


def _texts(x, where, allow_empty=False):
    if not isinstance(x, list) or not (x or allow_empty):
        raise RegisterError(f"{where}: list of strings required")
    return tuple(_text(v, where) for v in x)


def _canon(value):
    if value is None or value in ("", [], {}):
        raise RegisterError("missing observation value")
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)


def _obs(name, o, patch):
    where = f"{name}.observation"
    _obj(o, ("id", "patch", "source_type", "reference", "value"), where)
    if _text(o["patch"], where) != patch:
        raise RegisterError(f"{where}: patch does not match register patch")
    if o["source_type"] not in SOURCE_TYPES:
        raise RegisterError(f"{where}: unknown source_type")
    ref = _text(o["reference"], where)
    if o["source_type"] == "execution" and not ref.startswith("execution/"):
        raise RegisterError("expected execution artifact reference")
    if not _REF.fullmatch(ref):
        raise RegisterError(f"{where}: reference is not a pointer")
    return MappingProxyType({"id": _text(o["id"], where),
                             "source_type": o["source_type"],
                             "reference": ref, "value": _canon(o["value"])})


def _references(rows):
    if not isinstance(rows, list):
        raise RegisterError("expected reference list")
    result = []
    for row in rows:
        _obj(row, ("source_type", "revision", "path", "locator"), "reference")
        kind = row["source_type"]
        if kind not in SOURCE_TYPES - EVIDENCE_TYPES:
            raise RegisterError("expected a descriptive source")
        rev = _text(row["revision"], "revision")
        if not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", rev):
            raise RegisterError("invalid source revision")
        path = _text(row["path"], "path")
        loc = _text(row["locator"], "locator")
        if not re.fullmatch(r"[\w./-]+\.\w+", path) or path.startswith("/") or ".." in path:
            raise RegisterError("expected a relative file path")
        if not re.fullmatch(r"L[1-9]\d*|/tables/[\w/-]+", loc):
            raise RegisterError("expected a line number or table pointer")
        result.append(MappingProxyType(dict(row)))
    return tuple(result)


def _rule(name, e, patch):
    if not isinstance(e, dict):
        raise RegisterError(f"{name}: object required")
    if e.get("status") == "supported":
        _obj(e, ("status", "units", "outcomes", "observations",
                 "assumptions"), name)
        if _texts(e["assumptions"], f"{name}.assumptions", True):
            raise RegisterError(f"{name}: assumptions cannot support a rule")
        if not isinstance(e["observations"], list):
            raise RegisterError(f"{name}: observations must be a list")
        obs = tuple(_obs(name, o, patch) for o in e["observations"])
        if not any(o["source_type"] in EVIDENCE_TYPES for o in obs):
            raise RegisterError(f"{name}: no execution evidence")
        if len({o["id"] for o in obs}) != len(obs):
            raise RegisterError(f"{name}: duplicate observation id")
        if len({o["value"] for o in obs}) != 1:
            raise RegisterError(f"{name}: conflicting observations")
        return MappingProxyType({
            "status": "supported", "units": _text(e["units"], name),
            "outcomes": _texts(e["outcomes"], f"{name}.outcomes"),
            "observations": obs, "assumptions": ()})
    if e.get("status") == "unknown":
        _obj(e, ("status", "unknown", "assumptions", "units", "outcomes", "references", "unresolved_orders"), name)
        orders = _texts(e["unresolved_orders"], name, True)
        if name in ("consumption", "transfer") and (len(orders) != 2 or set(orders) != set(ORDERS)):
            raise RegisterError("expected both unresolved orders")
        u = _obj(e["unknown"], ("field", "reason"), f"{name}.unknown")
        return MappingProxyType({
            "status": "unknown", "units": _text(e["units"], name),
            "outcomes": _texts(e["outcomes"], name),
            "references": _references(e["references"]), "unresolved_orders": orders,
            "unknown": MappingProxyType({k: _text(u[k], name) for k in u}),
            "assumptions": _texts(e["assumptions"], name, True)})
    raise RegisterError(f"{name}: status must be supported or unknown")


def _no_dupes(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise RegisterError("duplicate JSON key")
    return dict(pairs)


def _no_const(token):
    raise RegisterError(f"non-finite number {token}")


class Register:
    """Immutable patch-keyed rule register. Build with Register.load()."""

    __slots__ = ("_patch", "_rules", "verified")

    def __init__(self, doc):
        _obj(doc, ("schema_version", "patch", "rules"), "register")
        if doc["schema_version"] != SCHEMA_VERSION or isinstance(
                doc["schema_version"], bool):
            raise RegisterError("unsupported schema_version")
        p = _obj(doc["patch"], ("id", "verified"), "patch")
        if type(p["verified"]) is not bool:
            raise RegisterError("patch is not verified")
        patch = _text(p["id"], "patch.id")
        rules = _obj(doc["rules"], RULE_NAMES, "rules")
        object.__setattr__(self, "verified", p["verified"])
        object.__setattr__(self, "_patch", patch)
        object.__setattr__(self, "_rules", MappingProxyType(
            {n: _rule(n, rules[n], patch) for n in RULE_NAMES}))

        if not self.verified and any(self.is_supported(n) for n in RULE_NAMES):
            raise RegisterError("unverified patch cannot support rules")

    def __delattr__(self, name):
        raise AttributeError("Register is read-only")

    def __setattr__(self, key, value):
        raise AttributeError("Register is read-only")

    @classmethod
    def load(cls, source):
        """Build from a JSON str/bytes or an already parsed dict."""
        if isinstance(source, (str, bytes)):
            try:
                source = json.loads(source, object_pairs_hook=_no_dupes,
                                    parse_constant=_no_const)
            except json.JSONDecodeError as exc:
                raise RegisterError(f"invalid JSON: {exc}") from exc
        return cls(source)

    @property
    def patch(self):
        return self._patch

    def rule(self, name):
        """Return the read-only entry, supported or unknown."""
        if name not in self._rules:
            raise RegisterError(f"not a register rule: {name!r}")
        return self._rules[name]

    def is_supported(self, name):
        return self.rule(name)["status"] == "supported"

    def require(self, name):
        """Return a supported entry or raise UnsupportedRule."""
        entry = self.rule(name)
        if entry["status"] != "supported":
            raise UnsupportedRule(f"{name}: {entry['unknown']['reason']}")
        return entry


def _q(x, where):
    if isinstance(x, (bool, float)):
        raise RegisterError(f"{where}: use int, str or Fraction, not float")
    try:
        return Fraction(x)
    except (TypeError, ValueError, ZeroDivisionError) as exc:
        raise RegisterError(f"{where}: not a rational") from exc


def consumption_trace(stored, transfer, order, survivors=1):
    """Exact synthetic trace for one order. Not evidence of server order.

    Assume full consumption and at most one preselected recipient.
    transfer_then_consume: transfer reads the stored amount, then it is
    consumed. consume_then_transfer: consumed first, transfer reads zero.
    """
    s, t = _q(stored, "stored"), _q(transfer, "transfer")
    if s < 0 or not 0 <= t <= 1:
        raise RegisterError("stored must be >= 0 and transfer within [0, 1]")
    if isinstance(survivors, bool) or not isinstance(survivors, int) \
            or survivors not in (0, 1):
        raise RegisterError("resolve zero or one eligible recipient before tracing")
    if order not in ORDERS:
        raise RegisterError(f"order must be one of {ORDERS}")
    if order == ORDERS[0]:
        pool, steps = s * t, (("transfer", s), ("consume", Fraction(0)))
    else:
        pool, steps = Fraction(0) * t, (("consume", Fraction(0)),
                                        ("transfer", Fraction(0)))
    share = pool if survivors else Fraction(0)
    return MappingProxyType({
        "synthetic": True, "order": order, "steps": steps, "pool": pool,
        "per_survivor": share, "stored_final": Fraction(0)})


def consumption_alternatives(stored, transfer, survivors=1):
    """Both orders side by side for downstream traces. Names no winner."""
    return MappingProxyType({o: consumption_trace(stored, transfer, o,
                                                  survivors)
                             for o in ORDERS})
