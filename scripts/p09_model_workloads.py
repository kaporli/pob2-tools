"""Write the model-tier workload evidence: results and sensitivity of the invented STRONG build on the four workloads.

Usage (repository root): python scripts/p09_model_workloads.py docs/evidence/P09-MODEL/strong-results.json
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "pob2-optimizer")]

import workload_fixtures  # noqa: E402

if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.write_text(json.dumps(workload_fixtures.strong_results(), indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
