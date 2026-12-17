"""Run with python -m pytest scripts/check_chayula_webkit.py."""
import pytest
from tests.unit.test_chayula_report import _html, EXPECTED, WINNER_AT, GUARD


@pytest.fixture
def open_page(tmp_path):
    import playwright.sync_api as sp
    with sp.sync_playwright() as p:
        browser = p.webkit.launch()
        ctx = browser.new_context(offline=True, viewport={"width": 1100, "height": 900})
        net, errs = [], []
        ctx.on("request", lambda r: net.append(r.url) if not r.url.startswith("file:") else None)

        def go(html):
            f = tmp_path / "r.html"
            f.write_text(html, encoding="utf-8")
            pg = ctx.new_page()
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(f.as_uri())
            return pg
        yield go, net, errs
        browser.close()


def test_browser_flow_against_fixture(open_page):
    go, net, errs = open_page
    pg = go(_html())
    vd, view = pg.locator("#vd"), pg.locator("#view")
    assert WINNER_AT["0.1"] in vd.inner_text()
    assert "3 of 3 metric values match exactly" in view.inner_text()
    pg.fill("input[aria-label='Tolerance value']", "0")
    assert WINNER_AT["0"] in vd.inner_text()
    assert "Rank reversal: the pick depends" in view.inner_text()
    pg.select_option("select[aria-label=Build]", "cand_b")
    pg.select_option("select[aria-label=Scenario]", "s2")
    txt = view.inner_text()
    for want in ("Unsupported", "Not eligible", "Boss phase cand_b", "No purchasable listing", "Unmodeled aura",
                 "-2 pts vs original", "Next-point suggestions (not part of this build)", "Chain", "80 of 100"):
        assert want in txt
    assert pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    pg.get_by_role("button", name="Boss phase cand_b").click()
    assert "Phase detail" in view.inner_text()
    tree = pg.locator("svg.tree").nth(1)
    tree.locator("g.n[aria-label*='jewel socket']").click()
    assert "Time-Lost Diamond" in tree.locator("xpath=..").inner_text()
    tree.locator("g.n[aria-label^='Added cand_b']").click()
    assert "10% Spell Damage" in tree.locator("xpath=..").inner_text()
    assert net == [] and errs == []


def test_expected_mismatch_is_reported(open_page):
    go, _, _ = open_page
    bad = {**EXPECTED, "builds": {"cand_a": {"spend": "6"}, "orig": {"stat_dps": "100"}}}
    assert "1 of 2 metric values match exactly" in go(_html(expected=bad)).locator("#view").inner_text()


@pytest.mark.parametrize("status", ["partial", "failed", "bogus"])
def test_no_winner_unless_complete(open_page, status):
    go, _, _ = open_page
    pg = go(_html(status=status))
    assert "Balanced pick" not in pg.locator("#vd").inner_text()
    assert "No winner is shown" in pg.locator("#vd").inner_text()
    assert "Rank reversals" not in pg.locator("#view").inner_text()


def test_removing_the_guard_is_detected(open_page):
    go, _, _ = open_page
    good = _html().replace('"status":"complete"', '"status":"partial"')
    bad = good.replace(GUARD, "false")
    assert bad != good
    assert "Balanced pick" in go(bad).locator("#vd").inner_text()


def test_empty_archive(open_page):
    go, _, errs = open_page
    pg = go(_html(builds=[], rank_reversals=[]))
    assert "No finalists in the archive" in pg.locator("#vd").inner_text()
    assert "Nothing to compare" in pg.locator("#view").inner_text() and errs == []
