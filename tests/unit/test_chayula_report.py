"""Tests for the offline Chayula report (#165). Stdlib and pytest only.

Static tests always run. Browser tests need `playwright` with WebKit installed in scripts/check_chayula_webkit.py.
Manual offline check: python test_chayula_report.py out.html, open out.html in WebKit.
Fixture ID: SYN-165 (synthetic, no PoB run). Never treat it as real coverage.
"""
import json
import pathlib
import re
import sys

import pytest

from pob2opt.chayula.report import render

# Expected values are kept apart from generation. Never derive them from synthetic().
EXPECTED = {"winner": "cand_a", "tolerance": "0.1",
            "builds": {"orig": {"stat_dps": "100"}, "cand_a": {"clear_med": "20", "spend": "5"}}}
WINNER_AT = {"0.1": "Candidate A", "0": "Original"}
LONG = "Very long label " + "x" * 300
GUARD = "D.status!=='complete'"


def _tree(tag):
    n = lambda i, x, y, name, state, **k: {"id": i, "x": x, "y": y, "name": name, "stats": k.pop("stats", []), "state": state, **k}
    return {"nodes": [n("1", 0, 0, "Start", "allocated", stats=["+5 Str"]),
                      n("2", 40, 10, "Jewel Slot", "allocated", socket={"jewel": "Time-Lost Diamond"}),
                      n("3", 80, 0, "Added " + tag, "add", stats=["10% Spell Damage"]),
                      n("4", 80, 40, "Old Node", "refund"), n("5", 120, 20, "Next Point", "suggest")],
            "edges": [["1", "2"], ["2", "3"], ["2", "4"], ["3", "5"]]}


def _build(i, label, role, dps, clear, spend, **kw):
    b = {"id": i, "label": label, "role": role, "legal": True, "supported": True, "eligible": True, "frontier": True,
         "metrics": {"route_success": "0.95", "survival": "0.9", "stat_dps": dps, "mob_dps": "50",
                     "clear_med": clear, "clear_p90": "30", "setup": "10", "spend": spend},
         "scenarios": {"s1": {"timeline": [{"t": 0, "label": "Open " + i, "kind": "cast", "detail": "Opening detail"}]},
                       "s2": {"timeline": [{"t": 5, "label": "Boss phase " + i, "kind": "event", "detail": "Phase detail"}]}},
         "tree": _tree(i), "refunds": [{"order": 1, "node": "4", "name": "Old Node"}],
         "additions": [{"order": 1, "node": "3"}], "suggestions": [{"order": 1, "node": "5", "name": "Next Point"}],
         "skills": [{"name": "Spark", "tier": 20, "disabled": False, "link": "https://example.invalid/g",
                     "supports": [{"name": "Chain", "tier": 3, "disabled": True}]}],
         "gear": [{"slot": "Helmet", "name": "Crown", "mods": ["+1 Level"], "status": "available",
                   "link": "https://example.invalid/trade2/search/x"}],
         "shopping": [{"order": 1, "item": "Crown", "cost": "5", "currency": "ex", "status": "unavailable" if i=="cand_b" else "available", "link": "https://x.invalid"}],
         "spirit": {"used": 80, "total": 100}, "attributes": {"Int": {"have": 150, "need": 140}},
         "rotation": ["Cast Spark"], "survival_losses": ["-2 pts vs original"], "disabled_skills": ["Chain"],
         "estimates": ["Estimated clear"], "unsupported_effects": ["Unmodeled aura"], "warnings": ["Check gem"]}
    if role == "original":
        b["shopping"] = []
    b.update(kw)
    return b


def synthetic(status="complete"):
    return {"title": "Synthetic report", "protocol": "chayula-compare-v1", "status": status, "fixture": "SYN-165",
            "settings": {"tolerance": "0.1", "digits": 2, "cap": "5"},
            "scenarios": [{"id": "s1", "label": "Trash"}, {"id": "s2", "label": "Boss"}],
            "builds": [_build("orig", "Original", "original", "100", "30", "0"),
                       _build("cand_a", "Candidate A", "candidate", "99.5", "20", "5"),
                       _build("cand_b", LONG, "candidate", "200", "10", "500", eligible=False, supported=False,
                              reasons=["Unsupported effect"])],
            "rank_reversals": [], "limitations": ["Synthetic fixture only"], "skips": ["No PoB run"]}


def _html(expected=EXPECTED, **kw):
    d = synthetic()
    d.update(kw)
    d["expected"] = expected
    return render(d)


def test_fixture_keeps_expected_out_of_generation():
    assert "expected" not in synthetic() and "winner" not in json.dumps(synthetic())


def test_offline_and_no_private_paths():
    d = synthetic()
    d["warnings"] = [r"saved at C:\Users\PrivateUser\saves\a.xml", "/home/privateuser/x.xml", r"\\nas\share\a.xml"]
    out = render(d)
    assert "default-src 'none'" in out and "Content-Security-Policy" in out
    assert not re.search(r"(src|href)=[\"']https?:", out) and "<link" not in out
    assert not any(s in out for s in ("fetch(", "innerHTML", "XMLHttpRequest", "PrivateUser", "privateuser", "saves"))
    assert out.count("[path removed]") >= 3


def test_markup_in_data_is_inert():
    d = synthetic()
    d["builds"][1]["label"] = "</script><img src=x onerror=alert(1)>"
    out = render(d)
    assert out.count("</script>") == 2 and "<img" not in out
    payload = re.search(r'id="d">(.*?)</script>', out, re.S).group(1)
    assert json.loads(payload)["builds"][1]["label"].startswith("</script>")


def test_rejects_bad_input():
    d = synthetic()
    d["builds"][1]["id"] = "orig"
    with pytest.raises(ValueError):
        render(d)
    with pytest.raises(ValueError):
        render([])


def test_winner_guard_present_in_page_logic():
    assert render(synthetic()).count(GUARD) >= 2


if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "chayula-fixture.html")
    out.write_text(_html(), encoding="utf-8")
    print(out.resolve())


@pytest.mark.parametrize("gate", ["legal", "supported", "eligible", "cap", "availability", "missing"])
def test_one_failed_gate_disqualifies_candidate(gate):
    from pob2opt.chayula.report import _breakpoints
    d = synthetic()
    b = d["builds"][1]
    assert _breakpoints(d) == [["1", "200", "cand_a"], ["0", "1", "orig"]]
    if gate == "cap":
        b["metrics"]["spend"] = "5.00001"
    elif gate == "availability":
        b["shopping"][0]["status"] = "Unavailable"
    elif gate == "missing":
        del b["metrics"]["mob_dps"]
    else:
        b[gate] = False
    assert _breakpoints(d) == [["0", "1", "orig"]]


def test_paths_with_spaces_and_https():
    d = synthetic()
    d["warnings"] = [r"C:\Users\Jane Doe\secret.xml", "~/secret.xml",
                     "/mnt/c/secret.xml", "/root/secret.xml", "https://example.invalid/home/x"]
    out = render(d)
    assert "secret.xml" not in out and "Jane Doe" not in out
    assert "https://example.invalid/home/x" in out
