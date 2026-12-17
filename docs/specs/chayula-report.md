# Offline comparison report for #165

[render](../../pob2-optimizer/pob2opt/chayula/report.py) accepts the
chayula-compare-v1 presentation data described in its module docstring.
Pass only sanitized display fields and public HTTPS links. The path filter
is defense in depth. Do not pass saves, private planner links or credentials.
Save the returned string in UTF-8. The file loads offline. Opening a listed
HTTPS link is a separate user action.

Use the repository Python environment from the worktree root. Playwright
and its WebKit build are optional test dependencies in a separate environment.

~~~powershell
$env:PYTHONPATH="$PWD/pob2-optimizer"
python -m pytest tests/unit/test_chayula_report.py -q
python tests/unit/test_chayula_report.py preview.html
python -m pip install pytest playwright
python -m playwright install webkit
python -m pytest scripts/check_chayula_webkit.py -q
~~~

Open preview.html locally. The browser check uses an offline context and
fails if the browser is missing. The standard tests have no browser dependency.

## SYN-165 synthetic evidence

All 12 unit tests and seven offline WebKit checks passed locally. The browser checks require no game or PoB. The browser uses exact thresholds
from frontier.balanced. The selected scenario controls the timeline and
scenario details. The balanced comparison always uses aggregate results.

| Interaction | Expected and observed |
|---|---|
| Default tolerance 0.1 | Candidate A, 3 of 3 fixture metrics match |
| Change tolerance to 0 | Original, reversal displayed |
| Select long label and Boss | No overflow, unavailable purchase, Spirit 80 of 100 |
| Inspect socket, node and event | Time-Lost Diamond, 10% Spell Damage, Phase detail |
| Partial, failed, unknown, empty | No balanced winner |
| Change one expected metric | 1 of 2 match |

The promotion gates test each disqualifier separately. The browser mutation
changes a complete payload to partial and removes the status guard to prove
the test can detect the resulting false winner. No fixture expectation drives
the ranking. Real run integration and real-world recommendations remain open.
